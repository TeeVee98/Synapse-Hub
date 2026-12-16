# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98).
# SPDX-License-Identifier: MIT
"""Catalog metadata and role contracts for the version CLI."""

import json
from pathlib import Path
from tests.helpers.cli_harness import run_cli_inprocess
import sys

import pytest

from tools.core import cli


def test_positive_version_cli_uses_live_catalog():
    root = Path(cli.REPO_ROOT)
    catalog = json.loads((root / "skills_manifest.json").read_text(encoding="utf-8"))
    result = run_cli_inprocess(
        [sys.executable, str(root / "tools/core/cli.py"), "version"],
        capture_output=True, text=True, check=True, timeout=15,
    )
    assert f"v{catalog['version']}" in result.stdout
    assert f"{len(catalog['skills'])} Standardized Skills | {len(catalog['profiles'])} Profiles" in result.stdout


@pytest.mark.parametrize("manifest", [None, "broken", "null", "[]"])
def test_negative_missing_or_invalid_manifest_uses_index(manifest, tmp_path, monkeypatch, capsys):
    path = tmp_path / "manifest.json"
    if manifest is not None:
        path.write_text(manifest, encoding="utf-8")
    monkeypatch.setattr(cli, "_resolve_manifest_path", lambda: str(path))
    monkeypatch.setattr(cli, "REPO_ROOT", str(tmp_path))
    (tmp_path / "skills_index.json").write_text('{"skills":[{"id":"one"}]}', encoding="utf-8")
    cli.cmd_version(None)
    assert "1 Standardized Skills | unknown Profiles" in capsys.readouterr().out


@pytest.mark.parametrize(("data", "counts"), [
    ({"skills": [], "profiles": {}}, "0 Standardized Skills | 0 Profiles"),
    ({"totalSkills": 2, "profiles": {"qa": {}}}, "2 Standardized Skills | 1 Profiles"),
    ({"skills": None, "profiles": None}, "unknown Standardized Skills | unknown Profiles"),
])
def test_boundary_empty_and_legacy_catalogs(data, counts, tmp_path, monkeypatch, capsys):
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(cli, "_resolve_manifest_path", lambda: str(path))
    monkeypatch.setattr(cli, "REPO_ROOT", str(tmp_path))
    cli.cmd_version(None)
    assert counts in capsys.readouterr().out


def test_role_contracts_match_hub_policy():
    root = Path(cli.REPO_ROOT)
    roles = (root / "docs/reference/AGENT_ROLES.md").read_text(encoding="utf-8")
    config = json.loads((root / "synapse.config.json").read_text(encoding="utf-8"))
    for role in ("test-designer", "api-engineer", "perf-engineer"):
        assert f"| `{role}`" in roles
    assert "17 Universal Invariants" in roles
    assert f"{config['circuit_breaker']['max_fix_attempts']} consecutive failures" in roles
    assert "11 Quality Gates" in roles
