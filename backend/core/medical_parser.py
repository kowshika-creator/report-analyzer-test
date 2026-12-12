import re
from typing import Dict, Any, List, Optional, Tuple

# Comprehensive dictionary mapping standard biomarker names to regex patterns and default metadata
BIOMARKER_MAP = {
    # CBC Panel
    "Hemoglobin": {
        "patterns": [r"\bhaemoglobin\b", r"\bhemoglobin\b", r"\bhb\b", r"\bhgb\b"],
        "unit": "g/dL",
        "panel": "Complete Blood Count (CBC)"
    },
    "WBC": {
        "patterns": [
            r"\btotal\s+leucocyte\s+count\b",
            r"\btotal\s+leukocyte\s+count\b",
            r"\btotal\s+wbc(?:'?s)?(?:\s+count)?\b",
            r"\bwhite\s+blood\s+cells?\b",
            r"\bleukocytes?\b",
            r"\bleucocytes?\b",
            r"\bwbc(?:'?s)?(?:\s+count)?\b",
            r"\btwb[cg]\b",
            r"\btlc\b"
        ],
        "unit": "10^3/uL",
        "panel": "Complete Blood Count (CBC)"
    },
    "RBC": {
        "patterns": [
            r"\btotal\s+rbc(?:'?s)?(?:\s+count)?\b",
            r"\bred\s+blood\s+cells?\b",
            r"\berythrocytes?\b",
            r"\brbc(?:'?s)?(?:\s+count)?\b",
            r"\btrbc\b"
        ],
        "unit": "10^6/uL",
        "panel": "Complete Blood Count (CBC)"
    },
    "Platelets": {
        "patterns": [r"\bplatelet\s+count\b", r"\bplatelets?\b", r"\bthrombocytes?\b", r"\bplc\b"],
        "unit": "10^3/uL",
        "panel": "Complete Blood Count (CBC)"
    },
    "PLT": {
        "patterns": [r"\bplt\b"],
        "unit": "10^3/uL",
        "panel": "Complete Blood Count (CBC)"
    },
    "Hematocrit": {
        "patterns": [r"\bhematocrit\b", r"\bhaematocrit\b", r"\bpacked\s+cell\s+volume\b", r"\bpcv\b"],
        "unit": "%",
        "panel": "Complete Blood Count (CBC)"
    },
    "HCT": {
        "patterns": [r"\bhct\b"],
        "unit": "%",
        "panel": "Complete Blood Count (CBC)"
    },
    "MCV": {
        "patterns": [r"\bmean\s+corpuscular\s+volume\b", r"\bmcv\b"],
        "unit": "fL",
        "panel": "Complete Blood Count (CBC)"
    },
    "MCH": {
        "patterns": [
            r"\bmch\s*[-–—:=]\s*mean\s+corp(?:uscular)?\.?\s+ha?emoglobin\b",
            r"\bmean\s+corpuscular\s+ha?emoglobin\b",
            r"\bmch\b"
        ],
        "unit": "pg",
        "panel": "Complete Blood Count (CBC)"
    },
    "MCHC": {
        "patterns": [
            r"\bmchc\s*[-–—:=]\s*mean\s+corp(?:uscular)?\.?\s+ha?em(?:oglobin)?\.?\s+conc(?:entration)?\.?\b",
            r"\bmean\s+corpuscular\s+ha?emoglobin\s+conc(?:entration)?\b",
            r"\bmchc\b",
            r"\bmchg\b"
        ],
        "unit": "g/dL",
        "panel": "Complete Blood Count (CBC)"
    },
    "RDW-CV": {
        "patterns": [r"\brdw[\s\-]?cv\b", r"\brdw\b"],
        "unit": "%",
        "panel": "Complete Blood Count (CBC)"
    },
    "RDW-SD": {
        "patterns": [r"\brdw[\s\-]?sd\b"],
        "unit": "fL",
        "panel": "Complete Blood Count (CBC)"
    },
    "Neutrophils": {
        "patterns": [r"\bsegmented\s+neutrophils?\b", r"\bneutrophils?\b", r"\bpolymorphs?\b", r"\banc\b"],
        "unit": "%",
        "panel": "Complete Blood Count (CBC)"
    },
    "NEU%": {
        "patterns": [r"\bneut?%(?=\s|$|:|/)", r"\bneut\b"],
        "unit": "%",
        "panel": "Complete Blood Count (CBC)"
    },
    "Lymphocytes": {
        "patterns": [r"\blymphocytes?\b"],
        "unit": "%",
        "panel": "Complete Blood Count (CBC)"
    },
    "LYM%": {
        "patterns": [r"\blym(?:ph)?%(?=\s|$|:|/)"],
        "unit": "%",
        "panel": "Complete Blood Count (CBC)"
    },
    "Monocytes": {
        "patterns": [r"\bmonocytes?\b"],
        "unit": "%",
        "panel": "Complete Blood Count (CBC)"
    },
    "MON%": {
        "patterns": [r"\bmono?%(?=\s|$|:|/)"],
        "unit": "%",
        "panel": "Complete Blood Count (CBC)"
    },
    "Eosinophils": {
        "patterns": [r"\beosinophils?\b"],
        "unit": "%",
        "panel": "Complete Blood Count (CBC)"
    },
    "EOS%": {
        "patterns": [r"\beos%(?=\s|$|:|/)"],
        "unit": "%",
        "panel": "Complete Blood Count (CBC)"
    },
    "Basophils": {
        "patterns": [r"\bbasophils?\b"],
        "unit": "%",
        "panel": "Complete Blood Count (CBC)"
    },
    "BAS%": {
        "patterns": [r"\bbas%(?=\s|$|:|/)"],
        "unit": "%",
        "panel": "Complete Blood Count (CBC)"
    },
    "LYMA": {
        "patterns": [r"\babsolute\s+lymphocyte\s+count\b", r"\blyma\b"],
        "unit": "10^3/uL",
        "panel": "Complete Blood Count (CBC)"
    },
    "GRAN": {
        "patterns": [r"\bgranulocytes?\b", r"\bgran\b"],
        "unit": "10^3/uL",
        "panel": "Complete Blood Count (CBC)"
    },
    "ESR": {
        "patterns": [r"\berythrocyte\s+sedimentation\s+rate\b", r"\besr\b"],
        "unit": "mm/hr",
        "panel": "Complete Blood Count (CBC)"
    },

    # Blood Sugar Panel
    "HbA1c": {
        "patterns": [r"\bhba1c\b", r"\bglycated\s+ha?emoglobin\b", r"\bha?emoglobin\s+a1c\b", r"\ba1c\b"],
        "unit": "%",
        "panel": "Glycemia / Diabetes Panel"
    },
    "Postprandial Glucose": {
        "patterns": [r"\bpost\s*-?\s*prandial\s+(?:blood\s+)?glucose\b", r"\bppbs\b", r"\bpp\s+glucose\b"],
        "unit": "mg/dL",
        "panel": "Glycemia / Diabetes Panel"
    },
    "Fasting": {
        "patterns": [r"\bfasting\s+plasma\s+glucose\b", r"\bfasting\s+glucose\b", r"\bfasting\s+blood\s+sugar\b", r"\bfbs\b", r"\bfasting\b"],
        "unit": "mg/dL",
        "panel": "Glycemia / Diabetes Panel"
    },

    # Lipid Profile
    "Total Cholesterol": {
        "patterns": [r"\btotal\s+cholesterol\b", r"\bserum\s+cholesterol\b", r"\bcholesterol\b"],
        "unit": "mg/dL",
        "panel": "Lipid Profile"
    },
    "HDL": {
        "patterns": [r"\bhigh\s+density\s+lipoprotein\b", r"\bhdl\s+cholesterol\b", r"\bhdl\b"],
        "unit": "mg/dL",
        "panel": "Lipid Profile"
    },
    "LDL": {
        "patterns": [r"\blow\s+density\s+lipoprotein\b", r"\bldl\s+cholesterol\b", r"\bldl\b"],
        "unit": "mg/dL",
        "panel": "Lipid Profile"
    },
    "VLDL": {
        "patterns": [r"\bvldl\s+cholesterol\b", r"\bvldl\b"],
        "unit": "mg/dL",
        "panel": "Lipid Profile"
    },
    "Triglycerides": {
        "patterns": [r"\btriglycerides?\b", r"\btrig\b", r"\btg\b"],
        "unit": "mg/dL",
        "panel": "Lipid Profile"
    },

    # Liver Function Test (LFT)
    "ALT": {
        "patterns": [r"\balanine\s+aminotransferase\b", r"\balt\b", r"\bsgpt\b"],
        "unit": "U/L",
        "panel": "Liver Function Panel (LFT)"
    },
    "AST": {
        "patterns": [r"\baspartate\s+aminotransferase\b", r"\bast\b", r"\bsgot\b"],
        "unit": "U/L",
        "panel": "Liver Function Panel (LFT)"
    },
    "ALP": {
        "patterns": [r"\balkaline\s+phosphatase\b", r"\balp\b"],
        "unit": "U/L",
        "panel": "Liver Function Panel (LFT)"
    },
    "Bilirubin": {
        "patterns": [r"\btotal\s+bilirubin\b", r"\bserum\s+bilirubin\b", r"\bbilirubin\b"],
        "unit": "mg/dL",
        "panel": "Liver Function Panel (LFT)"
    },
    "Albumin": {
        "patterns": [r"\bserum\s+albumin\b", r"\balbumin\b"],
        "unit": "g/dL",
        "panel": "Liver Function Panel (LFT)"
    },

    # Kidney Function Test (KFT)
    "Creatinine": {
        "patterns": [r"\bserum\s+creatinine\b", r"\bcreatinine\b", r"\bcre\b"],
        "unit": "mg/dL",
        "panel": "Kidney Function Panel (KFT)"
    },
    "BUN": {
        "patterns": [r"\bblood\s+urea\s+nitrogen\b", r"\bbun\b"],
        "unit": "mg/dL",
        "panel": "Kidney Function Panel (KFT)"
    },
    "Urea": {
        "patterns": [r"\bserum\s+urea\b", r"\bblood\s+urea\b", r"\burea\b"],
        "unit": "mg/dL",
        "panel": "Kidney Function Panel (KFT)"
    },
    "EGFR": {
        "patterns": [r"\bestimated\s+gfr\b", r"\begfr\b", r"\bgfr\b"],
        "unit": "mL/min/1.73m2",
        "panel": "Kidney Function Panel (KFT)"
    },
    "Potassium": {
        "patterns": [r"\bserum\s+potassium\b", r"\bpotassium\b", r"\bk\+\b"],
        "unit": "mEq/L",
        "panel": "Electrolytes & Renal"
    },
    "Sodium": {
        "patterns": [r"\bserum\s+sodium\b", r"\bsodium\b", r"\bna\+\b"],
        "unit": "mEq/L",
        "panel": "Electrolytes & Renal"
    },

    # Thyroid Profile
    "TSH": {
        "patterns": [r"\bultrasensitive\s+tsh\b", r"\bthyroid\s+stimulating\s+hormone\b", r"\btsh\b"],
        "unit": "uIU/mL",
        "panel": "Thyroid Profile"
    },
    "Free T4": {
        "patterns": [r"\bfree\s+thyroxine\b", r"\bfree\s+t4\b", r"\bft4\b"],
        "unit": "ng/dL",
        "panel": "Thyroid Profile"
    },
    "Free T3": {
        "patterns": [r"\bfree\s+triiodothyronine\b", r"\bfree\s+t3\b", r"\bft3\b"],
        "unit": "pg/mL",
        "panel": "Thyroid Profile"
    },

    # Inflammatory & Micronutrient
    "C-Reactive Protein": {
        "patterns": [r"\bc-reactive\s+protein\b", r"\bhs-crp\b", r"\bcrp\b"],
        "unit": "mg/L",
        "panel": "Inflammatory Biomarkers"
    },
    "Vitamin D": {
        "patterns": [r"\b25-hydroxy\s+vitamin\s+d\b", r"\bvitamin\s+d\b", r"\bvit\s+d\b"],
        "unit": "ng/mL",
        "panel": "Micronutrients & Vitamins"
    },
    "Vitamin B12": {
        "patterns": [r"\bvitamin\s+b12\b", r"\bvit\s+b12\b", r"\bcobalamin\b"],
        "unit": "pg/mL",
        "panel": "Micronutrients & Vitamins"
    },

    # Arterial Blood Gas & Acid-Base Panel
    "Base Excess": {
        "patterns": [r"\bbase\s+excess\b", r"\bbe\b"],
        "unit": "mEq/L",
        "panel": "Arterial Blood Gas (ABG)"
    }
}

