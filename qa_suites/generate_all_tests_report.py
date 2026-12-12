# -*- coding: utf-8 -*-
"""
AXON Unified Test Case Runner & Consolidated Report Builder.
Used by the GitHub Actions workflow "All test cases" to:
1. Execute all Python and Frontend Node regression/unit test suites and save logs/JSON.
2. Merge all 4 QA Excel reports (1,200 cases) + Core Regression results into a single
   consolidated Excel workbook (AXON_All_Test_Cases_Report.xlsx) plus Markdown/JSON summaries.
Always writes the reports even when individual suites fail or are blocked.
"""

import argparse
import datetime
import glob
import json
import os
import re
import subprocess
import sys
import time
from typing import Any, Dict, List

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

CORE_SUITES = [
    {"id": "CORE-01", "name": "Lab Correctness Regression", "cwd": ROOT_DIR, "cmd_type": "python", "args": ["test_lab_correctness_regression.py"]},
    {"id": "CORE-02", "name": "Offline Engine Verification", "cwd": ROOT_DIR, "cmd_type": "python", "args": ["test_offline_mode.py"]},
    {"id": "CORE-03", "name": "ML Risk Model Verification", "cwd": ROOT_DIR, "cmd_type": "python", "args": ["test_ml_model.py"]},
    {"id": "CORE-04", "name": "AXON Enterprise Matrix (370 Cases)", "cwd": ROOT_DIR, "cmd_type": "python", "args": ["test_axon_matrix.py"]},
    {"id": "CORE-05", "name": "AI Companion Pipeline Tests", "cwd": ROOT_DIR, "cmd_type": "python", "args": ["backend/test_ai_companion.py"]},
    {"id": "CORE-06", "name": "Authentication Flow Tests", "cwd": ROOT_DIR, "cmd_type": "python", "args": ["backend/test_auth_flow.py"]},
    {"id": "CORE-07", "name": "DICOM & Multilingual Tests", "cwd": ROOT_DIR, "cmd_type": "python", "args": ["backend/test_dicom_multilingual.py"]},
    {"id": "CORE-08", "name": "Patient Trend Isolation Tests", "cwd": ROOT_DIR, "cmd_type": "python", "args": ["backend/test_patient_trend_isolation.py"]},
    {"id": "CORE-09", "name": "Radiology Pipeline Tests", "cwd": ROOT_DIR, "cmd_type": "python", "args": ["backend/test_radiology_pipeline.py"]},
    {
        "id": "CORE-10",
        "name": "Frontend Node UI & Race Tests",
        "cwd": os.path.join(ROOT_DIR, "frontend"),
        "cmd_type": "node",
        "args": [
            "--test",
            "tests/auth_flow.test.mjs",
            "tests/sidebar_toggle.test.mjs",
            "tests/upload_race_and_stale.test.mjs",
        ],
    },
]

