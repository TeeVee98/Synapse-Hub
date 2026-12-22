# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Acceptance contract for M15 failure clustering, diagnosis and quality metrics."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
from typing import Any

import pytest

from tools.orchestration.qa_evidence import FailureSignal
from tools.orchestration.qa_stability import Stability


def _diag_mod() -> Any:
    from tools.orchestration import qa_diagnosis

    for sym in (
        "DIAGNOSIS_CATEGORIES",
        "Diagnosis",
        "FailureCluster",
        "diagnose",
        "cluster_failures",
        "split_cluster",
        "merge_clusters",
        "evaluate_diagnosis_quality",
    ):
        assert hasattr(qa_diagnosis, sym), f"qa_diagnosis.{sym} not implemented yet"
    return qa_diagnosis


def _make_signal(
    case_id: str,
    *,
    family: str = "AssertionError",
    frame_hash: str = "1111222233334444",
    env: str = "linux-py312",
    frame_token: str = "src/checkout/service.py:calc_total",
    locator_fingerprint: str = "unknown",
    env_health: str = "ok",
    request_signature: str = "unknown",
    assertion_signature: str = "equality_mismatch",
    step_token: str = "calc_total",
    component: str = "checkout",
) -> FailureSignal:
    return FailureSignal(
        case_id=case_id,
        family=family,
        frame_hash=frame_hash,
        env=env,
        frame_token=frame_token,
        locator_fingerprint=locator_fingerprint,
        env_health=env_health,
        request_signature=request_signature,
        assertion_signature=assertion_signature,
        step_token=step_token,
        component=component,
    )


def _make_stability(case_id: str, state: str = "suspected_flaky") -> Stability:
    return Stability(
        case_id=case_id,
        support=12,
        flips=4,
        state=state,
    )


def test_positive_diagnose_categories_orthogonal_flakiness_and_clustering() -> None:
    qd = _diag_mod()
    assert qd.DIAGNOSIS_CATEGORIES == ("product", "automation", "environment", "data", "unknown")

    # Product assertion bug with flaky stability prior stays categorized as 'product'
    prod_sig = _make_signal("c_prod", family="AssertionError", env_health="ok", assertion_signature="equality_mismatch")
    prod_dx = qd.diagnose(prod_sig, _make_stability("c_prod", "suspected_flaky"))
    assert isinstance(prod_dx, qd.Diagnosis)
    assert prod_dx.category == "product"
    assert prod_dx.confidence >= 0.70
    assert prod_dx.flakiness_state == "suspected_flaky"
    assert "flaky" != prod_dx.category
    assert prod_dx.evidence
    with pytest.raises(FrozenInstanceError):
        prod_dx.category = "automation"  # type: ignore[misc]
    assert "locator_fingerprint_present" not in prod_dx.evidence
    assert "env_health=ok" in prod_dx.evidence
    assert prod_dx.confidence == pytest.approx(0.94 / 1.0, abs=0.01)

    # Automation locator/intercepted fault
    auto_sig = _make_signal(
        "c_auto",
        family="LocatorError",
        frame_token="tests/pages/login.page.ts:LoginPage.submit",
        locator_fingerprint="loc:0123456789abcdef",
        assertion_signature="unknown",
        component="login",
    )
    auto_dx = qd.diagnose(auto_sig, None)
    assert auto_dx.category == "automation"
    assert auto_dx.confidence >= 0.70
    assert auto_dx.flakiness_state == "insufficient"
    assert "locator_fingerprint_present" in auto_dx.evidence
    assert "assertion=visibility_mismatch" not in auto_dx.evidence

    vis_sig = _make_signal(
        "c_vis",
        family="LocatorError",
        locator_fingerprint="loc:0123456789abcdef",
        assertion_signature="visibility_mismatch",
        component="login",
    )
    vis_dx = qd.diagnose(vis_sig, None)
    assert vis_dx.category == "automation"
    assert "assertion=visibility_mismatch" in vis_dx.evidence
    assert vis_dx.confidence == pytest.approx(0.99, abs=0.01)

    # Non-ok env_health never emits env_health=ok evidence
    assert "env_health=ok" not in qd.diagnose(
        _make_signal("c_unk_h", family="DataError", env_health="unknown", assertion_signature="unknown"),
        None,
    ).evidence

    # Environment fault (network / 5xx / resource / db unavailable / permission / runner)
    env_sig = _make_signal(
        "c_env",
        family="NetworkError",
        env_health="network_error",
        assertion_signature="unknown",
        component="gateway",
    )
    env_dx = qd.diagnose(env_sig, None)
    assert env_dx.category == "environment"
    assert env_dx.confidence >= 0.70

    # Data fault
    data_sig = _make_signal(
        "c_data",
        family="DataError",
        env_health="unknown",
        assertion_signature="unknown",
        component="seed",
    )
    data_dx = qd.diagnose(data_sig, None)
    assert data_dx.category == "data"
    assert data_dx.confidence >= 0.70

    # Same normalized stack/step/component/build groups into one cluster
    s1 = _make_signal("c1", frame_hash="aaaa111122223333", step_token="calc_tax", component="tax")
    s2 = _make_signal("c2", frame_hash="aaaa111122223333", step_token="calc_tax", component="tax")
    clusters = qd.cluster_failures([
        {"signal": s1, "build": "rev-a", "prior": None},
        {"signal": s2, "build": "rev-a", "prior": _make_stability("c2", "persistent_failure")},
    ])
    assert len(clusters) == 1
    assert isinstance(clusters[0], qd.FailureCluster)
    assert set(clusters[0].case_ids) == {"c1", "c2"}
    assert clusters[0].diagnosis.category == "product"
    assert clusters[0].build == "rev-a"
    assert clusters[0].component == "tax"
    with pytest.raises(FrozenInstanceError):
        clusters[0].build = "rev-b"  # type: ignore[misc]


