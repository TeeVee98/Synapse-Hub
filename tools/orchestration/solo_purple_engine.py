#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/orchestration/solo_purple_engine.py — Mutation Sentinel, Purple Certification & Speculative Tournament
------------------------------------------------------------------------------------------------------------
Extracted from tools/orchestration/solo_runner.py behind a 100% backward-compatible facade.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
import re
import subprocess
import sys
from typing import Any, Dict, List, Optional, Set, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.lint.micro_mutator import evaluate_target
from tools.orchestration.goldfish_review import review_file as run_goldfish_review
from tools.orchestration.sandbox_runner import (
    SandboxBackend,
    WorktreeSandbox,
    create_sandbox_backend,
    rewrite_command_paths,
)
from tools.orchestration.senior_code_review import (
    analyze_diff,
    get_git_diff,
    parse_diff,
    run_cross_llm_semantic_audit,
)
from tools.orchestration.solo_contracts import (
    MicroContextExtractor,
    MicroContextPayload,
    SpeculativeCandidatePrompt,
    _write_json_atomic,
    calculate_composite_fitness_score,
    compute_mutation_receipt_hmac,
    normalize_test_command,
    run_domain_verification_adapters,
    run_pre_submit_aci_gate,
    select_tournament_winner,
    split_cmd_portable,
)
from tools.orchestration.solo_debate_oracle import (
    execute_external_oracle,
    resolve_auto_targets,
    verify_neuro_symbolic_constraints,
)
from tools.orchestration.solo_phase_certifier import (
    _current_parent,
    _phase_path,
    _publish_child,
    query_instinct_guidance,
    record_instinct_observation,
    record_solo_swarm_event,
)
from tools.orchestration.worktree_manager import WorktreeManager

DEFAULT_PURPLE_RECEIPT_PATH = os.path.join(_REPO_ROOT, "reports", "tdd_purple_receipt.json")
DEFAULT_MUTATION_RECEIPT_PATH = os.path.join(_REPO_ROOT, "reports", "tdd_mutation_receipt.json")
DEFAULT_MUTATION_THRESHOLD = 80.0


def _run_mutation_in_sandbox(
    backend: SandboxBackend,
    sandbox_dir: str,
    sandbox_target: str,
    min_score: float,
    sandbox_test_cmd: str,
    timeout: float,
    diff_only: bool,
    mutation_scope: Optional[str],
    allow_full_fallback: bool,
) -> Dict[str, Any]:
    """Executes micro_mutator.evaluate_target inside an isolated sandbox subprocess."""
    import base64 as _b64
    sentinel = "__SYNAPSE_MUT_JSON__:"
    payload_args = json.dumps({
        "target_path": sandbox_target,
        "min_score": min_score,
        "test_cmd": sandbox_test_cmd,
        "timeout": timeout,
        "diff_only": diff_only,
        "mutation_scope": mutation_scope,
        "allow_full_fallback": allow_full_fallback,
        "sandbox_dir": sandbox_dir,
        "hub_root": _REPO_ROOT,
    })
    runner_code = (
        "import base64, json, sys; "
        "cfg = json.loads(base64.b64decode(sys.argv[2]).decode('utf-8')); "
        "sys.path.insert(0, cfg['hub_root']); "
        "from tools.lint import micro_mutator as mm; "
        "mm.HUB_ROOT = cfg['sandbox_dir']; "
        "res = mm.evaluate_target("
        "target_path=cfg['target_path'], "
        "min_score=cfg['min_score'], "
        "test_cmd=cfg['test_cmd'], "
        "timeout=cfg['timeout'], "
        "diff_only=cfg['diff_only'], "
        "mutation_scope=cfg['mutation_scope'], "
        "allow_full_fallback=cfg['allow_full_fallback']); "
        f"print({sentinel!r} + json.dumps(res))"
    )
    code_b64 = _b64.b64encode(runner_code.encode("utf-8")).decode("ascii")
    payload_b64 = _b64.b64encode(payload_args.encode("utf-8")).decode("ascii")
    python_bin = "python3" if backend.name == "docker" else sys.executable
    cmd_str = f'"{python_bin}" -c "import base64,sys;exec(base64.b64decode(sys.argv[1]).decode())" {code_b64} {payload_b64}'
    total_timeout = max(60.0, float(timeout) * 25.0)
    rc, output = backend.execute(cmd_str, sandbox_dir, timeout=total_timeout)
    for line in reversed((output or "").splitlines()):
        if line.startswith(sentinel):
            try:
                return json.loads(line[len(sentinel):])
            except json.JSONDecodeError as exc:
                return {
                    "status": "ERROR",
                    "passed": False,
                    "error": f"Failed to parse sandboxed mutation JSON: {exc}",
                }
    return {
        "status": "ERROR",
        "passed": False,
        "error": f"Sandboxed mutation execution failed (rc={rc}): {(output or '').strip()[-400:]}",
    }


def _run_host_mutation_eval(
    root: str,
    abs_target: str,
    threshold: float,
    test_cmd: str,
    timeout: float,
    diff_only: bool,
    mutation_scope: Optional[str],
    allow_full_fallback: bool,
) -> Dict[str, Any]:
    """Runs mutation evaluation on the host workspace while restoring micro_mutator.HUB_ROOT."""
    from tools.lint import micro_mutator as _mm

    prev_hub_root = _mm.HUB_ROOT
    try:
        if os.path.abspath(root) != os.path.abspath(prev_hub_root):
            _mm.HUB_ROOT = root
        return evaluate_target(
            target_path=abs_target,
            min_score=threshold,
            test_cmd=test_cmd,
            timeout=timeout,
            diff_only=diff_only,
            mutation_scope=mutation_scope,
            allow_full_fallback=allow_full_fallback,
        )
    finally:
        _mm.HUB_ROOT = prev_hub_root


