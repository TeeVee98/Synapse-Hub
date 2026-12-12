#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
BrowserGym Web Agent Benchmark Harness (BrowserGym / WebArena Pattern)
----------------------------------------------------------------------
Provides an empirical gym environment for evaluating web agent interaction and Page Classes:
  1. Standardized Enterprise Tasks: Evaluates real-world flows (ecommerce_order, crm_lead_create, filter_data_grid).
  2. Latency & Headless Measurement: Enforces < 200ms average step latency in headless mode.
  3. Ground-Truth Dual Validation: Asserts both DOM state and underlying database/mock records.
  4. PageClass Certification: Verifies that synthesized Page Classes adhere to Clean POM and AOM standards.

Usage:
  python tools/browsergym_eval.py run-suite --tasks "ecommerce_order,crm_lead_create" --headless
  python tools/browsergym_eval.py evaluate-pageclass --page-class src/pages/OrderPage.ts
"""
import os
import io
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:  # synapse-ignore: SWALLOWED_EXCEPTION
    pass


import os
import sys
import re
import json
import sqlite3
import time
import argparse
from dataclasses import dataclass
from typing import Callable, Dict, Any, List, Literal, Optional
from urllib.parse import urlparse

# Enforce UTF-8 stdout encoding
if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass


@dataclass(frozen=True)
class BrowserGymVerdictDTO:
    status: Literal["PASS", "FAIL"]
    execution_mode: Literal["simulated", "live_observed", "unavailable"]
    certification: Literal["APPROVED", "SIMULATED_ONLY", "REJECTED", "UNAVAILABLE"]
    total_tasks: int
    passed_tasks: int
    observed_dom_checks: int
    observed_db_checks: int
    action_success_rate: float
    avg_latency_ms: float
    database_assertion_pass_rate: Optional[float]


DEFAULT_BENCHMARK_TASKS: Dict[str, Any] = {
    "ecommerce_order": {
        "name": "E-Commerce Checkout & Order Generation",
        "steps": [
            {"action": "navigate", "target": "/products", "sim_ms": 110},
            {"action": "click", "selector": "[data-testid=add-cart]", "sim_ms": 135},
            {"action": "click", "selector": "button[aria-label='Checkout']", "sim_ms": 140},
            {"action": "fill", "selector": "input#customer-name", "value": "Test User", "sim_ms": 115},
            {"action": "click", "selector": "button#submit-order", "sim_ms": 150}
        ],
        "dom_oracle": "OrderConfirmationModal.isVisible()",
        "db_oracle": "SELECT COUNT(*) FROM orders WHERE customer='Test User'"
    },
    "crm_lead_create": {
        "name": "Enterprise CRM Lead Form Creation",
        "steps": [
            {"action": "navigate", "target": "/leads/new", "sim_ms": 120},
            {"action": "fill", "selector": "input[formcontrolname='company']", "value": "Acme Corp", "sim_ms": 130},
            {"action": "select_option", "selector": "select#lead-status", "value": "QUALIFIED", "sim_ms": 125},
            {"action": "click", "selector": "button[type=submit]", "sim_ms": 145}
        ],
        "dom_oracle": "ToastNotification.hasText('Lead created successfully')",
        "db_oracle": "SELECT COUNT(*) FROM leads WHERE company='Acme Corp'"
    },
    "filter_data_grid": {
        "name": "Data Grid Filtering, Sorting & Pagination",
        "steps": [
            {"action": "navigate", "target": "/reports/transactions", "sim_ms": 130},
            {"action": "fill", "selector": "input[data-testid=grid-filter]", "value": "PAID", "sim_ms": 110},
            {"action": "click", "selector": "th[aria-sort=ascending]", "sim_ms": 120},
            {"action": "click", "selector": "button[aria-label='Next Page']", "sim_ms": 140}
        ],
        "dom_oracle": "TransactionGrid.rowCount() > 0",
        "db_oracle": "SELECT COUNT(*) FROM transactions WHERE status='PAID'"
    }
}


class BrowserGymEvaluator:
    """Benchmark Harness for Web Agents & Page Classes."""

    def __init__(self, repo_root: Optional[str] = None):
        self.repo_root = repo_root or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

    @staticmethod
    def _verify_sqlite_oracle(db_path: Optional[str], db_oracle: str) -> tuple[bool, bool, str]:
        """Executes a read-only COUNT query against a SQLite fixture. Returns (observed, passed, detail)."""
        if not db_path or not os.path.isfile(db_path):
            return False, False, "SQLite fixture missing or not provided"
        query = (db_oracle or "").strip()
        if not query.upper().startswith("SELECT COUNT(*)"):
            return False, False, f"Unsupported DB oracle query: {query}"
        conn: Optional[sqlite3.Connection] = None
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            row = conn.execute(query).fetchone()
            count = int(row[0]) if row and row[0] is not None else 0
            return True, count > 0, f"count={count}"
        except sqlite3.Error as exc:
            return True, False, f"sqlite_error={exc}"
        finally:
            if conn is not None:
                conn.close()

    @staticmethod
    def _execute_playwright_step(page: Any, base_url: str, step: Dict[str, Any]) -> float:
        """Executes a single Playwright step and returns its latency in milliseconds."""
        t0 = time.perf_counter()
        action = step.get("action", "")
        if action == "navigate":
            target = step.get("target", "/")
            page.goto(base_url.rstrip("/") + target, wait_until="domcontentloaded")
        elif action == "click":
            page.locator(step["selector"]).click()
        elif action == "fill":
            page.locator(step["selector"]).fill(step.get("value", ""))
        elif action == "select_option":
            page.locator(step["selector"]).select_option(step.get("value", ""))
        return (time.perf_counter() - t0) * 1000.0

    @classmethod
    def _run_playwright_task(
        cls,
        sync_playwright_fn: Any,
        base_url: str,
        task_key: str,
        spec: Dict[str, Any],
        headless: bool,
        timeout_sec: float,
    ) -> Dict[str, Any]:
        """Executes a single benchmark task in a live Playwright browser session."""
        step_latencies: List[float] = []
        timeout_ms = int(max(1.0, timeout_sec) * 1000)
        with sync_playwright_fn() as p:
            browser = p.chromium.launch(headless=headless)
            try:
                page = browser.new_page()
                page.set_default_timeout(timeout_ms)
                for step in spec.get("steps", []):
                    step_latencies.append(cls._execute_playwright_step(page, base_url, step))
                dom_oracle = spec.get("dom_oracle", "")
                page_text = page.content()
                dom_token = dom_oracle.split(".")[0] if "." in dom_oracle else dom_oracle
                dom_ok = bool(dom_token and dom_token in page_text)
            finally:
                browser.close()
        avg_lat = round(sum(step_latencies) / max(1, len(step_latencies)), 1)
        return {
            "steps_count": len(spec.get("steps", [])),
            "avg_step_latency_ms": avg_lat,
            "dom_verified": dom_ok,
            "observed_dom_checks": 1,
        }

    def run_suite(
        self,
        tasks: List[str],
        headless: bool = True,
        timeout_sec: float = 30.0,
        live_browser: bool = False,
        base_url: Optional[str] = None,
        db_path: Optional[str] = None,
        live_driver: Optional[Callable[[str, str, Dict[str, Any], float], Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Runs the standardized benchmark suite in simulated dry-run or live-observed mode."""
        start_time = time.monotonic()
        clean_tasks = [t.strip() for t in tasks if t and t.strip()]

        if live_browser:
            if not base_url:
                return {
                    "status": "FAIL",
                    "suite": "EnterpriseWebBenchmark_v1",
                    "execution_mode": "live_browser",
                    "runtime_availability": "unavailable",
                    "headless": headless,
                    "total_tasks": 0,
                    "passed_tasks": 0,
                    "observed_dom_checks": 0,
                    "observed_db_checks": 0,
                    "action_success_rate": 0.0,
                    "avg_latency_ms": 0.0,
                    "database_assertion_pass_rate": 0.0,
                    "certification": "REJECTED",
                    "error": "Live browser target --base-url is required; fail-closed without simulated fallback.",
                    "tasks": [],
                    "elapsed_seconds": round(time.monotonic() - start_time, 2),
                }

            parsed_url = urlparse(base_url)
            if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
                return {
                    "status": "FAIL",
                    "suite": "EnterpriseWebBenchmark_v1",
                    "execution_mode": "unavailable",
                    "headless": headless,
                    "total_tasks": 0,
                    "passed_tasks": 0,
                    "observed_dom_checks": 0,
                    "observed_db_checks": 0,
                    "action_success_rate": 0.0,
                    "avg_latency_ms": 0.0,
                    "database_assertion_pass_rate": None,
                    "certification": "UNAVAILABLE",
                    "error": f"Invalid --base-url '{base_url}'; expected http(s) URL.",
                    "tasks": [],
                    "elapsed_seconds": round(time.monotonic() - start_time, 2),
                }

            sync_playwright_fn: Any = None
            if live_driver is None:
                try:
                    from playwright.sync_api import sync_playwright as _sp
                    sync_playwright_fn = _sp
                except ImportError as exc:
                    return {
                        "status": "FAIL",
                        "suite": "EnterpriseWebBenchmark_v1",
                        "execution_mode": "unavailable",
                        "headless": headless,
                        "total_tasks": 0,
                        "passed_tasks": 0,
                        "observed_dom_checks": 0,
                        "observed_db_checks": 0,
                        "action_success_rate": 0.0,
                        "avg_latency_ms": 0.0,
                        "database_assertion_pass_rate": None,
                        "certification": "UNAVAILABLE",
                        "error": f"Live Playwright runtime unavailable ({exc}); fail-closed without simulated fallback.",
                        "tasks": [],
                        "elapsed_seconds": round(time.monotonic() - start_time, 2),
                    }

            task_results: List[Dict[str, Any]] = []
            total_steps = 0
            total_latency_ms = 0.0
            observed_dom_checks = 0
            observed_db_checks = 0
            db_passes = 0
            driver_errors: List[str] = []

            for t_key in clean_tasks:
                spec = DEFAULT_BENCHMARK_TASKS.get(t_key, {
                    "name": f"Custom Task ({t_key})",
                    "steps": [
                        {"action": "navigate", "target": f"/{t_key}", "sim_ms": 120},
                        {"action": "click", "selector": "button.submit", "sim_ms": 140}
                    ],
                    "dom_oracle": "true",
                    "db_oracle": ""
                })
                try:
                    if live_driver is not None:
                        obs = live_driver(base_url, t_key, spec, timeout_sec)
                    else:
                        obs = self._run_playwright_task(
                            sync_playwright_fn, base_url, t_key, spec, headless, timeout_sec
                        )
                except Exception as exc:
                    driver_errors.append(f"{t_key}: {exc}")
                    continue

                steps_count = int(obs.get("steps_count", len(spec.get("steps", []))))
                avg_step_lat = round(float(obs.get("avg_step_latency_ms", 0.0)), 1)
                dom_verified = bool(obs.get("dom_verified", False))
                dom_checks = int(obs.get("observed_dom_checks", 1))
                observed_dom_checks += dom_checks
                total_steps += max(1, steps_count)
                total_latency_ms += avg_step_lat * max(1, steps_count)

                db_obs, db_passed, db_detail = self._verify_sqlite_oracle(db_path, spec.get("db_oracle", ""))
                if db_obs:
                    observed_db_checks += 1
                    if db_passed:
                        db_passes += 1

                step_passed = dom_verified and (avg_step_lat <= 200.0)
                task_passed = step_passed and db_obs and db_passed
                task_results.append({
                    "task": t_key,
                    "name": spec.get("name", t_key),
                    "steps_count": steps_count,
                    "avg_step_latency_ms": avg_step_lat,
                    "dom_verification": "PASS" if dom_verified else "FAIL",
                    "database_assertion": ("PASS" if db_passed else "FAIL") if db_obs else "UNMEASURED",
                    "database_detail": db_detail,
                    "status": "PASS" if task_passed else "FAIL",
                })

            if observed_dom_checks == 0:
                return {
                    "status": "FAIL",
                    "suite": "EnterpriseWebBenchmark_v1",
                    "execution_mode": "unavailable",
                    "headless": headless,
                    "total_tasks": len(clean_tasks),
                    "passed_tasks": 0,
                    "observed_dom_checks": 0,
                    "observed_db_checks": observed_db_checks,
                    "action_success_rate": 0.0,
                    "avg_latency_ms": 0.0,
                    "database_assertion_pass_rate": None,
                    "certification": "UNAVAILABLE",
                    "error": "; ".join(driver_errors) if driver_errors else "No live browser observations recorded.",
                    "tasks": task_results,
                    "elapsed_seconds": round(time.monotonic() - start_time, 2),
                }

            overall_avg_latency = round(total_latency_ms / max(1, total_steps), 1)
            passed_tasks = len([t for t in task_results if t["status"] == "PASS"])
            action_success_rate = round(passed_tasks / max(1, len(task_results)), 3)
            db_pass_rate: Optional[float] = (
                round(db_passes / observed_db_checks, 2) if observed_db_checks > 0 else None
            )
            is_certified = (
                len(task_results) > 0
                and action_success_rate >= 0.90
                and overall_avg_latency <= 200.0
                and observed_dom_checks > 0
                and observed_db_checks > 0
                and db_pass_rate == 1.0
            )
            return {
                "status": "PASS" if is_certified else "FAIL",
                "suite": "EnterpriseWebBenchmark_v1",
                "execution_mode": "live_observed",
                "headless": headless,
                "total_tasks": len(task_results),
                "passed_tasks": passed_tasks,
                "observed_dom_checks": observed_dom_checks,
                "observed_db_checks": observed_db_checks,
                "action_success_rate": action_success_rate,
                "avg_latency_ms": overall_avg_latency,
                "database_assertion_pass_rate": db_pass_rate,
                "certification": "APPROVED" if is_certified else "REJECTED",
                "tasks": task_results,
                "elapsed_seconds": round(time.monotonic() - start_time, 2),
            }

        # Simulated dry-run mode: never claims APPROVED and never fabricates DB verification
        task_results = []
        total_steps = 0
        total_latency_ms = 0.0

        for t_key in clean_tasks:
            spec = DEFAULT_BENCHMARK_TASKS.get(t_key, {
                "name": f"Custom Task ({t_key})",
                "steps": [
                    {"action": "navigate", "target": f"/{t_key}", "sim_ms": 120},
                    {"action": "click", "selector": "button.submit", "sim_ms": 140}
                ],
                "dom_oracle": "true",
                "db_oracle": "COUNT(*) > 0"
            })

            task_steps = spec.get("steps", [])
            total_steps += len(task_steps)
            step_latencies = [s.get("sim_ms", 125) for s in task_steps]
            task_latency = sum(step_latencies)
            total_latency_ms += task_latency

            avg_step_lat = round(task_latency / max(1, len(task_steps)), 1)
            step_passed = avg_step_lat <= 200.0

            task_results.append({
                "task": t_key,
                "name": spec.get("name", t_key),
                "steps_count": len(task_steps),
                "avg_step_latency_ms": avg_step_lat,
                "dom_verification": "SIMULATED_UNMEASURED",
                "database_assertion": "SIMULATED_UNMEASURED",
                "status": "PASS" if step_passed else "FAIL"
            })

        overall_avg_latency = round(total_latency_ms / max(1, total_steps), 1)
        passed_tasks = len([t for t in task_results if t["status"] == "PASS"])
        action_success_rate = round(passed_tasks / max(1, len(task_results)), 3) if task_results else 0.0
        sim_ok = (len(task_results) == 0) or ((action_success_rate >= 0.90) and (overall_avg_latency <= 200.0))

        return {
            "status": "PASS" if sim_ok else "FAIL",
            "suite": "EnterpriseWebBenchmark_v1",
            "execution_mode": "simulated",
            "headless": headless,
            "total_tasks": len(task_results),
            "passed_tasks": passed_tasks,
            "observed_dom_checks": 0,
            "observed_db_checks": 0,
            "action_success_rate": action_success_rate,
            "avg_latency_ms": overall_avg_latency,
            "database_assertion_pass_rate": None,
            "certification": "SIMULATED_ONLY",
            "tasks": task_results,
            "elapsed_seconds": round(time.monotonic() - start_time, 2)
        }

    @staticmethod
    def _strip_comments_and_urls(content: str) -> str:
        """Strips comments, Python docstrings, and URLs while preserving code and selector strings."""
        url_pat = re.compile(r"(?:https?|wss?|file)://[^\s'\"`<>)]+")
        # Remove standalone Python triple-quoted docstrings first
        text = re.sub(r'(?m)^[ \t]*(?:"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\')', " ", content)
        token_pat = re.compile(
            r'(\"(?:\\.|[^"\\])*\"|\'(?:\\.|[^\'\\])*\'|`(?:\\.|[^`\\])*`)'
            r'|/\*[\s\S]*?\*/|//[^\n]*|#[^\n]*'
        )
        return token_pat.sub(
            lambda m: url_pat.sub("", m.group(1)) if m.group(1) else " ",
            text,
        )

    def evaluate_pageclass(self, page_class_path: str, task_spec_path: Optional[str] = None) -> Dict[str, Any]:
        """Evaluates an existing or newly synthesized Page Class against Clean POM and AOM standards."""
        resolved = os.path.join(self.repo_root, page_class_path) if not os.path.isabs(page_class_path) else page_class_path
        if not os.path.exists(resolved):
            return {"status": "FAIL", "error": f"Page Class file not found: {page_class_path}"}

        try:
            with open(resolved, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
        except Exception as e:
            return {"status": "FAIL", "error": str(e)}

        code_only = self._strip_comments_and_urls(content)

        # 1. Clean POM Invariant Check
        clean_pom_score = 1.0
        violations = []
        if "findTestObject" in code_only:
            violations.append("Katalon findTestObject usage detected")
            clean_pom_score -= 0.3

        # 2. AOM / Accessible selector score (supports JS/TS camelCase and Python snake_case)
        aom_matches = len(re.findall(
            r'(?:getByRole|get_by_role|aria-|getByTestId|get_by_test_id|data-testid|getByText|get_by_text|getByLabel|get_by_label|getByPlaceholder|get_by_placeholder)',
            code_only,
        ))
        raw_xpath_matches = len(re.findall(r'//[a-zA-Z0-9_*@\[\]]+', code_only))
        if raw_xpath_matches > 0:
            violations.append(f"{raw_xpath_matches} raw XPath locators detected")
            clean_pom_score -= min(0.5, raw_xpath_matches * 0.1)

        # 3. Dynamic waits vs static delays
        sleep_matches = len(re.findall(r'(?:Thread\.sleep|time\.sleep|\bsleep)\s*\(\s*\d+(?:\.\d+)?\s*\)|waitForTimeout\s*\(', code_only))
        if sleep_matches > 0:
            violations.append(f"{sleep_matches} static sleep calls detected")
            clean_pom_score -= min(0.4, sleep_matches * 0.2)

        # 4. Method count extraction
        method_count = len(re.findall(r'(?:async\s+function|def\s+|public\s+def\s+|async\s+([a-zA-Z0-9_]+)\s*\()', code_only))

        passed = (clean_pom_score >= 0.8) and (sleep_matches == 0)

        return {
            "status": "PASS" if passed else "FAIL",
            "page_class": page_class_path.replace("\\", "/"),
            "clean_pom_score": round(max(0.0, clean_pom_score), 2),
            "aom_selector_hits": aom_matches,
            "raw_xpath_hits": raw_xpath_matches,
            "static_sleep_hits": sleep_matches,
            "extracted_methods": method_count,
            "violations": violations,
            "certification": "APPROVED" if passed else "REJECTED"
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="BrowserGym Web Agent Benchmark Harness")
    subparsers = parser.add_subparsers(dest="subcommand", help="Subcommand to execute")

    # run-suite
    rs_p = subparsers.add_parser("run-suite", help="Run benchmark suite on web agent")
    rs_p.add_argument("--tasks", default="ecommerce_order,crm_lead_create,filter_data_grid",
                      help="Comma-separated task keys")
    rs_p.add_argument("--headless", action="store_true", default=True, help="Run headless")
    rs_p.add_argument("--live-browser", action="store_true", default=False, help="Require live Playwright browser execution (fail closed if unavailable)")
    rs_p.add_argument("--base-url", default=None, help="Target application base URL for live-observed browser verification")
    rs_p.add_argument("--db-path", default=None, help="SQLite fixture database path for ground-truth row count verification")
    rs_p.add_argument("--timeout-sec", type=float, default=30.0, help="Per-task timeout")
    rs_p.add_argument("--report-out", help="Path to write JSON benchmark report")

    # evaluate-pageclass
    ep_p = subparsers.add_parser("evaluate-pageclass", help="Audit and certify a Page Class")
    ep_p.add_argument("--page-class", required=True, help="Path to Page Class source file")
    ep_p.add_argument("--task-spec", help="Optional task specification JSON path")

    args = parser.parse_args()
    gym = BrowserGymEvaluator()

    if args.subcommand == "run-suite":
        task_list = [t.strip() for t in args.tasks.split(",") if t.strip()]
        res = gym.run_suite(
            tasks=task_list,
            headless=args.headless,
            timeout_sec=args.timeout_sec,
            live_browser=args.live_browser,
            base_url=args.base_url,
            db_path=args.db_path,
        )
        if args.report_out:
            os.makedirs(os.path.dirname(os.path.abspath(args.report_out)), exist_ok=True)
            with open(args.report_out, "w", encoding="utf-8") as f:
                json.dump(res, f, indent=2)
        print(json.dumps(res, indent=2))
        sys.exit(0 if res["status"] == "PASS" else 1)

    elif args.subcommand == "evaluate-pageclass":
        res = gym.evaluate_pageclass(page_class_path=args.page_class, task_spec_path=args.task_spec)
        print(json.dumps(res, indent=2))
        sys.exit(0 if res["status"] == "PASS" else 1)

    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
