from typing import List, Dict, Any, Tuple, Optional

try:
    from core.reference_engine import convert_analyte_value, _normalize_unit_token
except ImportError:
    from reference_engine import convert_analyte_value, _normalize_unit_token

BAD_PARAMS = [
    "fasting", "fasting glucose", "hba1c", "total cholesterol", "ldl",
    "triglycerides", "alt", "ast", "creatinine", "tsh", "c-reactive protein", "crp"
]


def _is_metric_reliable_for_trend(metric: Dict[str, Any]) -> bool:
    """Reject missing, unparseable, or unreviewed metrics from longitudinal trend calculation."""
    val = metric.get("value")
    status = (metric.get("status") or "").strip()
    if val is None:
        return False
    if metric.get("requires_review"):
        return False
    if status.startswith("Unreviewed") or status in {"Unparseable / Missing", "Unparseable", "Missing"}:
        return False
    return True


def compare_longitudinal_trends(
    baseline_date: str,
    current_date: str,
    baseline_metrics: List[Dict[str, Any]],
    current_metrics: List[Dict[str, Any]]
) -> Tuple[List[Dict[str, Any]], str]:
    """
    Local Longitudinal Trend Engine:
    Computes absolute deltas, percentage changes, and directional tracking
    (improved, worsened, stable) between baseline and current reports
    for reliable, unit-compatible biomarkers ONLY.
    """
    base_map = {
        m["biomarker_name"].lower(): m
        for m in baseline_metrics
        if _is_metric_reliable_for_trend(m)
    }
    deltas = []

    for curr in current_metrics:
        if not _is_metric_reliable_for_trend(curr):
            continue
        b_name = curr["biomarker_name"]
        b_lower = b_name.lower()
        if b_lower in base_map:
            base = base_map[b_lower]
            v_base = float(base["value"])
            v_curr = float(curr["value"])
            base_unit = (base.get("unit") or "").strip()
            curr_unit = (curr.get("unit") or "").strip()

            # Unit compatibility check & normalization toward curr_unit
            if base_unit and curr_unit and _normalize_unit_token(base_unit) != _normalize_unit_token(curr_unit):
                converted, _ = convert_analyte_value(b_name, v_base, base_unit, curr_unit)
                if converted is None:
                    # Incompatible units: NEVER compute a misleading numerical delta
                    continue
                v_base = converted

            diff = round(v_curr - v_base, 2)
            pct = round((diff / v_base) * 100, 1) if v_base != 0 else 0.0

            is_bad_param = any(bad in b_lower for bad in BAD_PARAMS)

            if abs(diff) < 0.05:
                direction = "stable"
                insight = f"Your {b_name} remained stable at {v_curr} {curr_unit} compared to your {baseline_date} baseline."
            elif (diff < 0 and is_bad_param) or (diff > 0 and not is_bad_param):
                direction = "improved"
                action_word = "dropped" if diff < 0 else "increased"
                insight = f"Great progress! Your {b_name} {action_word} by {abs(diff)} {curr_unit} ({round(v_base, 2)} -> {v_curr} {curr_unit}) compared to {baseline_date}."
            else:
                direction = "worsened"
                action_word = "rose" if diff > 0 else "dipped"
                insight = f"Attention: Your {b_name} {action_word} by {abs(diff)} {curr_unit} ({round(v_base, 2)} -> {v_curr} {curr_unit}) compared to {baseline_date}."

            deltas.append({
                "biomarker_name": b_name,
                "baseline_value": round(v_base, 3),
                "current_value": round(v_curr, 3),
                "delta_value": diff,
                "percentage_change": pct,
                "unit": curr_unit,
                "direction": direction,
                "insight_text": insight
            })

    improved_count = sum(1 for d in deltas if d["direction"] == "improved")
    worsened_count = sum(1 for d in deltas if d["direction"] == "worsened")
    summary = f"Longitudinal trend summary ({baseline_date} -> {current_date}): {improved_count} parameters improved, {worsened_count} parameters require ongoing monitoring."

    return deltas, summary