SYNONYM_GROUPS = [
    {"Platelets", "PLT"},
    {"Hematocrit", "HCT"},
    {"Neutrophils", "NEU%"},
    {"Lymphocytes", "LYM%"},
    {"Monocytes", "MON%"},
    {"Eosinophils", "EOS%"},
    {"Basophils", "BAS%"},
]

UNIT_REGEX = (
    r'(?:'
    r'mL/min/1\.73m2|mL/min|'
    r'x?\s*10\s*[\^\*]\s*[36]\s*/\s*(?:uL|µL|ul)|'
    r'10\s*\^\s*9\s*/\s*L|10\s*\^\s*12\s*/\s*L|'
    r'millions?\s*/\s*(?:cu\.?\s*mm|cumm?|uL|µL|ul)|'
    r'mill?\.?\s*/\s*(?:cu\.?\s*mm|cumm?)|'
    r'lakhs?\s*/\s*(?:cu\.?\s*mm|cumm?|uL|µL|ul)|'
    r'cells?\s*/\s*(?:cu\.?\s*mm|cumm?|uL|µL|ul)|'
    r'/\s*cu\.?\s*mm|/\s*cumm?|cu\.?\s*mm|cumm|/\s*uL|/\s*µL|'
    r'gms?\s*/\s*dL|gms?%|g\s*/\s*dL|g\s*/\s*L|mg\s*/\s*dL|mg\s*/\s*L|mmol\s*/\s*L|umol\s*/\s*L|µmol\s*/\s*L|mEq\s*/\s*L|'
    r'mm\s*/\s*(?:1st\s*)?hr|uIU/mL|µIU/mL|pg/mL|ng/dL|ng/mL|U/L|IU/L|'
    r'fL|ft|pg|%|lakhs?|lakh|K/uL|M/uL'
    r')'
)