HEADER_FILL = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
THIN_BORDER = Border(
    left=Side(style="thin", color="CBD5E1"),
    right=Side(style="thin", color="CBD5E1"),
    top=Side(style="thin", color="CBD5E1"),
    bottom=Side(style="thin", color="CBD5E1"),
)
STATUS_FILLS = {
    "Passed": (PatternFill(start_color="D1FAE5", end_color="D1FAE5", fill_type="solid"), Font(name="Calibri", size=10, bold=True, color="065F46")),
    "Failed": (PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid"), Font(name="Calibri", size=10, bold=True, color="991B1B")),
    "Blocked": (PatternFill(start_color="FFEDD5", end_color="FFEDD5", fill_type="solid"), Font(name="Calibri", size=10, bold=True, color="9A3412")),
    "Pending": (PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid"), Font(name="Calibri", size=10, bold=True, color="334155")),
}


def _parse_counts(output: str, cmd_type: str, return_code: int) -> Dict[str, int]:
    """Extract observed test counts from unittest, Node test runner, or custom suite logs."""
    if cmd_type == "node":
        m_tot = re.search(r"tests\s+(\d+)", output)
        m_pass = re.search(r"pass\s+(\d+)", output)
        m_fail = re.search(r"fail\s+(\d+)", output)
        if m_tot:
            total = int(m_tot.group(1))
            passed = int(m_pass.group(1)) if m_pass else (total if return_code == 0 else 0)
            failed = int(m_fail.group(1)) if m_fail else max(0, total - passed)
            return {"total": total, "passed": passed, "failed": failed}

    # Check unittest output + enterprise matrix 370 subcases
    ran_matches = [int(x) for x in re.findall(r"Ran\s+(\d+)\s+tests?\s+in\s+[\d.]+s", output)]
    matrix_matches = re.findall(r"\[PASS\]\s+Passed\s+(\d+)/(\d+)", output)
    total = sum(ran_matches) + sum(int(m[1]) for m in matrix_matches)

    if total > 0:
        if return_code == 0:
            return {"total": total, "passed": total, "failed": 0}
        m_fail = re.search(r"FAILED\s*\(([^)]+)\)", output)
        failed = 1
        if m_fail:
            nums = [int(x) for x in re.findall(r"(?:failures|errors)=(\d+)", m_fail.group(1))]
            if nums:
                failed = sum(nums)
        return {"total": total, "passed": max(0, total - failed), "failed": failed}

    return {"total": 1, "passed": 1 if return_code == 0 else 0, "failed": 0 if return_code == 0 else 1}


def run_core_suites(output_dir: str, python_exe: str, fail_on_defect: bool) -> int:
    os.makedirs(output_dir, exist_ok=True)
    log_lines: List[str] = []
    results: List[Dict[str, Any]] = []

    for suite in CORE_SUITES:
        cmd = [python_exe if suite["cmd_type"] == "python" else "node", *suite["args"]]
        t0 = time.perf_counter()
        proc = subprocess.run(
            cmd,
            cwd=suite["cwd"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        duration_s = round(time.perf_counter() - t0, 2)
        combined = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        counts = _parse_counts(combined, suite["cmd_type"], proc.returncode)
        status = "Passed" if proc.returncode == 0 else "Failed"

        results.append({
            "id": suite["id"],
            "suite": suite["name"],
            "command": " ".join(suite["args"]),
            "status": status,
            "return_code": proc.returncode,
            "total": counts["total"],
            "passed": counts["passed"],
            "failed": counts["failed"],
            "duration_seconds": duration_s,
        })

        log_lines.append(f"=== {suite['id']} : {suite['name']} (exit={proc.returncode}, {duration_s}s) ===")
        log_lines.append(combined.strip())
        log_lines.append("")
        print(f"[{suite['id']}] {suite['name']} -> {status} ({counts['passed']}/{counts['total']} passed, {duration_s}s)")

    summary_payload = {
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "suites": results,
        "total_cases": sum(r["total"] for r in results),
        "total_passed": sum(r["passed"] for r in results),
        "total_failed": sum(r["failed"] for r in results),
    }

    with open(os.path.join(output_dir, "core_unit_regression_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary_payload, f, indent=2)
    with open(os.path.join(output_dir, "core_unit_regression_output.log"), "w", encoding="utf-8") as f:
        f.write("\n".join(log_lines))

    if fail_on_defect and summary_payload["total_failed"] > 0:
        return 1
    return 0


def _style_sheet(ws, headers: List[str], rows: List[List[Any]], status_col: int = None, widths: List[int] = None) -> None:
    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        c = ws.cell(row=1, column=col_idx)
        c.fill = HEADER_FILL
        c.font = HEADER_FONT
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = THIN_BORDER
    ws.row_dimensions[1].height = 26

    for r_idx, row in enumerate(rows, start=2):
        ws.append(row)
        for c_idx in range(1, len(headers) + 1):
            c = ws.cell(row=r_idx, column=c_idx)
            c.font = Font(name="Calibri", size=10, color="0F172A")
            c.border = THIN_BORDER
            c.alignment = Alignment(vertical="top", wrap_text=True)
        if status_col is not None:
            sc = ws.cell(row=r_idx, column=status_col)
            st = str(sc.value or "")
            if st in STATUS_FILLS:
                fill, font = STATUS_FILLS[st]
                sc.fill = fill
                sc.font = font
                sc.alignment = Alignment(horizontal="center", vertical="top", wrap_text=True)

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{max(1, len(rows) + 1)}"
    if widths:
        for idx, w in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(idx)].width = w


def merge_reports(input_dir: str, output_dir: str) -> None:
    os.makedirs(output_dir, exist_ok=True)
    wb = openpyxl.Workbook()
    ws_master = wb.active
    ws_master.title = "All Test Cases Overview"

    # Load QA pillar summaries
    pillar_rows: List[Dict[str, Any]] = []
    for p in sorted(glob.glob(os.path.join(input_dir, "**", "summary_*.json"), recursive=True)):
        try:
            data = json.load(open(p, encoding="utf-8"))
            if isinstance(data, list):
                pillar_rows.extend(data)
        except Exception as exc:
            print(f"[WARN] Could not read {p}: {exc}")

    # Load core unit/regression summary
    core_summary = None
    for p in sorted(glob.glob(os.path.join(input_dir, "**", "core_unit_regression_summary.json"), recursive=True)):
        core_summary = json.load(open(p, encoding="utf-8"))
        break

    master_headers = ["Suite / Pillar", "Total Cases", "Executed", "Passed", "Failed", "Blocked", "Pending", "Pass Rate (Executed)", "Source Artifact"]
    master_table: List[List[Any]] = []
    totals = {"total": 0, "executed": 0, "passed": 0, "failed": 0, "blocked": 0, "pending": 0}

    if core_summary:
        c_tot = core_summary.get("total_cases", 0)
        c_pas = core_summary.get("total_passed", 0)
        c_fai = core_summary.get("total_failed", 0)
        c_exe = c_pas + c_fai
        c_rate = round((c_pas / c_exe) * 100.0, 2) if c_exe > 0 else 0.0
        master_table.append(["Core Unit, ML, Regression & UI Tests", c_tot, c_exe, c_pas, c_fai, 0, 0, f"{c_rate:.2f}%", "core_unit_regression_summary.json"])
        totals["total"] += c_tot
        totals["executed"] += c_exe
        totals["passed"] += c_pas
        totals["failed"] += c_fai

    for r in pillar_rows:
        master_table.append([
            r["suite"],
            r["total"],
            r["executed"],
            r["passed"],
            r["failed"],
            r["blocked"],
            r["pending"],
            f"{r['pass_rate_executed']:.2f}%",
            os.path.basename(r["output_path"]),
        ])
        for k in totals:
            totals[k] += r.get(k, 0)

    overall_rate = round((totals["passed"] / totals["executed"]) * 100.0, 2) if totals["executed"] > 0 else 0.0
    master_table.append([
        "GRAND TOTAL (ALL TEST CASES)",
        totals["total"],
        totals["executed"],
        totals["passed"],
        totals["failed"],
        totals["blocked"],
        totals["pending"],
        f"{overall_rate:.2f}%",
        "AXON_All_Test_Cases_Report.xlsx",
    ])
    _style_sheet(ws_master, master_headers, master_table, widths=[42, 14, 12, 12, 12, 12, 12, 22, 36])

    # Core Regression tab
    if core_summary:
        ws_core = wb.create_sheet("Core Unit & Regression")
        core_rows = [
            [
                s["id"],
                s["suite"],
                s["command"],
                s["total"],
                s["passed"],
                s["failed"],
                s["status"],
                s["duration_seconds"],
            ]
            for s in core_summary.get("suites", [])
        ]
        _style_sheet(
            ws_core,
            ["Suite ID", "Suite Name", "Command / Target", "Total", "Passed", "Failed", "Status", "Duration (s)"],
            core_rows,
            status_col=7,
            widths=[12, 34, 42, 10, 10, 10, 12, 14],
        )

    # Copy each 300-case Excel sheet into the consolidated workbook
    workbook_map = [
        ("AXON_Vulnerability_Test_Report.xlsx", "Vulnerability (300)"),
        ("AXON_Load_Test_Report.xlsx", "Load (300)"),
        ("AXON_Appium_Test_Report.xlsx", "Appium Mobile (300)"),
        ("AXON_Selenium_Test_Report.xlsx", "Selenium Web (300)"),
    ]
    for fname, sheet_title in workbook_map:
        matches = glob.glob(os.path.join(input_dir, "**", fname), recursive=True)
        if not matches:
            continue
        src_wb = openpyxl.load_workbook(matches[0], read_only=True, data_only=True)
        src_ws = src_wb["Test Cases (300)"] if "Test Cases (300)" in src_wb.sheetnames else src_wb.active
        all_rows = list(src_ws.iter_rows(values_only=True))
        src_wb.close()
        if not all_rows:
            continue
        headers = [str(h or "") for h in all_rows[0]]
        data_rows = [list(r) for r in all_rows[1:]]
        status_idx = headers.index("Execution Status") + 1 if "Execution Status" in headers else None
        ws_dst = wb.create_sheet(sheet_title)
        _style_sheet(ws_dst, headers, data_rows, status_col=status_idx, widths=[14, 24, 42, 46, 36, 38, 42, 14, 16, 22, 14])

    consolidated_xlsx = os.path.join(output_dir, "AXON_All_Test_Cases_Report.xlsx")
    wb.save(consolidated_xlsx)

    summary_json = os.path.join(output_dir, "All_Test_Cases_Summary.json")
    with open(summary_json, "w", encoding="utf-8") as f:
        json.dump(
            {
                "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
                "core_summary": core_summary,
                "pillar_summaries": pillar_rows,
                "grand_totals": totals,
                "pass_rate_executed": overall_rate,
            },
            f,
            indent=2,
        )

    md_lines = [
        "# AXON — All Test Cases Execution Report",
        "",
        "| Suite / Pillar | Total | Executed | Passed | Failed | Blocked | Pending | Pass Rate (Executed) | Report File |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]
    for row in master_table:
        md_lines.append(
            f"| {row[0]} | {row[1]} | {row[2]} | {row[3]} | {row[4]} | {row[5]} | {row[6]} | {row[7]} | `{row[8]}` |"
        )
    summary_md = os.path.join(output_dir, "All_Test_Cases_Summary.md")
    with open(summary_md, "w", encoding="utf-8") as f:
        f.write("\n".join(md_lines) + "\n")

    print(f"Consolidated report saved to {consolidated_xlsx} (Grand Total: {totals['total']} cases, {totals['passed']} passed, {totals['failed']} failed, {totals['blocked']} blocked)")


def main() -> None:
    parser = argparse.ArgumentParser(description="AXON All Test Cases Runner & Report Merger")
    parser.add_argument("--run-core", action="store_true", help="Run all Core Python & Frontend Node test suites")
    parser.add_argument("--merge", action="store_true", help="Merge downloaded test case reports into AXON_All_Test_Cases_Report.xlsx")
    parser.add_argument("--input-dir", default="downloaded_all_reports", help="Directory containing downloaded job outputs")
    parser.add_argument("--output-dir", default="all_test_cases_reports", help="Output directory for generated reports")
    parser.add_argument("--python-exe", default=sys.executable, help="Python executable for running core suites")
    parser.add_argument("--fail-on-defect", action="store_true", help="Exit non-zero if any executed test failed")
    args = parser.parse_args()

    exit_code = 0
    if args.run_core:
        exit_code = run_core_suites(args.output_dir, args.python_exe, args.fail_on_defect)
    if args.merge:
        merge_reports(args.input_dir, args.output_dir)
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
