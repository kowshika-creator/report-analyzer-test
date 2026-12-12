import io
import os
import re
import shutil
from typing import Tuple, Optional, Dict, Any, List
from PIL import Image, ImageEnhance, ImageFilter, ImageOps
import numpy as np


class ExtractionResult(tuple):
    """
    Backward-compatible 3-tuple subclass: (raw_text, ocr_engine_used, is_mock_fallback)
    with structured diagnostic attributes for robust error reporting and offline auditing.
    """
    def __new__(cls, text: str, engine: str, is_fallback: bool, error_code: Optional[str] = None):
        return super().__new__(cls, (text, engine, is_fallback))

    def __init__(self, text: str, engine: str, is_fallback: bool, error_code: Optional[str] = None):
        self.text = text
        self.engine = engine
        self.is_fallback = is_fallback
        self.error_code = error_code


def check_tesseract_operational() -> Tuple[bool, Optional[str]]:
    """
    Verifies whether the Tesseract OCR binary is installed and executable on the host system.
    Returns: (is_operational, executable_path_or_none)
    """
    try:
        import pytesseract
        cmd = shutil.which("tesseract")
        if cmd:
            try:
                pytesseract.get_tesseract_version()
                return True, cmd
            except Exception:
                pass

        for cand in [
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            os.path.expanduser(r"~\AppData\Local\Programs\Tesseract-OCR\tesseract.exe"),
            os.path.expanduser(r"~\AppData\Local\Tesseract-OCR\tesseract.exe")
        ]:
            if os.path.exists(cand):
                try:
                    pytesseract.pytesseract.tesseract_cmd = cand
                    pytesseract.get_tesseract_version()
                    return True, cand
                except Exception:
                    continue
    except Exception:
        pass
    return False, None


def check_easyocr_operational() -> Tuple[bool, Optional[str]]:
    """
    Verifies whether EasyOCR and its local models are available.
    Returns: (is_operational, engine_name_or_none)
    """
    try:
        import easyocr
        return True, "EasyOCR Local Engine"
    except Exception:
        return False, None


def get_ocr_engine_status() -> Dict[str, Any]:
    """
    Evaluates whether local/offline OCR dependencies are installed and operational.
    Prevents claiming offline OCR capability when required executables or model weights are missing.
    """
    tess_ok, tess_path = check_tesseract_operational()
    easy_ok, easy_name = check_easyocr_operational()
    has_offline = tess_ok or easy_ok
    primary = "Tesseract Local OCR" if tess_ok else ("EasyOCR Local Engine" if easy_ok else "None")

    return {
        "tesseract_available": tess_ok,
        "tesseract_path": tess_path,
        "easyocr_available": easy_ok,
        "has_offline_ocr": has_offline,
        "primary_engine": primary,
        "supported_offline_formats": (
            ["Searchable PDF (.pdf)", "Scanned PDF (.pdf)", "Image (.png, .jpg, .jpeg, .webp)", "Text (.txt)"]
            if has_offline else
            ["Searchable PDF (.pdf)", "Text (.txt)"]
        )
    }


def _upscale_for_ocr(image: Image.Image) -> Image.Image:
    """Upscales small scan/photo images cleanly to ~3x (max 3240px width) for crisp OCR legibility."""
    rgb = image.convert("RGB")
    w, h = rgb.size
    if w < 1800:
        scale = min(3.0, 3240.0 / max(w, 1))
        rgb = rgb.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
    return rgb


def preprocess_image(image_bytes: bytes, channel: str = "v") -> Image.Image:
    """
    Applies illumination-preserving image preprocessing (Upscaling, HSV V-channel or Grayscale,
    and gentle autocontrast) to maximize OCR character legibility while resisting paper shadows,
    light watermarks, and pen marks.
    """
    if image_bytes.startswith(b"%PDF"):
        raise ValueError("Cannot preprocess raw PDF binary as an image directly.")
    try:
        image = Image.open(io.BytesIO(image_bytes))
        up_rgb = _upscale_for_ocr(image)
        if channel == "v":
            # Value channel (max RGB) washes out light-colored watermarks/yellow/pink highlights
            v_arr = np.array(up_rgb, dtype=np.uint8).max(axis=2)
            gray = Image.fromarray(v_arr)
        else:
            gray = up_rgb.convert("L")
        return ImageOps.autocontrast(gray, cutoff=0.5)
    except Exception as e:
        raise ValueError(f"Failed to preprocess image for local OCR: {str(e)}")


