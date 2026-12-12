from fastapi import FastAPI, UploadFile, File, Depends, HTTPException, Form, Header, Request
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import jwt, JWTError
from sqlalchemy.orm import Session
from typing import List, Dict, Optional, Any, Tuple
import io
import os
import re
import json
import datetime
from dotenv import load_dotenv

# Load local environment variables from .env file
load_dotenv()

from pypdf import PdfReader
from PIL import Image, ImageEnhance, ImageFilter
import pytesseract

from database import get_db, engine, Base
import models
import schemas
from gemini_service import (
    extract_biomarkers_with_gemini, 
    analyze_holistic_risks, 
    analyze_radiology_scan,
    analyze_radiology_scan_image
)
from core import (
    extract_text_locally,
    get_ocr_engine_status,
    recover_missing_biomarkers_from_document,
    parse_medical_report_text,
    evaluate_reference_ranges,
    check_emergency_thresholds,
    evaluate_disease_risk_patterns,
    run_explainable_rule_engine,
    generate_patient_summary_local,
    compare_longitudinal_trends,
    build_patient_biomarker_trends,
    extract_patient_hints_from_text,
    evaluate_patient_assignment,
    analyze_radiology_locally,
    is_written_radiology_report,
    process_dicom_bytes,
    generate_local_chatbot_response
)
import chat_router
import auth_router

from auth_router import require_authenticated_user_id, SECRET_KEY, ALGORITHM

security = HTTPBearer(auto_error=False)

def get_current_user_id(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    db: Session = Depends(get_db),
) -> Optional[int]:
    """
    Dependency to decode JWT from Authorization header and verify active user ID.
    Returns None if missing, whitespace-padded, invalid, or expired.
    """
    raw_auth = request.headers.get("authorization", "")
    if not credentials or not credentials.credentials or not raw_auth.startswith("Bearer ") or raw_auth != f"Bearer {credentials.credentials.strip()}" or any(c.isspace() for c in credentials.credentials):
        return None
    token = credentials.credentials
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        uid = payload.get("user_id")
        if not uid or not isinstance(uid, int) or isinstance(uid, bool) or uid <= 0:
            return None
        user = db.query(models.User).filter(models.User.id == uid).first()
        return user.id if user else None
    except JWTError:
        return None


app = FastAPI(
    title="AI Lab Report Analyzer API",
    description="Backend API for parsing lab reports, mapping standard reference ranges, predicting disease risks, and generating empathetic simplified summaries.",
    version="1.3.0"
)

# Enable CORS for explicit trusted origins (avoids unsafe wildcard + credentials pairing)
_DEFAULT_CORS_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "https://kowshika-creator.github.io",
]
_cors_env = os.environ.get("CORS_ALLOW_ORIGINS", "")
_allowed_origins = [o.strip() for o in _cors_env.split(",") if o.strip() and o.strip() != "*"] or _DEFAULT_CORS_ORIGINS

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_origin_regex=r"^https://[a-z0-9-]+\.trycloudflare\.com$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    if request.url.path.startswith("/api/auth"):
        response.headers["Cache-Control"] = "no-store"
    return response

from starlette.middleware.sessions import SessionMiddleware
app.add_middleware(
    SessionMiddleware,
    secret_key="AXON_SESSION_SECRET_OAUTH_COOKIE_KEY"
)

# Register medical chatbot router
app.include_router(router=chat_router.router)

# Register user authentication router
app.include_router(router=auth_router.router)

# Safe SQLite table auto-migration (preserves all existing records intact)
try:
    from sqlalchemy import text
    with engine.connect() as conn:
        for col_name, col_type in [
            ("report_type", "VARCHAR DEFAULT 'lab'"),
            ("scan_data", "TEXT DEFAULT NULL"),
            ("patient_id", "INTEGER DEFAULT NULL"),
            ("patient_association_status", "VARCHAR DEFAULT 'unassigned_review_required'"),
            ("report_date", "DATETIME DEFAULT NULL"),
        ]:
            try:
                conn.execute(text(f"ALTER TABLE uploaded_reports ADD COLUMN {col_name} {col_type}"))
                conn.commit()
            except Exception:
                pass
        # Preserve any legacy rows without a patient_id strictly as unassigned_review_required (never merge blindly)
        try:
            conn.execute(
                text(
                    "UPDATE uploaded_reports SET patient_association_status = 'unassigned_review_required' "
                    "WHERE patient_id IS NULL AND (patient_association_status IS NULL OR patient_association_status = '')"
                )
            )
            conn.commit()
        except Exception:
            pass
except Exception as schema_err:
    print(f"Notice on schema sync: {schema_err}")


def _get_or_init_default_patient(db: Session, user_id: int) -> Optional[models.PatientProfile]:
    """Ensure the authenticated user has a selectable 'Self' patient profile without touching unassigned legacy reports."""
    existing = db.query(models.PatientProfile).filter(models.PatientProfile.user_id == user_id).order_by(models.PatientProfile.id.asc()).all()
    if existing:
        for p in existing:
            if p.is_default:
                return p
        return existing[0]
    user = db.query(models.User).filter(models.User.id == user_id).first()
    default_name = (user.full_name or "").strip() if user else ""
    if not default_name:
        default_name = "Self (Primary Profile)"
    patient = models.PatientProfile(
        user_id=user_id,
        display_name=default_name,
        relation_type="self",
        biological_sex=user.biological_sex if user else None,
        age=user.age if user else None,
        is_default=True,
    )
    db.add(patient)
    db.commit()
    db.refresh(patient)
    return patient


