#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Hub Contract Truthfulness Regression Suite (Wave 1)
---------------------------------------------------
Verifies execution-safety and truthfulness invariants across Wave 1 skills and tools:
  - M1: Katalon process-group isolation (success, error, timeout) & doc link integrity.
  - M5: Web Vitals INP Pattern B requires observed interaction samples (never 0-default pass).
  - M8: Sample custom plugin fails closed on missing --headers and rejects empty header values.
  - M9: Cross-tool truthfulness pairs (BrowserGym, MIPRO, Plugin) and ADR-0036 presence.
"""

import contextlib
import http.server
import json
import os
import re
import signal
import sqlite3
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path
from typing import Any, Dict

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
KATALON_SKILL = REPO_ROOT / "skills" / "01-web-automation" / "katalon-cli-runner" / "SKILL.md"
WEB_VITALS_SKILL = (
    REPO_ROOT / "skills" / "04-performance-and-load" / "web-vitals-and-performance-profiler" / "SKILL.md"
)
PLUGIN_DIR = REPO_ROOT / "examples" / "plugins" / "sample-custom-plugin"
PLUGIN_TOOL = PLUGIN_DIR / "tools" / "custom_security_headers.py"
PLUGIN_SKILL = PLUGIN_DIR / "skills" / "custom-security-headers-audit" / "SKILL.md"
PLUGIN_FIXTURE = (
    PLUGIN_DIR / "skills" / "custom-security-headers-audit" / "examples" / "audit_fixture.json"
)
ADR_0036 = REPO_ROOT / "docs" / "adr" / "ADR-0036-skill-truthfulness-and-usage-telemetry.md"


def _spawn_process_group(mode: str) -> subprocess.Popen:
    """Spawns a child process in its own POSIX session/process group that signals READY on stdout."""
    if mode == "success":
        script = "import sys; print('READY', flush=True); sys.exit(0)"
    elif mode == "error":
        script = "import sys; print('READY', flush=True); sys.exit(2)"
    elif mode == "hang":
        script = (
            "import signal, sys\n"
            "print('READY', flush=True)\n"
            "signal.pause()\n"
        )
    else:
        raise ValueError(f"Unsupported process mode: {mode}")

    proc = subprocess.Popen(
        [sys.executable, "-c", script],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    assert proc.stdout is not None
    ready = proc.stdout.readline().strip()
    assert ready == "READY"
    return proc


def _cleanup_process_group(proc: subprocess.Popen) -> None:
    """Terminates only the target child's process group without touching sibling groups."""
    with contextlib.suppress(ProcessLookupError):
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    try:
        proc.wait(timeout=3.0)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        proc.wait(timeout=3.0)


def _is_process_alive(proc: subprocess.Popen) -> bool:
    return proc.poll() is None


# ---------------------------------------------------------------------------
# M1: Katalon Process-Group Isolation & Skill Contract
# ---------------------------------------------------------------------------


@pytest.mark.skipif(os.name == "nt", reason="POSIX process-group test")
def test_katalon_process_group_isolation_positive_success() -> None:
    """Positive: Cleaning up Group A after clean exit must leave sibling Group B alive."""
    group_b = _spawn_process_group("hang")
    group_a = _spawn_process_group("success")
    try:
        rc = group_a.wait(timeout=3.0)
        assert rc == 0
        _cleanup_process_group(group_a)
        assert _is_process_alive(group_b), "Sibling process Group B was unexpectedly terminated"
    finally:
        _cleanup_process_group(group_b)


@pytest.mark.skipif(os.name == "nt", reason="POSIX process-group test")
def test_katalon_process_group_isolation_negative_error() -> None:
    """Negative: Cleaning up Group A after non-zero error exit must leave sibling Group B alive."""
    group_b = _spawn_process_group("hang")
    group_a = _spawn_process_group("error")
    try:
        rc = group_a.wait(timeout=3.0)
        assert rc == 2
        _cleanup_process_group(group_a)
        assert _is_process_alive(group_b), "Sibling process Group B died during Group A error cleanup"
    finally:
        _cleanup_process_group(group_b)


