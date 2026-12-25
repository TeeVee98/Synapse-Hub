# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-45 and TC-46 contract tests for 5-line verified run briefs and weekly comparisons."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from tools.orchestration.qa_brief import RunBrief, WeeklyBrief, compare_weeks, summarize_run
from tools.orchestration.qa_case import canonical_project_id

_RUN_ID = "1766455200000000000-" + ("a" * 20)
_RUN_ID_2 = "1766455260000000000-" + ("b" * 20)


def _write_report(
    root: Path,
    *,
    started_ns: int = 1766455200000000000,
    schema: int = 2,
    status: str = "failed",
    counts: dict[str, int] | None = None,
    results: list[dict[str, Any]] | None = None,
    env: str = "staging",
    project: str | None = None,
    trust: str = "local",
    exclude_from_product_stats: bool = False,
) -> str:
    store = root / ".synapse/runtime/qa"
    store.mkdir(parents=True, exist_ok=True)
    c = counts or {"passed": 11, "failed": 1, "skipped": 0}
    res = results or [
        {
            "path": "tests/test_checkout.py",
            "engine": "pytest",
            "status": "failed" if status == "failed" else status,
            "duration_ms": 120,
            "trend": "regression",
            "next_action": "compare_last_pass" if status == "failed" else "none",
            "cases": [{"name": "test_pay", "status": "failed"}],
            "attempts": [{"case_id": "c1", "attempt": 1, "outcome": "failed", "duration_ms": 120}],
        }
    ]
    payload: dict[str, Any] = {
        "schema": schema,
        "started_ns": started_ns,
        "status": status,
        "counts": c,
        "results": res,
    }
    if schema == 2:
        payload.update(
            {
                "project": project if project is not None else canonical_project_id(root),
                "env": env,
                "revision": "rev1",
                "producer": "local",
                "trust": trust,
                "exclude_from_product_stats": exclude_from_product_stats,
            }
        )
    raw = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    rid = f"{started_ns}-{hashlib.sha256(raw).hexdigest()[:20]}"
    (store / f"{rid}.json").write_bytes(raw)
    return rid


def test_positive_five_line_brief_schema1_and_schema2_and_vi(tmp_path: Path) -> None:
    s2_id = _write_report(
        tmp_path,
        schema=2,
        status="failed",
        counts={"passed": 11, "failed": 1, "skipped": 2},
        results=[
            {
                "path": "tests/test_b.py",
                "engine": "pytest",
                "status": "failed",
                "duration_ms": 50,
                "next_action": "compare_last_pass",
                "cases": [{"name": "test_b", "status": "failed"}],
            },
            {
                "path": "tests/test_a.py",
                "engine": "pytest",
                "status": "blocked",
                "duration_ms": None,
                "next_action": "inspect_runner",
                "cases": [{"name": "test_a", "status": "skipped"}],
            },
        ],
    )

    def _review_s2(root: Path, run_id: str) -> dict[str, Any]:
        assert run_id == s2_id
        return {
            "run_id": run_id,
            "schema": 2,
            "env": "staging",
            "status": "failed",
            "counts": {"passed": 11, "failed": 1, "skipped": 2},
            "results": [
                {"path": "tests/test_b.py", "status": "failed", "next_action": "compare_last_pass"},
                {"path": "tests/test_a.py", "status": "blocked", "next_action": "inspect_runner"},
            ],
            "raw_log": "SUPER_SECRET_RAW_TRACEBACK_DO_NOT_EMIT",
        }

    brief_en = summarize_run(tmp_path, s2_id, locale="en", review_fn=_review_s2)
    assert isinstance(brief_en, RunBrief)
    assert brief_en.run_id == s2_id
    assert brief_en.verdict == "failed"
    assert len(brief_en.lines) == 5
    assert "11 passed" in brief_en.lines[1] and "1 failed" in brief_en.lines[1] and "2 skipped" in brief_en.lines[1]
    assert "no issue sent" in brief_en.lines[2].lower()
    # Missing prerequisite (inspect_runner) beats failed row (compare_last_pass)
    assert brief_en.next_action == "inspect_runner"
    assert "tests/test_a.py" in brief_en.lines[4]
    assert "SUPER_SECRET_RAW_TRACEBACK_DO_NOT_EMIT" not in "\n".join(brief_en.lines)
    with pytest.raises(FrozenInstanceError):
        brief_en.verdict = "passed"  # type: ignore[misc]

    brief_vi = summarize_run(tmp_path, s2_id, locale="vi", review_fn=_review_s2)
    assert len(brief_vi.lines) == 5
    assert "Công việc" in brief_vi.lines[0] and "Tiếp theo" in brief_vi.lines[4]

    # Schema 1 passed brief
    def _review_s1(root: Path, run_id: str) -> dict[str, Any]:
        return {
            "run_id": run_id,
            "schema": 1,
            "status": "passed",
            "counts": {"passed": 3, "failed": 0, "skipped": 0},
            "results": [{"path": "tests/test_ok.py", "status": "passed", "next_action": "none"}],
        }

    passed = summarize_run(tmp_path, _RUN_ID, locale="en", review_fn=_review_s1)
    assert passed.verdict == "passed" and passed.next_action == "none" and len(passed.lines) == 5
    assert "local" in passed.lines[0] and "tests/test_ok.py" not in passed.lines[4]
    assert "staging" in brief_en.lines[0]