def _get_authorized_patient(db: Session, user_id: int, patient_id: int) -> models.PatientProfile:
    patient = db.query(models.PatientProfile).filter(
        models.PatientProfile.id == patient_id,
        models.PatientProfile.user_id == user_id,
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient profile not found or unauthorized.")
    return patient


def _serialize_uploaded_report(r: models.UploadedReport) -> Dict[str, Any]:
    normal_count = 0
    abnormal_count = 0
    metrics_list = []
    for m in r.metrics:
        status_lower = (m.status or "").lower()
        if status_lower in ["low", "high"]:
            abnormal_count += 1
        elif status_lower == "normal":
            normal_count += 1
        metrics_list.append({
            "biomarker_name": m.biomarker_name,
            "value": m.value,
            "unit": m.unit,
            "min_normal": m.min_normal,
            "max_normal": m.max_normal,
            "status": m.status,
            "confidence": m.confidence,
            "is_low_confidence": m.is_low_confidence,
            "is_critical": m.is_critical,
            "critical_reason": m.critical_reason,
            "description": m.description,
        })
    try:
        disease_risks = json.loads(r.disease_risks) if r.disease_risks else []
    except Exception:
        disease_risks = []
    eff_date = r.report_date or r.upload_date
    assoc_status = getattr(r, "patient_association_status", None) or (
        "confirmed" if r.patient_id is not None else "unassigned_review_required"
    )
    return {
        "id": f"report-{r.id}",
        "numeric_id": r.id,
        "patient_id": r.patient_id,
        "patient_association_status": assoc_status,
        "filename": r.filename,
        "date": eff_date.strftime("%Y-%m-%d"),
        "report_type": getattr(r, "report_type", "lab") or "lab",
        "scan_data": json.loads(r.scan_data) if getattr(r, "scan_data", None) else None,
        "normal_count": normal_count,
        "abnormal_count": abnormal_count,
        "disease_risks": disease_risks,
        "patient_summary": r.patient_summary,
        "metrics": metrics_list,
    }

def extract_text_from_pdf(pdf_bytes: bytes) -> str:
    """
    Service Function 1: File Text Extraction
    Reads the incoming PDF file bytes and extracts its raw text content.
    """
    try:
        pdf_file = io.BytesIO(pdf_bytes)
        reader = PdfReader(pdf_file)
        full_text = ""
        for page in reader.pages:
            text = page.extract_text()
            if text:
                full_text += text + "\n"
        return full_text
    except Exception as e:
        raise ValueError(f"Failed to extract text from PDF: {str(e)}")

def get_mock_image_text() -> str:
    """
    Returns a standard regex-compatible medical lab report raw text mockup
    if both local OCR and Gemini Vision fallbacks fail.
    """
    return (
        "==================================================\n"
        "AXON CLINICAL LABORATORY REPORT\n"
        "==================================================\n"
        "Patient Name: John Doe\n"
        "Date of Analysis: 2026-05-31\n"
        "Session: Standard Morning Fasting\n"
        "==================================================\n"
        "BIOMARKER            VALUE      UNIT\n"
        "Hemoglobin:          10.5       g/dL\n"
        "WBC:                 7.5        10^3/uL\n"
        "Platelets:           280.0      10^3/uL\n"
        "HbA1c:               5.8        %\n"
        "Fasting:             145.0      mg/dL\n"
        "Total Cholesterol:   260.0      mg/dL\n"
        "HDL:                 35.0       mg/dL\n"
        "LDL:                 155.0      mg/dL\n"
        "Triglycerides:       185.0      mg/dL\n"
        "Creatinine:          0.85       mg/dL\n"
        "TSH:                 6.2        uIU/mL\n"
        "Free T4:             1.1        ng/dL\n"
    )

def preprocess_image(image_bytes: bytes) -> Image.Image:
    """
    Preprocesses the incoming raw image bytes (grayscale, contrast, sharpening)
    to optimize OCR legibility.
    """
    try:
        image = Image.open(io.BytesIO(image_bytes))
        # 1. Convert to grayscale
        image = image.convert("L")
        # 2. Amplify contrast
        enhancer = ImageEnhance.Contrast(image)
        image = enhancer.enhance(2.0)
        # 3. Apply edge-sharpening filter
        image = image.filter(ImageFilter.SHARPEN)
        return image
    except Exception as e:
        raise ValueError(f"Failed to preprocess image: {str(e)}")

def validate_extracted_text(text: str):
    """
    Validates that the extracted text looks like a medical lab report.
    Checks for presence of basic medical/lab keywords.
    """
    text_lower = text.lower().strip()
    
    # 1. Check length
    if len(text_lower) < 15:
        raise ValueError(
            "The document contains no readable text. Please ensure you upload "
            "a clear, well-lit medical lab report."
        )
        
    # 2. Check for common medical report keywords
    keywords = [
        "hemoglobin", "wbc", "rbc", "platelet", "cholesterol", "glucose", "hba1c", 
        "tsh", "creatinine", "urea", "bilirubin", "alt", "ast", "report", "patient", 
        "reference", "interval", "range", "result", "value", "unit", "specimen", 
        "blood", "serum", "clinical", "laboratory", "analysis", "test"
    ]
    
    # Check if this is an imaging / radiology scan report uploaded to the lab page
    scan_indicators = [
        "mri", "magnetic resonance", "ct scan", "computed tomography", "x-ray", 
        "radiograph", "ultrasound", "sonography", "mammogram", "pet scan", 
        "radiologist", "axial t1", "axial t2", "sagittal", "conus medullaris", 
        "disc bulge", "disc protrusion", "findings:", "impression:"
    ]
    scan_matches = sum(1 for s in scan_indicators if s in text_lower)
    specific_biomarkers = sum(1 for b in ["hemoglobin", "wbc", "rbc", "platelet", "cholesterol", "glucose", "hba1c", "creatinine", "bilirubin", "alt", "ast", "tsh", "urea"] if b in text_lower)

    if scan_matches >= 2 and specific_biomarkers == 0:
        raise ValueError(
            "MISMATCH_SCAN_REPORT: This document appears to be a radiology/imaging scan report (e.g., MRI, CT, X-Ray, Ultrasound). "
            "Please switch to the Scan Reports page for specialized findings and radiologist impression analysis."
        )
    
    # Count how many keywords are present
    match_count = sum(1 for kw in keywords if kw in text_lower)
    
    # If the text has absolutely no medical context keywords, reject it.
    if match_count == 0:
        raise ValueError(
            "No clinical biomarkers or readable medical terms detected in the document. "
            "Please upload a valid laboratory report."
        )

def sanitize_patient_text(text: str) -> str:
    """
    Scrubs Personally Identifiable Information (PII) such as SSNs, Aadhaar numbers,
    phone numbers, email addresses, and patient name lines before DB persistence.
    """
    import re
    text = re.sub(r'\b\d{3}-\d{2}-\d{4}\b', '[SCRUBBED_SSN]', text)
    text = re.sub(r'\b\d{4}-\d{4}-\d{4}\b', '[SCRUBBED_AADHAAR]', text)
    text = re.sub(r'(?:\+91\s*)?\b[6-9]\d{9}\b', '[SCRUBBED_PHONE]', text)
    text = re.sub(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b', '[SCRUBBED_EMAIL]', text)
    text = re.sub(r'(?:Patient Name|Patient|Name|Mr\.|Ms\.|Mrs\.)\s*(?::\s*)?[A-Za-z\s]+', '[DE-IDENTIFIED]', text, flags=re.IGNORECASE)
    return text

def extract_text_from_image(image_bytes: bytes, api_key: Optional[str] = None) -> Tuple[str, bool]:
    """
    Service Function: Image OCR Text Extraction
    1. Preprocesses image for better text clarity.
    2. Runs local Tesseract OCR engine (pytesseract).
    3. Falls back gracefully to local EasyOCR local parsing.
    4. Falls back gracefully to native Gemini multimodal vision or local mock text on failure.
    Returns a tuple: (extracted_text, is_mock_fallback)
    """
    candidates = []
    validation_errors = []

    # 1. Try pytesseract
    try:
        processed_image = preprocess_image(image_bytes)
        text = pytesseract.image_to_string(processed_image)
        if text and text.strip():
            print("Successfully extracted text using local pytesseract OCR.")
            try:
                validate_extracted_text(text)
                return text, False
            except ValueError as ve:
                candidates.append(text)
                validation_errors.append(str(ve))
        else:
            validation_errors.append("pytesseract returned empty output.")
    except Exception as e:
        print(f"Local OCR failed or Tesseract is not installed: {str(e)}.")
        validation_errors.append(f"pytesseract execution error: {str(e)}")

    # 2. Try EasyOCR
    try:
        print("Attempting local EasyOCR parsing...")
        import easyocr
        import numpy as np
        
        processed_image = preprocess_image(image_bytes)
        img_np = np.array(processed_image)
        
        reader = easyocr.Reader(['en'], gpu=False, verbose=False)
        results = reader.readtext(img_np)
        
        easy_text = "\n".join([r[1] for r in results])
        if easy_text and easy_text.strip():
            print("Successfully extracted text using local EasyOCR!")
            try:
                validate_extracted_text(easy_text)
                return easy_text, False
            except ValueError as ve:
                candidates.append(easy_text)
                validation_errors.append(str(ve))
        else:
            validation_errors.append("EasyOCR returned empty output.")
    except Exception as easy_err:
        print(f"Local EasyOCR failed: {str(easy_err)}")
        validation_errors.append(f"EasyOCR execution error: {str(easy_err)}")

    # 3. Try Gemini Multimodal Vision
    api_key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if api_key:
        print("Falling back to Gemini multimodal vision OCR...")
        try:
            from gemini_service import generate_gemini_content
            image = Image.open(io.BytesIO(image_bytes))
            prompt_str = (
                "You are an expert clinical transcriber. Transcribe all text, numbers, and biomarkers from this medical laboratory report image exactly as they appear. "
                "CRITICAL: If the image is not a medical report (e.g. if it is a face, scenery, an object, a person, or does not contain clinical metrics), you MUST reply with exactly: 'ERROR: NOT_A_MEDICAL_REPORT'"
            )
            response = generate_gemini_content(api_key, [prompt_str, image])
            if response.text and response.text.strip():
                text = response.text
                if "NOT_A_MEDICAL_REPORT" in text:
                    raise ValueError("The uploaded image does not appear to be a medical laboratory report. Please ensure the document is aligned and contains medical values.")
                
                try:
                    validate_extracted_text(text)
                    return text, False
                except ValueError as ve:
                    candidates.append(text)
                    validation_errors.append(str(ve))
        except ValueError as ve:
            raise ve
        except Exception as gemini_err:
            print(f"Gemini vision OCR fallback failed: {str(gemini_err)}")
            validation_errors.append(f"Gemini Vision execution error: {str(gemini_err)}")

    # Check validation failures
    raise ValueError("No readable clinical text could be extracted from this image. Please upload a clear medical report.")

def compare_biomarkers_with_db(biomarkers: Dict[str, Dict], db: Session) -> List[schemas.MetricAnalysis]:
    """
    Service Function 3: Database Comparison
    Queries the SQLite reference database for each biomarker extracted,
    tags each value as 'Low', 'Normal', or 'High' prioritizing dynamic reference intervals if present.
    """
    from gemini_service import parse_reference_interval
    
    db_ranges = db.query(models.ReferenceRange).all()
    analyzed_metrics = []
    
    for key, item in biomarkers.items():
        if isinstance(item, dict):
            val = item.get("value")
            ref_interval = item.get("reference_interval")
            unit_override = item.get("unit")
            confidence = item.get("confidence", 0.95)
        else:
            val = float(item) if item is not None else 0.0
            ref_interval = None
            unit_override = None
            confidence = 0.95

        if confidence is None:
            confidence = 0.95
            
        is_low_conf = confidence < 0.80
        
        # Find matching standard range by biomarker_name or alias
        matched_range = None
        for db_range in db_ranges:
            aliases = [a.strip().lower() for a in (db_range.alias_names or "").split(",") if a.strip()]
            if (db_range.biomarker_name.lower() == key.lower() or 
                    key.lower() in aliases):
                matched_range = db_range
                break
                
        # 1. Parse dynamic reference range if available
        dyn_min, dyn_max = None, None
        is_dynamic = False
        if ref_interval:
            dyn_min, dyn_max = parse_reference_interval(ref_interval)
            if dyn_min is not None or dyn_max is not None:
                is_dynamic = True
                
        # 2. Determine units
        unit = unit_override if unit_override else (matched_range.unit if matched_range else "units")
        
        # 3. Determine description
        if matched_range:
            description = matched_range.description
            if is_dynamic:
                description = f"[Dynamic Ref Interval] Evaluated using report bounds ({ref_interval}). {description}"
        else:
            description = f"Biomarker analyzed using standard clinical reference guidelines ({ref_interval})."
            
        # 4. Perform evaluation
        if is_dynamic:
            # Fallback for open-ended boundaries
            min_bound = dyn_min if dyn_min is not None else (matched_range.min_normal if matched_range else 0.0)
            max_bound = dyn_max if dyn_max is not None else (matched_range.max_normal if matched_range else 99999.0)
        else:
            min_bound = matched_range.min_normal if matched_range else 0.0
            max_bound = matched_range.max_normal if matched_range else 0.0
            
        if matched_range or is_dynamic:
            if val < min_bound:
                status = "Low"
            elif val > max_bound:
                status = "High"
            else:
                status = "Normal"
        else:
            status = "Normal"
            
        # Standardize biomarker name to database name if matched
        biomarker_name = matched_range.biomarker_name if matched_range else key
        
        # 5. Critical Emergency Red Flag Panic Threshold Checks
        is_critical = False
        critical_reason = None
        bio_lower = biomarker_name.lower()
        
        if bio_lower in ["platelets", "plt", "platelet"]:
            if val < 20.0:  # < 20,000 / uL
                is_critical = True
                critical_reason = f"CRITICAL BLEEDING RISK: Platelet count ({val} 10^3/uL) is below emergency threshold (< 20.0 10^3/uL)."
        elif bio_lower in ["hemoglobin", "hb", "hgb"]:
            if val < 6.5:   # < 6.5 g/dL
                is_critical = True
                critical_reason = f"CRITICAL ANEMIA EMERGENCY: Hemoglobin ({val} g/dL) is below life-safety threshold (< 6.5 g/dL)."
        elif bio_lower in ["fasting", "fasting glucose", "glucose", "fbs"]:
            if val > 300.0:
                is_critical = True
                critical_reason = f"CRITICAL HYPERGLYCEMIA ALERT: Fasting Glucose ({val} mg/dL) exceeds emergency limit (> 300 mg/dL)."
            elif val < 40.0:
                is_critical = True
                critical_reason = f"CRITICAL HYPOGLYCEMIA ALERT: Fasting Glucose ({val} mg/dL) is below emergency limit (< 40 mg/dL)."
        elif bio_lower in ["potassium", "k+"]:
            if val < 2.5:
                is_critical = True
                critical_reason = f"CRITICAL HYPOKALEMIA ALERT: Serum Potassium ({val} mEq/L) is below cardiac safety threshold (< 2.5 mEq/L)."
            elif val > 6.5:
                is_critical = True
                critical_reason = f"CRITICAL HYPERKALEMIA ALERT: Serum Potassium ({val} mEq/L) exceeds cardiac safety threshold (> 6.5 mEq/L)."
        elif bio_lower in ["creatinine", "cre"]:
            if val > 5.0:
                is_critical = True
                critical_reason = f"CRITICAL RENAL CRISIS ALERT: Serum Creatinine ({val} mg/dL) exceeds acute renal safety limit (> 5.0 mg/dL)."
        elif bio_lower in ["alt", "sgpt", "ast", "sgot"]:
            if val > 1000.0:
                is_critical = True
                critical_reason = f"CRITICAL HEPATIC INJURY ALERT: Liver enzyme {biomarker_name} ({val} U/L) exceeds acute injury limit (> 1000 U/L)."
        elif bio_lower in ["tsh"]:
            if val > 50.0:
                is_critical = True
                critical_reason = f"CRITICAL THYROID CRISIS: TSH ({val} uIU/mL) indicates severe endocrine crisis (> 50 uIU/mL)."
        
        analyzed_metrics.append(
            schemas.MetricAnalysis(
                biomarker_name=biomarker_name,
                value=val,
                unit=unit,
                min_normal=min_bound if min_bound != float('inf') else 99999.0,
                max_normal=max_bound if max_bound != float('inf') else 99999.0,
                status=status,
                confidence=round(float(confidence), 2),
                is_low_confidence=is_low_conf,
                is_critical=is_critical,
                critical_reason=critical_reason,
                description=description
            )
        )
            
    return analyzed_metrics


@app.get("/")
def read_root():
    return {"message": "Welcome to the AI Lab Report Analyzer API", "status": "running"}

@app.get("/api/v1/ranges", response_model=List[schemas.ReferenceRangeResponse])
def get_reference_ranges(db: Session = Depends(get_db)):
    """
    Fetch all standard clinical reference ranges from the SQLite database.
    """
    ranges = db.query(models.ReferenceRange).all()
    return ranges

@app.get("/api/system/ocr-status")
def get_system_ocr_status():
    """
    Returns the real-time operational status of offline OCR engines (Tesseract, EasyOCR).
    Allows frontend and test harnesses to accurately reflect offline OCR availability.
    """
    return get_ocr_engine_status()

MAX_FILE_SIZE_BYTES = 25 * 1024 * 1024  # 25 MB max upload
SUPPORTED_EXTENSIONS = ('.pdf', '.jpg', '.jpeg', '.png', '.webp', '.bmp', '.tiff', '.txt')

@app.post("/api/analyze-report", response_model=schemas.AnalysisResponse)
async def analyze_report_v2(
    file: UploadFile = File(...),
    language: str = Form("English"),
    mode: str = Form("local"),
    patient_id: Optional[int] = Form(None),
    confirm_patient: bool = Form(False),
    x_gemini_api_key: Optional[str] = Header(None),
    db: Session = Depends(get_db),
    user_id: int = Depends(require_authenticated_user_id)
):
    """
    AXON Local-First Report Processing Pipeline:
    1. Validate file format and size limits.
    2. Extract raw text locally (PyPDF, Tesseract, EasyOCR, or Local Fallback).
    3. Scrub PII automatically.
    4. Parse biomarkers deterministically via core.medical_parser.
    5. Match & evaluate reference bounds via core.reference_engine.
    6. Evaluate emergency panic thresholds via core.emergency_engine.
    7. Evaluate disease risk patterns via core.risk_engine.
    8. Evaluate explainable rules via core.rule_engine.
    9. Generate patient summary via core.patient_simplifier.
    10. Optionally enhance with Gemini if x_gemini_api_key is present and mode is 'cloud'.
    """
    filename = file.filename or "unknown_report"
    filename_lower = filename.lower()
    ext = os.path.splitext(filename_lower)[1]

    # File Format Validation
    if ext not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"UNSUPPORTED_FORMAT: Unsupported file format '{ext or filename}'. AXON supports PDF documents (.pdf), laboratory report images (.png, .jpg, .jpeg, .webp), and plain text reports (.txt)."
        )

    is_pdf = ext == '.pdf'
    is_image = ext in ('.jpg', '.jpeg', '.png', '.webp', '.bmp', '.tiff')
        
    try:
        contents = await file.read()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"UPLOAD_FAILURE: Failed to read uploaded file: {str(e)}")

    # File Size Validation
    if len(contents) == 0:
        raise HTTPException(
            status_code=400,
            detail="EMPTY_FILE: The uploaded file is empty (0 bytes). Please upload a valid laboratory report."
        )

    if len(contents) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"FILE_TOO_LARGE: The uploaded file ({len(contents) // (1024 * 1024)} MB) exceeds the 25 MB size limit."
        )

    # 1. Local Extraction
    extraction = extract_text_locally(
        file_bytes=contents, 
        is_pdf=is_pdf, 
        is_image=is_image
    )
    raw_text, ocr_engine_used, is_mock_fallback = extraction[:3]
    error_code = getattr(extraction, "error_code", None)

    # If local OCR returned an error or empty text, check if Cloud AI mode can rescue it
    has_cloud_key = bool(x_gemini_api_key or os.environ.get("GEMINI_API_KEY"))
    if (not raw_text or not raw_text.strip()) and mode == "cloud" and has_cloud_key:
        try:
            cloud_key = x_gemini_api_key or os.environ.get("GEMINI_API_KEY")
            raw_text, is_mock_fallback = extract_text_from_image(image_bytes=contents, api_key=cloud_key)
            ocr_engine_used = "Gemini Multimodal Vision AI"
            error_code = None
        except Exception as gemini_err:
            error_code = f"CLOUD_VISION_FAILED: {str(gemini_err)}"

    # Specific Error Differentiation
    if not raw_text or not raw_text.strip():
        if error_code == "SCANNED_PDF_REQUIRES_OCR":
            raise HTTPException(
                status_code=422,
                detail="SCANNED_PDF_REQUIRES_OCR: The uploaded PDF is a scanned document containing only images with no selectable digital text layer. Offline optical character recognition requires Tesseract OCR (tesseract.exe) to be installed on this system. To analyze this report, please provide a searchable PDF or switch to Cloud AI mode."
            )
        elif error_code == "OCR_ENGINE_UNAVAILABLE":
            raise HTTPException(
                status_code=422,
                detail="OCR_ENGINE_UNAVAILABLE: Optical Character Recognition (OCR) is required for image files (.png, .jpg), but neither Tesseract OCR (tesseract.exe) nor EasyOCR is installed on this system. To analyze image reports offline, please install Tesseract OCR and add it to your PATH, or switch to Cloud AI mode."
            )
        elif error_code == "EMPTY_PDF":
            raise HTTPException(
                status_code=422,
                detail="EMPTY_PDF: The uploaded PDF contains no text pages or document images."
            )
        elif error_code == "CORRUPT_FILE":
            raise HTTPException(
                status_code=422,
                detail="CORRUPT_FILE: The uploaded document appears to be corrupted or could not be decoded. Please verify the file is intact."
            )
        elif error_code == "OCR_NO_TEXT":
            raise HTTPException(
                status_code=422,
                detail="OCR_NO_TEXT: The OCR engine ran on the document but could not detect readable characters. Please ensure the document is clear, well-lit, and contains printed laboratory test results."
            )
        else:
            raise HTTPException(
                status_code=422,
                detail="NO_READABLE_TEXT: No readable clinical text could be extracted from the uploaded document. Please ensure the document is clear, well-lit, and contains printed laboratory test results."
            )

    # 2. Extract patient identity hints in memory BEFORE scrubbing PII (never logged)
    patient_hints = extract_patient_hints_from_text(raw_text)

    # PII De-identification
    from anonymizer import anonymize_text
    raw_text = anonymize_text(raw_text)

    # Check if a radiology scan report was uploaded on the lab report page
    text_lower = raw_text.lower()
    scan_indicators = [
        "mri", "magnetic resonance", "ct scan", "computed tomography", "x-ray", 
        "radiograph", "ultrasound", "sonography", "mammogram", "pet scan", 
        "radiologist", "axial t1", "axial t2", "sagittal", "conus medullaris", 
        "disc bulge", "disc protrusion"
    ]
    scan_hits = sum(1 for s in scan_indicators if s in text_lower)
    lab_hits = sum(1 for b in ["hemoglobin", "wbc", "rbc", "platelet", "cholesterol", "glucose", "hba1c", "creatinine", "bilirubin", "alt", "ast", "tsh", "urea"] if b in text_lower)
    if scan_hits >= 2 and lab_hits == 0:
        raise HTTPException(
            status_code=400,
            detail="MISMATCH_SCAN_REPORT: This document appears to be a radiology/imaging scan report (e.g., MRI, CT, X-Ray, Ultrasound). Please switch to the Scan Reports page for specialized findings and radiologist impression analysis."
        )

    # 3. Local Deterministic Medical Parser
    extracted_biomarkers = parse_medical_report_text(raw_text)

    # 3B. Targeted Recovery Pass for Unparseable / Pen-Marked / Bordered Biomarkers
    if extracted_biomarkers and ocr_engine_used in ("Tesseract Local OCR", "EasyOCR Local Engine"):
        has_missing_vals = any(v.get("value") is None for v in extracted_biomarkers.values())
        if has_missing_vals or len(extracted_biomarkers) < 13:
            extracted_biomarkers, _recovery_notes = recover_missing_biomarkers_from_document(
                file_bytes=contents,
                is_pdf=is_pdf,
                is_image=is_image,
                extracted_biomarkers=extracted_biomarkers,
            )

    # Optional Gemini cloud AI enhancement
    analysis_mode = "local"
    engine_info = f"AXON Explainable Clinical Engine (Local - {ocr_engine_used})"

    if (x_gemini_api_key or os.environ.get("GEMINI_API_KEY")) and mode == "cloud":
        try:
            cloud_key = x_gemini_api_key or os.environ.get("GEMINI_API_KEY")
            cloud_biomarkers = extract_biomarkers_with_gemini(raw_text, api_key=cloud_key)
            if cloud_biomarkers:
                for k, v in cloud_biomarkers.items():
                    if k not in extracted_biomarkers:
                        extracted_biomarkers[k] = v
                analysis_mode = "cloud_enhanced"
                engine_info = "AXON Hybrid Engine (Local Rules + Gemini Cloud AI)"
        except Exception as e:
            print(f"Optional Cloud AI enhancement skipped: {e}")

    # Priority 1: Reject unparseable reports - NEVER inject mock laboratory results!
    if not extracted_biomarkers:
        raise HTTPException(
            status_code=422,
            detail="PARSER_NO_BIOMARKERS: No clinical laboratory biomarkers could be safely identified or extracted from this document. Please ensure the uploaded file contains recognizable laboratory test names and numeric values."
        )

    # 4. Local Reference Range Engine (use selected patient's demographics if present)
    user_sex = None
    user_age = None
    selected_patient = None
    user_patients: List[models.PatientProfile] = []
    if user_id:
        try:
            user_patients = db.query(models.PatientProfile).filter(
                models.PatientProfile.user_id == user_id
            ).order_by(models.PatientProfile.id.asc()).all()
            if patient_id is not None:
                selected_patient = _get_authorized_patient(db, user_id, patient_id)
            elif user_patients:
                selected_patient = next((p for p in user_patients if p.is_default), user_patients[0])

            if selected_patient is not None:
                user_sex = selected_patient.biological_sex
                user_age = selected_patient.age
            else:
                user_record = db.query(models.User).filter(models.User.id == user_id).first()
                if user_record:
                    user_sex = user_record.biological_sex
                    user_age = user_record.age
        except HTTPException:
            raise
        except Exception:
            pass

    if not user_sex and patient_hints.get("detected_sex"):
        user_sex = patient_hints["detected_sex"]
    if user_age is None and patient_hints.get("detected_age") is not None:
        user_age = patient_hints["detected_age"]

    metrics_dicts = evaluate_reference_ranges(extracted_biomarkers, db, biological_sex=user_sex, age=user_age)

    # 5. Local Emergency Panic Threshold Engine
    metrics_dicts, critical_alerts = check_emergency_thresholds(metrics_dicts)

    # 6. Local Disease Risk Pattern Engine
    disease_risks = evaluate_disease_risk_patterns(metrics_dicts)

    # 7. AXON Explainable Clinical Rule Engine
    explainable_rules = run_explainable_rule_engine(metrics_dicts)

    # 8. Local Patient Simplifier Engine
    patient_summary = generate_patient_summary_local(metrics_dicts, language)

    # Convert metrics_dicts to Pydantic MetricAnalysis schemas
    analyzed_metrics = [schemas.MetricAnalysis(**m) for m in metrics_dicts]

    saved_report_id: Optional[str] = None
    saved_patient_id: Optional[int] = None
    assoc_status: Optional[str] = None
    requires_confirmation = False
    confirmation_reason: Optional[str] = None
    saved_to_history = False

    # Save report to DB ONLY when authenticated AND patient ownership is verified/confirmed
    if user_id:
        assignment_decision = evaluate_patient_assignment(
            hints=patient_hints,
            selected_patient=selected_patient,
            user_patients=user_patients,
            explicit_confirm=bool(confirm_patient),
        )
        if assignment_decision["can_auto_save"] and selected_patient is not None:
            try:
                parsed_rdate = None
                if patient_hints.get("detected_report_date"):
                    try:
                        parsed_rdate = datetime.datetime.strptime(patient_hints["detected_report_date"], "%Y-%m-%d")
                    except ValueError:
                        parsed_rdate = None
                db_report = models.UploadedReport(
                    user_id=user_id,
                    patient_id=selected_patient.id,
                    patient_association_status="confirmed",
                    filename=file.filename,
                    report_date=parsed_rdate,
                    patient_summary=patient_summary,
                    disease_risks=json.dumps(disease_risks),
                    language=language,
                )
                db.add(db_report)
                db.commit()
                db.refresh(db_report)

                for m in analyzed_metrics:
                    db_metric = models.ReportMetric(
                        report_id=db_report.id,
                        biomarker_name=m.biomarker_name,
                        value=m.value,
                        unit=m.unit,
                        min_normal=m.min_normal,
                        max_normal=m.max_normal,
                        status=m.status,
                        confidence=m.confidence,
                        is_low_confidence=m.is_low_confidence,
                        is_critical=m.is_critical,
                        critical_reason=m.critical_reason,
                        description=m.description,
                    )
                    db.add(db_metric)
                db.commit()
                saved_report_id = f"report-{db_report.id}"
                saved_patient_id = selected_patient.id
                assoc_status = "confirmed"
                saved_to_history = True
            except Exception as db_err:
                db.rollback()
                print(f"Notice: Failed to save report to database: {db_err}")
        else:
            requires_confirmation = True
            confirmation_reason = assignment_decision.get("reason")
            assoc_status = assignment_decision.get("status")

    return schemas.AnalysisResponse(
        filename=file.filename,
        status="success",
        metrics=analyzed_metrics,
        disease_risks=disease_risks,
        has_critical_alert=len(critical_alerts) > 0,
        critical_alerts=critical_alerts,
        patient_summary=patient_summary,
        language=language,
        analysis_mode=analysis_mode,
        engine_info=engine_info,
        explainable_rules=[schemas.ExplainableRuleResult(**r) for r in explainable_rules],
        is_mock_fallback=is_mock_fallback,
        report_id=saved_report_id,
        patient_id=saved_patient_id,
        patient_association_status=assoc_status,
        requires_patient_confirmation=requires_confirmation,
        patient_confirmation_reason=confirmation_reason,
        detected_patient_hints=patient_hints if requires_confirmation else None,
        saved_to_history=saved_to_history,
    )

