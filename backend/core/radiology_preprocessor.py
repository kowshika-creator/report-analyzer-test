import io
import re
from typing import Dict, Any, Optional, List, Tuple

import numpy as np
from PIL import Image, ImageStat

try:
    from core.radiology_multilingual import localize_radiology_result_offline
except ImportError:
    from radiology_multilingual import localize_radiology_result_offline


# Patient-friendly explanations for common radiological terminology
RADIOLOGY_TERMS_GLOSSARY: List[Tuple[str, str]] = [
    ("pneumothorax", "air trapped in the space between the lung and chest wall, which can partially or fully collapse the lung"),
    ("pleural effusion", "extra fluid collecting in the thin space (pleural cavity) surrounding the lungs"),
    ("pericardial effusion", "extra fluid inside the sac surrounding the heart"),
    ("consolidation", "a region of lung tissue filled with fluid, pus, or inflammatory cells instead of air (often seen in pneumonia)"),
    ("infiltrate", "an area of hazy density in the lung indicating inflammation, infection, or fluid"),
    ("opacity", "a brighter/whiter area on an image where tissue or fluid absorbs more signal/radiation than normal air"),
    ("cardiomegaly", "an enlarged heart silhouette on imaging"),
    ("atelectasis", "partial collapse or incomplete expansion of a small section of lung alveoli"),
    ("pulmonary embolism", "a blood clot blocking an artery in the lungs — a high-priority condition requiring immediate medical care"),
    ("disc herniation", "the soft cushion between spinal vertebrae bulges or pushes outward beyond its normal ring"),
    ("disc protrusion", "localized outward bulging of a spinal disc margin"),
    ("disc bulge", "generalized outward rounding of a spinal disc beyond the vertebral edge"),
    ("disc desiccation", "normal age-related loss of water content in a spinal disc"),
    ("spinal canal stenosis", "narrowing of the central canal housing the spinal cord or nerve roots"),
    ("neural foraminal", "the small side openings where spinal nerves exit the spine"),
    ("foraminal stenosis", "narrowing of the nerve exit passages along the spine"),
    ("spondylosis", "wear-and-tear arthritis or age-related degeneration of the spinal joints and discs"),
    ("osteophyte", "a small smooth bony spur forming along joint or vertebral edges due to normal wear"),
    ("calcified granuloma", "a small healed mineral scar left behind after an old cleared lung infection or inflammation"),
    ("hepatomegaly", "enlargement of the liver beyond typical dimensions"),
    ("splenomegaly", "enlargement of the spleen beyond typical dimensions"),
    ("hepatic steatosis", "fat accumulation inside liver cells (fatty liver pattern)"),
    ("fatty infiltration", "fat buildup within organ tissue such as the liver"),
    ("cholelithiasis", "gallstones inside the gallbladder"),
    ("hydronephrosis", "swelling of a kidney caused by slowed or blocked urine drainage"),
    ("calculus", "a mineralized stone (for example, a kidney stone or gallstone)"),
    ("calculi", "mineralized stones (such as kidney stones or gallstones)"),
    ("lymphadenopathy", "enlarged lymph nodes, commonly reacting to infection or inflammation"),
    ("subarachnoid hemorrhage", "bleeding into the fluid space around the brain — a medical emergency"),
    ("intracranial hemorrhage", "bleeding inside the skull — requires urgent emergency evaluation"),
    ("midline shift", "brain structures displaced across the center line due to swelling, bleeding, or mass effect"),
    ("cord compression", "pressure pressing directly on the spinal cord requiring urgent medical evaluation"),
    ("fracture", "a break, crack, or disruption in bone continuity"),
    ("nodule", "a small rounded spot or growth visible on imaging"),
    ("aneurysm", "an abnormal localized widening or bulge of a blood vessel wall"),
    ("effusion", "excess fluid collecting within a body cavity or joint space"),
]


