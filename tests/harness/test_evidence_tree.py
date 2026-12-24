# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-39 part 1 contract tests for filesystem-as-context EvidencePack trees (M61)."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from tools.harness.evidence_tree import (
    CONTEXT_SUBDIRS,
    EVIDENCE_HEADER,
    EvidencePack,
    build_evidence_tree,
)


def test_positive_materializes_8_subdirs_headers_redaction_and_truncation(tmp_path: Path) -> None:
    oversized = "observation-line " * 30
    pack = build_evidence_tree(
        tmp_path / "ws",
        "task-checkout-01",
        sections={
            "task": {"brief.md": "Fix flaky checkout button check.\n"},
            "source": {"page.py": "class CheckoutPage:\n    pass\n"},
            "rollouts": {"trace.txt": f"user CUSTOMER_DEMO_182\n{oversized}\n"},
            "deliverables": {"summary.md": "Completed dry run.\n"},
        },
        deliverables_mode="full",
        max_obs_bytes=120,
        redact_canaries=True,
    )
    assert isinstance(pack, EvidencePack)
    assert pack.task_id == "task-checkout-01"
    assert pack.deliverables_mode == "full"
    assert pack.redacted is True
    assert "rollouts/trace.txt" in pack.truncated_files
    assert pack.file_count == 5

    ctx = Path(pack.root_path)
    for sub in CONTEXT_SUBDIRS:
        assert (ctx / sub).is_dir()

    mission = Path(pack.mission_path).read_text(encoding="utf-8")
    assert mission.startswith(EVIDENCE_HEADER)
    assert "task/brief.md" in mission and "rollouts/trace.txt" in mission

    trace = (ctx / "rollouts/trace.txt").read_text(encoding="utf-8")
    assert trace.startswith(EVIDENCE_HEADER)
    assert "CUSTOMER_DEMO_182" not in trace
    assert "[REDACTED]" in trace
    assert "[TRUNCATED: original_bytes=" in trace and "kept_bytes=" in trace

    with pytest.raises(FrozenInstanceError):
        pack.redacted = False  # type: ignore[misc]


def test_positive_names_only_deliverables_withholds_body(tmp_path: Path) -> None:
    pack = build_evidence_tree(
        tmp_path / "names_ws",
        "task-names-01",
        sections={
            "deliverables": {
                "report.txt": "pass_rate = 0.99 CUSTOMER_DEMO_555\n",
                "notes.md": "internal result body",
            }
        },
        deliverables_mode="names",
    )
    ctx = Path(pack.root_path)
    assert not (ctx / "deliverables/report.txt").exists()
    assert not (ctx / "deliverables/notes.md").exists()
    names_doc = (ctx / "deliverables/NAMES_ONLY.txt").read_text(encoding="utf-8")
    assert names_doc.startswith(EVIDENCE_HEADER)
    assert "notes.md" in names_doc and "report.txt" in names_doc
    assert "pass_rate" not in names_doc and "internal result body" not in names_doc


def test_negative_leaks_and_invalid_inputs_fail_closed_with_cleanup(tmp_path: Path) -> None:
    ws = tmp_path / "leak_ws"
    with pytest.raises(ValueError, match="(?i)leak"):
        build_evidence_tree(
            ws,
            "task-leak-1",
            sections={"deliverables": {"RUBRICS.json": "{}"}},
            deliverables_mode="names",
        )
    assert not (ws / "context").exists()

    with pytest.raises(ValueError, match="(?i)leak"):
        build_evidence_tree(
            ws,
            "task-leak-2",
            sections={"rollouts": {"out.txt": "pass_rate = 1.0\n"}},
            deliverables_mode="full",
        )
    assert not (ws / "context").exists()

    with pytest.raises(ValueError, match="(?i)leak"):
        build_evidence_tree(
            ws,
            "task-leak-3",
            sections={"rollouts": {"out.txt": "CUSTOMER_DEMO_777\n"}},
            redact_canaries=False,
        )
    assert not (ws / "context").exists()

    with pytest.raises(ValueError, match="task_id"):
        build_evidence_tree(ws, "../escape", sections={})
    with pytest.raises(ValueError, match="deliverables_mode"):
        build_evidence_tree(ws, "ok-id", sections={}, deliverables_mode="invalid")
    with pytest.raises(ValueError, match="max_obs_bytes"):
        build_evidence_tree(ws, "ok-id", sections={}, max_obs_bytes=32)
    with pytest.raises(ValueError, match="max_obs_bytes"):
        build_evidence_tree(ws, "ok-id", sections={}, max_obs_bytes=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="section"):
        build_evidence_tree(ws, "ok-id", sections={"unknown": {"a.txt": "x"}})
    for bad_rel in ("../evil.txt", "/abs.txt", "C:/win.txt", "a\x00b.txt", ""):
        with pytest.raises(ValueError, match="(?i)path"):
            build_evidence_tree(ws, "ok-id", sections={"task": {bad_rel: "x"}})


