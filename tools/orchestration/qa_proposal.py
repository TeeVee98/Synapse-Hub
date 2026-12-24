# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Opt-in healing proposals, local patch persistence and draft PR publisher."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
import difflib
import json
from pathlib import Path
from typing import Any

from tools.heal.heal_pr_automator import calculate_healing_confidence, generate_pr_draft
from tools.orchestration.qa_case import canonical_project_id
from tools.orchestration.qa_locator import (
    BrokenLocatorSpec,
    DomNode,
    LocatorCandidate,
    select_locator_candidate,
    verify_bound_patch,
)
from tools.orchestration.qa_repair import RepairTrial, TrialRunner, run_isolated_repair_trial

HEAL_POLICIES: tuple[str, ...] = ("off", "local", "draft-pr")
HEAL_AUTHORITIES: tuple[str, ...] = ("none", "local-only", "draft-pr")
_PROPOSALS_REL = ".synapse/runtime/qa/proposals"


@dataclass(frozen=True)
class HealAuthority:
    """Explicit project-scoped authorization for creating draft repair PRs."""

    project: str
    allow_draft_pr: bool = False
    actor: str = "local"
    max_drafts_per_run: int = 3


@dataclass(frozen=True)
class Proposal:
    """Immutable repair proposal record linking a verified trial to a local patch or draft PR."""

    trial_id: str
    head_sha: str
    draft_url: str | None
    state: str
    project: str = ""
    run_id: str = ""
    patch_hash: str = ""
    branch_name: str = ""
    patch_path: str = ""
    pr_title: str = ""
    pr_body: str = ""
    before_evidence: dict[str, Any] = field(default_factory=dict)
    after_evidence: dict[str, Any] = field(default_factory=dict)
    merged: bool = False
    reasons: tuple[str, ...] = ()


class FakeGitRemote:
    """In-memory draft-only remote stub for contract testing without network pushes."""

    def __init__(self) -> None:
        self.branches: dict[str, dict[str, str]] = {}
        self.draft_prs: dict[tuple[str, str], dict[str, Any]] = {}

    def create_branch(self, branch_name: str, base_sha: str, patch_text: str) -> str:
        if branch_name not in self.branches:
            self.branches[branch_name] = {"base_sha": base_sha, "patch": patch_text}
        return branch_name

    def create_draft_pr(
        self,
        branch_name: str,
        title: str,
        body: str,
        *,
        base_sha: str,
        patch_hash: str,
        draft: bool = True,
    ) -> str:
        if draft is not True:
            raise ValueError("Only draft pull requests are permitted")
        key = (base_sha, patch_hash)
        if key in self.draft_prs:
            return str(self.draft_prs[key]["url"])
        url = f"https://example.invalid/pulls/draft-{patch_hash[:8]}"
        self.draft_prs[key] = {
            "url": url,
            "branch": branch_name,
            "title": title,
            "body": body,
            "base_sha": base_sha,
            "patch_hash": patch_hash,
            "draft": True,
            "merged": False,
        }
        return url


def _build_patch_text(root: Path, candidate: LocatorCandidate) -> str:
    target_file = root / candidate.target
    before = target_file.read_text(encoding="utf-8") if target_file.is_file() else ""
    after = candidate.patched_source
    diff = "".join(
        difflib.unified_diff(
            before.splitlines(keepends=True),
            after.splitlines(keepends=True),
            fromfile=f"a/{candidate.target}",
            tofile=f"b/{candidate.target}",
        )
    )
    return diff or f"- {candidate.old_locator}\n+ {candidate.new_locator}\n"


def _persist_proposal_artifact(
    root: Path,
    *,
    head_sha: str,
    patch_hash: str,
    patch_text: str,
    entry: dict[str, Any],
) -> Path:
    folder = root / _PROPOSALS_REL
    folder.mkdir(parents=True, exist_ok=True)
    patch_path = folder / f"{patch_hash}.patch"
    if not patch_path.exists():
        patch_path.write_text(patch_text, encoding="utf-8", newline="\n")
    ledger_path = folder / "proposals.jsonl"
    dedup_key = (head_sha, patch_hash)
    if ledger_path.is_file():
        for raw in ledger_path.read_text(encoding="utf-8").splitlines():
            if not raw.strip():
                continue
            row = json.loads(raw)
            if (row.get("head_sha"), row.get("patch_hash")) == dedup_key:
                return patch_path
    with ledger_path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")
    return patch_path