@pytest.mark.skipif(os.name == "nt", reason="POSIX process-group test")
def test_katalon_process_group_isolation_boundary_timeout() -> None:
    """Boundary: Force-terminating timed-out Group A must terminate A while preserving Group B."""
    group_b = _spawn_process_group("hang")
    group_a = _spawn_process_group("hang")
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            group_a.wait(timeout=0.1)
        _cleanup_process_group(group_a)
        assert not _is_process_alive(group_a), "Timed-out Group A was not terminated"
        assert _is_process_alive(group_b), "Sibling Group B was killed by Group A timeout cleanup"
    finally:
        _cleanup_process_group(group_b)


def test_katalon_skill_contract_cli_no_unscoped_pkill_and_links() -> None:
    """CLI & Doc Contract: katalon-cli-runner must avoid global pkill/Get-Process and link all 3 refs."""
    content = KATALON_SKILL.read_text(encoding="utf-8")

    # Must NOT have unscoped process kills
    assert "pkill -f chromedriver" not in content
    assert "pkill -f katalon" not in content
    assert 'Get-Process -Name "chromedriver", "katalon"' not in content

    # Must document run-scoped process-group cleanup on Unix and PID tree cleanup on Windows
    assert "setsid" in content
    assert re.search(r"kill\s+--\s+-\$\{?[A-Za-z0-9_]+\}?", content), (
        "Expected POSIX process-group kill (`kill -- -$PGID`) in katalon-cli-runner/SKILL.md"
    )
    assert re.search(r"taskkill\s+/PID\s+.*\/T\s+\/F", content), (
        "Expected Windows parent-PID tree cleanup (`taskkill /PID ... /T /F`) in katalon-cli-runner/SKILL.md"
    )

    # Must link all 3 bundled references
    for ref_path in (
        "references/groovy-patterns.md",
        "references/katalon-api.md",
        "references/runner_commands.md",
    ):
        assert ref_path in content, f"Missing reference link: {ref_path}"
        assert (KATALON_SKILL.parent / ref_path).is_file()


# ---------------------------------------------------------------------------
# M5: Web Vitals INP Pattern B Sample Guard
# ---------------------------------------------------------------------------


def test_web_vitals_inp_snippet_positive_and_negative_contract() -> None:
    """Positive/Negative: Pattern B must never default unmeasured INP to 0ms and must label lab output."""
    content = WEB_VITALS_SKILL.read_text(encoding="utf-8")
    pattern_b_match = re.search(
        r"### Pattern B:.*?(?=### Pattern C:)",
        content,
        flags=re.DOTALL,
    )
    assert pattern_b_match is not None, "Pattern B section missing in web-vitals SKILL.md"
    snippet = pattern_b_match.group(0)

    # Must remove false-pass 0 fallback
    assert "|| 0" not in snippet
    assert "__maxEventDuration = 0" not in snippet

    # Must track observed sample counts and initialize maxDuration to null
    assert "observedCount" in snippet
    assert "interactionIds" in snippet
    assert "maxDuration: null" in snippet or "maxDuration = null" in snippet
    assert "UNMEASURED_INP" in snippet
    assert "lab" in snippet.lower()
    assert "observedCount" in snippet and "> 0" in snippet


