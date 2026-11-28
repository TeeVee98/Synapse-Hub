#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""Focused behavioral and boundary assertions reinforcing mutation sensitivity for default pipeline integrations."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from tools.design.super_plan_engine import _collect_local_research_chunks
from tools.orchestration.plan_dag_bridge import (
    MilestoneExecutionSpecDTO,
    _run_milestone_submit_review,
    execute_plan_via_solo,
)
from tools.orchestration.senior_code_review import (
    Finding,
    score_review_lens_to_rubric,
    synthesize_calibrated_peer_review,
)
from tools.orchestration.solo_runner import compress_solo_log_history


def _make_finding(severity: str, title: str) -> Finding:
    return Finding(
        severity=severity,
        title=title,
        file_path="src/mod.py",
        line_no=10,
        what_is="what",
        problem="problem",
        fix="fix",
        if_skipped="risk",
    )


def test_collect_local_research_chunks_scope_dedup_sorting_and_filtering(tmp_path: Path) -> None:
    """Verifies scope containment, deduplication, paragraph threshold, standards/ADR/target collection, and relevance sort."""
    ws = tmp_path / "repo"
    ws.mkdir()
    outside = tmp_path / "outside.md"
    outside.write_text("Outside secret document with payment ledger retries 100ms.", encoding="utf-8")

    (ws / "src").mkdir()
    (ws / "src" / "target.py").write_text(
        "Payment ledger reconciliation requires 3 bounded retries with idempotency keys.\n",
        encoding="utf-8",
    )
    (ws / "docs" / "adr").mkdir(parents=True)
    (ws / "docs" / "adr" / "ADR-0001-gardening.md").write_text(
        "Completely unrelated gardening guide about tomatoes and watering schedules every morning.\n",
        encoding="utf-8",
    )
    (ws / "docs" / "adr" / "ADR-0002-ledger.md").write_text(
        "Short.\n\nADR context for payment ledger durability requires atomic commits 100% of runs.\n",
        encoding="utf-8",
    )
    (ws / "standards").mkdir()
    (ws / "standards" / "retry_rule.md").write_text(
        "Standard requires exponential backoff with 500ms cap for payment ledger retries.\n",
        encoding="utf-8",
    )
    (ws / "docs" / "tiny.md").write_text("Tiny note.", encoding="utf-8")
    (ws / "docs" / "blank.md").write_text("   \n\n  ", encoding="utf-8")

    chunks = _collect_local_research_chunks(
        task="payment ledger retries",
        target_files=["src/target.py", "src/target.py", str(outside), "src/missing.py"],
        effective_root=str(ws),
        max_chunks=24,
    )
    urls = [c.source_url for c in chunks]
    ids = [c.chunk_id for c in chunks]

    # Outside file, blank file, and missing file must never be included; duplicate target must appear once
    assert all("outside.md" not in u for u in urls)
    assert all("blank.md" not in u for u in urls)
    assert urls.count("https://synapse.local/src/target.py") == 1
    assert urls.count("https://synapse.local/docs/adr/ADR-0002-ledger.md") == 1
    assert "https://synapse.local/standards/retry_rule.md" in urls
    # Paragraph numbering starts at #p1 and short paragraphs (<20 chars) are filtered out of multi-para docs
    assert "src/target.py#p1" in ids
    assert all(c.text != "Short." for c in chunks)
    # Tiny single-paragraph file falls back to raw content
    assert any(c.source_url == "https://synapse.local/docs/tiny.md" and c.text == "Tiny note." for c in chunks)
    # Relevance sorting places matching standards doc ahead of earlier-alphabetical unrelated ADR-0001
    unrelated_idx = next(i for i, c in enumerate(chunks) if "ADR-0001-gardening.md" in c.source_url)
    retry_idx = next(i for i, c in enumerate(chunks) if "standards/retry_rule.md" in c.source_url)
    assert retry_idx < unrelated_idx
    # max_chunks=0 clamps to at least 1
    assert len(_collect_local_research_chunks("payment", ["src/target.py"], str(ws), max_chunks=0)) == 1