def test_positive_held_out_benchmark_meets_precision_coverage_and_f1_targets() -> None:
    qd = _diag_mod()
    records: list[dict[str, Any]] = []
    truth_labels: list[str] = []
    pred_labels: list[str] = []
    truth_clusters: list[str] = []

    # 105 independent product examples across 21 distinct incident groups (5 per group)
    for g in range(21):
        comp = f"prodmod{g}"
        fhash = f"1000{g:04d}abcd{g:04d}"
        fam = ("AssertionError", "ZeroDivisionError", "TypeError", "AttributeError", "HttpServerError")[g % 5]
        asig = "status_mismatch" if fam == "HttpServerError" else ("equality_mismatch" if fam == "AssertionError" else "unknown")
        eh = "http_5xx" if fam == "HttpServerError" else "ok"
        for k in range(5):
            cid = f"p_{g}_{k}"
            sig = _make_signal(cid, family=fam, frame_hash=fhash, env_health=eh, assertion_signature=asig, step_token=f"step_p_{g}", component=comp)
            records.append({"signal": sig, "build": "b-holdout", "prior": None})
            truth_labels.append("product")
            pred_labels.append(qd.diagnose(sig, None).category)
            truth_clusters.append(f"true_prod_{g}")

    # 105 independent automation examples across 21 distinct incident groups
    for g in range(21):
        comp = f"automod{g}"
        fhash = f"2000{g:04d}ef01{g:04d}"
        fam = ("LocatorError", "ClickInterceptedError", "SyntaxOrImportError", "FixtureError")[g % 4]
        loc = f"loc:{g:016x}" if fam in ("LocatorError", "ClickInterceptedError") else "unknown"
        for k in range(5):
            cid = f"a_{g}_{k}"
            sig = _make_signal(cid, family=fam, frame_hash=fhash, env_health="ok" if loc != "unknown" else "unknown", locator_fingerprint=loc, assertion_signature="unknown", step_token=f"step_a_{g}", component=comp)
            records.append({"signal": sig, "build": "b-holdout", "prior": None})
            truth_labels.append("automation")
            pred_labels.append(qd.diagnose(sig, None).category)
            truth_clusters.append(f"true_auto_{g}")

    # Add 20 environment, 20 data, and 10 ambiguous cases
    for i in range(20):
        sig = _make_signal(f"e_{i}", family="NetworkError", frame_hash=f"3000{i:04d}0000{i:04d}", env_health="network_error", assertion_signature="unknown", step_token=f"net_{i}", component=f"envmod{i}")
        records.append({"signal": sig, "build": f"b-env-{i}", "prior": None})
        truth_labels.append("environment")
        pred_labels.append(qd.diagnose(sig, None).category)
        truth_clusters.append(f"true_env_{i}")

    for i in range(20):
        sig = _make_signal(f"d_{i}", family="DataError", frame_hash=f"4000{i:04d}0000{i:04d}", env_health="unknown", assertion_signature="unknown", step_token=f"data_{i}", component=f"datamod{i}")
        records.append({"signal": sig, "build": f"b-data-{i}", "prior": None})
        truth_labels.append("data")
        pred_labels.append(qd.diagnose(sig, None).category)
        truth_clusters.append(f"true_data_{i}")

    for i in range(10):
        sig = _make_signal(f"u_{i}", family="AssertionError", frame_hash=f"5000{i:04d}0000{i:04d}", env_health="network_error", assertion_signature="equality_mismatch", step_token=f"amb_{i}", component=f"ambmod{i}")
        records.append({"signal": sig, "build": f"b-amb-{i}", "prior": None})
        truth_labels.append("unknown")
        pred_labels.append(qd.diagnose(sig, None).category)
        truth_clusters.append(f"true_amb_{i}")

    clusters = qd.cluster_failures(records)
    case_to_cluster = {cid: c.cluster_id for c in clusters for cid in c.case_ids}
    pred_clusters = [case_to_cluster[rec["signal"].case_id] for rec in records]
    metrics = qd.evaluate_diagnosis_quality(
        truth_labels,
        pred_labels,
        true_clusters=truth_clusters,
        pred_clusters=pred_clusters,
    )
    assert metrics["per_class"]["product"]["precision"] >= 0.90
    assert metrics["per_class"]["automation"]["precision"] >= 0.90
    assert metrics["combined_prod_auto_coverage"] >= 0.70
    assert metrics["pairwise_cluster_f1"] >= 0.85
    # Verify exact Wilson 95% confidence interval math (z=1.95996...)
    assert qd._wilson_95(0, 0) == (0.0, 0.0)
    low_8_10, high_8_10 = qd._wilson_95(8, 10)
    assert low_8_10 == pytest.approx(0.4902, abs=0.001)
    assert high_8_10 == pytest.approx(0.9433, abs=0.001)
    prod_cls = metrics["per_class"]["product"]
    assert prod_cls["wilson_low"] == pytest.approx(0.9647, abs=0.002)
    assert prod_cls["wilson_high"] == pytest.approx(1.0, abs=0.001)
    assert metrics["overturn_rate"] >= 0.0


