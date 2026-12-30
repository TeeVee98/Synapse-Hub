# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Isolated production incident sanitizer and durable intake store (v7.9.0 M44)."""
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
from typing import Any, Mapping, Sequence

from tools.orchestration.qa_execution import confined
from tools.orchestration.qa_issues import IssueLink, redact_text
from tools.orchestration.qa_shards import label

INCIDENTS_REL = ".synapse/runtime/qa/incidents"
_STORE_FILE = "incidents.json"
_AUDIT_FILE = "audit.jsonl"
_CONTROL_FILE = "control.json"
_QUARANTINE_FILE = "quarantine.json"

ALLOWED_INPUT_FIELDS: frozenset[str] = frozenset({
    "incident_id",
    "project",
    "build",
    "contract_id",
    "shape",
    "operation",
    "outcome_class",
    "trace_steps",
    "customer_inputs",
    "expected_behavior",
    "issue_fingerprint",
    "issue_key",
    "exported_at",
})
DEFAULT_ALLOWED_OPERATIONS: frozenset[str] = frozenset({
    "cart.load",
    "cart.update",
    "checkout.submit",
    "auth.sign_in",
    "search.filter",
    "ui.cart.open",
    "ui.checkout.submit",
    "ui.login.sign_in",
    "ui.search.filter",
})
DEFAULT_ALLOWED_OUTCOMES: frozenset[str] = frozenset({
    "calculation_mismatch",
    "wrong_state",
    "missing_record",
    "unexpected_status",
    "validation_bypass",
    "permission_denied",
    "timeout",
})
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$")
_BUILD_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}$")
_SAFE_TOKEN_RE = re.compile(r"^[A-Za-z0-9_.:/-]{1,128}$")
_CREDENTIAL_PATTERNS = (
    re.compile(r"(?i)\bbearer\s+\S+"),
    re.compile(r"(?i)\bbasic\s+[A-Za-z0-9+/=]{6,}"),
    re.compile(r"(?i)\b(?:gh[pousr]_|github_pat_|sk-)[a-z0-9_-]{12,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{6,}"),
    re.compile(r"-----BEGIN[^-]*PRIVATE\s+KEY-----"),
    re.compile(r"(?i)\b(?:password|passwd|api[_-]?key|access[_-]?token|refresh[_-]?token|auth[_-]?token|client[_-]?secret|session[_-]?id|secret)\s*[:=]\s*\S+"),
    re.compile(r"(?i)\b(?:set-cookie|cookie)\s*:"),
    re.compile(r"(?i)https?://[^/\s:@]+:[^/\s@]+@"),
)
_PII_PATTERNS = (
    re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    re.compile(r"\b(?:CUST|CUSTOMER|CANARY)[-_][A-Za-z0-9_-]+\b"),
)
_EXECUTABLE_PATTERNS = (
    re.compile(r"(?i)<\s*script\b"),
    re.compile(r"(?i)\bjavascript\s*:"),
    re.compile(r"(?i)\b(?:eval|exec|__import__|os\.system|subprocess\.\w+)\s*\("),
    re.compile(r"\$\("),
    re.compile(r"`"),
    re.compile(r"(?i)\b(?:drop\s+table|union\s+select)\b"),
    re.compile(r"(?i)ignore\s+(?:all\s+)?previous\s+instructions"),
    re.compile(r"(?i)\bsystem\s+prompt\b"),
)
_PROD_REPLAY_RE = re.compile(r"(?i)(?:prod(?:uction)?\.|live\.|replay_url|prod\.replay)")


@dataclass(frozen=True)
class Incident:
    """Immutable sanitized production incident with zero raw customer values."""

    incident_id: str
    build: str
    contract_id: str
    signature: str
    project: str = ""
    shape: str = ""
    operation: str = ""
    outcome_class: str = ""
    synthetic_inputs: tuple[tuple[str, str], ...] = ()
    expected_behavior: str = ""
    issue_key: str | None = None
    needs_oracle: bool = False
    source_digest: str = ""
    recorded_utc: str = ""