def test_negative_invalid_run_id_tampered_and_feedback_immutability(tmp_path: Path) -> None:
    for bad_id in ("", "latest", "../escape", "12345-abc", "1766455200000000000-" + "Z" * 20, None, 123):
        with pytest.raises(ValueError, match="(?i)run"):
            summarize_run(tmp_path, bad_id, locale="en")  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="locale"):
        summarize_run(tmp_path, _RUN_ID, locale="fr")

    # Tampered report rejected via review_fn
    def _tampered(root: Path, run_id: str) -> dict[str, Any]:
        raise ValueError("QA report integrity check failed")

    with pytest.raises(ValueError, match="integrity"):
        summarize_run(tmp_path, _RUN_ID, locale="en", review_fn=_tampered)

    # Empty or malformed review payloads fail closed
    for malformed in (
        {},
        {"status": "passed", "counts": {"passed": 1, "failed": 0, "skipped": 0}, "results": []},
        {"status": "unknown", "counts": {"passed": 0, "failed": 0, "skipped": 0}, "results": [{"path": "a"}]},
        {"status": "failed", "counts": {"passed": True, "failed": 0, "skipped": 0}, "results": [{"path": "a"}]},
        {"status": "failed", "counts": {"passed": 0, "failed": 1, "skipped": 0}, "results": ["not-a-dict"]},
    ):
        with pytest.raises(ValueError):
            summarize_run(tmp_path, _RUN_ID, locale="en", review_fn=lambda _r, _id, m=malformed: m)

    # Post-run feedback changes next_action while preserving original failed verdict
    def _with_feedback(root: Path, run_id: str) -> dict[str, Any]:
        return {
            "run_id": run_id,
            "schema": 2,
            "status": "failed",
            "counts": {"passed": 0, "failed": 1, "skipped": 0},
            "results": [
                {"path": "tests/test_z.py", "status": "failed", "next_action": "fix_and_retest"},
                {"path": "tests/test_a.py", "status": "failed", "next_action": "fix_and_retest"},
            ],
            "feedback": {"tests/test_a.py": "defect"},
        }

    fb = summarize_run(tmp_path, _RUN_ID_2, locale="en", review_fn=_with_feedback)
    assert fb.verdict == "failed"
    assert fb.next_action == "fix_and_retest"
    # Stable path tie-break selects tests/test_a.py before tests/test_z.py
    assert "tests/test_a.py" in fb.lines[4]


