# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Durable, deduplicated Jira defect promotion and reconciliation by occurrence group."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from typing import Any, Callable, Mapping, Protocol, Sequence, runtime_checkable
from urllib.parse import quote

from tools.contrib.jira_sync import JiraClient
from tools.orchestration.qa_diagnosis import Diagnosis, Triage
from tools.orchestration.qa_execution import confined
from tools.orchestration.qa_shards import label
from tools.orchestration.qa_sync import ReplicaState

_DEFECTS_REL = ".synapse/runtime/qa/defects"
_LINKS_FILE = "links.json"
_OUTBOX_FILE = "outbox.jsonl"
_SEEN_FILE = "seen_events.json"
_CONTROL_FILE = "control.json"
_TOKEN_PREFIX = "synapse-occ-"
_SECRET_PATTERNS = (
    re.compile(r"(?i)bearer\s+\S+"),
    re.compile(r"(?i)\bbasic\s+[A-Za-z0-9+/=]{6,}"),
    re.compile(r"(?i)(?:gh[pousr]_|github_pat_|sk-)[a-z0-9_-]{12,}"),
    re.compile(r"(?i)\b(?:password|passwd|pwd|api[_-]?key|access[_-]?token|refresh[_-]?token|auth[_-]?token|client[_-]?secret|secret|token)\s*[:=]\s*\S+"),
    re.compile(r"-----BEGIN[^-]*PRIVATE\s+KEY-----"),
    re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    re.compile(r"(?i)https?://[^/\s:@]+:[^/\s@]+@"),
)
_STATUS_CODE_RE = re.compile(r"\[(\d{3})\]")
_THROTTLE_CODES = frozenset({429, 502, 503, 504})
_AUTH_CODES = frozenset({401, 403})


@dataclass(frozen=True)
class IssueLink:
    """Immutable link between one occurrence group fingerprint and a Jira issue."""

    fingerprint: str
    issue_key: str | None
    state: str
    project: str = ""
    correlation_token: str = ""
    outbox_status: str = "linked"
    occurrence_count: int = 1
    evidence_refs: tuple[str, ...] = ()
    updated_utc: str = ""


@dataclass(frozen=True)
class DefectPolicy:
    """Project-scoped Jira defect promotion and retry policy."""

    project: str
    jira_project_key: str
    issue_type: str = "Bug"
    min_confidence: float = 0.65
    allowed_categories: tuple[str, ...] = ("product",)
    require_confirmed_triage: bool = False
    field_mapping: tuple[tuple[str, str], ...] = ()
    max_retries: int = 3
    base_backoff_s: float = 0.05
    paused: bool = False


@dataclass(frozen=True)
class OccurrenceEvent:
    """Normalized product-defect occurrence eligible for Jira correlation."""

    event_id: str
    project: str
    cluster_id: str
    component: str
    frame_hash: str
    step_token: str
    build: str
    env: str
    diagnosis: Diagnosis
    triage: Triage | None = None
    replica_state: ReplicaState | None = None
    case_ids: tuple[str, ...] = ()
    evidence_refs: tuple[str, ...] = ()
    recorded_utc: str = ""
    summary: str = ""


@dataclass(frozen=True)
class TrackerIntent:
    """Offline previewable intent binding project, destination, occurrence, and action."""

    candidate_sha: str
    evidence_digest: str
    status: str
    fingerprint: str
    project: str
    destination: str
    action: str
    correlation_token: str
    fields: Mapping[str, Any]
    withheld_fields: tuple[str, ...] = ()
    offline_preview: bool = True


@runtime_checkable
class TrackerAdapter(Protocol):
    """Minimal preview, lookup, submit, read, and transition boundary for issue trackers."""

    @property
    def destination_id(self) -> str: ...
    def preview(self, intent: TrackerIntent) -> dict[str, Any]: ...
    def lookup(self, intent: TrackerIntent) -> str | None: ...
    def submit(self, intent: TrackerIntent) -> str: ...
    def get_issue(self, issue_key: str) -> dict[str, Any]: ...
    def transition_issue(self, issue_key: str, target_name: str) -> str: ...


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


def _load_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.is_file():
        return dict(default)
    loaded = json.loads(path.read_text(encoding="utf-8"))
    return dict(loaded) if isinstance(loaded, dict) else dict(default)


def _http_code(exc: Exception) -> int | None:
    match = _STATUS_CODE_RE.search(str(exc))
    return int(match.group(1)) if match else None