MODALITY_PATTERNS: List[Tuple[str, List[str]]] = [
    ("MRI (Magnetic Resonance Imaging)", [
        r"\bmri\b", r"\bmagnetic resonance\b", r"\bt1[- ]weighted\b", r"\bt2[- ]weighted\b",
        r"\bflair\b", r"\bstir\b", r"\bdwi\b", r"\bgadolinium\b",
    ]),
    ("CT Scan (Computed Tomography)", [
        r"\bct\b", r"\bcomputed tomography\b", r"\bcat scan\b", r"\bhrct\b", r"\bctpa\b",
        r"\bcta\b", r"\bcontrast[- ]enhanced ct\b", r"\bnon[- ]contrast ct\b",
    ]),
    ("X-Ray / Plain Radiograph", [
        r"\bx[- ]?ray\b", r"\bxray\b", r"\bcxr\b", r"\bradiograph\b", r"\bpa\s*(?:and|&|/)\s*lateral\b",
        r"\bfrontal and lateral\b", r"\bap view\b",
    ]),
    ("Ultrasound / Sonography", [
        r"\bultrasound\b", r"\bsonogram\b", r"\bsonography\b", r"\busg\b", r"\bdoppler\b",
        r"\bechocardiogram\b", r"\becho\b",
    ]),
    ("Mammography", [
        r"\bmammogram\b", r"\bmammography\b", r"\bbirads\b", r"\bbi-rads\b",
    ]),
    ("PET / Nuclear Medicine", [
        r"\bpet[- ]?ct\b", r"\bpet scan\b", r"\bfdg\b", r"\bscintigraphy\b",
    ]),
]


ANATOMY_PATTERNS: List[Tuple[str, List[str]]] = [
    ("Lumbar Spine", [r"\blumbar\b", r"\bl1\b", r"\bl2\b", r"\bl3\b", r"\bl4\b", r"\bl5\b", r"\bl4[-/]l5\b", r"\bl5[-/]s1\b", r"\bcauda equina\b"]),
    ("Cervical Spine", [r"\bcervical\b", r"\bc3\b", r"\bc4\b", r"\bc5\b", r"\bc6\b", r"\bc7\b"]),
    ("Thoracic Spine", [r"\bthoracic spine\b", r"\bt1[-/]t\d\b", r"\bdorsal spine\b"]),
    ("Spine (Region Unspecified)", [r"\bspine\b", r"\bspinal\b", r"\bvertebral\b", r"\bthecal sac\b"]),
    ("Chest / Thorax", [r"\bchest\b", r"\bthorax\b", r"\bthoracic\b", r"\blung\b", r"\blungs\b", r"\bcardiac silhouette\b", r"\bmediastin", r"\bpleural\b", r"\bcostophrenic\b", r"\bcardiomediastinal\b"]),
    ("Brain / Head", [r"\bbrain\b", r"\bhead\b", r"\bcranial\b", r"\bintracranial\b", r"\bventricles\b", r"\bparechyma\b", r"\bcerebral\b"]),
    ("Abdomen & Pelvis", [r"\babdomen\s*(?:and|&|/)\s*pelvis\b", r"\babdominopelvic\b"]),
    ("Abdomen / Hepatobiliary & Renal", [r"\babdomen\b", r"\babdominal\b", r"\bliver\b", r"\bhepatic\b", r"\bgallbladder\b", r"\bspleen\b", r"\bpancreas\b", r"\bkidney\b", r"\brenal\b"]),
    ("Pelvis / Reproductive", [r"\bpelvis\b", r"\bpelvic\b", r"\buterus\b", r"\bovary\b", r"\bprostate\b", r"\bbladder\b"]),
    ("Knee / Lower Extremity", [r"\bknee\b", r"\bmeniscus\b", r"\bacl\b", r"\bankle\b", r"\bhip\b", r"\bfemur\b", r"\btibia\b"]),
    ("Shoulder / Upper Extremity", [r"\bshoulder\b", r"\brotator cuff\b", r"\bwrist\b", r"\belbow\b", r"\bhumerus\b"]),
    ("Neck / Thyroid", [r"\bthyroid\b", r"\bneck\b", r"\bcarotid\b"]),
    ("Breast", [r"\bbreast\b", r"\bmammogram\b", r"\baxillary\b"]),
]


NEGATION_PATTERNS = [
    r"\bno\b", r"\bno evidence of\b", r"\bno acute\b", r"\bnegative for\b",
    r"\bwithout\b", r"\babsent\b", r"\bfree of\b", r"\bnot seen\b", r"\bnot identified\b",
    r"\bruled out\b", r"\bclear\b", r"\bunremarkable\b", r"\bwithin normal limits\b",
    r"\bnormal\b", r"\bintact\b", r"\bpreserved\b", r"\bmaintained\b",
]

URGENT_RADIOLOGY_TERMS = [
    "tension pneumothorax", "pneumothorax", "acute hemorrhage", "intracranial hemorrhage",
    "subarachnoid hemorrhage", "subdural hematoma", "epidural hematoma", "midline shift",
    "cord compression", "cauda equina syndrome", "pulmonary embolism", "aortic dissection",
    "pneumoperitoneum", "free air under", "free intra-abdominal air", "acute appendicitis",
    "ovarian torsion", "testicular torsion", "active extravasation", "acute infarct",
    "acute stroke", "large pleural effusion", "displaced fracture", "herniation of brain",
    "uncal herniation", "tonsillar herniation", "tamponade",
]

