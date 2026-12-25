# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Sanitized local bug draft generator and provenance-isolated failure grouping.

Reuses authoritative Hub modules directly:
- tools.report.bug_reporter.BugReporter
- tools.orchestration.qa_issues.redact_text
- tools.orchestration.qa_diagnosis.cluster_failures

Never publishes issues externally, never creates Jira tickets, and never
mutates original attempt provenance.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import re
import secrets
import time
from typing import Any, Literal, Mapping, Sequence

from desktop import qc_runs
from desktop.qc_store import ConflictError, QCStore, ValidationError, WorkScope
from tools.orchestration.qa_diagnosis import FailureSignal, cluster_failures
from tools.orchestration.qa_issues import redact_text
from tools.report.bug_reporter import BugReporter

__all__ = [
    "FindingDraft",
    "RetestLink",
    "sanitize_text",
    "review_evidence",
    "create_finding_draft",
    "list_findings",
    "preview_finding",
    "link_retest_resolution",
    "bind_retest_to_finding",
    "group_compatible_failures",
]

_WIN_USER_RE = re.compile(r"[A-Za-z]:\\Users\\[^\\\s]+(?:\\[^\s,;]+)*")
_POSIX_USER_RE = re.compile(r"/(?:Users|home)/[^/\s]+(?:/[^\s,;]+)*")
_SECRET_KV_RE = re.compile(
    r"(?i)\b(password|passwd|pwd|api[_-]?key|token|secret|authorization)\s*[:=]\s*([^\s,;]+)"
)
_KNOWN_TOKEN_RE = re.compile(r"\b(?:ghp_[A-Za-z0-9]{10,}|sk-[A-Za-z0-9_-]{10,}|eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)\b")
_BEARER_RE = re.compile(r"(?i)\bbearer\s+[^\s,;]+")


@dataclass(frozen=True)
class FindingDraft:
    draft_id: str
    project_id: str
    case_id: str
    case_revision: int
    attempt_id: str
    origin: Literal["manual", "vault", "browser", "hub"]
    status: Literal["draft", "retest_pending", "resolved"]
    linked_retest_id: str | None
    row_version: int
    title: str
    preview_markdown: str


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sanitize_text(text: str) -> str:
    """Redact credentials, tokens, bearer strings, and local user paths."""
    cleaned = redact_text(str(text or ""))
    cleaned = _BEARER_RE.sub("Bearer [REDACTED]", cleaned)
    cleaned = _KNOWN_TOKEN_RE.sub("[REDACTED_TOKEN]", cleaned)
    cleaned = _SECRET_KV_RE.sub(lambda m: f"{m.group(1)}=[REDACTED]", cleaned)
    cleaned = _WIN_USER_RE.sub("[REDACTED_PATH]", cleaned)
    cleaned = _POSIX_USER_RE.sub("[REDACTED_PATH]", cleaned)
    return cleaned


def review_evidence(scope: WorkScope, ref: qc_runs.EvidenceRef) -> tuple[str, ...]:
    """Return read-only origin-tagged evidence lines enforcing project isolation."""
    if scope.project_id != ref.scope.project_id:
        raise ValidationError("Evidence scope does not match active project")
    return (
        f"origin={ref.origin}",
        f"producer={ref.producer_id}",
        f"attempt={ref.attempt_id}",
        f"digest={ref.digest[:16]}",
        f"ref={sanitize_text(ref.access_ref)}",
    )


def _hydrate_finding(store: QCStore, row) -> FindingDraft:
    aad = f"{row['project_id']}:defect_drafts:{row['draft_id']}:body"
    body = store._open_json_str(aad, row["body_enc"])
    return FindingDraft(
        draft_id=row["draft_id"],
        project_id=row["project_id"],
        case_id=row["case_id"],
        case_revision=int(row["case_revision"]),
        attempt_id=row["attempt_id"],
        origin=row["origin"],
        status=row["status"],
        linked_retest_id=row["linked_retest_id"],
        row_version=int(row["row_version"]),
        title=row["title"],
        preview_markdown=body,
    )


