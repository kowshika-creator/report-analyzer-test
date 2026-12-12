# -*- coding: utf-8 -*-
"""
Shared Excel Report Writer for AXON 4-Pillar QA Suites.
Enforces strict invariants on every generated workbook:
- Exactly 300 test cases per category workbook
- 100% unique Test IDs and 100% unique non-empty scenarios (zero duplicates)
- Explicit distinction between Executed (Passed / Failed) vs Pending / Blocked cases
"""

import datetime
import os
import re
from typing import Any, Dict, List

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

HEADER_FILL = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")

STATUS_STYLES = {
    "Passed": (
        PatternFill(start_color="D1FAE5", end_color="D1FAE5", fill_type="solid"),
        Font(name="Calibri", size=10, bold=True, color="065F46"),
    ),
    "Failed": (
        PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid"),
        Font(name="Calibri", size=10, bold=True, color="991B1B"),
    ),
    "Blocked": (
        PatternFill(start_color="FFEDD5", end_color="FFEDD5", fill_type="solid"),
        Font(name="Calibri", size=10, bold=True, color="9A3412"),
    ),
    "Pending": (
        PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid"),
        Font(name="Calibri", size=10, bold=True, color="334155"),
    ),
}

THIN_BORDER = Border(
    left=Side(style="thin", color="CBD5E1"),
    right=Side(style="thin", color="CBD5E1"),
    top=Side(style="thin", color="CBD5E1"),
    bottom=Side(style="thin", color="CBD5E1"),
)

REQUIRED_CASE_COUNT = 300
VALID_STATUSES = {"Passed", "Failed", "Blocked", "Pending"}


def validate_cases(records: List[Dict[str, Any]], expected_prefix: str) -> None:
    """Strictly verify count, unique IDs, unique scenarios, and required fields."""
    if len(records) != REQUIRED_CASE_COUNT:
        raise ValueError(
            f"Suite {expected_prefix} must contain exactly {REQUIRED_CASE_COUNT} cases, found {len(records)}."
        )

    seen_ids = set()
    seen_scenarios = set()
    for idx, rec in enumerate(records, start=1):
        tid = str(rec.get("test_id", "")).strip()
        scen = str(rec.get("scenario", "")).strip()
        status = str(rec.get("execution_status", "")).strip()

        if not tid or not tid.startswith(expected_prefix):
            raise ValueError(f"Row {idx} invalid test_id '{tid}' (expected prefix '{expected_prefix}').")
        if tid in seen_ids:
            raise ValueError(f"Duplicate test_id '{tid}' detected in {expected_prefix} suite.")
        seen_ids.add(tid)

        norm_scen = " ".join(scen.lower().split())
        if len(norm_scen) < 12:
            raise ValueError(f"Scenario for {tid} is too short or empty: '{scen}'.")
        if norm_scen in seen_scenarios:
            raise ValueError(f"Duplicate scenario detected at {tid}: '{scen}'.")
        seen_scenarios.add(norm_scen)

        if status not in VALID_STATUSES:
            raise ValueError(f"Invalid execution_status '{status}' at {tid}.")

        for field in ("test_steps", "test_data", "expected_result", "actual_result"):
            val = str(rec.get(field, "")).strip()
            if not val:
                raise ValueError(f"Missing required field '{field}' for {tid}.")


_ILLEGAL_XL_RE = re.compile(r"[\x00-\x08\x0b-\x0c\x0e-\x1f]")


def _xl_safe(val: Any) -> Any:
    if isinstance(val, str):
        return _ILLEGAL_XL_RE.sub(lambda m: f"\\x{ord(m.group(0)):02x}", val)
    return val


def _style_table_sheet(ws, headers: List[str], rows: List[List[Any]], status_col_idx: int = None) -> None:
    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = THIN_BORDER
    ws.row_dimensions[1].height = 28

    for r_idx, row_vals in enumerate(rows, start=2):
        ws.append([_xl_safe(v) for v in row_vals])
        for c_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=r_idx, column=c_idx)
            cell.font = Font(name="Calibri", size=10, color="0F172A")
            cell.border = THIN_BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=True)

        if status_col_idx is not None:
            sc = ws.cell(row=r_idx, column=status_col_idx)
            st = str(sc.value or "")
            if st in STATUS_STYLES:
                fill, font = STATUS_STYLES[st]
                sc.fill = fill
                sc.font = font
                sc.alignment = Alignment(horizontal="center", vertical="top", wrap_text=True)

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{max(1, len(rows) + 1)}"