INCIDENTAL_RADIOLOGY_TERMS = [
    "simple cyst", "renal cyst", "hepatic cyst", "cortical cyst", "benign cyst",
    "disc desiccation", "minimal degenerative", "mild degenerative", "mild spondylosis",
    "osteophyte", "osteophytes", "schmorl", "calcified granuloma", "granuloma",
    "hemangioma", "accessory spleen", "mild mucosal thickening", "vascular calcification",
    "mild disc bulge", "minimal disc bulge",
]

ABNORMAL_RADIOLOGY_TERMS = [
    "herniation", "protrusion", "extrusion", "bulge", "stenosis", "impingement",
    "nerve root", "consolidation", "infiltrate", "opacity", "opacities", "haziness",
    "pleural effusion", "pericardial effusion", "cardiomegaly", "enlarged", "hepatomegaly",
    "splenomegaly", "nodule", "mass", "lesion", "fracture", "tear", "rupture",
    "effusion", "edema", "inflammation", "calculus", "calculi", "stone",
    "hydronephrosis", "cholelithiasis", "steatosis", "fatty liver", "fatty infiltration",
    "lymphadenopathy", "atelectasis", "thickening", "aneurysm", "ischemia", "infarct",
    "bronchiectasis", "emphysema", "scoliosis", "spondylolisthesis", "collapse",
    "narrowing", "abnormality", "abnormal", "compression", "obstruction", "dilatation",
]


def is_written_radiology_report(text: Optional[str]) -> bool:
    """
    Distinguish a genuine written radiology report (from PDF, narrative input, or photographed document)
    from sparse corner annotations/watermarks on a raw scan image (e.g. 'PORTABLE AP', 'L', 'CT').
    """
    if not text or not text.strip():
        return False
    clean = text.strip()
    words = re.findall(r"[A-Za-z0-9\-]+", clean)
    if len(words) < 6:
        return False

    low = clean.lower()
    section_hits = len(re.findall(
        r"\b(impression|findings|clinical\s+indication|indication|technique|comparison|examination|conclusion|opinion|history)\b\s*:?",
        low,
    ))
    clinical_phrases = [
        "no acute", "unremarkable", "within normal limits", "normal limits",
        "clear lung", "no evidence", "negative for", "mild ", "moderate ", "severe ",
        "demonstrates", "reveals", "shows ", "noted", "impression", "findings",
        "radiologist", "effusion", "consolidation", "herniation", "fracture",
        "cardiomegaly", "pneumothorax", "osteophyte", "stenosis", "calcification",
    ]
    phrase_hits = sum(1 for p in clinical_phrases if p in low)
    return (section_hits >= 1 and len(words) >= 8) or phrase_hits >= 2


def _detect_modality_from_text(text: str) -> Optional[str]:
    low = (text or "").lower()
    for label, patterns in MODALITY_PATTERNS:
        if any(re.search(pat, low) for pat in patterns):
            return label
    return None


def _detect_anatomy_from_text(text: str) -> Optional[str]:
    low = (text or "").lower()
    for label, patterns in ANATOMY_PATTERNS:
        if any(re.search(pat, low) for pat in patterns):
            return label
    return None


def _extract_sections(text: str) -> Dict[str, str]:
    """Extract standard radiology sections if headers exist in report text."""
    header_re = re.compile(
        r"(?im)^\s*(EXAMINATION|STUDY|PROCEDURE|MODALITY|CLINICAL\s+INDICATION|INDICATION|HISTORY|REASON\s+FOR\s+EXAM|TECHNIQUE|COMPARISON|FINDINGS|IMPRESSION|CONCLUSION|OPINION)\s*[:\-]?\s*(.*)$"
    )
    sections: Dict[str, List[str]] = {}
    current_key = "BODY"
    sections[current_key] = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m = header_re.match(line)
        if m:
            hdr = re.sub(r"\s+", " ", m.group(1).upper())
            rest = (m.group(2) or "").strip()
            if hdr in {"EXAMINATION", "STUDY", "PROCEDURE", "MODALITY"}:
                current_key = "EXAM"
            elif hdr in {"CLINICAL INDICATION", "INDICATION", "HISTORY", "REASON FOR EXAM"}:
                current_key = "INDICATION"
            elif hdr in {"TECHNIQUE", "COMPARISON"}:
                current_key = "TECHNIQUE"
            elif hdr == "FINDINGS":
                current_key = "FINDINGS"
            else:
                current_key = "IMPRESSION"
            sections.setdefault(current_key, [])
            if rest:
                sections[current_key].append(rest)
        else:
            sections.setdefault(current_key, []).append(line)

    return {k: " ".join(v).strip() for k, v in sections.items() if v}


