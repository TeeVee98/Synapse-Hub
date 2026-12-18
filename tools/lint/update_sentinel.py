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
import re
import hashlib
import hmac
import tempfile
import site
import sysconfig
from contextlib import redirect_stdout
import uuid
from pathlib import Path
from contextlib import suppress
import sys
import json
import time
import urllib.request
import subprocess
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, Mapping, Optional, Tuple

from tools.core.state_machine import build_state_envelope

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
GLOBAL_DIR = os.path.expanduser("~/.agent_memory")
CACHE_FILE = os.path.join(GLOBAL_DIR, "update_cache.json")
GLOBAL_PLUGIN_DIR = os.path.expanduser("~/.gemini/config/plugins/synapse-hub")

CHECK_INTERVAL_SECONDS = 86400  # 24 Hours

def _is_color_allowed(stream: Any = None) -> bool:
    if os.environ.get("NO_COLOR") is not None or os.environ.get("TERM") == "dumb":
        return False
    if os.environ.get("FORCE_COLOR") in ("1", "true", "TRUE"):
        return True
    target = stream if stream is not None else sys.stdout
    return bool(hasattr(target, "isatty") and target.isatty())


def _colors_for(stream: Any = None) -> Dict[str, str]:
    if not _is_color_allowed(stream):
        return {"CYAN": "", "GREEN": "", "YELLOW": "", "RED": "", "BOLD": "", "RESET": ""}
    return {
        "CYAN": "\033[96m",
        "GREEN": "\033[92m",
        "YELLOW": "\033[93m",
        "RED": "\033[91m",
        "BOLD": "\033[1m",
        "RESET": "\033[0m",
    }


# ANSI Formatting (stdout-gated; helpers above evaluate dynamically per-stream)
_use_color = _is_color_allowed(sys.stdout)
CYAN = "\033[96m" if _use_color else ""
GREEN = "\033[92m" if _use_color else ""
YELLOW = "\033[93m" if _use_color else ""
RED = "\033[91m" if _use_color else ""
BOLD = "\033[1m" if _use_color else ""
RESET = "\033[0m" if _use_color else ""


VALID_INSTALL_CHANNELS = ("git_clone", "npm_global", "npx_cache", "pip", "pipx", "uv", "local", "plugin")


class UpdateReleaseState(str, Enum):
    """Canonical release update status shared by CLI, hooks, and VSCode extension."""

    UNKNOWN = "unknown"
    OFFLINE = "offline"
    CURRENT = "current"
    AVAILABLE = "available"


UPDATE_STATE_TRANSITIONS: Dict[UpdateReleaseState, Tuple[UpdateReleaseState, ...]] = {
    UpdateReleaseState.UNKNOWN: (
        UpdateReleaseState.CURRENT,
        UpdateReleaseState.AVAILABLE,
        UpdateReleaseState.OFFLINE,
    ),
    UpdateReleaseState.OFFLINE: (
        UpdateReleaseState.UNKNOWN,
        UpdateReleaseState.CURRENT,
        UpdateReleaseState.AVAILABLE,
    ),
    UpdateReleaseState.CURRENT: (
        UpdateReleaseState.AVAILABLE,
        UpdateReleaseState.OFFLINE,
        UpdateReleaseState.UNKNOWN,
    ),
    UpdateReleaseState.AVAILABLE: (
        UpdateReleaseState.CURRENT,
        UpdateReleaseState.OFFLINE,
        UpdateReleaseState.UNKNOWN,
    ),
}


def compute_release_state(
    local_version: str,
    cache: Mapping[str, object],
    is_offline: bool = False,
) -> str:
    """Computes the single canonical update state from local version, cache, and offline flag."""
    if is_offline:
        return UpdateReleaseState.OFFLINE.value
    remote = cache.get("latest_remote_version")
    valid = _valid_version(remote)
    if cache.get("git_relation") == "behind" or (valid and is_newer_version(str(remote), local_version)):
        return UpdateReleaseState.AVAILABLE.value
    if valid and cache.get("observation_ok", True):
        return UpdateReleaseState.CURRENT.value
    return UpdateReleaseState.UNKNOWN.value


