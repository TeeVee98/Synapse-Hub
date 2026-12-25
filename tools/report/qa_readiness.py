#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""M23S (TC-35): Read-only, deterministic readiness gate before v7.5.0 distributed work (M24)."""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any, Mapping

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from tools.report.qa_diagnosis_pilot import evaluate_diagnosis_pilot
from tools.report.qa_healing_pilot import evaluate_healing_pilot
from tools.report.qa_learning_pilot import evaluate_learning_pilot

REQUIRED_CLOSURES = tuple(f"TC-{i}" for i in range(17, 36))
REQUIRED_CI_OS = ("ubuntu", "windows", "macos")
REQUIRED_APPROVER_ROLES = ("qa_lead", "service_owner")
_SHA1_HEX_RE = re.compile(r"^[0-9a-f]{40}$")
_DENY_PREFIXES = (
    "candidate_ci_failed:",
    "open_blocking_findings:",
    "contradictory_receipt:",
    "closure_failed:",
    "wrong_revision_",
    "bandit_not_clean",
    "maintainability_not_clean",
    "ci_job_skipped:",
    "v741_ancestor_not_verified_in_git",
)


@dataclass(frozen=True)
class ReadyForDistribution:
    """Immutable deterministic readiness decision gating entry into v7.5.0 (M24)."""

    revision: str
    evidence_digest: str
    accepted: bool
    decision: str = "HOLD"
    reasons: tuple[str, ...] = ()
    checks: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "revision": self.revision,
            "evidence_digest": self.evidence_digest,
            "accepted": self.accepted,
            "decision": self.decision,
            "reasons": list(self.reasons),
            "checks": dict(self.checks or {}),
        }


