#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Automatic Synapse Studio desktop app rebuild on git pull or manual Hub updates.

Computes a deterministic fingerprint across desktop sources, skills_index.json,
and pyinstaller.lock. Rebuilds only when needed, verifies the packaged bundle
before replacing any installed copy, and cleans desktop/src-tauri/target only
after verification succeeds (unless --keep-target is passed).
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Callable, Mapping, Optional, Sequence

STATE_REL_PATH = Path(".synapse/runtime/desktop_app_build.json")
TARGET_REL_PATH = Path("desktop/src-tauri/target")
EXTRA_WATCH_FILES = (
    "skills_index.json",
    ".github/release-tools/pyinstaller.lock",
)
IGNORED_DESKTOP_DIRS = frozenset({
    "target",
    "engine",
    "icons",
    "gen",
    "node_modules",
    "out",
    ".venv",
    "__pycache__",
})
IGNORED_DESKTOP_REL_PATHS = frozenset({
    "desktop/ui/vi.js",
})

RunnerFn = Callable[[list[str], Path, dict[str, str]], subprocess.CompletedProcess[str]]


@dataclass(frozen=True)
class ToolchainInfo:
    """Resolved local build toolchain required to package Synapse Studio."""

    python314: str
    cargo: str
    rustc: str
    npm: str
    missing: tuple[str, ...] = ()


@dataclass(frozen=True)
class SyncDecision:
    """Decision record emitted before running or skipping a desktop rebuild."""

    status: str
    reason: str
    fingerprint: str
    previous_fingerprint: str
    installed_path: str
    changed_files: tuple[str, ...]
    toolchain: ToolchainInfo


def default_install_dir(platform_name: Optional[str] = None) -> Path:
    """Return the default standalone installation directory for Synapse Studio."""
    plat = platform_name or sys.platform
    if plat == "darwin":
        return Path.home() / "Applications" / "Synapse Studio"
    if plat == "win32":
        local_app = os.environ.get("LOCALAPPDATA")
        base = Path(local_app) if local_app else Path.home() / "AppData" / "Local"
        return base / "Synapse Studio" / "bundle"
    return Path.home() / ".local" / "share" / "Synapse Studio" / "bundle"


def installed_artifact_path(install_dir: Path, platform_name: Optional[str] = None) -> Path:
    """Return the primary installed artifact path expected under install_dir."""
    plat = platform_name or sys.platform
    if plat == "darwin":
        return install_dir / "Synapse Studio.app"
    return install_dir


def _venv_python_path(repo_root: Path, platform_name: Optional[str] = None) -> Path:
    plat = platform_name or sys.platform
    if plat == "win32":
        return repo_root / ".venv" / "Scripts" / "python.exe"
    return repo_root / ".venv" / "bin" / "python"


def _is_ignored_desktop_path(rel_posix: str) -> bool:
    if rel_posix in IGNORED_DESKTOP_REL_PATHS:
        return True
    parts = rel_posix.split("/")
    if not parts or parts[0] != "desktop":
        return False
    # Ignore generated subtrees under desktop/ and desktop/src-tauri/.
    for part in parts[1:]:
        if part in IGNORED_DESKTOP_DIRS:
            return True
    return False


def _is_watched_path(rel_posix: str) -> bool:
    norm = rel_posix.replace("\\", "/")
    if norm in EXTRA_WATCH_FILES:
        return True
    if norm.startswith("desktop/") and not _is_ignored_desktop_path(norm):
        return True
    return False


def compute_desktop_fingerprint(repo_root: Path) -> str:
    """Return a deterministic SHA-256 digest covering all watched desktop build inputs."""
    root = Path(repo_root).resolve()
    candidates: list[Path] = []
    desktop_dir = root / "desktop"
    if desktop_dir.is_dir():
        for dirpath, dirnames, filenames in os.walk(desktop_dir):
            dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DESKTOP_DIRS)
            base = Path(dirpath)
            for fname in sorted(filenames):
                full = base / fname
                rel = full.relative_to(root).as_posix()
                if not _is_ignored_desktop_path(rel) and full.is_file():
                    candidates.append(full)
    for rel in EXTRA_WATCH_FILES:
        extra = root / rel
        if extra.is_file():
            candidates.append(extra)

    digest = hashlib.sha256()
    for path in sorted(candidates, key=lambda p: p.relative_to(root).as_posix()):
        rel = path.relative_to(root).as_posix()
        digest.update(rel.encode("utf-8"))
        digest.update(b"\0")
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1048576), b""):
                digest.update(chunk)
        digest.update(b"\n")
    return digest.hexdigest()