def _compose_pr_content(
    candidate: LocatorCandidate,
    trial: RepairTrial,
    head_sha: str,
    before_evidence: dict[str, Any],
    after_evidence: dict[str, Any],
) -> tuple[str, str, str]:
    conf = calculate_healing_confidence(
        candidate.match_score,
        1.0 if trial.neighbors_passed else 0.0,
        1.0 if trial.negative_control_failed else 0.0,
    )
    draft = generate_pr_draft(
        page_file=candidate.target,
        old_locator=candidate.old_locator,
        new_locator=candidate.new_locator,
        confidence_info=conf,
    )
    branch_name = f"qa-heal/{head_sha[:12]}/{candidate.patch_hash[:12]}"
    evidence_block = (
        "\n---\n#### 5. Isolated Trial Evidence (Before / After)\n"
        f"- **Trial ID:** `{trial.trial_id}`\n"
        f"- **Base SHA:** `{head_sha}`\n"
        f"- **Before Evidence:** `{json.dumps(before_evidence, sort_keys=True)}`\n"
        f"- **After Evidence:** `{json.dumps(after_evidence, sort_keys=True)}`\n"
        "- **Auto-Merge:** `DISABLED` (human review required)\n"
    )
    return branch_name, draft["pr_title"], draft["pr_body"] + evidence_block


def _count_run_drafts(
    root: Path,
    *,
    project_id: str,
    run_id: str,
    exclude_key: tuple[str, str],
) -> int:
    ledger_path = root / _PROPOSALS_REL / "proposals.jsonl"
    if not ledger_path.is_file():
        return 0
    counted: set[tuple[str, str]] = set()
    for raw in ledger_path.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        row = json.loads(raw)
        if row.get("project") != project_id or row.get("run_id") != run_id:
            continue
        if row.get("state") != "draft_pr_created":
            continue
        key = (str(row.get("head_sha") or ""), str(row.get("patch_hash") or ""))
        if key != exclude_key:
            counted.add(key)
    return len(counted)


def _publish_if_authorized(
    *,
    root: Path,
    run_id: str,
    project_id: str,
    head_sha: str,
    patch_hash: str,
    branch_name: str,
    pr_title: str,
    pr_body: str,
    patch_text: str,
    authority: HealAuthority | None,
    remote: FakeGitRemote | None,
) -> tuple[str | None, str, tuple[str, ...]]:
    if authority is None or not authority.allow_draft_pr or authority.project != project_id:
        return None, "local_patch_only", ("authority_denied",)
    if remote is None:
        return None, "local_patch_only", ("remote_unavailable",)
    if type(authority.max_drafts_per_run) is not int or authority.max_drafts_per_run < 1:
        return None, "local_patch_only", ("max_drafts_per_run_exceeded",)
    if _count_run_drafts(root, project_id=project_id, run_id=run_id, exclude_key=(head_sha, patch_hash)) >= authority.max_drafts_per_run:
        return None, "local_patch_only", ("max_drafts_per_run_exceeded",)
    try:
        remote.create_branch(branch_name, head_sha, patch_text)
        draft_url = remote.create_draft_pr(
            branch_name,
            pr_title,
            pr_body,
            base_sha=head_sha,
            patch_hash=patch_hash,
            draft=True,
        )
    except (OSError, RuntimeError, ValueError):
        return None, "local_patch_only", ("remote_publish_failed",)
    return draft_url, "draft_pr_created", ("draft_pr_verified",)


