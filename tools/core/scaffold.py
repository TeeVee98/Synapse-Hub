#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/core/scaffold.py — Instant Project Scaffolding Engine
----------------------------------------------------------
Scaffolds a clean, working test automation project from curated templates in < 5 seconds:
- playwright (TypeScript/Playwright Page Object Model)
- pytest (Python/Pytest API testing suite)
- cypress (JavaScript/Cypress e-commerce suite)
- katalon (Katalon Studio automated suite)
- selenium (Python/Selenium test suite)

Injects .synapse.json with the chosen profile (starter, standard, enterprise).
"""

import os
import sys
import shutil
import argparse
from pathlib import Path
from typing import Optional

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.core.init_config import build_default_config, format_config_json

from tools.core.ansi import GREEN, CYAN, YELLOW, RED, BOLD, RESET

TEMPLATE_MAP = {
    "playwright": "playwright-crm-suite",
    "pytest": "pytest-api-suite",
    "cypress": "cypress-ecommerce-suite",
    "katalon": "katalon-suite",
    "selenium": "selenium-suite",
    "mobile": "mobile-crm-suite",
    "playwright-python": "playwright-python-suite",
    "performance": "perf-backend-suite",
}


def resolve_template_source(hub_root: Path, template_key: str) -> Path:
    """Resolves scaffold template directory, preferring templates/scaffolds/<dir> with examples/<dir> fallback."""
    normalized_key = template_key.strip().lower()
    if normalized_key not in TEMPLATE_MAP:
        raise KeyError(f"Invalid template '{template_key}'. Available: {', '.join(TEMPLATE_MAP.keys())}")
    folder_name = TEMPLATE_MAP[normalized_key]
    candidates = (
        hub_root / "templates" / "scaffolds" / folder_name,
        hub_root / "examples" / folder_name,
    )
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    searched = ", ".join(str(c) for c in candidates)
    raise FileNotFoundError(
        f"Source template directory not found for '{normalized_key}'. Searched: {searched}"
    )


def scaffold_project(
    project_name: str,
    template: str = "playwright",
    profile: str = "starter",
    target_dir: Optional[str] = None,
    force: bool = False
) -> int:
    """Scaffolds a new project from an existing lightweight template."""
    template_key = template.strip().lower()
    if template_key not in TEMPLATE_MAP:
        print(f"\n{RED}[ERROR] Invalid template '{template}'.{RESET}")
        print(f"   Available templates: {', '.join(TEMPLATE_MAP.keys())}\n")
        return 1

    hub_root = Path(__file__).resolve().parent.parent.parent
    try:
        source_dir = resolve_template_source(hub_root, template_key)
    except FileNotFoundError as err:
        print(f"\n{RED}[ERROR] {err}{RESET}\n")
        return 1

    dest_base = Path(target_dir) if target_dir else Path.cwd()
    dest_path = dest_base / project_name

    if dest_path.exists() and not force:
        print(f"\n{RED}[ERROR] Directory '{dest_path}' already exists. Pass --force to overwrite.{RESET}\n")
        return 1

    # Copy template files without build/test artifacts
    try:
        if dest_path.exists() and force:
            shutil.rmtree(dest_path)
        shutil.copytree(
            source_dir,
            dest_path,
            ignore=shutil.ignore_patterns(
                "node_modules", ".venv", "__pycache__", "*.pyc", ".git",
                "reports", "test-results", "playwright-report", "allure-results", ".pytest_cache",
                "project_state.json", "PROJECT_STATE.md", ".synapse", "*.lock", ".env", "allure-report"
            )
        )
        if template_key == "mobile":
            shutil.copy2(hub_root / "tools/perf/mobile_interrupts.py", dest_path)
    except OSError as err:
        print(f"\n{RED}[ERROR] Failed to copy template: {err}{RESET}\n")
        return 2

    # Inject canonical synapse.config.json
    try:
        cfg_dict = build_default_config(
            project_name=project_name,
            profile=profile
        )
        cfg_file = dest_path / "synapse.config.json"
        with open(cfg_file, "w", encoding="utf-8") as f:
            f.write(format_config_json(cfg_dict))
    except Exception as err:
        print(f"{YELLOW}[WARN] Could not auto-generate synapse.config.json: {err}{RESET}")

    print(f"\n{GREEN}Project scaffolded successfully: {BOLD}{project_name}{RESET}")
    print(f"   Path     : {BOLD}{dest_path.resolve()}{RESET}")
    print(f"   Template : {BOLD}{template_key}{RESET} ({TEMPLATE_MAP[template_key]})")
    print(f"   Profile  : {BOLD}{profile}{RESET}")
    print(f"\n{CYAN}Next steps:{RESET}")
    print(f"   1. cd {project_name}")
    if template_key in ("playwright", "cypress"):
        print("   2. npm install")
    if template_key == "mobile":
        print("   2. Install pytest and run pytest tests (mock by default).")
        print("      Live Appium requires Appium-Python-Client, SYNAPSE_MOBILE_MODE=device and APPIUM_SERVER_URL.")
        print("      Maestro flows are in maestro/.")
    if template_key == "performance":
        print("   2. Choose k6, Locust or JMeter. Configure an authorized test endpoint before running.")
        print("   3. Review the scripts in k6/, locust/ and jmeter/.")
        return 0
    if template_key == "playwright-python":
        print("   2. pip install -r requirements.txt (sample uses a simulated page)")
    elif template_key in ("pytest", "selenium"):
        print("   2. pip install -r requirements.txt")
    print("   3. npx @teevee98/synapse-hub verify --tier fast")
    print("   4. npx @teevee98/synapse-hub lint ./tests\n")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="synapse new",
        description="Scaffold a standardized QA automation project from template."
    )
    parser.add_argument("project_name", nargs="?", help="Target project directory name")
    parser.add_argument("--interactive", action="store_true", help="Prompt for project, template and profile")
    parser.add_argument(
        "-t", "--template",
        choices=list(TEMPLATE_MAP),
        default="playwright",
        help="Automation template stack (default: playwright)"
    )
    parser.add_argument(
        "-p", "--profile",
        choices=["starter", "standard", "enterprise"],
        default="starter",
        help="Quality gate strictness profile (default: starter)"
    )
    parser.add_argument(
        "-d", "--dir",
        dest="target_dir",
        default=None,
        help="Parent directory for the new project (default: current directory)"
    )
    parser.add_argument(
        "-f", "--force",
        action="store_true",
        help="Overwrite target directory if it already exists"
    )

    args = parser.parse_args()
    if args.interactive:
        if args.force:
            parser.error("Interactive scaffolding does not overwrite existing projects")
        try:
            args.project_name = args.project_name or input("Project name: ").strip()
            if not args.project_name or args.project_name in (".", "..") or Path(args.project_name).name != args.project_name:
                parser.error("Enter a project name without a path")
            print("Templates: " + ", ".join(TEMPLATE_MAP))
            args.template = input(f"Template [{args.template}]: ").strip().lower() or args.template
            args.profile = input(f"Profile (starter, standard, enterprise) [{args.profile}]: ").strip().lower() or args.profile
        except EOFError:
            parser.error("Incomplete interactive input")
        if args.template not in TEMPLATE_MAP or args.profile not in ("starter", "standard", "enterprise"):
            parser.error("Invalid template or profile")
    if not args.project_name:
        parser.error("project_name is required unless --interactive is used")
    ret = scaffold_project(
        project_name=args.project_name,
        template=args.template,
        profile=args.profile,
        target_dir=args.target_dir,
        force=args.force
    )
    sys.exit(ret)


if __name__ == "__main__":
    main()
