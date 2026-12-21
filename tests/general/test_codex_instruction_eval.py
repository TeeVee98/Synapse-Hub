# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

from pathlib import Path
import json
import sys

import pytest

from tests.helpers.cli_harness import run_cli_inprocess


def _measure():
    import benchmarks.qa_eval as qa
    assert (Path(qa.__path__[0]) / "codex_instruction_eval.py").exists()
    from benchmarks.qa_eval.codex_instruction_eval import measure
    return measure


def test_positive_instruction_layers(tmp_path):
    (tmp_path / "AGENTS.md").write_text("global")
    project = tmp_path / "repo"
    project.mkdir()
    (project / "AGENTS.md").write_text("project")
    result = _measure()(tmp_path, project, "abc", counter=len)
    assert result.global_tokens == 6 and result.project_tokens == 7
    assert result.total_bytes == 13 and result.snapshot == "abc"
    assert result.total_tokens == 13 and result.encoding == "custom"
    assert not result.global_override and not result.project_override


def test_negative_instruction_encoding_and_snapshot(tmp_path):
    measure = _measure()
    with pytest.raises(ValueError):
        measure(tmp_path, tmp_path, " ")
    (tmp_path / "AGENTS.md").write_bytes(bytes([255]))
    with pytest.raises(UnicodeDecodeError):
        measure(tmp_path, tmp_path, "v")


def test_boundary_instruction_empty_and_override(tmp_path):
    measure = _measure()
    result = measure(tmp_path, tmp_path / "repo", "v", counter=None)
    assert result.total_tokens is None and result.total_bytes == 0
    assert result.encoding == "unavailable"
    (tmp_path / "AGENTS.md").write_text("abc")
    override = tmp_path / "AGENTS.override.md"
    override.write_text("")
    assert measure(tmp_path, tmp_path / "empty", "v", counter=len).total_tokens == 3
    override.write_text("xyz!")
    selected = measure(tmp_path, tmp_path, "v", counter=len)
    assert selected.total_tokens == 4 and selected.global_override
    assert selected.project_tokens == 0


def test_cli_instruction_bytes(tmp_path):
    measure = _measure()
    project = tmp_path / "repo"
    project.mkdir()
    (project / "AGENTS.override.md").write_bytes(b"one\r\n")
    assert measure(tmp_path, project, "cli", counter=len).project_override
    proc = run_cli_inprocess(
        [sys.executable, "-m", "benchmarks.qa_eval.codex_instruction_eval", str(tmp_path), str(project), "--snapshot", "cli"],
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout)
    assert data["total_bytes"] == 5 and data["snapshot"] == "cli"
    assert data["encoding"] in {"unavailable", "cl100k_base"}


def test_boundary_missing_layer_is_not_override(tmp_path):
    from dataclasses import FrozenInstanceError
    result = _measure()(tmp_path, tmp_path, "v")
    assert not result.project_override and not result.global_override
    with pytest.raises(FrozenInstanceError):
        result.snapshot = "other"


def test_cli_requires_snapshot_and_canonical_json(tmp_path):
    _measure()
    args = [sys.executable, "-m", "benchmarks.qa_eval.codex_instruction_eval", str(tmp_path), str(tmp_path)]
    invalid = run_cli_inprocess(args, capture_output=True, text=True)
    assert invalid.returncode == 2 and "--snapshot" in invalid.stderr
    raw = run_cli_inprocess([*args, "--snapshot", "x"], text=True, check=True).stdout
    assert raw.strip() == json.dumps(json.loads(raw), sort_keys=True)
