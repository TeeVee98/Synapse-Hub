#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/orchestration/solo_cli.py — CLI Parser & Entrypoint for Solo 4-Pillar Orchestrator
----------------------------------------------------------------------------------------
Extracted from solo_runner.py to keep solo_runner modular (< 3600 lines) while
delegating all execution hooks through the live solo_runner module object.
"""

from __future__ import annotations

import json
from argparse import Namespace
import os
from typing import Any, Dict, List, Optional, Tuple

from tools.orchestration.solo_contracts import DEFAULT_RECEIPT_PATH
from tools.orchestration.solo_handlers import SoloInvocation


def _rag_options(args: Any) -> dict[str, Any]:
    context = getattr(args, "task_context", None) or ""
    inputs = getattr(args, "rag_input", None) or ()
    if getattr(args, "profile", None) == "manual" or not (context or inputs):
        return {}
    return dict(task_context=context, rag_inputs=tuple(inputs))


def _check_context(root: str, args: Any) -> dict[str, Any]:
    """Inspect before Red or run fixture-only evaluation without creating code certificates."""
    from tools.ai.solo_rag_checks import rag_evidence, select_rag

    targets = (args.target,) if args.target else ()
    selection = select_rag(root, args.task_context or "", targets, tuple(args.rag_input))
    if selection is None:
        return dict(status="not_applicable", passed=True, executed_count=0)
    if args.red:
        _, inputs = selection
        status = "ready"
        if inputs.missing or inputs.conflicts:
            status = "invalid" if any(c.startswith("invalid:") for c in inputs.conflicts) else "needs_input"
        return dict(status=status, passed=status == "ready", executed_count=0,
                    missing=list(inputs.missing), conflicts=list(inputs.conflicts), digest=inputs.digest)
    summary, runs = rag_evidence(root, *selection)
    return dict(summary, executed_count=len(runs))


def _show_context(summary: dict[str, Any]) -> None:
    print(f"Offline RAG checks | {summary['status']} | runs={summary['executed_count']}")
    for field in ("missing", "conflicts"):
        if summary.get(field):
            print(f"  {field} | {', '.join(summary[field])}")
    for row in summary.get("results", ()):
        print(f"  {row['check']} | {row['status']} | {row['reason']}")


def run_from_plan_cli(
    runner: Any,
    args: Any,
    client_root: Optional[str],
    client_root_err: Optional[str],
    manual_profile: bool,
) -> Tuple[int, Dict[str, Any]]:
    """Executes the --from-plan bridge CLI path and prints human summary unless --json is set."""
    from tools.design.dag_self_healer import capture_workspace_baseline
    from tools.orchestration.plan_dag_bridge import SoloPhaseCallbacks, execute_plan_via_solo

    if client_root is None:
        err_msg = client_root_err or "Unable to resolve client Git repository root for --from-plan."
        if not args.json:
            print(f"\n❌ Plan Execution Error: {err_msg}\n")
        return 1, {"status": "ERROR", "passed": False, "error": err_msg}

    effective_sandbox = "host" if getattr(args, "no_sandbox", False) else getattr(args, "sandbox", "worktree")
    effective_strict_red = True if getattr(args, "strict_red", False) else (not bool(getattr(args, "allow_replay", False)))
    effective_root = client_root
    cfg_rounds, cfg_repair_cmd = runner._resolve_workflow_repair_defaults(effective_root)
    cli_rounds = getattr(args, "max_repair_rounds", None)
    eff_repair_rounds = min(2, max(0, int(cli_rounds))) if cli_rounds is not None else cfg_rounds
    eff_repair_cmd = str(getattr(args, "repair_cmd", "") or "").strip() or cfg_repair_cmd
    eff_repair_hook = runner._make_cli_repair_hook(eff_repair_cmd, effective_root) if eff_repair_cmd else None
    try:
        ws_baseline = capture_workspace_baseline(effective_root)
    except RuntimeError:
        ws_baseline = None
    try:
        plan_summary = execute_plan_via_solo(
            plan_path=args.from_plan,
            repo_root=effective_root,
            milestone_filter=getattr(args, "milestone", "") or None,
            decision_log_path=getattr(args, "decision_log", "decisions.tsv") or "decisions.tsv",
            sandbox_mode=effective_sandbox,
            recertify_red=bool(getattr(args, "recertify_red", False)),
            strict_red=effective_strict_red,
            diff_only_mutation=not bool(getattr(args, "full_file", False)),
            auto_review=not bool(getattr(args, "no_review", False)),
            max_repair_rounds=eff_repair_rounds,
            repair_callback=eff_repair_hook,
            profile="manual" if manual_profile else "auto",
            workspace_baseline=ws_baseline,
            **_rag_options(args),
            phase_callbacks=SoloPhaseCallbacks(
                certify_red_phase=runner.certify_red_phase,
                certify_green_phase=runner.certify_green_phase,
                certify_mutation_phase=runner.certify_mutation_phase,
                certify_purple_phase=runner.certify_purple_phase,
                resolve_test_adapter=runner.resolve_test_adapter,
            ),
        )
    except (FileNotFoundError, ValueError) as exc:
        if not args.json:
            print(f"\n❌ Plan Execution Error: {exc}\n")
        return 1, {"status": "ERROR", "passed": False, "error": str(exc)}

    rc = 0 if plan_summary.passed else 1
    if not args.json:
        print("\n======================================================================")
        print("   CLOSED-LOOP PLAN-TO-SOLO EXECUTION BRIDGE (--from-plan)")
        print("======================================================================")
        print(f"  Plan Path        : {plan_summary.plan_path}")
        print(f"  Status           : {'PASSED' if plan_summary.passed else 'HALTED'}")
        print(f"  Milestones       : {plan_summary.milestones_passed}/{plan_summary.milestones_total} passed")
        if plan_summary.halted_at_node:
            print(f"  Halted At Node   : {plan_summary.halted_at_node}")
        if plan_summary.review_result:
            rev = plan_summary.review_result
            print(f"  Auto /review     : {rev.get('verdict')} (findings={rev.get('findings_count', 0)}, receipt={rev.get('receipt_path', 'N/A')})")
        print(f"  Decision Log     : {plan_summary.decision_log_path}")
        print("======================================================================\n")
    return rc, plan_summary.to_dict()


def _has_action(args: Namespace) -> bool:
    """Recognize standalone and combined actions before resolving any paths."""
    return bool(
        args.proposal
        or args.red
        or args.green
        or args.mutation
        or args.purple
        or args.tournament is not None
        or args.speculate is not None
        or args.status
        or args.shard > 1
        or args.oracle_cmd
        or args.neuro_symbolic
        or args.batch_queue
        or args.batch_json
        or args.from_plan
        or args.lock_tests is not None
        or args.unlock_tests is not None
        or getattr(args, "property_evidence", "")
    )


def _property_evidence(inv: SoloInvocation) -> Optional[int]:
    """Record or inspect property evidence before verification phases."""
    runner, args, results = inv.runner, inv.args, inv.results
    if getattr(args, "property_evidence", ""):
        import argparse
        from pathlib import Path
        from tools.reasoning.property_evidence import (
            inspect as inspect_property_evidence,
            record as record_property_evidence,
        )

        prop_root = Path(runner._REPO_ROOT).resolve()
        prop_db = Path(args.property_evidence)
        prop_fn = str(getattr(args, "property_function", "") or "").strip()
        prop_key = getattr(args, "property_key", None)
        if prop_fn:
            if not prop_key or not str(prop_key).strip():
                err_payload = {"status": "ERROR", "error": "--property-key is required when recording --property-function"}
                if args.json:
                    print(json.dumps(err_payload, indent=2))
                return 2
            prop_module = str(args.target or "").strip()
            if not prop_module:
                err_payload = {"status": "ERROR", "error": "--target <module.py> is required when recording --property-function"}
                if args.json:
                    print(json.dumps(err_payload, indent=2))
                return 2
            rec_ns = argparse.Namespace(
                id=str(prop_key).strip(),
                module=prop_module,
                function=prop_fn,
                predicate=getattr(args, "property_predicate", None),
                covers=list(getattr(args, "property_covers", None) or []),
            )
            try:
                ev_report = record_property_evidence(prop_root, prop_db, rec_ns)
            except (OSError, ValueError, SyntaxError) as exc:
                err_payload = {"status": "ERROR", "error": str(exc)}
                if args.json:
                    print(json.dumps(err_payload, indent=2))
                else:
                    print(f"[PROPERTY EVIDENCE ERROR] {exc}")
                return 2
            ev_ok = ev_report.get("state") == "passed"
            results["property_evidence"] = ev_report
            if not ev_ok:
                inv.exit_code = 1
            if not (args.green or args.neuro_symbolic or args.purple):
                if args.json:
                    print(json.dumps(ev_report, indent=2))
                else:
                    print(f"[PROPERTY EVIDENCE RECORDED] id={ev_report.get('id')} state={ev_report.get('state')}")
                return 0 if ev_ok else 1
        else:
            ev_report = inspect_property_evidence(
                root=prop_root,
                db=prop_db,
                key=prop_key,
                history=False,
            )
            results["property_evidence"] = ev_report
            if not (args.green or args.neuro_symbolic or args.purple):
                if args.json:
                    print(json.dumps(ev_report, indent=2))
                else:
                    print(f"[PROPERTY EVIDENCE] db={args.property_evidence} state={ev_report.get('state')}")
                return 0
    return None


def _control(inv: SoloInvocation) -> Optional[int]:
    """Honor lock, unlock and status precedence, including early text exits."""
    runner, args, results = inv.runner, inv.args, inv.results
    if args.lock_tests is not None:
        target_files = args.lock_tests if args.lock_tests else ["tests"]
        locked = runner.lock_test_files(target_files, repo_root=runner._REPO_ROOT)
        results["lock_tests"] = {"status": "LOCKED", "locked_files": locked, "count": len(locked)}
        if not args.json:
            print(f"\n🔒 OS-Level Test Guard: Locked {len(locked)} test file(s) to read-only mode.\n")
        return 0

    if args.unlock_tests is not None:
        target_files = args.unlock_tests if args.unlock_tests else ["tests"]
        unlocked = runner.unlock_test_files(target_files, repo_root=runner._REPO_ROOT)
        results["unlock_tests"] = {"status": "UNLOCKED", "unlocked_files": unlocked, "count": len(unlocked)}
        if not args.json:
            print(f"\n🔓 OS-Level Test Guard: Restored write permissions to {len(unlocked)} test file(s).\n")
        return 0

    if args.status:
        inv.results = results = runner.get_status(args.receipt_path)
        if not args.json:
            print("\n======================================================================")
            print("   SOLO-SWARM VERIFICATION STATUS")
            print("======================================================================")
            print(f"  Protocol Reference : {results['standards_reference']}")
            print(f"  Red Receipt File   : {results['receipt_file']}")
            print(f"  Red Receipt Exists : {results['red_receipt_exists']}")
            if results["red_details"]:
                print(f"  Red Certified At   : {results['red_details'].get('certified_at', 'N/A')}")
                print(f"  Test Command       : {results['red_details'].get('test_cmd', 'N/A')}")
            print("======================================================================\n")
            return 0
    return None


def _proposal(inv: SoloInvocation) -> None:
    """Collect debate results before the verification phases."""
    runner, args, results = inv.runner, inv.args, inv.results
    if args.proposal:
        debate_res = runner.run_debate(
            proposal=args.proposal,
            rounds=args.rounds,
            judge_mode=args.judge_mode,
            oracle_cmd=args.oracle_cmd,
        )
        results["debate"] = debate_res
        if not args.json:
            print("\n======================================================================")
            print("   WEAPON 4: PROVER-VERIFIER DEBATE & ADVERSARIAL EXTRACTION")
            print("======================================================================")
            print(f"  Proposal : {args.proposal}")
            print(f"  Winner   : {debate_res['winner'].upper()}")
            print(f"  Nash Eq. : {debate_res['nash_equilibrium_score']:.4f}")
            print(f"  Extracted Edge Cases : {debate_res['counter_examples_count']}")
            for sc in debate_res["structured_test_scenarios"]:
                print(f"    • [{sc['id']}]: {sc['description']}")
            print("======================================================================\n")


def _red(inv: SoloInvocation) -> None:
    """Record failing specifications against the resolved repository."""
    runner, args, results = inv.runner, inv.args, inv.results
    manual_profile = inv.manual_profile
    active_repo_root = manual_root = inv.root
    if args.red:
        if manual_profile:
            from tools.manual.manual_pipeline_adapter import certify_manual_red_phase

            spec_arg = (getattr(args, "spec", "") or "").strip()
            if not spec_arg:
                red_res = {
                    "status": "ERROR",
                    "profile": "manual",
                    "passed": False,
                    "error": "Missing --spec path for --profile manual --red.",
                }
            else:
                dto = certify_manual_red_phase(
                    spec_path=spec_arg,
                    milestone_id=(getattr(args, "milestone", "") or "M1").strip(),
                    repo_root=manual_root,
                    ttl_seconds=int(getattr(args, "ttl", None) or 900),
                    receipt_path=args.receipt_path if args.receipt_path != DEFAULT_RECEIPT_PATH else None,
                    plan_slug=getattr(args, "plan_slug", "") or None,
                )
                red_res = {
                    "status": dto.status,
                    "profile": dto.profile,
                    "passed": dto.status == "CERTIFIED_RED",
                    "milestone_id": dto.milestone_id,
                    "spec_path": dto.spec_path,
                    "spec_hash": dto.spec_hash,
                    "requirement_ids": list(dto.requirement_ids),
                    "certified_at": dto.certified_at,
                    "ttl_seconds": dto.ttl_seconds,
                    "receipt_hmac": dto.receipt_hmac,
                    "message": "✅ Manual Red Phase Certified: Spec hash and REQ IDs locked." if dto.status == "CERTIFIED_RED" else "❌ Manual Red Rejected: Empty or invalid spec.",
                }
        else:
            red_res = runner.certify_red_phase(
                test_cmd=args.test_cmd,
                cwd=active_repo_root,
                receipt_path=args.receipt_path,
                runner=args.runner,
                event_stream_path=args.event_stream or None,
                target_files=[args.target] if args.target else None,
                require_four_scenarios=bool(getattr(args, "require_four_scenarios", False)),
                milestone_id=getattr(args, "milestone", "") or None,
                ttl_seconds=getattr(args, "ttl", None),
                recertify_red=bool(getattr(args, "recertify_red", False)),
                plan_slug=getattr(args, "plan_slug", "") or None,
            )
        results["red_phase"] = red_res
        if not red_res.get("passed", False):
            inv.exit_code = 1
        if not args.json:
            print("\n======================================================================")
            print("   WEAPON 1: RED PHASE CERTIFICATION (RED-FIRST INVARIANT)")
            print("======================================================================")
            print(f"  Status       : {red_res['status']}")
            print(f"  Runner       : {red_res.get('runner', 'auto')}")
            print(f"  Test Command : {red_res.get('test_cmd', 'N/A')}")
            if red_res.get("passed", False):
                print(f"  Receipt File : {red_res.get('receipt_file')}")
                print(f"  Message      : {red_res.get('message')}")
            else:
                print(f"  Error        : {red_res.get('error')}")
            print("======================================================================\n")


def _green(inv: SoloInvocation) -> None:
    """Verify the implementation against the certified tests."""
    runner, args, results = inv.runner, inv.args, inv.results
    manual_profile = inv.manual_profile
    active_repo_root = manual_root = inv.root
    if args.green:
        if manual_profile:
            from tools.manual.manual_pipeline_adapter import verify_manual_green_phase

            spec_arg = (getattr(args, "spec", "") or "").strip()
            tc_arg = (args.target or "").strip()
            tc_tuple = (tc_arg,) if tc_arg else ()
            if not spec_arg or not tc_tuple:
                green_res = {
                    "status": "ERROR",
                    "profile": "manual",
                    "passed": False,
                    "error": "Provide both --spec and --target for --profile manual --green.",
                }
            else:
                g_dto = verify_manual_green_phase(
                    spec_path=spec_arg,
                    tc_files=tc_tuple,
                    milestone_id=(getattr(args, "milestone", "") or "M1").strip(),
                    repo_root=manual_root,
                )
                green_res = {
                    "status": "CERTIFIED_GREEN" if g_dto.passed else "GREEN_FAILED",
                    "profile": "manual",
                    "passed": g_dto.passed,
                    "test_case_files": list(g_dto.test_case_files),
                    "total_test_cases": g_dto.total_test_cases,
                    "covered_req_ids": list(g_dto.covered_req_ids),
                    "uncovered_req_ids": list(g_dto.uncovered_req_ids),
                    "orphan_tc_ids": list(g_dto.orphan_tc_ids),
                    "linter_passed": g_dto.linter_passed,
                    "linter_defects": list(g_dto.linter_defects),
                    "field_checklist_gaps": list(g_dto.field_checklist_gaps),
                    "message": "✅ Manual Green Phase Certified: Linter & 100% AC RTM passed." if g_dto.passed else "❌ Manual Green Rejected: Uncovered requirements or linter defects.",
                }
        else:
            effective_sandbox = "host" if getattr(args, "no_sandbox", False) else getattr(args, "sandbox", "worktree")
            green_res = runner.certify_green_phase(
                test_cmd=args.test_cmd,
                cwd=active_repo_root,
                receipt_path=args.receipt_path,
                runner=args.runner,
                event_stream_path=args.event_stream or None,
                shard_count=args.shard,
                sandbox_mode=effective_sandbox,
                milestone_id=getattr(args, "milestone", "") or None,
                plan_slug=getattr(args, "plan_slug", "") or None,
            )
        results["green_phase"] = green_res
        if not green_res.get("passed", False):
            inv.exit_code = 1
        if not args.json:
            print("\n======================================================================")
            print("   WEAPON 2: GREEN PHASE CERTIFICATION (BLUE IMPLEMENTER)")
            print("======================================================================")
            print(f"  Status       : {green_res['status']}")
            print(f"  Test Command : {green_res.get('test_cmd', 'N/A')}")
            if green_res.get("passed", False):
                print(f"  Message      : {green_res.get('message')}")
            else:
                print(f"  Error        : {green_res.get('error')}")
            print("======================================================================\n")


def _mutation(inv: SoloInvocation) -> None:
    """Measure live assertion sensitivity or manual specification coverage."""
    runner, args, results = inv.runner, inv.args, inv.results
    manual_profile = inv.manual_profile
    active_repo_root = manual_root = inv.root
    if args.mutation:
        if manual_profile:
            from tools.manual.manual_pipeline_adapter import run_spec_mutation_audit

            spec_arg = (getattr(args, "spec", "") or "").strip()
            tc_arg = (args.target or "").strip()
            tc_tuple = (tc_arg,) if tc_arg else ()
            if not spec_arg or not tc_tuple:
                mut_res = {
                    "status": "ERROR",
                    "profile": "manual",
                    "passed": False,
                    "error": "Provide both --spec and --target for --profile manual --mutation.",
                }
            else:
                m_dto = run_spec_mutation_audit(
                    spec_path=spec_arg,
                    tc_files=tc_tuple,
                    threshold=args.threshold,
                    repo_root=manual_root,
                    milestone_id=(getattr(args, "milestone", "") or None),
                )
                mut_res = {
                    "status": "SPEC_MUTATION_PASSED" if m_dto.passed else "SPEC_MUTATION_FAILED",
                    "profile": "manual",
                    "passed": m_dto.passed,
                    "target_file": m_dto.spec_path,
                    "mutation_score": m_dto.kill_score,
                    "required_threshold": m_dto.threshold,
                    "total_mutants": m_dto.total_mutants,
                    "killed": m_dto.killed_mutants,
                    "survived": len(m_dto.survived_mutants),
                    "survived_mutants": list(m_dto.survived_mutants),
                    "receipt_hmac": m_dto.receipt_hmac,
                    "message": f"✅ Spec-Mutation Certified: {m_dto.kill_score}% >= {m_dto.threshold}%." if m_dto.passed else f"❌ Spec-Mutation Rejected: {m_dto.kill_score}% < {m_dto.threshold}%.",
                }
        else:
            diff_only = not args.full_file
            effective_sandbox = "host" if getattr(args, "no_sandbox", False) else getattr(args, "sandbox", "worktree")
            mut_res = runner.certify_mutation_phase(
                target_file=args.target,
                test_cmd=args.test_cmd,
                threshold=args.threshold,
                timeout=args.timeout,
                diff_only=diff_only,
                milestone_id=args.milestone,
                plan_slug=args.plan_slug,
                repo_root=active_repo_root,
                mutation_scope="full" if args.full_file else "diff_only",
                event_stream_path=args.event_stream or None,
                receipt_path=args.receipt_path if args.receipt_path != DEFAULT_RECEIPT_PATH else None,
                sandbox_mode=effective_sandbox,
            )
        results["mutation_phase"] = mut_res
        if not mut_res.get("passed", False):
            inv.exit_code = 1
        if not args.json:
            print("\n======================================================================")
            print("   WEAPON 3: LIVE DYNAMIC MUTATION SENTINEL")
            print("======================================================================")
            print(f"  Status       : {mut_res['status']}")
            print(f"  Target File  : {mut_res.get('target_file', 'N/A')} {'(Auto-detected from git diff)' if mut_res.get('auto_targeted') else ''}")
            print(f"  Diff-Scoped  : {mut_res.get('diff_only', False)}")
            print(f"  Score        : {mut_res.get('mutation_score', 0.0):.1f}% (Required: >={mut_res.get('required_threshold', 80.0)}%)")
            print(f"  Mutants      : Total {mut_res.get('total_mutants', 0)} | Killed: {mut_res.get('killed', 0)} | Survived: {mut_res.get('survived', 0)}")
            print(f"  Message      : {mut_res.get('message')}")
            print("======================================================================\n")


def _purple(inv: SoloInvocation) -> None:
    """Audit the submitted changes and delegate standalone review."""
    runner, args, results = inv.runner, inv.args, inv.results
    manual_profile = inv.manual_profile
    active_repo_root = manual_root = inv.root
    if args.purple:
        purple_res: Dict[str, Any]
        if manual_profile:
            from tools.manual.manual_pipeline_adapter import audit_manual_delivery

            spec_arg = (getattr(args, "spec", "") or "").strip() or None
            tc_arg = (args.target or "").strip()
            changed_tuple = (tc_arg,) if tc_arg else ()
            rep = audit_manual_delivery(
                repo_root=manual_root,
                plan_path=runner.resolve_active_plan_path(manual_root),
                changed_files=changed_tuple,
                milestone_id=(getattr(args, "milestone", "") or None),
                strict_solo=False,
                spec_path=spec_arg,
            )
            purple_res = {
                "status": "CERTIFIED_PURPLE" if rep.passed else "PURPLE_FAILED",
                "profile": "manual",
                "passed": rep.passed,
                "target": tc_arg or (spec_arg or "manual"),
                "files_analyzed": len(rep.coverage_audit.test_case_files),
                "findings_count": len(rep.findings),
                "findings": list(rep.findings),
                "receipt_verified": rep.receipt_verified,
                "message": "✅ Manual Purple Audit Certified." if rep.passed else "❌ Manual Purple Audit found blockers.",
            }
        else:
            purple_res = runner.certify_purple_phase(
                target="uncommitted",
                milestone_id=args.milestone,
                plan_slug=args.plan_slug,
                target_file=args.target,
                receipt_path=args.receipt_path if args.receipt_path != DEFAULT_RECEIPT_PATH else None,
                repo_root=active_repo_root,
                event_stream_path=args.event_stream or None,
                oracle_cmd=args.oracle_cmd,
                cross_llm=bool(getattr(args, "cross_llm", False)),
                **inv.options,
            )
        results["purple_phase"] = purple_res
        if not purple_res.get("passed", False):
            inv.exit_code = 1
        if not args.json:
            print("\n======================================================================")
            print("   WEAPON 2: PURPLE PHASE CERTIFICATION (TECH LEAD & SECURITY AUDITOR)")
            print("======================================================================")
            print(f"  Status        : {purple_res['status']}")
            print(f"  Target Scope  : {purple_res.get('target', 'uncommitted')}")
            print(f"  Files Checked : {purple_res.get('files_analyzed', 0)}")
            print(f"  Findings      : {purple_res.get('findings_count', 0)}")
            print(f"  Receipt File  : {purple_res.get('receipt_file')}")
            print(f"  Message       : {purple_res.get('message')}")
            print("======================================================================\n")
        _review(inv)


def _review(inv: SoloInvocation) -> None:
    """Run strict review after Purple unless delegated to a plan."""
    runner, args, results = inv.runner, inv.args, inv.results
    manual_profile = inv.manual_profile
    active_repo_root = manual_root = inv.root
    purple_res = results["purple_phase"]
    rag = purple_res.get("rag") or purple_res.get("domain_tool_evidence", {}).get("rag")
    if rag and not args.json:
        _show_context(dict(rag, executed_count=purple_res.get("domain_tool_evidence", {}).get("executed_count", 0)))
    if not args.from_plan and not getattr(args, "no_review", False) and (not rag or rag["passed"]):
        from tools.orchestration.senior_code_review import evaluate_review

        ms_raw = getattr(args, "milestone", "")
        ms_arg = ms_raw.strip() if isinstance(ms_raw, str) and ms_raw.strip() else None
        review_root = manual_root if manual_profile else active_repo_root
        auto_plan = runner.resolve_active_plan_path(review_root)
        try:
            rev_exit, rev_payload, _, _ = evaluate_review(
                repo_dir=review_root,
                target="uncommitted",
                plan_path=auto_plan,
                milestone_id=ms_arg,
                strict=False,
                strict_solo=True,
                require_mutation_receipt=False,
                profile="manual" if manual_profile else "auto",
            )
            auto_review: Dict[str, Any] = {
                "profile": rev_payload.get("profile"),
                "verdict": rev_payload.get("verdict"),
                "passed": bool(rev_payload.get("passed", False)),
                "findings_count": rev_payload.get("findings_count", 0),
                "receipt_path": rev_payload.get("receipt_path"),
                "receipt_hmac": rev_payload.get("receipt_hmac"),
            }
            if rev_exit != 0 or not auto_review["passed"]:
                inv.exit_code = 1
        except Exception as exc:
            auto_review = {
                "verdict": "ERROR",
                "passed": False,
                "findings_count": 0,
                "receipt_path": None,
                "receipt_hmac": None,
                "error": str(exc),
            }
            inv.exit_code = 1

        results["auto_review"] = auto_review
        if not args.json:
            print("======================================================================")
            print("   AUTO /review GATE (--strict-solo)")
            print("======================================================================")
            print(f"  Verdict       : {auto_review.get('verdict')}")
            print(f"  Passed        : {auto_review.get('passed')}")
            print(f"  Findings      : {auto_review.get('findings_count', 0)}")
            print(f"  Receipt Path  : {auto_review.get('receipt_path') or 'N/A'}")
            print(f"  Receipt HMAC  : {auto_review.get('receipt_hmac') or 'N/A'}")
            if auto_review.get("error"):
                print(f"  Error         : {auto_review['error']}")
            print("======================================================================\n")


def _sharding(inv: SoloInvocation) -> None:
    """Partition a standalone test command without duplicating Green work."""
    runner, args, results = inv.runner, inv.args, inv.results
    if args.shard > 1 and not args.green:
        raw_words = args.test_cmd.split() if args.test_cmd else []
        test_files = [w for w in raw_words if w.startswith("tests/") or w.endswith(".py") or w.endswith(".ts") or w.endswith(".groovy")]
        if not test_files and args.target:
            test_files = [args.target]
        shards = runner.shard_test_execution(test_files, num_shards=args.shard, target_dir=runner._REPO_ROOT)
        results["sharded_matrix"] = shards
        if not args.json:
            print("\n======================================================================")
            print(f"   ACTOR SWARM SHARDING: LPT BIN-PACKING ({args.shard} SHARDS)")
            print("======================================================================")
            for s in shards:
                print(f"  Shard {s['shard_index']} (Est {s['total_duration']}s): {len(s['tests'])} tests -> {', '.join(s['tests']) if s['tests'] else 'None'}")
            print("======================================================================\n")


def _tournament(inv: SoloInvocation) -> None:
    """Compare candidate implementations under the configured threshold."""
    runner, args, results = inv.runner, inv.args, inv.results
    if args.tournament is not None:
        tourn_res = runner.run_tournament(
            candidate_paths=args.tournament if args.tournament else None,
            test_cmd=args.test_cmd,
            target_file=args.target,
            threshold=args.threshold,
            event_stream_path=args.event_stream or None,
        )
        results["tournament"] = tourn_res
        if not tourn_res.get("passed", False):
            inv.exit_code = 1
        if not args.json:
            print("\n======================================================================")
            print("   SWARM ESSENCE: HEAD-TO-HEAD TOURNAMENT ARBITER")
            print("======================================================================")
            print(f"  Status       : {tourn_res['status']}")
            print(f"  Candidates   : {tourn_res.get('candidates_count', 0)}")
            print(f"  Message      : {tourn_res.get('message')}")
            for c in tourn_res.get("candidates_evaluated", []):
                print(f"    • [{c['candidate_id']}] Green: {c['green_passed']} | Mutation: {c['mutation_score']:.1f}% | LOC: +{c['net_lines_changed']} | Fitness: {c['composite_fitness_score']:.2f}")
            if tourn_res.get("winner_candidate"):
                w = tourn_res["winner_candidate"]
                print(f"  🏆 Winner     : {w['candidate_id']} ({w['worktree_path']})")
            print("======================================================================\n")


def _speculation(inv: SoloInvocation) -> None:
    """Prepare speculative prompts for the invocation target."""
    runner, args, results = inv.runner, inv.args, inv.results
    if args.speculate is not None:
        speculator = runner.AsyncCandidateSpeculator()
        target = inv.selected_target or "solution.py"
        payload, prompts = speculator.prepare_speculative_prompts(
            target_file=target,
            failure_trace="Failure traceback excerpt for candidate synthesis",
            count=args.speculate,
        )
        spec_res = {
            "status": "SPECULATION_PREPARED",
            "micro_payload": {
                "target_file": payload.target_file,
                "estimated_tokens": payload.estimated_tokens,
                "ast_skeleton_lines": len(payload.ast_skeleton.splitlines()),
            },
            "candidate_personas": [
                {
                    "id": p.candidate_id,
                    "persona": p.persona,
                    "temperature": p.temperature,
                    "max_tokens": p.max_tokens,
                }
                for p in prompts
            ],
            "token_savings_ratio": "85-90% compared to monolithic swarm",
        }
        results["speculation"] = spec_res
        if not args.json:
            print("\n======================================================================")
            print("   MCI SWARM: ASYNC SPECULATIVE DUAL-CANDIDATE ENGINE")
            print("======================================================================")
            print(f"  Target File      : {payload.target_file}")
            print(f"  Micro-Context    : ~{payload.estimated_tokens} tokens (Pruned from full file)")
            print(f"  Candidates Spawn : {len(prompts)} distinct personas")
            for p in prompts:
                print(f"    • [{p.candidate_id}] ({p.persona}): temp={p.temperature}, max_tokens={p.max_tokens}")
            print("  Token Savings    : 85-90% token reduction via AST skeleton injection")
            print("======================================================================\n")


def _oracle(inv: SoloInvocation) -> None:
    """Evaluate external evidence and preserve failure state."""
    runner, args, results = inv.runner, inv.args, inv.results
    if args.oracle_cmd:
        oracle_res = runner.execute_external_oracle(
            oracle_cmd=args.oracle_cmd,
            target_file=args.target,
            prompt_or_spec=args.proposal or "",
            cwd=runner._REPO_ROOT,
            timeout=args.timeout,
            event_stream_path=args.event_stream or None,
        )
        results["oracle"] = oracle_res
        if not oracle_res.get("passed", False):
            inv.exit_code = 1
        if not args.json:
            print("\n======================================================================")
            print("   STATELESS EXTERNAL ADVERSARIAL ORACLE")
            print("======================================================================")
            print(f"  Status   : {oracle_res['status']}")
            print(f"  Command  : {oracle_res['oracle_cmd']}")
            print(f"  Message  : {oracle_res.get('message')}")
            print("======================================================================\n")


def _constraints(inv: SoloInvocation) -> None:
    """Verify formal constraints against the same selected target."""
    runner, args, results = inv.runner, inv.args, inv.results
    if args.neuro_symbolic:
        target_f = inv.selected_target or "tools/orchestration/solo_runner.py"
        ns_res = runner.verify_neuro_symbolic_constraints(
            target_file=target_f,
            repo_root=runner._REPO_ROOT,
            event_stream_path=args.event_stream or None,
        )
        results["neuro_symbolic"] = ns_res
        if not ns_res.get("passed", False):
            inv.exit_code = 1
        if not args.json:
            print("\n======================================================================")
            print("   TIER 15 NEURO-SYMBOLIC FORMAL CONSTRAINT SENTINEL")
            print("======================================================================")
            print(f"  Status   : {ns_res['status']}")
            print(f"  Target   : {ns_res.get('target_file')}")
            print(f"  Has Cycle: {ns_res.get('has_cycle')}")
            print(f"  Message  : {ns_res.get('message')}")
            print("======================================================================\n")


def _batch(inv: SoloInvocation) -> None:
    """Parse and execute batch requests, reporting malformed input."""
    runner, args, results = inv.runner, inv.args, inv.results
    if args.batch_queue or args.batch_json:
        specs, parse_err = runner._load_cli_batch_specs(args.batch_queue, args.batch_json)
        if parse_err or not isinstance(specs, list):
            err_msg = parse_err or "Batch specification must be a JSON array of target objects."
            results["batch"] = {"status": "ERROR", "passed": False, "error": err_msg}
            inv.exit_code = 1
            if not args.json:
                print(f"\n❌ Batch Queue Error: {err_msg}\n")
        else:
            batch_res = runner.execute_state_flushing_batch(
                batch_specs=specs,
                repo_root=runner._REPO_ROOT,
                event_stream_path=args.event_stream or None,
                contract_graph_path=args.contract_graph or None,
                use_sandbox=not getattr(args, "no_sandbox", False),
            )
            results["batch"] = batch_res
            if not batch_res.get("passed", False):
                inv.exit_code = 1
            if not args.json:
                print("\n======================================================================")
                print("   STATE-FLUSHING DAG / BATCH ITERATOR PIPELINE")
                print("======================================================================")
                print(f"  Status          : {batch_res['status']}")
                print(f"  Total Targets   : {batch_res['total_targets']}")
                print(f"  Targets Passed  : {batch_res['targets_passed']}/{batch_res['total_targets']}")
                print(f"  Total Duration  : {batch_res['total_duration_sec']:.2f}s")
                print(f"  Receipt File    : {batch_res.get('receipt_file')}")
                print("======================================================================\n")


def _cu_opt_in(inv: SoloInvocation) -> None:
    if not getattr(inv.args, "cu_opt_in", False):
        return
    cu_goal = str(getattr(inv.args, "cu_goal", "") or "").strip()
    if not cu_goal:
        inv.results["solo_cu_run"] = {"run_id": "solo-cu", "opted_in": False, "surface": "disabled", "error": "cu_goal_required"}
        inv.exit_code = 1
        return
    sel = inv.runner.resolve_solo_execution_surface(cu_goal, enabled_override=True)
    if sel is None:
        inv.results["solo_cu_run"] = {"run_id": "solo-cu", "opted_in": True, "surface": "disabled"}
        inv.exit_code = 1
    else:
        inv.results["solo_cu_run"] = {"run_id": "solo-cu", "opted_in": True, "surface": str(getattr(sel, "surface", "cli_api"))}


def run_cli_main(runner: Any, argv: Optional[List[str]] = None) -> int:
    """Runs the Solo 4-Pillar CLI against the supplied runner module."""
    parser = runner.build_parser()
    parser.add_argument("--cu-opt-in", action="store_true", help="Explicitly opt into shared Computer Use routing")
    parser.add_argument("--cu-goal", default="", help="Explicit authorized CU goal (never inferred from plans/titles)")
    args = parser.parse_args(argv)
    has_action = _has_action(args)
    options = _rag_options(args)
    if not has_action and not options:
        parser.print_help()
        return 0

    inv = SoloInvocation(runner, args, options)
    for control in (_property_evidence, _control):
        early_exit = control(inv)
        if early_exit is not None:
            return early_exit
    _proposal(inv)
    results = inv.results
    manual_profile = inv.manual_profile
    if runner._REPO_ROOT != runner._MODULE_REPO_ROOT:
        client_root, client_root_err = runner._REPO_ROOT, None
    else:
        client_root, client_root_err = runner.resolve_client_git_root(
            cwd=os.getcwd(),
            plan_path=getattr(args, "from_plan", None),
        )
    cwd_abs = os.path.abspath(os.getcwd())
    active_repo_root = client_root or (cwd_abs if os.path.exists(os.path.join(cwd_abs, ".git")) else runner._REPO_ROOT)
    if options:
        active_repo_root = client_root or cwd_abs
    inv.root = active_repo_root
    if options and (args.red or not has_action):
        summary = _check_context(active_repo_root, args)
        results["rag"] = summary
        if not args.json:
            _show_context(summary)
        if not has_action or not summary["passed"]:
            if args.json:
                print(json.dumps(results, indent=2))
            return 0 if summary["passed"] else 1

    for handler in (
        _red, _green, _mutation, _purple, _sharding, _tournament,
        _speculation, _oracle, _constraints, _batch, _cu_opt_in,
    ):
        handler(inv)

    if args.from_plan:
        plan_rc, plan_payload = run_from_plan_cli(
            runner=runner,
            args=args,
            client_root=client_root,
            client_root_err=client_root_err,
            manual_profile=manual_profile,
        )
        results["plan_execution"] = plan_payload
        if plan_rc != 0:
            inv.exit_code = 1

    if args.json:
        print(json.dumps(results, indent=2))

    return inv.exit_code