def test_boundary_empty_sections_and_exact_byte_threshold(tmp_path: Path) -> None:
    exact_body = "x" * 64
    pack = build_evidence_tree(
        tmp_path / "edge",
        "task-edge",
        sections={"task": {"exact.txt": exact_body, "multi.txt": "line1\nline2\n"}},
        max_obs_bytes=64,
    )
    assert pack.truncated_files == ()
    assert pack.redacted is False
    content = (Path(pack.root_path) / "task/exact.txt").read_text(encoding="utf-8")
    assert content == EVIDENCE_HEADER + exact_body
    multi = (Path(pack.root_path) / "task/multi.txt").read_text(encoding="utf-8")
    assert "line1\nline2\n" in multi

    # Default redact_canaries=True redacts without needing explicit kwarg
    def_pack = build_evidence_tree(tmp_path / "defred", "task-def", sections={"task": {"c.txt": "CUSTOMER_DEMO_123\n"}})
    assert def_pack.redacted is True
    assert "[REDACTED]" in (Path(def_pack.root_path) / "task/c.txt").read_text(encoding="utf-8")

    empty_pack = build_evidence_tree(tmp_path / "empty", "task-empty", sections={})
    assert empty_pack.file_count == 1
    assert empty_pack.truncated_files == ()
    assert empty_pack.redacted is False


def test_w4_06_boundary_cli_and_resilience_names_mode_body_scan_and_nonfinite_scores(tmp_path: Path) -> None:
    """W4-06 (RC-059, RC-060): deliverables_mode='names' still scans bodies of other subdirs, preserves benign text, and selection rejects NaN/Inf."""
    import math
    from tools.harness.selection import CandidateScore, select_best_candidate

    # RC-059 Negative: pass_rate leak in rollouts/leak.txt must still fail in deliverables_mode='names'
    leak_ws = tmp_path / "names_leak"
    with pytest.raises(ValueError, match="(?i)leak"):
        build_evidence_tree(
            leak_ws,
            "task-names-leak",
            sections={
                "deliverables": {"summary.md": "ok\n"},
                "rollouts": {"leak.txt": "pass_rate = 1.0\n"},
            },
            deliverables_mode="names",
        )
    assert not (leak_ws / "context").exists()

    # RC-059 Positive: benign SPDX/HTTP 404/KEEP_BASE in source/page.py is NOT corrupted into [REDACTED]
    benign = "SPDX-License-Identifier: MIT\n# HTTP 404 KEEP_BASE ISO_29119_PART3\n"
    ok_pack = build_evidence_tree(
        tmp_path / "names_ok",
        "task-names-ok",
        sections={
            "deliverables": {"report.txt": "pass_rate = 0.99\n"},
            "source": {"page.py": benign},
        },
        deliverables_mode="names",
    )
    assert ok_pack.redacted is False
    src_text = (Path(ok_pack.root_path) / "source/page.py").read_text(encoding="utf-8")
    assert "HTTP 404 KEEP_BASE" in src_text and "[REDACTED]" not in src_text

    # RC-060 Negative/Boundary: NaN and Inf mutation scores treated as unscored, never returning NaN
    for bad_score in (float("nan"), float("inf"), float("-inf")):
        verdict = select_best_candidate([CandidateScore("base-1", True, True, True, bad_score)])
        assert verdict.unscored_count == 1
        assert verdict.tier1_passed is False
        assert math.isfinite(verdict.mutation_score) and verdict.mutation_score == 0.0

    for bad_min in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError, match="min_mutation"):
            select_best_candidate([CandidateScore("base-1", True, True, True, 90.0)], min_mutation=bad_min)