def test_web_vitals_inp_node_vm_boundary_zero_and_slow_event() -> None:
    """Boundary: Node VM execution verifies 0 events -> UNMEASURED_INP, 120ms -> PASS, 250ms -> FAIL."""
    node_script = r"""
    function evaluateLabInp(entries) {
      const state = { observedCount: 0, interactionIds: [], maxDuration: null };
      for (const entry of entries) {
        if (typeof entry.duration === 'number') {
          state.observedCount += 1;
          if (entry.interactionId) state.interactionIds.push(entry.interactionId);
          if (state.maxDuration === null || entry.duration > state.maxDuration) {
            state.maxDuration = entry.duration;
          }
        }
      }
      if (state.observedCount === 0 || state.maxDuration === null) {
        return { status: 'UNMEASURED_INP', passed: false, observedCount: 0, maxDuration: null, method: 'lab-performance-observer' };
      }
      return {
        status: state.maxDuration < 200 ? 'PASS' : 'FAIL',
        passed: state.maxDuration < 200,
        observedCount: state.observedCount,
        maxDuration: state.maxDuration,
        method: 'lab-performance-observer'
      };
    }
    const results = {
      zero: evaluateLabInp([]),
      fast: evaluateLabInp([{ interactionId: 101, duration: 120 }]),
      slow: evaluateLabInp([{ interactionId: 102, duration: 250 }])
    };
    console.log(JSON.stringify(results));
    """
    proc = subprocess.run(
        ["node", "-e", node_script],
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    )
    payload = json.loads(proc.stdout)
    assert payload["zero"]["status"] == "UNMEASURED_INP"
    assert payload["zero"]["passed"] is False
    assert payload["zero"]["maxDuration"] is None
    assert payload["fast"]["status"] == "PASS"
    assert payload["fast"]["passed"] is True
    assert payload["slow"]["status"] == "FAIL"
    assert payload["slow"]["passed"] is False


# ---------------------------------------------------------------------------
# M8: Sample Custom Plugin Fail-Closed Audit & Doc Accuracy
# ---------------------------------------------------------------------------