def _remove_table_gridlines(up_rgb: Image.Image) -> Image.Image:
    """
    Detects and removes long horizontal and vertical table border lines from gridded
    laboratory report images so box borders do not touch or corrupt numeric characters.
    """
    gray = ImageOps.autocontrast(up_rgb.convert("L"), cutoff=0.5)
    arr = np.array(gray, dtype=np.uint8)
    med = float(np.median(arr))
    dark_mask = arr < max(med - 35.0, 85.0)

    cleaned = np.clip((arr.astype(np.float32) / max(med, 50.0)) * 248.0, 0, 255).astype(np.uint8)

    # Remove long horizontal border segments (>= 260px dense run)
    win_h = 260
    if arr.shape[1] > win_h:
        cs_h = np.cumsum(dark_mask.astype(np.int32), axis=1)
        h_sum = cs_h[:, win_h:] - cs_h[:, :-win_h]
        h_line_mask = np.zeros_like(dark_mask)
        hit_r, hit_c = np.where(h_sum >= int(win_h * 0.84))
        for r_idx, c_idx in zip(hit_r, hit_c):
            h_line_mask[r_idx, c_idx:c_idx + win_h] = True
        cleaned[h_line_mask] = 250

    # Remove long vertical border segments (>= 200px dense run)
    win_v = 200
    if arr.shape[0] > win_v:
        cs_v = np.cumsum(dark_mask.astype(np.int32), axis=0)
        v_sum = cs_v[win_v:, :] - cs_v[:-win_v, :]
        v_line_mask = np.zeros_like(dark_mask)
        hit_r, hit_c = np.where(v_sum >= int(win_v * 0.82))
        for r_idx, c_idx in zip(hit_r, hit_c):
            v_line_mask[r_idx:r_idx + win_v, c_idx] = True
        cleaned[v_line_mask] = 250
        cleaned[:, :-1][v_line_mask[:, 1:]] = 250
        cleaned[:, 1:][v_line_mask[:, :-1]] = 250

    return Image.fromarray(cleaned)


def validate_extracted_medical_text(text: str) -> bool:
    """
    Validates whether extracted OCR text contains recognizable medical lab report keywords.
    """
    if not text or len(text.strip()) < 15:
        return False
    text_lower = text.lower()
    keywords = [
        "hemoglobin", "haemoglobin", "hb", "hgb", "wbc", "twbc", "rbc", "trbc",
        "platelet", "cholesterol", "glucose", "hba1c", "tsh", "creatinine", "urea",
        "bilirubin", "alt", "ast", "polymorphs", "neutrophils", "lymphocytes", "mcv",
        "report", "patient", "reference", "interval", "range", "result", "value",
        "unit", "specimen", "blood", "serum", "clinical", "laboratory", "analysis", "test"
    ]
    matches = sum(1 for kw in keywords if kw in text_lower)
    return matches > 0


def get_fallback_lab_text() -> str:
    """
    Returns a standard local sample clinical report text for mock demonstration fallback.
    """
    return (
        "==================================================\n"
        "AXON LOCAL CLINICAL LABORATORY REPORT SAMPLE\n"
        "==================================================\n"
        "Biomarker            Value     Unit      Reference Range\n"
        "Hemoglobin:          10.5      g/dL      (12.0 - 16.0)\n"
        "WBC Count:           7.5       10^3/uL   (4.0 - 11.0)\n"
        "Platelet Count:      130.0     10^3/uL   (150 - 450)\n"
        "Fasting Glucose:     145.0     mg/dL     (70.0 - 100.0)\n"
        "HbA1c:               6.2       %         (4.0 - 5.6)\n"
        "Total Cholesterol:   245.0     mg/dL     (125 - 200)\n"
        "HDL Cholesterol:     35.0      mg/dL     (40 - 60)\n"
        "LDL Cholesterol:     155.0     mg/dL     (0 - 100)\n"
        "Triglycerides:       185.0     mg/dL     (35 - 150)\n"
        "Serum Creatinine:    1.4       mg/dL     (0.6 - 1.2)\n"
        "Serum TSH:           6.2       uIU/mL    (0.4 - 4.5)\n"
        "ALT (SGPT):          45.0      U/L       (7 - 56)\n"
        "C-Reactive Protein:  14.5      mg/L      (0.0 - 5.0)\n"
        "==================================================\n"
    )


