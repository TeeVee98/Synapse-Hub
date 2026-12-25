# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-scenario verification suite for M40 Jira occurrence deduplication and durable outbox."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.util import find_spec
import json
from pathlib import Path
import threading
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest

from tools.contrib.jira_sync import JiraClient, JiraConfig
from tools.orchestration.qa_diagnosis import Diagnosis, Triage
from tools.orchestration.qa_sync import ReplicaState


def _issues():
    assert find_spec("tools.orchestration.qa_issues"), "Missing tools.orchestration.qa_issues"
    from tools.orchestration import qa_issues
    return qa_issues


class _FakeJiraSandbox:
    """Thread-safe loopback HTTP Jira REST sandbox supporting drop-response, throttle and auth fault injection."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.issues: dict[str, dict[str, Any]] = {}
        self.comments: dict[str, list[str]] = {}
        self.seq = 0
        self.create_calls = 0
        self.search_calls = 0
        self.drop_first_create_response = False
        self.fail_search_status: int | None = None
        self.fail_search_after: int = 0
        self.throttle_remaining = 0
        self.throttle_status = 429
        self.auth_status: int | None = None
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
                with sandbox.lock:
                    if sandbox.auth_status is not None:
                        self._send(sandbox.auth_status, {"errorMessages": ["Unauthorized"]})
                        return
                    if parsed.path == "/rest/api/2/search":
                        sandbox.search_calls += 1
                        if sandbox.fail_search_status is not None and sandbox.search_calls > sandbox.fail_search_after:
                            self._send(sandbox.fail_search_status, {"errorMessages": ["Search unavailable"]})
                            return
                        jql = parse_qs(parsed.query).get("jql", [""])[0]
                        matched = []
                        for key, doc in sandbox.issues.items():
                            labels = doc["fields"].get("labels", [])
                            if any(lbl in jql for lbl in labels):
                                matched.append({"key": key, "fields": doc["fields"]})
                        self._send(200, {"issues": matched})
                        return
                    if parsed.path.startswith("/rest/api/2/issue/"):
                        key = parsed.path.rsplit("/", 1)[-1]
                        doc = sandbox.issues.get(key)
                        if doc is None:
                            self._send(404, {"errorMessages": ["Not found"]})
                            return
                        self._send(200, doc)
                        return
                self._send(404, {"errorMessages": ["Unknown endpoint"]})

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
                parsed = urlparse(self.path)
                with sandbox.lock:
                    if sandbox.auth_status is not None:
                        self._send(sandbox.auth_status, {"errorMessages": ["Unauthorized"]})
                        return
                    if sandbox.throttle_remaining > 0:
                        sandbox.throttle_remaining -= 1
                        self._send(sandbox.throttle_status, {"errorMessages": ["Rate limited"]})
                        return
                    if parsed.path == "/rest/api/2/issue":
                        sandbox.create_calls += 1
                        sandbox.seq += 1
                        key = f"{payload['fields']['project']['key']}-{sandbox.seq}"
                        doc = {
                            "key": key,
                            "id": str(sandbox.seq),
                            "fields": {
                                **payload["fields"],
                                "status": {"name": "Open"},
                            },
                        }
                        sandbox.issues[key] = doc
                        if sandbox.drop_first_create_response:
                            sandbox.drop_first_create_response = False
                            self.close_connection = True
                            self.connection.close()
                            return
                        self._send(201, {"key": key, "id": str(sandbox.seq)})
                        return
                    if parsed.path.endswith("/comment"):
                        key = parsed.path.split("/")[-2]
                        sandbox.comments.setdefault(key, []).append(str(payload.get("body", "")))
                        self._send(201, {"id": "c-1"})
                        return
                self._send(404, {"errorMessages": ["Unknown endpoint"]})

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


def _make_adapter(sandbox: _FakeJiraSandbox, project_key: str = "DEMO"):
    qa_issues = _issues()
    cfg = JiraConfig(
        base_url=sandbox.base_url,
        email="qa-bot@example.test",
        api_token="sandbox-token-value",
        project_key=project_key,
    )
    return qa_issues.JiraDefectAdapter(JiraClient(cfg))


def _make_event(
    qa_issues: Any,
    *,
    event_id: str = "ev-1",
    project: str = "alpha",
    cluster_id: str = "clu-01",
    component: str = "checkout",
    frame_hash: str = "fh-1234",
    step_token: str = "pay",
    build: str = "b-10",
    env: str = "staging",
    category: str = "product",
    confidence: float = 0.91,
    triage: Triage | None = None,
    replica_state: ReplicaState | None = None,
    evidence_refs: tuple[str, ...] = ("run:r-1/case:c-1",),
    summary: str = "Payment total mismatch in checkout",
    recorded_utc: str = "2026-12-23T01:00:00Z",
) -> Any:
    diag = Diagnosis(
        cluster_id=cluster_id,
        category=category,
        confidence=confidence,
        reason="deterministic assertion failure",
        evidence=("assertion_diff",),
    )
    return qa_issues.OccurrenceEvent(
        event_id=event_id,
        project=project,
        cluster_id=cluster_id,
        component=component,
        frame_hash=frame_hash,
        step_token=step_token,
        build=build,
        env=env,
        diagnosis=diag,
        triage=triage,
        replica_state=replica_state or ReplicaState(cursor="10", pending=0, conflicts=0, lag_ms=100, project=project, watermark=10, stale=False),
        case_ids=("c-1",),
        evidence_refs=evidence_refs,
        recorded_utc=recorded_utc,
        summary=summary,
    )


def test_positive_replay_100_dups_lost_create_and_concurrent_creates(tmp_path: Path) -> None:
    qa_issues = _issues()
    sandbox = _FakeJiraSandbox()
    sandbox.drop_first_create_response = True
    try:
        adapter = _make_adapter(sandbox, project_key="DEMO")
        policy = qa_issues.DefectPolicy(
            project="alpha",
            jira_project_key="DEMO",
            issue_type="Bug",
            min_confidence=0.65,
            field_mapping=(("component", "customfield_10010"), ("env", "environment")),
        )
        store = qa_issues.DefectIssueStore(tmp_path)

        # Simulate lost HTTP response after remote Jira issue creation succeeded
        first_ev = _make_event(qa_issues, event_id="ev-000", build="b-10", recorded_utc="2026-12-23T01:10:00Z")
        first_link = store.promote_occurrence(first_ev, policy, adapter, sleep_fn=lambda _: None)
        assert isinstance(first_link, qa_issues.IssueLink)
        with pytest.raises(FrozenInstanceError):
            first_link.state = "closed"  # type: ignore[misc]
        assert first_link.issue_key == "DEMO-1"
        assert first_link.state == "open"
        assert sandbox.create_calls == 1
        assert sandbox.search_calls >= 1

        created = sandbox.issues["DEMO-1"]["fields"]
        assert created["customfield_10010"] == "checkout"
        assert created["environment"] == "staging"

        # Replay 100 duplicate and out-of-order events for the same occurrence group
        for idx in range(100):
            ev = _make_event(
                qa_issues,
                event_id=f"ev-{idx % 25:03d}" if idx < 50 else f"ev-{idx:03d}",
                build=f"b-{idx % 4}",
                recorded_utc=f"2026-12-23T00:{idx % 60:02d}:00Z",
            )
            link = store.promote_occurrence(ev, policy, adapter, sleep_fn=lambda _: None)
            assert link.issue_key == "DEMO-1"
            assert link.fingerprint == first_link.fingerprint
        assert sandbox.create_calls == 1

        # Concurrent creates on a second occurrence group produce exactly 1 remote issue
        race_results: list[Any] = []
        race_lock = threading.Lock()
        barrier = threading.Barrier(4)

        def worker(idx: int) -> None:
            ev = _make_event(
                qa_issues,
                event_id=f"race-{idx}",
                component="billing",
                frame_hash="fh-race",
                step_token="invoice",
            )
            barrier.wait()
            res = store.promote_occurrence(ev, policy, adapter, sleep_fn=lambda _: None)
            with race_lock:
                race_results.append(res)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5)
        assert len({r.issue_key for r in race_results}) == 1
        assert sandbox.create_calls == 2
    finally:
        sandbox.close()


def test_negative_policy_conflicts_revoked_creds_and_secret_redaction(tmp_path: Path) -> None:
    qa_issues = _issues()
    sandbox = _FakeJiraSandbox()
    try:
        adapter = _make_adapter(sandbox)
        policy = qa_issues.DefectPolicy(project="alpha", jira_project_key="DEMO", min_confidence=0.70)
        store = qa_issues.DefectIssueStore(tmp_path)

        # Policy-ineligible categories & low confidence never create Jira issues
        for bad_cat in ("flaky", "environment", "automation", "unknown"):
            ev = _make_event(qa_issues, event_id=f"cat-{bad_cat}", category=bad_cat)
            ok, reason = qa_issues.evaluate_promotion_eligibility(ev, policy)
            assert ok is False and reason
            res = store.promote_occurrence(ev, policy, adapter, sleep_fn=lambda _: None)
            assert res.issue_key is None and res.state == "skipped"

        low_conf = _make_event(qa_issues, event_id="low-c", confidence=0.50)
        assert store.promote_occurrence(low_conf, policy, adapter).state == "skipped"

        # Cross-project mismatch rejected
        wrong_proj = _make_event(qa_issues, event_id="xp-1", project="beta")
        with pytest.raises(ValueError, match="project"):
            store.promote_occurrence(wrong_proj, policy, adapter)

        # Unresolved replica conflicts or stale replica fail closed
        conflicted = _make_event(
            qa_issues,
            event_id="conf-1",
            replica_state=ReplicaState(cursor="1", pending=0, conflicts=1, lag_ms=10, project="alpha", watermark=1, stale=False),
        )
        assert store.promote_occurrence(conflicted, policy, adapter).state == "skipped"

        stale = _make_event(
            qa_issues,
            event_id="stale-1",
            replica_state=ReplicaState(cursor="1", pending=0, conflicts=0, lag_ms=999999, project="alpha", watermark=2, stale=True),
        )
        assert store.promote_occurrence(stale, policy, adapter).state == "skipped"

        # Require confirmed triage option enforces human confirmation
        strict_policy = qa_issues.DefectPolicy(
            project="alpha", jira_project_key="DEMO", min_confidence=0.70, require_confirmed_triage=True
        )
        assert store.promote_occurrence(_make_event(qa_issues, event_id="no-tri"), strict_policy, adapter).state == "skipped"
        confirmed = _make_event(
            qa_issues,
            event_id="yes-tri",
            summary="Fail Bearer secret-tok-12345 user alice@corp.example sk-abcdef1234567890",
            evidence_refs=("run:r-9/case:c-2", "ghp_1234567890abcdef123456"),
            triage=Triage(cluster_id="clu-01", label="product", reviewer="lead-qa"),
        )
        linked = store.promote_occurrence(confirmed, strict_policy, adapter, sleep_fn=lambda _: None)
        assert linked.issue_key == "DEMO-1"
        body = json.dumps(sandbox.issues["DEMO-1"])
        for leak in ("secret-tok-12345", "alice@corp.example", "sk-abcdef1234567890", "ghp_1234567890abcdef123456"):
            assert leak not in body

        # Revoked credentials fail closed without retry storm
        sandbox.auth_status = 401
        rev_ev = _make_event(qa_issues, event_id="rev-1", component="auth", frame_hash="fh-auth")
        rev_link = store.promote_occurrence(rev_ev, policy, adapter, sleep_fn=lambda _: None)
        assert rev_link.issue_key is None
        assert rev_link.state == "auth_failed"
        assert sandbox.create_calls == 1
    finally:
        sandbox.close()


def test_boundary_ambiguous_stop_throttle_pause_manual_reconcile_and_lf(tmp_path: Path) -> None:
    qa_issues = _issues()
    sandbox = _FakeJiraSandbox()
    try:
        adapter = _make_adapter(sandbox)
        store = qa_issues.DefectIssueStore(tmp_path)

        # Read-only status on empty workspace creates zero .synapse files
        empty_status = store.status()
        assert empty_status["links"] == 0 and empty_status["paused"] is False
        assert not (tmp_path / ".synapse").exists()

        policy = qa_issues.DefectPolicy(project="alpha", jira_project_key="DEMO", max_retries=3, base_backoff_s=0.01)

        # Ambiguous timeout + failed reconciliation search stops for manual reconciliation
        sandbox.drop_first_create_response = True
        sandbox.fail_search_status = 503
        sandbox.fail_search_after = 1
        amb_ev = _make_event(qa_issues, event_id="amb-1", component="cart", frame_hash="fh-amb")
        amb_link = store.promote_occurrence(amb_ev, policy, adapter, sleep_fn=lambda _: None)
        assert amb_link.issue_key is None
        assert amb_link.state == "reconcile_required"
        assert sandbox.create_calls == 1

        # Re-submitting same occurrence must NOT create a duplicate while reconcile_required
        amb_again = store.promote_occurrence(_make_event(qa_issues, event_id="amb-2", component="cart", frame_hash="fh-amb"), policy, adapter)
        assert amb_again.state == "reconcile_required"
        assert sandbox.create_calls == 1

        # Manual reconciliation links the issue cleanly
        reconciled = store.reconcile_manual(amb_link.fingerprint, "DEMO-1", state="open")
        assert reconciled.issue_key == "DEMO-1" and reconciled.state == "open"

        # 429 throttling retries with bounded backoff and succeeds
        sleeps: list[float] = []
        sandbox.fail_search_status = None
        sandbox.fail_search_after = 0
        sandbox.throttle_remaining = 2
        thr_ev = _make_event(qa_issues, event_id="thr-1", component="search", frame_hash="fh-thr")
        thr_link = store.promote_occurrence(thr_ev, policy, adapter, sleep_fn=sleeps.append)
        assert thr_link.issue_key == "DEMO-2"
        assert len(sleeps) == 2

        # Pause outbox queues locally without calling Jira, then flush delivers on resume
        before_creates = sandbox.create_calls
        store.pause_outbox(True)
        paused_ev = _make_event(qa_issues, event_id="pau-1", component="orders", frame_hash="fh-pau")
        paused_link = store.promote_occurrence(paused_ev, policy, adapter, sleep_fn=lambda _: None)
        assert paused_link.state == "queued" and paused_link.issue_key is None
        assert sandbox.create_calls == before_creates

        store.pause_outbox(False)
        flushed = store.flush_outbox(policy, adapter, sleep_fn=lambda _: None)
        assert flushed["linked"] == 1
        assert sandbox.create_calls == before_creates + 1

        # Restart/reload store preserves links and outbox uses LF-only line endings
        reloaded = qa_issues.DefectIssueStore(tmp_path)
        assert reloaded.get_link(paused_link.fingerprint).issue_key == "DEMO-3"
        outbox_bytes = (tmp_path / ".synapse/runtime/qa/defects/outbox.jsonl").read_bytes()
        assert b"\r\n" not in outbox_bytes
    finally:
        sandbox.close()


def test_w1_07_redact_secrets_outbox_dedup_and_project_mismatch(tmp_path: Path) -> None:
    """W1-07 (RC-038): Redact password/api_key/Basic, prevent duplicate outbox POSTs, reject cross-project reconcile."""
    qa_issues = _issues()
    redacted = qa_issues.redact_text(
        "password=SuperSecretPassword99 api_key=MY_SECRET_KEY_VALUE Basic dXNlcjpwYXNz"
    )
    for leak in ("SuperSecretPassword99", "MY_SECRET_KEY_VALUE", "dXNlcjpwYXNz"):
        assert leak not in redacted

    sandbox = _FakeJiraSandbox()
    try:
        adapter = _make_adapter(sandbox)
        policy = qa_issues.DefectPolicy(project="alpha", jira_project_key="DEMO", max_retries=1)
        store = qa_issues.DefectIssueStore(tmp_path)

        # Two queued outbox rows sharing the same fingerprint; first hits reconcile_required -> 1 POST total
        store.pause_outbox(True)
        ev1 = _make_event(qa_issues, event_id="q-dup-1", component="billing", frame_hash="fh-dup")
        ev2 = _make_event(qa_issues, event_id="q-dup-2", component="billing", frame_hash="fh-dup")
        link1 = store.promote_occurrence(ev1, policy, adapter, sleep_fn=lambda _: None)
        store.promote_occurrence(ev2, policy, adapter, sleep_fn=lambda _: None)
        store.pause_outbox(False)

        sandbox.drop_first_create_response = True
        sandbox.fail_search_status = 503
        sandbox.fail_search_after = 1
        flushed = store.flush_outbox(policy, adapter, sleep_fn=lambda _: None)
        assert flushed["reconcile_required"] == 1
        assert sandbox.create_calls == 1

        # Cross-project reconcile_manual must fail closed
        with pytest.raises(ValueError, match="project"):
            store.reconcile_manual(link1.fingerprint, "DEMO-9", project="beta")
        assert store.get_link(link1.fingerprint).project == "alpha"

        # Already-linked and foreign-project queued outbox rows must not fire extra POSTs
        store.pause_outbox(True)
        beta_pol = qa_issues.DefectPolicy(project="beta", jira_project_key="BETA", max_retries=1)
        store.promote_occurrence(
            _make_event(qa_issues, event_id="q-beta", project="beta", component="other", frame_hash="fh-beta"),
            beta_pol, adapter, sleep_fn=lambda _: None,
        )
        linked_ev = _make_event(qa_issues, event_id="q-linked", component="checkout", frame_hash="fh-linked")
        linked_fp = store.promote_occurrence(linked_ev, policy, adapter, sleep_fn=lambda _: None).fingerprint
        store.reconcile_manual(linked_fp, "DEMO-77", state="open", project="alpha")
        store.pause_outbox(False)
        creates_before = sandbox.create_calls
        flushed2 = store.flush_outbox(policy, adapter, sleep_fn=lambda _: None)
        assert flushed2 == {"linked": 0, "reconcile_required": 0, "auth_failed": 0, "queued": 0}
        assert sandbox.create_calls == creates_before
    finally:
        sandbox.close()


def test_w3_04_ambiguous_timeout_and_connection_errors_reconcile(tmp_path: Path) -> None:
    """W3-04 (RC-083): TimeoutError and ConnectionError trigger reconciliation without crashing."""
    qa_issues = _issues()

    class _FaultyAdapter:
        def __init__(self, exc: Exception, found_key: str | None) -> None:
            self.exc = exc
            self.found_key = found_key
            self.search_count = 0

        def search_by_correlation(self, _project_key: str, _token: str) -> str | None:
            self.search_count += 1
            return self.found_key

        def create_defect(self, _fields: Any) -> str:
            raise self.exc

    # Direct helper checks (Positive, Negative, Boundary)
    assert qa_issues._is_ambiguous_transport_error(TimeoutError("HTTP response lost after server commit")) is True
    assert qa_issues._is_ambiguous_transport_error(ConnectionError("broken pipe")) is True
    assert qa_issues._is_ambiguous_transport_error(TimeoutError("")) is True
    assert qa_issues._is_ambiguous_transport_error(ConnectionResetError("peer reset")) is True
    assert qa_issues._is_ambiguous_transport_error(TimeoutError("Jira API Error [401] Unauthorized")) is False
    assert qa_issues._is_ambiguous_transport_error(ValueError("bad field")) is False

    policy = qa_issues.DefectPolicy(project="alpha", jira_project_key="DEMO", max_retries=1)
    store = qa_issues.DefectIssueStore(tmp_path)

    # Positive: TimeoutError after remote commit reconciles to existing issue DEMO-42
    ad_ok = _FaultyAdapter(TimeoutError("HTTP response lost after server commit"), "DEMO-42")
    ad_ok.search_by_correlation = (lambda orig: lambda pk, tok: (setattr(ad_ok, "search_count", ad_ok.search_count + 1), None if ad_ok.search_count == 1 else "DEMO-42")[1])(ad_ok.search_by_correlation)
    lnk_ok = store.promote_occurrence(_make_event(qa_issues, event_id="to-1", component="pay", frame_hash="fh-to1"), policy, ad_ok)
    assert lnk_ok.state == "open" and lnk_ok.issue_key == "DEMO-42" and ad_ok.search_count == 2

    # Boundary: ConnectionError with no remote match enters reconcile_required and queues cleanly
    ad_miss = _FaultyAdapter(ConnectionError("socket lost"), None)
    lnk_miss = store.promote_occurrence(_make_event(qa_issues, event_id="ce-1", component="cart", frame_hash="fh-ce1"), policy, ad_miss)
    assert lnk_miss.state == "reconcile_required" and lnk_miss.issue_key is None and ad_miss.search_count == 2

    # Negative: non-transport ValueError still propagates; [401] TimeoutError routes to auth_failed
    ad_bad = _FaultyAdapter(ValueError("bad payload"), None)
    with pytest.raises(ValueError, match="bad payload"):
        store.promote_occurrence(_make_event(qa_issues, event_id="ve-1", component="auth", frame_hash="fh-ve1"), policy, ad_bad)
    ad_401 = _FaultyAdapter(TimeoutError("Jira API Error [401] Unauthorized"), None)
    lnk_401 = store.promote_occurrence(_make_event(qa_issues, event_id="au-1", component="auth", frame_hash="fh-au1"), policy, ad_401)
    assert lnk_401.state == "auth_failed"

    # Resilience: flush_outbox handles ConnectionError via reconciliation
    store.pause_outbox(True)
    store.promote_occurrence(_make_event(qa_issues, event_id="fl-1", component="ship", frame_hash="fh-fl1"), policy, ad_miss)
    store.pause_outbox(False)
    ad_fl = _FaultyAdapter(ConnectionError("socket lost"), None)
    fl = store.flush_outbox(policy, ad_fl, sleep_fn=lambda _: None)
    assert fl["reconcile_required"] == 1


def test_w5_02a_frozen_dtos_canonical_json_and_evidence_ref_sanitization(tmp_path: Path) -> None:
    """W5-02a (RC-039): Kill qa_issues mutants on frozen DTOs, canonical JSON writers, and empty evidence refs."""
    qa_issues = _issues()
    pol = qa_issues.DefectPolicy(project="alpha", jira_project_key="DEMO")
    with pytest.raises(FrozenInstanceError):
        pol.project = "beta"  # type: ignore[misc]
    ev = _make_event(qa_issues)
    with pytest.raises(FrozenInstanceError):
        ev.event_id = "mut"  # type: ignore[misc]

    # Canonical sorted ASCII JSON serialization for atomic writes and JSONL append
    jpath = tmp_path / "canon.json"
    qa_issues._atomic_write_json(jpath, {"z": "caf\u00e9", "a": 1})
    assert jpath.read_text(encoding="utf-8") == '{"a":1,"z":"caf\\u00e9"}'
    lpath = tmp_path / "canon.jsonl"
    qa_issues._append_jsonl_lf(lpath, {"z": "caf\u00e9", "a": 1})
    assert lpath.read_text(encoding="utf-8") == '{"a":1,"z":"caf\\u00e9"}\n'

    # Empty refs and redacted refs are both dropped while clean refs stay intact
    cleaned = qa_issues.sanitize_evidence_refs(["", "   ", "run:r1/case:c1", "ghp_1234567890abcdef123456"])
    assert cleaned == ("run:r1/case:c1",)


def test_m35_positive_tracker_intent_preview_submit_and_legacy_lookup(tmp_path: Path) -> None:
    """M35 positive: offline preview makes zero remote writes; submit converges; legacy link retained."""
    qa_issues = _issues()
    sandbox = _FakeJiraSandbox()
    try:
        client = JiraClient(
            JiraConfig(
                base_url=sandbox.base_url,
                email="qa-bot@example.test",
                api_token="sandbox-token-value",
                project_key="DEMO",
            )
        )
        preview_desc = client.preview_request(
            "/rest/api/2/issue",
            method="POST",
            data={"fields": {"summary": "Bearer secret-tok-123"}},
        )
        assert preview_desc["offline"] is True
        assert preview_desc["method"] == "POST"
        assert preview_desc["endpoint"] == "/rest/api/2/issue"
        assert sandbox.create_calls == 0 and sandbox.search_calls == 0

        adapter = qa_issues.JiraDefectAdapter(client)
        assert adapter.destination_id == "jira:DEMO"
        policy = qa_issues.DefectPolicy(project="alpha", jira_project_key="DEMO", max_retries=2)
        ev = _make_event(
            qa_issues,
            event_id="m35-ev-1",
            evidence_refs=("run:r1/allowed.png", "run:r1/private.har"),
            summary="Checkout failure token=supersecret123",
        )
        intent = qa_issues.build_tracker_intent(
            ev,
            policy,
            destination="jira:DEMO",
            action="create",
            candidate_sha="abc1234",
            evidence_digest="d" * 64,
            evidence_allowlist=("run:r1/allowed.png",),
        )
        assert isinstance(intent, qa_issues.TrackerIntent)
        with pytest.raises(FrozenInstanceError):
            intent.status = "submitted"  # type: ignore[misc]
        assert intent.offline_preview is True
        assert intent.status == "preview_only"
        assert intent.candidate_sha == "abc1234"
        assert intent.evidence_digest == "d" * 64
        assert intent.withheld_fields == ("run:r1/private.har",)
        assert "run:r1/allowed.png" in intent.fields["description"]
        assert "run:r1/private.har" not in intent.fields["description"]
        assert "supersecret123" not in json.dumps(intent.fields)
        assert intent.correlation_token == qa_issues.scoped_correlation_token(
            "alpha", "jira:DEMO", intent.fingerprint, "create"
        )
        assert qa_issues.TrackerIntent("s", "d", "p", "fp", "alpha", "jira:DEMO", "create", "t", {}).offline_preview is True
        assert sandbox.create_calls == 0 and sandbox.search_calls == 0

        store = qa_issues.DefectIssueStore(tmp_path)
        unapproved = store.submit_intent(intent, policy, adapter, sleep_fn=lambda _: None)
        assert unapproved.state == "preview_only" and unapproved.issue_key is None
        assert unapproved.occurrence_count == 1
        assert sandbox.create_calls == 0 and sandbox.search_calls == 0

        # Pre-seed legacy Jira issue carrying only the legacy correlation_token label
        legacy_tok = qa_issues.correlation_token("alpha", intent.fingerprint)
        sandbox.issues["DEMO-90"] = {
            "key": "DEMO-90",
            "fields": {"project": {"key": "DEMO"}, "labels": ["synapse-hub", legacy_tok], "status": {"name": "Open"}},
        }
        assert client.lookup_by_label("DEMO", legacy_tok) == "DEMO-90"
        assert adapter.lookup(intent) == "DEMO-90"

        linked = store.submit_intent(intent, policy, adapter, approved=True, sleep_fn=lambda _: None)
        assert linked.issue_key == "DEMO-90" and linked.state == "open"
        assert sandbox.create_calls == 0
        # Repeated approved submit reuses cached link without calling lookup again
        searches_before = sandbox.search_calls
        linked_again = store.submit_intent(intent, policy, adapter, approved=True, sleep_fn=lambda _: None)
        assert linked_again.issue_key == "DEMO-90" and linked_again.project == "alpha"
        assert sandbox.search_calls == searches_before
    finally:
        sandbox.close()


def test_m35_negative_rate_limit_timeout_and_permission_loss(tmp_path: Path) -> None:
    """M35 negative: 429 retries, timeout-after-create reconciles, 401/403 records auth_failed."""
    qa_issues = _issues()
    sandbox = _FakeJiraSandbox()
    try:
        adapter = _make_adapter(sandbox, project_key="DEMO")
        policy = qa_issues.DefectPolicy(project="alpha", jira_project_key="DEMO", max_retries=2, base_backoff_s=0.01)
        store = qa_issues.DefectIssueStore(tmp_path)
        sleeps: list[float] = []

        # 429 throttle followed by success converges to one link
        sandbox.throttle_remaining = 1
        sandbox.throttle_status = 429
        ev_rl = _make_event(qa_issues, event_id="m35-rl", component="orders", frame_hash="fh-rl")
        intent_rl = qa_issues.build_tracker_intent(ev_rl, policy, destination="jira:DEMO", candidate_sha="sha1")
        link_rl = store.submit_intent(intent_rl, policy, adapter, approved=True, sleep_fn=sleeps.append)
        assert link_rl.issue_key == "DEMO-1" and link_rl.state == "open"
        assert sleeps == [0.01]

        # Timeout after creation reconciles to the created key without duplicate POST
        sandbox.drop_first_create_response = True
        ev_to = _make_event(qa_issues, event_id="m35-to", component="refund", frame_hash="fh-to")
        intent_to = qa_issues.build_tracker_intent(ev_to, policy, destination="jira:DEMO", candidate_sha="sha1")
        link_to = store.submit_intent(intent_to, policy, adapter, approved=True, sleep_fn=lambda _: None)
        assert link_to.issue_key == "DEMO-2" and link_to.state == "open"
        # Repeat submit stays converged on DEMO-2
        repeat_to = store.submit_intent(intent_to, policy, adapter, approved=True, sleep_fn=lambda _: None)
        assert repeat_to.issue_key == "DEMO-2"
        assert sandbox.create_calls == 2

        # Permission loss (403) surfaces auth_failed and does not crash
        sandbox.auth_status = 403
        ev_auth = _make_event(qa_issues, event_id="m35-auth", component="admin", frame_hash="fh-auth")
        intent_auth = qa_issues.build_tracker_intent(ev_auth, policy, destination="jira:DEMO", candidate_sha="sha1")
        link_auth = store.submit_intent(intent_auth, policy, adapter, approved=True, sleep_fn=lambda _: None)
        assert link_auth.state == "auth_failed" and link_auth.issue_key is None
    finally:
        sandbox.close()


def test_m35_boundary_scoped_correlation_distinguishes_project_dest_action(tmp_path: Path) -> None:
    """M35 boundary: correlation scopes by project, destination, occurrence, and action; cross-project rejected."""
    qa_issues = _issues()
    fp = qa_issues.occurrence_fingerprint("alpha", "checkout", "fh-1", "pay")
    t_jira = qa_issues.scoped_correlation_token("alpha", "jira:DEMO", fp, "create")
    t_gh = qa_issues.scoped_correlation_token("alpha", "github:org/repo", fp, "create")
    t_comment = qa_issues.scoped_correlation_token("alpha", "jira:DEMO", fp, "comment")
    t_beta = qa_issues.scoped_correlation_token("beta", "jira:DEMO", fp, "create")
    assert len({t_jira, t_gh, t_comment, t_beta}) == 4
    assert t_jira != qa_issues.correlation_token("alpha", fp)
    assert t_jira.startswith("synapse-occ-")

    default_act = qa_issues.build_tracker_intent(
        _make_event(qa_issues, event_id="m35-blank-act"),
        qa_issues.DefectPolicy(project="alpha", jira_project_key="DEMO"),
        destination="jira:DEMO",
        action="   ",
    )
    assert default_act.action == "create"
    comment_act = qa_issues.build_tracker_intent(
        _make_event(qa_issues, event_id="m35-comment-act"),
        qa_issues.DefectPolicy(project="alpha", jira_project_key="DEMO"),
        destination="jira:DEMO",
        action="Comment",
    )
    assert comment_act.action == "comment"

    zero_retry_store = qa_issues.DefectIssueStore(tmp_path)
    sandbox = _FakeJiraSandbox()
    try:
        zero_pol = qa_issues.DefectPolicy(project="alpha", jira_project_key="DEMO", max_retries=0)
        z_link = zero_retry_store.submit_intent(comment_act, zero_pol, _make_adapter(sandbox, "DEMO"), approved=True)
        assert z_link.issue_key == "DEMO-1"
    finally:
        sandbox.close()

    with pytest.raises(ValueError, match="destination"):
        qa_issues.build_tracker_intent(
            _make_event(qa_issues, event_id="m35-empty-dest"),
            qa_issues.DefectPolicy(project="alpha", jira_project_key="DEMO"),
            destination="   ",
        )
    with pytest.raises(ValueError, match="Cross-project"):
        qa_issues.build_tracker_intent(
            _make_event(qa_issues, event_id="m35-xp", project="beta"),
            qa_issues.DefectPolicy(project="alpha", jira_project_key="DEMO"),
            destination="jira:DEMO",
        )


def test_m35_contract_tracker_adapter_protocol_and_offline_client_preview() -> None:
    """M35 contract: JiraDefectAdapter conforms to TrackerAdapter and client preview accepts empty body."""
    qa_issues = _issues()
    cfg = JiraConfig(base_url="https://jira.example.test", email="a@b.test", api_token="tok", project_key="QA")
    client = JiraClient(cfg)
    preview = client.preview_request("/rest/api/2/search?jql=project=QA", method="GET")
    assert preview == {
        "offline": True,
        "method": "GET",
        "endpoint": "/rest/api/2/search?jql=project=QA",
        "base_url": "https://jira.example.test",
        "has_payload": False,
    }
    adapter = qa_issues.JiraDefectAdapter(client)
    assert isinstance(adapter, qa_issues.TrackerAdapter)
    assert adapter.preview(
        qa_issues.build_tracker_intent(
            _make_event(qa_issues, event_id="m35-c1"),
            qa_issues.DefectPolicy(project="alpha", jira_project_key="QA"),
            destination="jira:QA",
        )
    )["offline"] is True


def test_m36_positive_github_issues_dedup_pagination_and_isolation(tmp_path: Path) -> None:
    """M36 positive: duplicate event creates one GitHub issue; pagination finds existing; lesson env ignored."""
    from tools.orchestration.network_github import GitHubIssuesClient, HttpResponse

    qa_issues = _issues()
    calls: list[tuple[str, str, dict[str, str]]] = []
    created_issues: list[dict[str, Any]] = []
    existing_tok: list[str] = []

    def transport(url: str, method: str, headers: dict[str, str], body: bytes | None, _timeout: float) -> HttpResponse:
        calls.append((url, method, dict(headers)))
        if method == "GET" and "/issues?state=all" in url:
            if "page=2" not in url:
                return HttpResponse(
                    status=200,
                    body=json.dumps([{"number": 1, "html_url": "https://github.com/acme/qa-sandbox/issues/1", "state": "open", "labels": [{"name": "other"}]}]).encode("utf-8"),
                    headers={"Link": '<https://api.github.com/repos/acme/qa-sandbox/issues?state=all&per_page=100&page=2>; rel="next"'},
                )
            items = [{"number": 2, "html_url": "https://github.com/acme/qa-sandbox/issues/2", "state": "open", "labels": [{"name": t} for t in existing_tok]}]
            return HttpResponse(status=200, body=json.dumps(items).encode("utf-8"), headers={})
        if method == "POST" and url.endswith("/repos/acme/qa-sandbox/issues"):
            payload = json.loads((body or b"{}").decode("utf-8"))
            issue = {
                "number": 7,
                "html_url": "https://github.com/acme/qa-sandbox/issues/7",
                "state": "open",
                "title": payload["title"],
                "body": payload["body"],
                "labels": [{"name": lbl} for lbl in payload.get("labels", [])],
            }
            created_issues.append(issue)
            existing_tok.extend(payload.get("labels", []))
            return HttpResponse(status=201, body=json.dumps(issue).encode("utf-8"), headers={})
        raise AssertionError(f"Unexpected call: {method} {url}")

    # Issue token MUST come strictly from explicit token or SYNAPSE_ISSUE_GITHUB_TOKEN, never GH_TOKEN/GITHUB_TOKEN
    client = GitHubIssuesClient(
        allowed_repos=frozenset({"acme/qa-sandbox"}),
        token="issue-scoped-token",
        transport=transport,
    )
    adapter = qa_issues.GitHubDefectAdapter(client, owner="acme", repo="qa-sandbox")
    assert adapter.destination_id == "github:acme/qa-sandbox"
    policy = qa_issues.DefectPolicy(project="alpha", jira_project_key="QA")
    ev = _make_event(
        qa_issues,
        event_id="m36-ev-1",
        evidence_refs=("run:r1/ok.png",),
        summary="Checkout API 500",
    )
    intent = qa_issues.build_tracker_intent(
        ev,
        policy,
        destination="github:acme/qa-sandbox",
        candidate_sha="c0ffee1",
        evidence_digest="e" * 64,
        evidence_allowlist=("run:r1/ok.png",),
    )
    store = qa_issues.DefectIssueStore(tmp_path)
    first = store.submit_github_intent(intent, policy, adapter, approved=True, sleep_fn=lambda _: None)
    assert isinstance(first, qa_issues.GitHubIssueLink)
    with pytest.raises(FrozenInstanceError):
        first.status = "closed"  # type: ignore[misc]
    assert first.remote_id == "acme/qa-sandbox#7"
    assert first.repo_full_name == "acme/qa-sandbox"
    assert first.status == "open"
    assert len(created_issues) == 1
    assert created_issues[0]["title"] == "Checkout API 500"
    assert "Component: checkout" in created_issues[0]["body"]
    assert intent.correlation_token in [lbl["name"] for lbl in created_issues[0]["labels"]]
    assert all(hdr.get("Authorization") == "Bearer issue-scoped-token" for _, _, hdr in calls)

    # Second store / duplicate event uses paginated Link lookup and finds existing issue without POST
    store2 = qa_issues.DefectIssueStore(tmp_path / "second")
    existing_tok.clear()
    existing_tok.append(intent.correlation_token)
    dup = store2.submit_github_intent(intent, policy, adapter, approved=True, sleep_fn=lambda _: None)
    assert dup.remote_id == "acme/qa-sandbox#2"
    assert len(created_issues) == 1


def test_m36_negative_cross_repo_redirect_unauthorized_repo_and_withheld_file(tmp_path: Path) -> None:
    """M36 negative: cross-repo redirect, unapproved repo, missing scope, and withheld evidence cannot leak."""
    from tools.orchestration.network_github import GitHubIssuesClient, HttpResponse

    qa_issues = _issues()

    def redirect_transport(url: str, method: str, headers: dict[str, str], body: bytes | None, _timeout: float) -> HttpResponse:
        return HttpResponse(
            status=302,
            body=b"",
            headers={"Location": "https://api.github.com/repos/evil/other-repo/issues"},
        )

    client = GitHubIssuesClient(
        allowed_repos=frozenset({"acme/qa-sandbox"}),
        token="issue-scoped-token",
        transport=redirect_transport,
    )
    with pytest.raises(ValueError, match="Cross-repository redirect"):
        client.search_issue_by_token("acme", "qa-sandbox", "synapse-occ-abc")

    # Unauthorized repo denied before transport call
    with pytest.raises(PermissionError, match="allowlist"):
        client.create_issue("evil", "other-repo", "t", "b", ["l"])

    # Missing issue token raises PermissionError and never falls back to GH_TOKEN / GITHUB_TOKEN
    with pytest.raises(PermissionError, match="scope|token"):
        GitHubIssuesClient(
            allowed_repos=frozenset({"acme/qa-sandbox"}),
            token="",
            env={"GH_TOKEN": "lesson-repo-token", "GITHUB_TOKEN": "lesson-repo-token"},
        )

    # Withheld evidence file blocks submission before any remote request
    called = False

    def boom_transport(*_args: Any) -> HttpResponse:
        nonlocal called
        called = True
        raise AssertionError("transport must not be called when evidence is withheld")

    safe_client = GitHubIssuesClient(
        allowed_repos=frozenset({"acme/qa-sandbox"}),
        token="issue-scoped-token",
        transport=boom_transport,
    )
    adapter = qa_issues.GitHubDefectAdapter(safe_client, owner="acme", repo="qa-sandbox")
    policy = qa_issues.DefectPolicy(project="alpha", jira_project_key="QA")
    ev = _make_event(qa_issues, event_id="m36-wh", evidence_refs=("run:r1/ok.png", "run:r1/secret.har"))
    intent = qa_issues.build_tracker_intent(
        ev, policy, destination="github:acme/qa-sandbox", evidence_allowlist=("run:r1/ok.png",)
    )
    store = qa_issues.DefectIssueStore(tmp_path)
    blocked = store.submit_github_intent(intent, policy, adapter, approved=True)
    assert blocked.status == "withheld_blocked"
    assert blocked.remote_id == ""
    assert blocked.withheld_fields == ("run:r1/secret.har",)
    assert called is False


def test_m36_boundary_response_validation_and_link_pagination_cap() -> None:
    """M36 boundary: invalid response schema, foreign html_url, non-HTTPS endpoint, and empty allowed_repos rejected."""
    from tools.orchestration.network_github import GitHubIssuesClient, HttpResponse

    with pytest.raises(ValueError, match="allowed_repos"):
        GitHubIssuesClient(allowed_repos=frozenset(), token="tok")
    with pytest.raises(ValueError, match="allowed_repos"):
        GitHubIssuesClient(allowed_repos=frozenset({"no-slash"}), token="tok")
    with pytest.raises(ValueError, match="number|state"):
        GitHubIssuesClient(allowed_repos=frozenset({"acme/qa-sandbox"}), token="tok", transport=lambda *_a: HttpResponse(201, json.dumps({"number": 0, "html_url": "https://github.com/acme/qa-sandbox/issues/0", "state": "open"}).encode("utf-8"), {})).create_issue("acme", "qa-sandbox", "t", "b", ["l"])
    with pytest.raises(ValueError, match="number|state"):
        GitHubIssuesClient(allowed_repos=frozenset({"acme/qa-sandbox"}), token="tok", transport=lambda *_a: HttpResponse(201, json.dumps({"number": 1, "html_url": "https://github.com/acme/qa-sandbox/issues/1", "state": ""}).encode("utf-8"), {})).create_issue("acme", "qa-sandbox", "t", "b", ["l"])
    with pytest.raises(ValueError, match="html_url"):
        GitHubIssuesClient(allowed_repos=frozenset({"acme/qa-sandbox"}), token="tok", transport=lambda *_a: HttpResponse(201, json.dumps({"number": 1, "html_url": "http://github.com/acme/qa-sandbox/issues/1", "state": "open"}).encode("utf-8"), {})).create_issue("acme", "qa-sandbox", "t", "b", ["l"])
    with pytest.raises(ValueError, match="Disallowed"):
        GitHubIssuesClient(allowed_repos=frozenset({"acme/qa-sandbox"}), token="tok")._request_json("http://api.github.com/repos/acme/qa-sandbox/issues", repo_full="acme/qa-sandbox")
    with pytest.raises(ValueError, match="Disallowed"):
        GitHubIssuesClient(allowed_repos=frozenset({"acme/qa-sandbox"}), token="tok")._request_json("https://evil.example.test/repos/acme/qa-sandbox/issues", repo_full="acme/qa-sandbox")
    with pytest.raises(PermissionError, match="token"):
        GitHubIssuesClient(allowed_repos=frozenset({"acme/qa-sandbox"}), env={})

    def bad_url_transport(url: str, method: str, headers: dict[str, str], body: bytes | None, _timeout: float) -> HttpResponse:
        return HttpResponse(
            status=201,
            body=json.dumps({"number": 9, "html_url": "https://github.com/other/repo/issues/9", "state": "open"}).encode("utf-8"),
            headers={},
        )

    client = GitHubIssuesClient(
        allowed_repos=frozenset({"acme/qa-sandbox"}),
        token="tok",
        transport=bad_url_transport,
    )
    with pytest.raises(ValueError, match="html_url"):
        client.create_issue("acme", "qa-sandbox", "t", "b", ["l"])


def test_m36_contract_github_adapter_conforms_and_preview_offline(tmp_path: Path) -> None:
    """M36 contract: GitHubDefectAdapter implements TrackerAdapter; unapproved submit returns preview_only."""
    from tools.orchestration.network_github import GitHubIssuesClient, HttpResponse

    qa_issues = _issues()
    patched_states: list[str] = []

    def rw_transport(url: str, method: str, headers: dict[str, str], body: bytes | None, _timeout: float) -> HttpResponse:
        if method == "PATCH":
            patched_states.append(json.loads((body or b"{}").decode("utf-8"))["state"])
            return HttpResponse(200, json.dumps({"number": 7, "html_url": "https://github.com/acme/qa-sandbox/issues/7", "state": patched_states[-1]}).encode("utf-8"), {})
        if method == "GET" and url.endswith("/issues/7"):
            return HttpResponse(200, json.dumps({"number": 7, "html_url": "https://github.com/acme/qa-sandbox/issues/7", "state": "open"}).encode("utf-8"), {})
        raise AssertionError(f"Unexpected call: {method} {url}")

    client = GitHubIssuesClient(allowed_repos=frozenset({"acme/qa-sandbox"}), token="tok", transport=rw_transport)
    with pytest.raises(ValueError, match="owner and repo"):
        qa_issues.GitHubDefectAdapter(client, owner="acme", repo="")
    adapter = qa_issues.GitHubDefectAdapter(client, owner="acme", repo="qa-sandbox")
    assert isinstance(adapter, qa_issues.TrackerAdapter)
    policy = qa_issues.DefectPolicy(project="alpha", jira_project_key="QA")
    intent = qa_issues.build_tracker_intent(
        _make_event(qa_issues, event_id="m36-prev", summary="Checkout crash"),
        policy,
        destination="github:acme/qa-sandbox",
    )
    prev = adapter.preview(intent)
    assert prev["offline"] is True
    assert prev["title"] == "Checkout crash"
    assert intent.correlation_token in prev["labels"]
    assert adapter.get_issue("acme/qa-sandbox#7")["number"] == 7
    assert adapter.transition_issue("acme/qa-sandbox#7", "Verified") == "closed"
    assert adapter.transition_issue("acme/qa-sandbox#7", "Reopened") == "open"
    assert patched_states == ["closed", "open"]
    store = qa_issues.DefectIssueStore(tmp_path)
    res = store.submit_github_intent(intent, policy, adapter)
    assert res.status == "preview_only" and res.remote_id == ""
