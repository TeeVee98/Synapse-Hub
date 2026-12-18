# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
"""Characterize the maintainability snapshot with disposable Git histories."""

import importlib.util
import json
import subprocess

import pytest


@pytest.fixture
def metrics():
    assert importlib.util.find_spec("tools.lint.maintainability_metrics"), "Missing AST measurement module"
    from tools.lint import maintainability_metrics
    return maintainability_metrics


def git(root, *args):
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    (tmp_path / "tools").mkdir()
    git(tmp_path, "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
        "commit", "--allow-empty", "-qm", "Empty")
    return tmp_path


def function(name, lines):
    return f"def {name}():\n" + "    value = 1\n" * (lines - 2) + "    return value\n"


def test_positive_snapshot_nested_scopes_and_templates(metrics):
    source = ("async def outer():\n    if a and b:\n        return 0\n"
              "    def nested():\n        while flag:\n            break\n"
              '    return """<html>\nbody\n</html>"""\n')
    result = metrics.measure_source(source, "a.py")
    assert result["lines"] == 9
    assert result["template_lines"] == 3
    assert metrics.measure_source('x = "<plain"\ny = "plain>"', "b.py")["template_lines"] == 0
    assert [(f["name"], f["lines"], f["decisions"]) for f in result["functions"]] == [
        ("outer", 9, 2), ("outer.nested", 3, 1)]


def test_boundary_exact_sizes_and_duplicate_detection(metrics):
    text = "".join(function(n, size) for n, size in [("a", 14), ("b", 15), ("c", 15),
                                                    ("d", 100), ("e", 101)])
    snap = metrics.snapshot({"tools/sample.py": text + "\n" * 755,
                             "tools/large.py": "\n" * 1001})
    assert snap["files"] == 2
    assert snap["lines"] == 2001
    assert metrics.snapshot({"small.py": "x = 0"})["large_files"] == 0
    assert snap["functions"] == 5
    assert snap["large_files"] == snap["large_functions"] == 1
    assert list(snap["duplicates"].values()) == [["tools/sample.py:b", "tools/sample.py:c"]]
    fs = snap["modules"]["tools/sample.py"]["functions"]
    assert not fs[0]["fingerprint"]
    assert fs[1]["fingerprint"] == fs[2]["fingerprint"] != fs[3]["fingerprint"]


def test_negative_bad_source_and_ref(metrics, repo, capsys):
    with pytest.raises(SyntaxError, match="broken.py"):
        metrics.measure_source("def bad(", "broken.py")
    assert metrics.main(["--root", str(repo), "--baseline-ref", "missing-ref", "--json"]) == 2
    err = json.loads(capsys.readouterr().err)
    assert "missing-ref" in err["error"]
    path = repo / "tools/broken.py"
    path.write_bytes(b"\xff")
    git(repo, "add", "tools")
    assert metrics.main(["--root", str(repo), "--json"]) == 2
    assert "error" in json.loads(capsys.readouterr().err)
    path.unlink()
    with pytest.raises(FileNotFoundError):
        metrics.measure_tree(repo)


def test_cli_resilience_baseline_and_stable_order(metrics, repo, capsys):
    assert metrics.measure_tree(repo)["files"] == 0
    assert metrics.measure_tree(repo, "HEAD")["files"] == 0
    src = repo / "tools/space name.py"
    src.write_text("def read():\n    return 5\n", encoding="utf8")
    git(repo, "add", "tools")
    git(repo, "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
        "commit", "-qm", "Add sample")
    src.write_text("x = 1\n", encoding="utf8")
    (repo / "tools/untracked.py").write_text("!", encoding="utf8")
    args = ["--root", str(repo), "--baseline-ref", "HEAD", "--json"]
    assert metrics.main(args) == 0
    first = capsys.readouterr().out
    report = json.loads(first)
    assert report["baseline"]["lines"] == 2
    assert report["current"]["lines"] == 1
    assert report["current"]["files"] == 1
    assert metrics.main(args) == 0
    assert first == json.dumps(report, sort_keys=True) + "\n"
    assert first == capsys.readouterr().out
    assert metrics.main(["--root", str(repo)]) == 0
    assert "files" in capsys.readouterr().out

def test_negative_missing_blob_surfaces_git_failure(metrics, repo, monkeypatch):
    run = subprocess.run

    def interrupted(command, **options):
        if command[:2] == ["git", "cat-file"]:
            command = ["git", "cat-file", "--invalid-option"]
        return run(command, **options)

    monkeypatch.setattr(subprocess, "run", interrupted)
    with pytest.raises(subprocess.CalledProcessError):
        metrics.measure_tree(repo, "HEAD")
