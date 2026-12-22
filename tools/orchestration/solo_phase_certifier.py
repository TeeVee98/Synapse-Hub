#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/orchestration/solo_phase_certifier.py — HMAC Receipts, Test Locking & Red/Green Certification
---------------------------------------------------------------------------------------------------
Extracted from tools/orchestration/solo_runner.py behind a 100% backward-compatible facade.
Owns cryptographic HMAC receipt signing/verification, OS read-only test locking, witnessed
Red/Green phase certification, immutable certificate archival, and event-stream checkpoints.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.core.circuit_breaker import LocatorRetryCircuitBreaker
from tools.report.pinpoint_failure import compute_error_fingerprint
from tools.orchestration.sandbox_runner import (
    SandboxBackend,
    create_sandbox_backend,
)
from tools.orchestration.qa_event_stream import QaEventStream
from tools.orchestration.qa_instinct_vault import QAInstinctVault
from tools.orchestration.solo_adapters import (
    _build_shard_command_args,
    _format_shard_command,
    _resolve_shard_tmp_root,
    extract_test_files_from_cmd,
    resolve_test_adapter,
    shard_test_execution,
)
from tools.orchestration.solo_contracts import (
    ReadOnlyTestGuard,
    _build_green_failure_triage,
    _get_receipt_hmac_key as _contracts_get_receipt_hmac_key,
    _resolve_git_head,
    _verify_red_receipt_hmac as _contracts_verify_red_receipt_hmac,
    _write_json_atomic,
    analyze_four_scenario_coverage,
    classify_test_failure,
    compress_solo_log_history,
    compute_red_receipt_hmac as _contracts_compute_red_receipt_hmac,
    normalize_test_command,
    recertify_red_receipt_payload,
    resolve_red_receipt_path,
    resolve_red_receipt_ttl,
    split_cmd_portable,
    verify_red_target_relevance,
)

DEFAULT_RECEIPT_PATH = os.path.join(_REPO_ROOT, "reports", "tdd_red_receipt.json")
DEFAULT_EVENT_STREAM_PATH = os.path.join(_REPO_ROOT, "reports", "solo_swarm_event_stream.jsonl")


def _get_receipt_hmac_key(repo_root: Optional[str] = None) -> bytes:
    return _contracts_get_receipt_hmac_key(repo_root=repo_root or _REPO_ROOT)


def compute_red_receipt_hmac(
    payload: Dict[str, Any],
    key: Optional[bytes] = None,
    repo_root: Optional[str] = None,
) -> str:
    effective_key = key if key is not None else _get_receipt_hmac_key(repo_root=repo_root)
    return _contracts_compute_red_receipt_hmac(payload, key=effective_key)


def _verify_red_receipt_hmac(
    payload: Dict[str, Any],
    key: Optional[bytes] = None,
    repo_root: Optional[str] = None,
) -> bool:
    effective_key = key if key is not None else _get_receipt_hmac_key(repo_root=repo_root)
    return _contracts_verify_red_receipt_hmac(payload, key=effective_key)


