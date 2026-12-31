# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Verify offline history compression and the additive submit review."""

import importlib
import json
from pathlib import Path
from tests.helpers.cli_harness import run_cli_inprocess
import sys

import pytest

from tools.orchestration.swe_qa_aci import SweQaAci


MODULE = "tools.context.history_processor_pipeline"
TEST_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def pipeline():
    """Locate the product module without turning a missing feature into a collection error."""
    assert importlib.util.find_spec(MODULE) is not None, "History compression module is unavailable"
    return importlib.import_module(MODULE)


def test_history_compression_and_submit_review(pipeline, tmp_path):
    """Positive compression preserves the active window, task, and recent traceback."""
    history = [
        {"role": "system", "content": "Keep DEBUG: task exactly"},
        {"role": "tool", "content": "old A\n" * 20, "file": "src/a.py", "kind": "window"},
        {"role": "tool", "content": "old B\n" * 20, "file": "src/b.py", "kind": "window"},
        {"role": "assistant", "content": "Inspect new windows"},
        {"role": "tool", "content": "long output\n" * 30},
        {"role": "tool", "content": "DEBUG: chatter\n\x1b[31mUseful\x1b[0m", "file": "src/a.py", "kind": "edit"},
        {"role": "assistant", "content": "Compare the two files"},
        {"role": "tool", "content": "latest B", "file": "src/b.py", "kind": "window"},
        {"role": "tool", "content": "Traceback: active error"},
        {"role": "assistant", "content": "Review the proposed patch"},
    ]
    aci = SweQaAci(repo_root=str(tmp_path))
    processed, receipt = aci.compress_history(history, keep_last=2, cache_breakpoints=2)
    assert receipt.original_turns == receipt.processed_turns == 10
    assert receipt.closed_windows_elided == 2
    assert receipt.elided_observations == 2
    assert receipt.cache_breakpoints_placed == 2
    assert 0 < receipt.estimated_tokens_after < receipt.estimated_tokens_before
    assert processed[0] == history[0]
    assert processed[9] == history[9]
    assert processed[1]["content"] == "Outdated file window: (20 lines omitted)"
    assert processed[2]["content"] == "Outdated file window: (20 lines omitted)"
    assert processed[4]["content"] == "Old environment output: (30 lines omitted)"
    assert processed[5]["content"] == "Old environment output: (1 lines omitted)"
    assert processed[7]["cache_control"] == processed[8]["cache_control"] == {"type": "ephemeral"}
    assert processed[8]["content"] == history[8]["content"]
    assert history[1]["content"] == "old A\n" * 20
    assert "cache_control" not in history[8]

    patch = {"src/b.py": "value = 5\n", "src/a.py": "value = (1 + 1)\n"}
    approved = aci.review_on_submit(patch, allowed_paths=["src/a.py", "src/b.py"])
    assert approved.approved and approved.syntax_valid and approved.clean_pom_valid
    assert approved.files_changed == ("src/a.py", "src/b.py")
    assert approved.blocking_reasons == ()
    assert not (tmp_path / "src").exists()


def test_negative_review_rejects_invalid_syntax_pom_scope_and_bom(tmp_path):
    aci = SweQaAci(repo_root=str(tmp_path))
    receipt = aci.review_on_submit({
        "bad.py": "def incomplete(:\n",
        "tests/test_ui.py": "page.locator(" + repr("x" + "path=" + "/" * 2 + "button") + ")",
        "../out.py": "x = 1",
        "bom.py": "\ufeffx = 1",
        "bad.json": '{"foo":',
        "denied.py": "x = 2",
    }, allowed_paths=["bad.py", "tests/test_ui.py", "../out.py", "bom.py", "bad.json"])
    assert not receipt.approved
    assert not receipt.syntax_valid and not receipt.clean_pom_valid
    assert len(receipt.blocking_reasons) == 6
    assert all(any(label in reason for reason in receipt.blocking_reasons) for label in (
        "bad.py", "test_ui.py", "out.py", "bom.py", "bad.json", "denied.py",
    ))


def test_negative_review_rejects_symlink_escape_and_git_metadata(tmp_path, linked_path):
    root = tmp_path / "repo"
    root.mkdir()
    linked_path(tmp_path, root / "outside")
    receipt = SweQaAci(repo_root=str(root)).review_on_submit({
        "outside/escape.py": "x = 1",
        ".git/config": "x = 2",
    })
    assert not receipt.approved
    assert len(receipt.blocking_reasons) == 2


