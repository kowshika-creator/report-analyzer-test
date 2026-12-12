from fastapi import APIRouter, Header, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from jose import jwt, JWTError
from typing import Optional, List, Any, Dict
import os
import json

import schemas
import models
from database import get_db
from auth_router import require_authenticated_user_id
from core import generate_local_chatbot_response
from core.local_chatbot import EMERGENCY_PATTERNS, MEDICATION_PATTERNS

router = APIRouter(prefix="/api", tags=["Medical Companion Chatbot"])

SECRET_KEY = "AXON_SECURE_CLINICAL_SESSION_SIGNATURE_KEY"
ALGORITHM = "HS256"
_security = HTTPBearer(auto_error=False)

DISCLAIMER_TEXT = (
    "Disclaimer: AXON provides educational health information based on clinical reference knowledge "
    "and your uploaded report data. It does NOT establish a medical diagnosis, prescribe medications or "
    "dosages, or replace care from a licensed physician."
)


def _get_optional_user_id(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_security),
) -> Optional[int]:
    """Decode Bearer JWT optionally so anonymous sessions stay valid while signed-in users get DB scoping."""
    if not credentials:
        return None
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        return payload.get("user_id")
    except JWTError:
        return None


def _parse_report_numeric_id(report_id: Optional[str]) -> Optional[int]:
    if not report_id:
        return None
    cleaned = str(report_id).strip()
    if cleaned.startswith("report-"):
        cleaned = cleaned.replace("report-", "", 1)
    return int(cleaned) if cleaned.isdigit() else None