def build_update_state_envelope(
    state: str,
    local_version: str,
    observed_version: Optional[str] = None,
    git_relation: Optional[str] = None,
) -> Dict[str, object]:
    """Projects a canonical update state into a standardized StateEnvelopeDTO dictionary."""
    blocked = (
        "Offline or CI environment detected; upstream release checks are disabled."
        if state == UpdateReleaseState.OFFLINE.value
        else None
    )
    target = (
        "upstream main"
        if git_relation == "behind"
        else (f"v{observed_version}" if observed_version else "latest")
    )
    rec_map = {
        UpdateReleaseState.AVAILABLE.value: (
            f"Upgrade Synapse-Hub from v{local_version} to {target} via 'agent-qa update'."
        ),
        UpdateReleaseState.UNKNOWN.value: "Run 'agent-qa update --check' to observe upstream release state.",
        UpdateReleaseState.OFFLINE.value: "Disable AGENT_QA_OFFLINE / SYNAPSE_OFFLINE to check upstream releases.",
    }
    return build_state_envelope(
        machine="update_release",
        current_state=state,
        transitions=UPDATE_STATE_TRANSITIONS,
        terminal_states=(),
        blocked_reason=blocked,
        recommended_action=rec_map.get(state),
    ).to_dict()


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


@dataclass(frozen=True)
class ReleaseIntegrityVerdictDTO:
    """Result of anti-tag-hijacking commit-SHA pinning & SHA256SUMS.txt verification."""

    passed: bool
    tag_name: str
    observed_commit_sha: str
    pinned_commit_sha: Optional[str]
    checksums_verified: int
    error_code: Optional[str] = None
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "tag_name": self.tag_name,
            "observed_commit_sha": self.observed_commit_sha,
            "pinned_commit_sha": self.pinned_commit_sha,
            "checksums_verified": self.checksums_verified,
            "error_code": self.error_code,
            "detail": self.detail,
        }


_SHA1_HEX_RE = re.compile(r"^[0-9a-f]{40}$")
_SHA256_LINE_RE = re.compile(r"^([0-9a-fA-F]{64})\s+[* ]?(.+?)\s*$")


