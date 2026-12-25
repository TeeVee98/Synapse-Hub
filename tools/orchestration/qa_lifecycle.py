# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Authenticated Jira lifecycle synchronization, echo suppression and fix-bound retests."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import quote

from tools.orchestration.qa_execution import confined
from tools.orchestration.qa_issues import DefectIssueStore, JiraDefectAdapter
from tools.orchestration.qa_merge import RunBundle
from tools.orchestration.qa_sync import ReplicaState, check_replica_for_tracker_mutation
from tools.orchestration.qa_view import QualityView

_DEFECTS_REL = ".synapse/runtime/qa/defects"
_RETESTS_FILE = "retests.jsonl"
_LC_STATE_FILE = "lifecycle_state.json"
_HEX_SHA_RE = re.compile(r"^[a-fA-F0-9]{7,64}$")


@dataclass(frozen=True)
class RetestReceipt:
    """Immutable receipt binding one Jira issue transition to a fix SHA and run."""

    issue_key: str
    fix_sha: str
    run_id: str
    outcome: str
    project: str = ""
    fingerprint: str = ""
    transition_applied: str = ""
    blocked_reasons: tuple[str, ...] = ()
    impacted_cases: tuple[str, ...] = ()
    passed_cases: int = 0
    failed_cases: int = 0
    missing_cases: int = 0
    recorded_utc: str = ""


@dataclass(frozen=True)
class LifecyclePolicy:
    """Tenant-configurable workflow transition mapping and closure policy."""

    project: str
    jira_project_key: str
    create_state: str = "Open"
    ready_for_qa_states: tuple[str, ...] = ("Ready for QA",)
    verified_transition: str = "Verified"
    reopened_transition: str = "Reopened"
    min_confidence: float = 0.65
    require_fresh_view: bool = True
    require_complete_retest: bool = True
    poll_limit: int = 50