def _is_ambiguous_transport_error(exc: Exception) -> bool:
    code = _http_code(exc)
    if code is not None:
        return False
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return True
    msg = str(exc).lower()
    return any(tok in msg for tok in ("remote end closed", "timed out", "timeout", "connection reset", "failed to connect", "eof"))


def occurrence_fingerprint(project: str, component: str, frame_hash: str, step_token: str) -> str:
    """Compute a stable cross-build fingerprint for one failure occurrence group."""
    seed = f"{label(project)}|{component.strip()}|{frame_hash.strip()}|{step_token.strip()}"
    return "occ-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:24]


def correlation_token(project: str, fingerprint: str) -> str:
    """Return the Jira label token used for idempotent remote reconciliation."""
    digest = hashlib.sha256(f"{label(project)}:{fingerprint}".encode("utf-8")).hexdigest()[:20]
    return f"{_TOKEN_PREFIX}{digest}"


def scoped_correlation_token(project: str, destination: str, fingerprint: str, action: str = "create") -> str:
    """Return correlation token scoped by project, destination, occurrence, and action."""
    seed = f"{label(project)}|{destination.strip().lower()}|{fingerprint.strip()}|{action.strip().lower()}"
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:20]
    return f"{_TOKEN_PREFIX}{digest}"


def build_tracker_intent(
    event: OccurrenceEvent,
    policy: DefectPolicy,
    *,
    destination: str,
    action: str = "create",
    candidate_sha: str = "",
    evidence_digest: str = "",
    evidence_allowlist: Sequence[str] | None = None,
) -> TrackerIntent:
    """Construct an offline redacted TrackerIntent without issuing any remote write."""
    dest = str(destination or "").strip()
    if not dest:
        raise ValueError("destination is required")
    if event.project != policy.project:
        raise ValueError(f"Cross-project occurrence '{event.project}' rejected for policy '{policy.project}'")
    fp = occurrence_fingerprint(event.project, event.component, event.frame_hash, event.step_token)
    tok = scoped_correlation_token(event.project, dest, fp, action)
    clean_refs = sanitize_evidence_refs(event.evidence_refs)
    withheld: list[str] = []
    if evidence_allowlist is not None:
        allowed_set = {str(r).strip() for r in evidence_allowlist if str(r).strip()}
        permitted_refs = tuple(r for r in clean_refs if r in allowed_set)
        withheld = [r for r in clean_refs if r not in allowed_set]
    else:
        permitted_refs = clean_refs
    fields = _build_jira_fields(event, policy, tok, permitted_refs)
    return TrackerIntent(
        candidate_sha=str(candidate_sha),
        evidence_digest=str(evidence_digest),
        status="preview_only",
        fingerprint=fp,
        project=event.project,
        destination=dest,
        action=action.strip().lower() or "create",
        correlation_token=tok,
        fields=fields,
        withheld_fields=tuple(withheld),
        offline_preview=True,
    )


def redact_text(text: str) -> str:
    """Replace credentials, tokens, private key headers and emails with [REDACTED]."""
    cleaned = text
    for pattern in _SECRET_PATTERNS:
        cleaned = pattern.sub("[REDACTED]", cleaned)
    return cleaned


def sanitize_evidence_refs(refs: Sequence[str]) -> tuple[str, ...]:
    """Keep only redacted, bounded evidence references free of raw credential values."""
    clean: list[str] = []
    for raw in refs:
        item = redact_text(str(raw).strip())
        if not item or "[REDACTED]" in item:
            continue
        clean.append(item[:160])
    return tuple(dict.fromkeys(clean))


def evaluate_promotion_eligibility(event: OccurrenceEvent, policy: DefectPolicy) -> tuple[bool, str]:
    """Enforce project scope, category, confidence, triage and replica freshness rules."""
    if event.project != policy.project:
        raise ValueError(f"Cross-project occurrence '{event.project}' rejected for policy '{policy.project}'")
    if event.replica_state is not None:
        if event.replica_state.conflicts > 0:
            return False, "unresolved_replica_conflicts"
        if event.replica_state.stale:
            return False, "stale_replica"
    if event.diagnosis.category not in policy.allowed_categories:
        return False, f"ineligible_category:{event.diagnosis.category}"
    if event.diagnosis.confidence < policy.min_confidence:
        return False, "low_confidence"
    if policy.require_confirmed_triage:
        if event.triage is None or event.triage.label not in policy.allowed_categories:
            return False, "triage_not_confirmed"
    return True, "eligible"