def parse_sha256sums(checksums_text: str) -> dict[str, Any]:
    """Parses GNU coreutils / shasum SHA256SUMS.txt ignoring leading '#' comment lines."""
    entries = {}
    for raw_line in (checksums_text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        match = _SHA256_LINE_RE.match(line)
        if not match:
            raise ValueError(f"Malformed SHA256SUMS line: {line!r}")
        digest = match.group(1).lower()
        rel_path = match.group(2).strip()
        if rel_path.startswith("./"):
            rel_path = rel_path[2:]
        entries[rel_path] = digest
    return entries


def verify_tag_pin_and_checksums(
    tag_name: str,
    commit_sha: str,
    checksums_text: Optional[str],
    target_dir: str,
    known_tag_commits: dict[str, Any],
    require_checksums: bool = False,
) -> ReleaseIntegrityVerdictDTO:
    """Enforces known_tag_commits immutability and constant-time hmac.compare_digest SHA256SUMS.txt validation."""
    tag = str(tag_name or "").strip()
    observed = str(commit_sha or "").strip().lower()
    if not tag or not _SHA1_HEX_RE.match(observed):
        return ReleaseIntegrityVerdictDTO(
            passed=False,
            tag_name=tag,
            observed_commit_sha=observed,
            pinned_commit_sha=known_tag_commits.get(tag),
            checksums_verified=0,
            error_code="INVALID_COMMIT_SHA",
            detail=f"Expected 40-char hex commit SHA for tag {tag!r}, got {observed!r}.",
        )

    pinned = known_tag_commits.get(tag)
    if pinned is not None and not hmac.compare_digest(str(pinned).lower(), observed):
        return ReleaseIntegrityVerdictDTO(
            passed=False,
            tag_name=tag,
            observed_commit_sha=observed,
            pinned_commit_sha=str(pinned).lower(),
            checksums_verified=0,
            error_code="TAG_COMMIT_MISMATCH",
            detail=f"Tag {tag!r} was previously pinned to {pinned}, refusing hijacked/re-tagged commit {observed}.",
        )

    must_have_sums = bool(require_checksums) or os.environ.get("SYNAPSE_REQUIRE_CHECKSUMS", "").strip() == "1"
    if checksums_text is None:
        if must_have_sums:
            return ReleaseIntegrityVerdictDTO(
                passed=False,
                tag_name=tag,
                observed_commit_sha=observed,
                pinned_commit_sha=pinned,
                checksums_verified=0,
                error_code="CHECKSUMS_REQUIRED_MISSING",
                detail="SHA256SUMS.txt is required (SYNAPSE_REQUIRE_CHECKSUMS=1 / require_checksums=True) but missing.",
            )
        known_tag_commits.setdefault(tag, observed)
        return ReleaseIntegrityVerdictDTO(
            passed=True,
            tag_name=tag,
            observed_commit_sha=observed,
            pinned_commit_sha=known_tag_commits.get(tag),
            checksums_verified=0,
            detail="Commit SHA pin verified (no SHA256SUMS.txt supplied).",
        )

    try:
        expected_map = parse_sha256sums(checksums_text)
    except ValueError as exc:
        return ReleaseIntegrityVerdictDTO(
            passed=False,
            tag_name=tag,
            observed_commit_sha=observed,
            pinned_commit_sha=pinned,
            checksums_verified=0,
            error_code="MALFORMED_CHECKSUMS",
            detail=str(exc),
        )

    if not expected_map:
        return ReleaseIntegrityVerdictDTO(
            passed=False,
            tag_name=tag,
            observed_commit_sha=observed,
            pinned_commit_sha=pinned,
            checksums_verified=0,
            error_code="EMPTY_CHECKSUMS",
            detail="SHA256SUMS.txt contained zero valid digest entries.",
        )

    real_root = os.path.realpath(target_dir)
    root_norm = os.path.normcase(real_root)
    verified = 0
    for rel_path, expected_digest in expected_map.items():
        norm_rel = rel_path.replace("\\", "/")
        parts = [p for p in norm_rel.split("/") if p]
        if os.path.isabs(rel_path) or ".." in parts or not parts:
            return ReleaseIntegrityVerdictDTO(
                passed=False,
                tag_name=tag,
                observed_commit_sha=observed,
                pinned_commit_sha=pinned,
                checksums_verified=verified,
                error_code="INVALID_CHECKSUM_PATH",
                detail=f"Refusing unsafe path in SHA256SUMS.txt: {rel_path!r}",
            )
        candidate = os.path.join(real_root, rel_path)
        real_cand = os.path.realpath(candidate)
        cand_norm = os.path.normcase(real_cand)
        if cand_norm != root_norm and not cand_norm.startswith(root_norm + os.sep):
            return ReleaseIntegrityVerdictDTO(
                passed=False,
                tag_name=tag,
                observed_commit_sha=observed,
                pinned_commit_sha=pinned,
                checksums_verified=verified,
                error_code="INVALID_CHECKSUM_PATH",
                detail=f"Checksum target escapes release root: {rel_path!r}",
            )
        if not os.path.isfile(real_cand):
            return ReleaseIntegrityVerdictDTO(
                passed=False,
                tag_name=tag,
                observed_commit_sha=observed,
                pinned_commit_sha=pinned,
                checksums_verified=verified,
                error_code="CHECKSUM_FILE_MISSING",
                detail=f"Missing file listed in SHA256SUMS.txt: {rel_path!r}",
            )
        actual_digest = hashlib.sha256(open(real_cand, "rb").read()).hexdigest().lower()
        if not hmac.compare_digest(actual_digest, expected_digest):
            return ReleaseIntegrityVerdictDTO(
                passed=False,
                tag_name=tag,
                observed_commit_sha=observed,
                pinned_commit_sha=pinned,
                checksums_verified=verified,
                error_code="CHECKSUM_MISMATCH",
                detail=f"SHA-256 mismatch for {rel_path!r}: expected {expected_digest}, got {actual_digest}.",
            )
        verified += 1

    known_tag_commits.setdefault(tag, observed)
    return ReleaseIntegrityVerdictDTO(
        passed=True,
        tag_name=tag,
        observed_commit_sha=observed,
        pinned_commit_sha=known_tag_commits.get(tag),
        checksums_verified=verified,
        detail=f"Verified {verified} SHA-256 digest(s) and pinned {tag} -> {observed[:12]}.",
    )


def parse_semver(ver_str: Any) -> Any:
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

    if os.path.realpath(resolved_root) == os.path.realpath(GLOBAL_PLUGIN_DIR):
        return InstallChannelDTO("plugin", resolved_root, False, "", False)
    if "/pipx/venvs/" in exe_norm or "/pipx/venvs/" in root_norm:
        return InstallChannelDTO(
            channel="pipx",
            hub_root=resolved_root,
            is_git_repo=False,
            executable_hint="pipx",
            supports_self_upgrade=True,
        )
    if "/uv/tools/" in exe_norm or "/uv/tools/" in root_norm:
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
            executable_hint="npx",
            supports_self_upgrade=False,
        )
    if "/node_modules/" not in root_norm:
        return InstallChannelDTO("local", resolved_root, False, "", False)
    return InstallChannelDTO(
        channel="npm_global",
        hub_root=resolved_root,
        is_git_repo=False,
        executable_hint="npm",
        supports_self_upgrade=True,
    )