def _python_is_314(executable: str) -> bool:
    try:
        proc = subprocess.run(
            [executable, "-c", "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}')"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return proc.returncode == 0 and proc.stdout.strip() == "3.14"
    except (OSError, subprocess.SubprocessError):
        return False


def _search_path(env: Mapping[str, str]) -> str:
    base = env.get("PATH", "")
    extras: list[str] = []
    if os.name != "nt":
        for candidate in ("/opt/homebrew/bin", str(Path.home() / ".cargo" / "bin")):
            if candidate not in base.split(os.pathsep) and os.path.isdir(candidate):
                extras.append(candidate)
    return os.pathsep.join([*extras, base]) if extras else base


def detect_toolchain(
    repo_root: Path,
    env: Optional[Mapping[str, str]] = None,
    platform_name: Optional[str] = None,
) -> ToolchainInfo:
    """Detect Python 3.14, cargo, rustc, and npm without raising on missing tools."""
    environ = env if env is not None else os.environ
    path_str = _search_path(environ)

    cargo = shutil.which("cargo", path=path_str) or ""
    rustc = shutil.which("rustc", path=path_str) or ""
    npm = shutil.which("npm", path=path_str) or ""

    py314 = ""
    venv_py = _venv_python_path(Path(repo_root), platform_name)
    py_candidates = [
        str(venv_py) if venv_py.is_file() else "",
        shutil.which("python3.14", path=path_str) or "",
        "/opt/homebrew/bin/python3.14" if os.name != "nt" and os.path.isfile("/opt/homebrew/bin/python3.14") else "",
        sys.executable if sys.version_info[:2] == (3, 14) else "",
    ]
    for cand in py_candidates:
        if cand and _python_is_314(cand):
            py314 = cand
            break

    missing: list[str] = []
    if not py314:
        missing.append("python3.14")
    if not cargo:
        missing.append("cargo")
    if not rustc:
        missing.append("rustc")
    if not npm:
        missing.append("npm")
    return ToolchainInfo(python314=py314, cargo=cargo, rustc=rustc, npm=npm, missing=tuple(missing))


def git_post_merge_changed_files(repo_root: Path) -> Optional[list[str]]:
    """List files changed in ORIG_HEAD..HEAD after git pull/merge, or None if unavailable."""
    try:
        proc = subprocess.run(
            ["git", "diff", "--name-only", "ORIG_HEAD", "HEAD"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if proc.returncode != 0:
            return None
        return [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    except (OSError, subprocess.SubprocessError):
        return None


def _read_build_state(repo_root: Path) -> dict[str, object]:
    state_path = Path(repo_root) / STATE_REL_PATH
    if not state_path.is_file():
        return {}
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _write_build_state(repo_root: Path, fingerprint: str, installed_path: Path, platform_name: str) -> None:
    state_path = Path(repo_root) / STATE_REL_PATH
    state_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "fingerprint": fingerprint,
        "installed_path": str(installed_path),
        "platform": platform_name,
        "built_at_epoch": int(time.time()),
    }
    state_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def evaluate_sync_need(
    repo_root: Path,
    *,
    install_dir: Optional[Path] = None,
    post_merge: bool = False,
    force: bool = False,
    env: Optional[Mapping[str, str]] = None,
    toolchain: Optional[ToolchainInfo] = None,
    changed_files: Optional[Sequence[str]] = None,
    platform_name: Optional[str] = None,
) -> SyncDecision:
    """Evaluate whether the local desktop app needs a rebuild right now."""
    root = Path(repo_root).resolve()
    plat = platform_name or sys.platform
    environ = env if env is not None else os.environ
    dest_dir = Path(install_dir) if install_dir is not None else default_install_dir(plat)
    artifact = installed_artifact_path(dest_dir, plat)
    tc = toolchain if toolchain is not None else detect_toolchain(root, environ, plat)

    if str(environ.get("SYNAPSE_AUTO_BUILD_DESKTOP", "")).strip() == "0":
        return SyncDecision("skipped_disabled", "disabled_by_env", "", "", str(artifact), (), tc)

    if not (root / "desktop" / "package.py").is_file():
        return SyncDecision("skipped_no_desktop", "desktop_package_missing", "", "", str(artifact), (), tc)

    state = _read_build_state(root)
    prev_fp = str(state.get("fingerprint") or "")
    fingerprint = compute_desktop_fingerprint(root)

    watched_changes: tuple[str, ...] = ()
    if post_merge and not force:
        files = list(changed_files) if changed_files is not None else git_post_merge_changed_files(root)
        if files is not None:
            watched_changes = tuple(sorted(f for f in files if _is_watched_path(f)))
            if not watched_changes:
                return SyncDecision(
                    "up_to_date",
                    "no_desktop_changes_in_merge",
                    fingerprint,
                    prev_fp,
                    str(artifact),
                    (),
                    tc,
                )

    if not force and prev_fp == fingerprint and artifact.exists():
        return SyncDecision("up_to_date", "fingerprint_matches", fingerprint, prev_fp, str(artifact), watched_changes, tc)

    if tc.missing:
        return SyncDecision(
            "skipped_missing_toolchain",
            f"missing:{','.join(tc.missing)}",
            fingerprint,
            prev_fp,
            str(artifact),
            watched_changes,
            tc,
        )

    if force:
        reason = "forced"
    elif watched_changes:
        reason = "post_merge_desktop_changed"
    elif not prev_fp:
        reason = "no_previous_build"
    elif not artifact.exists():
        reason = "installed_app_missing"
    else:
        reason = "fingerprint_changed"

    return SyncDecision("needs_build", reason, fingerprint, prev_fp, str(artifact), watched_changes, tc)


def _default_runner(cmd: list[str], cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=cwd, env=env, text=True, capture_output=False, check=False)


def _run_checked(runner: RunnerFn, cmd: list[str], cwd: Path, env: dict[str, str], step: str) -> Optional[str]:
    proc = runner(cmd, cwd, env)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        return f"{step} failed (exit {proc.returncode})" + (f": {err}" if err else "")
    return None


def _install_mac_bundle(
    repo_root: Path,
    install_dir: Path,
    venv_py: Path,
    build_env: dict[str, str],
    runner: RunnerFn,
) -> tuple[bool, str, Path]:
    built_app = repo_root / TARGET_REL_PATH / "release" / "bundle" / "macos" / "Synapse Studio.app"
    if not built_app.is_dir():
        return False, f"Built macOS bundle not found: {built_app}", install_dir / "Synapse Studio.app"

    install_dir.mkdir(parents=True, exist_ok=True)
    target_app = install_dir / "Synapse Studio.app"
    staging_app = install_dir / "Synapse Studio.app.staging"
    backup_app = install_dir / "Synapse Studio.app.bak"
    if staging_app.exists():
        shutil.rmtree(staging_app)

    copy_err = _run_checked(runner, ["ditto", str(built_app), str(staging_app)], repo_root, build_env, "ditto")
    if copy_err:
        if staging_app.exists():
            shutil.rmtree(staging_app)
        return False, copy_err, target_app

    sign_err = _run_checked(
        runner,
        ["/usr/bin/codesign", "--verify", "--strict", "--deep", str(staging_app)],
        repo_root,
        build_env,
        "codesign_verify",
    )
    if sign_err:
        if staging_app.exists():
            shutil.rmtree(staging_app)
        return False, sign_err, target_app

    engine_err = _run_checked(
        runner,
        [str(venv_py), str(repo_root / "desktop/package.py"), "--verify-engine", str(staging_app / "Contents/Resources/engine")],
        repo_root,
        build_env,
        "verify_engine",
    )
    if engine_err:
        if staging_app.exists():
            shutil.rmtree(staging_app)
        return False, engine_err, target_app

    if backup_app.exists():
        shutil.rmtree(backup_app)
    had_existing = target_app.exists()
    try:
        if had_existing:
            runner(["pkill", "-f", str(target_app)], repo_root, build_env)
            target_app.rename(backup_app)
        staging_app.rename(target_app)
        if backup_app.exists():
            shutil.rmtree(backup_app)
    except OSError as exc:
        if not target_app.exists() and backup_app.exists():
            backup_app.rename(target_app)
        if staging_app.exists():
            shutil.rmtree(staging_app)
        return False, f"Failed to swap macOS bundle: {exc}", target_app
    return True, "verified_and_installed", target_app


def _install_generic_bundle(repo_root: Path, install_dir: Path) -> tuple[bool, str, Path]:
    bundle_dir = repo_root / TARGET_REL_PATH / "release" / "bundle"
    if not bundle_dir.is_dir():
        return False, f"Built bundle directory not found: {bundle_dir}", install_dir
    install_dir.mkdir(parents=True, exist_ok=True)
    shutil.copytree(bundle_dir, install_dir, dirs_exist_ok=True)
    return True, "installed", install_dir


def _build_steps_plan(repo_root: Path, decision: SyncDecision, platform_name: str) -> list[str]:
    venv_py = _venv_python_path(repo_root, platform_name)
    steps: list[str] = []
    if not venv_py.is_file():
        steps.append(f"create venv via {decision.toolchain.python314}")
    steps.append("install locked desktop Python wheels (pyinstaller.lock + desktop/requirements.txt)")
    tauri_bin = repo_root / "desktop" / "node_modules" / ".bin" / ("tauri.cmd" if platform_name == "win32" else "tauri")
    if not tauri_bin.is_file():
        steps.append("npm ci --prefix desktop")
    steps.append("build desktop/package.py")
    steps.append(f"verify & install to {decision.installed_path}")
    return steps


def _run_build_steps(
    root: Path,
    plat: str,
    decision: SyncDecision,
    venv_py: Path,
    build_env: dict[str, str],
    exec_fn: RunnerFn,
) -> Optional[str]:
    if not venv_py.is_file():
        err = _run_checked(exec_fn, [decision.toolchain.python314, "-m", "venv", str(root / ".venv")], root, build_env, "venv")
        if err:
            return err

    pip_err = _run_checked(
        exec_fn,
        [
            str(venv_py), "-m", "pip", "install", "--require-hashes", "--only-binary=:all:",
            "-r", str(root / ".github/release-tools/pyinstaller.lock"),
            "-r", str(root / "desktop/requirements.txt"),
        ],
        root,
        build_env,
        "pip_install",
    )
    if pip_err:
        return pip_err

    tauri_bin = root / "desktop" / "node_modules" / ".bin" / ("tauri.cmd" if plat == "win32" else "tauri")
    if not tauri_bin.is_file():
        npm_cmd = decision.toolchain.npm or "npm"
        npm_err = _run_checked(exec_fn, [npm_cmd, "ci", "--prefix", "desktop"], root, build_env, "npm_ci")
        if npm_err:
            return npm_err

    return _run_checked(exec_fn, [str(venv_py), str(root / "desktop/package.py")], root, build_env, "package_py")


def run_sync(
    repo_root: Path,
    *,
    install_dir: Optional[Path] = None,
    post_merge: bool = False,
    force: bool = False,
    clean_target: bool = True,
    check_only: bool = False,
    dry_run: bool = False,
    env: Optional[Mapping[str, str]] = None,
    toolchain: Optional[ToolchainInfo] = None,
    changed_files: Optional[Sequence[str]] = None,
    platform_name: Optional[str] = None,
    runner: Optional[RunnerFn] = None,
) -> tuple[int, dict[str, object]]:
    """Run or simulate desktop app rebuild and return (exit_code, report_dict)."""
    root = Path(repo_root).resolve()
    plat = platform_name or sys.platform
    environ = env if env is not None else os.environ
    dest_dir = Path(install_dir) if install_dir is not None else default_install_dir(plat)
    decision = evaluate_sync_need(
        root,
        install_dir=dest_dir,
        post_merge=post_merge,
        force=force,
        env=environ,
        toolchain=toolchain,
        changed_files=changed_files,
        platform_name=plat,
    )
    report: dict[str, object] = {
        "status": decision.status,
        "reason": decision.reason,
        "fingerprint": decision.fingerprint,
        "previous_fingerprint": decision.previous_fingerprint,
        "installed_path": decision.installed_path,
        "changed_files": list(decision.changed_files),
        "toolchain": asdict(decision.toolchain),
        "clean_target": clean_target,
        "cleaned_target": False,
        "dry_run": dry_run,
    }

    if decision.status in ("skipped_disabled", "skipped_no_desktop", "up_to_date"):
        return 0, report
    if decision.status == "skipped_missing_toolchain":
        return (0 if post_merge else 2), report
    if check_only or dry_run:
        report["planned_steps"] = _build_steps_plan(root, decision, plat)
        return 0, report

    exec_fn = runner or _default_runner
    build_env = dict(environ)
    build_env["PATH"] = _search_path(build_env)
    venv_py = _venv_python_path(root, plat)
    build_err = _run_build_steps(root, plat, decision, venv_py, build_env, exec_fn)
    if build_err:
        report.update({"status": "failed", "error": build_err})
        return 1, report

    if plat == "darwin":
        ok, msg, target_path = _install_mac_bundle(root, dest_dir, venv_py, build_env, exec_fn)
    else:
        ok, msg, target_path = _install_generic_bundle(root, dest_dir)
    if not ok:
        # Preserve desktop/src-tauri/target so developers can inspect or retry.
        report.update({"status": "failed", "error": msg, "cleaned_target": False})
        return 1, report

    cleaned = False
    target_dir = root / TARGET_REL_PATH
    if clean_target and target_dir.exists():
        shutil.rmtree(target_dir)
        cleaned = True

    _write_build_state(root, decision.fingerprint, target_path, plat)
    report.update({
        "status": "built",
        "reason": msg,
        "installed_path": str(target_path),
        "cleaned_target": cleaned,
    })
    return 0, report


def _parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Auto-build Synapse Studio desktop app when desktop sources change.")
    parser.add_argument("--repo-root", default=str(Path(__file__).resolve().parents[2]), help="Repository root path")
    parser.add_argument("--install-dir", default="", help="Override target installation directory")
    parser.add_argument("--check", action="store_true", help="Report sync status without building")
    parser.add_argument("--dry-run", action="store_true", help="Preview rebuild actions without executing")
    parser.add_argument("--post-merge", action="store_true", help="Post-merge mode: exit 0 on missing toolchain and skip unrelated merges")
    parser.add_argument("--force", action="store_true", help="Rebuild even if fingerprint matches installed app")
    cache_group = parser.add_mutually_exclusive_group()
    cache_group.add_argument("--clean-target", action="store_true", help="Remove desktop/src-tauri/target after verified install (default)")
    cache_group.add_argument("--keep-target", action="store_true", help="Keep desktop/src-tauri/target cache after verified install")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON output")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entrypoint for desktop auto-sync."""
    args = _parse_args(argv)
    install_dir = Path(args.install_dir) if args.install_dir else None
    clean_target = not args.keep_target
    rc, report = run_sync(
        Path(args.repo_root),
        install_dir=install_dir,
        post_merge=args.post_merge,
        force=args.force,
        clean_target=clean_target,
        check_only=args.check,
        dry_run=args.dry_run,
    )
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = report["status"]
        reason = report["reason"]
        if status == "built":
            cleaned_note = " (target/ cache cleaned)" if report["cleaned_target"] else " (target/ cache kept)"
            print(f"[Synapse Desktop] Built & verified: {report['installed_path']}{cleaned_note}")
        elif status == "skipped_missing_toolchain":
            print(f"[Synapse Desktop] Skipped rebuild ({reason}). Install missing tools to enable local builds.")
        elif status == "failed":
            print(f"[Synapse Desktop] Rebuild failed: {report.get('error', reason)}", file=sys.stderr)
        else:
            print(f"[Synapse Desktop] {status}: {reason}")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
