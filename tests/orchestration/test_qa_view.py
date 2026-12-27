# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-scenario verification and 100k-case scale suite for M35 read-only quality views."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError
from importlib.util import find_spec
import json
import math
from pathlib import Path
import time

import pytest

from tools.orchestration.qa_service import SharedEvidenceService, canonical_digest, sign_event

SVC_KEY = bytes.fromhex("11" * 32)
ALICE_KEY = bytes.fromhex("22" * 32)
BOB_KEY = bytes.fromhex("33" * 32)
CAROL_KEY = bytes.fromhex("44" * 32)


def _view():
    assert find_spec("tools.orchestration.qa_view"), "Missing read-only quality view module"
    from tools.orchestration import qa_view
    return qa_view


def _append(
    svc: SharedEvidenceService,
    project: str,
    event_id: str,
    kind: str,
    producer: str,
    key_id: str,
    key: bytes,
    payload: dict,
    *,
    recorded_utc: str = "2026-12-22T12:00:00Z",
) -> None:
    dig = canonical_digest(payload)
    sig = sign_event(key, project, event_id, kind, 2, producer, key_id, dig)
    svc.append(project, event_id, kind, 2, producer, key_id, payload, sig, recorded_utc=recorded_utc)


def _setup_rich_service(tmp_path: Path) -> SharedEvidenceService:
    svc = SharedEvidenceService(tmp_path / "svc", service_key=SVC_KEY)
    svc.register_principal("alpha", "alice", "writer", "ak1", ALICE_KEY)
    svc.register_principal("alpha", "carol", "reader", "ck1", CAROL_KEY)
    svc.register_principal("beta", "bob", "writer", "bk1", BOB_KEY)

    run1 = {
        "run_id": "run-001",
        "build": "b101",
        "branch": "main",
        "engine": "pytest",
        "env": "linux-py312",
        "revision": "abc111",
        "recorded_utc": "2026-12-22T10:00:00Z",
        "cases": [
            {"case_id": "c-pass-1", "name": "test_login", "status": "passed", "duration_ms": 120},
            {
                "case_id": "c-fail-1",
                "name": "test_checkout",
                "status": "failed",
                "duration_ms": 340,
                "category": "product",
                "cluster_id": "cl-checkout",
                "flakiness_state": "suspected_flaky",
                "risk_score": 0.85,
                "issue_key": "QA-42",
                "decision": "block",
            },
            {
                "case_id": "c-unk-1",
                "name": "test_export",
                "status": "skipped",
                "duration_ms": None,
                "category": "unknown",
            },
        ],
    }
    run2 = {
        "run_id": "run-002",
        "build": "b102",
        "branch": "feat/pay",
        "engine": "playwright",
        "env": "linux-node20",
        "revision": "def222",
        "recorded_utc": "2026-12-22T11:00:00Z",
        "cases": [
            {"case_id": "c-pass-1", "name": "test_login", "status": "passed", "duration_ms": 100},
            {
                "case_id": "c-fail-1",
                "name": "test_checkout",
                "status": "passed",
                "duration_ms": 200,
                "risk_score": 0.25,
                "flakiness_state": "insufficient",
            },
        ],
    }
    _append(svc, "alpha", "ev-run-1", "run_summary", "alice", "ak1", ALICE_KEY, run1, recorded_utc="2026-12-22T10:00:00Z")
    _append(svc, "alpha", "ev-run-2", "run_summary", "alice", "ak1", ALICE_KEY, run2, recorded_utc="2026-12-22T11:00:00Z")
    _append(
        svc,
        "alpha",
        "ev-triage-1",
        "triage_feedback",
        "alice",
        "ak1",
        ALICE_KEY,
        {
            "triage_id": "tr-1",
            "run_id": "run-001",
            "target_type": "case",
            "target_id": "c-fail-1",
            "label": "product",
            "issue_key": "QA-42",
        },
        recorded_utc="2026-12-22T11:10:00Z",
    )
    _append(
        svc,
        "alpha",
        "ev-repair-1",
        "repair_outcome",
        "alice",
        "ak1",
        ALICE_KEY,
        {"repair_id": "rp-1", "case_id": "c-fail-1", "status": "verified", "verified": True},
        recorded_utc="2026-12-22T11:20:00Z",
    )
    _append(
        svc,
        "alpha",
        "ev-repair-2",
        "repair_outcome",
        "alice",
        "ak1",
        ALICE_KEY,
        {"repair_id": "rp-2", "case_id": "c-unk-1", "status": "rejected", "verified": False},
        recorded_utc="2026-12-22T11:25:00Z",
    )
    _append(
        svc,
        "beta",
        "ev-beta-1",
        "run_summary",
        "bob",
        "bk1",
        BOB_KEY,
        {
            "run_id": "beta-run-1",
            "build": "bb1",
            "branch": "main",
            "engine": "pytest",
            "cases": [{"case_id": "beta-c1", "name": "test_secret_beta", "status": "failed", "duration_ms": 50}],
        },
        recorded_utc="2026-12-22T11:30:00Z",
    )
    return svc


