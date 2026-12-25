# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Unified project-scoped adapter bridging Hub workflows to shared QA history."""
from __future__ import annotations

from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from typing import Any, Iterable

from tools.orchestration import qa_history, qa_platform
from tools.orchestration.qa_case import canonical_project_id

VALID_RIGHTS = frozenset({"read", "link", "ingest", "annotate", "execute"})
FORCED_FRESH_PURPOSES = frozenset({
    "red", "green", "mutation", "reproduce", "fix_verification", "policy_mandated",
})
REQUIRED_SCOPE_FIELDS = (
    "project",
    "revision",
    "worktree_digest",
    "env",
    "runner_version",
    "config_digest",
    "fixture_revision",
    "selection",
    "trust",
    "policy_digest",
)
_STORE_REL = ".synapse/runtime/qa"
_TRACE_REL = ".synapse/runtime/qa/trace_links.json"
_IGNORE_DIRS = frozenset({".git", ".synapse", ".venv", "venv", "node_modules", "__pycache__"})
_SAFE_CASE_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")


@dataclass(frozen=True)
class WorkflowEvidence:
    """Read-only workflow projection of one recorded QA case attempt."""

    run_id: str
    case_id: str
    attempt: int
    binding_digest: str
    producer: str
    trust: str
    complete: bool


@dataclass(frozen=True)
class TraceLink:
    """Reviewed bidirectional link between a manual case, requirement and automation case_id."""

    project: str
    manual_case_id: str
    case_id: str
    requirement_id: str
    revision: str


@dataclass(frozen=True)
class ReuseDecision:
    """Deterministic explanation of whether prior QA evidence may be reused."""

    reusable: bool
    reason: str
    run_id: str
    binding_digest: str
    gaps: tuple[str, ...]


@dataclass(frozen=True)
class WorkflowPrincipal:
    """Caller identity carrying explicit rights for read, link, ingest, annotate or execute."""

    workflow: str
    rights: frozenset[str]


def get_runner_invocations() -> int:
    """Return adapter-initiated runner launches (always zero by design)."""
    return 0


def check_right(principal: WorkflowPrincipal, required: str) -> None:
    """Enforce fail-closed operation authorization at the adapter boundary."""
    if not isinstance(principal, WorkflowPrincipal) or required not in principal.rights:
        name = getattr(principal, "workflow", "unknown")
        raise PermissionError(f"Workflow '{name}' lacks required QA right '{required}'")


