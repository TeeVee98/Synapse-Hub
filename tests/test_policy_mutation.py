# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
from unittest.mock import patch
import pytest
from tools.core.gates import gate_08_mutation as gate


@pytest.mark.parametrize("floor,expected", [(80, True), (90, False), (100, False)])
def test_positive_negative_boundary_live(tmp_path, floor, expected):
    cfg = {"quality_gates": {"mutation_min_score": floor}}
    with (
        patch.object(gate, "resolve_tool_path", return_value=__file__),
        patch.object(gate, "_run_cvss_sample", side_effect=lambda root, path, cmd, threshold: 89 >= threshold),
        patch.object(gate, "load_synapse_config", side_effect=AssertionError("unexpected reload")),
    ):
        assert gate.gate_8_micro_mutator(str(tmp_path), mode="TARGET", live_sample=True, config=cfg) is expected


def test_cli_full_floor(tmp_path):
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "sample.py").write_text("def candidate(n): return n > 1")
    with patch.object(gate, "resolve_tool_path", return_value=__file__), patch.object(gate.subprocess, "run") as invoke:
        invoke.return_value.returncode = 1
        invoke.return_value.stdout = '{"total_mutants":10,"mutation_score":89}'
        invoke.return_value.stderr = ""
        assert not gate.gate_8_micro_mutator(
            str(tmp_path), mode="TARGET", config={"quality_gates": {"mutation_min_score": 90}}
        )
        args = invoke.call_args.args[0]
        assert args[args.index("--min-score") + 1] == "90.0" and "--allow-empty" not in args


def test_scoped_floor_and_no_empty(tmp_path):
    from tools.core import test_impact

    directory = tmp_path / "tools"
    directory.mkdir()
    (directory / "sample.py").write_text("def candidate(n): return n > 1")
    with (
        patch.object(test_impact, "get_git_modified_files", return_value=["tools/sample.py"], create=True),
        patch.object(gate, "resolve_tool_path", return_value=__file__),
        patch.object(gate.subprocess, "run") as invoke,
    ):
        invoke.return_value.returncode = 1
        invoke.return_value.stdout = '{"total_mutants":10,"mutation_score":89}'
        invoke.return_value.stderr = ""
        assert not gate.gate_8_micro_mutator(
            str(tmp_path), mode="HUB", changed_only=True, config={"quality_gates": {"mutation_min_score": 90}}
        )
        args = invoke.call_args.args[0]
        assert args[args.index("--min-score") + 1] == "90.0" and "--allow-empty" not in args
