#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""Shared artifact builders, process locks and catalog data for packaging tests."""

from dataclasses import dataclass
import json
import os
import sys
import glob
import tarfile
import tempfile
import subprocess
import shutil
from tools.core.file_lock import FileLock
from tools.lint.npm_package_budget_sentinel import BUDGET_PROFILES

P2_MAX_PACKED_BYTES = BUDGET_PROFILES["p2"].max_tarball_bytes
P2_MAX_UNPACKED_BYTES = BUDGET_PROFILES["p2"].max_unpacked_bytes
P2_MAX_FILES = BUDGET_PROFILES["p2"].max_file_count


@dataclass(frozen=True)
class PackageBudget:
    """Measured npm tarball size and file-count budget."""

    files: int
    unpacked: int
    compressed: int


def measure_npm_tarball_budget(tarball_path: str) -> PackageBudget:
    """Inspect a packed .tgz tarball and return exact file count, unpacked, and compressed bytes."""
    compressed = os.path.getsize(tarball_path)
    with tarfile.open(tarball_path, "r:gz") as tf:
        members = [m for m in tf.getmembers() if m.isfile()]
        unpacked = sum(m.size for m in members)
        files = len(members)
    return PackageBudget(files=files, unpacked=unpacked, compressed=compressed)


def _install_npm_tarball_isolated(tarball: str, client_dir: str) -> None:
    """Install tarball offline with scripts disabled and isolated HOME/cache/PYTHONPATH."""
    npm_bin = _resolve_npm_bin()
    home_dir = tempfile.mkdtemp(prefix="synapse_iso_home_")
    cache_dir = tempfile.mkdtemp(prefix="synapse_iso_cache_")
    env = {
        **os.environ,
        "HOME": home_dir,
        "USERPROFILE": home_dir,
        "npm_config_cache": cache_dir,
        "PYTHONPATH": "",
    }
    try:
        with FileLock(_NPM_LOCK, timeout=240.0):
            inst = subprocess.run(
                [npm_bin, "install", "--offline", "--ignore-scripts", "--no-audit", "--no-fund", tarball],
                cwd=client_dir,
                env=env,
                capture_output=True,
                encoding="utf-8",
                text=True,
                timeout=240,
            )
        assert inst.returncode == 0, f"isolated npm install failed:\n{inst.stderr}\n{inst.stdout}"
    finally:
        shutil.rmtree(home_dir, ignore_errors=True)
        shutil.rmtree(cache_dir, ignore_errors=True)

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
WORKFLOW_DIR = os.path.join(REPO_ROOT, ".github", "workflows")
with open(os.path.join(REPO_ROOT, "skills_index.json"), encoding="utf-8") as _skill_index:
    CATALOG_SKILLS = json.load(_skill_index)["skills"]
_WHEEL_LOCK = os.path.join(tempfile.gettempdir(), "synapse_wheel_build.lock")
_NPM_LOCK = os.path.join(tempfile.gettempdir(), "synapse_npm_pack_install.lock")


def _resolve_npm_bin() -> str:
    """Resolves npm executable cross-platform (preferring npm.cmd on Windows)."""
    npm_bin = (
        shutil.which("npm.cmd") or shutil.which("npm")
        if sys.platform == "win32"
        else shutil.which("npm")
    )
    assert npm_bin, "npm executable not found in PATH"
    return npm_bin


def _resolve_local_cli_bin(client_dir: str) -> str:
    """Resolves locally installed agent-qa wrapper cross-platform (.cmd on Windows)."""
    name = "agent-qa.cmd" if sys.platform == "win32" else "agent-qa"
    return os.path.join(client_dir, "node_modules", ".bin", name)


_CACHED_NPM_TARBALL_DIR = None
_CACHED_NPM_TARBALL_PATH = None


def _pack_npm_tarball(pack_dir: str) -> str:
    """Packs the repository npm tarball once per test worker and copies the .tgz into pack_dir."""
    global _CACHED_NPM_TARBALL_DIR, _CACHED_NPM_TARBALL_PATH
    if _CACHED_NPM_TARBALL_PATH and os.path.isfile(_CACHED_NPM_TARBALL_PATH):
        dest = os.path.join(pack_dir, os.path.basename(_CACHED_NPM_TARBALL_PATH))
        shutil.copy2(_CACHED_NPM_TARBALL_PATH, dest)
        return dest

    import atexit

    npm_bin = _resolve_npm_bin()
    cache_dir = tempfile.mkdtemp(prefix="synapse_npm_tgz_cache_")
    atexit.register(shutil.rmtree, cache_dir, True)
    with FileLock(_NPM_LOCK, timeout=240.0):
        res = subprocess.run(
            [npm_bin, "pack", "--pack-destination", cache_dir],
            cwd=REPO_ROOT,
            capture_output=True,
            encoding="utf-8", text=True,
            timeout=180,
        )
    assert res.returncode == 0, f"npm pack failed:\n{res.stderr}\n{res.stdout}"
    tgz_files = glob.glob(os.path.join(cache_dir, "*.tgz"))
    assert len(tgz_files) == 1, f"Expected 1 .tgz tarball, found: {tgz_files}"
    _CACHED_NPM_TARBALL_DIR = cache_dir
    _CACHED_NPM_TARBALL_PATH = tgz_files[0]
    dest = os.path.join(pack_dir, os.path.basename(_CACHED_NPM_TARBALL_PATH))
    shutil.copy2(_CACHED_NPM_TARBALL_PATH, dest)
    return dest


def _install_npm_tarball_locked(tarball: str, client_dir: str) -> None:
    """Installs an offline npm tarball inside client_dir under _NPM_LOCK for Windows xdist stability."""
    npm_bin = _resolve_npm_bin()
    with FileLock(_NPM_LOCK, timeout=240.0):
        inst = subprocess.run(
            [npm_bin, "install", "--offline", "--no-audit", "--no-fund", tarball],
            cwd=client_dir,
            capture_output=True,
            encoding="utf-8", text=True,
            timeout=240,
        )
    assert inst.returncode == 0, f"npm install tarball failed:\n{inst.stderr}\n{inst.stdout}"
