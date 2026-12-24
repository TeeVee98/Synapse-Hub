# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Opt-in anonymized cross-spoke causal lesson federation rejecting executable imports."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re
from typing import Any, Mapping, Sequence

from tools.core import repair_memory
from tools.harness import leak_tripwire
from tools.harness.experience_library import LibraryEntry
from tools.harness.surface import HarnessSurface, SurfaceSpec, _CORE_LOCKED_FILES_LOWER
from tools.hub.federated_knowledge_lake import FederatedKnowledgeLake
from tools.orchestration.network_bundle import is_executable_or_hook_path
from tools.orchestration.qa_case import _PRIVATE_NAME_RE

_WIN_ABS_PATH_RE = re.compile(r"[A-Za-z]:\\[^\s,;\"']+")
_POSIX_ABS_PATH_RE = re.compile(r"(?<!\w)/(?:home|Users|root|tmp|var|opt|etc)/[^\s,;\"']+")


@dataclass(frozen=True)
class FederationBundle:
    """Immutable digest-bound bundle of anonymized non-executable causal lessons."""

    bundle_id: str
    lesson_count: int
    executables_rejected: int
    digest_sha256: str
    lessons: tuple[dict[str, Any], ...] = ()
    quarantined_status: str = "unverified"
    scrubbed_count: int = 0
    leaks_rejected: int = 0


def _bundle_digest(lessons: Sequence[Mapping[str, Any]]) -> str:
    raw = json.dumps(list(lessons), sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _scrub_text(text: str) -> tuple[str, bool]:
    orig = str(text)
    cleaned = _WIN_ABS_PATH_RE.sub("[PATH]", orig)
    cleaned = _POSIX_ABS_PATH_RE.sub("[PATH]", cleaned)
    cleaned = leak_tripwire._SECRET_LEAK_RE.sub("[REDACTED]", cleaned)
    cleaned = repair_memory._SENSITIVE.sub("[REDACTED]", cleaned)
    cleaned = _PRIVATE_NAME_RE.sub("[REDACTED]", cleaned)
    return cleaned, (cleaned != orig)


def is_executable_or_hook_entry(item: Mapping[str, Any]) -> bool:
    """Return True when an external lesson references executable code, plugins, or hooks."""
    return is_executable_or_hook_path(str(item.get("component", "") or ""))


def export_anonymized_bundle(
    entries: Sequence[LibraryEntry],
    *,
    project_scope: str,
    opt_in: bool = False,
    lake: FederatedKnowledgeLake | None = None,
) -> FederationBundle:
    """Export opt-in anonymized non-confounded lessons with paths and canaries scrubbed."""
    if opt_in is not True:
        raise ValueError("Federation export requires explicit opt-in")
    if not isinstance(project_scope, str) or not project_scope.strip():
        raise ValueError("project_scope must be a non-empty string")
    scope = project_scope.strip()
    exported: list[dict[str, Any]] = []
    scrubbed_count = 0

    for entry in sorted(entries, key=lambda e: (e.domain, e.entry_id)):
        if entry.verdict == "confounded":
            continue
        cue_clean, c1 = _scrub_text(entry.cue)
        lesson_clean, c2 = _scrub_text(entry.lesson)
        ev_clean, c3 = _scrub_text(entry.evidence)
        if c1 or c2 or c3:
            scrubbed_count += 1
        row = {
            "entry_id": entry.entry_id,
            "domain": entry.domain,
            "verdict": entry.verdict,
            "component": "AGENTS.md" if entry.component == "AGENTS.md" else "surface_guidance",
            "cue": cue_clean,
            "lesson": lesson_clean,
            "evidence": ev_clean,
            "project_scope": scope,
            "verification_status": "unverified",
        }
        exported.append(row)
        if lake is not None:
            lake.publish(scope, entry.domain, cue_clean, row, confidence=0.5, occurrences=1)

    digest = _bundle_digest(exported)
    return FederationBundle(
        bundle_id="fed-" + digest[:16],
        lesson_count=len(exported),
        executables_rejected=0,
        digest_sha256=digest,
        lessons=tuple(exported),
        quarantined_status="unverified",
        scrubbed_count=scrubbed_count,
    )


def import_anonymized_bundle(
    bundle_payload: Mapping[str, Any],
    *,
    surface: Any,
    target_project: str,
    opt_in: bool = False,
    verify_digest: bool = True,
) -> FederationBundle:
    """Import an opt-in external bundle, blocking executables/immutables/leaks and quarantining as unverified."""
    if not isinstance(surface, (HarnessSurface, SurfaceSpec)):
        raise ValueError("Federation import requires a valid HarnessSurface or SurfaceSpec surface")
    if opt_in is not True:
        raise ValueError("Federation import requires explicit opt-in")
    if not isinstance(target_project, str) or not target_project.strip():
        raise ValueError("target_project must be a non-empty string")
    raw_lessons = bundle_payload.get("lessons", [])
    if not isinstance(raw_lessons, list):
        raise ValueError("Federation bundle lessons must be a list")
    if verify_digest:
        expected = str(bundle_payload.get("digest_sha256", "") or "")
        actual = _bundle_digest(raw_lessons)
        if not expected or expected != actual:
            raise ValueError("Federation bundle digest mismatch")

    imm_lower = (_CORE_LOCKED_FILES_LOWER | {str(p).replace("\\", "/").lower() for p in surface.immutable_paths}) - {"agents.md"}
    scope = target_project.strip()
    accepted: list[dict[str, Any]] = []
    rejected_exec = 0
    rejected_leaks = 0
    scrubbed = 0
    for item in raw_lessons:
        if not isinstance(item, Mapping):
            continue
        comp_low = str(item.get("component", "") or "").replace("\\", "/").strip().lower()
        if is_executable_or_hook_entry(item) or comp_low in imm_lower:
            rejected_exec += 1
            continue
        raw_fields = {
            "cue": str(item.get("cue", "")),
            "lesson": str(item.get("lesson", "")),
            "evidence": str(item.get("evidence", "")),
        }
        if not leak_tripwire.is_clean_text(raw_fields, check_prompt_terms=True).clean:
            rejected_leaks += 1
            continue
        cue_clean, c1 = _scrub_text(raw_fields["cue"])
        lesson_clean, c2 = _scrub_text(raw_fields["lesson"])
        ev_clean, c3 = _scrub_text(raw_fields["evidence"])
        if c1 or c2 or c3:
            scrubbed += 1
        accepted.append({
            "entry_id": str(item.get("entry_id", "")),
            "domain": str(item.get("domain", "")),
            "verdict": str(item.get("verdict", "helped")),
            "component": str(item.get("component", "surface_guidance")),
            "cue": cue_clean,
            "lesson": lesson_clean,
            "evidence": ev_clean,
            "project_scope": scope,
            "verification_status": "unverified",
        })

    digest = _bundle_digest(accepted)
    return FederationBundle(
        bundle_id=str(bundle_payload.get("bundle_id") or ("fed-" + digest[:16])),
        lesson_count=len(accepted),
        executables_rejected=rejected_exec,
        digest_sha256=digest,
        lessons=tuple(accepted),
        quarantined_status="unverified",
        scrubbed_count=scrubbed,
        leaks_rejected=rejected_leaks,
    )