# Alias route to ensure frontend backward-compatibility
@app.post("/api/v1/analyze", response_model=schemas.AnalysisResponse)
async def analyze_report_v1(
    file: UploadFile = File(...),
    language: str = Form("English"),
    patient_id: Optional[int] = Form(None),
    confirm_patient: bool = Form(False),
    db: Session = Depends(get_db),
    user_id: int = Depends(require_authenticated_user_id)
):
    return await analyze_report_v2(
        file=file,
        language=language,
        patient_id=patient_id,
        confirm_patient=confirm_patient,
        db=db,
        user_id=user_id,
    )

class ScanTextRequest(schemas.BaseModel):
    report_text: str
    language: Optional[str] = "English"
    mode: Optional[str] = "local"

SCAN_SUPPORTED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff"}
SCAN_SUPPORTED_EXTENSIONS = {".pdf", ".dcm"} | SCAN_SUPPORTED_IMAGE_EXTENSIONS

@app.post("/api/analyze-scan", response_model=schemas.ScanReportAnalysis)
async def analyze_radiology_scan_endpoint(
    request: ScanTextRequest,
    x_gemini_api_key: Optional[str] = Header(None, alias="X-Gemini-API-Key"),
    db: Session = Depends(get_db),
    user_id: int = Depends(require_authenticated_user_id)
):
    if not request.report_text or not request.report_text.strip():
        raise HTTPException(status_code=400, detail="Report text cannot be empty.")

    text_lower = request.report_text.lower()
    lab_markers = ["hemoglobin", "platelet", "cholesterol", "glucose", "hba1c", "creatinine", "bilirubin", "alt", "ast", "wbc"]
    scan_markers = ["mri", "ct", "x-ray", "xray", "ultrasound", "scan", "radiology", "radiologist", "impression", "finding", "sagittal", "axial"]
    if sum(1 for m in lab_markers if m in text_lower) >= 2 and sum(1 for s in scan_markers if s in text_lower) == 0:
        raise HTTPException(
            status_code=400, 
            detail="MISMATCH_LAB_REPORT: This text appears to be a clinical laboratory report. Please switch to the Lab Reports page to analyze biomarker numerical ranges."
        )

    requested_mode = (request.mode or "local").strip().lower()
    api_key = x_gemini_api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    result_data = None

    # Only invoke Cloud AI when user explicitly consents to 'cloud' mode with a valid API key
    if requested_mode == "cloud" and api_key:
        try:
            result_data = analyze_radiology_scan(
                raw_text=request.report_text.strip(),
                language=request.language or "English",
                api_key=api_key
            )
            result_data["input_classification"] = "written_radiology_report"
            result_data["interpretation_status"] = "cloud_written_report_assisted"
            result_data["is_diagnostic_interpretation_performed"] = False
            result_data["analysis_scope"] = "Cloud AI translation and structured extraction of the written radiology report (not direct pixel diagnosis)."
            result_data["analysis_mode"] = "Cloud AI (Radiology Report)"
            result_data["extracted_report_text"] = request.report_text.strip()
        except Exception as e:
            print(f"Optional Cloud AI radiology scan analysis skipped: {e}")

    if not result_data:
        result_data = analyze_radiology_locally(
            report_text=request.report_text.strip(),
            language=request.language or "English"
        )

    # Convert to schema
    parsed_report = schemas.ScanReportAnalysis(**result_data)
    parsed_report.filename = "Radiology_Scan_Narrative.txt"
    parsed_report.upload_date = datetime.datetime.utcnow().strftime("%Y-%m-%d")

    # Persist if user logged in
    if user_id:
        try:
            db_report = models.UploadedReport(
                user_id=user_id,
                filename="Radiology_Scan_Narrative.txt",
                patient_summary=parsed_report.radiologist_impression_summary,
                disease_risks=json.dumps([]),
                language=request.language or "English",
                report_type="scan",
                scan_data=json.dumps(parsed_report.model_dump())
            )
            db.add(db_report)
            db.commit()
            db.refresh(db_report)
            parsed_report.id = f"report-{db_report.id}"
        except Exception as db_err:
            db.rollback()
            print(f"Notice: Failed to save scan report to database: {db_err}")

    return parsed_report

