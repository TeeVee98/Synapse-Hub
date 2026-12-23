# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-scenario verification suite for M41 Jira lifecycle transitions and fix-bound retests."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.util import find_spec
import json
from pathlib import Path
import threading
from typing import Any
from urllib.parse import urlparse

import pytest

from tools.contrib.jira_sync import JiraClient, JiraConfig
from tools.orchestration.qa_merge import RunBundle
from tools.orchestration.qa_view import QualityView

WEBHOOK_SECRET = bytes.fromhex("55" * 32)
FIX_SHA_BAD = "a" * 40
FIX_SHA_GOOD = "b" * 40


def _lifecycle():
    assert find_spec("tools.orchestration.qa_lifecycle"), "Missing tools.orchestration.qa_lifecycle"
    from tools.orchestration import qa_lifecycle
    return qa_lifecycle


def _issues():
    assert find_spec("tools.orchestration.qa_issues"), "Missing tools.orchestration.qa_issues"
    from tools.orchestration import qa_issues
    return qa_issues


class _FakeJiraLifecycleSandbox:
    """Loopback HTTP Jira sandbox with configurable workflow transition names and read-back state."""

    def __init__(self, transition_names: tuple[str, ...] = ("Ready for QA", "Verified", "Reopened")) -> None:
        self.lock = threading.Lock()
        self.issues: dict[str, dict[str, Any]] = {
            "DEMO-1": {
                "key": "DEMO-1",
                "fields": {"summary": "Checkout bug", "status": {"name": "Open"}, "labels": ["synapse-hub"]},
            }
        }
        self.transitions = [{"id": str(i + 1), "name": name, "to": {"name": name}} for i, name in enumerate(transition_names)]
        self.applied_transitions: list[tuple[str, str]] = []
        self.comments: dict[str, list[str]] = {}
        sandbox = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                return

            def _send(self, status: int, body: dict[str, Any]) -> None:
                raw = json.dumps(body).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:
                parsed = urlparse(self.path)
                parts = [p for p in parsed.path.split("/") if p]
                with sandbox.lock:
                    if len(parts) == 6 and parts[-1] == "transitions":
                        self._send(200, {"transitions": sandbox.transitions})
                        return
                    if len(parts) == 5 and parts[:4] == ["rest", "api", "2", "issue"]:
                        doc = sandbox.issues.get(parts[4])
                        self._send(200, doc) if doc else self._send(404, {"errorMessages": ["Not found"]})
                        return
                    if parsed.path == "/rest/api/2/search":
                        self._send(200, {"issues": list(sandbox.issues.values())})
                        return
                self._send(404, {"errorMessages": ["Unknown"]})

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
                parts = [p for p in urlparse(self.path).path.split("/") if p]
                with sandbox.lock:
                    if len(parts) == 6 and parts[-1] == "transitions":
                        key = parts[4]
                        tid = str(payload.get("transition", {}).get("id", ""))
                        match = next((t for t in sandbox.transitions if t["id"] == tid), None)
                        if match is None or key not in sandbox.issues:
                            self._send(400, {"errorMessages": ["Invalid transition"]})
                            return
                        sandbox.issues[key]["fields"]["status"]["name"] = match["to"]["name"]
                        sandbox.applied_transitions.append((key, match["to"]["name"]))
                        self._send(204, {})
                        return
                    if len(parts) == 6 and parts[-1] == "comment":
                        key = parts[4]
                        sandbox.comments.setdefault(key, []).append(str(payload.get("body", "")))
                        self._send(201, {"id": "c-1"})
                        return
                self._send(404, {"errorMessages": ["Unknown"]})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)


def _adapter(sandbox: _FakeJiraLifecycleSandbox):
    qa_issues = _issues()
    cfg = JiraConfig(base_url=sandbox.base_url, email="qa@example.test", api_token="tok", project_key="DEMO")
    return qa_issues.JiraDefectAdapter(JiraClient(cfg))


def _fresh_view(project: str = "alpha", *, stale: bool = False, incomplete: int = 0) -> QualityView:
    return QualityView(project=project, watermark="10", incomplete=incomplete, stale=stale, total_cases=2)


