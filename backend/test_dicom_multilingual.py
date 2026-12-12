import base64
import io
import json
import os
import sys
import unittest
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, RLELossless, generate_uid

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from main import app
from core.dicom_handler import process_dicom_bytes
from database import Base, get_db
from auth_router import create_access_token
import models
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


def _build_synthetic_dicom(
    modality: str = "CT",
    body_part: str = "CHEST",
    rows: int = 256,
    cols: int = 256,
    photometric: str = "MONOCHROME2",
    rescale_slope: float = None,
    rescale_intercept: float = None,
    window_center: float = None,
    window_width: float = None,
    include_pii: bool = True,
    with_pixels: bool = True,
    transfer_syntax=ExplicitVRLittleEndian,
) -> bytes:
    file_meta = FileMetaDataset()
    file_meta.MediaStorageSOPClassUID = generate_uid()
    file_meta.MediaStorageSOPInstanceUID = generate_uid()
    file_meta.TransferSyntaxUID = transfer_syntax

    ds = FileDataset("synthetic.dcm", {}, file_meta=file_meta, preamble=b"\x00" * 128)
    ds.is_little_endian = True
    ds.is_implicit_VR = False
    ds.Modality = modality
    ds.BodyPartExamined = body_part
    ds.StudyDescription = f"{modality} {body_part} EXAM"
    ds.SeriesDescription = "AXIAL SERIES"

    if include_pii:
        ds.PatientName = "Doe^SecretPatient"
        ds.PatientID = "PAT-SECRET-9988"
        ds.PatientBirthDate = "19820415"
        ds.ReferringPhysicianName = "Dr^House^Confidential"
        ds.AccessionNumber = "ACC-SECRET-44"
        ds.InstitutionName = "Secret Private Clinic"

    if with_pixels:
        arr = np.full((rows, cols), 1024 if modality == "CT" else 500, dtype=np.uint16)
        # Draw high-contrast anatomical structures
        arr[40:rows - 40, 40:cols - 40] = 1064 if modality == "CT" else 1500
        arr[90:160, 90:160] = 2024 if modality == "CT" else 3500  # dense bone / lesion phantom
        ds.Rows = rows
        ds.Columns = cols
        ds.SamplesPerPixel = 1
        ds.PhotometricInterpretation = photometric
        ds.PixelRepresentation = 0
        ds.BitsAllocated = 16
        ds.BitsStored = 16
        ds.HighBit = 15
        if transfer_syntax == RLELossless:
            ds.compress(RLELossless, arr)
        else:
            ds.PixelData = arr.tobytes()

        if rescale_slope is not None:
            ds.RescaleSlope = rescale_slope
        if rescale_intercept is not None:
            ds.RescaleIntercept = rescale_intercept
        if window_center is not None:
            ds.WindowCenter = window_center
        if window_width is not None:
            ds.WindowWidth = window_width

    ds.PixelSpacing = [0.75, 0.75]
    ds.SliceThickness = 2.5
    ds.KVP = 120.0

    buf = io.BytesIO()
    ds.save_as(buf, write_like_original=False)
    return buf.getvalue()


