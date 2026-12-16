#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
4-Scenario TDD Suite for Milestone 5:
  Interactive `synapse-hub init` Stack Auto-Detection & CI Workflow Wizard.
"""

from __future__ import annotations

import json
import os
from tests.helpers.cli_harness import run_cli_inprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
INIT_CONFIG_PY = REPO_ROOT / "tools" / "core" / "init_config.py"


def _make_playwright_repo(root: Path, with_ci: bool = False, with_pages: bool = False) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "playwright.config.ts").write_text("export default { testDir: './tests' };\n", encoding="utf-8")
    (root / "package.json").write_text('{"devDependencies": {"@playwright/test": "^1.48.0"}}\n', encoding="utf-8")
    (root / "tests").mkdir(exist_ok=True)
    (root / "tests" / "login.spec.ts").write_text("test('ok', async () => {});\n", encoding="utf-8")
    if with_pages:
        (root / "pages").mkdir(exist_ok=True)
        (root / "pages" / "LoginPage.ts").write_text("export class LoginPage {}\n", encoding="utf-8")
    if with_ci:
        (root / ".github" / "workflows").mkdir(parents=True, exist_ok=True)
        (root / ".github" / "workflows" / "ci.yml").write_text("name: CI\n", encoding="utf-8")
    return root


def _make_pytest_repo(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pytest.ini").write_text("[pytest]\ntestpaths = tests\n", encoding="utf-8")
    (root / "tests").mkdir(exist_ok=True)
    (root / "tests" / "test_api.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    return root


def _make_cypress_repo(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "cypress.config.ts").write_text("export default {};\n", encoding="utf-8")
    (root / "cypress" / "e2e").mkdir(parents=True, exist_ok=True)
    (root / "cypress" / "e2e" / "home.cy.ts").write_text("describe('home', () => {});\n", encoding="utf-8")
    return root


def _make_katalon_repo(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "EnterpriseDemo.prj").write_text("<Project><name>EnterpriseDemo</name></Project>\n", encoding="utf-8")
    (root / "Keywords" / "pages").mkdir(parents=True, exist_ok=True)
    (root / "Profiles").mkdir(exist_ok=True)
    (root / "Scripts").mkdir(exist_ok=True)
    return root


def test_stack_detection_and_ci_generation_positive(tmp_path: Path) -> None:
    """Positive: Auto-detects Playwright, Pytest, Cypress, Katalon and generates valid pinned CI workflows."""
    from tools.core import init_config

    pw = _make_playwright_repo(tmp_path / "pw", with_ci=True, with_pages=True)
    py = _make_pytest_repo(tmp_path / "py")
    cy = _make_cypress_repo(tmp_path / "cy")
    kt = _make_katalon_repo(tmp_path / "kt")

    pw_stack = init_config.detect_stack_and_recommend_profile(str(pw))
    assert pw_stack.framework == "playwright"
    assert pw_stack.language == "TypeScript"
    assert pw_stack.recommended_profile == "enterprise"
    assert pw_stack.detected_ci_provider == "github"

    py_stack = init_config.detect_stack_and_recommend_profile(str(py))
    assert py_stack.framework == "pytest"
    assert py_stack.language == "Python"
    assert py_stack.recommended_profile in ("starter", "standard")

    cy_stack = init_config.detect_stack_and_recommend_profile(str(cy))
    assert cy_stack.framework == "cypress"
    assert cy_stack.test_dir == "cypress/e2e"

    kt_stack = init_config.detect_stack_and_recommend_profile(str(kt))
    assert kt_stack.framework == "katalon"
    assert kt_stack.language == "Groovy"

    res_pw = init_config.run_init_wizard(str(pw), ci_provider="github", interactive=False)
    assert res_pw.success is True
    assert Path(res_pw.config_path).is_file()
    assert res_pw.ci_workflow_path is not None
    ci_file = Path(res_pw.ci_workflow_path)
    assert ci_file.is_file()
    ci_text = ci_file.read_text(encoding="utf-8")
    assert "actions/checkout@v4" in ci_text
    assert "@teevee98/synapse-hub" in ci_text
    assert "npx playwright test" in ci_text
    assert "@main" not in ci_text and "@master" not in ci_text

    res_py_gitlab = init_config.run_init_wizard(str(py), ci_provider="gitlab", interactive=False)
    assert res_py_gitlab.success is True
    assert res_py_gitlab.ci_workflow_path is not None
    gl_text = Path(res_py_gitlab.ci_workflow_path).read_text(encoding="utf-8")
    assert "pytest" in gl_text
    assert "synapse" in gl_text.lower()


def test_init_wizard_interactive_prompt_positive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Positive: Short interactive 3-step prompt accepts profile and CI choice cleanly."""
    from tools.core import init_config

    py = _make_pytest_repo(tmp_path / "interactive_py")
    answers = iter(["standard", "github", "QA Lead"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(answers))

    res = init_config.run_init_wizard(str(py), interactive=True)
    assert res.success is True
    assert res.selected_profile == "standard"
    cfg = json.loads(Path(res.config_path).read_text(encoding="utf-8"))
    assert cfg["quality_gates"]["profile"] == "standard"
    assert cfg["project"]["author"] == "QA Lead"
    assert cfg["project"]["framework"] == "pytest"


def test_init_wizard_negative_guards(tmp_path: Path) -> None:
    """Negative: Blocks Hub CWD confusion, existing file without --force, and invalid CI provider."""
    from tools.core import init_config

    hub_res = init_config.run_init_wizard(str(REPO_ROOT), interactive=False)
    assert hub_res.success is False
    assert hub_res.error_code == "HUB_CWD_BLOCKED"

    proj = _make_pytest_repo(tmp_path / "existing")
    first = init_config.run_init_wizard(str(proj), ci_provider="none", interactive=False)
    assert first.success is True
    second = init_config.run_init_wizard(str(proj), ci_provider="none", interactive=False, force=False)
    assert second.success is False
    assert second.error_code == "CONFIG_ALREADY_EXISTS"

    with pytest.raises(ValueError):
        init_config.build_ci_workflow_content(first.detected_stack, "starter", ci_provider="unsupported_ci")


def test_init_wizard_boundary_generic_and_dry_run(tmp_path: Path) -> None:
    """Boundary: Empty directory detects generic/starter; --dry-run writes zero files; --ci none skips CI."""
    from tools.core import init_config

    empty_dir = tmp_path / "empty_project"
    empty_dir.mkdir()
    stack = init_config.detect_stack_and_recommend_profile(str(empty_dir))
    assert stack.framework == "generic"
    assert stack.recommended_profile == "starter"

    dry = init_config.run_init_wizard(str(empty_dir), ci_provider="github", dry_run=True, interactive=False)
    assert dry.success is True
    assert dry.dry_run is True
    assert not (empty_dir / ".synapse.json").exists()
    assert not (empty_dir / ".github" / "workflows" / "synapse-qa-gates.yml").exists()

    no_ci = init_config.run_init_wizard(str(empty_dir), ci_provider="none", dry_run=False, interactive=False)
    assert no_ci.success is True
    assert (empty_dir / ".synapse.json").is_file()
    assert no_ci.ci_workflow_path is None


def test_init_wizard_cli_json_and_resilience(tmp_path: Path) -> None:
    """Resilience / CLI Contract: Non-interactive CLI --json emits valid schema and idempotently overwrites with --force."""
    pw = _make_playwright_repo(tmp_path / "cli_pw")
    env = dict(os.environ, SYNAPSE_NON_INTERACTIVE="1", NO_COLOR="1")

    proc1 = run_cli_inprocess(
        [sys.executable, str(INIT_CONFIG_PY), str(pw), "--non-interactive", "--ci", "github", "--json"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc1.returncode == 0, proc1.stderr
    payload = json.loads(proc1.stdout)
    assert payload["success"] is True
    assert payload["detected_stack"]["framework"] == "playwright"
    assert payload["ci_workflow_path"].endswith("synapse-qa-gates.yml")

    proc2 = run_cli_inprocess(
        [sys.executable, str(INIT_CONFIG_PY), str(pw), "--non-interactive", "--ci", "github", "--force", "--json"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc2.returncode == 0, proc2.stderr
    assert json.loads(proc2.stdout)["success"] is True