def test_positive_custom_transitions_reopen_then_verify_and_read_back(tmp_path: Path) -> None:
    lc = _lifecycle()
    sandbox = _FakeJiraLifecycleSandbox(transition_names=("Awaiting QA", "QA Done", "Back to Dev"))
    try:
        adapter = _adapter(sandbox)
        policy = lc.LifecyclePolicy(
            project="alpha",
            jira_project_key="DEMO",
            ready_for_qa_states=("Awaiting QA",),
            verified_transition="QA Done",
            reopened_transition="Back to Dev",
            min_confidence=0.70,
        )
        # Move issue to Awaiting QA and run failing retest -> Back to Dev
        bad_bundle = RunBundle(
            manifest_id="m-bad", received=1, missing=0, verdict="failed", workers=("w1",),
            attempts=(("t.py", "c-1", "p", 1, "failed"),),
        )
        rec_fail = lc.evaluate_retest_and_transition(
            tmp_path,
            adapter,
            policy,
            issue_key="DEMO-1",
            fingerprint="occ-001",
            fix_sha=FIX_SHA_BAD,
            run_id="run-fail-1",
            run_revision=FIX_SHA_BAD,
            impacted_cases=("c-1",),
            bundle=bad_bundle,
            quality_view=_fresh_view(),
            confidence=0.92,
        )
        assert isinstance(rec_fail, lc.RetestReceipt)
        with pytest.raises(FrozenInstanceError):
            rec_fail.outcome = "verified"  # type: ignore[misc]
        assert rec_fail.outcome == "reopened"
        assert rec_fail.transition_applied == "Back to Dev"
        assert sandbox.issues["DEMO-1"]["fields"]["status"]["name"] == "Back to Dev"

        # Fresh build with passing retest for all impacted cases -> QA Done
        good_bundle = RunBundle(
            manifest_id="m-good", received=2, missing=0, verdict="passed", workers=("w1",),
            attempts=(("t.py", "c-1", "p", 1, "passed"), ("t.py", "c-2", "p", 1, "passed")),
        )
        rec_pass = lc.evaluate_retest_and_transition(
            tmp_path,
            adapter,
            policy,
            issue_key="DEMO-1",
            fingerprint="occ-001",
            fix_sha=FIX_SHA_GOOD,
            run_id="run-pass-2",
            run_revision=FIX_SHA_GOOD,
            impacted_cases=("c-1", "c-2"),
            bundle=good_bundle,
            quality_view=_fresh_view(),
            confidence=0.95,
        )
        assert rec_pass.outcome == "verified"
        assert rec_pass.transition_applied == "QA Done"
        assert sandbox.issues["DEMO-1"]["fields"]["status"]["name"] == "QA Done"
        assert sandbox.applied_transitions == [("DEMO-1", "Back to Dev"), ("DEMO-1", "QA Done")]

        status = lc.defects_status(tmp_path)
        assert status["retests"] == 2
        retest_bytes = (tmp_path / ".synapse/runtime/qa/defects/retests.jsonl").read_bytes()
        assert b"\r\n" not in retest_bytes
    finally:
        sandbox.close()