def _build_jira_fields(event: OccurrenceEvent, policy: DefectPolicy, token: str, refs: tuple[str, ...]) -> dict[str, Any]:
    summary_raw = event.summary or f"[{event.component}] {event.step_token} failure"
    summary = redact_text(summary_raw)[:240]
    desc_lines = [
        f"Component: {redact_text(event.component)}",
        f"Build: {redact_text(event.build)}",
        f"Environment: {redact_text(event.env)}",
        f"Cluster: {redact_text(event.cluster_id)}",
        f"Category: {event.diagnosis.category} (confidence={event.diagnosis.confidence:.2f})",
        f"Reason: {redact_text(event.diagnosis.reason)}",
        f"Correlation: {token}",
    ]
    if refs:
        desc_lines.append("Evidence refs: " + ", ".join(refs))
    fields: dict[str, Any] = {
        "project": {"key": policy.jira_project_key},
        "summary": summary,
        "description": "\n".join(desc_lines),
        "issuetype": {"name": policy.issue_type},
        "labels": ["synapse-hub", token],
    }
    source_vals = {
        "component": redact_text(event.component),
        "env": redact_text(event.env),
        "build": redact_text(event.build),
        "cluster_id": redact_text(event.cluster_id),
        "category": event.diagnosis.category,
    }
    for src_key, jira_field in policy.field_mapping:
        if src_key in source_vals and source_vals[src_key]:
            fields[jira_field] = source_vals[src_key]
    return fields


class JiraDefectAdapter:
    """Thin fault-aware adapter over tools.contrib.jira_sync.JiraClient."""

    def __init__(self, client: JiraClient) -> None:
        self.client = client

    @property
    def destination_id(self) -> str:
        return f"jira:{self.client.config.project_key}"

    def preview(self, intent: TrackerIntent) -> dict[str, Any]:
        """Return an offline Jira create preview descriptor."""
        return self.client.preview_request(
            "/rest/api/2/issue",
            method="POST",
            data={"fields": dict(intent.fields)},
        )

    def lookup(self, intent: TrackerIntent) -> str | None:
        """Look up by scoped token first, then legacy token to retain legacy Jira links."""
        found = self.search_by_correlation(self.client.config.project_key, intent.correlation_token)
        if found:
            return found
        legacy = correlation_token(intent.project, intent.fingerprint)
        if legacy != intent.correlation_token:
            return self.search_by_correlation(self.client.config.project_key, legacy)
        return None

    def submit(self, intent: TrackerIntent) -> str:
        """Submit a pre-approved TrackerIntent to Jira."""
        return self.create_defect(intent.fields)

    def search_by_correlation(self, project_key: str, token: str) -> str | None:
        """Search Jira by correlation label token and return the first matching issue key."""
        return self.client.lookup_by_label(project_key, token)

    def create_defect(self, fields: Mapping[str, Any]) -> str:
        """Create one Jira defect from pre-mapped, redacted fields."""
        res = self.client.request("/rest/api/2/issue", method="POST", data={"fields": dict(fields)})
        key = res.get("key")
        if not key:
            raise RuntimeError("Jira create response omitted issue key")
        return str(key)

    def add_comment(self, issue_key: str, body: str) -> dict[str, Any]:
        """Append a redacted comment to an existing Jira issue."""
        return self.client.request(
            f"/rest/api/2/issue/{issue_key}/comment",
            method="POST",
            data={"body": redact_text(body)},
        )

    def get_issue(self, issue_key: str) -> dict[str, Any]:
        """Read back current remote issue details."""
        return self.client.get_issue(issue_key)

    def list_transitions(self, issue_key: str) -> list[dict[str, Any]]:
        """List available workflow transitions for an issue."""
        res = self.client.request(f"/rest/api/2/issue/{issue_key}/transitions", method="GET")
        raw = res.get("transitions") or []
        return [dict(item) for item in raw if isinstance(item, Mapping)]

    def transition_issue(self, issue_key: str, target_name: str) -> str:
        """Apply a configured workflow transition matched by name or destination status."""
        transitions = self.list_transitions(issue_key)
        wanted = target_name.strip().lower()
        match = next(
            (
                t for t in transitions
                if str(t.get("name", "")).strip().lower() == wanted
                or str((t.get("to") or {}).get("name", "")).strip().lower() == wanted
            ),
            None,
        )
        if match is None:
            raise ValueError(f"Transition '{target_name}' unavailable for issue '{issue_key}'")
        self.client.request(
            f"/rest/api/2/issue/{issue_key}/transitions",
            method="POST",
            data={"transition": {"id": str(match["id"])}},
        )
        return str((match.get("to") or {}).get("name") or match.get("name") or target_name)


