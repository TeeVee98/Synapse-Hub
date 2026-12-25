# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Deterministic release-policy evaluator and decision bindings (v8.0.0 M49)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Mapping, Sequence

from tools.core.policy_pack import resolve_policy_pack
from tools.orchestration.qa_execution import confined
from tools.orchestration.qa_lifecycle import RetestReceipt
from tools.orchestration.qa_merge import RunBundle
from tools.orchestration.qa_shards import label
from tools.orchestration.qa_sync import ReplicaState
from tools.orchestration.qa_view import QualityView
from tools.report.rc_evidence import verify_bundle

_DECISIONS_REL = ".synapse/runtime/qa/decisions"
_LEDGER_FILE = "decisions.jsonl"
_NON_WAIVABLE_REASONS = frozenset({
    "missing_binding",
    "disallowed_target",
    "tampered_evidence",
    "override_rejected",
    "build_sha_mismatch",
})
_DEFAULT_TARGETS: tuple[str, ...] = ("staging", "npm", "pypi", "vscode", "docker", "github-release", "homebrew", "release")


@dataclass(frozen=True)
class PolicyException:
    """Time-bounded, SHA-and-target-bound signed waiver for non-security policy holds."""

    exception_id: str
    reason_code: str
    build_sha: str
    target: str
    approved_by: str
    expires_utc: str
    signature: str = ""


