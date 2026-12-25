# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Durable closed-loop QA cycle orchestrator with restart recovery (v8.0.0 M50)."""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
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


@dataclass(frozen=True)
class StageCheckpoint:
    """Durable checkpoint binding one stage intent and output digest inside a CycleResume."""

    stage: str
    intent_id: str
    status: str
    output_digest: str = ""


@dataclass(frozen=True)
class CycleResume:
    """Immutable durable continuation snapshot with cursor and SHA-256 evidence digest."""

    candidate_sha: str
    evidence_digest: str
    status: str
    cursor: int
    cycle_id: str
    build_sha: str
    worktree_digest: str
    grant_digest: str
    checkpoints: tuple[StageCheckpoint, ...]


def _durable_path(root: Path, cycle_id: str) -> Path:
    return confined(Path(root).resolve(), f"{_CYCLES_REL}/durable-{cycle_id}.json")


def _durable_digest(
    cycle_id: str,
    build_sha: str,
    candidate_sha: str,
    status: str,
    cursor: int,
    checkpoints: tuple[StageCheckpoint, ...],
) -> str:
    import hashlib

    raw = json.dumps(
        {
            "cycle_id": cycle_id,
            "build_sha": build_sha,
            "candidate_sha": candidate_sha,
            "status": status,
            "cursor": cursor,
            "checkpoints": [asdict(cp) for cp in checkpoints],
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _save_durable(root: Path, state: CycleResume, project: str) -> None:
    payload = {
        "cycle_id": state.cycle_id,
        "project": project,
        "build_sha": state.build_sha,
        "candidate_sha": state.candidate_sha,
        "status": state.status,
        "cursor": state.cursor,
        "worktree_digest": state.worktree_digest,
        "grant_digest": state.grant_digest,
        "evidence_digest": state.evidence_digest,
        "checkpoints": [asdict(cp) for cp in state.checkpoints],
    }
    _atomic_write_json(_durable_path(root, state.cycle_id), payload)


def _load_durable(root: Path, cycle_id: str) -> tuple[CycleResume, str]:
    path = _durable_path(root, cycle_id)
    if not path.is_file():
        raise KeyError(f"Unknown durable cycle: {cycle_id}")
    raw = json.loads(path.read_text(encoding="utf-8"))
    cps = tuple(
        StageCheckpoint(
            stage=str(item["stage"]),
            intent_id=str(item["intent_id"]),
            status=str(item["status"]),
            output_digest=str(item.get("output_digest", "")),
        )
        for item in raw.get("checkpoints", ())
    )
    res = CycleResume(
        candidate_sha=str(raw["candidate_sha"]),
        evidence_digest=str(raw["evidence_digest"]),
        status=str(raw["status"]),
        cursor=int(raw["cursor"]),
        cycle_id=str(raw["cycle_id"]),
        build_sha=str(raw["build_sha"]),
        worktree_digest=str(raw["worktree_digest"]),
        grant_digest=str(raw["grant_digest"]),
        checkpoints=cps,
    )
    return res, str(raw.get("project", ""))


def _make_resume(
    cycle_id: str,
    build_sha: str,
    candidate_sha: str,
    worktree_digest: str,
    grant_digest: str,
    status: str,
    checkpoints: list[StageCheckpoint],
) -> CycleResume:
    tup = tuple(checkpoints)
    cursor = sum(1 for cp in tup if cp.status == "committed")
    ev_dig = _durable_digest(cycle_id, build_sha, candidate_sha, status, cursor, tup)
    return CycleResume(
        candidate_sha=candidate_sha,
        evidence_digest=ev_dig,
        status=status,
        cursor=cursor,
        cycle_id=cycle_id,
        build_sha=build_sha,
        worktree_digest=worktree_digest,
        grant_digest=grant_digest,
        checkpoints=tup,
    )


def _drive_durable(
    root: Path,
    *,
    cycle_id: str,
    project: str,
    build_sha: str,
    candidate_sha: str,
    principal: Any,
    intent_worktree_digest: str,
    intent_grant_digest: str,
    expected_worktree_digest: str,
    grant_digest: str,
    checkpoints: list[StageCheckpoint],
    dispatcher: Callable[[str, str], str],
    crash_at: tuple[str, str] | None = None,
    observed_effects: Mapping[str, str] | None = None,
) -> CycleResume:
    from tools.orchestration import qa_workflow_bridge as qwb

    obs = observed_effects or {}
    for idx, cp in enumerate(checkpoints):
        if cp.status == "committed":
            continue
        intent = qwb.StageIntent(
            cycle_id=cycle_id,
            stage=cp.stage,
            intent_id=cp.intent_id,
            worktree_digest=intent_worktree_digest,
            grant_digest=intent_grant_digest,
            output_digest=cp.output_digest,
            status=cp.status,
        )
        verdict = qwb.reconcile_stage_intent(
            root,
            intent,
            principal=principal,
            expected_worktree_digest=expected_worktree_digest,
            expected_grant_digest=grant_digest,
            observed_effect_digest=str(obs.get(cp.stage, "")),
        )
        action = verdict["action"]
        if action in ("blocked_grant_drift", "blocked_worktree_drift"):
            state = _make_resume(cycle_id, build_sha, candidate_sha, intent_worktree_digest, intent_grant_digest, action, checkpoints)
            _save_durable(root, state, project)
            return state
        if action == "hold_uncertain":
            state = _make_resume(cycle_id, build_sha, candidate_sha, intent_worktree_digest, intent_grant_digest, "uncertain_effect", checkpoints)
            _save_durable(root, state, project)
            return state
        if action == "commit_observed":
            checkpoints[idx] = StageCheckpoint(cp.stage, cp.intent_id, "committed", str(verdict["output_digest"]))
            state = _make_resume(cycle_id, build_sha, candidate_sha, intent_worktree_digest, intent_grant_digest, "running", checkpoints)
            _save_durable(root, state, project)
            continue
        if crash_at == (cp.stage, "before_dispatch"):
            state = _make_resume(cycle_id, build_sha, candidate_sha, intent_worktree_digest, intent_grant_digest, "interrupted", checkpoints)
            _save_durable(root, state, project)
            return state
        checkpoints[idx] = StageCheckpoint(cp.stage, cp.intent_id, "dispatched", "")
        _save_durable(
            root,
            _make_resume(cycle_id, build_sha, candidate_sha, intent_worktree_digest, intent_grant_digest, "running", checkpoints),
            project,
        )
        out_dig = str(dispatcher(cp.stage, cp.intent_id))
        if crash_at == (cp.stage, "after_dispatch"):
            state = _make_resume(cycle_id, build_sha, candidate_sha, intent_worktree_digest, intent_grant_digest, "interrupted", checkpoints)
            _save_durable(root, state, project)
            return state
        checkpoints[idx] = StageCheckpoint(cp.stage, cp.intent_id, "committed", out_dig)
        if crash_at == (cp.stage, "after_receipt"):
            state = _make_resume(cycle_id, build_sha, candidate_sha, intent_worktree_digest, intent_grant_digest, "interrupted", checkpoints)
            _save_durable(root, state, project)
            return state
        _save_durable(
            root,
            _make_resume(cycle_id, build_sha, candidate_sha, intent_worktree_digest, intent_grant_digest, "running", checkpoints),
            project,
        )
    done = _make_resume(cycle_id, build_sha, candidate_sha, intent_worktree_digest, intent_grant_digest, "completed", checkpoints)
    _save_durable(root, done, project)
    return done


def start_durable_cycle(
    root: Path,
    *,
    cycle_id: str,
    project: str,
    build_sha: str,
    candidate_sha: str,
    principal: Any,
    expected_worktree_digest: str,
    grant_digest: str,
    stages: tuple[str, ...] = CYCLE_STAGES,
    dispatcher: Callable[[str, str], str],
    crash_at: tuple[str, str] | None = None,
) -> CycleResume:
    """Persist durable stage intents before dispatch and execute stages with single-effect safety."""
    import hashlib

    cps = [
        StageCheckpoint(
            stage=st,
            intent_id="int-" + hashlib.sha256(f"{cycle_id}:{st}:{build_sha}".encode("utf-8")).hexdigest()[:12],
            status="pending",
            output_digest="",
        )
        for st in stages
    ]
    return _drive_durable(
        Path(root).resolve(),
        cycle_id=cycle_id,
        project=project,
        build_sha=build_sha,
        candidate_sha=candidate_sha,
        principal=principal,
        intent_worktree_digest=expected_worktree_digest,
        intent_grant_digest=grant_digest,
        expected_worktree_digest=expected_worktree_digest,
        grant_digest=grant_digest,
        checkpoints=cps,
        dispatcher=dispatcher,
        crash_at=crash_at,
    )


def resume_durable_cycle(
    root: Path,
    *,
    cycle_id: str,
    principal: Any,
    expected_worktree_digest: str,
    grant_digest: str,
    dispatcher: Callable[[str, str], str],
    build_sha: str | None = None,
    observed_effects: Mapping[str, str] | None = None,
) -> CycleResume:
    """Resume an interrupted cycle after verifying rights, build, worktree, grant, and effects."""
    from tools.orchestration import qa_workflow_bridge as qwb

    resolved = Path(root).resolve()
    qwb.check_right(principal, "execute")
    existing, project = _load_durable(resolved, cycle_id)
    if existing.status == "completed":
        return existing
    cps = list(existing.checkpoints)
    if build_sha is not None and build_sha != existing.build_sha:
        blocked = _make_resume(cycle_id, existing.build_sha, existing.candidate_sha, existing.worktree_digest, existing.grant_digest, "blocked_build_drift", cps)
        _save_durable(resolved, blocked, project)
        return blocked
    return _drive_durable(
        resolved,
        cycle_id=cycle_id,
        project=project,
        build_sha=existing.build_sha,
        candidate_sha=existing.candidate_sha,
        principal=principal,
        intent_worktree_digest=existing.worktree_digest,
        intent_grant_digest=existing.grant_digest,
        expected_worktree_digest=expected_worktree_digest,
        grant_digest=grant_digest,
        checkpoints=cps,
        dispatcher=dispatcher,
        observed_effects=observed_effects,
    )


@dataclass(frozen=True)
class CycleView:
    """Public allowlisted cycle view returned to Studio without privileged grants."""

    candidate_sha: str
    evidence_digest: str
    status: str
    stage: str
    cycle_id: str
    cursor: int
    recoverable: bool = True
    error: str = ""
    request_id: str = ""


def cycle_view_to_dict(view: CycleView) -> dict[str, Any]:
    """Serialize CycleView to strictly allowlisted webview-safe fields."""
    return {
        "ok": view.error == "",
        "candidate_sha": view.candidate_sha,
        "evidence_digest": view.evidence_digest,
        "status": view.status,
        "stage": view.stage,
        "cycle_id": view.cycle_id,
        "cursor": view.cursor,
        "recoverable": view.recoverable,
        "error": view.error,
        "request_id": view.request_id,
    }


def _view_digest(cycle_id: str, candidate_sha: str, status: str, stage: str, cursor: int) -> str:
    import hashlib

    raw = json.dumps(
        {
            "cycle_id": cycle_id,
            "candidate_sha": candidate_sha,
            "status": status,
            "stage": stage,
            "cursor": cursor,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _error_view(cycle_id: str, error: str, *, request_id: str = "", stage: str = "plan", cursor: int = 0) -> CycleView:
    return CycleView(
        candidate_sha="",
        evidence_digest="",
        status="error",
        stage=stage,
        cycle_id=cycle_id,
        cursor=cursor,
        recoverable=True,
        error=error,
        request_id=request_id,
    )


def _valid_token(val: str) -> bool:
    return bool(val and val.isprintable() and "/" not in val and "\\" not in val and ".." not in val)


def _view_path(root: Path, cycle_id: str) -> Path:
    return confined(Path(root).resolve(), f"{_CYCLES_REL}/views-{cycle_id}.json")


def _requests_path(root: Path) -> Path:
    return confined(Path(root).resolve(), f"{_CYCLES_REL}/requests.json")


def _load_view(root: Path, cycle_id: str) -> CycleView | None:
    path = _view_path(root, cycle_id)
    if not path.is_file():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    return CycleView(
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


def _save_view(root: Path, view: CycleView) -> None:
    _atomic_write_json(_view_path(root, view.cycle_id), asdict(view))


def _load_requests(root: Path) -> dict[str, dict[str, Any]]:
    path = _requests_path(root)
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _record_request(root: Path, request_id: str, op: str, cycle_id: str, view: CycleView) -> None:
    reqs = _load_requests(root)
    reqs[request_id] = {"op": op, "cycle_id": cycle_id, "view": asdict(view)}
    _atomic_write_json(_requests_path(root), reqs)


def _check_request_id(root: Path, request_id: str, op: str, cycle_id: str) -> CycleView | None:
    entry = _load_requests(root).get(request_id)
    if entry is None:
        return None
    if entry.get("op") != op or entry.get("cycle_id") != cycle_id:
        return _error_view(cycle_id, "stale_request_id", request_id=request_id)
    raw = entry["view"]
    return CycleView(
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


def cycle_command_start(
    root: Path,
    *,
    cycle_id: str,
    project: str,
    candidate_sha: str,
    request_id: str,
    stage: str = "plan",
    cancelled: bool = False,
    daemon_available: bool = True,
) -> CycleView:
    """Start a guided cycle idempotently without returning privileged grants."""
    clean_id = str(cycle_id or "").strip()
    clean_req = str(request_id or "").strip()
    clean_sha = str(candidate_sha or "").strip()
    if not daemon_available:
        return _error_view(clean_id, "daemon_unavailable", request_id=clean_req)
    if cancelled:
        return _error_view(clean_id, "review_cancelled", request_id=clean_req)
    if not _valid_token(clean_id) or not _valid_token(clean_req) or not clean_sha:
        return _error_view(clean_id, "invalid_cycle_request", request_id=clean_req)
    resolved = Path(root).resolve()
    replay = _check_request_id(resolved, clean_req, "start", clean_id)
    if replay is not None:
        return replay
    if _load_view(resolved, clean_id) is not None:
        return _error_view(clean_id, "cycle_already_exists", request_id=clean_req)
    eff_stage = stage if stage in CYCLE_STAGES else CYCLE_STAGES[0]
    cursor = CYCLE_STAGES.index(eff_stage)
    ev_dig = _view_digest(clean_id, clean_sha, "running", eff_stage, cursor)
    view = CycleView(
        candidate_sha=clean_sha,
        evidence_digest=ev_dig,
        status="running",
        stage=eff_stage,
        cycle_id=clean_id,
        cursor=cursor,
        recoverable=True,
        error="",
        request_id=clean_req,
    )
    _save_view(resolved, view)
    _record_request(resolved, clean_req, "start", clean_id, view)
    return view


def cycle_command_status(root: Path, *, cycle_id: str, daemon_available: bool = True) -> CycleView:
    """Read current persisted CycleView safely without launching any worker."""
    clean_id = str(cycle_id or "").strip()
    if not daemon_available:
        return _error_view(clean_id, "daemon_unavailable")
    if not _valid_token(clean_id):
        return _error_view(clean_id, "invalid_cycle_request")
    existing = _load_view(Path(root).resolve(), clean_id)
    if existing is None:
        return _error_view(clean_id, "unknown_cycle")
    return existing


def cycle_command_pause(
    root: Path,
    *,
    cycle_id: str,
    request_id: str,
    daemon_available: bool = True,
) -> CycleView:
    """Pause an active cycle idempotently."""
    clean_id = str(cycle_id or "").strip()
    clean_req = str(request_id or "").strip()
    if not daemon_available:
        return _error_view(clean_id, "daemon_unavailable", request_id=clean_req)
    if not _valid_token(clean_id) or not _valid_token(clean_req):
        return _error_view(clean_id, "invalid_cycle_request", request_id=clean_req)
    resolved = Path(root).resolve()
    replay = _check_request_id(resolved, clean_req, "pause", clean_id)
    if replay is not None:
        return replay
    existing = _load_view(resolved, clean_id)
    if existing is None:
        return _error_view(clean_id, "unknown_cycle", request_id=clean_req)
    if existing.status == "completed":
        return _error_view(clean_id, "cycle_already_completed", request_id=clean_req, stage=existing.stage, cursor=existing.cursor)
    ev_dig = _view_digest(clean_id, existing.candidate_sha, "paused", existing.stage, existing.cursor)
    paused = CycleView(
        candidate_sha=existing.candidate_sha,
        evidence_digest=ev_dig,
        status="paused",
        stage=existing.stage,
        cycle_id=clean_id,
        cursor=existing.cursor,
        recoverable=True,
        error="",
        request_id=clean_req,
    )
    _save_view(resolved, paused)
    _record_request(resolved, clean_req, "pause", clean_id, paused)
    return paused


def cycle_command_resume(
    root: Path,
    *,
    cycle_id: str,
    request_id: str,
    cancelled: bool = False,
    daemon_available: bool = True,
) -> CycleView:
    """Resume a paused or interrupted cycle idempotently."""
    clean_id = str(cycle_id or "").strip()
    clean_req = str(request_id or "").strip()
    if not daemon_available:
        return _error_view(clean_id, "daemon_unavailable", request_id=clean_req)
    if cancelled:
        return _error_view(clean_id, "review_cancelled", request_id=clean_req)
    if not _valid_token(clean_id) or not _valid_token(clean_req):
        return _error_view(clean_id, "invalid_cycle_request", request_id=clean_req)
    resolved = Path(root).resolve()
    replay = _check_request_id(resolved, clean_req, "resume", clean_id)
    if replay is not None:
        return replay
    existing = _load_view(resolved, clean_id)
    if existing is None:
        return _error_view(clean_id, "unknown_cycle", request_id=clean_req)
    next_cursor = min(existing.cursor + 1, len(CYCLE_STAGES) - 1)
    next_stage = CYCLE_STAGES[next_cursor]
    ev_dig = _view_digest(clean_id, existing.candidate_sha, "running", next_stage, next_cursor)
    resumed = CycleView(
        candidate_sha=existing.candidate_sha,
        evidence_digest=ev_dig,
        status="running",
        stage=next_stage,
        cycle_id=clean_id,
        cursor=next_cursor,
        recoverable=True,
        error="",
        request_id=clean_req,
    )
    _save_view(resolved, resumed)
    _record_request(resolved, clean_req, "resume", clean_id, resumed)
    return resumed


_R100_REQUIRED_JOURNEYS: tuple[str, ...] = (
    "manual_offline",
    "automation_interrupted_resume",
    "qa_lead_evidence_gap_retest",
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
    sc_get = (lambda k, d="": support_contract.get(k, d)) if isinstance(support_contract, Mapping) else (lambda k, d="": getattr(support_contract, k, d))
    sc_sha = str(sc_get("candidate_sha", "")).strip()
    sc_status = str(sc_get("status", "")).lower()
    sc_digest = str(sc_get("frozen_digest", "")).strip()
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
    ev_dig = _exam_digest({"candidate_sha": sha, "support_contract_digest": sc_digest, "status": status, "completed": completed, "reasons": list(dedup)})
    return JourneyProof(
        candidate_sha=sha,
        evidence_digest=ev_dig,
        status=status,
        completed=completed,
        journeys=tuple(out_rows),
        hold_reasons=dedup,
        support_contract_digest=sc_digest,
    )
