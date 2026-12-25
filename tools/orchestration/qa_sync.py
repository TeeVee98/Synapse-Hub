# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Offline-first QA evidence replication, durable outbox and commutative projections."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import threading
import time
from typing import Any, Mapping, Sequence
import urllib.error
import urllib.request

from tools.orchestration.qa_execution import confined
from tools.orchestration.qa_service import (
    ALLOWED_EVENT_KINDS,
    SharedEvidenceService,
    canonical_digest,
    create_http_server,
    enforce_backlog_cap,
    sign_event,
    sign_request,
    validate_event_payload,
)
from tools.orchestration.qa_shards import label

_SYNC_REL = ".synapse/runtime/qa/sync"
_BINDING_FILE = "binding.json"
_OUTBOX_FILE = "outbox.jsonl"
_SENT_FILE = "sent.jsonl"
_CONFLICTS_FILE = "conflicts.jsonl"
_REPLICA_FILE = "replica.jsonl"
_STATE_FILE = "state.json"
_PROJECTION_FILE = "projection.json"
_RETRIES_FILE = "retries.json"
_LOCAL_QA_REL = ".synapse/runtime/qa"
_DEFAULT_STALENESS_S = 300


@dataclass(frozen=True)
class ReplicaState:
    """Observable synchronization status and freshness receipt for one replica."""

    cursor: str
    pending: int
    conflicts: int
    lag_ms: int
    project: str = ""
    watermark: int = 0
    stale: bool = False
    last_sync_utc: str = ""