def create_finding_draft(
    store: QCStore,
    project_id: str,
    run_id: str,
    attempt_id: str,
    *,
    request_id: str,
    include_private_title: bool = False,
) -> FindingDraft:
    """Create a sanitized local bug report draft from a manual run attempt."""
    cached = store.check_idempotency(request_id)
    if cached is not None:
        return preview_finding(store, project_id, cached["draft_id"])
    run = qc_runs.get_run(store, run_id)
    if run["project_id"] != project_id:
        raise ValidationError("Run does not belong to project")
    att = next((a for a in run["attempts"] if a["attempt_id"] == attempt_id), None)
    if att is None:
        raise ValidationError(f"Attempt not found: {attempt_id}")

    safe_title = sanitize_text(att["title"]) if include_private_title else f"Defect in {att['case_id']} (v{att['case_revision']})"
    steps_executed = [
        f"Step {s['ordinal']}: {sanitize_text(s['action'])} | Expected: {sanitize_text(s['expected'])} | Actual: {sanitize_text(s['actual'])} [{s['verdict']}]"
        for s in att["steps"]
    ]
    error_lines = [sanitize_text(att["reason"])] if att.get("reason") else []
    for s in att["steps"]:
        if s["verdict"] in ("failed", "blocked") and s.get("actual"):
            error_lines.append(sanitize_text(s["actual"]))
    error_msg = "\n".join(filter(None, error_lines)) or "Manual assertion failure"

    evidence_note = (
        "Attachments: " + ", ".join(sanitize_text(e["access_ref"]) for e in att["evidence"])
        if att["evidence"]
        else "Evidence status: missing evidence (no attachment recorded)"
    )
    build = att.get("build_id") or "unknown"
    env_label = f"Build {sanitize_text(build)} / {sanitize_text(run['environment'])}"
    report = BugReporter.generate_report(
        test_id=att["case_id"],
        test_title=safe_title,
        error_message=error_msg,
        stack_trace=evidence_note,
        screenshot_path=att["evidence"][0]["access_ref"] if att["evidence"] else None,
        steps_executed=steps_executed,
        environment=env_label,
        format_type="markdown",
    )
    full_preview = sanitize_text(
        f"{report}\n\n- Origin: manual\n- Run: {run['run_id']}\n- Attempt: {attempt_id}\n- Build: {build}\n- Environment: {run['environment']}\n- {evidence_note}\n- Local draft only (never auto-published).\n"
    )
    draft_id = "bug_" + secrets.token_hex(6)
    aad = f"{project_id}:defect_drafts:{draft_id}:body"
    now = _now_iso()
    conn = store._require_conn()
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(
            "INSERT INTO defect_drafts("
            "draft_id, project_id, case_id, case_revision, attempt_id, origin, title, body_enc, status, linked_retest_id, row_version, created_at, updated_at"
            ") VALUES (?, ?, ?, ?, ?, 'manual', ?, ?, 'draft', NULL, 1, ?, ?)",
            (draft_id, project_id, att["case_id"], int(att["case_revision"]), attempt_id,
             safe_title, store._seal_json_str(aad, full_preview), now, now),
        )
        store.record_idempotency(request_id, "create_finding_draft", {"draft_id": draft_id})
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    return preview_finding(store, project_id, draft_id)


def preview_finding(store: QCStore, project_id: str, draft_id: str) -> FindingDraft:
    row = store._require_conn().execute(
        "SELECT * FROM defect_drafts WHERE project_id = ? AND draft_id = ?",
        (project_id, draft_id),
    ).fetchone()
    if row is None:
        raise ValidationError(f"Finding draft not found: {draft_id}")
    return _hydrate_finding(store, row)


def list_findings(store: QCStore, project_id: str) -> list[dict[str, Any]]:
    rows = store._require_conn().execute(
        "SELECT * FROM defect_drafts WHERE project_id = ? ORDER BY updated_at DESC, draft_id DESC",
        (project_id,),
    ).fetchall()
    out = []
    for row in rows:
        f = _hydrate_finding(store, row)
        out.append({
            "draft_id": f.draft_id,
            "project_id": f.project_id,
            "case_id": f.case_id,
            "case_revision": f.case_revision,
            "attempt_id": f.attempt_id,
            "origin": f.origin,
            "status": f.status,
            "linked_retest_id": f.linked_retest_id,
            "row_version": f.row_version,
            "title": f.title,
            "preview_markdown": f.preview_markdown,
        })
    return out


