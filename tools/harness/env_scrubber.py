# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Centralized credential scrubbing and short-path worker sandbox isolation."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
import tempfile
from typing import Mapping, Sequence

FORBIDDEN_SECRET_ENV_VARS: tuple[str, ...] = (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "AZURE_OPENAI_API_KEY",
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_SESSION_TOKEN",
    "GCP_SERVICE_ACCOUNT_KEY",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "GITHUB_TOKEN",
    "GH_TOKEN",
    "GITLAB_TOKEN",
    "NPM_TOKEN",
    "PYPI_API_TOKEN",
    "TWINE_PASSWORD",
    "JIRA_API_TOKEN",
    "JIRA_PAT",
    "SLACK_BOT_TOKEN",
    "SLACK_WEBHOOK_URL",
    "SYNAPSE_QA_KEY",
    "SYNAPSE_QA_SYNC_KEY",
    "SYNAPSE_QA_SERVICE_KEY",
    "DATABASE_URL",
    "DOCKER_PASSWORD",
)
_FORBIDDEN_SET: frozenset[str] = frozenset(k.upper() for k in FORBIDDEN_SECRET_ENV_VARS)
_SECRET_NAME_RE = re.compile(
    r"(?:^|_)(?:TOKEN|SECRET|PASSWORD|PASSWD|API_KEY|PRIVATE_KEY|WEBHOOK|CREDENTIAL|AUTH_KEY)(?:$|_)",
    re.IGNORECASE,
)
_PROVIDER_KEY_MAP: dict[str, tuple[str, ...]] = {
    "none": (),
    "openai": ("OPENAI_API_KEY",),
    "anthropic": ("ANTHROPIC_API_KEY",),
    "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
}
_SAFE_ROLLOUT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_DANGEROUS_FLAG_PREFIXES: tuple[str, ...] = ("--dangerously-",)
_DANGEROUS_FLAGS: frozenset[str] = frozenset({
    "--no-sandbox",
    "--disable-sandbox",
    "--allow-unrestricted",
})
_MAX_TMPDIR_LEN = 85


@dataclass(frozen=True)
class ScrubbedEnv:
    """Audit summary of environment scrubbing applied to a subprocess."""

    kept_keys: tuple[str, ...]
    removed_count: int
    sandbox_tmpdir: str


def provider_keys(provider: str) -> tuple[str, ...]:
    """Return the explicit minimal environment variable allowlist for a provider."""
    key = provider.strip().lower() if isinstance(provider, str) else ""
    if key not in _PROVIDER_KEY_MAP:
        raise ValueError(f"Unsupported provider allowlist: {provider}")
    return _PROVIDER_KEY_MAP[key]


def validate_no_dangerous_flags(argv: Sequence[str]) -> None:
    """Reject permission or sandbox bypass flags fail-closed."""
    for token in argv:
        text = str(token).strip()
        flag_name = text.split("=", 1)[0].lower()
        if flag_name in _DANGEROUS_FLAGS or any(flag_name.startswith(p) for p in _DANGEROUS_FLAG_PREFIXES):
            raise ValueError(f"Forbidden permission/sandbox bypass flag: {flag_name}")


def _is_secret_var(name: str) -> bool:
    return name.upper() in _FORBIDDEN_SET or bool(_SECRET_NAME_RE.search(name))


def provision_worker_sandbox(base_root: Path | None = None, *, rollout_id: str) -> dict[str, Path]:
    """Provision short-path per-rollout tmp, npm, and Python userbase dirs (<107 byte AF_UNIX margin)."""
    if not isinstance(rollout_id, str) or not _SAFE_ROLLOUT_RE.fullmatch(rollout_id):
        raise ValueError("Invalid rollout_id: use alphanumeric, underscore, dot, or hyphen (1-64 chars)")
    tag = hashlib.sha256(rollout_id.encode("utf-8")).hexdigest()[:10]
    anchor = Path(base_root) if base_root is not None else Path(tempfile.gettempdir())
    sb_root = anchor / f"sh-{tag}"
    paths = {
        "root": sb_root,
        "tmp": sb_root / "t",
        "npm_prefix": sb_root / "n",
        "npm_cache": sb_root / "c",
        "py_userbase": sb_root / "p",
    }
    if len(str(paths["tmp"])) > _MAX_TMPDIR_LEN:
        raise ValueError(f"Sandbox tmp path exceeds AF_UNIX margin ({_MAX_TMPDIR_LEN} chars): {paths['tmp']}")
    for path in paths.values():
        path.mkdir(parents=True, exist_ok=True)
    return paths


def scrub_env(
    source_env: Mapping[str, str],
    *,
    allowlist: Sequence[str] = (),
    sandbox_paths: Mapping[str, Path] | None = None,
) -> tuple[dict[str, str], ScrubbedEnv]:
    """Strip credentials unless explicitly allowlisted and inject isolated sandbox directories."""
    allowed = frozenset(k.upper() for k in allowlist if isinstance(k, str) and k.strip())
    clean: dict[str, str] = {}
    removed = 0
    for key, value in source_env.items():
        if _is_secret_var(key) and key.upper() not in allowed:
            removed += 1
            continue
        clean[str(key)] = str(value)

    sandbox_tmp = ""
    if sandbox_paths is not None:
        tmp_dir = str(sandbox_paths["tmp"])
        sandbox_tmp = tmp_dir
        clean["TMPDIR"] = tmp_dir
        clean["TEMP"] = tmp_dir
        clean["TMP"] = tmp_dir
        clean["npm_config_prefix"] = str(sandbox_paths["npm_prefix"])
        clean["npm_config_cache"] = str(sandbox_paths["npm_cache"])
        clean["PYTHONUSERBASE"] = str(sandbox_paths["py_userbase"])

    kept = tuple(sorted(clean.keys()))
    return clean, ScrubbedEnv(kept_keys=kept, removed_count=removed, sandbox_tmpdir=sandbox_tmp)