# ---------------------------------------------------------------------------
# 1. POSITIVE: Immutable DTO, versioned filters, reconciliation & drill-down
# ---------------------------------------------------------------------------


def test_positive_quality_view_reconciles_filters_and_drilldown(tmp_path: Path) -> None:
    qv = _view()
    svc = _setup_rich_service(tmp_path)
    try:
        idx = qv.QualityIndex()
        now_ts = time.mktime(time.strptime("2026-12-22T11:32:00Z", "%Y-%m-%dT%H:%M:%SZ")) - time.timezone
        view = qv.build_service_quality_view(
            svc,
            project="alpha",
            principal="alice",
            key_id="ak1",
            key=ALICE_KEY,
            max_staleness_s=3600,
            now=now_ts,
            index=idx,
        )
        assert isinstance(view, qv.QualityView)
        with pytest.raises(FrozenInstanceError):
            view.stale = True  # type: ignore[misc]
        assert view.project == "alpha"
        assert view.watermark == "5"
        assert view.incomplete == 0
        assert view.stale is False
        assert view.query_version == "v1"
        assert view.total_runs == 2
        assert view.total_cases == 5
        assert sum(view.status_counts.values()) == view.total_cases
        assert view.status_counts == {"passed": 3, "failed": 1, "skipped": 1, "blocked": 0}
        assert view.total_duration_ms == 760
        assert view.missing_timing_samples == 1
        assert view.unknown_counts["category_unknown"] == 1
        assert view.last_sync_utc == "2026-12-22T11:25:00Z"
        assert view.flaky_denominators["flaky_count"] == 1
        assert view.flaky_denominators["eligible_cases"] == 1
        assert view.flaky_denominators["insufficient_cases"] == 1
        assert view.repair_outcomes == {"verified": 1, "rejected": 1, "pending": 0, "total": 2}
        assert view.risk_calibration["denominator"] == 2
        assert view.risk_calibration["numerator"] == 1
        assert view.release_readiness["state"] in {"HOLD", "READY", "DENY"}
        assert any(ref["issue_key"] == "QA-42" for ref in view.issue_references)
        assert all(r["run_id"] != "beta-run-1" for r in view.runs)
        assert len(view.duration_trends) == 2
        assert len(view.failure_clusters) == 1
        assert view.failure_clusters[0]["cluster_id"] == "cl-checkout"

        # Filtered versioned query
        filtered = qv.build_service_quality_view(
            svc,
            project="alpha",
            principal="carol",
            key_id="ck1",
            key=CAROL_KEY,
            query=qv.QualityQuery(
                project="alpha",
                build="b101",
                branch="main",
                engine="pytest",
                status="failed",
                since_utc="2026-12-22T09:00:00Z",
                until_utc="2026-12-22T10:30:00Z",
                page=1,
                page_size=10,
                query_version="v1",
            ),
            max_staleness_s=3600,
            now=now_ts,
            index=idx,
        )
        assert filtered.total_cases == 1
        assert filtered.total_runs == 1
        assert filtered.status_counts["failed"] == 1

        # Drill-down run -> case -> redacted evidence -> issue/decision
        run_dd = qv.drilldown_run(svc, project="alpha", run_id="run-001", principal="carol", key_id="ck1", key=CAROL_KEY, index=idx)
        assert run_dd["run_id"] == "run-001"
        assert len(run_dd["cases"]) == 3
        case_dd = qv.drilldown_case(svc, project="alpha", case_id="c-fail-1", principal="carol", key_id="ck1", key=CAROL_KEY, index=idx)
        assert case_dd["case_id"] == "c-fail-1"
        assert len(case_dd["timeline"]) == 2
        assert case_dd["triage"]["effective_label"] == "product"
        assert "QA-42" in case_dd["issue_keys"]
        assert case_dd["decisions"] == ["block"]
    finally:
        svc.close()