def normalize_dashes(text: str) -> str:
    return text.replace('\u2212', '-').replace('\u2013', '-').replace('\u2014', '-').replace('\u2015', '-')


def normalize_unambiguous_decimal_commas(text: str) -> str:
    """
    Normalizes unambiguous decimal commas (e.g. '13,5' -> '13.5', '0,85' -> '0.85')
    while strictly preserving thousands separators (e.g. '150,000' -> '150000').
    """
    text = re.sub(r'\b(\d{1,3}),(\d{3})\b', r'\1\2', text)
    text = re.sub(r'\b(\d+),(\d{1,2})\b(?!\d)', r'\1.\2', text)
    return text


def parse_reference_interval_string(line: str) -> Optional[str]:
    """
    Scans a report segment for printed biological reference range intervals,
    supporting negative numbers, decimal values, and custom boundary formats.
    """
    line_norm = normalize_dashes(normalize_unambiguous_decimal_commas(line))
    ref_patterns = [
        r'\(\s*([-+]?[0-9]+\.?[0-9]*\s*(?:-|to)\s*[-+]?[0-9]+\.?[0-9]*(?:\s*' + UNIT_REGEX + r')?)\s*\)',
        r'([-+]?[0-9]+\.?[0-9]*\s*(?:-|to)\s*[-+]?[0-9]+\.?[0-9]*(?:\s*' + UNIT_REGEX + r')?)',
        r'((?:<=|>=|<|>|less than|greater than|up to)\s*[-+]?[0-9]+\.?[0-9]*(?:\s*' + UNIT_REGEX + r')?)'
    ]
    for p in ref_patterns:
        match = re.search(p, line_norm, re.IGNORECASE)
        if match:
            return match.group(1).strip()
    return None