def _check_proposal_preconditions(
    root: Path,
    head_sha: str,
    candidate: LocatorCandidate,
    trial: RepairTrial,
    policy: str,
) -> Proposal | None:
    if policy not in HEAL_POLICIES:
        raise ValueError(f"Unsupported healing policy: {policy}")
    if policy == "off":
        return Proposal(
            trial_id=trial.trial_id, head_sha=head_sha, draft_url=None,
            state="disabled", merged=False, reasons=("healing_disabled",),
        )
    if not isinstance(head_sha, str) or not head_sha.strip():
        raise ValueError("head_sha must be a non-empty string")
    if not candidate.eligible or not trial.verified or trial.patch_hash != candidate.patch_hash:
        return Proposal(
            trial_id=trial.trial_id, head_sha=head_sha, draft_url=None,
            state="rejected_unverified", patch_hash=candidate.patch_hash,
            merged=False, reasons=("unverified_trial_or_ineligible_candidate",),
        )
    bound = verify_bound_patch(root, candidate, expected_revision=head_sha if candidate.base_revision else None)
    if not bound.accepted:
        return Proposal(
            trial_id=trial.trial_id, head_sha=head_sha, draft_url=None,
            state="rejected_stale_source", patch_hash=candidate.patch_hash,
            merged=False, reasons=(bound.reason or "stale_source_digest",),
        )
    return None


def propose_repair(
    root: Path,
    *,
    run_id: str,
    head_sha: str,
    candidate: LocatorCandidate,
    trial: RepairTrial,
    policy: str = "local",
    authority: HealAuthority | None = None,
    remote: FakeGitRemote | None = None,
    before_evidence: dict[str, Any] | None = None,
    after_evidence: dict[str, Any] | None = None,
) -> Proposal:
    """Create a local patch or authorized draft PR strictly from a verified trial."""
    blocked = _check_proposal_preconditions(root, head_sha, candidate, trial, policy)
    if blocked is not None:
        return blocked

    project_id = canonical_project_id(root)
    before_ev = dict(before_evidence or {})
    after_ev = dict(after_evidence or {})
    branch_name, pr_title, pr_body = _compose_pr_content(candidate, trial, head_sha, before_ev, after_ev)
    patch_text = _build_patch_text(root, candidate)

    draft_url: str | None = None
    state = "local_patch_only"
    reasons: tuple[str, ...] = ("local_policy",)
    if policy == "draft-pr":
        draft_url, state, reasons = _publish_if_authorized(
            root=root,
            run_id=run_id,
            project_id=project_id,
            head_sha=head_sha,
            patch_hash=candidate.patch_hash,
            branch_name=branch_name,
            pr_title=pr_title,
            pr_body=pr_body,
            patch_text=patch_text,
            authority=authority,
            remote=remote,
        )

    entry = {
        "project": project_id,
        "run_id": run_id,
        "trial_id": trial.trial_id,
        "head_sha": head_sha,
        "patch_hash": candidate.patch_hash,
        "branch_name": branch_name,
        "state": state,
        "draft_url": draft_url,
        "merged": False,
        "reasons": list(reasons),
    }
    patch_path = _persist_proposal_artifact(
        root,
        head_sha=head_sha,
        patch_hash=candidate.patch_hash,
        patch_text=patch_text,
        entry=entry,
    )
    return Proposal(
        trial_id=trial.trial_id,
        head_sha=head_sha,
        draft_url=draft_url,
        state=state,
        project=project_id,
        run_id=run_id,
        patch_hash=candidate.patch_hash,
        branch_name=branch_name,
        patch_path=str(patch_path),
        pr_title=pr_title,
        pr_body=pr_body,
        before_evidence=before_ev,
        after_evidence=after_ev,
        merged=False,
        reasons=reasons,
    )