def test_negative_closure_gates_and_webhook_auth(tmp_path: Path) -> None:
    lc = _lifecycle()
    sandbox = _FakeJiraLifecycleSandbox()
    try:
        adapter = _adapter(sandbox)
        policy = lc.LifecyclePolicy(project="alpha", jira_project_key="DEMO", min_confidence=0.75)
        complete_pass = RunBundle(
            manifest_id="m-ok", received=2, missing=0, verdict="passed", workers=("w1",),
            attempts=(("t.py", "c-1", "p", 1, "passed"), ("t.py", "c-2", "p", 1, "passed")),
        )
        blocked_cases = [
            dict(fix_sha="", run_revision=FIX_SHA_GOOD, bundle=complete_pass, quality_view=_fresh_view(), confidence=0.95, unresolved_conflicts=0),
            dict(fix_sha=FIX_SHA_GOOD, run_revision=FIX_SHA_BAD, bundle=complete_pass, quality_view=_fresh_view(), confidence=0.95, unresolved_conflicts=0),
            dict(fix_sha=FIX_SHA_GOOD, run_revision=FIX_SHA_GOOD, bundle=complete_pass, quality_view=_fresh_view(), confidence=0.40, unresolved_conflicts=0),
            dict(fix_sha=FIX_SHA_GOOD, run_revision=FIX_SHA_GOOD, bundle=complete_pass, quality_view=_fresh_view(), confidence=0.95, unresolved_conflicts=1),
            dict(
                fix_sha=FIX_SHA_GOOD, run_revision=FIX_SHA_GOOD,
                bundle=RunBundle("m-part", 1, 1, "passed", ("w1",), (("t.py", "c-1", "p", 1, "passed"),)),
                quality_view=_fresh_view(), confidence=0.95, unresolved_conflicts=0,
            ),
            dict(fix_sha=FIX_SHA_GOOD, run_revision=FIX_SHA_GOOD, bundle=complete_pass, quality_view=_fresh_view(stale=True), confidence=0.95, unresolved_conflicts=0),
            dict(fix_sha=FIX_SHA_GOOD, run_revision=FIX_SHA_GOOD, bundle=complete_pass, quality_view=_fresh_view(incomplete=1), confidence=0.95, unresolved_conflicts=0),
        ]
        for idx, kwargs in enumerate(blocked_cases):
            rec = lc.evaluate_retest_and_transition(
                tmp_path, adapter, policy,
                issue_key="DEMO-1", fingerprint="occ-001", run_id=f"run-b-{idx}",
                impacted_cases=("c-1", "c-2"), **kwargs,
            )
            assert rec.outcome == "blocked_for_review", f"Case {idx} should block: {rec}"
            assert rec.transition_applied == ""
            assert rec.blocked_reasons
        assert sandbox.applied_transitions == []
        assert sandbox.issues["DEMO-1"]["fields"]["status"]["name"] == "Open"

        # Invalid or missing webhook signature rejected fail-closed
        unsigned = lc.LifecycleEvent(
            event_id="wh-bad", project="alpha", issue_key="DEMO-1", to_state="Ready for QA", fix_sha=FIX_SHA_GOOD
        )
        with pytest.raises(PermissionError, match="signature"):
            lc.process_lifecycle_event(tmp_path, adapter, policy, unsigned, webhook_secret=WEBHOOK_SECRET)
    finally:
        sandbox.close()