def test_positive_local_offline_view_creates_no_synapse_files(tmp_path: Path) -> None:
    qv = _view()
    empty_view = qv.build_local_quality_view(tmp_path)
    assert empty_view.total_cases == 0
    assert empty_view.stale is True
    assert empty_view.incomplete == 0
    assert not (tmp_path / ".synapse").exists()

    qa_dir = tmp_path / ".synapse" / "runtime" / "qa"
    qa_dir.mkdir(parents=True)
    report = {
        "schema": 2,
        "project": "local-app",
        "env": "macos-py315",
        "revision": "rev123",
        "branch": "main",
        "engine": "pytest",
        "started_ns": 1700000000000000000,
        "status": "passed",
        "counts": {"passed": 2, "failed": 0, "skipped": 0},
        "results": [
            {
                "path": "tests/test_a.py",
                "status": "passed",
                "engine": "pytest",
                "cases": [
                    {"case_id": "lc1", "name": "test_one", "status": "passed", "duration_ms": 15},
                    {"case_id": "lc2", "name": "test_two", "status": "passed", "duration_ms": None},
                ],
            }
        ],
    }
    report_path = qa_dir / "1700000000000000000-aaaaaaaaaaaaaaaaaaaa.json"
    report_path.write_text(json.dumps(report), encoding="utf-8")
    before = sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*"))
    local_view = qv.build_local_quality_view(tmp_path, max_staleness_s=10**9)
    after = sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*"))
    assert before == after
    assert local_view.project == "local-app"
    assert local_view.total_cases == 2
    assert local_view.missing_timing_samples == 1
    assert local_view.total_duration_ms == 15
    assert local_view.incomplete == 0


# ---------------------------------------------------------------------------
# 2. NEGATIVE: Authorization, revocation, invalid queries & malformed reports
# ---------------------------------------------------------------------------


def test_negative_auth_revocation_cross_project_and_validation(tmp_path: Path) -> None:
    qv = _view()
    svc = _setup_rich_service(tmp_path)
    try:
        idx = qv.QualityIndex()
        # Populate cache first as alice
        warm = qv.build_service_quality_view(svc, project="alpha", principal="alice", key_id="ak1", key=ALICE_KEY, index=idx)
        assert warm.total_cases == 5

        # Foreign principal denied even with populated cache
        with pytest.raises(PermissionError):
            qv.build_service_quality_view(svc, project="alpha", principal="bob", key_id="bk1", key=BOB_KEY, index=idx)
        with pytest.raises(PermissionError):
            qv.drilldown_run(svc, project="alpha", run_id="run-001", principal="bob", key_id="bk1", key=BOB_KEY, index=idx)

        # Wrong key rejected
        with pytest.raises(PermissionError):
            qv.build_service_quality_view(svc, project="alpha", principal="carol", key_id="ck1", key=ALICE_KEY, index=idx)

        # Revoked principal immediately blocked on cached overview and drill-down
        svc.revoke_principal("alpha", "carol")
        with pytest.raises(PermissionError):
            qv.build_service_quality_view(svc, project="alpha", principal="carol", key_id="ck1", key=CAROL_KEY, index=idx)
        with pytest.raises(PermissionError):
            qv.drilldown_case(svc, project="alpha", case_id="c-fail-1", principal="carol", key_id="ck1", key=CAROL_KEY, index=idx)

        # Query validation errors
        for bad in (
            qv.QualityQuery(project="alpha", query_version="v99"),
            qv.QualityQuery(project="alpha", page=0),
            qv.QualityQuery(project="alpha", page_size=0),
            qv.QualityQuery(project="alpha", page_size=501),
            qv.QualityQuery(project="alpha", status="bogus"),
        ):
            with pytest.raises(ValueError):
                qv.build_service_quality_view(svc, project="alpha", principal="alice", key_id="ak1", key=ALICE_KEY, query=bad, index=idx)

        # Malformed local report marks incomplete instead of fabricating success
        qa_dir = tmp_path / "bad_ws" / ".synapse" / "runtime" / "qa"
        qa_dir.mkdir(parents=True)
        (qa_dir / "1700000000000000001-bbbbbbbbbbbbbbbbbbbb.json").write_text("{corrupt", encoding="utf-8")
        bad_view = qv.build_local_quality_view(tmp_path / "bad_ws")
        assert bad_view.incomplete == 1
        assert bad_view.total_cases == 0
    finally:
        svc.close()