def _canonical_digest(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _parse_utc(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _is_expired(value: Any, now: datetime) -> bool:
    dt = _parse_utc(value)
    return dt is None or dt < now


def compute_evidence_bundle_digest(data: dict[str, Any], pilot_digests: dict[str, str]) -> str:
    """Compute the canonical digest that both independent owner approvals must sign."""
    bundle = {
        "revision": str(data.get("candidate_revision") or "").strip(),
        "v741_ancestor_receipt": data.get("v741_ancestor_receipt") or {},
        "closures": data.get("closures") or [],
        "ci": data.get("ci") or {},
        "pilot_digests": pilot_digests,
    }
    return _canonical_digest(bundle)


def _resolve_pilot_input(value: Any, base_dir: Path | None) -> Any:
    if isinstance(value, dict):
        return value
    if not isinstance(value, str) or not value.strip() or base_dir is None:
        return None
    rel = value.strip()
    if os.path.isabs(rel):
        return None
    base_real = os.path.realpath(str(base_dir))
    target = os.path.realpath(os.path.join(base_real, rel))
    if os.path.commonpath([base_real, target]) != base_real or not os.path.isfile(target):
        return None
    return target


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _check_checkout_and_ancestor(
    data: dict[str, Any],
    candidate: str,
    repo_root: Path | None,
    now: datetime,
    reasons: list[str],
) -> dict[str, Any]:
    if not _SHA1_HEX_RE.match(candidate):
        reasons.append("invalid_candidate_revision")
    checkout = _as_dict(data.get("checkout"))
    head_sha = str(checkout.get("head_sha") or "").strip()
    is_clean = checkout.get("clean") is True
    if repo_root is not None:
        try:
            live_head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(repo_root), text=True).strip()
            live_status = subprocess.check_output(["git", "status", "--porcelain"], cwd=str(repo_root), text=True).strip()
            head_sha = live_head
            is_clean = live_status == ""
        except (OSError, subprocess.CalledProcessError):
            reasons.append("git_inspection_failed")
    if head_sha != candidate:
        reasons.append("wrong_revision_checkout")
    if not is_clean:
        reasons.append("dirty_checkout")

    anc = data.get("v741_ancestor_receipt")
    anc_ok = False
    if not isinstance(anc, dict) or not anc:
        reasons.append("missing_v741_ancestor")
    else:
        anc_rev = str(anc.get("revision") or "").strip()
        anc_dig = str(anc.get("digest") or "").strip()
        if not _SHA1_HEX_RE.match(anc_rev) or anc.get("is_ancestor") is not True or anc.get("accepted") is not True or not anc_dig:
            reasons.append("invalid_v741_ancestor")
        elif _is_expired(anc.get("expires_at"), now):
            reasons.append("expired_v741_ancestor")
        elif repo_root is not None:
            try:
                proc = subprocess.run(
                    ["git", "merge-base", "--is-ancestor", anc_rev, candidate],
                    cwd=str(repo_root),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
                if proc.returncode == 0:
                    anc_ok = True
                else:
                    reasons.append("v741_ancestor_not_verified_in_git")
            except OSError:
                reasons.append("v741_ancestor_not_verified_in_git")
        else:
            anc_ok = True
    return {"head_sha": head_sha, "clean": is_clean, "v741_ancestor_ok": anc_ok}


def _check_closures(data: dict[str, Any], candidate: str, now: datetime, reasons: list[str]) -> dict[str, Any]:
    raw = _as_list(data.get("closures"))
    seen: dict[str, dict[str, Any]] = {}
    duplicates: list[str] = []
    for entry in raw:
        if not isinstance(entry, dict):
            reasons.append("invalid_closure_entry")
            continue
        cid = str(entry.get("id") or "").strip()
        if not cid:
            reasons.append("invalid_closure_entry")
            continue
        if cid in seen:
            duplicates.append(cid)
            reasons.append(f"duplicate_closure_receipt:{cid}")
            continue
        seen[cid] = entry
        if str(entry.get("revision") or "").strip() != candidate:
            reasons.append(f"wrong_revision_receipt:{cid}")
        if not str(entry.get("digest") or "").strip():
            reasons.append(f"missing_closure_digest:{cid}")
        status = str(entry.get("status") or "").strip().lower()
        accepted = entry.get("accepted")
        if (status == "passed" and accepted is False) or (status in ("failed", "fail", "denied") and accepted is True):
            reasons.append(f"contradictory_receipt:{cid}")
        elif status != "passed" or accepted is not True:
            reasons.append(f"closure_failed:{cid}")
        if _is_expired(entry.get("expires_at"), now):
            reasons.append(f"expired_closure_receipt:{cid}")

    missing = [cid for cid in REQUIRED_CLOSURES if cid not in seen]
    for cid in missing:
        reasons.append(f"missing_closure_receipt:{cid}")
    return {"present": len(seen), "required": len(REQUIRED_CLOSURES), "missing": missing, "duplicates": duplicates}


def _check_ci(data: dict[str, Any], candidate: str, now: datetime, reasons: list[str]) -> dict[str, Any]:
    ci = _as_dict(data.get("ci"))
    jobs = _as_dict(ci.get("jobs"))
    job_statuses: dict[str, str] = {}
    for os_name in REQUIRED_CI_OS:
        job = jobs.get(os_name)
        if not isinstance(job, dict) or not job:
            reasons.append(f"missing_ci_job:{os_name}")
            job_statuses[os_name] = "missing"
            continue
        status = str(job.get("status") or "").strip().lower()
        job_statuses[os_name] = status or "missing"
        if str(job.get("revision") or "").strip() != candidate:
            reasons.append(f"wrong_revision_ci:{os_name}")
        if not str(job.get("digest") or "").strip():
            reasons.append(f"missing_ci_digest:{os_name}")
        if _is_expired(job.get("expires_at"), now):
            reasons.append(f"expired_ci_job:{os_name}")
        skipped = job.get("skipped_count", 0)
        if status == "skipped" or (isinstance(skipped, (int, float)) and not isinstance(skipped, bool) and skipped > 0):
            reasons.append(f"ci_job_skipped:{os_name}")
        elif status != "success":
            reasons.append(f"candidate_ci_failed:{os_name}")
        findings = job.get("open_findings", 0)
        if isinstance(findings, (int, float)) and not isinstance(findings, bool) and findings > 0:
            reasons.append(f"open_blocking_findings:{os_name}")

    bandit = ci.get("bandit_medium_high")
    if isinstance(bandit, bool) or not isinstance(bandit, int):
        reasons.append("missing_bandit_result")
    elif bandit != 0:
        reasons.append("bandit_not_clean")

    maint = ci.get("maintainability_violations")
    if isinstance(maint, bool) or not isinstance(maint, int):
        reasons.append("missing_maintainability_result")
    elif maint != 0:
        reasons.append("maintainability_not_clean")
    return {"jobs": job_statuses, "bandit_medium_high": bandit, "maintainability_violations": maint}


def _check_pilots(
    data: dict[str, Any],
    candidate: str,
    base_dir: Path | None,
    reasons: list[str],
) -> tuple[dict[str, str], dict[str, Any]]:
    raw_pilots = _as_dict(data.get("pilots"))
    evaluators = (
        ("learning", evaluate_learning_pilot),
        ("diagnosis", evaluate_diagnosis_pilot),
        ("healing", evaluate_healing_pilot),
    )
    digests: dict[str, str] = {}
    summary: dict[str, Any] = {}
    for name, fn in evaluators:
        resolved = _resolve_pilot_input(raw_pilots.get(name), base_dir)
        if resolved is None:
            reasons.append(f"missing_pilot:{name}")
            summary[name] = {"accepted": False, "reasons": [f"missing_pilot:{name}"]}
            digests[name] = ""
            continue
        res = fn(resolved)
        digests[name] = res.evidence_digest
        summary[name] = {"accepted": res.accepted, "revision": res.revision, "reasons": list(res.reasons)}
        if res.revision != candidate:
            reasons.append(f"wrong_revision_pilot:{name}")
        if not res.accepted:
            reasons.append(f"pilot_not_accepted:{name}")
    return digests, summary


def _check_approvals(
    data: dict[str, Any],
    expected_digest: str,
    now: datetime,
    reasons: list[str],
) -> dict[str, Any]:
    raw = _as_list(data.get("approvals"))
    by_role: dict[str, dict[str, Any]] = {}
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        role = str(entry.get("role") or "").strip().lower()
        if role not in REQUIRED_APPROVER_ROLES:
            continue
        if role in by_role:
            reasons.append(f"duplicate_approval:{role}")
            continue
        by_role[role] = entry

    approvers: set[str] = set()
    for role in REQUIRED_APPROVER_ROLES:
        entry = by_role.get(role)
        if entry is None or entry.get("approved") is not True:
            reasons.append(f"missing_approval:{role}")
            continue
        person = str(entry.get("approver") or "").strip().lower()
        if not person:
            reasons.append(f"missing_approver_identity:{role}")
        elif person in approvers:
            reasons.append("same_person_approval")
        else:
            approvers.add(person)
        if str(entry.get("evidence_digest") or "").strip() != expected_digest:
            reasons.append(f"approval_digest_mismatch:{role}")
        if _is_expired(entry.get("expires_at"), now):
            reasons.append(f"expired_approval:{role}")
    return {"roles_present": sorted(by_role), "distinct_approvers": len(approvers)}


def evaluate_readiness(
    evidence: str | Path | dict[str, Any],
    *,
    repo_root: str | Path | None = None,
    now_utc: datetime | None = None,
) -> ReadyForDistribution:
    """Read-only, deterministic gate deciding READY, HOLD, or DENY before M24 (v7.5.0)."""
    base_dir: Path | None = None
    try:
        if isinstance(evidence, dict):
            data = evidence
        else:
            ev_path = Path(evidence)
            base_dir = ev_path.resolve().parent
            loaded = json.loads(ev_path.read_text(encoding="utf-8"))
            if not isinstance(loaded, dict):
                raise ValueError("manifest root must be a JSON object")
            data = loaded
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return ReadyForDistribution(
            revision="",
            evidence_digest="",
            accepted=False,
            decision="HOLD",
            reasons=(f"invalid_manifest:{type(exc).__name__}",),
            checks={},
        )

    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    candidate = str(data.get("candidate_revision") or "").strip()
    reasons: list[str] = []
    checkout_info = _check_checkout_and_ancestor(data, candidate, Path(repo_root) if repo_root else None, now, reasons)
    closure_info = _check_closures(data, candidate, now, reasons)
    ci_info = _check_ci(data, candidate, now, reasons)
    pilot_digests, pilot_info = _check_pilots(data, candidate, base_dir, reasons)
    bundle_digest = compute_evidence_bundle_digest(data, pilot_digests)
    approval_info = _check_approvals(data, bundle_digest, now, reasons)

    deduped = tuple(dict.fromkeys(reasons))
    if not deduped:
        decision = "READY"
    elif any(r.startswith(_DENY_PREFIXES) for r in deduped):
        decision = "DENY"
    else:
        decision = "HOLD"
    return ReadyForDistribution(
        revision=candidate,
        evidence_digest=bundle_digest,
        accepted=decision == "READY",
        decision=decision,
        reasons=deduped,
        checks={
            "checkout": checkout_info,
            "closures": closure_info,
            "ci": ci_info,
            "pilots": pilot_info,
            "approvals": approval_info,
        },
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate M23S readiness gate before v7.5.0 (M24).")
    parser.add_argument("--evidence", required=True, help="Path to readiness manifest JSON.")
    parser.add_argument("--repo-root", help="Optional git checkout root for live HEAD/clean check.")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output.")
    parser.add_argument("--require-ready", action="store_true", help="Exit nonzero unless decision is READY.")
    args = parser.parse_args(argv)
    result = evaluate_readiness(args.evidence, repo_root=args.repo_root)
    if args.as_json:
        print(json.dumps(result.to_dict(), indent=2, sort_keys=True))
    else:
        print(f"ReadyForDistribution decision={result.decision} accepted={result.accepted} reasons={list(result.reasons)}")
    if any(r.startswith("invalid_manifest:") for r in result.reasons):
        return 2
    if args.require_ready and not result.accepted:
        return 3 if result.decision == "DENY" else 1
    return 0


@dataclass(frozen=True)
class AdoptionDecision:
    """Versioned R99 adoption decision supplement leaving legacy TC-17..TC-35 readiness untouched."""

    candidate_sha: str
    evidence_digest: str
    status: str
    continue_studio: bool
    recommendation: str = "HOLD"
    supplement_version: int = 1
    median_savings_pct: float | None = None
    independent_completion_pct: float = 0.0
    voluntary_repeat_pct: float = 0.0
    hold_reasons: tuple[str, ...] = ()
    route_comparison: dict[str, Any] = field(default_factory=dict)


def _num_val(data: Mapping[str, Any], key: str) -> float | None:
    raw = data.get(key)
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    return float(raw)


def _int_val(data: Mapping[str, Any], key: str) -> int:
    raw = data.get(key, 0)
    if isinstance(raw, bool) or not isinstance(raw, int):
        return 0
    return raw


def evaluate_adoption_decision(
    scorecard: Mapping[str, Any],
    *,
    candidate_sha: str,
    evidence_digest: str,
    base_readiness: ReadyForDistribution | None = None,
) -> AdoptionDecision:
    """Evaluate R99 field-study adoption thresholds while keeping older readiness checks intact."""
    sc = scorecard if isinstance(scorecard, Mapping) else {}
    reasons: list[str] = []
    projects = _int_val(sc, "projects")
    users = _int_val(sc, "users")
    pairs = _int_val(sc, "paired_tasks")
    savings = _num_val(sc, "median_savings_pct")
    completion = _num_val(sc, "independent_completion_pct") or 0.0
    repeat_pct = _num_val(sc, "voluntary_repeat_pct") or 0.0
    first_10m = _int_val(sc, "first_verified_10m_users")
    attrition = _int_val(sc, "unexplained_attrition")
    safety = _int_val(sc, "safety_violations")
    complete_pilots = _int_val(sc, "complete_pilots")
    raw_routes = sc.get("route_comparison")
    routes = dict(raw_routes) if isinstance(raw_routes, Mapping) else {}

    if safety > 0:
        reasons.append("safety_violation_detected")
    if sc.get("quality_regression") is True:
        reasons.append("quality_regression_detected")
    if projects < 3:
        reasons.append("insufficient_projects")
    if users < 5:
        reasons.append("insufficient_users")
    if pairs < 30:
        reasons.append("insufficient_paired_tasks")
    if sc.get("owners_assigned") is not True:
        reasons.append("missing_owners")
    if sc.get("platforms_verified") is not True:
        reasons.append("unverified_platforms")
    if attrition > 0:
        reasons.append("unexplained_attrition")
    if completion < 90.0:
        reasons.append("completion_below_threshold")
    if first_10m < 4:
        reasons.append("onboarding_below_threshold")
    if repeat_pct < 60.0:
        reasons.append("repeat_use_below_threshold")
    if savings is None or savings < 25.0:
        reasons.append("savings_below_threshold")
    if base_readiness is not None and not base_readiness.accepted:
        reasons.append("base_readiness_not_ready")

    if safety > 0:
        status, rec, cont = "suspend", "SUSPEND_CAPABILITY", False
    elif not reasons:
        status, rec, cont = "continue", "CONTINUE_STUDIO", True
    elif savings is not None and savings < 10.0 and complete_pilots >= 2:
        status, rec, cont = "hold", "FREEZE_STUDIO_KEEP_CLI", False
    elif savings is not None and 10.0 <= savings < 25.0:
        status, rec, cont = "hold", "NARROW_AND_RERUN_PILOT", False
    else:
        status, rec, cont = "hold", "HOLD", False

    return AdoptionDecision(
        candidate_sha=str(candidate_sha),
        evidence_digest=str(evidence_digest),
        status=status,
        continue_studio=cont,
        recommendation=rec,
        supplement_version=1,
        median_savings_pct=savings,
        independent_completion_pct=completion,
        voluntary_repeat_pct=repeat_pct,
        hold_reasons=tuple(reasons),
        route_comparison=routes,
    )


@dataclass(frozen=True)
class CandidateVerdict:
    """Immutable M58 reconciled verdict across 9-domain pilot, R100 exam, and supplement."""

    candidate_sha: str
    evidence_digest: str
    status: str
    decision: str
    pilot_passed: bool = False
    supplement_verified: bool = False
    blockers: tuple[str, ...] = ()
    supplement_version: int = 1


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
    raw = json.dumps(
        {
            "candidate_sha": sha,
            "status": status,
            "recovery_minutes": rec_min,
            "kill_switches": list(switches),
            "reasons": list(dedup),
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    ev_dig = hashlib.sha256(raw).hexdigest()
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


if __name__ == "__main__":
    sys.exit(main())