@dataclass(frozen=True)
class SanitizerPolicy:
    """Allowlist and safety limits governing incident intake."""

    project: str
    allowed_operations: frozenset[str] = DEFAULT_ALLOWED_OPERATIONS
    allowed_outcome_classes: frozenset[str] = DEFAULT_ALLOWED_OUTCOMES
    allowed_shapes: frozenset[str] = frozenset({"api", "ui"})
    max_payload_bytes: int = 32768
    max_steps: int = 16
    intake_enabled: bool = True
    allow_production_replay: bool = False


@dataclass(frozen=True)
class IncidentIntakeResult:
    """Outcome from attempting to sanitize and record one incident export."""

    accepted: bool
    incident: Incident | None
    reason: str = ""
    rejected_fields: tuple[str, ...] = ()
    needs_oracle: bool = False


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_LOCKS_GUARD = threading.Lock()
_PATH_LOCKS: dict[Path, threading.RLock] = {}


def _path_lock(base: Path) -> threading.RLock:
    # IncidentStore already confines the absolute path. Keep the same key during mkdir.
    key = base
    with _LOCKS_GUARD:
        lock = _PATH_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _PATH_LOCKS[key] = lock
        return lock


def _atomic_write_json(path: Path, data: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        pending = Path(tmp) / "pending"
        pending.write_bytes(raw)
        for attempt in range(8):
            try:
                os.replace(pending, path)
                return
            except PermissionError:
                if attempt == 7:
                    raise
                time.sleep(0.01 * (attempt + 1))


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


def contains_secret_or_credential(text: str) -> bool:
    """Return True if text matches credential, private key, JWT, or auth header patterns."""
    if not text:
        return False
    return any(pattern.search(text) for pattern in _CREDENTIAL_PATTERNS)


def contains_executable_text(text: str) -> bool:
    """Return True if text carries script, eval, SQLi, shell, NUL, or prompt-injection tokens."""
    if "\x00" in text:
        return True
    return any(pattern.search(text) for pattern in _EXECUTABLE_PATTERNS)


def _iter_strings(obj: Any) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, Mapping):
        out: list[str] = []
        for k, v in obj.items():
            out.append(str(k))
            out.extend(_iter_strings(v))
        return out
    if isinstance(obj, (list, tuple)):
        out = []
        for item in obj:
            out.extend(_iter_strings(item))
        return out
    return []


def sanitize_customer_inputs(raw_inputs: Mapping[str, Any], seed_id: str) -> tuple[tuple[str, str], ...]:
    """Replace customer field values with deterministic synthetic fixture placeholders."""
    pairs: list[tuple[str, str]] = []
    for key in sorted(raw_inputs):
        safe_key = re.sub(r"[^a-z0-9_]", "_", str(key).strip().lower())[:32] or "field"
        raw_val = redact_text(str(raw_inputs[key]))
        token = hashlib.sha256(f"{seed_id}|{safe_key}|{raw_val}".encode("utf-8")).hexdigest()[:8]
        pairs.append((safe_key, f"synth_{safe_key}_{token}"))
    return tuple(pairs)


def _compute_signature(project: str, shape: str, operation: str, outcome: str, steps: Sequence[str]) -> str:
    seed = "|".join([project, shape, operation, outcome, *steps])
    return "sig-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:20]


def _validate_raw_payload(
    raw: Mapping[str, Any],
    policy: SanitizerPolicy,
) -> tuple[str, tuple[str, ...]]:
    encoded = json.dumps(raw, ensure_ascii=False, sort_keys=True).encode("utf-8")
    if len(encoded) > policy.max_payload_bytes:
        return "oversized_payload", ("payload",)
    unknown = sorted(set(raw.keys()) - ALLOWED_INPUT_FIELDS)
    if unknown:
        if any(_PROD_REPLAY_RE.search(str(k)) or _PROD_REPLAY_RE.search(str(raw[k])) for k in unknown):
            return "production_replay_forbidden", tuple(unknown)
        return "unknown_fields", tuple(unknown)
    for text in _iter_strings(raw):
        if contains_secret_or_credential(text):
            return "credential_detected", ()
        if contains_executable_text(text):
            return "executable_text_rejected", ()
    operation = str(raw.get("operation", "")).strip()
    if not policy.allow_production_replay and _PROD_REPLAY_RE.search(operation):
        return "production_replay_forbidden", ("operation",)
    expected_behavior = str(raw.get("expected_behavior") or "")
    if expected_behavior and any(pattern.search(expected_behavior) for pattern in _PII_PATTERNS):
        return "pii_detected", ("expected_behavior",)
    return _validate_normalized_fields(raw, policy)


