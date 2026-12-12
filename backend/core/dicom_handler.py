import base64
import io
from typing import Dict, Any, Optional, List, Tuple

import numpy as np
from PIL import Image


# Standard DICOM Patient / Identifying tags scrubbed during metadata extraction
DICOM_PII_TAGS = [
    "PatientName",
    "PatientID",
    "PatientBirthDate",
    "PatientBirthTime",
    "OtherPatientIDs",
    "OtherPatientNames",
    "PatientAddress",
    "PatientTelephoneNumbers",
    "PatientMotherBirthName",
    "InstitutionName",
    "InstitutionAddress",
    "ReferringPhysicianName",
    "PerformingPhysicianName",
    "OperatorsName",
    "PhysicianOfRecord",
    "RequestingPhysician",
    "AccessionNumber",
    "IssuerOfPatientID",
    "EthnicGroup",
]

DICOM_MODALITY_MAP = {
    "CR": "X-Ray / Plain Radiograph (CR)",
    "DX": "X-Ray / Digital Radiograph (DX)",
    "XR": "X-Ray / Plain Radiograph (XR)",
    "RG": "Radiographic Imaging (RG)",
    "CT": "CT Scan (Computed Tomography)",
    "MR": "MRI (Magnetic Resonance Imaging)",
    "US": "Ultrasound / Sonography",
    "MG": "Mammography",
    "PT": "PET / Nuclear Medicine",
    "NM": "Nuclear Medicine",
}


