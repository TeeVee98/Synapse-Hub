# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
"""Scoped provider leases, health cache, and CLI environment stripping for planner_cli."""

from __future__ import annotations

from dataclasses import dataclass
import os
import re
import subprocess
import time
from typing import Dict, Mapping, Optional, Tuple

from tools.computer_use.contracts import (
    ProviderAuthState,
    ProviderHealthDTO,
    ProviderQuotaState,
)

_STRIP_KEY_RE = re.compile(
    r"(?:_API_KEY$|_TOKEN$|^(?:OPENAI|ANTHROPIC|GEMINI|GOOGLE|DEEPSEEK|AZURE_OPENAI)_.*KEY$)",
    re.IGNORECASE,
)
_QUOTA_ERROR_RE = re.compile(
    r"(?:quota\s+exhaust|exceeded\s+your\s+(?:current\s+)?quota|rate[\s_-]?limit|\b429\b|"
    r"usage\s+limit|too\s+many\s+requests|insufficient_quota|out\s+of\s+credits|resource_exhausted)",
    re.IGNORECASE,
)
_AUTH_ERROR_RE = re.compile(
    r"(?:not\s+logged\s+in|authentication\s+required|please\s+(?:log|sign)\s+in|unauthenticated|\b401\b)",
    re.IGNORECASE,
)
_HEALTH_CACHE: Dict[str, Tuple[float, Optional[str], ProviderHealthDTO]] = {}
_QUOTA_STATE: Dict[str, ProviderQuotaState] = {}
_HEALTH_TTL_S = 30.0


def is_quota_error(text: str) -> bool:
    """Detect quota or rate-limit errors in provider output without leaking secrets."""
    return bool(_QUOTA_ERROR_RE.search(text or ""))


def is_auth_error(text: str) -> bool:
    """Detect missing/expired login state in provider output."""
    return bool(_AUTH_ERROR_RE.search(text or ""))


def classify_provider_failure(text: str) -> str:
    """Classify provider failure text into a stable non-sensitive category."""
    low = (text or "").lower()
    if is_quota_error(low):
        return "quota_exhausted"
    if is_auth_error(low):
        return "login_required"
    if "cancel" in low:
        return "cancelled"
    if "timeout" in low or "timedout" in low or "timed out" in low:
        return "timeout"
    return "provider_error"


@dataclass(frozen=True)
class ProviderLease:
    """Scoped warm provider lease bound to profile, project, provider, model, and grant."""

    profile_id: str
    project_id: str
    provider_id: str
    model_id: str
    grant_digest: str
    expires_at: float


def can_reuse_provider_lease(
    lease: Optional[ProviderLease],
    *,
    profile_id: str,
    project_id: str,
    provider_id: str,
    model_id: str,
    grant_digest: str,
    now: Optional[float] = None,
) -> bool:
    """Return True iff lease matches every scope attribute and has not expired."""
    if lease is None:
        return False
    ts = time.monotonic() if now is None else float(now)
    return (
        lease.profile_id == profile_id
        and lease.project_id == project_id
        and lease.provider_id == provider_id
        and lease.model_id == model_id
        and lease.grant_digest == grant_digest
        and ts < lease.expires_at
    )


def sanitize_resume_pointer(
    *,
    profile_id: str,
    project_id: str,
    provider_id: str,
    model_id: str,
    last_step_seq: int,
    obs_hash: str,
    reason: str,
) -> Dict[str, object]:
    """Build a sanitized resume pointer free of credentials, prompts, or raw outputs."""
    return {
        "profile_id": str(profile_id),
        "project_id": str(project_id),
        "provider_id": str(provider_id),
        "model_id": str(model_id),
        "last_step_seq": max(0, int(last_step_seq)),
        "obs_hash": str(obs_hash or ""),
        "reason": classify_provider_failure(reason) if reason not in ("quota_exhausted", "login_required", "timeout", "cancelled", "provider_error") else reason,
        "requires_fresh_observation": True,
        "auto_switch_forbidden": True,
    }


def record_provider_quota_status(provider_id: str, status: ProviderQuotaState) -> None:
    """Update runtime quota indicator for a provider after a live call."""
    _QUOTA_STATE[provider_id] = status
    _HEALTH_CACHE.pop(provider_id, None)