@dataclass(frozen=True)
class ReleasePolicy:
    """Versioned release policy governing deterministic ALLOW / HOLD / DENY decisions."""

    project: str
    policy_version: str = "v1"
    required_environments: tuple[str, ...] = ("staging",)
    critical_cases: tuple[str, ...] = ()
    allowed_targets: tuple[str, ...] = _DEFAULT_TARGETS
    max_staleness_s: int = 300
    require_review_approval: bool = True
    max_open_severe_issues: int = 0
    min_mutation_score: float = 80.0
    policy_pack_digest: str = ""

    def policy_hash(self) -> str:
        """Return deterministic SHA-256 digest of all policy fields."""
        payload = json.dumps(asdict(self), sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class CandidateEvidence:
    """Normalized immutable evidence bundle evaluated against a ReleasePolicy."""

    project: str
    build_sha: str
    source_ref: str
    artifact_digest: str
    target: str
    attempt: str
    recorded_utc: str
    environments_passed: tuple[str, ...] = ()
    critical_results: tuple[tuple[str, str], ...] = ()
    run_bundle: RunBundle | None = None
    replica_state: ReplicaState | None = None
    quality_view: QualityView | None = None
    retest_receipts: tuple[RetestReceipt, ...] = ()
    open_severe_issues: int = 0
    review_approved: bool = False
    tampered: bool = False
    override_requested: bool = False
    exceptions: tuple[PolicyException, ...] = ()
    evidence_links: tuple[str, ...] = ()


@dataclass(frozen=True)
class Decision:
    """Immutable, replayable release-policy decision bound to candidate and policy."""

    build_sha: str
    policy_hash: str
    outcome: str
    reasons: tuple[str, ...]
    decision_id: str = ""
    project: str = ""
    source_ref: str = ""
    artifact_digest: str = ""
    target: str = ""
    attempt: str = ""
    policy_version: str = "v1"
    shadow: bool = False
    evidence_links: tuple[str, ...] = ()
    exceptions_applied: tuple[str, ...] = ()
    evaluated_utc: str = ""
    binding_digest: str = ""


@dataclass(frozen=True)
class ShipEligibility:
    """Read-only /ship readiness contract aligned with CI qa_policy decisions."""

    decision_id: str
    candidate_digest: str
    outcome: str
    reasons: tuple[str, ...]
    build_sha: str = ""
    target: str = ""
    policy_hash: str = ""
    published: bool = False


@dataclass(frozen=True)
class GovernedShip:
    """Read-only verdict combining ShipEligibility, HMAC PromotionDraft, and human approval."""

    decision_id: str
    allowed: bool
    human_approved: bool
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class GateReceipt:
    """Shadow or enforcement comparison receipt between expected and observed outcomes."""

    attempt: str
    expected: str
    observed: str
    matched: bool
    decision_id: str = ""
    build_sha: str = ""
    target: str = ""
    shadow: bool = True


@dataclass(frozen=True)
class ReleaseReceipt:
    """Per-destination authorization verdict before any fan-out publisher executes."""

    decision_id: str
    destination: str
    allowed: bool
    build_sha: str = ""
    artifact_digest: str = ""
    target: str = ""
    policy_hash: str = ""
    reason: str = ""


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_utc(value: str) -> float | None:
    text = value.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def _exception_payload(exc: PolicyException) -> bytes:
    body = {
        "exception_id": exc.exception_id,
        "reason_code": exc.reason_code,
        "build_sha": exc.build_sha,
        "target": exc.target,
        "approved_by": exc.approved_by,
        "expires_utc": exc.expires_utc,
    }
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def sign_policy_exception(exc: PolicyException, key: bytes) -> str:
    """Compute HMAC-SHA256 signature over a PolicyException binding."""
    if not key:
        raise ValueError("Exception signing key must be non-empty")
    return hmac.new(key, _exception_payload(exc), hashlib.sha256).hexdigest()


def _verify_exception(
    exc: PolicyException,
    *,
    build_sha: str,
    target: str,
    now_ts: float,
    key: bytes,
) -> str:
    if exc.reason_code in _NON_WAIVABLE_REASONS:
        return "exception_not_waivable"
    if not exc.approved_by.strip():
        return "exception_unapproved"
    if exc.build_sha != build_sha or exc.target != target:
        return "exception_binding_mismatch"
    exp_ts = _parse_utc(exc.expires_utc)
    if exp_ts is None or exp_ts <= now_ts:
        return "exception_expired"
    if not key:
        return "exception_key_missing"
    if not exc.signature:
        return "exception_unsigned"
    expected = sign_policy_exception(exc, key)
    if not hmac.compare_digest(exc.signature, expected):
        return "exception_invalid_signature"
    return ""


def _collect_findings(policy: ReleasePolicy, evidence: CandidateEvidence, now_ts: float) -> tuple[list[str], list[str]]:
    deny: list[str] = []
    hold: list[str] = []
    if not all((evidence.project.strip(), evidence.build_sha.strip(), evidence.source_ref.strip(),
                evidence.artifact_digest.strip(), evidence.target.strip(), evidence.attempt.strip())):
        deny.append("missing_binding")
    if evidence.target not in policy.allowed_targets:
        deny.append("disallowed_target")
    if evidence.tampered:
        deny.append("tampered_evidence")
    if evidence.override_requested:
        deny.append("override_rejected")
    if evidence.open_severe_issues > policy.max_open_severe_issues:
        deny.append("severe_issue_open")

    crit_map = dict(evidence.critical_results)
    for case_id in policy.critical_cases:
        status = crit_map.get(case_id)
        if status is None:
            hold.append("critical_case_missing")
        elif status == "failed":
            deny.append("critical_case_failed")
        elif status != "passed":
            hold.append("critical_case_unknown")

    for env_name in policy.required_environments:
        if env_name not in evidence.environments_passed:
            hold.append("missing_environment")

    rec_ts = _parse_utc(evidence.recorded_utc)
    if rec_ts is None or (now_ts - rec_ts) > policy.max_staleness_s or (rec_ts - now_ts) > 60:
        hold.append("stale_evidence")
    if policy.require_review_approval and not evidence.review_approved:
        hold.append("missing_review_approval")
    _check_linked_evidence(evidence, deny, hold)
    return deny, hold


def _check_linked_evidence(evidence: CandidateEvidence, deny: list[str], hold: list[str]) -> None:
    rb = evidence.run_bundle
    if rb is not None:
        if rb.verdict == "failed":
            deny.append("run_bundle_failed")
        if rb.missing > 0 or rb.verdict == "blocked":
            hold.append("incomplete_shards")
    rep = evidence.replica_state
    if rep is not None:
        try:
            cursor_seq = int(rep.cursor) if rep.cursor else 0
        except ValueError:
            cursor_seq = -1
        if rep.stale or rep.pending > 0 or rep.conflicts > 0 or cursor_seq < rep.watermark:
            hold.append("replica_not_synced")
    qv = evidence.quality_view
    if qv is not None:
        if qv.stale:
            hold.append("quality_view_stale")
        if qv.incomplete > 0:
            hold.append("quality_view_incomplete")
    for rr in evidence.retest_receipts:
        if rr.outcome == "reopened":
            deny.append("retest_reopened")
        elif rr.outcome == "blocked_for_review":
            hold.append("retest_blocked")


def _apply_exceptions(
    deny: list[str],
    hold: list[str],
    evidence: CandidateEvidence,
    now_ts: float,
    key: bytes,
) -> tuple[list[str], list[str], tuple[str, ...]]:
    applied: list[str] = []
    extra_hold: list[str] = []
    remaining_deny = set(deny)
    remaining_hold = set(hold)
    for exc in evidence.exceptions:
        err = _verify_exception(exc, build_sha=evidence.build_sha, target=evidence.target, now_ts=now_ts, key=key)
        if err:
            extra_hold.append(err)
            continue
        if exc.reason_code in remaining_hold or exc.reason_code in remaining_deny:
            remaining_hold.discard(exc.reason_code)
            remaining_deny.discard(exc.reason_code)
            applied.append(exc.exception_id)
    final_hold = sorted(remaining_hold | set(extra_hold))
    return sorted(remaining_deny), final_hold, tuple(sorted(applied))


def evaluate_release_policy(
    policy: ReleasePolicy,
    evidence: CandidateEvidence,
    *,
    now_utc: str | None = None,
    shadow: bool = False,
    exception_key: bytes = b"",
) -> Decision:
    """Evaluate a candidate deterministically into ALLOW, HOLD, or DENY."""
    eval_utc = now_utc or _utc_now()
    now_ts = _parse_utc(eval_utc)
    if now_ts is None:
        raise ValueError(f"Invalid now_utc timestamp: {eval_utc}")
    p_hash = policy.policy_hash()
    deny, hold = _collect_findings(policy, evidence, now_ts)
    if evidence.exceptions:
        deny, hold, applied = _apply_exceptions(deny, hold, evidence, now_ts, exception_key)
    else:
        deny, hold, applied = sorted(set(deny)), sorted(set(hold)), ()

    if deny:
        outcome = "DENY"
        reasons = tuple(deny + [r for r in hold if r not in deny])
    elif hold:
        outcome = "HOLD"
        reasons = tuple(hold)
    else:
        outcome = "ALLOW"
        reasons = ("policy_satisfied",)

    bind_seed = "|".join([
        policy.project, evidence.build_sha, evidence.source_ref, evidence.artifact_digest,
        evidence.target, evidence.attempt, p_hash, outcome, ",".join(reasons), "1" if shadow else "0",
    ])
    bind_digest = hashlib.sha256(bind_seed.encode("utf-8")).hexdigest()
    return Decision(
        build_sha=evidence.build_sha,
        policy_hash=p_hash,
        outcome=outcome,
        reasons=reasons,
        decision_id="dec-" + bind_digest[:20],
        project=policy.project,
        source_ref=evidence.source_ref,
        artifact_digest=evidence.artifact_digest,
        target=evidence.target,
        attempt=evidence.attempt,
        policy_version=policy.policy_version,
        shadow=shadow,
        evidence_links=tuple(evidence.evidence_links),
        exceptions_applied=applied,
        evaluated_utc=eval_utc,
        binding_digest=bind_digest,
    )


def evaluate_ship_eligibility(
    policy: ReleasePolicy,
    evidence: CandidateEvidence,
    *,
    now_utc: str | None = None,
    exception_key: bytes = b"",
) -> ShipEligibility:
    """Evaluate /ship readiness using the exact same deterministic policy engine as CI."""
    dec = evaluate_release_policy(policy, evidence, now_utc=now_utc, shadow=False, exception_key=exception_key)
    return ShipEligibility(
        decision_id=dec.decision_id,
        candidate_digest=dec.artifact_digest,
        outcome=dec.outcome,
        reasons=dec.reasons,
        build_sha=dec.build_sha,
        target=dec.target,
        policy_hash=dec.policy_hash,
        published=False,
    )


def evaluate_promotion(
    draft: Any,
    eligibility: ShipEligibility,
    *,
    hmac_key: bytes = b"",
    expected_candidate_digest: str = "",
    human_approved: bool = False,
    approver: str = "",
) -> GovernedShip:
    """Evaluate a PromotionDraft read-only inside qa_policy before any /ship side effects."""
    import importlib

    verify_promotion_draft = importlib.import_module("tools.harness.promotion_bridge").verify_promotion_draft

    reasons: list[str] = []
    if eligibility.outcome != "ALLOW":
        reasons.append("ship_eligibility_not_allow")
    exp_digest = expected_candidate_digest or eligibility.candidate_digest
    draft_ok, draft_reasons = verify_promotion_draft(
        draft,
        hmac_key=hmac_key,
        expected_candidate_digest=exp_digest or None,
        expected_policy_hash=eligibility.policy_hash or None,
    )
    if not draft_ok:
        reasons.extend(draft_reasons)
    is_human = (human_approved is True) and bool(isinstance(approver, str) and approver.strip())
    if not is_human:
        reasons.append("human_approval_required")
    dedup = tuple(dict.fromkeys(reasons))
    if dedup:
        return GovernedShip(
            decision_id=eligibility.decision_id,
            allowed=False,
            human_approved=is_human,
            reasons=dedup,
        )
    return GovernedShip(
        decision_id=eligibility.decision_id,
        allowed=True,
        human_approved=True,
        reasons=("approved_draft_only",),
    )


def load_policy_with_pack(
    root: Path,
    config_path: Path,
    *,
    pin: str | None = None,
    project: str = "default",
    required_environments: tuple[str, ...] = ("staging",),
    critical_cases: tuple[str, ...] = (),
) -> ReleasePolicy:
    """Adapt policy_pack.resolve_policy_pack into a versioned ReleasePolicy."""
    _cfg, receipt = resolve_policy_pack(root, config_path, pin=pin)
    return ReleasePolicy(
        project=project,
        policy_version=receipt.version,
        required_environments=required_environments,
        critical_cases=critical_cases,
        min_mutation_score=float(receipt.floor),
        policy_pack_digest=receipt.digest,
    )


def verify_rc_evidence_manifest(root: Path, manifest: dict[str, Any], attempt: str) -> bool:
    """Delegate release-candidate bundle verification to tools.report.rc_evidence."""
    return verify_bundle(Path(root).resolve(), manifest, attempt)


def verify_decision_for_destination(
    decision: Decision,
    *,
    expected_build_sha: str,
    expected_artifact_digest: str,
    expected_target: str,
    expected_policy_hash: str,
    destination: str,
    expected_attempt: str | None = None,
    expected_source_ref: str | None = None,
) -> ReleaseReceipt:
    """Authorize one destination strictly when a non-shadow ALLOW decision matches every binding."""
    if decision.outcome != "ALLOW":
        return ReleaseReceipt(
            decision_id=decision.decision_id, destination=destination, allowed=False,
            build_sha=decision.build_sha, artifact_digest=decision.artifact_digest,
            target=decision.target, policy_hash=decision.policy_hash, reason=f"outcome_{decision.outcome.lower()}",
        )
    if decision.shadow:
        return ReleaseReceipt(
            decision_id=decision.decision_id, destination=destination, allowed=False,
            build_sha=decision.build_sha, artifact_digest=decision.artifact_digest,
            target=decision.target, policy_hash=decision.policy_hash, reason="shadow_decision_not_authorizable",
        )
    required_ok = all((
        expected_build_sha, expected_artifact_digest, expected_target, expected_policy_hash,
    ))
    attempt_mismatch = expected_attempt is not None and decision.attempt != expected_attempt
    ref_mismatch = expected_source_ref is not None and decision.source_ref != expected_source_ref
    if (not required_ok
            or decision.build_sha != expected_build_sha
            or decision.artifact_digest != expected_artifact_digest
            or decision.target != expected_target
            or decision.policy_hash != expected_policy_hash
            or attempt_mismatch
            or ref_mismatch):
        return ReleaseReceipt(
            decision_id=decision.decision_id, destination=destination, allowed=False,
            build_sha=decision.build_sha, artifact_digest=decision.artifact_digest,
            target=decision.target, policy_hash=decision.policy_hash, reason="decision_binding_mismatch",
        )
    return ReleaseReceipt(
        decision_id=decision.decision_id, destination=destination, allowed=True,
        build_sha=decision.build_sha, artifact_digest=decision.artifact_digest,
        target=decision.target, policy_hash=decision.policy_hash, reason="authorized",
    )


def replay_adjudicated_builds(
    policy: ReleasePolicy,
    cases: Sequence[tuple[CandidateEvidence, str]],
    *,
    now_utc: str | None = None,
    shadow: bool = True,
) -> dict[str, Any]:
    """Replay adjudicated builds and count matched verdicts, false allows, and shadow streak."""
    matched = 0
    false_allows = 0
    known_rejects = 0
    streak = 0
    max_streak = 0
    for evidence, expected in cases:
        dec = evaluate_release_policy(policy, evidence, now_utc=now_utc, shadow=shadow)
        if expected != "ALLOW":
            known_rejects += 1
            if dec.outcome == "ALLOW":
                false_allows += 1
        if dec.outcome == expected:
            matched += 1
            streak += 1
            max_streak = max(max_streak, streak)
        else:
            streak = 0
    return {
        "total": len(cases),
        "known_rejects": known_rejects,
        "matched": matched,
        "false_allows": false_allows,
        "shadow_consecutive_clean": max_streak,
    }


def _atomic_write_json(path: Path, data: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        pending = Path(tmp) / "pending"
        pending.write_bytes(raw)
        os.replace(pending, path)


def persist_decision(root: Path, decision: Decision) -> Path:
    """Persist an immutable Decision record and append LF-only audit line."""
    folder = confined(Path(root).resolve(), _DECISIONS_REL)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{decision.decision_id}.json"
    if not path.exists():
        _atomic_write_json(path, asdict(decision))
        ledger = folder / _LEDGER_FILE
        line = json.dumps(asdict(decision), sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"
        with ledger.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(line)
    return path


def load_decision(root: Path, decision_id: str) -> Decision | None:
    """Load one persisted Decision by ID without mutating storage."""
    if not decision_id.startswith("dec-"):
        return None
    folder = confined(Path(root).resolve(), _DECISIONS_REL)
    path = folder / f"{decision_id}.json"
    if not path.is_file():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    return Decision(
        build_sha=str(raw["build_sha"]),
        policy_hash=str(raw["policy_hash"]),
        outcome=str(raw["outcome"]),
        reasons=tuple(str(r) for r in raw.get("reasons", ())),
        decision_id=str(raw.get("decision_id", decision_id)),
        project=str(raw.get("project", "")),
        source_ref=str(raw.get("source_ref", "")),
        artifact_digest=str(raw.get("artifact_digest", "")),
        target=str(raw.get("target", "")),
        attempt=str(raw.get("attempt", "")),
        policy_version=str(raw.get("policy_version", "v1")),
        shadow=bool(raw.get("shadow", False)),
        evidence_links=tuple(str(r) for r in raw.get("evidence_links", ())),
        exceptions_applied=tuple(str(r) for r in raw.get("exceptions_applied", ())),
        evaluated_utc=str(raw.get("evaluated_utc", "")),
        binding_digest=str(raw.get("binding_digest", "")),
    )


def gate_status(root: Path, *, project: str | None = None) -> dict[str, Any]:
    """Return strictly read-only summary of persisted decisions (creates zero files)."""
    if project is not None:
        label(project)
    folder = confined(Path(root).resolve(), _DECISIONS_REL)
    if not folder.is_dir():
        return {"project": project or "all", "decisions": 0, "allow_count": 0, "hold_count": 0, "deny_count": 0}
    counts = {"ALLOW": 0, "HOLD": 0, "DENY": 0}
    total = 0
    for item in sorted(folder.glob("dec-*.json")):
        raw = json.loads(item.read_text(encoding="utf-8"))
        if project is not None and raw.get("project") != project:
            continue
        total += 1
        outcome = str(raw.get("outcome", ""))
        if outcome in counts:
            counts[outcome] += 1
    return {
        "project": project or "all",
        "decisions": total,
        "allow_count": counts["ALLOW"],
        "hold_count": counts["HOLD"],
        "deny_count": counts["DENY"],
    }


def evidence_from_dict(raw: Mapping[str, Any]) -> CandidateEvidence:
    """Construct CandidateEvidence from a JSON dictionary."""
    rb_raw = raw.get("run_bundle")
    rb = None
    if isinstance(rb_raw, Mapping):
        rb = RunBundle(
            manifest_id=str(rb_raw.get("manifest_id", "m")),
            received=int(rb_raw.get("received", 1)),
            missing=int(rb_raw.get("missing", 0)),
            verdict=str(rb_raw.get("verdict", "passed")),
            workers=tuple(str(x) for x in rb_raw.get("workers", ())),
            attempts=(),
        )
    elif "run_bundle_missing" in raw or "run_bundle_verdict" in raw:
        missing_raw = raw.get("run_bundle_missing", 0)
        missing_count = int(missing_raw) if isinstance(missing_raw, int) else len(missing_raw)
        rb = RunBundle(
            manifest_id="m",
            received=int(raw.get("run_bundle_received", 1)),
            missing=missing_count,
            verdict=str(raw.get("run_bundle_verdict", "passed")),
            workers=tuple(str(x) for x in raw.get("run_bundle_workers", ())),
            attempts=(),
        )
    rep_raw = raw.get("replica_state")
    rep = None
    if isinstance(rep_raw, Mapping):
        rep = ReplicaState(
            cursor=str(rep_raw.get("cursor", "")),
            pending=int(rep_raw.get("pending", 0)),
            conflicts=int(rep_raw.get("conflicts", 0)),
            lag_ms=int(rep_raw.get("lag_ms", 0)),
            project=str(rep_raw.get("project", "")),
            watermark=int(rep_raw.get("watermark", 0)),
            stale=bool(rep_raw.get("stale", False)),
            last_sync_utc=str(rep_raw.get("last_sync_utc", "")),
        )
    qv_raw = raw.get("quality_view")
    qv = None
    if isinstance(qv_raw, Mapping):
        qv = QualityView(
            project=str(qv_raw.get("project", "")),
            watermark=str(qv_raw.get("watermark", "")),
            incomplete=int(qv_raw.get("incomplete", 0)),
            stale=bool(qv_raw.get("stale", False)),
        )
    rr_items = tuple(
        RetestReceipt(
            issue_key=str(item.get("issue_key", "")),
            fix_sha=str(item.get("fix_sha", "")),
            run_id=str(item.get("run_id", "")),
            outcome=str(item.get("outcome", "")),
            project=str(item.get("project", "")),
            fingerprint=str(item.get("fingerprint", "")),
            transition_applied=str(item.get("transition_applied", "")),
            blocked_reasons=tuple(str(x) for x in item.get("blocked_reasons", ())),
            impacted_cases=tuple(str(x) for x in item.get("impacted_cases", ())),
            passed_cases=int(item.get("passed_cases", 0)),
            failed_cases=int(item.get("failed_cases", 0)),
            missing_cases=int(item.get("missing_cases", 0)),
            recorded_utc=str(item.get("recorded_utc", "")),
        )
        for item in raw.get("retest_receipts", ())
        if isinstance(item, Mapping)
    )
    exc_items = tuple(
        PolicyException(
            exception_id=str(item.get("exception_id", "")),
            reason_code=str(item.get("reason_code", "")),
            build_sha=str(item.get("build_sha", "")),
            target=str(item.get("target", "")),
            approved_by=str(item.get("approved_by", "")),
            expires_utc=str(item.get("expires_utc", "")),
            signature=str(item.get("signature", "")),
        )
        for item in raw.get("exceptions", ())
        if isinstance(item, Mapping)
    )
    return CandidateEvidence(
        project=str(raw.get("project", "")),
        build_sha=str(raw.get("build_sha", "")),
        source_ref=str(raw.get("source_ref", "")),
        artifact_digest=str(raw.get("artifact_digest", "")),
        target=str(raw.get("target", "")),
        attempt=str(raw.get("attempt", "1")),
        recorded_utc=str(raw.get("recorded_utc") or ""),
        environments_passed=tuple(str(x) for x in raw.get("environments_passed", ())),
        critical_results=tuple((str(p[0]), str(p[1])) for p in raw.get("critical_results", ()) if len(p) == 2),
        run_bundle=rb,
        replica_state=rep,
        quality_view=qv,
        retest_receipts=rr_items,
        open_severe_issues=int(raw.get("open_severe_issues", 0)),
        review_approved=bool(raw.get("review_approved", False)),
        tampered=bool(raw.get("tampered", False)),
        override_requested=bool(raw.get("override_requested", False)),
        exceptions=exc_items,
        evidence_links=tuple(str(x) for x in raw.get("evidence_links", ())),
    )


def policy_from_dict(raw: Mapping[str, Any]) -> ReleasePolicy:
    """Construct ReleasePolicy from a JSON dictionary."""
    return ReleasePolicy(
        project=str(raw.get("project", "default")),
        policy_version=str(raw.get("policy_version", "v1")),
        required_environments=tuple(str(x) for x in raw.get("required_environments", ("staging",))),
        critical_cases=tuple(str(x) for x in raw.get("critical_cases", ())),
        allowed_targets=tuple(str(x) for x in raw.get("allowed_targets", _DEFAULT_TARGETS)),
        max_staleness_s=int(raw.get("max_staleness_s", 300)),
        require_review_approval=bool(raw.get("require_review_approval", True)),
        max_open_severe_issues=int(raw.get("max_open_severe_issues", 0)),
        min_mutation_score=float(raw.get("min_mutation_score", 80.0)),
        policy_pack_digest=str(raw.get("policy_pack_digest", "")),
    )


@dataclass(frozen=True)
class RegressionFloorPolicy:
    """Mandatory regression floor rules evaluated strictly before any ranking step."""

    project: str
    env: str
    role: str
    candidate_sha: str = ""
    budget_ms: int | None = None
    default_full_suite: bool = True
    smoke_tests: tuple[str, ...] = ()
    recovery_tests: tuple[str, ...] = ()
    contract_consumers: tuple[str, ...] = ()
    permission_tests: tuple[str, ...] = ()
    high_severity_failures: tuple[str, ...] = ()
    changed_permissions: bool = False


@dataclass(frozen=True)
class RegressionFloorDecision:
    """Deterministic RegressionFloor output binding mandatory floor and budget status."""

    candidate_sha: str
    evidence_digest: str
    status: str
    required: int
    mandatory_files: tuple[str, ...]
    optional_files: tuple[str, ...]
    excluded_files: tuple[str, ...]
    pinned_reasons: dict[str, tuple[str, ...]]
    full_suite_enforced: bool
    reduction_blocked: bool
    block_reasons: tuple[str, ...]
    budget_ms: int | None
    mandatory_duration_ms: int
    budget_overrun: bool
    overrun_ms: int


def _collect_pinned_floor(
    policy: RegressionFloorPolicy,
    candidates: set[str],
) -> dict[str, tuple[str, ...]]:
    buckets: list[tuple[str, tuple[str, ...]]] = [
        ("high_severity_failure", policy.high_severity_failures),
        ("contract_consumer", policy.contract_consumers),
        ("recovery", policy.recovery_tests),
        ("smoke", policy.smoke_tests),
    ]
    if policy.changed_permissions:
        buckets.insert(0, ("changed_permission", policy.permission_tests))
    reasons: dict[str, list[str]] = {}
    for reason, items in buckets:
        for raw in items:
            norm = str(raw).strip().replace("\\", "/")
            if norm in candidates:
                reasons.setdefault(norm, [])
                if reason not in reasons[norm]:
                    reasons[norm].append(reason)
    return {k: tuple(v) for k, v in sorted(reasons.items())}


def _floor_block_reasons(
    policy: RegressionFloorPolicy,
    impact_set: Mapping[str, Any] | None,
) -> tuple[str, ...]:
    blocks: list[str] = []
    if not str(policy.role or "").strip():
        blocks.append("missing_role")
    if not str(policy.env or "").strip():
        blocks.append("missing_env")
    if impact_set and impact_set.get("fallback_full_suite"):
        fb_reason = str(impact_set.get("fallback_reason") or "unknown").strip()
        blocks.append(f"impact_fallback:{fb_reason}")
    if policy.budget_ms is not None and policy.budget_ms <= 0:
        blocks.append("zero_budget")
    return tuple(blocks)


def _select_optional_under_budget(
    ordered_candidates: Sequence[str],
    mandatory_set: set[str],
    impact_set: Mapping[str, Any] | None,
    dur_map: Mapping[str, int],
    budget_ms: int | None,
    overrun: bool,
) -> tuple[str, ...]:
    impact_selected = {
        str(f).strip().replace("\\", "/")
        for f in (impact_set.get("selected_tests") or ())
    } if impact_set else set()
    eligible = sorted(f for f in ordered_candidates if f not in mandatory_set and f in impact_selected)
    if budget_ms is None:
        return tuple(eligible)
    if overrun:
        return ()
    remaining = budget_ms - sum(max(0, int(dur_map.get(f, 0))) for f in mandatory_set)
    picked: list[str] = []
    for f in eligible:
        cost = max(0, int(dur_map.get(f, 0)))
        if cost <= remaining:
            picked.append(f)
            remaining -= cost
    return tuple(picked)


def evaluate_regression_floor(
    policy: RegressionFloorPolicy,
    candidate_files: Sequence[str],
    *,
    durations_ms: Mapping[str, int] | None = None,
    impact_set: Mapping[str, Any] | None = None,
    allow_reduction: bool = False,
) -> RegressionFloorDecision:
    """Pin mandatory regression floor before ranking; keep full suite as default."""
    ordered_candidates = sorted({str(f).strip().replace("\\", "/") for f in candidate_files if str(f).strip()})
    cand_set = set(ordered_candidates)
    pinned = _collect_pinned_floor(policy, cand_set)
    mandatory = tuple(sorted(pinned))
    mandatory_set = set(mandatory)
    dur_map = durations_ms or {}
    mandatory_dur = sum(max(0, int(dur_map.get(f, 0))) for f in mandatory)
    blocks = _floor_block_reasons(policy, impact_set)
    zero_budget = policy.budget_ms is not None and policy.budget_ms <= 0
    overrun = False
    overrun_ms = 0
    if policy.budget_ms is not None:
        overrun = zero_budget or mandatory_dur > policy.budget_ms
        overrun_ms = mandatory_dur if zero_budget else max(0, mandatory_dur - policy.budget_ms)

    enforce_full = (not allow_reduction) or bool(blocks)
    if enforce_full:
        optional = tuple(f for f in ordered_candidates if f not in mandatory_set)
        excluded: tuple[str, ...] = ()
    else:
        optional = _select_optional_under_budget(ordered_candidates, mandatory_set, impact_set, dur_map, policy.budget_ms, overrun)
        opt_set = set(optional)
        excluded = tuple(f for f in ordered_candidates if f not in mandatory_set and f not in opt_set)

    if zero_budget and allow_reduction:
        status = "blocked_zero_budget"
    elif blocks and allow_reduction:
        status = "blocked_full_suite"
    elif overrun:
        status = "overrun"
    elif enforce_full:
        status = "full_suite"
    else:
        status = "scoped"

    payload = {
        "project": policy.project,
        "env": policy.env,
        "role": policy.role,
        "candidate_sha": policy.candidate_sha,
        "budget_ms": policy.budget_ms,
        "allow_reduction": bool(allow_reduction),
        "mandatory_files": list(mandatory),
        "optional_files": list(optional),
        "excluded_files": list(excluded),
        "pinned_reasons": {k: list(v) for k, v in pinned.items()},
        "block_reasons": list(blocks),
        "status": status,
        "mandatory_duration_ms": mandatory_dur,
        "overrun_ms": overrun_ms,
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()
    return RegressionFloorDecision(
        candidate_sha=policy.candidate_sha,
        evidence_digest=digest,
        status=status,
        required=len(mandatory),
        mandatory_files=mandatory,
        optional_files=optional,
        excluded_files=excluded,
        pinned_reasons=pinned,
        full_suite_enforced=enforce_full,
        reduction_blocked=bool(blocks) and bool(allow_reduction),
        block_reasons=blocks if allow_reduction else (),
        budget_ms=policy.budget_ms,
        mandatory_duration_ms=mandatory_dur,
        budget_overrun=overrun,
        overrun_ms=overrun_ms,
    )


def _canonical_sha256(payload: Mapping[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True)
class SupportContract:
    """Frozen v10.0.0 release support surface bound to one candidate SHA (M56)."""

    candidate_sha: str
    evidence_digest: str
    status: str
    enabled_count: int
    policy_version: str = "v10.0.0"
    required_capabilities: tuple[str, ...] = ()
    optional_capabilities: tuple[str, ...] = ()
    supported_platforms: tuple[str, ...] = ()
    supported_providers: tuple[str, ...] = ()
    manual_mode_guaranteed: bool = True
    frozen_digest: str = ""
    hold_reasons: tuple[str, ...] = ()


def freeze_support_contract(
    candidate_sha: str,
    *,
    required_capabilities: Sequence[str],
    optional_capabilities: Sequence[str] = (),
    supported_platforms: Sequence[str] = (),
    supported_providers: Sequence[str] = (),
    adoption_decision: Mapping[str, Any] | Any = None,
    manual_mode_guaranteed: bool = True,
) -> SupportContract:
    """Freeze required vs optional capabilities before acceptance measurement."""
    from tools.orchestration.qa_workflow_bridge import compute_support_surface_binding

    sha = str(candidate_sha or "").strip()
    req = tuple(sorted({str(x).strip() for x in required_capabilities if str(x).strip()}))
    opt = tuple(sorted({str(x).strip() for x in optional_capabilities if str(x).strip() and str(x).strip() not in req}))
    plats = tuple(sorted({str(x).strip() for x in supported_platforms if str(x).strip()}))
    provs = tuple(sorted({str(x).strip() for x in supported_providers if str(x).strip()}))
    reasons: list[str] = []
    if not sha:
        reasons.append("missing_candidate_sha")
    if not req:
        reasons.append("empty_required_capabilities")
    if not manual_mode_guaranteed:
        reasons.append("manual_mode_not_guaranteed")
    if adoption_decision is not None:
        ad_status = adoption_decision.get("status") if isinstance(adoption_decision, Mapping) else getattr(adoption_decision, "status", "")
        if str(ad_status).lower() == "suspend":
            reasons.append("adoption_suspended")
    frozen = compute_support_surface_binding(sha, req, opt, plats)
    status = "hold" if reasons else "frozen"
    ev_dig = _canonical_sha256({"frozen_digest": frozen, "status": status, "reasons": reasons, "providers": list(provs)})
    return SupportContract(
        candidate_sha=sha,
        evidence_digest=ev_dig,
        status=status,
        enabled_count=len(req) + len(opt),
        required_capabilities=req,
        optional_capabilities=opt,
        supported_platforms=plats,
        supported_providers=provs,
        manual_mode_guaranteed=bool(manual_mode_guaranteed),
        frozen_digest=frozen,
        hold_reasons=tuple(reasons),
    )


def verify_support_contract(
    contract: SupportContract,
    *,
    observed_required: Mapping[str, bool],
    candidate_sha: str,
    proposed_required: Sequence[str] | None = None,
) -> SupportContract:
    """Verify frozen contract without permitting post-measurement scope reclassification."""
    sha = str(candidate_sha or "").strip()
    reasons: list[str] = list(contract.hold_reasons)
    if sha != contract.candidate_sha:
        reasons.append("candidate_sha_mismatch")
    if not contract.manual_mode_guaranteed and "manual_mode_not_guaranteed" not in reasons:
        reasons.append("manual_mode_not_guaranteed")
    failed = [cap for cap in contract.required_capabilities if observed_required.get(cap) is not True]
    for cap in failed:
        reasons.append(f"required_failed:{cap}")
    reclassified = False
    if proposed_required is not None:
        prop_set = {str(x).strip() for x in proposed_required if str(x).strip()}
        dropped = sorted(set(contract.required_capabilities) - prop_set)
        if dropped:
            reclassified = True
            reasons.append("post_measurement_reclassification_rejected")
    dedup = tuple(dict.fromkeys(reasons))
    if reclassified:
        status = "rejected_scope_alteration"
    elif dedup:
        status = "hold"
    else:
        status = "verified"
    ev_dig = _canonical_sha256({
        "frozen_digest": contract.frozen_digest,
        "candidate_sha": sha,
        "status": status,
        "reasons": list(dedup),
    })
    return SupportContract(
        candidate_sha=contract.candidate_sha,
        evidence_digest=ev_dig,
        status=status,
        enabled_count=contract.enabled_count,
        policy_version=contract.policy_version,
        required_capabilities=contract.required_capabilities,
        optional_capabilities=contract.optional_capabilities,
        supported_platforms=contract.supported_platforms,
        supported_providers=contract.supported_providers,
        manual_mode_guaranteed=contract.manual_mode_guaranteed,
        frozen_digest=contract.frozen_digest,
        hold_reasons=dedup,
    )


_REQUIRED_KILL_SWITCHES: tuple[str, ...] = (
    "ai",
    "external_connectors",
    "knowledge_sharing",
    "new_ranking",
)


@dataclass(frozen=True)
class RollbackDrill:
    """Immutable M59 operational handover and timed rollback drill receipt."""

    candidate_sha: str
    evidence_digest: str
    status: str
    recovery_minutes: int
    kill_switches_verified: tuple[str, ...] = ()
    manual_qa_isolated: bool = False
    data_mismatches: int = 0
    incident_owner: str = ""
    support_route: str = ""
    observation_window_hours: int = 0
    hold_reasons: tuple[str, ...] = ()


def evaluate_rollback_drill(
    drill: Mapping[str, Any],
    *,
    candidate_sha: str,
    max_recovery_minutes: int = 30,
) -> RollbackDrill:
    """Validate kill-switch independence, manual QA isolation, and timed restore <= 30 min."""
    sha = str(candidate_sha or "").strip()
    d = drill if isinstance(drill, Mapping) else {}
    raw_switches = d.get("kill_switches_verified") or ()
    switches = tuple(sorted({str(s).strip() for s in raw_switches if str(s).strip()}))
    rec_raw = d.get("recovery_minutes")
    rec_min = int(rec_raw) if isinstance(rec_raw, int) and not isinstance(rec_raw, bool) else -1
    mm_raw = d.get("data_mismatches", 0)
    mismatches = int(mm_raw) if isinstance(mm_raw, int) and not isinstance(mm_raw, bool) else 1
    win_raw = d.get("observation_window_hours", 0)
    obs_hours = int(win_raw) if isinstance(win_raw, int) and not isinstance(win_raw, bool) else 0
    isolated = d.get("manual_qa_isolated") is True
    owner = str(d.get("incident_owner") or "").strip()
    route = str(d.get("support_route") or "").strip()
    hashes_ok = d.get("evidence_hashes_intact") is True

    reasons: list[str] = []
    if not sha or str(d.get("candidate_sha") or "").strip() != sha:
        reasons.append("candidate_sha_mismatch")
    for sw in _REQUIRED_KILL_SWITCHES:
        if sw not in switches:
            reasons.append(f"missing_kill_switch:{sw}")
    if not isolated:
        reasons.append("manual_qa_not_isolated")
    if rec_min < 0 or rec_min > max_recovery_minutes:
        reasons.append("recovery_exceeded_limit")
    if mismatches != 0:
        reasons.append("data_mismatch_detected")
    if not hashes_ok:
        reasons.append("evidence_hashes_unverified")
    if not owner:
        reasons.append("missing_incident_owner")
    if not route:
        reasons.append("missing_support_route")
    if obs_hours < 48:
        reasons.append("observation_window_too_short")

    dedup = tuple(dict.fromkeys(reasons))
    status = "passed" if not dedup else "hold"
    ev_dig = _canonical_sha256({
        "candidate_sha": sha,
        "status": status,
        "recovery_minutes": rec_min,
        "kill_switches": list(switches),
        "reasons": list(dedup),
    })
    return RollbackDrill(
        candidate_sha=sha,
        evidence_digest=ev_dig,
        status=status,
        recovery_minutes=max(0, rec_min),
        kill_switches_verified=switches,
        manual_qa_isolated=isolated,
        data_mismatches=mismatches,
        incident_owner=owner,
        support_route=route,
        observation_window_hours=obs_hours,
        hold_reasons=dedup,
    )


_REQUIRED_RELEASE_RECEIPTS: tuple[str, ...] = (
    "BaselineReceipt",
    "ControlTrial",
    "ReviewQueue",
    "SelectionTrial",
    "BuildReport",
    "SyncReceiptView",
    "NetworkDecision",
    "AdoptionDecision",
    "RollbackDrill",
)
_BLOCKING_RECEIPT_STATES = frozenset({
    "hold", "blocked", "failed", "suspend", "denied", "pending_field_observation", "",
})


@dataclass(frozen=True)
class ReleaseRecord:
    """Strictly read-only R100 go-or-hold release recommendation record (M60)."""

    candidate_sha: str
    evidence_digest: str
    status: str
    authorized: bool
    decision: str = "HOLD"
    support_matrix: dict[str, Any] = field(default_factory=dict)
    owners: dict[str, str] = field(default_factory=dict)
    blockers: tuple[str, ...] = ()
    waivers: tuple[str, ...] = ()
    verified_utc: str = ""
    expires_utc: str = ""
    rollback_ref: str = ""
    follow_up_utc: str = ""
    network_authorized: bool = False
    connector_authorized: bool = False
    read_only: bool = True


def _validate_receipt_entry(key: str, rec: Any, sha: str) -> list[str]:
    if not isinstance(rec, Mapping):
        return [f"missing_receipt:{key}"]
    out: list[str] = []
    if str(rec.get("candidate_sha") or "").strip() != sha:
        out.append(f"sha_mismatch:{key}")
    if str(rec.get("status") or "").strip().lower() in _BLOCKING_RECEIPT_STATES:
        out.append(f"receipt_not_ready:{key}")
    if key == "BuildReport" and rec.get("reconciled") is not True:
        out.append("build_report_unreconciled")
    if key == "SelectionTrial" and int(rec.get("missed_critical") or 0) > 0:
        out.append("selection_missed_critical")
    if key == "SyncReceiptView" and int(rec.get("disputed") or 0) > 0:
        out.append("sync_disputed_items")
    if key == "RollbackDrill" and int(rec.get("recovery_minutes") or 0) > 30:
        out.append("rollback_recovery_too_slow")
    return out


def build_release_record(
    *,
    candidate_sha: str,
    receipts: Mapping[str, Mapping[str, Any]],
    support_matrix: Mapping[str, Any],
    owners: Mapping[str, str],
    qa_lead_approved: bool,
    service_owner_approved: bool,
    network_approved: bool = False,
    connector_approved: bool = False,
    rollback_ref: str = "",
    verified_utc: str = "",
    expires_utc: str = "",
    follow_up_utc: str = "",
    waivers: Sequence[str] = (),
    explicit_denial: bool = False,
    now_utc: str | None = None,
) -> ReleaseRecord:
    """Assemble a read-only R100 go/hold/deny recommendation (never executes release)."""
    sha = str(candidate_sha or "").strip()
    blockers: list[str] = []
    if not sha:
        blockers.append("missing_candidate_sha")
    if not isinstance(support_matrix, Mapping) or not support_matrix:
        blockers.append("missing_support_matrix")
    clean_owners = {str(k).strip(): str(v).strip() for k, v in (owners or {}).items() if str(k).strip() and str(v).strip()}
    if not clean_owners:
        blockers.append("missing_owners")
    if not str(rollback_ref).strip():
        blockers.append("missing_rollback_ref")
    if not str(verified_utc).strip() or not str(expires_utc).strip() or not str(follow_up_utc).strip():
        blockers.append("missing_timestamps")
    else:
        ref_now = _parse_utc(now_utc) if now_utc else datetime.now(timezone.utc)
        if _parse_utc(expires_utc) <= ref_now:
            blockers.append("release_record_expired")

    recs = receipts if isinstance(receipts, Mapping) else {}
    for key in _REQUIRED_RELEASE_RECEIPTS:
        blockers.extend(_validate_receipt_entry(key, recs.get(key), sha))
    if not qa_lead_approved:
        blockers.append("missing_qa_lead_approval")
    if not service_owner_approved:
        blockers.append("missing_service_owner_approval")

    dedup = tuple(dict.fromkeys(blockers))
    if explicit_denial:
        status, decision, authorized = "denied", "DENY", False
    elif dedup:
        status, decision, authorized = "hold", "HOLD", False
    else:
        status, decision, authorized = "ready", "RECOMMEND_GO", True

    net_rec = recs.get("NetworkDecision") if isinstance(recs.get("NetworkDecision"), Mapping) else {}
    sync_rec = recs.get("SyncReceiptView") if isinstance(recs.get("SyncReceiptView"), Mapping) else {}
    net_auth = bool(authorized and network_approved and str(net_rec.get("verdict") or "").upper() == "ALLOW")
    conn_auth = bool(authorized and connector_approved and int(sync_rec.get("disputed") or 0) == 0)
    clean_waivers = tuple(str(w).strip() for w in waivers if str(w).strip())
    ev_dig = _canonical_sha256({
        "candidate_sha": sha,
        "status": status,
        "decision": decision,
        "authorized": authorized,
        "blockers": list(dedup),
        "network_authorized": net_auth,
        "connector_authorized": conn_auth,
    })
    return ReleaseRecord(
        candidate_sha=sha,
        evidence_digest=ev_dig,
        status=status,
        authorized=authorized,
        decision=decision,
        support_matrix=dict(support_matrix or {}),
        owners=clean_owners,
        blockers=dedup,
        waivers=clean_waivers,
        verified_utc=str(verified_utc).strip(),
        expires_utc=str(expires_utc).strip(),
        rollback_ref=str(rollback_ref).strip(),
        follow_up_utc=str(follow_up_utc).strip(),
        network_authorized=net_auth,
        connector_authorized=conn_auth,
        read_only=True,
    )