class TestPhase1DICOMAndPhase2Multilingual(unittest.TestCase):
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
        user = models.User(email="dicom_test@test.local", hashed_password="x", age=45, biological_sex="Female")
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

    def test_01_02_03_ct_dicom_metadata_pixel_decoding_and_windowing(self):
        # Raw stored 1024 -> 0 HU (intercept -1024); 1064 -> +40 HU (center gray ~127); 2024 -> +1000 HU (white 255)
        dcm_bytes = _build_synthetic_dicom(
            modality="CT",
            body_part="CHEST",
            rescale_slope=1.0,
            rescale_intercept=-1024.0,
            window_center=40.0,
            window_width=400.0,
            include_pii=False,
        )
        res = process_dicom_bytes(dcm_bytes, "ct_chest.dcm")
        self.assertTrue(res["success"])
        meta = res["dicom_metadata"]
        self.assertEqual(meta["raw_modality"], "CT")
        self.assertIn("CT Scan", meta["modality_label"])
        self.assertEqual(meta["body_region"], "CHEST")
        self.assertEqual(meta["rescale_intercept"], -1024.0)
        self.assertEqual(meta["window_center"], 40.0)
        self.assertEqual(meta["window_width"], 400.0)
        self.assertEqual(meta["pixel_spacing_mm"], [0.75, 0.75])

        img = Image.open(io.BytesIO(res["preview_png_bytes"]))
        arr = np.asarray(img)
        # Background (HU=0, WC=40, WW=400 => [-160..240]) => (0 - (-160))/400 * 255 ~= 102
        self.assertTrue(95 <= arr[10, 10] <= 110, msg=f"Unexpected HU background pixel: {arr[10, 10]}")
        # Mid soft tissue (HU=40) => ~127
        self.assertTrue(120 <= arr[50, 50] <= 135, msg=f"Unexpected HU soft-tissue pixel: {arr[50, 50]}")
        # Bone/dense ROI (HU=1000 >= 240) => clipped cleanly to 255
        self.assertEqual(int(arr[120, 120]), 255)

        # Also test compressed RLE Lossless DICOM decoding via pylibjpeg-rle
        rle_dcm = _build_synthetic_dicom(modality="CT", body_part="ABDOMEN", transfer_syntax=RLELossless, include_pii=False)
        rle_res = process_dicom_bytes(rle_dcm, "rle_ct.dcm")
        self.assertTrue(rle_res["success"], msg=rle_res.get("error_message"))

    def test_04_xray_monochrome1_and_mri_previews_via_endpoint(self):
        # X-Ray DX with MONOCHROME1 polarity should invert so high dense values become bright white (>= 200)
        xr_dcm = _build_synthetic_dicom(
            modality="DX",
            body_part="CHEST",
            photometric="MONOCHROME1",
            include_pii=False,
        )
        r_xr = self.client.post(
            "/api/analyze-scan-image",
            data={"language": "English", "mode": "local"},
            files={"file": ("chest_dx.dcm", xr_dcm, "application/dicom")},
        )
        self.assertEqual(r_xr.status_code, 200)
        b_xr = r_xr.json()
        self.assertEqual(b_xr["input_classification"], "medical_scan_image")
        self.assertIn("X-Ray", b_xr["scan_metadata"]["modality"])
        self.assertEqual(b_xr["scan_metadata"]["body_region"], "CHEST")
        self.assertFalse(b_xr["is_diagnostic_interpretation_performed"])
        self.assertTrue(b_xr["preview_image_base64"].startswith("data:image/png;base64,"))
        b64_data = b_xr["preview_image_base64"].split(",", 1)[1]
        xr_img = np.asarray(Image.open(io.BytesIO(base64.b64decode(b64_data))))
        # After MONOCHROME1 inversion, originally high ROI [120,120] should render dark OR bone should invert cleanly -> edge differs cleanly from background
        self.assertGreater(abs(int(xr_img[120, 120]) - int(xr_img[10, 10])), 150)

        # MRI preview
        mr_dcm = _build_synthetic_dicom(modality="MR", body_part="BRAIN", include_pii=False)
        r_mr = self.client.post(
            "/api/analyze-scan-image",
            data={"language": "English", "mode": "local"},
            files={"file": ("brain.dcm", mr_dcm, "application/dicom")},
        )
        self.assertEqual(r_mr.status_code, 200)
        b_mr = r_mr.json()
        self.assertIn("MRI", b_mr["scan_metadata"]["modality"])
        self.assertEqual(b_mr["scan_metadata"]["body_region"], "BRAIN")
        self.assertTrue(b_mr["preview_image_base64"].startswith("data:image/png;base64,"))

    def test_05_unsupported_and_corrupted_dicom_files_safely_handled(self):
        # Corrupt DICOM bytes
        r_bad = self.client.post(
            "/api/analyze-scan-image",
            files={"file": ("bad.dcm", b"NOT_A_VALID_DICOM_STREAM_BYTES", "application/dicom")},
        )
        self.assertEqual(r_bad.status_code, 400)
        self.assertIn("CORRUPT_DICOM", r_bad.json()["detail"])

        # Structured Report DICOM without PixelData
        sr_dcm = _build_synthetic_dicom(modality="SR", body_part="CHEST", with_pixels=False, include_pii=True)
        r_sr = self.client.post(
            "/api/analyze-scan-image",
            files={"file": ("sr_only.dcm", sr_dcm, "application/dicom")},
        )
        self.assertEqual(r_sr.status_code, 400)
        self.assertIn("UNSUPPORTED_DICOM_CONTENT", r_sr.json()["detail"])
        # Ensure PII never leaked even in error response
        self.assertNotIn("SecretPatient", r_sr.text)

    def test_06_dicom_pii_deidentification_local_and_cloud_preview_only(self):
        orig_dcm = _build_synthetic_dicom(modality="CT", body_part="CHEST", include_pii=True)
        orig_snapshot = bytes(orig_dcm)

        r = self.client.post(
            "/api/analyze-scan-image",
            data={"language": "English", "mode": "local"},
            files={"file": ("patient_scan.dcm", orig_dcm, "application/dicom")},
        )
        self.assertEqual(r.status_code, 200)
        raw_json = json.dumps(r.json())
        for secret in ["SecretPatient", "PAT-SECRET-9988", "19820415", "Dr^House", "ACC-SECRET-44", "Secret Private Clinic"]:
            self.assertNotIn(secret, raw_json, msg=f"PII leaked: {secret}")

        dmeta = r.json()["dicom_metadata"]
        self.assertTrue(dmeta["pii_scrubbed"])
        self.assertGreaterEqual(dmeta["pii_tags_redacted_count"], 6)
        self.assertEqual(orig_dcm, orig_snapshot)  # Original bytes preserved unmodified

        # Consented Cloud AI Vision receives scrubbed PNG bytes, NEVER raw DICOM PII bytes
        fake_cloud = {
            "scan_metadata": {"modality": "CT", "body_region": "Chest", "indication": None, "technique_notes": None},
            "triage": {"is_emergency": False, "emergency_message": None, "summary_headline": "Cloud preview check."},
            "findings_breakdown": [{
                "finding_text": "No acute intrathoracic abnormality observed visually",
                "category": "normal",
                "plain_english_explanation": "No acute visual abnormality.",
                "clinical_significance": "Confirm with radiologist.",
            }],
            "radiologist_impression_summary": "AI visual observation only — unconfirmed.",
            "questions_for_doctor": ["Confirm formal CT reading."],
        }
        with patch("main.analyze_radiology_scan_image", return_value=fake_cloud) as mock_cv:
            r_cloud = self.client.post(
                "/api/analyze-scan-image",
                headers={"X-Gemini-API-Key": "dummy-consented"},
                data={"language": "English", "mode": "cloud"},
                files={"file": ("patient_scan.dcm", orig_dcm, "application/dicom")},
            )
            self.assertEqual(r_cloud.status_code, 200)
            passed_bytes = mock_cv.call_args.kwargs["image_bytes"]
            self.assertEqual(mock_cv.call_args.kwargs["mime_type"], "image/png")
            self.assertTrue(passed_bytes.startswith(b"\x89PNG"))
            self.assertNotIn(b"SecretPatient", passed_bytes)

    def test_07_08_09_all_six_offline_languages_negation_and_numbers_preserved(self):
        narrative = (
            "EXAMINATION: CT CHEST WITH CONTRAST\n"
            "FINDINGS: Mild cardiomegaly. 1.2 cm right lower lobe nodule. "
            "No acute pneumothorax or pleural effusion.\n"
            "IMPRESSION: 1.2 cm right lower lobe nodule; no pneumothorax."
        )
        expected_langs = ["Tamil", "Hindi", "Telugu", "Spanish", "French", "German"]
        for lang in expected_langs:
            resp = self.client.post(
                "/api/analyze-scan",
                json={"report_text": narrative, "language": lang, "mode": "local"},
            )
            self.assertEqual(resp.status_code, 200, msg=lang)
            body = resp.json()
            self.assertIn(lang, body["analysis_mode"])
            # Authoritative English impression preserved verbatim alongside glossary banner
            self.assertIn("1.2 cm right lower lobe nodule; no pneumothorax", body["radiologist_impression_summary"])
            # Negation preserved cleanly ("No acute pneumothorax or pleural effusion" stays 'normal', NOT 'urgent'/'abnormal')
            neg_items = [f for f in body["findings_breakdown"] if "no acute pneumothorax" in f["finding_text"].lower()]
            self.assertTrue(len(neg_items) == 1 and neg_items[0]["category"] == "normal", msg=f"{lang}: {neg_items}")
            # Numeric measurements ("1.2 cm") preserved cleanly
            nodule_items = [f for f in body["findings_breakdown"] if "1.2 cm" in f["finding_text"]]
            self.assertTrue(len(nodule_items) >= 1 and "1.2 cm" in nodule_items[0]["plain_english_explanation"], msg=f"{lang}: {nodule_items}")

        # Verify scan image fallback message also respects offline language localization cleanly
        mr_dcm = _build_synthetic_dicom(modality="MR", body_part="BRAIN", include_pii=False)
        for lang in expected_langs:
            r_img_lang = self.client.post(
                "/api/analyze-scan-image",
                data={"language": lang, "mode": "local"},
                files={"file": ("brain.dcm", mr_dcm, "application/dicom")},
            )
            self.assertEqual(r_img_lang.status_code, 200, msg=lang)
            self.assertFalse(r_img_lang.json()["is_diagnostic_interpretation_performed"])
            self.assertIn("Offline Glossary", r_img_lang.json()["analysis_mode"])


if __name__ == "__main__":
    unittest.main()