def _first_numeric(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        if hasattr(value, "__len__") and not isinstance(value, (str, bytes)):
            if len(value) == 0:
                return None
            return float(value[0])
        return float(value)
    except Exception:
        return None


def _safe_str(value: Any) -> Optional[str]:
    if value is None:
        return None
    s = str(value).strip()
    return s if s else None


def extract_safe_dicom_metadata(ds: Any) -> Dict[str, Any]:
    """
    Extract clinical modality, anatomy, and acquisition parameters while scrubbing
    all patient/institution identifying DICOM header tags.
    """
    scrubbed_tags: List[str] = []
    for tag_name in DICOM_PII_TAGS:
        if hasattr(ds, tag_name):
            val = getattr(ds, tag_name, None)
            if val is not None and str(val).strip():
                scrubbed_tags.append(tag_name)

    raw_mod = (_safe_str(getattr(ds, "Modality", None)) or "").upper()
    modality_label = DICOM_MODALITY_MAP.get(raw_mod, f"DICOM Imaging ({raw_mod})" if raw_mod else "DICOM Medical Image")

    body_part = _safe_str(getattr(ds, "BodyPartExamined", None))
    study_desc = _safe_str(getattr(ds, "StudyDescription", None))
    series_desc = _safe_str(getattr(ds, "SeriesDescription", None))
    view_pos = _safe_str(getattr(ds, "ViewPosition", None))
    photometric = _safe_str(getattr(ds, "PhotometricInterpretation", None))

    # Do not invent anatomy; expose only DICOM-recorded body part or explicit study descriptor
    anatomy = body_part or study_desc or series_desc or "Not specified in DICOM header"

    rows = getattr(ds, "Rows", None)
    cols = getattr(ds, "Columns", None)
    bits_stored = getattr(ds, "BitsStored", None)
    num_frames = int(getattr(ds, "NumberOfFrames", 1) or 1)
    rescale_slope = _first_numeric(getattr(ds, "RescaleSlope", None))
    rescale_intercept = _first_numeric(getattr(ds, "RescaleIntercept", None))
    window_center = _first_numeric(getattr(ds, "WindowCenter", None))
    window_width = _first_numeric(getattr(ds, "WindowWidth", None))
    slice_thickness = _first_numeric(getattr(ds, "SliceThickness", None))
    kvp = _first_numeric(getattr(ds, "KVP", None))

    pixel_spacing = None
    raw_ps = getattr(ds, "PixelSpacing", None)
    if raw_ps is not None:
        try:
            pixel_spacing = [round(float(x), 4) for x in raw_ps]
        except Exception:
            pixel_spacing = None

    transfer_syntax = None
    file_meta = getattr(ds, "file_meta", None)
    if file_meta is not None:
        transfer_syntax = _safe_str(getattr(file_meta, "TransferSyntaxUID", None))

    return {
        "raw_modality": raw_mod or "UNKNOWN",
        "modality_label": modality_label,
        "body_region": anatomy,
        "study_description": study_desc,
        "series_description": series_desc,
        "view_position": view_pos,
        "photometric_interpretation": photometric,
        "rows": int(rows) if rows is not None else None,
        "columns": int(cols) if cols is not None else None,
        "bits_stored": int(bits_stored) if bits_stored is not None else None,
        "number_of_frames": num_frames,
        "rescale_slope": rescale_slope,
        "rescale_intercept": rescale_intercept,
        "window_center": window_center,
        "window_width": window_width,
        "slice_thickness_mm": slice_thickness,
        "pixel_spacing_mm": pixel_spacing,
        "kvp": kvp,
        "transfer_syntax": transfer_syntax,
        "pii_scrubbed": True,
        "pii_tags_redacted_count": len(scrubbed_tags),
        "pii_tags_redacted": scrubbed_tags,
    }


def _apply_windowing(arr: np.ndarray, center: float, width: float) -> np.ndarray:
    safe_width = max(float(width), 1.0)
    lo = float(center) - (safe_width / 2.0)
    hi = float(center) + (safe_width / 2.0)
    clipped = np.clip(arr, lo, hi)
    norm = (clipped - lo) / (hi - lo)
    return (norm * 255.0).clip(0, 255).astype(np.uint8)


def _robust_percentile_stretch(arr: np.ndarray) -> np.ndarray:
    lo = float(np.percentile(arr, 1.0))
    hi = float(np.percentile(arr, 99.5))
    if hi <= lo:
        lo = float(arr.min())
        hi = float(arr.max())
    if hi <= lo:
        return np.zeros(arr.shape, dtype=np.uint8)
    norm = np.clip((arr - lo) / (hi - lo), 0.0, 1.0)
    return (norm * 255.0).astype(np.uint8)


def process_dicom_bytes(file_bytes: bytes, filename: str = "upload.dcm") -> Dict[str, Any]:
    """
    Safely read, de-identify metadata, decode pixels with modality-aware transformations
    (CT Hounsfield rescaling & windowing, X-Ray MONOCHROME1 polarity correction, MRI/US contrast),
    and generate an 8-bit PNG preview without modifying the original bytes.
    """
    try:
        import pydicom
        from pydicom.errors import InvalidDicomError
    except ImportError as exc:
        return {
            "success": False,
            "error_code": "DICOM_ENGINE_UNAVAILABLE",
            "error_message": f"pydicom is not installed: {exc}",
        }

    try:
        ds = pydicom.dcmread(io.BytesIO(file_bytes), force=False)
    except InvalidDicomError as exc:
        return {
            "success": False,
            "error_code": "CORRUPT_OR_INVALID_DICOM",
            "error_message": f"CORRUPT_DICOM: The uploaded file '{filename}' is not a valid DICOM file ({exc}).",
        }
    except Exception as exc:
        return {
            "success": False,
            "error_code": "CORRUPT_OR_INVALID_DICOM",
            "error_message": f"CORRUPT_DICOM: Unable to read DICOM dataset '{filename}': {exc}",
        }

    metadata = extract_safe_dicom_metadata(ds)

    if not hasattr(ds, "PixelData") or ds.PixelData is None:
        return {
            "success": False,
            "error_code": "UNSUPPORTED_NON_IMAGE_DICOM",
            "error_message": (
                f"UNSUPPORTED_DICOM_CONTENT: DICOM file '{filename}' contains no PixelData "
                "(e.g., structured report or dose summary) and cannot be rendered as a medical scan image."
            ),
            "dicom_metadata": metadata,
        }

    try:
        arr = ds.pixel_array
    except Exception as exc:
        return {
            "success": False,
            "error_code": "UNSUPPORTED_DICOM_PIXEL_ENCODING",
            "error_message": (
                f"UNSUPPORTED_PIXEL_DECODING: Failed to decode DICOM PixelData ({exc}). "
                f"Transfer syntax: {metadata.get('transfer_syntax') or 'Unknown'}."
            ),
            "dicom_metadata": metadata,
        }

    transform_steps: List[str] = []
    raw_mod = metadata["raw_modality"]
    photometric = (metadata.get("photometric_interpretation") or "").upper()

    # Handle multi-frame DICOM by taking the center representative slice/frame
    if arr.ndim == 3 and (photometric not in {"RGB", "YBR_FULL", "YBR_FULL_422", "PALETTE COLOR"} or arr.shape[-1] not in {3, 4}):
        mid_idx = arr.shape[0] // 2
        arr = arr[mid_idx]
        transform_steps.append(f"Selected center frame {mid_idx + 1}/{metadata['number_of_frames']}")
    elif arr.ndim == 4:
        mid_idx = arr.shape[0] // 2
        arr = arr[mid_idx]
        transform_steps.append(f"Selected center RGB frame {mid_idx + 1}/{metadata['number_of_frames']}")

    # Handle color ultrasound / Doppler RGB or YBR
    if arr.ndim == 3 and arr.shape[-1] in {3, 4}:
        try:
            if "YBR" in photometric:
                from pydicom.pixels import convert_color_space
                arr = convert_color_space(arr, photometric, "RGB")
                transform_steps.append(f"Converted {photometric} to RGB")
        except Exception:
            pass
        uint8_img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
        if uint8_img.mode not in {"RGB", "RGBA"}:
            uint8_img = uint8_img.convert("RGB")
        transform_steps.append("Color pixel preview preserved")
    else:
        arr_f = arr.astype(np.float32)

        # Modality-specific RescaleSlope / RescaleIntercept (critical for CT Hounsfield Units)
        slope = metadata.get("rescale_slope")
        intercept = metadata.get("rescale_intercept")
        if slope is not None or intercept is not None:
            s_val = slope if slope is not None else 1.0
            i_val = intercept if intercept is not None else 0.0
            arr_f = arr_f * s_val + i_val
            transform_steps.append(f"Applied RescaleSlope={s_val}, RescaleIntercept={i_val}")

        # WindowCenter / WindowWidth (or safe modality fallback)
        wc = metadata.get("window_center")
        ww = metadata.get("window_width")
        if wc is not None and ww is not None and ww > 0:
            norm_u8 = _apply_windowing(arr_f, wc, ww)
            transform_steps.append(f"Applied DICOM windowing WC={wc}, WW={ww}")
        elif raw_mod == "CT":
            # Default soft-tissue HU window if values resemble Hounsfield scale (negative pixels or range >= 1000)
            if float(arr_f.min()) <= -200.0 and float(arr_f.max()) >= 200.0:
                norm_u8 = _apply_windowing(arr_f, center=40.0, width=400.0)
                transform_steps.append("Applied fallback CT soft-tissue window (WC=40, WW=400 HU)")
            else:
                norm_u8 = _robust_percentile_stretch(arr_f)
                transform_steps.append("Applied CT percentile contrast normalization")
        else:
            norm_u8 = _robust_percentile_stretch(arr_f)
            transform_steps.append("Applied 1st-99.5th percentile intensity scaling")

        # X-Ray MONOCHROME1 polarity inversion so dense bone renders white
        if photometric == "MONOCHROME1":
            norm_u8 = (255 - norm_u8).astype(np.uint8)
            transform_steps.append("Inverted MONOCHROME1 polarity to dark-air / bright-bone")

        uint8_img = Image.fromarray(norm_u8, mode="L")

    # Constrain preview resolution cleanly for web transport while keeping readable aspect ratio
    preview_img = uint8_img.copy()
    if max(preview_img.size) > 1024:
        preview_img.thumbnail((1024, 1024), Image.Resampling.LANCZOS)

    png_buf = io.BytesIO()
    preview_img.save(png_buf, format="PNG")
    preview_bytes = png_buf.getvalue()
    preview_b64 = base64.b64encode(preview_bytes).decode("ascii")

    return {
        "success": True,
        "dicom_metadata": metadata,
        "preview_png_bytes": preview_bytes,
        "preview_data_url": f"data:image/png;base64,{preview_b64}",
        "transform_notes": transform_steps,
    }
