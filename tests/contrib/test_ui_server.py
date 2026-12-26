#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/contrib/test_ui_server.py
-----------------------
Unit and integration tests for Synapse Hub Interactive QA Mission Control:
1. JobManager execution, streaming logs, and lifecycle.
2. HTTP REST APIs: /api/status, /api/run, /api/run/<id>.
3. Path traversal security on /reports/*.
4. Port allocation resilience.
"""

import os
import sys
import time
import json
import unittest
import urllib.request
import urllib.error
from typing import Optional
from threading import Thread

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(REPO_ROOT, "tools"))

from tools.contrib.ui_server import (
    JobManager,
    ThreadingHTTPServer,
    SynapseUiHandler,
    find_free_port,
    COMMAND_MAP
)


class TestUiServer(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), SynapseUiHandler)
        cls.port = cls.server.server_port
        cls.server_thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.server_thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_job_manager_lifecycle(self):
        """Verifies JobManager starts, streams output, and terminates cleanly."""
        jm = JobManager()
        self.assertIn("version", COMMAND_MAP)

        job_id = jm.start_job("version")
        self.assertTrue(job_id.startswith("job_"))

        # Wait for job to complete
        start_wait = time.time()
        completed = False
        while time.time() - start_wait < 5.0:
            info = jm.get_job(job_id)
            if info and info["status"] in ("PASSED", "FAILED"):
                completed = True
                break
            time.sleep(0.1)

        self.assertTrue(completed, "Job did not complete within timeout")
        final_info = jm.get_job(job_id)
        self.assertEqual(final_info["status"], "PASSED")
        self.assertEqual(final_info["exit_code"], 0)
        self.assertTrue(len(final_info["logs"]) > 0)
        log_text = "".join(final_info["logs"])
        self.assertIn("Synapse Hub CLI", log_text)

    def test_job_manager_rejects_disallowed_command(self):
        """Ensures JobManager strictly rejects arbitrary unauthorized commands."""
        jm = JobManager()
        with self.assertRaises(ValueError):
            jm.start_job("malicious_command_injection")

    def test_api_status_endpoint(self):
        """Tests GET /api/status returns valid JSON metadata."""
        url = f"{self.base_url}/api/status"
        with urllib.request.urlopen(url, timeout=3.0) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertRegex(data.get("version", ""), r"^\d+\.\d+\.\d+")
            self.assertEqual(data.get("status"), "ONLINE")
            self.assertIn("TeeVee98", data.get("author", ""))

    def test_get_index_html(self):
        """Tests GET / serves the SPA dashboard HTML."""
        url = f"{self.base_url}/"
        with urllib.request.urlopen(url, timeout=3.0) as resp:
            self.assertEqual(resp.status, 200)
            content = resp.read().decode("utf-8")
            self.assertIn("SYNAPSE HUB", content)
            self.assertIn("MISSION CONTROL", content)

    def test_api_run_flow(self):
        """Tests POST /api/run and subsequent polling via GET /api/run/<id>."""
        run_url = f"{self.base_url}/api/run"
        payload = json.dumps({"command": "version"}).encode("utf-8")
        req = urllib.request.Request(run_url, data=payload, headers={"Content-Type": "application/json"})

        with urllib.request.urlopen(req, timeout=3.0) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            job_id = data.get("job_id")
            self.assertTrue(job_id)

        # Poll the job
        poll_url = f"{self.base_url}/api/run/{job_id}?offset=0"
        with urllib.request.urlopen(poll_url, timeout=3.0) as resp:
            self.assertEqual(resp.status, 200)
            poll_data = json.loads(resp.read().decode("utf-8"))
            self.assertIn(poll_data.get("status"), ("RUNNING", "PASSED"))

    def test_path_traversal_protection_on_reports(self):
        """Verifies directory traversal attacks are blocked on /reports/."""
        traversal_url = f"{self.base_url}/reports/../../etc/passwd"
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(traversal_url, timeout=3.0)
        self.assertEqual(ctx.exception.code, 404)

        # Encoded traversal test
        encoded_url = f"{self.base_url}/reports/%2e%2e/package.json"
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(encoded_url, timeout=3.0)
        self.assertEqual(ctx.exception.code, 404)

    def test_cors_origin_policy(self):
        """Verifies localhost/127.0.0.1 are allowed while spoofed origins are rejected."""
        status_url = f"{self.base_url}/api/status"

        def _get_origin_resp(origin_val: str) -> Optional[str]:
            req = urllib.request.Request(status_url, headers={"Origin": origin_val, "Connection": "close"})
            for attempt in range(4):
                try:
                    with urllib.request.urlopen(req, timeout=5.0) as resp:
                        return resp.headers.get("Access-Control-Allow-Origin")
                except urllib.error.URLError:
                    if attempt == 3:
                        raise
                    time.sleep(0.05 * (attempt + 1))
            return None

        # Allowed origins
        for allowed in ("http://localhost:3000", "http://127.0.0.1:8080", "https://localhost"):
            self.assertEqual(_get_origin_resp(allowed), allowed)

        # Spoofed / Disallowed origins
        for disallowed in ("http://localhost.evil.com", "http://127.0.0.1.attacker.com", "http://evil.com", "http://fake-localhost"):
            self.assertIsNone(_get_origin_resp(disallowed))

    def test_find_free_port(self):
        """Verifies find_free_port returns a bindable port."""
        port = find_free_port(10000)
        self.assertIsInstance(port, int)
        self.assertGreaterEqual(port, 10000)

    def test_command_map_doctor_and_integrity(self):
        """Ensures COMMAND_MAP['doctor'] maps to check_env.py and all mapped targets exist."""
        from tools.contrib.ui_server import COMMAND_MAP
        self.assertIn("doctor", COMMAND_MAP)
        doctor_script = COMMAND_MAP["doctor"][1]
        self.assertTrue(doctor_script.endswith("check_env.py"), f"Expected check_env.py, got: {doctor_script}")
        for cmd_name, cmd_args in COMMAND_MAP.items():
            script_path = cmd_args[1]
            self.assertTrue(os.path.isfile(script_path), f"Mapped script for '{cmd_name}' missing: {script_path}")

    def test_target_project_scope_isolation(self):
        """Validates that get_command_for_target scopes commands to target directory instead of Hub mode."""
        from tools.contrib.ui_server import get_command_for_target
        dummy_target = os.path.abspath("/dummy/target/project")

        verify_cmd = get_command_for_target("verify", dummy_target)
        self.assertIn("--mode", verify_cmd)
        self.assertIn("target", verify_cmd)
        self.assertIn(dummy_target, verify_cmd)
        self.assertNotIn("hub", verify_cmd)

        lint_cmd = get_command_for_target("lint", dummy_target)
        self.assertIn(dummy_target, lint_cmd)

        # Hub mode fallback when target is None or REPO_ROOT
        hub_verify_cmd = get_command_for_target("verify", None)
        self.assertIn("hub", hub_verify_cmd)

    def test_portal_job_state_machine_cancel_and_envelope_four_scenarios(self):
        """M4 4-Scenario Battery: unified JobStatus FSM, cancel transition, state_envelope, and dashboard resilience."""
        import threading
        from tools.contrib.ui_server import DashboardJobManager, JobManager
        from tools.dashboard.serve_dashboard import collect_hub_telemetry, generate_dashboard_html

        waiter = threading.Event()

        def _wait_terminal(fetch_fn, timeout_sec: float = 5.0):
            deadline = time.monotonic() + timeout_sec
            latest = None
            while time.monotonic() < deadline:
                latest = fetch_fn()
                if latest and latest["status"] in ("PASSED", "FAILED"):
                    return latest
                waiter.wait(0.05)
            return latest

        # Positive: JobManager emits additive state_envelope alongside legacy logs
        jm = JobManager()
        jid_legacy = jm.start_job("version")
        legacy_info = _wait_terminal(lambda: jm.get_job(jid_legacy))
        self.assertIsNotNone(legacy_info)
        self.assertEqual(legacy_info["status"], "PASSED")
        self.assertLess(legacy_info["duration"], 60.0)
        self.assertIn("state_envelope", legacy_info)
        self.assertEqual(legacy_info["state_envelope"]["machine"], "portal_job")
        self.assertEqual(legacy_info["state_envelope"]["current_state"], "PASSED")
        self.assertTrue(legacy_info["state_envelope"]["terminal"])
        self.assertEqual(legacy_info["state_envelope"]["allowed_next"], [])

        # Positive + Boundary: DashboardJobManager normal completion, failure, and cancel transitions
        djm = DashboardJobManager()
        self.assertIsNone(djm.get_latest_job_update())
        orig_spec = djm.get_command_spec

        def _custom_spec(cmd):
            if cmd == "sleep-test":
                return [sys.executable, "-c", "import threading; print('started', flush=True); threading.Event().wait(3.0)"]
            if cmd == "quick-ok":
                return [sys.executable, "-c", "print('quick_ok')"]
            if cmd == "spawn-fail":
                return ["__nonexistent_synapse_binary_xyz__"]
            return orig_spec(cmd)

        djm.get_command_spec = _custom_spec

        # 1. Normal completion: RUNNING -> PASSED
        ok_q, st_q, payload_q = djm.start_job("quick-ok")
        self.assertTrue(ok_q)
        self.assertEqual(st_q, "STARTED")
        qid = payload_q["job_id"]
        q_upd = _wait_terminal(lambda: djm.get_job_update(qid))
        self.assertIsNotNone(q_upd)
        self.assertEqual(q_upd["status"], "PASSED")
        self.assertEqual(q_upd["exit_code"], 0)
        self.assertEqual(q_upd["state_envelope"]["current_state"], "PASSED")
        self.assertTrue(any("Finished with exit code: 0" in ln for ln in q_upd["lines"]))

        # 2. Subprocess spawn failure: RUNNING -> FAILED with exit_code -1
        ok_f, _, payload_f = djm.start_job("spawn-fail")
        self.assertTrue(ok_f)
        fid = payload_f["job_id"]
        f_upd = _wait_terminal(lambda: djm.get_job_update(fid))
        self.assertIsNotNone(f_upd)
        self.assertEqual(f_upd["status"], "FAILED")
        self.assertEqual(f_upd["exit_code"], -1)
        self.assertEqual(f_upd["state_envelope"]["current_state"], "FAILED")
        self.assertTrue(any("Execution failure" in ln for ln in f_upd["lines"]))

        # 3. Active job cancellation: RUNNING -> CANCELLING -> CANCELLED
        ok, st, payload = djm.start_job("sleep-test")
        self.assertTrue(ok)
        self.assertEqual(st, "STARTED")
        run_id = payload["job_id"]
        self.assertEqual(payload["state_envelope"]["current_state"], "RUNNING")
        self.assertIn("CANCELLING", payload["state_envelope"]["allowed_next"])

        # Boundary: concurrent start rejected with BUSY
        ok_busy, st_busy, busy_payload = djm.start_job("sleep-test")
        self.assertFalse(ok_busy)
        self.assertEqual(st_busy, "BUSY")
        self.assertEqual(busy_payload["job_id"], run_id)

        # Positive: cancel active job
        c_ok, c_st, c_payload = djm.cancel_job(run_id)
        self.assertTrue(c_ok)
        self.assertEqual(c_st, "CANCELLED")
        self.assertEqual(c_payload["status"], "CANCELLED")
        self.assertTrue(c_payload["state_envelope"]["terminal"])
        self.assertIsNone(djm.active_job_id)

        # Negative: cancelling already-cancelled or missing job fails safely
        c2_ok, c2_st, _ = djm.cancel_job(run_id)
        self.assertFalse(c2_ok)
        self.assertEqual(c2_st, "NOT_CANCELLABLE")

        nf_ok, nf_st, _ = djm.cancel_job("job_does_not_exist")
        self.assertFalse(nf_ok)
        self.assertEqual(nf_st, "NOT_FOUND")

        inv_ok, inv_st, _ = djm.start_job("nonexistent_portal_cmd")
        self.assertFalse(inv_ok)
        self.assertEqual(inv_st, "INVALID_COMMAND")

        # Resilience: Dashboard HTML exposes unified portalState, rehydrate, backoff, and cancel action
        html = generate_dashboard_html(collect_hub_telemetry())
        self.assertIn("portalState", html)
        self.assertIn("rehydrateLatestJob", html)
        self.assertIn("cancelActiveJob", html)
        self.assertIn("maxPollRetries", html)
        self.assertIn("/cancel", html)


if __name__ == "__main__":
    unittest.main()


def test_cli_ui_optional_runtime_diagnostic_and_arguments(monkeypatch):
    from argparse import Namespace
    from unittest.mock import Mock
    from tests.helpers.cli_harness import run_cli_inprocess
    from tools import contrib
    from tools.core.cli import cmd_ui

    server = Mock()
    args = Namespace(host="127.0.0.1", port=0, no_browser=True, target=None, repo="sample")
    monkeypatch.setattr(contrib.ui_server, "run_server", server)
    cmd_ui(args)
    server.assert_called_once_with(host="127.0.0.1", port=0, open_browser=False, target_dir="sample")
    probe = """
import sys
from argparse import Namespace
from tools import contrib
from tools.core.cli import cmd_ui
_prev = sys.modules.get("tools.contrib.ui_server")
_had_attr = "ui_server" in contrib.__dict__
_prev_attr = contrib.__dict__.pop("ui_server", None)
try:
    sys.modules["tools.contrib.ui_server"] = None
    cmd_ui(Namespace(host="127.0.0.1", port=0, no_browser=True, target=None, repo="sample"))
finally:
    if _prev is None:
        sys.modules.pop("tools.contrib.ui_server", None)
    else:
        sys.modules["tools.contrib.ui_server"] = _prev
    if _had_attr:
        contrib.__dict__["ui_server"] = _prev_attr
"""
    result = run_cli_inprocess([sys.executable, "-c", probe], cwd=REPO_ROOT, text=True, capture_output=True, timeout=10)
    assert result.returncode == 2
    assert "optional.zip" in result.stderr
    assert "Traceback" not in result.stderr