def test_negative_distinct_bugs_ambiguous_abstention_and_no_person_blame() -> None:
    qd = _diag_mod()

    # Two unrelated bugs sharing generic message/family but distinct frame_hash/component stay separate
    bug_a = _make_signal("c_a", family="AssertionError", frame_hash="1111aaaa1111aaaa", step_token="apply_coupon", component="cart")
    bug_b = _make_signal("c_b", family="AssertionError", frame_hash="2222bbbb2222bbbb", step_token="charge_card", component="payments")
    clusters = qd.cluster_failures([
        {"signal": bug_a, "build": "b1", "prior": None},
        {"signal": bug_b, "build": "b1", "prior": None},
    ])
    assert len(clusters) == 2

    # Contradictory evidence abstains to unknown with alternates
    conflict_1 = _make_signal("c_conf1", family="AssertionError", env_health="network_error", assertion_signature="equality_mismatch")
    dx_1 = qd.diagnose(conflict_1, None)
    assert dx_1.category == "unknown"
    assert dx_1.reason == "contradictory_evidence:product_vs_environment"
    assert len(dx_1.alternates) >= 2

    conflict_2 = _make_signal("c_conf2", family="LocatorError", env_health="http_5xx", locator_fingerprint="loc:abcdef0123456789")
    dx_2 = qd.diagnose(conflict_2, None)
    assert dx_2.category == "unknown"
    assert dx_2.reason == "below_confidence_threshold"
    assert len(dx_2.alternates) >= 2

    # High-confidence single-category signal never triggers contradictory_evidence
    prod_dx_check = qd.diagnose(_make_signal("c_single"), None)
    assert prod_dx_check.reason == "matched_product_signal:AssertionError"

    # Insufficient / empty signal abstains cleanly to unknown
    empty_sig = _make_signal("c_emp", family="unknown", env_health="unknown", assertion_signature="unknown", step_token="unknown", component="unknown")
    dx_emp = qd.diagnose(empty_sig, None)
    assert dx_emp.category == "unknown"
    assert dx_emp.confidence < 0.65

    # Zero person-blame vocabulary in any output
    blame_words = ("developer fault", "author fault", "qa fault", "blame", "negligent", "careless", "incompetent")
    for dx in (dx_1, dx_2, dx_emp, qd.diagnose(_make_signal("c_p"), None)):
        text = json.dumps({"reason": dx.reason, "evidence": list(dx.evidence)}).lower()
        for word in blame_words:
            assert word not in text

    # Cross-build merge and invalid split fail closed
    c1, c2 = clusters[0], qd.cluster_failures([{"signal": _make_signal("c_other", frame_hash="9999888877776666", component="other"), "build": "b2", "prior": None}])[0]
    with pytest.raises(ValueError, match="build"):
        qd.merge_clusters(c1, c2)
    with pytest.raises(ValueError):
        qd.split_cluster(c1, set())
    with pytest.raises(ValueError):
        qd.split_cluster(c1, {"nonexistent_case"})