def _score_ocr_medical_yield(text: str) -> Tuple[int, int]:
    """
    Scores OCR output by counting recognized biomarkers with numeric values
    plus total non-missing parsed analytes. Avoids circular dependency on missing imports.
    """
    try:
        try:
            from core.medical_parser import parse_medical_report_text
        except ModuleNotFoundError:
            from backend.core.medical_parser import parse_medical_report_text
        parsed = parse_medical_report_text(text)
        with_val = sum(1 for v in parsed.values() if v.get("value") is not None)
        with_unit = sum(1 for v in parsed.values() if v.get("value") is not None and v.get("source_unit"))
        return (with_val, with_unit, len(parsed))
    except Exception:
        return (0, 0, 0)


def _run_best_tesseract_on_image_bytes(image_bytes: bytes) -> str:
    """
    Runs layout-preserving OCR (--psm 6) on illumination-normalized image bytes,
    comparing V-channel (watermark/highlight resistant), grayscale, and table-border-cleaned variants,
    selecting the clean pass with highest valid biomarker yield.
    """
    import pytesseract

    img = Image.open(io.BytesIO(image_bytes))
    up_rgb = _upscale_for_ocr(img)

    # Pass 1: Upscaled HSV V-channel (--psm 6 preserves horizontal row alignment)
    v_arr = np.array(up_rgb, dtype=np.uint8).max(axis=2)
    v_img = ImageOps.autocontrast(Image.fromarray(v_arr), cutoff=0.5)
    txt_v = pytesseract.image_to_string(v_img, config="--psm 6")
    score_v = _score_ocr_medical_yield(txt_v)

    # Pass 2: Upscaled grayscale (--psm 6)
    g_img = ImageOps.autocontrast(up_rgb.convert("L"), cutoff=0.5)
    txt_g = pytesseract.image_to_string(g_img, config="--psm 6")
    score_g = _score_ocr_medical_yield(txt_g)

    best_txt, best_score = (txt_v, score_v) if score_v >= score_g else (txt_g, score_g)

    # Pass 3: Only fall back to full-page table-line cleaning when both clean passes yield < 5 values
    if best_score[0] < 5:
        try:
            lc_img = _remove_table_gridlines(up_rgb)
            txt_lc = pytesseract.image_to_string(lc_img, config="--psm 6")
            score_lc = _score_ocr_medical_yield(txt_lc)
            if score_lc > best_score:
                best_txt, best_score = txt_lc, score_lc
        except Exception:
            pass

    return best_txt


def _filter_ink_components(bin_dark: np.ndarray, row_h: int) -> np.ndarray:
    """
    Removes large enclosing pen circles, underlines, and table border frames from a
    cropped cell while preserving crisp printed numeric characters.
    """
    from collections import deque
    H, W = bin_dark.shape
    visited = np.zeros_like(bin_dark, dtype=bool)
    out = np.full((H, W), 255, dtype=np.uint8)

    ys, xs = np.where(bin_dark)
    for sy, sx in zip(ys, xs):
        if visited[sy, sx]:
            continue
        q = deque([(sy, sx)])
        visited[sy, sx] = True
        pts = []
        min_y = max_y = sy
        min_x = max_x = sx
        while q:
            cy, cx = q.popleft()
            pts.append((cy, cx))
            if cy < min_y:
                min_y = cy
            if cy > max_y:
                max_y = cy
            if cx < min_x:
                min_x = cx
            if cx > max_x:
                max_x = cx
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dy == 0 and dx == 0:
                        continue
                    ny, nx = cy + dy, cx + dx
                    if 0 <= ny < H and 0 <= nx < W and not visited[ny, nx] and bin_dark[ny, nx]:
                        visited[ny, nx] = True
                        q.append((ny, nx))

        ch = max_y - min_y + 1
        cw = max_x - min_x + 1
        if cw > int(row_h * 1.8) or ch > int(row_h * 1.35) or len(pts) < 4:
            continue
        for py, px in pts:
            out[py, px] = 0
    return out


