#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Fail-closed helper to initialize M23P/M23Q templates and finalize readiness manifests."""
from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from typing import Any

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from tools.report.qa_diagnosis_pilot import evaluate_diagnosis_pilot
from tools.report.qa_healing_pilot import evaluate_healing_pilot
from tools.report.qa_learning_pilot import evaluate_learning_pilot
from tools.report.qa_readiness import (
    _resolve_pilot_input,
    compute_evidence_bundle_digest,
    evaluate_adoption_decision,
    evaluate_readiness,
)

_TEMPLATE_DIR = Path(_REPO_ROOT) / "templates" / "verification" / "qa-readiness"
_MIN_TTL_DAYS = 1
_MAX_TTL_DAYS = 90
_PILOT_EVALUATORS = (
    ("learning", evaluate_learning_pilot),
    ("diagnosis", evaluate_diagnosis_pilot),
    ("healing", evaluate_healing_pilot),
)


def _load_json_object(path: Path) -> dict[str, Any]:
    loaded = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise ValueError(f"{path.name}: root must be a JSON object")
    return loaded


def _write_json_lf(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    path.write_bytes(raw)


def _error_payload(code: str, message: str) -> dict[str, Any]:
    return {
        "accepted": False,
        "decision": "INVALID",
        "error": code,
        "message": message,
        "reasons": [code],
    }


def _validate_inputs(
    ttl_days: int,
    qa_lead: str | None,
    service_owner: str | None,
) -> tuple[str, str] | None:
    if ttl_days < _MIN_TTL_DAYS or ttl_days > _MAX_TTL_DAYS:
        return ("invalid_input:ttl_days", f"ttl_days must be between {_MIN_TTL_DAYS} and {_MAX_TTL_DAYS}")
    if qa_lead is not None and not qa_lead.strip():
        return ("invalid_input:qa_lead", "qa_lead approver identity must be non-empty")
    if service_owner is not None and not service_owner.strip():
        return ("invalid_input:service_owner", "service_owner approver identity must be non-empty")
    if qa_lead is not None and service_owner is not None:
        if qa_lead.strip().lower() == service_owner.strip().lower():
            return ("invalid_input:same_person_approval", "qa_lead and service_owner must be distinct people")
    return None


def _init_templates(manifest_dir: Path, candidate_revision: str, *, dry_run: bool) -> list[str]:
    written: list[str] = []
    for name in ("learning", "diagnosis"):
        src = _TEMPLATE_DIR / f"{name}.template.json"
        dest = manifest_dir / f"{name}.template.json"
        payload = _load_json_object(src)
        payload["revision"] = candidate_revision
        if not dry_run:
            _write_json_lf(dest, payload)
        written.append(str(dest))
    return written


def _stage_pilot(
    name: str,
    src_arg: str,
    manifest_dir: Path,
    *,
    dry_run: bool,
) -> tuple[dict[str, Any], str]:
    src_path = Path(src_arg)
    payload = _load_json_object(src_path)
    filename = f"{name}.json"
    dest_path = manifest_dir / filename
    if not dry_run and src_path.resolve() != dest_path.resolve():
        _write_json_lf(dest_path, payload)
    return payload, filename


def _resolve_pilots_for_digest(
    manifest_data: dict[str, Any],
    manifest_dir: Path,
    staged: dict[str, dict[str, Any]],
) -> tuple[dict[str, str], dict[str, Any]]:
    raw_pilots = manifest_data.get("pilots")
    pilots_map = raw_pilots if isinstance(raw_pilots, dict) else {}
    digests: dict[str, str] = {}
    resolved_for_eval: dict[str, Any] = {}
    for name, fn in _PILOT_EVALUATORS:
        if name in staged:
            source: Any = staged[name]
            resolved_for_eval[name] = source
        else:
            source = _resolve_pilot_input(pilots_map.get(name), manifest_dir)
            if isinstance(source, str):
                resolved_for_eval[name] = _load_json_object(Path(source))
            elif isinstance(source, dict):
                resolved_for_eval[name] = source
        if source is None:
            digests[name] = ""
            continue
        digests[name] = fn(source).evidence_digest
    return digests, resolved_for_eval


def _merge_approvals(
    existing: Any,
    bundle_digest: str,
    qa_lead: str | None,
    service_owner: str | None,
    expires_at: str,
) -> tuple[list[dict[str, Any]] | None, tuple[str, str] | None]:
    by_role: dict[str, dict[str, Any]] = {}
    if isinstance(existing, list):
        for entry in existing:
            if not isinstance(entry, dict):
                continue
            role = str(entry.get("role") or "").strip().lower()
            if role in ("qa_lead", "service_owner"):
                by_role[role] = dict(entry)
    updates = (("qa_lead", qa_lead), ("service_owner", service_owner))
    for role, person in updates:
        if person is None:
            continue
        by_role[role] = {
            "approved": True,
            "approver": person.strip(),
            "evidence_digest": bundle_digest,
            "expires_at": expires_at,
            "role": role,
        }
    lead_entry = by_role.get("qa_lead")
    owner_entry = by_role.get("service_owner")
    if lead_entry and owner_entry:
        lead_id = str(lead_entry.get("approver") or "").strip().lower()
        owner_id = str(owner_entry.get("approver") or "").strip().lower()
        if lead_id and lead_id == owner_id:
            return None, ("invalid_input:same_person_approval", "qa_lead and service_owner must be distinct people")
    ordered = [by_role[r] for r in ("qa_lead", "service_owner") if r in by_role]
    return ordered, None


def finalize_readiness_manifest(
    manifest_path: str | Path,
    *,
    init_templates: bool = False,
    learning_path: str | None = None,
    diagnosis_path: str | None = None,
    qa_lead: str | None = None,
    service_owner: str | None = None,
    ttl_days: int = 30,
    repo_root: str | Path | None = None,
    dry_run: bool = False,
    now_utc: datetime | None = None,
) -> tuple[int, dict[str, Any]]:
    """Initialize templates, stage real pilot files, update owner approvals, and re-evaluate."""
    invalid = _validate_inputs(ttl_days, qa_lead, service_owner)
    if invalid is not None:
        return 2, _error_payload(*invalid)

    mpath = Path(manifest_path).resolve()
    manifest_dir = mpath.parent
    try:
        data = _load_json_object(mpath)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return 2, _error_payload(f"invalid_manifest:{type(exc).__name__}", str(exc))

    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    candidate_rev = str(data.get("candidate_revision") or "").strip()

    try:
        templates_written = _init_templates(manifest_dir, candidate_rev, dry_run=dry_run) if init_templates else []
        staged: dict[str, dict[str, Any]] = {}
        pilots_raw = data.get("pilots")
        pilots: dict[str, Any] = dict(pilots_raw) if isinstance(pilots_raw, dict) else {}
        if learning_path is not None:
            staged["learning"], pilots["learning"] = _stage_pilot("learning", learning_path, manifest_dir, dry_run=dry_run)
        if diagnosis_path is not None:
            staged["diagnosis"], pilots["diagnosis"] = _stage_pilot("diagnosis", diagnosis_path, manifest_dir, dry_run=dry_run)
        data["pilots"] = pilots
        pilot_digests, resolved_for_eval = _resolve_pilots_for_digest(data, manifest_dir, staged)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return 2, _error_payload(f"invalid_pilot:{type(exc).__name__}", str(exc))

    bundle_digest = compute_evidence_bundle_digest(data, pilot_digests)
    expires_at = (now + timedelta(days=ttl_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    approvals, approval_err = _merge_approvals(
        data.get("approvals"),
        bundle_digest,
        qa_lead,
        service_owner,
        expires_at,
    )
    if approval_err is not None or approvals is None:
        code, msg = approval_err or ("invalid_input:approvals", "invalid approvals")
        return 2, _error_payload(code, msg)
    data["approvals"] = approvals

    mutated = (learning_path is not None) or (diagnosis_path is not None) or (qa_lead is not None) or (service_owner is not None)
    if mutated and not dry_run:
        _write_json_lf(mpath, data)
        result = evaluate_readiness(mpath, repo_root=repo_root, now_utc=now)
    else:
        eval_data = dict(data)
        eval_data["pilots"] = resolved_for_eval
        result = evaluate_readiness(eval_data, repo_root=repo_root, now_utc=now)

    output = result.to_dict()
    output["dry_run"] = dry_run
    output["manifest_updated"] = mutated and not dry_run
    output["templates_written"] = templates_written
    return 0, output


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Initialize M23P/M23Q pilot templates and finalize readiness manifest approvals."
    )
    parser.add_argument("--manifest", required=True, help="Path to readiness manifest JSON.")
    parser.add_argument("--init-templates", action="store_true", help="Write unaccepted learning/diagnosis templates.")
    parser.add_argument("--learning", help="Path to real M23P learning pilot JSON.")
    parser.add_argument("--diagnosis", help="Path to real M23Q diagnosis pilot JSON.")
    parser.add_argument("--qa-lead", help="Distinct qa_lead approver identity.")
    parser.add_argument("--service-owner", help="Distinct service_owner approver identity.")
    parser.add_argument("--ttl-days", type=int, default=30, help="Approval validity window in days (1-90).")
    parser.add_argument("--repo-root", help="Optional git checkout root for live HEAD/clean check.")
    parser.add_argument("--dry-run", action="store_true", help="Compute digest and verdict without writing files.")
    parser.add_argument("--require-ready", action="store_true", help="Exit nonzero unless decision is READY.")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    rc, payload = finalize_readiness_manifest(
        args.manifest,
        init_templates=args.init_templates,
        learning_path=args.learning,
        diagnosis_path=args.diagnosis,
        qa_lead=args.qa_lead,
        service_owner=args.service_owner,
        ttl_days=args.ttl_days,
        repo_root=args.repo_root,
        dry_run=args.dry_run,
    )
    if args.as_json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        print(
            f"ReadinessFinalize decision={payload['decision']} "
            f"accepted={payload['accepted']} reasons={payload['reasons']}"
        )
    if rc != 0:
        return rc
    if args.require_ready and not payload["accepted"]:
        return 3 if payload["decision"] == "DENY" else 1
    return 0


def attach_adoption_supplement(
    manifest_path: str | Path,
    *,
    scorecard: dict[str, Any],
    candidate_sha: str,
    evidence_digest: str,
    dry_run: bool = False,
) -> tuple[int, dict[str, Any]]:
    """Attach a versioned R99 adoption_supplement without modifying existing closure keys."""
    mpath = Path(manifest_path).resolve()
    try:
        data = _load_json_object(mpath)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return 2, _error_payload(f"invalid_manifest:{type(exc).__name__}", str(exc))
    decision = evaluate_adoption_decision(
        scorecard,
        candidate_sha=candidate_sha,
        evidence_digest=evidence_digest,
    )
    supplement = {"version": decision.supplement_version, **asdict(decision)}
    if not dry_run:
        data["adoption_supplement"] = supplement
        _write_json_lf(mpath, data)
    return 0, {"updated": not dry_run, "adoption_supplement": supplement}


def attach_rollback_drill_supplement(
    manifest_path: str | Path,
    *,
    drill: dict[str, Any],
    candidate_sha: str,
    dry_run: bool = False,
) -> tuple[int, dict[str, Any]]:
    """Attach a versioned M59 rollback_drill_supplement without mutating existing closure keys."""
    from tools.orchestration.qa_policy import evaluate_rollback_drill

    mpath = Path(manifest_path).resolve()
    try:
        data = _load_json_object(mpath)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return 2, _error_payload(f"invalid_manifest:{type(exc).__name__}", str(exc))
    result = evaluate_rollback_drill(drill, candidate_sha=candidate_sha)
    supplement = {"version": 1, **asdict(result)}
    if not dry_run:
        data["rollback_drill_supplement"] = supplement
        _write_json_lf(mpath, data)
    return 0, {"updated": not dry_run, "rollback_drill_supplement": supplement}


if __name__ == "__main__":
    sys.exit(main())