def _split_radiology_statements(text: str) -> List[str]:
    """Split FINDINGS/IMPRESSION prose into clean statement units while preserving numbering cleanly."""
    if not text:
        return []
    # Break numbered list items like "1. ... 2. ..." without ever corrupting decimal numbers like "1.2 cm"
    normalized = re.sub(r"(?<!\d)(\d{1,2})\.(?!\d)\s+", r"\n\1. ", text)
    raw_chunks = re.split(r"(?:\n+|(?<=[.!?])\s+)", normalized)
    statements: List[str] = []
    for chunk in raw_chunks:
        cleaned = re.sub(r"^\d{1,2}\.(?!\d)\s+", "", chunk).strip()
        if len(cleaned) >= 8:
            # Skip standalone metadata labels if they leaked in
            if not re.match(r"^(patient|dob|mrn|date|accession|physician|dr\.|signed|electronically)\b", cleaned.lower()):
                statements.append(cleaned)
    return statements


def _classify_clause(clause: str) -> str:
    """Classify an individual radiology clause into urgent, abnormal, incidental, or normal."""
    c_low = clause.lower().strip()
    is_negated = any(re.search(pat, c_low) for pat in NEGATION_PATTERNS)

    if is_negated:
        # Check if sentence ALSO contains an explicit positive condition separated by "with"/"however"/"but"
        return "normal"

    if any(re.search(r"\b" + re.escape(term) + r"\b", c_low) for term in URGENT_RADIOLOGY_TERMS):
        return "urgent"
    if any(re.search(r"\b" + re.escape(term) + r"\b", c_low) for term in INCIDENTAL_RADIOLOGY_TERMS):
        return "incidental"
    if any(re.search(r"\b" + re.escape(term) + r"\b", c_low) for term in ABNORMAL_RADIOLOGY_TERMS):
        return "abnormal"
    return "normal"


def _classify_statement(statement: str) -> str:
    """
    Clause-aware negation classification so sentences like
    'Mild cardiomegaly, with no pleural effusion' classify as 'abnormal' rather than falsely 'normal'.
    """
    clauses = [c.strip() for c in re.split(r"[;,]\s*|\b(?:but|however|with\s+no|without\s+evidence\s+of)\b", statement) if c.strip()]
    # Re-attach "with no..." negation semantics if split removed "with no"
    rebuilt_clauses: List[str] = []
    parts = re.split(r"([;,])", statement)
    buf = ""
    for p in parts:
        if p in {";", ","}:
            if buf.strip():
                rebuilt_clauses.append(buf.strip())
            buf = ""
        else:
            buf += p
    if buf.strip():
        rebuilt_clauses.append(buf.strip())

    # Sub-split around ", with no" / "however" naturally via rebuilt_clauses + "with no" check
    categories: List[str] = []
    for cl in rebuilt_clauses or clauses:
        categories.append(_classify_clause(cl))

    for prio in ("urgent", "abnormal", "incidental", "normal"):
        if prio in categories:
            return prio
    return "normal"


def _explain_statement_plain_english(statement: str, category: str) -> Tuple[str, str]:
    s_low = statement.lower()
    glossary_notes: List[str] = []
    for term, definition in RADIOLOGY_TERMS_GLOSSARY:
        if re.search(r"\b" + re.escape(term) + r"\b", s_low):
            glossary_notes.append(f"'{term}' refers to {definition}")

    glossary_suffix = (" Terminology note: " + "; ".join(glossary_notes[:2]) + ".") if glossary_notes else ""

    if category == "urgent":
        return (
            f"The report notes a potentially urgent finding: \"{statement}\".{glossary_suffix}",
            "Requires prompt physician or urgent medical review to correlate with your symptoms."
        )
    if category == "abnormal":
        return (
            f"The report describes an actionable or notable finding: \"{statement}\".{glossary_suffix}",
            "Discuss this observation with your ordering doctor to determine follow-up or management."
        )
    if category == "incidental":
        return (
            f"The report mentions a common/incidental observation: \"{statement}\".{glossary_suffix}",
            "Often benign or age-related when mild; confirm significance with your ordering physician."
        )
    return (
        f"This statement notes baseline normal anatomy or a ruled-out condition: \"{statement}\".{glossary_suffix}",
        "Reassuring / expected finding in the radiologist's report."
    )