@app.post("/api/analyze-scan-image", response_model=schemas.ScanReportAnalysis)
async def analyze_scan_image_endpoint(
    file: UploadFile = File(...),
    language: str = Form("English"),
    mode: str = Form("local"),
    x_gemini_api_key: Optional[str] = Header(None, alias="X-Gemini-API-Key"),
    db: Session = Depends(get_db),
    user_id: int = Depends(require_authenticated_user_id)
):
    filename = file.filename or "uploaded_scan"
    filename_lower = filename.lower()
    ext = os.path.splitext(filename_lower)[1]
    is_dicom = ext == ".dcm" or (bool(file.content_type) and "dicom" in file.content_type.lower())

    if not is_dicom and ext not in SCAN_SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"UNSUPPORTED_FORMAT: Unsupported file format '{ext or filename}'. Upload a PDF radiology report, a DICOM (.dcm) scan, or a PNG, JPG, JPEG, WEBP, BMP, or TIFF file."
        )

    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail="EMPTY_FILE: Uploaded file is empty (0 bytes).")
    if len(file_bytes) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(status_code=413, detail="FILE_TOO_LARGE: Uploaded file exceeds the 25 MB limit.")

    is_pdf = ext == ".pdf" or (bool(file.content_type) and "pdf" in file.content_type.lower())
    requested_mode = (mode or "local").strip().lower()
    api_key = x_gemini_api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    result_data = None

    # 0. Dedicated DICOM (.dcm) Path: De-identify header, apply modality windowing/rescaling, render preview PNG
    if is_dicom:
        dicom_res = process_dicom_bytes(file_bytes=file_bytes, filename=filename)
        if not dicom_res.get("success"):
            raise HTTPException(
                status_code=400,
                detail=dicom_res.get("error_message") or "CORRUPT_DICOM: Unable to process uploaded DICOM file."
            )

        local_dicom_assessment = analyze_radiology_locally(
            file_bytes=dicom_res["preview_png_bytes"],
            language=language,
            filename=filename,
            dicom_metadata=dicom_res["dicom_metadata"],
            transform_notes=dicom_res.get("transform_notes"),
            preview_data_url=dicom_res.get("preview_data_url"),
        )
        is_unsuitable = local_dicom_assessment.get("input_classification") == "unsuitable_or_unreadable"

        if requested_mode == "cloud" and api_key and not is_unsuitable:
            try:
                cloud_data = analyze_radiology_scan_image(
                    image_bytes=dicom_res["preview_png_bytes"],
                    mime_type="image/png",
                    language=language,
                    api_key=api_key,
                )
                cloud_data["input_classification"] = "medical_scan_image"
                cloud_data["interpretation_status"] = "cloud_vision_assisted"
                cloud_data["is_diagnostic_interpretation_performed"] = True
                cloud_data["analysis_scope"] = "Cloud multimodal AI visual inspection of de-identified DICOM preview pixels (unconfirmed — requires qualified radiologist interpretation)."
                cloud_data["analysis_mode"] = "Cloud AI (De-identified DICOM Preview)"
                cloud_data["image_quality"] = local_dicom_assessment.get("image_quality")
                cloud_data["preview_image_base64"] = dicom_res.get("preview_data_url")
                cloud_data["dicom_metadata"] = dicom_res.get("dicom_metadata")
                cloud_data["recommended_next_action"] = "Confirm all AI-generated visual observations with a board-certified radiologist and your ordering physician."
                result_data = cloud_data
            except Exception as e:
                print(f"Optional Cloud AI DICOM scan analysis skipped: {e}")

        if not result_data:
            result_data = local_dicom_assessment
    else:
        # 1. Run local PDF / OCR extraction on both PDFs AND images so photographed/scanned written reports are detected
        extraction = extract_text_locally(
            file_bytes=file_bytes,
            is_pdf=is_pdf,
            is_image=not is_pdf,
        )
        extracted_text = (extraction[0] or "").strip()
        extract_error = getattr(extraction, "error_code", None)

        if is_pdf and extract_error in {"CORRUPT_FILE", "EMPTY_PDF", "PDF_SCANNED_OCR_UNAVAILABLE", "OCR_NO_TEXT"}:
            raise HTTPException(
                status_code=400,
                detail=f"{extract_error}: No readable text could be extracted from the radiology PDF. Ensure the PDF is valid and legible."
            )

        if not is_pdf and extract_error == "CORRUPT_FILE":
            raise HTTPException(
                status_code=400,
                detail="CORRUPT_IMAGE: The uploaded image file is corrupted or cannot be decoded."
            )

        # Check if extracted text actually belongs to a laboratory blood/urine report
        if extracted_text and len(extracted_text) > 20:
            text_lower = extracted_text.lower()
            lab_markers = ["hemoglobin", "platelet", "cholesterol", "glucose", "hba1c", "creatinine", "bilirubin", "alt", "ast", "wbc"]
            scan_markers = ["mri", "ct", "x-ray", "xray", "ultrasound", "scan", "radiology", "radiologist", "impression", "finding", "spine", "chest", "sagittal", "coronal"]
            if sum(1 for m in lab_markers if m in text_lower) >= 2 and sum(1 for s in scan_markers if s in text_lower) == 0:
                raise HTTPException(
                    status_code=400,
                    detail="MISMATCH_LAB_REPORT: This document appears to be a clinical laboratory blood/urine report. Please switch to the Lab Reports page to analyze biomarker numerical ranges."
                )

        # 2A. Written Radiology Report (PDF or photographed/scanned document containing clinical text)
        if is_pdf or is_written_radiology_report(extracted_text):
            if not extracted_text or len(extracted_text) < 10:
                raise HTTPException(
                    status_code=400,
                    detail="OCR_NO_TEXT: No readable radiology report text was found in this PDF document."
                )
            if requested_mode == "cloud" and api_key:
                try:
                    result_data = analyze_radiology_scan(
                        raw_text=extracted_text,
                        language=language,
                        api_key=api_key
                    )
                    result_data["input_classification"] = "written_radiology_report"
                    result_data["interpretation_status"] = "cloud_written_report_assisted"
                    result_data["is_diagnostic_interpretation_performed"] = False
                    result_data["analysis_scope"] = "Cloud AI translation and structured extraction of the written radiology report (not direct pixel diagnosis)."
                    result_data["analysis_mode"] = "Cloud AI (Radiology Report)"
                    result_data["extracted_report_text"] = extracted_text
                except Exception as e:
                    print(f"Optional Cloud AI scan report analysis skipped: {e}")

            if not result_data:
                result_data = analyze_radiology_locally(
                    report_text=extracted_text,
                    language=language,
                    filename=filename,
                )

        # 2B. Actual Physical Scan Image (X-Ray, CT, MRI, Ultrasound PNG/JPG)
        else:
            local_image_assessment = analyze_radiology_locally(
                file_bytes=file_bytes,
                language=language,
                filename=filename,
                ocr_text_hint=extracted_text,
            )
            if local_image_assessment.get("scan_metadata", {}).get("modality") == "Unreadable Image File":
                raise HTTPException(
                    status_code=400,
                    detail="CORRUPT_IMAGE: The uploaded image could not be decoded for quality inspection or scan analysis."
                )

            is_unsuitable = local_image_assessment.get("input_classification") == "unsuitable_or_unreadable"

            # Only send physical medical image to Cloud AI when user explicitly selects 'cloud' mode & supplies a key & image passes quality check
            if requested_mode == "cloud" and api_key and not is_unsuitable:
                try:
                    mime_type = file.content_type or f"image/{ext.lstrip('.') or 'jpeg'}"
                    cloud_data = analyze_radiology_scan_image(
                        image_bytes=file_bytes,
                        mime_type=mime_type,
                        language=language,
                        api_key=api_key,
                    )
                    cloud_data["input_classification"] = "medical_scan_image"
                    cloud_data["interpretation_status"] = "cloud_vision_assisted"
                    cloud_data["is_diagnostic_interpretation_performed"] = True
                    cloud_data["analysis_scope"] = "Cloud multimodal AI visual inspection of uploaded scan pixels (unconfirmed — requires qualified radiologist interpretation)."
                    cloud_data["analysis_mode"] = "Cloud AI (Gemini Multimodal Vision)"
                    cloud_data["image_quality"] = local_image_assessment.get("image_quality")
                    cloud_data["recommended_next_action"] = "Confirm all AI-generated visual observations with a board-certified radiologist and your ordering physician."
                    result_data = cloud_data
                except Exception as e:
                    print(f"Optional Cloud AI scan image analysis skipped: {e}")

            if not result_data:
                result_data = local_image_assessment

    parsed_report = schemas.ScanReportAnalysis(**result_data)
    parsed_report.filename = file.filename
    parsed_report.upload_date = datetime.datetime.utcnow().strftime("%Y-%m-%d")

    # Persist if user logged in
    if user_id:
        try:
            db_report = models.UploadedReport(
                user_id=user_id,
                filename=file.filename,
                patient_summary=parsed_report.radiologist_impression_summary,
                disease_risks=json.dumps([]),
                language=language,
                report_type="scan",
                scan_data=json.dumps(parsed_report.model_dump())
            )
            db.add(db_report)
            db.commit()
            db.refresh(db_report)
            parsed_report.id = f"report-{db_report.id}"
        except Exception as db_err:
            db.rollback()
            print(f"Notice: Failed to save scan report to database: {db_err}")

    return parsed_report

