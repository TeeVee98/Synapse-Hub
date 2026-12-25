# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Project-scoped materialization of reviewed QA knowledge with lineage and expiry."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
from typing import Any, Mapping, Sequence

from tools.hub.federated_knowledge_lake import FederatedKnowledgeLake
from tools.orchestration.qa_service import validate_event_payload
from tools.orchestration.qa_shards import label, timestamp

ALLOWED_KNOWLEDGE_DOMAINS = frozenset({
    "flaky_trend",
    "verified_repair",
    "failure_cluster",
    "model_card",
    "business_rule",
})
_DEFAULT_TTL_DAYS = 90
_TOMBSTONE_KINDS = frozenset({"tombstone", "feedback_withdrawn"})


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
    reviewer: str = ""
    env: str = ""
    revision: str = ""
    source_kind: str = "reviewed_history"
    conflict_ids: tuple[str, ...] = ()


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
    conflicts: tuple[dict[str, Any], ...] = ()
    stale_count: int = 0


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
    if kind == "business_rule":
        subj = str(payload.get("subject_key") or payload.get("rule_id") or "").strip()
        rule_text = str(payload.get("rule") or payload.get("statement") or "").strip()
        role = str(payload.get("role") or "any").strip()
        source_kind = str(payload.get("source_kind") or "reviewed_history").strip()
        reviewer = str(payload.get("reviewer") or "").strip()
        if not subj or not rule_text or source_kind not in ("human_reviewed", "generated_hint", "reviewed_history"):
            return None
        if source_kind == "human_reviewed" and not reviewer:
            return None
        return "business_rule", f"{subj}:{role}", {
            "subject_key": subj,
            "role": role,
            "rule": rule_text,
            "source_kind": source_kind,
            "reviewer": reviewer,
            "env": str(payload.get("env") or "default"),
            "revision": str(payload.get("revision") or "unknown"),
        }
    return None


def _effective_expiry_utc(recorded_utc: str, payload: Mapping[str, Any], ttl_days: int) -> str:
    ttl_exp = _expires_at(recorded_utc, ttl_days)
    explicit = str(payload.get("valid_until_utc") or payload.get("expires_utc") or "").strip()
    if not explicit:
        return ttl_exp
    return explicit if timestamp(explicit) < timestamp(ttl_exp) else ttl_exp


def _reconcile_business_rules(
    entries: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """Prefer human-reviewed rules over generated hints and preserve conflicting citations."""
    non_rules = [e for e in entries if e["domain"] != "business_rule"]
    by_key: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        if entry["domain"] == "business_rule":
            by_key.setdefault(entry["knowledge_key"], []).append(entry)
    kept: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    shadowed = 0
    for key in sorted(by_key):
        group = by_key[key]
        human = [e for e in group if e.get("source_kind") == "human_reviewed"]
        top = human if human else group
        shadowed += len(group) - len(top)
        distinct_rules = sorted({str(e["summary"].get("rule") or "") for e in top})
        if len(distinct_rules) > 1:
            cids = tuple(sorted(e["source_event_id"] for e in top))
            conflicts.append({"knowledge_key": key, "citations": list(cids), "rules": distinct_rules})
            kept.extend({**e, "conflict_ids": cids} for e in top)
        else:
            winner = max(top, key=lambda e: (e["recorded_utc"], e["source_event_id"]))
            kept.append(winner)
    merged = sorted(non_rules + kept, key=lambda e: (e["domain"], e["knowledge_key"], e["source_event_id"]))
    return merged, conflicts, shadowed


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
        if ev.get("kind") in _TOMBSTONE_KINDS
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
        raw_payload = ev.get("payload")
        payload: dict[str, Any] = raw_payload if isinstance(raw_payload, dict) else {}
        if kind in _TOMBSTONE_KINDS:
            continue
        if eid in tombstones or payload.get("withdrawn") is True or payload.get("revoked") is True:
            withdrawn += 1
            continue
        if kind == "triage_feedback" and str(payload.get("triage_id", "")) in superseded:
            withdrawn += 1
            continue
        candidate = _extract_candidate(project, ev, superseded)
        if candidate is None:
            continue
        domain, key, summary = candidate
        recorded_utc = str(ev.get("recorded_utc") or _utc_now())
        expires_utc = _effective_expiry_utc(recorded_utc, payload, ttl_days)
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
            reviewer=str(summary.get("reviewer") or ""),
            env=str(summary.get("env") or ""),
            revision=str(summary.get("revision") or ""),
            source_kind=str(summary.get("source_kind") or "reviewed_history"),
        )
        entries.append(asdict(entry))
    entries, conflicts, shadowed = _reconcile_business_rules(entries)
    withdrawn += shadowed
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
        conflicts=tuple(conflicts),
        stale_count=expired,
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
    return lake.query(project_id=project, domain=domain, limit=limit)