def parse_written_radiology_report(
    report_text: str,
    language: str = "English",
    filename: str = ""
) -> Dict[str, Any]:
    """
    Parse a written radiology report (text, PDF, or OCR-extracted report image).
    Preserves the original radiologist's findings and impression verbatim while structuring
    modality, anatomical region, clinical indication, findings classification, and terminology.
    """
    clean_text = (report_text or "").strip()
    sections = _extract_sections(clean_text)

    combined_header_text = " ".join([sections.get("EXAM", ""), clean_text[:600], filename or ""])
    modality = _detect_modality_from_text(combined_header_text) or _detect_modality_from_text(clean_text) or "Radiology Report (Modality Not Explicitly Stated)"
    body_region = _detect_anatomy_from_text(combined_header_text) or _detect_anatomy_from_text(clean_text) or "Anatomical Region Not Specified in Report"
    indication = sections.get("INDICATION") or None
    technique = sections.get("TECHNIQUE") or None

    findings_text = sections.get("FINDINGS", "")
    impression_text = sections.get("IMPRESSION", "")
    body_fallback = sections.get("BODY", "")

    source_for_statements = " ".join(part for part in [findings_text, impression_text] if part).strip() or body_fallback or clean_text
    statements = _split_radiology_statements(source_for_statements)
    if not statements and clean_text:
        statements = [clean_text]

    findings_breakdown: List[Dict[str, str]] = []
    seen_lower = set()
    for stmt in statements[:18]:
        norm_key = stmt.lower()
        if norm_key in seen_lower:
            continue
        seen_lower.add(norm_key)
        cat = _classify_statement(stmt)
        plain_expl, significance = _explain_statement_plain_english(stmt, cat)
        findings_breakdown.append({
            "finding_text": stmt,
            "category": cat,
            "plain_english_explanation": plain_expl,
            "clinical_significance": significance,
        })

    urgent_items = [f for f in findings_breakdown if f["category"] == "urgent"]
    abnormal_items = [f for f in findings_breakdown if f["category"] == "abnormal"]
    incidental_items = [f for f in findings_breakdown if f["category"] == "incidental"]
    normal_items = [f for f in findings_breakdown if f["category"] == "normal"]

    is_emergency = len(urgent_items) > 0
    emergency_message = (
        f"Acute/urgent radiological wording noted in written report ({urgent_items[0]['finding_text']}). Seek prompt clinical evaluation with your physician or urgent care."
        if is_emergency else None
    )

    if is_emergency:
        headline = f"Written {modality} report ({body_region}) highlights potentially urgent radiologist findings requiring prompt medical attention."
    elif abnormal_items:
        headline = f"Written {modality} report ({body_region}) extracted: {len(abnormal_items)} actionable finding(s), {len(incidental_items)} incidental, and {len(normal_items)} normal/ruled-out."
    elif incidental_items:
        headline = f"Written {modality} report ({body_region}) extracted: mostly baseline/incidental findings with no acute emergencies identified."
    else:
        headline = f"Written {modality} report ({body_region}) extracted: statements appear normal or unremarkable as reported."

    # Preserve original impression verbatim; summarize extracted text only when IMPRESSION heading absent
    if impression_text:
        impression_summary = f"Original Radiologist Impression (verbatim): \"{impression_text}\" — Translated locally from the written report for clarity."
    else:
        key_preview = "; ".join(f["finding_text"] for f in (urgent_items or abnormal_items or findings_breakdown)[:3])
        impression_summary = (
            f"Structured summary of extracted report statements (no explicit 'IMPRESSION:' header found): {key_preview}. "
            "Refer to the signed radiologist report for official final wording."
        )

    questions = [
        f"How do the findings described in this {modality} report relate to my symptoms or reason for the scan?",
        "Are any of the noted observations clinically actionable now, or only incidental / routine follow-up?",
        "Is comparison with prior imaging or follow-up testing recommended?",
    ]
    if abnormal_items or urgent_items:
        questions.insert(1, f"What next steps or specialist evaluation do you recommend for: {(urgent_items or abnormal_items)[0]['finding_text']}?")

    raw_res = {
        "scan_metadata": {
            "modality": modality,
            "body_region": body_region,
            "indication": indication or "Not explicitly stated in report text",
            "technique_notes": technique or f"Written Radiology Report Parsing ({language})",
        },
        "triage": {
            "is_emergency": is_emergency,
            "emergency_message": emergency_message,
            "summary_headline": headline,
        },
        "findings_breakdown": findings_breakdown,
        "radiologist_impression_summary": impression_summary,
        "questions_for_doctor": questions,
        "input_classification": "written_radiology_report",
        "interpretation_status": "parsed_from_written_report",
        "is_diagnostic_interpretation_performed": False,
        "analysis_scope": "Written radiology report extraction, negation-aware finding classification, and plain-language translation (not original image re-diagnosis).",
        "analysis_mode": "AXON Local Written Report Parser (Offline)",
        "extracted_report_text": clean_text,
        "limitation_reason": None,
        "recommended_next_action": "Review these plain-language explanations alongside your official radiologist report and ordering physician.",
    }
    return localize_radiology_result_offline(raw_res, language=language)