def _is_synonym_already_present(std_name: str, container) -> bool:
    for grp in SYNONYM_GROUPS:
        if std_name in grp:
            if any(member in container for member in grp):
                return True
    return False


def _find_line_biomarkers(line_clean: str) -> List[Dict[str, Any]]:
    """
    Finds non-overlapping biomarker matches on a single line, resolving longer
    specific names (e.g. 'Mean Corpuscular Hemoglobin' over 'Hemoglobin').
    """
    # Skip lines whose primary keyword is ratio (e.g. LDL/HDL Ratio, A/G Ratio)
    if re.search(r"\bratio\b", line_clean, re.IGNORECASE):
        return []

    raw_candidates = []
    for std_name, meta in BIOMARKER_MAP.items():
        for pat in meta["patterns"]:
            for m in re.finditer(pat, line_clean, re.IGNORECASE):
                raw_candidates.append({
                    "name": std_name,
                    "meta": meta,
                    "start": m.start(),
                    "end": m.end(),
                    "span_len": m.end() - m.start(),
                    "matched_text": m.group(0)
                })

    if not raw_candidates:
        return []

    # Sort longest match first, then earliest start
    raw_candidates.sort(key=lambda c: (-c["span_len"], c["start"]))

    selected = []
    for cand in raw_candidates:
        # Check overlap with already selected longer matches
        overlaps = any(
            not (cand["end"] <= sel["start"] or cand["start"] >= sel["end"])
            for sel in selected
        )
        if overlaps:
            continue

        # Avoid duplicate synonyms on the same line (e.g. "Hemoglobin (Hb)" or "Hematocrit (PCV)" or "Platelets (PLT)")
        same_line_names = [s["name"] for s in selected]
        if cand["name"] in same_line_names or _is_synonym_already_present(cand["name"], same_line_names):
            # If current candidate is right inside parens after an already-matched synonym, skip it
            continue

        selected.append(cand)

    selected.sort(key=lambda c: c["start"])
    return selected


