import os
import sys
import unittest
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from jose import jwt

# Ensure backend directory is importable regardless of cwd
BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from main import app, SECRET_KEY, ALGORITHM
from database import Base, get_db
import models
from core.local_chatbot import generate_local_chatbot_response
from chat_router import run_local_chatbot_fallback


SAMPLE_CBC_METRICS = [
    {
        "biomarker_name": "Hemoglobin",
        "value": 9.8,
        "unit": "g/dL",
        "min_normal": 12.0,
        "max_normal": 16.0,
        "status": "Low",
        "reference_source": "Lab Report",
        "is_critical": False,
        "requires_review": False,
    },
    {
        "biomarker_name": "Platelets",
        "value": 245.0,
        "unit": "10^3/uL",
        "min_normal": 150.0,
        "max_normal": 450.0,
        "status": "Normal",
        "reference_source": "Lab Report",
        "is_critical": False,
        "requires_review": False,
    },
    {
        "biomarker_name": "MCV",
        "value": None,
        "unit": "fL",
        "min_normal": 80.0,
        "max_normal": 100.0,
        "status": "Unparseable / Missing",
        "reference_source": "Lab Report",
        "is_critical": False,
        "requires_review": True,
        "description": "Value could not be reliably extracted from the report.",
    },
]


class TestAICompanionIntelligence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Isolated in-memory SQLite DB so medical_analyzer.db is never modified
        cls.engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=cls.engine)
        cls.TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=cls.engine)

        db = cls.TestingSessionLocal()
        cls.user_a = models.User(email="alice@test.local", hashed_password="x", age=34, biological_sex="Female")
        cls.user_b = models.User(email="bob@test.local", hashed_password="x", age=51, biological_sex="Male")
        db.add_all([cls.user_a, cls.user_b])
        db.commit()
        db.refresh(cls.user_a)
        db.refresh(cls.user_b)

        rep_a = models.UploadedReport(
            user_id=cls.user_a.id,
            filename="alice_cbc.pdf",
            report_type="lab",
            disease_risks="[]",
        )
        db.add(rep_a)
        db.commit()
        db.refresh(rep_a)

        db.add(models.ReportMetric(
            report_id=rep_a.id,
            biomarker_name="TSH",
            value=8.2,
            unit="uIU/mL",
            min_normal=0.4,
            max_normal=4.5,
            status="High",
        ))
        db.commit()
        cls.token_a = jwt.encode({"user_id": cls.user_a.id}, SECRET_KEY, algorithm=ALGORITHM)
        cls.token_b = jwt.encode({"user_id": cls.user_b.id}, SECRET_KEY, algorithm=ALGORITHM)
        db.close()

        def override_get_db():
            s = cls.TestingSessionLocal()
            try:
                yield s
            finally:
                s.close()

        cls._prev_override = app.dependency_overrides.get(get_db)
        app.dependency_overrides[get_db] = override_get_db
        cls.client = TestClient(app)
        cls.client.headers.update({"Authorization": f"Bearer {cls.token_b}"})

    @classmethod
    def tearDownClass(cls):
        if cls._prev_override is not None:
            app.dependency_overrides[get_db] = cls._prev_override
        else:
            app.dependency_overrides.pop(get_db, None)

    def test_01_general_medical_question(self):
        resp = self.client.post("/api/chat", json={
            "current_message": "Why do people feel fatigued and tired all the time?",
            "mode": "local",
        })
        self.assertEqual(resp.status_code, 200)
        text = resp.json()["response"].lower()
        self.assertIn("hemoglobin", text)
        self.assertIn("thyroid", text)
        self.assertNotIn("in axon local engine mode, i analyze your specific laboratory metrics", text)

    def test_02_medical_term_definition_with_and_without_report(self):
        # Without report
        resp_no_rep = self.client.post("/api/chat", json={
            "current_message": "What is hemoglobin?",
            "mode": "local",
        })
        self.assertEqual(resp_no_rep.status_code, 200)
        text_no = resp_no_rep.json()["response"]
        self.assertIn("oxygen", text_no.lower())
        self.assertIn("red blood cells", text_no.lower())

        # With uploaded report: must STILL define hemoglobin rather than outputting only the value snippet
        resp_with_rep = self.client.post("/api/chat", json={
            "current_message": "What is hemoglobin?",
            "extracted_metrics": SAMPLE_CBC_METRICS,
            "mode": "local",
        })
        self.assertEqual(resp_with_rep.status_code, 200)
        text_yes = resp_with_rep.json()["response"]
        self.assertIn("oxygen", text_yes.lower())
        self.assertIn("9.8 g/dl", text_yes.lower())

    def test_03_abnormal_biomarker_question(self):
        resp = self.client.post("/api/chat", json={
            "current_message": "Why is my hemoglobin low?",
            "extracted_metrics": SAMPLE_CBC_METRICS,
            "mode": "local",
        })
        self.assertEqual(resp.status_code, 200)
        text = resp.json()["response"]
        self.assertIn("9.8", text)
        self.assertIn("iron deficiency", text.lower())
        self.assertIn("anemia", text.lower())
        self.assertNotIn("diagnose", text.lower().replace("cannot diagnose", ""))

    def test_04_uploaded_report_questions_and_missing_integrity(self):
        # Broad overview
        resp_overview = self.client.post("/api/chat", json={
            "current_message": "Explain my report.",
            "extracted_metrics": SAMPLE_CBC_METRICS,
            "mode": "local",
        })
        self.assertEqual(resp_overview.status_code, 200)
        ov_text = resp_overview.json()["response"]
        self.assertIn("Hemoglobin", ov_text)
        self.assertIn("9.8", ov_text)
        self.assertIn("Platelets", ov_text)
        self.assertIn("Unparseable / Missing", ov_text)

        # Specific biomarker in uploaded report ("What about the platelet count?")
        resp_plt = self.client.post("/api/chat", json={
            "current_message": "What about the platelet count?",
            "extracted_metrics": SAMPLE_CBC_METRICS,
            "mode": "local",
        })
        self.assertEqual(resp_plt.status_code, 200)
        plt_text = resp_plt.json()["response"]
        self.assertIn("245.0", plt_text)
        self.assertIn("Normal", plt_text)

    def test_05_followup_pronouns_and_conversation_memory(self):
        history = []

        # Turn 1: What is RBC?
        r1 = self.client.post("/api/chat", json={
            "current_message": "What is RBC?",
            "chat_history": history,
            "mode": "local",
        }).json()["response"]
        self.assertIn("Red Blood Cell", r1)
        history.extend([{"role": "user", "content": "What is RBC?"}, {"role": "model", "content": r1}])

        # Turn 2: What if it is low? ("it" -> RBC)
        r2 = self.client.post("/api/chat", json={
            "current_message": "What if it is low?",
            "chat_history": history,
            "mode": "local",
        }).json()["response"]
        self.assertIn("RBC", r2)
        self.assertNotEqual(r1, r2)
        self.assertTrue("oxygen" in r2.lower() or "anemia" in r2.lower() or "iron" in r2.lower())
        history.extend([{"role": "user", "content": "What if it is low?"}, {"role": "model", "content": r2}])

        # Turn 3: How can I improve it? ("it" -> RBC)
        r3 = self.client.post("/api/chat", json={
            "current_message": "How can I improve it?",
            "chat_history": history,
            "mode": "local",
        }).json()["response"]
        self.assertIn("RBC", r3)
        self.assertNotEqual(r2, r3)
        self.assertTrue("hydration" in r3.lower() or "iron" in r3.lower() or "healthcare provider" in r3.lower())

    def test_06_unrelated_general_question(self):
        resp = self.client.post("/api/chat", json={
            "current_message": "What is the capital of France?",
            "extracted_metrics": SAMPLE_CBC_METRICS,
            "mode": "local",
        })
        self.assertEqual(resp.status_code, 200)
        text = resp.json()["response"].lower()
        self.assertIn("medical", text)
        self.assertNotIn("paris", text)
        self.assertNotIn("9.8", text)

    def test_07_empty_question(self):
        for empty in ["", "   "]:
            resp = self.client.post("/api/chat", json={"current_message": empty, "mode": "local"})
            self.assertEqual(resp.status_code, 200)
            self.assertIn("empty", resp.json()["response"].lower())

    def test_08_missing_report_context(self):
        resp = self.client.post("/api/chat", json={
            "current_message": "Explain my report.",
            "extracted_metrics": [],
            "mode": "local",
        })
        self.assertEqual(resp.status_code, 200)
        text = resp.json()["response"].lower()
        self.assertIn("no laboratory report", text)

    def test_09_cloud_ai_unavailable_fallback_and_mocked_cloud_success(self):
        # Without key -> transparent local engine fallback
        with patch.dict(os.environ, {"GEMINI_API_KEY": "", "GOOGLE_API_KEY": ""}, clear=False):
            r_nokey = self.client.post("/api/chat", json={
                "current_message": "What is TSH?",
                "mode": "cloud",
            })
            self.assertEqual(r_nokey.status_code, 200)
            body = r_nokey.json()
            self.assertEqual(body["engine_used"], "local_clinical_engine")
            self.assertIn("pituitary", body["response"].lower())

        # With key, Gemini fails -> graceful fallback
        with patch("gemini_service.generate_gemini_content", side_effect=RuntimeError("503 Service Unavailable")):
            r_err = self.client.post(
                "/api/chat",
                headers={"X-Gemini-API-Key": "dummy-test-key"},
                json={"current_message": "What happens if RBC is low?", "mode": "cloud"},
            )
            self.assertEqual(r_err.status_code, 200)
            err_body = r_err.json()
            self.assertEqual(err_body["engine_used"], "local_clinical_fallback")
            self.assertIn("unavailable", err_body["response"].lower())
            self.assertIn("rbc", err_body["response"].lower())

        # With key, Gemini succeeds -> prompt receives conversation history & metric ranges
        fake_resp = MagicMock()
        fake_resp.text = "Mocked Gemini Cloud explanation referencing your history and Hemoglobin 9.8 g/dL."
        with patch("gemini_service.generate_gemini_content", return_value=fake_resp) as mock_gen:
            r_ok = self.client.post(
                "/api/chat",
                headers={"X-Gemini-API-Key": "dummy-test-key"},
                json={
                    "current_message": "How do those two relate?",
                    "extracted_metrics": SAMPLE_CBC_METRICS,
                    "chat_history": [
                        {"role": "user", "content": "What is MCV?"},
                        {"role": "model", "content": "MCV measures average red cell size."},
                    ],
                    "mode": "cloud",
                },
            )
            self.assertEqual(r_ok.status_code, 200)
            self.assertEqual(r_ok.json()["engine_used"], "cloud_gemini")
            called_prompt = mock_gen.call_args[0][1]
            self.assertIn("What is MCV?", called_prompt)
            self.assertIn("UNPARSEABLE / MISSING", called_prompt)
            self.assertIn("9.8 g/dL", called_prompt)

    def test_10_consecutive_questions_safety_and_db_user_isolation(self):
        # Emergency red-flag triage overrides everything safely
        r_emerg = self.client.post("/api/chat", json={
            "current_message": "I am having sudden chest pain and shortness of breath",
            "mode": "local",
        })
        self.assertEqual(r_emerg.status_code, 200)
        self.assertEqual(r_emerg.json()["engine_used"], "safety_triage")
        self.assertIn("emergency", r_emerg.json()["response"].lower())

        # Medication dosage refusal
        r_med = self.client.post("/api/chat", json={
            "current_message": "What medicine and how many mg should I take for my low hemoglobin?",
            "extracted_metrics": SAMPLE_CBC_METRICS,
            "mode": "local",
        })
        self.assertEqual(r_med.status_code, 200)
        self.assertIn("cannot prescribe", r_med.json()["response"].lower())

        # DB isolation: Alice's JWT retrieves Alice's TSH (8.2 High) when extracted_metrics=[]
        r_alice = self.client.post(
            "/api/chat",
            headers={"Authorization": f"Bearer {self.token_a}"},
            json={"current_message": "Explain my report.", "extracted_metrics": [], "mode": "local"},
        )
        self.assertEqual(r_alice.status_code, 200)
        self.assertEqual(r_alice.json()["context_used"], "database_report")
        self.assertIn("TSH", r_alice.json()["response"])
        self.assertIn("8.2", r_alice.json()["response"])

        # Bob's JWT has NO report -> MUST NOT receive Alice's TSH!
        r_bob = self.client.post(
            "/api/chat",
            headers={"Authorization": f"Bearer {self.token_b}"},
            json={"current_message": "Explain my report.", "extracted_metrics": [], "mode": "local"},
        )
        self.assertEqual(r_bob.status_code, 200)
        self.assertEqual(r_bob.json()["context_used"], "general_medical")
        self.assertNotIn("8.2", r_bob.json()["response"])
        self.assertIn("no laboratory report", r_bob.json()["response"].lower())

        # Legacy helper backwards compatibility
        legacy = run_local_chatbot_fallback("What is creatinine?", tone="Clinical")
        self.assertIn("creatinine", legacy.lower())


if __name__ == "__main__":
    unittest.main()