def link_retest_resolution(
    store: QCStore,
    project_id: str,
    draft_id: str,
    retest_attempt_id: str,
    *,
    tester_confirmed: bool,
    expected_row_version: int,
) -> FindingDraft:
    """Resolve a defect draft only after a passing retest and human confirmation."""
    if not tester_confirmed:
        raise ValidationError("Human tester confirmation is required to resolve a defect draft")
    conn = store._require_conn()
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute(
            "SELECT * FROM defect_drafts WHERE project_id = ? AND draft_id = ?",
            (project_id, draft_id),
        ).fetchone()
        if row is None:
            raise ValidationError(f"Finding draft not found: {draft_id}")
        if int(row["row_version"]) != expected_row_version:
            raise ConflictError("Finding draft changed concurrently")
        rt = conn.execute(
            "SELECT result, project_id FROM attempts WHERE attempt_id = ?",
            (retest_attempt_id,),
        ).fetchone()
        if rt is None or rt["project_id"] != project_id:
            raise ValidationError("Retest attempt does not belong to project")
        if rt["result"] != "passed":
            raise ValidationError("Only a passing retest can resolve a finding draft")
        conn.execute(
            "UPDATE defect_drafts SET status='resolved', linked_retest_id=?, row_version=?, updated_at=? WHERE draft_id=?",
            (retest_attempt_id, int(row["row_version"]) + 1, _now_iso(), draft_id),
        )
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    return preview_finding(store, project_id, draft_id)


@dataclass(frozen=True)
class RetestLink:
    """Immutable binding between a local defect draft, failing attempt, and retest."""

    candidate_sha: str
    evidence_digest: str
    status: str
    unresolved: int
    draft_id: str
    original_attempt_id: str
    retest_attempt_id: str
    mode: str
    reason: str
    idempotent_replay: bool


