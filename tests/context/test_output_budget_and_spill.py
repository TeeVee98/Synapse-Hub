# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-scenario TDD suite for M1: Water-Fill UTF-8 Output Budget & Hardened Spill Offloader."""

from __future__ import annotations

import dataclasses
import json
import os
import stat
from tests.helpers.cli_harness import run_cli_inprocess
import sys
import time
from pathlib import Path

import pytest

from tools.context.output_budget import (
    DEFAULT_INLINE_MAX_BYTES,
    BudgetFitResultDTO,
    compute_water_fill_budgets,
    fit_sections_to_utf8_budget,
    fold_green_build_lines,
    normalize_terminal_output,
    strip_benign_zero_counts,
    truncate_head_tail_utf8_bytes,
    truncate_utf8_bytes,
)
from tools.context.output_offloader import (
    SPILL_MAX_FILE_BYTES,
    SPILL_MAX_FILES,
    OutputOffloader,
    SpillReservationDTO,
    reserve_secure_spill,
    rotate_spill_files,
)


# ---------------------------------------------------------------------------
# 1. POSITIVE (Happy Path)
# ---------------------------------------------------------------------------


def test_m1_positive_water_fill_donates_unused_slack() -> None:
    budgets = compute_water_fill_budgets([200, 200, 14_000], 8_800)
    assert budgets == [200, 200, 8_400]
    assert sum(budgets) == 8_800


def test_m1_positive_fit_sections_cjk_ansi_and_green_folding() -> None:
    short_a = "Header: build summary OK"
    short_b = "Meta: 0 errors, 0 warnings"
    green_block = "\n".join(
        [
            "vite v5.2.0 building for production...",
            "transforming...",
            "✓ 120 modules transformed.",
            "rendering chunks...",
            "dist/app.js 12.4 kB | gzip: 4.1 kB",
            "✓ built in 1.24s",
            "tests/test_alpha.py PASSED [ 25%]",
            "tests/test_beta.py PASSED [ 50%]",
            "tests/test_gamma.py PASSED [ 75%]",
            "tests/test_delta.py PASSED [100%]",
        ]
    )
    noisy_tail = "\n".join(
        [
            "\x1b[31mFAIL\x1b[0m src/auth.py:42 AssertionError: token expired",
            "Loading...\r\x1b[2KFinal root cause: 漢字テスト_" + ("あ" * 4_500),
            "Summary: 1 failed, 4 passed",
        ]
    )
    large_section = f"{green_block}\n{noisy_tail}"

    res = fit_sections_to_utf8_budget(
        [short_a, short_b, large_section],
        max_bytes=DEFAULT_INLINE_MAX_BYTES,
        truncate_mode="head-tail",
    )
    assert isinstance(res, BudgetFitResultDTO)
    assert res.byte_length == len(res.text.encode("utf-8"))
    assert res.byte_length <= DEFAULT_INLINE_MAX_BYTES
    assert res.truncated is True
    assert res.collapsed_green_lines >= 4
    assert short_a in res.text
    assert short_b in res.text
    assert "\x1b[" not in res.text
    assert "Summary: 1 failed, 4 passed" in res.text
    assert "AssertionError: token expired" in res.text


def test_m1_positive_normalize_terminal_output_strips_ansi_and_spinner_cr() -> None:
    raw = "step 1\rstep 2\r\x1b[2K\x1b[32mDONE\x1b[0m\nspinner\x1b[2K\nreal line"
    cleaned = normalize_terminal_output(raw)
    assert cleaned == "DONE\nreal line"
    assert normalize_terminal_output("prefix\r\x1b[Kreplaced") == "replaced"
    assert normalize_terminal_output("\x1b[Konly_first\r") == "only_first"
    assert normalize_terminal_output("keep_me\r") == "keep_me"


def test_m1_positive_budget_dto_is_frozen_and_danger_vs_neutral_folding() -> None:
    dto = BudgetFitResultDTO(text="ok", byte_length=2, truncated=False, collapsed_green_lines=0)
    with pytest.raises(dataclasses.FrozenInstanceError):
        dto.truncated = True  # type: ignore[misc]

    # Empty lines and failure cross-marks must not be folded as green pass lines;
    # neutral non-danger lines inside tail must keep the 15-line protected tail intact.
    neutral_tail = [f"tests/test_{i}.py PASSED [ 50%]" for i in range(6)] + [
        "neutral informational line",
        "",
        "✖ src/fail.spec.ts",
    ]
    folded_err, collapsed_err = fold_green_build_lines(neutral_tail)
    assert collapsed_err == 6
    assert "✖ src/fail.spec.ts" in folded_err
    assert "neutral informational line" in folded_err

    only_neutral = [f"tests/test_{i}.py PASSED [ 50%]" for i in range(6)] + ["neutral line"] * 6
    folded_n, collapsed_n = fold_green_build_lines(only_neutral)
    assert collapsed_n == 0
    assert len(folded_n) == 12

    cross_only = ["✖ test_a.py PASSED"] * 20
    folded_x, collapsed_x = fold_green_build_lines(cross_only)
    assert collapsed_x == 0
    assert len(folded_x) == 20

    blank_only = [""] * 20
    folded_b, collapsed_b = fold_green_build_lines(blank_only)
    assert collapsed_b == 0
    assert len(folded_b) == 20