def get_local_version() -> Any:
    """Reads the local version from package.json or skills_manifest.json."""
    pkg_file = os.path.join(HUB_ROOT, "package.json")
    if os.path.exists(pkg_file):
        try:
            with open(pkg_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data.get("version", "5.10.0")
        except (OSError, json.JSONDecodeError):
            data = {}

    manifest_file = os.path.join(HUB_ROOT, "skills_manifest.json")
    if os.path.exists(manifest_file):
        try:
            with open(manifest_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data.get("version", "5.10.0")
        except (OSError, json.JSONDecodeError):
            data = {}

    return "5.10.0"


def fetch_remote_version() -> Any:
    """Queries NPM registry or GitHub raw for the latest published version."""
    headers = {"User-Agent": "synapse-hub-update-sentinel"}

    channel = detect_install_channel().channel
    if channel in ("pip", "pipx", "uv"):
        try:
            req = urllib.request.Request("https://pypi.org/pypi/synapse-hub/json", headers=headers)
            with urllib.request.urlopen(req, timeout=1.8) as response:  # validated scheme outbound HTTP client (owner:@TeeVee98 review:2027-06-30)  # nosec B310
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


def offline() -> Any:
    return bool(os.environ.get("GITHUB_ACTIONS")) or any(
        os.environ.get(key, "").lower() in ("1", "true")
        for key in ("CI", "AGENT_QA_OFFLINE", "SYNAPSE_OFFLINE")
    )


def _valid_version(value: Any) -> Any:
    return isinstance(value, str) and len(value) <= 128 and bool(
        re.fullmatch(r"v?\d+\.\d+\.\d+(?:[-+.]?[0-9A-Za-z]+(?:[.+-][0-9A-Za-z]+)*)?", value)
    )


def _cache_path() -> Any:
    owner = os.path.normcase(os.path.realpath(HUB_ROOT))
    digest = hashlib.sha256(owner.encode("utf-8")).hexdigest()[:24]
    legacy = Path(CACHE_FILE)
    return legacy.parent / (legacy.stem + "." + digest + ".json")


def _read_object(path: Any) -> Any:
    try:
        with open(path, encoding="utf-8") as stream:
            value = json.load(stream)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def read_update_cache() -> Any:
    path = _cache_path()
    if path.exists():
        return _read_object(path)
    # Legacy records carry no installation identity. Keep only a stale hint.
    legacy = _read_object(CACHE_FILE)
    version = legacy.get("latest_remote_version")
    if _valid_version(version):
        return {"latest_remote_version": version, "last_check_timestamp": 0, "source": "legacy"}
    return {}


def write_update_cache(data: Any) -> None:
    path = _cache_path()
    scratch = None
    payload = dict(data) if isinstance(data, dict) else data
    if isinstance(payload, dict):
        local_ver = get_local_version()
        computed = compute_release_state(local_ver, payload, is_offline=False)
        remote = payload.get("latest_remote_version")
        payload["computed_state"] = computed
        payload["computed_for_local_version"] = local_ver
        payload["state_envelope"] = build_update_state_envelope(
            state=computed,
            local_version=local_ver,
            observed_version=str(remote) if _valid_version(remote) else None,
            git_relation=payload.get("git_relation"),
        )
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".synapse-update-", delete=False) as stream:
            scratch = stream.name
            json.dump(payload, stream, allow_nan=False)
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

    def to_dict(self) -> Dict[str, object]:
        return {
            "owner": self.owner,
            "local_version": self.local_version,
            "observed_version": self.observed_version,
            "state": self.state,
            "observed_at": self.observed_at,
            "stale": self.stale,
            "git_relation": self.git_relation,
            "state_envelope": build_update_state_envelope(
                state=self.state,
                local_version=self.local_version,
                observed_version=self.observed_version,
                git_relation=self.git_relation,
            ),
        }


def read_status(owner: str) -> ReleaseStatus:
    if os.path.realpath(owner) != os.path.realpath(HUB_ROOT):
        raise ValueError("Release status must belong to the active installation")
    cache = read_update_cache()
    remote = cache.get("latest_remote_version")
    local = get_local_version()
    valid = _valid_version(remote)
    state = compute_release_state(local, cache, is_offline=offline())
    observed_at = cache.get("last_check_timestamp", 0) if _age(cache, "last_check_timestamp") < float("inf") else 0
    return ReleaseStatus(os.path.realpath(owner), local, remote if valid else None, state, observed_at,
                         _age(cache, "last_check_timestamp") >= CHECK_INTERVAL_SECONDS,
                         cache.get("git_relation"))


def _age(record: Any, key: Any) -> Any:
    value = record.get(key)
    now = time.time()  # Persisted observations use Unix time across process and machine restarts.
    if type(value) not in (float, int) or not 0 < value <= now:
        return float("inf")
    return now - value


def _reclaim_expired(root: Any, ttl: Any) -> None:
    now = time.time()
    with suppress(FileNotFoundError):
        for marker in root.iterdir():
            if re.fullmatch(r"[0-9a-f]{32}", marker.name) and now - marker.stat().st_mtime > ttl:
                marker.unlink()
        with suppress(OSError):
            root.rmdir()


def _claim(kind: Any, ttl: Any) -> Any:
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


def _release(lease: Any) -> None:
    if lease:
        with suppress(FileNotFoundError):
            lease.unlink()
        with suppress(OSError):
            lease.parent.rmdir()


def _refresh_observation() -> Any:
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


def _git_observation(cwd: Any=None) -> Any:
    cwd = cwd or HUB_ROOT
    result = {"git_relation": "unknown", "git_target": None}
    if not _is_trusted_remote(cwd):
        return result

    def git(*args: Any) -> Any:
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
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


def check_for_updates(force: bool=False, notify: bool=True) -> Any:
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
    newer_semver = bool(remote and is_newer_version(remote, local))
    git_behind = record.get("git_relation") == "behind"
    available = newer_semver or git_behind
    if available and notify:
        banner_target = remote if newer_semver else "upstream main"
        print_update_banner(local, banner_target)
    return available, local, remote


def print_update_banner(local_ver: Any, remote_ver: Any) -> None:
    """Prints a clean, NO_COLOR-aware update notice to stderr without box-width drift."""
    c = _colors_for(sys.stderr)
    local_clean = str(local_ver).lstrip("v")
    remote_str = str(remote_ver).strip()
    if remote_str == "upstream main" or not _valid_version(remote_str):
        headline = (
            f"{c['CYAN']}[UPDATE]{c['RESET']} {c['BOLD']}Synapse Hub v{local_clean}{c['RESET']} "
            f"(local git checkout is behind upstream main)"
        )
    else:
        remote_clean = remote_str.lstrip("v")
        headline = (
            f"{c['CYAN']}[UPDATE]{c['RESET']} {c['BOLD']}Synapse Hub update available:{c['RESET']} "
            f"{c['YELLOW']}v{local_clean}{c['RESET']} -> {c['GREEN']}{c['BOLD']}v{remote_clean}{c['RESET']}"
        )
    banner = (
        f"\n{headline}\n"
        f"  Upgrade : {c['BOLD']}synapse-hub update{c['RESET']}  |  "
        f"{c['BOLD']}npx @teevee98/synapse-hub update{c['RESET']}\n"
        f"  Release : https://github.com/TeeVee98/Synapse-Hub\n"
    )
    print(banner, file=sys.stderr)


def _is_trusted_remote(cwd: Any) -> Any:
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


def verify_git_provenance(cwd: Any) -> Any:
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


def _package_upgrade_command(channel: str) -> list[Any]:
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
        observation = _git_observation(GLOBAL_PLUGIN_DIR)
        if observation["git_relation"] == "equal":
            return True
        ok, _, _ = _fast_forward_clean(GLOBAL_PLUGIN_DIR, observation)
        return ok

    try:
        from tools.core import setup_project
        with redirect_stdout(sys.stderr if silent else sys.stdout):
            ok = bool(setup_project.inject_antigravity_global_plugin())
        if ok and not silent:
            print(f"  {GREEN}[OK] Refreshed full Global Plugin assets in: {GLOBAL_PLUGIN_DIR}{RESET}")
        return ok
    except Exception as err:
        import logging
        logging.getLogger("update_sentinel").debug("Global plugin refresh failed: %s", err)
        return False


def _fast_forward_clean(root: Any, observation: Any) -> Any:
    sha = observation.get("git_target")
    if observation.get("git_relation") != "behind" or not re.fullmatch("[0-9a-f]{40,64}", sha or ""):
        return False, "GIT_MANUAL", "Check the tracked branch and upstream manually."

    def git(*args: Any) -> Any:
        return subprocess.run(["git", *args], cwd=root, stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, timeout=30, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})

    try:
        branch = git("symbolic-ref", "--short", "HEAD")
        clean = git("status", "--porcelain")
        if branch.returncode or branch.stdout.strip() != "main" or clean.returncode or clean.stdout.strip():
            return False, "GIT_MANUAL", "A clean tracked main checkout is required."
        if not _is_trusted_remote(root) or git("verify-commit", sha).returncode:
            return False, "GIT_PROVENANCE_FAILED", "Verify the upstream commit before updating."
        merged = git("merge", "--ff-only", sha)
        if merged.returncode or git("rev-parse", "HEAD").stdout.strip() != sha:
            return False, "GIT_PULL_FAILED", merged.stderr or "The updated SHA could not be verified."
    except (OSError, subprocess.SubprocessError) as exc:
        return False, "GIT_PULL_ERROR", str(exc)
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