def test_boundary_empty_single_turn_and_stale_breakpoints(pipeline, tmp_path):
    engine = pipeline.HistoryProcessorPipeline(keep_last=0, cache_breakpoints=0)
    assert engine.process([]) == ([], pipeline.HistoryCompressionReceiptDTO(0, 0, 0, 0, 0, 0, 0))
    system = {"role": "system", "content": "", "cache_control": {"type": "ephemeral"}}
    processed, receipt = engine.process([system])
    assert processed == [{"role": "system", "content": ""}]
    assert receipt.processed_turns == 1 and receipt.cache_breakpoints_placed == 0
    assert receipt.estimated_tokens_before == receipt.estimated_tokens_after == 0
    assert "cache_control" in system

    current = {"role": "tool", "content": "Traceback: keep it"}
    processed, receipt = engine.process([system, current])
    assert processed[-1] == current
    assert receipt.elided_observations == 0
    assert SweQaAci(repo_root=str(tmp_path)).review_on_submit({}).approved


@pytest.mark.parametrize("pattern", ["[", "^(a+)+$", r"^.*x$", "^x|y", "^x.*.*"])
def test_negative_noise_pattern_fails_explicitly(pipeline, pattern):
    with pytest.raises(ValueError, match="noise pattern"):
        pipeline.RegexNoiseFilterProcessor((pattern,))


def test_positive_noise_filter_bounds_lines_and_keeps_non_observations(pipeline):
    filtered = pipeline.RegexNoiseFilterProcessor((r"^TRACE: .*$",)).process([
        {"role": "system", "content": "TRACE: task"},
        {"role": "assistant", "content": "TRACE: explanation"},
        {"role": "tool", "content": "TRACE: discard\n\x1b[31mImportant\x1b[0m\nTRACE: " + "x" * 4097},
        {"role": "tool", "content": "TRACE: recent"},
    ], protected={0, 3})
    assert filtered[0]["content"] == "TRACE: task"
    assert filtered[1]["content"] == "TRACE: explanation"
    assert filtered[2]["content"] == "Important\nTRACE: " + "x" * 4097
    assert filtered[3]["content"] == "TRACE: recent"


def test_positive_trajectory_preselection_and_tie_order(pipeline):
    choice = pipeline.TrajectoryChooser().choose([0.8, 0.9, 0.8, 0.2], [0.4, 0.3, 0.4, 1.0], top_k=3)
    assert choice.chosen_index == 0
    assert choice.preselected_indices == (1, 0, 2)
    assert choice.scores == (0.4, 0.3, 0.4, 1.0)
    assert choice.rationale
    assert pipeline.TrajectoryChooser().choose([0.2, 0.7], [0.9, 0.3], top_k=1).chosen_index == 1
    for screening, final, top_k in (([], [], 1), ([0.2], [0.4, 0.7], 1), ([float("nan")], [0.4], 1), ([0.5], [0.5], 0)):
        with pytest.raises(ValueError):
            pipeline.TrajectoryChooser().choose(screening, final, top_k=top_k)