def test_compress_solo_log_history_exact_empty_chunking_and_invalid_prior_turns() -> None:
    """Verifies exact zero empty receipt, multi-chunk elision without prior turns, keep_last floor, and bad prior turn filtering."""
    empty_excerpt, empty_rcpt = compress_solo_log_history("")
    assert empty_excerpt == ""
    assert empty_rcpt == {
        "original_turns": 0,
        "processed_turns": 0,
        "elided_observations": 0,
        "closed_windows_elided": 0,
        "cache_breakpoints_placed": 0,
        "estimated_tokens_before": 0,
        "estimated_tokens_after": 0,
        "active_error_preserved": True,
    }

    # Long raw log without prior_turns must split older lines into chunks and preserve an early root-cause error
    long_lines = ["ERROR: early root cause failure line 0"] + [f"DEBUG: noisy line {i} payload data" for i in range(1, 90)]
    long_lines.append("tail info line without error keyword")
    excerpt, rcpt = compress_solo_log_history(
        "\n".join(long_lines),
        keep_last=1,
        max_excerpt_lines=10,
    )
    assert "ERROR: early root cause failure line 0" in excerpt
    assert "tail info line without error keyword" in excerpt
    assert rcpt["original_turns"] >= 4
    assert rcpt["elided_observations"] >= 2
    assert rcpt["estimated_tokens_before"] > 500
    assert rcpt["estimated_tokens_after"] < rcpt["estimated_tokens_before"]
    assert rcpt["active_error_preserved"] is True

    # Non-error short log returns exact cleaned text verbatim
    plain_excerpt, plain_rcpt = compress_solo_log_history("clean output line 1\nclean output line 2", keep_last=0)
    assert plain_excerpt == "clean output line 1\nclean output line 2"
    assert plain_rcpt["active_error_preserved"] is True

    # Invalid prior_turns entries are ignored safely, valid ones are retained, keep_last=0 clamps to 1
    mixed_prior = [
        "not-a-dict",  # type: ignore[list-item]
        {"role": 123, "content": "bad"},  # type: ignore[dict-item]
        {"role": "tool", "content": "old valid observation 1"},
        {"role": "tool", "content": "old valid observation 2"},
    ]
    short_excerpt, mixed_rcpt = compress_solo_log_history(
        "AssertionError: short failure",
        prior_turns=mixed_prior,
        keep_last=0,
        max_excerpt_lines=20,
    )
    assert "AssertionError: short failure" in short_excerpt
    assert mixed_rcpt["original_turns"] == 4
    assert mixed_rcpt["elided_observations"] == 2

    # Active error only in prior_turns with empty output still runs pipeline (does not hit empty shortcut)
    _, prior_only_rcpt = compress_solo_log_history("", prior_turns=[{"role": "tool", "content": "kept obs"}])
    assert prior_only_rcpt["original_turns"] == 2