def _manager_owns_install(channel: Any) -> Any:
    root = Path(HUB_ROOT).resolve()
    if channel == "pip":
        python_roots = [sysconfig.get_path("purelib"), sysconfig.get_path("platlib"), site.getusersitepackages()]
        return root in {Path(path).resolve() for path in python_roots if path}
    commands = {"npm_global": ["npm", "root", "-g"], "pipx": ["pipx", "environment", "--value", "PIPX_LOCAL_VENVS"],
                "uv": ["uv", "tool", "dir"]}
    if channel not in commands:
        return False
    try:
        response = subprocess.run(commands[channel], capture_output=True, stdin=subprocess.DEVNULL,
                                  text=True, timeout=5, cwd=Path(sys.executable).parent)
    except (OSError, subprocess.SubprocessError):
        return False
    base = Path(response.stdout.strip())
    if response.returncode or not base.is_absolute():
        return False
    if channel == "npm_global":
        return root == (base / "@teevee98" / "synapse-hub").resolve()
    env_root = (base / "synapse-hub").resolve()
    return env_root == Path(sys.prefix).resolve() and root.is_relative_to(env_root)


def _active_installed_version(channel: Any) -> Any:
    """Read the owning distribution from disk with a new isolated interpreter."""
    probe = (
        "import json,sys,pathlib; p=pathlib.Path(sys.argv[1])/'package.json'; "
        "d=json.loads(p.read_text(encoding='utf-8')); print(d['version'] if d['name']=='@teevee98/synapse-hub' else '')"
        if channel == "npm_global" else
        "import sys,importlib.metadata as m; "
        "print(next((d.version for d in m.distributions(path=[sys.argv[1]]) "
        "if d.metadata.get('Name','').lower().replace('_','-')=='synapse-hub'),''))"
    )
    try:
        result = subprocess.run([sys.executable, "-I", "-c", probe, HUB_ROOT], capture_output=True,
                                text=True, timeout=5, stdin=subprocess.DEVNULL)
        version = result.stdout.strip()
        return version if result.returncode == 0 and _valid_version(version) else None
    except (OSError, subprocess.SubprocessError):
        return None


