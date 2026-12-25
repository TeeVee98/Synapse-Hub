# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-scenario verification suite for M32 reviewed knowledge materialization."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from importlib.util import find_spec
import json
from pathlib import Path

import pytest

from tools.hub.federated_knowledge_lake import FederatedKnowledgeLake
from tools.orchestration import qa_platform, qa_sync
from tools.orchestration.qa_service import SharedEvidenceService

SVC_KEY = bytes.fromhex("71" * 32)
ALICE_KEY = bytes.fromhex("72" * 32)


def _mod():
    assert find_spec("tools.orchestration.qa_knowledge"), "Missing reviewed knowledge module"
    from tools.orchestration import qa_knowledge
    return qa_knowledge


def _ev(
    event_id: str,
    kind: str,
    payload: dict,
    *,
    recorded_utc: str = "2026-12-01T00:00:00Z",
    project: str = "alpha",
) -> dict:
    return {
        "project": project,
        "event_id": event_id,
        "kind": kind,
        "recorded_utc": recorded_utc,
        "payload": payload,
        "payload_digest": f"{event_id}-digest",
    }


# ---------------------------------------------------------------------------
# 1. POSITIVE: Materialize permitted knowledge & publish to lake
# ---------------------------------------------------------------------------


def test_positive_materialize_and_publish_project_scoped_knowledge(tmp_path: Path) -> None:
    qa_knowledge = _mod()
    events = [
        _ev("e-run-1", "run_summary", {"run_id": "r1", "status": "failed", "env": "ci", "revision": "rev1", "flaky_trend": {"case_id": "c1", "state": "suspected_flaky", "flips": 3, "support": 10}}),
        _ev("e-rep-1", "repair_outcome", {"trial_id": "rt1", "patch_hash": "ph1", "target": "CheckoutPage.pay", "verified": True, "clean_runs": 2, "reproduced": True}),
        _ev("e-tri-1", "triage_feedback", {"triage_id": "t1", "run_id": "r1", "target_type": "cluster", "target_id": "cl-1", "label": "product", "reviewer": "qa-lead"}),
        _ev("e-mod-1", "model_card", {"model_id": "m-1", "lift": 0.08, "brier": 0.14, "eligible": True, "lineage_source": "reviewed_history"}),
    ]
    view = qa_knowledge.materialize_knowledge("alpha", events, now_utc="2026-12-10T00:00:00Z", ttl_days=90, version=2)
    assert view.scope == "alpha:reviewed"
    assert view.project == "alpha"
    assert view.version == 2
    assert view.lessons == 4
    assert view.withdrawn == 0
    assert view.expired == 0
    assert len(view.digest) == 64

    with pytest.raises(FrozenInstanceError):
        view.lessons = 0  # type: ignore[misc]
    entry = qa_knowledge.KnowledgeEntry("id", "alpha", "flaky_trend", "k", {}, "src", "2026-12-01T00:00:00Z", "2027-03-01T00:00:00Z")
    with pytest.raises(FrozenInstanceError):
        entry.domain = "x"  # type: ignore[misc]

    lake = FederatedKnowledgeLake(db_path=str(tmp_path / "lake.db"))
    published = qa_knowledge.publish_to_lake(view, lake)
    assert published == 4
    alpha_rows = qa_knowledge.query_project_knowledge(lake, "alpha")
    assert len(alpha_rows) == 4
    assert {r["domain"] for r in alpha_rows} == {"flaky_trend", "verified_repair", "failure_cluster", "model_card"}
    # Domain filter works
    repairs = qa_knowledge.query_project_knowledge(lake, "alpha", domain="verified_repair")
    assert len(repairs) == 1 and repairs[0]["key"] == "ph1"
    by_domain = {e["domain"]: e for e in view.entries}
    assert by_domain["verified_repair"]["summary"]["verified"] is True
    assert by_domain["model_card"]["summary"]["eligible"] is True
    # Ensure ASCII-escaped entry_id digest and default reproduced=False
    import hashlib
    expected_eid = hashlib.sha256(b'["alpha","verified_repair","k\\u00e9y","e-asc"]').hexdigest()[:24]
    asc_view = qa_knowledge.materialize_knowledge(
        "alpha",
        [_ev("e-asc", "repair_outcome", {"trial_id": "ta", "patch_hash": "k\u00e9y", "target": "T", "verified": True})],
        now_utc="2026-12-10T00:00:00Z",
    )
    assert asc_view.entries[0]["entry_id"] == expected_eid
    assert asc_view.entries[0]["summary"]["reproduced"] is False