def _run_single_healing_target(
    root: Path,
    entry: dict[str, Any],
    *,
    run_id: str,
    head_sha: str,
    policy: str,
    authority: HealAuthority,
    remote: FakeGitRemote | None,
    trial_runner: TrialRunner,
    timeout_s: int,
) -> tuple[dict[str, Any] | None, list[str]]:
    raw_spec = entry["spec"]
    spec = raw_spec if isinstance(raw_spec, BrokenLocatorSpec) else BrokenLocatorSpec(**raw_spec)
    dom_nodes = tuple(n if isinstance(n, DomNode) else DomNode(**n) for n in entry.get("dom_nodes") or ())
    candidate = select_locator_candidate(
        root,
        target=str(entry["target"]),
        runner=str(entry["runner"]),
        spec=spec,
        dom_nodes=dom_nodes,
        reviewed_page_objects=entry.get("reviewed_page_objects"),
        base_revision=head_sha,
    )
    if not candidate.eligible:
        return None, list(candidate.reasons or ("candidate_ineligible",))
    trial = run_isolated_repair_trial(
        root,
        candidate,
        expected_signature=str(entry["expected_signature"]),
        trial_runner=trial_runner,
        timeout_s=timeout_s,
        expected_negative_signature=entry.get("expected_negative_signature"),
        before_test_src=entry.get("before_test_src"),
        after_test_src=entry.get("after_test_src"),
    )
    if not trial.verified:
        return None, list(trial.reasons or ("trial_unverified",))
    prop = propose_repair(
        root,
        run_id=run_id,
        head_sha=head_sha,
        candidate=candidate,
        trial=trial,
        policy=policy,
        authority=authority,
        remote=remote,
        before_evidence={"run_id": run_id, "signature": trial.expected_signature},
        after_evidence={"trial_id": trial.trial_id, "clean_runs": trial.clean_runs},
    )
    skipped = list(prop.reasons) if (policy == "draft-pr" and prop.state != "draft_pr_created") else []
    return asdict(prop), skipped


def evaluate_run_healing(
    root: Path,
    report: dict[str, Any],
    *,
    policy: str = "off",
    authority_mode: str = "none",
    remote: FakeGitRemote | None = None,
    authority: HealAuthority | None = None,
    trial_runner: TrialRunner | None = None,
    healing_targets: Sequence[dict[str, Any]] | None = None,
    timeout_s: int = 60,
) -> dict[str, Any]:
    """Evaluate opt-in healing eligibility for a completed run without mutating the report."""
    if policy not in HEAL_POLICIES:
        raise ValueError(f"Unsupported healing policy: {policy}")
    if authority_mode not in HEAL_AUTHORITIES:
        raise ValueError(f"Unsupported healing authority mode: {authority_mode}")
    if policy == "off":
        return {
            "policy": policy,
            "authority_mode": authority_mode,
            "evaluated": 0,
            "proposals": [],
            "skipped_reasons": ["healing_disabled"],
        }
    if report.get("status") != "failed":
        return {
            "policy": policy,
            "authority_mode": authority_mode,
            "evaluated": 0,
            "proposals": [],
            "skipped_reasons": ["run_not_failed"],
        }
    auto_diags = [
        row for row in report.get("diagnoses", [])
        if isinstance(row, dict) and row.get("category") == "automation"
    ]
    if not auto_diags:
        return {
            "policy": policy,
            "authority_mode": authority_mode,
            "evaluated": 0,
            "proposals": [],
            "skipped_reasons": ["no_automation_diagnosis"],
        }
    if trial_runner is None:
        return {
            "policy": policy,
            "authority_mode": authority_mode,
            "evaluated": len(auto_diags),
            "proposals": [],
            "skipped_reasons": ["isolated_runner_not_configured"],
        }
    targets = list(healing_targets if healing_targets is not None else (report.get("healing_targets") or ()))
    if not targets:
        return {
            "policy": policy,
            "authority_mode": authority_mode,
            "evaluated": len(auto_diags),
            "proposals": [],
            "skipped_reasons": ["no_healing_targets"],
        }
    project_id = canonical_project_id(root)
    eff_auth = authority if authority is not None else HealAuthority(project=project_id, allow_draft_pr=(authority_mode == "draft-pr"))
    run_id = str(report.get("run_id") or "")
    head_sha = str(report.get("revision") or "HEAD")
    proposals: list[dict[str, Any]] = []
    skipped: list[str] = []
    for entry in targets:
        prop_dict, reasons = _run_single_healing_target(
            root, entry, run_id=run_id, head_sha=head_sha, policy=policy,
            authority=eff_auth, remote=remote, trial_runner=trial_runner, timeout_s=timeout_s,
        )
        if prop_dict is not None:
            proposals.append(prop_dict)
        skipped.extend(reasons)
    return {
        "policy": policy,
        "authority_mode": authority_mode,
        "evaluated": len(auto_diags),
        "proposals": proposals,
        "skipped_reasons": list(dict.fromkeys(skipped)),
    }