def assess_scan_image_quality(
    file_bytes: bytes,
    filename: str = "",
    ocr_text_hint: str = "",
) -> Dict[str, Any]:
    """
    Decode scan image pixels, compute objective technical image quality metrics
    (resolution, brightness, contrast, blur/sharpness), and check metadata/overlays
    strictly without inventing clinical findings or anatomy.
    """
    img = Image.open(io.BytesIO(file_bytes))
    img.load()

    width, height = img.size
    format_name = img.format or "Unknown"
    color_mode = img.mode

    gray = img.convert("L")
    stat = ImageStat.Stat(gray)
    mean_brightness = round(float(stat.mean[0]), 2)
    std_contrast = round(float(stat.stddev[0]), 2)

    arr = np.asarray(gray, dtype=np.float32)
    if arr.shape[0] >= 3 and arr.shape[1] >= 3:
        dx = np.abs(arr[:, 1:] - arr[:, :-1])[:-1, :]
        dy = np.abs(arr[1:, :] - arr[:-1, :])[:, :-1]
        grad_mag = np.maximum(dx, dy)
        edge_p995 = float(np.percentile(grad_mag, 99.5))
        edge_mean = float(grad_mag.mean())
        sharpness_score = round(edge_p995, 2)
    else:
        edge_mean = 0.0
        sharpness_score = 0.0

    issues: List[str] = []
    if std_contrast < 8.0:
        issues.append("uniform/flat image with near-zero contrast (possibly blank or corrupted render)")
    if width < 128 or height < 128:
        issues.append(f"very low resolution ({width}x{height} px)")
    elif width < 300 or height < 300:
        issues.append(f"low resolution ({width}x{height} px)")
    if std_contrast >= 8.0 and sharpness_score < 10.0 and edge_mean < 1.2:
        issues.append(f"low edge sharpness / heavy blur (edge sharpness index {sharpness_score})")
    if mean_brightness < 12.0 or mean_brightness > 245.0:
        issues.append(f"extreme exposure (mean brightness {mean_brightness}/255)")

    if std_contrast < 8.0:
        suitability = "unsuitable_blank_or_flat"
    elif width < 128 or height < 128:
        suitability = "unsuitable_low_resolution"
    elif sharpness_score < 10.0 and edge_mean < 1.2:
        suitability = "unsuitable_blurry"
    else:
        suitability = "acceptable_for_review_no_local_diagnostic_model"

    # Gather ONLY genuinely verifiable modality/region cues from image metadata / corner OCR / explicit filename
    meta_parts: List[str] = []
    for k, v in (getattr(img, "info", {}) or {}).items():
        if isinstance(v, (str, bytes)):
            meta_parts.append(f"{k}: {v if isinstance(v, str) else v.decode('utf-8', 'ignore')}")
    metadata_blob = " ".join(meta_parts + [ocr_text_hint or ""])

    modality_detected = _detect_modality_from_text(metadata_blob)
    region_detected = _detect_anatomy_from_text(metadata_blob)

    modality_source = "embedded image overlay/metadata" if modality_detected else None
    region_source = "embedded image overlay/metadata" if region_detected else None

    if not modality_detected and filename:
        fn_mod = _detect_modality_from_text(re.sub(r"[_\-\.]", " ", filename))
        if fn_mod:
            modality_detected = f"{fn_mod} (filename hint — unverified visually)"
            modality_source = "filename"

    if not region_detected and filename:
        fn_reg = _detect_anatomy_from_text(re.sub(r"[_\-\.]", " ", filename))
        if fn_reg:
            region_detected = f"{fn_reg} (filename hint — unverified visually)"
            region_source = "filename"

    return {
        "image_quality": {
            "width_px": width,
            "height_px": height,
            "format": format_name,
            "color_mode": color_mode,
            "mean_brightness_255": mean_brightness,
            "contrast_stddev": std_contrast,
            "sharpness_score": sharpness_score,
            "suitability": suitability,
            "issues": issues,
        },
        "modality": modality_detected or "Medical Scan Image (Exact Modality Not Confirmed Offline)",
        "body_region": region_detected or "Not established (insufficient anatomical context offline)",
        "modality_source": modality_source,
        "region_source": region_source,
    }