def test_plugin_headers_cli_positive_valid_fixture(tmp_path: Path) -> None:
    """Positive CLI: Documented fixture path passes with COMPLIANT verdict and JSON report."""
    report_path = tmp_path / "valid_report.json"
    proc = subprocess.run(
        [
            sys.executable,
            str(PLUGIN_TOOL),
            "--headers",
            "skills/custom-security-headers-audit/examples/audit_fixture.json",
            "--report",
            str(report_path),
        ],
        cwd=str(PLUGIN_DIR),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 0, f"Expected exit 0, got {proc.returncode}: {proc.stderr}"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["status"] == "COMPLIANT"
    assert report["missing_headers"] == 0
    assert report["empty_value_headers"] == 0


def test_plugin_headers_cli_negative_missing_fixture(tmp_path: Path) -> None:
    """Negative CLI: Missing --headers path must fail closed with exit code 2 and no COMPLIANT verdict."""
    report_path = tmp_path / "missing_report.json"
    proc = subprocess.run(
        [
            sys.executable,
            str(PLUGIN_TOOL),
            "--headers",
            "examples/nonexistent_fixture.json",
            "--report",
            str(report_path),
        ],
        cwd=str(PLUGIN_DIR),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 2, f"Expected exit 2 on missing fixture, got {proc.returncode}"
    assert "COMPLIANT" not in proc.stdout
    assert "INPUT_ERROR" in proc.stderr or "not found" in proc.stderr.lower()


def test_plugin_headers_boundary_empty_value_rejected(tmp_path: Path) -> None:
    """Boundary: Empty or whitespace-only header values must be flagged EMPTY_VALUE and fail compliance."""
    fixture = tmp_path / "empty_values.json"
    report_path = tmp_path / "empty_report.json"
    fixture.write_text(
        json.dumps(
            {
                "Strict-Transport-Security": "",
                "X-Content-Type-Options": "   ",
                "X-Frame-Options": "DENY",
                "Content-Security-Policy": "default-src 'self'",
                "Referrer-Policy": "strict-origin-when-cross-origin",
            }
        ),
        encoding="utf-8",
    )
    proc = subprocess.run(
        [
            sys.executable,
            str(PLUGIN_TOOL),
            "--headers",
            str(fixture),
            "--report",
            str(report_path),
        ],
        cwd=str(PLUGIN_DIR),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 1
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["status"] == "NON_COMPLIANT"
    assert report["empty_value_headers"] == 2
    statuses = {f["header"]: f["status"] for f in report["findings"]}
    assert statuses["strict-transport-security"] == "EMPTY_VALUE"
    assert statuses["x-content-type-options"] == "EMPTY_VALUE"


def test_plugin_skill_contract_claims_and_fixture_path() -> None:
    """Doc Contract: Plugin SKILL.md must point to the real fixture path and omit unimplemented claims."""
    content = PLUGIN_SKILL.read_text(encoding="utf-8")
    assert "skills/custom-security-headers-audit/examples/audit_fixture.json" in content
    assert PLUGIN_FIXTURE.is_file()
    assert "--headers examples/audit_fixture.json" not in content
    assert "Permissions-Policy" not in content
    assert "CVSS" not in content
    assert "Markdown" not in content


def test_plugin_headers_inprocess_unit_and_cli_mutation_coverage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """In-process mutation coverage for custom_security_headers.py (DTO, audit_headers, and main)."""
    from dataclasses import FrozenInstanceError

    tools_dir = str(PLUGIN_DIR / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import custom_security_headers as csh

    # 1. DTO frozen check
    dto = csh.PluginHeaderAuditDTO(100.0, "COMPLIANT", 5, 0, 0, "fixture.json")
    with pytest.raises(FrozenInstanceError):
        setattr(dto, "score", 0.0)

    # 2. audit_headers: full compliant (100.0), 1 empty (80.0 COMPLIANT), 2 empty (60.0 NON_COMPLIANT), non-str value
    full_res = csh.audit_headers(
        {
            "Strict-Transport-Security": "max-age=31536000",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Content-Security-Policy": "default-src 'self'",
            "Referrer-Policy": "strict-origin-when-cross-origin",
        },
        fixture_source="ok.json",
    )
    assert full_res["score"] == 100.0
    assert full_res["status"] == "COMPLIANT"
    assert full_res["missing_headers"] == 0
    assert full_res["empty_value_headers"] == 0
    assert all(f["status"] == "PRESENT" for f in full_res["findings"])

    two_bad = csh.audit_headers(
        {
            "Strict-Transport-Security": "",
            "X-Content-Type-Options": 123,
            "X-Frame-Options": "DENY",
            "Content-Security-Policy": "default-src 'self'",
            "Referrer-Policy": "no-referrer",
        },
        fixture_source="bad.json",
    )
    assert two_bad["score"] == 60.0
    assert two_bad["status"] == "NON_COMPLIANT"
    assert two_bad["missing_headers"] == 0
    assert two_bad["empty_value_headers"] == 2

    all_missing = csh.audit_headers({}, fixture_source="empty.json")
    assert all_missing["score"] == 0.0
    assert all_missing["missing_headers"] == 5
    assert all_missing["empty_value_headers"] == 0

    # 3. In-process main() — valid fixture (rc=0, [PASS])
    rep_ok = tmp_path / "inproc_ok.json"
    monkeypatch.setattr(
        sys, "argv", ["custom_security_headers.py", "--headers", str(PLUGIN_FIXTURE), "--report", str(rep_ok)]
    )
    assert csh.main() == 0
    out_ok = capsys.readouterr().out
    assert "[PASS] strict-transport-security: PRESENT" in out_ok
    assert "Compliance Score    : 100.0%" in out_ok

    # 4. In-process main() — non-compliant fixture (rc=1, [WARN])
    bad_fx = tmp_path / "inproc_bad.json"
    bad_fx.write_text(json.dumps({"Strict-Transport-Security": "   "}), encoding="utf-8")
    rep_bad = tmp_path / "inproc_bad_rep.json"
    monkeypatch.setattr(
        sys, "argv", ["custom_security_headers.py", "--headers", str(bad_fx), "--report", str(rep_bad)]
    )
    assert csh.main() == 1
    out_bad = capsys.readouterr().out
    assert "[WARN] strict-transport-security: EMPTY_VALUE" in out_bad

    # 5. In-process main() — missing fixture (rc=2, structured stderr INPUT_ERROR)
    monkeypatch.setattr(
        sys, "argv", ["custom_security_headers.py", "--headers", str(tmp_path / "no_such.json")]
    )
    assert csh.main() == 2
    err_payload = json.loads(capsys.readouterr().err)
    assert err_payload["status"] == "INPUT_ERROR"
    assert err_payload["score"] == 0.0
    assert err_payload["empty_value_headers"] == 0

    # 6. In-process main() — invalid JSON & non-dict root (rc=2)
    invalid_json = tmp_path / "broken.json"
    invalid_json.write_text("{bad", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["custom_security_headers.py", "--headers", str(invalid_json)])
    assert csh.main() == 2
    capsys.readouterr()

    list_json = tmp_path / "list.json"
    list_json.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["custom_security_headers.py", "--headers", str(list_json)])
    assert csh.main() == 2
    capsys.readouterr()

    # 7. Missing required --headers arg fails closed via argparse SystemExit(2)
    monkeypatch.setattr(sys, "argv", ["custom_security_headers.py"])
    with pytest.raises(SystemExit) as exc:
        csh.main()
    assert exc.value.code == 2
    capsys.readouterr()


# ---------------------------------------------------------------------------
# M9: Cross-Tool Truthfulness Pairs & ADR-0036
# ---------------------------------------------------------------------------


def _start_local_fixture_server() -> tuple[http.server.ThreadingHTTPServer, str]:
    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            body = b"<html><body><div id='order-confirm'>OrderConfirmationModal</div></body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}"


def _http_live_driver(base_url: str, task_key: str, spec: Dict[str, Any], timeout_sec: float) -> Dict[str, Any]:
    """Real HTTP driver verifying live local endpoint DOM response for offline deterministic testing."""
    target = spec["steps"][0].get("target", "/")
    url = base_url.rstrip("/") + target
    with urllib.request.urlopen(url, timeout=timeout_sec) as resp:  # nosec B310
        html = resp.read().decode("utf-8", errors="replace")
    dom_ok = "OrderConfirmationModal" in html
    return {
        "steps_count": len(spec.get("steps", [])),
        "avg_step_latency_ms": 12.5,
        "dom_verified": dom_ok,
        "observed_dom_checks": 1,
    }


def test_truthfulness_pair_browsergym_simulated_vs_live_certified(tmp_path: Path) -> None:
    """Pair 1: BrowserGym simulated mode is SIMULATED_ONLY; live HTTP+SQLite certifies only when DOM+DB pass."""
    from tools.orchestration.browsergym_eval import BrowserGymEvaluator

    gym = BrowserGymEvaluator(repo_root=str(REPO_ROOT))

    sim_res = gym.run_suite(tasks=["ecommerce_order"], live_browser=False)
    assert sim_res["execution_mode"] == "simulated"
    assert sim_res["certification"] == "SIMULATED_ONLY"
    assert sim_res["certification"] != "APPROVED"
    assert sim_res["database_assertion_pass_rate"] is None

    db_file = tmp_path / "gym.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, customer TEXT)")
    conn.commit()
    conn.close()

    server, base_url = _start_local_fixture_server()
    try:
        # UI succeeds, DB missing row -> REJECTED
        fail_res = gym.run_suite(
            tasks=["ecommerce_order"],
            live_browser=True,
            base_url=base_url,
            db_path=str(db_file),
            live_driver=_http_live_driver,
        )
        assert fail_res["execution_mode"] == "live_observed"
        assert fail_res["status"] == "FAIL"
        assert fail_res["certification"] == "REJECTED"
        assert fail_res["observed_db_checks"] == 1
        assert fail_res["database_assertion_pass_rate"] == 0.0

        # Insert matching DB row -> live_observed APPROVED
        conn = sqlite3.connect(str(db_file))
        conn.execute("INSERT INTO orders (customer) VALUES ('Test User')")
        conn.commit()
        conn.close()

        pass_res = gym.run_suite(
            tasks=["ecommerce_order"],
            live_browser=True,
            base_url=base_url,
            db_path=str(db_file),
            live_driver=_http_live_driver,
        )
        assert pass_res["execution_mode"] == "live_observed"
        assert pass_res["status"] == "PASS"
        assert pass_res["certification"] == "APPROVED"
        assert pass_res["observed_dom_checks"] == 1
        assert pass_res["observed_db_checks"] == 1
        assert pass_res["database_assertion_pass_rate"] == 1.0
    finally:
        server.shutdown()
        server.server_close()


def test_truthfulness_pair_mipro_heuristic_vs_real_mutation(tmp_path: Path) -> None:
    """Pair 2: MIPRO compile_module is SCREENED_ONLY/UNMEASURED; real mutation approves only with mutants > 0."""
    from tools.lint.mipro_assertion_tuner import MiproAssertionTuner

    tuner = MiproAssertionTuner(repo_root=str(REPO_ROOT))
    out_mod = tmp_path / "compiled.json"
    comp = tuner.compile_module("AssertionGenerator", trials=5, out_module=str(out_mod))

    assert comp["measurement_kind"] == "heuristic_screening"
    assert comp["mutation_status"] == "UNMEASURED"
    assert comp["mutation_score"] is None
    assert comp["applicable_mutants"] == 0
    assert comp["certification"] == "SCREENED_ONLY"
    assert "optimized_mutation_score" not in comp

    ev_screened = tuner.evaluate(str(out_mod))
    assert ev_screened["status"] == "FAIL"
    assert ev_screened["certification"] != "APPROVED"
    assert ev_screened["mutation_status"] == "UNMEASURED"

    # Real measured artifact with applicable_mutants > 0 and kill rate >= 0.85 -> APPROVED
    measured_mod = tmp_path / "measured.json"
    measured_mod.write_text(
        json.dumps(
            {
                "module": "AssertionGenerator",
                "measurement_kind": "live_mutation",
                "heuristic_screening_score": 0.92,
                "applicable_mutants": 10,
                "killed_mutants": 9,
                "mutation_score": 0.90,
                "mutation_status": "MEASURED",
                "certification": "APPROVED",
            }
        ),
        encoding="utf-8",
    )
    ev_real = tuner.evaluate(str(measured_mod))
    assert ev_real["status"] == "PASS"
    assert ev_real["certification"] == "APPROVED"
    assert ev_real["mutation_status"] == "MEASURED"


def test_truthfulness_pair_plugin_missing_vs_valid_fixture(tmp_path: Path) -> None:
    """Pair 3: Sample plugin fails closed on missing fixture and passes only on valid fixture."""
    missing = subprocess.run(
        [sys.executable, str(PLUGIN_TOOL), "--headers", str(tmp_path / "nope.json")],
        cwd=str(PLUGIN_DIR),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert missing.returncode == 2
    assert "COMPLIANT" not in missing.stdout

    valid = subprocess.run(
        [
            sys.executable,
            str(PLUGIN_TOOL),
            "--headers",
            str(PLUGIN_FIXTURE),
            "--report",
            str(tmp_path / "ok.json"),
        ],
        cwd=str(PLUGIN_DIR),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert valid.returncode == 0
    assert "COMPLIANT" in valid.stdout


def test_truthfulness_adr_0036_exists_and_structured() -> None:
    """ADR-0036 must record Wave 1-4 truthfulness and telemetry contract decisions."""
    assert ADR_0036.is_file(), f"Missing ADR-0036 at {ADR_0036}"
    text = ADR_0036.read_text(encoding="utf-8")
    for heading in ("## Context", "## Decision", "## Consequences"):
        assert heading in text, f"ADR-0036 missing section: {heading}"


def test_clean_pom_skill_payment_pair_matches_generated_contract():
    from tools.design.testcase_transpiler import parse_markdown_testcase, transpile_to_playwright_ts

    path = REPO_ROOT / "skills/01-web-automation/clean-pom-crafter/SKILL.md"
    skill = path.read_text(encoding="utf-8")
    fixture = re.search(r"```markdown\n(# Payment receipt.*?)```", skill, re.S)
    assert fixture is not None
    page, filename, spec, _ = transpile_to_playwright_ts(parse_markdown_testcase(fixture[1]))
    assert f"../pages/{filename[:-3]}" in spec
    assert 'getByText("Payment receipt", { exact: true })' in page
    assert "Payment denied" in skill and "fails" in skill
