# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Versioned QA case identity and privacy-preserving parameter tokenization."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import tempfile
from typing import Iterable

IDENTITY_VERSION = "v1"
_ALLOWED_ENGINES = ("pytest", "playwright")
_PUBLIC_PARAM_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
_SAFE_TOKEN_RE = re.compile(r"^[A-Za-z0-9_.:/-]{1,128}$")
_SLUG_RE = re.compile(r"[^a-z0-9]+")
_WIN_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_KEY_REL_PATH = ".synapse/runtime/qa/.identity.key"
_MIN_KEY_BYTES = 16
_MAX_TITLE_LEN = 180
_PRIVATE_NAME_RE = re.compile(
    r"(?:(?<![A-Za-z0-9])(?:CUST|CUSTOMER|CANARY|TENANT|CLIENT|ACCT|ACCOUNT|ORG|PRIV|SECRET|PROD|INTERNAL)_[A-Za-z0-9_]{2,}|"
    r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|"
    r"[A-Za-z][A-Za-z0-9+.-]*://[^\s/@]+:[^\s/@]+@|"
    r"\b[0-9a-fA-F]{12,}\b|"
    r"(?i:\b(?:customer|canary|secret|bearer|password|passwd|ssn|token|api[_-]?key)\b))"
)


@dataclass(frozen=True)
class PrivateCaseView:
    """Sanitized display projection preventing private test/suite names from escaping."""

    revision: str
    schema_id: str
    accepted: bool
    case_id: str = ""
    display_name: str = ""
    display_suite: str = ""
    sanitized: bool = False


def _hmac_label(value: str, *, secret: bytes, kind: str) -> str:
    key = bytes(secret) if secret else b"synapse-qa-display-v1"
    digest = hmac.new(key, value.encode("utf-8"), hashlib.sha256).hexdigest()[:12]
    return f"{kind}_{digest}"


def sanitize_display_name(raw: str, *, secret: bytes = b"", kind: str = "case") -> str:
    """Redact private identifiers/free-text outside brackets using opaque keyed tokens."""
    if not raw:
        return ""
    if " > " in raw:
        parts = [
            _hmac_label(seg.strip(), secret=secret, kind=kind) if _PRIVATE_NAME_RE.search(seg) else seg.strip()
            for seg in raw.split(" > ")
        ]
        return " > ".join(parts)[:_MAX_TITLE_LEN]
    if kind == "suite" and "." in raw and " " not in raw:
        parts = [
            _hmac_label(seg, secret=secret, kind=kind) if _PRIVATE_NAME_RE.search(seg) else seg
            for seg in raw.split(".")
        ]
        return ".".join(parts)[:_MAX_TITLE_LEN]
    if _PRIVATE_NAME_RE.search(raw):
        return _hmac_label(raw, secret=secret, kind=kind)
    return raw[:_MAX_TITLE_LEN]


def sanitize_report_projection(report: dict[str, object], *, secret: bytes = b"") -> dict[str, object]:
    """Return a non-mutating copy of a schema 1 or 2 report with redacted case/suite names."""
    results = report.get("results")
    if not isinstance(results, list):
        return dict(report)
    new_results: list[object] = []
    for row in results:
        if not isinstance(row, dict):
            new_results.append(row)
            continue
        updated = dict(row)
        cases = row.get("cases")
        if isinstance(cases, list):
            updated["cases"] = [
                {**c, "name": sanitize_display_name(str(c.get("name") or ""), secret=secret, kind="case")}
                if isinstance(c, dict) else c
                for c in cases
            ]
        attempts = row.get("attempts")
        if isinstance(attempts, list):
            updated["attempts"] = [
                {
                    **a,
                    "name": sanitize_display_name(str(a.get("name") or ""), secret=secret, kind="case"),
                    "suite": sanitize_display_name(str(a.get("suite") or ""), secret=secret, kind="suite"),
                }
                if isinstance(a, dict) else a
                for a in attempts
            ]
        new_results.append(updated)
    return {**report, "results": new_results}


@dataclass(frozen=True)
class CaseKey:
    """Cohort key keeping environment and revision outside the logical case_id."""

    project: str
    case_id: str
    env: str
    revision: str


@dataclass(frozen=True)
class CaseIdentity:
    """Immutable logical identity for one test case without raw parameter literals."""

    case_id: str
    project: str
    engine: str
    path: str
    suite: str
    title: str
    param_token: str
    repeat_index: int
    version: str = IDENTITY_VERSION
    incomplete: bool = False
    canonical_label: str = ""


def _require_token(value: str, label: str) -> str:
    if not isinstance(value, str) or not _SAFE_TOKEN_RE.fullmatch(value.strip()):
        raise ValueError(f"Invalid {label}")
    return value.strip()