def _utc_iso(ts: float | None = None) -> str:
    value = time.time() if ts is None else ts
    return datetime.fromtimestamp(value, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sync_dir(root: Path) -> Path:
    return confined(root, _SYNC_REL)


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        pending = Path(tmp) / "pending"
        pending.write_bytes(raw)
        os.replace(pending, path)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _append_jsonl_many(path: Path, entries: Sequence[dict[str, Any]]) -> None:
    if not entries:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = "".join(
        json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"
        for entry in entries
    )
    with path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(lines)


def _append_jsonl(path: Path, entry: dict[str, Any]) -> None:
    _append_jsonl_many(path, (entry,))


def load_binding(root: Path) -> dict[str, Any] | None:
    """Read project sync binding without creating any directories or files."""
    path = Path(root).resolve() / _SYNC_REL / _BINDING_FILE
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def bind_project(
    root: Path,
    project: str,
    service_dir: Path,
    principal: str,
    key_id: str,
    *,
    max_staleness_s: int = _DEFAULT_STALENESS_S,
) -> dict[str, Any]:
    """Bind a workspace to one authorized shared evidence project."""
    label(project)
    label(principal)
    label(key_id)
    if type(max_staleness_s) is not int or max_staleness_s < 1:
        raise ValueError("Invalid max_staleness_s")
    binding = {
        "schema": 1,
        "project": project,
        "service_dir": str(Path(service_dir).resolve()),
        "principal": principal,
        "key_id": key_id,
        "max_staleness_s": max_staleness_s,
        "bound_utc": _utc_iso(),
    }
    _atomic_write_json(_sync_dir(root) / _BINDING_FILE, binding)
    return binding


def _require_binding(root: Path) -> dict[str, Any]:
    binding = load_binding(root)
    if binding is None:
        raise ValueError("Project sync is not bound; run qa sync --action bind first")
    return binding


def enqueue_event(
    root: Path,
    kind: str,
    payload: dict[str, Any],
    *,
    event_id: str | None = None,
    schema_ver: int = 2,
) -> dict[str, Any]:
    """Validate and durably enqueue one permitted evidence event in the local outbox."""
    binding = _require_binding(root)
    if kind not in ALLOWED_EVENT_KINDS:
        raise ValueError(f"Unsupported event kind: {kind}")
    validate_event_payload(kind, payload)
    digest = canonical_digest(payload)
    eid = label(event_id) if event_id is not None else f"evt-{digest[:24]}"
    entry = {
        "project": str(binding["project"]),
        "event_id": eid,
        "kind": kind,
        "schema_ver": int(schema_ver),
        "payload": payload,
        "payload_digest": digest,
        "enqueued_utc": _utc_iso(),
    }
    _append_jsonl(_sync_dir(root) / _OUTBOX_FILE, entry)
    return entry


def _sanitize_run_report(run_id: str, report: dict[str, Any]) -> dict[str, Any]:
    counts = report.get("counts") or {}
    return {
        "run_id": run_id,
        "status": str(report.get("status", "unknown")),
        "schema": int(report.get("schema", 1)),
        "env": str(report.get("env", "default")),
        "revision": str(report.get("revision", "unknown")),
        "counts": {
            "passed": int(counts.get("passed", 0)),
            "failed": int(counts.get("failed", 0)),
            "skipped": int(counts.get("skipped", 0)),
        },
        "file_count": len(report.get("results") or []),
    }


def enqueue_local_evidence(root: Path) -> int:
    """Safely convert immutable local reports and triage entries into outbox events."""
    _require_binding(root)
    qa_dir = Path(root).resolve() / _LOCAL_QA_REL
    if not qa_dir.is_dir():
        return 0
    existing_ids = {str(r["event_id"]) for r in _read_jsonl(_sync_dir(root) / _OUTBOX_FILE)}
    added = 0
    for path in sorted(qa_dir.glob("*.json")):
        if "-" not in path.stem:
            continue
        report = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(report, dict) or "status" not in report:
            continue
        eid = f"run-{path.stem}"
        if eid in existing_ids:
            continue
        enqueue_event(root, "run_summary", _sanitize_run_report(path.stem, report), event_id=eid)
        existing_ids.add(eid)
        added += 1
    ledger = qa_dir / "triage_ledger.jsonl"
    for row in _read_jsonl(ledger):
        tid = str(row.get("triage_id", "")).strip()
        if not tid:
            continue
        eid = f"tri-{tid}"
        if eid in existing_ids:
            continue
        clean = {
            "triage_id": tid,
            "run_id": str(row.get("run_id", "")),
            "target_type": str(row.get("target_type", "file")),
            "target_id": str(row.get("target_id", "")),
            "label": str(row.get("label", "unknown")),
            "reviewer": str(row.get("reviewer", "local")),
        }
        if row.get("supersedes"):
            clean["supersedes"] = str(row["supersedes"])
        enqueue_event(root, "triage_feedback", clean, event_id=eid)
        existing_ids.add(eid)
        added += 1
    return added


def _outbox_pending_entries(folder: Path) -> list[dict[str, Any]]:
    sent_keys = {f"{r['event_id']}:{r['payload_digest']}" for r in _read_jsonl(folder / _SENT_FILE)}
    conflict_keys = {f"{r['event_id']}:{r['payload_digest']}" for r in _read_jsonl(folder / _CONFLICTS_FILE)}
    done = sent_keys | conflict_keys
    pending: list[dict[str, Any]] = []
    for entry in _read_jsonl(folder / _OUTBOX_FILE):
        key = f"{entry['event_id']}:{entry['payload_digest']}"
        if key not in done:
            pending.append(entry)
    return pending


def _load_retries(folder: Path) -> dict[str, int]:
    path = folder / _RETRIES_FILE
    if not path.is_file():
        return {}
    return {str(k): int(v) for k, v in json.loads(path.read_text(encoding="utf-8")).items()}


def _prepare_outbox_chunk(
    chunk: Sequence[dict[str, Any]],
    retries: dict[str, int],
    max_retries: int,
    *,
    key: bytes,
    project: str,
    principal: str,
    key_id: str,
) -> tuple[list[tuple[dict[str, Any], str, dict[str, Any]]], int]:
    eligible: list[tuple[dict[str, Any], str, dict[str, Any]]] = []
    exhausted = 0
    for entry in chunk:
        rkey = f"{entry['event_id']}:{entry['payload_digest']}"
        if retries.get(rkey, 0) >= max_retries:
            exhausted += 1
            continue
        sig = sign_event(
            key, project, str(entry["event_id"]), str(entry["kind"]),
            int(entry["schema_ver"]), principal, key_id, str(entry["payload_digest"]),
        )
        eligible.append((
            entry, rkey,
            {
                "event_id": str(entry["event_id"]),
                "kind": str(entry["kind"]),
                "schema_ver": int(entry["schema_ver"]),
                "payload": dict(entry["payload"]),
                "signature": sig,
            },
        ))
    return eligible, exhausted


def _flush_outbox_fallback(
    folder: Path,
    service: SharedEvidenceService,
    *,
    project: str,
    principal: str,
    key_id: str,
    eligible: Sequence[tuple[dict[str, Any], str, dict[str, Any]]],
    retries: dict[str, int],
) -> tuple[int, int, int]:
    pushed = duplicates = conflicts = 0
    for entry, rkey, item in eligible:
        try:
            receipt = service.append(
                project, item["event_id"], item["kind"], item["schema_ver"],
                principal, key_id, item["payload"], item["signature"],
            )
        except ValueError as exc:
            if "conflict" in str(exc).lower():
                _append_jsonl(folder / _CONFLICTS_FILE, {**entry, "reason": str(exc), "at_utc": _utc_iso()})
                conflicts += 1
                continue
            retries[rkey] = retries.get(rkey, 0) + 1
            _atomic_write_json(folder / _RETRIES_FILE, retries)
            raise
        except PermissionError:
            retries[rkey] = retries.get(rkey, 0) + 1
            _atomic_write_json(folder / _RETRIES_FILE, retries)
            raise
        _append_jsonl(
            folder / _SENT_FILE,
            {"event_id": receipt.event_id, "payload_digest": receipt.digest, "sequence": receipt.sequence},
        )
        duplicates += int(receipt.duplicate)
        pushed += int(not receipt.duplicate)
    return pushed, duplicates, conflicts


def flush_outbox(
    root: Path,
    service: SharedEvidenceService,
    *,
    key: bytes,
    batch_size: int = 500,
    max_retries: int = 3,
    fail_after_batches: int | None = None,
) -> dict[str, int]:
    """Push pending outbox entries with idempotent replay, conflict logging and retry caps."""
    if type(batch_size) is not int or batch_size < 1:
        raise ValueError("Invalid batch_size")
    binding = _require_binding(root)
    folder = _sync_dir(root)
    project, principal, key_id = str(binding["project"]), str(binding["principal"]), str(binding["key_id"])
    pending = _outbox_pending_entries(folder)
    if not pending:
        return {"pushed": 0, "duplicates": 0, "conflicts": 0, "pending": 0}
    retries = _load_retries(folder)
    pushed = duplicates = conflicts = exhausted = batches = 0
    for start in range(0, len(pending), batch_size):
        if fail_after_batches is not None and batches >= fail_after_batches:
            raise RuntimeError("Upload interrupted mid-batch")
        eligible, chunk_exhausted = _prepare_outbox_chunk(
            pending[start : start + batch_size], retries, max_retries,
            key=key, project=project, principal=principal, key_id=key_id,
        )
        exhausted += chunk_exhausted
        if eligible:
            try:
                receipts = service.append_batch(
                    project, [item for _, _, item in eligible], producer=principal, key_id=key_id
                )
            except (ValueError, PermissionError):
                p, d, c = _flush_outbox_fallback(
                    folder, service, project=project, principal=principal,
                    key_id=key_id, eligible=eligible, retries=retries,
                )
                pushed, duplicates, conflicts = pushed + p, duplicates + d, conflicts + c
            else:
                _append_jsonl_many(
                    folder / _SENT_FILE,
                    [{"event_id": r.event_id, "payload_digest": r.digest, "sequence": r.sequence} for r in receipts],
                )
                duplicates += sum(1 for r in receipts if r.duplicate)
                pushed += sum(1 for r in receipts if not r.duplicate)
        batches += 1
    result = {
        "pushed": pushed, "duplicates": duplicates,
        "conflicts": conflicts, "pending": len(_outbox_pending_entries(folder)),
    }
    if exhausted:
        result["exhausted"] = exhausted
    return result


def pull_updates(
    root: Path,
    service: SharedEvidenceService,
    *,
    key: bytes,
    limit: int = 1000,
    now: float | None = None,
) -> dict[str, Any]:
    """Pull missing append-only project events into the local replica log."""
    binding = _require_binding(root)
    folder = _sync_dir(root)
    project = str(binding["project"])
    principal = str(binding["principal"])
    key_id = str(binding["key_id"])
    state_path = folder / _STATE_FILE
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.is_file() else {}
    cursor = int(state.get("cursor", 0))
    seen_ids = {str(r["event_id"]) for r in _read_jsonl(folder / _REPLICA_FILE)}
    pulled = 0
    watermark = cursor
    while True:
        req_path = f"/v1/projects/{project}/events?cursor={cursor}&limit={limit}"
        sig = sign_request(key, "GET", req_path, b"")
        page = service.pull(project, principal=principal, key_id=key_id, signature=sig, cursor=cursor, limit=limit)
        watermark = int(page["watermark"])
        events = page["events"]
        new_events: list[dict[str, Any]] = []
        for ev in events:
            if str(ev["event_id"]) not in seen_ids:
                new_events.append(ev)
                seen_ids.add(str(ev["event_id"]))
                pulled += 1
        _append_jsonl_many(folder / _REPLICA_FILE, new_events)
        cursor = int(page["next_cursor"])
        if len(events) < limit:
            break
    ts = time.time() if now is None else now
    _atomic_write_json(
        state_path,
        {"cursor": cursor, "watermark": watermark, "last_sync_ts": ts, "last_sync_utc": _utc_iso(ts)},
    )
    return {"pulled": pulled, "cursor": cursor, "watermark": watermark}


def _resolve_triage(triage_events: list[dict[str, Any]], tombstones: set[str]) -> tuple[dict[str, Any], int]:
    superseded: set[str] = set()
    by_target: dict[str, list[dict[str, Any]]] = {}
    for ev in triage_events:
        if str(ev["event_id"]) in tombstones:
            continue
        payload = ev["payload"]
        sup = payload.get("supersedes")
        if sup:
            superseded.add(str(sup))
        target_key = f"{payload.get('run_id', '')}:{payload.get('target_type', '')}:{payload.get('target_id', '')}"
        by_target.setdefault(target_key, []).append(payload)
    resolved: dict[str, Any] = {}
    conflicts = 0
    for target_key in sorted(by_target):
        heads = [p for p in by_target[target_key] if str(p.get("triage_id", "")) not in superseded]
        if not heads:
            continue
        labels = sorted({str(p.get("label", "unknown")) for p in heads})
        has_conflict = len(labels) > 1
        if has_conflict:
            conflicts += 1
        resolved[target_key] = {
            "effective_label": "unknown" if has_conflict else labels[0],
            "conflict": has_conflict,
            "heads": sorted(str(p.get("triage_id", "")) for p in heads),
            "labels": labels,
        }
    return resolved, conflicts


def _collect_projection_buckets(
    ordered: list[dict[str, Any]],
    tomb_set: set[str],
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    runs: dict[str, Any] = {}
    triage_events: list[dict[str, Any]] = []
    repairs: dict[str, Any] = {}
    models: dict[str, Any] = {}
    for ev in ordered:
        kind = ev["kind"]
        payload = ev["payload"]
        eid = str(ev["event_id"])
        if kind == "run_summary":
            runs.setdefault(str(payload.get("run_id", eid)), payload)
            continue
        if kind == "triage_feedback":
            triage_events.append(ev)
            continue
        if eid in tomb_set:
            continue
        if kind == "repair_outcome":
            repairs[eid] = payload
            continue
        if kind == "model_card":
            models[str(payload.get("model_id", eid))] = payload
    return runs, triage_events, repairs, models


def rebuild_projection(root: Path) -> dict[str, Any]:
    """Rebuild the commutative deterministic replica projection from local replica events."""
    folder = _sync_dir(root)
    raw_events = _read_jsonl(folder / _REPLICA_FILE)
    unique: dict[str, dict[str, Any]] = {}
    for ev in raw_events:
        eid = str(ev["event_id"])
        if eid not in unique:
            unique[eid] = ev
        elif unique[eid]["payload_digest"] != ev["payload_digest"]:
            raise ValueError(f"Replica conflict for event '{eid}'")
    ordered = sorted(unique.values(), key=lambda e: (str(e["event_id"]), str(e["payload_digest"])))
    tombstones = sorted(
        str(e["payload"]["target_event_id"])
        for e in ordered
        if e["kind"] == "tombstone" and e["payload"].get("target_event_id")
    )
    tomb_set = set(tombstones)
    runs, triage_events, repairs, models = _collect_projection_buckets(ordered, tomb_set)
    triage, triage_conflicts = _resolve_triage(triage_events, tomb_set)
    projection = {
        "runs": dict(sorted(runs.items())),
        "triage": triage,
        "repairs": dict(sorted(repairs.items())),
        "models": dict(sorted(models.items())),
        "tombstones": tombstones,
        "conflicts": triage_conflicts,
    }
    _atomic_write_json(folder / _PROJECTION_FILE, projection)
    return projection


def replica_status(
    root: Path,
    service: SharedEvidenceService | None = None,
    *,
    key: bytes | None = None,
    now: float | None = None,
) -> ReplicaState:
    """Compute read-only replica freshness and conflict counters."""
    binding = load_binding(root)
    if binding is None:
        return ReplicaState(cursor="0", pending=0, conflicts=0, lag_ms=0, stale=True)
    folder = Path(root).resolve() / _SYNC_REL
    state_path = folder / _STATE_FILE
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.is_file() else {}
    cursor = int(state.get("cursor", 0))
    watermark = int(state.get("watermark", cursor))
    if service is not None and key is not None:
        wm_sig = sign_request(key, "GET", f"/v1/projects/{binding['project']}/watermark", b"")
        watermark = service.watermark(
            str(binding["project"]),
            principal=str(binding["principal"]),
            key_id=str(binding["key_id"]),
            signature=wm_sig,
        )
    pending = len(_outbox_pending_entries(folder)) if folder.is_dir() else 0
    conflicts = len(_read_jsonl(folder / _CONFLICTS_FILE)) if folder.is_dir() else 0
    last_ts = float(state.get("last_sync_ts", 0.0))
    current_ts = time.time() if now is None else now
    lag_ms = max(0, int((current_ts - last_ts) * 1000)) if last_ts > 0.0 else 0
    max_lag_ms = int(binding.get("max_staleness_s", _DEFAULT_STALENESS_S)) * 1000
    stale = last_ts <= 0.0 or pending > 0 or cursor < watermark or lag_ms > max_lag_ms
    return ReplicaState(
        cursor=str(cursor),
        pending=pending,
        conflicts=conflicts,
        lag_ms=lag_ms,
        project=str(binding["project"]),
        watermark=watermark,
        stale=stale,
        last_sync_utc=str(state.get("last_sync_utc", "")),
    )


def sync_replica(
    root: Path,
    service: SharedEvidenceService,
    *,
    key: bytes,
    now: float | None = None,
    batch_size: int = 500,
) -> ReplicaState:
    """Push outbox, pull remote events, rebuild projection and return ReplicaState."""
    flush_outbox(root, service, key=key, batch_size=batch_size)
    pull_updates(root, service, key=key, now=now)
    rebuild_projection(root)
    return replica_status(root, service, key=key, now=now)


def can_attest_release(state: ReplicaState) -> tuple[bool, str]:
    """Fail closed when a replica is unbound, pending, conflicted or stale."""
    if not state.project:
        return False, "unbound_replica"
    if state.conflicts > 0:
        return False, "unresolved_conflicts"
    if state.pending > 0:
        return False, "pending_outbox"
    if int(state.cursor) < state.watermark:
        return False, "behind_watermark"
    if state.stale:
        return False, "stale_replica"
    return True, "fresh"


def check_replica_for_tracker_mutation(state: ReplicaState | None) -> tuple[bool, str]:
    """Fail closed before external tracker mutations if replica state is missing or divergent."""
    if state is None:
        return False, "missing_replica"
    return can_attest_release(state)


def materialize_replica_knowledge(
    root: Path,
    *,
    now_utc: str | None = None,
    lake_path: Path | None = None,
) -> dict[str, Any]:
    """Materialize reviewed knowledge from the local replica log and optionally publish."""
    from tools.hub.federated_knowledge_lake import FederatedKnowledgeLake
    from tools.orchestration.qa_knowledge import materialize_knowledge, publish_to_lake

    binding = _require_binding(root)
    events = _read_jsonl(_sync_dir(root) / _REPLICA_FILE)
    view = materialize_knowledge(str(binding["project"]), events, now_utc=now_utc)
    published = 0
    if lake_path is not None:
        lake = FederatedKnowledgeLake(db_path=str(lake_path))
        published = publish_to_lake(view, lake)
    data = asdict(view)
    data["published"] = published
    return data


@dataclass(frozen=True)
class RecoveryTrial:
    """Measured outcome of a real loopback HTTP concurrency, privacy, and recovery trial."""

    candidate_sha: str
    evidence_digest: str
    status: str
    lost_events: int
    accepted_events: int = 0
    duplicates_absorbed: int = 0
    cross_project_leaks: int = 0
    secret_leaks: int = 0
    error_count: int = 0
    throughput_eps: float = 0.0
    hold_reasons: tuple[str, ...] = ()


def _http_post_event(
    port: int,
    project: str,
    *,
    principal: str,
    key_id: str,
    key: bytes,
    event_id: str,
    kind: str,
    payload: dict[str, Any],
) -> tuple[int, dict[str, Any]]:
    digest = canonical_digest(payload)
    sig = sign_event(key, project, event_id, kind, 1, principal, key_id, digest)
    body = json.dumps({
        "event_id": event_id,
        "kind": kind,
        "schema_ver": 1,
        "payload": payload,
        "signature": sig,
    }).encode("utf-8")
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/projects/{project}/events",
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Synapse-Principal": principal,
            "X-Synapse-Key-Id": key_id,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:  # validated loopback HTTP client (owner:@TeeVee98 review:2027-06-30)  # nosec B310
            return int(resp.status), json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        return int(exc.code), json.loads(raw) if raw.startswith("{") else {"error": raw}


def _http_probe_cross_project(port: int, project: str, *, principal: str, key_id: str, key: bytes) -> int:
    req_path = f"/v1/projects/{project}/events?cursor=0&limit=10"
    sig = sign_request(key, "GET", req_path, b"")
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{req_path}",
        method="GET",
        headers={
            "X-Synapse-Principal": principal,
            "X-Synapse-Key-Id": key_id,
            "X-Synapse-Signature": sig,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:  # validated loopback HTTP client (owner:@TeeVee98 review:2027-06-30)  # nosec B310
            return int(resp.status)
    except urllib.error.HTTPError as exc:
        return int(exc.code)


def _dispatch_trial_event(
    port: int,
    svc: SharedEvidenceService,
    *,
    keys: Mapping[str, tuple[str, bytes]],
    idx: int,
    item: Mapping[str, Any],
    simulate_disconnect: bool,
    revoke_after: int | None,
    accepted: int,
    revoked_once: bool,
    accepted_ids: set[str],
) -> tuple[int, int, int, int, bool]:
    client = str(item.get("client") or "alice")
    key_id, key = keys.get(client, keys["alice"])
    eid = str(item.get("event_id") or f"ev-{idx}")
    kind = str(item.get("kind") or "run_summary")
    payload = dict(item.get("payload") or {})
    duplicates = errors = secret_leaks = 0
    if simulate_disconnect and idx == 0:
        first_code, first_body = _http_post_event(
            port, "alpha", principal=client, key_id=key_id, key=key, event_id=eid, kind=kind, payload=payload
        )
        if first_code == 200 and first_body.get("accepted") is True and first_body.get("duplicate") is not True:
            accepted += 1
            accepted_ids.add(eid)
    code, body = _http_post_event(
        port, "alpha", principal=client, key_id=key_id, key=key, event_id=eid, kind=kind, payload=payload
    )
    if code != 200 or body.get("accepted") is not True:
        return accepted, duplicates, errors + 1, secret_leaks, revoked_once
    if "token" in payload:
        secret_leaks += 1
    if body.get("duplicate") is True:
        if not (simulate_disconnect and idx == 0):
            duplicates += 1
    else:
        accepted += 1
        accepted_ids.add(eid)
    if revoke_after is not None and not revoked_once and accepted >= revoke_after:
        svc.revoke_principal("alpha", "alice")
        revoked_once = True
    return accepted, duplicates, errors, secret_leaks, revoked_once


def run_http_recovery_trial(
    service_dir: Path,
    *,
    candidate_sha: str,
    evidence_digest: str,
    client_events: Sequence[Mapping[str, Any]],
    max_backlog: int = 1000,
    simulate_disconnect: bool = False,
    revoke_after: int | None = None,
) -> RecoveryTrial:
    """Exercise an isolated loopback HTTP service with dedup, revoke, privacy, and backlog cap."""
    reasons: list[str] = []
    if not enforce_backlog_cap(len(client_events), max_backlog=max_backlog):
        reasons.append("backlog_cap_exceeded")
    svc_key = os.urandom(32)
    keys = {"alice": ("ak1", os.urandom(32)), "bob": ("bk1", os.urandom(32))}
    carol_key = os.urandom(32)
    svc = SharedEvidenceService(Path(service_dir), service_key=svc_key)
    svc.register_principal("alpha", "alice", "writer", "ak1", keys["alice"][1])
    svc.register_principal("alpha", "bob", "writer", "bk1", keys["bob"][1])
    svc.register_principal("beta", "carol", "reader", "ck1", carol_key)
    server = create_http_server(svc, "127.0.0.1", 0)
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    accepted = duplicates = errors = cross_leaks = secret_leaks = 0
    accepted_ids: set[str] = set()
    t0 = time.monotonic()
    revoked_once = False
    try:
        for idx, item in enumerate(client_events):
            accepted, d_add, e_add, s_add, revoked_once = _dispatch_trial_event(
                port,
                svc,
                keys=keys,
                idx=idx,
                item=item,
                simulate_disconnect=simulate_disconnect,
                revoke_after=revoke_after,
                accepted=accepted,
                revoked_once=revoked_once,
                accepted_ids=accepted_ids,
            )
            duplicates += d_add
            errors += e_add
            secret_leaks += s_add
        if _http_probe_cross_project(port, "alpha", principal="carol", key_id="ck1", key=carol_key) == 200:
            cross_leaks += 1
        persisted = svc.backlog_status("alpha")["events"]
        lost = max(0, len(accepted_ids) - persisted)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
        svc.close()
    elapsed = max(time.monotonic() - t0, 1e-6)
    status = "hold" if (reasons or lost > 0 or cross_leaks > 0 or secret_leaks > 0) else "passed"
    return RecoveryTrial(
        candidate_sha=str(candidate_sha),
        evidence_digest=str(evidence_digest),
        status=status,
        lost_events=lost,
        accepted_events=accepted,
        duplicates_absorbed=duplicates,
        cross_project_leaks=cross_leaks,
        secret_leaks=secret_leaks,
        error_count=errors,
        throughput_eps=round(accepted / elapsed, 2),
        hold_reasons=tuple(reasons),
    )
