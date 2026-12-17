#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Enterprise Agent-Skills Hub Distribution Packager
================================================
Packages the complete, clean repository into a release-ready zip file (agent-skills.zip).
Ensures 100% inclusion of all mandatory folders:
  - .agents/    (skills, rules, workflows, agents)
  - docs/       (ARCHITECTURE.md, CLI_REFERENCE.md, CONTRIBUTING.md)
  - scripts/    (install.ps1, setup.sh, lint_skills.ps1)
  - templates/  (PROJECT_AI_GUIDE_TEMPLATE.md)
  - tools/      (all CLI tools and utilities)
  - root configs (README.md, AGENTS.md, pyproject.toml, requirements.txt, skills_manifest.json)

Excludes ephemeral clutter (.git, .venv, __pycache__, reports, temp files).
"""

import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

# Enforce UTF-8 stdout encoding for Windows console compatibility
if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

REPO_ROOT = Path(__file__).resolve().parent.parent

EXCLUDE_DIRS = {
    ".git",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".idea",
    ".vscode",
    "agent_qa.egg-info",
    "synapse_hub.egg-info",
    "archive",
    "reports",
    "Reports",
    "TestReports",
    "test-results",
    "allure-results",
    "allure-report",
    "Screenshots",
    "screenshots",
    "dist",
    "build",
    "node_modules",
    ".agent_memory",
    ".synapse",
    "graphify-out",
    "claude-ecosystem-repos",
    "reference_repos",
    "scratch",
    ".cache",
    ".sandbox_snapshots",
    ".zcode",
}

EXCLUDE_EXTS = {
    ".pyc",
    ".pyo",
    ".pyd",
    ".log",
    ".tmp",
    ".bak",
    ".zip",
    ".db",
    ".sqlite",
    ".sqlite3",
    ".lock",
}

EXCLUDE_FILES = {
    ".DS_Store",
    "Thumbs.db",
    "desktop.ini",
    "repo_map.txt",
    "repo_map.json",
    "decisions.tsv",
    "PROJECT_STATE.md",
}

MANDATORY_CHECKS = [
    "docs/ARCHITECTURE.md",
    "docs/CLI_REFERENCE.md",
    "scripts/install.ps1",
    "scripts/setup.sh",
    "templates/PROJECT_AI_GUIDE_TEMPLATE.md",
    "templates/PROJECT_STATE_TEMPLATE.md",
    "templates/ai_bridges/cursor_synapse_qa.mdc",
    "templates/ai_bridges/CLAUDE.md",
    "templates/ai_bridges/copilot-instructions.md",
    "templates/ai_bridges/windsurfrules",
    "README.md",
    "AGENTS.md",
    "action.yml",
    ".pre-commit-hooks.yaml",
    "synapse.config.json",
    "package.json",
    "bin/agent-qa.js",
    ("tools/lint/infer_linter.py", "tools/infer_linter.py"),
    ("tools/core/verify_all.py", "tools/verify_all.py"),
    ("tools/core/analyze_project.py", "tools/analyze_project.py"),
    ("tools/core/setup_project.py", "tools/setup_project.py"),
    ("tools/heal/auto_heal.py", "tools/auto_heal.py"),
    ("tools/core/project_state.py", "tools/project_state.py"),
    ("tools/security/safety_firewall.py", "tools/safety_firewall.py"),
    ("tools/api/api_drift_sentinel.py", "tools/api_drift_sentinel.py"),
    ("tools/mcp/mcp_server.py", "tools/mcp_server.py"),
    ("tools/lint/micro_mutator.py", "tools/micro_mutator.py"),
    ("tools/heal/heal_pr_automator.py", "tools/heal_pr_automator.py"),
    ("tools/orchestration/matrix_sharder.py", "tools/matrix_sharder.py"),
    "tools/browser_helpers.js",
    ("tools/hub/config_decoupler.py", "tools/config_decoupler.py"),
    ("tools/transpiler/omni_emitter.py", "tools/omni_emitter.py"),
    ("tools/transpiler/omni_parser.py", "tools/omni_parser.py"),
    ("tools/transpiler/omni_transpiler.py", "tools/omni_transpiler.py"),
    ("tools/transpiler/universal_ir.py", "tools/universal_ir.py"),
]


def generate_spec_file() -> Path:
    """Generates the enterprise PyInstaller spec file (omni-qc.spec) for Single-Binary distribution."""
    spec_path = REPO_ROOT / "omni-qc.spec"
    spec_content = """# -*- mode: python ; coding: utf-8 -*-