def _strip_leading_descriptors(text: str) -> str:
    """
    Cleans non-numeric label decorators immediately following a biomarker name,
    such as '(Hb)', '(PCV)', '(Cyanmethemoglobin Method)', ': ', '- ', 'Count', etc.,
    WITHOUT stripping parenthetical reference ranges like '(12.0 - 16.0)'.
    """
    cleaned = text
    # Strip parenthetical text that does NOT look like a numeric reference interval
    def replace_non_numeric_paren(m):
        inner = m.group(1).strip()
        if re.search(r'^\s*[-+]?\d+(?:\.\d+)?\s*(?:-|to)\s*[-+]?\d+', inner, re.IGNORECASE):
            return m.group(0)
        if re.search(r'^\s*(?:<|>|<=|>=|up to)\s*\d+', inner, re.IGNORECASE):
            return m.group(0)
        return " "

    cleaned = re.sub(r'\(([^)]*)\)', replace_non_numeric_paren, cleaned)
    return cleaned


def _normalize_ocr_unit_glitches(text: str) -> str:
    """Normalizes unambiguous OCR slash glitches inside clinical unit strings."""
    t = re.sub(r'\bcells[il]cu\.?\s*mm\b', 'cells/cu.mm', text, flags=re.IGNORECASE)
    t = re.sub(r'\blakhs?[il]cu\.?\s*mm\b', 'lakhs/cu.mm', t, flags=re.IGNORECASE)
    t = re.sub(r'\bmillions?[il]cu\.?\s*mm\b', 'millions/cu.mm', t, flags=re.IGNORECASE)
    t = re.sub(r'\bg[m]?[il1]dl\b', 'gm/dl', t, flags=re.IGNORECASE)
    t = re.sub(r'\bam[il1]dl\b', 'gm/dl', t, flags=re.IGNORECASE)
    return t