_INCIDENT_DRAFTS_REL = ".synapse/runtime/qa/incidents/drafts"
_COVERAGE_LINKS_FILE = ".synapse/runtime/qa/incidents/coverage_links.json"
_COVERAGE_AUDIT_FILE = ".synapse/runtime/qa/incidents/coverage_audit.jsonl"
_COVERAGE_SUMMARY_FILE = ".synapse/runtime/qa/incidents/coverage_summary.json"
_TRACE_LINKS_FILE = ".synapse/runtime/qa/trace_links.json"


@dataclass(frozen=True)
class CoverageLink:
    """Immutable link from a sanitized incident through draft PR to reviewed merged case."""

    incident_id: str
    draft_url: str | None
    merged_case: str | None
    project: str = ""
    case_id: str = ""
    state: str = ""
    proposal_path: str = ""
    red_sha: str = ""
    green_sha: str = ""
    reviewed_by: str = ""
    reasons: tuple[str, ...] = ()


def _write_json_atomic(path: Path, data: Any) -> None:
    import os
    import tempfile

    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8")
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        pending = Path(tmp) / "pending"
        pending.write_bytes(raw)
        os.replace(pending, path)


def _append_coverage_audit(root: Path, entry: dict[str, Any]) -> None:
    audit_path = root / _COVERAGE_AUDIT_FILE
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    with audit_path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(entry, sort_keys=True, ensure_ascii=True) + "\n")


def _load_coverage_links(root: Path) -> dict[str, dict[str, Any]]:
    path = root / _COVERAGE_LINKS_FILE
    if not path.is_file():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    return dict(raw.get("links", {})) if isinstance(raw, dict) and isinstance(raw.get("links"), dict) else {}


def _link_from_dict(data: dict[str, Any]) -> CoverageLink:
    return CoverageLink(
        incident_id=str(data["incident_id"]),
        draft_url=str(data["draft_url"]) if data.get("draft_url") else None,
        merged_case=str(data["merged_case"]) if data.get("merged_case") else None,
        project=str(data.get("project", "")),
        case_id=str(data.get("case_id", "")),
        state=str(data.get("state", "")),
        proposal_path=str(data.get("proposal_path", "")),
        red_sha=str(data.get("red_sha", "")),
        green_sha=str(data.get("green_sha", "")),
        reviewed_by=str(data.get("reviewed_by", "")),
        reasons=tuple(str(r) for r in data.get("reasons", ())),
    )


def _link_to_dict(link: CoverageLink) -> dict[str, Any]:
    return {
        "incident_id": link.incident_id,
        "draft_url": link.draft_url,
        "merged_case": link.merged_case,
        "project": link.project,
        "case_id": link.case_id,
        "state": link.state,
        "proposal_path": link.proposal_path,
        "red_sha": link.red_sha,
        "green_sha": link.green_sha,
        "reviewed_by": link.reviewed_by,
        "reasons": list(link.reasons),
    }


def _check_regression_eligibility(
    root: Path,
    incident: Any,
    proof: Any,
    quality_view: Any,
    forbidden_canaries: tuple[str, ...],
) -> tuple[str, str]:
    from tools.orchestration.qa_incidents import IncidentStore, contains_secret_or_credential

    store = IncidentStore(root)
    if store.is_intake_disabled():
        return "rejected_intake_disabled", "intake_disabled"
    if store.is_quarantined_or_revoked(incident.incident_id):
        return "rejected_quarantined", "incident_quarantined"
    if incident.needs_oracle or not incident.expected_behavior:
        return "rejected_missing_oracle", "missing_oracle"
    if quality_view is not None and (getattr(quality_view, "stale", False) or getattr(quality_view, "incomplete", 0) > 0):
        return "rejected_stale_view", "stale_or_incomplete_view"
    if not proof.verified or proof.evidence_gap or proof.duplicate_of:
        return "rejected_unverified", proof.evidence_gap or ("duplicate_case" if proof.duplicate_of else "unverified_proof")
    if not proof.red_sha or not proof.green_sha or proof.red_sha == proof.green_sha:
        return "rejected_missing_snapshots", "missing_snapshots"
    if proof.green_clean_runs < 2 or not proof.mutation_caught:
        return "rejected_weak_proof", "flaky_or_surviving_mutation"
    if contains_secret_or_credential(proof.generated_code) or any(c and c in proof.generated_code for c in forbidden_canaries):
        return "rejected_canary_leak", "canary_leak_detected"
    return "", ""


