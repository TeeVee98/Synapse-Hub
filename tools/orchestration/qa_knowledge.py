# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Project-scoped materialization of reviewed QA knowledge with lineage and expiry."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
from typing import Any, Mapping, Sequence

from tools.hub.federated_knowledge_lake import FederatedKnowledgeLake
from tools.orchestration.qa_service import validate_event_payload
from tools.orchestration.qa_shards import label, timestamp

ALLOWED_KNOWLEDGE_DOMAINS = frozenset({
    "flaky_trend",
    "verified_repair",
    "failure_cluster",
    "model_card",
})
_DEFAULT_TTL_DAYS = 90


@dataclass(frozen=True)
class KnowledgeEntry:
    """One reviewed, expiring project-scoped knowledge summary."""

    entry_id: str
    project: str
    domain: str
    knowledge_key: str
    summary: dict[str, Any]
    source_event_id: str
    recorded_utc: str
    expires_utc: str


@dataclass(frozen=True)
class KnowledgeView:
    """Derived knowledge snapshot for one project scope."""

    scope: str
    version: int
    lessons: int
    withdrawn: int
    project: str = ""
    expired: int = 0
    digest: str = ""
    entries: tuple[dict[str, Any], ...] = ()


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _expires_at(recorded_utc: str, ttl_days: int) -> str:
    base = datetime.fromtimestamp(timestamp(recorded_utc), tz=timezone.utc)
    return (base + timedelta(days=ttl_days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _entry_id(project: str, domain: str, key: str, source_event_id: str) -> str:
    raw = json.dumps([project, domain, key, source_event_id], separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _extract_candidate(
    project: str,
    event: Mapping[str, Any],
    superseded: set[str],
) -> tuple[str, str, dict[str, Any]] | None:
    kind = str(event.get("kind", ""))
    payload = event.get("payload")
    if not isinstance(payload, dict):
        return None
    if kind == "run_summary":
        trend = payload.get("flaky_trend")
        if not isinstance(trend, dict) or not trend.get("case_id"):
            return None
        return "flaky_trend", str(trend["case_id"]), {
            "case_id": str(trend["case_id"]),
            "state": str(trend.get("state", "insufficient")),
            "flips": int(trend.get("flips", 0)),
            "support": int(trend.get("support", 0)),
            "env": str(payload.get("env", "default")),
            "revision": str(payload.get("revision", "unknown")),
        }
    if kind == "repair_outcome":
        if payload.get("verified") is not True:
            return None
        patch_hash = str(payload.get("patch_hash", "")).strip()
        if not patch_hash:
            return None
        return "verified_repair", patch_hash, {
            "trial_id": str(payload.get("trial_id", "")),
            "patch_hash": patch_hash,
            "target": str(payload.get("target", "")),
            "verified": True,
            "clean_runs": int(payload.get("clean_runs", 0)),
            "reproduced": bool(payload.get("reproduced", False)),
        }
    if kind == "triage_feedback":
        tid = str(payload.get("triage_id", "")).strip()
        if not tid or tid in superseded:
            return None
        target_id = str(payload.get("target_id", "")).strip()
        reviewer = str(payload.get("reviewer", "")).strip()
        if not target_id or not reviewer:
            return None
        return "failure_cluster", f"{payload.get('run_id', '')}:{target_id}", {
            "triage_id": tid,
            "run_id": str(payload.get("run_id", "")),
            "target_type": str(payload.get("target_type", "cluster")),
            "target_id": target_id,
            "label": str(payload.get("label", "unknown")),
            "reviewer": reviewer,
        }
    if kind == "model_card":
        if payload.get("eligible") is not True:
            return None
        if str(payload.get("lineage_source", "")) == "prediction":
            return None
        model_id = str(payload.get("model_id", "")).strip()
        if not model_id:
            return None
        return "model_card", model_id, {
            "model_id": model_id,
            "lift": float(payload.get("lift", 0.0)),
            "brier": float(payload.get("brier", 1.0)),
            "eligible": True,
            "lineage_source": str(payload.get("lineage_source", "reviewed_history")),
        }
    return None


def materialize_knowledge(
    project: str,
    events: Sequence[Mapping[str, Any]],
    *,
    now_utc: str | None = None,
    ttl_days: int = _DEFAULT_TTL_DAYS,
    version: int = 1,
) -> KnowledgeView:
    """Derive expiring, reviewed project-scoped knowledge from replicated events."""
    label(project)
    if type(ttl_days) is not int or ttl_days < 1:
        raise ValueError("ttl_days must be a positive integer")
    if type(version) is not int or version < 1:
        raise ValueError("version must be a positive integer")
    now_ts = timestamp(now_utc or _utc_now())
    scoped = [ev for ev in events if str(ev.get("project", project)) == project]
    tombstones = {
        str(ev["payload"]["target_event_id"])
        for ev in scoped
        if ev.get("kind") == "tombstone"
        and isinstance(ev.get("payload"), dict)
        and ev["payload"].get("target_event_id")
    }
    superseded = {
        str(ev["payload"]["supersedes"])
        for ev in scoped
        if ev.get("kind") == "triage_feedback"
        and str(ev.get("event_id", "")) not in tombstones
        and isinstance(ev.get("payload"), dict)
        and ev["payload"].get("supersedes")
    }
    entries: list[dict[str, Any]] = []
    withdrawn = 0
    expired = 0
    for ev in sorted(scoped, key=lambda e: str(e.get("event_id", ""))):
        eid = str(ev.get("event_id", ""))
        kind = str(ev.get("kind", ""))
        if kind == "tombstone":
            continue
        if eid in tombstones:
            withdrawn += 1
            continue
        if kind == "triage_feedback":
            payload = ev.get("payload")
            if isinstance(payload, dict) and str(payload.get("triage_id", "")) in superseded:
                withdrawn += 1
                continue
        candidate = _extract_candidate(project, ev, superseded)
        if candidate is None:
            continue
        domain, key, summary = candidate
        recorded_utc = str(ev.get("recorded_utc") or _utc_now())
        expires_utc = _expires_at(recorded_utc, ttl_days)
        if now_ts >= timestamp(expires_utc):
            expired += 1
            continue
        entry = KnowledgeEntry(
            entry_id=_entry_id(project, domain, key, eid),
            project=project,
            domain=domain,
            knowledge_key=key,
            summary=summary,
            source_event_id=eid,
            recorded_utc=recorded_utc,
            expires_utc=expires_utc,
        )
        entries.append(asdict(entry))
    digest_raw = json.dumps(entries, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return KnowledgeView(
        scope=f"{project}:reviewed",
        version=version,
        lessons=len(entries),
        withdrawn=withdrawn,
        project=project,
        expired=expired,
        digest=hashlib.sha256(digest_raw).hexdigest(),
        entries=tuple(entries),
    )


def publish_to_lake(
    view: KnowledgeView,
    lake: FederatedKnowledgeLake,
    *,
    allowed_categories: frozenset[str] = ALLOWED_KNOWLEDGE_DOMAINS,
) -> int:
    """Publish only permitted, secret-free reviewed summaries into FederatedKnowledgeLake."""
    if not view.project:
        raise ValueError("KnowledgeView project scope is required")
    published = 0
    for entry in view.entries:
        domain = str(entry.get("domain", ""))
        if domain not in allowed_categories:
            continue
        summary = entry.get("summary")
        if not isinstance(summary, dict):
            raise ValueError("Knowledge summary must be a dictionary")
        validate_event_payload("run_summary", summary)
        lake.publish(
            project_id=view.project,
            domain=domain,
            key=str(entry["knowledge_key"]),
            action={
                "entry_id": str(entry["entry_id"]),
                "source_event_id": str(entry["source_event_id"]),
                "expires_utc": str(entry["expires_utc"]),
                "summary": summary,
            },
            confidence=0.8 if domain in ("verified_repair", "model_card") else 0.7,
        )
        published += 1
    return published


def query_project_knowledge(
    lake: FederatedKnowledgeLake,
    project: str,
    *,
    domain: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Query FederatedKnowledgeLake strictly filtered to one authorized project."""
    label(project)
    rows = lake.query(domain=domain, limit=max(limit * 4, 200))
    return [row for row in rows if str(row.get("project_id")) == project][:limit]