def _extract_value_and_unit_from_clean(clean_text: str) -> Tuple[Optional[float], Optional[str], bool, float, bool]:
    """
    Extracts (value, unit, is_ocr_ambiguous, confidence, requires_review) from text
    whose reference interval has already been masked out.
    """
    # Normalize OCR slash glitches in units before separating attached digits
    clean_pre = _normalize_ocr_unit_glitches(clean_text)
    # Separate attached units safely (e.g. "12g/dL" -> "12 g/dL") without breaking "10^3/uL"
    work = re.sub(r'(?<![\^*])(\d)(' + UNIT_REGEX + r')', r'\1 \2', clean_pre, flags=re.IGNORECASE)
    work = _strip_leading_descriptors(work)
    # Remove unit exponent text such as "1.73m2" so it isn't parsed as a measured value
    work_for_num = re.sub(r'1\.73\s*m\^?2', ' ', work, flags=re.IGNORECASE)
    # Collapse single-digit split OCR numbers ONLY when immediately followed by a unit, e.g. "1 2 g/dL"
    work_for_num = re.sub(r'(?<![\d.\^*])\b(\d)\s+(\d)\b(?=\s*(?:' + UNIT_REGEX + r'|$))', r'\1\2', work_for_num, flags=re.IGNORECASE)

    val: Optional[float] = None
    printed_unit: Optional[str] = None
    is_ocr_ambiguous = False
    requires_review = False
    confidence = 0.95

    # Match first valid numeric OR OCR-ambiguous alphanumeric numeric token (allowing '|' borders & trailing '.')
    num_iter = re.finditer(
        r'(?:^|[\s:=\(\[\*\|])([<>]?\s*[-+]?[0-9OoIl]+(?:[\.,][0-9OoIl]+)?)\.?(?=$|[\s\)\],;%a-zA-Z/\^\|])',
        work_for_num
    )

    for nm in num_iter:
        raw_tok = nm.group(1).replace("<", "").replace(">", "").strip()
        if not raw_tok:
            continue
        # Must contain at least one real digit [0-9]
        if not any(ch.isdigit() for ch in raw_tok):
            continue

        # Check if this number is actually the "10" in a unit like "10^3/uL" or "10*6/uL"
        after_tok = work_for_num[nm.end(1):]
        if re.match(r'^\s*[\^\*]\s*[369]', after_tok):
            continue

        has_ocr_letter = bool(re.search(r'[OoIl]', raw_tok))
        cleaned_tok = raw_tok.replace('O', '0').replace('o', '0').replace('l', '1').replace('I', '1')
        try:
            val = float(cleaned_tok)
            if has_ocr_letter:
                is_ocr_ambiguous = True
                confidence = 0.70
                requires_review = True
            trailing = work[nm.end(1):] if nm.end(1) <= len(work) else after_tok
            # Extract recognized unit anywhere in clean work text (prioritizing trailing)
            u_match = re.search(UNIT_REGEX, after_tok, re.IGNORECASE) or re.search(UNIT_REGEX, work, re.IGNORECASE)
            if u_match:
                printed_unit = re.sub(r'\s+', '', u_match.group(0)) if '/' in u_match.group(0) and not any(w in u_match.group(0).lower() for w in ['million', 'lakh', 'cell', 'mm']) else u_match.group(0).strip()
            else:
                # Preserve non-standard/unsupported unit token if directly present after value
                raw_u_match = re.match(r'^\s*([a-zA-Z%^µ\*\-/][a-zA-Z0-9%^µ\*\-/]*)', after_tok)
                if raw_u_match:
                    cand_unit = raw_u_match.group(1).strip()
                    non_unit_tokens = {
                        "normal", "high", "low", "abnormal", "critical", "borderline",
                        "negative", "positive", "ref", "interval", "range", "flag",
                        "date", "test", "to", "see", "below", "h", "l", "n",
                        "male", "female", "adult", "child", "children", "men", "women",
                        "infant", "newborn", "boy", "girl"
                    }
                    if cand_unit.lower() not in non_unit_tokens and len(cand_unit) < 25:
                        printed_unit = cand_unit
                        requires_review = True
            break
        except ValueError:
            continue

    # If no value was found, still try extracting unit from clean text
    if val is None:
        u_match = re.search(UNIT_REGEX, work, re.IGNORECASE)
        if u_match:
            printed_unit = u_match.group(0).strip()

    return val, printed_unit, is_ocr_ambiguous, confidence, requires_review


