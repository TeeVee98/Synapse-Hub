# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Unit tests for tools/orchestration/browsergym_eval.py (BrowserGym Web Agent Benchmark Harness)."""

import http.server
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path
from typing import Any, Dict

import pytest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS_DIR = os.path.join(ROOT_DIR, "tools")
for _p in (ROOT_DIR, TOOLS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tools.orchestration.browsergym_eval as browsergym_mod
from tools.orchestration.browsergym_eval import (
    BrowserGymEvaluator,
    main as browsergym_main,
)


@pytest.fixture
def temp_page_dir():
    tmp_dir = tempfile.mkdtemp()
    yield tmp_dir
    shutil.rmtree(tmp_dir, ignore_errors=True)


def _start_local_http_fixture(html_body: str):
    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            data = html_body.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format, *args):  # noqa: A002
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}"


def _http_fixture_driver(base_url: str, task_key: str, spec: Dict[str, Any], timeout_sec: float) -> Dict[str, Any]:
    target = spec["steps"][0].get("target", "/") if spec.get("steps") else "/"
    with urllib.request.urlopen(base_url.rstrip("/") + target, timeout=timeout_sec) as resp:  # nosec B310
        body = resp.read().decode("utf-8", errors="replace")
    dom_ok = "OrderConfirmationModal" in body or "Lead created successfully" in body or "TransactionGrid" in body
    return {
        "steps_count": len(spec.get("steps", [])),
        "avg_step_latency_ms": 15.0,
        "dom_verified": dom_ok,
        "observed_dom_checks": 1,
    }


def test_run_suite_default_tasks():
    """Positive/Truthfulness: Simulated dry-run never claims APPROVED and leaves DB pass rate unmeasured."""
    gym = BrowserGymEvaluator()
    res = gym.run_suite(tasks=["ecommerce_order", "crm_lead_create", "filter_data_grid"], headless=True)

    assert res["status"] == "PASS"
    assert res["execution_mode"] == "simulated"
    assert res["certification"] == "SIMULATED_ONLY"
    assert res["certification"] != "APPROVED"
    assert res["total_tasks"] == 3
    assert res["passed_tasks"] == 3
    assert res["observed_dom_checks"] == 0
    assert res["observed_db_checks"] == 0
    assert res["action_success_rate"] >= 0.90
    assert res["avg_latency_ms"] <= 200.0
    assert res["database_assertion_pass_rate"] is None


def test_run_suite_live_negative_unreachable_target_fails_closed():
    """Negative: Live mode with unreachable URL or missing Playwright fails closed without fake pass."""
    gym = BrowserGymEvaluator()
    res = gym.run_suite(
        tasks=["ecommerce_order"],
        live_browser=True,
        base_url="http://127.0.0.1:1",
        timeout_sec=1.0,
    )
    assert res["status"] == "FAIL"
    assert res["execution_mode"] == "unavailable"
    assert res["certification"] in ("UNAVAILABLE", "REJECTED")
    assert res["certification"] != "APPROVED"
    assert res["observed_dom_checks"] == 0
    assert res["observed_db_checks"] == 0


def test_run_suite_live_negative_ui_ok_but_db_row_missing(tmp_path: Path):
    """Negative: Local HTTP+SQLite fixture where UI succeeds but DB row is missing must be REJECTED."""
    db_file = tmp_path / "orders.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, customer TEXT)")
    conn.commit()
    conn.close()

    server, base_url = _start_local_http_fixture("<html><body>OrderConfirmationModal</body></html>")
    try:
        gym = BrowserGymEvaluator()
        res = gym.run_suite(
            tasks=["ecommerce_order"],
            live_browser=True,
            base_url=base_url,
            db_path=str(db_file),
            live_driver=_http_fixture_driver,
        )
        assert res["execution_mode"] == "live_observed"
        assert res["status"] == "FAIL"
        assert res["certification"] == "REJECTED"
        assert res["observed_dom_checks"] == 1
        assert res["observed_db_checks"] == 1
        assert res["database_assertion_pass_rate"] == 0.0
        assert res["tasks"][0]["dom_verification"] == "PASS"
        assert res["tasks"][0]["database_assertion"] == "FAIL"
    finally:
        server.shutdown()
        server.server_close()