def _build_regression_patch(incident: Any, proof: Any) -> str:
    header = (
        f"# Sanitized Incident: {incident.incident_id}\n"
        f"# Signature: {incident.signature}\n"
        f"# Red SHA: {proof.red_sha}\n"
        f"# Green SHA: {proof.green_sha}\n"
        f"# Case ID: {proof.case_id}\n"
        f"# Auto-Merge: DISABLED\n"
    )
    body = "".join(f"+{line}\n" for line in proof.generated_code.splitlines())
    return header + f"--- /dev/null\n+++ b/{proof.target_path}\n" + body


def propose_regression(
    root: Path,
    *,
    incident: Any,
    proof: Any,
    policy: str = "local",
    authority: HealAuthority | None = None,
    remote: FakeGitRemote | None = None,
    quality_view: Any = None,
    forbidden_canaries: tuple[str, ...] = (),
) -> CoverageLink:
    """Create a sanitized draft-only regression proposal without updating coverage before merge."""
    if policy not in ("local", "draft-pr"):
        raise ValueError(f"Unsupported regression proposal policy: {policy}")
    resolved = Path(root).resolve()
    from tools.orchestration.qa_execution import confined
    from tools.orchestration.qa_incidents import _ID_RE

    if not _ID_RE.match(str(incident.incident_id)):
        return CoverageLink(
            incident_id=str(incident.incident_id), draft_url=None, merged_case=None,
            project=incident.project, case_id=proof.case_id, state="rejected_invalid_id",
            red_sha=proof.red_sha, green_sha=proof.green_sha, reasons=("invalid_incident_id",),
        )
    links = _load_coverage_links(resolved)
    prev = links.get(incident.incident_id)
    if isinstance(prev, dict) and prev.get("state") == "merged":
        return CoverageLink(
            incident_id=incident.incident_id,
            draft_url=str(prev["draft_url"]) if prev.get("draft_url") else None,
            merged_case=str(prev["merged_case"]) if prev.get("merged_case") else None,
            project=str(prev.get("project", incident.project)),
            case_id=str(prev.get("case_id", proof.case_id)),
            state="merged",
            proposal_path=str(prev.get("proposal_path", "")),
            red_sha=str(prev.get("red_sha", proof.red_sha)),
            green_sha=str(prev.get("green_sha", proof.green_sha)),
            reviewed_by=str(prev.get("reviewed_by", "")),
            reasons=("already_merged",),
        )
    bad_state, bad_reason = _check_regression_eligibility(resolved, incident, proof, quality_view, forbidden_canaries)
    if bad_state:
        return CoverageLink(
            incident_id=incident.incident_id, draft_url=None, merged_case=None,
            project=incident.project, case_id=proof.case_id, state=bad_state,
            red_sha=proof.red_sha, green_sha=proof.green_sha, reasons=(bad_reason,),
        )

    patch_text = _build_regression_patch(incident, proof)
    drafts_dir = resolved / _INCIDENT_DRAFTS_REL
    drafts_dir.mkdir(parents=True, exist_ok=True)
    patch_path = confined(drafts_dir, f"{incident.incident_id}.patch")
    patch_path.write_text(patch_text, encoding="utf-8", newline="\n")

    draft_url: str | None = None
    state = "local_draft_only"
    reasons: tuple[str, ...] = ("manual_local_path",)
    if policy == "draft-pr":
        branch = f"qa-reg/{proof.green_sha[:12]}/{incident.incident_id.lower()}"
        title = f"test(regression): cover {incident.incident_id} ({incident.operation})"
        body = (
            f"Sanitized incident lineage: `{incident.incident_id}` (`{incident.signature}`)\n"
            f"Red SHA: `{proof.red_sha}` | Green SHA: `{proof.green_sha}` | Clean runs: `{proof.green_clean_runs}`\n"
            "Auto-Merge: DISABLED (human review required)\n"
        )
        draft_url, pub_state, pub_reasons = _publish_if_authorized(
            root=resolved,
            run_id=incident.incident_id,
            project_id=incident.project,
            head_sha=proof.green_sha,
            patch_hash=proof.code_sha256[:16] or incident.incident_id,
            branch_name=branch,
            pr_title=title,
            pr_body=body,
            patch_text=patch_text,
            authority=authority,
            remote=remote,
        )
        state = "draft_pr_created" if draft_url else "local_draft_only"
        reasons = pub_reasons if draft_url else ("manual_fallback", *pub_reasons)

    link = CoverageLink(
        incident_id=incident.incident_id,
        draft_url=draft_url,
        merged_case=None,
        project=incident.project,
        case_id=proof.case_id,
        state=state,
        proposal_path=str(patch_path),
        red_sha=proof.red_sha,
        green_sha=proof.green_sha,
        reasons=reasons,
    )
    links = _load_coverage_links(resolved)
    links[incident.incident_id] = _link_to_dict(link)
    _write_json_atomic(resolved / _COVERAGE_LINKS_FILE, {"links": links})
    _append_coverage_audit(resolved, {"action": "propose", "incident_id": incident.incident_id, "state": state})
    return link


