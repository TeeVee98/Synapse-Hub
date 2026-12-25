# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Bounded LessonCard catalog schema and shared anti-leak/executable validators."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
import re
from typing import Any, Mapping

from tools.core import repair_memory
from tools.orchestration.network_policy import SharingPolicy, can_contribute
from tools.orchestration.qa_case import _PRIVATE_NAME_RE

CATALOG_VERSION = 1
MAX_CARD_BYTES = 4096
ALLOWED_CARD_KEYS: frozenset[str] = frozenset({
    "schema",
    "domain",
    "trigger",
    "check",
    "expected",
    "support_band",
})
ALLOWED_DOMAINS: frozenset[str] = frozenset({
    "web_pom",
    "api_contract",
    "flaky_triage",
    "manual_rbt",
    "security_dast",
})
ALLOWED_TRIGGERS: frozenset[str] = frozenset({
    "after_list_refresh",
    "after_form_submit",
    "on_retry_transition",
    "on_schema_update",
    "on_auth_expiry",
})
ALLOWED_CHECKS: frozenset[str] = frozenset({
    "repeat_permission_check",
    "assert_visible_outcome",
    "validate_error_envelope",
    "isolate_shared_fixture",
    "verify_boundary_payload",
})
ALLOWED_EXPECTEDS: frozenset[str] = frozenset({
    "forbidden_action_stays_denied",
    "state_matches_backend",
    "deterministic_pass_without_sleep",
    "schema_contract_preserved",
    "boundary_rejected_cleanly",
})
ALLOWED_SUPPORT_BANDS: frozenset[str] = frozenset({"single", "multiple"})

_EXEC_EXTS: tuple[str, ...] = (".py", ".sh", ".ps1", ".bat", ".cmd", ".js", ".mjs", ".ts", ".exe")
_HOOK_EXACT: frozenset[str] = frozenset({"hooks.json", ".codex/hooks.json"})
_SECRET_LEAK_RE = re.compile(
    r"(?:\b(?:CUSTOMER_DEMO_|CANARY_)[A-Za-z0-9_-]+\b|\bsk-[A-Za-z0-9_-]{12,}\b|\bghp_[A-Za-z0-9]{20,}\b|\bBearer\s+[A-Za-z0-9._-]{8,})"
)
_SELECTOR_OR_PII_RE = re.compile(
    r"(?:#[A-Za-z][\w-]*|\.[A-Za-z][\w-]*|//\w+|data-testid\s*=|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|\+?\d[\d\s\-()]{7,}\d|\n|\r)"
)
_HEX_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
_WIN_DRIVE_RE = re.compile(r"^[A-Za-z]:")


@dataclass(frozen=True)
class LessonCard:
    """Closed-schema portable QA lesson card allowed to cross repository boundaries."""

    schema: int
    domain: str
    trigger: str
    check: str
    expected: str
    support_band: str

    def __post_init__(self) -> None:
        if type(self.schema) is not int or self.schema != CATALOG_VERSION:
            raise ValueError(f"Unsupported LessonCard schema version: {self.schema}")
        for field_name, allowed in (
            ("domain", ALLOWED_DOMAINS),
            ("trigger", ALLOWED_TRIGGERS),
            ("check", ALLOWED_CHECKS),
            ("expected", ALLOWED_EXPECTEDS),
            ("support_band", ALLOWED_SUPPORT_BANDS),
        ):
            val = getattr(self, field_name)
            if type(val) is not str or val not in allowed:
                raise ValueError(f"Invalid LessonCard {field_name}: {val!r}")


def _normalize_rel(raw: str) -> str:
    if not isinstance(raw, str) or not raw.strip() or "\x00" in raw:
        raise ValueError("Invalid path: empty or contains NUL")
    posix = raw.replace("\\", "/").strip()
    if posix.startswith("/") or _WIN_DRIVE_RE.match(posix):
        raise ValueError("Absolute path rejected")
    parts = [p for p in posix.split("/") if p != ""]
    if not parts or any(p in (".", "..") for p in parts):
        raise ValueError("Path traversal rejected")
    return "/".join(parts)


