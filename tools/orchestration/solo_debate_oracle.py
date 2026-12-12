#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/orchestration/solo_debate_oracle.py — Auto-Target Resolver, External Oracle & Prover-Verifier Debate
----------------------------------------------------------------------------------------------------------
Extracted from tools/orchestration/solo_runner.py behind a 100% backward-compatible facade.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
import subprocess
import sys
from typing import Any, Callable, Dict, List, Literal, Optional, Set, Tuple, TypedDict

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.orchestration.deterministic_race_scheduler import (
    ConcurrentAction,
    DeterministicRaceScheduler,
    RaceAuditResult,
)
from tools.orchestration.senior_code_review import get_git_diff
from tools.orchestration.solo_contracts import (
    _build_transitive_import_edges,
    resolve_active_plan_path,
    split_cmd_portable,
)
from tools.orchestration.solo_phase_certifier import record_solo_swarm_event
from tools.reasoning.constrained_decoding import ConstrainedDecoder
from tools.reasoning.formal_contract_verifier import FormalContractVerifier
from tools.reasoning.prover_verifier_games import ProverVerifierGame
from tools.reasoning.semantic_entropy import SemanticEntropyEngine


CONTRARIAN_PERSPECTIVES = [
    "Vulnerability 1 (Chaos & Network): Simulate downstream service timeout, 503 transient drop, and retry backoff.",
    "Vulnerability 2 (Concurrency & Race): Simulate 50ms rapid double-action, duplicate idempotency key, and dirty state reads.",
    "Vulnerability 3 (Boundary & Malformed): Empty payload, null byte, max integer overflow, and schema drift violation.",
    "Vulnerability 4 (Blast Radius & Migration): Backward compatibility with legacy callers and state migration safety.",
]