def _update_coverage_summary(root: Path, links: dict[str, dict[str, Any]]) -> dict[str, Any]:
    merged = sorted(k for k, v in links.items() if v.get("state") == "merged")
    drafts = sorted(k for k, v in links.items() if v.get("state") in ("local_draft_only", "draft_pr_created"))
    summary = {
        "merged_count": len(merged),
        "merged_incidents": merged,
        "draft_count": len(drafts),
        "draft_incidents": drafts,
    }
    _write_json_atomic(root / _COVERAGE_SUMMARY_FILE, summary)
    return summary


def record_reviewed_merge(
    root: Path,
    *,
    incident_id: str,
    merged_case: str,
    reviewer: str,
    merge_sha: str,
    requirement_id: str = "",
) -> CoverageLink:
    """Record a human-reviewed regression merge and update trace_links and coverage summary."""
    if not all(val.strip() for val in (incident_id, merged_case, reviewer, merge_sha)):
        raise ValueError("merge requires incident_id, merged_case, reviewer and merge_sha")
    from tools.orchestration.qa_incidents import IncidentStore

    resolved = Path(root).resolve()
    if IncidentStore(resolved).is_quarantined_or_revoked(incident_id):
        raise ValueError(f"Incident is quarantined or revoked: {incident_id}")
    links = _load_coverage_links(resolved)
    if incident_id not in links:
        raise KeyError(f"Unknown incident draft: {incident_id}")
    existing = links[incident_id]
    if existing.get("state") in ("quarantined", "revoked"):
        raise ValueError(f"Incident draft is {existing.get('state')}: {incident_id}")

    updated = CoverageLink(
        incident_id=incident_id,
        draft_url=str(existing["draft_url"]) if existing.get("draft_url") else None,
        merged_case=merged_case.strip(),
        project=str(existing.get("project", "")),
        case_id=str(existing.get("case_id", "")),
        state="merged",
        proposal_path=str(existing.get("proposal_path", "")),
        red_sha=str(existing.get("red_sha", "")),
        green_sha=merge_sha.strip(),
        reviewed_by=reviewer.strip(),
        reasons=("reviewed_merge",),
    )
    links[incident_id] = _link_to_dict(updated)
    _write_json_atomic(resolved / _COVERAGE_LINKS_FILE, {"links": links})

    trace_path = resolved / _TRACE_LINKS_FILE
    rows: list[dict[str, Any]] = []
    if trace_path.is_file():
        loaded = json.loads(trace_path.read_text(encoding="utf-8"))
        if isinstance(loaded, list):
            rows = [r for r in loaded if isinstance(r, dict)]
    row: dict[str, str] = {
        "project": updated.project,
        "manual_case_id": incident_id,
        "case_id": merged_case.strip(),
        "requirement_id": requirement_id or incident_id,
        "revision": merge_sha.strip(),
    }
    if row not in rows:
        rows.append(row)
    _write_json_atomic(trace_path, rows)
    from contextlib import closing
    from tools.orchestration import qa_history

    db_path = qa_history.index_path(resolved)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(qa_history._connect(db_path)) as db, db:
        qa_history.init_db(db, canonical_project_id(resolved))
        qa_history.store_trace_links_db(db, [row])
    _update_coverage_summary(resolved, links)
    _append_coverage_audit(resolved, {"action": "merge", "incident_id": incident_id, "reviewer": reviewer.strip(), "merge_sha": merge_sha.strip()})
    return updated


