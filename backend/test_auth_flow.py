import io
import os
import sys
import time
import unittest

from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from main import app
from database import Base, get_db
from auth_router import SECRET_KEY, ALGORITHM
import models


class TestAXONAuthenticationFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=cls.engine)
        cls.TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=cls.engine)

        def override_get_db():
            s = cls.TestingSessionLocal()
            try:
                yield s
            finally:
                s.close()

        cls._prev_override = app.dependency_overrides.get(get_db)
        app.dependency_overrides[get_db] = override_get_db
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        if cls._prev_override is not None:
            app.dependency_overrides[get_db] = cls._prev_override
        else:
            app.dependency_overrides.pop(get_db, None)

    def test_01_register_validation_and_token_issuance(self):
        # Reject invalid email
        r_bad_email = self.client.post("/api/auth/register", json={"email": "not-an-email", "password": "password123"})
        self.assertEqual(r_bad_email.status_code, 400)

        # Reject short password
        r_short_pw = self.client.post("/api/auth/register", json={"email": "short@test.local", "password": "123"})
        self.assertEqual(r_short_pw.status_code, 400)

        # Valid registration returns JWT and never leaks passwords
        r_ok = self.client.post("/api/auth/register", json={"email": "AccountA@Test.Local", "password": "StrongPassword!1"})
        self.assertEqual(r_ok.status_code, 200)
        body = r_ok.json()
        self.assertIn("access_token", body)
        self.assertEqual(body["email"], "accounta@test.local")
        self.assertNotIn("password", body)
        self.assertNotIn("hashed_password", body)

        # Duplicate registration rejected
        r_dup = self.client.post("/api/auth/register", json={"email": "accounta@test.local", "password": "StrongPassword!1"})
        self.assertEqual(r_dup.status_code, 400)

    def test_02_login_and_verify_session_lifecycle(self):
        # Wrong password rejected 401
        r_wrong = self.client.post("/api/auth/login", json={"email": "accounta@test.local", "password": "WrongPassword!"})
        self.assertEqual(r_wrong.status_code, 401)

        # Unknown account rejected 401
        r_unknown = self.client.post("/api/auth/login", json={"email": "nobody@test.local", "password": "StrongPassword!1"})
        self.assertEqual(r_unknown.status_code, 401)

        # Valid login returns token
        r_login = self.client.post("/api/auth/login", json={"email": "accounta@test.local", "password": "StrongPassword!1"})
        self.assertEqual(r_login.status_code, 200)
        data = r_login.json()
        token = data["access_token"]
        self.assertNotIn("password", data)
        self.assertNotIn("hashed_password", data)

        # Verify succeeds with valid token
        r_ver = self.client.get("/api/auth/verify", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(r_ver.status_code, 200)
        self.assertEqual(r_ver.json()["email"], "accounta@test.local")

        # Verify rejects missing, invalid, expired, and unknown-user tokens
        self.assertEqual(self.client.get("/api/auth/verify").status_code, 401)
        self.assertEqual(self.client.get("/api/auth/verify", headers={"Authorization": "Bearer not.a.jwt"}).status_code, 401)

        expired_tok = jwt.encode({"user_id": 1, "exp": int(time.time()) - 60}, SECRET_KEY, algorithm=ALGORITHM)
        self.assertEqual(self.client.get("/api/auth/verify", headers={"Authorization": f"Bearer {expired_tok}"}).status_code, 401)

        ghost_tok = jwt.encode({"user_id": 999999, "exp": int(time.time()) + 600}, SECRET_KEY, algorithm=ALGORITHM)
        self.assertEqual(self.client.get("/api/auth/verify", headers={"Authorization": f"Bearer {ghost_tok}"}).status_code, 401)

    def test_03_unauthenticated_requests_rejected_across_all_private_endpoints(self):
        lab_txt = io.BytesIO(b"Hemoglobin: 13.5 g/dL (12.0 - 16.0)\n")

        self.assertEqual(
            self.client.post(
                "/api/analyze-report",
                files={"file": ("report.txt", lab_txt, "text/plain")},
                data={"language": "English", "mode": "local"},
            ).status_code,
            401,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/analyze",
                json={"raw_text": "Hemoglobin: 13.5 g/dL (12-16)", "language": "English", "mode": "local"},
            ).status_code,
            401,
        )
        self.assertEqual(
            self.client.post(
                "/api/analyze-scan",
                json={"report_text": "IMPRESSION: Clear lungs.", "language": "English", "mode": "local"},
            ).status_code,
            401,
        )
        self.assertEqual(
            self.client.post(
                "/api/analyze-scan-image",
                files={"file": ("scan.png", io.BytesIO(b"\x89PNG\r\n\x1a\n"), "image/png")},
                data={"language": "English", "mode": "local"},
            ).status_code,
            401,
        )
        self.assertEqual(
            self.client.post("/api/chat", json={"current_message": "What is hemoglobin?", "mode": "local"}).status_code,
            401,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/reports/export-pdf",
                json={
                    "filename": "test.pdf",
                    "upload_date": "2026-12-11",
                    "metrics": [],
                    "patient_summary": "Summary",
                    "disease_risks": [],
                    "language": "English",
                    "has_critical_alert": False,
                    "critical_alerts": [],
                },
            ).status_code,
            401,
        )
        self.assertEqual(self.client.get("/api/patients").status_code, 401)
        self.assertEqual(self.client.get("/api/patients/1/trends").status_code, 401)
        self.assertEqual(self.client.get("/api/metrics/history").status_code, 401)
        self.assertEqual(self.client.get("/api/user/profile").status_code, 401)
        self.assertEqual(
            self.client.post("/api/v1/reports/compare-trends", json={"baseline_report_id": 1, "current_report_id": 2}).status_code,
            401,
        )

    def test_04_account_switching_preserves_complete_record_isolation(self):
        # Ensure Account A is logged in and uploads an exclusive lab value
        r_a = self.client.post("/api/auth/login", json={"email": "accounta@test.local", "password": "StrongPassword!1"})
        if r_a.status_code != 200:
            r_a = self.client.post("/api/auth/register", json={"email": "accounta@test.local", "password": "StrongPassword!1"})
        tok_a = r_a.json()["access_token"]

        # Account B registers fresh
        r_b = self.client.post("/api/auth/register", json={"email": "accountb@test.local", "password": "StrongPassword!2"})
        self.assertEqual(r_b.status_code, 200)
        tok_b = r_b.json()["access_token"]

        pts_a = self.client.get("/api/patients", headers={"Authorization": f"Bearer {tok_a}"}).json()["patients"]
        pid_a = pts_a[0]["id"]

        # Account A uploads Hemoglobin 14.2 g/dL confirmed for Account A's default patient
        txt_a = io.BytesIO(b"Hemoglobin: 14.2 g/dL (12.0 - 16.0)\nWBC: 6.4 10^3/uL (4.0 - 11.0)\n")
        res_up = self.client.post(
            "/api/analyze-report",
            headers={"Authorization": f"Bearer {tok_a}"},
            files={"file": ("a_lab.txt", txt_a, "text/plain")},
            data={"language": "English", "mode": "local", "patient_id": str(pid_a), "confirm_patient": "true"},
        )
        self.assertEqual(res_up.status_code, 200)

        # Account A sees their metrics and patient list
        hist_a = self.client.get("/api/metrics/history", headers={"Authorization": f"Bearer {tok_a}"})
        self.assertEqual(hist_a.status_code, 200)
        self.assertGreaterEqual(len(hist_a.json()), 1)

        # Account B switches in: MUST NOT see Account A's metrics, patients, trends, or AI companion DB reports
        hist_b = self.client.get("/api/metrics/history", headers={"Authorization": f"Bearer {tok_b}"})
        self.assertEqual(hist_b.status_code, 200)
        self.assertEqual(hist_b.json(), [])

        pts_b = self.client.get("/api/patients", headers={"Authorization": f"Bearer {tok_b}"}).json()["patients"]
        for p in pts_b:
            self.assertNotEqual(p["id"], pid_a)

        self.assertIn(
            self.client.get(f"/api/patients/{pid_a}/trends", headers={"Authorization": f"Bearer {tok_b}"}).status_code,
            (403, 404),
        )

        chat_b = self.client.post(
            "/api/chat",
            headers={"Authorization": f"Bearer {tok_b}"},
            json={"current_message": "Explain my report.", "extracted_metrics": [], "mode": "local"},
        )
        self.assertEqual(chat_b.status_code, 200)
        self.assertNotIn("14.2", chat_b.json()["response"])


if __name__ == "__main__":
    unittest.main()