def test_m60d_compare_weeks_boundaries_honesty_truncation_and_budget(tmp_path: Path) -> None:
    day_ns = 86_400 * 1_000_000_000
    now_ns = 1_766_500_000 * 1_000_000_000
    w_mid = now_ns - 7 * day_ns
    w_start = now_ns - 14 * day_ns
    proj = canonical_project_id(tmp_path)

    # Exact UTC cutoffs: w_start-1 (outside), w_start (prev), w_mid-1 (prev), w_mid (curr), w_end-1 (curr), w_end (future)
    boundary_ids = {
        "before": _write_report(tmp_path, started_ns=w_start - 1, status="passed", counts={"passed": 1, "failed": 0, "skipped": 0}, project=proj),
        "p0": _write_report(tmp_path, started_ns=w_start, status="passed", counts={"passed": 1, "failed": 0, "skipped": 0}, project=proj),
        "p1": _write_report(tmp_path, started_ns=w_mid - 1, status="passed", counts={"passed": 1, "failed": 0, "skipped": 0}, project=proj),
        "c0": _write_report(tmp_path, started_ns=w_mid, status="passed", counts={"passed": 1, "failed": 0, "skipped": 0}, project=proj),
        "c1": _write_report(tmp_path, started_ns=now_ns - 1, status="failed", counts={"passed": 0, "failed": 1, "skipped": 0}, project=proj),
        "future": _write_report(tmp_path, started_ns=now_ns, status="failed", counts={"passed": 0, "failed": 1, "skipped": 0}, project=proj),
        "foreign_env": _write_report(tmp_path, started_ns=w_mid + 1000, env="dev", status="passed", counts={"passed": 1, "failed": 0, "skipped": 0}, project=proj),
        "foreign_proj": _write_report(tmp_path, started_ns=w_mid + 2000, status="passed", counts={"passed": 1, "failed": 0, "skipped": 0}, project="other-proj"),
    }

    # Alter file mtime on a copied file to verify started_ns is used, never mtime
    import os
    os.utime(tmp_path / ".synapse/runtime/qa" / f"{boundary_ids['before']}.json", (now_ns / 1e9, now_ns / 1e9))

    def _loader(root: Path, rid: str) -> dict[str, Any]:
        return json.loads((root / ".synapse/runtime/qa" / f"{rid}.json").read_text(encoding="utf-8"))

    # Below 5 runs per window (support=(2, 2)) -> descriptive only, proposals == ()
    low = compare_weeks(tmp_path, "staging", now_ns, review_fn=_loader, list_runs_fn=lambda _r, limit, env: [{"run_id": boundary_ids["p0"]}])
    assert isinstance(low, WeeklyBrief)
    assert low.support == (2, 2)
    assert low.proposals == ()
    assert len(low.windows_utc) == 2
    assert low.excluded_scope >= 4
    with pytest.raises(FrozenInstanceError):
        low.incomplete = True  # type: ignore[misc]
    bare_w = WeeklyBrief(windows_utc=(), support=(0, 0), incomplete=False, proposals=())
    assert bare_w.truncated is False

    # 4 vs 5 comparable runs still returns proposals == ()
    ws45 = tmp_path / "ws45"
    for i in range(4):
        _write_report(ws45, started_ns=w_start + (i + 1) * 1000, status="passed", counts={"passed": 1, "failed": 0, "skipped": 0})
    for i in range(5):
        _write_report(ws45, started_ns=w_mid + (i + 1) * 1000, status="failed", counts={"passed": 0, "failed": 1, "skipped": 0})
    b45 = compare_weeks(ws45, "staging", now_ns, review_fn=_loader, list_runs_fn=lambda _r, limit, env: [])
    assert b45.support == (4, 5) and b45.proposals == ()

    # 5 vs 5 comparable clean runs yields traceable proposals (up to 3)
    _write_report(ws45, started_ns=w_start + 9000, status="passed", counts={"passed": 1, "failed": 0, "skipped": 0})
    b55 = compare_weeks(ws45, "staging", now_ns, review_fn=_loader, list_runs_fn=lambda _r, limit, env: [])
    assert b55.support == (5, 5) and b55.incomplete is False and b55.truncated is False
    assert 1 <= len(b55.proposals) <= 3
    assert "0/5" in b55.proposals[0] and "5/5" in b55.proposals[0]

    # 201 candidates triggers truncation & incomplete=True & proposals=()
    fake_201 = [{"run_id": f"{w_mid + i:019d}-{'c' * 20}"} for i in range(201)]
    trunc = compare_weeks(tmp_path, "staging", now_ns, review_fn=lambda _r, _id: {"schema": 2, "project": proj, "trust": "local", "env": "staging", "started_ns": w_mid + 1, "status": "passed", "results": [{"path": "t.py", "engine": "pytest", "duration_ms": 1}]}, list_runs_fn=lambda _r, limit, env: fake_201)
    assert trunc.truncated is True and trunc.incomplete is True and trunc.proposals == ()

    # Corrupt report sets incomplete=True and suppresses proposals
    corrupt_ws = tmp_path / "corrupt"
    cid = _write_report(corrupt_ws, started_ns=w_mid + 1000, status="passed", counts={"passed": 1, "failed": 0, "skipped": 0})
    (corrupt_ws / ".synapse/runtime/qa" / f"{cid}.json").write_text("{bad", encoding="utf-8")
    corrupt_res = compare_weeks(corrupt_ws, "staging", now_ns, review_fn=_loader, list_runs_fn=lambda _r, limit, env: [])
    assert corrupt_res.corrupt_or_unindexed == 1 and corrupt_res.incomplete is True and corrupt_res.proposals == ()

    # Monotonic time budget exhaustion sets incomplete=True
    ticks = iter([0.0, 10.0])
    budget_res = compare_weeks(ws45, "staging", now_ns, review_fn=_loader, list_runs_fn=lambda _r, limit, env: [], time_budget_s=1.0, monotonic_fn=lambda: next(ticks, 10.0))
    assert budget_res.incomplete is True and budget_res.proposals == ()

    # Invalid args rejected
    with pytest.raises(ValueError, match="max_runs"):
        compare_weeks(tmp_path, "staging", now_ns, max_runs=201)
    with pytest.raises(ValueError, match="now_ns"):
        compare_weeks(tmp_path, "staging", 0)
    with pytest.raises(ValueError, match="environment"):
        compare_weeks(tmp_path, "bad env!", now_ns)


