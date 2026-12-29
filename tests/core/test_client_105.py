# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Offline contracts for the npm client commands."""
import json
from pathlib import Path

import pytest


def test_positive_capabilities_and_missing_assets(tmp_path):
    from tools.core.client_commands import inventory

    root = Path(__file__).resolve().parents[2]
    info = inventory(root)
    assert info["templates"]["mobile"] and info["templates"]["playwright-python"]
    assert info["templates"]["performance"]
    for key in ("tokens", "task-memory", "db-sandbox", "distill-skill", "watch", "skill-vault",
                "brain-index", "harvest"):
        assert info["commands"][key]["available"]
    assert not any(inventory(tmp_path)["templates"].values())
    assert not inventory(tmp_path)["commands"]["tokens"]["available"]


def test_negative_examples_refuses_overwrite_and_unknown(tmp_path):
    from tools.core.client_commands import examples_main

    destination = tmp_path / "existing"
    destination.mkdir()
    assert examples_main(["--copy", "mobile", str(destination)]) == 1
    assert not list(destination.iterdir())
    for args in (["--copy", "unknown", "x"], ["--copy", "mobile"], ["unexpected"]):
        with pytest.raises(SystemExit) as exc:
            examples_main(args)
        assert exc.value.code == 2


def test_boundary_empty_and_filtered_examples(capsys):
    from tools.core.client_commands import examples_main

    assert examples_main(["--search", "NO-MATCH", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == []
    assert examples_main(["--search", "K6", "--json"]) == 0
    assert [x["name"] for x in json.loads(capsys.readouterr().out)] == ["performance"]
    assert examples_main([]) == 0
    assert "mobile" in capsys.readouterr().out


def test_cli_examples_copy_and_preview(tmp_path, capsys):
    from tools.core.client_commands import capabilities_main, examples_main, upgrade_main

    assert capabilities_main(["--json"]) == 0
    assert json.loads(capsys.readouterr().out)["commands"]["watch"]["available"]
    assert capabilities_main([]) == 0
    assert "tokens" in capsys.readouterr().out
    dst = tmp_path / "sample"
    assert examples_main(["--copy", "playwright-python", str(dst)]) == 0
    assert (dst / "tests/test_login.py").is_file() and not (dst / "project_state.json").exists()
    capsys.readouterr()
    home = tmp_path / "home"
    assert upgrade_main(["--preview", "--home", str(home), "--hosts", "codex", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["dry_run"] is True
    assert not home.exists()
    with pytest.raises(SystemExit):
        upgrade_main([])


def test_cli_interactive_and_offline(tmp_path):
    import subprocess
    import sys

    cli = Path(__file__).resolve().parents[2] / "tools/core/cli.py"

    def invoke(*args, data=""):
        return subprocess.run([sys.executable, str(cli), *args], cwd=tmp_path, input=data,
                              text=True, capture_output=True, timeout=35, encoding="utf-8")

    created = invoke("new", "--interactive", data="Example\nmobile\nstarter\n")
    assert created.returncode == 0, created.stderr
    assert (tmp_path / "Example/maestro/01_login_flow.yaml").is_file()
    assert "mock" in created.stdout.lower()
    for data in ("", "../outside\nmobile\nstarter\n", "bad\nunknown\nstarter\n"):
        assert invoke("new", "--interactive", data=data).returncode == 2
    for flag in ("--repair", "--offline"):
        report = invoke("doctor", flag, "--json")
        assert report.returncode == 0, report.stderr
        assert json.loads(report.stdout)["total_checks"] == 6


def test_boundary_cu_archive_and_conflicting_copy(tmp_path):
    from tools.core.client_commands import inventory, examples_main

    archive = tmp_path / "tools/core/cu_runtime.tar.xz"
    archive.parent.mkdir(parents=True)
    archive.touch()
    assert not inventory(tmp_path)["commands"]["cu"]["available"]
    archive.write_bytes(b"archive placeholder")
    assert inventory(tmp_path)["commands"]["cu"]["available"]
    assert not inventory(tmp_path)["commands"]["tokens"]["available"]
    for flag in ("--json", "--search=mock"):
        with pytest.raises(SystemExit) as exc:
            examples_main(["--copy", "mobile", str(tmp_path / "demo"), flag])
        assert exc.value.code == 2 and not (tmp_path / "demo").exists()


def test_cli_watch_and_harvest_use_client_paths(tmp_path, monkeypatch, capsys):
    import sys
    from tools.hub import rule_harvester, watch_mode

    monkeypatch.chdir(tmp_path)
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports/customer-flaky.json").write_text('[{}, {}, {}]', encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["harvest", "--suggest", "--json"])
    assert rule_harvester.main() == 0
    assert json.loads(capsys.readouterr().out)["flaky_tests_detected"] == 3
    assert watch_mode.watch_directory(str(tmp_path / "absent"), run_once=True) == 2
    monkeypatch.setattr(watch_mode, "_TOOLS_ROOT", str(tmp_path))
    assert not watch_mode.run_incremental_linter("sample.py")[0]