def is_plugin_or_hook_path(raw: str) -> bool:
    """Return True when path targets a hook config or executable plugin file."""
    posix = _normalize_rel(raw).lower()
    if posix in _HOOK_EXACT or posix.endswith("/hooks.json"):
        return True
    if posix.startswith("plugins/") and posix.endswith((".ts", ".js", ".mjs", ".py", ".sh")):
        return True
    return posix.endswith(".plugin.ts") or posix.endswith(".plugin.js")


def is_executable_or_hook_path(raw: str) -> bool:
    """Shared portable check rejecting executable scripts, plugins, hooks, and unsafe paths."""
    if not isinstance(raw, str) or not raw.strip():
        return False
    try:
        posix = _normalize_rel(raw).lower()
    except ValueError:
        return True
    if is_plugin_or_hook_path(posix):
        return True
    return posix.endswith(_EXEC_EXTS)


def validate_no_protected_markers(text: str) -> str:
    """Fail closed when text contains credential, canary, or protected marker patterns."""
    sample = str(text)
    if _SECRET_LEAK_RE.search(sample) or repair_memory._SENSITIVE.search(sample) or _PRIVATE_NAME_RE.search(sample):
        raise ValueError("Content contains protected marker or secret pattern")
    return sample


def canonical_card_bytes(card: LessonCard) -> bytes:
    """Serialize a LessonCard into deterministic UTF-8 canonical JSON bytes."""
    raw = json.dumps(asdict(card), sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    if len(raw) > MAX_CARD_BYTES:
        raise ValueError(f"LessonCard exceeds {MAX_CARD_BYTES} bytes")
    return raw


def card_digest(card: LessonCard) -> str:
    """Compute SHA-256 hex digest of a canonical LessonCard."""
    return hashlib.sha256(canonical_card_bytes(card)).hexdigest()


def _reject_duplicate_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError(f"JSON contains duplicate key: {k}")
        obj[k] = v
    return obj


def parse_card_json_bytes(raw_bytes: bytes) -> LessonCard:
    """Parse raw UTF-8 JSON bytes into a validated LessonCard rejecting anomalies."""
    if not isinstance(raw_bytes, (bytes, bytearray)) or len(raw_bytes) > MAX_CARD_BYTES:
        raise ValueError(f"LessonCard payload must be bytes <= {MAX_CARD_BYTES} bytes")
    text = raw_bytes.decode("utf-8")
    validate_no_protected_markers(text)
    try:
        parsed = json.loads(text, object_pairs_hook=_reject_duplicate_pairs)
    except ValueError as exc:
        if "duplicate key" in str(exc):
            raise
        raise ValueError(f"Invalid JSON LessonCard: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError("LessonCard JSON must be an object")
    if set(parsed.keys()) != ALLOWED_CARD_KEYS:
        raise ValueError(f"LessonCard fields must exactly match {sorted(ALLOWED_CARD_KEYS)}")
    for field_name in ("domain", "trigger", "check", "expected", "support_band"):
        if not isinstance(parsed[field_name], str):
            raise ValueError(f"LessonCard field '{field_name}' must be a flat string (nested payloads forbidden)")
    return LessonCard(
        schema=parsed["schema"],
        domain=parsed["domain"],
        trigger=parsed["trigger"],
        check=parsed["check"],
        expected=parsed["expected"],
        support_band=parsed["support_band"],
    )


def project_lesson(
    lesson_ref: str,
    policy: SharingPolicy,
    *,
    local_lesson: Mapping[str, Any] | None = None,
) -> tuple[LessonCard | None, str]:
    """Map one local verified observation onto a bounded LessonCard tuple or return a refusal reason."""
    if not isinstance(lesson_ref, str) or not lesson_ref.strip():
        return None, "missing_lesson_ref"
    try:
        validate_no_protected_markers(lesson_ref)
    except ValueError:
        return None, "protected_marker_in_ref"
    if not can_contribute(policy):
        return None, "policy_contribute_disabled"
    if not isinstance(local_lesson, Mapping):
        return None, "missing_local_lesson"
    verdict = str(local_lesson.get("verdict", "") or "")
    if verdict == "confounded":
        return None, "confounded_not_exportable"
    if verdict and verdict != "helped":
        return None, "verdict_not_exportable"
    if local_lesson.get("verified") is False or local_lesson.get("verifier_backed") is False:
        return None, "not_verifier_backed"
    if local_lesson.get("quarantined") is True:
        return None, "quarantined_or_unverified"
    v_status = local_lesson.get("verification_status")
    if v_status is not None and str(v_status) != "verified":
        return None, "quarantined_or_unverified"
    try:
        card = LessonCard(
            schema=CATALOG_VERSION,
            domain=str(local_lesson.get("domain", "")),
            trigger=str(local_lesson.get("trigger", "")),
            check=str(local_lesson.get("check", "")),
            expected=str(local_lesson.get("expected", "")),
            support_band=str(local_lesson.get("support_band", "single")),
        )
    except ValueError:
        return None, "unmapped_catalog_tuple"
    return card, "ok"


@dataclass(frozen=True)
class LessonPreview:
    """Deterministic private-lesson preview stripping identifiers and rejecting unsafe items."""

    candidate_sha: str
    evidence_digest: str
    status: str
    suppressed: int
    cards: tuple[LessonCard, ...] = ()
    rejected_reasons: tuple[str, ...] = ()
    traceability_digests: tuple[str, ...] = ()


def _candidate_rejection_reason(candidate: Mapping[str, Any]) -> str | None:
    for path_key in ("path", "source_path"):
        if path_key in candidate and is_executable_or_hook_path(str(candidate[path_key])):
            return "executable_or_hook_path"
    for key, val in candidate.items():
        if not isinstance(val, str):
            continue
        if key == "local_trace_digest":
            if val and not _HEX_DIGEST_RE.fullmatch(val):
                return "invalid_trace_digest"
            continue
        try:
            validate_no_protected_markers(val)
        except ValueError:
            return "protected_marker_detected"
        if _SELECTOR_OR_PII_RE.search(val):
            return "selector_pii_or_prose"
    return None


def prepare_lesson_preview(
    candidates: Any,
    policy: SharingPolicy,
    *,
    candidate_sha: str,
    evidence_digest: str,
) -> LessonPreview:
    """Filter, validate, and deduplicate private lesson candidates into canonical LessonCards."""
    by_digest: dict[str, LessonCard] = {}
    reasons: list[str] = []
    traces: list[str] = []
    suppressed = 0
    for item in candidates:
        if not isinstance(item, Mapping):
            suppressed += 1
            reasons.append("invalid_candidate")
            continue
        unsafe_reason = _candidate_rejection_reason(item)
        if unsafe_reason is not None:
            suppressed += 1
            reasons.append(unsafe_reason)
            continue
        trace = str(item.get("local_trace_digest") or "").strip()
        card, proj_reason = project_lesson("local-lesson", policy, local_lesson=item)
        if card is None:
            suppressed += 1
            reasons.append(proj_reason)
            continue
        by_digest[card_digest(card)] = card
        if trace and trace not in traces:
            traces.append(trace)
    ordered_cards = tuple(by_digest[k] for k in sorted(by_digest))
    if ordered_cards:
        status = "preview_ready"
    elif suppressed > 0:
        status = "all_suppressed"
    else:
        status = "empty"
    return LessonPreview(
        candidate_sha=str(candidate_sha),
        evidence_digest=str(evidence_digest),
        status=status,
        suppressed=suppressed,
        cards=ordered_cards,
        rejected_reasons=tuple(dict.fromkeys(reasons)),
        traceability_digests=tuple(sorted(traces)),
    )
