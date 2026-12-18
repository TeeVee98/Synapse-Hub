#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/init_config.py — Standardized Project Configuration Bootstrapper
----------------------------------------------------------------------
Generates a canonical .synapse.json configuration file for Spoke target projects.
Enables instant project setup with zero manual JSON authoring.

Supports:
  - Interactive questionnaire mode (project name, author, template, sample sheet)
  - Autonomous non-interactive flags (--template, --author, --sheet-name, --force, --dry-run)
  - Direct integration with template_excel_exporter and Definition-of-Done quality gates
"""
import os
import io
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:  # synapse-ignore: SWALLOWED_EXCEPTION
    pass


import os
import sys
import json
import argparse
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

# Enforce UTF-8 stdio for Windows console compatibility
if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except (OSError, ValueError) as _err:
        _ = _err
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding='utf-8')
    except (OSError, ValueError) as _err:
        _ = _err

# ANSI Color formatting
from tools.core.ansi import CYAN, GREEN, YELLOW, RED, BOLD, RESET

HUB_ROOT = Path(__file__).resolve().parent.parent.parent


def is_hub_directory(target_path: Path) -> bool:
    """Checks whether the given target path is the Synapse-Hub core repository itself."""
    try:
        resolved = target_path.resolve()
        if resolved == HUB_ROOT:
            return True
        if (resolved / "skills_manifest.json").is_file() and (resolved / "AGENTS.md").is_file():
            return True
    except (OSError, ValueError):
        return False
    return False


def get_hub_version() -> str:
    """Resolves Hub release version dynamically from package.json with fallback."""
    try:
        pkg_file = HUB_ROOT / "package.json"
        if pkg_file.is_file():
            with open(pkg_file, "r", encoding="utf-8") as f:
                return str(json.load(f).get("version", "3.2.1"))
    except (OSError, json.JSONDecodeError):
        return "3.2.1"
    return "3.2.1"


def detect_git_user_name() -> Optional[str]:
    """Attempts to auto-detect git user.name for convenient author defaulting."""
    try:
        res = subprocess.run(
            ["git", "config", "user.name"],
            capture_output=True,
            text=True,
            timeout=3
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    except (subprocess.SubprocessError, OSError):
        return None
    return None


@dataclass(frozen=True)
class DetectedStackProfileDTO:
    framework: str
    language: str
    test_dir: str
    page_dir: str
    run_cmd: str
    recommended_profile: str
    confidence_reasons: Tuple[str, ...]
    detected_ci_provider: str


@dataclass(frozen=True)
class InitWizardResultDTO:
    success: bool
    config_path: str
    ci_workflow_path: Optional[str]
    detected_stack: DetectedStackProfileDTO
    selected_profile: str
    dry_run: bool
    error_code: Optional[str] = None


def _read_text_safe(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def detect_stack_and_recommend_profile(target_dir: str) -> DetectedStackProfileDTO:
    """Inspects target directory markers for Playwright, Pytest, Cypress, or Katalon and recommends a profile."""
    root = Path(target_dir).resolve()
    reasons: List[str] = []

    detected_ci = "none"
    if (root / ".github" / "workflows").is_dir():
        detected_ci = "github"
        reasons.append("existing .github/workflows detected")
    elif (root / ".gitlab-ci.yml").is_file():
        detected_ci = "gitlab"
        reasons.append("existing .gitlab-ci.yml detected")

    pkg_text = _read_text_safe(root / "package.json")
    pyproj_text = _read_text_safe(root / "pyproject.toml")

    framework = "generic"
    language = "TypeScript / Python"
    test_dir = "tests"
    page_dir = "pages"
    run_cmd = "npm test"

    prj_files = list(root.glob("*.prj"))
    has_katalon_dirs = (root / "Keywords").is_dir() and (root / "Profiles").is_dir()
    has_katalon_scripts = (root / "Scripts").is_dir() and any(root.glob("Scripts/**/*.groovy"))
    if prj_files or has_katalon_dirs or has_katalon_scripts:
        framework = "katalon"
        language = "Groovy"
        test_dir = "Scripts"
        page_dir = "Keywords/pages" if (root / "Keywords" / "pages").is_dir() else "Keywords"
        run_cmd = "katalonc -noSplash -runMode=console"
        reasons.append("Katalon Studio project markers detected")
    elif (
        (root / "playwright.config.ts").is_file()
        or (root / "playwright.config.js").is_file()
        or (root / "playwright.config.mjs").is_file()
        or "@playwright/test" in pkg_text
    ):
        framework = "playwright"
        is_ts = (root / "playwright.config.ts").is_file() or (root / "tsconfig.json").is_file()
        language = "TypeScript" if is_ts else "JavaScript"
        test_dir = "tests" if (root / "tests").is_dir() else "e2e"
        page_dir = "src/pages" if (root / "src" / "pages").is_dir() else "pages"
        run_cmd = "npx playwright test --project=chromium"
        reasons.append("Playwright configuration or dependency detected")
    elif (
        (root / "cypress.config.ts").is_file()
        or (root / "cypress.config.js").is_file()
        or (root / "cypress.config.mjs").is_file()
        or '"cypress"' in pkg_text
    ):
        framework = "cypress"
        is_ts = (root / "cypress.config.ts").is_file() or (root / "tsconfig.json").is_file()
        language = "TypeScript" if is_ts else "JavaScript"
        test_dir = "cypress/e2e"
        page_dir = "cypress/pages"
        run_cmd = "npx cypress run --headless"
        reasons.append("Cypress configuration or dependency detected")
    elif (
        (root / "pytest.ini").is_file()
        or (root / "conftest.py").is_file()
        or "pytest" in pyproj_text.lower()
        or any(root.glob("test_*.py"))
        or any((root / "tests").glob("test_*.py")) if (root / "tests").is_dir() else False
    ):
        framework = "pytest"
        language = "Python"
        test_dir = "tests"
        page_dir = "pages"
        run_cmd = "pytest tests/ -v"
        reasons.append("Pytest configuration or test files detected")
    else:
        reasons.append("No framework-specific markers detected; using generic starter baseline")

    has_pom_dir = (root / page_dir).is_dir()
    if has_pom_dir:
        reasons.append(f"POM directory '{page_dir}' detected")

    if framework != "generic" and detected_ci != "none" and has_pom_dir:
        recommended = "enterprise"
    elif framework != "generic" and (detected_ci != "none" or has_pom_dir or framework == "katalon"):
        recommended = "standard"
    else:
        recommended = "starter"

    return DetectedStackProfileDTO(
        framework=framework,
        language=language,
        test_dir=test_dir,
        page_dir=page_dir,
        run_cmd=run_cmd,
        recommended_profile=recommended,
        confidence_reasons=tuple(reasons),
        detected_ci_provider=detected_ci,
    )


def build_ci_workflow_content(
    stack: DetectedStackProfileDTO,
    profile: str,
    ci_provider: str = "github",
) -> Tuple[str, str]:
    """Returns (relative_workflow_path, yaml_content) with pinned actions and Synapse quality gates."""
    provider = (ci_provider or "github").strip().lower()
    if provider not in ("github", "gitlab"):
        raise ValueError(f"Unsupported CI provider '{ci_provider}'. Expected 'github' or 'gitlab'.")

    strict_flag = "--strict" if profile in ("standard", "enterprise") else ""
    lint_cmd = f"npx --yes @teevee98/synapse-hub lint {stack.test_dir} {strict_flag}".strip()

    if provider == "github":
        setup_runtime = (
            "      - name: Setup Python\n"
            "        uses: actions/setup-python@v5\n"
            "        with:\n"
            "          python-version: '3.11'\n"
            if stack.framework == "pytest"
            else "      - name: Setup Node.js\n"
            "        uses: actions/setup-node@v4\n"
            "        with:\n"
            "          node-version: '20'\n"
        )
        install_step = {
            "playwright": "      - name: Install Playwright\n        run: npm ci && npx playwright install --with-deps chromium\n",
            "cypress": "      - name: Install Dependencies\n        run: npm ci\n",
            "pytest": "      - name: Install Python Dependencies\n        run: python -m pip install -U pip pytest\n",
            "katalon": "      - name: Verify Katalon Runtime\n        run: echo 'Ensure Katalon Runtime Engine (KRE) is available in runner'\n",
            "generic": "      - name: Install Dependencies\n        run: echo 'Install project dependencies'\n",
        }.get(stack.framework, "")
        yaml_body = (
            "# Auto-generated by `synapse-hub init`\n"
            f"name: Synapse QA Quality Gates ({stack.framework})\n\n"
            "on:\n"
            "  pull_request:\n"
            "  push:\n"
            "    branches: [main]\n\n"
            "jobs:\n"
            "  synapse-qa-gates:\n"
            "    runs-on: ubuntu-latest\n"
            "    steps:\n"
            "      - name: Checkout\n"
            "        uses: actions/checkout@v4\n"
            f"{setup_runtime}"
            "      - name: Cache Synapse Static Analysis Cache\n"
            "        uses: actions/cache@v4\n"
            "        with:\n"
            "          path: .synapse/runtime/cache\n"
            "          key: synapse-cache-${{ runner.os }}-${{ github.sha }}\n"
            "          restore-keys: |\n"
            "            synapse-cache-${{ runner.os }}-\n"
            "      - name: Synapse Hub Static QA Gate\n"
            f"        run: {lint_cmd}\n"
            f"{install_step}"
            f"      - name: Run {stack.framework} Test Suite\n"
            f"        run: {stack.run_cmd}\n"
        )
        return (".github/workflows/synapse-qa-gates.yml", yaml_body)

    image = "python:3.11-slim" if stack.framework == "pytest" else "node:20-bullseye"
    gitlab_yaml = (
        "# Auto-generated by `synapse-hub init`\n"
        "stages:\n"
        "  - qa-gates\n"
        "  - test\n\n"
        "synapse_lint:\n"
        "  stage: qa-gates\n"
        "  image: node:20-bullseye\n"
        "  cache:\n"
        "    key: synapse-qa-cache\n"
        "    paths:\n"
        "      - .synapse/runtime/cache\n"
        "  script:\n"
        f"    - {lint_cmd}\n\n"
        f"{stack.framework}_suite:\n"
        "  stage: test\n"
        f"  image: {image}\n"
        "  script:\n"
        f"    - {stack.run_cmd}\n"
    )
    return (".gitlab-ci.synapse.yml", gitlab_yaml)


def run_init_wizard(
    target_dir: str = ".",
    profile: Optional[str] = None,
    ci_provider: str = "github",
    interactive: bool = False,
    dry_run: bool = False,
    force: bool = False,
    as_json: bool = False,
    author: Optional[str] = None,
    project_name: Optional[str] = None,
    template_path: Optional[str] = None,
    sample_sheet: Optional[str] = None,
    module_code: Optional[str] = None,
    module_name: Optional[str] = None,
    default_output_dir: Optional[str] = None,
) -> InitWizardResultDTO:
    """Executes the short interactive or non-interactive init wizard producing .synapse.json and optional CI workflow."""
    target_path = Path(target_dir).resolve()
    config_file = target_path / ".synapse.json"
    stack = detect_stack_and_recommend_profile(str(target_path))

    if not dry_run and is_hub_directory(target_path):
        return InitWizardResultDTO(
            success=False,
            config_path=str(config_file),
            ci_workflow_path=None,
            detected_stack=stack,
            selected_profile=profile or stack.recommended_profile,
            dry_run=dry_run,
            error_code="HUB_CWD_BLOCKED",
        )

    if config_file.exists() and not force and not dry_run:
        return InitWizardResultDTO(
            success=False,
            config_path=str(config_file),
            ci_workflow_path=None,
            detected_stack=stack,
            selected_profile=profile or stack.recommended_profile,
            dry_run=dry_run,
            error_code="CONFIG_ALREADY_EXISTS",
        )

    chosen_profile = (profile or stack.recommended_profile).strip().lower()
    chosen_ci = (ci_provider or "github").strip().lower()
    chosen_author = author or detect_git_user_name() or "QA Engineer"
    chosen_project = project_name or target_path.name

    if interactive:
        if not as_json:
            print(f"\n{BOLD}{CYAN}=== SYNAPSE HUB INIT WIZARD (Detected: {stack.framework} / {stack.language}) ==={RESET}")
            print(f"Recommended profile: {BOLD}{stack.recommended_profile}{RESET} (Press Enter to accept defaults)\n")
        try:
            ans_profile = input(f"1. Quality profile (starter/standard/enterprise) [{chosen_profile}]: ").strip().lower()
            if ans_profile in ("starter", "standard", "enterprise"):
                chosen_profile = ans_profile

            ans_ci = input(f"2. Generate CI workflow (github/gitlab/none) [{chosen_ci}]: ").strip().lower()
            if ans_ci in ("github", "gitlab", "none"):
                chosen_ci = ans_ci

            ans_author = input(f"3. QA Lead / Author [{chosen_author}]: ").strip()
            if ans_author:
                chosen_author = ans_author
        except (EOFError, KeyboardInterrupt):
            return InitWizardResultDTO(
                success=False,
                config_path=str(config_file),
                ci_workflow_path=None,
                detected_stack=stack,
                selected_profile=chosen_profile,
                dry_run=dry_run,
                error_code="USER_CANCELLED",
            )

    if chosen_profile not in ("starter", "standard", "enterprise"):
        chosen_profile = stack.recommended_profile
    if chosen_ci not in ("github", "gitlab", "none"):
        raise ValueError(f"Unsupported CI provider '{chosen_ci}'. Expected 'github', 'gitlab', or 'none'.")

    config_data = build_default_config(
        project_name=chosen_project,
        author=chosen_author,
        tester=chosen_author,
        template_path=template_path or "",
        sample_sheet=sample_sheet or "Test Cases",
        module_code=module_code or "MOD",
        module_name=module_name or "General Module",
        default_output_dir=default_output_dir or "reports",
        profile=chosen_profile,
    )
    config_data["project"]["framework"] = stack.framework
    config_data["project"]["language"] = stack.language
    config_data["project"]["test_dir"] = stack.test_dir
    config_data["project"]["page_dir"] = stack.page_dir

    ci_rel_path: Optional[str] = None
    ci_yaml: Optional[str] = None
    ci_abs_path: Optional[str] = None
    if chosen_ci in ("github", "gitlab"):
        ci_rel_path, ci_yaml = build_ci_workflow_content(stack, chosen_profile, ci_provider=chosen_ci)
        ci_abs_path = str(target_path / ci_rel_path)

    if not dry_run:
        os.makedirs(target_path, exist_ok=True)
        config_file.write_text(format_config_json(config_data), encoding="utf-8", newline="\n")
        if ci_abs_path and ci_yaml is not None:
            ci_target = Path(ci_abs_path)
            ci_target.parent.mkdir(parents=True, exist_ok=True)
            if not ci_target.exists() or force:
                ci_target.write_text(ci_yaml, encoding="utf-8", newline="\n")

    return InitWizardResultDTO(
        success=True,
        config_path=str(config_file),
        ci_workflow_path=ci_abs_path,
        detected_stack=stack,
        selected_profile=chosen_profile,
        dry_run=dry_run,
    )


def format_config_json(config_data: Dict[str, Any]) -> str:
    """Formats configuration dictionary into canonical indented JSON."""
    return json.dumps(config_data, indent=2, ensure_ascii=False) + "\n"


def build_default_config(
    project_name: str = "Enterprise-QA-Project",
    author: str = "QA Engineer",
    tester: str = "QA Engineer",
    template_path: str = "",
    sample_sheet: str = "Test Cases",
    module_code: str = "MOD",
    module_name: str = "General Module",
    default_output_dir: str = "reports",
    version: Optional[str] = None,
    profile: str = "enterprise"
) -> Dict[str, Any]:
    """Constructs the canonical .synapse.json dictionary schema supporting starter, standard, enterprise profiles."""
    hub_ver = version or get_hub_version()
    profile_key = (profile or "enterprise").lower()

    if profile_key == "starter":
        qg = {
            "profile": "starter",
            "ceremony_level": "minimal",
            "mutation_min_score": 0,
            "gates": {
                "gate_1_bom_check": True,
                "gate_2_path_portability": False,
                "gate_3_clean_pom": False,
                "gate_4_ai_docs_lint": False,
                "gate_5_cleanup_blacklist": False,
                "gate_6_credential_security": True,
                "gate_7_infer_linter": True,
                "gate_8_micro_mutator": False,
                "gate_9_skill_collision": False,
                "gate_10_performance_sla": False,
                "gate_11_token_reduction": False
            }
        }
        linter = {
            "enabled": True,
            "strict": False,
            "format": "text",
            "exclude_paths": [".git", ".synapse", "node_modules", "templates", "reports"],
            "disabled_rules": []
        }
    elif profile_key == "standard":
        qg = {
            "profile": "standard",
            "ceremony_level": "standard",
            "mutation_min_score": 50,
            "gates": {
                "gate_1_bom_check": True,
                "gate_2_path_portability": True,
                "gate_3_clean_pom": True,
                "gate_4_ai_docs_lint": False,
                "gate_5_cleanup_blacklist": True,
                "gate_6_credential_security": True,
                "gate_7_infer_linter": True,
                "gate_8_micro_mutator": False,
                "gate_9_skill_collision": False,
                "gate_10_performance_sla": False,
                "gate_11_token_reduction": False
            }
        }
        linter = {
            "enabled": True,
            "strict": True,
            "format": "text",
            "exclude_paths": [".git", ".synapse", "node_modules", "templates", "reports"],
            "disabled_rules": []
        }
    else:  # enterprise
        qg = {
            "profile": "enterprise",
            "ceremony_level": "enterprise",
            "mutation_min_score": 80,
            "gates": {
                "gate_1_bom_check": True,
                "gate_2_path_portability": True,
                "gate_3_clean_pom": True,
                "gate_4_ai_docs_lint": True,
                "gate_5_cleanup_blacklist": True,
                "gate_6_credential_security": True,
                "gate_7_infer_linter": True,
                "gate_8_micro_mutator": True,
                "gate_9_skill_collision": True,
                "gate_10_performance_sla": True,
                "gate_11_token_reduction": True
            }
        }
        linter = {
            "enabled": True,
            "strict": True,
            "format": "text",
            "exclude_paths": [".git", ".synapse", "node_modules", "templates", "reports"],
            "disabled_rules": []
        }

    return {
        "$schema": "https://raw.githubusercontent.com/TeeVee98/Synapse-Hub/main/docs/schemas/synapse.config.schema.json",
        "version": hub_ver,
        "project": {
            "name": project_name,
            "author": author,
            "tester": tester,
            "description": f"Automated & Manual QA Workspace for {project_name}"
        },
        "testcase_export": {
            "template_path": template_path,
            "sample_sheet": sample_sheet,
            "default_output_dir": default_output_dir,
            "module_code": module_code,
            "module_name": module_name
        },
        "quality_gates": qg,
        "infer_linter": linter
    }


def init_config(
    target_dir: str = ".",
    project_name: Optional[str] = None,
    author: Optional[str] = None,
    tester: Optional[str] = None,
    template_path: Optional[str] = None,
    sample_sheet: Optional[str] = None,
    module_code: Optional[str] = None,
    module_name: Optional[str] = None,
    default_output_dir: Optional[str] = None,
    force: bool = False,
    dry_run: bool = False,
    interactive: bool = False,
    profile: str = "enterprise"
) -> int:
    """
    Initializes or updates the .synapse.json file in the given target directory.
    Returns 0 on success, non-zero on failure.
    """
    target_path = Path(target_dir).resolve()
    target_file = target_path / ".synapse.json"

    # Hub CWD Confusion Guard (Anti-Pattern Rule 7 & 8)
    if not dry_run and is_hub_directory(target_path):
        print(f"\n{YELLOW}⚠️  [CWD CONFUSION GUARD] Thư mục mục tiêu là Synapse-Hub (Skill Hub trung tâm), không phải dự án Spoke.{RESET}")
        print("  Synapse-Hub đã sử dụng synapse.config.json và không nên khởi tạo file .synapse.json tại đây.")
        print(f"👉 Vui lòng chỉ định đường dẫn dự án mục tiêu: {BOLD}agent-qa init-config <duong_dan_du_an>{RESET}\n")
        return 1

    # Default project name from directory name if not provided
    inferred_project_name = project_name or target_path.name
    inferred_author = author or detect_git_user_name() or "QA Engineer"
    inferred_tester = tester or inferred_author
    inferred_template = template_path or ""
    inferred_sheet = sample_sheet or "Test Cases"
    inferred_mod_code = module_code or "MOD"
    inferred_mod_name = module_name or "General Module"
    inferred_out_dir = default_output_dir or "reports"

    # Check interactive terminal condition
    is_interactive_terminal = hasattr(sys.stdin, "isatty") and sys.stdin.isatty() and not os.environ.get("CI") and not os.environ.get("SYNAPSE_NON_INTERACTIVE")
    should_prompt = interactive or (is_interactive_terminal and not any([project_name, author, template_path, sample_sheet]))

    if should_prompt:
        print(f"\n{BOLD}{CYAN}======================================================================{RESET}")
        print(f"{BOLD}{CYAN}    🧠 SYNAPSE HUB — KHỞI TẠO CẤU HÌNH DỰ ÁN (.synapse.json)           {RESET}")
        print(f"{BOLD}{CYAN}======================================================================{RESET}")
        print("Hãy trả lời các câu hỏi ngắn dưới đây để thiết lập dự án Spoke chuẩn hóa:")
        print(f"(Nhấn {BOLD}Enter{RESET} để chấp nhận giá trị gợi ý mặc định trong ngoặc)\n")

        try:
            val_p = input(f"1. Tên dự án [{BOLD}{inferred_project_name}{RESET}]: ").strip()
            if val_p:
                inferred_project_name = val_p

            val_a = input(f"2. Tác giả / QA Lead [{BOLD}{inferred_author}{RESET}]: ").strip()
            if val_a:
                inferred_author = val_a
                inferred_tester = val_a

            val_t = input("3. Đường dẫn file template Excel (để trống nếu dùng layout chuẩn Hub): ").strip()
            if val_t:
                inferred_template = val_t

            val_s = input(f"4. Tên worksheet mẫu trong template [{BOLD}{inferred_sheet}{RESET}]: ").strip()
            if val_s:
                inferred_sheet = val_s
        except (EOFError, KeyboardInterrupt):
            print(f"\n{YELLOW}Đã hủy khởi tạo cấu hình.{RESET}")
            return 1

    config_data = build_default_config(
        project_name=inferred_project_name,
        author=inferred_author,
        tester=inferred_tester,
        template_path=inferred_template,
        sample_sheet=inferred_sheet,
        module_code=inferred_mod_code,
        module_name=inferred_mod_name,
        default_output_dir=inferred_out_dir,
        profile=profile
    )

    formatted_json = format_config_json(config_data)

    if dry_run:
        print(f"\n{YELLOW}🔍 [DRY-RUN] Xem trước nội dung cấu hình cho '{target_file}':{RESET}\n")
        print(formatted_json)
        print(f"{GREEN}✅ Chạy thử nghiệm thành công (không ghi file thực tế).{RESET}\n")
        return 0

    if target_file.exists() and not force:
        print(f"\n{YELLOW}⚠️  File cấu hình đã tồn tại tại:{RESET} {target_file}")
        print(f"👉 Để ghi đè cấu hình mới, vui lòng thêm cờ {BOLD}--force{RESET} (hoặc {BOLD}-f{RESET}).\n")
        print(f"Ví dụ: {BOLD}agent-qa init-config --force{RESET}\n")
        return 1

    try:
        os.makedirs(target_path, exist_ok=True)
        with open(target_file, "w", encoding="utf-8") as f:
            f.write(formatted_json)
    except OSError as err:
        print(f"\n{RED}❌ Không thể ghi file cấu hình tại {target_file}: {err}{RESET}")
        return 2

    print(f"\n{GREEN}✅ Khởi tạo thành công file cấu hình chuẩn hóa:{RESET}")
    print(f"   📂 Đường dẫn: {BOLD}{target_file}{RESET}")
    print(f"   🏷️  Dự án    : {BOLD}{inferred_project_name}{RESET}")
    print(f"   👤 Tác giả  : {BOLD}{inferred_author}{RESET}")
    if inferred_template:
        print(f"   📊 Template : {BOLD}{inferred_template}{RESET} (Sheet: {inferred_sheet})")
    else:
        print("   📊 Template : (Mặc định Hub 12 cột — bạn có thể thêm đường dẫn template sau)")
    print(f"\n{CYAN}💡 Bước Tiếp Theo:{RESET}")
    print("   1. Chạy xuất test cases Markdown sang Excel tự động áp dụng template:")
    print(f"      👉 {BOLD}agent-qa export-excel docs/TEST_CASES.md{RESET}")
    print("   2. Chạy kiểm tra 10 Quality Gates cho dự án:")
    print(f"      👉 {BOLD}agent-qa verify{RESET}\n")
    return 0


initialize_config = init_config


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="agent-qa init",
        description="Interactive project setup wizard: auto-detects Playwright/Pytest/Cypress/Katalon, suggests profile, writes .synapse.json and ready-to-run CI workflow."
    )
    parser.add_argument("target_dir", nargs="?", default=".", help="Target project directory (default: .)")
    parser.add_argument("-t", "--template", dest="template_path", default=None, help="Path to Excel template (.xlsx)")
    parser.add_argument("-a", "--author", default=None, help="Author / QA Lead name")
    parser.add_argument("--tester", default=None, help="Tester name")
    parser.add_argument("-s", "--sheet-name", dest="sample_sheet", default=None, help="Sample worksheet name (default: Test Cases)")
    parser.add_argument("-p", "--project-name", default=None, help="Project name (default: directory name)")
    parser.add_argument("--module-code", default="MOD", help="Module code prefix (default: MOD)")
    parser.add_argument("--module-name", default="General Module", help="Module name (default: General Module)")
    parser.add_argument("--out-dir", dest="default_output_dir", default="reports", help="Default reports output directory")
    parser.add_argument("-f", "--force", action="store_true", help="Overwrite existing .synapse.json and CI workflow")
    parser.add_argument("--dry-run", action="store_true", help="Preview generated configuration without writing files")
    parser.add_argument("-i", "--interactive", action="store_true", help="Enable interactive 3-step setup wizard")
    parser.add_argument("--non-interactive", "--yes", "-y", action="store_true", dest="non_interactive", help="Run non-interactively using auto-detected stack defaults")
    parser.add_argument("-P", "--profile", choices=["starter", "standard", "enterprise"], default=None, help="Quality gate profile (starter, standard, enterprise)")
    parser.add_argument("--ci", choices=["github", "gitlab", "none"], default="github", help="Generate ready-to-run CI workflow (github, gitlab, none)")
    parser.add_argument("--json", action="store_true", dest="json_output", help="Emit machine-readable JSON result")

    args = parser.parse_args()

    is_tty = hasattr(sys.stdin, "isatty") and sys.stdin.isatty() and not os.environ.get("CI") and not os.environ.get("SYNAPSE_NON_INTERACTIVE")
    use_interactive = bool(args.interactive or (is_tty and not args.non_interactive and not args.json_output))

    result = run_init_wizard(
        target_dir=args.target_dir,
        profile=args.profile,
        ci_provider=args.ci,
        interactive=use_interactive,
        dry_run=args.dry_run,
        force=args.force,
        as_json=args.json_output,
        author=args.author,
        project_name=args.project_name,
        template_path=args.template_path,
        sample_sheet=args.sample_sheet,
        module_code=args.module_code,
        module_name=args.module_name,
        default_output_dir=args.default_output_dir,
    )

    if args.json_output:
        print(json.dumps(asdict(result), indent=2, ensure_ascii=False))
        sys.exit(0 if result.success else 1)

    if not result.success:
        if result.error_code == "HUB_CWD_BLOCKED":
            print(f"\n{YELLOW}[CWD CONFUSION GUARD] Target directory is Synapse-Hub itself, not a spoke project.{RESET}")
            print(f"  Run with a target directory: {BOLD}synapse-hub init <target_project_dir>{RESET}\n")
        elif result.error_code == "CONFIG_ALREADY_EXISTS":
            print(f"\n{YELLOW}[EXISTS] Config already exists at {result.config_path}. Re-run with --force to overwrite.{RESET}\n")
        else:
            print(f"\n{YELLOW}[ABORTED] Init wizard exited with status: {result.error_code}{RESET}\n")
        sys.exit(1)

    mode_label = "[DRY-RUN] " if result.dry_run else ""
    print(f"\n{GREEN}{mode_label}Synapse Hub Init Complete:{RESET}")
    print(f"  Stack    : {BOLD}{result.detected_stack.framework}{RESET} ({result.detected_stack.language})")
    print(f"  Profile  : {BOLD}{result.selected_profile}{RESET}")
    print(f"  Config   : {BOLD}{result.config_path}{RESET}")
    if result.ci_workflow_path:
        print(f"  CI Gate  : {BOLD}{result.ci_workflow_path}{RESET}")
    print(f"  Next     : {CYAN}synapse-hub lint {result.detected_stack.test_dir} && synapse-hub roi .{RESET}\n")
    sys.exit(0)


if __name__ == "__main__":
    main()