def test_plan_dag_bridge_submit_review_utf8_skip_green_and_history_capture(tmp_path: Path) -> None:
    """Verifies UTF-8 decode blocking, skipping Green on submit failure, and observation capture on failing Green."""
    from tools.orchestration.plan_dag_bridge import SoloPhaseCallbacks

    bad_utf8 = tmp_path / "src" / "bad.py"
    bad_utf8.parent.mkdir(parents=True, exist_ok=True)
    bad_utf8.write_bytes(b"\xff\xfe\x00invalid")
    spec = MilestoneExecutionSpecDTO(
        node_id="M1",
        title="Bad UTF8",
        depends_on=(),
        write_set=("src/bad.py",),
        target_source_files=("src/bad.py",),
        test_cmd="pytest -q",
        pass_gate="pytest -q",
        rollback_hook="git checkout -- src/bad.py",
    )
    res = _run_milestone_submit_review(spec, str(tmp_path))
    assert res["approved"] is False
    assert any("invalid UTF-8" in r for r in res["blocking_reasons"])

    # Verify syntax-broken milestone skips test execution completely (no green/red phase)
    repo = tmp_path / "repo_bridge"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=str(repo), check=True)
    subprocess.run(["git", "config", "user.email", "qa@synapse.local"], cwd=str(repo), check=True)
    subprocess.run(["git", "config", "user.name", "QA"], cwd=str(repo), check=True)
    (repo / "src").mkdir()
    (repo / "tests").mkdir()
    (repo / "src" / "m.py").write_text("def x() -> int:\n    return (\n", encoding="utf-8")
    (repo / "tests" / "test_m.py").write_text("def test_x():\n    assert 1 == 1\n", encoding="utf-8")
    plan_p = repo / "plan.md"
    plan_p.write_text(
        "# Fast-Track Micro-Plan: Bridge Check\n\n"
        "### Milestone 1: M1\n"
        "- **Node ID:** `M1` | **depends_on:** `[]`\n"
        "- **Write Set:** `['src/m.py', 'tests/test_m.py']`\n"
        "- **Rollback Hook:** `git checkout -- src/m.py`\n"
        f"- **Pass Gate:** `{sys.executable} -m pytest tests/test_m.py -q`\n",
        encoding="utf-8",
    )
    summary = execute_plan_via_solo(
        plan_path=str(plan_p),
        repo_root=str(repo),
        sandbox_mode="host",
        enforce_scope_guard=False,
        run_mutation=False,
        run_purple=False,
        strict_red=False,
        auto_review=False,
    )
    assert summary.passed is False
    assert "submit_review" in summary.milestone_results[0]["phases"]
    assert "green" not in summary.milestone_results[0]["phases"]
    assert "red" not in summary.milestone_results[0]["phases"]
    assert summary.history_compression is not None
    assert summary.history_compression["original_turns"] == 2
    assert summary.history_compression["estimated_tokens_before"] > 35
    assert summary.history_compression["active_error_preserved"] is True

    # Verify failing green phase excerpt is captured cleanly into observation history
    (repo / "src" / "m.py").write_text("def x() -> int:\n    return 2\n", encoding="utf-8")
    (repo / "tests" / "test_m.py").write_text("from src.m import x\n\ndef test_x():\n    assert x() == 1\n", encoding="utf-8")
    red_stub = repo / "reports" / "solo_receipts" / "M1_red.json"
    red_stub.parent.mkdir(parents=True, exist_ok=True)
    red_stub.write_text("{}", encoding="utf-8")
    cb = SoloPhaseCallbacks(
        certify_red_phase=lambda **_kw: {"passed": False},
        certify_green_phase=lambda **_kw: {
            "status": "GREEN_FAILED",
            "passed": False,
            "failure_excerpt": "AssertionError: boom " + ("z" * 160),
        },
        certify_mutation_phase=lambda **_kw: {"passed": True},
        certify_purple_phase=lambda **_kw: {"passed": True, "findings": []},
        resolve_test_adapter=lambda _cmd: None,
    )
    summary_fail = execute_plan_via_solo(
        plan_path=str(plan_p),
        repo_root=str(repo),
        sandbox_mode="host",
        enforce_scope_guard=False,
        run_mutation=False,
        run_purple=False,
        strict_red=False,
        auto_review=False,
        phase_callbacks=cb,
    )
    assert summary_fail.passed is False
    assert summary_fail.history_compression is not None
    assert summary_fail.history_compression["original_turns"] == 2
    assert summary_fail.history_compression["estimated_tokens_before"] >= 60


