# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
"""Durable cycle view store helpers and R100 independent end-to-end exam proof."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from tools.orchestration.qa_execution import confined

_R100_REQUIRED_JOURNEYS: tuple[str, ...] = (
    "manual_offline",
    "automation_interrupted_resume",
    "qa_lead_evidence_gap_retest",
)


def _requests_path(root: Path, cycles_rel: str) -> Path:
    return confined(Path(root).resolve(), f"{cycles_rel}/requests.json")


def _load_view(root: Path, cycle_id: str, view_path_fn: Any, view_cls: Any) -> Any | None:
    path = view_path_fn(root, cycle_id)
    if not path.is_file():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    return view_cls(
        candidate_sha=str(raw["candidate_sha"]),
        evidence_digest=str(raw["evidence_digest"]),
        status=str(raw["status"]),
        stage=str(raw["stage"]),
        cycle_id=str(raw["cycle_id"]),
        cursor=int(raw["cursor"]),
        recoverable=bool(raw.get("recoverable", True)),
        error=str(raw.get("error", "")),
        request_id=str(raw.get("request_id", "")),
    )


def _save_view(root: Path, view: Any, view_path_fn: Any, atomic_write_fn: Any) -> None:
    atomic_write_fn(view_path_fn(root, view.cycle_id), asdict(view))


def _load_requests(root: Path, cycles_rel: str) -> dict[str, dict[str, Any]]:
    path = _requests_path(root, cycles_rel)
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _record_request(
    root: Path,
    request_id: str,
    op: str,
    cycle_id: str,
    view: Any,
    cycles_rel: str,
    atomic_write_fn: Any,
) -> None:
    reqs = _load_requests(root, cycles_rel)
    reqs[request_id] = {"op": op, "cycle_id": cycle_id, "view": asdict(view)}
    atomic_write_fn(_requests_path(root, cycles_rel), reqs)


def _check_request_id(
    root: Path,
    request_id: str,
    op: str,
    cycle_id: str,
    cycles_rel: str,
    error_view_fn: Any,
    view_cls: Any,
) -> Any | None:
    entry = _load_requests(root, cycles_rel).get(request_id)
    if entry is None:
        return None
    if entry.get("op") != op or entry.get("cycle_id") != cycle_id:
        return error_view_fn(cycle_id, "stale_request_id", request_id=request_id)
    raw = entry["view"]
    return view_cls(
        candidate_sha=str(raw["candidate_sha"]),
        evidence_digest=str(raw["evidence_digest"]),
        status=str(raw["status"]),
        stage=str(raw["stage"]),
        cycle_id=str(raw["cycle_id"]),
        cursor=int(raw["cursor"]),
        recoverable=bool(raw.get("recoverable", True)),
        error=str(raw.get("error", "")),
        request_id=str(raw.get("request_id", request_id)),
    )


@dataclass(frozen=True)
class JourneyProof:
    """Immutable R100 independent end-to-end exam proof across 3 required journeys (M57)."""

    candidate_sha: str
    evidence_digest: str
    status: str
    completed: int
    journeys: tuple[dict[str, Any], ...] = ()
    hold_reasons: tuple[str, ...] = ()
    support_contract_digest: str = ""


def _exam_digest(payload: Mapping[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _check_single_journey(name: str, rec: Mapping[str, Any] | None, candidate_sha: str) -> tuple[bool, list[str]]:
    if rec is None:
        return False, [f"missing_journey:{name}"]
    issues: list[str] = []
    if str(rec.get("candidate_sha", "")).strip() != candidate_sha:
        issues.append(f"wrong_build:{name}")
    if rec.get("grant_revoked") is True:
        issues.append(f"grant_revoked:{name}")
    if rec.get("runner_lost_unrecovered") is True:
        issues.append(f"runner_lost:{name}")
    if rec.get("critique_disagreement") is True:
        issues.append(f"critique_disagreement:{name}")
    if rec.get("evidence_verified") is not True:
        issues.append(f"unverified_evidence:{name}")
    if name == "manual_offline" and rec.get("ai_required") is True:
        issues.append("manual_offline_required_ai")
    if str(rec.get("status", "")).lower() != "passed":
        issues.append(f"journey_not_passed:{name}")
    return not issues, issues


def evaluate_independent_e2e_exam(
    support_contract: Mapping[str, Any] | Any,
    journey_records: Sequence[Mapping[str, Any]],
    *,
    candidate_sha: str,
) -> JourneyProof:
    """Evaluate the 3 unseen R100 journeys fail-closed against a verified SupportContract."""
    sha = str(candidate_sha or "").strip()
    def _sc_get(key: str, default: str = "") -> Any:
        if isinstance(support_contract, Mapping):
            return support_contract.get(key, default)
        return getattr(support_contract, key, default)

    sc_sha = str(_sc_get("candidate_sha", "")).strip()
    sc_status = str(_sc_get("status", "")).lower()
    sc_digest = str(_sc_get("frozen_digest", "")).strip()
    reasons: list[str] = []
    if not sha or sha != sc_sha:
        reasons.append("candidate_sha_mismatch")
    if sc_status != "verified":
        reasons.append("support_contract_not_verified")

    by_name: dict[str, Mapping[str, Any]] = {}
    for rec in journey_records:
        if isinstance(rec, Mapping):
            jname = str(rec.get("journey", "")).strip()
            if jname:
                by_name[jname] = rec

    out_rows: list[dict[str, Any]] = []
    completed = 0
    for name in _R100_REQUIRED_JOURNEYS:
        ok, j_issues = _check_single_journey(name, by_name.get(name), sha)
        if ok:
            completed += 1
        reasons.extend(j_issues)
        out_rows.append({"journey": name, "passed": ok, "issues": j_issues})

    dedup = tuple(dict.fromkeys(reasons))
    status = "passed" if not dedup and completed == len(_R100_REQUIRED_JOURNEYS) else "hold"
    ev_dig = _exam_digest({
        "candidate_sha": sha,
        "support_contract_digest": sc_digest,
        "status": status,
        "completed": completed,
        "reasons": list(dedup),
    })
    return JourneyProof(
        candidate_sha=sha,
        evidence_digest=ev_dig,
        status=status,
        completed=completed,
        journeys=tuple(out_rows),
        hold_reasons=dedup,
        support_contract_digest=sc_digest,
    )