@dataclass(frozen=True)
class LifecycleEvent:
    """Authenticated inbound Jira workflow state transition event."""

    event_id: str
    project: str
    issue_key: str
    to_state: str
    from_state: str = ""
    fix_sha: str = ""
    event_seq: int = 0
    recorded_utc: str = ""
    echo_token: str = ""
    manual_override: bool = False
    signature: str = ""


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _atomic_write_json(path: Path, data: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        pending = Path(tmp) / "pending"
        pending.write_bytes(raw)
        os.replace(pending, path)


def _append_jsonl_lf(path: Path, entry: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"
    with path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(line)


def _read_state(root: Path) -> dict[str, Any]:
    path = Path(root).resolve() / _DEFECTS_REL / _LC_STATE_FILE
    if not path.is_file():
        return {"seen_events": [], "issue_seq": {}, "last_echo_tokens": {}, "manual_overrides": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return {"seen_events": [], "issue_seq": {}, "last_echo_tokens": {}, "manual_overrides": {}}
    return {
        "seen_events": list(data.get("seen_events", ())),
        "issue_seq": dict(data.get("issue_seq", {})),
        "last_echo_tokens": dict(data.get("last_echo_tokens", {})),
        "manual_overrides": dict(data.get("manual_overrides", {})),
    }


def _save_state(root: Path, state: Mapping[str, Any]) -> None:
    folder = confined(Path(root).resolve(), _DEFECTS_REL)
    _atomic_write_json(folder / _LC_STATE_FILE, state)


def _count_retests(root: Path) -> int:
    path = Path(root).resolve() / _DEFECTS_REL / _RETESTS_FILE
    if not path.is_file():
        return 0
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def sign_lifecycle_event(secret: bytes, payload: Mapping[str, Any]) -> str:
    """Compute canonical HMAC-SHA256 signature for an inbound lifecycle event."""
    if not isinstance(secret, bytes) or len(secret) < 16:
        raise ValueError("Webhook secret must be at least 16 bytes")
    canonical = {
        "event_id": str(payload.get("event_id", "")),
        "project": str(payload.get("project", "")),
        "issue_key": str(payload.get("issue_key", "")),
        "to_state": str(payload.get("to_state", "")),
        "fix_sha": str(payload.get("fix_sha", "")),
        "event_seq": int(payload.get("event_seq", 0)),
        "echo_token": str(payload.get("echo_token", "")),
        "manual_override": bool(payload.get("manual_override", False)),
    }
    raw = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hmac.new(secret, raw, hashlib.sha256).hexdigest()


def verify_lifecycle_event(secret: bytes, event: LifecycleEvent) -> None:
    """Fail closed when webhook signature is missing or does not match HMAC-SHA256."""
    if not event.signature:
        raise PermissionError("Missing lifecycle event signature")
    expected = sign_lifecycle_event(secret, asdict(event))
    if not hmac.compare_digest(expected, str(event.signature)):
        raise PermissionError("Invalid lifecycle event signature")


def _extract_outcomes(
    impacted_cases: Sequence[str],
    bundle: RunBundle | None,
    case_outcomes: Mapping[str, str] | None,
) -> tuple[int, int, int]:
    latest: dict[str, str] = {}
    if case_outcomes is not None:
        for cid, out in case_outcomes.items():
            latest[str(cid)] = str(out).lower()
    if bundle is not None:
        for _path, case_id, _param, _attempt, outcome in bundle.attempts:
            latest[str(case_id)] = str(outcome).lower()
    passed = failed = missing = 0
    for cid in impacted_cases:
        outcome_val = latest.get(str(cid))
        if outcome_val is None:
            missing += 1
        elif outcome_val == "passed":
            passed += 1
        elif outcome_val in ("failed", "blocked"):
            failed += 1
        else:
            missing += 1
    if bundle is not None and bundle.missing > 0:
        missing += bundle.missing
    return passed, failed, missing


def _check_closure_blocks(
    policy: LifecyclePolicy,
    *,
    fix_sha: str,
    run_revision: str,
    confidence: float,
    unresolved_conflicts: int,
    quality_view: QualityView | None,
    missing_cases: int,
) -> list[str]:
    reasons: list[str] = []
    if not fix_sha or not _HEX_SHA_RE.fullmatch(fix_sha):
        reasons.append("missing_or_invalid_fix_sha")
    elif not run_revision or run_revision.lower() != fix_sha.lower():
        reasons.append("fix_sha_revision_mismatch")
    if confidence < policy.min_confidence:
        reasons.append("low_confidence")
    if unresolved_conflicts > 0:
        reasons.append("unresolved_conflicts")
    if policy.require_complete_retest and missing_cases > 0:
        reasons.append("partial_retest")
    if policy.require_fresh_view and quality_view is not None:
        if quality_view.stale:
            reasons.append("stale_quality_view")
        if quality_view.incomplete > 0:
            reasons.append("incomplete_quality_view")
        if quality_view.project and quality_view.project != policy.project:
            reasons.append("cross_project_quality_view")
    return reasons


def _apply_and_verify_transition(
    root: Path,
    adapter: JiraDefectAdapter,
    issue_key: str,
    target_transition: str,
) -> str:
    applied = adapter.transition_issue(issue_key, target_transition)
    remote = adapter.get_issue(issue_key)
    remote_state = str((remote.get("fields") or {}).get("status", {}).get("name", ""))
    if remote_state and remote_state.strip().lower() != applied.strip().lower():
        raise RuntimeError(f"Jira read-back mismatch for '{issue_key}': expected '{applied}', got '{remote_state}'")
    echo_token = hashlib.sha256(f"{issue_key}:{applied}:{_utc_now()}".encode("utf-8")).hexdigest()[:16]
    state = _read_state(root)
    state["last_echo_tokens"][issue_key] = echo_token
    _save_state(root, state)
    return applied


def evaluate_retest_and_transition(
    root: Path,
    adapter: JiraDefectAdapter,
    policy: LifecyclePolicy,
    *,
    issue_key: str,
    fingerprint: str,
    fix_sha: str,
    run_id: str,
    run_revision: str,
    impacted_cases: Sequence[str],
    bundle: RunBundle | None = None,
    case_outcomes: Mapping[str, str] | None = None,
    quality_view: QualityView | None = None,
    confidence: float = 1.0,
    unresolved_conflicts: int = 0,
) -> RetestReceipt:
    """Evaluate a fix-bound retest and apply Verified, Reopened or blocked_for_review."""
    passed, failed, missing = _extract_outcomes(impacted_cases, bundle, case_outcomes)
    blocks = _check_closure_blocks(
        policy,
        fix_sha=fix_sha,
        run_revision=run_revision,
        confidence=confidence,
        unresolved_conflicts=unresolved_conflicts,
        quality_view=quality_view,
        missing_cases=missing,
    )
    state = _read_state(root)
    if issue_key in state["manual_overrides"]:
        blocks.append("manual_override_active")
    transition_applied = ""
    if blocks:
        outcome = "blocked_for_review"
    elif failed > 0:
        outcome = "reopened"
        transition_applied = _apply_and_verify_transition(root, adapter, issue_key, policy.reopened_transition)
    elif passed == 0:
        outcome = "blocked_for_review"
        blocks = ["no_impacted_passes"]
    else:
        outcome = "verified"
        transition_applied = _apply_and_verify_transition(root, adapter, issue_key, policy.verified_transition)

    receipt = RetestReceipt(
        issue_key=issue_key,
        fix_sha=fix_sha,
        run_id=run_id,
        outcome=outcome,
        project=policy.project,
        fingerprint=fingerprint,
        transition_applied=transition_applied,
        blocked_reasons=tuple(blocks),
        impacted_cases=tuple(str(c) for c in impacted_cases),
        passed_cases=passed,
        failed_cases=failed,
        missing_cases=missing,
        recorded_utc=_utc_now(),
    )
    folder = confined(Path(root).resolve(), _DEFECTS_REL)
    _append_jsonl_lf(folder / _RETESTS_FILE, asdict(receipt))
    return receipt


def process_lifecycle_event(
    root: Path,
    adapter: JiraDefectAdapter,
    policy: LifecyclePolicy,
    event: LifecycleEvent,
    *,
    webhook_secret: bytes | None = None,
    retest_runner: Callable[[str, str], Any] | None = None,
) -> dict[str, Any]:
    """Process one authenticated inbound lifecycle event with echo, dedup and ordering guards."""
    if webhook_secret is not None:
        verify_lifecycle_event(webhook_secret, event)
    if event.project != policy.project:
        raise ValueError(f"Cross-project lifecycle event '{event.project}' rejected for '{policy.project}'")
    state = _read_state(root)
    last_echo = str(state["last_echo_tokens"].get(event.issue_key, ""))
    if event.echo_token and last_echo and hmac.compare_digest(event.echo_token, last_echo):
        return {"action": "suppressed_echo", "event_id": event.event_id, "issue_key": event.issue_key}
    if event.event_id in state["seen_events"]:
        return {"action": "duplicate", "event_id": event.event_id, "issue_key": event.issue_key}
    prev_seq = int(state["issue_seq"].get(event.issue_key, -1))
    if type(event.event_seq) is not int or event.event_seq < 0:
        raise ValueError("event_seq must be a non-negative integer")
    if event.event_seq <= prev_seq:
        return {"action": "out_of_order_ignored", "event_id": event.event_id, "issue_key": event.issue_key}

    state["seen_events"].append(event.event_id)
    state["issue_seq"][event.issue_key] = event.event_seq
    if event.manual_override:
        state["manual_overrides"][event.issue_key] = event.to_state
        _save_state(root, state)
        return {"action": "manual_override_recorded", "event_id": event.event_id, "issue_key": event.issue_key}
    _save_state(root, state)
    if event.issue_key in state["manual_overrides"]:
        return {"action": "manual_override_preserved", "event_id": event.event_id, "issue_key": event.issue_key}

    ready_states = {s.strip().lower() for s in policy.ready_for_qa_states}
    if event.to_state.strip().lower() in ready_states and event.fix_sha:
        if retest_runner is not None:
            retest_runner(event.issue_key, event.fix_sha)
        return {"action": "retest_triggered", "event_id": event.event_id, "issue_key": event.issue_key, "fix_sha": event.fix_sha}
    return {"action": "observed", "event_id": event.event_id, "issue_key": event.issue_key, "to_state": event.to_state}


_MANUAL_OVERRIDE_STATES = frozenset({"won't fix", "wont fix", "duplicate", "invalid"})


def poll_jira_lifecycle_events(
    root: Path,
    adapter: JiraDefectAdapter,
    policy: LifecyclePolicy,
    *,
    poll_limit: int = 50,
) -> list[LifecycleEvent]:
    """Poll Jira issues for workflow state updates and project deterministic lifecycle events."""
    jql = quote(f'project = "{policy.jira_project_key}" ORDER BY updated DESC')
    res = adapter.client.request(
        f"/rest/api/2/search?jql={jql}&maxResults={int(poll_limit)}&fields=status,updated,labels,summary",
        method="GET",
    )
    issues = res.get("issues") or []
    state = _read_state(root)
    seq_cursor = {str(k): int(v) for k, v in state["issue_seq"].items()}
    events: list[LifecycleEvent] = []
    for raw in issues:
        if not isinstance(raw, Mapping):
            continue
        issue_key = str(raw.get("key") or "").strip()
        if not issue_key:
            continue
        raw_fields = raw.get("fields")
        fields: Mapping[str, Any] = raw_fields if isinstance(raw_fields, Mapping) else {}
        raw_status = fields.get("status")
        status_obj: Mapping[str, Any] = raw_status if isinstance(raw_status, Mapping) else {}
        status_name = str(status_obj.get("name") or "").strip()
        updated = str(fields.get("updated") or "").strip()
        labels = [str(lb) for lb in (fields.get("labels") or ())]
        fix_sha = str(fields.get("fix_sha") or "").strip()
        if not fix_sha:
            for lb in labels:
                if lb.lower().startswith("fix-sha:"):
                    fix_sha = lb.split(":", 1)[1].strip()
                    break
        manual_override = (
            bool(fields.get("manual_override"))
            or ("manual-override" in {lb.lower() for lb in labels})
            or (status_name.lower() in _MANUAL_OVERRIDE_STATES)
        )
        seed = f"{policy.project}|{issue_key}|{status_name}|{updated}|{fix_sha}|{int(manual_override)}"
        event_id = "jira-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:20]
        next_seq = max(seq_cursor.get(issue_key, -1) + 1, 1)
        seq_cursor[issue_key] = next_seq
        events.append(LifecycleEvent(
            event_id=event_id,
            project=policy.project,
            issue_key=issue_key,
            to_state=status_name,
            fix_sha=fix_sha,
            event_seq=next_seq,
            recorded_utc=updated or _utc_now(),
            manual_override=manual_override,
        ))
    return events


def parse_hook_event(raw_payload: Mapping[str, Any], default_project: str) -> LifecycleEvent:
    """Validate and construct a LifecycleEvent from an inbound webhook JSON payload."""
    event_id = str(raw_payload.get("event_id") or "").strip()
    issue_key = str(raw_payload.get("issue_key") or "").strip()
    to_state = str(raw_payload.get("to_state") or "").strip()
    if not event_id or not issue_key or not to_state:
        raise ValueError("Webhook payload requires event_id, issue_key, and to_state")
    raw_seq = raw_payload.get("event_seq", 0)
    if type(raw_seq) is not int or raw_seq < 0:
        raise ValueError("event_seq must be a non-negative integer")
    return LifecycleEvent(
        event_id=event_id,
        project=str(raw_payload.get("project") or default_project).strip(),
        issue_key=issue_key,
        to_state=to_state,
        from_state=str(raw_payload.get("from_state") or "").strip(),
        fix_sha=str(raw_payload.get("fix_sha") or "").strip(),
        event_seq=raw_seq,
        recorded_utc=str(raw_payload.get("recorded_utc") or "").strip(),
        echo_token=str(raw_payload.get("echo_token") or "").strip(),
        manual_override=bool(raw_payload.get("manual_override", False)),
        signature=str(raw_payload.get("signature") or "").strip(),
    )


_GITLAB_KNOWN_STATES = frozenset({"opened", "closed", "locked"})


def parse_gitlab_hook_event(
    raw_payload: Mapping[str, Any],
    *,
    instance_host: str,
    default_project: str,
    webhook_token: str = "",
    expected_token: str = "",
    webhook_secret: bytes | None = None,
) -> LifecycleEvent:
    """Validate and normalize a GitLab issue hook event preserving instance and project scope."""
    host = str(instance_host or "").strip().lower()
    if not host:
        raise ValueError("instance_host is required")
    if expected_token and not hmac.compare_digest(str(webhook_token or ""), str(expected_token)):
        raise PermissionError("Invalid GitLab webhook token")
    if str(raw_payload.get("object_kind") or "").strip().lower() != "issue":
        raise ValueError("GitLab hook requires object_kind='issue'")
    project_obj = raw_payload.get("project")
    proj_path = str((project_obj or {}).get("path_with_namespace") or "").strip().strip("/") if isinstance(project_obj, Mapping) else ""
    attrs = raw_payload.get("object_attributes")
    if not proj_path or not isinstance(attrs, Mapping):
        raise ValueError("GitLab hook missing project.path_with_namespace or object_attributes")
    iid = attrs.get("iid")
    if type(iid) is not int or iid < 1:
        raise ValueError("GitLab hook requires positive integer iid")
    raw_state = str(attrs.get("state") or "").strip().lower()
    norm_state = raw_state if raw_state in _GITLAB_KNOWN_STATES else "unknown_state"
    updated = str(attrs.get("updated_at") or "").strip()
    raw_id = attrs.get("id") or iid
    raw_seq = attrs.get("event_seq")
    seq = raw_seq if type(raw_seq) is int else int(raw_id)
    seed = f"{host}|{proj_path}|{iid}|{norm_state}|{updated}|{seq}"
    event = LifecycleEvent(
        event_id="gl-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:20],
        project=str(raw_payload.get("synapse_project") or default_project).strip(),
        issue_key=f"{host}:{proj_path}#{iid}",
        to_state=norm_state,
        recorded_utc=updated,
        event_seq=max(seq, 1),
        signature=str(raw_payload.get("signature") or "").strip(),
    )
    if webhook_secret is not None:
        verify_lifecycle_event(webhook_secret, event)
    return event


def run_cli_retest(
    root: Path,
    adapter: JiraDefectAdapter,
    policy: LifecyclePolicy,
    *,
    issue_key: str,
    fingerprint: str = "",
    raw_payload: Mapping[str, Any] | None = None,
) -> RetestReceipt:
    """Evaluate a CLI-triggered fix-bound retest using payload or local QA evidence."""
    from tools.orchestration.qa_view import build_local_quality_view

    payload = dict(raw_payload or {})
    qv = build_local_quality_view(root, project=policy.project) if raw_payload is None else None
    case_outcomes_raw = payload.get("case_outcomes")
    case_outcomes = (
        {str(k): str(v) for k, v in case_outcomes_raw.items()}
        if isinstance(case_outcomes_raw, Mapping)
        else {}
    )
    impacted = tuple(str(c) for c in (payload.get("impacted_cases") or case_outcomes.keys()))
    if not impacted and qv is not None:
        impacted = tuple(str(row.get("case_id", "")) for row in qv.case_timelines if row.get("case_id"))
        for row in qv.case_timelines:
            hist = row.get("history") or []
            if hist:
                case_outcomes[str(row["case_id"])] = str(hist[-1].get("status", "blocked"))
    fix_sha = str(payload.get("fix_sha") or "").strip()
    run_id = str(payload.get("run_id") or (qv.runs[-1]["run_id"] if qv and qv.runs else "cli-retest")).strip()
    run_rev = str(payload.get("run_revision") or (qv.runs[-1]["revision"] if qv and qv.runs else "")).strip()
    confidence = float(payload.get("confidence", 1.0))
    conflicts = int(payload.get("unresolved_conflicts", 0))
    return evaluate_retest_and_transition(
        root, adapter, policy,
        issue_key=issue_key,
        fingerprint=str(fingerprint or payload.get("fingerprint") or ""),
        fix_sha=fix_sha,
        run_id=run_id,
        run_revision=run_rev,
        impacted_cases=impacted,
        case_outcomes=case_outcomes,
        quality_view=qv,
        confidence=confidence,
        unresolved_conflicts=conflicts,
    )


def sync_defects(
    root: Path,
    adapter: JiraDefectAdapter,
    policy: LifecyclePolicy,
    *,
    events: Sequence[LifecycleEvent] | None = None,
    poll_limit: int | None = None,
    webhook_secret: bytes | None = None,
    retest_runner: Callable[[str, str], Any] | None = None,
) -> dict[str, Any]:
    """Process a bounded batch of lifecycle events (polling Jira when events is None)."""
    limit = policy.poll_limit if poll_limit is None else poll_limit
    if type(limit) is not int or limit < 1:
        raise ValueError("poll_limit must be >= 1")
    polled = 0
    if events is None:
        items = poll_jira_lifecycle_events(root, adapter, policy, poll_limit=limit)
        polled = len(items)
    else:
        items = list(events)
    truncated = len(items) > limit
    outcomes = [
        process_lifecycle_event(
            root, adapter, policy, ev, webhook_secret=webhook_secret, retest_runner=retest_runner
        )
        for ev in items[:limit]
    ]
    return {
        "project": policy.project,
        "polled": polled,
        "processed": len(outcomes),
        "truncated": truncated,
        "outcomes": outcomes,
        "status": defects_status(root, project=policy.project),
    }


def defects_status(root: Path, *, project: str | None = None) -> dict[str, Any]:
    """Return strictly read-only summary of defect links, retests and lifecycle guards."""
    issue_status = DefectIssueStore(root).status(project=project)
    state = _read_state(root)
    return {
        **issue_status,
        "retests": _count_retests(root),
        "seen_events": len(state["seen_events"]),
        "manual_overrides": dict(state["manual_overrides"]),
        "last_echo_tokens": dict(state["last_echo_tokens"]),
    }


@dataclass(frozen=True)
class TrackerState:
    """Immutable reconciliation outcome between remote tracker state and local retest."""

    candidate_sha: str
    evidence_digest: str
    status: str
    pending_count: int
    conflicts: int = 0
    applied_transition: str = ""
    backoff_s: float = 0.0
    drafts_retained: bool = True
    reason: str = ""


def _valid_human_grant(
    grant: Mapping[str, Any] | None,
    *,
    project: str,
    issue_key: str,
    candidate_sha: str,
    target_action: str,
    now_ms: int,
) -> bool:
    if not isinstance(grant, Mapping) or grant.get("revoked") is True:
        return False
    exp = grant.get("expires_at_ms")
    if type(exp) is not int or exp <= now_ms:
        return False
    return (
        grant.get("project") == project
        and grant.get("issue_key") == issue_key
        and grant.get("candidate_sha") == candidate_sha
        and grant.get("action") == target_action
    )


def reconcile_tracker_lifecycle(
    root: Path,
    adapter: JiraDefectAdapter,
    policy: LifecyclePolicy,
    *,
    issue_key: str,
    candidate_sha: str,
    evidence_digest: str,
    remote_revision: int,
    remote_state: str,
    local_revision: int,
    local_outcome: str,
    human_grant: Mapping[str, Any] | None = None,
    replica_state: ReplicaState | None = None,
    event_id: str = "",
    now_ms: int | None = None,
    attempt: int = 0,
    max_backoff_s: float = 30.0,
) -> TrackerState:
    """Reconcile remote revision and authorized local outcome with grant, replica, and backoff guards."""
    state = _read_state(root)
    if event_id and event_id in state["seen_events"]:
        return TrackerState(
            candidate_sha=candidate_sha, evidence_digest=evidence_digest,
            status="duplicate_ignored", pending_count=0, drafts_retained=True, reason="replayed_event",
        )
    outcome_norm = str(local_outcome or "").strip().lower()
    target_action = policy.verified_transition if outcome_norm == "verified" else policy.reopened_transition
    remote_norm = str(remote_state or "").strip().lower()
    if remote_norm == "reopened" and target_action == policy.verified_transition and remote_revision >= local_revision:
        return TrackerState(
            candidate_sha=candidate_sha, evidence_digest=evidence_digest,
            status="conflict", pending_count=1, conflicts=1, drafts_retained=True, reason="remote_reopen_wins",
        )
    ts_ms = int(datetime.now(timezone.utc).timestamp() * 1000) if now_ms is None else int(now_ms)
    if not _valid_human_grant(
        human_grant, project=policy.project, issue_key=issue_key,
        candidate_sha=candidate_sha, target_action=target_action, now_ms=ts_ms,
    ):
        return TrackerState(
            candidate_sha=candidate_sha, evidence_digest=evidence_digest,
            status="grant_required", pending_count=1, drafts_retained=True, reason="missing_or_invalid_grant",
        )
    rep_ok, rep_reason = check_replica_for_tracker_mutation(replica_state)
    if not rep_ok:
        conflict_count = replica_state.conflicts if replica_state is not None else 0
        return TrackerState(
            candidate_sha=candidate_sha, evidence_digest=evidence_digest,
            status="replica_blocked", pending_count=1, conflicts=conflict_count,
            drafts_retained=True, reason=rep_reason,
        )
    try:
        applied = _apply_and_verify_transition(root, adapter, issue_key, target_action)
    except Exception:
        backoff = min(float(max_backoff_s), 0.5 * (2 ** max(0, int(attempt))))
        return TrackerState(
            candidate_sha=candidate_sha, evidence_digest=evidence_digest,
            status="pending_reconcile", pending_count=1, backoff_s=backoff,
            drafts_retained=True, reason="network_outage",
        )
    if event_id:
        refreshed = _read_state(root)
        refreshed["seen_events"].append(event_id)
        _save_state(root, refreshed)
    return TrackerState(
        candidate_sha=candidate_sha, evidence_digest=evidence_digest,
        status="reconciled", pending_count=0, applied_transition=applied,
        drafts_retained=True, reason="applied",
    )
