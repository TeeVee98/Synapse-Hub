# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Durable closed-loop QA cycle orchestrator with restart recovery (v8.0.0 M50)."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Mapping

from tools.orchestration.qa_execution import confined
from tools.orchestration.qa_policy import (
    CandidateEvidence,
    ReleasePolicy,
    evaluate_release_policy,
    persist_decision,
)
from tools.orchestration.qa_shards import label

_CYCLES_REL = ".synapse/runtime/qa/cycles"
_CYCLES_LEDGER = "cycles.jsonl"
CYCLE_STAGES: tuple[str, ...] = (
    "plan",
    "execute",
    "review",
    "remediate_optional",
    "track_defects",
    "regression_proof",
    "evaluate_gate",
)
EvidenceProvider = Callable[[str, int], CandidateEvidence]


@dataclass(frozen=True)
class CycleBudget:
    """Explicit safety budget bounding autonomous loop iterations and privileges."""

    max_attempts: int = 2
    max_repeat_failures: int = 2
    allow_remediation: bool = False
    allow_defect_writes: bool = False
    allow_draft_promotion: bool = False


@dataclass(frozen=True)
class Cycle:
    """Immutable snapshot of a resumable closed-loop QA orchestration cycle."""

    cycle_id: str
    state: str
    cursor: str
    decision: str
    project: str = ""
    build_sha: str = ""
    target: str = ""
    attempt: int = 1
    max_attempts: int = 2
    repeat_failures: int = 0
    steps_completed: tuple[str, ...] = ()
    steps_skipped: tuple[str, ...] = ()
    stage_receipts: tuple[tuple[str, str], ...] = ()
    decision_id: str = ""
    policy_hash: str = ""
    draft_promoted: bool = False
    reasons: tuple[str, ...] = ()
    updated_utc: str = ""


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _atomic_write_json(path: Path, data: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        pending = Path(tmp) / "pending"
        pending.write_bytes(raw)
        os.replace(pending, path)


def _persist_cycle(root: Path, cycle: Cycle) -> Path:
    folder = confined(Path(root).resolve(), _CYCLES_REL)
    folder.mkdir(parents=True, exist_ok=True)
    payload = asdict(cycle)
    path = folder / f"{cycle.cycle_id}.json"
    _atomic_write_json(path, payload)
    ledger = folder / _CYCLES_LEDGER
    line = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"
    with ledger.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(line)
    return path


def _load_cycle(root: Path, cycle_id: str) -> Cycle:
    folder = confined(Path(root).resolve(), _CYCLES_REL)
    path = folder / f"{cycle_id}.json"
    if not path.is_file():
        raise KeyError(f"Unknown cycle: {cycle_id}")
    raw = json.loads(path.read_text(encoding="utf-8"))
    return Cycle(
        cycle_id=str(raw["cycle_id"]),
        state=str(raw["state"]),
        cursor=str(raw["cursor"]),
        decision=str(raw["decision"]),
        project=str(raw.get("project", "")),
        build_sha=str(raw.get("build_sha", "")),
        target=str(raw.get("target", "")),
        attempt=int(raw.get("attempt", 1)),
        max_attempts=int(raw.get("max_attempts", 2)),
        repeat_failures=int(raw.get("repeat_failures", 0)),
        steps_completed=tuple(str(s) for s in raw.get("steps_completed", ())),
        steps_skipped=tuple(str(s) for s in raw.get("steps_skipped", ())),
        stage_receipts=tuple(
            (str(pair[0]), str(pair[1]))
            for pair in raw.get("stage_receipts", ())
            if isinstance(pair, (list, tuple)) and len(pair) == 2
        ),
        decision_id=str(raw.get("decision_id", "")),
        policy_hash=str(raw.get("policy_hash", "")),
        draft_promoted=False,
        reasons=tuple(str(r) for r in raw.get("reasons", ())),
        updated_utc=str(raw.get("updated_utc", "")),
    )


def _evaluate_fresh_candidate(
    root: Path,
    *,
    build_sha: str,
    policy: ReleasePolicy,
    evidence: CandidateEvidence,
    shadow: bool,
    now_utc: str | None,
) -> tuple[str, str, str, tuple[str, ...]]:
    if evidence.build_sha != build_sha:
        return "DENY", "", policy.policy_hash(), ("build_sha_mismatch",)
    dec = evaluate_release_policy(policy, evidence, now_utc=now_utc, shadow=shadow)
    persist_decision(root, dec)
    return dec.outcome, dec.decision_id, dec.policy_hash, dec.reasons


def _is_stage_permitted(stage: str, budget: CycleBudget) -> bool:
    if stage in ("remediate_optional", "regression_proof"):
        return budget.allow_remediation
    if stage == "track_defects":
        return budget.allow_defect_writes
    return True


def _run_builtin_stage(stage: str, cycle: Cycle, policy: ReleasePolicy) -> str:
    if stage == "plan":
        return f"policy:{policy.policy_hash()[:12]}"
    if stage == "execute":
        if not cycle.build_sha.strip():
            raise ValueError("execute stage requires non-empty build_sha")
        return f"build:{cycle.build_sha[:12]}"
    if stage == "review":
        return f"review:checked:{cycle.project}"
    if stage in ("remediate_optional", "regression_proof"):
        return f"remediation:authorized:{cycle.project}"
    if stage == "track_defects":
        return f"defects:authorized:{cycle.project}"
    return f"stage:{stage}"


def _run_evaluate_gate(
    root: Path,
    cycle: Cycle,
    done: list[str],
    skipped: list[str],
    receipts: list[tuple[str, str]],
    *,
    policy: ReleasePolicy,
    evidence_provider: EvidenceProvider,
    budget: CycleBudget,
    shadow: bool,
    now_utc: str | None,
) -> Cycle:
    attempt = cycle.attempt
    repeat_failures = cycle.repeat_failures
    outcome = "PENDING"
    dec_id = ""
    p_hash = policy.policy_hash()
    reasons: tuple[str, ...] = ()
    while attempt <= budget.max_attempts:
        ev = evidence_provider(cycle.build_sha, attempt)
        outcome, dec_id, p_hash, reasons = _evaluate_fresh_candidate(
            root, build_sha=cycle.build_sha, policy=policy, evidence=ev, shadow=shadow, now_utc=now_utc,
        )
        if outcome == "ALLOW":
            break
        repeat_failures += 1
        if repeat_failures >= budget.max_repeat_failures:
            done.append("evaluate_gate")
            receipts.append(("evaluate_gate", f"stopped:{outcome}"))
            stopped = Cycle(
                cycle_id=cycle.cycle_id, state="stopped_repeat_failure", cursor="evaluate_gate",
                decision=outcome, project=cycle.project, build_sha=cycle.build_sha,
                target=cycle.target, attempt=attempt, max_attempts=budget.max_attempts,
                repeat_failures=repeat_failures, steps_completed=tuple(done),
                steps_skipped=tuple(skipped), stage_receipts=tuple(receipts),
                decision_id=dec_id, policy_hash=p_hash, draft_promoted=False,
                reasons=reasons, updated_utc=_utc_now(),
            )
            _persist_cycle(root, stopped)
            return stopped
        attempt += 1
    done.append("evaluate_gate")
    receipts.append(("evaluate_gate", f"decision:{outcome}"))
    final_state = "completed" if outcome == "ALLOW" else "stopped_budget"
    final = Cycle(
        cycle_id=cycle.cycle_id, state=final_state, cursor="evaluate_gate",
        decision=outcome, project=cycle.project, build_sha=cycle.build_sha,
        target=cycle.target, attempt=min(attempt, budget.max_attempts),
        max_attempts=budget.max_attempts, repeat_failures=repeat_failures,
        steps_completed=tuple(done), steps_skipped=tuple(skipped), stage_receipts=tuple(receipts),
        decision_id=dec_id, policy_hash=p_hash, draft_promoted=False,
        reasons=reasons, updated_utc=_utc_now(),
    )
    _persist_cycle(root, final)
    return final


def _execute_from_cursor(
    root: Path,
    cycle: Cycle,
    *,
    policy: ReleasePolicy,
    evidence_provider: EvidenceProvider,
    budget: CycleBudget,
    shadow: bool,
    stop_after_stage: str | None,
    now_utc: str | None,
    stage_handlers: Mapping[str, Callable[[Cycle], str]] | None = None,
) -> Cycle:
    if budget.allow_draft_promotion:
        raise ValueError("Autonomous draft promotion is strictly forbidden")
    done = list(cycle.steps_completed)
    skipped = list(cycle.steps_skipped)
    receipts = list(cycle.stage_receipts)
    current = cycle

    for stage in CYCLE_STAGES:
        if stage in done or stage in skipped:
            continue
        if stage == "evaluate_gate":
            return _run_evaluate_gate(
                root, current, done, skipped, receipts,
                policy=policy, evidence_provider=evidence_provider,
                budget=budget, shadow=shadow, now_utc=now_utc,
            )
        if not _is_stage_permitted(stage, budget):
            skipped.append(stage)
            receipts.append((stage, "skipped_by_budget"))
        else:
            handler = stage_handlers.get(stage) if stage_handlers else None
            receipt = str(handler(current)) if handler is not None else _run_builtin_stage(stage, current, policy)
            done.append(stage)
            receipts.append((stage, receipt))
        paused = stop_after_stage == stage
        current = Cycle(
            cycle_id=current.cycle_id, state="paused" if paused else "running", cursor=stage,
            decision="PENDING", project=current.project, build_sha=current.build_sha,
            target=current.target, attempt=current.attempt, max_attempts=budget.max_attempts,
            repeat_failures=current.repeat_failures, steps_completed=tuple(done),
            steps_skipped=tuple(skipped), stage_receipts=tuple(receipts),
            policy_hash=policy.policy_hash(), draft_promoted=False, updated_utc=_utc_now(),
        )
        _persist_cycle(root, current)
        if paused:
            return current

    return current


def build_cli_cycle_context(
    root: Path,
    *,
    project: str,
    target: str,
    policy_path: str | None = None,
    evidence_path: str | None = None,
) -> tuple[ReleasePolicy, EvidenceProvider]:
    """Build deterministic policy and fail-closed evidence provider for CLI cycle start/resume."""
    from tools.orchestration import qa_policy, qa_sync, qa_view

    if policy_path:
        pol_raw = json.loads(Path(policy_path).read_text(encoding="utf-8"))
        if not isinstance(pol_raw, dict):
            raise ValueError("policy JSON must be an object")
        policy = qa_policy.policy_from_dict(pol_raw)
    else:
        policy = ReleasePolicy(project=project, required_environments=(target,), allowed_targets=(target,))

    def _provider(sha: str, attempt: int) -> CandidateEvidence:
        if evidence_path:
            ev_raw = json.loads(Path(evidence_path).read_text(encoding="utf-8"))
            if not isinstance(ev_raw, dict):
                raise ValueError("evidence JSON must be an object")
            ev_raw.setdefault("project", project)
            ev_raw.setdefault("target", target)
            ev_raw.setdefault("build_sha", sha)
            ev_raw.setdefault("attempt", str(attempt))
            return qa_policy.evidence_from_dict(ev_raw)
        qv = qa_view.build_local_quality_view(root, project=project)
        rep = qa_sync.replica_status(root)
        return CandidateEvidence(
            project=project,
            build_sha=sha,
            source_ref="",
            artifact_digest="",
            target=target,
            attempt=str(attempt),
            recorded_utc=qv.last_sync_utc or "",
            environments_passed=(),
            critical_results=(),
            replica_state=rep,
            quality_view=qv,
            review_approved=False,
        )

    return policy, _provider


def run_cycle(
    root: Path,
    *,
    cycle_id: str,
    project: str,
    build_sha: str,
    target: str,
    policy: ReleasePolicy,
    evidence_provider: EvidenceProvider,
    budget: CycleBudget | None = None,
    shadow: bool = False,
    stop_after_stage: str | None = None,
    now_utc: str | None = None,
) -> Cycle:
    """Start a persisted closed-loop cycle bounded by explicit safety budgets."""
    label(project)
    active_budget = budget or CycleBudget()
    if active_budget.allow_draft_promotion:
        raise ValueError("Autonomous draft promotion is strictly forbidden")
    if active_budget.max_attempts < 1:
        raise ValueError("max_attempts must be >= 1")
    initial = Cycle(
        cycle_id=cycle_id, state="running", cursor="init", decision="PENDING",
        project=project, build_sha=build_sha, target=target, attempt=1,
        max_attempts=active_budget.max_attempts, policy_hash=policy.policy_hash(),
        draft_promoted=False, updated_utc=_utc_now(),
    )
    return _execute_from_cursor(
        Path(root).resolve(), initial, policy=policy, evidence_provider=evidence_provider,
        budget=active_budget, shadow=shadow, stop_after_stage=stop_after_stage, now_utc=now_utc,
    )


def resume_cycle(
    root: Path,
    *,
    cycle_id: str,
    policy: ReleasePolicy,
    evidence_provider: EvidenceProvider,
    budget: CycleBudget | None = None,
    shadow: bool = False,
    now_utc: str | None = None,
) -> Cycle:
    """Resume a paused or interrupted cycle without re-running completed stages."""
    resolved = Path(root).resolve()
    existing = _load_cycle(resolved, cycle_id)
    if existing.state in ("completed", "stopped_repeat_failure", "stopped_budget"):
        return existing
    active_budget = budget or CycleBudget(max_attempts=existing.max_attempts)
    return _execute_from_cursor(
        resolved, existing, policy=policy, evidence_provider=evidence_provider,
        budget=active_budget, shadow=shadow, stop_after_stage=None, now_utc=now_utc,
    )


def cycle_status(
    root: Path,
    *,
    cycle_id: str | None = None,
    project: str | None = None,
) -> dict[str, Any]:
    """Return strictly read-only summary of persisted cycles (creates zero files)."""
    if cycle_id is not None:
        return asdict(_load_cycle(Path(root).resolve(), cycle_id))
    folder = confined(Path(root).resolve(), _CYCLES_REL)
    if not folder.is_dir():
        return {"project": project or "all", "cycles": 0, "by_state": {}}
    by_state: dict[str, int] = {}
    total = 0
    for item in sorted(folder.glob("*.json")):
        raw = json.loads(item.read_text(encoding="utf-8"))
        if project is not None and raw.get("project") != project:
            continue
        total += 1
        st = str(raw.get("state", "unknown"))
        by_state[st] = by_state.get(st, 0) + 1
    return {"project": project or "all", "cycles": total, "by_state": by_state}


@dataclass(frozen=True)
class GoalBinding:
    """Immutable granted binding authorizing a cycle strictly within an ApprovedCycleScope."""

    candidate_sha: str
    evidence_digest: str
    status: str
    goal_digest: str
    project: str
    env: str
    allowed_commands: tuple[str, ...]
    budget: CycleBudget


def bind_approved_goal(scope: Any, *, granted: bool = False) -> GoalBinding:
    """Bind an ApprovedCycleScope into an immutable GoalBinding only after explicit grant."""
    if not granted:
        raise PermissionError("Explicit grant is required before binding a cycle goal")
    if getattr(scope, "bypass_refused", False):
        raise PermissionError("Consent bypass request cannot be bound")
    if getattr(scope, "status", "") != "approved_scope":
        raise PermissionError("Only an approved_scope can be bound for execution")
    if getattr(scope, "ambiguities", ()):
        raise PermissionError("Ambiguous cycle scope cannot be bound")
    max_attempts = int(getattr(scope, "max_attempts", 0))
    if max_attempts < 1:
        raise ValueError("max_attempts must be >= 1")
    budget = CycleBudget(
        max_attempts=max_attempts,
        allow_remediation=bool(getattr(scope, "allow_remediation", False)),
        allow_defect_writes=bool(getattr(scope, "allow_defect_writes", False)),
        allow_draft_promotion=False,
    )
    return GoalBinding(
        candidate_sha=str(getattr(scope, "candidate_sha", "")),
        evidence_digest=str(getattr(scope, "evidence_digest", "")),
        status="bound",
        goal_digest=str(getattr(scope, "goal_digest", "")),
        project=str(getattr(scope, "project", "")),
        env=str(getattr(scope, "env", "")),
        allowed_commands=tuple(getattr(scope, "allowed_commands", ())),
        budget=budget,
    )
