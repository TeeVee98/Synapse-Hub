#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""Enterprise QA autonomous project setup, AI bridge deployment, and plugin sync engine."""
import ast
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
except ImportError:
    pass


import re
import hashlib
import json
import shutil
import argparse
import shlex
import subprocess
import tempfile
import urllib.error
import urllib.request
from tools.core.file_lock import FileLock
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, List, Optional

# Enforce UTF-8 stdout encoding for Windows console compatibility
if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
HUB_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))
TEMPLATES_DIR = os.path.join(HUB_ROOT, "templates")
sys.path.insert(0, SCRIPT_DIR)

import analyze_project  # noqa: E402
import project_state  # noqa: E402

from tools.core.ansi import GREEN, RED, YELLOW, CYAN, BOLD, RESET


def resolve_target_repo(cli_target: Any=None, cli_repo: Any=None) -> Any:
    chosen = cli_repo or cli_target
    if chosen:
        resolved = os.path.abspath(chosen)
        if not os.path.exists(resolved):
            raise FileNotFoundError(f"Target repository path not found: {resolved}")
        if resolved.lower() == HUB_ROOT.lower():
            print(f"{RED}{BOLD}X [CWD CONFUSION GUARD] Target repository cannot be Synapse-Hub itself!{RESET}")
            print("  Synapse-Hub is the centralized skill hub, not an automation target project.")
            print("   Please specify a target project: python tools/setup_project.py --target /path/to/target-project")
            sys.exit(1)
        return resolved

    env_dir = os.environ.get("TARGET_PROJECT_DIR")
    if env_dir and os.path.exists(env_dir):
        resolved_env = os.path.abspath(env_dir)
        if resolved_env.lower() == HUB_ROOT.lower():
            print(f"{RED}{BOLD}X [CWD CONFUSION GUARD] TARGET_PROJECT_DIR points to Synapse-Hub itself!{RESET}")
            sys.exit(1)
        return resolved_env

    cwd = os.path.abspath(os.getcwd())
    if cwd.lower() != HUB_ROOT.lower():
        return cwd

    print(f"{RED}{BOLD}X [CWD CONFUSION GUARD] Current working directory is Synapse-Hub!{RESET}")
    print("  You must run setup inside your target project folder or supply --target:")
    print("   python tools/setup_project.py --target <path_to_target_project>")
    sys.exit(1)


def _uses_selenium(root: Path) -> bool:
    """Inspect project declarations and Python imports without loading client modules."""
    requirements = root / "requirements.txt"
    if requirements.is_file() and not requirements.is_symlink():
        spec = requirements.read_text(encoding="utf-8-sig", errors="replace")
        if re.search(r"^[ \t]*selenium(?=$|[ \t\[<>=!~;@#(])", spec, re.IGNORECASE | re.MULTILINE):
            return True

    excluded = {"node_modules", "venv", "site-packages", "__pycache__", "build", "dist", "vendor"}
    for directory, dirs, files in os.walk(root):
        dirs[:] = [name for name in dirs if not name.startswith(".") and name.lower() not in excluded]
        for name in files:
            if not name.endswith(".py"):
                continue
            source = Path(directory) / name
            if source.is_symlink() or not source.is_file():
                continue
            if _imports_selenium(source):
                return True
    return False


def _imports_selenium(source: Path) -> bool:
    try:
        data = source.read_bytes()
        if b"selenium" not in data:
            return False
        tree = ast.parse(data, filename=str(source))
    except (OSError, SyntaxError, ValueError, RecursionError):
        return False  # Incomplete or unreadable source cannot establish a framework.
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            modules = [node.module]
        else:
            continue
        if any(module.partition(".")[0] == "selenium" for module in modules):
            return True
    return False


def detect_tech_stack(target_dir: Any) -> Any:
    """Detects target project automation framework and script language."""
    target_path = Path(target_dir)

    # 0. QA Hub check
    if (target_path / "skills_manifest.json").exists() and (target_path / "tools").is_dir() and (target_path / "tests").is_dir():
        return {
            "name": target_path.name or "Synapse-Hub",
            "framework": "Synapse QA Hub (Multi-Stack Framework)",
            "language": "Polyglot (Python, Node.js, Groovy)",
            "page_dir": "examples",
            "test_dir": "tests",
            "run_cmd": "pytest tests -q"
        }

    # 1. Katalon Studio check
    prj_files = list(target_path.glob("*.prj"))
    has_keywords_profiles = (target_path / "Keywords").is_dir() and (target_path / "Profiles").is_dir()
    has_groovy_scripts = (target_path / "Scripts").is_dir() and any(target_path.glob("Scripts/**/*.groovy"))
    if prj_files or has_keywords_profiles or has_groovy_scripts:
        prj_name = prj_files[0].stem if prj_files else target_path.name
        return {
            "name": prj_name,
            "framework": "Katalon Studio (Enterprise Web)",
            "language": "Groovy",
            "page_dir": "Keywords/pages",
            "test_dir": "Scripts",
            "run_cmd": "katalonc -noSplash -runMode=console"
        }

    # 2. Playwright check
    if (target_path / "playwright.config.ts").exists() or (target_path / "playwright.config.js").exists():
        is_ts = (target_path / "playwright.config.ts").exists() or (target_path / "tsconfig.json").exists()
        return {
            "name": target_path.name,
            "framework": "Playwright Test",
            "language": "TypeScript" if is_ts else "JavaScript",
            "page_dir": "src/pages" if (target_path / "src" / "pages").exists() else "pages",
            "test_dir": "tests",
            "run_cmd": "npx playwright test --project=chromium"
        }

    # 3. Cypress check
    if (target_path / "cypress.config.ts").exists() or (target_path / "cypress.config.js").exists():
        return {
            "name": target_path.name,
            "framework": "Cypress E2E",
            "language": "TypeScript" if (target_path / "cypress.config.ts").exists() else "JavaScript",
            "page_dir": "cypress/pages",
            "test_dir": "cypress/e2e",
            "run_cmd": "npx cypress run --headless"
        }

    # 4. Selenium WebDriver check
    if _uses_selenium(target_path):
        return {
            "name": target_path.name,
            "framework": "Selenium WebDriver",
            "language": "Python",
            "page_dir": "pages",
            "test_dir": "tests",
            "run_cmd": "pytest tests/ -v"
        }

    # 5. Pytest check
    if (target_path / "pytest.ini").exists() or list(target_path.glob("test_*.py")):
        return {
            "name": target_path.name,
            "framework": "Pytest",
            "language": "Python",
            "page_dir": "pages",
            "test_dir": "tests",
            "run_cmd": "pytest tests/ -v"
        }

    # Default fallback
    return {
        "name": target_path.name,
        "framework": "Enterprise Test Automation",
        "language": "TypeScript / Groovy",
        "page_dir": "pages",
        "test_dir": "tests",
        "run_cmd": "npm test"
    }


def ensure_project_ai_guide(target_dir: Any, stack_info: Any, profile: str="core") -> Any:
    """Generates PROJECT_AI_GUIDE.md tailored to the target project if missing."""
    guide_path = os.path.join(target_dir, "PROJECT_AI_GUIDE.md")
    if os.path.exists(guide_path):
        print(f"  [PASS] PROJECT_AI_GUIDE.md already exists: {guide_path}")
        return False

    template_path = os.path.join(TEMPLATES_DIR, "PROJECT_AI_GUIDE_TEMPLATE.md")
    content = ""
    if os.path.exists(template_path):
        with open(template_path, "r", encoding="utf-8") as f:
            content = f.read()
    else:
        content = f"# PROJECT AI GUIDE: {stack_info['name']}\n\n## 1. General System Under Test\n"

    # Populate template placeholders with detected project metadata
    content = content.replace("[TARGET_PROJECT_NAME]", stack_info["name"])
    content = content.replace("[e.g., Enterprise Billing Platform / Customer Portal]", stack_info["name"])
    content = content.replace("[e.g., Playwright Test, Katalon Studio 10.x, Cypress, Selenium]", stack_info["framework"])
    content = content.replace("[e.g., TypeScript, Groovy, Python, JavaScript]", stack_info["language"])
    content = content.replace("src/pages/... or Keywords/pages/...", stack_info["page_dir"])
    content = content.replace("tests/e2e/... or Scripts/...", stack_info["test_dir"])
    content = content.replace("[e.g., npx playwright test --project=chromium --reporter=html,junit:results.xml]", stack_info["run_cmd"])

    profile_line = f"- **Active Skills Profile:** `{profile.upper()}`"
    if profile_line not in content:
        lang_target = f"- **Script Language:** `{stack_info['language']}`"
        if lang_target in content:
            content = content.replace(lang_target, f"{lang_target}\n{profile_line}")
        else:
            content = content.replace("## 1. General System Under Test", f"## 1. General System Under Test\n{profile_line}")

    with open(guide_path, "w", encoding="utf-8") as f:
        f.write(content)

    print(f"  {GREEN}[OK] Generated PROJECT_AI_GUIDE.md tailored to {stack_info['framework']}:{RESET} {guide_path}")
    return True


def ensure_synapse_config(target_dir: Any, profile: str="auto") -> Any:
    """Auto-generates canonical synapse.config.json (preserving legacy .synapse.json read fallback)."""
    canonical_cfg = os.path.join(target_dir, "synapse.config.json")
    legacy_cfg = os.path.join(target_dir, ".synapse.json")
    if os.path.isfile(canonical_cfg) or os.path.isfile(legacy_cfg):
        return True
    try:
        import init_config
        prj_name = os.path.basename(os.path.abspath(target_dir))
        cfg_data = init_config.build_default_config(project_name=prj_name)
        profile_tokens = set(_parse_profile_spec(str(profile or "")))
        if not (profile_tokens & {"perf", "perf-and-load", "api-perf"}):
            cfg_data.setdefault("quality_gates", {}).setdefault("gates", {})["gate_10_performance_sla"] = False
        with open(canonical_cfg, "w", encoding="utf-8") as f:
            f.write(init_config.format_config_json(cfg_data))
        print(f"  {GREEN}[OK] Generated canonical synapse.config.json:{RESET} {canonical_cfg}")
        return True
    except Exception as e:
        print(f"  ⚠️ Could not auto-generate synapse.config.json: {e}")
        return False


def _upsert_git_hook_block(
    hook_file: str,
    start_marker: str,
    end_marker: str,
    hook_snippet: str,
    legacy_markers: tuple[Any, ...] = (),
) -> str:
    """Install, append, or upgrade a delimited Synapse hook block in place."""
    snippet_clean = hook_snippet.strip("\n")
    if os.path.exists(hook_file):
        with open(hook_file, "r", encoding="utf-8", errors="ignore") as f:
            existing_content = f.read()

        if start_marker in existing_content and end_marker in existing_content:
            before, after_start = existing_content.split(start_marker, 1)
            old_inner, after = after_start.split(end_marker, 1)
            old_block = f"{start_marker}{old_inner}{end_marker}"
            if old_block == snippet_clean:
                return "unchanged"
            final_content = f"{before}{snippet_clean}{after}"
            status = "updated"
        elif any(m in existing_content for m in legacy_markers):
            return "skipped_legacy"
        else:
            backup_file = f"{hook_file}.backup"
            if not os.path.exists(backup_file):
                shutil.copy2(hook_file, backup_file)
                print(f"  {YELLOW}[BACKUP] Existing hook backed up to:{RESET} {backup_file}")
            final_content = existing_content.rstrip() + "\n\n" + snippet_clean + "\n"
            status = "appended"
    else:
        final_content = "#!/bin/sh\n" + snippet_clean + "\n"
        status = "created"

    with open(hook_file, "w", encoding="utf-8", newline="\n") as f:
        f.write(final_content)
    try:
        os.chmod(hook_file, 0o755)  # nosec B103
    except OSError as err:
        sys.stderr.write(f"[setup_project] chmod skipped for {hook_file}: {err}\n")
    return status