# ---------------------------------------------------------------------------
# 3. BOUNDARY: Tombstones, supersession, missing timing & empty pagination
# ---------------------------------------------------------------------------


def test_boundary_replay_tombstone_supersession_and_empty_project(tmp_path: Path) -> None:
    qv = _view()
    svc = _setup_rich_service(tmp_path)
    try:
        svc.register_principal("empty", "eve", "reader", "ek1", ALICE_KEY)
        empty = qv.build_service_quality_view(svc, project="empty", principal="eve", key_id="ek1", key=ALICE_KEY)
        assert empty.watermark == "0"
        assert empty.total_cases == 0
        assert empty.stale is True

        # Supersede triage product -> environment and tombstone ev-repair-2 + ev-run-2
        _append(
            svc,
            "alpha",
            "ev-triage-2",
            "triage_feedback",
            "alice",
            "ak1",
            ALICE_KEY,
            {
                "triage_id": "tr-2",
                "run_id": "run-001",
                "target_type": "case",
                "target_id": "c-fail-1",
                "label": "environment",
                "supersedes": "tr-1",
            },
            recorded_utc="2026-12-22T11:40:00Z",
        )
        _append(
            svc,
            "alpha",
            "ev-tomb-rep2",
            "tombstone",
            "alice",
            "ak1",
            ALICE_KEY,
            {"target_event_id": "ev-repair-2", "reason": "withdrawn"},
            recorded_utc="2026-12-22T11:41:00Z",
        )
        _append(
            svc,
            "alpha",
            "ev-tomb-run2",
            "tombstone",
            "alice",
            "ak1",
            ALICE_KEY,
            {"target_event_id": "ev-run-2", "reason": "deleted"},
            recorded_utc="2026-12-22T11:42:00Z",
        )
        idx = qv.QualityIndex()
        rebuilt = qv.build_service_quality_view(svc, project="alpha", principal="alice", key_id="ak1", key=ALICE_KEY, index=idx)
        assert rebuilt.total_runs == 1
        assert rebuilt.total_cases == 3
        assert sum(rebuilt.status_counts.values()) == 3
        assert rebuilt.repair_outcomes == {"verified": 1, "rejected": 0, "pending": 0, "total": 1}
        case_dd = qv.drilldown_case(svc, project="alpha", case_id="c-fail-1", principal="alice", key_id="ak1", key=ALICE_KEY, index=idx)
        assert case_dd["triage"]["effective_label"] == "environment"

        # Page beyond total returns empty runs slice while preserving totals
        page2 = qv.build_service_quality_view(
            svc,
            project="alpha",
            principal="alice",
            key_id="ak1",
            key=ALICE_KEY,
            query=qv.QualityQuery(project="alpha", page=9, page_size=50),
            index=idx,
        )
        assert page2.total_cases == 3
        assert page2.runs == ()
        assert page2.pagination["page"] == 9
    finally:
        svc.close()


# ---------------------------------------------------------------------------
# 4. SCALE & CONCURRENCY SLA: 100,000 case events, 10 readers, 100 requests
# ---------------------------------------------------------------------------