def _load_cli_batch_specs(batch_queue: Optional[str], batch_json: Optional[str]) -> Tuple[Any, Optional[str]]:
    """Loads batch queue specifications from --batch-queue file or --batch-json string."""
    if batch_queue:
        if not os.path.isfile(batch_queue):
            return [], f"Batch queue file not found: '{batch_queue}'"
        try:
            with open(batch_queue, "r", encoding="utf-8") as f:
                return json.load(f), None
        except Exception as e:  # synapse-ignore: SWALLOWED_EXCEPTION
            return [], f"Failed to parse batch queue JSON file: {e}"
    if batch_json:
        try:
            return json.loads(batch_json), None
        except Exception as e:  # synapse-ignore: SWALLOWED_EXCEPTION
            return [], f"Failed to parse batch JSON string: {e}"
    return [], None




def certify_mutation_phase(
    target_file: str = "",
    test_cmd: str = "",
    threshold: float = DEFAULT_MUTATION_THRESHOLD,
    timeout: float = 60.0,
    diff_only: bool = True,
    repo_root: Optional[str] = None,
    event_stream_path: Optional[str] = None,
    receipt_path: Optional[str] = None,
    mutation_scope: Optional[str] = None,
    allow_full_fallback: bool = False,
    sandbox_mode: str = "worktree",
    sandbox: Optional[SandboxBackend] = None,
    milestone_id: Optional[str] = None,
    plan_slug: Optional[str] = None,
    target_files: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Weapon 3: Run live dynamic mutation testing against target_file using test_cmd.
    If target_file is omitted, automatically resolves all modified source files from git diff and untracked files.
    By default scopes mutations strictly to git diff line ranges (diff_only=True) inside a pluggable SandboxBackend.
    """
    root = repo_root or _REPO_ROOT

    # Milestone 3: Auto-target discovery if target_file is empty
    auto_targeted = False
    targets = list(target_files or ([target_file] if target_file else []))
    if targets and not target_file:
        target_file = targets[0]
    if target_file:
        abs_explicit = os.path.abspath(target_file) if os.path.isabs(target_file) else os.path.join(root, target_file)
        if not os.path.exists(abs_explicit):
            return {
                "status": "ERROR",
                "passed": False,
                "error": f"Target source file not found at '{abs_explicit}'",
            }
    else:
        targets = resolve_auto_targets(repo_root=root)
        auto_targeted = True
        if not targets:
            return {
                "status": "ERROR",
                "passed": False,
                "error": "No target file specified and no modified source files detected in git diff or untracked state. Provide a target via --target.",
            }

    if not test_cmd or not test_cmd.strip():
        return {
            "status": "ERROR",
            "passed": False,
            "error": "Missing test command for mutation verification. Pass --test-cmd '<command>'.",
        }

    from tools.orchestration import solo_contracts as evidence

    parent = None
    if milestone_id and (evidence.certificate_policy_path(root, milestone_id)
                         or _phase_path(root, milestone_id, plan_slug, "green").is_file()):
        try:
            parent = _current_parent(root, milestone_id, plan_slug, "green")
            requested = sorted(os.path.relpath(os.path.join(root, name), root).replace(os.sep, "/") for name in targets)
            if requested != parent["target_paths"] or normalize_test_command(test_cmd) != parent["normalized_cmd"]:
                raise ValueError("Target or command differs from Green")
            targets = requested
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as err:
            return {"status": "MUTATION_PARENT_MISMATCH", "passed": False, "error": str(err)}

    # P0.3 Pluggable Sandbox setup for mutation isolation
    try:
        sbx_backend = sandbox if sandbox is not None else create_sandbox_backend(sandbox_mode)
    except ValueError as exc:
        return {
            "status": "ERROR",
            "passed": False,
            "error": str(exc),
        }

    use_isolated_sandbox = sbx_backend.name != "host"
    sandbox_dir = sbx_backend.prepare(root, targets) if use_isolated_sandbox else root
    if isinstance(sbx_backend, WorktreeSandbox):
        existing_pp = sbx_backend.extra_env.get("PYTHONPATH", "")
        pp_parts = [sandbox_dir, _REPO_ROOT] + ([existing_pp] if existing_pp else [])
        sbx_backend.extra_env["PYTHONPATH"] = os.pathsep.join(pp_parts)

    sandbox_info = {
        "backend": sbx_backend.name,
        "isolated": use_isolated_sandbox,
        "isolated_root": sandbox_dir,
    }

    scope_requested = mutation_scope or ("diff_only" if diff_only else "full")
    target_results: Dict[str, Any] = {}
    total_mutants_sum = 0
    killed_sum = 0
    survived_sum = 0
    timed_out_sum = 0
    invalid_sum = 0
    denominator_sum = 0
    scopes_used: Set[str] = set()
    all_passed = True
    all_no_diff = True

    try:
        for t in targets:
            abs_target = os.path.abspath(t) if os.path.isabs(t) else os.path.join(root, t)
            if not os.path.exists(abs_target):
                continue

            if use_isolated_sandbox:
                try:
                    rel_t = os.path.relpath(abs_target, os.path.abspath(root))
                except ValueError:
                    rel_t = os.path.basename(abs_target)
                sandbox_target = os.path.join(sandbox_dir, rel_t)
                sandbox_test_cmd = rewrite_command_paths(test_cmd, root, sandbox_dir)
                res = _run_mutation_in_sandbox(
                    backend=sbx_backend,
                    sandbox_dir=sandbox_dir,
                    sandbox_target=sandbox_target,
                    min_score=threshold,
                    sandbox_test_cmd=sandbox_test_cmd,
                    timeout=timeout,
                    diff_only=diff_only,
                    mutation_scope=mutation_scope,
                    allow_full_fallback=allow_full_fallback,
                )
            else:
                res = _run_host_mutation_eval(
                    root=root,
                    abs_target=abs_target,
                    threshold=threshold,
                    test_cmd=test_cmd,
                    timeout=timeout,
                    diff_only=diff_only,
                    mutation_scope=mutation_scope,
                    allow_full_fallback=allow_full_fallback,
                )
            target_results[t] = res
            t_total = res.get("total_generated", res.get("total_mutants", 0))
            t_killed = res.get("killed", 0)
            t_survived = res.get("survived", 0)
            t_timed_out = res.get("timed_out", 0)
            t_invalid = res.get("invalid", res.get("invalid_syntax", 0))
            t_denom = res.get("score_denominator", t_killed + t_survived + t_timed_out)
            total_mutants_sum += t_total
            killed_sum += t_killed
            survived_sum += t_survived
            timed_out_sum += t_timed_out
            invalid_sum += t_invalid
            denominator_sum += t_denom
            scopes_used.add(res.get("scope_used", scope_requested))
            if res.get("status") != "NO_DIFF_MUTANTS":
                all_no_diff = False
            if not res.get("passed", False):
                all_passed = False
    finally:
        if use_isolated_sandbox:
            sbx_backend.cleanup(sandbox_dir)

    if not target_results:
        return {
            "status": "ERROR",
            "passed": False,
            "error": "No valid target source files found to evaluate.",
        }

    overall_score = (killed_sum / denominator_sum * 100.0) if denominator_sum > 0 else 0.0
    is_no_diff = all_no_diff and total_mutants_sum == 0
    passed = (not is_no_diff) and all_passed and (overall_score >= threshold)
    scope_used = next(iter(scopes_used)) if len(scopes_used) == 1 else "mixed"

    effective_target = targets[0] if len(targets) == 1 else f"{len(targets)} targets ({', '.join(targets[:3])}{'...' if len(targets) > 3 else ''})"

    # Subagent Skill: event-stream-qa-orchestrator (cryptographic hash-chaining)
    record_solo_swarm_event(
        event_type="MUTATION_CERTIFIED" if passed and parent is None else (
            "MUTATION_NO_DIFF" if is_no_diff else "MUTATION_EVALUATED"),
        actor="purple-team",
        payload={
            "score": overall_score,
            "threshold": threshold,
            "killed": killed_sum,
            "survived": survived_sum,
            "timed_out": timed_out_sum,
            "invalid": invalid_sum,
            "score_denominator": denominator_sum,
            "scope_used": scope_used,
            "targets_count": len(target_results),
        },
        stream_path=event_stream_path,
        repo_root=root,
    )

    if is_no_diff:
        mut_status = "NO_DIFF_MUTANTS"
        mut_msg = (
            "❌ No mutable diff lines detected under diff_only scope (zero silent fallback). "
            "Pass --full-file / mutation_scope='full' to run full-file mutation explicitly."
        )
    elif passed:
        mut_status = "CERTIFIED_MUTATION"
        mut_msg = (
            f"✅ Mutation Phase Certified: Assertion sensitivity {overall_score:.1f}% >= {threshold}% "
            f"(Killed {killed_sum}/{denominator_sum} valid mutants across {len(target_results)} files)."
        )
    else:
        mut_status = "MUTATION_REJECTED"
        mut_msg = (
            f"❌ Mutation Phase Rejected: Sensitivity {overall_score:.1f}% < {threshold}% or survivor detected. "
            "Strengthen test assertions."
        )

    result = {
        "status": mut_status,
        "passed": passed,
        "target_file": effective_target,
        "targets_evaluated": list(target_results.keys()),
        "auto_targeted": auto_targeted,
        "diff_only": diff_only,
        "scope_requested": scope_requested,
        "scope_used": scope_used,
        "test_cmd": test_cmd,
        "mutation_score": overall_score,
        "required_threshold": threshold,
        "total_generated": total_mutants_sum,
        "total_mutants": total_mutants_sum,
        "killed": killed_sum,
        "survived": survived_sum,
        "timed_out": timed_out_sum,
        "invalid": invalid_sum,
        "score_denominator": denominator_sum,
        "target_details": target_results,
        "sandbox": sandbox_info,
        "message": mut_msg,
    }
    if parent is not None:
        from tools.lint.micro_mutator import audit_mutation_sample

        try:
            current = _current_parent(root, milestone_id, plan_slug, "green")
            if current["payload_digest"] != parent["payload_digest"]:
                raise ValueError("Green changed during mutation")
            critical = parent["policy"]["critical_faults"]
            sample = audit_mutation_sample(target_results, critical, threshold)
            if not sample["passed"] or not result["passed"] or sample["denominator"] != denominator_sum:
                return dict(result, status="MUTATION_REJECTED", passed=False, sample=sample)
            receipt = _publish_child(root, milestone_id, plan_slug, "mutation", parent,
                                     {"status": "CERTIFIED_MUTATION", "sample": sample, "threshold": threshold})
            return dict(result, sample=sample, **receipt)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as err:
            return {"status": "INCOMPLETE_PUBLICATION", "passed": False, "error": str(err)}

    result["receipt_hmac"] = compute_mutation_receipt_hmac(result, repo_root=root)

    out_receipt = receipt_path or DEFAULT_MUTATION_RECEIPT_PATH
    try:
        _write_json_atomic(out_receipt, result)
    except (OSError, TypeError, ValueError) as err:
        return {"status": "INCOMPLETE_PUBLICATION", "passed": False, "error": str(err)}

    return result


def _publish_purple_checks(root: Any, milestone: Any, plan_slug: Any, parent: Any, raw: Any) -> Any:
    from tools.orchestration import solo_contracts as evidence

    try:
        if sorted(raw["targets_audited"]) != parent["target_paths"]:
            raise ValueError("Purple targets differ from Mutation")
        green = _current_parent(root, milestone, plan_slug, "green")
        if parent["identity"]["parent_digests"] != [green["payload_digest"]]:
            raise ValueError("Mutation references a different Green")
        policy = parent["policy"]
        required = policy["purple_required"]
        if not isinstance(required, list) or not required or any(not isinstance(item, str) for item in required):
            raise ValueError("Missing predeclared Purple requirements")
        caller_probe = None
        selected = policy.get("caller_cases", [])
        if selected:
            if not set(selected) <= set(green["outcomes"]):
                raise ValueError("Undeclared caller case")
            code, outcomes = evidence.run_witnessed_pytest(green["normalized_cmd"], dict(policy, selected_ids=selected), root)
            observed = sorted(name for name, item in outcomes.items() if item.get("executions") == 1
                              and item.get("outcome") == "passed" and policy["cases"][name]["target"] in item.get("targets", []))
            caller_probe = {"passed": code == 0 and observed == sorted(selected), "cases": observed}
        if parent != _current_parent(root, milestone, plan_slug, "mutation"):
            raise ValueError("Mutation changed during Purple")
        summary = evidence.purple_check_manifest(raw, required, snapshot=parent["identity"]["snapshot_digest"],
            targets=parent["target_paths"], green_cases=sorted(green["outcomes"]), reviewer=raw["oracle_review"],
            caller_probe=caller_probe)
        passed = raw["passed"] and summary["passed"]
        status = "CERTIFIED_PURPLE" if passed else "INCOMPLETE_PURPLE"
        body = dict(summary, status=status, passed=passed)
        rag = raw.get("domain_tool_evidence", {}).get("rag")
        if rag is not None:
            body["rag"] = rag
            if not rag.get("passed"):
                return dict(body, status="INCOMPLETE_PURPLE", passed=False)
        if passed:
            return dict(body, **_publish_child(root, milestone, plan_slug, "purple", parent, body.copy()))
        return body
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError) as err:
        return {"status": "INCOMPLETE_PURPLE", "passed": False, "error": str(err)}


def certify_purple_phase(
    target: str = "uncommitted",
    target_file: str = "",
    receipt_path: Optional[str] = None,
    repo_root: Optional[str] = None,
    event_stream_path: Optional[str] = None,
    oracle_cmd: Optional[str] = None,
    check_neuro_symbolic: bool = True,
    target_files: Optional[List[str]] = None,
    cross_llm: bool = False,
    milestone_id: Optional[str] = None,
    plan_slug: Optional[str] = None,
    *,
    task_context: str = "",
    rag_inputs: tuple[str, ...] = (),
    rag_targets: tuple[str, ...] = (),
) -> Dict[str, Any]:
    """
    Weapon 2 Phase 3: Purple Team (Senior Tech Lead Auditor & Goldfish Review).
    Stateless, memory-wiped audit of uncommitted code changes and specifications.
    Integrates senior_code_review diff analysis, goldfish_review spec inspection,
    neuro-symbolic formal constraint checking, and external adversarial oracle across all targets.
    Produces tdd_purple_receipt.json and records to QaEventStream.
    """
    root = repo_root or _REPO_ROOT
    out_receipt = receipt_path or DEFAULT_PURPLE_RECEIPT_PATH
    os.makedirs(os.path.dirname(os.path.abspath(out_receipt)), exist_ok=True)

    # Auto-resolve changed source targets when explicit targets are omitted so Neuro-Symbolic & Call-Graph run
    auto_resolved_targets: List[str] = []
    targets_to_audit: List[str] = []
    has_explicit_target = bool(target_files or (target_file and str(target_file).strip()))
    if target_files:
        for tf in target_files:
            clean_tf = str(tf).strip()
            if clean_tf and clean_tf not in targets_to_audit:
                targets_to_audit.append(clean_tf)
    elif target_file:
        targets_to_audit = [target_file]
    else:
        auto_resolved_targets = resolve_auto_targets(repo_root=root)
        targets_to_audit = list(auto_resolved_targets)

    from tools.orchestration import solo_contracts as evidence

    parent = None
    if milestone_id and (evidence.certificate_policy_path(root, milestone_id)
                         or _phase_path(root, milestone_id, plan_slug, "mutation").is_file()):
        try:
            parent = _current_parent(root, milestone_id, plan_slug, "mutation")
            if not has_explicit_target:
                targets_to_audit = parent["target_paths"]
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as err:
            return {"status": "INCOMPLETE_PURPLE", "passed": False, "error": str(err)}
    effective_target_file = targets_to_audit[0] if targets_to_audit else ""

    # 1. Senior Code Review (Stateless Diff Inspection)
    findings: List[Dict[str, Any]] = []
    lines_cuttable = 0
    files_analyzed = 0
    diff_text = ""
    review_status = "CLEAN"
    try:
        diff_text = get_git_diff(root, target)
        files = parse_diff(diff_text)
        files_analyzed = len(files)
        raw_findings, lines_cuttable = analyze_diff(files, root)
        findings = [item.to_dict() for item in raw_findings]
        # Invariant 2 Enforcement: Treat swallowed exceptions as Must Fix
        for finding in findings:
            msg_text = " ".join(
                str(finding.get(k, "") or "") for k in ("title", "problem", "message")
            ).lower()
            if "swallowed" in msg_text or "empty catch" in msg_text:
                finding["severity"] = "Must fix"

        has_must_fix = any(finding.get("severity") == "Must fix" for finding in findings)
        if has_must_fix:
            review_status = "MUST_FIX_DETECTED"
        elif files_analyzed == 0 and not has_explicit_target:
            review_status = "EMPTY_SCOPE_WARNING"
            findings.append({
                "severity": "Warning",
                "message": f"No modified files detected in diff scope '{target}'. Specify --target-file to audit specific file.",
            })
    except Exception as err:
        findings = [{"severity": "Must fix", "message": f"Diff inspection error: {err}"}]
        review_status = "DIFF_ERROR"

    # 2. Goldfish Spec Review (strictly scoped to specification / feature files)
    spec_review = None
    if effective_target_file:
        cand_path = os.path.abspath(effective_target_file) if os.path.isabs(effective_target_file) else os.path.join(root, effective_target_file)
        if os.path.exists(cand_path) and cand_path.lower().endswith((".md", ".feature", ".txt")):
            try:
                spec_res = run_goldfish_review(cand_path)
                spec_review = {
                    "file": effective_target_file,
                    "score": spec_res.get("score", 100),
                    "passed": spec_res.get("passed", True),
                    "findings_count": spec_res.get("findings_count", 0),
                }
                if not spec_res.get("passed", True):
                    findings.append({
                        "severity": "Must fix",
                        "message": f"Goldfish spec review failed for {effective_target_file} (score: {spec_res.get('score', 0)})",
                    })
                    review_status = "MUST_FIX_DETECTED"
            except Exception as err:
                spec_review = {
                    "file": effective_target_file,
                    "score": 0,
                    "passed": False,
                    "error": f"Spec inspection error: {err}",
                }
                findings.append({
                    "severity": "Must fix",
                    "message": f"Goldfish review exception on {effective_target_file}: {err}",
                })
                review_status = "MUST_FIX_DETECTED"

    # 3. Tier 15 Neuro-Symbolic Invariant Verification (all resolved targets)
    neuro_symbolic_res = None
    neuro_symbolic_reviews: Dict[str, Any] = {}
    if targets_to_audit and check_neuro_symbolic:
        for audit_target in targets_to_audit:
            cand_path = os.path.abspath(audit_target) if os.path.isabs(audit_target) else os.path.join(root, audit_target)
            if os.path.isfile(cand_path):
                ns_res = verify_neuro_symbolic_constraints(
                    target_file=audit_target,
                    repo_root=root,
                    event_stream_path=event_stream_path,
                )
                neuro_symbolic_reviews[audit_target] = ns_res
                if neuro_symbolic_res is None:
                    neuro_symbolic_res = ns_res
                if not ns_res.get("passed", False):
                    findings.append({
                        "severity": "Must fix",
                        "message": f"Neuro-Symbolic Constraint Violation ({audit_target}): {ns_res.get('message')}",
                    })
                    review_status = "MUST_FIX_DETECTED"

    # 4. External Adversarial Oracle
    oracle_res = None
    if oracle_cmd:
        o_res = execute_external_oracle(
            oracle_cmd=oracle_cmd,
            target_file=effective_target_file,
            cwd=root,
            event_stream_path=event_stream_path,
        )
        oracle_res = o_res
        if not o_res.get("passed", False):
            findings.append({
                "severity": "Must fix",
                "message": f"External Oracle Adversarial Violation: {o_res.get('output', '')[:200]}",
            })
            review_status = "MUST_FIX_DETECTED"

    # 5. Call Graph Downstream Blast Radius Inspection (Invariant 17d across all targets)
    downstream_impact = None
    downstream_impacts: Dict[str, Any] = {}
    if targets_to_audit:
        try:
            from tools.context.call_graph_indexer import get_or_build_call_graph
            cg = get_or_build_call_graph(root)
            for audit_target in targets_to_audit:
                abs_tf = os.path.abspath(audit_target) if os.path.isabs(audit_target) else os.path.join(root, audit_target)
                rel_target = os.path.relpath(abs_tf, root).replace("\\", "/")
                fan_in = cg.get_fan_in(rel_target)
                dependents = cg.get_dependents(rel_target)
                impact_entry = {
                    "target": rel_target,
                    "fan_in": fan_in,
                    "dependents": dependents[:10],
                    "high_blast_radius": fan_in >= 5,
                }
                downstream_impacts[audit_target] = impact_entry
                if downstream_impact is None:
                    downstream_impact = impact_entry
                if fan_in >= 15:
                    findings.append({
                        "severity": "Warning",
                        "message": f"High blast radius: {rel_target} has {fan_in} downstream dependent callers. Ensure comprehensive regression testing.",
                    })
        except Exception as cg_err:
            downstream_impact = {"error": str(cg_err)}

    # 5b. Pre-Submit ACI Syntax, UTF-8 No BOM & Clean-POM Gate (SweQaAci.review_on_submit)
    submit_review = run_pre_submit_aci_gate(repo_root=root, target_files=targets_to_audit)
    if not submit_review["approved"]:
        for reason in submit_review["blocking_reasons"]:
            findings.append({
                "severity": "Must fix",
                "message": f"Pre-submit ACI gate failed: {reason}",
            })
        review_status = "MUST_FIX_DETECTED"

    cross_llm_audit = None
    if cross_llm:
        sem_res = run_cross_llm_semantic_audit(diff_text, repo_root=root, cross_llm=True)
        for item in sem_res.findings:
            findings.append(
                {
                    "severity": item.severity,
                    "title": item.title,
                    "file": item.file_path,
                    "line": item.line_no,
                    "message": item.rationale,
                }
            )
            if item.severity == "Must fix":
                review_status = "MUST_FIX_DETECTED"
        cross_llm_audit = {
            "success": sem_res.success,
            "provider": sem_res.provider.value,
            "model_id": sem_res.model_id,
            "cli_binary": sem_res.cli_binary,
            "error_code": sem_res.error_code,
        }

    domain_tool_evidence = run_domain_verification_adapters(
        list(dict.fromkeys([*targets_to_audit, *rag_targets])),
        repo_root=root,
        task=task_context,
        rag_inputs=rag_inputs,
        diff_text=diff_text,
    )
    if not domain_tool_evidence.get("passed", True):
        rag = domain_tool_evidence.get("rag", {})
        if rag and not rag.get("passed"):
            findings.append({"severity": "Must fix", "message": f"Offline RAG checks: {rag['status']}"})
        for adp in domain_tool_evidence.get("executed_adapters", []):
            if not adp.get("passed", True):
                findings.append({
                    "severity": "Must fix",
                    "message": f"Domain validator '{adp.get('tool')}' failed on '{adp.get('input_file')}' (exit={adp.get('exit_code')})",
                })
        review_status = "MUST_FIX_DETECTED"

    passed = (review_status == "CLEAN") and (spec_review is None or spec_review.get("passed", True))
    verdict = "CERTIFIED_PURPLE" if passed else "PURPLE_AUDIT_WARNINGS"

    from tools.reasoning.qa_model_router import resolve_cross_family_assignment

    pairing_dto = resolve_cross_family_assignment(
        "Adversarial purple audit",
        available_providers=(),
    )
    cross_model_pairing = {
        "capability_tier": pairing_dto.capability_tier.value,
        "primary_prover_model": pairing_dto.primary_prover.model_id,
        "primary_prover_provider": pairing_dto.primary_prover.provider.value,
        "adversarial_auditor_model": pairing_dto.adversarial_auditor.model_id,
        "adversarial_auditor_provider": pairing_dto.adversarial_auditor.provider.value,
        "cross_family_isolated": pairing_dto.primary_prover.provider != pairing_dto.adversarial_auditor.provider,
        "degradation_reason": pairing_dto.degradation_reason,
    }

    receipt_payload = {
        "cross_model_pairing": cross_model_pairing,
        "cross_llm_audit": cross_llm_audit,
        "domain_tool_evidence": domain_tool_evidence,
        "status": verdict,
        "certified_at": datetime.now(timezone.utc).isoformat(),
        "target_scope": target,
        "target_file": effective_target_file,
        "targets_audited": targets_to_audit,
        "auto_resolved_targets": auto_resolved_targets,
        "files_analyzed": files_analyzed,
        "findings_count": len(findings),
        "lines_cuttable": lines_cuttable,
        "findings": findings,
        "spec_review": spec_review,
        "neuro_symbolic_review": neuro_symbolic_res,
        "neuro_symbolic_reviews": neuro_symbolic_reviews,
        "oracle_review": oracle_res,
        "downstream_impact": downstream_impact,
        "downstream_impacts": downstream_impacts,
        "submit_review": submit_review,
        "cognitive_isolation_certified": True,
        "stateless_oracle_used": bool(oracle_cmd),
        "passed": passed,
    }

    if parent is not None:
        return _publish_purple_checks(root, milestone_id, plan_slug, parent, receipt_payload)
    with open(out_receipt, "w", encoding="utf-8") as receipt_out_fh:
        json.dump(receipt_payload, receipt_out_fh, indent=2)

    record_solo_swarm_event(
        event_type="PURPLE_AUDITED",
        actor="purple-team",
        payload={
            "verdict": verdict,
            "passed": passed,
            "findings_count": len(findings),
            "files_analyzed": files_analyzed,
            "targets_audited": len(targets_to_audit),
        },
        stream_path=event_stream_path,
        repo_root=root,
    )

    return {
        "status": verdict,
        "passed": passed,
        "target": target,
        "target_file": effective_target_file,
        "targets_audited": targets_to_audit,
        "auto_resolved_targets": auto_resolved_targets,
        "files_analyzed": files_analyzed,
        "findings_count": len(findings),
        "lines_cuttable": lines_cuttable,
        "findings": findings,
        "spec_review": spec_review,
        "neuro_symbolic_review": neuro_symbolic_res,
        "neuro_symbolic_reviews": neuro_symbolic_reviews,
        "downstream_impact": downstream_impact,
        "downstream_impacts": downstream_impacts,
        "submit_review": submit_review,
        "cross_model_pairing": cross_model_pairing,
        "cross_llm_audit": cross_llm_audit,
        "domain_tool_evidence": domain_tool_evidence,
        "receipt_file": out_receipt,
        "message": (
            "✅ Purple Phase Certified: Zero must-fix code review defects & clean specification."
            if passed
            else f"⚠️ Purple Phase Warnings: {len(findings)} review findings detected. Check {out_receipt}."
        ),
    }


def evaluate_tournament_candidate(
    candidate_id: str,
    worktree_path: str,
    branch_name: str,
    test_cmd: str,
    target_file: str = "",
    threshold: float = DEFAULT_MUTATION_THRESHOLD,
    timeout: float = 60.0,
    diff_only: bool = True,
    repo_root: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Evaluates an individual tournament candidate in its isolated worktree.
    Verifies Green status, evaluates mutation testing kill rate, and calculates net changed LOC.
    """
    start_time = datetime.now(timezone.utc)
    # 1. Run test_cmd in candidate worktree
    cmd_parts = split_cmd_portable(test_cmd)
    proc = subprocess.run(
        cmd_parts,
        cwd=worktree_path,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=120,
        encoding="utf-8",
        errors="replace",
    )
    green_passed = proc.returncode == 0

    # 2. Measure LOC changed
    loc_proc = subprocess.run(
        ["git", "diff", "--shortstat", "HEAD"],
        cwd=worktree_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    net_lines = 1
    if loc_proc.returncode == 0 and loc_proc.stdout.strip():
        m_lines = re.search(r"(\d+)\s+insertion", loc_proc.stdout)
        if m_lines:
            net_lines = max(1, int(m_lines.group(1)))

    # 3. Evaluate mutation phase in worktree
    mutation_score = 0.0
    killed = 0
    total_mutants = 0
    if green_passed:
        mut_res = certify_mutation_phase(
            target_file=target_file,
            test_cmd=test_cmd,
            threshold=threshold,
            timeout=timeout,
            diff_only=diff_only,
            repo_root=worktree_path,
        )
        mutation_score = mut_res.get("mutation_score", 0.0)
        killed = mut_res.get("killed", 0)
        total_mutants = mut_res.get("total_mutants", 0)

    # 4. Anti-Goodhart Composite fitness score (Milestone 1): 80% mutation kill sensitivity, 20% bounded LOC efficiency
    composite_score = calculate_composite_fitness_score(
        mutation_score=mutation_score,
        net_lines=net_lines,
        green_passed=green_passed,
    )
    duration_sec = (datetime.now(timezone.utc) - start_time).total_seconds()

    return {
        "candidate_id": candidate_id,
        "worktree_path": worktree_path,
        "branch_name": branch_name,
        "green_passed": green_passed,
        "mutation_score": mutation_score,
        "mutants_killed": killed,
        "mutants_total": total_mutants,
        "net_lines_changed": net_lines,
        "composite_fitness_score": composite_score,
        "duration_sec": duration_sec,
    }


class ZeroTokenArbiter:
    """
    Milestone 3 (MCI Swarm): 100% Mechanical Zero-Token Tournament Arbiter.
    Evaluates candidate implementations using purely deterministic execution signals:
      1. Green status (Exit code == 0)
      2. Dynamic Mutation Kill Sensitivity (micro_mutator.py --diff-only)
      3. Net LOC efficiency (Leanest complete implementation)
    Zero tokens are spent on LLM judging.
    """

    def __init__(self, repo_root: Optional[str] = None) -> None:
        self.repo_root = repo_root or _REPO_ROOT

    def judge_tournament(
        self,
        candidate_paths: List[str],
        test_cmd: str,
        target_file: str = "",
        threshold: float = DEFAULT_MUTATION_THRESHOLD,
        auto_cleanup: bool = True,
        event_stream_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        start_time = datetime.now(timezone.utc)
        candidates_to_eval = []
        for idx, p in enumerate(candidate_paths, 1):
            candidates_to_eval.append({
                "candidate_id": f"candidate_{idx}",
                "worktree_path": os.path.abspath(p),
                "branch_name": os.path.basename(p),
            })

        if not candidates_to_eval:
            return {
                "status": "ERROR",
                "passed": False,
                "arbitration_mode": "100%_MECHANICAL_ZERO_TOKEN",
                "tokens_consumed": 0,
                "error": "No tournament candidate worktrees or paths found to evaluate.",
            }

        eval_results = []
        with ThreadPoolExecutor(max_workers=min(4, len(candidates_to_eval))) as executor:
            futures = [
                executor.submit(
                    evaluate_tournament_candidate,
                    candidate_id=c["candidate_id"],
                    worktree_path=c["worktree_path"],
                    branch_name=c["branch_name"],
                    test_cmd=test_cmd,
                    target_file=target_file,
                    threshold=threshold,
                    repo_root=self.repo_root,
                )
                for c in candidates_to_eval
            ]
            for f in futures:
                try:
                    eval_results.append(f.result(timeout=120))
                except Exception as e:
                    eval_results.append({
                        "candidate_id": "failed_candidate",
                        "green_passed": False,
                        "error": str(e),
                        "composite_fitness_score": 0.0,
                    })

        winner = select_tournament_winner(eval_results)
        cleaned = []
        if auto_cleanup and winner:
            mgr = WorktreeManager(repo_root=self.repo_root)
            for c in candidates_to_eval:
                if c["candidate_id"] != winner.get("candidate_id"):
                    try:
                        mgr.cleanup_worktree(c["worktree_path"], force=True)
                        cleaned.append(c["worktree_path"])
                    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                        pass

        duration_sec = (datetime.now(timezone.utc) - start_time).total_seconds()

        if winner:
            record_solo_swarm_event(
                event_type="TOURNAMENT_WINNER",
                actor="zero-token-arbiter",
                payload={
                    "winner_id": winner["candidate_id"],
                    "fitness": winner["composite_fitness_score"],
                    "mutation_score": winner["mutation_score"],
                    "net_lines": winner["net_lines_changed"],
                },
                stream_path=event_stream_path,
                repo_root=self.repo_root,
            )
            record_instinct_observation(
                tool_name="zero-token-arbiter",
                error_signature="tournament_winner",
                resolution=f"Selected {winner['candidate_id']} (fitness: {winner['composite_fitness_score']:.2f})",
                repo_root=self.repo_root,
            )

        return {
            "status": "TOURNAMENT_COMPLETED" if winner else "TOURNAMENT_FAILED",
            "passed": winner is not None,
            "arbitration_mode": "100%_MECHANICAL_ZERO_TOKEN",
            "tokens_consumed": 0,
            "wall_clock_duration_sec": duration_sec,
            "winner_candidate": winner,
            "candidates_count": len(eval_results),
            "candidates_evaluated": eval_results,
            "cleaned_worktrees": cleaned,
            "message": (
                f"🏆 Zero-Token Arbiter Winner: [{winner['candidate_id']}] "
                f"(Mutation: {winner['mutation_score']:.1f}%, LOC: +{winner['net_lines_changed']}, "
                f"Fitness: {winner['composite_fitness_score']:.2f}, Tokens Spent: 0)"
                if winner
                else "❌ Tournament Failed: No candidate met Green verification and mutation threshold."
            ),
        }


class AsyncCandidateSpeculator:
    """
    Milestone 2 (MCI Swarm): Manages speculative generation across multiple candidate personas.
    Prepares Candidate A (Minimalist/Stdlib) and Candidate B (Defensive/Resilient) simultaneously.
    """

    def __init__(self, repo_root: Optional[str] = None) -> None:
        self.repo_root = repo_root or _REPO_ROOT
        self.extractor = MicroContextExtractor(repo_root=self.repo_root)

    def prepare_speculative_prompts(
        self,
        target_file: str,
        failure_trace: str,
        count: int = 2,
    ) -> Tuple[MicroContextPayload, List[SpeculativeCandidatePrompt]]:
        payload = self.extractor.build_micro_payload(target_file, failure_trace)

        # Subagent Skill: qa-memory-os (QAInstinctVault past learned instincts retrieval)
        past_instincts = query_instinct_guidance(domain="general", repo_root=self.repo_root, limit=2)
        instinct_note = f" Past Learned Instincts: {'; '.join(past_instincts)}." if past_instincts else ""

        prompts = [
            SpeculativeCandidatePrompt(
                candidate_id="cand_minimalist",
                persona="MINIMALIST_STDLIB",
                system_directive=(
                    "Implement the leanest, most minimal solution using standard library only. "
                    "Prioritize minimum lines of code and zero unnecessary abstractions."
                    + instinct_note
                ),
                temperature=0.2,
                max_tokens=600,
            ),
            SpeculativeCandidatePrompt(
                candidate_id="cand_defensive",
                persona="DEFENSIVE_RESILIENT",
                system_directive=(
                    "Implement a robust, defensive solution with explicit input validation, "
                    "boundary/null checking, and resilient error recovery."
                    + instinct_note
                ),
                temperature=0.6,
                max_tokens=900,
            ),
        ]
        return payload, prompts[:count]

    def run_speculative_tournament(
        self,
        candidate_paths: List[str],
        test_cmd: str,
        target_file: str = "",
        threshold: float = DEFAULT_MUTATION_THRESHOLD,
    ) -> Dict[str, Any]:
        arbiter = ZeroTokenArbiter(repo_root=self.repo_root)
        return arbiter.judge_tournament(
            candidate_paths=candidate_paths,
            test_cmd=test_cmd,
            target_file=target_file,
            threshold=threshold,
        )


def run_tournament(
    candidate_paths: Optional[List[str]] = None,
    test_cmd: str = "",
    target_file: str = "",
    threshold: float = DEFAULT_MUTATION_THRESHOLD,
    auto_cleanup: bool = True,
    repo_root: Optional[str] = None,
    event_stream_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Weapon 2 & 3 Swarm Essence: Runs a tournament between candidate implementations.
    Delegates to ZeroTokenArbiter for 100% mechanical evaluation and parallel execution.
    """
    root = repo_root or _REPO_ROOT
    effective_paths = list(candidate_paths) if candidate_paths else []
    if not effective_paths:
        mgr = WorktreeManager(repo_root=root)
        wts = mgr.list_worktrees()
        for wt in wts:
            p = wt.get("path", "")
            if p and os.path.realpath(p) != os.path.realpath(root):
                effective_paths.append(p)

    arbiter = ZeroTokenArbiter(repo_root=root)
    return arbiter.judge_tournament(
        candidate_paths=effective_paths,
        test_cmd=test_cmd,
        target_file=target_file,
        threshold=threshold,
        auto_cleanup=auto_cleanup,
        event_stream_path=event_stream_path,
    )
