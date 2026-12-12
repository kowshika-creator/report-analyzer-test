import datetime
import re
from typing import Dict, Any, Optional, List


def extract_patient_hints_from_text(raw_text: str) -> Dict[str, Any]:
    """
    Extract patient identity cues in memory BEFORE anonymization scrubs PII.
    Never log returned PII fields; return only structured hints for patient matching
    and confirmation prompts.
    """
    hints: Dict[str, Any] = {
        "detected_name": None,
        "detected_mrn": None,
        "detected_sex": None,
        "detected_age": None,
        "detected_report_date": None,
    }
    if not raw_text:
        return hints

    # 1. Patient / MRN / UHID ID (prioritized stronger identifier than name alone)
    id_m = re.search(
        r"(?im)\b(?:patient\s*id|mrn|uhid|patient\s*no\.?|patient\s*number|pid)\s*[:\-=]\s*([A-Za-z0-9\-/]{3,30})",
        raw_text,
    )
    if id_m:
        hints["detected_mrn"] = id_m.group(1).strip()

    # 2. Patient Name header
    name_m = re.search(
        r"(?im)^\s*(?:patient\s*name|patient|name)\s*[:\-=]\s*([A-Za-z][A-Za-z\s\.]{1,60}?)(?:\s{2,}|\t|\||$)",
        raw_text,
    )
    if name_m:
        candidate = name_m.group(1).strip(" .:-")
        bad_words = {"age", "sex", "gender", "date", "report", "lab", "sample", "hemoglobin", "test"}
        if candidate and candidate.lower() not in bad_words and len(candidate) >= 2:
            hints["detected_name"] = candidate

    # 3. Biological Sex & Age
    sex_m = re.search(r"(?i)\b(?:sex|gender)\s*[:\-=/]\s*(male|female|m|f)\b", raw_text)
    if sex_m:
        s_raw = sex_m.group(1).strip().lower()
        hints["detected_sex"] = "Male" if s_raw in {"male", "m"} else "Female"

    age_m = re.search(r"(?i)\b(?:age|yrs)\s*[:\-=/]\s*(\d{1,3})\b", raw_text)
    if not age_m:
        age_m = re.search(r"(?i)\b(\d{1,3})\s*(?:yrs?|years?)\s*/\s*(?:M|F|Male|Female)\b", raw_text)
    if age_m:
        try:
            age_val = int(age_m.group(1))
            if 0 < age_val <= 120:
                hints["detected_age"] = age_val
        except ValueError:
            pass

    # 4. Printed report date (YYYY-MM-DD or DD/MM/YYYY or DD-MM-YYYY)
    date_m = re.search(
        r"(?i)\b(?:report\s*date|date\s*of\s*(?:analysis|report)|collected\s*(?:on|date)|sample\s*date|date)\s*[:\-=]\s*(\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{4})",
        raw_text,
    )
    if date_m:
        raw_dt = date_m.group(1).strip()
        for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y", "%m-%d-%Y"):
            try:
                parsed = datetime.datetime.strptime(raw_dt, fmt)
                hints["detected_report_date"] = parsed.strftime("%Y-%m-%d")
                break
            except ValueError:
                continue

    return hints


def _names_conflict(name_a: Optional[str], name_b: Optional[str]) -> bool:
    if not name_a or not name_b:
        return False
    toks_a = {t for t in re.findall(r"[a-z]+", name_a.lower()) if len(t) > 1}
    toks_b = {t for t in re.findall(r"[a-z]+", name_b.lower()) if len(t) > 1}
    if not toks_a or not toks_b:
        return False
    # Ignore placeholder default names like "Self"
    if "self" in toks_b:
        return False
    return len(toks_a & toks_b) == 0


def evaluate_patient_assignment(
    hints: Dict[str, Any],
    selected_patient: Optional[Any],
    user_patients: List[Any],
    explicit_confirm: bool = False,
) -> Dict[str, Any]:
    """
    Determine whether an uploaded report can be deterministically and safely associated
    with `selected_patient`, or if user confirmation / profile selection is required.
    Never identifies patients using name alone and never assumes ownership when conflicts exist.
    """
    det_name = hints.get("detected_name")
    det_mrn = hints.get("detected_mrn")
    det_sex = hints.get("detected_sex")

    # Explicit manual confirmation from patient selector / confirmation prompt overrides conflict detection
    if explicit_confirm and selected_patient is not None:
        return {
            "can_auto_save": True,
            "requires_confirmation": False,
            "status": "confirmed",
            "reason": None,
        }

    # No patient selected and no profiles yet or multiple profiles -> always request selection
    if selected_patient is None:
        return {
            "can_auto_save": False,
            "requires_confirmation": True,
            "status": "patient_selection_required",
            "reason": "Please select or create the patient profile this report belongs to before saving to Health Trends.",
        }

    # Check hard mismatches against selected_patient (MRN, biological sex, or explicit conflicting name)
    p_mrn = getattr(selected_patient, "medical_record_number", None)
    p_sex = getattr(selected_patient, "biological_sex", None)
    p_name = getattr(selected_patient, "display_name", None)

    if det_mrn and p_mrn and det_mrn.strip().lower() != p_mrn.strip().lower():
        return {
            "can_auto_save": False,
            "requires_confirmation": True,
            "status": "identity_mismatch",
            "reason": f"Report Patient ID/MRN does not match '{p_name}'. Select or create the right patient profile before saving.",
        }

    if det_sex and p_sex and det_sex.lower() != p_sex.strip().lower():
        return {
            "can_auto_save": False,
            "requires_confirmation": True,
            "status": "identity_mismatch",
            "reason": f"Report lists sex '{det_sex}', which differs from '{p_name}' ({p_sex}). Confirm which patient this report belongs to.",
        }

    if _names_conflict(det_name, p_name):
        return {
            "can_auto_save": False,
            "requires_confirmation": True,
            "status": "identity_mismatch",
            "reason": f"Report header name appears different from selected patient '{p_name}'. Select or create the right patient profile before saving.",
        }

    # Never rely on name alone when MRN is absent OR when user manages multiple patient profiles
    if len(user_patients) > 1 and not explicit_confirm:
        return {
            "can_auto_save": False,
            "requires_confirmation": True,
            "status": "uncertain_identity",
            "reason": "Multiple patient profiles exist under this account. Please confirm which patient owns this uploaded report before saving.",
        }

    if not explicit_confirm and (det_name or det_mrn or det_sex):
        # Identity clues exist without a verified MRN match -> require confirmation rather than assuming ownership from name alone
        mrn_verified = bool(det_mrn and p_mrn and det_mrn.strip().lower() == p_mrn.strip().lower())
        if not mrn_verified:
            return {
                "can_auto_save": False,
                "requires_confirmation": True,
                "status": "uncertain_identity",
                "reason": "Patient identity in the report is not uniquely verified by ID. Please confirm patient ownership before adding it to Health Trends.",
            }

    if not explicit_confirm:
        # No reliable patient identity extracted from document -> request confirmation rather than assuming it belongs to account holder
        return {
            "can_auto_save": False,
            "requires_confirmation": True,
            "status": "uncertain_identity",
            "reason": "No unique patient identifier was found on this document. Confirm the patient profile before saving to Health Trends.",
        }

    return {
        "can_auto_save": True,
        "requires_confirmation": False,
        "status": "confirmed",
        "reason": None,
    }