def test_scale_100k_cases_concurrent_overview_p95_under_2s(tmp_path: Path) -> None:
    qv = _view()
    svc = SharedEvidenceService(tmp_path / "svc100k", service_key=SVC_KEY)
    svc.register_principal("scale", "alice", "writer", "ak1", ALICE_KEY)
    svc.register_principal("scale", "reader", "reader", "rk1", CAROL_KEY)
    try:
        # 200 run_summary events x 500 cases = 100,000 case events
        statuses = ("passed", "passed", "passed", "failed", "skipped")
        for r in range(200):
            cases = [
                {
                    "case_id": f"c-{i:04d}",
                    "name": f"test_{i}",
                    "status": statuses[i % 5],
                    "duration_ms": (i % 50) + 1,
                }
                for i in range(500)
            ]
            payload = {
                "run_id": f"run-{r:04d}",
                "build": f"b-{r % 10}",
                "branch": "main",
                "engine": "pytest" if r % 2 == 0 else "playwright",
                "recorded_utc": "2026-12-22T12:00:00Z",
                "cases": cases,
            }
            _append(svc, "scale", f"ev-r-{r:04d}", "run_summary", "alice", "ak1", ALICE_KEY, payload)

        idx = qv.QualityIndex()
        warm = qv.build_service_quality_view(
            svc, project="scale", principal="reader", key_id="rk1", key=CAROL_KEY, index=idx, max_staleness_s=3600
        )
        assert warm.total_cases == 100_000
        assert warm.total_runs == 200
        assert sum(warm.status_counts.values()) == 100_000

        def _worker(_: int) -> list[float]:
            timings: list[float] = []
            for _ in range(10):
                t0 = time.perf_counter()
                res = qv.build_service_quality_view(
                    svc, project="scale", principal="reader", key_id="rk1", key=CAROL_KEY, index=idx, max_staleness_s=3600
                )
                timings.append(time.perf_counter() - t0)
                assert res.total_cases == 100_000
                assert res.watermark == "200"
            return timings

        with ThreadPoolExecutor(max_workers=10) as pool:
            all_latencies = [t for batch in pool.map(_worker, range(10)) for t in batch]
        assert len(all_latencies) == 100
        all_latencies.sort()
        p95_idx = math.ceil(0.95 * len(all_latencies)) - 1
        p95_s = all_latencies[p95_idx]
        assert p95_s < 2.0, f"100k overview p95 {p95_s:.4f}s exceeded 2.0s SLA"
    finally:
        svc.close()


def test_w1_04_local_quality_view_includes_incident_coverage(tmp_path: Path) -> None:
    """QualityView exposes read-only incident_coverage and preserves it across _with_freshness."""
    from tools.orchestration.qa_incidents import IncidentStore, SanitizerPolicy

    qv = _view()
    empty_view = qv.build_local_quality_view(tmp_path, project="demo")
    assert empty_view.incident_coverage["incidents"] == 0
    assert empty_view.incident_coverage["merged_cases"] == 0
    assert not (tmp_path / ".synapse").exists()

    store = IncidentStore(tmp_path)
    intake = store.ingest(
        {
            "incident_id": "INC-VIEW-1",
            "project": "demo",
            "build": "b1",
            "contract_id": "c1",
            "shape": "api",
            "operation": "checkout.submit",
            "outcome_class": "calculation_mismatch",
            "trace_steps": ["checkout.submit"],
            "customer_inputs": {"x": "1"},
            "expected_behavior": "total_equals_110",
        },
        SanitizerPolicy(project="demo"),
    )
    assert intake.accepted is True
    view = qv.build_local_quality_view(tmp_path, project="demo")
    assert view.incident_coverage["project"] == "demo"
    assert view.incident_coverage["incidents"] == 1
    refreshed = qv._with_freshness(view, 300, None)
    assert refreshed.incident_coverage == view.incident_coverage