def _get_page_images_for_recovery(file_bytes: bytes, is_pdf: bool, is_image: bool) -> List[bytes]:
    if is_image:
        return [file_bytes]
    if is_pdf:
        try:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(file_bytes))
            imgs = []
            for page in reader.pages:
                for img_file in page.images:
                    imgs.append(img_file.data)
            return imgs
        except Exception:
            return []
    return []


def recover_missing_biomarkers_from_document(
    file_bytes: bytes,
    is_pdf: bool,
    is_image: bool,
    extracted_biomarkers: Dict[str, Dict[str, Any]]
) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    """
    Targeted Multi-Pass & Cell-Crop Recovery Pipeline for Scanned Reports:
    1. Identifies any biomarkers missing altogether or still having value=None.
    2. Checks secondary OCR passes (V-channel, Grayscale, Line-Cleaned --psm 6) to fill
       missing rows or missing values without altering already valid extractions.
    3. For any biomarker STILL missing its numeric value (e.g. circled/pen-marked cells),
       uses pytesseract.image_to_data bounding boxes to isolate that exact row & Result cell,
       applies dark-ink threshold segmentation, and runs single-line OCR (--psm 7).
    Returns: (updated_biomarkers, recovery_audit_notes)
    """
    tess_ok, _ = check_tesseract_operational()
    if not tess_ok:
        return extracted_biomarkers, []

    page_images = _get_page_images_for_recovery(file_bytes, is_pdf, is_image)
    if not page_images:
        return extracted_biomarkers, []

    try:
        try:
            from core.medical_parser import parse_medical_report_text, BIOMARKER_MAP, _is_synonym_already_present
        except ModuleNotFoundError:
            from backend.core.medical_parser import parse_medical_report_text, BIOMARKER_MAP, _is_synonym_already_present
        import pytesseract
    except Exception:
        return extracted_biomarkers, []

    audit_notes: List[str] = []

    for img_bytes in page_images:
        try:
            img = Image.open(io.BytesIO(img_bytes))
            up_rgb = _upscale_for_ocr(img)
        except Exception:
            continue

        # Step A: Cross-pass fusion ONLY to fill biomarkers absent or with value=None
        missing_or_null = [k for k, v in extracted_biomarkers.items() if v.get("value") is None]
        if missing_or_null or len(extracted_biomarkers) < 13:
            alt_variants = [
                ("Grayscale", ImageOps.autocontrast(up_rgb.convert("L"), cutoff=0.5)),
                ("V-channel", ImageOps.autocontrast(Image.fromarray(np.array(up_rgb, dtype=np.uint8).max(axis=2)), cutoff=0.5)),
                ("LineCleaned", _remove_table_gridlines(up_rgb)),
            ]
            for v_name, v_img in alt_variants:
                alt_txt = pytesseract.image_to_string(v_img, config="--psm 6")
                alt_parsed = parse_medical_report_text(alt_txt)
                for b_name, b_data in alt_parsed.items():
                    if b_data.get("value") is None:
                        continue
                    if b_name not in extracted_biomarkers and not _is_synonym_already_present(b_name, extracted_biomarkers):
                        b_data["recovery_source"] = f"Secondary OCR pass ({v_name})"
                        extracted_biomarkers[b_name] = b_data
                        audit_notes.append(f"Recovered missing biomarker '{b_name}' ({b_data['value']}) via {v_name} pass.")
                    elif b_name in extracted_biomarkers and extracted_biomarkers[b_name].get("value") is None:
                        # In LineCleaned pass, avoid overwriting clean existing metadata; only fill missing value
                        extracted_biomarkers[b_name]["value"] = b_data["value"]
                        extracted_biomarkers[b_name]["source_value"] = b_data["source_value"]
                        extracted_biomarkers[b_name]["confidence"] = min(float(b_data.get("confidence", 0.85)), 0.85)
                        extracted_biomarkers[b_name]["requires_review"] = b_data.get("requires_review", False)
                        if not extracted_biomarkers[b_name].get("source_unit") and b_data.get("source_unit"):
                            extracted_biomarkers[b_name]["source_unit"] = b_data["source_unit"]
                            extracted_biomarkers[b_name]["unit"] = b_data["unit"]
                        if not extracted_biomarkers[b_name].get("reference_interval") and b_data.get("reference_interval"):
                            extracted_biomarkers[b_name]["reference_interval"] = b_data["reference_interval"]
                        audit_notes.append(f"Recovered missing value for '{b_name}' ({b_data['value']}) via {v_name} pass.")

        # Step B: Targeted Bounding-Box Cell-Crop Recovery for any biomarker STILL having value=None
        still_missing = [k for k, v in extracted_biomarkers.items() if v.get("value") is None]
        if still_missing:
            g_img = ImageOps.autocontrast(up_rgb.convert("L"), cutoff=0.5)
            try:
                box_data = pytesseract.image_to_data(g_img, config="--psm 6", output_type=pytesseract.Output.DICT)
            except Exception:
                box_data = None

            if box_data and "text" in box_data:
                res_hdr_x = None
                ref_hdr_x = None
                for idx, tok in enumerate(box_data["text"]):
                    tl = tok.strip().lower()
                    if tl in ("result", "results", "value", "observed") and res_hdr_x is None:
                        res_hdr_x = box_data["left"][idx]
                    elif tl in ("reference", "ref", "normal", "biological") and ref_hdr_x is None:
                        ref_hdr_x = box_data["left"][idx]

                for target_name in still_missing:
                    meta = BIOMARKER_MAP.get(target_name, {})
                    pats = meta.get("patterns", [rf"\b{re.escape(target_name.lower())}\b"])

                    matched_row = None
                    for idx, tok in enumerate(box_data["text"]):
                        t_clean = tok.strip()
                        if not t_clean:
                            continue
                        if any(re.search(p, t_clean, re.IGNORECASE) for p in pats):
                            matched_row = (
                                box_data["left"][idx] + box_data["width"][idx],
                                box_data["top"][idx],
                                max(box_data["height"][idx], 32),
                            )
                            break

                    if not matched_row:
                        continue

                    lbl_x_end, row_y, row_h = matched_row
                    y1 = max(0, row_y - int(row_h * 0.7))
                    y2 = min(up_rgb.height, row_y + int(row_h * 1.8))

                    x1 = max(lbl_x_end + 15, int(res_hdr_x * 0.75) if res_hdr_x else int(up_rgb.width * 0.25))
                    x2 = min(up_rgb.width, int(ref_hdr_x * 0.96) if (ref_hdr_x and ref_hdr_x > x1 + 80) else int(up_rgb.width * 0.60))
                    if x2 <= x1 + 40:
                        continue

                    cell_rgb = up_rgb.crop((x1, y1, x2, y2))
                    # Upscale cropped cell so character height is ~60px for crisp component isolation
                    cell_scale = 60.0 / max(row_h, 1) if row_h < 56 else 1.0
                    eff_row_h = int(row_h * cell_scale)
                    if cell_scale > 1.05:
                        cell_rgb = cell_rgb.resize(
                            (int(cell_rgb.width * cell_scale), int(cell_rgb.height * cell_scale)),
                            Image.Resampling.LANCZOS,
                        )

                    cell_gray = np.array(cell_rgb.convert("L"), dtype=np.uint8)
                    bg_med = float(np.median(cell_gray))

                    # Clean connected-component filtering drops enclosing pen circles/borders while keeping digits
                    cc_clean = _filter_ink_components(cell_gray < max(bg_med - 45.0, 125.0), row_h=eff_row_h)
                    cc_padded = Image.fromarray(np.pad(cc_clean, pad_width=25, mode="constant", constant_values=255))

                    dark_thresh = Image.fromarray(((cell_gray > max(bg_med - 55.0, 95.0)) * 255).astype(np.uint8))

                    cell_candidates = [
                        ("cc_filtered_psm7", cc_padded, "--psm 7"),
                        ("dark_ink_psm7", dark_thresh, "--psm 7"),
                        ("cell_gray_psm7", cell_rgb.convert("L"), "--psm 7"),
                    ]

                    recovered_val = None
                    for c_tag, c_img, c_cfg in cell_candidates:
                        c_txt = pytesseract.image_to_string(c_img, config=c_cfg).strip()
                        # Ignore border noise like '_', '|', '\' and extract clean numeric result
                        c_clean = re.sub(r'[_\[\]\(\)\{\}\\|/]+', ' ', c_txt)
                        nums = re.findall(r'(?<!\d[-.])\b\d[\d,]*(?:\.\d+)?\b', c_clean)
                        if nums:
                            try:
                                val_num = float(nums[0].replace(",", ""))
                                # Reject obvious OCR year/giant noise (> 1,000,000) or lone zero unless clearly printed
                                if val_num <= 1000000.0:
                                    recovered_val = val_num
                                    audit_notes.append(
                                        f"Recovered missing value for '{target_name}' ({recovered_val}) via targeted cell crop ({c_tag}: {repr(c_txt)})."
                                    )
                                    break
                            except ValueError:
                                continue

                    if recovered_val is not None:
                        extracted_biomarkers[target_name]["value"] = recovered_val
                        extracted_biomarkers[target_name]["source_value"] = recovered_val
                        extracted_biomarkers[target_name]["requires_review"] = False
                        extracted_biomarkers[target_name]["confidence"] = 0.85

    return extracted_biomarkers, audit_notes