def test_run_suite_live_positive_dom_and_db_observed_approved(tmp_path: Path):
    """Positive: Local HTTP+SQLite fixture with both DOM and DB row verified returns APPROVED."""
    db_file = tmp_path / "orders_ok.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, customer TEXT)")
    conn.execute("INSERT INTO orders (customer) VALUES ('Test User')")
    conn.commit()
    conn.close()

    server, base_url = _start_local_http_fixture("<html><body>OrderConfirmationModal</body></html>")
    try:
        gym = BrowserGymEvaluator()
        res = gym.run_suite(
            tasks=["ecommerce_order"],
            live_browser=True,
            base_url=base_url,
            db_path=str(db_file),
            live_driver=_http_fixture_driver,
        )
        assert res["execution_mode"] == "live_observed"
        assert res["status"] == "PASS"
        assert res["certification"] == "APPROVED"
        assert res["observed_dom_checks"] == 1
        assert res["observed_db_checks"] == 1
        assert res["database_assertion_pass_rate"] == 1.0
    finally:
        server.shutdown()
        server.server_close()


def test_run_suite_boundary_empty_tasks_and_cli_flags(monkeypatch, capsys, tmp_path: Path):
    """Boundary & CLI: Empty task list and --base-url/--db-path CLI flags fail closed cleanly."""
    gym = BrowserGymEvaluator()
    empty_res = gym.run_suite(tasks=[], live_browser=False)
    assert empty_res["total_tasks"] == 0
    assert empty_res["certification"] == "SIMULATED_ONLY"
    assert empty_res["database_assertion_pass_rate"] is None

    report_out = tmp_path / "live_report.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "browsergym_eval.py",
            "run-suite",
            "--tasks",
            "ecommerce_order",
            "--live-browser",
            "--base-url",
            "http://127.0.0.1:1",
            "--db-path",
            str(tmp_path / "missing.db"),
            "--report-out",
            str(report_out),
        ],
    )
    with pytest.raises(SystemExit) as exc:
        browsergym_main()
    assert exc.value.code == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "FAIL"
    assert payload["execution_mode"] == "unavailable"
    assert report_out.is_file()


def test_evaluate_pageclass_clean_pom(temp_page_dir):
    page_file = os.path.join(temp_page_dir, "GoodOrderPage.ts")
    with open(page_file, "w", encoding="utf-8") as f:
        f.write("\n".join([
            "export class GoodOrderPage {",
            "  async submitOrder() {",
            "    const btn = this.page.getByRole('button', { name: 'Submit' });",
            "    await btn.click();",
            "  }",
            "  async verifySuccess() {",
            "    await this.page.getByTestId('order-success').isVisible();",
            "  }",
            "}"
        ]))

    gym = BrowserGymEvaluator(repo_root=temp_page_dir)
    res = gym.evaluate_pageclass(page_file)

    assert res["status"] == "PASS"
    assert res["clean_pom_score"] >= 0.8
    assert res["aom_selector_hits"] >= 2
    assert res["raw_xpath_hits"] == 0
    assert res["static_sleep_hits"] == 0
    assert res["certification"] == "APPROVED"