def _require_printable(value: str, label: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise ValueError(f"Invalid {label}")
    cleaned = value.strip()
    if (not allow_empty and not cleaned) or (cleaned and not cleaned.isprintable()):
        raise ValueError(f"Invalid {label}")
    return cleaned


def canonical_project_id(root: Path | str, explicit: str | None = None) -> str:
    """Return a stable project identifier without exposing full local paths."""
    if explicit is not None:
        slug = _SLUG_RE.sub("-", explicit.strip().lower()).strip("-")
        if not slug:
            raise ValueError("Invalid project identifier")
        return slug[:64]
    resolved = Path(root).resolve()
    base = _SLUG_RE.sub("-", resolved.name.lower()).strip("-") or "project"
    digest = hashlib.sha256(str(resolved).encode("utf-8")).hexdigest()[:12]
    return f"{base[:48]}-{digest}"


def canonical_rel_path(path: str) -> str:
    """Normalize a project-relative POSIX path and reject traversal or absolute inputs."""
    if not isinstance(path, str) or not path or not path.isprintable() or "\x00" in path:
        raise ValueError("Invalid relative test path")
    normalized = path.replace("\\", "/")
    if normalized.startswith("/") or _WIN_DRIVE_RE.match(normalized):
        raise ValueError("Expected a project-relative path")
    parts: list[str] = []
    for part in normalized.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            raise ValueError("Path traversal is not allowed")
        parts.append(part)
    if not parts:
        raise ValueError("Empty relative test path")
    return "/".join(parts)


def project_secret(root: Path, *, create: bool = False) -> bytes:
    """Load the project HMAC key without writing files when create is False."""
    resolved = Path(root).resolve()
    key_path = resolved / _KEY_REL_PATH
    if key_path.exists() or key_path.is_symlink():
        if key_path.is_symlink() or not key_path.is_file():
            raise ValueError("Invalid project identity key")
        data = key_path.read_bytes()
        if len(data) < _MIN_KEY_BYTES:
            raise ValueError("Corrupted project identity key")
        return data
    if not create:
        seed = f"synapse-qa-readonly-v1:{resolved}".encode("utf-8")
        return hashlib.sha256(seed).digest()
    key_path.parent.mkdir(parents=True, exist_ok=True)
    generated = secrets.token_bytes(32)
    with tempfile.TemporaryDirectory(dir=key_path.parent) as staging:
        pending = Path(staging) / "identity.key"
        pending.write_bytes(generated)
        os.replace(pending, key_path)
    return generated


def derive_param_token(
    raw_param: str | None,
    *,
    secret: bytes,
    public_param_id: str | None = None,
) -> str:
    """Return an opaque HMAC token or validated explicit public parameter ID."""
    if public_param_id is not None:
        if not isinstance(public_param_id, str) or not _PUBLIC_PARAM_RE.fullmatch(public_param_id):
            raise ValueError("Invalid public parameter identifier")
        return f"id:{public_param_id}"
    if raw_param is None:
        return ""
    if not isinstance(raw_param, str):
        raise ValueError("Invalid raw parameter value")
    if not isinstance(secret, (bytes, bytearray)) or not secret:
        raise ValueError("Missing HMAC secret for parameter tokenization")
    digest = hmac.new(bytes(secret), raw_param.encode("utf-8"), hashlib.sha256).hexdigest()[:20]
    return f"hmac:{digest}"


def split_test_name(raw_name: str) -> tuple[str, str | None]:
    """Split a test title and optional bracketed parameter suffix without truncating first."""
    cleaned = _require_printable(raw_name, "test name")
    bracket = cleaned.find("[")
    if bracket != -1 and cleaned.endswith("]"):
        title = cleaned[:bracket].strip()
        if not title:
            raise ValueError("Missing test title before parameter suffix")
        return title, cleaned[bracket + 1:-1]
    return cleaned, None


def build_case_identity(
    *,
    project: str,
    engine: str,
    path: str,
    suite: str,
    title: str,
    raw_param: str | None = None,
    public_param_id: str | None = None,
    repeat_index: int = 0,
    secret: bytes = b"",
    aliases: dict[str, str] | None = None,
    incomplete: bool = False,
) -> CaseIdentity:
    """Construct a versioned CaseIdentity with pre-truncation hashing and alias support."""
    clean_project = _require_printable(project, "project identifier")
    if engine not in _ALLOWED_ENGINES:
        raise ValueError(f"Unsupported QA engine: {engine}")
    norm_path = canonical_rel_path(path)
    clean_suite = _require_printable(suite, "suite name", allow_empty=True)
    clean_title = _require_printable(title, "test title")
    if type(repeat_index) is not int or repeat_index < 0:
        raise ValueError("repeat_index must be a non-negative integer")
    param_token = derive_param_token(raw_param, secret=secret, public_param_id=public_param_id)
    payload = json.dumps(
        [IDENTITY_VERSION, clean_project, engine, norm_path, clean_suite, clean_title, param_token, repeat_index],
        ensure_ascii=True,
        separators=(",", ":"),
    ).encode("utf-8")
    case_id = hashlib.sha256(payload).hexdigest()[:24]
    if aliases:
        base_alias = f"{engine}:{norm_path}::{clean_suite}::{clean_title}"
        param_alias = f"{base_alias}[{param_token}]" if param_token else base_alias
        mapped = aliases.get(param_alias) or aliases.get(base_alias)
        if mapped:
            case_id = _require_token(mapped, "alias target case_id")
    display_suite = sanitize_display_name(clean_suite, secret=secret, kind="suite")
    display_title = sanitize_display_name(clean_title, secret=secret, kind="case")
    suffix = f"[{param_token}]" if param_token else ""
    label = f"{display_suite}::{display_title}{suffix}" if display_suite else f"{display_title}{suffix}"
    return CaseIdentity(
        case_id=case_id,
        project=clean_project,
        engine=engine,
        path=norm_path,
        suite=display_suite,
        title=display_title,
        param_token=param_token,
        repeat_index=repeat_index,
        version=IDENTITY_VERSION,
        incomplete=bool(incomplete),
        canonical_label=label,
    )


def make_case_key(identity: CaseIdentity, *, env: str, revision: str) -> CaseKey:
    """Bind a logical CaseIdentity to a specific execution environment and revision."""
    return CaseKey(
        project=identity.project,
        case_id=identity.case_id,
        env=_require_token(env, "environment"),
        revision=_require_token(revision, "revision"),
    )


def reject_indistinguishable_duplicates(identities: Iterable[CaseIdentity]) -> tuple[CaseIdentity, ...]:
    """Ensure every identity in a suite maps unambiguously to a unique case_id."""
    seen: set[str] = set()
    ordered: list[CaseIdentity] = []
    for item in identities:
        if item.case_id in seen:
            raise ValueError(f"Indistinguishable duplicate case identity: {item.case_id}")
        seen.add(item.case_id)
        ordered.append(item)
    return tuple(ordered)


def parse_pytest_node_id(
    *,
    project: str,
    file_path: str,
    classname: str = "",
    raw_name: str,
    public_param_id: str | None = None,
    repeat_index: int = 0,
    secret: bytes,
    aliases: dict[str, str] | None = None,
) -> CaseIdentity:
    """Build a CaseIdentity from pytest JUnit testcase attributes."""
    title, raw_param = split_test_name(raw_name)
    return build_case_identity(
        project=project,
        engine="pytest",
        path=file_path,
        suite=classname,
        title=title,
        raw_param=raw_param,
        public_param_id=public_param_id,
        repeat_index=repeat_index,
        secret=secret,
        aliases=aliases,
    )


def parse_playwright_case(
    *,
    project: str,
    file_path: str,
    suite: str = "",
    title: str,
    raw_param: str | None = None,
    public_param_id: str | None = None,
    repeat_index: int = 0,
    secret: bytes,
    aliases: dict[str, str] | None = None,
) -> CaseIdentity:
    """Build a CaseIdentity from Playwright JUnit testcase metadata."""
    return build_case_identity(
        project=project,
        engine="playwright",
        path=file_path,
        suite=suite,
        title=title,
        raw_param=raw_param,
        public_param_id=public_param_id,
        repeat_index=repeat_index,
        secret=secret,
        aliases=aliases,
    )


@dataclass(frozen=True)
class BusinessTraceEdge:
    """Project-scoped immutable trace link connecting requirement, role, case, build, defect, and retest."""

    edge_id: str
    project: str
    requirement_id: str
    role: str
    case_id: str
    build_id: str
    env: str
    revision: str
    edge_kind: str
    outcome: str
    provenance: str
    retest_of: str = ""
    grant_id: str = ""


def _edge_token(value: str | None, default: str = "unknown") -> str:
    cleaned = str(value).strip() if value is not None else ""
    return cleaned if cleaned else default


def build_business_edge_id(
    *,
    project: str,
    requirement_id: str = "unknown",
    role: str = "unknown",
    case_id: str = "unknown",
    build_id: str = "unknown",
    env: str = "unknown",
    revision: str = "unknown",
    edge_kind: str = "trace",
    outcome: str = "unknown",
    retest_of: str = "",
) -> str:
    """Build a deterministic project-scoped edge ID keeping missing attributes explicitly unknown."""
    clean_project = str(project or "").strip()
    if not clean_project:
        raise ValueError("project is required for business trace edge identity")
    payload = json.dumps(
        [
            clean_project,
            _edge_token(requirement_id),
            _edge_token(role),
            _edge_token(case_id),
            _edge_token(build_id),
            _edge_token(env),
            _edge_token(revision),
            _edge_token(edge_kind, "trace"),
            _edge_token(outcome),
            _edge_token(retest_of, ""),
        ],
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return "bte_" + hashlib.sha256(payload).hexdigest()[:20]