@dataclass(frozen=True)
class GitHubIssueLink:
    """Immutable link for a defect promoted to an authorized GitHub repository."""

    candidate_sha: str
    evidence_digest: str
    status: str
    remote_id: str
    repo_full_name: str
    fingerprint: str
    correlation_token: str
    project: str
    withheld_fields: tuple[str, ...] = ()


class GitHubDefectAdapter:
    """TrackerAdapter implementation backed by isolated GitHubIssuesClient."""

    def __init__(self, client: Any, *, owner: str, repo: str) -> None:
        self.client = client
        self.owner = str(owner).strip()
        self.repo = str(repo).strip()
        if not self.owner or not self.repo:
            raise ValueError("owner and repo are required")

    @property
    def repo_full_name(self) -> str:
        return f"{self.owner}/{self.repo}"

    @property
    def destination_id(self) -> str:
        return f"github:{self.repo_full_name}"

    def preview(self, intent: TrackerIntent) -> dict[str, Any]:
        title = redact_text(str(intent.fields.get("summary") or "Synapse defect"))[:240]
        labels = [str(lbl) for lbl in (intent.fields.get("labels") or ())]
        return self.client.preview_issue_request(self.owner, self.repo, title, labels)

    def lookup(self, intent: TrackerIntent) -> str | None:
        return self.client.search_issue_by_token(self.owner, self.repo, intent.correlation_token)

    def submit(self, intent: TrackerIntent) -> str:
        title = redact_text(str(intent.fields.get("summary") or "Synapse defect"))[:240]
        body = redact_text(str(intent.fields.get("description") or ""))
        labels = [str(lbl) for lbl in (intent.fields.get("labels") or ())]
        created = self.client.create_issue(self.owner, self.repo, title, body, labels)
        return f"{self.repo_full_name}#{created['number']}"

    def get_issue(self, issue_key: str) -> dict[str, Any]:
        number = int(str(issue_key).rsplit("#", 1)[-1])
        return self.client.get_issue(self.owner, self.repo, number)

    def transition_issue(self, issue_key: str, target_name: str) -> str:
        number = int(str(issue_key).rsplit("#", 1)[-1])
        norm = target_name.strip().lower()
        gh_state = "closed" if norm in ("closed", "verified", "done") else "open"
        self.client.update_issue_state(self.owner, self.repo, number, gh_state)
        return gh_state


_KNOWN_GITLAB_STATES = frozenset({"opened", "closed", "locked"})


@dataclass(frozen=True)
class GitLabLink:
    """Immutable project- and instance-scoped link for a GitLab issue."""

    candidate_sha: str
    evidence_digest: str
    status: str
    project_key: str
    iid: int
    instance_host: str
    fingerprint: str
    correlation_token: str
    remote_state: str = "opened"


def encode_gitlab_project_path(project_path: str) -> str:
    """Percent-encode a GitLab namespace/project path preserving slash boundaries as %2F."""
    cleaned = str(project_path or "").strip().strip("/")
    if not cleaned:
        raise ValueError("project_path is required")
    return quote(cleaned, safe="")


def _normalize_gitlab_state(raw_state: Any) -> str:
    val = str(raw_state or "").strip().lower()
    return val if val in _KNOWN_GITLAB_STATES else "unknown_state"