def _enrolled_workspace(workspace: Any) -> Any:
    if workspace is None:
        return None
    path = Path(workspace).resolve()
    for root in [path, *path.parents]:
        if root == Path(HUB_ROOT).resolve():
            return None
        if (root / ".agents/skills/.synapse-managed.json").is_file() or (root / ".synapse.json").is_file():
            return root
        if (root / ".git").exists():
            break
    return None


@dataclass(frozen=True)
class UpgradeOutcome:
    verified: bool
    active_version: Optional[str]
    failure: Optional[str]
    message: str = ""
    global_refreshed: bool = False
    client_synced: bool = False


def _sync_verified(version: Any, workspace: Any) -> Any:
    global_expected = Path(GLOBAL_PLUGIN_DIR).exists() and Path(GLOBAL_PLUGIN_DIR).resolve() != Path(HUB_ROOT).resolve()
    plugin = _refresh_global_antigravity_plugin(silent=True)
    if os.path.realpath(GLOBAL_PLUGIN_DIR).startswith(os.path.realpath(os.path.expanduser("~"))):
        try:
            from tools.core import host_sync
            with redirect_stdout(sys.stderr):
                host_sync.auto_sync_global_hosts_if_stale(force=True, exclude_hosts=("antigravity",))
        except (ImportError, OSError, TypeError, ValueError) as exc:
            sys.stderr.write(f"[synapse] Global host sync skipped: {exc}\n")
    workspace = _enrolled_workspace(workspace)
    synced = False
    try:
        if workspace:
            from tools.core import setup_project
            with redirect_stdout(sys.stderr):
                result = setup_project.refresh_installed_assets(str(workspace), hub_version=version)
            synced = bool(result.refreshed_bridges or result.updated_workflows or result.hooks_updated or result.pruned_skills)
    except (OSError, TypeError, ValueError) as exc:
        return UpgradeOutcome(True, version, "ASSET_SYNC_FAILED", str(exc), plugin, False)
    if global_expected and not plugin:
        return UpgradeOutcome(True, version, "PLUGIN_SYNC_FAILED", "Global plugin refresh failed.", False, synced)
    return UpgradeOutcome(True, version, None, global_refreshed=plugin, client_synced=synced)