def _load_user_db_report_context(
    db: Optional[Session],
    user_id: Optional[int],
    report_type: str,
    report_id: Optional[str] = None,
    patient_id: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Strictly retrieve only the authenticated user's own stored report metrics or scan context,
    scoped to `patient_id` when supplied so two patients under one account never mix.
    """
    if db is None or not user_id:
        return {"metrics": [], "scan_context": None, "report_metadata": None, "context_used": "general_medical"}

    query = db.query(models.UploadedReport).filter(models.UploadedReport.user_id == user_id)
    if patient_id is not None:
        query = query.filter(
            models.UploadedReport.patient_id == patient_id,
            models.UploadedReport.patient_association_status == "confirmed",
        )
    parsed_id = _parse_report_numeric_id(report_id)
    db_report = None
    if parsed_id is not None:
        db_report = query.filter(models.UploadedReport.id == parsed_id).first()
    if db_report is None:
        desired_type = "scan" if report_type == "scan" else "lab"
        type_query = (
            query.filter(
                (models.UploadedReport.report_type == "lab") | models.UploadedReport.report_type.is_(None)
            )
            if desired_type == "lab"
            else query.filter(models.UploadedReport.report_type == "scan")
        )
        db_report = (
            type_query
            .order_by(models.UploadedReport.upload_date.desc(), models.UploadedReport.id.desc())
            .first()
        )

    if db_report is None:
        return {"metrics": [], "scan_context": None, "report_metadata": None, "context_used": "general_medical"}

    if (db_report.report_type or "lab") == "scan" and db_report.scan_data:
        try:
            scan_dict = json.loads(db_report.scan_data)
            return {
                "metrics": [],
                "scan_context": scan_dict,
                "report_metadata": {"filename": db_report.filename, "report_id": db_report.id},
                "context_used": "database_scan_report",
            }
        except Exception:
            pass

    metrics_list: List[Dict[str, Any]] = []
    for rm in db_report.metrics:
        status_str = rm.status or "Unreviewed"
        metrics_list.append({
            "biomarker_name": rm.biomarker_name,
            "value": rm.value,
            "unit": rm.unit,
            "min_normal": rm.min_normal,
            "max_normal": rm.max_normal,
            "status": status_str,
            "confidence": rm.confidence if rm.confidence is not None else 0.95,
            "is_low_confidence": bool(rm.is_low_confidence),
            "is_critical": bool(rm.is_critical),
            "critical_reason": rm.critical_reason,
            "description": rm.description,
            "reference_source": "Saved Lab Report",
            "requires_review": (
                rm.value is None
                or status_str.startswith("Unreviewed")
                or status_str in {"Unparseable / Missing", "Unparseable", "Missing"}
            ),
        })

    disease_risks: List[str] = []
    if db_report.disease_risks:
        try:
            disease_risks = json.loads(db_report.disease_risks)
        except Exception:
            disease_risks = []

    return {
        "metrics": metrics_list,
        "scan_context": None,
        "report_metadata": {
            "filename": db_report.filename,
            "report_id": db_report.id,
            "disease_risks": disease_risks,
        },
        "context_used": "database_report" if metrics_list else "general_medical",
    }


def _load_deidentified_profile_context(db: Optional[Session], user_id: Optional[int]) -> str:
    """Return de-identified clinical profile attributes (age, sex, chronic conditions) without PII."""
    if db is None or not user_id:
        return ""
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        return ""
    bits = []
    if user.age is not None:
        bits.append(f"Age: {user.age}")
    if user.biological_sex:
        bits.append(f"Sex: {user.biological_sex}")
    if user.chronic_conditions:
        bits.append(f"Reported history: {user.chronic_conditions}")
    return "; ".join(bits)


def run_local_chatbot_fallback(
    query: str,
    extracted_metrics: Optional[List[Any]] = None,
    tone: Optional[str] = "Empathetic",
    language: Optional[str] = "English",
    conversation_history: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """
    Backwards-compatible wrapper for AXON Local Clinical Engine chatbot responses.
    """
    metrics_dicts = []
    if extracted_metrics:
        for m in extracted_metrics:
            if hasattr(m, "model_dump"):
                metrics_dicts.append(m.model_dump())
            elif isinstance(m, dict):
                metrics_dicts.append(m)

    reply, _ = generate_local_chatbot_response(
        user_query=query,
        extracted_metrics=metrics_dicts,
        scan_context=None,
        tone=tone or "Empathetic",
        language=language or "English",
        conversation_history=conversation_history,
    )
    return reply


def _build_cloud_prompt(
    user_query: str,
    chat_history: List[Dict[str, str]],
    metrics_dicts: List[Dict[str, Any]],
    scan_dict: Optional[Dict[str, Any]],
    report_type: str,
    tone: str,
    language: str,
    profile_note: str,
    report_meta: Optional[Dict[str, Any]],
) -> str:
    history_lines = []
    for turn in chat_history[-10:]:
        role_label = "Patient" if turn.get("role") == "user" else "AXON"
        content = (turn.get("content") or "").strip()
        if content:
            history_lines.append(f"{role_label}: {content}")
    history_block = "\n".join(history_lines) if history_lines else "(No prior conversation turns)"

    if report_type == "scan" and scan_dict:
        meta = scan_dict.get("scan_metadata", {})
        triage = scan_dict.get("triage", {})
        findings = scan_dict.get("findings_breakdown", [])
        findings_lines = [
            f"- [{f.get('category', 'note')}] {f.get('finding_text', '')}: {f.get('plain_english_explanation', '')}"
            for f in findings
        ]
        clinical_context_block = (
            f"Active Radiology Scan Context ({meta.get('modality', 'Scan')} - {meta.get('body_region', '')}):\n"
            f"Radiologist Impression Summary: {scan_dict.get('radiologist_impression_summary', '')}\n"
            f"Urgent Triage Flag: {triage.get('is_emergency', False)} ({triage.get('emergency_message') or 'None'})\n"
            f"Findings:\n" + ("\n".join(findings_lines) if findings_lines else "None parsed.")
        )
    elif metrics_dicts:
        metric_lines = []
        for m in metrics_dicts:
            name = m.get("biomarker_name")
            val = m.get("value")
            unit = m.get("unit", "")
            status = m.get("status", "Unknown")
            lo, hi = m.get("min_normal"), m.get("max_normal")
            src = m.get("reference_source") or "Reference"
            range_txt = f"{lo}-{hi} {unit}".strip() if lo is not None and hi is not None else "No validated range"
            if val is None or status == "Unparseable / Missing":
                metric_lines.append(
                    f"- {name}: UNPARSEABLE / MISSING (Expected range: {range_txt}, Source: {src}; DO NOT invent a value)"
                )
            elif m.get("requires_review") or str(status).startswith("Unreviewed"):
                metric_lines.append(
                    f"- {name}: {val} {unit} (Status: {status} — REQUIRES REVIEW, do not classify normal/high/low; Range: {range_txt}, Source: {src})"
                )
            else:
                crit = f" [CRITICAL: {m.get('critical_reason')}]" if m.get("is_critical") else ""
                metric_lines.append(
                    f"- {name}: {val} {unit} (Status: {status}; Range: {range_txt}; Source: {src}){crit}"
                )
        fname = (report_meta or {}).get("filename", "Uploaded Lab Report")
        clinical_context_block = f"Active Laboratory Report ({fname}):\n" + "\n".join(metric_lines)
    else:
        clinical_context_block = (
            "Active Laboratory Report: NONE UPLOADED. Do NOT fabricate personal lab numbers; "
            "answer general medical questions accurately and mention that personalized review requires uploading a report."
        )

    profile_section = f"\nDe-identified Patient Context: {profile_note}\n" if profile_note else ""

    return (
        "You are AXON Clinical Health Companion, a medically cautious, dynamic conversational assistant.\n"
        f"Respond in language: {language}. Use tone: {tone}.\n\n"
        "STRICT CLINICAL SAFETY & INTELLIGENCE RULES:\n"
        "1. Answer the patient's ACTUAL question directly and thoughtfully. Resolve follow-up pronouns ('it', 'that', 'them') from the Conversation History without repeating earlier paragraphs verbatim.\n"
        "2. Clearly separate general medical facts from observations in the patient's report.\n"
        "3. NEVER invent, guess, or alter lab measurements. Treat UNPARSEABLE/MISSING or REQUIRES REVIEW markers as unverified rather than normal or abnormal.\n"
        "4. Provide educational explanations, NOT definitive medical diagnoses. NEVER prescribe medications, recommend specific drugs, or give dosages.\n"
        "5. If the patient describes urgent red-flag symptoms (chest pain, trouble breathing, fainting, stroke symptoms, severe bleeding), advise immediate emergency medical care first.\n"
        "6. Keep formatting clean and readable with concise headings or bullet points where helpful.\n\n"
        f"{clinical_context_block}\n"
        f"{profile_section}\n"
        f"Conversation History:\n{history_block}\n\n"
        f"Current Patient Question: {user_query}"
    )


@router.post("/chat", response_model=schemas.ChatResponse)
async def chat_with_assistant(
    request: schemas.ChatRequest,
    x_gemini_api_key: Optional[str] = Header(None),
    db: Session = Depends(get_db),
    user_id: int = Depends(require_authenticated_user_id),
):
    """
    POST /api/chat
    Unified Medical Assistant endpoint:
    - Handles empty queries, emergency red-flag symptom triage, and non-prescribing safety rules.
    - Passes full conversation history and verified report context (uploaded payload or authenticated user's DB report).
    - Honors requested mode ('local' vs 'cloud') with safe fallback to AXON Local Clinical Engine.
    """
    raw_tone = (request.selected_tone or "Empathetic").strip()
    lang_str = (request.language or "English").strip()
    report_type = (request.report_type or "lab").strip().lower()
    requested_mode = (request.mode or "local").strip().lower()

    metrics_dicts = [m.model_dump() for m in request.extracted_metrics]
    scan_dict = request.scan_context.model_dump() if request.scan_context else None
    history_dicts = [h.model_dump() for h in request.chat_history]
    report_meta: Optional[Dict[str, Any]] = None
    context_used = (
        "scan_report" if (report_type == "scan" and scan_dict)
        else ("uploaded_report" if metrics_dicts else "general_medical")
    )

    # Retrieve user-scoped persisted report from SQLite if client didn't pass one
    if not metrics_dicts and not scan_dict and user_id is not None:
        db_ctx = _load_user_db_report_context(db, user_id, report_type, request.report_id, patient_id=request.patient_id)
        if db_ctx["metrics"]:
            metrics_dicts = db_ctx["metrics"]
            report_meta = db_ctx["report_metadata"]
            context_used = db_ctx["context_used"]
        elif db_ctx["scan_context"]:
            scan_dict = db_ctx["scan_context"]
            report_meta = db_ctx["report_metadata"]
            context_used = db_ctx["context_used"]

    query_clean = (request.current_message or "").strip()

    # Empty question check (no wasted API quota or error crash)
    if not query_clean:
        local_reply, disclaimer = generate_local_chatbot_response(
            user_query="",
            extracted_metrics=metrics_dicts,
            scan_context=scan_dict,
            tone=raw_tone,
            language=lang_str,
            conversation_history=history_dicts,
            report_metadata=report_meta,
        )
        return schemas.ChatResponse(
            response=local_reply,
            disclaimer=disclaimer,
            engine_used="local_clinical_engine",
            context_used=context_used,
        )

    # Deterministic pre-check for acute urgent red flags even before calling Cloud AI
    import re
    if any(re.search(pat, query_clean.lower()) for pat in EMERGENCY_PATTERNS):
        local_reply, disclaimer = generate_local_chatbot_response(
            user_query=query_clean,
            extracted_metrics=metrics_dicts,
            scan_context=scan_dict,
            tone=raw_tone,
            language=lang_str,
            conversation_history=history_dicts,
            report_metadata=report_meta,
        )
        return schemas.ChatResponse(
            response=local_reply,
            disclaimer=disclaimer,
            engine_used="safety_triage",
            context_used=context_used,
        )

    api_key = x_gemini_api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")

    # Local mode explicitly active OR no Cloud API key available -> AXON Local Clinical Engine
    if requested_mode != "cloud" or not api_key:
        engine_note = None
        if requested_mode == "cloud" and not api_key:
            engine_note = (
                "Cloud AI Mode selected without a Gemini API key — answered locally by AXON Clinical Engine "
                "(offline deterministic reasoning, not an external LLM)."
            )
        local_reply, disclaimer = generate_local_chatbot_response(
            user_query=query_clean,
            extracted_metrics=metrics_dicts,
            scan_context=scan_dict,
            tone=raw_tone,
            language=lang_str,
            conversation_history=history_dicts,
            report_metadata=report_meta,
            engine_note=engine_note,
        )
        return schemas.ChatResponse(
            response=local_reply,
            disclaimer=disclaimer,
            engine_used="local_clinical_engine",
            context_used=context_used,
        )

    # Cloud AI mode with API key configured
    try:
        from gemini_service import generate_gemini_content

        profile_note = _load_deidentified_profile_context(db, user_id)
        prompt = _build_cloud_prompt(
            user_query=query_clean,
            chat_history=history_dicts,
            metrics_dicts=metrics_dicts,
            scan_dict=scan_dict,
            report_type=report_type,
            tone=raw_tone,
            language=lang_str,
            profile_note=profile_note,
            report_meta=report_meta,
        )
        gemini_resp = generate_gemini_content(api_key, prompt)
        resp_text = getattr(gemini_resp, "text", None)
        if not resp_text or not str(resp_text).strip():
            raise ValueError("Empty response text returned by Gemini.")

        return schemas.ChatResponse(
            response=str(resp_text).strip(),
            disclaimer=DISCLAIMER_TEXT,
            engine_used="cloud_gemini",
            context_used=context_used,
        )
    except Exception as e:
        print(f"Cloud Gemini chat fallback triggered: {e}")
        fallback_note = (
            "Cloud AI service was unavailable for this turn — answered by AXON Local Clinical Engine fallback "
            "(offline deterministic reasoning, not an external LLM)."
        )
        local_reply, disclaimer = generate_local_chatbot_response(
            user_query=query_clean,
            extracted_metrics=metrics_dicts,
            scan_context=scan_dict,
            tone=raw_tone,
            language=lang_str,
            conversation_history=history_dicts,
            report_metadata=report_meta,
            engine_note=fallback_note,
        )
        return schemas.ChatResponse(
            response=local_reply,
            disclaimer=disclaimer,
            engine_used="local_clinical_fallback",
            context_used=context_used,
        )
