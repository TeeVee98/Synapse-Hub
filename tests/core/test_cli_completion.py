#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
4-Scenario Test Battery for tools/core/cli_completion.py
  1. Positive: Generates valid completion scripts for bash, zsh, fish, and powershell.
  2. Negative: Rejects unsupported shell names with ValueError / exit code 2.
  3. Boundary: Handles minimal/empty cli_specs safely without crashing.
  4. CLI Flags: Supports --json output payload and --help via cli.py dispatch.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.core import cli, cli_completion


def test_completion_positive_all_four_shells() -> None:
    """Positive: Generates shell-specific completion syntax covering all 4 binary names."""
    specs = cli_completion.load_cli_specs()

    bash_script = cli_completion.generate_completion_script("bash", specs)
    assert "complete -F _synapse_hub_completions synapse-hub synapse agent-qa agent-skills" in bash_script
    assert "lint" in bash_script and "completion" in bash_script

    zsh_script = cli_completion.generate_completion_script("zsh", specs)
    assert "#compdef synapse-hub synapse agent-qa agent-skills" in zsh_script
    assert "compdef _synapse_hub" in zsh_script

    fish_script = cli_completion.generate_completion_script("fish", specs)
    assert "complete -c synapse-hub" in fish_script
    assert "__fish_seen_subcommand_from lab" in fish_script

    ps_script = cli_completion.generate_completion_script("powershell", specs)
    assert "Register-ArgumentCompleter -Native -CommandName @('synapse-hub', 'synapse', 'agent-qa', 'agent-skills')" in ps_script
    assert "CompletionResult" in ps_script


def test_completion_negative_unsupported_shell(capsys: pytest.CaptureFixture[str]) -> None:
    """Negative: Unsupported shell raises ValueError and CLI exits with POSIX code 2."""
    with pytest.raises(ValueError, match="Unsupported shell"):
        cli_completion.generate_completion_script("cmd.exe", {})

    with pytest.raises(SystemExit) as exc_info:
        cli_completion.main(["tcsh"])
    assert exc_info.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_completion_boundary_empty_specs() -> None:
    """Boundary: Empty specs dict still produces syntactically complete script templates."""
    for shell in cli_completion.SUPPORTED_SHELLS:
        rendered = cli_completion.generate_completion_script(shell, {})
        assert "synapse-hub" in rendered
        assert len(rendered.strip()) > 50


def test_completion_cli_flags_json_and_cli_dispatch(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CLI Flags: --json returns structured metadata and `cli.py completion` dispatches cleanly."""
    rc = cli_completion.main(["powershell", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["shell"] == "powershell"
    assert payload["commands_count"] >= 170
    assert payload["namespaces"] == ["hub", "admin", "eval", "lab"]
    assert "Register-ArgumentCompleter" in payload["script"]

    monkeypatch.setenv("SYNAPSE_NON_INTERACTIVE", "1")
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.delenv("SYNAPSE_QUIET", raising=False)
    monkeypatch.setattr(sys, "argv", ["synapse-hub", "completion", "bash"])
    with pytest.raises(SystemExit) as exc_info:
        cli.main()
    assert exc_info.value.code == 0
    captured = capsys.readouterr()
    assert "complete -F _synapse_hub_completions" in captured.out
    assert captured.err == "", f"completion must not emit stderr noise: {captured.err!r}"


def test_ansi_helper_respects_no_color_and_force_color(monkeypatch: pytest.MonkeyPatch) -> None:
    """4-scenario check for tools.core.ansi NO_COLOR / TERM=dumb / FORCE_COLOR compliance."""
    from tools.core import ansi as ansi_mod

    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.setenv("NO_COLOR", "1")
    assert ansi_mod.is_color_allowed() is False
    assert ansi_mod.ansi("GREEN") == ""
    assert ansi_mod.style("ok", "GREEN", "BOLD") == "ok"
    assert all(v == "" for v in ansi_mod.palette().values())

    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "dumb")
    monkeypatch.setenv("FORCE_COLOR", "1")
    assert ansi_mod.is_color_allowed() is False

    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.setenv("FORCE_COLOR", "1")
    assert ansi_mod.is_color_allowed() is True
    assert ansi_mod.ansi("GREEN") == "\033[92m"
    assert ansi_mod.style("ok", "GREEN") == "\033[92mok\033[0m"


def test_conftest_restores_leaked_worker_path(capsys: pytest.CaptureFixture[str]) -> None:
    """Guard: tests/conftest.py restores missing/empty PATH to prevent xdist worker cascades."""
    import os
    import tests.conftest as root_conftest

    saved_path = os.environ.get("PATH")
    assert saved_path
    try:
        os.environ.pop("PATH", None)
        assert root_conftest._restore_session_path_if_missing("teardown", "tests/fake::test_leak") is True
        assert os.environ.get("PATH") == root_conftest._SESSION_INITIAL_PATH
        assert "Restored missing os.environ['PATH']" in capsys.readouterr().err
        assert root_conftest._restore_session_path_if_missing("setup", "tests/fake::test_clean") is False
    finally:
        if saved_path is not None:
            os.environ["PATH"] = saved_path