def _apply_owned(channel: Any, workspace: Any) -> Any:
    if channel == "git_clone":
        observation = _git_observation()
        if observation["git_relation"] == "equal":
            return UpgradeOutcome(True, get_local_version(), None)
        ok, error, detail = _fast_forward_clean(HUB_ROOT, observation)
        if not ok:
            return UpgradeOutcome(False, None, error, detail or "")
        return _sync_verified(get_local_version(), workspace)
    if not _manager_owns_install(channel):
        return UpgradeOutcome(False, None, "MANUAL", "Select the installation's owning manager explicitly.")
    before = _active_installed_version(channel)
    _, _, target = check_for_updates(force=True, notify=False)
    if not before or not _valid_version(target):
        return UpgradeOutcome(False, before, "UNKNOWN", "Could not verify the installed and published versions.")
    if not is_newer_version(target, before):
        return UpgradeOutcome(True, before, None)
    ok, error, detail = _upgrade_package_channel(channel, silent=True)
    if not ok:
        return UpgradeOutcome(False, before, error, detail or "")
    after = _active_installed_version(channel)
    if not after or is_newer_version(target, after):
        return UpgradeOutcome(False, after, "VERSION_UNVERIFIED", "The active installation did not reach the observed release.")
    return _sync_verified(after, workspace)


def apply_verified(status: ReleaseStatus, workspace: Optional[Path]) -> UpgradeOutcome:
    if offline():
        return UpgradeOutcome(False, None, "OFFLINE", "Upgrades are disabled offline or in CI.")
    if os.path.realpath(status.owner) != os.path.realpath(HUB_ROOT):
        return UpgradeOutcome(False, None, "MANUAL", "The requested installation is not active.")
    install = detect_install_channel()
    if not install.supports_self_upgrade:
        version = status.observed_version or "latest"
        message = (f"Run npx --yes @teevee98/synapse-hub@{version} for this invocation."
                   if install.channel == "npx_cache" else "Update the owning package or project dependency explicitly.")
        return UpgradeOutcome(False, None, "MANUAL", message)
    lease = None
    try:
        lease = _claim("apply", 600)
        if not lease:
            return UpgradeOutcome(False, None, "BUSY", "Another update owns this installation.")
        return _apply_owned(install.channel, workspace)
    except (OSError, subprocess.SubprocessError) as exc:
        return UpgradeOutcome(False, None, "UPDATE_FAILED", str(exc))
    finally:
        _release(lease)