def write_suite_workbook(
    output_path: str,
    suite_title: str,
    expected_prefix: str,
    records: List[Dict[str, Any]],
    environment_notes: str = "",
) -> Dict[str, Any]:
    """Validate 300 distinct cases and write a styled multi-sheet Excel report."""
    validate_cases(records, expected_prefix)

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

    passed = sum(1 for r in records if r["execution_status"] == "Passed")
    failed = sum(1 for r in records if r["execution_status"] == "Failed")
    blocked = sum(1 for r in records if r["execution_status"] == "Blocked")
    pending = sum(1 for r in records if r["execution_status"] == "Pending")
    executed = passed + failed

    pass_rate_executed = round((passed / executed) * 100.0, 2) if executed > 0 else 0.0

    wb = openpyxl.Workbook()

    # Sheet 1: Executive Summary
    ws_sum = wb.active
    ws_sum.title = "Executive Summary"
    summary_rows = [
        ["Suite Title", suite_title],
        ["Generated At (UTC)", datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")],
        ["Environment", environment_notes or "Automated QA Runner"],
        ["Total Test Cases", len(records)],
        ["Unique Test IDs Verified", len({r['test_id'] for r in records})],
        ["Unique Scenarios Verified", len({r['scenario'].strip().lower() for r in records})],
        ["Actually Executed (Passed + Failed)", executed],
        ["Passed", passed],
        ["Failed", failed],
        ["Blocked (Environment / External Dependency)", blocked],
        ["Pending (Not Executed in Current Environment)", pending],
        ["Pass Rate Among Executed Cases (%)", f"{pass_rate_executed:.2f}%"],
    ]
    _style_table_sheet(ws_sum, ["Metric", "Value"], summary_rows)
    ws_sum.column_dimensions["A"].width = 44
    ws_sum.column_dimensions["B"].width = 68

    # Sheet 2: All 300 Test Cases
    ws_cases = wb.create_sheet(title="Test Cases (300)")
    headers = [
        "Test ID",
        "Category / Module",
        "Scenario",
        "Test Steps",
        "Test Data",
        "Expected Result",
        "Actual Result",
        "Execution State",
        "Execution Status",
        "Defect Reference",
        "Duration (ms)",
    ]
    case_rows = []
    for r in records:
        st = r["execution_status"]
        exec_state = "Executed" if st in ("Passed", "Failed") else st
        case_rows.append([
            r["test_id"],
            r.get("module", "General"),
            r["scenario"],
            r["test_steps"],
            r["test_data"],
            r["expected_result"],
            r["actual_result"],
            exec_state,
            st,
            r.get("defect_reference") or "None",
            round(float(r.get("duration_ms", 0.0)), 2),
        ])
    _style_table_sheet(ws_cases, headers, case_rows, status_col_idx=9)

    col_widths = [14, 24, 42, 46, 36, 38, 42, 14, 16, 22, 14]
    for idx, width in enumerate(col_widths, start=1):
        ws_cases.column_dimensions[get_column_letter(idx)].width = width

    # Sheet 3: Defects, Failures & Blockers
    ws_def = wb.create_sheet(title="Defects & Blockers")
    non_passing = [r for r in records if r["execution_status"] in ("Failed", "Blocked", "Pending")]
    def_headers = ["Test ID", "Module", "Execution Status", "Defect Reference", "Scenario", "Observed Issue / Reason"]
    def_rows = [
        [
            r["test_id"],
            r.get("module", "General"),
            r["execution_status"],
            r.get("defect_reference") or "None",
            r["scenario"],
            r["actual_result"],
        ]
        for r in non_passing
    ]
    _style_table_sheet(ws_def, def_headers, def_rows, status_col_idx=3)
    for idx, width in enumerate([14, 24, 16, 24, 42, 56], start=1):
        ws_def.column_dimensions[get_column_letter(idx)].width = width

    wb.save(output_path)

    return {
        "suite": suite_title,
        "output_path": output_path,
        "total": len(records),
        "executed": executed,
        "passed": passed,
        "failed": failed,
        "blocked": blocked,
        "pending": pending,
        "pass_rate_executed": pass_rate_executed,
    }