def resolve_auto_targets(repo_root: Optional[str] = None) -> List[str]:
    """
    Milestone 3 Anti-Shrinking: Scans git diff and untracked files to automatically discover all modified source files.
    Excludes test files, reports, and documentation.
    """
    root = repo_root or _REPO_ROOT
    files: Set[str] = set()
    try:
        # 1. Tracked changes against HEAD (both staged and uncommitted)
        proc1 = subprocess.run(
            ["git", "diff", "--name-only", "HEAD"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=5,
            encoding="utf-8",
            errors="replace",
        )
        if proc1.returncode == 0:
            files.update(proc1.stdout.splitlines())

        # 2. Unstaged changes in working tree
        proc2 = subprocess.run(
            ["git", "diff", "--name-only"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=5,
            encoding="utf-8",
            errors="replace",
        )
        if proc2.returncode == 0:
            files.update(proc2.stdout.splitlines())

        # 3. Untracked new files (excluding .gitignore entries)
        proc3 = subprocess.run(
            ["git", "ls-files", "--others", "--exclude-standard"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=5,
            encoding="utf-8",
            errors="replace",
        )
        if proc3.returncode == 0:
            files.update(proc3.stdout.splitlines())

        valid_exts = {".py", ".groovy", ".ts", ".js", ".java"}
        source_files = []
        for f in sorted(files):
            norm_f = f.strip().replace("\\", "/")
            if any(norm_f.endswith(ext) for ext in valid_exts):
                if (
                    not norm_f.startswith("tests/")
                    and "/tests/" not in norm_f
                    and not norm_f.startswith("reports/")
                    and not norm_f.startswith("docs/")
                ):
                    full_p = os.path.join(root, norm_f)
                    if os.path.isfile(full_p):
                        source_files.append(norm_f)

        # 4. Git-Resilience Fallback: If working tree is clean, check last commit (HEAD~1..HEAD)
        if not source_files:
            proc4 = subprocess.run(
                ["git", "diff", "--name-only", "HEAD~1", "HEAD"],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=5,
                encoding="utf-8",
                errors="replace",
            )
            if proc4.returncode == 0:
                for f in sorted(proc4.stdout.splitlines()):
                    norm_f = f.strip().replace("\\", "/")
                    if any(norm_f.endswith(ext) for ext in valid_exts):
                        if (
                            not norm_f.startswith("tests/")
                            and "/tests/" not in norm_f
                            and not norm_f.startswith("reports/")
                            and not norm_f.startswith("docs/")
                        ):
                            full_p = os.path.join(root, norm_f)
                            if os.path.isfile(full_p) and norm_f not in source_files:
                                source_files.append(norm_f)

        return source_files
    except Exception:
        # 5. Non-Git Fallback: Safe scan of default source directories
        valid_exts = {".py", ".groovy", ".ts", ".js", ".java"}
        fallback_files = []
        for cdir_name in ("tools", "src"):
            cdir = os.path.join(root, cdir_name)
            if os.path.isdir(cdir):
                for r, _, fnames in os.walk(cdir):
                    for fn in fnames:
                        if any(fn.endswith(ext) for ext in valid_exts) and not fn.startswith("test_"):
                            rel = os.path.relpath(os.path.join(r, fn), root).replace("\\", "/")
                            if not rel.startswith("tests/") and "/tests/" not in rel:
                                fallback_files.append(rel)
                                if len(fallback_files) >= 5:
                                    return fallback_files
        return fallback_files


def prepare_stateless_oracle_context(repo_root: str, target: str = "") -> str:
    """
    Constructs a memory-wiped, stateless context payload for the Purple Oracle.
    Contains strictly git diff -U0 HEAD, implementation plan summary, and test status.
    Strips prior conversation turns, thoughts, or Blue agent rationales to eliminate confirmation bias.
    """
    try:
        diff_text = get_git_diff(repo_root, "uncommitted")
    except Exception:
        diff_text = ""

    plan_path = resolve_active_plan_path(repo_root)
    plan_summary = ""
    if plan_path and os.path.isfile(plan_path):
        try:
            with open(plan_path, "r", encoding="utf-8", errors="replace") as pf:
                plan_lines = pf.readlines()
            plan_summary = "".join(plan_lines[:40])
        except Exception:
            plan_summary = ""

    payload = {
        "git_diff_u0": diff_text,
        "plan_summary": plan_summary,
        "target_file": target,
        "cognitive_isolation": True,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    return json.dumps(payload, indent=2)


def _decode_oracle_output(output: str) -> Tuple[Optional[Any], bool]:
    """Parses external oracle stdout as JSON, falling back to ConstrainedDecoder projection."""
    if not output:
        return None, False
    try:
        return json.loads(output), False
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass
    try:
        repaired = ConstrainedDecoder().project_json(output)
        if isinstance(repaired, (dict, list)):
            return repaired, True
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass
    return None, False


def execute_external_oracle(
    oracle_cmd: str,
    target_file: str = "",
    prompt_or_spec: str = "",
    cwd: Optional[str] = None,
    timeout: float = 30.0,
    event_stream_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Weapon 4 Enhancement: External Stateless Adversarial Oracle.
    Executes a secondary model CLI, external prover, or adversarial fuzzer via subprocess.
    Eliminates single-LLM cognitive blind spots without multi-agent chat overhead.
    """
    working_dir = cwd or _REPO_ROOT
    start_time = datetime.now(timezone.utc)

    cmd = oracle_cmd
    if "{target}" in cmd and target_file:
        cmd = cmd.replace("{target}", target_file)

    from tools.orchestration.solo_contracts import oracle_program_evidence

    cmd_parts = split_cmd_portable(cmd)

    effective_input = prompt_or_spec if prompt_or_spec else prepare_stateless_oracle_context(working_dir, target_file)

    try:
        program = oracle_program_evidence(cmd_parts, working_dir)
        proc = subprocess.run(
            cmd_parts,
            input=effective_input,
            cwd=working_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        duration_sec = (datetime.now(timezone.utc) - start_time).total_seconds()
        output = proc.stdout.strip()
        if program != oracle_program_evidence(cmd_parts, working_dir):
            return {"status":"ORACLE_PROGRAM_CHANGED","passed":False,"exit_code":proc.returncode,"oracle_cmd":oracle_cmd}
        passed = proc.returncode == 0

        parsed_data, oracle_json_repaired = _decode_oracle_output(output)

        record_solo_swarm_event(
            event_type="ORACLE_EVALUATED",
            actor="external-oracle",
            payload={
                "oracle_cmd": oracle_cmd,
                "target_file": target_file,
                "passed": passed,
                "exit_code": proc.returncode,
                "duration_sec": duration_sec,
                "oracle_json_repaired": oracle_json_repaired,
            },
            stream_path=event_stream_path,
            repo_root=working_dir,
        )

        return {
            "status": "ORACLE_CERTIFIED" if passed else "ORACLE_VIOLATION_DETECTED",
            "passed": passed,
            "exit_code": proc.returncode,
            "duration_sec": duration_sec,
            "oracle_cmd": oracle_cmd,
            "target_file": target_file,
            "output": output,
            "parsed": parsed_data,
            "program_evidence": program,
            "oracle_json_repaired": oracle_json_repaired,
            "message": (
                "✅ External Oracle Certified: Secondary model / oracle passed without counter-examples."
                if passed
                else f"⚠️ External Oracle Violation: Secondary model / oracle returned exit code {proc.returncode}."
            ),
        }
    except subprocess.TimeoutExpired:
        duration_sec = (datetime.now(timezone.utc) - start_time).total_seconds()
        return {
            "status": "ORACLE_TIMEOUT",
            "passed": False,
            "exit_code": 124,
            "duration_sec": duration_sec,
            "error": f"External oracle timed out after {timeout}s",
            "oracle_cmd": oracle_cmd,
        }
    except Exception as e:
        duration_sec = (datetime.now(timezone.utc) - start_time).total_seconds()
        return {
            "status": "ORACLE_ERROR",
            "passed": False,
            "exit_code": 1,
            "duration_sec": duration_sec,
            "error": str(e),
            "oracle_cmd": oracle_cmd,
        }


FormalContractStatus = Literal["passed", "violated", "inconclusive", "not_applicable", "error"]


class SoloContractSummary(TypedDict):
    formal_contract_status: FormalContractStatus
    passed: bool


def verify_neuro_symbolic_constraints(
    target_file: str,
    constraint_type: str = "cycle",
    repo_root: Optional[str] = None,
    event_stream_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Weapon 2 Phase 3 Enhancement: Tier 15 Neuro-Symbolic Invariant Verification.
    Offloads structural, topological, and contract constraints to deterministic solvers (Z3 / DPLL / DependencyCycleSolver).
    Mathematically proves acyclicity and invariant compliance without LLM subjectivity.
    Supports Python (AST), TypeScript/JavaScript (regex import extraction), and Groovy/Java.
    """
    root = repo_root or _REPO_ROOT
    abs_target = os.path.abspath(target_file) if os.path.isabs(target_file) else os.path.join(root, target_file)

    if not os.path.isfile(abs_target):
        return {
            "status": "ERROR",
            "passed": False,
            "error": f"File not found: {abs_target}",
        }

    abs_root = os.path.abspath(root)
    try:
        is_inside = os.path.normcase(os.path.commonpath([abs_root, abs_target])) == os.path.normcase(abs_root)
    except ValueError:
        is_inside = False
    effective_root = abs_root if is_inside else os.path.dirname(abs_target)

    start_time = datetime.now(timezone.utc)
    try:
        from tools.reasoning.neuro_symbolic_solver import DependencyCycleSolver

        edges = _build_transitive_import_edges(abs_target, effective_root)

        cycle_sol = DependencyCycleSolver.solve(edges)
        duration_sec = (datetime.now(timezone.utc) - start_time).total_seconds()
        has_cycle = cycle_sol.has_cycle

        # Formal Contract & Invariant Verification for Python targets
        formal_report = None
        contract_status: FormalContractStatus = "not_applicable"
        if abs_target.endswith(".py"):
            try:
                formal_report = FormalContractVerifier.verify_module_contracts(abs_target)
            except Exception as exc:
                formal_report = {"status": "CHECKER_ERROR", "error": str(exc)}
            status_by_report: Dict[str, FormalContractStatus] = {
                "ALL_CONTRACTS_VERIFIED": "passed",
                "NO_CONTRACTS_FOUND": "not_applicable",
                "CONTRACT_VIOLATION_DETECTED": "violated",
                "CONTRACT_INCONCLUSIVE": "inconclusive",
            }
            contract_status = status_by_report.get(formal_report["status"], "error")

        contract_ok = contract_status in {"passed", "not_applicable"}
        passed = not has_cycle and contract_ok
        cases_exercised = sum(row["scope"]["cases_exercised"]
                              for row in (formal_report or {}).get("results", []))
        if not contract_ok:
            status_val = str((formal_report or {}).get("status", "UNKNOWN"))
        elif has_cycle:
            status_val = "CYCLE_DETECTED"
        else:
            status_val = "NEURO_SYMBOLIC_CERTIFIED"
        msg = f"Topology cycle={has_cycle}. Formal contracts: {contract_status}. Samples exercised: {cases_exercised}."

        summary = SoloContractSummary(formal_contract_status=contract_status, passed=passed)
        record_solo_swarm_event(
            event_type="NEURO_SYMBOLIC_VERIFIED",
            actor="symbolic-solver",
            payload={
                "target_file": target_file,
                "constraint_type": constraint_type,
                **summary,
                "has_cycle": cycle_sol.has_cycle,
                "formal_contract_passed": contract_status == "passed",
                "cases_exercised": cases_exercised,
                "duration_sec": duration_sec,
            },
            stream_path=event_stream_path,
            repo_root=root,
        )

        return {
            "status": status_val,
            **summary,
            "target_file": target_file,
            "constraint_type": constraint_type,
            "edges_evaluated": len(edges),
            "has_cycle": cycle_sol.has_cycle,
            "cycles_found": cycle_sol.cycles_found,
            "topological_order": cycle_sol.topological_order,
            "formal_contracts": formal_report,
            "cases_exercised": cases_exercised,
            "duration_sec": duration_sec,
            "message": msg,
        }
    except Exception as e:
        duration_sec = (datetime.now(timezone.utc) - start_time).total_seconds()
        return {
            "status": "NEURO_SYMBOLIC_ERROR",
            "passed": False,
            "error": str(e),
            "duration_sec": duration_sec,
        }


def run_deterministic_race_audit(
    action_factory: Callable[[List[str]], Tuple[Any, List[ConcurrentAction]]],
    invariant_check: Callable[[Any], bool],
    invariant_name: str = "Invariant Holds",
    *,
    max_schedules: int = 200,
) -> RaceAuditResult:
    """Audits concurrent actions across all deterministic step interleavings without flaky sleeps."""
    scheduler = DeterministicRaceScheduler()
    return scheduler.audit_concurrency(
        action_factory=action_factory,
        invariant_check=invariant_check,
        invariant_name=invariant_name,
        max_schedules=max_schedules,
    )


def run_debate(
    proposal: str,
    context: Optional[str] = None,
    rounds: int = 3,
    judge_mode: str = "strict",
    repo_root: Optional[str] = None,
    oracle_cmd: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Weapon 4: Run Prover-Verifier debate with 4 Contrarian Perspectives and extract adversarial test cases.
    If oracle_cmd is provided, executes an external adversary/prover to inject verified counter-examples.
    """
    root = repo_root or _REPO_ROOT

    # Milestone 3: Enrich context with Contrarian Adversarial Perspectives
    adversarial_context = (context or "") + "\n\nAdversarial Evaluation Directives:\n" + "\n".join(f"- {p}" for p in CONTRARIAN_PERSPECTIVES)

    game = ProverVerifierGame(repo_root=root)
    result = game.run_debate(proposal=proposal, context=adversarial_context, rounds=rounds, judge_mode=judge_mode)

    # Automatically extract counter_examples into structured test scenarios
    counter_examples = []
    for item in result.get("transcript", []):
        vc = item.get("verifier_counter", {})
        for ce in vc.get("counter_examples", []):
            if ce not in counter_examples:
                counter_examples.append(ce)

    # External Adversarial Oracle injection if provided
    oracle_res = None
    if oracle_cmd:
        oracle_res = execute_external_oracle(
            oracle_cmd=oracle_cmd,
            prompt_or_spec=proposal,
            cwd=root,
        )
        if not oracle_res.get("passed", False):
            out_msg = oracle_res.get("output", "")
            ce_msg = f"External Oracle Counter-example: {out_msg[:200]}"
            if ce_msg not in counter_examples:
                counter_examples.append(ce_msg)

    structured_test_scenarios = []
    for idx, ce in enumerate(counter_examples, 1):
        clean_name = ce.replace("Counter-example: ", "").strip()
        structured_test_scenarios.append({
            "id": f"TC-ADV-{idx:02d}",
            "description": clean_name,
            "category": "adversarial_boundary",
            "required_assert": "Explicit boundary validation preventing unhandled crash / silent pass",
        })

    # Milestone 4: Evaluate semantic consistency across debate arguments via SemanticEntropyEngine
    debate_hypotheses: List[str] = []
    for item in result.get("transcript", []):
        if isinstance(item, dict):
            for key, field_name in (("prover_argument", "claim"), ("verifier_counter", "refutation")):
                part = item.get(key)
                if isinstance(part, dict):
                    text_val = part.get(field_name)
                    if isinstance(text_val, str):
                        clean_val = text_val.strip()
                        if clean_val:
                            debate_hypotheses.append(clean_val)

    semantic_entropy: Optional[float] = None
    uncertainty_status: str = "ERROR_REVIEW_REQUIRED"
    code_write_permission: bool = False
    entropy_error: Optional[str] = None
    try:
        se_eval = SemanticEntropyEngine().evaluate_hypotheses(
            debate_hypotheses,
            query_context=proposal,
        )
        if not isinstance(se_eval, dict) or "semantic_entropy" not in se_eval:
            raise ValueError("SemanticEntropyEngine returned malformed evaluation payload")
        semantic_entropy = float(se_eval["semantic_entropy"])
        uncertainty_status = str(se_eval.get("uncertainty_status", "ERROR_REVIEW_REQUIRED"))
        code_write_permission = bool(se_eval.get("code_write_permission", False))
    except Exception as exc:
        # Fail-closed (M6 P1.4): never mask SemanticEntropyEngine failure as 0.0 entropy
        semantic_entropy = None
        uncertainty_status = "ERROR_REVIEW_REQUIRED"
        code_write_permission = False
        entropy_error = str(exc)

    return {
        "status": "COMPLETED",
        "proposal": proposal,
        "winner": result.get("winner"),
        "nash_equilibrium_score": result.get("nash_equilibrium_score"),
        "rounds_completed": result.get("rounds_completed"),
        "counter_examples_count": len(counter_examples),
        "counter_examples": counter_examples,
        "unresolved_vulnerabilities": result.get("unresolved_vulnerabilities", []),
        "structured_test_scenarios": structured_test_scenarios,
        "contrarian_perspectives_injected": len(CONTRARIAN_PERSPECTIVES),
        "semantic_entropy": semantic_entropy,
        "uncertainty_status": uncertainty_status,
        "code_write_permission": code_write_permission,
        "entropy_error": entropy_error,
        "oracle_result": oracle_res,
        "debate_raw": result,
    }

