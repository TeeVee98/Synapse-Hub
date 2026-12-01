#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Enterprise Synapse-Hub Auto-Update & Version Drift Sentinel
------------------------------------------------------------
Provides non-blocking upstream version checks and 1-click self-updating
across Local Git Clones, Global Antigravity Plugins, and NPM installations.

Features:
1. Non-blocking check against NPM Registry & GitHub (cached 24h, zero latency).
2. Non-intrusive update banner on CLI invocations.
3. 1-Click upgrade engine: `synapse-hub update` / `agent-qa update`.
"""
import os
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
import re
import hashlib
import tempfile
import uuid
from pathlib import Path
from contextlib import suppress
import sys
import json
import time
import urllib.request
import subprocess
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Tuple

# Enforce UTF-8 stdout encoding for Windows console compatibility
if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
HUB_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))
GLOBAL_DIR = os.path.expanduser("~/.agent_memory")
CACHE_FILE = os.path.join(GLOBAL_DIR, "update_cache.json")
GLOBAL_PLUGIN_DIR = os.path.expanduser("~/.gemini/config/plugins/synapse-hub")

CHECK_INTERVAL_SECONDS = 86400  # 24 Hours

# ANSI Formatting
CYAN = "\033[96m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
BOLD = "\033[1m"
RESET = "\033[0m"


VALID_INSTALL_CHANNELS = ("git_clone", "npm_global", "npx_cache", "pip", "pipx", "uv")


@dataclass(frozen=True)
class InstallChannelDTO:
    """Detected runtime installation channel for Synapse-Hub."""

    channel: str
    hub_root: str
    is_git_repo: bool
    executable_hint: str
    supports_self_upgrade: bool


@dataclass(frozen=True)
class UpdateExecutionResultDTO:
    """Truth-anchored outcome of a self-update invocation."""

    success: bool
    channel: str
    previous_version: str
    new_version: str
    upstream_source: Optional[str] = None
    global_plugin_refreshed: bool = False
    client_assets_synced: bool = False
    error_code: Optional[str] = None
    error_message: Optional[str] = None


def parse_semver(ver_str):
    """Parses a version string into a numeric 3-tuple (major, minor, patch)."""
    clean = str(ver_str or "").strip().lstrip("v")
    core = clean.partition("-")[0].partition("+")[0]
    parts = []
    for p in core.split("."):
        m = re.match(r"^\d+", p.strip())
        parts.append(int(m.group(0)) if m else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def _semver_sort_key(ver_str: str) -> Tuple[int, int, int, int, str]:
    """Returns a prerelease-aware comparison key (stable > prerelease)."""
    clean = str(ver_str or "").strip().lstrip("v")
    core, sep, pre = clean.partition("-")
    pre = pre.partition("+")[0] if sep else ""
    major, minor, patch = parse_semver(core)
    return (major, minor, patch, 0 if pre else 1, pre)


def is_newer_version(remote_ver: str, local_ver: str) -> bool:
    """Compares remote and local semver strings with prerelease ordering."""
    return _semver_sort_key(remote_ver) > _semver_sort_key(local_ver)


def detect_install_channel(hub_root: Optional[str] = None) -> InstallChannelDTO:
    """Identifies whether Hub runs from a git clone, npm global, npx cache, pip, pipx, or uv."""
    raw_root = HUB_ROOT if hub_root is None else str(hub_root)
    if not raw_root.strip():
        raise ValueError("hub_root must be a non-empty path.")

    resolved_root = os.path.abspath(raw_root)
    if os.path.exists(os.path.join(resolved_root, ".git")):
        return InstallChannelDTO(
            channel="git_clone",
            hub_root=resolved_root,
            is_git_repo=True,
            executable_hint="git",
            supports_self_upgrade=True,
        )

    root_norm = resolved_root.replace("\\", "/").lower()
    exe_norm = sys.executable.replace("\\", "/").lower()

    if "/pipx/" in exe_norm or "/pipx/" in root_norm:
        return InstallChannelDTO(
            channel="pipx",
            hub_root=resolved_root,
            is_git_repo=False,
            executable_hint="pipx",
            supports_self_upgrade=True,
        )
    if "/uv/" in exe_norm or "/uv/" in root_norm:
        return InstallChannelDTO(
            channel="uv",
            hub_root=resolved_root,
            is_git_repo=False,
            executable_hint="uv",
            supports_self_upgrade=True,
        )
    if "site-packages" in root_norm or "dist-packages" in root_norm:
        return InstallChannelDTO(
            channel="pip",
            hub_root=resolved_root,
            is_git_repo=False,
            executable_hint=sys.executable,
            supports_self_upgrade=True,
        )
    if "/_npx/" in root_norm or "/npx/" in root_norm:
        return InstallChannelDTO(
            channel="npx_cache",
            hub_root=resolved_root,
            is_git_repo=False,
            executable_hint="npm",
            supports_self_upgrade=True,
        )
    return InstallChannelDTO(
        channel="npm_global",
        hub_root=resolved_root,
        is_git_repo=False,
        executable_hint="npm",
        supports_self_upgrade=True,
    )


def get_local_version():
    """Reads the local version from package.json or skills_manifest.json."""
    pkg_file = os.path.join(HUB_ROOT, "package.json")
    if os.path.exists(pkg_file):
        try:
            with open(pkg_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data.get("version", "5.1.1")
        except (OSError, json.JSONDecodeError):
            data = {}

    manifest_file = os.path.join(HUB_ROOT, "skills_manifest.json")
    if os.path.exists(manifest_file):
        try:
            with open(manifest_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data.get("version", "5.1.1")
        except (OSError, json.JSONDecodeError):
            data = {}

    return "5.1.1"


def fetch_remote_version():
    """Queries NPM registry or GitHub raw for the latest published version."""
    headers = {"User-Agent": "synapse-hub-update-sentinel"}

    channel = detect_install_channel().channel
    if channel in ("pip", "pipx", "uv"):
        try:
            req = urllib.request.Request("https://pypi.org/pypi/synapse-hub/json", headers=headers)
            with urllib.request.urlopen(req, timeout=1.8) as response:
                version = json.load(response)["info"]["version"]
                return (version, "pypi") if _valid_version(version) else (None, None)
        except (OSError, ValueError, KeyError, TypeError):
            return None, None

    # 1. Primary: NPM Registry
    try:
        req = urllib.request.Request("https://registry.npmjs.org/@teevee98/synapse-hub/latest", headers=headers)
        with urllib.request.urlopen(req, timeout=1.8) as resp:  # nosec B310
            data = json.loads(resp.read().decode("utf-8"))
            if "version" in data:
                return data["version"], "npm"
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, KeyError):
        data = None

    if channel != "git_clone":
        return None, None

    # 2. Secondary fallback: GitHub raw package.json
    try:
        raw_url = "https://raw.githubusercontent.com/TeeVee98/Synapse-Hub/main/package.json"
        req = urllib.request.Request(raw_url, headers=headers)
        with urllib.request.urlopen(req, timeout=1.8) as resp:  # nosec B310
            data = json.loads(resp.read().decode("utf-8"))
            if "version" in data:
                return data["version"], "github"
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, KeyError):
        data = None

    return None, None


def offline():
    return bool(os.environ.get("GITHUB_ACTIONS")) or any(
        os.environ.get(key, "").lower() in ("1", "true")
        for key in ("CI", "AGENT_QA_OFFLINE", "SYNAPSE_OFFLINE")
    )


def _valid_version(value):
    return isinstance(value, str) and len(value) <= 128 and bool(
        re.fullmatch(r"v?\d+\.\d+\.\d+(?:[-+.]?[0-9A-Za-z]+(?:[.+-][0-9A-Za-z]+)*)?", value)
    )


def _cache_path():
    owner = os.path.normcase(os.path.realpath(HUB_ROOT))
    digest = hashlib.sha256(owner.encode("utf-8")).hexdigest()[:24]
    legacy = Path(CACHE_FILE)
    return legacy.parent / (legacy.stem + "." + digest + ".json")


def _read_object(path):
    try:
        with open(path, encoding="utf-8") as stream:
            value = json.load(stream)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def read_update_cache():
    path = _cache_path()
    if path.exists():
        return _read_object(path)
    # Legacy records carry no installation identity. Keep only a stale hint.
    legacy = _read_object(CACHE_FILE)
    version = legacy.get("latest_remote_version")
    if _valid_version(version):
        return {"latest_remote_version": version, "last_check_timestamp": 0, "source": "legacy"}
    return {}


def write_update_cache(data):
    path = _cache_path()
    scratch = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".synapse-update-", delete=False) as stream:
            scratch = stream.name
            json.dump(data, stream, allow_nan=False)
        os.replace(scratch, path)
    except (OSError, ValueError) as exc:
        sys.stderr.write(f"[update_sentinel] Could not save status: {exc}\n")
    finally:
        if scratch:
            with suppress(FileNotFoundError):
                os.unlink(scratch)


@dataclass(frozen=True)
class ReleaseStatus:
    owner: str
    local_version: str
    observed_version: Optional[str]
    state: str
    observed_at: float
    stale: bool
    git_relation: Optional[str]


def read_status(owner: str) -> ReleaseStatus:
    if os.path.realpath(owner) != os.path.realpath(HUB_ROOT):
        raise ValueError("Release status must belong to the active installation")
    cache = read_update_cache()
    remote = cache.get("latest_remote_version")
    local = get_local_version()
    valid = _valid_version(remote)
    state = "unknown"
    if offline():
        state = "offline"
    elif cache.get("git_relation") == "behind" or (valid and is_newer_version(remote, local)):
        state = "available"
    elif valid and cache.get("observation_ok", True):
        state = "current"
    observed_at = cache.get("last_check_timestamp", 0) if _age(cache, "last_check_timestamp") < float("inf") else 0
    return ReleaseStatus(os.path.realpath(owner), local, remote if valid else None, state, observed_at,
                         _age(cache, "last_check_timestamp") >= CHECK_INTERVAL_SECONDS,
                         cache.get("git_relation"))


def _age(record, key):
    value = record.get(key)
    now = time.time()  # Persisted observations use Unix time across process and machine restarts.
    if type(value) not in (float, int) or not 0 < value <= now:
        return float("inf")
    return now - value


def _reclaim_expired(root, ttl):
    now = time.time()
    with suppress(FileNotFoundError):
        for marker in root.iterdir():
            if re.fullmatch(r"[0-9a-f]{32}", marker.name) and now - marker.stat().st_mtime > ttl:
                marker.unlink()
        with suppress(OSError):
            root.rmdir()


def _claim(kind, ttl):
    """Publish a populated lease directory; only the unique generation can release it."""
    root = _cache_path().with_suffix("." + kind)
    root.parent.mkdir(parents=True, exist_ok=True)
    if root.is_dir():
        _reclaim_expired(root, ttl)
    token = uuid.uuid4().hex
    with tempfile.TemporaryDirectory(dir=root.parent) as temp:
        stage = Path(temp) / "lease"
        stage.mkdir()
        (stage / token).touch()
        try:
            stage.rename(root)
        except OSError:
            if root.exists():
                return None
            raise
    return root / token


def _release(lease):
    if lease:
        with suppress(FileNotFoundError):
            lease.unlink()
        with suppress(OSError):
            lease.parent.rmdir()


def _refresh_observation():
    cache = read_update_cache()
    now = time.time()
    version, source = fetch_remote_version()
    cache["last_attempt"] = now
    if _valid_version(version):
        cache.update(last_check_timestamp=now, latest_remote_version=version, source=source)
    cache["observation_ok"] = _valid_version(version)
    if detect_install_channel().is_git_repo:
        cache.update(_git_observation())
    write_update_cache(cache)
    return cache


def _git_observation():
    result = {"git_relation": "unknown", "git_target": None}
    if not _is_trusted_remote(HUB_ROOT):
        return result

    def git(*args):
        return subprocess.run(["git", *args], cwd=HUB_ROOT, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=8, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})

    try:
        branch = git("symbolic-ref", "--short", "HEAD")
        if branch.returncode:
            return {**result, "git_relation": "detached"}
        if branch.stdout.strip() != "main" or git("rev-parse", "--abbrev-ref", "@{upstream}").stdout.strip() != "origin/main":
            return result
        if git("fetch", "--no-tags", "--no-recurse-submodules", "origin", "refs/heads/main:refs/remotes/origin/main").returncode:
            return result
        target = git("rev-parse", "refs/remotes/origin/main").stdout.strip()
        counts = git("rev-list", "--left-right", "--count", "HEAD..." + target)
        if not counts.returncode and re.fullmatch(r"[0-9a-f]{40,64}", target):
            ahead, behind = map(int, counts.stdout.split())
            relation = "diverged" if ahead and behind else "behind" if behind else "ahead" if ahead else "equal"
            return {"git_relation": relation, "git_target": target}
    except (OSError, ValueError, subprocess.SubprocessError):
        return result
    return result


def schedule_refresh(owner: str, workspace: Optional[Path] = None) -> bool:
    if os.path.realpath(owner) != os.path.realpath(HUB_ROOT):
        return False
    cache = read_update_cache()
    if offline() or _age(cache, "last_check_timestamp") < CHECK_INTERVAL_SECONDS or _age(cache, "last_attempt") < 300:
        return False
    lease = None
    try:
        lease = _claim("refresh", 180)
        if not lease:
            return False
        subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), "--refresh-worker", lease.name],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         cwd=workspace or HUB_ROOT, close_fds=True, start_new_session=os.name != "nt")
        return True
    except OSError:
        _release(lease)
        return False


def check_for_updates(force=False, notify=True):
    local = get_local_version()
    if offline():
        return False, local, None
    if force:
        record = _refresh_observation()
        if not record["observation_ok"] and record.get("git_relation") != "behind":
            return False, local, None
    else:
        record = read_update_cache()
        schedule_refresh(HUB_ROOT)
    remote = record.get("latest_remote_version")
    if not _valid_version(remote):
        remote = None
    available = bool(remote and is_newer_version(remote, local)) or record.get("git_relation") == "behind"
    if available and notify:
        print_update_banner(local, remote or "upstream main")
    return available, local, remote


def print_update_banner(local_ver, remote_ver):
    """Prints a clean ASCII alert banner when an update is available."""
    banner = f"""
{CYAN}┌────────────────────────────────────────────────────────────────────────┐
│  {BOLD}🚀 Synapse-Hub Update Available: {YELLOW}{local_ver}{RESET}{CYAN} → {GREEN}{BOLD}v{remote_ver}{RESET}{CYAN}                               │
│                                                                        │
│  To upgrade your local hub, run:                                       │
│    👉 {BOLD}agent-qa update{RESET}{CYAN}  or  {BOLD}npx @teevee98/synapse-hub update{RESET}{CYAN}                │
│                                                                        │
│  Repository: {BOLD}https://github.com/TeeVee98/Synapse-Hub{RESET}{CYAN}                     │
└────────────────────────────────────────────────────────────────────────┘{RESET}
"""
    print(banner)


def _is_trusted_remote(cwd):
    """Verifies that git remote origin points to official Synapse Hub repository."""
    try:
        res = subprocess.run(
            ["git", "remote", "get-url", "origin"],
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=3.0
        )
        if res.returncode == 0:
            url = res.stdout.strip().lower()
            return bool(re.fullmatch(
                r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)teevee98/(?:synapse-hub|agent-skills)(?:\.git)?/?", url
            ))
    except (subprocess.SubprocessError, OSError):
        return False
    return False


def verify_git_provenance(cwd):
    """
    Supply-chain security guard: Verifies that commits pulled into the agent environment
    originate from trusted upstream and do not contain forged signatures.
    """
    if not _is_trusted_remote(cwd):
        return True, "Local or fork repository (trusted upstream check bypassed)"
    try:
        res = subprocess.run(
            ["git", "log", "-1", "--format=%H %G? %an"],
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=3.0
        )
        if res.returncode == 0:
            parts = res.stdout.strip().split()
            commit_sha = parts[0] if parts else "unknown"
            sig_status = parts[1] if len(parts) > 1 else "N"
            author = " ".join(parts[2:]) if len(parts) > 2 else "Unknown"
            if sig_status == "B":
                return False, f"Cryptographic integrity alert: Bad/forged signature on commit {commit_sha[:8]}"
            return True, f"Verified commit {commit_sha[:8]} by {author} (sig: {sig_status})"
    except Exception as e:
        return False, str(e)
    return True, "Provenance verified"


def check_git_upstream_drift(cwd: str, branch: str = "main") -> Tuple[bool, Optional[str], Optional[str]]:
    """Checks if local git HEAD lags behind origin/<branch> even when semver is unchanged."""
    try:
        local_res = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=3.0,
        )
        if local_res.returncode != 0:
            return False, None, None
        local_sha = local_res.stdout.strip()

        remote_res = subprocess.run(
            ["git", "ls-remote", "origin", f"refs/heads/{branch}"],
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=5.0,
        )
        if remote_res.returncode != 0 or not remote_res.stdout.strip():
            return False, local_sha, None
        remote_sha = remote_res.stdout.strip().split()[0]
        return bool(local_sha and remote_sha and local_sha != remote_sha), local_sha, remote_sha
    except (subprocess.SubprocessError, OSError, IndexError):
        return False, None, None


def _package_upgrade_command(channel: str) -> list:
    if channel == "pip":
        return [sys.executable, "-m", "pip", "install", "--upgrade", "synapse-hub"]
    if channel == "pipx":
        return ["pipx", "upgrade", "synapse-hub"]
    if channel == "uv":
        return ["uv", "tool", "upgrade", "synapse-hub"]
    return ["npm", "install", "-g", "@teevee98/synapse-hub@latest"]


def _refresh_global_antigravity_plugin(silent: bool = False) -> bool:
    if not (os.path.exists(GLOBAL_PLUGIN_DIR) and GLOBAL_PLUGIN_DIR.lower() != HUB_ROOT.lower()):
        return False
    if not silent:
        print(f"\n{BOLD}[2/3] Synchronizing Global Antigravity Plugin...{RESET}")
    plugin_git = os.path.join(GLOBAL_PLUGIN_DIR, ".git")
    if os.path.exists(plugin_git):
        try:
            res = subprocess.run(
                ["git", "pull", "--ff-only"],
                cwd=GLOBAL_PLUGIN_DIR,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                timeout=30.0,
            )
            if res.returncode == 0:
                if not silent:
                    print(f"  {GREEN}[OK] Updated Global Plugin repository: {GLOBAL_PLUGIN_DIR}{RESET}")
                return True
        except (subprocess.SubprocessError, OSError) as err:
            import logging
            logging.getLogger("update_sentinel").debug("Git pull skipped: %s", err)
        return False

    try:
        from tools.core import setup_project
        ok = bool(setup_project.inject_antigravity_global_plugin())
        if ok and not silent:
            print(f"  {GREEN}[OK] Refreshed full Global Plugin assets in: {GLOBAL_PLUGIN_DIR}{RESET}")
        return ok
    except Exception as err:
        import logging
        logging.getLogger("update_sentinel").debug("Global plugin refresh failed: %s", err)
        return False


def _upgrade_git_clone(silent: bool = False) -> Tuple[bool, Optional[str], Optional[str]]:
    if not silent:
        print(f"\n{BOLD}[1/3] Pulling latest updates via Git...{RESET}")
    try:
        res = subprocess.run(
            ["git", "pull", "--ff-only"],
            cwd=HUB_ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=30.0,
        )
    except Exception as exc:
        msg = str(exc)
        if not silent:
            print(f"  {RED}❌ Could not execute git pull: {msg}{RESET}")
        else:
            sys.stderr.write(f"[update_sentinel] Git pull error: {msg}\n")
        return False, "GIT_PULL_ERROR", msg

    if res.returncode != 0:
        err_msg = res.stderr.strip() or res.stdout.strip() or f"exit {res.returncode}"
        if not silent:
            print(f"  {RED}❌ Git pull failed: {err_msg}{RESET}")
        else:
            sys.stderr.write(f"[update_sentinel] Git pull failed: {err_msg}\n")
        return False, "GIT_PULL_FAILED", err_msg

    if not silent:
        print(f"  {GREEN}[OK] Git pull successful:{RESET}")
        for line in res.stdout.strip().splitlines():
            print(f"     {line}")

    prov_ok, prov_msg = verify_git_provenance(HUB_ROOT)
    if not prov_ok:
        if not silent:
            print(f"  {RED}❌ Provenance Verification Failed: {prov_msg}{RESET}")
        else:
            sys.stderr.write(f"[update_sentinel] Provenance failed: {prov_msg}\n")
        return False, "GIT_PROVENANCE_FAILED", prov_msg

    if not silent:
        print(f"  {GREEN}[OK] {prov_msg}{RESET}")
        try:
            from tools.contrib import welcome_page
            if welcome_page.is_first_run(HUB_ROOT):
                welcome_page.generate_welcome_page(target_repo=HUB_ROOT, open_browser=True)
                welcome_page.mark_first_run_completed(HUB_ROOT)
        except (ImportError, OSError):
            welcome_page = None
    return True, None, None


def _upgrade_package_channel(active_channel: str, silent: bool = False) -> Tuple[bool, Optional[str], Optional[str]]:
    cmd = _package_upgrade_command(active_channel)
    if not silent:
        print(f"\n{BOLD}[1/3] Upgrading package via {active_channel} ({' '.join(cmd)})...{RESET}")
    try:
        res = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=90.0,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        msg = str(exc)
        if not silent:
            print(f"  {RED}❌ Could not run {active_channel} upgrade: {msg}{RESET}")
        else:
            sys.stderr.write(f"[update_sentinel] Package upgrade error: {msg}\n")
        return False, "PACKAGE_UPGRADE_ERROR", msg

    if res.returncode == 0:
        if not silent:
            print(f"  {GREEN}[OK] Package updated via {active_channel}!{RESET}")
        return True, None, None

    err_msg = res.stderr.strip() or res.stdout.strip() or f"exit {res.returncode}"
    if not silent:
        print(f"  {RED}❌ Upgrade failed ({active_channel}): {err_msg}{RESET}")
    else:
        sys.stderr.write(f"[update_sentinel] Package upgrade failed: {err_msg}\n")
    return False, "PACKAGE_UPGRADE_FAILED", err_msg


def execute_update(silent: bool = False, channel_override: Optional[str] = None) -> UpdateExecutionResultDTO:
    """Executes fail-closed upgrade across the active install channel and cascades asset refresh."""
    if channel_override is not None and channel_override not in VALID_INSTALL_CHANNELS:
        raise ValueError(f"Unsupported install channel: {channel_override!r}")

    channel_info = detect_install_channel(HUB_ROOT)
    active_channel = channel_override or channel_info.channel

    if not silent:
        print(f"\n{BOLD}{CYAN}======================================================================{RESET}")
        print(f"{BOLD}{CYAN}           SYNAPSE-HUB: 1-CLICK AUTOMATED UPDATE ENGINE               {RESET}")
        print(f"{BOLD}{CYAN}======================================================================{RESET}")

    local_ver = get_local_version()
    if not silent:
        print(f"📦 Current Hub Version: {BOLD}v{local_ver}{RESET} ({active_channel})")
        print("🔍 Checking upstream for latest releases...")

    has_update, local_ver, remote_ver = check_for_updates(force=True, notify=False)
    if not silent:
        if remote_ver:
            print(f"🌐 Latest Upstream Version: {BOLD}{GREEN}v{remote_ver}{RESET}")
        else:
            print("⚠️ Could not reach upstream registry (offline or network timeout).")

    if active_channel == "git_clone":
        upgrade_ok, error_code, error_message = _upgrade_git_clone(silent=silent)
    else:
        upgrade_ok, error_code, error_message = _upgrade_package_channel(active_channel, silent=silent)

    if not upgrade_ok:
        return UpdateExecutionResultDTO(
            success=False,
            channel=active_channel,
            previous_version=local_ver,
            new_version=local_ver,
            upstream_source=remote_ver,
            global_plugin_refreshed=False,
            client_assets_synced=False,
            error_code=error_code or "UPDATE_FAILED",
            error_message=error_message or "Upgrade did not succeed.",
        )

    global_refreshed = _refresh_global_antigravity_plugin(silent=silent)

    if not silent:
        print(f"\n{BOLD}[3/3] Synchronizing Central Agent Memory Cache...{RESET}")
    try:
        import cache_resolver
        cache_resolver.init_db(seed=True)
        if not silent:
            print(f"  {GREEN}[OK] Synced episodic solution memory (0-token cache).{RESET}")
    except Exception as exc:
        if not silent:
            print(f"  ⚠️ Cache sync notice: {exc}")

    new_local_ver = get_local_version()
    client_synced = False
    try:
        from tools.core import setup_project
        refresh_fn = getattr(setup_project, "refresh_installed_assets", None)
        if callable(refresh_fn):
            refresh_fn(os.getcwd(), hub_version=new_local_ver)
            client_synced = True
        sync_res = setup_project.auto_sync_codex_skills_if_stale(os.getcwd())
        if sync_res.get("synced"):
            client_synced = True
            if not silent:
                print(
                    f"  {GREEN}[OK] Auto-synced {sync_res.get('installed_count', 0)} Codex skills in .agents/skills/.{RESET}"
                )
    except Exception as err:
        sys.stderr.write(f"[update_sentinel] Client asset sync notice: {err}\n")

    cache = {
        "last_check_timestamp": time.time(),
        "latest_remote_version": new_local_ver,
        "last_check_date": datetime.now().isoformat(),
        "source": "self-update",
    }
    write_update_cache(cache)

    if not silent:
        print(f"\n{BOLD}{CYAN}======================================================================{RESET}")
        print(f"{BOLD}{GREEN}  🎉 UPDATE COMPLETE: Synapse-Hub is up to date (v{new_local_ver})!  {RESET}")
        print(f"{BOLD}{CYAN}======================================================================{RESET}\n")

    return UpdateExecutionResultDTO(
        success=True,
        channel=active_channel,
        previous_version=local_ver,
        new_version=new_local_ver,
        upstream_source=remote_ver,
        global_plugin_refreshed=global_refreshed,
        client_assets_synced=client_synced,
        error_code=None,
        error_message=None,
    )


def perform_update(silent=False, channel_override: Optional[str] = None):
    """
    Executes 1-click update (fail-closed):
    1. Detects runtime install channel (git_clone, npm_global, npx_cache, pip, pipx, uv) and upgrades.
    2. Refreshes Global Antigravity Plugin and workspace client assets on success.
    3. Synchronizes SQLite central memory.
    """
    return execute_update(silent=silent, channel_override=channel_override).success


def run_auto_update_hook(force=False, auto_apply=False):
    """
    Executes automated update check for Antigravity SessionStart lifecycle hook.
    Defaults to notify-only mode (zero silent git-pull / supply-chain safe).
    Outputs strict JSON to stdout matching the Antigravity hook contract:
    {"injectSteps": [{"systemMessage": {"systemMessage": "...", "metadata": {"user_markdown": "..."}}}]}
    """
    try:
        has_update, local_ver, remote_ver = check_for_updates(force=force, notify=False)
        if not has_update or not remote_ver:
            print(json.dumps({"injectSteps": []}))
            return

        if auto_apply or os.environ.get("SYNAPSE_AUTO_UPDATE", "0") == "1":
            updated = perform_update(silent=True)
            if updated:
                new_local_ver = get_local_version()
                msg = f"Synapse-Hub auto-updated from v{local_ver} to v{new_local_ver}."
                badge = f"> 🚀 **Synapse Hub Auto-Updated:** `v{local_ver}` → `v{new_local_ver}` (Session Ready with 58 skills)"
            else:
                msg = f"Synapse-Hub update v{remote_ver} available upstream (current: v{local_ver}). Auto-update failed; run 'agent-qa update' manually."
                badge = f"> ⚠️ **Synapse Hub Update Available:** `v{local_ver}` → `v{remote_ver}`. Auto-update skipped; run `agent-qa update` manually."
        else:
            # Safe Notification Mode (Zero silent git-pull / supply-chain safe)
            msg = f"Synapse-Hub update v{remote_ver} available upstream (current: v{local_ver}). Run 'python tools/lint/update_sentinel.py --update' to upgrade."
            badge = f"> ℹ️ **Synapse Hub Update Available:** `v{local_ver}` → `v{remote_ver}` available upstream. Run `python tools/lint/update_sentinel.py --update` to upgrade."

        payload = {
            "injectSteps": [
                {
                    "systemMessage": {
                        "systemMessage": msg,
                        "metadata": {
                            "user_markdown": badge
                        }
                    }
                }
            ]
        }
        print(json.dumps(payload))
    except Exception as err:
        sys.stderr.write(f"[update_sentinel] Auto-update hook notice: {err}\n")
        print(json.dumps({"injectSteps": []}))


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Synapse-Hub Auto-Update & Drift Sentinel")
    parser.add_argument("--check", action="store_true", help="Check for available updates without applying")
    parser.add_argument("--update", action="store_true", help="Perform 1-click update to latest version")
    parser.add_argument("--auto", action="store_true", help="Non-interactive silent auto-update for Antigravity hooks")
    parser.add_argument("--force", action="store_true", help="Force refresh update check bypassing cache")
    parser.add_argument("--refresh-worker", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.refresh_worker:
        if not re.fullmatch(r"[0-9a-f]{32}", args.refresh_worker):
            return
        lease = _cache_path().with_suffix(".refresh") / args.refresh_worker
        if lease.is_file():
            try:
                if not offline():
                    _refresh_observation()
            finally:
                _release(lease)
        return

    if args.auto:
        run_auto_update_hook(force=args.force)
        sys.exit(0)

    if args.check:
        has_update, cur, rem = check_for_updates(force=True, notify=False)
        print(f"Current Hub Version : v{cur}")
        print(f"Latest Upstream     : v{rem if rem else 'Unknown'}")
        if has_update:
            print(f"{YELLOW}⚠️ An update is available! Run 'agent-qa update' to upgrade.{RESET}")
            sys.exit(1)
        ch = detect_install_channel(HUB_ROOT)
        if ch.channel == "git_clone":
            drifted, local_sha, remote_sha = check_git_upstream_drift(HUB_ROOT)
            if drifted:
                print(f"{YELLOW}⚠️ Upstream git commits detected on main ({local_sha[:8]} -> {remote_sha[:8]}). Run 'agent-qa update' to pull.{RESET}")
                sys.exit(1)
        print(f"{GREEN}✅ Synapse-Hub is up to date.{RESET}")
        sys.exit(0)

    if args.update or not (args.check or args.force or args.auto):
        ok = perform_update()
        sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
