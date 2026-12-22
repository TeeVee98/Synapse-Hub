# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Opt-in healing proposals, local patch persistence and draft PR publisher."""
from __future__ import annotations

from dataclasses import dataclass, field
import difflib
import json
from pathlib import Path
from typing import Any

from tools.heal.heal_pr_automator import calculate_healing_confidence, generate_pr_draft
from tools.orchestration.qa_case import canonical_project_id
from tools.orchestration.qa_locator import LocatorCandidate, verify_bound_patch
from tools.orchestration.qa_repair import RepairTrial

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


def _publish_if_authorized(
    *,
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


def evaluate_run_healing(
    root: Path,
    report: dict[str, Any],
    *,
    policy: str = "off",
    authority_mode: str = "none",
    remote: FakeGitRemote | None = None,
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
    return {
        "policy": policy,
        "authority_mode": authority_mode,
        "evaluated": len(auto_diags),
        "proposals": [],
        "skipped_reasons": ["isolated_runner_not_configured"],
    }