def test_w4_04_qa_brief_local_env_helper_and_one_sided_blocked_runs(tmp_path: Path) -> None:
    """W4-04 (RC-055): _local_matches_env fails closed on corrupt/non-dict/missing-env and one-sided blocked runs stay incomplete."""
    from tools.orchestration.qa_brief import _collect_candidate_ids, _local_matches_env

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{corrupt", encoding="utf-8", newline="\n")
    list_json = tmp_path / "list.json"
    list_json.write_text("[]", encoding="utf-8", newline="\n")
    no_env_json = tmp_path / "no_env.json"
    no_env_json.write_text('{"env": 123}', encoding="utf-8", newline="\n")
    other_env = tmp_path / "dev.json"
    other_env.write_text('{"env": "dev"}', encoding="utf-8", newline="\n")
    same_env = tmp_path / "staging.json"
    same_env.write_text('{"env": "staging"}', encoding="utf-8", newline="\n")

    assert _local_matches_env(bad_json, "staging") is True
    assert _local_matches_env(list_json, "staging") is True
    assert _local_matches_env(no_env_json, "staging") is True
    assert _local_matches_env(other_env, "staging") is False
    assert _local_matches_env(same_env, "staging") is True

    # Unindexed same-env run marks incomplete=True when history.sqlite3 exists and len(indexed_ids) <= max_runs
    ws_idx = tmp_path / "idx_ws"
    rid_idx = _write_report(ws_idx, started_ns=1_766_455_200_000_000_000, env="staging", status="passed")
    _write_report(ws_idx, started_ns=1_766_455_260_000_000_000, env="staging", status="passed")
    (ws_idx / ".synapse/runtime/qa/history.sqlite3").write_bytes(b"")
    _, _, inc = _collect_candidate_ids(ws_idx, "staging", 10, lambda _r, limit, env: [{"run_id": rid_idx}])
    assert inc is True

    # One-sided blocked runs (prev_blocked=0, curr_blocked=5) still force incomplete=True and suppress proposals
    day_ns = 86_400 * 1_000_000_000
    now_ns = 1_766_500_000 * 1_000_000_000
    w_mid = now_ns - 7 * day_ns
    w_start = now_ns - 14 * day_ns
    ws_blk = tmp_path / "one_sided_blk"
    for i in range(5):
        _write_report(ws_blk, started_ns=w_start + (i + 1) * 1000, status="passed", counts={"passed": 1, "failed": 0, "skipped": 0})
        _write_report(
            ws_blk,
            started_ns=w_mid + (i + 1) * 1000,
            status="blocked",
            counts={"passed": 0, "failed": 0, "skipped": 1},
            results=[{"path": "tests/test_checkout.py", "engine": "pytest", "status": "blocked", "duration_ms": 10}],
        )
    res = compare_weeks(
        ws_blk,
        "staging",
        now_ns,
        review_fn=lambda root, rid: json.loads((root / ".synapse/runtime/qa" / f"{rid}.json").read_text(encoding="utf-8")),
        list_runs_fn=lambda _r, limit, env: [],
    )
    assert res.incomplete is True
    assert res.proposals == ()
    assert res.metrics["prev_blocked"] == 0 and res.metrics["curr_blocked"] == 5


def _pair_obs(idx: int, *, role: str = "manual_qa", base_min: float = 20.0, studio_min: float = 12.0, **extra):
    return {
        "pair_id": f"pair-{idx}",
        "study_id": f"STUDY_{idx:03d}",
        "task_family": "intake" if idx % 2 == 0 else "retest",
        "role": role,
        "order": "baseline_first" if idx % 2 == 0 else "studio_first",
        "baseline_effort": {"duration_min": base_min, "retries_min": 1.0, "ai_wait_min": 0.0, "corrections_min": 1.0, "reporting_min": 2.0},
        "studio_effort": {"duration_min": studio_min, "retries_min": 0.5, "ai_wait_min": 1.0, "corrections_min": 0.5, "reporting_min": 1.0},
        "baseline_done": True,
        "studio_done": True,
        "verified_quality": True,
        "abandoned": False,
        "intervention": False,
        **extra,
    }


def test_m50_positive_pilot_ledger_pairs_roles_and_markdown_export() -> None:
    """M50 positive: matched pseudonymous pairs compute median savings, roles, and formula-safe markdown."""
    from dataclasses import FrozenInstanceError
    from desktop import qc_reports
    from tools.orchestration import qa_brief as qb

    obs = [_pair_obs(i, role=("manual_qa", "automation_qa", "qa_lead")[i % 3]) for i in range(6)]
    ledger = qb.build_pilot_ledger(
        obs,
        candidate_sha="sha-50",
        evidence_digest="e" * 64,
        baseline_defined_before_exposure=True,
        min_pairs=6,
    )
    assert isinstance(ledger, qb.PilotLedger)
    dflt = qb.PilotLedger("c", "e", "hold", 0)
    assert dflt.independent_completion_pct == 0.0
    assert dflt.abandoned == 0
    assert dflt.incomplete_pairs == 0
    assert qb._sum_effort({"duration_min": 5.0}) == 5.0
    assert qb._sum_effort({"duration_min": True}) is None
    assert qb._sum_effort({"duration_min": -1.0}) is None
    assert qb._sum_effort({"duration_min": float("inf")}) is None
    assert qb._sum_effort({"duration_min": 0.0}) is None
    assert qb._has_raw_artifact({"study_id": "bad id!"}) is True
    assert qb._has_raw_artifact({"study_id": "STUDY_001", "raw_log": "x"}) is True
    assert qb._has_raw_artifact({"study_id": "STUDY_001", "notes": "clean note"}) is False
    with pytest.raises(FrozenInstanceError):
        ledger.paired_runs = 99  # type: ignore[misc]
    assert ledger.status == "ready"
    assert ledger.paired_runs == 6
    assert ledger.abandoned == 0
    assert ledger.incomplete_pairs == 0
    assert ledger.independent_completion_pct == 100.0
    # baseline total = 24.0, studio total = 15.0 -> saving = 37.5%
    assert ledger.median_savings_pct == 37.5
    assert set(ledger.by_role.keys()) == {"manual_qa", "automation_qa", "qa_lead"}
    assert ledger.by_role["manual_qa"]["pairs"] == 2
    assert ledger.by_role["manual_qa"]["completed"] == 2
    assert ledger.hold_reasons == ()

    md = qc_reports.export_pilot_ledger_markdown(ledger)
    assert "sha-50" in md
    assert "37.5%" in md
    assert "manual_qa" in md
    assert "STUDY_" not in md  # aggregate export excludes individual IDs


def test_m50_negative_raw_customer_artifact_and_post_hoc_baseline_hold() -> None:
    """M50 negative: email/raw log artifacts, non-pseudonymous study_id, and late baseline force HOLD."""
    from tools.orchestration import qa_brief as qb

    bad_obs = [
        _pair_obs(0, study_id="alice@corp.com"),
        _pair_obs(1, raw_log="secret stdout trace"),
        _pair_obs(2, notes="contact user@example.com"),
    ]
    ledger = qb.build_pilot_ledger(
        bad_obs,
        candidate_sha="sha-neg",
        evidence_digest="f" * 64,
        baseline_defined_before_exposure=False,
        min_pairs=2,
    )
    assert ledger.status == "hold"
    assert "raw_customer_artifact_detected" in ledger.hold_reasons
    assert "baseline_not_preregistered" in ledger.hold_reasons


def test_m50_boundary_abandoned_incomplete_pairs_and_empty() -> None:
    """M50 boundary: abandoned counts as failure, incomplete pairs tracked, empty list holds safely."""
    from tools.orchestration import qa_brief as qb

    empty = qb.build_pilot_ledger([], candidate_sha="s", evidence_digest="0" * 64, min_pairs=1)
    assert empty.status == "hold"
    assert empty.paired_runs == 0
    assert empty.median_savings_pct is None
    assert "insufficient_paired_runs" in empty.hold_reasons

    obs = [
        _pair_obs(0, abandoned=True, studio_done=False),
        _pair_obs(1, studio_done=False, studio_effort=None),
        _pair_obs(2, baseline_effort={"duration_min": 0.0}),
        _pair_obs(3, order="baseline_first"),
    ]
    rep = qb.build_pilot_ledger(obs, candidate_sha="s", evidence_digest="1" * 64, min_pairs=4)
    assert rep.abandoned == 1
    assert rep.incomplete_pairs == 2  # obs[1] missing studio_effort, obs[2] non-positive baseline
    assert rep.paired_runs == 2  # obs[0] + obs[3] have both positive totals
    assert rep.independent_completion_pct == 50.0  # 1 of 2 paired completed without abandon
    assert "insufficient_paired_runs" in rep.hold_reasons


def test_m50_resilience_export_neutralizes_formulas_and_enforces_size_limit() -> None:
    """M50 resilience: markdown export neutralizes formula injection and enforces max_bytes."""
    from desktop import qc_reports
    from tools.orchestration import qa_brief as qb

    ledger = qb.PilotLedger(
        candidate_sha="=cmd|'/c calc'!A0",
        evidence_digest="2" * 64,
        status="hold",
        paired_runs=1,
        median_savings_pct=10.0,
        independent_completion_pct=100.0,
        by_role={"=EVIL()": {"pairs": 1, "completed": 1, "abandoned": 0}},
        hold_reasons=("=SUM(A1:A2)",),
    )
    md = qc_reports.export_pilot_ledger_markdown(ledger)
    assert "\n=cmd" not in md and "'=cmd" in md
    assert "'=EVIL()" in md
    assert "'=SUM(A1:A2)" in md
    empty_role_md = qc_reports.export_pilot_ledger_markdown(
        qb.PilotLedger("c", "e", "hold", 0, by_role={"manual_qa": {}})
    )
    assert "| manual_qa | 0 | 0 | 0 |" in empty_role_md
    with pytest.raises(ValueError, match="byte limit"):
        qc_reports.export_pilot_ledger_markdown(ledger, max_bytes=32)