def test_cli_json_history_and_invalid_payload():
    command = [sys.executable, "-m", MODULE, "--json"]
    input_history = [{"role": "system", "content": "Task"}, {"role": "tool", "content": "Latest output"}]
    result = run_cli_inprocess(
        command, cwd=TEST_ROOT, input=json.dumps(input_history), capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["history"][0] == input_history[0]
    assert payload["history"][1]["content"] == "Latest output"
    assert payload["receipt"]["processed_turns"] == 2
    invalid = run_cli_inprocess(
        command, cwd=TEST_ROOT, input='[{"role": "tool", "content": null}]', capture_output=True, text=True, check=False,
    )
    assert invalid.returncode == 2
    assert json.loads(invalid.stdout)["error"]


def test_negative_receipts_and_optional_history_fields_are_enforced(pipeline):
    from dataclasses import FrozenInstanceError

    assert pipeline.HistoryTurn.__required_keys__ == {"role", "content"}
    assert {"file", "cache_control"} <= pipeline.HistoryTurn.__optional_keys__
    receipts = (
        (pipeline.HistoryCompressionReceiptDTO(0, 0, 0, 0, 0, 0, 0), "original_turns", 1),
        (pipeline.TrajectoryChoiceDTO(0, (0,), (1.0,), "Best"), "chosen_index", 1),
        (pipeline.SubmitReviewReceiptDTO(True, (), True, True), "approved", False),
    )
    for receipt, field, replacement in receipts:
        with pytest.raises(FrozenInstanceError):
            setattr(receipt, field, replacement)


def test_boundary_protected_and_non_window_turns(pipeline):
    system = {"role": "system", "message_type": "observation", "content": "Keep system observation"}
    demo = {"role": "tool", "is_demo": True, "content": "Keep demonstration"}
    window = {"role": "tool", "kind": "window", "file": "a.py", "content": "Real window"}
    records = [
        {"role": "user", "content": "Task"},
        system,
        demo,
        window,
        {"role": "assistant", "kind": "edit", "file": "a.py", "content": "Mention without tool action"},
        {"role": "tool", "kind": "read", "file": "a.py", "content": "Unrelated observation"},
        {"role": "tool", "kind": "edit", "content": "Edit with no file"},
        {"role": "tool", "kind": "window", "content": "Window with no file"},
        {"role": "tool", "content": "Active error"},
    ]
    processed, receipt = pipeline.HistoryProcessorPipeline(keep_last=1, cache_breakpoints=0).process(records)
    assert processed[1:3] == [system, demo]
    assert receipt.closed_windows_elided == 0
    assert pipeline.ClosedWindowElisionProcessor().process(records, {0}) == (records, set())


def test_negative_invalid_submit_path_and_json_have_independent_errors(tmp_path):
    aci = SweQaAci(repo_root=str(tmp_path))
    path_receipt = aci.review_on_submit({"invalid\0.py": "x = 1"})
    assert not path_receipt.approved
    assert len(path_receipt.blocking_reasons) == 1
    assert "invalid submit path" in path_receipt.blocking_reasons[0]
    json_receipt = aci.review_on_submit({"config.json": '{"key":'})
    assert not json_receipt.approved
    assert not json_receipt.syntax_valid
    assert json_receipt.clean_pom_valid
    content_receipt = aci.review_on_submit({"invalid.md": "\ud800", "null.py": None})
    assert not content_receipt.approved
    assert len(content_receipt.blocking_reasons) == 2


def test_positive_anchor_and_trailing_estimate(pipeline):
    messages = [
        {"role": "assistant", "content": "prior", "usage": {"total_tokens": 35}},
        {"role": "user", "content": "a" * 80},
        {"role": "assistant", "content": "ok", "usage": {"input_tokens": 50, "output_tokens": 3}},
        {"role": "user", "content": "12345"},
        {"role": "assistant", "content": "abcd", "reasoning": "r" * 16},
    ]
    estimate = pipeline.estimate_usage_anchored_tokens(messages, keep_recent_tokens=3)
    assert (estimate.anchor_index, estimate.anchor_tokens, estimate.trailing_tokens) == (2, 53, 3)
    assert (estimate.total_tokens, estimate.cut_index) == (56, 3)
    assert pipeline.estimate_usage_anchored_tokens(messages, include_reasoning_floor=True).trailing_tokens == 7


@pytest.mark.parametrize("bad", [
    {"stop_reason": "error"}, {"stopReason": "aborted"}, {"usage": {"total_tokens": 0}},
    {"usage": {"total_tokens": -1}}, {"usage": {"total_tokens": True}},
    {"usage": {"total_tokens": "10"}}, {"role": "tool"},
])
def test_negative_invalid_anchor_skipped(pipeline, bad):
    turns = [{"role": "assistant", "usage": {"total_tokens": 4}},
             {"role": "assistant", "usage": {"total_tokens": 99}, "content": "tail", **bad}]
    estimate = pipeline.estimate_usage_anchored_tokens(turns)
    assert (estimate.anchor_index, estimate.total_tokens) == (0, 5)


def test_boundary_compaction_marker_resets_history(pipeline):
    empty = pipeline.estimate_usage_anchored_tokens([])
    assert (empty.total_tokens, empty.anchor_index, empty.cut_index) == (0, None, 0)
    turns = [{"role": "assistant", "usage": {"total_tokens": 40}},
             {"role": "compaction", "content": "summary!"},
             {"role": "user", "content": "last"}]
    estimate = pipeline.estimate_usage_anchored_tokens(turns)
    assert (estimate.anchor_index, estimate.anchor_tokens, estimate.trailing_tokens) == (None, 0, 3)
    assert estimate.cut_index == 1
    assert pipeline.select_compaction_cut_index(turns, 1) == 2


def test_resilience_cut_keeps_tool_exchange_and_disk_integrity(pipeline, tmp_path):
    from tools.hub.task_memory_manager import TaskMemoryManager

    turns = [{"role": "user", "content": "old turn"}, {"role": "user", "content": "new"},
             {"role": "assistant", "content": "call"}, {"role": "tool", "content": "ok"}]
    assert pipeline.select_compaction_cut_index(turns, 1) == 1
    manager = TaskMemoryManager(str(tmp_path))
    result = manager.check_anchored_compaction_trigger(turns, threshold=5)
    assert result["current_tokens"] == 5 and result["compaction_recommended"]
    assert result["can_prune"] == manager.check_compaction_trigger(5, 5)["can_prune"]


@pytest.mark.parametrize(("usage", "tokens"), [
    ({"input_tokens": 1}, 1), ({"output_tokens": 2}, 2),
    ({"input_tokens": -1, "output_tokens": 3}, 0), ({"input_tokens": False}, 0),
    ({"total_tokens": 1}, 1),
])
def test_boundary_partial_provider_token_counters(pipeline, usage, tokens):
    turns = [{"role": "assistant", "usage": usage, "content": ""}]
    estimate = pipeline.estimate_usage_anchored_tokens(turns)
    assert estimate.anchor_tokens == tokens
    assert estimate.anchor_index == (0 if tokens else None)


def test_m6_positive_integer_compaction_score_mmr_and_read_diff(pipeline, tmp_path):
    """Positive: integer decay score, MMR recall diversity, and SHA-256 read_diff + prepare_for_edit."""
    from dataclasses import FrozenInstanceError
    import tools.context.symbol_code_editor as sce

    for sym in ("CompactionRecallResultDTO", "score_compaction_candidate", "pick_mmr_recall_units"):
        assert hasattr(pipeline, sym), f"{sym} missing"
    dto = pipeline.CompactionRecallResultDTO((), (), 0)
    assert dto.diff_hunks_summary == ""
    with pytest.raises(FrozenInstanceError):
        dto.bytes_used = 10  # type: ignore[misc]

    # Pure-integer scoring: toolerr > decision > prompt > edit > index at same age & repeat
    s_err = pipeline.score_compaction_candidate("toolerr", 10, 10, 1)
    s_dec = pipeline.score_compaction_candidate("decision", 10, 10, 1)
    s_prm = pipeline.score_compaction_candidate("prompt", 10, 10, 1)
    s_edt = pipeline.score_compaction_candidate("edit", 10, 10, 1)
    s_idx = pipeline.score_compaction_candidate("index", 10, 10, 1)
    assert type(s_err) is int
    assert s_err == 500
    assert s_err > s_dec > s_prm > s_edt > s_idx > 0
    # Older items decay; higher repeat count boosts by 1 + floor(log2(repeat))
    assert pipeline.score_compaction_candidate("toolerr", 20, 10, 1) == 465
    assert pipeline.score_compaction_candidate("toolerr", 10, 10, 4) == s_err * 3
    assert pipeline.score_compaction_candidate("toolerr", 10, 10, 3) == s_err * 2
    assert pipeline.score_compaction_candidate("toolerr", 10, 10, 2) == s_err * 2
    assert pipeline.score_compaction_candidate("toolerr", 10, 10, 0) == s_err
    assert pipeline.score_compaction_candidate("toolerr", 5, 10, 1) == s_err  # negative age clamps to 0

    # MMR picks diverse second unit over near-duplicate
    units = [
        ("u1", "auth token refresh flow", 10.0),
        ("u2", "auth token refresh flow", 9.5),
        ("u3", "database migration rollback steps", 8.0),
    ]
    picked = pipeline.pick_mmr_recall_units("auth database", units, budget_bytes=100, lam=0.7)
    assert picked[0] == "u1"
    assert picked[1] == "u3"
    assert pipeline.pick_mmr_recall_units("", [("a", "x", 5.0)], 1) == ("a",)
    assert pipeline.pick_mmr_recall_units("q", [("exact", "abcd", 5.0)], 4) == ("exact",)
    assert pipeline._jaccard_overlap(set(), set()) == 0.0

    # SymbolCodeEditor read_diff & prepare_for_edit
    target = tmp_path / "svc.py"
    original = "def alpha():\n    return 1\n\ndef beta():\n    return 2\n"
    target.write_text(original, encoding="utf-8")
    editor = sce.SymbolCodeEditor(repo_root=str(tmp_path))
    assert hasattr(editor, "record_read_baseline"), "record_read_baseline missing"
    assert hasattr(editor, "read_diff"), "read_diff missing"
    assert hasattr(editor, "prepare_for_edit"), "prepare_for_edit missing"

    digest = editor.record_read_baseline("svc.py", original)
    assert len(digest) == 64
    same = editor.read_diff("svc.py")
    assert same["changed"] is False
    assert "NO CHANGES" in same["diff"]

    target.write_text("def alpha():\n    return 99\n\ndef beta():\n    return 2\n", encoding="utf-8")
    diff_res = editor.read_diff("svc.py", context_lines=1)
    assert diff_res["changed"] is True
    assert "-    return 1" in diff_res["diff"]
    assert "+    return 99" in diff_res["diff"]
    # Second call sees updated baseline -> NO CHANGES
    assert editor.read_diff("svc.py")["changed"] is False

    prep = editor.prepare_for_edit("svc.py", "alpha", context_lines=1)
    assert prep["prepared"] is True
    assert prep["file_path"] == "svc.py"
    assert prep["snippet"] == "def alpha():\n    return 99\n"
    assert editor.prepare_for_edit("svc.py", "beta", context_lines=0)["snippet"] == "def beta():\n    return 2"
    assert editor.prepare_for_edit("svc.py", "alpha", context_lines=0)["snippet"] == "def alpha():\n    return 99"
    assert "svc.py" in editor.prepared_files


def test_m6_negative_and_boundary_compaction_mmr_and_diff(pipeline, tmp_path):
    """Negative & Boundary: unknown section raises, tight budget skips oversized unit, missing baseline reported."""
    import tools.context.symbol_code_editor as sce

    with pytest.raises(ValueError):
        pipeline.score_compaction_candidate("unknown_section", 5, 5, 1)

    # Empty / below min_score / budget too small
    assert pipeline.pick_mmr_recall_units("q", [], 100) == ()
    assert pipeline.pick_mmr_recall_units("q", [("u1", "text", 0.01)], 100, min_score=0.5) == ()
    assert pipeline.pick_mmr_recall_units("q", [("big", "x" * 200, 5.0), ("sm", "ok", 2.0)], 10) == ("sm",)

    # Missing baseline & missing symbol in SymbolCodeEditor
    target = tmp_path / "m.py"
    target.write_text("def only():\n    return 0\n", encoding="utf-8")
    editor = sce.SymbolCodeEditor(repo_root=str(tmp_path))
    no_base = editor.read_diff("m.py")
    assert no_base["changed"] is False
    assert "No previous read" in no_base["diff"]
    missing_sym = editor.prepare_for_edit("m.py", "ghost")
    assert missing_sym["prepared"] is False
    assert missing_sym["file_path"] == "m.py"
    assert missing_sym["snippet"] == ""


def test_m6_resilience_age_clamp_and_zero_budget(pipeline):
    """CLI/Resilience: age > 127 clamps cleanly and zero byte budget returns empty tuple."""
    s_126 = pipeline.score_compaction_candidate("decision", 126, 0, 1)
    s_127 = pipeline.score_compaction_candidate("decision", 127, 0, 1)
    s_999 = pipeline.score_compaction_candidate("decision", 999, 0, 1)
    assert s_127 == 44
    assert s_127 < s_126
    assert s_127 == s_999
    assert pipeline.pick_mmr_recall_units("q", [("u1", "a", 5.0)], 0) == ()
    assert pipeline.pick_mmr_recall_units("q", [("u1", "a", 5.0)], -1) == ()