# ---------------------------------------------------------------------------
# 2. NEGATIVE: Supersession invalidation, tombstones, isolation & predictions
# ---------------------------------------------------------------------------


def test_negative_invalidation_tombstone_isolation_and_untrusted_sources(tmp_path: Path) -> None:
    qa_knowledge = _mod()
    events = [
        _ev("e-run-1", "run_summary", {"run_id": "r1", "status": "failed", "counts": {"passed": 0, "failed": 1}}),
        _ev("e-tri-1", "triage_feedback", {"triage_id": "t1", "run_id": "r1", "target_type": "cluster", "target_id": "cl-1", "label": "product", "reviewer": "qa-lead"}),
        # Correction supersedes t1 -> derived entry for t1 withdrawn
        _ev("e-tri-2", "triage_feedback", {"triage_id": "t2", "run_id": "r1", "target_type": "cluster", "target_id": "cl-1", "label": "environment", "reviewer": "qa-lead", "supersedes": "t1"}),
        # Tombstone withdraws verified repair
        _ev("e-rep-1", "repair_outcome", {"trial_id": "rt1", "patch_hash": "ph-revoked", "target": "CartPage", "verified": True, "clean_runs": 2, "reproduced": True}),
        _ev("e-tomb-1", "tombstone", {"target_event_id": "e-rep-1", "reason": "withdrawn"}),
        # Rejected: unverified repair trial
        _ev("e-rep-bad", "repair_outcome", {"trial_id": "rt2", "patch_hash": "ph-bad", "target": "CartPage", "verified": False, "clean_runs": 0, "reproduced": True}),
        # Rejected: model trained on predictions instead of reviewed history
        _ev("e-mod-pred", "model_card", {"model_id": "m-pred", "lift": 0.20, "brier": 0.10, "eligible": True, "lineage_source": "prediction"}),
        # Rejected: uneligible model card
        _ev("e-mod-inel", "model_card", {"model_id": "m-inel", "lift": 0.01, "brier": 0.30, "eligible": False, "lineage_source": "reviewed_history"}),
        # Rejected: missing triage_id or reviewer
        _ev("e-tri-noid", "triage_feedback", {"triage_id": "", "run_id": "r1", "target_type": "cluster", "target_id": "cl-2", "label": "product", "reviewer": "qa-lead"}),
        _ev("e-tri-norev", "triage_feedback", {"triage_id": "t-norev", "run_id": "r1", "target_type": "cluster", "target_id": "cl-3", "label": "product", "reviewer": ""}),
        # Ignored: foreign project event inside input stream
        _ev("e-foreign", "repair_outcome", {"trial_id": "rt-f", "patch_hash": "ph-f", "target": "Other", "verified": True}, project="beta"),
    ]
    view = qa_knowledge.materialize_knowledge("alpha", events, now_utc="2026-12-10T00:00:00Z")
    assert view.lessons == 1
    assert view.withdrawn == 2  # t1 superseded + e-rep-1 tombstoned
    assert view.entries[0]["summary"]["label"] == "environment"
    # Immutable source event untouched
    assert events[0]["payload"]["status"] == "failed"

    lake = FederatedKnowledgeLake(db_path=str(tmp_path / "lake.db"))
    qa_knowledge.publish_to_lake(view, lake)
    assert qa_knowledge.query_project_knowledge(lake, "beta") == []

    # Secret or forbidden payload refused on publish
    poisoned_view = qa_knowledge.KnowledgeView(
        scope="alpha:reviewed",
        version=1,
        lessons=1,
        withdrawn=0,
        project="alpha",
        entries=({
            "entry_id": "bad",
            "project": "alpha",
            "domain": "verified_repair",
            "knowledge_key": "k-bad",
            "summary": {"raw_log": "leak"},
            "source_event_id": "e1",
            "recorded_utc": "2026-12-01T00:00:00Z",
            "expires_utc": "2027-03-01T00:00:00Z",
        },),
    )
    with pytest.raises(ValueError, match="forbidden"):
        qa_knowledge.publish_to_lake(poisoned_view, lake)


# ---------------------------------------------------------------------------
# 3. BOUNDARY: Empty replica & TTL expiry
# ---------------------------------------------------------------------------