def record_solo_swarm_event(
    event_type: str,
    actor: str,
    payload: Dict[str, Any],
    stream_path: Optional[str] = None,
    repo_root: Optional[str] = None,
    certificate_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Subagent Skill: event-stream-qa-orchestrator
    Records a lifecycle event to the hash-chained QaEventStream.
    Safely falls back if stream recording is unavailable.
    """
    if certificate_path is not None:
        from tools.orchestration.solo_contracts import get_receipt_hmac_key_readonly, verify_phase_receipt

        root = repo_root or _REPO_ROOT
        try:
            with open(certificate_path, encoding="utf-8") as receipt_file:
                certificate = json.load(receipt_file)
            key = get_receipt_hmac_key_readonly(root)
            if key is None or not verify_phase_receipt(certificate, key=key):
                raise ValueError("Cannot publish unverified certificate")
            identity = certificate["identity"]
            run_id = identity["run_id"]
            journal = os.path.join(root, "reports", "solo_receipts",
                                   hashlib.sha256(run_id.encode()).hexdigest(), "events.jsonl")
            if "plan_digest" in certificate.get("policy", {}):
                _, journal = _strict_archive_paths(root, identity["milestone_id"], certificate["policy"], identity["phase"])
            attempt = json.dumps([identity["milestone_id"], identity["phase"], identity["attempt"]])
            return QaEventStream(repo_root=root).append_certificate_event(
                journal, run_id, attempt, {"digest": certificate["payload_digest"],
                                           "phase": identity["phase"]}, key=key)
        except (OSError, TypeError, ValueError) as err:
            return {"status": "FAIL", "error": str(err)}
    target_stream = stream_path or (
        os.path.join(repo_root, "reports", "solo_swarm_event_stream.jsonl")
        if repo_root
        else DEFAULT_EVENT_STREAM_PATH
    )
    try:
        os.makedirs(os.path.dirname(os.path.abspath(target_stream)), exist_ok=True)
        es = QaEventStream(repo_root=repo_root or _REPO_ROOT)
        if not os.path.exists(target_stream):
            es.init_stream(
                session_id=f"solo_swarm_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}",
                out_file=target_stream,
            )
        return es.record_event(
            stream_file=target_stream,
            event_type=event_type,
            actor=actor,
            payload=payload,
        )
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        return None


def query_instinct_guidance(domain: str = "general", repo_root: Optional[str] = None, limit: int = 2) -> List[str]:
    """
    Subagent Skill: qa-memory-os (QAInstinctVault)
    Queries learned failure patterns and heuristic instincts.
    Returns concise guidance strings to inject into candidate prompts.
    """
    root = repo_root or _REPO_ROOT
    db_path = os.path.join(root, ".agent_memory", "qa_memory.db")
    if not os.path.exists(db_path):
        return []
    try:
        vault = QAInstinctVault(db_path=db_path)
        instincts = vault.query_instincts(project_dir=root, domain=domain if domain != "general" else None, min_confidence=0.4)
        vault.close()
        guidance = []
        for inst in instincts[:limit]:
            act = inst.get("action")
            trig = inst.get("trigger")
            if act and trig:
                guidance.append(f"Avoid '{trig}': {act}")
            elif act:
                guidance.append(str(act))
        return guidance
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        return []


def record_instinct_observation(
    tool_name: str,
    error_signature: str,
    resolution: str,
    repo_root: Optional[str] = None,
) -> None:
    """
    Subagent Skill: qa-memory-os (QAInstinctVault)
    Records execution observation or learned instinct back into QAInstinctVault.
    """
    root = repo_root or _REPO_ROOT
    db_path = os.path.join(root, ".agent_memory", "qa_memory.db")
    try:
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        vault = QAInstinctVault(db_path=db_path)
        vault.record_observation(
            project_dir=root,
            tool_name=tool_name,
            error_signature=error_signature,
            resolution=resolution,
        )
        vault.close()
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass



def _strict_archive_paths(root: Any, milestone: Any, policy: Any, phase: Any) -> Any:
    from tools.orchestration.plan_review_auditor import certificate_archive_dir

    archive = certificate_archive_dir(root, milestone, policy)
    return archive / (phase + ".json"), archive.parent.parent / "events.jsonl"


def _store_immutable_certificate(path: Any, payload: Any) -> None:
    from tools.core.file_lock import FileLock

    path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(str(path)):
        if path.is_file():
            if json.loads(path.read_bytes()) != payload:
                raise ValueError("Certificate conflict in immutable attempt")
            return
        _write_json_atomic(str(path), payload)


def _persist_witnessed_certificate(root: Any, milestone: Any, phase: Any, policy: Any, path: Any, signed: Any) -> Any:
    """Commit the scoped row first and update compatibility aliases only after the event."""
    source = path
    if "plan_digest" in policy:
        archive, _ = _strict_archive_paths(root, milestone, policy, phase)
        _store_immutable_certificate(archive, signed)
        source = str(archive)
    else:
        _write_json_atomic(path, signed)
    checkpoint = record_solo_swarm_event(phase.upper()+"_CERTIFIED",phase,{},repo_root=root,certificate_path=source)
    if checkpoint is not None and checkpoint["status"] == "PASS" and source != path and os.path.dirname(source) != os.path.dirname(path):
        _write_json_atomic(path, signed)
    return source, checkpoint


def _phase_path(root: Any, milestone: Any, plan_slug: Any, phase: Any) -> Any:
    from pathlib import Path

    red = Path(resolve_red_receipt_path(root, milestone_id=milestone, plan_slug=plan_slug))
    return red if phase == "red" else red.with_name(f"{red.stem}.{phase}.json")


def _current_parent(root: Any, milestone: Any, plan_slug: Any, phase: Any) -> Any:
    from tools.orchestration import solo_contracts as evidence
    from tools.orchestration.plan_review_auditor import compute_repo_identity_hash, compute_review_snapshot_digest

    policy = evidence.read_certificate_policy(evidence.certificate_policy_path(root, milestone), root)
    path = _phase_path(root, milestone, plan_slug, phase)
    if "plan_digest" in policy:
        path, _ = _strict_archive_paths(root, milestone, policy, phase)
    parent = json.loads(path.read_bytes())
    identity = parent["identity"]
    if not evidence.verify_phase_receipt(parent, repo_root=root):
        raise ValueError("Invalid parent signature")
    if (identity["phase"] != phase or identity["milestone_id"] != milestone
            or identity["repo_identity"] != compute_repo_identity_hash(root)
            or identity["snapshot_digest"] != compute_review_snapshot_digest(root)[0]
            or parent["policy"] != policy or parent["status"] != f"CERTIFIED_{phase.upper()}"):
        raise ValueError("Parent evidence no longer matches the candidate")
    return parent


def _publish_child(root: Any, milestone: Any, plan_slug: Any, phase: Any, parent: Any, body: Any) -> Any:
    from tools.orchestration import solo_contracts as evidence

    identity = dict(parent["identity"], phase=phase, parent_digests=[parent["payload_digest"]])
    body.update(format_version=3, identity=identity, policy=parent["policy"],
                target_paths=parent["target_paths"], normalized_cmd=parent["normalized_cmd"])
    signed = evidence.sign_phase_receipt(body, key=evidence._get_receipt_hmac_key(root))
    path = str(_phase_path(root, milestone, plan_slug, phase))
    path, checkpoint = _persist_witnessed_certificate(root, milestone, phase, parent["policy"], path, signed)
    if checkpoint["status"] != "PASS":
        raise OSError("Journal did not acknowledge the phase")
    return {"receipt_file": path, "checkpoint": checkpoint}


def compute_test_files_snapshot(
    test_cmd: str = "",
    working_dir: Optional[str] = None,
    files_override: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Milestone 2 (Cryptographic Test Tree Snapshot):
    Computes SHA-256 content hashes of all relevant test files.
    Returns composite tree_hash and individual relative path hashes.
    """
    root = working_dir or _REPO_ROOT
    if files_override is not None:
        targets: List[str] = []
        for f in files_override:
            fp = f if os.path.isabs(f) else os.path.join(root, f)
            targets.append(fp)
    else:
        targets = extract_test_files_from_cmd(test_cmd, working_dir=root)

    file_hashes: Dict[str, str] = {}
    for fp in sorted(targets):
        if os.path.isfile(fp):
            try:
                with open(fp, "rb") as fh:
                    h = hashlib.sha256(fh.read()).hexdigest()
                rel = os.path.relpath(fp, root)
                file_hashes[rel] = h
            except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                pass

    if file_hashes:
        tree_body = "".join(f"{rel}:{file_hashes[rel]}\n" for rel in sorted(file_hashes.keys()))
        tree_hash = hashlib.sha256(tree_body.encode("utf-8")).hexdigest()
    else:
        tree_hash = ""

    return {
        "tree_hash": tree_hash,
        "files": file_hashes,
        "total_files": len(file_hashes),
    }


def lock_test_files(test_files: List[str], repo_root: Optional[str] = None) -> List[str]:
    """Standalone utility to lock test files to OS read-only mode."""
    guard = ReadOnlyTestGuard(test_files, repo_root=repo_root)
    return guard.lock()


def unlock_test_files(test_files: List[str], repo_root: Optional[str] = None) -> List[str]:
    """Standalone utility to restore write permissions (0o644) to test files."""
    root = repo_root or _REPO_ROOT
    unlocked: List[str] = []
    for f in test_files:
        fp = os.path.abspath(f) if os.path.isabs(f) else os.path.join(root, f)
        if os.path.isfile(fp):
            try:
                os.chmod(fp, 0o644)
                unlocked.append(fp)
            except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                pass
    return unlocked


def _unchanged_scope_digest(root: Any, targets: Any) -> Any:
    """Fingerprint current tracked and untracked changes outside the approved source files."""
    from pathlib import Path
    from tools.orchestration.plan_review_auditor import _is_snapshot_ephemeral

    git = ["git", "-C", root]
    changed = subprocess.check_output(git + ["diff", "--no-renames", "--name-only", "-z", "HEAD"])
    untracked = subprocess.check_output(git + ["ls-files", "--others", "--exclude-standard", "-z"])
    files = sorted({os.fsdecode(n) for n in (changed + untracked).split(b"\0") if n})
    rows = {}
    for name in files:
        if name not in targets and not _is_snapshot_ephemeral(name):
            file = Path(root, name)
            rows[name] = hashlib.sha256(file.read_bytes()).hexdigest() if file.is_file() else "DELETED"
    return hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()


def _certify_witnessed_red(root: Any, test_cmd: Any, policy_path: Any, milestone: Any, receipt_file: Any, targets: Any, ttl: Any) -> Any:
    from tools.orchestration import solo_contracts as evidence
    from tools.orchestration.plan_review_auditor import compute_repo_identity_hash, compute_review_snapshot_digest

    try:
        policy = evidence.read_certificate_policy(policy_path, root)
        if targets and set(targets) != set(policy["targets"]):
            raise ValueError("Target selection differs from the certificate policy")
        start = compute_review_snapshot_digest(root)
        test_files = evidence.certificate_input_hashes(root, evidence.scoped_test_inputs(root, policy))
        rc, outcomes = evidence.run_witnessed_pytest(test_cmd, policy, root)
        verdict = evidence.red_witness_verdict(policy, rc, outcomes)
        if verdict != "CERTIFIED_RED":
            return {"status": verdict, "passed": False, "outcomes": outcomes}
        if start != compute_review_snapshot_digest(root):
            return {"status": "SNAPSHOT_CHANGED", "passed": False}
        now = datetime.now(timezone.utc).isoformat()
        snapshot = compute_test_files_snapshot(working_dir=root, files_override=list(test_files))
        identity = {"run_id": policy["run_id"], "milestone_id": milestone, "attempt": policy["attempt"],
                    "phase": "red", "repo_identity": compute_repo_identity_hash(root), "base_sha": start[2],
                    "snapshot_digest": start[0], "test_manifest_digest": snapshot["tree_hash"],
                    "policy_version": policy["policy_version"], "parent_digests": []}
        payload = {"format_version": 3, "identity": identity, "target_paths": policy["targets"],
                   "status": verdict, "outcomes": outcomes, "failed_ids": sorted(
                       name for name, row in outcomes.items() if row.get("outcome") == "failed"),
                   "policy": policy, "outside_scope": _unchanged_scope_digest(root, policy["targets"]),
                   "commit_hash": start[2], "test_files": snapshot["files"],
                   "test_tree_hash": snapshot["tree_hash"], "normalized_cmd": normalize_test_command(test_cmd),
                   "test_cmd": test_cmd, "certified_at": now, "ttl_seconds": resolve_red_receipt_ttl(ttl),
                   "failure_sha256": hashlib.sha256(evidence._receipt_bytes(outcomes)).hexdigest()}
        signed = evidence.sign_phase_receipt(payload, key=evidence._get_receipt_hmac_key(root))
        receipt_file, checkpoint = _persist_witnessed_certificate(root, milestone, "red", policy, receipt_file, signed)
        if checkpoint["status"] != "PASS":
            return {"status": "INCOMPLETE_PUBLICATION", "passed": False, "checkpoint": checkpoint}
        return {"status": verdict, "passed": True, "receipt_file": receipt_file, "checkpoint": checkpoint}
    except (OSError, ValueError, TypeError, KeyError, subprocess.TimeoutExpired) as err:
        return {"status": "INVALID_CERTIFICATE_POLICY", "passed": False, "error": str(err)}


def certify_red_phase(
    test_cmd: str,
    receipt_path: Optional[str] = None,
    cwd: Optional[str] = None,
    runner: Optional[str] = None,
    event_stream_path: Optional[str] = None,
    target_files: Optional[List[str]] = None,
    require_four_scenarios: bool = False,
    milestone_id: Optional[str] = None,
    ttl_seconds: Optional[int] = None,
    recertify_red: bool = False,
    plan_slug: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Weapon 1: Physically execute test_cmd and certify that tests FAIL (Red Phase).
    Enforces Anti-Cheat Tautology checks, 4-scenario coverage binding, and target file relevance.
    Saves forensic failure receipt to receipt_path (or milestone-scoped reports/solo_receipts/<id>_red.json).
    """
    if not test_cmd or not test_cmd.strip():
        return {
            "status": "ERROR",
            "passed": False,
            "error": "Missing test command. Provide a non-empty test command via --test-cmd.",
        }

    working_dir = cwd or _REPO_ROOT
    if receipt_path and receipt_path != DEFAULT_RECEIPT_PATH:
        target_receipt = receipt_path
    elif milestone_id:
        target_receipt = resolve_red_receipt_path(working_dir, milestone_id=milestone_id, plan_slug=plan_slug)
    else:
        target_receipt = receipt_path or DEFAULT_RECEIPT_PATH
    os.makedirs(os.path.dirname(os.path.abspath(target_receipt)), exist_ok=True)

    adapter = resolve_test_adapter(test_cmd, runner_override=runner)

    from tools.orchestration.solo_contracts import certificate_policy_path
    policy_path = certificate_policy_path(working_dir, milestone_id)
    if policy_path:
        return _certify_witnessed_red(working_dir, test_cmd, policy_path, milestone_id, target_receipt, target_files, ttl_seconds)

    # Execute test command via adapter
    start_time = datetime.now(timezone.utc)
    exit_code, output = adapter.execute(test_cmd, cwd=working_dir)
    duration_sec = (datetime.now(timezone.utc) - start_time).total_seconds()

    # Red-First Invariant: Test MUST fail initially!
    if exit_code == 0:
        return {
            "status": "FAKE_RED_REJECTED",
            "passed": False,
            "test_cmd": test_cmd,
            "exit_code": exit_code,
            "error": "Fake Red Violation: Test passed on initial run. Test MUST fail before implementation to verify Red Phase.",
            "duration_sec": duration_sec,
        }

    # Milestone 2 & 3 Anti-Cheat: Reject literal tautological failures via adapter
    is_tautological, violation_msg = adapter.check_tautology(output, test_cmd=test_cmd)
    if is_tautological:
        return {
            "status": "TAUTOLOGICAL_RED_REJECTED",
            "passed": False,
            "test_cmd": test_cmd,
            "exit_code": exit_code,
            "error": violation_msg,
            "duration_sec": duration_sec,
        }

    # Semantic Red Verification: Categorize failure and reject environmental / syntax / timeout crashes
    category, is_semantic, cat_msg = classify_test_failure(exit_code, output, adapter_name=adapter.name)
    if not is_semantic:
        return {
            "status": f"{category}_RED_REJECTED",
            "passed": False,
            "test_cmd": test_cmd,
            "exit_code": exit_code,
            "failure_category": category,
            "error": f"Semantic Red Failure Rejection ({category}): {cat_msg}",
            "duration_sec": duration_sec,
        }

    # Milestone 2: Compute cryptographic test tree snapshot
    test_snapshot = compute_test_files_snapshot(test_cmd=test_cmd, working_dir=working_dir)
    test_tree_hash = test_snapshot.get("tree_hash", "")
    test_files_map = test_snapshot.get("files", {})
    executed_test_files = list(test_files_map.keys()) or extract_test_files_from_cmd(test_cmd)

    # Milestone 4 (P1.1): 4-Scenario Red Coverage Binding
    scenario_report = analyze_four_scenario_coverage(
        executed_test_files, output=output, working_dir=working_dir
    )
    scenario_coverage = scenario_report["coverage"]
    if require_four_scenarios and not scenario_report["complete"]:
        missing_str = ", ".join(scenario_report["missing_scenarios"])
        return {
            "status": "MISSING_SCENARIO_COVERAGE_REJECTED",
            "passed": False,
            "test_cmd": test_cmd,
            "exit_code": exit_code,
            "scenario_coverage": scenario_coverage,
            "missing_scenarios": scenario_report["missing_scenarios"],
            "error": f"Red Phase 4-Scenario Binding Violation: Missing required scenario categories: {missing_str}.",
            "duration_sec": duration_sec,
        }

    # Milestone 4 (P1.1): Target Relevance Binding (reject unrelated semantic failures)
    target_binding: Dict[str, Any] = {
        "checked": False,
        "matched": True,
        "matched_targets": [],
        "unmatched_targets": [],
        "evidence": {},
    }
    if target_files:
        is_relevant, target_binding = verify_red_target_relevance(
            executed_test_files,
            output=output,
            target_files=list(target_files),
            working_dir=working_dir,
        )
        if not is_relevant:
            return {
                "status": "UNRELATED_TARGET_RED_REJECTED",
                "passed": False,
                "test_cmd": test_cmd,
                "exit_code": exit_code,
                "scenario_coverage": scenario_coverage,
                "target_files": list(target_files),
                "target_binding": target_binding,
                "error": f"Unrelated Target Red Failure Rejection: Failure trace and tests do not bind to changed target file(s): {', '.join(target_files)}.",
                "duration_sec": duration_sec,
            }

    # Compress long test logs via HistoryProcessorPipeline while preserving active error lines
    excerpt_text, log_compression = compress_solo_log_history(output, keep_last=2, max_excerpt_lines=30)
    sha_hash = hashlib.sha256(output.encode("utf-8", errors="replace")).hexdigest()

    # Subagent Skill: failure-autopsy-and-healing (pinpoint_failure error fingerprinting)
    try:
        err_fingerprint = compute_error_fingerprint(adapter.name, excerpt_text)
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        err_fingerprint = f"fp_{hashlib.md5(excerpt_text.encode('utf-8', errors='replace'), usedforsecurity=False).hexdigest()[:8]}"

    commit_hash = _resolve_git_head(working_dir)
    normalized_cmd = normalize_test_command(test_cmd)
    certified_at = datetime.now(timezone.utc).isoformat()
    effective_ttl = resolve_red_receipt_ttl(ttl_seconds=ttl_seconds, default_ttl=900)

    receipt_payload: Dict[str, Any] = {
        "status": "CERTIFIED_RED",
        "certified_at": certified_at,
        "runner": adapter.name,
        "is_semantic_red": is_semantic,
        "failure_category": category,
        "commit_hash": commit_hash,
        "ttl_seconds": effective_ttl,
        "test_cmd": test_cmd,
        "normalized_cmd": normalized_cmd,
        "executed_tests": list(executed_test_files),
        "exit_code": exit_code,
        "duration_sec": duration_sec,
        "failure_sha256": sha_hash,
        "error_fingerprint": err_fingerprint,
        "failure_excerpt": excerpt_text,
        "log_compression": log_compression,
        "test_tree_hash": test_tree_hash,
        "test_files": test_files_map,
        "scenario_coverage": scenario_coverage,
        "target_binding": target_binding,
    }
    if milestone_id:
        receipt_payload["milestone_id"] = milestone_id

    if recertify_red and os.path.isfile(target_receipt):
        try:
            with open(target_receipt, "r", encoding="utf-8") as prev_fh:
                prev_data = json.load(prev_fh)
            receipt_payload = recertify_red_receipt_payload(
                prev_data if isinstance(prev_data, dict) else None,
                receipt_payload,
                key=_get_receipt_hmac_key(),
            )
            receipt_hmac = str(receipt_payload["receipt_hmac"])
        except ValueError as exc:
            return {
                "status": "RECERTIFY_TAMPERED_PRIOR_RECEIPT",
                "passed": False,
                "test_cmd": test_cmd,
                "error": str(exc),
                "duration_sec": duration_sec,
            }
        except (OSError, json.JSONDecodeError):
            receipt_hmac = compute_red_receipt_hmac(receipt_payload)
            receipt_payload["receipt_hmac"] = receipt_hmac
    else:
        receipt_hmac = compute_red_receipt_hmac(receipt_payload)
        receipt_payload["receipt_hmac"] = receipt_hmac

    _write_json_atomic(target_receipt, receipt_payload)

    # Subagent Skill: event-stream-qa-orchestrator (cryptographic hash-chaining)
    record_solo_swarm_event(
        event_type="RED_CERTIFIED",
        actor="red-team",
        payload={
            "test_cmd": test_cmd,
            "normalized_cmd": normalized_cmd,
            "commit_hash": commit_hash,
            "exit_code": exit_code,
            "failure_sha256": sha_hash,
            "error_fingerprint": err_fingerprint,
            "test_tree_hash": test_tree_hash,
            "scenario_coverage": scenario_coverage,
            "receipt_hmac": receipt_hmac,
        },
        stream_path=event_stream_path,
        repo_root=working_dir,
    )

    # Subagent Skill: qa-memory-os (QAInstinctVault observation)
    record_instinct_observation(
        tool_name=adapter.name,
        error_signature=err_fingerprint,
        resolution=f"Awaiting Blue implementation for: {test_cmd}",
        repo_root=working_dir,
    )

    return {
        "status": "CERTIFIED_RED",
        "passed": True,
        "runner": adapter.name,
        "milestone_id": milestone_id,
        "test_cmd": test_cmd,
        "normalized_cmd": normalized_cmd,
        "commit_hash": commit_hash,
        "executed_tests": list(executed_test_files),
        "exit_code": exit_code,
        "duration_sec": duration_sec,
        "receipt_file": target_receipt,
        "receipt_hmac": receipt_hmac,
        "recertified_from_hmac": receipt_payload.get("recertified_from_hmac"),
        "failure_sha256": sha_hash,
        "error_fingerprint": err_fingerprint,
        "test_tree_hash": test_tree_hash,
        "test_files": test_files_map,
        "scenario_coverage": scenario_coverage,
        "target_binding": target_binding,
        "log_compression": log_compression,
        "message": f"✅ Red Phase Certified ({adapter.name}): Tests failed as expected. Signed Red Receipt recorded.",
    }


def _is_git_ancestor(older_commit: str, newer_commit: str, working_dir: str) -> bool:
    """Returns True if older_commit is a git ancestor of newer_commit."""
    if not older_commit or not newer_commit or older_commit == "unknown" or newer_commit == "unknown":
        return False
    try:
        proc = subprocess.run(
            ["git", "merge-base", "--is-ancestor", older_commit, newer_commit],
            cwd=working_dir,
            capture_output=True,
            text=True,
            check=False,
        )
        return proc.returncode == 0
    except OSError:
        return False


def _certify_witnessed_green(root: Any, test_cmd: Any, red: Any, red_path: Any, milestone: Any, sandbox_mode: Any, backend: Any, shards: Any) -> Any:
    from pathlib import Path
    from tools.orchestration import solo_contracts as evidence
    from tools.orchestration.plan_review_auditor import compute_repo_identity_hash, compute_review_snapshot_digest

    def refused(status: Any) -> Any:
        return {"status": status, "passed": False}

    try:
        if not evidence.verify_phase_receipt(red, repo_root=root):
            return refused("TAMPERED_RED_RECEIPT")
        ident = red["identity"]
        if (ident["repo_identity"] != compute_repo_identity_hash(root) or ident["milestone_id"] != milestone
                or ident["phase"] != "red" or normalize_test_command(test_cmd) != red["normalized_cmd"]):
            return refused("RED_SCOPE_MISMATCH")
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(red["certified_at"])).total_seconds()
        if not 0 <= age <= red["ttl_seconds"]:
            return refused("EXPIRED_RED_RECEIPT")
        policy = evidence.read_certificate_policy(evidence.certificate_policy_path(root, milestone), root)
        if policy != red["policy"]:
            return refused("POLICY_CHANGED")
        files = evidence.scoped_test_inputs(root, policy)
        snapshot = compute_test_files_snapshot(working_dir=root, files_override=files)
        if snapshot["tree_hash"] != ident["test_manifest_digest"]:
            return refused("TEST_TAMPERING_DETECTED")
        start = compute_review_snapshot_digest(root)
        if start[2] != ident["base_sha"] or _unchanged_scope_digest(root, policy["targets"]) != red["outside_scope"]:
            return refused("UNDECLARED_CHANGE")
        backend = backend or create_sandbox_backend(sandbox_mode)
        if backend.name not in ("host", "worktree"):
            return refused("UNSUPPORTED_WITNESS_BACKEND")
        workspace = backend.prepare(root, files + policy["targets"])
        inputs = sorted(set(files + policy["targets"]))
        try:
            before = evidence.certificate_input_hashes(root, inputs)
            if evidence.certificate_input_hashes(workspace, inputs) != before:
                return refused("SANDBOX_DRIFT")
            from tools.orchestration.sandbox_runner import scrub_sandbox_env

            env = scrub_sandbox_env(workspace) if backend.name == "worktree" else None
            names = sorted(red["outcomes"])
            if not 1 <= shards <= len(names):
                return refused("INVALID_SHARD_COUNT")
            outcomes: Dict[str, Any] = {}
            executed_shards: List[Any] = []
            for index in range(shards):
                selected = names[index::shards]
                rc, observed = evidence.run_witnessed_pytest(test_cmd, dict(policy, selected_ids=selected), workspace, env=env)
                if rc or set(selected) != set(observed) or outcomes.keys() & observed.keys():
                    return refused("GREEN_CASE_MISMATCH")
                executed_shards.append(sorted(observed))
                outcomes.update(observed)
            if evidence.certificate_input_hashes(workspace, inputs) != before:
                return refused("SNAPSHOT_CHANGED")
        finally:
            backend.cleanup(workspace)
        rows = [{"id": name, "outcome": row.get("outcome")} for name, row in outcomes.items()
                for _ in range(row.get("executions", 0))]
        if rc or not evidence.verify_green_selection(list(red["outcomes"]), rows):
            return refused("GREEN_CASE_MISMATCH")
        if start != compute_review_snapshot_digest(root):
            return refused("SNAPSHOT_CHANGED")
        identity = dict(ident, phase="green", snapshot_digest=start[0], parent_digests=[red["payload_digest"]])
        body = {"format_version": 3, "identity": identity, "target_paths": policy["targets"],
                "status": "CERTIFIED_GREEN", "outcomes": outcomes, "case_count": len(rows),
                "normalized_cmd": red["normalized_cmd"], "policy": policy, "runner": "pytest",
                "runtime": sys.version, "platform": sys.platform, "sandbox": backend.name, "executed_shards": executed_shards}
        signed = evidence.sign_phase_receipt(body, key=evidence._get_receipt_hmac_key(root))
        path = str(Path(red_path).with_name(Path(red_path).stem + ".green.json"))
        path, checkpoint = _persist_witnessed_certificate(root, milestone, "green", policy, path, signed)
        if checkpoint["status"] != "PASS":
            return refused("INCOMPLETE_PUBLICATION")
        return {"status": "CERTIFIED_GREEN", "passed": True, "receipt_file": path, "checkpoint": checkpoint}
    except (AttributeError, OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as err:
        return {"status": "GREEN_EVIDENCE_ERROR", "passed": False, "error": str(err)}


SOLO_EXCLUDED_PHASES = frozenset({"red", "mutation", "control", "diagnostic", "retry_probe"})


@dataclass(frozen=True)
class SoloObservation:
    """Link between a /solo certification receipt and its shared QA history entry."""

    run_id: str
    milestone: str
    phase: str
    receipt_digest: str
    imported: bool


def _detect_junit_xml_path(test_cmd: str, base_dir: str, explicit_path: Optional[str]) -> Optional[str]:
    if explicit_path:
        return explicit_path if os.path.isabs(explicit_path) else os.path.join(base_dir, explicit_path)
    for token in split_cmd_portable(test_cmd or ""):
        if token.startswith("--junitxml=") and len(token) > len("--junitxml="):
            rel = token.split("=", 1)[1].strip("\"'")
            return rel if os.path.isabs(rel) else os.path.join(base_dir, rel)
    env_junit = os.environ.get("PLAYWRIGHT_JUNIT_OUTPUT_FILE", "").strip()
    if env_junit:
        return env_junit if os.path.isabs(env_junit) else os.path.join(base_dir, env_junit)
    return None


def _infer_solo_test_file(test_cmd: str, engine: str) -> str:
    for token in split_cmd_portable(test_cmd or ""):
        cleaned = token.replace("\\", "/")
        if cleaned.endswith((".py", ".spec.ts", ".spec.js", ".spec.mjs", ".spec.mts")) and "::" not in cleaned:
            return cleaned
    return "tests/solo_suite.spec.ts" if engine == "playwright" else "tests/solo_suite.py"


def ingest_solo_observation(
    working_dir: str,
    *,
    milestone: str,
    phase: str,
    receipt_digest: str,
    test_cmd: str,
    junit_xml_path: Optional[str] = None,
    junit_bytes: Optional[bytes] = None,
    engine: str = "pytest",
    file_path: str = "",
    exit_code: int = 0,
    env: str = "local",
    revision: Optional[str] = None,
    started_ns: Optional[int] = None,
    trust: str = "local",
) -> Tuple[SoloObservation, Dict[str, Any]]:
    """Ingest one structured /solo JUnit artifact via qa_workflow_bridge without rerunning tests."""
    from tools.orchestration import qa_evidence, qa_workflow_bridge as bridge
    from tools.orchestration.qa_case import canonical_project_id, project_secret

    raw_xml = junit_bytes
    if raw_xml is None:
        resolved_xml = _detect_junit_xml_path(test_cmd, working_dir, junit_xml_path)
        if not resolved_xml or os.path.islink(resolved_xml) or not os.path.isfile(resolved_xml):
            obs = SoloObservation("", milestone, phase, receipt_digest, False)
            return obs, {**asdict(obs), "evidence_gap": "missing_structured_junit_artifact", "runner_invocations": 0}
        raw_xml = Path(resolved_xml).read_bytes()

    root = Path(working_dir).resolve()
    project_id = canonical_project_id(root)
    secret = project_secret(root, create=False)
    target_rel = file_path or _infer_solo_test_file(test_cmd, engine)
    parsed = qa_evidence.extract_attempts(
        raw_xml, exit_code, project=project_id, engine=engine, file_path=target_rel, secret=secret,
    )
    if parsed["status"] == "blocked" and not parsed["attempts"]:
        gap = str(parsed.get("reason") or "incomplete_evidence")
        obs = SoloObservation("", milestone, phase, receipt_digest, False)
        return obs, {**asdict(obs), "evidence_gap": gap, "runner_invocations": 0}

    excluded = phase in SOLO_EXCLUDED_PHASES
    principal = bridge.WorkflowPrincipal(workflow="solo", rights=frozenset({"read", "ingest"}))
    eff_rev = revision or _resolve_git_head(working_dir)
    result_row = {
        "path": target_rel,
        "engine": engine,
        "sha256": hashlib.sha256(raw_xml).hexdigest(),
        "junit_sha256": hashlib.sha256(raw_xml).hexdigest(),
        "status": parsed["status"],
        "exit_code": exit_code,
        "cases": parsed["cases"],
        "attempts": parsed["attempts"],
    }
    ingested = bridge.ingest_workflow_evidence(
        root,
        principal=principal,
        project=project_id,
        env=env,
        revision=eff_rev,
        producer="solo",
        trust=trust,
        phase=phase,
        purpose="verification" if not excluded else f"solo_{phase}",
        receipt_ref=receipt_digest,
        results=[result_row],
        started_ns=started_ns,
        exclude_from_product_stats=excluded,
    )
    obs = SoloObservation(ingested["run_id"], milestone, phase, receipt_digest, True)
    return obs, {
        **asdict(obs),
        "duplicate": ingested["duplicate"],
        "excluded_from_product_stats": excluded,
        "evidence_gap": "",
        "runner_invocations": 0,
    }


def certify_green_phase(
    test_cmd: str,
    receipt_path: Optional[str] = None,
    cwd: Optional[str] = None,
    runner: Optional[str] = None,
    event_stream_path: Optional[str] = None,
    shard_count: int = 1,
    circuit_breaker: Optional[LocatorRetryCircuitBreaker] = None,
    target_id: Optional[str] = None,
    sandbox_mode: str = "worktree",
    sandbox: Optional[SandboxBackend] = None,
    milestone_id: Optional[str] = None,
    allow_commit_progression: Optional[bool] = None,
    plan_slug: Optional[str] = None,
    junit_xml_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Weapon 2: Execute test_cmd and verify that tests now PASS (Green Phase).
    Requires a valid HMAC-signed prior Red Receipt bound to HEAD (or ancestor commit with intact
    test_tree_hash in milestone-scoped mode), TTL, and normalized command.
    Enforces LocatorRetryCircuitBreaker (2 consecutive strikes -> CIRCUIT_BREAKER_OPEN)
    and executes tests inside a pluggable SandboxBackend (WorktreeSandbox default).
    """
    if not test_cmd or not test_cmd.strip():
        return {
            "status": "ERROR",
            "passed": False,
            "error": "Missing test command. Provide a non-empty test command via --test-cmd.",
        }

    working_dir = cwd or _REPO_ROOT
    if receipt_path and receipt_path != DEFAULT_RECEIPT_PATH:
        target_receipt = receipt_path
    elif milestone_id:
        slugged_cand = resolve_red_receipt_path(working_dir, milestone_id=milestone_id, plan_slug=plan_slug)
        legacy_cand = resolve_red_receipt_path(working_dir, milestone_id=milestone_id)
        target_receipt = slugged_cand if (plan_slug and os.path.exists(slugged_cand)) else legacy_cand
    else:
        target_receipt = receipt_path or DEFAULT_RECEIPT_PATH

    from tools.orchestration import solo_contracts as evidence

    policy_path = evidence.certificate_policy_path(working_dir, milestone_id)
    if policy_path:
        try:
            declared = evidence.read_certificate_policy(policy_path, working_dir)
            if "plan_digest" in declared:
                target_receipt, _ = _strict_archive_paths(working_dir, milestone_id, declared, "red")
                target_receipt = str(target_receipt)
        except (OSError, ValueError, KeyError, TypeError) as err:
            return {"status":"INVALID_CERTIFICATE_POLICY","passed":False,"error":str(err)}
    # Verify prior Red Receipt existence
    if not os.path.exists(target_receipt):
        return {
            "status": "MISSING_RED_RECEIPT",
            "passed": False,
            "test_cmd": test_cmd,
            "error": f"Cannot certify Green Phase without a prior Red Receipt at '{target_receipt}'. Run --red first!",
        }

    try:
        with open(target_receipt, "r", encoding="utf-8") as receipt_fh:
            red_data = json.load(receipt_fh)
        if not isinstance(red_data, dict) or red_data.get("status") != "CERTIFIED_RED":
            return {
                "status": "INVALID_RED_RECEIPT",
                "passed": False,
                "error": f"Prior receipt does not have 'CERTIFIED_RED' status: found {red_data.get('status') if isinstance(red_data, dict) else type(red_data).__name__}",
            }
    except Exception as e:
        return {
            "status": "CORRUPT_RED_RECEIPT",
            "passed": False,
            "error": f"Failed to read Red Receipt: {e}",
        }

    if red_data.get("format_version") == 3:
        return _certify_witnessed_green(working_dir, test_cmd, red_data, target_receipt, milestone_id,
                                        sandbox_mode, sandbox, shard_count)

    # P0.2 Cryptographic Integrity Check: Verify HMAC-SHA256 before trusting any receipt field
    if not _verify_red_receipt_hmac(red_data):
        return {
            "status": "TAMPERED_RED_RECEIPT",
            "passed": False,
            "test_cmd": test_cmd,
            "error": "Red Receipt HMAC-SHA256 verification failed: receipt was modified or unsigned. Re-run --red.",
        }

    # Mandatory valid ISO-8601 certified_at & TTL check (fail-closed)
    cert_at_str = red_data.get("certified_at")
    if not isinstance(cert_at_str, str) or not cert_at_str.strip():
        return {
            "status": "INVALID_RED_RECEIPT",
            "passed": False,
            "test_cmd": test_cmd,
            "error": "Red Receipt missing mandatory ISO-8601 'certified_at' timestamp.",
        }
    try:
        cert_at = datetime.fromisoformat(cert_at_str.replace("Z", "+00:00"))
        if cert_at.tzinfo is None:
            cert_at = cert_at.replace(tzinfo=timezone.utc)
    except ValueError as exc:
        return {
            "status": "INVALID_RED_RECEIPT",
            "passed": False,
            "test_cmd": test_cmd,
            "error": f"Red Receipt has malformed ISO-8601 'certified_at' timestamp: {exc}",
        }

    ttl_seconds = red_data.get("ttl_seconds", 900)
    if not isinstance(ttl_seconds, (int, float)) or ttl_seconds <= 0:
        return {
            "status": "INVALID_RED_RECEIPT",
            "passed": False,
            "test_cmd": test_cmd,
            "error": f"Red Receipt has invalid ttl_seconds: {ttl_seconds!r}",
        }

    age_sec = (datetime.now(timezone.utc) - cert_at).total_seconds()
    if age_sec > ttl_seconds or age_sec < -60:
        return {
            "status": "EXPIRED_RED_RECEIPT",
            "passed": False,
            "test_cmd": test_cmd,
            "error": f"Red Receipt expired ({int(age_sec)}s old > {int(ttl_seconds)}s TTL). Re-run Red phase to verify fresh failure.",
        }

    # Commit binding check (supports ancestor commit progression when test_tree_hash is intact in milestone mode)
    red_commit = red_data.get("commit_hash")
    current_head = _resolve_git_head(working_dir)
    commit_progressed = False
    can_progress_commit = (
        allow_commit_progression
        if allow_commit_progression is not None
        else bool(milestone_id or red_data.get("milestone_id"))
    )
    if not isinstance(red_commit, str) or not red_commit.strip():
        return {
            "status": "COMMIT_MISMATCH_REJECTED",
            "passed": False,
            "test_cmd": test_cmd,
            "error": f"Commit Mismatch: Red receipt is bound to commit '{red_commit}', but current HEAD is '{current_head}'.",
        }
    if red_commit != current_head:
        expected_hash_for_prog = red_data.get("test_tree_hash", "")
        recorded_for_prog = red_data.get("test_files") or {}
        if can_progress_commit and expected_hash_for_prog and _is_git_ancestor(red_commit, current_head, working_dir):
            prog_snap = compute_test_files_snapshot(
                test_cmd=test_cmd,
                working_dir=working_dir,
                files_override=list(recorded_for_prog.keys()),
            )
            if prog_snap.get("tree_hash") == expected_hash_for_prog:
                commit_progressed = True
            else:
                return {
                    "status": "TEST_TAMPERING_DETECTED",
                    "passed": False,
                    "test_cmd": test_cmd,
                    "error": "Tampering Violation: Test tree hash changed across commit progression.",
                }
        else:
            return {
                "status": "COMMIT_MISMATCH_REJECTED",
                "passed": False,
                "test_cmd": test_cmd,
                "error": f"Commit Mismatch: Red receipt is bound to commit '{red_commit}', but current HEAD is '{current_head}'.",
            }

    # Strict normalized command matching (no blanket inline exemption)
    norm_green = normalize_test_command(test_cmd)
    norm_red = red_data.get("normalized_cmd") or normalize_test_command(red_data.get("test_cmd", ""))
    if not norm_red or norm_green != norm_red:
        return {
            "status": "COMMAND_MISMATCH_REJECTED",
            "passed": False,
            "test_cmd": test_cmd,
            "error": f"Command Mismatch: Green command '{test_cmd}' does not match certified Red command '{red_data.get('test_cmd', '')}'.",
        }

    # Milestone 2 Anti-Tamper Check: Verify test files were NOT altered by Blue Team
    expected_tree_hash = red_data.get("test_tree_hash", "")
    recorded_files = red_data.get("test_files") or {}
    if expected_tree_hash:
        current_snapshot = compute_test_files_snapshot(
            test_cmd=test_cmd,
            working_dir=working_dir,
            files_override=list(recorded_files.keys()),
        )
        if current_snapshot.get("tree_hash") != expected_tree_hash:
            tampered_files: List[str] = []
            for f_rel, exp_h in recorded_files.items():
                curr_h = current_snapshot.get("files", {}).get(f_rel)
                if curr_h is None or curr_h != exp_h:
                    tampered_files.append(f_rel)
            for f_rel in current_snapshot.get("files", {}):
                if f_rel not in recorded_files and f_rel not in tampered_files:
                    tampered_files.append(f_rel)

            record_solo_swarm_event(
                event_type="TEST_TAMPERING_DETECTED",
                actor="green-sentinel",
                payload={
                    "test_cmd": test_cmd,
                    "tampered_files": tampered_files,
                    "expected_tree_hash": expected_tree_hash,
                    "current_tree_hash": current_snapshot.get("tree_hash"),
                },
                stream_path=event_stream_path,
                repo_root=working_dir,
            )

            return {
                "status": "TEST_TAMPERING_DETECTED",
                "passed": False,
                "test_cmd": test_cmd,
                "error": f"Tampering Violation: {len(tampered_files)} test file(s) modified or deleted after Red Phase certification. Blue Team is strictly forbidden from modifying Red tests.",
                "tampered_files": tampered_files,
                "expected_tree_hash": expected_tree_hash,
                "current_tree_hash": current_snapshot.get("tree_hash"),
            }

    # P0.2 Circuit Breaker Guardrail: Halt after 2 consecutive strikes on the same target
    breaker = circuit_breaker or LocatorRetryCircuitBreaker(
        max_failures=2,
        state_file=os.path.join(os.path.dirname(os.path.abspath(target_receipt)), ".solo_breaker_state.json"),
    )
    breaker_target = target_id or norm_green
    if breaker.is_tripped(breaker_target):
        cb_state = breaker.evaluate_retry_guard(breaker_target)
        return {
            "status": "CIRCUIT_BREAKER_OPEN",
            "passed": False,
            "test_cmd": test_cmd,
            "circuit_breaker": cb_state,
            "error": (
                f"Circuit Breaker OPEN for '{breaker_target}' after {cb_state['failure_count']} "
                f"consecutive failures. Blind retries halted; escalate or reset breaker."
            ),
        }

    adapter = resolve_test_adapter(test_cmd, runner_override=runner)

    # P0.3 Pluggable Ephemeral Sandbox execution (WorktreeSandbox default; opt-in Docker; opt-out Host)
    try:
        sbx_backend = sandbox if sandbox is not None else create_sandbox_backend(sandbox_mode)
    except ValueError as exc:
        return {
            "status": "ERROR",
            "passed": False,
            "test_cmd": test_cmd,
            "error": str(exc),
        }

    use_isolated_sandbox = sbx_backend.name != "host"
    sandbox_dir = sbx_backend.prepare(working_dir, list(recorded_files.keys())) if use_isolated_sandbox else working_dir
    sandbox_info = {
        "backend": sbx_backend.name,
        "isolated": use_isolated_sandbox,
        "isolated_root": sandbox_dir,
    }

    def _exec_cmd(cmd_str: str) -> Tuple[int, str]:
        if use_isolated_sandbox:
            return sbx_backend.execute(cmd_str, sandbox_dir, timeout=120.0)
        return adapter.execute(cmd_str, cwd=working_dir)

    host_shard_tmp: Optional[str] = None
    try:
        # Actor Swarm Matrix Sharding execution if shard_count > 1
        raw_words = split_cmd_portable(test_cmd)
        test_files = [w for w in raw_words if w.startswith("tests/") or w.endswith(".py") or w.endswith(".ts") or w.endswith(".groovy")]
        if shard_count > 1 and len(test_files) > 1:
            shards = shard_test_execution(test_files, num_shards=shard_count, target_dir=working_dir)
            test_file_set = set(test_files)
            prefix_words = [w for w in raw_words if w not in test_file_set]
            if not prefix_words:
                prefix_words = [sys.executable, "-m", "pytest"]
            if use_isolated_sandbox:
                shard_tmp_root = _resolve_shard_tmp_root(sandbox_dir)
            else:
                host_shard_tmp = tempfile.mkdtemp(prefix="synapse_shard_")
                shard_tmp_root = host_shard_tmp
            start_time = datetime.now(timezone.utc)
            shard_results = []
            with ThreadPoolExecutor(max_workers=min(len(shards), shard_count)) as executor:
                def _run_shard(shard: Dict[str, Any]) -> Tuple[int, str, List[str]]:
                    shard_idx = int(shard["shard_index"])
                    os.makedirs(os.path.join(shard_tmp_root, f"shard_{shard_idx}"), exist_ok=True)
                    cmd_parts = _build_shard_command_args(
                        prefix_words,
                        shard["tests"],
                        adapter_name=adapter.name,
                        shard_index=shard_idx,
                        shard_tmp_root=shard_tmp_root,
                    )
                    s_cmd = _format_shard_command(cmd_parts)
                    s_code, s_out = _exec_cmd(s_cmd)
                    return s_code, s_out, shard["tests"]

                futures = [executor.submit(_run_shard, s) for s in shards if s["tests"]]
                for fut in futures:
                    s_code, s_out, s_tests = fut.result()
                    shard_results.append({"exit_code": s_code, "tests": s_tests, "output": s_out})

            duration_sec = (datetime.now(timezone.utc) - start_time).total_seconds()
            failed_shards = [sr for sr in shard_results if sr["exit_code"] != 0]
            if failed_shards:
                shard_excerpt, shard_comp = compress_solo_log_history(
                    str(failed_shards[0]["output"]), keep_last=2, max_excerpt_lines=20
                )
                triage = _build_green_failure_triage(adapter.name, test_cmd, shard_excerpt)
                breaker.record_failure(breaker_target, error_message=f"{len(failed_shards)}/{len(shards)} shards failed")
                return {
                    "status": "GREEN_FAILED",
                    "passed": False,
                    "test_cmd": test_cmd,
                    "sharded": True,
                    "shards_count": len(shards),
                    "exit_code": 1,
                    "circuit_breaker": breaker.evaluate_retry_guard(breaker_target),
                    "sandbox": sandbox_info,
                    "error": f"{len(failed_shards)}/{len(shards)} shards failed in parallel execution.",
                    "duration_sec": duration_sec,
                    "error_fingerprint": triage["error_fingerprint"],
                    "triage_diagnostics": triage,
                    "failure_excerpt": shard_excerpt,
                    "log_compression": shard_comp,
                }
            exit_code = 0
        else:
            # Standard sequential execution inside sandbox
            start_time = datetime.now(timezone.utc)
            exit_code, output = _exec_cmd(test_cmd)
            duration_sec = (datetime.now(timezone.utc) - start_time).total_seconds()

            if exit_code != 0:
                green_excerpt, green_comp = compress_solo_log_history(
                    output, keep_last=2, max_excerpt_lines=20
                )
                triage = _build_green_failure_triage(adapter.name, test_cmd, green_excerpt)
                breaker.record_failure(breaker_target, error_message=f"Green command exited with {exit_code}")
                return {
                    "status": "GREEN_FAILED",
                    "passed": False,
                    "test_cmd": test_cmd,
                    "exit_code": exit_code,
                    "circuit_breaker": breaker.evaluate_retry_guard(breaker_target),
                    "sandbox": sandbox_info,
                    "error": "Tests are still failing. Blue implementer must fix logic until exit code is 0.",
                    "duration_sec": duration_sec,
                    "error_fingerprint": triage["error_fingerprint"],
                    "triage_diagnostics": triage,
                    "failure_excerpt": green_excerpt,
                    "log_compression": green_comp,
                }
    finally:
        if host_shard_tmp and os.path.exists(host_shard_tmp):
            shutil.rmtree(host_shard_tmp, ignore_errors=True)
        if use_isolated_sandbox:
            sbx_backend.cleanup(sandbox_dir)

    # Reset circuit breaker consecutive failure counter on pass
    breaker.record_success(breaker_target)

    # M5C: Ingest structured JUnit artifact produced by this Green run without launching a second runner
    _, qa_obs_info = ingest_solo_observation(
        working_dir,
        milestone=milestone_id or "",
        phase="green",
        receipt_digest=str(red_data.get("receipt_hmac") or ""),
        test_cmd=test_cmd,
        junit_xml_path=junit_xml_path,
        engine="playwright" if adapter.name == "playwright" else "pytest",
        exit_code=0,
        revision=current_head,
    )

    # Subagent Skill: event-stream-qa-orchestrator (cryptographic hash-chaining)
    record_solo_swarm_event(
        event_type="GREEN_CERTIFIED",
        actor="blue-team",
        payload={
            "test_cmd": test_cmd,
            "exit_code": 0,
            "duration_sec": duration_sec,
            "sandbox_backend": sbx_backend.name,
        },
        stream_path=event_stream_path,
        repo_root=working_dir,
    )

    # Subagent Skill: qa-memory-os (QAInstinctVault observation)
    record_instinct_observation(
        tool_name=adapter.name,
        error_signature=red_data.get("failure_sha256", "clean")[:16],
        resolution=f"Certified passing logic for: {test_cmd}",
        repo_root=working_dir,
    )

    return {
        "status": "CERTIFIED_GREEN",
        "passed": True,
        "test_cmd": test_cmd,
        "exit_code": 0,
        "duration_sec": duration_sec,
        "sharded": shard_count > 1 and len(test_files) > 1,
        "red_certified_at": red_data.get("certified_at"),
        "commit_progressed": commit_progressed,
        "circuit_breaker": breaker.evaluate_retry_guard(breaker_target),
        "sandbox": sandbox_info,
        "qa_observation": qa_obs_info,
        "message": f"✅ Green Phase Certified ({sbx_backend.name} sandbox): All tests pass with zero exceptions.",
    }
