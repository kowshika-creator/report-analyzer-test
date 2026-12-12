import io
import os
import sys
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.pdfgen import canvas

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from main import app
from database import Base, get_db
from auth_router import create_access_token
import models
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


def _make_synthetic_scan_png(width=512, height=512, kind="xray") -> bytes:
    """Create synthetic medical-like phantom grayscale/RGB images with clear structural contrast."""
    img = Image.new("L", (width, height), color=18)
    draw = ImageDraw.Draw(img)
    if kind == "xray":
        # Thoracic cage & mediastinum silhouette phantom
        draw.rectangle([90, 60, width - 90, height - 60], fill=35, outline=160, width=4)
        draw.ellipse([110, 100, width // 2 - 20, height - 100], fill=25, outline=180, width=3)
        draw.ellipse([width // 2 + 20, 100, width - 110, height - 100], fill=25, outline=180, width=3)
        draw.rectangle([width // 2 - 18, 70, width // 2 + 18, height - 80], fill=200)
    elif kind == "ct":
        draw.ellipse([60, 60, width - 60, height - 60], fill=95, outline=220, width=6)
        draw.ellipse([180, 180, 330, 330], fill=150, outline=240, width=3)
    elif kind == "mri":
        draw.ellipse([80, 50, width - 80, height - 50], fill=120, outline=210, width=4)
        draw.ellipse([160, 140, width - 160, height - 140], fill=60, outline=190, width=2)
    elif kind == "ultrasound":
        draw.polygon([(width // 2, 30), (60, height - 40), (width - 60, height - 40)], fill=90, outline=195)
        draw.ellipse([190, 220, 310, 320], fill=30, outline=170, width=2)
    else:
        # Neutral texture phantom without modality or anatomy hints
        for x in range(80, width - 80, 40):
            draw.rectangle([x, 80, x + 20, height - 80], fill=170)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_written_report_pdf_bytes(text_lines) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    y = 780
    for line in text_lines:
        c.drawString(50, y, line)
        y -= 18
    c.save()
    return buf.getvalue()


def _make_written_report_png_bytes(lines) -> bytes:
    img = Image.new("RGB", (1400, 900), color="white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 28)
    except Exception:
        font = ImageFont.load_default()
    y = 60
    for ln in lines:
        draw.text((60, y), ln, fill="black", font=font)
        y += 48
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class TestRadiologyScanPipeline(unittest.TestCase):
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
        user = models.User(email="radiology_test@test.local", hashed_password="x", age=40, biological_sex="Male")
        db.add(user)
        db.commit()
        db.refresh(user)
        cls.token = create_access_token({"user_id": user.id})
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
        cls.client.headers.update({"Authorization": f"Bearer {cls.token}"})

    @classmethod
    def tearDownClass(cls):
        if cls._prev_override is not None:
            app.dependency_overrides[get_db] = cls._prev_override
        else:
            app.dependency_overrides.pop(get_db, None)

    def test_01_xray_image_upload_local_honest_and_cloud_consent_gated(self):
        xray_bytes = _make_synthetic_scan_png(kind="xray")

        # 1A. Local mode: must NOT fabricate diagnosis or claim dimensions are anatomy; must never call Cloud API even if header sent
        with patch("main.analyze_radiology_scan_image") as mock_cloud_img:
            resp = self.client.post(
                "/api/analyze-scan-image",
                headers={"X-Gemini-API-Key": "dummy-should-not-fire-in-local"},
                data={"language": "English", "mode": "local"},
                files={"file": ("chest_xray.png", xray_bytes, "image/png")},
            )
            mock_cloud_img.assert_not_called()

        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["input_classification"], "medical_scan_image")
        self.assertEqual(data["interpretation_status"], "image_preprocessing_only_no_diagnostic_model")
        self.assertFalse(data["is_diagnostic_interpretation_performed"])
        self.assertNotIn("Dimensions:", data["scan_metadata"]["body_region"])
        self.assertNotIn("Image properties extracted successfully", data["triage"]["summary_headline"])
        self.assertIsNotNone(data["image_quality"])
        self.assertTrue(data["limitation_reason"])

        # 1B. Cloud mode with explicit consent & API key (mocked): calls Cloud Vision and records AI visual observation status
        fake_cloud_out = {
            "scan_metadata": {"modality": "Chest X-Ray", "body_region": "Chest", "indication": None, "technique_notes": None},
            "triage": {"is_emergency": False, "emergency_message": None, "summary_headline": "AI visual screening complete."},
            "findings_breakdown": [{
                "finding_text": "Cardiac silhouette appears normal",
                "category": "normal",
                "plain_english_explanation": "Heart size appears typical.",
                "clinical_significance": "Confirm with radiologist.",
            }],
            "radiologist_impression_summary": "AI visual observation only — requires radiologist confirmation.",
            "questions_for_doctor": ["Does the formal radiologist reading confirm this visual impression?"],
        }
        with patch("main.analyze_radiology_scan_image", return_value=fake_cloud_out) as mock_cloud_img:
            resp_cloud = self.client.post(
                "/api/analyze-scan-image",
                headers={"X-Gemini-API-Key": "dummy-consented-key"},
                data={"language": "English", "mode": "cloud"},
                files={"file": ("chest_xray.png", xray_bytes, "image/png")},
            )
            mock_cloud_img.assert_called_once()
        self.assertEqual(resp_cloud.status_code, 200)
        c_data = resp_cloud.json()
        self.assertEqual(c_data["interpretation_status"], "cloud_vision_assisted")
        self.assertTrue(c_data["is_diagnostic_interpretation_performed"])

    def test_02_03_04_ct_mri_ultrasound_images_honest_qa_without_fake_findings(self):
        for fname, kind in [
            ("abdomen_ct_slice.png", "ct"),
            ("brain_mri_t2.png", "mri"),
            ("abdominal_ultrasound.png", "ultrasound"),
        ]:
            img_bytes = _make_synthetic_scan_png(kind=kind)
            resp = self.client.post(
                "/api/analyze-scan-image",
                data={"language": "English", "mode": "local"},
                files={"file": (fname, img_bytes, "image/png")},
            )
            self.assertEqual(resp.status_code, 200, msg=fname)
            body = resp.json()
            self.assertEqual(body["input_classification"], "medical_scan_image")
            self.assertFalse(body["is_diagnostic_interpretation_performed"])
            self.assertNotIn("Dimensions:", body["scan_metadata"]["body_region"])
            self.assertEqual(body["findings_breakdown"][0]["category"], "unreviewed")

    def test_05_written_radiology_report_pdf_full_extraction_and_negation(self):
        lines = [
            "EXAMINATION: MRI LUMBAR SPINE WITHOUT CONTRAST",
            "CLINICAL INDICATION: Low back pain radiating to left leg.",
            "TECHNIQUE: Sagittal and axial T1 and T2 weighted sequences.",
            "FINDINGS:",
            "1. Normal lumbar alignment and vertebral body heights.",
            "2. No acute fracture or marrow edema.",
            "3. L4-L5 disc herniation causing mild left neural foraminal narrowing.",
            "4. Mild disc desiccation at L3-L4.",
            "IMPRESSION: L4-L5 left disc herniation with mild foraminal narrowing. No spinal canal stenosis.",
        ]
        pdf_bytes = _make_written_report_pdf_bytes(lines)
        resp = self.client.post(
            "/api/analyze-scan-image",
            data={"language": "English", "mode": "local"},
            files={"file": ("lumbar_mri_report.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["input_classification"], "written_radiology_report")
        self.assertEqual(data["interpretation_status"], "parsed_from_written_report")
        self.assertIn("MRI", data["scan_metadata"]["modality"])
        self.assertEqual(data["scan_metadata"]["body_region"], "Lumbar Spine")
        self.assertIn("Low back pain", data["scan_metadata"]["indication"])
        # Exact original impression must be preserved
        self.assertIn("L4-L5 left disc herniation with mild foraminal narrowing", data["radiologist_impression_summary"])
        # Herniation should be abnormal; "No acute fracture" must stay normal
        cats = {f["finding_text"]: f["category"] for f in data["findings_breakdown"]}
        hern_cats = [cat for txt, cat in cats.items() if "herniation" in txt.lower() and "no " not in txt.lower()]
        neg_cats = [cat for txt, cat in cats.items() if "no acute fracture" in txt.lower()]
        self.assertTrue(any(c == "abnormal" for c in hern_cats), msg=f"Got {cats}")
        self.assertEqual(neg_cats, ["normal"])

    def test_06_written_radiology_report_image_triggers_ocr_and_parses_findings(self):
        lines = [
            "EXAMINATION: CHEST X-RAY PA AND LATERAL",
            "CLINICAL INDICATION: Persistent cough and mild shortness of breath.",
            "FINDINGS: Mild cardiomegaly noted. Clear bilateral lung fields.",
            "No pleural effusion or pneumothorax is seen.",
            "IMPRESSION: Mild cardiomegaly. No acute consolidation or pneumothorax.",
        ]
        img_bytes = _make_written_report_png_bytes(lines)
        resp = self.client.post(
            "/api/analyze-scan-image",
            data={"language": "English", "mode": "local"},
            files={"file": ("printed_cxr_report.png", img_bytes, "image/png")},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["input_classification"], "written_radiology_report", msg=f"OCR text was: {data.get('extracted_report_text')}")
        self.assertIn("X-Ray", data["scan_metadata"]["modality"])
        self.assertEqual(data["scan_metadata"]["body_region"], "Chest / Thorax")
        self.assertTrue(data.get("extracted_report_text"))
        # "Mild cardiomegaly" abnormal, NOT overwhelmed by "No pleural effusion / pneumothorax"
        abnormal_texts = [f["finding_text"].lower() for f in data["findings_breakdown"] if f["category"] == "abnormal"]
        self.assertTrue(any("cardiomegaly" in t for t in abnormal_texts), msg=f"Breakdown: {data['findings_breakdown']}")

    def test_07_unsupported_and_corrupt_formats_rejected_cleanly(self):
        # Unsupported extension (.gif / .svg)
        resp_gif = self.client.post(
            "/api/analyze-scan-image",
            files={"file": ("scan.gif", b"GIF89a\x01\x00\x01\x00", "image/gif")},
        )
        self.assertEqual(resp_gif.status_code, 400)
        self.assertIn("UNSUPPORTED_FORMAT", resp_gif.json()["detail"])

        # Truncated/invalid DICOM bytes rejected cleanly as CORRUPT_DICOM
        resp_dcm = self.client.post(
            "/api/analyze-scan-image",
            files={"file": ("study.dcm", b"\x00" * 132 + b"DICM", "application/dicom")},
        )
        self.assertEqual(resp_dcm.status_code, 400)
        self.assertIn("CORRUPT_DICOM", resp_dcm.json()["detail"])

        # Corrupt PNG bytes
        resp_corrupt = self.client.post(
            "/api/analyze-scan-image",
            files={"file": ("broken_scan.png", b"NOT_A_REAL_PNG_FILE", "image/png")},
        )
        self.assertEqual(resp_corrupt.status_code, 400)
        self.assertIn("CORRUPT_IMAGE", resp_corrupt.json()["detail"])

    def test_08_blurry_or_flat_unsuitable_image_flagged_cleanly(self):
        # Flat uniform black/gray image
        flat = Image.new("L", (400, 400), color=20)
        buf_flat = io.BytesIO()
        flat.save(buf_flat, format="PNG")
        r_flat = self.client.post(
            "/api/analyze-scan-image",
            data={"language": "English", "mode": "local"},
            files={"file": ("blank_frame.png", buf_flat.getvalue(), "image/png")},
        )
        self.assertEqual(r_flat.status_code, 200)
        b_flat = r_flat.json()
        self.assertEqual(b_flat["input_classification"], "unsuitable_or_unreadable")
        self.assertEqual(b_flat["interpretation_status"], "unreadable_or_unsuitable")
        self.assertFalse(b_flat["is_diagnostic_interpretation_performed"])

        # Heavily blurred image
        sharp_img = Image.open(io.BytesIO(_make_synthetic_scan_png(kind="xray")))
        blurry_img = sharp_img.filter(ImageFilter.GaussianBlur(radius=22))
        buf_blur = io.BytesIO()
        blurry_img.save(buf_blur, format="PNG")
        r_blur = self.client.post(
            "/api/analyze-scan-image",
            data={"language": "English", "mode": "local"},
            files={"file": ("blurry_scan.png", buf_blur.getvalue(), "image/png")},
        )
        self.assertEqual(r_blur.status_code, 200)
        b_blur = r_blur.json()
        self.assertEqual(b_blur["input_classification"], "unsuitable_or_unreadable")
        self.assertIn("blur", b_blur["limitation_reason"].lower())

    def test_09_image_without_anatomical_information_does_not_guess_region(self):
        neutral_bytes = _make_synthetic_scan_png(kind="unknown")
        resp = self.client.post(
            "/api/analyze-scan-image",
            data={"language": "English", "mode": "local"},
            files={"file": ("scan_001.png", neutral_bytes, "image/png")},
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["input_classification"], "medical_scan_image")
        self.assertIn("Not established", body["scan_metadata"]["body_region"])
        self.assertIn("Not Confirmed", body["scan_metadata"]["modality"])
        self.assertFalse(body["is_diagnostic_interpretation_performed"])

    def test_10_written_report_with_urgent_abnormal_incidental_and_normal_findings(self):
        narrative = (
            "EXAMINATION: CT CHEST AND UPPER ABDOMEN WITH CONTRAST\n"
            "CLINICAL INDICATION: Acute pleuritic chest pain.\n"
            "FINDINGS:\n"
            "Right-sided pneumothorax measuring 3 cm at the apex. "
            "No acute rib fracture identified. "
            "Simple hepatic cyst in segment IV measuring 1.2 cm. "
            "Mild basal consolidation in the right lower lobe.\n"
            "IMPRESSION: Moderate right-sided pneumothorax requiring urgent attention; right lower lobe consolidation."
        )
        resp = self.client.post(
            "/api/analyze-scan",
            json={"report_text": narrative, "language": "English", "mode": "local"},
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["input_classification"], "written_radiology_report")
        self.assertTrue(body["triage"]["is_emergency"])
        self.assertEqual(body["scan_metadata"]["modality"], "CT Scan (Computed Tomography)")
        cats = [f["category"] for f in body["findings_breakdown"]]
        self.assertIn("urgent", cats)
        self.assertIn("normal", cats)
        self.assertIn("incidental", cats)
        self.assertIn("abnormal", cats)


if __name__ == "__main__":
    unittest.main()