def _provider_capabilities(provider_id: str) -> Tuple[bool, bool, bool]:
    """Return (supports_vision, supports_streaming, supports_persistent_session)."""
    table: Dict[str, Tuple[bool, bool, bool]] = {
        "agy_cli": (True, True, True),
        "codex_cli": (True, True, True),
        "claude_cli": (True, False, False),
        "gemini_cli": (True, False, False),
        "ollama_local": (False, True, False),
    }
    return table.get(provider_id, (False, False, False))


def build_stripped_child_env(parent_env: Optional[Mapping[str, str]] = None) -> Dict[str, str]:
    """Copy env while stripping all API keys and tokens so CLIs use subscription quota only."""
    source = os.environ if parent_env is None else parent_env
    cleaned: Dict[str, str] = {}
    for key, val in source.items():
        if _STRIP_KEY_RE.search(key):
            continue
        cleaned[str(key)] = str(val)
    return cleaned


def probe_provider_health(
    provider_id: str,
    binary_path: Optional[str],
    *,
    force: bool = False,
) -> ProviderHealthDTO:
    """Probe provider CLI readiness using official commands only (never reads private tokens)."""
    vision, streaming, persistent = _provider_capabilities(provider_id)
    if not binary_path or provider_id == "host_mcp":
        return ProviderHealthDTO(
            provider_id=provider_id,
            installed=bool(binary_path),
            authenticated="unknown",
            available=False,
            quota_status=_QUOTA_STATE.get(provider_id, "unknown"),
            supports_vision=vision,
            supports_streaming=streaming,
            supports_persistent_session=persistent,
            cli_path=binary_path,
            detail="not_installed" if not binary_path else "host_bridge",
        )
    now = time.monotonic()
    cached = _HEALTH_CACHE.get(provider_id)
    if not force and cached is not None and cached[1] == binary_path and now - cached[0] < _HEALTH_TTL_S:
        return cached[2]

    auth: ProviderAuthState = "unknown"
    detail = "installed"
    child_env = build_stripped_child_env()
    if provider_id == "codex_cli":
        child_env = {k: v for k, v in child_env.items() if not k.upper().startswith("CODEX_") or k.upper() == "CODEX_HOME"}
    try:
        if provider_id == "codex_cli":
            res = subprocess.run([binary_path, "login", "status"], env=child_env, capture_output=True, text=True, timeout=5, check=False, shell=False)
            combined = (res.stdout or "") + " " + (res.stderr or "")
            if res.returncode == 0 and "logged in" in combined.lower():
                auth, detail = "signed_in", "signed_in"
            elif is_auth_error(combined):
                auth, detail = "login_required", "login_required"
        elif provider_id == "agy_cli":
            res = subprocess.run([binary_path, "models"], env=child_env, capture_output=True, text=True, timeout=8, check=False, shell=False)
            combined = (res.stdout or "") + " " + (res.stderr or "")
            if res.returncode == 0 and "\t" in (res.stdout or ""):
                auth, detail = "signed_in", "models_ready"
            elif is_auth_error(combined):
                auth, detail = "login_required", "login_required"
            elif is_quota_error(combined):
                detail = "quota_exhausted"
        elif provider_id == "ollama_local":
            res = subprocess.run([binary_path, "list"], env=child_env, capture_output=True, text=True, timeout=4, check=False, shell=False)
            if res.returncode == 0:
                auth, detail = "signed_in", "local_daemon_ready"
            else:
                detail = "daemon_unavailable"
        elif provider_id in ("claude_cli", "gemini_cli"):
            res = subprocess.run([binary_path, "--version"], env=child_env, capture_output=True, text=True, timeout=4, check=False, shell=False)
            detail = (res.stdout or res.stderr or "").strip()[:48] or ("version_ok" if res.returncode == 0 else "error")
    except (OSError, subprocess.SubprocessError) as exc:
        detail = f"probe_{type(exc).__name__}"

    quota = _QUOTA_STATE.get(provider_id, "quota_exhausted" if detail == "quota_exhausted" else "unknown")
    available = auth != "login_required" and quota != "quota_exhausted" and detail != "daemon_unavailable"
    dto = ProviderHealthDTO(
        provider_id=provider_id,
        installed=True,
        authenticated=auth,
        available=available,
        quota_status=quota,
        supports_vision=vision,
        supports_streaming=streaming,
        supports_persistent_session=persistent,
        cli_path=binary_path,
        detail=detail,
    )
    _HEALTH_CACHE[provider_id] = (now, binary_path, dto)
    return dto