def parse_medical_report_text(raw_text: str) -> Dict[str, Dict[str, Any]]:
    """
    Deterministic Local Medical Parser:
    Scans raw text using pattern matching to extract biomarkers, numeric values,
    units, printed reference intervals, and confidence scores.
    - Isolates multi-test single lines to prevent reference interval cross-contamination.
    - Supports single-line AND multi-line PDF/OCR table layouts seamlessly.
    - Supports negative values, decimal commas, thousands separators, preserves unsupported raw units,
      and flags OCR character substitutions safely.
    """
    extracted: Dict[str, Dict[str, Any]] = {}
    lines = raw_text.splitlines()

    missing_keywords = ["not tested", "pending", "qns", "not detected", "cancelled", "sample rejected"]

    for line_idx, line in enumerate(lines):
        line_clean = normalize_dashes(line.strip())
        if not line_clean:
            continue

        line_matches = _find_line_biomarkers(line_clean)
        if not line_matches:
            continue

        # Process each matched biomarker within its isolated line segment
        for idx, match_info in enumerate(line_matches):
            std_name = match_info["name"]
            meta = match_info["meta"]

            if std_name in extracted or _is_synonym_already_present(std_name, extracted):
                continue

            start_pos = match_info["end"]
            end_pos = line_matches[idx + 1]["start"] if idx + 1 < len(line_matches) else len(line_clean)
            biomarker_segment = line_clean[start_pos:end_pos].strip()

            ref_interval = parse_reference_interval_string(biomarker_segment)
            if not ref_interval and len(line_matches) == 1:
                # If single test on line, check full line (e.g. if interval precedes biomarker)
                ref_interval = parse_reference_interval_string(line_clean)

            clean_after = normalize_unambiguous_decimal_commas(biomarker_segment)
            if ref_interval:
                ref_no_comma = normalize_unambiguous_decimal_commas(ref_interval)
                clean_after = clean_after.replace(ref_no_comma, " ")
                clean_after = clean_after.replace(ref_interval, " ")
            clean_after = re.sub(r'\(\s*\)', ' ', clean_after)

            if any(mk in clean_after.lower() for mk in missing_keywords):
                extracted[std_name] = {
                    "value": None,
                    "source_value": None,
                    "unit": None,
                    "source_unit": None,
                    "assumed_unit": None,
                    "reference_interval": ref_interval,
                    "confidence": 0.50,
                    "requires_review": True,
                    "is_ocr_ambiguous": False,
                    "panel_category": meta["panel"]
                }
                continue

            val, printed_unit, is_ocr_ambiguous, confidence, requires_review = _extract_value_and_unit_from_clean(clean_after)

            # Multi-line lookahead fallback ONLY when single test on line & value/unit/ref is incomplete
            if len(line_matches) == 1 and (val is None or printed_unit is None or ref_interval is None):
                for next_line in lines[line_idx + 1 : line_idx + 6]:
                    cand_raw = normalize_dashes(next_line.strip())
                    if not cand_raw:
                        continue
                    # Stop lookahead immediately upon hitting another biomarker or custom test header
                    if _find_line_biomarkers(cand_raw):
                        break
                    if re.match(r'^[A-Z][a-zA-Z0-9\s\-]+[:=]\s*[-+]?\d', cand_raw) and not re.match(r'^(?:Result|Value|Ref(?:erence)?)\s*[:=]', cand_raw, re.IGNORECASE):
                        break
                    # Skip table headers, metadata, or dates
                    if re.search(r'^(?:TEST|RESULT|FLAG|UNIT|BIOLOGICAL\s+REF(?:ERENCE)?(?:\s+INTERVAL)?|REFERENCE\s+RANGE|METHOD|NORMAL|HIGH|LOW|ABNORMAL|CRITICAL|PATIENT|AGE|GENDER|DATE|PAGE)\b', cand_raw, re.IGNORECASE) and not re.search(r'\d', cand_raw):
                        continue
                    if re.search(r'\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b', cand_raw):
                        continue

                    if any(mk in cand_raw.lower() for mk in missing_keywords):
                        val = None
                        requires_review = True
                        confidence = 0.50
                        break

                    cand_norm = normalize_unambiguous_decimal_commas(cand_raw)
                    cand_ref = parse_reference_interval_string(cand_norm)
                    if cand_ref and ref_interval is None:
                        ref_interval = cand_ref

                    cand_clean = cand_norm
                    if cand_ref:
                        cand_clean = cand_clean.replace(cand_ref, " ")
                        cand_clean = re.sub(r'\(\s*\)', ' ', cand_clean)

                    if val is None or printed_unit is None:
                        c_val, c_unit, c_ocr, c_conf, c_rev = _extract_value_and_unit_from_clean(cand_clean)
                        if val is None and c_val is not None:
                            val = c_val
                            is_ocr_ambiguous = is_ocr_ambiguous or c_ocr
                            confidence = min(confidence, c_conf) if is_ocr_ambiguous else c_conf
                            requires_review = requires_review or c_rev
                        if printed_unit is None and c_unit is not None:
                            printed_unit = c_unit
                        if printed_unit is None:
                            u_m = re.search(UNIT_REGEX, cand_raw, re.IGNORECASE)
                            if u_m:
                                printed_unit = u_m.group(0).strip()

                    if val is not None and printed_unit is not None and ref_interval is not None:
                        break

            # Inherit explicit clinical unit from the row's printed reference column when Units column follows Reference Range
            # (e.g. "MONOCYTES 00 0-6 %"). Keeps test_14 safety: if no unit appears on the row, source_unit stays None.
            if ref_interval:
                u_ref = re.search(UNIT_REGEX, ref_interval, re.IGNORECASE)
                if u_ref:
                    ref_unit_str = u_ref.group(0).strip()
                    if printed_unit is None:
                        printed_unit = ref_unit_str
                    elif requires_review and len(printed_unit) <= 2 and not re.search(UNIT_REGEX, printed_unit, re.IGNORECASE):
                        # Replace 1-2 char stray OCR artifact (e.g. 'S' from '03S') with the row's valid printed unit
                        printed_unit = ref_unit_str
                        if not is_ocr_ambiguous:
                            requires_review = False

            if val is None:
                confidence = min(confidence, 0.50)
                requires_review = True

            extracted[std_name] = {
                "value": val,
                "source_value": val,
                "unit": printed_unit,
                "source_unit": printed_unit,
                "assumed_unit": None,
                "reference_interval": ref_interval,
                "confidence": confidence,
                "requires_review": requires_review or (val is None),
                "is_ocr_ambiguous": is_ocr_ambiguous,
                "panel_category": meta["panel"]
            }

    # Allow unknown custom tests (e.g. "Base Excess: -2.5 mEq/L" or "Custom Test: 45.2 mg/dL")
    custom_line_pattern = r'^([A-Z][a-zA-Z0-9\s\-]+)[:=]\s*([-+]?[0-9]+(?:[\.,][0-9]+)?)\s*([a-zA-Z%^0-9/]*)(?:\s*\((.*?)\))?'
    for line in lines:
        line_clean = normalize_dashes(line.strip())
        c_match = re.match(custom_line_pattern, line_clean)
        if c_match:
            c_name = c_match.group(1).strip()
            c_val_str = normalize_unambiguous_decimal_commas(c_match.group(2))
            try:
                c_val = float(c_val_str)
            except ValueError:
                c_val = None
            raw_c_unit = c_match.group(3).strip()
            c_unit = raw_c_unit or "units"
            c_ref = c_match.group(4).strip() if c_match.group(4) else parse_reference_interval_string(line_clean)

            matches_known = False
            for std_k, std_m in BIOMARKER_MAP.items():
                if std_k in extracted or std_k.lower() == c_name.lower() or any(re.search(pat, c_name, re.IGNORECASE) for pat in std_m["patterns"]):
                    matches_known = True
                    break

            if not matches_known and len(c_name) < 40 and not any(k in c_name.lower() for k in ["patient", "date", "doctor", "report", "method", "result"]):
                req_rev = False
                if raw_c_unit and not re.search(UNIT_REGEX, raw_c_unit, re.IGNORECASE):
                    req_rev = True
                extracted[c_name] = {
                    "value": c_val,
                    "source_value": c_val,
                    "unit": c_unit,
                    "source_unit": raw_c_unit if raw_c_unit else None,
                    "assumed_unit": None,
                    "reference_interval": c_ref,
                    "confidence": 0.90 if c_val is not None else 0.50,
                    "requires_review": req_rev or (c_val is None),
                    "is_ocr_ambiguous": False,
                    "panel_category": "Custom Laboratory Test"
                }

    return extracted
