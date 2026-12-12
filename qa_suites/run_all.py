# -*- coding: utf-8 -*-
"""
AXON Master 1,200-Case QA Runner
Runs one or all four testing suites (300 cases each = 1,200 total):
- AXON_Vulnerability_Test_Report.xlsx (300 cases)
- AXON_Load_Test_Report.xlsx (300 cases)
- AXON_Appium_Test_Report.xlsx (300 cases)
- AXON_Selenium_Test_Report.xlsx (300 cases)
Always writes the Excel workbooks even when tests fail or are blocked.
"""

import argparse
import json
import os
import sys

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from qa_suites.excel_writer import write_suite_workbook


def main():
    parser = argparse.ArgumentParser(description="AXON 1,200-Case 4-Pillar QA Suite Runner")
    parser.add_argument(
        "--suite",
        choices=["all", "vulnerability", "load", "appium", "selenium"],
        default="all",
        help="Suite category to run (default: all)",
    )
    parser.add_argument("--output-dir", default=os.path.join(ROOT_DIR, "qa_reports"), help="Directory for the 4 Excel files")
    parser.add_argument("--frontend-url", default=os.environ.get("FRONTEND_URL", "http://127.0.0.1:3000"))
    parser.add_argument("--backend-url", default=os.environ.get("BACKEND_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--load-target-url", default=os.environ.get("LOAD_TARGET_URL", ""))
    parser.add_argument("--fail-on-defect", action="store_true", help="Exit 1 after saving Excel files if any test failed")
    args = parser.parse_args()

    out_dir = os.path.abspath(args.output_dir)
    os.makedirs(out_dir, exist_ok=True)
    summaries = []

    if args.suite in ("all", "vulnerability"):
        from qa_suites.vulnerability_suite import run_vulnerability_suite
        records = run_vulnerability_suite()
        path = os.path.join(out_dir, "AXON_Vulnerability_Test_Report.xlsx")
        s = write_suite_workbook(path, "AXON Vulnerability & Security Audit (300 Cases)", "VULN-", records, "FastAPI TestClient + SAST")
        summaries.append(s)
        print("[VULNERABILITY]", json.dumps(s))

    if args.suite in ("all", "load"):
        from qa_suites.load_suite import run_load_suite
        records = run_load_suite(target_url=args.load_target_url or None)
        path = os.path.join(out_dir, "AXON_Load_Test_Report.xlsx")
        s = write_suite_workbook(path, "AXON Load & Performance Benchmark (300 Cases)", "LOAD-", records, args.load_target_url or "Isolated Uvicorn FastAPI")
        summaries.append(s)
        print("[LOAD]", json.dumps(s))

    if args.suite in ("all", "appium"):
        from qa_suites.appium_suite import run_appium_suite
        records = run_appium_suite()
        path = os.path.join(out_dir, "AXON_Appium_Test_Report.xlsx")
        s = write_suite_workbook(path, "AXON Appium Mobile Testing (300 Cases)", "APPIUM-", records, "Expo Pre-Flight + Appium UiAutomator2")
        summaries.append(s)
        print("[APPIUM]", json.dumps(s))

    if args.suite in ("all", "selenium"):
        from qa_suites.selenium_suite import run_selenium_suite
        records = run_selenium_suite(frontend_url=args.frontend_url, backend_url=args.backend_url)
        path = os.path.join(out_dir, "AXON_Selenium_Test_Report.xlsx")
        s = write_suite_workbook(path, "AXON Selenium Web E2E Testing (300 Cases)", "SELENIUM-", records, f"Chrome Headless @ {args.frontend_url}")
        summaries.append(s)
        print("[SELENIUM]", json.dumps(s))

    summary_json_path = os.path.join(out_dir, f"summary_{args.suite}.json")
    with open(summary_json_path, "w", encoding="utf-8") as f:
        json.dump(summaries, f, indent=2)

    total_failed = sum(s["failed"] for s in summaries)
    if args.fail_on_defect and total_failed > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
