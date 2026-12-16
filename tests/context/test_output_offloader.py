# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
# -*- coding: utf-8 -*-
"""Unit tests for OutputOffloader (tests/context/test_output_offloader.py).

Verifies threshold boundary, atomic offloading, context summary integrity,
and edge cases.

Author: Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
License: MIT
"""

from dataclasses import FrozenInstanceError
import json
import os
import shutil
from tests.helpers.cli_harness import run_cli_inprocess
import sys
import tempfile
import pytest

from tools.context.content_store import ContentStore
from tools.context.output_offloader import OutputOffloader, OffloadedArtifactRef
from tools.context.token_telemetry import ContextSavingReceiptDTO, TokenTelemetryStore


@pytest.fixture
def temp_offload_dir():
    temp_dir = tempfile.mkdtemp(prefix="test_offload_")
    yield temp_dir
    shutil.rmtree(temp_dir, ignore_errors=True)


def test_small_output_not_offloaded(temp_offload_dir):
    offloader = OutputOffloader(storage_dir=temp_offload_dir, threshold_bytes=1024)
    small_text = "PASSED: test_login_flow (100ms)"

    was_offloaded, summary, ref = offloader.process_output(small_text, source_command="pytest")

    assert was_offloaded is False
    assert summary == small_text
    assert ref is None
    # Storage dir should be empty
    assert len(os.listdir(temp_offload_dir)) == 0


def test_large_output_offloaded_atomically(temp_offload_dir):
    threshold = 500
    offloader = OutputOffloader(storage_dir=temp_offload_dir, threshold_bytes=threshold)

    # Generate 50 lines of output (> 2KB)
    lines = [f"Line {i:03d}: verbose trace log output payload..." for i in range(50)]
    large_text = "\n".join(lines)

    was_offloaded, summary, ref = offloader.process_output(large_text, source_command="jmeter_run")

    assert was_offloaded is True
    assert isinstance(ref, OffloadedArtifactRef)
    assert os.path.isfile(ref.file_path)
    assert ref.total_lines == 50
    assert ref.total_bytes == len(large_text.encode("utf-8"))

    # Verify file content on disk is identical to original
    with open(ref.file_path, "r", encoding="utf-8") as f:
        saved_content = f.read()
    assert saved_content == large_text

    # Verify summary structure
    assert "[OFFLOADED_OUTPUT" in summary
    assert "Line 000" in summary  # head excerpt
    assert "Line 049" in summary  # tail excerpt
    assert "--- Use context_slicer or read_file on file_path to inspect full details ---" in summary
    assert ref.head_excerpt == "\n".join(lines[:5])
    assert ref.tail_excerpt == "\n".join(lines[-5:])


def test_boundary_empty_string(temp_offload_dir):
    offloader = OutputOffloader(storage_dir=temp_offload_dir, threshold_bytes=500)
    was_offloaded, summary, ref = offloader.process_output("", source_command="test")
    assert was_offloaded is False
    assert summary == ""
    assert ref is None


def test_boundary_exact_threshold(temp_offload_dir):
    threshold = 200
    offloader = OutputOffloader(storage_dir=temp_offload_dir, threshold_bytes=threshold)
    exact_text = "x" * threshold

    was_offloaded, summary, ref = offloader.process_output(exact_text, source_command="test")
    assert was_offloaded is False
    assert summary == exact_text
    assert ref is None

    # Exceed by 1 byte
    over_text = exact_text + "y"
    was_offloaded, summary, ref = offloader.process_output(over_text, source_command="test")
    assert was_offloaded is True
    assert ref is not None
    assert ref.total_bytes == threshold + 1


def test_offloader_positive_fts5_shape_digest_and_telemetry(temp_offload_dir):
    db_ctx = os.path.join(temp_offload_dir, "ctx.db")
    db_tel = os.path.join(temp_offload_dir, "tel.db")
    store = ContentStore(db_path=db_ctx)
    tel = TokenTelemetryStore(db_path=db_tel)

    rows = [{"id": i, "status": "ok", "svc": "pay"} for i in range(25)]
    rows[19]["status"] = "failed"
    rows[19]["err"] = "timeout_gateway_m2"
    payload = json.dumps(rows)

    offloader = OutputOffloader(
        storage_dir=temp_offload_dir,
        threshold_bytes=200,
        content_store=store,
        telemetry_store=tel,
        session_id="sess-m2",
        worktree=temp_offload_dir,
    )
    was_offloaded, summary, ref = offloader.process_output(
        payload,
        source_command="api_probe",
        query="failed timeout_gateway_m2",
    )

    assert was_offloaded is True
    assert ref is not None
    assert ref.source_handle is not None and ref.source_handle.startswith("s")
    assert f"Indexed Handle: {ref.source_handle}" in summary
    assert "timeout_gateway_m2" in ref.digest_preview
    assert "context_search" in summary
    assert "[SHAPE_DIGEST]" in summary
    with pytest.raises(FrozenInstanceError):
        ref.total_bytes = 0  # type: ignore[misc]

    # Default worktree fallback & source_command query fallback + long line ellipsis (> 160 chars)
    offloader_def = OutputOffloader(storage_dir=temp_offload_dir, threshold_bytes=200, content_store=store)
    assert offloader_def.worktree == offloader_def.storage_dir
    long_lines = [f"line_{i}_" + ("a" * 180) for i in range(10)]
    _, long_sum, long_ref = offloader_def.process_output("\n".join(long_lines), source_command="line_0")
    assert long_ref is not None
    assert "..." in long_ref.head_excerpt
    assert "..." in long_ref.tail_excerpt
    assert "context_search" in long_sum

    hits = store.search(
        ["timeout_gateway_m2"],
        scope="session",
        session_id="sess-m2",
        worktree=temp_offload_dir,
        include_memory=False,
    )
    assert len(hits) >= 1

    sav = tel.compute_context_savings_summary(session_id="sess-m2")
    assert sav["calls"] == 1
    assert sav["total_raw_bytes"] == len(payload.encode("utf-8"))
    assert sav["total_returned_bytes"] < sav["total_raw_bytes"]
    assert sav["total_saved_bytes"] > 0
    assert sav["savings_pct"] > 0.0


