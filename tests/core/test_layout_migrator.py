#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-scenario TDD suite for tools/hub/test_layout_migrator.py and conftest repo_root fixture (M6)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.hub.test_layout_migrator import (
    TestMigrationPlanDTO,
    main,
    plan_test_domain_migration,
)


def test_layout_migrator_positive_ast_classification_and_depth_detection(tmp_path: Path, repo_root: Path) -> None:
    """TC-06 Positive: classifies flat tests by AST tools.<domain> import, flags fragile parents[1], zero orphans."""
    assert (repo_root / "pyproject.toml").is_file()

    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_alpha_core.py").write_text(
        "from pathlib import Path\nfrom tools.core import repo_map\nROOT = Path(__file__).resolve().parents[1]\n",
        encoding="utf-8",
    )
    (tests_dir / "test_beta_lint.py").write_text(
        "import tools.lint.infer_linter\ndef test_ok(): assert True\n",
        encoding="utf-8",
    )
    (tests_dir / "test_mcp_bridge.py").write_text(
        "def test_bridge(): assert True\n",
        encoding="utf-8",
    )
    (tests_dir / "test_misc_helper.py").write_text(
        "import os\nR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))\n",
        encoding="utf-8",
    )
    (tests_dir / "conftest.py").write_text("# ignored non-test file\n", encoding="utf-8")

    plan = plan_test_domain_migration(str(tests_dir))
    assert isinstance(plan, TestMigrationPlanDTO)
    assert plan.dry_run is True
    assert plan.repo_root == str(tmp_path.resolve())
    assert plan.orphan_files == ()
    assert plan.domain_assignments == {
        "test_alpha_core.py": "core/test_alpha_core.py",
        "test_beta_lint.py": "lint/test_beta_lint.py",
        "test_mcp_bridge.py": "mcp/test_mcp_bridge.py",
        "test_misc_helper.py": "general/test_misc_helper.py",
    }
    assert plan.rewritten_depth_files == ("test_alpha_core.py", "test_misc_helper.py")
    assert "conftest.py" not in plan.domain_assignments

    # Frozen dataclass immutability
    with pytest.raises(Exception):
        plan.dry_run = False  # type: ignore[misc]


def test_layout_migrator_negative_missing_dir_and_syntax_error_fallback(tmp_path: Path) -> None:
    """Negative: missing/whitespace tests_dir raises ValueError; invalid Python syntax falls back safely to filename rules."""
    with pytest.raises(ValueError, match="tests_dir"):
        plan_test_domain_migration("")
    with pytest.raises(ValueError, match="tests_dir"):
        plan_test_domain_migration("   ")
    with pytest.raises(ValueError, match="tests_dir"):
        plan_test_domain_migration(str(tmp_path / "does_not_exist"))

    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_security_broken.py").write_text("def broken(:\n", encoding="utf-8")

    plan = plan_test_domain_migration(str(tests_dir), dry_run=False)
    assert plan.dry_run is False
    assert plan.domain_assignments == {"test_security_broken.py": "security/test_security_broken.py"}
    assert plan.orphan_files == ()
    assert plan.rewritten_depth_files == ()


def test_layout_migrator_boundary_empty_dir_and_nested_files_ignored(tmp_path: Path) -> None:
    """Boundary: empty tests dir produces empty assignments; already-nested domain tests are untouched."""
    tests_dir = tmp_path / "tests"
    (tests_dir / "core").mkdir(parents=True)
    (tests_dir / "core" / "test_already_nested.py").write_text("def test_nested(): pass\n", encoding="utf-8")

    plan = plan_test_domain_migration(str(tests_dir))
    assert plan.domain_assignments == {}
    assert plan.rewritten_depth_files == ()
    assert plan.orphan_files == ()


def test_layout_migrator_cli_json_and_error_exit(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CLI Contract: --tests-dir --json returns exit 0 with structured summary; invalid path exits 2."""
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_solo_flow.py").write_text("def test_x(): assert 1 == 1\n", encoding="utf-8")

    rc = main(["--tests-dir", str(tests_dir), "--dry-run", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["dry_run"] is True
    assert payload["domain_assignments"] == {"test_solo_flow.py": "orchestration/test_solo_flow.py"}
    assert payload["orphan_files"] == []

    rc_err = main(["--tests-dir", str(tmp_path / "missing"), "--json"])
    assert rc_err == 2
    err_payload = json.loads(capsys.readouterr().out)
    assert err_payload["error_code"] == "INVALID_TESTS_DIR"