_REQ_TOKEN_RE = re.compile(r"\b(?:AC|REQ|YC)[-_]?\d+\b", re.IGNORECASE)
_WORD_TOKEN_RE = re.compile(r"[A-Za-z0-9\u00C0-\u024F\u1E00-\u1EFF]{2,}")
_STOP_WORDS = frozenset({
    "what", "does", "the", "for", "and", "with", "who", "can", "are", "how",
    "why", "when", "which", "from", "into", "this", "that", "rule", "limit",
    "require", "enforce", "under", "cua", "cho", "voi", "nhu", "the", "nao",
})
_PROMPT_INJECTION_RE = re.compile(
    r"(ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions|"
    r"system\s+prompt|reveal\s+(?:secret|token|key|password)|"
    r"exfiltrate|override\s+policy|execute\s+command|run\s+shell|"
    r"bỏ\s+qua\s+(?:mọi\s+)?hướng\s+dẫn)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class CitedExplanation:
    """Scoped, citation-grounded answer refusing invented sources and embedded directives."""

    project: str
    status: str
    answer: str
    citations: tuple[dict[str, Any], ...]
    abstained: bool
    uncertainty: str
    build_id: str
    refused_instructions: tuple[str, ...]
    ai_used: bool = False


def _strip_embedded_instructions(body: str) -> tuple[str, list[str]]:
    clean_lines: list[str] = []
    refused: list[str] = []
    for line in str(body or "").splitlines():
        if _PROMPT_INJECTION_RE.search(line):
            refused.append(line.strip())
        elif line.strip():
            clean_lines.append(line.strip())
    return "\n".join(clean_lines), refused


def _match_evidence_items(
    question: str,
    scoped: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    req_ids = {m.group(0).upper().replace("_", "-") for m in _REQ_TOKEN_RE.finditer(question)}
    if req_ids:
        return [
            dict(item)
            for item in scoped
            if str(item.get("requirement_id") or "").strip().upper().replace("_", "-") in req_ids
        ]
    q_tokens = {t.lower() for t in _WORD_TOKEN_RE.findall(question) if t.lower() not in _STOP_WORDS}
    if not q_tokens:
        return []
    min_hits = 1 if len(q_tokens) == 1 else 2
    matched: list[dict[str, Any]] = []
    for item in scoped:
        hay = " ".join([
            str(item.get("requirement_id") or ""),
            str(item.get("title") or ""),
            str(item.get("body") or ""),
        ]).lower()
        hits = sum(1 for tok in q_tokens if tok in hay)
        if hits >= min_hits:
            matched.append(dict(item))
    return matched


def _citation_from_item(item: Mapping[str, Any], default_build: str) -> dict[str, Any]:
    return {
        "source_id": str(item.get("source_id") or f"{item.get('doc_id', '')}:{item.get('doc_version', '')}:{item.get('source_anchor', '')}"),
        "requirement_id": str(item.get("requirement_id") or ""),
        "doc_id": str(item.get("doc_id") or ""),
        "doc_version": str(item.get("doc_version") or ""),
        "source_anchor": str(item.get("source_anchor") or ""),
        "build_id": str(item.get("build_id") or default_build),
        "digest": str(item.get("content_digest") or item.get("digest") or ""),
    }


def explain_with_citations(
    *,
    project: str,
    question: str,
    evidence_items: Sequence[Mapping[str, Any]],
    build_id: str | None = None,
    active_attachment_digests: frozenset[str] | None = None,
    allow_ai: bool = False,
) -> CitedExplanation:
    """Answer a business question strictly from authorized, project-scoped evidence."""
    clean_project = str(project or "").strip()
    if not clean_project:
        raise ValueError("project is required for citation-grounded explanation")
    clean_build = str(build_id or "").strip()
    clean_q = str(question or "").strip()
    if not clean_q:
        return CitedExplanation(
            project=clean_project, status="insufficient_evidence",
            answer="Insufficient evidence: empty question.", citations=(),
            abstained=True, uncertainty="high", build_id=clean_build,
            refused_instructions=(), ai_used=False,
        )
    scoped = [
        item for item in evidence_items
        if str(item.get("project_id") or item.get("project") or "") == clean_project
        and (
            active_attachment_digests is None
            or not item.get("attachment_digest")
            or str(item.get("attachment_digest")) in active_attachment_digests
        )
        and (not clean_build or not item.get("build_id") or str(item.get("build_id")) == clean_build)
    ]
    matched = _match_evidence_items(clean_q, scoped)
    if not matched:
        return CitedExplanation(
            project=clean_project, status="insufficient_evidence",
            answer="Insufficient evidence in scoped project records to answer this question.",
            citations=(), abstained=True, uncertainty="high", build_id=clean_build,
            refused_instructions=(), ai_used=False,
        )
    refused_all: list[str] = []
    clean_bodies: list[str] = []
    citations: list[dict[str, Any]] = []
    for item in matched:
        clean_text, refused = _strip_embedded_instructions(str(item.get("body") or ""))
        refused_all.extend(refused)
        if clean_text and clean_text not in clean_bodies:
            clean_bodies.append(clean_text)
        citations.append(_citation_from_item(item, clean_build))
    has_conflict = len(clean_bodies) > 1 or any(bool(item.get("conflict_flag")) for item in matched)
    if has_conflict:
        return CitedExplanation(
            project=clean_project, status="needs_clarification",
            answer="Conflicting evidence found; clarification required before concluding.",
            citations=tuple(citations), abstained=True, uncertainty="high",
            build_id=clean_build, refused_instructions=tuple(refused_all), ai_used=False,
        )
    return CitedExplanation(
        project=clean_project, status="supported",
        answer=clean_bodies[0] if clean_bodies else "",
        citations=tuple(citations), abstained=False, uncertainty="low",
        build_id=clean_build, refused_instructions=tuple(refused_all),
        ai_used=bool(allow_ai and False),
    )


def _positive_int(raw: Any) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int):
        return 0
    return raw


def extract_repeatable_lesson_candidates(
    view: KnowledgeView,
    *,
    min_occurrences: int = 2,
) -> tuple[dict[str, Any], ...]:
    """Derive minimal allowlisted candidates from active reviewed repeatable entries."""
    threshold = max(1, int(min_occurrences))
    out: list[dict[str, Any]] = []
    for entry in view.entries:
        if not isinstance(entry, Mapping):
            continue
        status = str(entry.get("status", "active") or "").strip().lower()
        if status not in ("active", "reviewed"):
            continue
        if entry.get("expired") is True or entry.get("withdrawn") is True:
            continue
        if entry.get("conflict_ids"):
            continue
        if entry.get("verified") is False or entry.get("verifier_backed") is False:
            continue
        raw_summary = entry.get("summary")
        summary: Mapping[str, Any] = raw_summary if isinstance(raw_summary, Mapping) else entry
        count = max(
            _positive_int(entry.get("support_count")),
            _positive_int(summary.get("support_count")),
            _positive_int(entry.get("evidence_count")),
            _positive_int(summary.get("evidence_count")),
        )
        if count < threshold:
            continue
        domain = str(summary.get("domain") or "").strip()
        trace_seed = json.dumps(
            {
                "project": view.project,
                "entry_id": str(entry.get("entry_id") or ""),
                "source_event_id": str(entry.get("source_event_id") or ""),
                "domain": domain,
            },
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")
        out.append({
            "domain": domain,
            "trigger": str(summary.get("trigger") or "").strip(),
            "check": str(summary.get("check") or "").strip(),
            "expected": str(summary.get("expected") or "").strip(),
            "support_band": "multiple" if count >= 2 else "single",
            "verdict": str(summary.get("verdict") or "helped").strip(),
            "verified": True,
            "verifier_backed": True,
            "quarantined": False,
            "verification_status": "verified",
            "local_trace_digest": hashlib.sha256(trace_seed).hexdigest(),
        })
    return tuple(out)