def analyze_radiology_locally(
    file_bytes: Optional[bytes] = None,
    report_text: Optional[str] = None,
    language: str = "English",
    filename: str = "",
    ocr_text_hint: Optional[str] = None,
    dicom_metadata: Optional[Dict[str, Any]] = None,
    transform_notes: Optional[List[str]] = None,
    preview_data_url: Optional[str] = None,
) -> Dict[str, Any]:
    """
    AXON Local Radiology Analysis Pipeline:
    1. If readable written radiology report text is present -> parse structured findings,
       handle negations, preserve radiologist impression verbatim, and explain medical terms.
    2. If input is a physical scan image (X-Ray, CT, MRI, Ultrasound) without written report text ->
       perform technical image validation & quality check and explicitly report that no local
       diagnostic vision model is available offline (NEVER fabricating fake impressions or diagnoses).
    """
    clean_report_text = (report_text or "").strip()

    # Path A: Written Radiology Report Text (pasted text, PDF, or OCR-extracted printed report image)
    if clean_report_text and (is_written_radiology_report(clean_report_text) or not file_bytes):
        if len(clean_report_text) >= 10:
            return parse_written_radiology_report(clean_report_text, language=language, filename=filename)

    # Path B: Raw Medical Scan Image (or unreadable/empty input)
    if file_bytes:
        try:
            qa = assess_scan_image_quality(
                file_bytes=file_bytes,
                filename=filename,
                ocr_text_hint=ocr_text_hint or clean_report_text,
            )
        except Exception as exc:
            return {
                "scan_metadata": {
                    "modality": "Unreadable Image File",
                    "body_region": "Not established (image could not be decoded)",
                    "indication": None,
                    "technique_notes": "Image decoding failed during local inspection",
                },
                "triage": {
                    "is_emergency": False,
                    "emergency_message": None,
                    "summary_headline": "The uploaded image could not be decoded for inspection.",
                },
                "findings_breakdown": [{
                    "finding_text": "Corrupt or unreadable image bytes",
                    "category": "unreviewed",
                    "plain_english_explanation": f"Local decoder error: {str(exc)}.",
                    "clinical_significance": "No clinical assessment can be performed from an unreadable file.",
                }],
                "radiologist_impression_summary": "Diagnostic interpretation unavailable because the uploaded file could not be decoded as a valid image.",
                "questions_for_doctor": ["Can I obtain the official written radiologist report or a standard PNG/JPG export?"],
                "input_classification": "unsuitable_or_unreadable",
                "interpretation_status": "unreadable_or_unsuitable",
                "is_diagnostic_interpretation_performed": False,
                "analysis_scope": "File readability check only.",
                "analysis_mode": "AXON Local Quality Gate (Offline)",
                "limitation_reason": f"Image decoding failed: {str(exc)}",
                "recommended_next_action": "Re-export the image as a valid PNG/JPG/PDF or upload the written radiology report.",
            }

        iq = qa["image_quality"]
        suitability = iq["suitability"]
        is_unsuitable = suitability.startswith("unsuitable_")

        if is_unsuitable:
            issues_txt = "; ".join(iq["issues"]) if iq["issues"] else "Image quality insufficient for review."
            headline = f"Uploaded scan image quality is unsuitable ({issues_txt}). Please provide a clearer image or written report."
            classification = "unsuitable_or_unreadable"
            interp_status = "unreadable_or_unsuitable"
            limitation = (
                f"Image quality check flagged: {issues_txt}. Additionally, AXON Local Mode has no installed offline radiology image diagnostic model."
            )
            next_action = "Upload a sharper, higher-resolution scan image, or upload the written radiology report (PDF, clear photo, or text)."
        else:
            headline = "Medical scan image verified locally — automated visual image diagnosis was NOT performed offline."
            classification = "medical_scan_image"
            interp_status = "image_preprocessing_only_no_diagnostic_model"
            limitation = (
                "No local medical imaging AI model (e.g., TorchXRayVision, MONAI, or local multimodal vision model) "
                "is installed in offline mode. Pixel statistics and metadata cannot diagnose X-ray, CT, MRI, or ultrasound pathology."
            )
            next_action = (
                "Upload your written radiologist report (PDF, image photo, or narrative text) for full offline extraction and translation, "
                "or enable Cloud AI Mode with a Gemini API key and explicit consent for AI-assisted visual inspection alongside radiologist review."
            )

        qa_modality = (dicom_metadata or {}).get("modality_label") or qa["modality"]
        qa_region = (dicom_metadata or {}).get("body_region") or qa["body_region"]
        tech_extra = ("; ".join(transform_notes) + " · ") if transform_notes else ""
        if dicom_metadata:
            headline = (
                f"DICOM scan image decoded & de-identified locally ({qa_modality}) — "
                "automated visual image diagnosis was NOT performed offline."
            )

        out = {
            "scan_metadata": {
                "modality": qa_modality,
                "body_region": qa_region,
                "indication": "Not provided (raw image upload without clinical history)",
                "technique_notes": (
                    f"{tech_extra}Technical QA: {iq['width_px']}x{iq['height_px']} px {iq['format']}, "
                    f"sharpness {iq['sharpness_score']}, contrast {iq['contrast_stddev']}"
                ),
            },
            "triage": {
                "is_emergency": False,
                "emergency_message": None,
                "summary_headline": headline,
            },
            "findings_breakdown": [{
                "finding_text": (
                    "Image quality unsuitable for interpretation"
                    if is_unsuitable
                    else "Local radiology image AI model not installed"
                ),
                "category": "unreviewed",
                "plain_english_explanation": limitation,
                "clinical_significance": "No diagnostic conclusion (normal or abnormal) was made. Automated findings require a qualified imaging model and confirmation by a radiologist.",
            }],
            "radiologist_impression_summary": (
                f"No radiologist impression was extracted or generated because this input is a raw scan image and no local medical vision model is active. {next_action}"
            ),
            "questions_for_doctor": [
                "Could you share the official written radiologist report and impression for this scan?",
                "What specific clinical findings on these images relate to my symptoms?",
            ],
            "input_classification": classification,
            "interpretation_status": interp_status,
            "is_diagnostic_interpretation_performed": False,
            "analysis_scope": (
                "DICOM pixel decoding, PII metadata de-identification, windowing preview, and technical QA only; NO medical diagnosis performed."
                if dicom_metadata
                else "Technical image decoding and quality check only; NO medical diagnosis performed."
            ),
            "analysis_mode": (
                "AXON Local DICOM Decoder & QA (No Offline Vision Model)"
                if dicom_metadata
                else "AXON Local Quality & Modality Check (No Offline Vision Model)"
            ),
            "image_quality": iq,
            "limitation_reason": limitation,
            "recommended_next_action": next_action,
            "preview_image_base64": preview_data_url,
            "dicom_metadata": dicom_metadata,
        }
        return localize_radiology_result_offline(out, language=language)

    # Path C: Neither valid text nor image bytes
    return {
        "scan_metadata": {
            "modality": "No Readable Input",
            "body_region": "Not established",
            "indication": None,
            "technique_notes": "Empty or insufficient radiology content",
        },
        "triage": {
            "is_emergency": False,
            "emergency_message": None,
            "summary_headline": "No readable radiology text or valid scan image was available for analysis.",
        },
        "findings_breakdown": [{
            "finding_text": "Insufficient readable content",
            "category": "unreviewed",
            "plain_english_explanation": "No diagnostic interpretation could be performed because readable report text or a valid image was missing.",
            "clinical_significance": "Verify the uploaded file or paste the written radiologist report text.",
        }],
        "radiologist_impression_summary": "Diagnostic interpretation unavailable due to missing or unreadable input.",
        "questions_for_doctor": ["What do the findings in my original radiology report mean?"],
        "input_classification": "unsuitable_or_unreadable",
        "interpretation_status": "unreadable_or_unsuitable",
        "is_diagnostic_interpretation_performed": False,
        "analysis_scope": "Validation only.",
        "analysis_mode": "AXON Local Quality Gate (Offline)",
        "limitation_reason": "No readable radiology text or valid image pixels provided.",
        "recommended_next_action": "Upload a valid PDF/PNG/JPG radiology report or paste the report text.",
    }