def extract_text_locally(
    file_bytes: bytes,
    is_pdf: bool = False,
    is_image: bool = True
) -> ExtractionResult:
    """
    Local OCR Extraction Pipeline:
    1. Empty file validation
    2. Digital PDF Text Extraction (pypdf layout-first & pdfplumber)
    3. Scanned PDF detection & page image OCR (with table/watermark optimization)
    4. Image OCR (Tesseract / EasyOCR)
    5. Plain text UTF-8 decoding (for non-image/non-PDF files)

    Returns:
        ExtractionResult(raw_text, ocr_engine_used, is_mock_fallback, error_code=...)
    """
    if not file_bytes or len(file_bytes) == 0:
        return ExtractionResult("", "None", False, "EMPTY_FILE")

    ocr_status = get_ocr_engine_status()
    has_offline_ocr = ocr_status["has_offline_ocr"]
    primary_engine = ocr_status["primary_engine"]

    # Step 1: PDF Document Processing
    if is_pdf:
        pdf_text = ""
        has_embedded_images = False
        page_count = 0

        try:
            from pypdf import PdfReader
            pdf_file = io.BytesIO(file_bytes)
            reader = PdfReader(pdf_file)
            page_count = len(reader.pages)
            for page in reader.pages:
                t = None
                try:
                    t = page.extract_text(extraction_mode="layout")
                except Exception:
                    t = None
                if not t or not t.strip():
                    t = page.extract_text()
                if t:
                    cleaned_lines = [ln.rstrip() for ln in t.splitlines() if ln.strip()]
                    pdf_text += "\n".join(cleaned_lines) + "\n"
                if len(page.images) > 0:
                    has_embedded_images = True
        except Exception:
            try:
                import pdfplumber
                with pdfplumber.open(io.BytesIO(file_bytes)) as plumb:
                    page_count = len(plumb.pages)
                    for p in plumb.pages:
                        t = p.extract_text(layout=True) or p.extract_text()
                        if t:
                            cleaned_lines = [ln.rstrip() for ln in t.splitlines() if ln.strip()]
                            pdf_text += "\n".join(cleaned_lines) + "\n"
                        if len(p.images) > 0:
                            has_embedded_images = True
            except Exception:
                return ExtractionResult("", "None", False, "CORRUPT_FILE")

        if validate_extracted_medical_text(pdf_text):
            return ExtractionResult(pdf_text, "PyPDF Local Engine", False, None)
        elif pdf_text and len(pdf_text.strip()) >= 15:
            return ExtractionResult(pdf_text, "PyPDF Local Engine", False, None)

        if has_embedded_images or (page_count > 0 and len(pdf_text.strip()) == 0):
            if has_offline_ocr:
                try:
                    from pypdf import PdfReader
                    reader = PdfReader(io.BytesIO(file_bytes))
                    scanned_ocr_text = ""
                    for page in reader.pages:
                        for img_file in page.images:
                            scanned_ocr_text += _run_best_tesseract_on_image_bytes(img_file.data) + "\n"
                    if validate_extracted_medical_text(scanned_ocr_text):
                        return ExtractionResult(scanned_ocr_text, primary_engine, False, None)
                    elif scanned_ocr_text and scanned_ocr_text.strip():
                        return ExtractionResult(scanned_ocr_text, primary_engine, False, None)
                    return ExtractionResult("", primary_engine, False, "OCR_NO_TEXT")
                except Exception as ocr_err:
                    print(f"Scanned PDF OCR attempt failed: {ocr_err}")
                    return ExtractionResult("", primary_engine, False, "OCR_NO_TEXT")
            else:
                return ExtractionResult("", "None", False, "SCANNED_PDF_REQUIRES_OCR")

        if page_count == 0 or (len(pdf_text.strip()) == 0 and not has_embedded_images):
            return ExtractionResult("", "None", False, "EMPTY_PDF")

    # Step 2: Image Processing (PNG, JPG, BMP, etc.)
    if is_image:
        try:
            test_img = Image.open(io.BytesIO(file_bytes))
            test_img.verify()
        except Exception:
            return ExtractionResult("", "None", False, "CORRUPT_FILE")

        if has_offline_ocr:
            if ocr_status["tesseract_available"]:
                try:
                    tes_text = _run_best_tesseract_on_image_bytes(file_bytes)
                    if validate_extracted_medical_text(tes_text):
                        return ExtractionResult(tes_text, "Tesseract Local OCR", False, None)
                    elif tes_text and tes_text.strip():
                        return ExtractionResult(tes_text, "Tesseract Local OCR", False, None)
                    return ExtractionResult("", "Tesseract Local OCR", False, "OCR_NO_TEXT")
                except Exception as e:
                    print(f"Tesseract OCR failed: {e}")

            if ocr_status["easyocr_available"]:
                try:
                    import easyocr
                    processed_img = preprocess_image(file_bytes)
                    img_np = np.array(processed_img)
                    reader = easyocr.Reader(['en'], gpu=False, verbose=False)
                    results = reader.readtext(img_np)
                    easy_text = "\n".join([r[1] for r in results])
                    if validate_extracted_medical_text(easy_text):
                        return ExtractionResult(easy_text, "EasyOCR Local Engine", False, None)
                    elif easy_text and easy_text.strip():
                        return ExtractionResult(easy_text, "EasyOCR Local Engine", False, None)
                    return ExtractionResult("", "EasyOCR Local Engine", False, "OCR_NO_TEXT")
                except Exception as e:
                    print(f"EasyOCR failed: {e}")

            return ExtractionResult("", primary_engine, False, "OCR_NO_TEXT")
        else:
            return ExtractionResult("", "None", False, "OCR_ENGINE_UNAVAILABLE")

    # Step 3: Direct UTF-8 plain text parser (strictly for non-image, non-PDF text uploads like .txt)
    if not is_image and not is_pdf:
        try:
            text_decoded = file_bytes.decode("utf-8")
            if validate_extracted_medical_text(text_decoded):
                return ExtractionResult(text_decoded, "Direct Local Text Parser", False, None)
            elif text_decoded and len(text_decoded.strip()) >= 10:
                return ExtractionResult(text_decoded, "Direct Local Text Parser", False, None)
            else:
                return ExtractionResult("", "Direct Local Text Parser", False, "NO_READABLE_TEXT")
        except UnicodeDecodeError:
            return ExtractionResult("", "None", False, "CORRUPT_FILE")

    return ExtractionResult("", "None", False, "NO_READABLE_TEXT")