@app.get("/api/patients")
def list_patients(
    user_id: Optional[int] = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """List patient profiles strictly scoped to the authenticated user account."""
    if not user_id:
        raise HTTPException(status_code=401, detail="Authentication required.")

    _get_or_init_default_patient(db, user_id)
    patients = db.query(models.PatientProfile).filter(
        models.PatientProfile.user_id == user_id
    ).order_by(models.PatientProfile.id.asc()).all()

    unassigned_count = db.query(models.UploadedReport).filter(
        models.UploadedReport.user_id == user_id,
        models.UploadedReport.patient_id.is_(None),
    ).count()

    out = []
    for p in patients:
        rep_count = db.query(models.UploadedReport).filter(
            models.UploadedReport.user_id == user_id,
            models.UploadedReport.patient_id == p.id,
            models.UploadedReport.patient_association_status == "confirmed",
        ).count()
        out.append({
            "id": p.id,
            "user_id": p.user_id,
            "display_name": p.display_name,
            "relation_type": p.relation_type or "family",
            "biological_sex": p.biological_sex,
            "age": p.age,
            "medical_record_number": p.medical_record_number,
            "is_default": bool(p.is_default),
            "report_count": rep_count,
        })
    return {"patients": out, "unassigned_report_count": unassigned_count}


@app.post("/api/patients", response_model=schemas.PatientProfileResponse)
def create_patient_profile(
    payload: schemas.PatientProfileCreate,
    user_id: Optional[int] = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """Create a distinct patient profile strictly owned by the authenticated user."""
    if not user_id:
        raise HTTPException(status_code=401, detail="Authentication required.")
    clean_name = (payload.display_name or "").strip()
    if not clean_name:
        raise HTTPException(status_code=400, detail="Patient display_name is required.")

    patient = models.PatientProfile(
        user_id=user_id,
        display_name=clean_name,
        relation_type=(payload.relation_type or "family").strip(),
        biological_sex=payload.biological_sex.strip() if payload.biological_sex else None,
        age=payload.age,
        medical_record_number=payload.medical_record_number.strip() if payload.medical_record_number else None,
        is_default=bool(payload.is_default),
    )
    db.add(patient)
    db.commit()
    db.refresh(patient)
    return schemas.PatientProfileResponse(
        id=patient.id,
        user_id=patient.user_id,
        display_name=patient.display_name,
        relation_type=patient.relation_type,
        biological_sex=patient.biological_sex,
        age=patient.age,
        medical_record_number=patient.medical_record_number,
        is_default=bool(patient.is_default),
        report_count=0,
    )


@app.post("/api/reports/{report_id}/assign-patient")
def assign_report_to_patient(
    report_id: int,
    payload: schemas.ReportAssignPatientRequest,
    user_id: Optional[int] = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """Explicitly associate a historical or unassigned report with a verified patient owned by the user."""
    if not user_id:
        raise HTTPException(status_code=401, detail="Authentication required.")

    report = db.query(models.UploadedReport).filter(
        models.UploadedReport.id == report_id,
        models.UploadedReport.user_id == user_id,
    ).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found or unauthorized.")

    patient = _get_authorized_patient(db, user_id, payload.patient_id)
    report.patient_id = patient.id
    report.patient_association_status = "confirmed"
    db.commit()
    db.refresh(report)
    return {"status": "confirmed", "report_id": f"report-{report.id}", "patient_id": patient.id}


@app.post("/api/reports/confirm-save")
def confirm_save_lab_report(
    payload: schemas.ConfirmSaveLabReportRequest,
    user_id: Optional[int] = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    Save an analyzed lab report after the user explicitly selects or creates the patient profile
    (prevents cross-patient contamination when upload identity differed or was uncertain).
    """
    if not user_id:
        raise HTTPException(status_code=401, detail="Authentication required.")

    target_patient = None
    if payload.new_patient is not None:
        clean_name = (payload.new_patient.display_name or "").strip()
        if not clean_name:
            raise HTTPException(status_code=400, detail="New patient display_name is required.")
        target_patient = models.PatientProfile(
            user_id=user_id,
            display_name=clean_name,
            relation_type=(payload.new_patient.relation_type or "family").strip(),
            biological_sex=payload.new_patient.biological_sex,
            age=payload.new_patient.age,
            medical_record_number=payload.new_patient.medical_record_number,
            is_default=False,
        )
        db.add(target_patient)
        db.commit()
        db.refresh(target_patient)
    elif payload.patient_id is not None:
        target_patient = _get_authorized_patient(db, user_id, payload.patient_id)
    else:
        raise HTTPException(status_code=400, detail="Either patient_id or new_patient must be supplied.")

    parsed_rdate = None
    if payload.report_date:
        try:
            parsed_rdate = datetime.datetime.strptime(payload.report_date.strip(), "%Y-%m-%d")
        except ValueError:
            parsed_rdate = None

    a = payload.analysis
    db_report = models.UploadedReport(
        user_id=user_id,
        patient_id=target_patient.id,
        patient_association_status="confirmed",
        filename=a.filename,
        report_date=parsed_rdate,
        patient_summary=a.patient_summary,
        disease_risks=json.dumps(a.disease_risks or []),
        language=a.language or "English",
        report_type="lab",
    )
    db.add(db_report)
    db.commit()
    db.refresh(db_report)

    for m in a.metrics:
        db.add(models.ReportMetric(
            report_id=db_report.id,
            biomarker_name=m.biomarker_name,
            value=m.value,
            unit=m.unit,
            min_normal=m.min_normal,
            max_normal=m.max_normal,
            status=m.status,
            confidence=m.confidence,
            is_low_confidence=m.is_low_confidence,
            is_critical=m.is_critical,
            critical_reason=m.critical_reason,
            description=m.description,
        ))
    db.commit()

    return {
        "status": "confirmed",
        "report_id": f"report-{db_report.id}",
        "patient_id": target_patient.id,
        "patient_name": target_patient.display_name,
        "saved_to_history": True,
    }


@app.get("/api/patients/{patient_id}/trends")
def get_patient_health_trends(
    patient_id: int,
    user_id: Optional[int] = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    Compute longitudinal biomarker trends, risk patterns, and health summaries strictly
    for ONE verified patient owned by the authenticated user.
    Never includes reports belonging to other patients or unassigned legacy reports.
    """
    if not user_id:
        raise HTTPException(status_code=401, detail="Authentication credentials are required to view patient trends.")

    patient = _get_authorized_patient(db, user_id, patient_id)
    reports = (
        db.query(models.UploadedReport)
        .filter(
            models.UploadedReport.user_id == user_id,
            models.UploadedReport.patient_id == patient.id,
            models.UploadedReport.patient_association_status == "confirmed",
        )
        .order_by(models.UploadedReport.upload_date.asc(), models.UploadedReport.id.asc())
        .all()
    )
    serialized = [_serialize_uploaded_report(r) for r in reports]
    return build_patient_biomarker_trends(
        patient_id=patient.id,
        patient_name=patient.display_name,
        reports=serialized,
    )


@app.get("/api/metrics/history")
def get_metrics_history(
    patient_id: Optional[int] = None,
    include_unassigned: bool = False,
    user_id: Optional[int] = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    Pulls verified past uploads strictly isolated to the selected patient_id (never mixing patients).
    When include_unassigned=True and patient_id is omitted, returns legacy unassigned rows flagged for review.
    """
    if not user_id:
        raise HTTPException(
            status_code=401,
            detail="Authentication credentials are required to view report history."
        )

    query = db.query(models.UploadedReport).filter(models.UploadedReport.user_id == user_id)

    if patient_id is not None:
        patient = _get_authorized_patient(db, user_id, patient_id)
        query = query.filter(
            models.UploadedReport.patient_id == patient.id,
            models.UploadedReport.patient_association_status == "confirmed",
        )
    elif include_unassigned:
        query = query.filter(models.UploadedReport.patient_id.is_(None))
    else:
        default_patient = _get_or_init_default_patient(db, user_id)
        query = query.filter(
            models.UploadedReport.patient_id == default_patient.id,
            models.UploadedReport.patient_association_status == "confirmed",
        )

    reports = query.order_by(models.UploadedReport.upload_date.asc(), models.UploadedReport.id.asc()).all()
    return [_serialize_uploaded_report(r) for r in reports]

@app.get("/api/user/profile")
def get_user_profile(
    user_id: Optional[int] = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    GET /api/user/profile
    Retrieves current user baseline clinical parameters and biological profile details.
    """
    if not user_id:
        raise HTTPException(
            status_code=401,
            detail="Session authentication required to access this endpoint."
        )
        
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User account not found.")
        
    return {
        "full_name": user.full_name or "",
        "age": user.age or 0,
        "biological_sex": user.biological_sex or "",
        "weight_kg": user.weight_kg or 0.0,
        "height_cm": user.height_cm or 0.0,
        "chronic_conditions": [c.strip() for c in (user.chronic_conditions or "").split(",") if c.strip()],
        "primary_health_goal": user.primary_health_goal or "",
        "is_onboarded": user.is_onboarded
    }

@app.put("/api/user/profile")
def update_user_profile(
    profile: schemas.ProfileUpdateSchema,
    user_id: Optional[int] = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    """
    PUT /api/user/profile
    Saves initial onboarding user medical parameters and biological profile constraints inside SQLite,
    flagging the user profile as is_onboarded = True.
    """
    if not user_id:
        raise HTTPException(
            status_code=401,
            detail="Session authentication required to access this endpoint."
        )
        
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User account not found.")
        
    # Bind incoming profile schema parameters
    user.full_name = profile.full_name.strip()
    user.age = profile.age
    user.biological_sex = profile.biological_sex.strip()
    user.weight_kg = profile.weight_kg
    user.height_cm = profile.height_cm
    
    # Conditionally format list to comma-separated string
    user.chronic_conditions = ",".join([c.strip() for c in profile.chronic_conditions if c.strip()])
    user.primary_health_goal = profile.primary_health_goal.strip()
    
    # Set onboarded flag
    user.is_onboarded = True
    
    try:
        db.commit()
        db.refresh(user)
        return {
            "status": "success",
            "message": "Clinical onboarding profile synchronized successfully.",
            "is_onboarded": user.is_onboarded
        }
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Profile synchronization failed: {str(e)}"
        )


@app.post("/api/v1/reports/export-pdf")
def export_report_pdf(
    payload: schemas.AnalysisResponse,
    user_id: int = Depends(require_authenticated_user_id),
):
    """
    POST /api/v1/reports/export-pdf
    Generates and streams a clean 1-page Patient Health Summary PDF document.
    """
    from pdf_exporter import generate_patient_summary_pdf
    
    metrics_dicts = [m.model_dump() for m in payload.metrics]
    
    pdf_bytes = generate_patient_summary_pdf(
        filename=payload.filename,
        metrics=metrics_dicts,
        patient_summary=payload.patient_summary,
        disease_risks=payload.disease_risks,
        language=payload.language,
        has_critical_alert=payload.has_critical_alert,
        critical_alerts=payload.critical_alerts
    )
    
    safe_lang = re.sub(r'[^A-Za-z0-9_-]', '', payload.language or 'English') or 'English'
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="AXON_Clinical_Health_Summary_{safe_lang}.pdf"'
        }
    )


@app.post("/api/v1/reports/compare-trends", response_model=schemas.TrendComparisonResponse)
def compare_report_trends(
    request: schemas.TrendComparisonRequest,
    user_id: int = Depends(require_authenticated_user_id),
    db: Session = Depends(get_db)
):
    """
    POST /api/v1/reports/compare-trends
    Compares two historical lab reports belonging strictly to the SAME authenticated user and SAME confirmed patient.
    """

    base_report = db.query(models.UploadedReport).filter(
        models.UploadedReport.id == request.baseline_report_id,
        models.UploadedReport.user_id == user_id,
    ).first()
    curr_report = db.query(models.UploadedReport).filter(
        models.UploadedReport.id == request.current_report_id,
        models.UploadedReport.user_id == user_id,
    ).first()

    if not base_report or not curr_report:
        raise HTTPException(status_code=404, detail="One or both of the specified reports were not found or unauthorized.")

    if (
        base_report.patient_id is None
        or curr_report.patient_id is None
        or base_report.patient_association_status != "confirmed"
        or curr_report.patient_association_status != "confirmed"
        or base_report.patient_id != curr_report.patient_id
    ):
        raise HTTPException(
            status_code=400,
            detail="CROSS_PATIENT_TREND_BLOCKED: Longitudinal trend comparisons require both reports to belong to the same confirmed patient profile."
        )

    base_dt = base_report.report_date or base_report.upload_date
    curr_dt = curr_report.report_date or curr_report.upload_date
    base_date = base_dt.strftime("%Y-%m-%d")
    curr_date = curr_dt.strftime("%Y-%m-%d")

    base_dicts = [
        {"biomarker_name": m.biomarker_name, "value": m.value, "unit": m.unit, "status": m.status}
        for m in base_report.metrics
    ]
    curr_dicts = [
        {"biomarker_name": m.biomarker_name, "value": m.value, "unit": m.unit, "status": m.status}
        for m in curr_report.metrics
    ]

    deltas_raw, summary = compare_longitudinal_trends(base_date, curr_date, base_dicts, curr_dicts)
    deltas = [schemas.BiomarkerDelta(**d) for d in deltas_raw]

    return schemas.TrendComparisonResponse(
        baseline_date=base_date,
        current_date=curr_date,
        deltas=deltas,
        longitudinal_summary=summary
    )