def test_w3_02b_build_filter_scoping_timelines_pagination_and_local_dashboard(tmp_path: Path) -> None:
    """W3-02b (RC-035): Positive, Negative, Boundary, and Resilience checks for view scoping & local dashboard."""
    from tools.dashboard.serve_dashboard import QualityDashboardApp, render_quality_command_center_html

    qv = _view()
    svc = SharedEvidenceService(tmp_path / "svc_w3", service_key=SVC_KEY)
    svc.register_principal("demo", "alice", "writer", "ak1", ALICE_KEY)
    try:
        # Build b1 has 1 failure, 1 triage QA-1, 1 unattributed repair outcome; build b2 has 0 failures/repairs
        _append(svc, "demo", "ev-b1", "run_summary", "alice", "ak1", ALICE_KEY, {
            "run_id": "run-b1", "build": "b1", "branch": "main", "engine": "pytest",
            "recorded_utc": "2026-12-22T10:00:00Z",
            "cases": [{"case_id": "c-b1-fail", "name": "test_pay", "status": "failed", "duration_ms": 100, "issue_key": "QA-1"}],
        })
        _append(svc, "demo", "ev-b2", "run_summary", "alice", "ak1", ALICE_KEY, {
            "run_id": "run-b2", "build": "b2", "branch": "main", "engine": "pytest",
            "recorded_utc": "2026-12-22T11:00:00Z",
            "cases": [{"case_id": "c-b2-pass", "name": "test_ok", "status": "passed", "duration_ms": 50}],
        })
        _append(svc, "demo", "ev-tr-b1", "triage_feedback", "alice", "ak1", ALICE_KEY, {
            "triage_id": "tr-b1", "run_id": "run-b1", "target_type": "case",
            "target_id": "c-b1-fail", "label": "product", "issue_key": "QA-1",
        })
        _append(svc, "demo", "ev-rep-b1", "repair_outcome", "alice", "ak1", ALICE_KEY, {
            "repair_id": "rp-b1", "case_id": "c-b1-fail", "status": "verified", "verified": True,
        })
        _append(svc, "demo", "ev-rep-b1-explicit", "repair_outcome", "alice", "ak1", ALICE_KEY, {
            "repair_id": "rp-b1-exp", "build": "b1", "run_id": "run-b1", "case_id": "c-b2-pass", "status": "rejected", "verified": False,
        })

        # Positive: filtering b2 excludes b1 repairs & QA-1; filtering b1 keeps them
        v_b2 = qv.build_service_quality_view(
            svc, project="demo", principal="alice", key_id="ak1", key=ALICE_KEY,
            query=qv.QualityQuery(project="demo", build="b2"),
        )
        assert v_b2.total_runs == 1
        assert v_b2.repair_outcomes == {"verified": 0, "rejected": 0, "pending": 0, "total": 0}
        assert v_b2.issue_references == ()

        v_b1 = qv.build_service_quality_view(
            svc, project="demo", principal="alice", key_id="ak1", key=ALICE_KEY,
            query=qv.QualityQuery(project="demo", build="b1"),
        )
        assert v_b1.repair_outcomes == {"verified": 1, "rejected": 1, "pending": 0, "total": 2}
        assert [r["issue_key"] for r in v_b1.issue_references] == ["QA-1"]

        # Boundary: filter matching 0 runs yields empty repair_outcomes, issue_references, and case_timelines
        v_none = qv.build_service_quality_view(
            svc, project="demo", principal="alice", key_id="ak1", key=ALICE_KEY,
            query=qv.QualityQuery(project="demo", build="nonexistent"),
        )
        assert v_none.total_runs == 0
        assert v_none.repair_outcomes == {"verified": 0, "rejected": 0, "pending": 0, "total": 0}
        assert v_none.issue_references == ()
        assert v_none.case_timelines == ()

        # Boundary/Positive: 260 distinct cases are paginated cleanly without silent 200 or 50 caps
        _append(svc, "demo", "ev-260", "run_summary", "alice", "ak1", ALICE_KEY, {
            "run_id": "run-260", "build": "b260", "branch": "main", "engine": "pytest",
            "recorded_utc": "2026-12-22T12:00:00Z",
            "cases": [{"case_id": f"case-{i:03d}", "name": f"t_{i}", "status": "passed", "duration_ms": 1} for i in range(260)],
        })
        p6 = qv.build_service_quality_view(
            svc, project="demo", principal="alice", key_id="ak1", key=ALICE_KEY,
            query=qv.QualityQuery(project="demo", build="b260", page=6, page_size=50),
        )
        assert p6.pagination["total_timelines"] == 260
        assert len(p6.case_timelines) == 10
        assert p6.case_timelines[0]["case_id"] == "case-250"

        p_all = qv.build_service_quality_view(
            svc, project="demo", principal="alice", key_id="ak1", key=ALICE_KEY,
            query=qv.QualityQuery(project="demo", build="b260", page=1, page_size=260),
        )
        assert len(p_all.case_timelines) == 260
        html_all = render_quality_command_center_html(p_all)
        assert "case-259" in html_all
    finally:
        svc.close()

    # Local dashboard HTTP error codes and valid drill-downs
    local_root = tmp_path / "local_dash"
    qa_dir = local_root / ".synapse" / "runtime" / "qa"
    qa_dir.mkdir(parents=True)
    run_id = "1700000000000000099-cccccccccccccccccccc"
    (qa_dir / f"{run_id}.json").write_text(json.dumps({
        "schema": 2, "project": "local", "revision": "rev1", "branch": "main",
        "engine": "pytest", "status": "passed",
        "results": [{"path": "tests/t.py", "engine": "pytest", "cases": [{"case_id": "lc-99", "name": "test_ok", "status": "passed", "duration_ms": 12}]}],
    }), encoding="utf-8")
    app = QualityDashboardApp(root=local_root)

    # Negative: bad query parameters return 400 instead of unhandled ValueError
    st_abc, _ct, _body = app.handle_get("/?page=abc", {})
    assert st_abc == 400
    st_zero, _ct, body_zero = app.handle_get("/api/v1/projects/local/overview?page=0", {})
    assert st_zero == 400 and "error" in json.loads(body_zero.decode("utf-8"))

    # Negative: missing run/case and unknown path return 404 (HTML and JSON)
    assert app.handle_get("/projects/local/runs/nonexistent", {})[0] == 404
    assert app.handle_get("/api/v1/projects/local/runs/nonexistent", {})[0] == 404
    assert app.handle_get("/projects/local/cases/missing", {})[0] == 404
    assert app.handle_get("/unknown", {})[0] == 404
    assert app.handle_get("/projects/local/overview/extra", {})[0] == 404

    # Positive/Resilience: valid local run and case drill-downs return 200 JSON and HTML
    st_run, _ct, run_body = app.handle_get(f"/projects/local/runs/{run_id}", {})
    assert st_run == 200 and b"lc-99" in run_body
    st_run_j, _ct, run_j = app.handle_get(f"/api/v1/projects/local/runs/{run_id}", {})
    assert st_run_j == 200 and json.loads(run_j.decode("utf-8"))["run_id"] == run_id
    st_case, _ct, case_body = app.handle_get("/projects/local/cases/lc-99", {})
    assert st_case == 200 and run_id.encode("utf-8") in case_body
    st_case_j, _ct, case_j = app.handle_get("/api/v1/projects/local/cases/lc-99", {})
    assert st_case_j == 200 and json.loads(case_j.decode("utf-8"))["case_id"] == "lc-99"
    assert app.handle_get("/api/v1/projects/local/overview", {})[0] == 200