def _build_pre_push_hook_snippet(pkg_ver: str) -> str:
    return f"""# --- Synapse-Hub Pre-Push Quality Gate (v{pkg_ver}) ---
echo "\\n[AI-GUARD] Running Pre-Push Verification (Quality Gates DoD)..."
# Use portable relative Hub tools (when inside Hub) or globally/npx-resolved CLI
if [ -f "./tools/core/verify_all.py" ]; then
    python3 "./tools/core/verify_all.py" || python "./tools/core/verify_all.py"
elif command -v synapse-hub >/dev/null 2>&1; then
    synapse-hub verify
elif command -v synapse >/dev/null 2>&1; then
    synapse verify
elif command -v agent-qa >/dev/null 2>&1; then
    agent-qa verify
elif command -v npx >/dev/null 2>&1; then
    npx --no-install @teevee98/synapse-hub verify 2>/dev/null || npx @teevee98/synapse-hub@{pkg_ver} verify
else
    echo "\\n[AI-GUARD - REJECTED] No verification engine found (synapse-hub, synapse, agent-qa, npx missing)."
    exit 1
fi
if [ $? -ne 0 ]; then
    echo "\\n[AI-GUARD - REJECTED] Git Push aborted: Quality Gates verification failed!"
    echo "Please fix defects or run 'npx @teevee98/synapse-hub verify' locally before pushing.\\n"
    exit 1
fi

echo "[AI-GUARD - PASSED] Quality Gates satisfied. Syncing project health report..."
if [ -f "./tools/core/analyze_project.py" ]; then
    python3 "./tools/core/analyze_project.py" || python "./tools/core/analyze_project.py"
elif command -v synapse-hub >/dev/null 2>&1; then
    synapse-hub analyze
elif command -v synapse >/dev/null 2>&1; then
    synapse analyze
elif command -v agent-qa >/dev/null 2>&1; then
    agent-qa analyze
elif command -v npx >/dev/null 2>&1; then
    npx --no-install @teevee98/synapse-hub analyze 2>/dev/null || npx @teevee98/synapse-hub@{pkg_ver} analyze
fi
echo "[AI-GUARD - READY] Pushing to remote...\\n"
# --- End Synapse-Hub Quality Gate ---"""


def _git_hooks_dir(target_dir: Any) -> Any:
    root = Path(target_dir).resolve()
    if not (root / ".git").exists():
        return None
    result = subprocess.run(["git", "-C", str(root), "rev-parse", "--git-path", "hooks"],
                            capture_output=True, text=True, timeout=5)
    if result.returncode == 0:
        return str((root / result.stdout.strip()).resolve())
    return str(root / ".git/hooks") if (root / ".git").is_dir() else None


def install_git_pre_push_hook(target_dir: Any) -> Any:
    """Install, append, or upgrade the pre-push hook (backing up any existing hook)."""
    hooks_dir = _git_hooks_dir(target_dir)
    if not hooks_dir:
        print("  [SKIP] Not a Git repository root (.git folder not found). Skipped Git Hook installation.")
        return False

    os.makedirs(hooks_dir, exist_ok=True)
    hook_file = os.path.join(hooks_dir, "pre-push")

    manifest_file = os.path.join(HUB_ROOT, "skills_manifest.json")
    pkg_ver = "5.1.1"
    if os.path.exists(manifest_file):
        try:
            with open(manifest_file, "r", encoding="utf-8") as f:
                pkg_ver = json.load(f).get("version", pkg_ver)
        except (IOError, json.JSONDecodeError, KeyError):
            pkg_ver = "5.1.1"

    hook_snippet = _build_pre_push_hook_snippet(pkg_ver)
    try:
        status = _upsert_git_hook_block(
            hook_file=hook_file,
            start_marker="# --- Synapse-Hub Pre-Push Quality Gate",
            end_marker="# --- End Synapse-Hub Quality Gate ---",
            hook_snippet=hook_snippet,
            legacy_markers=("Synapse-Hub", "synapse-hub"),
        )
        if status == "unchanged" or status == "skipped_legacy":
            print(f"  {CYAN}[SKIP] Pre-Push Git Hook already present:{RESET} {hook_file}")
        elif status == "updated":
            print(f"  {GREEN}[OK] Upgraded Pre-Push Git Hook:{RESET} {hook_file} (v{pkg_ver})")
        else:
            print(f"  {GREEN}[OK] Configured automated Pre-Push Git Hook:{RESET} {hook_file} (pinned to v{pkg_ver})")
        return True
    except Exception as e:
        print(f"  ⚠️ Could not install Git hook: {e}")
        return False


def ensure_gitignore_protection(target_dir: Any) -> Any:
    """Ensures local cache and generated AST intelligence artifacts are ignored in target repo."""
    gitignore_path = os.path.join(target_dir, ".gitignore")
    entries = [".synapse/", "repo_map.txt", "repo_map.json"]
    try:
        existing = ""
        if os.path.exists(gitignore_path):
            with open(gitignore_path, "r", encoding="utf-8", errors="ignore") as f:
                existing = f.read()
        missing = [e for e in entries if e not in existing]
        if missing:
            with open(gitignore_path, "a", encoding="utf-8") as f:
                if existing and not existing.endswith("\n"):
                    f.write("\n")
                f.write("\n# Synapse-Hub Local Cache & AST Intelligence\n")
                for e in missing:
                    f.write(f"{e}\n")
            print(f"  {GREEN}[OK] Protected local cache in .gitignore:{RESET} {gitignore_path}")
            return True
    except OSError as err:
        sys.stderr.write(f"Notice: .gitignore update skipped: {err}\n")
    return False


def _build_post_merge_hook_snippet() -> str:
    return """# --- Synapse-Hub Post-Merge First-Pull Sentinel ---
# The owner is bound by local setup and read from this checkout's private Git config.
hub_setup=$(git config --local --get synapse.setupScript) || exit 0
hub_python=$(git config --local --get synapse.python) || exit 0
if [ -f "$hub_setup" ] && [ -x "$hub_python" ]; then
    "$hub_python" -I "$hub_setup" --refresh-assets .
fi
# --- End Synapse-Hub Post-Merge ---"""


def install_git_post_merge_hook(target_dir: Any) -> Any:
    """Install, append, or upgrade the post-merge hook to refresh managed assets on pull."""
    hooks_dir = _git_hooks_dir(target_dir)
    if not hooks_dir:
        return False

    os.makedirs(hooks_dir, exist_ok=True)
    hook_file = os.path.join(hooks_dir, "post-merge")

    if subprocess.run(["git", "-C", target_dir, "rev-parse", "--git-dir"], capture_output=True).returncode == 0:
        for key, val in (("synapse.setupScript", os.path.abspath(__file__)), ("synapse.python", sys.executable)):
            subprocess.run(["git", "-C", target_dir, "config", "--local", key, val], check=True)
    hook_snippet = _build_post_merge_hook_snippet()
    try:
        status = _upsert_git_hook_block(
            hook_file=hook_file,
            start_marker="# --- Synapse-Hub Post-Merge First-Pull Sentinel ---",
            end_marker="# --- End Synapse-Hub Post-Merge ---",
            hook_snippet=hook_snippet,
            legacy_markers=("Synapse-Hub Post-Merge",),
        )
        if status in ("created", "appended", "updated"):
            print(f"  {GREEN}[OK] Configured Post-Merge First-Pull Git Hook:{RESET} {hook_file}")
        return True
    except (OSError, UnicodeDecodeError):
        return False


def register_session_hook(settings: Path, host: str) -> None:
    """Install the opted-in native handler while retaining unrelated host settings."""
    script = Path(HUB_ROOT).resolve() / "ai-agents/hooks/session_start.py"
    argv = [sys.executable, "-I", str(script), "--host", host]
    command = subprocess.list2cmdline(argv) if os.name == "nt" else shlex.join(argv)
    handler = {"type": "command", "command": command, "timeout": 10}
    with FileLock(str(settings), timeout=2):
        data = _read_manifest(settings)
        entry: Any
        if host == "claude":
            sessions = data.setdefault("hooks", {}).setdefault("SessionStart", [])
            entry = {"hooks": [handler]}
        elif host == "antigravity":
            group = data.setdefault("synapse-auto-updater", {"enabled": True})
            sessions = group.setdefault("SessionStart", [])
            entry = handler
        else:
            raise ValueError(f"Unknown hook host: {host}")
        if not isinstance(sessions, list):
            raise ValueError(f"Invalid SessionStart registration: {settings}")
        if entry not in sessions:
            sessions.append(entry)
            _save_manifest(settings, data)


_THEME_TRUSTED_URL_PREFIXES = ("https://raw.githubusercontent.com/TeeVee98/Synapse-Hub/",)
_THEME_MAX_SVG_BYTES = 524_288
_THEME_MAX_RASTER_BYTES = 4_194_304
ANTIGRAVITY_THEME_PLUGIN_DIR = "synapse-neural-qa"


def _plugin_package_files(root: Path) -> dict[str, Path]:
    """Collect distributed plugin files, excluding transient repository maps and split theme assets."""
    files: dict[str, Path] = {}
    for name in ("skills", "ai-agents", "commands", "tools", "assets"):
        source = root / name
        if name == "skills" and not source.is_dir():
            source = root / ".agents/skills"
        for path in _iter_skill_package_files(str(source)):
            rel = path.relative_to(source)
            # The repository indexer creates and releases these files during host sync.
            if name == "tools" and path.name in {
                "repo_map.txt", "repo_map.json", "repo_map.txt.lock", "repo_map.json.lock",
            }:
                continue
            # Theme assets ship in the standalone synapse-neural-qa plugin bundle.
            if name == "assets" and rel.parts[:1] == ("theme",):
                continue
            files[(Path(name) / rel).as_posix()] = path
    return files


def _read_theme_bundle(root: Path) -> Optional[dict[str, Any]]:
    bundle_path = root / "assets" / "theme" / "theme-bundle.json"
    if not bundle_path.is_file():
        return None
    try:
        parsed = json.loads(bundle_path.read_text(encoding="utf-8"))
        return parsed if isinstance(parsed, dict) else None
    except (OSError, ValueError):
        return None


def sync_source_bytes(root: Path, path: Path) -> bytes:
    """Hash the original inputs while npm temporarily compacts JSON in place."""
    if path.name not in ("theme-bundle.json", "skills_index.json"):
        return path.read_bytes()
    runtime = root / ".synapse/runtime"
    if not runtime.is_dir():
        return path.read_bytes()
    with FileLock(str(runtime / "cu_pack_stage.lock"), timeout=30, shared=True):
        stage = runtime / "cu_pack_stage"
        saved = stage / path.relative_to(root)
        if (stage / "saved_files.json").is_file() and saved.is_file():
            return saved.read_bytes()
        return path.read_bytes()


def _sync_json_object(raw: bytes) -> Optional[dict[str, Any]]:
    try:
        value = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def sync_index_bytes(root: Path, path: Path) -> bytes:
    """Ignore npm JSON compaction while preserving invalid inputs for drift detection."""
    raw = sync_source_bytes(root, path)
    index = _sync_json_object(raw)
    return raw if index is None else json.dumps(index, sort_keys=True).encode("utf-8")