def test_evaluate_pageclass_rejection_on_sleep_and_xpath(temp_page_dir):
    bad_page = os.path.join(temp_page_dir, "BadPage.ts")
    raw_xpath = "/" * 2 + 'div[@id="modal"]' + "/" * 2 + "button"
    with open(bad_page, "w", encoding="utf-8") as f:
        f.write("\n".join([
            "export class BadPage {",
            "  async brokenMethod() {",
            f"    await page.locator('{raw_xpath}').click();",
            "    Thread.sleep(5000);",
            "  }",
            "}"
        ]))

    gym = BrowserGymEvaluator(repo_root=temp_page_dir)
    res = gym.evaluate_pageclass(bad_page)

    assert res["status"] == "FAIL"
    assert res["certification"] == "REJECTED"
    assert res["raw_xpath_hits"] >= 1
    assert res["static_sleep_hits"] >= 1
    assert len(res["violations"]) >= 2


def test_verify_sqlite_oracle_all_branches_and_dto_frozen(tmp_path: Path, monkeypatch):
    """Boundary & Negative: Kills mutants in _verify_sqlite_oracle and BrowserGymVerdictDTO."""
    from dataclasses import FrozenInstanceError

    dto_cls = getattr(browsergym_mod, "BrowserGymVerdictDTO", None)
    assert dto_cls is not None
    dto = dto_cls(
        status="PASS",
        execution_mode="simulated",
        certification="SIMULATED_ONLY",
        total_tasks=1,
        passed_tasks=1,
        observed_dom_checks=0,
        observed_db_checks=0,
        action_success_rate=1.0,
        avg_latency_ms=100.0,
        database_assertion_pass_rate=None,
    )
    with pytest.raises(FrozenInstanceError):
        setattr(dto, "status", "FAIL")

    # Missing / None db_path
    assert BrowserGymEvaluator._verify_sqlite_oracle(None, "SELECT COUNT(*) FROM orders") == (
        False,
        False,
        "SQLite fixture missing or not provided",
    )
    assert BrowserGymEvaluator._verify_sqlite_oracle(str(tmp_path / "missing.db"), "SELECT COUNT(*) FROM orders")[0:2] == (
        False,
        False,
    )

    db_file = tmp_path / "oracle.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, customer TEXT)")
    conn.commit()
    conn.close()

    # Unsupported query (non-SELECT COUNT(*)) and empty query
    obs_bad, ok_bad, detail_bad = BrowserGymEvaluator._verify_sqlite_oracle(str(db_file), "DELETE FROM orders")
    assert (obs_bad, ok_bad) == (False, False)
    assert "Unsupported" in detail_bad
    assert BrowserGymEvaluator._verify_sqlite_oracle(str(db_file), "")[0:2] == (False, False)

    # SQLite error (table missing) returns (True, False, "sqlite_error=...")
    obs_err, ok_err, detail_err = BrowserGymEvaluator._verify_sqlite_oracle(
        str(db_file), "SELECT COUNT(*) FROM missing_table"
    )
    assert (obs_err, ok_err) == (True, False)
    assert detail_err.startswith("sqlite_error=")

    # Track real connection close + count=0 vs count=1
    closed_calls = []
    real_connect = sqlite3.connect

    class _TrackedConn:
        def __init__(self, inner):
            self._inner = inner

        def execute(self, q):
            return self._inner.execute(q)

        def close(self):
            closed_calls.append(True)
            self._inner.close()

    monkeypatch.setattr(sqlite3, "connect", lambda *a, **kw: _TrackedConn(real_connect(*a, **kw)))

    obs0, ok0, det0 = BrowserGymEvaluator._verify_sqlite_oracle(str(db_file), "  SELECT COUNT(*) FROM orders  ")
    assert (obs0, ok0, det0) == (True, False, "count=0")
    assert len(closed_calls) == 1

    conn2 = real_connect(str(db_file))
    conn2.execute("INSERT INTO orders (customer) VALUES ('Alice')")
    conn2.commit()
    conn2.close()

    obs1, ok1, det1 = BrowserGymEvaluator._verify_sqlite_oracle(str(db_file), "SELECT COUNT(*) FROM orders")
    assert (obs1, ok1, det1) == (True, True, "count=1")
    assert len(closed_calls) == 2