def compute_binding_digest(scope: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 digest over a normalized scope binding."""
    normalized = {
        key: sorted(str(x) for x in scope[key]) if isinstance(scope.get(key), (list, tuple, set)) else scope.get(key)
        for key in REQUIRED_SCOPE_FIELDS
    }
    raw = json.dumps(normalized, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]


def _hash_non_ignored_tree(resolved: Path) -> str:
    hasher = hashlib.sha256()
    for base, dirs, files in os.walk(resolved):
        dirs[:] = sorted(d for d in dirs if d not in _IGNORE_DIRS)
        for fname in sorted(files):
            fpath = Path(base) / fname
            if fpath.is_symlink() or not fpath.is_file():
                continue
            rel = fpath.relative_to(resolved).as_posix()
            hasher.update(rel.encode("utf-8"))
            hasher.update(b"\0")
            hasher.update(hashlib.sha256(fpath.read_bytes()).digest())
    return hasher.hexdigest()[:24]


def compute_worktree_digest(root: Path) -> str:
    """Digest repository HEAD plus uncommitted working-tree state without writing files."""
    resolved = Path(root).resolve()
    hasher = hashlib.sha256()
    try:
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=resolved, capture_output=True, text=True, timeout=5, check=False,
        )
        status = subprocess.run(
            ["git", "status", "--porcelain"], cwd=resolved, capture_output=True, text=True, timeout=5, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return _hash_non_ignored_tree(resolved)
    if head.returncode != 0 or status.returncode != 0:
        return _hash_non_ignored_tree(resolved)
    hasher.update(head.stdout.strip().encode("utf-8"))
    hasher.update(b"\n")
    hasher.update(status.stdout.encode("utf-8"))
    for line in sorted(status.stdout.splitlines()):
        rel = line[3:].strip()
        if not rel or rel.startswith(".synapse"):
            continue
        target = resolved / rel
        if target.is_file() and not target.is_symlink():
            hasher.update(rel.encode("utf-8"))
            hasher.update(hashlib.sha256(target.read_bytes()).digest())
    return hasher.hexdigest()[:24]


def _summary_from_results(results: list[dict[str, Any]]) -> tuple[str, dict[str, int]]:
    counts = {"passed": 0, "failed": 0, "skipped": 0}
    states: set[str] = set()
    for row in results:
        for case in row.get("cases") or []:
            st = case.get("status")
            if st in counts:
                counts[st] += 1
        states.add(str(row.get("status") or "blocked"))
    overall = "failed" if "failed" in states else "blocked" if "blocked" in states else "passed"
    return overall, counts


def _check_existing_report_match(target: Path, raw: bytes, payload_digest: str, run_id: str) -> bool:
    if not target.is_file():
        return False
    existing_raw = target.read_bytes()
    if existing_raw == raw:
        return True
    existing = json.loads(existing_raw)
    if existing.get("payload_digest") == payload_digest:
        return True
    raise ValueError(f"Conflicting replay payload for run {run_id}")


def ingest_workflow_evidence(
    root: Path,
    *,
    principal: WorkflowPrincipal,
    project: str,
    env: str,
    revision: str,
    producer: str,
    trust: str,
    phase: str,
    purpose: str,
    receipt_ref: str,
    results: list[dict[str, Any]],
    started_ns: int | None = None,
    started_utc: str | None = None,
    binding_scope: dict[str, Any] | None = None,
    exclude_from_product_stats: bool = False,
) -> dict[str, Any]:
    """Idempotently ingest normalized results into immutable schema 2 + shared SQLite index."""
    check_right(principal, "ingest")
    resolved = Path(root).resolve()
    local_project = canonical_project_id(resolved)
    if project != local_project:
        raise ValueError(f"Foreign project rejected: expected '{local_project}', got '{project}'")
    if trust == "trusted_ci" and producer != "ci":
        raise ValueError("Local producer cannot claim trusted_ci provenance")
    if not results:
        raise ValueError("Cannot ingest empty QA results")

    eff_started = int(started_ns if started_ns is not None else time.time_ns())
    eff_utc = started_utc or datetime.fromtimestamp(eff_started / 1e9, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    binding_digest = compute_binding_digest(binding_scope) if binding_scope else ""
    status, counts = _summary_from_results(results)
    report: dict[str, Any] = {
        "schema": 2,
        "project": project,
        "started_ns": eff_started,
        "started_utc": eff_utc,
        "env": env,
        "revision": revision,
        "producer": producer,
        "trust": trust,
        "phase": phase,
        "purpose": purpose,
        "receipt_ref": receipt_ref,
        "binding_digest": binding_digest,
        "exclude_from_product_stats": bool(exclude_from_product_stats),
        "status": status,
        "counts": counts,
        "results": results,
    }
    digest_body = json.dumps(report, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    payload_digest = hashlib.sha256(digest_body).hexdigest()
    report["payload_digest"] = payload_digest
    raw = json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8")
    sha256 = hashlib.sha256(raw).hexdigest()
    run_id = f"{eff_started}-{sha256[:20]}"

    store_dir = resolved / _STORE_REL
    store_dir.mkdir(parents=True, exist_ok=True)
    # Detect conflicting payload sharing the same started_ns timestamp
    for existing_path in store_dir.glob(f"{eff_started}-*.json"):
        if existing_path.stem != run_id:
            raise ValueError(f"Conflicting replay payload for timestamp {eff_started}")

    target = store_dir / f"{run_id}.json"
    duplicate = _check_existing_report_match(target, raw, payload_digest, run_id)
    if not duplicate:
        with tempfile.TemporaryDirectory(dir=store_dir) as staging:
            pending = Path(staging) / "report"
            pending.write_bytes(raw)
            os.replace(pending, target)
    qa_history.record_run(resolved, report, run_id, sha256)
    return {
        "run_id": run_id,
        "payload_digest": payload_digest,
        "binding_digest": binding_digest,
        "status": status,
        "duplicate": duplicate,
        "runner_invocations": 0,
    }


def read_workflow_evidence(
    root: Path,
    *,
    principal: WorkflowPrincipal,
    case_id: str | None = None,
    env: str | None = None,
    revision: str | None = None,
    trust: str | None = None,
    include_excluded: bool = False,
) -> list[WorkflowEvidence]:
    """Read scoped normalized attempt projections without creating files or running tests."""
    check_right(principal, "read")
    resolved = Path(root).resolve()
    runs_by_id = {r["run_id"]: r for r in qa_history.list_runs(resolved, limit=1000, include_excluded=include_excluded)}
    rows = qa_history.load_attempts(
        resolved, case_id=case_id, env=env, revision=revision, trust=trust, include_excluded=include_excluded,
    )
    out: list[WorkflowEvidence] = []
    for row in rows:
        meta = runs_by_id.get(row["run_id"], {})
        out.append(WorkflowEvidence(
            run_id=str(row["run_id"]),
            case_id=str(row["case_id"]),
            attempt=int(row["attempt"]),
            binding_digest=str(meta.get("binding_digest") or ""),
            producer=str(row.get("producer") or meta.get("producer") or "local"),
            trust=str(row.get("trust") or meta.get("trust") or "local"),
            complete=bool(meta.get("complete", False)),
        ))
    return out


def evaluate_reuse(
    root: Path,
    *,
    principal: WorkflowPrincipal,
    expected_scope: dict[str, Any],
    purpose: str,
    max_age_sec: int | None = None,
    now_ns: int | None = None,
) -> ReuseDecision:
    """Decide whether prior evidence satisfies an exact-scope reuse request."""
    check_right(principal, "read")
    if purpose in FORCED_FRESH_PURPOSES:
        return ReuseDecision(False, "fresh_execution_required", "", "", (purpose,))
    missing = tuple(field for field in REQUIRED_SCOPE_FIELDS if not expected_scope.get(field))
    if missing:
        return ReuseDecision(False, "missing_scope", "", "", missing)
    resolved = Path(root).resolve()
    local_project = canonical_project_id(resolved)
    if expected_scope["project"] != local_project:
        return ReuseDecision(False, "foreign_project", "", "", ("project",))
    expected_digest = compute_binding_digest(expected_scope)
    runs = qa_history.list_runs(resolved, limit=100, env=str(expected_scope["env"]), include_excluded=False)
    matching = [r for r in runs if r.get("binding_digest") == expected_digest]
    if not matching:
        return ReuseDecision(False, "binding_mismatch", "", expected_digest, ("binding_digest",))
    latest = matching[0]
    if not latest.get("complete"):
        return ReuseDecision(False, "incomplete_evidence", str(latest["run_id"]), expected_digest, ("complete",))
    if max_age_sec is not None:
        current_ns = int(now_ns if now_ns is not None else time.time_ns())
        age_sec = (current_ns - int(latest["started_ns"])) / 1e9
        if age_sec > max_age_sec:
            return ReuseDecision(False, "evidence_expired", str(latest["run_id"]), expected_digest, ("freshness",))
    if latest.get("status") == "failed":
        if purpose == "diagnosis":
            return ReuseDecision(True, "diagnosis_evidence_matched", str(latest["run_id"]), expected_digest, ())
        return ReuseDecision(False, "prior_failure_cannot_certify", str(latest["run_id"]), expected_digest, ("status",))
    return ReuseDecision(True, "exact_scope_match", str(latest["run_id"]), expected_digest, ())


def annotate_workflow_feedback(
    root: Path,
    *,
    principal: WorkflowPrincipal,
    run_id: str,
    test_path: str,
    label: str,
    confirmed: bool = False,
    case_id: str | None = None,
) -> dict[str, Any]:
    """Append confirmed reviewer feedback via qa_platform without changing original verdicts."""
    check_right(principal, "annotate")
    if confirmed is not True:
        raise ValueError("Feedback must be explicitly confirmed before persistence")
    return qa_platform.feedback(Path(root).resolve(), run_id, test_path, label, case_id=case_id)


def _validate_trace_link(link: TraceLink, local_project: str) -> dict[str, str]:
    if link.project != local_project:
        raise ValueError(f"Foreign project rejected in trace link: '{link.project}'")
    if not _SAFE_CASE_ID_RE.fullmatch(link.case_id):
        raise ValueError(f"Invalid opaque automation case_id: '{link.case_id}'")
    if not link.manual_case_id.strip() or not link.requirement_id.strip() or not link.revision.strip():
        raise ValueError("Trace link requires manual_case_id, requirement_id and revision")
    return asdict(link)


def save_trace_links(
    root: Path,
    *,
    principal: WorkflowPrincipal,
    links: Iterable[TraceLink],
    approved: bool = False,
) -> dict[str, Any]:
    """Persist approved bidirectional trace links to JSON and the shared SQLite index."""
    check_right(principal, "link")
    if approved is not True:
        raise ValueError("Trace links must be explicitly approved before persistence")
    resolved = Path(root).resolve()
    local_project = canonical_project_id(resolved)
    validated = [_validate_trace_link(link, local_project) for link in links]
    if not validated:
        return {"inserted": 0, "total": 0}

    trace_path = resolved / _TRACE_REL
    existing: list[dict[str, str]] = []
    if trace_path.is_file() and not trace_path.is_symlink():
        raw_existing = json.loads(trace_path.read_text(encoding="utf-8"))
        if isinstance(raw_existing, list):
            existing = raw_existing
    known = {
        (row["project"], row["manual_case_id"], row["case_id"], row["requirement_id"])
        for row in existing
    }
    inserted = 0
    for row in validated:
        key = (row["project"], row["manual_case_id"], row["case_id"], row["requirement_id"])
        if key in known:
            continue
        existing.append(row)
        known.add(key)
        inserted += 1

    trace_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=trace_path.parent) as staging:
        pending = Path(staging) / "trace_links.json"
        pending.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(pending, trace_path)

    db_path = qa_history.index_path(resolved)
    with closing(qa_history._connect(db_path)) as db, db:
        qa_history.init_db(db, local_project)
        qa_history.store_trace_links_db(db, validated)
    return {"inserted": inserted, "total": len(existing)}


def lookup_trace_links(
    root: Path,
    *,
    principal: WorkflowPrincipal,
    project: str | None = None,
    manual_case_id: str | None = None,
    case_id: str | None = None,
    requirement_id: str | None = None,
) -> list[TraceLink]:
    """Read approved trace links bidirectionally without writing files."""
    check_right(principal, "read")
    resolved = Path(root).resolve()
    db_path = qa_history.index_path(resolved)
    if db_path.is_file():
        with closing(qa_history._connect(db_path)) as db:
            rows = qa_history.query_trace_links_db(
                db,
                project=project,
                manual_case_id=manual_case_id,
                case_id=case_id,
                requirement_id=requirement_id,
            )
            return [TraceLink(**row) for row in rows]
    trace_path = resolved / _TRACE_REL
    if not trace_path.is_file() or trace_path.is_symlink():
        return []
    raw = json.loads(trace_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        return []
    out: list[TraceLink] = []
    for row in raw:
        if project is not None and row.get("project") != project:
            continue
        if manual_case_id is not None and row.get("manual_case_id") != manual_case_id:
            continue
        if case_id is not None and row.get("case_id") != case_id:
            continue
        if requirement_id is not None and row.get("requirement_id") != requirement_id:
            continue
        out.append(TraceLink(**row))
    return out


@dataclass(frozen=True)
class StageIntent:
    """Durable pre-dispatch intent record binding stage execution to worktree and grant."""

    cycle_id: str
    stage: str
    intent_id: str
    worktree_digest: str
    grant_digest: str
    output_digest: str = ""
    status: str = "pending"


def reconcile_stage_intent(
    root: Path,
    intent: StageIntent,
    *,
    principal: WorkflowPrincipal,
    expected_worktree_digest: str,
    expected_grant_digest: str,
    observed_effect_digest: str = "",
) -> dict[str, Any]:
    """Check execute right, drift, and uncertain effects before permitting any stage replay."""
    check_right(principal, "execute")
    if intent.grant_digest != expected_grant_digest:
        return {"action": "blocked_grant_drift", "replay_allowed": False, "output_digest": ""}
    live_wt = compute_worktree_digest(Path(root).resolve())
    if live_wt != expected_worktree_digest or intent.worktree_digest != expected_worktree_digest:
        return {"action": "blocked_worktree_drift", "replay_allowed": False, "output_digest": ""}
    if intent.status == "committed":
        return {"action": "skip_committed", "replay_allowed": False, "output_digest": intent.output_digest}
    if intent.status in ("dispatched", "uncertain"):
        if observed_effect_digest:
            return {"action": "commit_observed", "replay_allowed": False, "output_digest": observed_effect_digest}
        return {"action": "hold_uncertain", "replay_allowed": False, "output_digest": ""}
    return {"action": "dispatch", "replay_allowed": True, "output_digest": ""}


def compute_support_surface_binding(
    candidate_sha: str,
    required_capabilities: Iterable[str],
    optional_capabilities: Iterable[str],
    platforms: Iterable[str],
) -> str:
    """Compute canonical SHA-256 digest binding frozen v10.0.0 support surface to one candidate."""
    payload = {
        "candidate_sha": str(candidate_sha or "").strip(),
        "required_capabilities": sorted({str(x).strip() for x in required_capabilities if str(x).strip()}),
        "optional_capabilities": sorted({str(x).strip() for x in optional_capabilities if str(x).strip()}),
        "platforms": sorted({str(x).strip() for x in platforms if str(x).strip()}),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()