def test_boundary_empty_and_ttl_expiry(tmp_path: Path) -> None:
    qa_knowledge = _mod()
    empty = qa_knowledge.materialize_knowledge("alpha", [], now_utc="2026-12-10T00:00:00Z")
    assert empty.scope == "alpha:reviewed"
    assert empty.version == 1
    assert empty.lessons == 0
    assert empty.withdrawn == 0
    assert empty.expired == 0
    assert empty.entries == ()

    with pytest.raises(ValueError, match="ttl"):
        qa_knowledge.materialize_knowledge("alpha", [], ttl_days=0)

    old_events = [
        _ev(
            "e-old",
            "repair_outcome",
            {"trial_id": "rt-old", "patch_hash": "ph-old", "target": "Login", "verified": True},
            recorded_utc="2026-01-01T00:00:00Z",
        ),
        _ev(
            "e-new",
            "repair_outcome",
            {"trial_id": "rt-new", "patch_hash": "ph-new", "target": "Login", "verified": True},
            recorded_utc="2026-12-01T00:00:00Z",
        ),
    ]
    view = qa_knowledge.materialize_knowledge("alpha", old_events, now_utc="2026-12-10T00:00:00Z", ttl_days=90)
    assert view.lessons == 1
    assert view.expired == 1
    assert view.entries[0]["knowledge_key"] == "ph-new"


# ---------------------------------------------------------------------------
# 4. INTEGRATION: Replica knowledge materialization via qa_sync & CLI
# ---------------------------------------------------------------------------