def _validate_normalized_fields(
    raw: Mapping[str, Any],
    policy: SanitizerPolicy,
) -> tuple[str, tuple[str, ...]]:
    inc_id = str(raw.get("incident_id", "")).strip()
    if not _ID_RE.match(inc_id):
        return "invalid_incident_id", ("incident_id",)
    proj = str(raw.get("project", "")).strip()
    if proj != policy.project:
        return "project_mismatch", ("project",)
    build = str(raw.get("build", "")).strip()
    if not _BUILD_RE.match(build):
        return "invalid_build", ("build",)
    contract_id = str(raw.get("contract_id", "")).strip()
    if not _ID_RE.match(contract_id):
        return "invalid_contract_id", ("contract_id",)
    shape = str(raw.get("shape", "")).strip().lower()
    if shape not in policy.allowed_shapes:
        return "unsupported_shape", ("shape",)
    operation = str(raw.get("operation", "")).strip()
    if operation not in policy.allowed_operations:
        return "unsupported_operation", ("operation",)
    outcome = str(raw.get("outcome_class", "")).strip().lower()
    if outcome not in policy.allowed_outcome_classes:
        return "unsupported_outcome", ("outcome_class",)
    steps = raw.get("trace_steps", [])
    if not isinstance(steps, list) or not (1 <= len(steps) <= policy.max_steps):
        return "invalid_trace_steps", ("trace_steps",)
    if not all(isinstance(s, str) and _SAFE_TOKEN_RE.match(s.strip()) for s in steps):
        return "invalid_trace_steps", ("trace_steps",)
    if not policy.allow_production_replay and any(_PROD_REPLAY_RE.search(s) for s in steps):
        return "production_replay_forbidden", ("trace_steps",)
    inputs = raw.get("customer_inputs", {})
    if not isinstance(inputs, Mapping):
        return "invalid_customer_inputs", ("customer_inputs",)
    return "", ()


def _correlate_issue_key(
    raw: Mapping[str, Any],
    project: str,
    issue_links: Sequence[IssueLink] | None,
) -> str | None:
    fp = str(raw.get("issue_fingerprint") or "").strip()
    if fp and issue_links:
        for link in issue_links:
            if link.fingerprint == fp and link.project in ("", project) and link.issue_key:
                return link.issue_key
    explicit = str(raw.get("issue_key") or "").strip()
    if explicit and _ID_RE.match(explicit):
        return explicit
    return None


def _incident_from_dict(data: Mapping[str, Any]) -> Incident:
    raw_inputs = data.get("synthetic_inputs", [])
    pairs = tuple((str(pair[0]), str(pair[1])) for pair in raw_inputs if isinstance(pair, (list, tuple)) and len(pair) == 2)
    return Incident(
        incident_id=str(data["incident_id"]),
        build=str(data["build"]),
        contract_id=str(data["contract_id"]),
        signature=str(data["signature"]),
        project=str(data.get("project", "")),
        shape=str(data.get("shape", "")),
        operation=str(data.get("operation", "")),
        outcome_class=str(data.get("outcome_class", "")),
        synthetic_inputs=pairs,
        expected_behavior=str(data.get("expected_behavior", "")),
        issue_key=str(data["issue_key"]) if data.get("issue_key") else None,
        needs_oracle=bool(data.get("needs_oracle", False)),
        source_digest=str(data.get("source_digest", "")),
        recorded_utc=str(data.get("recorded_utc", "")),
    )


def _incident_to_dict(incident: Incident) -> dict[str, Any]:
    payload = asdict(incident)
    payload["synthetic_inputs"] = [[k, v] for k, v in incident.synthetic_inputs]
    return payload