def test_offloader_negative_corrupt_json_and_invalid_telemetry(temp_offload_dir):
    store = ContentStore(db_path=os.path.join(temp_offload_dir, "neg_ctx.db"))
    tel = TokenTelemetryStore(db_path=os.path.join(temp_offload_dir, "neg_tel.db"))
    offloader = OutputOffloader(
        storage_dir=temp_offload_dir,
        threshold_bytes=100,
        content_store=store,
        telemetry_store=tel,
        session_id="sess-neg",
        worktree=temp_offload_dir,
    )
    bad_json = "[{corrupt_json_payload " + ("x" * 200)
    was_offloaded, summary, ref = offloader.process_output(bad_json, source_command="curl", query="corrupt")
    assert was_offloaded is True
    assert ref is not None
    assert ref.digest_preview == ""
    assert "context_search" in summary

    with pytest.raises(ValueError):
        tel.record_context_saving("sess-neg", "curl", -1, 10)
    with pytest.raises(ValueError):
        tel.record_context_saving("sess-neg", "curl", 10, -5)


def test_offloader_boundary_clamping_and_empty_telemetry(temp_offload_dir):
    tel = TokenTelemetryStore(db_path=os.path.join(temp_offload_dir, "bnd_tel.db"))
    empty = tel.compute_context_savings_summary(session_id="missing")
    assert empty["calls"] == 0
    assert empty["total_saved_bytes"] == 0
    assert empty["savings_pct"] == 0.0

    receipt = tel.record_context_saving("sess-bnd", "tool", raw_bytes=100, returned_bytes=150)
    assert isinstance(receipt, ContextSavingReceiptDTO)
    assert receipt.saved_bytes == 0
    assert receipt.savings_pct == 0.0
    with pytest.raises(FrozenInstanceError):
        receipt.saved_bytes = 99  # type: ignore[misc]

    receipt_zero = tel.record_context_saving("sess-bnd", "tool", raw_bytes=0, returned_bytes=0)
    assert receipt_zero.savings_pct == 0.0

    receipt_pos = tel.record_context_saving("", "", raw_bytes=1000, returned_bytes=200)
    assert receipt_pos.session_id == "default"
    assert receipt_pos.tool_name == "tool"
    assert receipt_pos.saved_bytes == 800
    assert receipt_pos.savings_pct == 80.0
    entries = tel.list_context_savings(session_id="default")
    assert len(entries) == 1
    assert entries[0].saved_bytes == 800


def test_offloader_resilience_and_telemetry_cli(temp_offload_dir):
    db_tel = os.path.join(temp_offload_dir, "cli_tel.db")
    tel = TokenTelemetryStore(db_path=db_tel)
    tel.record_context_saving("sess-cli", "pytest", raw_bytes=4096, returned_bytes=512)

    worktree_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    proc = run_cli_inprocess(
        [
            sys.executable,
            "tools/context/token_telemetry.py",
            "--db-path",
            db_tel,
            "--context-savings",
            "--session-id",
            "sess-cli",
            "--json",
        ],
        cwd=worktree_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=10,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["calls"] == 1
    assert data["total_raw_bytes"] == 4096
    assert data["total_returned_bytes"] == 512
    assert data["total_saved_bytes"] == 3584
    assert data["savings_pct"] > 80.0


def test_auto_store_wiring_default_paths_and_agent_runner(temp_offload_dir):
    from tools.core.agent_runner import execute_agent_run

    offloader = OutputOffloader(
        storage_dir=temp_offload_dir,
        threshold_bytes=200,
        session_id="sess-auto",
        worktree=temp_offload_dir,
        auto_store=True,
    )
    payload = "\n".join(f"line_{i}: auto_store_needle_{i}" for i in range(40))
    was_offloaded, summary, ref = offloader.process_output(payload, source_command="auto_cmd")
    assert was_offloaded is True
    assert ref is not None
    assert ref.source_handle is not None and ref.source_handle.startswith("s")
    ctx_db = os.path.join(temp_offload_dir, ".synapse", "context_store.db")
    tel_db = os.path.join(temp_offload_dir, ".synapse", "telemetry.db")
    assert os.path.isfile(ctx_db)
    assert os.path.isfile(tel_db)

    hits = ContentStore(db_path=ctx_db).search(
        ["auto_store_needle_25"],
        scope="session",
        session_id="sess-auto",
        worktree=temp_offload_dir,
        include_memory=False,
    )
    assert len(hits) >= 1
    tel_summary = TokenTelemetryStore(db_path=tel_db).compute_context_savings_summary(session_id="sess-auto")
    assert tel_summary["calls"] >= 1
    assert "context_search(" in summary

    res = execute_agent_run(
        [sys.executable, "-c", "for i in range(180): print(f'runner_line_{i}_payload_0123456789')"],
        timeout_sec=15,
        log_dir=temp_offload_dir,
    )
    assert res["status"] == "PASSED"
    assert isinstance(res.get("offloaded"), dict)
    assert str(res["offloaded"].get("source_handle") or "").startswith("s")