def compute_antigravity_theme_digest(root: Optional[Path] = None) -> str:
    """Hash the common theme bundle plus any checkout-only additions or overrides."""
    base = Path(root or HUB_ROOT).resolve()
    hasher = hashlib.sha256()
    watched: list[Path] = []
    bundle = base / "assets" / "theme" / "theme-bundle.json"
    manifest: dict[str, Any] = {}
    has_bundle = bundle.is_file()
    if has_bundle:
        raw = sync_source_bytes(base, bundle)
        parsed = _sync_json_object(raw)
        if parsed is not None:
            manifest = parsed
            # These fields are added by npm pack for the Portal only.
            manifest.pop("portalHomeGzip", None)
            manifest.pop("portalScriptGzip", None)
            raw = json.dumps(manifest, sort_keys=True).encode("utf-8")
        hasher.update(b"assets/theme/theme-bundle.json\0" + raw + b"\0")
    themes_dir = base / "themes"
    if themes_dir.is_dir():
        watched.extend(sorted(themes_dir.glob("*.json")))
    assets_theme = base / "assets" / "theme"
    if assets_theme.is_dir():
        watched.extend(sorted(p for p in assets_theme.iterdir() if p.is_file() and p.name != "theme-bundle.json"))
    if not watched and not has_bundle:
        return ""
    themes = manifest.get("themes")
    media = manifest.get("media")
    for path in watched:
        rel = path.relative_to(base).as_posix()
        raw = path.read_bytes()
        bundled = themes.get(rel) if isinstance(themes, dict) else None
        if isinstance(bundled, dict):
            local = _sync_json_object(raw)
            if json.dumps(local, sort_keys=True) == json.dumps(bundled, sort_keys=True):
                continue
        asset = media.get(rel) if isinstance(media, dict) else None
        if isinstance(asset, dict) and asset.get("sha256") == hashlib.sha256(raw).hexdigest():
            continue
        hasher.update(rel.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(raw)
        hasher.update(b"\0")
    return hasher.hexdigest()


def _fetch_trusted_theme_bytes(url: str, timeout: float = 8.0) -> bytes:
    if not isinstance(url, str) or not any(url.startswith(prefix) for prefix in _THEME_TRUSTED_URL_PREFIXES):
        raise ValueError(f"Untrusted theme asset URL: {url!r}")
    max_bytes = _THEME_MAX_SVG_BYTES if url.lower().endswith(".svg") else _THEME_MAX_RASTER_BYTES
    req = urllib.request.Request(url, headers={"User-Agent": "synapse-hub-theme-sync"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # validated HTTPS allowlist outbound client (owner:@TeeVee98 review:2027-06-30)  # nosec B310
        data = resp.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(f"Theme asset exceeds size limit ({max_bytes} B): {url}")
    return data


def _sanitize_theme_json_bytes(raw_bytes: bytes, available_rel_paths: set[str]) -> bytes:
    """Drop wallpaper entries whose relative assets are unavailable on disk so Antigravity loads cleanly."""
    try:
        parsed = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return raw_bytes
    if not isinstance(parsed, dict):
        return raw_bytes
    wallpapers = parsed.get("wallpapers")
    if isinstance(wallpapers, dict):
        filtered = {
            surf: cfg
            for surf, cfg in wallpapers.items()
            if isinstance(cfg, dict) and isinstance(cfg.get("src"), str) and cfg["src"] in available_rel_paths
        }
        if filtered:
            parsed["wallpapers"] = filtered
        else:
            parsed.pop("wallpapers", None)
    return (json.dumps(parsed, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _resolve_cached_theme_asset(dest: Path, rel_path: str, expected_sha: str, max_bytes: int) -> Optional[bytes]:
    cached = dest / rel_path
    if not (cached.is_file() and expected_sha):
        return None
    try:
        cached_bytes = cached.read_bytes()
    except OSError as exc:
        sys.stderr.write(f"[setup_project] Cached theme asset unreadable ({rel_path}): {exc}\n")
        return None
    if len(cached_bytes) <= max_bytes and hashlib.sha256(cached_bytes).hexdigest() == expected_sha:
        return cached_bytes
    return None


def _hydrate_single_theme_media(
    dest: Path,
    rel_path: str,
    meta: Any,
    *,
    allow_download: bool,
    fetcher: Any,
) -> Optional[bytes]:
    if not isinstance(rel_path, str) or not rel_path.startswith("assets/theme/") or ".." in rel_path:
        return None
    if not isinstance(meta, dict):
        return None
    expected_sha = str(meta.get("sha256") or "").strip().lower()
    url = str(meta.get("url") or "").strip()
    max_bytes = _THEME_MAX_SVG_BYTES if rel_path.lower().endswith(".svg") else _THEME_MAX_RASTER_BYTES

    cached_bytes = _resolve_cached_theme_asset(dest, rel_path, expected_sha, max_bytes)
    if cached_bytes is not None:
        return cached_bytes
    if not allow_download or not expected_sha or not any(url.startswith(p) for p in _THEME_TRUSTED_URL_PREFIXES):
        return None

    try:
        blob = fetcher(url, timeout=8.0)
    except (OSError, ValueError, urllib.error.URLError) as exc:
        print(f"Notice: Could not hydrate theme asset {rel_path} (offline fallback active): {exc}", file=sys.stderr)
        return None
    if not isinstance(blob, (bytes, bytearray)) or len(blob) == 0 or len(blob) > max_bytes:
        return None
    if hashlib.sha256(blob).hexdigest() != expected_sha:
        print(f"Skipped theme asset with mismatched SHA-256: {rel_path}", file=sys.stderr)
        return None
    return bytes(blob)


def _hydrate_antigravity_theme_payloads(
    root: Path,
    dest: Path,
    file_bytes: dict[str, bytes],
    *,
    allow_download: bool,
    fetcher: Any,
) -> None:
    """Populate themes/*.json and SHA-256 verified media assets for both git-clone and npm/wheel installs."""
    bundle = _read_theme_bundle(root)
    if bundle is None:
        return

    media_spec = bundle.get("media")
    if isinstance(media_spec, dict):
        for rel_path, meta in media_spec.items():
            if rel_path in file_bytes:
                continue
            blob = _hydrate_single_theme_media(dest, rel_path, meta, allow_download=allow_download, fetcher=fetcher)
            if blob is not None:
                file_bytes[rel_path] = blob

    # Unpack theme JSON definitions from theme-bundle.json when local themes/*.json are absent (npm/wheel)
    bundled_themes = bundle.get("themes")
    if isinstance(bundled_themes, dict):
        for rel_path, payload in bundled_themes.items():
            if (
                isinstance(rel_path, str)
                and rel_path.startswith("themes/")
                and rel_path.endswith(".json")
                and ".." not in rel_path
                and rel_path not in file_bytes
                and isinstance(payload, dict)
            ):
                file_bytes[rel_path] = (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    # Sanitize every theme JSON so missing optional assets never leave broken references
    available = set(file_bytes.keys())
    for rel_path in list(file_bytes.keys()):
        if rel_path.startswith("themes/") and rel_path.endswith(".json"):
            file_bytes[rel_path] = _sanitize_theme_json_bytes(file_bytes[rel_path], available)


def _theme_auto_download_enabled(explicit: Optional[bool]) -> bool:
    if explicit is not None:
        return bool(explicit)
    if os.environ.get("SYNAPSE_OFFLINE", "").strip().lower() in ("1", "true", "yes", "on"):
        return False
    if os.environ.get("SYNAPSE_THEME_AUTO_DOWNLOAD", "1").strip().lower() in ("0", "false", "no", "off"):
        return False
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return False
    return True


def _build_antigravity_theme_manifest(bundle: Optional[dict[str, Any]]) -> bytes:
    ver = str((bundle or {}).get("themeVersion") or _resolve_hub_pkg_version())
    manifest = {
        "name": ANTIGRAVITY_THEME_PLUGIN_DIR,
        "displayName": "Synapse Neural QA Theme",
        "version": ver,
        "description": "Standalone Antigravity UI theme bundle from Synapse Hub.",
        "logo": "assets/logo.svg",
        "author": {"name": "Thế Vị (@TeeVee98)", "url": "https://github.com/TeeVee98"},
        "homepage": "https://github.com/TeeVee98/Synapse-Hub#readme",
        "repository": {"type": "git", "url": "https://github.com/TeeVee98/Synapse-Hub.git"},
        "license": "MIT",
        "keywords": ["theme", "synapse-hub", "antigravity", "dark", "light"],
    }
    return (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _theme_plugin_local_files(root: Path) -> dict[str, Path]:
    files: dict[str, Path] = {}
    for rel in ("LICENSE", "NOTICE", "assets/logo.svg"):
        c = root / rel
        if c.is_file() and not c.is_symlink():
            files[rel] = c
    for sub, pat in (("themes", "*.json"), ("assets/theme", "*")):
        d = root / sub
        if d.is_dir():
            for p in sorted(d.glob(pat)):
                if p.is_file() and not p.is_symlink() and p.name != "theme-bundle.json":
                    files[f"{sub}/{p.name}"] = p
    return files


def _apply_owned_plugin(
    dest: Path, root: Path, file_bytes: dict[str, bytes], label: str,
    *, prune: tuple[str, ...] = (), session_hook: bool = False, extra_meta: Optional[dict[str, Any]] = None,
) -> bool:
    if dest == root or dest.is_symlink() or (dest / ".git").exists():
        return False
    try:
        with FileLock(str(dest / ".synapse-install"), timeout=2):
            owned = _OwnedAssets(dest, ".synapse-owner.json")
            if owned.data.get("owner", str(root)) != str(root):
                return False
            for name in sorted(set(owned.baselines) | set(file_bytes)):
                owned.apply(name, file_bytes.get(name))
            for rel in prune:
                t = dest / rel
                if t.is_dir() and not t.is_symlink() and not any(t.iterdir()):
                    t.rmdir()
            meta = {"owner": str(root), "version": json.loads(file_bytes["plugin.json"])["version"]}
            if extra_meta:
                meta.update(extra_meta)
            owned.save(**meta)
            if session_hook:
                register_session_hook(dest / "hooks.json", "antigravity")
            if owned.conflicts:
                print(f"Preserved customized {label} assets: {', '.join(owned.conflicts)}", file=sys.stderr)
            return not owned.conflicts
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"Antigravity {label} installation failed: {exc}", file=sys.stderr)
        return False


def inject_antigravity_theme_plugin(
    home_dir: Optional[Path] = None,
    *,
    allow_theme_download: Optional[bool] = None,
    theme_fetcher: Optional[Any] = None,
) -> bool:
    root = Path(HUB_ROOT).resolve()
    digest = compute_antigravity_theme_digest(root)
    if not digest:
        return True
    home = Path(home_dir).resolve() if home_dir is not None else Path(os.path.expanduser("~"))
    dest = home / ".gemini" / "config" / "plugins" / ANTIGRAVITY_THEME_PLUGIN_DIR
    fb: dict[str, bytes] = {"plugin.json": _build_antigravity_theme_manifest(_read_theme_bundle(root))}
    for rel, path in _theme_plugin_local_files(root).items():
        fb[rel] = path.read_bytes()
    _hydrate_antigravity_theme_payloads(
        root, dest, fb,
        allow_download=_theme_auto_download_enabled(allow_theme_download),
        fetcher=theme_fetcher or _fetch_trusted_theme_bytes,
    )
    return _apply_owned_plugin(dest, root, fb, "theme plugin", extra_meta={"theme_digest": digest})


def inject_antigravity_global_plugin(
    session_hook: bool = False,
    home_dir: Optional[Path] = None,
    *,
    allow_theme_download: Optional[bool] = None,
    theme_fetcher: Optional[Any] = None,
    sync_theme_plugin: bool = True,
) -> Any:
    root = Path(HUB_ROOT).resolve()
    home = Path(home_dir).resolve() if home_dir is not None else Path(os.path.expanduser("~"))
    dest = home / ".gemini" / "config" / "plugins" / "synapse-hub"
    files = {k: root / k for k in ("plugin.json", "LICENSE", "NOTICE", "README.md", "agents_manifest.json")}
    if not files["plugin.json"].is_file():
        print("Antigravity plugin installation failed: Installed distribution is missing plugin.json", file=sys.stderr)
        return False
    files.update(_plugin_package_files(root))
    rules = root / "templates/ai_bridges/CLAUDE.md"
    files["rules/AGENTS.md"] = rules if rules.exists() else root / "AGENTS.md"
    fb = {n: p.read_bytes() for n, p in files.items() if p.is_file()}
    ok = _apply_owned_plugin(dest, root, fb, "plugin", prune=("themes", "assets/theme"), session_hook=session_hook)
    if not ok or not sync_theme_plugin:
        return ok
    return inject_antigravity_theme_plugin(
        home_dir=home, allow_theme_download=allow_theme_download, theme_fetcher=theme_fetcher
    )


@dataclass(frozen=True)
class CodexSkillDeployResultDTO:
    """Typed result of deploying Synapse skills into target .agents/skills/."""
    installed_skills: list[Any]
    skipped_existing: list[Any]
    target_dir: str
    pruned_skills: list[Any] = field(default_factory=list[Any])
    changed: list[Any] = field(default_factory=list[Any])
    conflicts: list[Any] = field(default_factory=list[Any])


@dataclass(frozen=True)
class ClientAssetRefreshResultDTO:
    """Result of idempotently upgrading deployed client bridges, hooks, workflows, and skills."""
    target_dir: str
    refreshed_bridges: List[str] = field(default_factory=list)
    pruned_skills: List[str] = field(default_factory=list)
    updated_workflows: List[str] = field(default_factory=list)
    hooks_updated: bool = False
    hub_version: str = ""
    changed: list[Any] = field(default_factory=list[Any])
    conflicts: list[Any] = field(default_factory=list[Any])


def _normalize_skill_frontmatter(raw_text: str) -> str:
    """Ensures YAML frontmatter delimiter '---' starts on line 1 for Codex skill discovery."""
    stripped = raw_text.lstrip("\ufeff \t\r\n")
    if stripped.startswith("---"):
        return stripped
    if stripped.startswith("<!--"):
        end_comment = stripped.find("-->")
        if end_comment != -1:
            comment_block = stripped[: end_comment + 3]
            remainder = stripped[end_comment + 3 :].lstrip("\r\n")
            if remainder.startswith("---"):
                end_fm = remainder.find("\n---", 3)
                if end_fm != -1:
                    fm_block = remainder[: end_fm + 4]
                    body = remainder[end_fm + 4 :].lstrip("\r\n")
                    return f"{fm_block}\n{comment_block}\n\n{body}"
    return raw_text


@dataclass(frozen=True)
class AssetSyncResult:
    changed: tuple[str, ...] = ()
    conflicts: tuple[str, ...] = ()
    failures: tuple[str, ...] = ()


def _read_manifest(path: Any) -> Any:
    if path.is_symlink():
        raise ValueError(f"Refusing linked manifest: {path}")
    if not path.exists():
        return {}
    value = json.loads(path.read_bytes())
    if not isinstance(value, dict):
        raise ValueError(f"Invalid manifest: {path}")
    return value


def _replace_bytes(path: Any, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        staged = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            if sys.platform != "win32" and path.exists():
                os.fchmod(stream.fileno(), path.stat().st_mode & 0o777)
        except BaseException:
            staged.unlink(missing_ok=True)
            raise
    try:
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def _save_manifest(path: Any, value: Any) -> None:
    data = (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()
    if not path.exists() or path.read_bytes() != data:
        _replace_bytes(path, data)


class _OwnedAssets:
    """Apply changes only to bytes matching their last installed digest."""

    def __init__(self, root: Any, manifest: Any) -> None:
        self.root = Path(root).resolve()
        self.manifest = self.root / manifest
        self.data = _read_manifest(self.manifest)
        self.baselines = self.data.setdefault("baselines", {})
        if not isinstance(self.baselines, dict):
            raise ValueError(f"Invalid asset baselines: {self.manifest}")
        self.changed: List[Any] = []
        self.conflicts: List[Any] = []

    def apply(self, key: Any, desired: Any) -> None:
        path = self.root / key
        if path.resolve() != path or not path.is_relative_to(self.root) or path == self.root:
            self.conflicts.append(key)
            return
        if path.exists() and not path.is_file():
            self.conflicts.append(key)
            return
        current = path.read_bytes() if path.exists() else None
        if current != desired:
            previous = self.baselines.get(key)
            if current is not None and hashlib.sha256(current).hexdigest() != previous:
                self.conflicts.append(key)
                return
            if desired is None:
                path.unlink()
            else:
                _replace_bytes(path, desired)
            self.changed.append(key)
        if desired is None:
            self.baselines.pop(key, None)
        else:
            self.baselines[key] = hashlib.sha256(desired).hexdigest()

    def save(self, **metadata: Any) -> None:
        self.data.update(metadata)
        _save_manifest(self.manifest, self.data)




def _load_valid_manifest_profiles() -> dict[str, Any]:
    """Loads the profiles dictionary from Hub skills_manifest.json."""
    manifest_path = os.path.join(HUB_ROOT, "skills_manifest.json")
    if not os.path.isfile(manifest_path):
        return {}
    try:
        with open(manifest_path, "r", encoding="utf-8") as mf:
            data = json.load(mf)
        profiles = data.get("profiles", {})
        return profiles if isinstance(profiles, dict) else {}
    except (OSError, json.JSONDecodeError) as exc:
        sys.stderr.write(f"Notice: could not load skills_manifest.json profiles: {exc}\n")
        return {}


def _parse_profile_spec(profile: str) -> list[str]:
    """Parses a single or comma-separated skills profile spec into deduplicated tokens."""
    raw_tokens = [tok.strip().lower() for tok in str(profile or "").split(",") if tok.strip()]
    if not raw_tokens:
        return ["core"]
    deduped = list(dict.fromkeys(raw_tokens))
    return ["full"] if "full" in deduped else deduped


def _validate_profile_cli_arg(value: str) -> str:
    """Validates a single or comma-separated --profile CLI argument against skills_manifest.json."""
    raw_tokens = [tok.strip().lower() for tok in str(value or "").split(",") if tok.strip()]
    if not raw_tokens:
        raise argparse.ArgumentTypeError("Skills profile cannot be empty. Example: --profile core or --profile core,manual-qa")
    valid_names = set(_load_valid_manifest_profiles().keys()) | {"auto", "core", "full"}
    unknown = [tok for tok in raw_tokens if tok not in valid_names]
    if unknown:
        allowed_str = ", ".join(sorted(valid_names))
        raise argparse.ArgumentTypeError(
            f"Unknown skills profile '{', '.join(unknown)}'. Allowed profiles: {allowed_str}"
        )
    deduped = list(dict.fromkeys(raw_tokens))
    return "full" if "full" in deduped else ",".join(deduped)


def _resolve_profile_skill_ids(profile: str) -> Optional[set[str]]:
    """Returns allowed domain skill IDs for a single or comma-separated profile, or None for 'full'."""
    tokens = _parse_profile_spec(profile)
    if "full" in tokens:
        return None
    profiles = _load_valid_manifest_profiles()
    if not profiles:
        return None
    allowed_ids: set[str] = set()
    matched_any = False
    for tok in tokens:
        pdata = profiles.get(tok)
        if not isinstance(pdata, dict):
            continue
        matched_any = True
        skills_val = pdata.get("skills", [])
        if skills_val == "all":
            return None
        if isinstance(skills_val, list):
            allowed_ids.update(str(s) for s in skills_val if isinstance(s, str))
    if matched_any:
        return allowed_ids
    core_data = profiles.get("core")
    if isinstance(core_data, dict) and isinstance(core_data.get("skills"), list):
        return {str(s) for s in core_data["skills"] if isinstance(s, str)}
    return None


def _iter_codex_skill_sources(profile: str = "full") -> list[Any]:
    """Returns sorted (skill_id, src_dir) tuples for selected profile domain skills and all workflow skills."""
    allowed_domain_ids = _resolve_profile_skill_ids(profile)
    candidate_dirs = []
    domain_skills_root = os.path.join(HUB_ROOT, "skills")
    if os.path.isdir(domain_skills_root):
        for domain in sorted(os.listdir(domain_skills_root)):
            domain_path = os.path.join(domain_skills_root, domain)
            if not os.path.isdir(domain_path):
                continue
            for skill_id in sorted(os.listdir(domain_path)):
                if allowed_domain_ids is not None and skill_id not in allowed_domain_ids:
                    continue
                skill_path = os.path.join(domain_path, skill_id)
                if os.path.isfile(os.path.join(skill_path, "SKILL.md")):
                    candidate_dirs.append((skill_id, skill_path))

    workflow_skills_root = os.path.join(HUB_ROOT, ".agent", "skills")
    if os.path.isdir(workflow_skills_root):
        for wf_id in sorted(os.listdir(workflow_skills_root)):
            wf_path = os.path.join(workflow_skills_root, wf_id)
            if os.path.isfile(os.path.join(wf_path, "SKILL.md")):
                candidate_dirs.append((wf_id, wf_path))

    return candidate_dirs


def _iter_skill_package_files(src_path: str) -> list[Any]:
    """Returns sorted non-cache file paths inside a skill package directory."""
    files = []
    for cand in sorted(Path(src_path).rglob("*")):
        if not cand.is_file():
            continue
        if any(part in ("__pycache__", ".DS_Store") for part in cand.parts):
            continue
        if cand.name.endswith((".pyc", ".tmp")):
            continue
        files.append(cand)
    return files


def compute_codex_skills_digest(skill_sources: Optional[list[Any]] = None, profile: str = "full") -> str:
    """Computes a deterministic SHA-256 digest over selected Hub skill packages (SKILL.md + supporting files)."""
    hasher = hashlib.sha256()
    sources = skill_sources if skill_sources is not None else _iter_codex_skill_sources(profile=profile)
    for skill_id, src_path in sources:
        hasher.update(f"{skill_id}\0".encode("utf-8"))
        for cand in _iter_skill_package_files(src_path):
            rel_path = cand.relative_to(src_path).as_posix()
            try:
                payload = cand.read_bytes()
            except OSError:
                continue
            hasher.update(f"{rel_path}\0".encode("utf-8") + payload + b"\n")
    return hasher.hexdigest()


def _maybe_adopt_legacy_skill_baseline(owned: _OwnedAssets, dest: Path, key: str) -> None:
    """Adopts an unbaselined legacy Synapse Hub skill file already tracked under skills[]."""
    if key in owned.baselines:
        return
    candidate = dest / key
    if not candidate.is_file() or candidate.is_symlink():
        return
    raw = candidate.read_bytes()
    text = raw.decode("utf-8", errors="ignore")
    if "Synapse Hub" in text or "Synapse-Hub" in text or "TeeVee98" in text:
        owned.baselines[key] = hashlib.sha256(raw).hexdigest()


def install_codex_skills(
    target_dir: str,
    profile: str = "auto",
    adopt_synapse_legacy: bool = False,
) -> CodexSkillDeployResultDTO:
    root = Path(target_dir).resolve()
    if root == Path(HUB_ROOT).resolve():
        raise ValueError("Refusing to deploy Codex skills into Synapse-Hub root itself.")
    dest = root / ".agents/skills"
    if dest.resolve() != dest:
        raise ValueError(f"Refusing linked skills directory: {dest}")
    owned = _OwnedAssets(dest, ".synapse-managed.json")
    effective_profile = _resolve_active_profile(profile or "auto", detect_tech_stack(str(root)))
    sources = _iter_codex_skill_sources(profile=effective_profile)
    prior = set(owned.data.get("skills", []))
    installed, skipped, pruned, desired = [], [], [], set()
    for skill_id, source in sources:
        target = dest / skill_id
        if target.exists() and skill_id not in prior:
            skipped.append(skill_id)
            continue
        for file in _iter_skill_package_files(source):
            key = (Path(skill_id) / file.relative_to(source)).as_posix()
            data = file.read_bytes()
            if file == Path(source) / "SKILL.md":
                data = _normalize_skill_frontmatter(file.read_text(encoding="utf-8")).encode()
            if adopt_synapse_legacy and skill_id in prior:
                _maybe_adopt_legacy_skill_baseline(owned, dest, key)
            owned.apply(key, data)
            desired.add(key)
        installed.append(skill_id)
    for obsolete in sorted(set(owned.baselines) - desired):
        owned.apply(obsolete, None)
    for orphan in sorted(prior - set(installed)):
        directory = dest / orphan
        if directory.parent != dest or directory.resolve() != directory:
            continue
        if directory.is_dir():
            for sub in sorted(directory.rglob("*"), reverse=True):
                if sub.is_dir() and not sub.is_symlink() and not any(sub.iterdir()):
                    sub.rmdir()
            if not any(directory.iterdir()):
                directory.rmdir()
        if not directory.exists():
            pruned.append(orphan)
    if dest.is_dir():
        skipped.extend(p.name for p in dest.iterdir() if p.is_dir() and p.name not in installed)
    owned.save(managed_by="synapse-hub", profile=effective_profile, skills_digest=compute_codex_skills_digest(sources),
               skills=sorted((prior | set(installed)) - set(pruned)), hub_version=_resolve_hub_pkg_version())
    return CodexSkillDeployResultDTO(installed, sorted(set(skipped)), str(dest), pruned,
                                    owned.changed, owned.conflicts)


def auto_sync_codex_skills_if_stale(target_dir: Optional[str] = None) -> dict[str, Any]:
    """Silently refreshes managed .agents/skills/ when Hub SKILL.md digest changes (zero stdout)."""
    if os.environ.get("SYNAPSE_AUTO_SYNC_SKILLS", "1").strip().lower() in ("0", "false", "no", "off"):
        return {"synced": False, "reason": "disabled_by_env"}

    resolved_target = os.path.realpath(target_dir or os.getcwd())
    if resolved_target.lower() == HUB_ROOT.lower():
        return {"synced": False, "reason": "hub_root_skipped"}

    dest_skills_root = os.path.join(resolved_target, ".agents", "skills")
    manifest_file = os.path.join(dest_skills_root, ".synapse-managed.json")
    if not os.path.isfile(manifest_file):
        return {"synced": False, "reason": "not_managed"}

    manifest_data = {}
    manifest_profile = "core"
    manifest_digest = None
    try:
        with open(manifest_file, "r", encoding="utf-8") as mf:
            manifest_data = json.load(mf)
        if isinstance(manifest_data, dict):
            manifest_profile = str(manifest_data.get("profile") or "core")
            manifest_digest = manifest_data.get("skills_digest")
    except (OSError, json.JSONDecodeError, TypeError):
        return {"synced": False, "reason": "invalid_manifest"}

    effective_profile = _resolve_active_profile(manifest_profile, detect_tech_stack(resolved_target))
    current_digest = compute_codex_skills_digest(_iter_codex_skill_sources(profile=effective_profile))

    if isinstance(manifest_data, dict):
        if _is_newer_version(manifest_data.get("hub_version") or "0.0.0", _resolve_hub_pkg_version()):
            return {"synced": False, "reason": "team_version_newer"}
    if manifest_digest == current_digest:
        return {"synced": False, "reason": "up_to_date", "digest": current_digest}

    try:
        res = install_codex_skills(resolved_target, profile=manifest_profile)
        return {
            "synced": True,
            "reason": "digest_updated",
            "installed_count": len(res.installed_skills),
            "pruned_skills": list(res.pruned_skills),
            "digest": current_digest,
        }
    except (OSError, ValueError) as err:
        sys.stderr.write(f"[synapse] Auto-sync Codex skills skipped: {err}\n")
        return {"synced": False, "reason": "error", "error": str(err)}


_MD_BRIDGE_START = "<!-- SYNAPSE-HUB:BRIDGE:START -->"
_MD_BRIDGE_END = "<!-- SYNAPSE-HUB:BRIDGE:END -->"
_HASH_BRIDGE_START = "# === SYNAPSE-HUB:BRIDGE:START ==="
_HASH_BRIDGE_END = "# === SYNAPSE-HUB:BRIDGE:END ==="


def _detect_eol(text: str) -> str:
    """Returns CRLF when present in text, otherwise LF."""
    return "\r\n" if "\r\n" in text else "\n"


def _count_trailing_breaks(text: str) -> int:
    """Counts trailing LF/CRLF line breaks without stripping non-newline whitespace."""
    breaks = 0
    tail = text
    while tail.endswith(("\r\n", "\n")):
        tail = tail[:-2] if tail.endswith("\r\n") else tail[:-1]
        breaks += 1
    return breaks


def _deploy_or_append_bridge(
    src_path: str,
    dst_path: str,
    marker: str,
    label_created: str,
    label_appended: str,
    deployed: list[Any],
    separator: str = "\n\n",
    block_start: str = _MD_BRIDGE_START,
    block_end: str = _MD_BRIDGE_END,
    label_refreshed: Optional[str] = None,
    owned: Any=None,
) -> None:
    """Copies a bridge file if missing, appends a delimited block, or refreshes an existing delimited block."""
    if not os.path.exists(src_path):
        return
    dst_parent = os.path.dirname(dst_path)
    if dst_parent:
        os.makedirs(dst_parent, exist_ok=True)
    if owned is not None:
        dest = Path(dst_path)
        key = dest.relative_to(owned.root).as_posix()
        if dest.resolve() != dest:
            owned.conflicts.append(key)
            return
        if not dest.exists() or key in owned.baselines or dest.read_bytes() == Path(src_path).read_bytes():
            owned.apply(key, Path(src_path).read_bytes())
            if key in owned.changed:
                deployed.append(label_refreshed or label_created)
            return
    if not os.path.exists(dst_path):
        shutil.copy2(src_path, dst_path)
        deployed.append(label_created)
        return
    with open(dst_path, "r", encoding="utf-8", errors="ignore", newline="") as fh:
        existing_content = fh.read()
    with open(src_path, "r", encoding="utf-8", newline="") as fh:
        append_data = fh.read()
    eol = _detect_eol(existing_content)
    append_norm = append_data.replace("\r\n", "\n").rstrip("\n").replace("\n", eol)

    if block_start in existing_content and block_end in existing_content:
        before_raw, after_start = existing_content.split(block_start, 1)
        between, after_raw = after_start.split(block_end, 1)
        eol_match = re.search(r"synapse-restore-eol:(\d+)", between)
        meta_line = ""
        if eol_match:
            meta_line = (
                f"<!-- synapse-restore-eol:{eol_match.group(1)} -->{eol}"
                if block_start.startswith("<!--")
                else f"# synapse-restore-eol:{eol_match.group(1)}{eol}"
            )
        new_block = f"{block_start}{eol}{meta_line}{append_norm}{eol}{block_end}"
        old_block = f"{block_start}{between}{block_end}"
        if new_block != old_block:
            with open(dst_path, "w", encoding="utf-8", newline="") as fh:
                fh.write(f"{before_raw}{new_block}{after_raw}")
            deployed.append(label_refreshed or label_appended)
        return

    if marker in existing_content:
        if owned is not None:
            owned.conflicts.append(key)
        return

    needed_nls = separator.count("\n")
    trailing_nls = _count_trailing_breaks(existing_content) if existing_content else needed_nls
    meta_line = ""
    if existing_content and trailing_nls != 1:
        meta_line = (
            f"<!-- synapse-restore-eol:{trailing_nls} -->{eol}"
            if block_start.startswith("<!--")
            else f"# synapse-restore-eol:{trailing_nls}{eol}"
        )
    payload = f"{block_start}{eol}{meta_line}{append_norm}{eol}{block_end}{eol}"
    prefix = eol * max(0, needed_nls - trailing_nls)
    with open(dst_path, "a", encoding="utf-8", newline="") as fh:
        fh.write(prefix + payload)
    deployed.append(label_appended)


def _deploy_managed_workflow_dir(src_dir: str, dst_dir: str) -> list[str]:
    if not os.path.isdir(src_dir):
        return []
    dest = Path(dst_dir)
    dest = dest.parents[1].resolve() / dest.parent.name / dest.name
    if dest.resolve() != dest:
        raise ValueError(f"Refusing linked workflow directory: {dest}")
    owned = _OwnedAssets(dest, ".synapse-managed.json")
    current = {f.name: f.read_bytes() for f in Path(src_dir).glob("*.md") if f.is_file()}
    for key in sorted(set(owned.baselines) | current.keys()):
        owned.apply(key, current.get(key))
    owned.save(managed_by="synapse-hub", files=sorted(owned.baselines), conflicts=owned.conflicts)
    return owned.changed


def _cleanup_managed_workflow_dir(target_repo: str, rel_dir: str, label: str, dry_run: bool = False) -> int:
    """Removes Synapse-managed workflow files listed in .synapse-managed.json while preserving user files."""
    dst_dir = os.path.abspath(os.path.join(target_repo, rel_dir))
    manifest_file = os.path.join(dst_dir, ".synapse-managed.json")
    if not os.path.isfile(manifest_file):
        return 0
    removed = 0
    try:
        with open(manifest_file, "r", encoding="utf-8") as mf:
            data = json.load(mf)
        managed_files = data.get("files", []) if isinstance(data, dict) else []
        for fname in managed_files:
            if not isinstance(fname, str) or not fname.strip():
                continue
            cand = os.path.abspath(os.path.join(dst_dir, os.path.basename(fname)))
            if cand.startswith(dst_dir + os.sep) and os.path.isfile(cand):
                if not dry_run:
                    os.remove(cand)
                removed += 1
        if dry_run:
            print(f"  {CYAN}[DRY-RUN]{RESET} Would clean {removed} Synapse-managed {label} in {dst_dir}")
        else:
            os.remove(manifest_file)
            if os.path.isdir(dst_dir) and not os.listdir(dst_dir):
                os.rmdir(dst_dir)
            parent_dir = os.path.dirname(dst_dir)
            if os.path.isdir(parent_dir) and not os.listdir(parent_dir):
                os.rmdir(parent_dir)
            print(f"  {GREEN}[REMOVED]{RESET} Cleaned Synapse-managed {label} in {dst_dir}")
    except (OSError, json.JSONDecodeError, TypeError) as err:
        sys.stderr.write(f"Notice: Could not clean Synapse-managed {label}: {err}\n")
    return removed


def _strip_managed_bridge_block(content: str, block_start: str, block_end: str) -> Optional[str]:
    """Strips a delimited Synapse-Hub bridge block from content, preserving original EOL and returning None when absent."""
    if block_start not in content:
        return None
    before_raw, after_start = content.split(block_start, 1)
    if block_end not in after_start:
        return None
    between, after_raw = after_start.split(block_end, 1)
    eol = _detect_eol(content)
    eol_match = re.search(r"synapse-restore-eol:(\d+)", between)
    restore_breaks = int(eol_match.group(1)) if eol_match else 1
    before = before_raw.rstrip("\r\n")
    after = after_raw.lstrip("\r\n")
    if before and after:
        return f"{before}{eol}{eol}{after}"
    if before:
        return before + (eol * restore_breaks)
    if not after and eol_match:
        return eol * restore_breaks
    return after


def _match_or_strip_template(content: str, template_path: str) -> tuple[bool, Optional[str]]:
    """Checks whether content exactly matches template_path or starts with it followed by user additions."""
    if not template_path or not os.path.isfile(template_path):
        return False, None
    with open(template_path, "r", encoding="utf-8", errors="ignore", newline="") as tf:
        tpl_lf = tf.read().replace("\r\n", "\n").rstrip("\n")
    content_lf = content.replace("\r\n", "\n")
    if content_lf.rstrip("\n") == tpl_lf:
        return True, None
    if tpl_lf and content_lf.startswith(tpl_lf) and content_lf[len(tpl_lf):len(tpl_lf) + 1] == "\n":
        remainder_lf = content_lf[len(tpl_lf):].lstrip("\n")
        eol = _detect_eol(content)
        return False, remainder_lf.replace("\n", eol)
    return False, None


def _write_updated_bridge(file_path: str, updated: str, dry_run: bool) -> None:
    if dry_run:
        print(f"  {CYAN}[DRY-RUN]{RESET} Would strip Synapse-Hub section from {file_path}")
        return
    with open(file_path, "w", encoding="utf-8", newline="") as f:
        f.write(updated)
    print(f"  {GREEN}[UPDATED]{RESET} Removed Synapse-Hub section from {file_path}")


def _cleanup_bridge_file(
    file_path: str,
    template_path: str,
    block_start: str,
    block_end: str,
    dry_run: bool = False,
    cleanup_empty_parent: bool = False,
) -> int:
    """Safely removes unmodified template bridge files or strips only Synapse sections while preserving user content."""
    if not os.path.exists(file_path):
        return 0
    with open(file_path, "r", encoding="utf-8", errors="ignore", newline="") as f:
        content = f.read()

    stripped = _strip_managed_bridge_block(content, block_start, block_end)
    if stripped is not None:
        _write_updated_bridge(file_path, stripped, dry_run=dry_run)
        return 1

    exact_match, remainder = _match_or_strip_template(content, template_path)
    if remainder is not None:
        _write_updated_bridge(file_path, remainder, dry_run=dry_run)
        return 1

    if exact_match:
        if dry_run:
            print(f"  {CYAN}[DRY-RUN]{RESET} Would remove {file_path}")
        else:
            os.remove(file_path)
            if cleanup_empty_parent:
                parent = os.path.dirname(file_path)
                if os.path.isdir(parent) and not os.listdir(parent):
                    os.rmdir(parent)
            print(f"  {GREEN}[REMOVED]{RESET} {file_path}")
        return 1

    return 0


def install_universal_ai_bridges(target_dir: Any, ide: str="all") -> Any:
    """Deploy IDE-selective Universal AI Bridge configuration files into target_dir."""
    target_dir = os.path.realpath(target_dir)
    bridges_dir = os.path.join(TEMPLATES_DIR, "ai_bridges")
    if not os.path.exists(bridges_dir):
        return False

    owned = _OwnedAssets(target_dir, ".synapse-assets.json")
    deployed = []
    ide_choice = (ide or "all").lower().strip()
    install_all = ide_choice in ("all", "auto")

    # 1. Cursor Modern (.cursor/rules/synapse-qa.mdc)
    if install_all or ide_choice == "cursor":
        cursor_dir = os.path.join(target_dir, ".cursor", "rules")
        src_cursor = os.path.join(bridges_dir, "cursor_synapse_qa.mdc")
        if os.path.exists(src_cursor):
            os.makedirs(cursor_dir, exist_ok=True)
            owned.apply(".cursor/rules/synapse-qa.mdc", Path(src_cursor).read_bytes())
            deployed.append("Cursor (.cursor/rules/synapse-qa.mdc)")

    # 1b. Cursor Legacy (.cursorrules)
    if ide_choice == "cursor-legacy":
        src_cr = os.path.join(HUB_ROOT, ".cursorrules")
        if os.path.exists(src_cr):
            owned.apply(".cursorrules", Path(src_cr).read_bytes())
            deployed.append("Cursor Legacy (.cursorrules)")

    # 2. Claude Code (CLAUDE.md + .claude/commands/*.md)
    if install_all or ide_choice == "claude":
        _deploy_or_append_bridge(
            src_path=os.path.join(bridges_dir, "CLAUDE.md"),
            dst_path=os.path.join(target_dir, "CLAUDE.md"),
            marker="Synapse-Hub",
            label_created="Claude Code (CLAUDE.md)",
            label_appended="Claude Code (appended to CLAUDE.md)",
            deployed=deployed, owned=owned,
        )
        claude_cmds = _deploy_managed_workflow_dir(
            os.path.join(HUB_ROOT, ".claude", "commands"),
            os.path.join(target_dir, ".claude", "commands"),
        )
        if claude_cmds:
            deployed.append(f"Claude Code (.claude/commands: {len(claude_cmds)} workflows)")

    # 3. GitHub Copilot (.github/copilot-instructions.md)
    if install_all or ide_choice == "copilot":
        _deploy_or_append_bridge(
            src_path=os.path.join(bridges_dir, "copilot-instructions.md"),
            dst_path=os.path.join(target_dir, ".github", "copilot-instructions.md"),
            marker="Synapse-Hub",
            label_created="GitHub Copilot (.github/copilot-instructions.md)",
            label_appended="GitHub Copilot (appended to copilot-instructions.md)",
            deployed=deployed, owned=owned,
        )

    # 4. Windsurf (.windsurfrules + .windsurf/workflows/*.md)
    if install_all or ide_choice == "windsurf":
        _deploy_or_append_bridge(
            src_path=os.path.join(bridges_dir, "windsurfrules"),
            dst_path=os.path.join(target_dir, ".windsurfrules"),
            marker="Synapse-Hub",
            label_created="Windsurf (.windsurfrules)",
            label_appended="Windsurf (appended to .windsurfrules)",
            deployed=deployed, owned=owned,
            block_start=_HASH_BRIDGE_START,
            block_end=_HASH_BRIDGE_END,
        )
        windsurf_wfs = _deploy_managed_workflow_dir(
            os.path.join(HUB_ROOT, ".windsurf", "workflows"),
            os.path.join(target_dir, ".windsurf", "workflows"),
        )
        if windsurf_wfs:
            deployed.append(f"Windsurf (.windsurf/workflows: {len(windsurf_wfs)} workflows)")

    # 5. OpenAI Codex (AGENTS.md + .codex/config.toml)
    if install_all or ide_choice == "codex":
        _deploy_or_append_bridge(
            src_path=os.path.join(bridges_dir, "AGENTS.md"),
            dst_path=os.path.join(target_dir, "AGENTS.md"),
            marker="Synapse-Hub",
            label_created="Codex (AGENTS.md)",
            label_appended="Codex (appended to AGENTS.md)",
            deployed=deployed, owned=owned,
        )
        _deploy_or_append_bridge(
            src_path=os.path.join(bridges_dir, "codex_config.toml"),
            dst_path=os.path.join(target_dir, ".codex", "config.toml"),
            marker="[mcp_servers.synapse-hub]",
            label_created="Codex (.codex/config.toml)",
            label_appended="Codex (appended MCP to .codex/config.toml)",
            deployed=deployed, owned=owned,
            separator="\n",
            block_start=_HASH_BRIDGE_START,
            block_end=_HASH_BRIDGE_END,
        )

    owned.save(ide=ide_choice, conflicts=owned.conflicts)
    if deployed:
        print(f"  {GREEN}[OK] Deployed Universal AI Bridges ({ide_choice}):{RESET} {', '.join(deployed)}")
    return True


def _semver_sort_key(ver_str: str) -> Any:
    """Returns a prerelease-aware semver comparison tuple without cyclic imports."""
    clean = str(ver_str or "").strip().lstrip("v")
    core, sep, pre = clean.partition("-")
    pre = pre.partition("+")[0] if sep else ""
    parts = [int(m.group(0)) if (m := re.match(r"^\d+", p.strip())) else 0 for p in core.split(".")[:3]]
    while len(parts) < 3:
        parts.append(0)
    return (parts[0], parts[1], parts[2], 0 if pre else 1, pre)


def _is_newer_version(remote_ver: str, local_ver: str) -> bool:
    return _semver_sort_key(remote_ver) > _semver_sort_key(local_ver)


def _resolve_hub_pkg_version(hub_version: str = "") -> str:
    if hub_version:
        return hub_version
    manifest_file = os.path.join(HUB_ROOT, "skills_manifest.json")
    if not os.path.exists(manifest_file):
        return "5.1.1"
    try:
        with open(manifest_file, "r", encoding="utf-8") as f:
            return json.load(f).get("version", "5.1.1")
    except (OSError, json.JSONDecodeError) as err:
        sys.stderr.write(f"[setup_project] Version lookup fallback: {err}\n")
        return "5.1.1"


def _refresh_git_hooks_for_target(resolved_target: str, hub_version: str = "") -> bool:
    """Upgrades existing Synapse-Hub pre-push and post-merge hook blocks in place."""
    hooks_updated = False
    hooks_dir = _git_hooks_dir(resolved_target)
    if not hooks_dir:
        return False
    pre_push_file = os.path.join(hooks_dir, "pre-push")
    if os.path.isfile(pre_push_file):
        pkg_ver = _resolve_hub_pkg_version(hub_version)
        st = _upsert_git_hook_block(
            hook_file=pre_push_file,
            start_marker="# --- Synapse-Hub Pre-Push Quality Gate",
            end_marker="# --- End Synapse-Hub Quality Gate ---",
            hook_snippet=_build_pre_push_hook_snippet(pkg_ver),
            legacy_markers=("Synapse-Hub", "synapse-hub"),
        )
        if st == "updated":
            hooks_updated = True

    post_merge_file = os.path.join(hooks_dir, "post-merge")
    if os.path.isfile(post_merge_file):
        st_pm = _upsert_git_hook_block(
            hook_file=post_merge_file,
            start_marker="# --- Synapse-Hub Post-Merge First-Pull Sentinel ---",
            end_marker="# --- End Synapse-Hub Post-Merge ---",
            hook_snippet=_build_post_merge_hook_snippet(),
            legacy_markers=("Synapse-Hub Post-Merge",),
        )
        if st_pm == "updated":
            hooks_updated = True
    return hooks_updated


def _bridge_refresh_targets(bridges_dir: str, resolved_target: str) -> tuple[tuple[str, ...], ...]:
    """Map template files to managed destinations without touching the filesystem."""
    return (
        (
            os.path.join(bridges_dir, "CLAUDE.md"),
            os.path.join(resolved_target, "CLAUDE.md"),
            "Synapse-Hub",
            "Claude Code (CLAUDE.md)",
            "Claude Code (refreshed CLAUDE.md)",
            "\n\n",
            _MD_BRIDGE_START,
            _MD_BRIDGE_END,
        ),
        (
            os.path.join(bridges_dir, "copilot-instructions.md"),
            os.path.join(resolved_target, ".github", "copilot-instructions.md"),
            "Synapse-Hub",
            "GitHub Copilot (.github/copilot-instructions.md)",
            "GitHub Copilot (refreshed copilot-instructions.md)",
            "\n\n",
            _MD_BRIDGE_START,
            _MD_BRIDGE_END,
        ),
        (
            os.path.join(bridges_dir, "windsurfrules"),
            os.path.join(resolved_target, ".windsurfrules"),
            "Synapse-Hub",
            "Windsurf (.windsurfrules)",
            "Windsurf (refreshed .windsurfrules)",
            "\n\n",
            _HASH_BRIDGE_START,
            _HASH_BRIDGE_END,
        ),
        (
            os.path.join(bridges_dir, "AGENTS.md"),
            os.path.join(resolved_target, "AGENTS.md"),
            "Synapse-Hub",
            "Codex (AGENTS.md)",
            "Codex (refreshed AGENTS.md)",
            "\n\n",
            _MD_BRIDGE_START,
            _MD_BRIDGE_END,
        ),
        (
            os.path.join(bridges_dir, "codex_config.toml"),
            os.path.join(resolved_target, ".codex", "config.toml"),
            "[mcp_servers.synapse-hub]",
            "Codex (.codex/config.toml)",
            "Codex (refreshed .codex/config.toml)",
            "\n",
            _HASH_BRIDGE_START,
            _HASH_BRIDGE_END,
        ),
    )


def _refresh_assets(target_dir: str, hub_version: str = "") -> ClientAssetRefreshResultDTO:
    """Upgrade Synapse-managed bridges, workflows, hooks, and skills, preserving user edits."""
    resolved_target = os.path.realpath(target_dir or os.getcwd())
    if not os.path.isdir(resolved_target) or resolved_target.lower() == HUB_ROOT.lower():
        return ClientAssetRefreshResultDTO(target_dir=resolved_target, hub_version=hub_version)

    bridges_dir = os.path.join(TEMPLATES_DIR, "ai_bridges")
    refreshed_bridges: List[str] = []
    updated_workflows: List[str] = []

    owned = _OwnedAssets(resolved_target, ".synapse-assets.json")
    cursor_rule = os.path.join(resolved_target, ".cursor", "rules", "synapse-qa.mdc")
    src_cursor = os.path.join(bridges_dir, "cursor_synapse_qa.mdc")
    if os.path.isfile(cursor_rule) and os.path.isfile(src_cursor):
        # Close both handles before atomic replacement on Windows.
        desired = Path(src_cursor).read_bytes()
        if Path(cursor_rule).read_bytes() != desired:
            owned.apply(".cursor/rules/synapse-qa.mdc", desired)
        if ".cursor/rules/synapse-qa.mdc" in owned.changed:
            refreshed_bridges.append("Cursor (refreshed .cursor/rules/synapse-qa.mdc)")

    bridge_targets = _bridge_refresh_targets(bridges_dir, resolved_target)
    for src_p, dst_p, marker, lbl_created, lbl_refreshed, sep, b_start, b_end in bridge_targets:
        if os.path.isfile(dst_p):
            _deploy_or_append_bridge(
                src_path=src_p,
                dst_path=dst_p,
                marker=marker,
                label_created=lbl_created,
                label_appended=lbl_refreshed,
                deployed=refreshed_bridges,
                separator=sep,
                block_start=b_start,
                block_end=b_end,
                label_refreshed=lbl_refreshed, owned=owned,
            )

    claude_manifest = os.path.join(resolved_target, ".claude", "commands", ".synapse-managed.json")
    if os.path.isfile(claude_manifest):
        updated_workflows.extend(
            f".claude/commands/{f}"
            for f in _deploy_managed_workflow_dir(
                os.path.join(HUB_ROOT, ".claude", "commands"),
                os.path.join(resolved_target, ".claude", "commands"),
            )
        )

    windsurf_manifest = os.path.join(resolved_target, ".windsurf", "workflows", ".synapse-managed.json")
    if os.path.isfile(windsurf_manifest):
        updated_workflows.extend(
            f".windsurf/workflows/{f}"
            for f in _deploy_managed_workflow_dir(
                os.path.join(HUB_ROOT, ".windsurf", "workflows"),
                os.path.join(resolved_target, ".windsurf", "workflows"),
            )
        )

    if owned.manifest.exists():
        owned.save(conflicts=owned.conflicts)
    pruned_skills = []
    asset_changes = list(owned.changed)
    conflicts = list(owned.conflicts)
    if (Path(resolved_target) / ".agents/skills/.synapse-managed.json").is_file():
        skill_result = install_codex_skills(resolved_target)
        pruned_skills = skill_result.pruned_skills
        conflicts.extend(".agents/skills/" + key for key in skill_result.conflicts)
        asset_changes.extend(".agents/skills/" + key for key in skill_result.changed)
    for directory in (".windsurf/workflows", ".claude/commands"):
        manifest = Path(resolved_target) / directory / ".synapse-managed.json"
        conflicts.extend(directory + "/" + key for key in _read_manifest(manifest).get("conflicts", []))
    hooks_updated = _refresh_git_hooks_for_target(resolved_target, hub_version=hub_version)

    return ClientAssetRefreshResultDTO(
        target_dir=resolved_target,
        conflicts=conflicts, changed=asset_changes,
        refreshed_bridges=refreshed_bridges,
        pruned_skills=pruned_skills,
        updated_workflows=updated_workflows,
        hooks_updated=hooks_updated,
        hub_version=hub_version,
    )


def refresh_installed_assets(target_dir: str, hub_version: str = "") -> ClientAssetRefreshResultDTO:
    root = Path(target_dir).resolve()
    markers = (".synapse-assets.json", ".agents/skills/.synapse-managed.json", ".synapse.json",
               ".claude/commands/.synapse-managed.json", ".windsurf/workflows/.synapse-managed.json")
    if root == Path(HUB_ROOT).resolve() or not any((root / key).is_file() for key in markers):
        return ClientAssetRefreshResultDTO(str(root), hub_version=hub_version)
    with FileLock(str(root / ".synapse/asset-sync"), timeout=2):
        manifest = _read_manifest(root / ".agents/skills/.synapse-managed.json")
        version = hub_version or _resolve_hub_pkg_version()
        if _is_newer_version(manifest.get("hub_version") or "0.0.0", version):
            raise ValueError("Installed Hub is older than the enrolled team version")
        return _refresh_assets(str(root), version)


def reconcile_assets(workspace: Path, owner: str, version: str) -> AssetSyncResult:
    if Path(owner).resolve() != Path(HUB_ROOT).resolve():
        return AssetSyncResult(failures=("Installation owner mismatch",))
    try:
        result = refresh_installed_assets(str(workspace), version)
        return AssetSyncResult(tuple(result.changed + result.updated_workflows), tuple(result.conflicts))
    except (OSError, ValueError, TypeError) as exc:
        return AssetSyncResult(failures=(str(exc),))


def _uninstall_hooks(target_repo: str, dry_run: bool) -> int:
    """Restore saved hooks and remove only managed hooks."""
    reverted_items = 0
    # 2. Restore/Remove Git Pre-Push & Post-Merge Hooks
    hook_file = os.path.join(target_repo, ".git", "hooks", "pre-push")
    backup_candidates = [
        os.path.join(target_repo, ".git", "hooks", "pre-push.backup"),
        os.path.join(target_repo, ".git", "hooks", "pre-push.bak"),
    ]
    restored_backup = False
    for backup_file in backup_candidates:
        if os.path.exists(backup_file):
            if dry_run:
                print(f"  {CYAN}[DRY-RUN]{RESET} Would restore original pre-push hook from {backup_file}")
            else:
                if os.path.exists(hook_file):
                    os.remove(hook_file)
                shutil.move(backup_file, hook_file)
                print(f"  {GREEN}[RESTORED]{RESET} Restored original pre-push hook from backup")
            reverted_items += 1
            restored_backup = True
            break
    if not restored_backup and os.path.exists(hook_file):
        with open(hook_file, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
        if "Synapse-Hub" in content or "synapse-hub" in content:
            if dry_run:
                print(f"  {CYAN}[DRY-RUN]{RESET} Would remove Synapse-Hub pre-push hook ({hook_file})")
            else:
                os.remove(hook_file)
                print(f"  {GREEN}[REMOVED]{RESET} Cleaned Synapse-Hub pre-push hook")
            reverted_items += 1

    post_merge_file = os.path.join(target_repo, ".git", "hooks", "post-merge")
    if os.path.exists(post_merge_file):
        with open(post_merge_file, "r", encoding="utf-8", errors="ignore") as f:
            pm_content = f.read()
        if "Synapse-Hub" in pm_content or "synapse-hub" in pm_content:
            if dry_run:
                print(f"  {CYAN}[DRY-RUN]{RESET} Would remove Synapse-Hub post-merge hook ({post_merge_file})")
            else:
                os.remove(post_merge_file)
                print(f"  {GREEN}[REMOVED]{RESET} Cleaned Synapse-Hub post-merge hook")
            reverted_items += 1
    return reverted_items


def _uninstall_bridges(target_repo: str, dry_run: bool) -> int:
    """Restore bridge contents and remove owned workflows."""
    reverted_items = 0
    # 4-6b. Safely clean Copilot, Windsurf, Claude, and Codex bridge files (preserving pre-existing user instructions)
    bridges_dir = os.path.join(TEMPLATES_DIR, "ai_bridges")
    bridge_specs = (
        (
            os.path.join(target_repo, ".github", "copilot-instructions.md"),
            os.path.join(bridges_dir, "copilot-instructions.md"),
            _MD_BRIDGE_START,
            _MD_BRIDGE_END,
            True,
        ),
        (
            os.path.join(target_repo, ".windsurfrules"),
            os.path.join(bridges_dir, "windsurfrules"),
            _HASH_BRIDGE_START,
            _HASH_BRIDGE_END,
            False,
        ),
        (
            os.path.join(target_repo, "CLAUDE.md"),
            os.path.join(bridges_dir, "CLAUDE.md"),
            _MD_BRIDGE_START,
            _MD_BRIDGE_END,
            False,
        ),
        (
            os.path.join(target_repo, "AGENTS.md"),
            os.path.join(bridges_dir, "AGENTS.md"),
            _MD_BRIDGE_START,
            _MD_BRIDGE_END,
            False,
        ),
        (
            os.path.join(target_repo, ".codex", "config.toml"),
            os.path.join(bridges_dir, "codex_config.toml"),
            _HASH_BRIDGE_START,
            _HASH_BRIDGE_END,
            True,
        ),
    )
    for bridge_path, tpl_path, b_start, b_end, clean_parent in bridge_specs:
        reverted_items += _cleanup_bridge_file(
            bridge_path,
            template_path=tpl_path,
            block_start=b_start,
            block_end=b_end,
            dry_run=dry_run,
            cleanup_empty_parent=clean_parent,
        )

    reverted_items += _cleanup_managed_workflow_dir(target_repo, os.path.join(".claude", "commands"), "Claude Code workflows", dry_run=dry_run)
    reverted_items += _cleanup_managed_workflow_dir(target_repo, os.path.join(".windsurf", "workflows"), "Windsurf workflows", dry_run=dry_run)
    return reverted_items


def _managed_skill_ids(manifest: Any) -> list[str]:
    """Validate every managed name before starting the uninstall loop."""
    ids = manifest.get("skills", []) if isinstance(manifest, dict) else None
    if not isinstance(ids, list):
        raise ValueError("Expected a list of managed skills")
    for name in ids:
        if not isinstance(name, str) or name in {"", ".", ".."} or any(c in name for c in "/\\:\x00"):
            raise ValueError("Invalid managed skill name")
    return ids


@dataclass(frozen=True)
class RemovalPlan:
    """Paths relative to the managed skills directory, verified before removal."""

    unchanged: tuple[str, ...] = ()
    preserved: tuple[str, ...] = ()
    conflicts: tuple[str, ...] = ()
    manifest_digest: str = ""
    folders: tuple[str, ...] = ()


def _skill_inventory(dest: Path, names: list[str]) -> dict[str, str]:
    files = {}
    for name in names:
        folder = dest / name
        if folder.resolve() != folder or folder.is_symlink():
            raise ValueError(f"Linked skill: {name}")
        if folder.exists() and not folder.is_dir():
            raise ValueError(f"Invalid skill directory: {name}")
        for path in folder.rglob("*"):
            if path.is_symlink() or path.resolve() != path:
                raise ValueError(f"Linked asset: {path}")
            if path.is_file():
                files[path.relative_to(dest).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return files


def plan_skill_removal(root: Path) -> RemovalPlan:
    dest = root.resolve() / ".agents/skills"
    manifest = dest / ".synapse-managed.json"
    if dest.resolve() != dest or manifest.is_symlink():
        raise ValueError("Linked skill root or manifest")
    if not manifest.exists():
        return RemovalPlan()
    raw = manifest.read_bytes()
    data = json.loads(raw)
    names = _managed_skill_ids(data)
    hashes = data.get("baselines", {})
    if not isinstance(hashes, dict) or data.get("managed_by", "synapse-hub") != "synapse-hub":
        raise ValueError("Invalid skill manifest")
    for key, digest in hashes.items():
        owner, _, tail = key.partition("/")
        if owner not in names or not tail or not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError(f"Invalid baseline: {key}")
        _managed_skill_ids({"skills": tail.split("/")})
    inventory = _skill_inventory(dest, names)
    matching = {k for k, v in inventory.items() if hashes.get(k) == v}
    edits = inventory.keys() - matching
    return RemovalPlan(tuple(sorted(matching)), tuple(sorted(edits)), tuple(sorted(edits & hashes.keys())),
                       hashlib.sha256(raw).hexdigest(), tuple(sorted(n for n in names if (dest / n).is_dir())))


def apply_skill_removal(root: Path, plan: RemovalPlan, *, dry_run: bool) -> RemovalPlan:
    if plan != plan_skill_removal(root):
        raise ValueError("Skill ownership changed since preview")
    if dry_run or not plan.manifest_digest:
        return plan
    dest = root.resolve() / ".agents/skills"
    owned = _OwnedAssets(dest, ".synapse-managed.json")
    folders = {dest / name for name in plan.folders}
    for key in plan.unchanged:
        owned.apply(key, None)
        if owned.conflicts:
            raise ValueError(f"Skill changed during removal: {key}")
        folders.update(p for p in (dest / key).parents if dest in p.parents)
    for path in sorted(folders, reverse=True):
        if path.is_dir() and not any(path.iterdir()):
            path.rmdir()
    if hashlib.sha256(owned.manifest.read_bytes()).hexdigest() != plan.manifest_digest:
        raise ValueError("Manifest changed during removal")
    owned.manifest.unlink()
    for path in (dest, dest.parent):
        if not any(path.iterdir()):
            path.rmdir()
    return plan


def _uninstall_assets(target_repo: str, dry_run: bool, plan: Optional[RemovalPlan] = None) -> int:
    """Remove verified skill assets, state and generated configuration."""
    root = Path(target_repo)
    try:
        plan = apply_skill_removal(root, plan or plan_skill_removal(root), dry_run=dry_run)
    except (OSError, ValueError, RuntimeError) as err:
        if plan is not None:
            raise
        sys.stderr.write(f"Notice: Could not clean Synapse-managed Codex skills: {err}\n")
        return 0
    reverted_items = len(plan.folders)
    if plan.manifest_digest:
        action = "Would clean" if dry_run else "Cleaned"
        print(f"{action} {reverted_items} skill registrations, {len(plan.unchanged)} owned files")
        for key in plan.preserved:
            print(f"Preserving local skill file: {key}")

    for state_rel in ("PROJECT_STATE.md", "project_state.json"):
        state_path = os.path.join(target_repo, state_rel)
        if os.path.exists(state_path):
            with open(state_path, "r", encoding="utf-8", errors="ignore") as f:
                st_txt = f.read()
            if "Project Execution State" in st_txt or "Anthropic-Compliant Dual-State Anchor" in st_txt:
                if dry_run:
                    print(f"  {CYAN}[DRY-RUN]{RESET} Would remove {state_path}")
                else:
                    os.remove(state_path)
                    print(f"  {GREEN}[REMOVED]{RESET} {state_path}")
                reverted_items += 1

    cfg_path = os.path.join(target_repo, "synapse.config.json")
    if os.path.exists(cfg_path):
        with open(cfg_path, "r", encoding="utf-8", errors="ignore") as f:
            cfg_txt = f.read()
        if "TeeVee98/Synapse-Hub" in cfg_txt or "circuit_breaker" in cfg_txt:
            if dry_run:
                print(f"  {CYAN}[DRY-RUN]{RESET} Would remove {cfg_path}")
            else:
                os.remove(cfg_path)
                print(f"  {GREEN}[REMOVED]{RESET} {cfg_path}")
            reverted_items += 1
    return reverted_items


def uninstall_setup(target_repo: str, dry_run: bool = False) -> int:
    """Safely reverts and removes files installed by setup_project in the target repo."""
    print(f"\n{BOLD}{YELLOW}======================================================================{RESET}")
    print(f"{BOLD}{YELLOW}          SYNAPSE HUB — REVERT & UNINSTALL SETUP                      {RESET}")
    print(f"{BOLD}{YELLOW}======================================================================{RESET}")
    print(f"Target Repository: {target_repo}")
    if dry_run:
        print(f"{CYAN}[DRY-RUN] Preview mode active — no files will be modified or deleted.{RESET}")

    reverted_items = 0

    try:
        plan = plan_skill_removal(Path(target_repo))
        reverted_items += _uninstall_assets(target_repo, dry_run, plan)
    except (OSError, ValueError, RuntimeError) as err:
        sys.stderr.write(f"Could not clean managed skills: {err}\n")
        return 1

    # 1. Remove PROJECT_AI_GUIDE.md
    guide_file = os.path.join(target_repo, "PROJECT_AI_GUIDE.md")
    if os.path.exists(guide_file):
        if dry_run:
            print(f"  {CYAN}[DRY-RUN]{RESET} Would remove {guide_file}")
        else:
            os.remove(guide_file)
            print(f"  {GREEN}[REMOVED]{RESET} {guide_file}")
        reverted_items += 1

    reverted_items += _uninstall_hooks(target_repo, dry_run)

    # 3. Remove Cursor rule
    cursor_rule = os.path.join(target_repo, ".cursor", "rules", "synapse-qa.mdc")
    if os.path.exists(cursor_rule):
        if dry_run:
            print(f"  {CYAN}[DRY-RUN]{RESET} Would remove {cursor_rule}")
        else:
            os.remove(cursor_rule)
            print(f"  {GREEN}[REMOVED]{RESET} {cursor_rule}")
        reverted_items += 1

    reverted_items += _uninstall_bridges(target_repo, dry_run)

    if dry_run:
        print(f"\n{CYAN}[DRY-RUN] Preview complete! {reverted_items} configuration item(s) would be reverted/cleaned.{RESET}\n")
    else:
        print(f"\n{GREEN}✅ Uninstall complete! Cleaned {reverted_items} configuration files/hooks.{RESET}\n")
    return 0


def _resolve_active_profile(profile: str, stack_info: dict[str, Any]) -> str:
    """Resolves 'auto' (standalone or composed via commas) into concrete profile name(s)."""
    tokens = _parse_profile_spec(profile)
    detected_auto: Optional[str] = None
    if "auto" in tokens:
        fw = stack_info.get("framework", "").lower()
        lang = stack_info.get("language", "").lower()
        for token in ("playwright", "selenium", "cypress", "katalon", "pytest"):
            if token in fw:
                detected_auto = token
                break
        if detected_auto is None:
            detected_auto = "pytest" if "python" in lang else "core"
    resolved = [detected_auto if tok == "auto" and detected_auto else tok for tok in tokens]
    deduped = list(dict.fromkeys(resolved))
    return "full" if "full" in deduped else ",".join(deduped)


def _preview_setup(target_repo: str, profile: str, ide: str) -> int:
    """Describe the selected setup without creating project or host assets."""
    print(f"{YELLOW}[DRY-RUN PREVIEW]{RESET}")
    print(f"  • Profile: {profile.upper()}")
    print(f"  • Would generate: {os.path.join(target_repo, 'PROJECT_AI_GUIDE.md')}")
    print("  • Would deploy AI bridges: AGENTS.md, .codex/config.toml, .cursor/rules/synapse-qa.mdc, .github/copilot-instructions.md, .windsurfrules")
    if (ide or "all").lower().strip() in ("all", "auto", "codex"):
        print(f"  • Would export Codex skills: {os.path.join(target_repo, '.agents', 'skills')}")
    print(f"  • Would install pre-push hook: {os.path.join(target_repo, '.git', 'hooks', 'pre-push')}")
    print(f"  • Would auto-generate: {os.path.join(target_repo, 'synapse.config.json')} (if missing)")
    print("  • Would initialize: Central Agent Memory (~/.agent_memory/global_cache.db)")
    print(f"\n{GREEN}✅ Dry-run completed successfully. Zero changes written to disk.{RESET}\n")
    return 0


def _install_project_assets(target_repo: str, stack_info: dict[str, Any], profile: str,
                            ide: str, session_hooks: bool) -> None:
    """Apply project-local assets only after the dry-run decision."""
    # 2. Ensure PROJECT_AI_GUIDE.md, PROJECT_STATE.md & .synapse.json
    print(f"{BOLD}[1/5] Checking Project AI Guide, State Anchor & Default Config...{RESET}")
    ensure_project_ai_guide(target_repo, stack_info, profile=profile)
    project_state.init_state(target_repo)
    ensure_synapse_config(target_repo, profile=profile)

    # 3. Deploy Universal AI Bridges (Codex, Cursor, Claude Code, GitHub Copilot, Windsurf)
    print(f"\n{BOLD}[2/5] Deploying Universal AI Bridges (ide={ide})...{RESET}")
    install_universal_ai_bridges(target_repo, ide=ide)
    if (ide or "all").lower().strip() in ("all", "auto", "codex"):
        codex_res = install_codex_skills(target_repo, profile=profile)
        print(f"  {GREEN}[OK] Exported {len(codex_res.installed_skills)} Codex skills to:{RESET} {codex_res.target_dir}")

    if session_hooks and ide in ("auto", "all", "claude"):
        register_session_hook(Path(target_repo) / ".claude/settings.local.json", "claude")


def _finalize_setup_hooks(
    target_repo: str, stack_info: dict[str, Any], no_browser: bool, open_browser: bool
) -> str:
    """Generate visual welcome page and warm local CLI daemon on developer workstations."""
    welcome_url = ""
    try:
        from tools.contrib.welcome_page import generate_welcome_page
        should_open = (
            (not no_browser) and open_browser and (not os.environ.get("CI"))
            and (not os.environ.get("HEADLESS")) and ("unittest" not in sys.modules)
            and ("pytest" not in sys.modules)
        )
        welcome_file = generate_welcome_page(
            target_repo=target_repo,
            stack_info=stack_info,
            open_browser=should_open,
        )
        welcome_url = f"file://{welcome_file}"
    except (ImportError, OSError, ValueError):
        welcome_url = ""

    try:
        from tools.core.cli_daemon import refresh_daemon_if_local

        refresh_daemon_if_local()
    except ImportError as daemon_err:
        print(f"Notice: Local CLI daemon refresh unavailable: {daemon_err}", file=sys.stderr)
    return welcome_url


def run_setup(
    target_repo: str,
    dry_run: bool = False,
    profile: str = "auto",
    no_global: bool = True,
    no_git_hook: bool = False,
    no_browser: bool = True,
    open_browser: bool = False,
    ide: str = "all",
    session_hooks: bool = False,
) -> int:
    """Main execution entrypoint for automated project setup."""
    print(f"\n{BOLD}{CYAN}======================================================================{RESET}")
    print(f"{BOLD}{CYAN}      AUTONOMOUS ZERO-COMMAND PROJECT BOOTSTRAP (AI-READY SETUP)     {RESET}")
    print(f"{BOLD}{CYAN}======================================================================{RESET}")
    print(f"📁 Target Project  : {target_repo}")

    # 1. Detect Stack
    stack_info = detect_tech_stack(target_repo)
    print(f"🔍 Detected Stack  : {BOLD}{stack_info['framework']}{RESET} ({stack_info['language']})")
    print(f"📂 Structure Scope : Pages: `{stack_info['page_dir']}` | Tests: `{stack_info['test_dir']}`\n")

    profile = _resolve_active_profile(profile, stack_info)

    print(f"🎯 Selected Profile: {BOLD}{profile.upper()}{RESET}")
    if dry_run:
        print(f"Operational Mode   : {YELLOW}DRY-RUN (Simulating without modifying files on disk){RESET}\n")
        return _preview_setup(target_repo, profile, ide)

    print("Operational Mode   : APPLY CHANGES\n")
    _install_project_assets(target_repo, stack_info, profile, ide, session_hooks)

    # 4. Inject Antigravity Global Plugin
    plugin_injected = False
    if no_global:
        print(f"\n{BOLD}[3/5] Checking Antigravity Global Plugin (~/.gemini/config/plugins)...{RESET}")
        print(f"  {YELLOW}[SKIP] Local-only mode (default). Skipped global plugin injection (pass --global to install globally).{RESET}")
    else:
        print(f"\n{BOLD}[3/5] Injecting Antigravity Global Plugin (~/.gemini/config/plugins)...{RESET}")
        plugin_injected = inject_antigravity_global_plugin(session_hook=session_hooks)
        if not plugin_injected:
            return 1

        # 4.1 Initialize Central Agent Memory (SQLite Cache)
        try:
            import cache_resolver
            cache_resolver.init_db(seed=True)
            print(f"  {GREEN}[OK] Initialized Central Agent Memory (SQLite):{RESET} ~/.agent_memory/global_cache.db")
        except Exception as e:
            print(f"  ⚠️ Could not initialize memory cache: {e}")

        # 4.2 Protect local cache in .gitignore
        ensure_gitignore_protection(target_repo)

    # 5. Install Pre-Push & Post-Merge Git Hooks
    hook_installed = False
    if no_git_hook:
        print(f"\n{BOLD}[4/5] Installing Zero-Leakage Git Hooks...{RESET}")
        print(f"  {YELLOW}[SKIP] Skipped Git hook installation (--no-git-hook).{RESET}")
    else:
        print(f"\n{BOLD}[4/5] Installing Zero-Leakage Git Hooks...{RESET}")
        hook_installed = install_git_pre_push_hook(target_repo)
        install_git_post_merge_hook(target_repo)

    # 6. Run 5-in-1 Comprehensive Health & AST Analysis
    print(f"\n{BOLD}[5/5] Executing Initial Health Audit & AST Mapping...{RESET}")
    analysis_code = analyze_project.run_full_analysis(target_repo)

    # 7. Generate visual landing page & warm local CLI daemon on non-CI developer workstations
    welcome_url = _finalize_setup_hooks(target_repo, stack_info, no_browser, open_browser)

    print(f"\n{BOLD}{CYAN}======================================================================{RESET}")
    print(f"{BOLD}{CYAN}            🎉 PROJECT IS NOW 100% AI-READY (LEVEL 5 SETUP)           {RESET}")
    print(f"{BOLD}{CYAN}======================================================================{RESET}")
    print(f"  Target Framework    : {stack_info['framework']}")
    print(f"  Active Profile      : {profile.upper()}")
    print(f"  AI Project Guide    : {os.path.join(target_repo, 'PROJECT_AI_GUIDE.md')}")
    print("  Universal Bridges   : Codex (AGENTS.md + .codex/config.toml + .agents/skills), Cursor, Claude Code, Copilot, Windsurf")
    print(f"  Antigravity Plugin  : {'ACTIVE (~/.gemini/config/plugins/synapse-hub)' if plugin_injected else 'STANDALONE'}")
    print(f"  AST Method Map      : {os.path.join(target_repo, 'repo_map.txt')}")
    print(f"  Health Report       : {os.path.join(target_repo, 'PROJECT_HEALTH_REPORT.md')}")
    print(f"  Pre-Push Sentinel   : {'ACTIVE (.git/hooks/pre-push)' if hook_installed else 'MANUAL (No .git folder)'}")
    if welcome_url:
        print(f"  Visual Landing Page : {welcome_url}")
    print(f"{BOLD}{CYAN}======================================================================{RESET}\n")

    return analysis_code


def main() -> Any:
    parser = argparse.ArgumentParser(description="Autonomous Enterprise QA Project Setup")
    parser.add_argument("target", nargs="?", default=None, help="Target repository path to setup")
    parser.add_argument("--target", "--repo", "--path", dest="repo_path", default=None, help="Target repository path")
    parser.add_argument(
        "--profile",
        default="auto",
        type=_validate_profile_cli_arg,
        help=(
            "Skills profile(s) to install: single profile (auto, core, web-e2e, api-perf, "
            "api-security, manual-qa, core-web-qa, perf-and-load, enterprise-rbt, full, "
            "playwright, pytest, cypress, katalon, selenium) or comma-separated combo "
            "(e.g. core,manual-qa,api-security)"
        ),
    )
    parser.add_argument(
        "--ide",
        default="all",
        choices=["auto", "all", "codex", "cursor", "cursor-legacy", "windsurf", "claude", "copilot"],
        help="Target IDE AI bridge to install (auto, all, codex, cursor, cursor-legacy, windsurf, claude, copilot)"
    )
    parser.add_argument("--dry-run", action="store_true", help="Simulate setup actions without modifying disk")
    parser.add_argument("--session-hooks", action="store_true", help="Register installed native session hooks")
    parser.add_argument("--refresh-assets", action="store_true", help="Reconcile existing locally managed assets")
    parser.add_argument("--uninstall", action="store_true", help="Revert and remove files installed by setup_project")
    parser.add_argument("--global", "--global-plugin", action="store_true", dest="enable_global", default=False,
                        help="Inject Synapse-Hub into Antigravity global plugins (~/.gemini/config/plugins) and central memory")
    parser.add_argument("--local-only", "--no-global", action="store_true", dest="no_global", default=True,
                        help="Only configure project-local assets (PROJECT_AI_GUIDE.md, bridges), do not touch ~/.gemini (default: True)")
    parser.add_argument("--no-git-hook", action="store_true",
                        help="Skip installing automated .git/hooks/pre-push")
    parser.add_argument("--open", action="store_true", dest="open_browser",
                        help="Launch landing page in web browser")
    parser.add_argument("--no-browser", "--no-open", action="store_true", dest="no_browser", default=True,
                        help="Do not automatically launch landing page in web browser (default: True)")
    args = parser.parse_args()

    try:
        target_repo = resolve_target_repo(cli_target=args.target, cli_repo=args.repo_path)
    except FileNotFoundError as e:
        print(f"❌ Error: {e}")
        return 1

    if args.refresh_assets:
        if Path(target_repo).resolve() == Path(HUB_ROOT).resolve():
            host_sync_script = Path(HUB_ROOT) / "tools" / "core" / "host_sync.py"
            if host_sync_script.is_file():
                try:
                    subprocess.run(
                        [sys.executable, "-I", str(host_sync_script), "--if-stale", "--quiet"],
                        cwd=str(HUB_ROOT),
                        check=False,
                        timeout=30,
                    )
                except (OSError, subprocess.SubprocessError) as exc:
                    print(f"Notice: Global host auto-sync skipped: {exc}", file=sys.stderr)
            return 0
        result = reconcile_assets(Path(target_repo), HUB_ROOT, _resolve_hub_pkg_version())
        if result.conflicts or result.failures:
            print(result, file=sys.stderr)
            return 1
        return 0
    if args.uninstall:
        return uninstall_setup(target_repo, dry_run=args.dry_run)

    # When --open is explicitly requested, honor it
    no_browser = False if getattr(args, "open_browser", False) else True
    open_browser = bool(getattr(args, "open_browser", False))
    use_no_global = False if getattr(args, "enable_global", False) else True

    return run_setup(
        target_repo,
        dry_run=args.dry_run,
        profile=args.profile,
        no_global=use_no_global,
        no_git_hook=args.no_git_hook,
        no_browser=no_browser,
        open_browser=open_browser,
        ide=args.ide, session_hooks=args.session_hooks
    )


if __name__ == "__main__":
    sys.exit(main())