def _retest_link_digest(
    candidate_sha: str,
    project_id: str,
    draft_id: str,
    original_attempt_id: str,
    retest_attempt_id: str,
    original_build_id: str,
    retest_build_id: str,
    evidence_digests: Sequence[str],
) -> str:
    raw = json.dumps(
        {
            "candidate_sha": candidate_sha,
            "project_id": project_id,
            "draft_id": draft_id,
            "original_attempt_id": original_attempt_id,
            "retest_attempt_id": retest_attempt_id,
            "original_build_id": original_build_id,
            "retest_build_id": retest_build_id,
            "evidence_digests": list(evidence_digests),
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def bind_retest_to_finding(
    store: QCStore,
    project_id: str,
    draft_id: str,
    retest_attempt_id: str,
    *,
    candidate_sha: str,
    tester_confirmed: bool,
    expected_row_version: int,
    diagnostic_rerun: bool = False,
) -> RetestLink:
    """Bind a verified newer-build retest or diagnostic rerun while keeping the original failure."""
    draft = preview_finding(store, project_id, draft_id)
    lineage = qc_runs.validate_retest_lineage(
        store,
        project_id,
        draft.attempt_id,
        retest_attempt_id,
        diagnostic_rerun=diagnostic_rerun,
    )
    ev_digest = _retest_link_digest(
        str(candidate_sha),
        project_id,
        draft_id,
        draft.attempt_id,
        retest_attempt_id,
        str(lineage["original_build_id"]),
        str(lineage["retest_build_id"]),
        lineage["evidence_digests"],
    )
    if draft.status == "resolved" and draft.linked_retest_id == retest_attempt_id:
        return RetestLink(
            candidate_sha=str(candidate_sha),
            evidence_digest=ev_digest,
            status="resolved",
            unresolved=0,
            draft_id=draft_id,
            original_attempt_id=draft.attempt_id,
            retest_attempt_id=retest_attempt_id,
            mode="verified_retest",
            reason="already_linked",
            idempotent_replay=True,
        )
    if diagnostic_rerun and lineage["valid"]:
        return RetestLink(
            candidate_sha=str(candidate_sha),
            evidence_digest=ev_digest,
            status="diagnostic_recorded",
            unresolved=1,
            draft_id=draft_id,
            original_attempt_id=draft.attempt_id,
            retest_attempt_id=retest_attempt_id,
            mode="diagnostic_rerun",
            reason="diagnostic_rerun_cannot_resolve",
            idempotent_replay=False,
        )
    if draft.status == "resolved":
        return RetestLink(
            candidate_sha=str(candidate_sha),
            evidence_digest=ev_digest,
            status="rejected",
            unresolved=0,
            draft_id=draft_id,
            original_attempt_id=draft.attempt_id,
            retest_attempt_id=retest_attempt_id,
            mode="none",
            reason="already_resolved_by_other_retest",
            idempotent_replay=False,
        )
    if not lineage["valid"] or not lineage["can_resolve"]:
        return RetestLink(
            candidate_sha=str(candidate_sha),
            evidence_digest=ev_digest,
            status="rejected",
            unresolved=1,
            draft_id=draft_id,
            original_attempt_id=draft.attempt_id,
            retest_attempt_id=retest_attempt_id,
            mode="none",
            reason=str(lineage["reason"]),
            idempotent_replay=False,
        )
    if not tester_confirmed:
        return RetestLink(
            candidate_sha=str(candidate_sha),
            evidence_digest=ev_digest,
            status="blocked",
            unresolved=1,
            draft_id=draft_id,
            original_attempt_id=draft.attempt_id,
            retest_attempt_id=retest_attempt_id,
            mode="verified_retest",
            reason="tester_confirmation_required",
            idempotent_replay=False,
        )
    link_retest_resolution(
        store,
        project_id,
        draft_id,
        retest_attempt_id,
        tester_confirmed=True,
        expected_row_version=expected_row_version,
    )
    return RetestLink(
        candidate_sha=str(candidate_sha),
        evidence_digest=ev_digest,
        status="resolved",
        unresolved=0,
        draft_id=draft_id,
        original_attempt_id=draft.attempt_id,
        retest_attempt_id=retest_attempt_id,
        mode="verified_retest",
        reason="linked",
        idempotent_replay=False,
    )


def group_compatible_failures(entries: Sequence[Mapping[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Group failures via qa_diagnosis.cluster_failures without ever merging origins."""
    by_origin: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        origin = str(entry.get("origin") or "manual")
        err_text = sanitize_text(str(entry.get("error") or "unknown"))
        sig = FailureSignal(
            case_id=str(entry.get("case_id") or "unknown"),
            family="assertion",
            frame_hash=hashlib.sha256(err_text.encode("utf-8")).hexdigest()[:12],
            env=str(entry.get("environment") or "local"),
            component=origin,
        )
        by_origin.setdefault(origin, []).append({"signal": sig, "build": str(entry.get("build_id") or "unknown")})

    grouped: dict[str, list[dict[str, Any]]] = {}
    for origin, items in by_origin.items():
        clusters = cluster_failures(items)
        grouped[origin] = [
            {
                "origin": origin,
                "cluster_id": c.cluster_id,
                "count": len(c.signals),
                "category": c.diagnosis.category,
                "case_ids": sorted({s.case_id for s in c.signals}),
            }
            for c in clusters
        ]
    return grouped


_SEND_GRANT_KEYS = frozenset({
    "purpose", "project_id", "destination", "account", "payload_digest", "expires_at_ms", "nonce",
})


@dataclass(frozen=True)
class SendPreview:
    """Immutable redacted preview bound to draft, destination, account, and expiry."""

    candidate_sha: str
    evidence_digest: str
    status: str
    payload_digest: str
    project_id: str
    draft_id: str
    destination: str
    account: str
    redacted_fields: tuple[str, ...]
    withheld_fields: tuple[str, ...]
    allowed_evidence: tuple[str, ...]
    expires_at_ms: int


def _send_payload_digest(
    *,
    project_id: str,
    draft_id: str,
    destination: str,
    account: str,
    candidate_sha: str,
    summary_text: str,
    allowed_evidence: Sequence[str],
    withheld_fields: Sequence[str],
) -> str:
    canonical = {
        "project_id": project_id,
        "draft_id": draft_id,
        "destination": destination,
        "account": account,
        "candidate_sha": candidate_sha,
        "summary_text": summary_text,
        "allowed_evidence": list(allowed_evidence),
        "withheld_fields": list(withheld_fields),
    }
    raw = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def build_send_preview(
    store: QCStore,
    project_id: str,
    draft_id: str,
    *,
    destination: str,
    account: str,
    candidate_sha: str = "",
    evidence_allowlist: Sequence[str] = (),
    ttl_ms: int = 300_000,
    now_ms: int | None = None,
) -> SendPreview:
    """Build an offline redacted destination-specific send preview with zero network activity."""
    dest = str(destination or "").strip()
    acct = str(account or "").strip()
    if not dest:
        raise ValidationError("destination is required")
    if not acct:
        raise ValidationError("account is required")
    draft = preview_finding(store, project_id, draft_id)
    redacted_fields: list[str] = []
    clean_title = sanitize_text(draft.title or "")
    if clean_title != (draft.title or "") or "[REDACTED]" in clean_title:
        redacted_fields.append("title")
    clean_md = sanitize_text(draft.preview_markdown or "")
    if clean_md != (draft.preview_markdown or "") or "[REDACTED]" in clean_md:
        redacted_fields.append("preview_markdown")
    allowed = tuple(dict.fromkeys(str(x).strip() for x in (evidence_allowlist or ()) if str(x).strip()))
    withheld = ("private_attachments",)
    ev_digest = hashlib.sha256("|".join(allowed).encode("utf-8")).hexdigest()
    payload_digest = _send_payload_digest(
        project_id=project_id,
        draft_id=draft_id,
        destination=dest,
        account=acct,
        candidate_sha=str(candidate_sha or ""),
        summary_text=f"{clean_title}\n{clean_md}",
        allowed_evidence=allowed,
        withheld_fields=withheld,
    )
    ts_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
    return SendPreview(
        candidate_sha=str(candidate_sha or ""),
        evidence_digest=ev_digest,
        status="preview_only",
        payload_digest=payload_digest,
        project_id=project_id,
        draft_id=draft_id,
        destination=dest,
        account=acct,
        redacted_fields=tuple(redacted_fields),
        withheld_fields=withheld,
        allowed_evidence=allowed,
        expires_at_ms=ts_ms + max(1, int(ttl_ms)),
    )


def queue_approved_send(
    store: QCStore,
    project_id: str,
    draft_id: str,
    preview_payload: Mapping[str, Any],
    grant: Any,
    *,
    now_ms: int | None = None,
) -> dict[str, Any]:
    """Queue only an approved, digest-matched, single-use-granted payload (offline, no secrets)."""
    if not isinstance(grant, Mapping) or set(grant.keys()) != _SEND_GRANT_KEYS:
        raise ValidationError("Invalid send grant structure")
    if not isinstance(preview_payload, Mapping):
        raise ValidationError("Invalid preview payload")
    expected_purpose = f"finding_send:{draft_id}"
    if grant.get("purpose") != expected_purpose:
        raise ValidationError("Send grant purpose mismatch")
    if grant.get("project_id") != project_id or preview_payload.get("project_id") != project_id:
        raise ValidationError("Send grant project mismatch")
    dest = str(preview_payload.get("destination") or "").strip()
    acct = str(preview_payload.get("account") or "").strip()
    if grant.get("destination") != dest or grant.get("account") != acct:
        raise ValidationError("Send preview mismatch")
    ts_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
    exp = grant.get("expires_at_ms")
    if type(exp) is not int or exp <= ts_ms:
        raise ValidationError("Send grant expired")
    nonce = str(grant.get("nonce") or "").strip()
    if not nonce:
        raise ValidationError("Send grant nonce required")
    if store.check_idempotency(f"send_grant:{nonce}") is not None:
        raise ValidationError("Send grant nonce already used (replay rejected)")
    fresh = build_send_preview(
        store,
        project_id,
        draft_id,
        destination=dest,
        account=acct,
        candidate_sha=str(preview_payload.get("candidate_sha") or ""),
        evidence_allowlist=tuple(preview_payload.get("allowed_evidence") or ()),
        now_ms=ts_ms,
    )
    if (
        preview_payload.get("payload_digest") != fresh.payload_digest
        or grant.get("payload_digest") != fresh.payload_digest
    ):
        raise ValidationError("Send payload digest mismatch")
    store.record_idempotency(f"send_grant:{nonce}", "send_grant", {"project_id": project_id, "draft_id": draft_id})
    queue_id = "fq_" + hashlib.sha256(f"{project_id}|{draft_id}|{fresh.payload_digest}|{ts_ms}".encode("utf-8")).hexdigest()[:20]
    receipt = {
        "queue_id": queue_id,
        "status": "queued",
        "project_id": project_id,
        "draft_id": draft_id,
        "destination": dest,
        "account": acct,
        "payload_digest": fresh.payload_digest,
        "withheld_fields": list(fresh.withheld_fields),
        "allowed_evidence": list(fresh.allowed_evidence),
    }
    store.record_idempotency(f"send_queue:{queue_id}", "finding_send_queue", receipt)
    return receipt