def test_w3_02b_triage_case_filter_branch_repairs_and_dashboard_routes(tmp_path: Path) -> None:
    """Strengthen W3-02b coverage for triage scoping, matched_builds, and local dashboard routing."""
    from tools.dashboard.serve_dashboard import QualityDashboardApp

    qv = _view()
    svc = SharedEvidenceService(tmp_path / "svc_mut", service_key=SVC_KEY)
    svc.register_principal("demo", "alice", "writer", "ak1", ALICE_KEY)
    try:
        _append(svc, "demo", "e-r1", "run_summary", "alice", "ak1", ALICE_KEY, {
            "run_id": "run-1", "build": "b1", "branch": "feat", "engine": "pytest",
            "recorded_utc": "2026-12-22T10:00:00Z",
            "cases": [
                {"case_id": "c-fail", "name": "test_fail", "status": "failed", "duration_ms": 10},
                {"case_id": "c-pass", "name": "test_pass", "status": "passed", "duration_ms": 5},
            ],
        })
        _append(svc, "demo", "e-t1", "triage_feedback", "alice", "ak1", ALICE_KEY, {
            "triage_id": "tr-1", "run_id": "run-1", "target_type": "case",
            "target_id": "c-fail", "label": "product", "issue_key": "QA-10",
        })
        _append(svc, "demo", "e-rep1", "repair_outcome", "alice", "ak1", ALICE_KEY, {
            "repair_id": "rp-1", "build": "b1", "status": "verified", "verified": True,
        })
        _append(svc, "demo", "e-rep2", "repair_outcome", "alice", "ak1", ALICE_KEY, {
            "repair_id": "rp-2", "build": "b-other", "status": "rejected", "verified": False,
        })
        # Filtering by branch keeps b1 repair (via matched_builds) and excludes b-other
        v_br = qv.build_service_quality_view(
            svc, project="demo", principal="alice", key_id="ak1", key=ALICE_KEY,
            query=qv.QualityQuery(project="demo", branch="feat"),
        )
        assert v_br.repair_outcomes == {"verified": 1, "rejected": 0, "pending": 0, "total": 1}
        assert [r["issue_key"] for r in v_br.issue_references] == ["QA-10"]
        # Filtering by status="passed" drops case-level triage QA-10 bound to c-fail
        v_pass = qv.build_service_quality_view(
            svc, project="demo", principal="alice", key_id="ak1", key=ALICE_KEY,
            query=qv.QualityQuery(project="demo", status="passed"),
        )
        assert v_pass.issue_references == ()
        # Filtering by case_id="c-pass" drops case-level triage QA-10 bound to c-fail
        v_case = qv.build_service_quality_view(
            svc, project="demo", principal="alice", key_id="ak1", key=ALICE_KEY,
            query=qv.QualityQuery(project="demo", case_id="c-pass"),
        )
        assert v_case.issue_references == ()
        # Filtering by status="failed" retains QA-10
        v_fail = qv.build_service_quality_view(
            svc, project="demo", principal="alice", key_id="ak1", key=ALICE_KEY,
            query=qv.QualityQuery(project="demo", status="failed"),
        )
        assert [r["issue_key"] for r in v_fail.issue_references] == ["QA-10"]
    finally:
        svc.close()

    # Local dashboard route guards and ASCII-escaped JSON serialization
    local_root = tmp_path / "dash_mut"
    qa_dir = local_root / ".synapse" / "runtime" / "qa"
    qa_dir.mkdir(parents=True)
    run_id = "1700000000000000098-dddddddddddddddddddd"
    (qa_dir / f"{run_id}.json").write_text(json.dumps({
        "schema": 2, "project": "demo", "revision": "r1", "branch": "caf\u00e9",
        "engine": "pytest", "status": "passed",
        "results": [{"path": "tests/t.py", "engine": "pytest",
                     "cases": [{"case_id": "lc-u", "name": "caf\u00e9", "status": "passed", "duration_ms": 1}]}],
    }), encoding="utf-8")
    app = QualityDashboardApp(root=local_root)
    assert app.handle_get("/foo/bar/baz", {})[0] == 404
    assert app.handle_get("/projects/demo/runs/run-1/extra", {})[0] == 404
    assert app.handle_get("/projects/demo/bogus/lc-u", {})[0] == 404
    assert app.handle_get("/api/v1/other/demo/overview", {})[0] == 404
    assert app.handle_get("/projects/demo/cases", {})[0] == 404
    assert app.handle_get("/projects/demo/runs", {})[0] == 404
    st_ov_html, _ct, body_ov_html = app.handle_get("/projects/demo/overview", {})
    assert st_ov_html == 200
    assert b'Project:</span> <strong>demo</strong>' in body_ov_html
    st_ov, _ct, body_ov = app.handle_get("/api/v1/projects/demo/overview", {})
    assert st_ov == 200
    assert json.loads(body_ov.decode("utf-8"))["project"] == "demo"
    assert b"\\u00e9" in body_ov
    st_r, _ct, body_r = app.handle_get(f"/api/v1/projects/demo/runs/{run_id}", {})
    assert st_r == 200 and b"\\u00e9" in body_r
    st_c, _ct, body_c = app.handle_get("/api/v1/projects/demo/cases/lc-u", {})
    assert st_c == 200 and json.loads(body_c.decode("utf-8"))["project"] == "demo"
    assert b"\\u00e9" in body_c
