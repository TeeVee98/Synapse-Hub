#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/conftest.py
-----------------
Pytest test harness configuration for Synapse Hub test suites.
Guarantees deterministic hermetic test execution with English fallback.
Bootstraps all 13 modular domain packages in tools/ into sys.path.
"""

import os
import sys
from pathlib import Path

import pytest

# Enforce deterministic English output during test execution across all environments
os.environ.setdefault("SYNAPSE_LANG", "en")
_SESSION_INITIAL_PATH: str | None = os.environ.get("PATH")

# Canonical sys.path bootstrapping for modular domain architecture
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TOOLS_DIR = os.path.join(_REPO_ROOT, "tools")
_DOMAINS = [
    "core", "hub", "lint", "heal", "context", "security", "api", "perf",
    "design", "report", "transpiler", "orchestration", "mcp", "contrib"
]
for _d in _DOMAINS:
    _dp = os.path.join(_TOOLS_DIR, _d)
    if _dp not in sys.path:
        sys.path.insert(0, _dp)

if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

_TESTS_DIR = os.path.join(_REPO_ROOT, "tests")
if os.path.isdir(_TESTS_DIR):
    for _td in sorted(os.listdir(_TESTS_DIR)):
        _td_path = os.path.join(_TESTS_DIR, _td)
        if os.path.isdir(_td_path) and _td not in ("__pycache__", "fixtures") and _td_path not in sys.path:
            sys.path.append(_td_path)

try:
    from tools.hub.pytest_tier_classifier import (
        classify_test_file,
        compute_file_shard_weight,
        partition_shard_indices,
    )
except ImportError:
    classify_test_file = None  # type: ignore[assignment]
    compute_file_shard_weight = None  # type: ignore[assignment]
    partition_shard_indices = None  # type: ignore[assignment]


def pytest_addoption(parser):
    """Registers deterministic zero-dependency test sharding options."""
    group = parser.getgroup("synapse-sharding", "Deterministic CI test sharding")
    group.addoption(
        "--shard-index",
        action="store",
        type=int,
        default=None,
        help="1-based shard index to execute (requires --shard-total).",
    )
    group.addoption(
        "--shard-total",
        action="store",
        type=int,
        default=None,
        help="Total number of shards (requires --shard-index).",
    )


class _SynapseShardPlugin:
    """Applies deterministic file-grouped sharding AFTER pytest -m/-k filtering."""

    @pytest.hookimpl(trylast=True)
    def pytest_collection_modifyitems(self, config, items):
        shard_index = config.getoption("--shard-index")
        shard_total = config.getoption("--shard-total")
        if shard_index is None and shard_total is None:
            return
        if shard_index is None or shard_total is None:
            raise pytest.UsageError("Both --shard-index and --shard-total must be specified together.")
        if partition_shard_indices is None:
            raise pytest.UsageError("Sharding requires tools.hub.pytest_tier_classifier on sys.path.")
        file_weights = None
        if compute_file_shard_weight is not None:
            file_counts: dict[str, int] = {}
            file_paths: dict[str, Path] = {}
            for item in items:
                file_key = item.nodeid.split("::", 1)[0]
                file_counts[file_key] = file_counts.get(file_key, 0) + 1
                if file_key not in file_paths:
                    file_paths[file_key] = Path(str(getattr(item, "path", getattr(item, "fspath", ""))))
            file_weights = {}
            for file_key, count in file_counts.items():
                p = file_paths[file_key]
                file_weights[file_key] = compute_file_shard_weight(p, count) if p.is_file() else count

        try:
            selected_indices, _ = partition_shard_indices(
                [item.nodeid for item in items],
                shard_index=shard_index,
                shard_total=shard_total,
                file_weights=file_weights,
            )
        except ValueError as exc:
            raise pytest.UsageError(str(exc)) from exc

        selected_set = set(selected_indices)
        kept = [item for idx, item in enumerate(items) if idx in selected_set]
        deselected = [item for idx, item in enumerate(items) if idx not in selected_set]
        if deselected:
            config.hook.pytest_deselected(items=deselected)
            items[:] = kept


def pytest_configure(config):
    """Registers the post-filter deterministic sharding plugin once per session."""
    if not config.pluginmanager.has_plugin("synapse_deterministic_shard"):
        config.pluginmanager.register(_SynapseShardPlugin(), "synapse_deterministic_shard")


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    """Auto-marks slow subprocess/packaging suites before -m marker filtering."""
    del config
    if classify_test_file is None:
        return
    for item in items:
        if item.get_closest_marker("slow") is not None:
            continue
        item_path = Path(str(getattr(item, "path", getattr(item, "fspath", ""))))
        if item_path.is_file():
            try:
                if classify_test_file(item_path).tier == "slow":
                    item.add_marker(pytest.mark.slow)
            except OSError:
                continue


def _restore_session_path_if_missing(stage: str, nodeid: str) -> bool:
    """Restore worker PATH if a prior test leaked or cleared os.environ['PATH']."""
    if _SESSION_INITIAL_PATH and not os.environ.get("PATH"):
        os.environ["PATH"] = _SESSION_INITIAL_PATH
        sys.stderr.write(
            f"[synapse-conftest] Restored missing os.environ['PATH'] during {stage} for {nodeid}\n"
        )
        return True
    return False


def pytest_runtest_setup(item):
    """Restore native empty Windows variables and worker PATH lost by prior tests."""
    _restore_session_path_if_missing("setup", getattr(item, "nodeid", "<unknown>"))
    if sys.platform == "win32":
        import ctypes

        for key, value in os.environ.items():
            if value == "" and not ctypes.windll.kernel32.SetEnvironmentVariableW(key, ""):
                raise ctypes.WinError()


@pytest.hookimpl(trylast=True)
def pytest_runtest_teardown(item):
    """Prevent a leaked os.environ['PATH'] deletion from cascading across an xdist worker."""
    _restore_session_path_if_missing("teardown", getattr(item, "nodeid", "<unknown>"))


@pytest.fixture
def linked_path():
    """Return a filesystem alias to the requested fixture file or directory."""
    def create(source, link):
        try:
            link.symlink_to(source, target_is_directory=source.is_dir())
            return link
        except OSError as exc:
            if getattr(exc, "winerror", None) != 1314:
                raise
        import _winapi

        directory = source if source.is_dir() else source.parent
        _winapi.CreateJunction(str(directory), str(link))
        return link if source.is_dir() else link / source.name

    return create


@pytest.fixture(scope="session")
def repo_root() -> Path:
    """Canonical repository root fixture insulating nested domain test suites from parents[N] drift."""
    return Path(_REPO_ROOT).resolve()


@pytest.fixture
def isolated_update_home(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keep native subprocesses and in-process update checks in the same per-test home."""
    from tools.lint import update_sentinel

    # Keep home separate from scanned projects so project configuration stays local.
    home = tmp_path_factory.mktemp("update-home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    # The Python sentinel resolves these paths at import time, before fixtures run.
    memory = home / ".agent_memory"
    monkeypatch.setattr(update_sentinel, "GLOBAL_DIR", str(memory))
    monkeypatch.setattr(update_sentinel, "CACHE_FILE", str(memory / "update_cache.json"))
    return home



@pytest.fixture
def filesystem_alias():
    """Prefer real symlinks. Exercise actual NTFS aliases on restricted Windows."""
    def create(link: Path, target: Path):
        directory = target.is_dir()
        try:
            link.symlink_to(target, target_is_directory=directory)
        except OSError as exc:
            if os.name != "nt" or getattr(exc, "winerror", None) != 1314:
                raise
            if directory:
                import _winapi

                _winapi.CreateJunction(str(target.resolve()), str(link.absolute()))
            else:
                link.hardlink_to(target)
        assert link.samefile(target)
        return link

    return create