class IncidentStore:
    """Durable, project-scoped store for sanitized incidents and intake kill switches."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()
        self.base = confined(self.root, INCIDENTS_REL)
        self.store_path = self.base / _STORE_FILE
        self.audit_path = self.base / _AUDIT_FILE
        self.control_path = self.base / _CONTROL_FILE
        self.quarantine_path = self.base / _QUARANTINE_FILE

    def is_intake_disabled(self) -> bool:
        ctl = _load_json(self.control_path, {"intake_enabled": True})
        return not bool(ctl.get("intake_enabled", True))

    def set_intake_enabled(self, enabled: bool) -> dict[str, Any]:
        with _path_lock(self.base):
            ctl = {"intake_enabled": bool(enabled), "updated_utc": _utc_now()}
            _atomic_write_json(self.control_path, ctl)
            _append_jsonl_lf(self.audit_path, {"action": "intake_toggle", "intake_enabled": bool(enabled), "ts": ctl["updated_utc"]})
            return ctl

    def is_quarantined_or_revoked(self, incident_id: str) -> bool:
        with _path_lock(self.base):
            data = _load_json(self.quarantine_path, {"items": {}})
            item = data.get("items", {}).get(incident_id)
            return isinstance(item, dict) and item.get("state") in ("quarantined", "revoked")

    def quarantine_incident(self, incident_id: str, reason: str = "manual", *, project: str = "") -> dict[str, Any]:
        if not _ID_RE.match(incident_id):
            raise ValueError(f"Invalid incident_id: {incident_id}")
        with _path_lock(self.base):
            store = _load_json(self.store_path, {"incidents": {}})
            existing_proj = str((store.get("incidents", {}).get(incident_id) or {}).get("project") or "")
            data = _load_json(self.quarantine_path, {"items": {}})
            items = dict(data.get("items", {}))
            items[incident_id] = {
                "state": "quarantined",
                "project": project or existing_proj,
                "reason": redact_text(reason)[:120],
                "updated_utc": _utc_now(),
            }
            _atomic_write_json(self.quarantine_path, {"items": items})
            _append_jsonl_lf(self.audit_path, {"action": "quarantine", "incident_id": incident_id, "ts": _utc_now()})
            return {"incident_id": incident_id, "quarantined": True, "reason": items[incident_id]["reason"]}

    def revoke_derived(self, incident_id: str, *, project: str = "") -> dict[str, Any]:
        if not _ID_RE.match(incident_id):
            raise ValueError(f"Invalid incident_id: {incident_id}")
        with _path_lock(self.base):
            store = _load_json(self.store_path, {"incidents": {}})
            incidents = dict(store.get("incidents", {}))
            existing_proj = str((incidents.get(incident_id) or {}).get("project") or "")
            data = _load_json(self.quarantine_path, {"items": {}})
            items = dict(data.get("items", {}))
            items[incident_id] = {
                "state": "revoked",
                "project": project or existing_proj,
                "reason": "derived_data_revoked",
                "updated_utc": _utc_now(),
            }
            _atomic_write_json(self.quarantine_path, {"items": items})
            removed = incidents.pop(incident_id, None) is not None
            _atomic_write_json(self.store_path, {"incidents": incidents})
            _append_jsonl_lf(self.audit_path, {"action": "revoke", "incident_id": incident_id, "removed": removed, "ts": _utc_now()})
            return {"incident_id": incident_id, "revoked": True, "removed_record": removed}

    def ingest(
        self,
        raw: Mapping[str, Any],
        policy: SanitizerPolicy,
        *,
        issue_links: Sequence[IssueLink] | None = None,
        oracle_catalog: Mapping[str, str] | None = None,
    ) -> IncidentIntakeResult:
        """Validate, sanitize, correlate and persist one incident export."""
        label(policy.project)
        with _path_lock(self.base):
            if not policy.intake_enabled or self.is_intake_disabled():
                return IncidentIntakeResult(accepted=False, incident=None, reason="intake_disabled")
            reason, bad_fields = _validate_raw_payload(raw, policy)
            if reason:
                return IncidentIntakeResult(accepted=False, incident=None, reason=reason, rejected_fields=bad_fields)

            inc_id = str(raw["incident_id"]).strip()
            if self.is_quarantined_or_revoked(inc_id):
                return IncidentIntakeResult(accepted=False, incident=None, reason="incident_revoked_or_quarantined")
            store = _load_json(self.store_path, {"incidents": {}})
            incidents = dict(store.get("incidents", {}))
            if inc_id in incidents:
                return IncidentIntakeResult(accepted=False, incident=None, reason="duplicate_incident")

            shape = str(raw["shape"]).strip().lower()
            operation = str(raw["operation"]).strip()
            outcome = str(raw["outcome_class"]).strip().lower()
            steps = tuple(str(s).strip() for s in raw["trace_steps"])
            contract_id = str(raw["contract_id"]).strip()
            raw_expected = str(raw.get("expected_behavior") or "").strip()
            if not raw_expected and oracle_catalog:
                raw_expected = str(oracle_catalog.get(contract_id) or "").strip()
                if contains_secret_or_credential(raw_expected) or contains_executable_text(raw_expected):
                    return IncidentIntakeResult(accepted=False, incident=None, reason="executable_text_rejected")
            needs_oracle = not bool(raw_expected)
            digest = hashlib.sha256(
                json.dumps(raw, sort_keys=True, ensure_ascii=True).encode("utf-8")
            ).hexdigest()
            incident = Incident(
                incident_id=inc_id,
                build=str(raw["build"]).strip(),
                contract_id=contract_id,
                signature=_compute_signature(policy.project, shape, operation, outcome, steps),
                project=policy.project,
                shape=shape,
                operation=operation,
                outcome_class=outcome,
                synthetic_inputs=sanitize_customer_inputs(raw.get("customer_inputs", {}), inc_id),
                expected_behavior=raw_expected,
                issue_key=_correlate_issue_key(raw, policy.project, issue_links),
                needs_oracle=needs_oracle,
                source_digest=digest,
                recorded_utc=_utc_now(),
            )
            incidents[inc_id] = _incident_to_dict(incident)
            _atomic_write_json(self.store_path, {"incidents": incidents})
            _append_jsonl_lf(self.audit_path, {"action": "ingest", "incident_id": inc_id, "project": policy.project, "needs_oracle": needs_oracle, "ts": incident.recorded_utc})
            return IncidentIntakeResult(accepted=True, incident=incident, needs_oracle=needs_oracle)

    def list_incidents(self, *, project: str | None = None) -> list[Incident]:
        if not self.store_path.is_file():
            return []
        raw_map = _load_json(self.store_path, {"incidents": {}}).get("incidents", {})
        items = [_incident_from_dict(v) for v in raw_map.values() if isinstance(v, Mapping)]
        if project is not None:
            items = [i for i in items if i.project == project]
        return sorted(items, key=lambda item: item.incident_id)

    def get_incident(self, incident_id: str) -> Incident | None:
        if not self.store_path.is_file():
            return None
        entry = _load_json(self.store_path, {"incidents": {}}).get("incidents", {}).get(incident_id)
        return _incident_from_dict(entry) if isinstance(entry, Mapping) else None

    def status(self, *, project: str | None = None) -> dict[str, Any]:
        """Return strictly read-only intake summary without creating any files."""
        items = self.list_incidents(project=project)
        q_items = _load_json(self.quarantine_path, {"items": {}}).get("items", {}) if self.quarantine_path.is_file() else {}
        scoped_q = [
            v for v in q_items.values()
            if isinstance(v, dict) and (project is None or v.get("project") == project)
        ]
        quarantined = sum(1 for v in scoped_q if v.get("state") == "quarantined")
        revoked = sum(1 for v in scoped_q if v.get("state") == "revoked")
        intake_enabled = not self.is_intake_disabled() if self.control_path.is_file() else True
        return {
            "project": project or "all",
            "total": len(items),
            "needs_oracle": sum(1 for i in items if i.needs_oracle),
            "quarantined": quarantined,
            "revoked": revoked,
            "intake_enabled": intake_enabled,
        }