def test_integration_replica_knowledge_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    _mod()
    svc = SharedEvidenceService(tmp_path / "svc", service_key=SVC_KEY)
    svc.register_principal("alpha", "alice", "writer", "ak1", ALICE_KEY)
    ws = tmp_path / "ws"
    ws.mkdir()
    qa_sync.bind_project(ws, "alpha", svc.storage_dir, "alice", "ak1")
    qa_sync.enqueue_event(
        ws,
        "repair_outcome",
        {"trial_id": "t-int", "patch_hash": "ph-int", "target": "PayPage", "verified": True, "clean_runs": 2},
        event_id="ev-int-1",
    )
    qa_sync.sync_replica(ws, svc, key=ALICE_KEY, now=1700000000.0)
    svc.close()

    lake_db = tmp_path / "lake.db"
    monkeypatch.chdir(ws)
    assert qa_platform.main(["sync", "--action", "knowledge", "--lake-db", str(lake_db), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["scope"] == "alpha:reviewed"
    assert payload["published"] == 1 or payload["expired"] == 1


def test_w1_07_query_project_knowledge_filters_in_sql_without_starvation(tmp_path: Path) -> None:
    """W1-07 (RC-031): 205 higher-confidence entries in 'other' must never starve 'alpha'."""
    from tools.hub.federated_knowledge_lake import FederatedKnowledgeLake

    qa_knowledge = _mod()
    lake = FederatedKnowledgeLake(tmp_path / "starve_lake.db")
    for i in range(205):
        lake.publish(
            project_id="other",
            domain="verified_repair",
            key=f"other-key-{i}",
            action={"note": f"other-{i}"},
            confidence=0.99,
        )
    lake.publish(
        project_id="alpha",
        domain="verified_repair",
        key="alpha-key-1",
        action={"note": "alpha-only"},
        confidence=0.70,
    )
    rows = qa_knowledge.query_project_knowledge(lake, "alpha", domain="verified_repair", limit=50)
    assert len(rows) == 1
    assert rows[0]["project_id"] == "alpha"
    assert rows[0]["key"] == "alpha-key-1"


def test_m17_positive_human_reviewed_prefers_over_hint_and_conflicts_keep_both(tmp_path: Path) -> None:
    from tools.orchestration import qa_dataset

    qa_knowledge = _mod()
    events = [
        _ev("e-hint", "business_rule", {
            "subject_key": "AC-10", "role": "admin", "rule": "Allow unlimited refund",
            "source_kind": "generated_hint", "env": "staging", "revision": "r1",
        }, recorded_utc="2026-12-01T00:00:00Z"),
        _ev("e-hum-1", "business_rule", {
            "subject_key": "AC-10", "role": "admin", "rule": "Refund requires manager approval",
            "source_kind": "human_reviewed", "reviewer": "qa-lead", "env": "staging", "revision": "r2",
        }, recorded_utc="2026-12-02T00:00:00Z"),
        # Conflicting human-reviewed rules for the same role -> BOTH citations returned
        _ev("e-conf-a", "business_rule", {
            "subject_key": "AC-20", "role": "editor", "rule": "Can delete draft",
            "source_kind": "human_reviewed", "reviewer": "lead-1", "env": "prod", "revision": "r1",
        }, recorded_utc="2026-12-02T00:00:00Z"),
        _ev("e-conf-b", "business_rule", {
            "subject_key": "AC-20", "role": "editor", "rule": "Cannot delete draft",
            "source_kind": "human_reviewed", "reviewer": "lead-2", "env": "prod", "revision": "r2",
        }, recorded_utc="2026-12-03T00:00:00Z"),
    ]
    view = qa_knowledge.materialize_knowledge("alpha", events, now_utc="2026-12-10T00:00:00Z")
    ac10 = [e for e in view.entries if e["knowledge_key"] == "AC-10:admin"]
    assert len(ac10) == 1
    assert ac10[0]["source_event_id"] == "e-hum-1"
    assert ac10[0]["reviewer"] == "qa-lead"
    assert ac10[0]["source_kind"] == "human_reviewed"
    assert len(view.conflicts) == 1
    assert set(view.conflicts[0]["citations"]) == {"e-conf-a", "e-conf-b"}

    # qa_dataset.prioritize_reviewed_feedback prefers human-reviewed and surfaces conflicts
    pri = qa_dataset.prioritize_reviewed_feedback([
        {"project": "alpha", "event_id": "h1", "subject_key": "AC-10", "role": "admin", "label": "hint", "source_kind": "generated_hint", "recorded_utc": "2026-12-05T00:00:00Z"},
        {"project": "alpha", "event_id": "r1", "subject_key": "AC-10", "role": "admin", "label": "approved", "source_kind": "human_reviewed", "reviewer": "qa", "recorded_utc": "2026-12-01T00:00:00Z"},
        {"project": "alpha", "event_id": "c1", "subject_key": "AC-20", "role": "editor", "label": "allow", "source_kind": "human_reviewed", "reviewer": "a", "recorded_utc": "2026-12-01T00:00:00Z"},
        {"project": "alpha", "event_id": "c2", "subject_key": "AC-20", "role": "editor", "label": "deny", "source_kind": "human_reviewed", "reviewer": "b", "recorded_utc": "2026-12-02T00:00:00Z"},
        {"project": "beta", "event_id": "b1", "subject_key": "AC-10", "role": "admin", "label": "leak", "source_kind": "human_reviewed", "reviewer": "x", "recorded_utc": "2026-12-09T00:00:00Z"},
    ], project="alpha", now_ns=qa_dataset.parse_utc_ns("2026-12-10T00:00:00Z"))
    assert len(pri["effective"]) == 1 and pri["effective"][0]["event_id"] == "r1"
    assert len(pri["conflicts"]) == 1 and set(pri["conflicts"][0]["event_ids"]) == {"c1", "c2"}


def test_m17_negative_withdrawn_and_expired_never_revive_on_reindex(tmp_path: Path) -> None:
    qa_knowledge = _mod()
    events = [
        _ev("e-rule-wd", "business_rule", {
            "subject_key": "AC-30", "role": "viewer", "rule": "Old rule",
            "source_kind": "human_reviewed", "reviewer": "lead", "env": "prod", "revision": "r1",
        }, recorded_utc="2026-12-01T00:00:00Z"),
        _ev("e-wd-ev", "feedback_withdrawn", {"target_event_id": "e-rule-wd", "reason": "policy revoked"}),
        _ev("e-rule-exp", "business_rule", {
            "subject_key": "AC-31", "role": "viewer", "rule": "Temp rule",
            "source_kind": "human_reviewed", "reviewer": "lead", "valid_until_utc": "2026-12-05T00:00:00Z",
        }, recorded_utc="2026-12-01T00:00:00Z"),
        # Human-reviewed without reviewer must be rejected
        _ev("e-rule-norev", "business_rule", {
            "subject_key": "AC-32", "role": "viewer", "rule": "Bad rule",
            "source_kind": "human_reviewed", "reviewer": "",
        }, recorded_utc="2026-12-01T00:00:00Z"),
        # Cross-project event must be ignored
        _ev("e-other-proj", "business_rule", {
            "subject_key": "AC-33", "role": "viewer", "rule": "Foreign rule",
            "source_kind": "human_reviewed", "reviewer": "lead",
        }, recorded_utc="2026-12-01T00:00:00Z", project="beta"),
    ]
    v1 = qa_knowledge.materialize_knowledge("alpha", events, now_utc="2026-12-10T00:00:00Z")
    v2 = qa_knowledge.materialize_knowledge("alpha", events, now_utc="2026-12-10T00:00:00Z")
    assert v1.lessons == 0 and v2.lessons == 0
    assert v1.withdrawn >= 1
    assert v1.stale_count >= 1
    assert v1.digest == v2.digest


def test_m17_boundary_and_dataset_expiry_withdrawal() -> None:
    from tools.orchestration import qa_dataset

    res = qa_dataset.prioritize_reviewed_feedback([
        {"project": "alpha", "event_id": "ok1", "subject_key": "S1", "role": "r", "label": "ok", "source_kind": "human_reviewed", "reviewer": "lead", "valid_until_utc": "2026-12-11T00:00:00Z", "recorded_utc": "2026-12-01T00:00:00Z"},
        {"project": "alpha", "event_id": "exp1", "subject_key": "S2", "role": "r", "label": "old", "source_kind": "human_reviewed", "reviewer": "lead", "valid_until_utc": "2026-12-09T00:00:00Z", "recorded_utc": "2026-12-01T00:00:00Z"},
        {"project": "alpha", "event_id": "wd1", "subject_key": "S3", "role": "r", "label": "bad", "source_kind": "human_reviewed", "reviewer": "lead", "recorded_utc": "2026-12-01T00:00:00Z"},
        {"project": "alpha", "event_id": "t1", "kind": "feedback_withdrawn", "target_event_id": "wd1"},
        {"project": "alpha", "event_id": "rv1", "subject_key": "S4", "role": "r", "label": "rev", "revoked": True, "source_kind": "human_reviewed", "reviewer": "lead", "recorded_utc": "2026-12-01T00:00:00Z"},
    ], project="alpha", now_ns=qa_dataset.parse_utc_ns("2026-12-10T00:00:00Z"))
    assert [x["event_id"] for x in res["effective"]] == ["ok1"]
    assert res["excluded_count"] == 3

    # Cover remaining branches: now_ns=None, project=None, expires_utc, exact <= expiry,
    # rule field fallback, hint-only group, withdrawn=True, latest recorded_utc winner
    all_res = qa_dataset.prioritize_reviewed_feedback([
        {"project": "alpha", "event_id": "eq1", "subject_key": "SE", "role": "r", "rule": "R1", "source_kind": "human_reviewed", "reviewer": "lead", "expires_utc": "2026-12-10T00:00:00Z", "recorded_utc": "2026-12-01T00:00:00Z"},
        {"project": "alpha", "event_id": "wd2", "subject_key": "SW", "role": "r", "rule": "R2", "withdrawn": True, "recorded_utc": "2026-12-01T00:00:00Z"},
        {"project": "alpha", "event_id": "ho1", "subject_key": "SH", "role": "r", "rule": "hint_rule", "source_kind": "generated_hint", "recorded_utc": "2026-12-01T00:00:00Z"},
        {"project": "alpha", "event_id": "old_ok", "subject_key": "SL", "role": "r", "rule": "same", "source_kind": "human_reviewed", "reviewer": "a", "recorded_utc": "2026-12-01T00:00:00Z"},
        {"project": "alpha", "event_id": "new_ok", "subject_key": "SL", "role": "r", "rule": "same", "source_kind": "human_reviewed", "reviewer": "b", "recorded_utc": "2026-12-05T00:00:00Z"},
        {"project": "beta", "event_id": "beta1", "subject_key": "SB", "role": "r", "rule": "brule", "source_kind": "human_reviewed", "reviewer": "c", "recorded_utc": "2026-12-02T00:00:00Z"},
    ], project=None, now_ns=qa_dataset.parse_utc_ns("2026-12-10T00:00:00Z"))
    eff_ids = {x["event_id"] for x in all_res["effective"]}
    assert eff_ids == {"ho1", "new_ok", "beta1"}
    assert all_res["excluded_count"] == 2
    assert all_res["conflicts"] == []
    no_clock = qa_dataset.prioritize_reviewed_feedback([
        {"project": "alpha", "event_id": "eq1", "subject_key": "SE", "role": "r", "rule": "R1", "expires_utc": "2020-01-01T00:00:00Z", "recorded_utc": "2019-01-01T00:00:00Z"},
    ], project="alpha", now_ns=None)
    assert [x["event_id"] for x in no_clock["effective"]] == ["eq1"]