def test_boundary_echo_dedup_out_of_order_manual_override_and_poll_bounds(tmp_path: Path) -> None:
    lc = _lifecycle()
    sandbox = _FakeJiraLifecycleSandbox()
    try:
        adapter = _adapter(sandbox)
        policy = lc.LifecyclePolicy(project="alpha", jira_project_key="DEMO", poll_limit=2)

        def signed_ev(**kwargs: Any):
            body = {
                "event_id": kwargs["event_id"],
                "project": kwargs.get("project", "alpha"),
                "issue_key": kwargs.get("issue_key", "DEMO-1"),
                "to_state": kwargs["to_state"],
                "fix_sha": kwargs.get("fix_sha", ""),
                "event_seq": kwargs.get("event_seq", 0),
                "echo_token": kwargs.get("echo_token", ""),
                "manual_override": kwargs.get("manual_override", False),
            }
            sig = lc.sign_lifecycle_event(WEBHOOK_SECRET, body)
            return lc.LifecycleEvent(**body, recorded_utc=kwargs.get("recorded_utc", "2026-12-23T01:00:00Z"), signature=sig)

        # Trigger outbound transition first so an echo token exists in store
        good_bundle = RunBundle("m-e", 1, 0, "passed", ("w1",), (("t.py", "c-1", "p", 1, "passed"),))
        lc.evaluate_retest_and_transition(
            tmp_path, adapter, policy, issue_key="DEMO-1", fingerprint="occ-001",
            fix_sha=FIX_SHA_GOOD, run_id="run-echo", run_revision=FIX_SHA_GOOD,
            impacted_cases=("c-1",), bundle=good_bundle, quality_view=_fresh_view(), confidence=0.9,
        )
        echo_tok = lc.defects_status(tmp_path)["last_echo_tokens"]["DEMO-1"]
        assert echo_tok

        # Echoed event suppressed
        echo_res = lc.process_lifecycle_event(
            tmp_path, adapter, policy,
            signed_ev(event_id="e-echo", to_state="Verified", event_seq=10, echo_token=echo_tok),
            webhook_secret=WEBHOOK_SECRET,
        )
        assert echo_res["action"] == "suppressed_echo"

        # Higher seq processed, duplicate event_id and out-of-order lower seq ignored
        triggered: list[str] = []
        ev_hi = signed_ev(event_id="e-hi", to_state="Ready for QA", fix_sha=FIX_SHA_GOOD, event_seq=20)
        res_hi = lc.process_lifecycle_event(
            tmp_path, adapter, policy, ev_hi, webhook_secret=WEBHOOK_SECRET,
            retest_runner=lambda key, sha: (triggered.append(f"{key}:{sha}"), None)[1],
        )
        assert res_hi["action"] == "retest_triggered" and triggered == [f"DEMO-1:{FIX_SHA_GOOD}"]
        assert lc.process_lifecycle_event(tmp_path, adapter, policy, ev_hi, webhook_secret=WEBHOOK_SECRET)["action"] == "duplicate"
        ev_old = signed_ev(event_id="e-old", to_state="Open", event_seq=15)
        assert lc.process_lifecycle_event(tmp_path, adapter, policy, ev_old, webhook_secret=WEBHOOK_SECRET)["action"] == "out_of_order_ignored"

        # Manual override blocks subsequent automated retest trigger
        ev_manual = signed_ev(event_id="e-man", to_state="Won't Fix", event_seq=30, manual_override=True)
        assert lc.process_lifecycle_event(tmp_path, adapter, policy, ev_manual, webhook_secret=WEBHOOK_SECRET)["action"] == "manual_override_recorded"
        ev_after_man = signed_ev(event_id="e-after", to_state="Ready for QA", fix_sha=FIX_SHA_GOOD, event_seq=40)
        assert lc.process_lifecycle_event(tmp_path, adapter, policy, ev_after_man, webhook_secret=WEBHOOK_SECRET)["action"] == "manual_override_preserved"

        # Bounded poll_limit rejects < 1 and caps processed events
        with pytest.raises(ValueError, match="poll_limit"):
            lc.sync_defects(tmp_path, adapter, policy, events=[], poll_limit=0)
        batch = [signed_ev(event_id=f"p-{i}", to_state="Open", event_seq=50 + i) for i in range(5)]
        sync_res = lc.sync_defects(tmp_path, adapter, policy, events=batch, poll_limit=2, webhook_secret=WEBHOOK_SECRET)
        assert sync_res["processed"] == 2 and sync_res["truncated"] is True
    finally:
        sandbox.close()


def test_cli_defects_route_readonly_pause_resume_reconcile_and_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from tools.orchestration import qa_platform

    monkeypatch.chdir(tmp_path)
    assert qa_platform.main(["defects", "--action", "status", "--json"]) == 0
    empty = json.loads(capsys.readouterr().out)
    assert empty["links"] == 0 and empty["retests"] == 0 and empty["paused"] is False
    assert not (tmp_path / ".synapse").exists()

    assert qa_platform.main(["defects", "--action", "status", "--poll-limit", "0", "--json"]) == 2
    assert "error" in json.loads(capsys.readouterr().out)

    assert qa_platform.main(["defects", "--action", "pause", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["paused"] is True
    assert qa_platform.main(["defects", "--action", "resume", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["paused"] is False

    assert qa_platform.main(["defects", "--action", "reconcile", "--fingerprint", "occ-abc", "--issue-key", "DEMO-9", "--json"]) == 0
    rec = json.loads(capsys.readouterr().out)
    assert rec["issue_key"] == "DEMO-9" and rec["fingerprint"] == "occ-abc"