import sys
import os

block_cipher = None
repo_root = os.path.abspath(SPECPATH)

datas = [
    (os.path.join(repo_root, 'tools'), 'tools'),
    (os.path.join(repo_root, '.agents'), '.agents'),
    (os.path.join(repo_root, 'templates'), 'templates'),
    (os.path.join(repo_root, 'skills_manifest.json'), '.'),
]

hiddenimports = [
    'sqlite3',
    'json',
    'math',
    're',
    'dataclasses',
    'enum',
    'typing',
    'collections',
    'argparse',
    'pathlib',
    'subprocess',
    'tempfile',
    'tools.universal_ir',
    'tools.omni_parser',
    'tools.omni_emitter',
    'tools.omni_transpiler',
    'tools.config_decoupler',
    'tools.cache_resolver',
    'tools.auto_heal',
    'tools.micro_mutator',
    'tools.verify_all',
]

a = Analysis(
    [os.path.join(repo_root, 'tools', 'cli.py')],
    pathex=[repo_root, os.path.join(repo_root, 'tools')],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'matplotlib', 'numpy', 'scipy', 'pandas'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='omni-qc',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
"""
    with open(spec_path, "w", encoding="utf-8") as f:
        f.write(spec_content)
    print(f"📄 Generated PyInstaller spec: {spec_path.name}")
    return spec_path


def build_binary() -> Path:
    """Builds the single-file binary executable (omni-qc.exe / omni-qc) via PyInstaller."""
    import subprocess
    import shutil

    spec_path = generate_spec_file()
    dist_dir = REPO_ROOT / "dist"
    dist_dir.mkdir(parents=True, exist_ok=True)

    bat_path = dist_dir / "omni-qc.bat"
    bat_content = """@echo off
setlocal
set "SCRIPT_DIR=%~dp0.."
python "%SCRIPT_DIR%\\tools\\cli.py" %*
"""
    with open(bat_path, "w", encoding="utf-8") as bf:
        bf.write(bat_content)

    sh_path = dist_dir / "omni-qc"
    sh_content = """#!/usr/bin/env sh
SCRIPT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
exec python3 "$SCRIPT_DIR/tools/cli.py" "$@"
"""
    with open(sh_path, "w", encoding="utf-8") as sf:
        sf.write(sh_content)
    try:
        os.chmod(sh_path, 0o755)
    except Exception:
        pass

    print("🔨 Checking for PyInstaller compilation toolchain...")
    pyinstaller_exe = shutil.which("pyinstaller")

    if pyinstaller_exe:
        print("⚡ Running PyInstaller single-file build...")
        cmd = [pyinstaller_exe, "--clean", "--noconfirm", str(spec_path)]
        res = subprocess.run(cmd, cwd=REPO_ROOT)
        if res.returncode == 0:
            exe_ext = ".exe" if sys.platform == "win32" else ""
            target_bin = dist_dir / f"omni-qc{exe_ext}"
            print(f"✅ [BINARY COMPILED] Single portable executable ready: {target_bin}")
            return target_bin
        else:
            print("⚠️ PyInstaller compilation failed. Falling back to portable distribution launcher.")
    else:
        print("💡 PyInstaller is not installed in the local environment.")
        print(f"✅ Generated portable launchers in {dist_dir}/ (omni-qc.bat & omni-qc).")
        print("👉 To compile full native binary: pip install pyinstaller && python scripts/package_dist.py --binary")

    return dist_dir / ("omni-qc.bat" if sys.platform == "win32" else "omni-qc")


def create_package(output_zip: str = "agent-skills.zip") -> Path:
    out_path = Path(output_zip).resolve() if os.path.isabs(str(output_zip)) else REPO_ROOT / output_zip
    print(f"📦 Packaging Enterprise Agent-Skills Hub into: {out_path.name}")
    print("=" * 60)

    total_files = 0
    total_size = 0

    with zipfile.ZipFile(out_path, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for root, dirs, files in os.walk(REPO_ROOT):
            # Prune excluded directories
            dirs[:] = [
                d for d in dirs
                if d not in EXCLUDE_DIRS
                and not d.startswith(".temp-")
                and not d.endswith(".egg-info")
                and not d.startswith(("synapse_hub-", "synapse-hub-"))
            ]

            rel_root = Path(root).relative_to(REPO_ROOT)
            if any(part in EXCLUDE_DIRS or part.endswith(".egg-info") or part.startswith(("synapse_hub-", "synapse-hub-")) for part in rel_root.parts):
                continue

            for file_name in files:
                if file_name in EXCLUDE_FILES:
                    continue
                if any(file_name.endswith(ext) for ext in EXCLUDE_EXTS):
                    continue
                if file_name == output_zip or file_name == out_path.name:
                    continue

                full_path = Path(root) / file_name
                try:
                    if not full_path.exists():
                        continue
                    rel_path = full_path.relative_to(REPO_ROOT)
                    arc_name = rel_path.as_posix()

                    zf.write(full_path, arcname=arc_name)
                    total_files += 1
                    total_size += full_path.stat().st_size
                except (FileNotFoundError, OSError):
                    # Handle transient build files or race conditions
                    continue

    zip_size_mb = out_path.stat().st_size / (1024 * 1024)
    print("✅ Packaging complete:")
    print(f"   • Total files packaged : {total_files}")
    print(f"   • Uncompressed size    : {total_size / (1024 * 1024):.2f} MB")
    print(f"   • Archive size (.zip)  : {zip_size_mb:.2f} MB")

    # Verify mandatory files
    print("\n🔍 Verifying mandatory files inside archive:")
    with zipfile.ZipFile(out_path, mode="r") as zf:
        namelist = set(zf.namelist())
        all_ok = True
        for chk in MANDATORY_CHECKS:
            if isinstance(chk, tuple):
                if any(alt in namelist for alt in chk):
                    matched = next(alt for alt in chk if alt in namelist)
                    print(f"   [PASS] {matched}")
                else:
                    print(f"   [FAIL] Missing: {' or '.join(chk)}")
                    all_ok = False
            else:
                if chk in namelist:
                    print(f"   [PASS] {chk}")
                else:
                    print(f"   [FAIL] Missing: {chk}")
                    all_ok = False

    if not all_ok:
        print("\n❌ Error: Archive is missing critical files!")
        sys.exit(1)

    print(f"\n✨ Archive is 100% intact and ready for distribution: {out_path}")
    return out_path


# Research harnesses and prompt optimizers are opt-in. Shared dependencies
# always take precedence over this list when a core workflow imports them.
_EXPERIMENTAL = {
    "tools/ai/agent_aut_harness.py", "tools/ai/textgrad_optimizer.py",
    "tools/context/benchmark_swarm_context.py", "tools/context/distill_corpus_benchmark.py",
    "tools/context/paired_provider_benchmark.py", "tools/heal/assertion_optimizer.py",
    "tools/lint/benchmark_decontaminator.py", "tools/lint/mipro_assertion_tuner.py",
    "tools/orchestration/browsergym_eval.py", "tools/orchestration/synapse_qa_bench.py",
    "tools/orchestration/typed_prompt_signatures.py",
}


def _runtime_entries() -> set[str]:
    """Cover subprocess calls and the extension's actual staging list in addition to imports."""
    profile = json.loads((REPO_ROOT / "tools/TOOL_CORE_PROFILE.json").read_text(encoding="utf-8"))
    paths = {cmd.split()[1] for cmd in profile["categories"]["cli"]}
    paths.update({
        "tools/core/cli.py", "tools/core/debug_crumbs.py", "tools/core/session_snapshot.py",
        "tools/hub/sync_schemas.py", "tools/design/mechanical_ui_gate.py", "tools/lint/lint_ai_docs.py",
        "tools/lint/skill_collision_guard.py", "tools/lint/validate_skills_schema.py",
        "tools/report/github_pr_annotator.py", "tools/report/sarif_exporter.py", "tools/security/cvss_calculator.py",
    })
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / "runtime"
        subprocess.run(["node", "editors/vscode/scripts/stageRuntime.js", str(stage)],
                       cwd=REPO_ROOT, check=True, capture_output=True)
        runtime = json.loads((stage / "runtime.json").read_text(encoding="utf-8"))
        paths.update(p for p in runtime["hashes"] if p.endswith(".py"))
    return paths


def _tool_bundles() -> dict[str, set[str]]:
    """Partition Python sources once. Only ship tracked runtime assets and the npm allowlist."""
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from tools import _MERGED_IMPORTS
    from tools.lint.npm_package_budget_sentinel import (
        CORE_ENTRYPOINT_FILES,
        audit_runtime_boundary,
        inspect_npm_pack_payload,
    )

    tracked = subprocess.check_output(
        ["git", "ls-files", "-z"],
        cwd=REPO_ROOT,
    ).decode("utf-8").split("\0")
    files = {p for p in tracked if p.startswith(("tools/", "synapse/", "editors/vscode/")) and (REPO_ROOT / p).is_file()}
    modules = {p for p in files if p.startswith("tools/") and p.endswith(".py")}
    npm = {item.path for item in inspect_npm_pack_payload(REPO_ROOT)[-1]}
    untracked_assets = npm.difference(tracked)
    if untracked_assets:
        raise ValueError(f"Review untracked npm files before packaging: {sorted(untracked_assets)}")
    seeds = _runtime_entries() | set(CORE_ENTRYPOINT_FILES) | {p for p in modules if p.endswith("/__init__.py")}
    # Dynamic SDK aliases and legacy module commands have no ordinary import edge.
    seeds.update(name.replace(".", "/") + ".py" for name in _MERGED_IMPORTS.values())
    seeds &= modules
    audit = audit_runtime_boundary(REPO_ROOT, entrypoints=sorted(seeds))
    untracked = (set(audit.core_tool_modules) | set(audit.non_core_tool_modules)) - modules
    if untracked:
        raise ValueError(f"Review untracked Python sources before packaging: {sorted(untracked)}")
    assets = {p for p in files if p.startswith(("editors/vscode/", "synapse/", "tools/catalogs/"))}
    core = set(audit.core_tool_modules) | (npm - modules) | assets | {
        "action.yml", "tools/TOOL_INDEX.json", "tools/tools_schema.min.json", "skills-lock.json",
    }
    extras = modules - core
    optional = extras - _EXPERIMENTAL
    optional.update(p for p in files if p.startswith(("tools/templates/", "tools/mcp/")) and not p.endswith(".py"))
    return {"core": core, "optional": optional, "experimental": extras & _EXPERIMENTAL}


def _write_bundle(archive: Path, members: set[str]) -> None:
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(members | {"LICENSE", "NOTICE"}):
            src = REPO_ROOT / path
            if Path(path).is_absolute() or src.resolve() != src or not src.is_file():
                raise ValueError(f"Unsafe or missing runtime file: {path}")
            zf.write(src, path)
    with zipfile.ZipFile(archive) as zf:
        if zf.testzip() is not None:
            raise ValueError(f"Corrupt bundle: {archive.name}")


def split_tools(output: Path) -> None:
    """Build a client runtime plus optional and experimental ZIP overlays."""
    bundles = _tool_bundles()
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        stage = Path(tmp)
        for name, members in bundles.items():
            archive = stage / f"{name}.zip"
            _write_bundle(archive, members)
            print(f"{name}: {sum(p.startswith('tools/') and p.endswith('.py') for p in members)} Python modules")
        for archive in stage.glob("*.zip"):
            archive.replace(output / archive.name)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Enterprise Hub Packager & Portable Binary Distribution")
    parser.add_argument("--zip", action="store_true", help="Package clean repository archive into agent-skills.zip")
    parser.add_argument("-o", "--output", default="agent-skills.zip", help="Target output path for ZIP distribution")
    parser.add_argument("--binary", action="store_true", help="Build single-file portable executable (omni-qc)")
    parser.add_argument("--all", action="store_true", help="Build both ZIP distribution and portable binary")
    parser.add_argument("--split-tools", type=Path, metavar="DIR", help="Build core, optional and experimental ZIPs")
    args = parser.parse_args()

    if args.split_tools is not None:
        if args.binary or args.zip or args.all:
            parser.error("--split-tools cannot be combined with full release modes")
        split_tools(args.split_tools)
    elif args.binary:
        build_binary()
    elif args.all:
        create_package(output_zip=args.output)
        build_binary()
    else:
        create_package(output_zip=args.output)