def test_m1_positive_benign_zero_count_stripping_preserves_worker_zero() -> None:
    assert "error" not in strip_benign_zero_counts("Completed with 0 errors and warnings: 0").lower()
    preserved = strip_benign_zero_counts("Worker 0 failed with exit code 1")
    assert "0 failed" in preserved.lower()


def test_m1_positive_secure_spill_permissions_and_commit(tmp_path: Path) -> None:
    spill_dir = tmp_path / "spills"
    raw_content = "ERROR line\n" * 500
    reservation = reserve_secure_spill(
        tool_name="run_checks",
        raw_content=raw_content,
        available_body_bytes=6_000,
        total_max_bytes=DEFAULT_INLINE_MAX_BYTES,
        spill_dir=str(spill_dir),
    )
    assert isinstance(reservation, SpillReservationDTO)
    assert reservation.footer_bytes > 0
    assert reservation.capped is False

    footer = reservation.commit()
    assert footer is not None
    assert "Full output saved:" in footer
    written = Path(reservation.candidate_path)
    assert written.is_file()
    assert written.read_text(encoding="utf-8") == raw_content
    if os.name != "nt":
        assert stat.S_IMODE(os.lstat(spill_dir).st_mode) == 0o700
        assert stat.S_IMODE(os.lstat(written).st_mode) == 0o600


def test_m1_positive_offloader_integrates_hardened_spill_and_rotation(tmp_path: Path) -> None:
    offloader = OutputOffloader(
        storage_dir=str(tmp_path / "offload"),
        threshold_bytes=256,
        max_files=5,
        ttl_seconds=3600,
    )
    paths = []
    base_ts = 1_700_000_000.0
    for idx in range(7):
        offloaded, summary, ref = offloader.process_output(
            raw_output=f"FAIL case {idx}\n" + ("x" * 600),
            source_command="pytest_run",
        )
        assert offloaded is True
        assert ref is not None
        assert "OFFLOADED_OUTPUT" in summary
        written_path = Path(ref.file_path)
        os.utime(written_path, (base_ts + idx, base_ts + idx))
        paths.append(written_path)

    remaining = sorted(p.name for p in (tmp_path / "offload").glob("offload_*.log"))
    assert len(remaining) <= 5
    assert paths[-1].is_file()


# ---------------------------------------------------------------------------
# 2. NEGATIVE (Error Handling & Security Rejection)
# ---------------------------------------------------------------------------


def test_m1_negative_symlink_spill_dir_rejected_fail_open(tmp_path: Path) -> None:
    if os.name == "nt":
        pytest.skip("POSIX symlink permissions semantics")
    real_target = tmp_path / "outside"
    real_target.mkdir()
    symlink_dir = tmp_path / "spills_link"
    symlink_dir.symlink_to(real_target)

    res = reserve_secure_spill(
        tool_name="batch_search",
        raw_content="match\n" * 400,
        available_body_bytes=6_000,
        total_max_bytes=DEFAULT_INLINE_MAX_BYTES,
        spill_dir=str(symlink_dir),
    )
    assert res is not None
    assert res.commit() is None
    assert list(real_target.iterdir()) == []


def test_m1_negative_kill_switch_and_double_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_SPILL", "0")
    disabled = reserve_secure_spill(
        tool_name="run_checks",
        raw_content="x" * 2000,
        available_body_bytes=6_000,
        total_max_bytes=DEFAULT_INLINE_MAX_BYTES,
        spill_dir=str(tmp_path / "disabled"),
    )
    assert disabled is None

    monkeypatch.setenv("SYNAPSE_SPILL", "1")
    res = reserve_secure_spill(
        tool_name="run_checks",
        raw_content="x" * 2000,
        available_body_bytes=6_000,
        total_max_bytes=DEFAULT_INLINE_MAX_BYTES,
        spill_dir=str(tmp_path / "once"),
    )
    assert res is not None
    assert res.commit() is not None
    assert res.commit() is None  # second commit must fail closed