def test_score_review_lens_to_rubric_exact_calibration_and_penalties() -> None:
    """Verifies exact deterministic 10-dimension rubric math across Must fix, Should fix, Nice to have, and penalties."""
    clean = score_review_lens_to_rubric("clean_rev", [], confidence=4, extra_penalties=0)
    assert clean.soundness == 4
    assert clean.quality == 4
    assert clean.clarity == 4
    assert clean.presentation == 4
    assert clean.contribution == 4
    assert clean.overall == 9
    assert clean.decision == "Accept"

    one_should = score_review_lens_to_rubric("one_should", [_make_finding("Should fix", "Static sleep")], extra_penalties=0)
    assert one_should.soundness == 4
    assert one_should.quality == 3
    assert one_should.contribution == 3
    assert one_should.overall == 8
    assert one_should.decision == "Accept"

    two_should = score_review_lens_to_rubric(
        "two_should",
        [_make_finding("Should fix", "A"), _make_finding("Should fix", "B")],
        extra_penalties=0,
    )
    assert two_should.soundness == 3
    assert two_should.quality == 2
    assert two_should.overall == 7
    assert two_should.decision == "Accept"

    nice_and_penalty = score_review_lens_to_rubric(
        "nice_pen",
        [_make_finding("Nice to have", "Unused import"), _make_finding("Nice to have", "Dead comment")],
        extra_penalties=1,
    )
    assert nice_and_penalty.soundness == 4
    assert nice_and_penalty.quality == 3
    assert nice_and_penalty.clarity == 2
    assert nice_and_penalty.presentation == 2
    assert nice_and_penalty.overall == 7
    assert nice_and_penalty.decision == "Accept"

    one_must = score_review_lens_to_rubric("one_must", [_make_finding("Must fix", "Swallowed exception")], extra_penalties=0)
    assert one_must.soundness == 2
    assert one_must.quality == 3
    assert one_must.originality == 2
    assert one_must.significance == 2
    assert one_must.overall == 6
    assert one_must.decision == "Reject"

    two_must = score_review_lens_to_rubric(
        "two_must",
        [_make_finding("Must fix", "Eval"), _make_finding("Must fix", "Shell")],
        extra_penalties=0,
    )
    assert two_must.soundness == 1
    assert two_must.quality == 2
    assert two_must.overall == 3
    assert two_must.decision == "Reject"

    meta = synthesize_calibrated_peer_review([clean, two_must])
    assert meta["meta_review"]["dissent_detected"] is True
    assert meta["dissent_details"]["overall_spread"] == 6
    assert any(d["dimension"] == "soundness" and d["spread"] == 3 for d in meta["dissent_details"]["dimension_disagreements"])


