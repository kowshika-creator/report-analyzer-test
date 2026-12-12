import datetime
import io
import os
import sys
import unittest

from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from main import app, SECRET_KEY, ALGORITHM
from database import Base, get_db
import models


class TestPatientWiseTrendIsolation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=cls.engine)
        cls.TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=cls.engine)

        db = cls.TestingSessionLocal()
        cls.user_main = models.User(email="family_mgr@test.local", hashed_password="x", full_name="Alice Primary", age=32, biological_sex="Female")
        cls.user_other = models.User(email="outsider@test.local", hashed_password="x", full_name="Other Account", age=40, biological_sex="Male")
        db.add_all([cls.user_main, cls.user_other])
        db.commit()
        db.refresh(cls.user_main)
        db.refresh(cls.user_other)

        cls.patient_a = models.PatientProfile(
            user_id=cls.user_main.id,
            display_name="Alice Primary",
            relation_type="self",
            biological_sex="Female",
            age=32,
            medical_record_number="MRN-A-100",
            is_default=True,
        )
        cls.patient_b = models.PatientProfile(
            user_id=cls.user_main.id,
            display_name="Ramesh Father",
            relation_type="family",
            biological_sex="Male",
            age=64,
            medical_record_number="MRN-B-200",
            is_default=False,
        )
        db.add_all([cls.patient_a, cls.patient_b])
        db.commit()
        db.refresh(cls.patient_a)
        db.refresh(cls.patient_b)
        cls.patient_a_id = cls.patient_a.id
        cls.patient_b_id = cls.patient_b.id

        # Seed a legacy unassigned historical report belonging to user_main (must stay preserved & excluded from trends until assigned)
        legacy_rep = models.UploadedReport(
            user_id=cls.user_main.id,
            patient_id=None,
            patient_association_status="unassigned_review_required",
            filename="legacy_2024_unassigned.pdf",
            upload_date=datetime.datetime(2024, 1, 10),
            patient_summary="Legacy summary",
            disease_risks="[]",
            report_type="lab",
        )
        db.add(legacy_rep)
        db.commit()
        db.refresh(legacy_rep)
        cls.legacy_report_id = legacy_rep.id
        db.add(models.ReportMetric(
            report_id=legacy_rep.id,
            biomarker_name="Hemoglobin",
            value=7.5,
            unit="g/dL",
            min_normal=12.0,
            max_normal=16.0,
            status="Low",
        ))
        db.commit()

        cls.token_main = jwt.encode({"user_id": cls.user_main.id}, SECRET_KEY, algorithm=ALGORITHM)
        cls.token_other = jwt.encode({"user_id": cls.user_other.id}, SECRET_KEY, algorithm=ALGORITHM)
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

    @classmethod
    def tearDownClass(cls):
        if cls._prev_override is not None:
            app.dependency_overrides[get_db] = cls._prev_override
        else:
            app.dependency_overrides.pop(get_db, None)

    def _upload_lab_txt(self, token, filename, text, patient_id=None, confirm=False):
        data = {"language": "English", "mode": "local", "confirm_patient": "true" if confirm else "false"}
        if patient_id is not None:
            data["patient_id"] = str(patient_id)
        return self.client.post(
            "/api/analyze-report",
            headers={"Authorization": f"Bearer {token}"},
            data=data,
            files={"file": (filename, text.encode("utf-8"), "text/plain")},
        )

    def test_01_02_03_04_patient_isolation_trends_and_switching(self):
        # Upload two chronological lab reports confirmed for Patient A (Alice)
        rep_a1 = (
            "Patient Name: Alice Primary\nPatient ID: MRN-A-100\nSex: Female\nDate: 2026-01-15\n"
            "Hemoglobin: 13.0 g/dL (12.0-16.0)\n"
            "RBC: 4.5 millions/cumm (4.0-5.5)\n"
            "WBC: 6.2 10^3/uL (4.0-11.0)\n"
            "Platelets: 240 10^3/uL (150-450)\n"
            "Fasting Glucose: 88 mg/dL (70-99)\n"
            "HbA1c: 5.2 % (4.0-5.6)\n"
            "ALT: 22 U/L (7-56)\n"
            "Creatinine: 0.8 mg/dL (0.5-1.1)\n"
        )
        rep_a2 = (
            "Patient Name: Alice Primary\nPatient ID: MRN-A-100\nSex: Female\nDate: 2026-02-20\n"
            "Hemoglobin: 13.4 g/dL (12.0-16.0)\n"
            "Fasting Glucose: 91 mg/dL (70-99)\n"
            "Creatinine: 0.82 mg/dL (0.5-1.1)\n"
        )
        r1 = self._upload_lab_txt(self.token_main, "alice_jan.txt", rep_a1, patient_id=self.patient_a_id, confirm=True)
        r2 = self._upload_lab_txt(self.token_main, "alice_feb.txt", rep_a2, patient_id=self.patient_a_id, confirm=True)
        self.assertEqual(r1.status_code, 200, msg=r1.text)
        self.assertEqual(r2.status_code, 200, msg=r2.text)
        self.assertTrue(r1.json()["saved_to_history"])
        self.assertTrue(r2.json()["saved_to_history"])

        # Snapshot Patient A's trends BEFORE Patient B uploads anything
        t_a_before = self.client.get(
            f"/api/patients/{self.patient_a_id}/trends",
            headers={"Authorization": f"Bearer {self.token_main}"},
        ).json()
        self.assertEqual(t_a_before["report_count"], 2)
        hb_a = [pt["value"] for pt in t_a_before["trends"]["Hemoglobin"]["points"]]
        self.assertEqual(hb_a, [13.0, 13.4])
        # Legacy unassigned report (7.5 g/dL) MUST NOT leak into Patient A's trends
        self.assertNotIn(7.5, hb_a)

        # Upload completely abnormal report for Patient B (Ramesh)
        rep_b1 = (
            "Patient Name: Ramesh Father\nPatient ID: MRN-B-200\nSex: Male\nDate: 2026-03-01\n"
            "Hemoglobin: 8.6 g/dL (13.5-17.5)\n"
            "Fasting Glucose: 215 mg/dL (70-99)\n"
            "HbA1c: 8.4 % (4.0-5.6)\n"
            "ALT: 145 U/L (7-56)\n"
            "Creatinine: 2.3 mg/dL (0.7-1.3)\n"
        )
        r_b = self._upload_lab_txt(self.token_main, "ramesh_mar.txt", rep_b1, patient_id=self.patient_b_id, confirm=True)
        self.assertEqual(r_b.status_code, 200, msg=r_b.text)
        self.assertEqual(r_b.json()["patient_id"], self.patient_b_id)

        # 3. Verify Patient A's trends & risks did NOT change after Patient B uploaded!
        t_a_after = self.client.get(
            f"/api/patients/{self.patient_a_id}/trends",
            headers={"Authorization": f"Bearer {self.token_main}"},
        ).json()
        self.assertEqual(t_a_after["report_count"], 2)
        self.assertEqual([pt["value"] for pt in t_a_after["trends"]["Hemoglobin"]["points"]], [13.0, 13.4])
        self.assertEqual([pt["value"] for pt in t_a_after["trends"]["Fasting"]["points"]], [88.0, 91.0])

        # 1 & 2 & 4. History & Switching between A and B return isolated datasets
        h_a = self.client.get(f"/api/metrics/history?patient_id={self.patient_a_id}", headers={"Authorization": f"Bearer {self.token_main}"}).json()
        h_b = self.client.get(f"/api/metrics/history?patient_id={self.patient_b_id}", headers={"Authorization": f"Bearer {self.token_main}"}).json()
        self.assertEqual([x["filename"] for x in h_a], ["alice_jan.txt", "alice_feb.txt"])
        self.assertEqual([x["filename"] for x in h_b], ["ramesh_mar.txt"])

        t_b = self.client.get(f"/api/patients/{self.patient_b_id}/trends", headers={"Authorization": f"Bearer {self.token_main}"}).json()
        self.assertEqual(t_b["report_count"], 1)
        self.assertEqual([pt["value"] for pt in t_b["trends"]["Hemoglobin"]["points"]], [8.6])
        self.assertEqual([pt["value"] for pt in t_b["trends"]["ALT"]["points"]], [145.0])

        # Cross-patient compare-trends endpoint MUST refuse mixing Report A and Report B!
        id_a = int(h_a[0]["id"].replace("report-", ""))
        id_b = int(h_b[0]["id"].replace("report-", ""))
        r_cross = self.client.post(
            "/api/v1/reports/compare-trends",
            headers={"Authorization": f"Bearer {self.token_main}"},
            json={"baseline_report_id": id_a, "current_report_id": id_b},
        )
        self.assertEqual(r_cross.status_code, 400)
        self.assertIn("CROSS_PATIENT_TREND_BLOCKED", r_cross.json()["detail"])

    def test_05_unauthorized_patient_data_cannot_be_accessed(self):
        # Other user account attempting to read Patient A's trends or history -> 404 Unauthorized/Not Found
        r_trends = self.client.get(
            f"/api/patients/{self.patient_a_id}/trends",
            headers={"Authorization": f"Bearer {self.token_other}"},
        )
        self.assertEqual(r_trends.status_code, 404)

        r_hist = self.client.get(
            f"/api/metrics/history?patient_id={self.patient_a_id}",
            headers={"Authorization": f"Bearer {self.token_other}"},
        )
        self.assertEqual(r_hist.status_code, 404)

        # Unauthenticated request -> 401
        r_anon = self.client.get(f"/api/patients/{self.patient_a_id}/trends")
        self.assertEqual(r_anon.status_code, 401)

    def test_06_historical_unassigned_reports_preserved_and_reviewable(self):
        # Legacy unassigned report remains intact and flagged under include_unassigned=true
        r_un = self.client.get(
            "/api/metrics/history?include_unassigned=true",
            headers={"Authorization": f"Bearer {self.token_main}"},
        )
        self.assertEqual(r_un.status_code, 200)
        un_list = r_un.json()
        self.assertTrue(any(r["filename"] == "legacy_2024_unassigned.pdf" and r["patient_association_status"] == "unassigned_review_required" for r in un_list))

        # Outsider cannot assign legacy report
        r_forbid = self.client.post(
            f"/api/reports/{self.legacy_report_id}/assign-patient",
            headers={"Authorization": f"Bearer {self.token_other}"},
            json={"patient_id": self.patient_a_id},
        )
        self.assertEqual(r_forbid.status_code, 404)

    def test_07_uncertain_or_mismatched_patient_identity_requests_confirmation(self):
        # Upload report naming a completely different person ("Sunita Devi") while Patient A ("Alice Primary") is selected and confirm=False
        mismatched_txt = (
            "Patient Name: Sunita Devi\nSex: Female\nDate: 2026-04-01\n"
            "Hemoglobin: 10.2 g/dL (12.0-16.0)\n"
        )
        r_mis = self._upload_lab_txt(self.token_main, "sunita_report.txt", mismatched_txt, patient_id=self.patient_a_id, confirm=False)
        self.assertEqual(r_mis.status_code, 200)
        body = r_mis.json()
        self.assertTrue(body["requires_patient_confirmation"])
        self.assertFalse(body["saved_to_history"])
        self.assertIsNone(body["report_id"])

        # Name-only without MRN verification when confirm=False must also request confirmation (do not identify by name alone!)
        name_only_txt = (
            "Patient Name: Alice Primary\n"
            "Hemoglobin: 11.1 g/dL (12.0-16.0)\n"
        )
        r_name_only = self._upload_lab_txt(self.token_main, "alice_no_mrn.txt", name_only_txt, patient_id=self.patient_a_id, confirm=False)
        self.assertEqual(r_name_only.status_code, 200)
        self.assertTrue(r_name_only.json()["requires_patient_confirmation"])
        self.assertFalse(r_name_only.json()["saved_to_history"])

        # Confirm saving Sunita's report under a brand-new Patient C profile via /api/reports/confirm-save
        r_save_c = self.client.post(
            "/api/reports/confirm-save",
            headers={"Authorization": f"Bearer {self.token_main}"},
            json={
                "analysis": body,
                "new_patient": {"display_name": "Sunita Devi", "relation_type": "family", "biological_sex": "Female"},
                "report_date": "2026-04-01",
            },
        )
        self.assertEqual(r_save_c.status_code, 200)
        pid_c = r_save_c.json()["patient_id"]
        self.assertNotIn(pid_c, {self.patient_a_id, self.patient_b_id})

        # Verify Sunita's 10.2 Hemoglobin appears ONLY in Patient C's trends, NOT in Alice's (Patient A) or Ramesh's (Patient B)!
        t_c = self.client.get(f"/api/patients/{pid_c}/trends", headers={"Authorization": f"Bearer {self.token_main}"}).json()
        self.assertEqual([pt["value"] for pt in t_c["trends"]["Hemoglobin"]["points"]], [10.2])


if __name__ == "__main__":
    unittest.main()