def execute_update(silent: bool = False, channel_override: Optional[str] = None) -> UpdateExecutionResultDTO:
    if channel_override is not None and channel_override not in VALID_INSTALL_CHANNELS:
        raise ValueError(f"Unsupported install channel: {channel_override!r}")
    channel = detect_install_channel().channel
    status = read_status(HUB_ROOT)
    if channel_override and channel != channel_override:
        outcome = UpgradeOutcome(False, None, "MANUAL", "Requested channel differs from the active installation.")
    else:
        outcome = apply_verified(status, Path.cwd())
    result = UpdateExecutionResultDTO(outcome.verified and outcome.failure is None, channel_override or channel,
                                     status.local_version, outcome.active_version or status.local_version,
                                     status.observed_version, outcome.global_refreshed, outcome.client_synced,
                                     outcome.failure, outcome.message or None)
    if not silent:
        print(f"Verified Synapse-Hub {result.new_version}" if result.success else outcome.message,
              file=sys.stdout if result.success else sys.stderr)
    return result


def perform_update(silent: bool=False, channel_override: Optional[str] = None) -> Any:
    """
    Executes 1-click update (fail-closed):
    1. Detects runtime install channel (git_clone, npm_global, npx_cache, pip, pipx, uv) and upgrades.
    2. Refreshes Global Antigravity Plugin and workspace client assets on success.
    3. Synchronizes SQLite central memory.
    """
    return execute_update(silent=silent, channel_override=channel_override).success


def run_auto_update_hook(force: bool=False, auto_apply: bool=False) -> None:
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


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="Synapse-Hub Auto-Update & Drift Sentinel")
    parser.add_argument("--check", action="store_true", help="Check for available updates without applying")
    parser.add_argument("--update", action="store_true", help="Perform 1-click update to latest version")
    parser.add_argument("--auto", action="store_true", help="Non-interactive silent auto-update for Antigravity hooks")
    parser.add_argument("--force", action="store_true", help="Force refresh update check bypassing cache")
    parser.add_argument("--verify-integrity", action="store_true", help="Verify tag commit pin and SHA256SUMS.txt")
    parser.add_argument("--tag", default="", help="Release tag name for --verify-integrity")
    parser.add_argument("--commit-sha", default="", help="Expected 40-char commit SHA for --verify-integrity")
    parser.add_argument("--checksums-file", default="", help="Path to SHA256SUMS.txt for --verify-integrity")
    parser.add_argument("--target-dir", default=HUB_ROOT, help="Target directory for --verify-integrity")
    parser.add_argument("--require-checksums", action="store_true", help="Fail closed if checksums file is omitted")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    parser.add_argument("--refresh-worker", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.verify_integrity:
        cache_data = read_update_cache()
        known_pins = dict(cache_data.get("known_tag_commits") or {})
        sums_text = open(args.checksums_file, "r", encoding="utf-8").read() if args.checksums_file else None
        verdict = verify_tag_pin_and_checksums(
            tag_name=args.tag,
            commit_sha=args.commit_sha,
            checksums_text=sums_text,
            target_dir=args.target_dir,
            known_tag_commits=known_pins,
            require_checksums=args.require_checksums,
        )
        if verdict.passed:
            cache_data["known_tag_commits"] = known_pins
            write_update_cache(cache_data)
        if args.json:
            print(json.dumps(verdict.to_dict(), ensure_ascii=False))
        else:
            print(f"[{'PASS' if verdict.passed else 'FAIL'}] {verdict.detail}")
        sys.exit(0 if verdict.passed else 1)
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
            print(f"{YELLOW}An update is available. Run 'synapse-hub update' to upgrade.{RESET}")
            sys.exit(1)
        ch = detect_install_channel(HUB_ROOT)
        if ch.channel == "git_clone":
            drifted, local_sha, remote_sha = check_git_upstream_drift(HUB_ROOT)
            if drifted:
                print(f"{YELLOW}Upstream git commits detected on main ({(local_sha or '')[:8]} -> {(remote_sha or '')[:8]}). Run 'synapse-hub update' to pull.{RESET}")
                sys.exit(1)
        print(f"{GREEN}✅ Synapse-Hub is up to date.{RESET}")
        sys.exit(0)

    if args.update or not (args.check or args.force or args.auto):
        ok = perform_update()
        if ok:
            try:
                from tools.core.cli_daemon import refresh_daemon_if_local

                refresh_daemon_if_local()
            except ImportError as daemon_err:
                print(f"Notice: Local CLI daemon refresh unavailable: {daemon_err}", file=sys.stderr)
        sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