class GitLabDefectAdapter:
    """TrackerAdapter implementation scoping GitLab issue IDs by instance and project path."""

    def __init__(self, client: Any, *, instance_host: str, project_path: str) -> None:
        host = str(instance_host or "").strip().lower()
        proj = str(project_path or "").strip().strip("/")
        if not host or not proj:
            raise ValueError("instance_host and project_path are required")
        client_host = str(getattr(client, "instance_host", "") or "").strip().lower()
        if client_host and client_host != host:
            raise ValueError(f"GitLab instance_host mismatch: expected '{host}', got '{client_host}'")
        self.client = client
        self.instance_host = host
        self.project_path = proj
        self.encoded_path = encode_gitlab_project_path(proj)
        self._last_remote_state = "opened"

    @property
    def destination_id(self) -> str:
        return f"gitlab:{self.instance_host}/{self.project_path}"

    def _base_issues_url(self) -> str:
        return f"https://{self.instance_host}/api/v4/projects/{self.encoded_path}/issues"

    def preview(self, intent: TrackerIntent) -> dict[str, Any]:
        return {
            "offline": True,
            "method": "POST",
            "endpoint": self._base_issues_url(),
            "title": redact_text(str(intent.fields.get("summary") or "Synapse defect"))[:240],
        }

    def lookup(self, intent: TrackerIntent) -> str | None:
        res = self.client.request(f"{self._base_issues_url()}?labels={quote(intent.correlation_token, safe='')}", method="GET")
        items = res.get("items") if isinstance(res, Mapping) else res
        if not isinstance(items, list) or not items:
            return None
        first = items[0]
        self._last_remote_state = _normalize_gitlab_state(first.get("state"))
        return f"{self.instance_host}/{self.project_path}#{int(first['iid'])}"

    def submit(self, intent: TrackerIntent) -> str:
        payload = {
            "title": redact_text(str(intent.fields.get("summary") or "Synapse defect"))[:240],
            "description": redact_text(str(intent.fields.get("description") or "")),
            "labels": [str(lbl) for lbl in (intent.fields.get("labels") or ())],
        }
        res = self.client.request(self._base_issues_url(), method="POST", data=payload)
        self._last_remote_state = _normalize_gitlab_state(res.get("state"))
        return f"{self.instance_host}/{self.project_path}#{int(res['iid'])}"

    def get_issue(self, issue_key: str) -> dict[str, Any]:
        iid = int(str(issue_key).rsplit("#", 1)[-1])
        res = dict(self.client.request(f"{self._base_issues_url()}/{iid}", method="GET"))
        res["state"] = _normalize_gitlab_state(res.get("state"))
        return res

    def transition_issue(self, issue_key: str, target_name: str) -> str:
        iid = int(str(issue_key).rsplit("#", 1)[-1])
        norm = target_name.strip().lower()
        event = "close" if norm in ("closed", "verified", "done") else "reopen"
        try:
            res = self.client.request(f"{self._base_issues_url()}/{iid}", method="PUT", data={"state_event": event})
            return _normalize_gitlab_state(res.get("state"))
        except Exception as exc:
            if _http_code(exc) in _THROTTLE_CODES:
                return "throttled_open"
            raise


def _link_from_dict(data: Mapping[str, Any]) -> IssueLink:
    return IssueLink(
        fingerprint=str(data["fingerprint"]),
        issue_key=(str(data["issue_key"]) if data.get("issue_key") else None),
        state=str(data.get("state", "queued")),
        project=str(data.get("project", "")),
        correlation_token=str(data.get("correlation_token", "")),
        outbox_status=str(data.get("outbox_status", "queued")),
        occurrence_count=int(data.get("occurrence_count", 1)),
        evidence_refs=tuple(str(r) for r in data.get("evidence_refs", ())),
        updated_utc=str(data.get("updated_utc", "")),
    )


def _reconcile_after_ambiguous(
    adapter: JiraDefectAdapter,
    project_key: str,
    token: str,
) -> tuple[str | None, str]:
    try:
        found = adapter.search_by_correlation(project_key, token)
    except Exception:
        return None, "reconcile_required"
    return (found, "open") if found else (None, "reconcile_required")


def _deliver_intent(
    intent: TrackerIntent,
    policy: DefectPolicy,
    adapter: TrackerAdapter,
    sleep_fn: Callable[[float], None],
) -> tuple[str | None, str]:
    attempts = max(1, int(policy.max_retries))
    for attempt in range(attempts):
        try:
            found = adapter.lookup(intent)
            if found:
                return found, "open"
            return adapter.submit(intent), "open"
        except Exception as exc:
            code = _http_code(exc)
            if code in _AUTH_CODES:
                return None, "auth_failed"
            if code in _THROTTLE_CODES:
                if attempt + 1 < attempts:
                    sleep_fn(policy.base_backoff_s * (2 ** attempt))
                    continue
                return None, "queued"
            if _is_ambiguous_transport_error(exc):
                try:
                    reconciled = adapter.lookup(intent)
                except Exception:
                    reconciled = None
                return (reconciled, "open") if reconciled else (None, "reconcile_required")
            raise
    return None, "queued"


def _deliver_create(
    adapter: JiraDefectAdapter,
    fields: Mapping[str, Any],
    policy: DefectPolicy,
    token: str,
    sleep_fn: Callable[[float], None],
) -> tuple[str | None, str]:
    attempts = max(1, int(policy.max_retries))
    for attempt in range(attempts):
        try:
            existing = adapter.search_by_correlation(policy.jira_project_key, token)
            if existing:
                return existing, "open"
            return adapter.create_defect(fields), "open"
        except Exception as exc:
            code = _http_code(exc)
            if code in _AUTH_CODES:
                return None, "auth_failed"
            if code in _THROTTLE_CODES:
                if attempt + 1 < attempts:
                    sleep_fn(policy.base_backoff_s * (2 ** attempt))
                    continue
                return None, "queued"
            if _is_ambiguous_transport_error(exc):
                return _reconcile_after_ambiguous(adapter, policy.jira_project_key, token)
            raise
    return None, "queued"