def test_plan_dag_bridge_repair_loop_boundaries(tmp_path: Path, monkeypatch) -> None:
    """Kills boundary/boolean mutants in bounded /review -> /solo repair loop."""
    from tools.orchestration.plan_dag_bridge import SoloPhaseCallbacks

    repo = tmp_path / "repo_rep"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=str(repo), check=True)
    subprocess.run(["git", "config", "user.email", "qa@synapse.local"], cwd=str(repo), check=True)
    subprocess.run(["git", "config", "user.name", "QA"], cwd=str(repo), check=True)
    (repo / "src").mkdir()
    (repo / "tests").mkdir()
    (repo / "src" / "m.py").write_text("def x() -> int:\n    return 1\n", encoding="utf-8")
    (repo / "tests" / "test_m.py").write_text("from src.m import x\n\ndef test_x():\n    assert x() == 1\n", encoding="utf-8")
    red_stub = repo / "reports" / "solo_receipts" / "M1_red.json"
    red_stub.parent.mkdir(parents=True, exist_ok=True)
    red_stub.write_text("{}", encoding="utf-8")
    plan_p = repo / "plan.md"
    plan_p.write_text(
        "# Fast-Track Micro-Plan: Repair Boundary\n\n"
        "### Milestone 1: M1\n"
        "- **Node ID:** `M1` | **depends_on:** `[]`\n"
        "- **Write Set:** `['src/m.py', 'tests/test_m.py']`\n"
        "- **Rollback Hook:** `git checkout -- src/m.py`\n"
        f"- **Pass Gate:** `{sys.executable} -m pytest tests/test_m.py -q`\n",
        encoding="utf-8",
    )
    cb = SoloPhaseCallbacks(
        certify_red_phase=lambda **_kw: {"passed": True},
        certify_green_phase=lambda **_kw: {"status": "CERTIFIED_GREEN", "passed": True},
        certify_mutation_phase=lambda **_kw: {"passed": True, "mutation_score": 100.0},
        certify_purple_phase=lambda **_kw: {"passed": True, "findings": []},
        resolve_test_adapter=lambda _cmd: None,
    )

    import tools.orchestration.senior_code_review as scr

    # Case 1: max_repair_rounds=1 with initial APPROVED must NOT invoke repair_callback
    calls_clean: list[int] = []
    monkeypatch.setattr(
        scr,
        "evaluate_review",
        lambda **_kw: (0, {"verdict": "APPROVED", "passed": True, "findings_count": 0}, "", None),
    )
    res_clean = execute_plan_via_solo(
        plan_path=str(plan_p),
        repo_root=str(repo),
        sandbox_mode="host",
        enforce_scope_guard=False,
        run_mutation=False,
        run_purple=False,
        strict_red=False,
        auto_review=True,
        max_repair_rounds=1,
        repair_callback=lambda r, _p: calls_clean.append(r) or True,
        phase_callbacks=cb,
    )
    assert res_clean.passed is True
    assert calls_clean == []
    assert res_clean.repair_receipt is not None
    assert res_clean.repair_receipt["enabled"] is True
    assert res_clean.repair_receipt["max_rounds"] == 1
    assert res_clean.repair_receipt["rounds_executed"] == 0

    # Case 2: max_repair_rounds=1 triggers when rev_exit != 0 even if payload lacks passed=False, then repairs to PASS
    rev_rcpt_file = repo / "reports" / "repaired_review_receipt.json"
    rev_rcpt_file.write_text('{"ok": true}', encoding="utf-8")
    rev_seq = iter(
        [
            (1, {"verdict": "CHANGES_REQUESTED", "passed": True, "findings_count": 1}, "", None),
            (0, {"verdict": "APPROVED", "passed": True, "receipt_path": str(rev_rcpt_file)}, "", None),
        ]
    )
    monkeypatch.setattr(scr, "evaluate_review", lambda **_kw: next(rev_seq))
    calls_fix: list[int] = []
    res_fix = execute_plan_via_solo(
        plan_path=str(plan_p),
        repo_root=str(repo),
        sandbox_mode="host",
        enforce_scope_guard=False,
        run_mutation=False,
        run_purple=False,
        strict_red=False,
        auto_review=True,
        max_repair_rounds=1,
        repair_callback=lambda r, _p: calls_fix.append(r) or True,
        phase_callbacks=cb,
    )
    assert res_fix.passed is True
    assert calls_fix == [1]
    assert str(rev_rcpt_file) in res_fix.receipt_paths
    assert res_fix.repair_receipt is not None
    assert res_fix.repair_receipt["rounds_executed"] == 1
    assert res_fix.repair_receipt["chosen_round_index"] == 1
    assert res_fix.repair_receipt["passed"] is True
    assert res_fix.repair_receipt["attempts"][0]["review_verdict"] == "APPROVED"
    assert res_fix.repair_receipt["attempts"][0]["findings_count"] == 0

    # Case 3: omitted 'passed' defaults to False initially AND during repair loop, and non-zero findings_count is kept
    rev_seq_false = iter(
        [
            (0, {"verdict": "CHANGES_REQUESTED", "findings_count": 2}, "", None),
            (0, {"verdict": None, "findings_count": 3}, "", None),
            (0, {"verdict": "APPROVED", "passed": True, "findings_count": 0}, "", None),
        ]
    )
    monkeypatch.setattr(scr, "evaluate_review", lambda **_kw: next(rev_seq_false))
    calls_fix2: list[int] = []
    res_fix2 = execute_plan_via_solo(
        plan_path=str(plan_p),
        repo_root=str(repo),
        sandbox_mode="host",
        enforce_scope_guard=False,
        run_mutation=False,
        run_purple=False,
        strict_red=False,
        auto_review=True,
        max_repair_rounds=2,
        repair_callback=lambda r, _p: calls_fix2.append(r) or True,
        phase_callbacks=cb,
    )
    assert res_fix2.passed is True
    assert calls_fix2 == [1, 2]
    assert res_fix2.repair_receipt is not None
    assert res_fix2.repair_receipt["attempts"][0]["findings_count"] == 3
    assert res_fix2.repair_receipt["attempts"][0]["review_verdict"] == "CHANGES_REQUESTED"
    assert res_fix2.repair_receipt["attempts"][1]["review_verdict"] == "APPROVED"