def test_m1_negative_unsafe_control_chars_in_spill_dir() -> None:
    res = reserve_secure_spill(
        tool_name="run_checks",
        raw_content="x" * 1000,
        available_body_bytes=6_000,
        total_max_bytes=DEFAULT_INLINE_MAX_BYTES,
        spill_dir="/tmp/bad\npath",
    )
    assert res is None


# ---------------------------------------------------------------------------
# 3. BOUNDARY (Empty, Tiny, Exact Byte Cap, 2 MiB Cap, Rotation TTL)
# ---------------------------------------------------------------------------


def test_m1_boundary_empty_and_zero_budgets() -> None:
    assert compute_water_fill_budgets([], 8_800) == []
    assert compute_water_fill_budgets([10, 20], 0) == [0, 0]
    assert truncate_utf8_bytes("hello", 0) == ""
    assert truncate_head_tail_utf8_bytes("hello", 0) == ""
    res = fit_sections_to_utf8_budget([], max_bytes=8_800)
    assert res.text == ""
    assert res.byte_length == 0
    assert res.truncated is False


def test_m1_boundary_multibyte_utf8_exact_cap() -> None:
    emoji_text = "🚀🔥漢字" * 500
    for limit in (3, 10, 48, 120, 500, DEFAULT_INLINE_MAX_BYTES):
        head_out = truncate_utf8_bytes(emoji_text, limit)
        assert len(head_out.encode("utf-8")) <= limit
        head_out.encode("utf-8").decode("utf-8")

        ht_out = truncate_head_tail_utf8_bytes(emoji_text, limit)
        assert len(ht_out.encode("utf-8")) <= limit
        ht_out.encode("utf-8").decode("utf-8")


def test_m1_boundary_spill_2mib_cap_and_fifo_ttl_rotation(tmp_path: Path) -> None:
    spill_dir = tmp_path / "rot"
    oversized = "A" * (SPILL_MAX_FILE_BYTES + 10_000)
    res = reserve_secure_spill(
        tool_name="apply_edits",
        raw_content=oversized,
        available_body_bytes=6_000,
        total_max_bytes=DEFAULT_INLINE_MAX_BYTES,
        spill_dir=str(spill_dir),
    )
    assert res is not None
    assert res.capped is True
    assert res.payload_bytes <= SPILL_MAX_FILE_BYTES
    footer = res.commit()
    assert footer is not None

    # Create 25 synthetic spill files + 1 expired file + 1 unrelated file
    now_s = time.time()
    unrelated = spill_dir / "keep_me.txt"
    unrelated.write_text("do not delete", encoding="utf-8")
    for i in range(25):
        f = spill_dir / f"spill-{1_700_000_000_000 + i}-run_checks-{i:012x}.txt"
        f.write_text(f"log {i}", encoding="utf-8")
        mtime = now_s - (100_000 if i == 0 else (25 - i))
        os.utime(f, (mtime, mtime))

    keep_name = Path(res.candidate_path).name
    rotate_spill_files(str(spill_dir), keep_file_name=keep_name, now_s=now_s, max_files=SPILL_MAX_FILES)
    spill_files = [p.name for p in spill_dir.iterdir() if p.name.startswith("spill-")]
    assert len(spill_files) <= SPILL_MAX_FILES
    assert keep_name in spill_files
    assert unrelated.is_file()


def test_m1_boundary_fold_green_protects_final_15_lines() -> None:
    lines = [f"tests/test_{i}.py PASSED [ 50%]" for i in range(18)]
    folded, collapsed = fold_green_build_lines(lines)
    # Only the first 3 lines are outside the 15-line protected tail (< MIN_FOLD_RUN_LINES=4)
    assert collapsed == 0
    assert len(folded) == 18

    lines_20 = [f"tests/test_{i}.py PASSED [ 50%]" for i in range(20)]
    folded2, collapsed2 = fold_green_build_lines(lines_20)
    assert collapsed2 == 5
    assert any("collapsed 5 build/pass lines" in ln for ln in folded2)


# ---------------------------------------------------------------------------
# 4. RESILIENCE / CLI CONTRACT
# ---------------------------------------------------------------------------


def test_m1_cli_contract_json_output_respects_max_bytes() -> None:
    payload = "INFO step\n" * 100 + "ERROR: boom at line 99\n" + ("中" * 500)
    proc = run_cli_inprocess(
        [sys.executable, "tools/context/output_budget.py", "--max-bytes", "360", "--json"],
        input=payload,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["byte_length"] <= 360
    assert data["truncated"] is True
    assert len(data["text"].encode("utf-8")) == data["byte_length"]