class DefectIssueStore:
    """Durable, thread-safe local store for deduplicated Jira IssueLinks and outbox entries."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()
        self._guard = threading.RLock()
        self._fp_locks: dict[str, threading.Lock] = {}

    @property
    def _folder(self) -> Path:
        return self.root / _DEFECTS_REL

    def _ensure_folder(self) -> Path:
        return confined(self.root, _DEFECTS_REL)

    def _fp_lock(self, fp: str) -> threading.Lock:
        with self._guard:
            lock = self._fp_locks.get(fp)
            if lock is None:
                lock = threading.Lock()
                self._fp_locks[fp] = lock
            return lock

    def _load_links(self) -> dict[str, IssueLink]:
        raw = _load_json(self._folder / _LINKS_FILE, {})
        return {fp: _link_from_dict(val) for fp, val in raw.items() if isinstance(val, Mapping)}

    def _save_links(self, links: Mapping[str, IssueLink]) -> None:
        _atomic_write_json(self._ensure_folder() / _LINKS_FILE, {fp: asdict(link) for fp, link in sorted(links.items())})

    def _load_seen(self) -> dict[str, str]:
        raw = _load_json(self._folder / _SEEN_FILE, {})
        return {str(k): str(v) for k, v in raw.items()}

    def _is_paused(self) -> bool:
        return bool(_load_json(self._folder / _CONTROL_FILE, {"paused": False}).get("paused", False))

    def pause_outbox(self, paused: bool) -> dict[str, Any]:
        """Pause or resume outbound Jira defect delivery."""
        with self._guard:
            state = {"paused": bool(paused), "updated_utc": _utc_now()}
            _atomic_write_json(self._ensure_folder() / _CONTROL_FILE, state)
            return state

    def get_link(self, fingerprint: str) -> IssueLink | None:
        """Return the stored IssueLink for a fingerprint without writing files."""
        return self._load_links().get(fingerprint)

    def list_links(self, *, project: str | None = None) -> tuple[IssueLink, ...]:
        """List stored IssueLinks optionally filtered by project scope."""
        links: list[IssueLink] = list(self._load_links().values())
        if project is not None:
            links = [lnk for lnk in links if lnk.project == project]
        return tuple(sorted(links, key=lambda item: item.fingerprint))

    def status(self, *, project: str | None = None) -> dict[str, Any]:
        """Read-only summary of stored links, states and pause flag."""
        links = self.list_links(project=project)
        by_state: dict[str, int] = {}
        for link in links:
            by_state[link.state] = by_state.get(link.state, 0) + 1
        return {
            "project": project or "all",
            "links": len(links),
            "by_state": dict(sorted(by_state.items())),
            "paused": self._is_paused(),
        }

    def reconcile_manual(self, fingerprint: str, issue_key: str, *, state: str = "open", project: str = "") -> IssueLink:
        """Attach an existing Jira key manually and clear reconcile_required status."""
        if not fingerprint.strip() or not issue_key.strip():
            raise ValueError("fingerprint and issue_key are required")
        with self._fp_lock(fingerprint), self._guard:
            links = self._load_links()
            existing = links.get(fingerprint)
            if existing is not None and project and existing.project and project != existing.project:
                raise ValueError(
                    f"Cross-project reconcile rejected: link belongs to '{existing.project}', got '{project}'"
                )
            updated = IssueLink(
                fingerprint=fingerprint,
                issue_key=issue_key.strip(),
                state=state,
                project=project or (existing.project if existing else ""),
                correlation_token=(existing.correlation_token if existing else ""),
                outbox_status="linked",
                occurrence_count=(existing.occurrence_count if existing else 1),
                evidence_refs=(existing.evidence_refs if existing else ()),
                updated_utc=_utc_now(),
            )
            links[fingerprint] = updated
            self._save_links(links)
            return updated

    def _record_delivery_result(
        self,
        event: OccurrenceEvent,
        fp: str,
        token: str,
        refs: tuple[str, ...],
        issue_key: str | None,
        state: str,
        fields: Mapping[str, Any],
    ) -> IssueLink:
        with self._guard:
            links = self._load_links()
            prev = links.get(fp)
            merged_refs = tuple(dict.fromkeys((prev.evidence_refs if prev else ()) + refs))
            count = (prev.occurrence_count + 1) if prev else 1
            outbox_status = "linked" if issue_key else state
            link = IssueLink(
                fingerprint=fp, issue_key=issue_key, state=state, project=event.project,
                correlation_token=token, outbox_status=outbox_status,
                occurrence_count=count, evidence_refs=merged_refs, updated_utc=_utc_now(),
            )
            links[fp] = link
            self._save_links(links)
            seen = self._load_seen()
            seen[event.event_id] = fp
            _atomic_write_json(self._ensure_folder() / _SEEN_FILE, seen)
            if state in ("queued", "reconcile_required", "auth_failed"):
                _append_jsonl_lf(
                    self._ensure_folder() / _OUTBOX_FILE,
                    {"fingerprint": fp, "project": event.project, "token": token, "state": state, "fields": dict(fields), "at_utc": _utc_now()},
                )
            return link

    def promote_occurrence(
        self,
        event: OccurrenceEvent,
        policy: DefectPolicy,
        adapter: JiraDefectAdapter,
        *,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> IssueLink:
        """Idempotently correlate and promote one policy-eligible defect occurrence."""
        fp = occurrence_fingerprint(event.project, event.component, event.frame_hash, event.step_token)
        token = correlation_token(event.project, fp)
        refs = sanitize_evidence_refs(event.evidence_refs)
        eligible, reason = evaluate_promotion_eligibility(event, policy)
        if not eligible:
            return IssueLink(
                fingerprint=fp, issue_key=None, state="skipped", project=event.project,
                correlation_token=token, outbox_status=reason, occurrence_count=1,
                evidence_refs=refs, updated_utc=_utc_now(),
            )
        with self._fp_lock(fp):
            with self._guard:
                links = self._load_links()
                seen = self._load_seen()
                existing = links.get(fp)
                if event.event_id in seen and existing is not None:
                    return existing
                if existing is not None and (existing.issue_key is not None or existing.state == "reconcile_required"):
                    updated = IssueLink(
                        fingerprint=fp, issue_key=existing.issue_key, state=existing.state,
                        project=existing.project, correlation_token=existing.correlation_token or token,
                        outbox_status=existing.outbox_status, occurrence_count=existing.occurrence_count + 1,
                        evidence_refs=tuple(dict.fromkeys(existing.evidence_refs + refs)), updated_utc=_utc_now(),
                    )
                    links[fp] = updated
                    self._save_links(links)
                    seen[event.event_id] = fp
                    _atomic_write_json(self._ensure_folder() / _SEEN_FILE, seen)
                    return updated
            fields = _build_jira_fields(event, policy, token, refs)
            if policy.paused or self._is_paused():
                return self._record_delivery_result(event, fp, token, refs, None, "queued", fields)
            issue_key, state = _deliver_create(adapter, fields, policy, token, sleep_fn)
            return self._record_delivery_result(event, fp, token, refs, issue_key, state, fields)

    def flush_outbox(
        self,
        policy: DefectPolicy,
        adapter: JiraDefectAdapter,
        *,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> dict[str, int]:
        """Deliver queued outbox entries when delivery is not paused."""
        if policy.paused or self._is_paused():
            return {"linked": 0, "reconcile_required": 0, "auth_failed": 0, "queued": 0}
        outbox_path = self._folder / _OUTBOX_FILE
        if not outbox_path.is_file():
            return {"linked": 0, "reconcile_required": 0, "auth_failed": 0, "queued": 0}
        counts = {"linked": 0, "reconcile_required": 0, "auth_failed": 0, "queued": 0}
        attempted_fps: set[str] = set()
        for line in outbox_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            fp = str(row["fingerprint"])
            if row.get("project") != policy.project or row.get("state") != "queued" or fp in attempted_fps:
                continue
            with self._fp_lock(fp):
                current = self.get_link(fp)
                if current is not None and (
                    current.issue_key is not None or current.state in ("reconcile_required", "auth_failed")
                ):
                    continue
                attempted_fps.add(fp)
                issue_key, state = _deliver_create(adapter, row["fields"], policy, str(row["token"]), sleep_fn)
                with self._guard:
                    links = self._load_links()
                    prev = links.get(fp)
                    links[fp] = IssueLink(
                        fingerprint=fp, issue_key=issue_key, state=state, project=policy.project,
                        correlation_token=str(row["token"]),
                        outbox_status=("linked" if issue_key else state),
                        occurrence_count=(prev.occurrence_count if prev else 1),
                        evidence_refs=(prev.evidence_refs if prev else ()),
                        updated_utc=_utc_now(),
                    )
                    self._save_links(links)
                counts["linked" if issue_key else state] += 1
        return counts

    def submit_intent(
        self,
        intent: TrackerIntent,
        policy: DefectPolicy,
        adapter: TrackerAdapter,
        *,
        approved: bool = False,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> IssueLink:
        """Preview or idempotently submit a TrackerIntent through the unified tracker boundary."""
        if intent.project != policy.project:
            raise ValueError(f"Cross-project intent '{intent.project}' rejected for policy '{policy.project}'")
        if not approved:
            return IssueLink(
                fingerprint=intent.fingerprint,
                issue_key=None,
                state="preview_only",
                project=intent.project,
                correlation_token=intent.correlation_token,
                outbox_status="preview_only",
                occurrence_count=1,
                updated_utc=_utc_now(),
            )
        with self._fp_lock(intent.fingerprint):
            existing = self.get_link(intent.fingerprint)
            if existing is not None and existing.project == intent.project and existing.issue_key:
                return existing
            issue_key, state = _deliver_intent(intent, policy, adapter, sleep_fn)
            with self._guard:
                links = self._load_links()
                link = IssueLink(
                    fingerprint=intent.fingerprint,
                    issue_key=issue_key,
                    state=state,
                    project=intent.project,
                    correlation_token=intent.correlation_token,
                    outbox_status=("linked" if issue_key else state),
                    occurrence_count=1,
                    updated_utc=_utc_now(),
                )
                links[intent.fingerprint] = link
                self._save_links(links)
                return link

    def submit_github_intent(
        self,
        intent: TrackerIntent,
        policy: DefectPolicy,
        adapter: GitHubDefectAdapter,
        *,
        approved: bool = False,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> GitHubIssueLink:
        """Promote a TrackerIntent to an authorized GitHub repository without leaking withheld evidence."""
        if not approved:
            return GitHubIssueLink(
                candidate_sha=intent.candidate_sha,
                evidence_digest=intent.evidence_digest,
                status="preview_only",
                remote_id="",
                repo_full_name=adapter.repo_full_name,
                fingerprint=intent.fingerprint,
                correlation_token=intent.correlation_token,
                project=intent.project,
                withheld_fields=intent.withheld_fields,
            )
        if intent.withheld_fields:
            return GitHubIssueLink(
                candidate_sha=intent.candidate_sha,
                evidence_digest=intent.evidence_digest,
                status="withheld_blocked",
                remote_id="",
                repo_full_name=adapter.repo_full_name,
                fingerprint=intent.fingerprint,
                correlation_token=intent.correlation_token,
                project=intent.project,
                withheld_fields=intent.withheld_fields,
            )
        link = self.submit_intent(intent, policy, adapter, approved=True, sleep_fn=sleep_fn)
        return GitHubIssueLink(
            candidate_sha=intent.candidate_sha,
            evidence_digest=intent.evidence_digest,
            status=link.state,
            remote_id=link.issue_key or "",
            repo_full_name=adapter.repo_full_name,
            fingerprint=link.fingerprint,
            correlation_token=link.correlation_token,
            project=link.project,
            withheld_fields=intent.withheld_fields,
        )

    def submit_gitlab_intent(
        self,
        intent: TrackerIntent,
        policy: DefectPolicy,
        adapter: GitLabDefectAdapter,
        *,
        approved: bool = False,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> GitLabLink:
        """Promote a TrackerIntent to GitLab preserving project path and instance boundaries."""
        if not approved:
            return GitLabLink(
                candidate_sha=intent.candidate_sha,
                evidence_digest=intent.evidence_digest,
                status="preview_only",
                project_key="",
                iid=0,
                instance_host=adapter.instance_host,
                fingerprint=intent.fingerprint,
                correlation_token=intent.correlation_token,
                remote_state="opened",
            )
        link = self.submit_intent(intent, policy, adapter, approved=True, sleep_fn=sleep_fn)
        iid = int(link.issue_key.rsplit("#", 1)[-1]) if link.issue_key and "#" in link.issue_key else 0
        return GitLabLink(
            candidate_sha=intent.candidate_sha,
            evidence_digest=intent.evidence_digest,
            status=link.state,
            project_key=link.issue_key or "",
            iid=iid,
            instance_host=adapter.instance_host,
            fingerprint=link.fingerprint,
            correlation_token=link.correlation_token,
            remote_state=adapter._last_remote_state,
        )