def test_boundary_correlated_outage_merge_split_and_resilience() -> None:
    qd = _diag_mod()

    # Correlated outage across 2 distinct components in the same (build, env) merges into one incident cluster
    out_a = _make_signal("c_o1", family="NetworkError", frame_hash="aaaa0000aaaa0001", env="staging", env_health="network_error", step_token="fetch_cart", component="cart")
    out_b = _make_signal("c_o2", family="NetworkError", frame_hash="bbbb0000bbbb0002", env="staging", env_health="network_error", step_token="fetch_user", component="auth")
    merged = qd.cluster_failures([
        {"signal": out_a, "build": "rev-outage", "prior": None},
        {"signal": out_b, "build": "rev-outage", "prior": None},
    ])
    assert len(merged) == 1
    assert set(merged[0].case_ids) == {"c_o1", "c_o2"}
    assert merged[0].diagnosis.category == "environment"
    assert len(merged[0].merged_from) == 2

    # Explicit split preserves every case ID cleanly
    left, right = qd.split_cluster(merged[0], {"c_o1"})
    assert set(left.case_ids) == {"c_o1"}
    assert set(right.case_ids) == {"c_o2"}
    assert left.cluster_id != right.cluster_id

    # Explicit same-build merge restores both case IDs with merged_from provenance
    remerged = qd.merge_clusters(left, right)
    assert set(remerged.case_ids) == {"c_o1", "c_o2"}
    assert set(remerged.merged_from) == {left.cluster_id, right.cluster_id}

    # Empty inputs degrade cleanly
    assert qd.cluster_failures([]) == []
    empty_metrics = qd.evaluate_diagnosis_quality([], [])
    assert empty_metrics["total"] == 0
    assert empty_metrics["abstention_rate"] == 0.0
    assert empty_metrics["combined_prod_auto_coverage"] == 0.0
    with pytest.raises(ValueError, match="length"):
        qd.evaluate_diagnosis_quality(["product"], ["product", "automation"])


# ---------------------------------------------------------------------------
# M16: Triage correction chain, provenance, quality metrics, and route hygiene
# ---------------------------------------------------------------------------