def build_patient_biomarker_trends(
    patient_id: int,
    patient_name: str,
    reports: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Compute completely isolated longitudinal biomarker trends and risk summaries
    exclusively from verified reports belonging to `patient_id`.
    """
    # Defense in depth: strictly reject any report not owned & confirmed for `patient_id`
    patient_reports = [
        r for r in (reports or [])
        if r.get("patient_id") == patient_id
        and r.get("patient_association_status") == "confirmed"
        and (r.get("report_type") or "lab") != "scan"
    ]
    # Sort chronologically by report date (fallback upload date) then report id
    patient_reports.sort(key=lambda r: (str(r.get("date") or ""), int(r.get("numeric_id") or 0)))

    series_map: Dict[str, Dict[str, Any]] = {}
    excluded_notes: List[str] = []

    for rep in patient_reports:
        rep_date = rep.get("date") or ""
        rep_id = rep.get("id")
        for m in rep.get("metrics", []):
            b_name = m.get("biomarker_name")
            if not b_name:
                continue
            if not _is_metric_reliable_for_trend(m):
                excluded_notes.append(f"{b_name} ({rep_date}): excluded due to missing/unreviewed status '{m.get('status')}'.")
                continue

            val = float(m["value"])
            unit = (m.get("unit") or "").strip()
            key = b_name.lower()

            if key not in series_map:
                series_map[key] = {
                    "biomarker_name": b_name,
                    "unit": unit,
                    "points": [],
                }

            target_unit = series_map[key]["unit"]
            plot_val = val
            min_n = m.get("min_normal")
            max_n = m.get("max_normal")

            if target_unit and unit and _normalize_unit_token(unit) != _normalize_unit_token(target_unit):
                converted, _ = convert_analyte_value(b_name, val, unit, target_unit)
                if converted is None:
                    excluded_notes.append(
                        f"{b_name} ({rep_date}): excluded incompatible unit '{unit}' vs series unit '{target_unit}'."
                    )
                    continue
                plot_val = round(converted, 3)

            series_map[key]["points"].append({
                "report_id": rep_id,
                "date": rep_date,
                "value": plot_val,
                "unit": target_unit or unit,
                "min_normal": min_n,
                "max_normal": max_n,
                "status": m.get("status"),
            })

    biomarker_trends: Dict[str, Any] = {}
    for _, entry in series_map.items():
        pts = entry["points"]
        if not pts:
            continue
        first_v = pts[0]["value"]
        last_v = pts[-1]["value"]
        delta = round(last_v - first_v, 3) if len(pts) >= 2 else 0.0
        pct = round((delta / first_v) * 100.0, 1) if (len(pts) >= 2 and first_v != 0) else 0.0
        is_bad = any(bad in entry["biomarker_name"].lower() for bad in BAD_PARAMS)
        if len(pts) < 2 or abs(delta) < 0.05:
            direction = "stable" if len(pts) >= 2 else "single_point"
        elif (delta < 0 and is_bad) or (delta > 0 and not is_bad):
            direction = "improved"
        else:
            direction = "worsened"

        biomarker_trends[entry["biomarker_name"]] = {
            "biomarker_name": entry["biomarker_name"],
            "unit": entry["unit"],
            "point_count": len(pts),
            "latest_value": last_v,
            "latest_status": pts[-1]["status"],
            "delta_from_baseline": delta,
            "percentage_change": pct,
            "direction": direction,
            "points": pts,
        }

    latest_risks: List[str] = []
    latest_summary: Optional[str] = None
    if patient_reports:
        latest_rep = patient_reports[-1]
        latest_risks = latest_rep.get("disease_risks") or []
        latest_summary = latest_rep.get("patient_summary")

    return {
        "patient_id": patient_id,
        "patient_name": patient_name,
        "report_count": len(patient_reports),
        "available_biomarkers": sorted(biomarker_trends.keys()),
        "trends": biomarker_trends,
        "latest_risk_patterns": latest_risks,
        "latest_patient_summary": latest_summary,
        "excluded_notes": excluded_notes,
    }