def quarantine_regression_proposals(
    root: Path,
    *,
    incident_id: str | None = None,
    revoke_derived: bool = False,
) -> dict[str, Any]:
    """Quarantine regression drafts and optionally revoke derived patches and trace links."""
    from tools.orchestration.qa_incidents import IncidentStore

    resolved = Path(root).resolve()
    store = IncidentStore(resolved)
    links = _load_coverage_links(resolved)
    targets = [incident_id] if incident_id else sorted(links.keys())
    quarantined = 0
    revoked = 0
    for inc_id in targets:
        if revoke_derived:
            store.revoke_derived(inc_id)
            revoked += 1
        else:
            store.quarantine_incident(inc_id, reason="proposal_quarantined")
            quarantined += 1
        entry = links.get(inc_id)
        if not isinstance(entry, dict):
            continue
        entry["state"] = "revoked" if revoke_derived else "quarantined"
        if revoke_derived:
            p_str = str(entry.get("proposal_path") or "")
            if p_str:
                patch_file = Path(p_str)
                if patch_file.is_file():
                    patch_file.unlink()
            entry["proposal_path"] = ""
    if links:
        _write_json_atomic(resolved / _COVERAGE_LINKS_FILE, {"links": links})
        _update_coverage_summary(resolved, links)
    if revoke_derived:
        trace_path = resolved / _TRACE_LINKS_FILE
        target_set = set(targets)
        if trace_path.is_file():
            loaded = json.loads(trace_path.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                kept = [r for r in loaded if not (isinstance(r, dict) and r.get("manual_case_id") in target_set)]
                _write_json_atomic(trace_path, kept)
        from contextlib import closing
        from tools.orchestration import qa_history

        db_path = qa_history.index_path(resolved)
        if db_path.is_file():
            with closing(qa_history._connect(db_path)) as db, db:
                for inc_id in target_set:
                    db.execute("DELETE FROM trace_links WHERE manual_case_id=?", (inc_id,))
    _append_coverage_audit(resolved, {"action": "revoke" if revoke_derived else "quarantine", "targets": targets})
    return {"targets": targets, "quarantined": quarantined, "revoked": revoked}


def incident_coverage_status(root: Path, *, project: str | None = None) -> dict[str, Any]:
    """Return strictly read-only incident intake and post-merge coverage status."""
    from tools.orchestration.qa_incidents import IncidentStore

    resolved = Path(root).resolve()
    store_status = IncidentStore(resolved).status(project=project)
    links = _load_coverage_links(resolved) if (resolved / _COVERAGE_LINKS_FILE).is_file() else {}
    filtered = [
        v for v in links.values()
        if isinstance(v, dict) and (project is None or v.get("project") == project)
    ]
    return {
        "project": project or "all",
        "incidents": store_status["total"],
        "needs_oracle": store_status["needs_oracle"],
        "intake_enabled": store_status["intake_enabled"],
        "drafts": sum(1 for v in filtered if v.get("state") in ("local_draft_only", "draft_pr_created")),
        "merged_cases": sum(1 for v in filtered if v.get("state") == "merged"),
        "quarantined": max(store_status["quarantined"], sum(1 for v in filtered if v.get("state") == "quarantined")),
        "revoked": max(store_status["revoked"], sum(1 for v in filtered if v.get("state") == "revoked")),
    }