def _seed_schema2_failing_run(tmp_path: Any) -> dict[str, Any]:
    import hashlib
    import json
    from pathlib import Path
    from tools.orchestration.qa_case import canonical_project_id

    root = Path(tmp_path)
    test_file = root / "tests" / "test_billing.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("def test_invoice() -> None: assert False\n", encoding="utf-8")
    file_sha = hashlib.sha256(test_file.read_bytes()).hexdigest()
    proj = canonical_project_id(root)
    started_ns = 1700000000000016000
    sig = {
        "case_id": "case_inv_1",
        "family": "AssertionError",
        "frame_hash": "abcd1234abcd1234",
        "env": "linux-py312",
        "frame_token": "src/billing/calc.py:total",
        "locator_fingerprint": "unknown",
        "env_health": "ok",
        "request_signature": "unknown",
        "assertion_signature": "equality_mismatch",
        "step_token": "total",
        "component": "billing",
    }
    report: dict[str, Any] = {
        "schema": 2,
        "project": proj,
        "started_ns": started_ns,
        "started_utc": "2026-12-22T07:00:00Z",
        "env": "linux-py312",
        "revision": "rev-m16",
        "producer": "local",
        "trust": "local",
        "phase": "run",
        "purpose": "verification",
        "receipt_ref": "",
        "binding_digest": "bind-m16",
        "exclude_from_product_stats": False,
        "status": "failed",
        "counts": {"passed": 0, "failed": 1, "skipped": 0},
        "results": [{
            "path": "tests/test_billing.py",
            "engine": "pytest",
            "sha256": file_sha,
            "previous_status": "",
            "previous_run": "",
            "priority": 0,
            "reasons": [],
            "status": "failed",
            "exit_code": 1,
            "trend": "first_run",
            "duration_ms": 25,
            "cases": [{"name": "test_invoice", "status": "failed"}],
            "attempts": [{
                "case_id": "case_inv_1",
                "name": "test_invoice",
                "suite": "tests.test_billing",
                "param_token": "",
                "attempt": 1,
                "outcome": "failed",
                "duration_ms": 15,
                "ordinal": 1,
                "error_kind": "AssertionError",
            }],
            "signals": [sig],
        }],
    }
    clean = {k: v for k, v in report.items() if k != "payload_digest"}
    report["payload_digest"] = hashlib.sha256(
        json.dumps(clean, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()
    raw = json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8")
    run_id = f"{started_ns}-{hashlib.sha256(raw).hexdigest()[:20]}"
    store = root / ".synapse/runtime/qa"
    store.mkdir(parents=True, exist_ok=True)
    (store / f"{run_id}.json").write_bytes(raw)
    return {"run_id": run_id, "project": proj, "test_path": "tests/test_billing.py", "case_id": "case_inv_1"}


def _build_legacy_s2_no_signals() -> dict[str, Any]:
    return {
        "schema": 2,
        "revision": "rev-old",
        "env": "win-py312",
        "results": [{
            "path": "tests/test_legacy_api.py",
            "signals": [],
            "attempts": [
                {"case_id": "c_old_pass", "outcome": "passed", "error_kind": ""},
                {"case_id": "c_old_fail", "outcome": "failed", "error_kind": "TimeoutError"},
            ],
        }],
    }


def _seed_schema1_run(tmp_path: Any) -> str:
    import hashlib
    import json
    from pathlib import Path

    root = Path(tmp_path)
    legacy = {
        "schema": 1,
        "started_ns": 1700000000000000099,
        "status": "passed",
        "counts": {"passed": 1, "failed": 0, "skipped": 0},
        "results": [{
            "path": "tests/test_legacy.py",
            "status": "passed",
            "exit_code": 0,
            "trend": "first_run",
            "cases": [{"name": "test_legacy", "status": "passed"}],
        }],
    }
    raw = json.dumps(legacy).encode("utf-8")
    run_id = f"{legacy['started_ns']}-{hashlib.sha256(raw).hexdigest()[:20]}"
    store = root / ".synapse/runtime/qa"
    store.mkdir(parents=True, exist_ok=True)
    (store / f"{run_id}.json").write_bytes(raw)
    return run_id


def test_m16_positive_triage_chain_quality_metrics_and_plan_feedback(tmp_path: Any) -> None:
    from tools.orchestration import qa_platform as qp

    for sym in ("Triage", "load_triage_ledger", "record_triage"):
        assert hasattr(qp, sym), f"qa_platform.{sym} not implemented yet"

    seeded = _seed_schema2_failing_run(tmp_path)
    run_id = seeded["run_id"]
    test_path = seeded["test_path"]

    # Read-only review attaches diagnoses, triage and diagnosis_quality without creating ledger files
    rev0 = qp.review(tmp_path, run_id)
    assert "diagnoses" in rev0 and len(rev0["diagnoses"]) == 1
    assert rev0["triage"] == []
    assert rev0["diagnosis_quality"]["total"] == 0
    cluster_id = rev0["diagnoses"][0]["cluster_id"]
    assert rev0["diagnoses"][0]["diagnosis"]["category"] == "product"
    assert not (tmp_path / ".synapse/runtime/qa/triage_ledger.jsonl").exists()

    # Cluster triage + exact replay idempotency
    tr1, rec1 = qp.record_triage(
        tmp_path,
        run_id,
        cluster_id=cluster_id,
        label="product",
        reviewer="qa-alice",
    )
    assert isinstance(tr1, qp.Triage)
    assert tr1.cluster_id == cluster_id
    assert tr1.label == "product"
    assert tr1.reviewer == "qa-alice"
    assert tr1.supersedes is None
    assert rec1["predicted_category"] == "product"
    with pytest.raises(FrozenInstanceError):
        tr1.label = "automation"  # type: ignore[misc]

    tr1_dup, rec1_dup = qp.record_triage(
        tmp_path,
        run_id,
        cluster_id=cluster_id,
        label="product",
        reviewer="qa-alice",
    )
    assert rec1_dup["duplicate"] is True
    assert rec1_dup["triage_id"] == rec1["triage_id"]
    assert len(qp.load_triage_ledger(tmp_path, run_id)) == 1

    # Confirmed product correction boosts future qa plan priority
    plan_after_prod = qp.plan(tmp_path, [test_path], [], env="linux-py312")
    assert plan_after_prod[0]["priority"] >= 100
    assert "defect" in plan_after_prod[0]["reasons"]

    # Correction chain with supersedes preserves original verdict and updates active label & metrics
    tr2, rec2 = qp.record_triage(
        tmp_path,
        run_id,
        cluster_id=cluster_id,
        label="automation",
        reviewer="qa-bob",
        supersedes=rec1["triage_id"],
    )
    assert tr2.supersedes == rec1["triage_id"]
    assert rec2["duplicate"] is False
    ledger = qp.load_triage_ledger(tmp_path, run_id)
    assert len(ledger) == 2

    rev_after = qp.review(tmp_path, run_id)
    assert rev_after["status"] == "failed"
    assert rev_after["diagnosis_quality"]["total"] == 1
    assert rev_after["diagnosis_quality"]["overturn_rate"] == 1.0
    assert rev_after["triage"][-1]["label"] == "automation"
    assert rev_after["triage"][-1]["supersedes"] == rec1["triage_id"]

    # Superseded defect no longer receives the 100-point defect bonus in future plan
    plan_after_auto = qp.plan(tmp_path, [test_path], [], env="linux-py312")
    assert plan_after_auto[0]["priority"] < 100


def test_m16_negative_conflicts_untrusted_invalid_targets_and_schema1_compat(tmp_path: Any) -> None:
    from tools.orchestration import qa_platform as qp

    assert hasattr(qp, "record_triage"), "qa_platform.record_triage not implemented yet"
    seeded = _seed_schema2_failing_run(tmp_path)
    run_id = seeded["run_id"]
    rev = qp.review(tmp_path, run_id)
    cluster_id = rev["diagnoses"][0]["cluster_id"]

    _, rec = qp.record_triage(tmp_path, run_id, cluster_id=cluster_id, label="product", reviewer="qa-alice")

    # Conflicting label without supersedes fails closed
    with pytest.raises(ValueError, match="supersedes|already classified"):
        qp.record_triage(tmp_path, run_id, cluster_id=cluster_id, label="environment", reviewer="qa-bob")

    # Invalid supersedes, unknown cluster, empty reviewer, bad label fail closed
    with pytest.raises(ValueError):
        qp.record_triage(tmp_path, run_id, cluster_id=cluster_id, label="environment", reviewer="qa-bob", supersedes="tr-nonexistent")
    with pytest.raises(ValueError):
        qp.record_triage(tmp_path, run_id, cluster_id="clu-missing", label="product", reviewer="qa-bob")
    with pytest.raises(ValueError):
        qp.record_triage(tmp_path, run_id, cluster_id=cluster_id, label="product", reviewer="  ")
    with pytest.raises(ValueError):
        qp.record_triage(tmp_path, run_id, cluster_id=cluster_id, label="blame_dev", reviewer="qa-bob")

    # Untrusted record never enters trusted diagnosis quality metrics
    qp.record_triage(
        tmp_path,
        run_id,
        test=seeded["test_path"],
        case_id=seeded["case_id"],
        label="data",
        reviewer="untrusted-bot",
        trusted=False,
        source="proposal",
    )
    rev_check = qp.review(tmp_path, run_id)
    assert rev_check["diagnosis_quality"]["total"] == 1
    assert len(rev_check["triage"]) == 2
    assert rec["triage_id"] == rev_check["triage"][0]["triage_id"]

    # Schema 1 legacy report stays unchanged without diagnoses/triage fields
    v1_id = _seed_schema1_run(tmp_path)
    rev_v1 = qp.review(tmp_path, v1_id)
    assert rev_v1["schema"] == 1
    assert "diagnoses" not in rev_v1
    assert "triage" not in rev_v1
    assert "diagnosis_quality" not in rev_v1


def test_m16_cli_routes_and_feedback_backward_compatibility(tmp_path: Any, monkeypatch: pytest.MonkeyPatch, capsys: Any) -> None:
    import ast
    from pathlib import Path
    from tools.orchestration import qa_platform as qp
    from tools.orchestration import qa_routes

    assert hasattr(qa_platform_ref := qp, "record_triage")
    # Strict acyclicity: qa_routes has zero imports from qa_platform and zero ArgumentParser
    routes_src = Path("tools/orchestration/qa_routes.py").read_text(encoding="utf-8")
    tree = ast.parse(routes_src)
    assert "ArgumentParser" not in routes_src
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            assert "qa_platform" not in node.module
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert "qa_platform" not in alias.name
    assert hasattr(qa_routes, "route_contract")
    contract = qa_routes.route_contract()
    assert contract["review"] == {"registered": True, "read_only": True, "opt_in_heal": False}
    assert contract["feedback"] == {"registered": True, "read_only": False, "opt_in_heal": False}
    with pytest.raises(ValueError):
        qa_routes.register_route("   ", lambda a, r: ({}, 0))

    # Verify fallback signal synthesis when an older schema 2 report omits row['signals']
    legacy_s2 = _build_legacy_s2_no_signals()
    fb_clusters = qa_platform_ref._build_diagnoses_for_report(legacy_s2)
    assert len(fb_clusters) == 1
    assert fb_clusters[0]["build"] == "rev-old"
    assert fb_clusters[0]["env"] == "win-py312"
    assert fb_clusters[0]["case_ids"] == ("c_old_fail",)
    assert fb_clusters[0]["signals"][0]["family"] == "TimeoutError"
    assert fb_clusters[0]["component"] == "legacy_api"

    # Verify _active_triage_heads trusted_only default (True) vs False
    sample_ledger = [
        {"triage_id": "t1", "trusted": True, "supersedes": None},
        {"triage_id": "t2", "trusted": False, "supersedes": None},
    ]
    assert [e["triage_id"] for e in qa_platform_ref._active_triage_heads(sample_ledger)] == ["t1"]
    assert [e["triage_id"] for e in qa_platform_ref._active_triage_heads(sample_ledger, trusted_only=False)] == ["t1", "t2"]

    seeded = _seed_schema2_failing_run(tmp_path)
    monkeypatch.chdir(tmp_path)
    assert qa_platform_ref.main(["review", seeded["run_id"], "--json"]) == 1
    rev_out = json.loads(capsys.readouterr().out)
    cid = rev_out["diagnoses"][0]["cluster_id"]

    # New cluster/reviewer/supersedes CLI flags
    assert qa_platform_ref.main(["feedback", seeded["run_id"], "--cluster", cid, "--label", "product", "--reviewer", "qa-cli", "--json"]) == 0
    fb1 = json.loads(capsys.readouterr().out)
    t_id = fb1["triage"][0]["triage_id"]
    assert qa_platform_ref.main(["feedback", seeded["run_id"], "--cluster", cid, "--label", "data", "--reviewer", "qa-cli", "--supersedes", t_id, "--json"]) == 0
    fb2 = json.loads(capsys.readouterr().out)
    assert fb2["triage"][-1]["label"] == "data"
    assert fb2["triage"][-1]["supersedes"] == t_id

    # Missing both --test and --cluster fails closed with exit 2
    assert qa_platform_ref.main(["feedback", seeded["run_id"], "--label", "product", "--json"]) == 2
    capsys.readouterr()

    # Legacy positional feedback call stays 100% compatible on a clean failing run
    t2 = tmp_path / "sub"
    t2.mkdir()
    seeded2 = _seed_schema2_failing_run(t2)
    leg = qa_platform_ref.feedback(t2, seeded2["run_id"], seeded2["test_path"], "defect")
    assert leg["feedback"] == {seeded2["test_path"]: "defect"}


def test_tc17_m23a_resolve_one_effective_human_decision(tmp_path: Any) -> None:
    """TC-17 (M23A): Deduplicate votes, follow supersession, reject stale/untrusted overrides, abstain on conflict/cycle."""
    from tools.orchestration import qa_platform as qp
    from tools.orchestration.qa_diagnosis import EffectiveTriage, resolve_effective_triage

    seeded = _seed_schema2_failing_run(tmp_path)
    run_id = seeded["run_id"]
    rev0 = qp.review(tmp_path, run_id)
    cid = rev0["diagnoses"][0]["cluster_id"]

    # Confirm product twice => single effective decision (deduplicated)
    _, r1 = qp.record_triage(tmp_path, run_id, cluster_id=cid, label="product", reviewer="lead-a")
    _, r2 = qp.record_triage(tmp_path, run_id, cluster_id=cid, label="product", reviewer="lead-a")
    assert r2["duplicate"] is True
    tid_prod = r1["triage_id"]

    # Correct product -> environment
    _, r3 = qp.record_triage(tmp_path, run_id, cluster_id=cid, label="environment", reviewer="lead-b", supersedes=tid_prod)
    tid_env = r3["triage_id"]

    # Untrusted override cannot supersede trusted decision
    with pytest.raises(ValueError, match="Untrusted override"):
        qp.record_triage(
            tmp_path, run_id, cluster_id=cid, label="product", reviewer="bot", supersedes=tid_env, trusted=False
        )

    # Re-superseding the already-superseded product decision is rejected
    with pytest.raises(ValueError, match="already-superseded"):
        qp.record_triage(
            tmp_path, run_id, cluster_id=cid, label="product", reviewer="lead-c", supersedes=tid_prod
        )

    ledger = qp.load_triage_ledger(tmp_path, run_id)
    eff = resolve_effective_triage(ledger, project=rev0["project"], run_id=run_id, target_type="cluster", target_id=cid, revision=rev0["revision"])
    assert isinstance(eff, EffectiveTriage)
    assert eff.accepted is True and eff.label == "environment" and eff.decision_id == tid_env

    # Competing heads abstain to unknown
    competing = [
        {"triage_id": "a1", "project": "p1", "run_id": "r1", "target_type": "cluster", "target_id": "c1", "label": "product", "trusted": True, "supersedes": None, "recorded_at": "2026-01-01T00:00:00Z"},
        {"triage_id": "a2", "project": "p1", "run_id": "r1", "target_type": "cluster", "target_id": "c1", "label": "environment", "trusted": True, "supersedes": None, "recorded_at": "2026-01-01T00:01:00Z"},
    ]
    eff_comp = resolve_effective_triage(competing, project="p1", run_id="r1", target_type="cluster", target_id="c1")
    assert eff_comp.accepted is False and eff_comp.label == "unknown" and eff_comp.reason == "competing_heads"

    # Supersession cycle abstains to unknown
    cyclic = [
        {"triage_id": "x1", "project": "p1", "run_id": "r1", "target_type": "case", "target_id": "k1", "label": "product", "trusted": True, "supersedes": "x2", "recorded_at": "2026-01-01T00:00:00Z"},
        {"triage_id": "x2", "project": "p1", "run_id": "r1", "target_type": "case", "target_id": "k1", "label": "automation", "trusted": True, "supersedes": "x1", "recorded_at": "2026-01-01T00:01:00Z"},
    ]
    eff_cyc = resolve_effective_triage(cyclic, project="p1", run_id="r1", target_type="case", target_id="k1")
    assert eff_cyc.accepted is False and eff_cyc.label == "unknown" and eff_cyc.reason == "supersession_cycle"

    # Foreign project entry is ignored
    eff_for = resolve_effective_triage(competing[:1], project="other-proj", run_id="r1", target_type="cluster", target_id="c1")
    assert eff_for.accepted is False and eff_for.reason == "no_trusted_decision"

    # Original failed run status stays immutable and review exposes resolved environment override (quality total == 1)
    rev_after = qp.review(tmp_path, run_id)
    assert rev_after["status"] == "failed"
    assert rev_after["diagnosis_quality"]["total"] == 1
    assert rev_after["diagnosis_quality"]["per_class"]["environment"]["true_count"] == 1
    assert rev_after["diagnosis_quality"]["per_class"]["product"]["true_count"] == 0

    # Direct contract assertions for EffectiveTriage, _parse_iso_ns and scoping guards
    from dataclasses import FrozenInstanceError
    from tools.orchestration.qa_diagnosis import _parse_iso_ns

    with pytest.raises(FrozenInstanceError):
        eff.accepted = False  # type: ignore[misc]
    assert _parse_iso_ns(123) is None
    assert _parse_iso_ns("   ") is None
    assert _parse_iso_ns("2026-01-01T00:00:00Z") == 1767225600_000_000_000
    assert _parse_iso_ns("2026-01-01T00:00:00") == 1767225600_000_000_000
    untrusted = [{**competing[0], "trusted": False}]
    assert resolve_effective_triage(untrusted, project="p1", run_id="r1").accepted is False
    assert resolve_effective_triage(competing[:1], project="p1", run_id="other-run").accepted is False

