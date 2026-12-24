#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""CLI Orchestrator for /debug, /manual, /ship, and /teamwork workflow subcommands."""

from __future__ import annotations

import argparse
import hashlib
import hmac
import ast
from contextlib import redirect_stdout
from dataclasses import asdict, dataclass
from enum import Enum
import io
import json
import os
import re
import sys
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple, Union

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_TOOLS_ROOT = os.path.dirname(_SCRIPT_DIR)
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.core.state_machine import build_state_envelope


class ShipDodStatus(str, Enum):
    """Canonical DoD verification statuses inside /ship workflow."""

    SKIPPED = "SKIPPED"
    FAILED = "FAILED"
    PARTIAL = "PARTIAL"
    VERIFIED = "VERIFIED"
    VERIFIED_REUSED = "VERIFIED_REUSED"


_SHIP_WORKFLOW_TRANSITIONS: Dict[str, Tuple[str, ...]] = {
    "review_gate": ("dod_gate",),
    "dod_gate": ("release_approval",),
    "release_approval": ("shipped",),
    "shipped": (),
}


def _build_ship_envelope(stage: str, blocked_reason: Optional[str] = None) -> Dict[str, object]:
    rec_map = {
        "review_gate": "Obtain an APPROVED signed /review receipt before running /ship.",
        "dod_gate": "Resolve failing or incomplete DoD quality gates before shipping.",
        "release_approval": "Complete HITL --approver sign-off and plan harvesting.",
        "shipped": "Release closure completed.",
    }
    return build_state_envelope(
        machine="ship_workflow",
        current_state=stage,
        transitions=_SHIP_WORKFLOW_TRANSITIONS,
        terminal_states=("shipped",),
        blocked_reason=blocked_reason,
        recommended_action=rec_map.get(stage),
    ).to_dict()


def _resolve_repo_path(path_value: str, repo_root: str) -> str:
    if os.path.isabs(path_value):
        return path_value
    return os.path.join(os.path.abspath(repo_root), path_value)


def _classify_debug_flakiness(
    test_cmd: str,
    flaky_runs: int,
    target_test_ids: Tuple[str, ...] = (),
    target_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Classifies flaky vs deterministic failures using historical SQLite telemetry or bounded repeat runs."""
    from tools.core.cache_resolver import get_flaky_telemetry
    from tools.lint.flaky_detector import calculate_flakiness, pytest_run_error, run_command

    runs: List[bool] = []
    if flaky_runs > 0 and test_cmd.strip():
        capped_runs = min(int(flaky_runs), 5)
        for _ in range(capped_runs):
            try:
                rc, _, error, _ = run_command(test_cmd, timeout=60, cwd=target_dir)
            except (OSError, ValueError) as exc:
                return {**calculate_flakiness(runs), "source": "repeat_runs", "status": "RUN_ERROR", "error": str(exc)}
            if rc < 0:
                return {
                    **calculate_flakiness(runs), "source": "repeat_runs",
                    "status": "RUN_ERROR", "error": error or f"Runner exited with signal {-rc}",
                }
            runner_error = pytest_run_error(test_cmd, rc)
            if runner_error:
                return {
                    **calculate_flakiness(runs), "source": "repeat_runs",
                    "status": "RUN_ERROR", "error": runner_error, "runner_exit_code": rc,
                }
            runs.append(rc == 0)
        summary = calculate_flakiness(runs)
        if len(runs) == 1:
            summary["status"] = "INSUFFICIENT_OBSERVATIONS"
        return {**summary, "source": "repeat_runs"}

    telemetry = get_flaky_telemetry(days=30, min_runs=2, threshold=0.15)
    tokens = {t.strip().lower() for t in target_test_ids if t and t.strip()}
    for tok in re.findall(r"[A-Za-z0-9_.\-/\\]+(?:::[A-Za-z0-9_.\[\]]+)+|[A-Za-z0-9_.\-/\\]+\.(?:py|ts|js|groovy)", test_cmd or ""):
        tokens.add(tok.replace("\\", "/").lower())
    matched = [
        rec for rec in (telemetry if isinstance(telemetry, list) else [])
        if isinstance(rec, dict) and tokens and str(rec.get("test_id", "")).replace("\\", "/").lower() in tokens
    ][:5]
    return {
        "source": "historical_telemetry",
        "status": "FLAKY_HISTORY_FOUND" if matched else "NO_DATA",
        "quarantine": bool(matched),
        "records": matched,
    }


@dataclass(frozen=True)
class DiagnosticFeedback:
    """Immutable /debug feedback receipt bound to a QA run, case and evidence digest."""

    run_id: str
    case_id: str
    evidence_digest: str
    label: str
    reviewer: str
    triage_id: str = ""
    supersedes: str | None = None
    persisted: bool = False
    status: str = "proposal_only"
    flakiness_state: str = "insufficient"
    proposal: Optional[Dict[str, Any]] = None
    reproduction_run_id: Optional[str] = None
    runner_invocations: int = 0


def _record_debug_reproduction(
    root: Any,
    *,
    env: str,
    revision: str,
    principal: Any,
    repro_results: Sequence[Dict[str, Any]],
) -> str:
    from tools.orchestration import qa_workflow_bridge as bridge
    from tools.orchestration.qa_case import canonical_project_id

    ingested = bridge.ingest_workflow_evidence(
        root,
        principal=principal,
        project=canonical_project_id(root),
        env=env,
        revision=revision,
        producer="debug",
        trust="local",
        phase="reproduce",
        purpose="reproduce",
        receipt_ref="debug-reproduction",
        results=list(repro_results),
        exclude_from_product_stats=True,
    )
    return str(ingested["run_id"])


def _resolve_debug_proposal(rev: Dict[str, Any], cluster_id: Optional[str], case_id: Optional[str]) -> Tuple[Optional[Dict[str, Any]], str, str]:
    diagnoses = rev.get("diagnoses") or []
    clu = None
    if cluster_id is not None:
        clu = next((d for d in diagnoses if d.get("cluster_id") == cluster_id), None)
    elif case_id is not None:
        clu = next((d for d in diagnoses if case_id in (d.get("case_ids") or ())), None)
    if clu is None:
        return None, "", "insufficient"
    dx = clu.get("diagnosis") or {}
    return dict(dx), str(clu.get("cluster_id") or ""), str(dx.get("flakiness_state") or "insufficient")


def _build_debug_fb_result(
    *,
    run_id: str,
    case_id: Optional[str],
    evidence_digest: str,
    label: str,
    reviewer: str,
    status: str,
    flakiness_state: str = "insufficient",
    proposal: Optional[Dict[str, Any]] = None,
    repro_id: Optional[str] = None,
    triage_id: str = "",
    supersedes: Optional[str] = None,
    persisted: bool = False,
    runner_invocations: int = 0,
) -> DiagnosticFeedback:
    return DiagnosticFeedback(
        run_id=str(run_id or ""),
        case_id=str(case_id or ""),
        evidence_digest=evidence_digest,
        label=label,
        reviewer=str(reviewer or ""),
        triage_id=triage_id,
        supersedes=supersedes,
        persisted=persisted,
        status=status,
        flakiness_state=flakiness_state,
        proposal=proposal,
        reproduction_run_id=repro_id,
        runner_invocations=runner_invocations,
    )


def submit_debug_qa_feedback(
    target_dir: str = ".",
    *,
    run_id: str,
    test_path: Optional[str] = None,
    case_id: Optional[str] = None,
    cluster_id: Optional[str] = None,
    label: Optional[str] = None,
    reviewer: str = "",
    confirmed: bool = False,
    supersedes: Optional[str] = None,
    principal: Optional[Any] = None,
    reproduce_results: Optional[Sequence[Dict[str, Any]]] = None,
) -> DiagnosticFeedback:
    """Read a bound failing run and submit only confirmed diagnoses through qa_platform.record_triage."""
    from pathlib import Path
    from tools.orchestration import qa_platform as qp
    from tools.orchestration import qa_workflow_bridge as bridge

    root = Path(target_dir or ".").resolve()
    eff_principal = principal or bridge.WorkflowPrincipal(workflow="debug", rights=frozenset({"read"}))
    bridge.check_right(eff_principal, "annotate" if confirmed else "read")
    try:
        rev = qp.review(root, run_id)
    except (ValueError, OSError):
        return _build_debug_fb_result(
            run_id=run_id, case_id=case_id, evidence_digest="", label=str(label or ""),
            reviewer=reviewer, status="missing_evidence", runner_invocations=bridge.get_runner_invocations(),
        )
    evidence_digest = str(rev.get("payload_digest") or "")
    proposal, resolved_cluster, flakiness_state = _resolve_debug_proposal(rev, cluster_id, case_id)
    repro_id = _record_debug_reproduction(
        root, env=str(rev.get("env") or "local"), revision=str(rev.get("revision") or "unknown"),
        principal=eff_principal, repro_results=reproduce_results,
    ) if reproduce_results else None
    inv = bridge.get_runner_invocations()
    if cluster_id is not None and not resolved_cluster:
        return _build_debug_fb_result(
            run_id=run_id, case_id=case_id, evidence_digest=evidence_digest, label=str(label or ""),
            reviewer=reviewer, status="missing_evidence", flakiness_state=flakiness_state,
            repro_id=repro_id, runner_invocations=inv,
        )
    if not confirmed or not label:
        return _build_debug_fb_result(
            run_id=run_id, case_id=case_id, evidence_digest=evidence_digest,
            label=str(label or (proposal or {}).get("category") or "unknown"),
            reviewer=reviewer, status="proposal_only", flakiness_state=flakiness_state,
            proposal=proposal, repro_id=repro_id, runner_invocations=inv,
        )
    if label not in ("defect", "flaky", "environment", "product", "automation", "data"):
        return _build_debug_fb_result(
            run_id=run_id, case_id=case_id, evidence_digest=evidence_digest, label=label,
            reviewer=reviewer, status="unsupported_or_unknown", flakiness_state=flakiness_state,
            proposal=proposal, repro_id=repro_id, runner_invocations=inv,
        )
    triage_obj, rec = qp.record_triage(
        root, run_id, test=test_path if not resolved_cluster else None,
        case_id=case_id if not resolved_cluster else None,
        cluster_id=resolved_cluster or cluster_id, label=label, reviewer=reviewer,
        supersedes=supersedes, trusted=True, source="debug_workflow", evidence_digest=evidence_digest,
    )
    return _build_debug_fb_result(
        run_id=run_id, case_id=case_id, evidence_digest=evidence_digest, label=triage_obj.label,
        reviewer=triage_obj.reviewer, triage_id=str(rec.get("triage_id") or ""),
        supersedes=triage_obj.supersedes, persisted=True, status="confirmed",
        flakiness_state=flakiness_state, proposal=proposal, repro_id=repro_id, runner_invocations=inv,
    )


def _attach_debug_qa_feedback(
    out_payload: Dict[str, Any],
    abs_dir: str,
    qa_run_id: Optional[str],
    qa_test_path: Optional[str],
    qa_case_id: Optional[str],
    qa_cluster_id: Optional[str],
    qa_label: Optional[str],
    qa_confirmed: bool,
    qa_reviewer: str,
    qa_supersedes: Optional[str],
    qa_principal: Optional[Any],
    qa_reproduce_results: Optional[Sequence[Dict[str, Any]]],
) -> None:
    if not qa_run_id:
        return
    fb_dto = submit_debug_qa_feedback(
        abs_dir,
        run_id=qa_run_id,
        test_path=qa_test_path,
        case_id=qa_case_id,
        cluster_id=qa_cluster_id,
        label=qa_label,
        reviewer=qa_reviewer,
        confirmed=qa_confirmed,
        supersedes=qa_supersedes,
        principal=qa_principal,
        reproduce_results=qa_reproduce_results,
    )
    out_payload["qa_feedback"] = asdict(fb_dto)


def _parse_debug_junit(
    junit_xml: Optional[str],
    xml_path: Optional[str],
    abs_dir: str,
    raw_sig: str,
) -> Tuple[List[Dict[str, Any]], Optional[str], Optional[Dict[str, Any]]]:
    import xml.etree.ElementTree as ET
    from tools.core.safe_xml import safe_parse
    from tools.report.pinpoint_failure import parse_failures

    xml_failures: List[Dict[str, Any]] = []
    junit_parse_error: Optional[str] = None
    if junit_xml and xml_path and not os.path.isfile(xml_path):
        err_msg = f"JUnit XML file not found: {xml_path}"
        return [], err_msg, {
            "workflow": "debug", "passed": False, "status": "INVALID_JUNIT_XML",
            "target_dir": abs_dir, "junit_parse_error": err_msg, "error": err_msg,
        }
    if xml_path and os.path.isfile(xml_path):
        try:
            safe_parse(xml_path)
        except (ET.ParseError, OSError) as exc:
            junit_parse_error = f"Malformed JUnit XML ({xml_path}): {exc}"
        if junit_parse_error is None:
            with redirect_stdout(io.StringIO()):
                parsed = parse_failures(xml_path)
                xml_failures = list(parsed) if isinstance(parsed, list) else []
    if junit_parse_error and not raw_sig:
        return [], junit_parse_error, {
            "workflow": "debug", "passed": False, "status": "INVALID_JUNIT_XML",
            "target_dir": abs_dir, "junit_parse_error": junit_parse_error,
            "junit_failures_count": 0, "error": junit_parse_error,
        }
    return xml_failures, junit_parse_error, None


def _lookup_debug_cache(raw_sig: str, fingerprint: str, query_cache: bool) -> Dict[str, Any]:
    from tools.core.cache_resolver import get_failed_fixes, query_solution

    lookup: Dict[str, Any] = {"enabled": bool(query_cache), "solution": None, "known_failed_fixes": []}
    if query_cache and raw_sig:
        with redirect_stdout(io.StringIO()):
            sol = query_solution(raw_sig)
            failed_fixes = get_failed_fixes(fingerprint)
        lookup["solution"] = sol
        lookup["known_failed_fixes"] = list(failed_fixes) if failed_fixes else []
    return lookup


def run_debug_workflow(
    target_dir: str = ".",
    error_signature: str = "",
    junit_xml: Optional[str] = None,
    test_cmd: str = "",
    flaky_runs: int = 0,
    query_cache: bool = True,
    qa_run_id: Optional[str] = None,
    qa_test_path: Optional[str] = None,
    qa_case_id: Optional[str] = None,
    qa_cluster_id: Optional[str] = None,
    qa_label: Optional[str] = None,
    qa_confirmed: bool = False,
    qa_reviewer: str = "",
    qa_supersedes: Optional[str] = None,
    qa_principal: Optional[Any] = None,
    qa_reproduce_results: Optional[Sequence[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Runs root-cause triage across pinpoint_failure, cache_resolver, flaky_detector, and auto_heal."""
    from tools.core.cache_resolver import compute_error_fingerprint
    from tools.heal.auto_heal import diagnose_and_plan_heal
    from tools.report.pinpoint_failure import extract_failed_locations, find_latest_report

    abs_dir = os.path.abspath(target_dir) if target_dir else os.path.abspath(".")
    raw_sig = error_signature.strip() if error_signature else ""
    xml_path = _resolve_repo_path(junit_xml, abs_dir) if junit_xml else find_latest_report(abs_dir)
    xml_failures, junit_parse_error, early_err = _parse_debug_junit(junit_xml, xml_path, abs_dir, raw_sig)
    if early_err is not None:
        return early_err
    if not raw_sig and xml_failures:
        first_fail = xml_failures[0]
        raw_sig = next((str(first_fail[k]) for k in ("message", "error", "test_name") if first_fail.get(k)), "")

    failed_locations = extract_failed_locations(raw_sig) if raw_sig else []
    anchor = failed_locations[0] if failed_locations else ""
    err_type = raw_sig.split(":", 1)[0].strip() if ":" in raw_sig else "RuntimeFailure"
    fingerprint = compute_error_fingerprint(err_type, raw_sig, anchor) if raw_sig else ""
    cache_lookup = _lookup_debug_cache(raw_sig, fingerprint, query_cache)
    xml_test_ids = tuple(
        str(item.get("test_name") or item.get("name") or "")
        for item in xml_failures
        if isinstance(item, dict) and (item.get("test_name") or item.get("name"))
    )
    flaky_triage = _classify_debug_flakiness(test_cmd, flaky_runs, xml_test_ids, target_dir=abs_dir)
    if flaky_triage["status"] == "RUN_ERROR":
        return {
            "workflow": "debug", "passed": False, "status": "REPEAT_RUN_ERROR",
            "target_dir": abs_dir, "error": flaky_triage["error"], "flaky_triage": flaky_triage,
        }
    failure_info = (
        {"error_signature": raw_sig, "error_fingerprint": fingerprint, "locations": failed_locations}
        if raw_sig else None
    )
    with redirect_stdout(io.StringIO()):
        heal_diag = diagnose_and_plan_heal(
            target_dir=abs_dir, junit_xml_path=None if junit_parse_error else xml_path, failure_info=failure_info,
        )
    out_payload: Dict[str, Any] = {
        "workflow": "debug", "passed": junit_parse_error is None,
        "status": "TRIAGED" if (raw_sig or xml_failures) else "CLEAN_NO_FAILURES",
        "target_dir": abs_dir, "error_fingerprint": fingerprint, "failed_locations": failed_locations,
        "junit_failures_count": len(xml_failures), "cache_lookup": cache_lookup,
        "flaky_triage": flaky_triage,
        "auto_heal_diagnosis": heal_diag if isinstance(heal_diag, dict) else {"status": "UNKNOWN"},
    }
    if junit_parse_error:
        out_payload["junit_parse_error"] = junit_parse_error
    _attach_debug_qa_feedback(
        out_payload, abs_dir, qa_run_id, qa_test_path, qa_case_id, qa_cluster_id,
        qa_label, qa_confirmed, qa_reviewer, qa_supersedes, qa_principal, qa_reproduce_results,
    )
    return out_payload


def _query_checklist_surface(
    fields_csv: str,
    invariants_csv: str = "",
) -> Tuple[Dict[str, Any], List[str], Dict[str, Any], List[str]]:
    from tools.manual.checklist_query import query_checklist

    raw_fields = [f.strip() for f in (fields_csv or "").split(",") if f.strip()]
    raw_invariants = [i.strip() for i in (invariants_csv or "").split(",") if i.strip()]
    if not raw_fields and not raw_invariants:
        return {}, [], {}, []
    result = query_checklist(
        fields=raw_fields or None,
        invariants=raw_invariants or None,
    )
    fields = {item["code"]: item for item in result["fields"]}
    invariants = {item["code"]: item for item in result["invariants"]}
    return fields, result["invalid_fields"], invariants, result["invalid_invariants"]


def _normalize_manual_targets(
    target_path: Optional[Union[str, Sequence[str]]],
) -> Tuple[str, ...]:
    """Normalizes single string or multi-file sequence --target values into a clean tuple."""
    if target_path is None:
        return ()
    if isinstance(target_path, str):
        cleaned = target_path.strip()
        return (cleaned,) if cleaned else ()
    items: List[str] = []
    for entry in target_path:
        cleaned = str(entry or "").strip()
        if cleaned:
            items.append(cleaned)
    return tuple(dict.fromkeys(items))


_MANUAL_MODE_REQUIRED_INPUTS: Dict[str, Tuple[str, ...]] = {
    "red": ("spec",),
    "green": ("spec", "target"),
    "mutation": ("spec", "target"),
    "full": ("spec", "target"),
    "audit": ("spec", "target"),
}


def _collect_missing_manual_phases(norm_mode: str, missing_inputs: List[str]) -> List[str]:
    """Maps missing CLI inputs to blocked manual QA verification phases."""
    if norm_mode == "full":
        if "--spec" in missing_inputs:
            return ["manual_red", "manual_green", "spec_mutation"]
        if "--target" in missing_inputs:
            return ["manual_green", "spec_mutation"]
        return []
    phase_by_mode = {
        "red": "manual_red",
        "green": "manual_green",
        "mutation": "spec_mutation",
    }
    return [phase_by_mode.get(norm_mode, "delivery_audit")]


def _run_manual_openapi_reconcile(
    abs_openapi: str,
    abs_spec: str,
) -> Tuple[bool, Dict[str, Any]]:
    """Reconciles BRD/Story text (.md/.docx/.xlsx/.pdf) against an OpenAPI/Swagger schema."""
    from tools.api.spec_reconciler import SpecReconciler
    from tools.orchestration.goldfish_review import read_bounded_spec_document

    spec_text, read_err, _ = read_bounded_spec_document(abs_spec)
    if spec_text is None:
        return False, {"error": read_err or f"Unable to read specification: {abs_spec}"}
    try:
        reconciler = SpecReconciler(abs_openapi, spec_text)
        report = reconciler.reconcile()
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        return False, {"error": f"OpenAPI reconciliation failed: {exc}"}
    discrepancies = list(report.get("discrepancies") or [])
    return True, {
        "openapi_path": abs_openapi,
        "endpoint": report.get("path", "Unknown"),
        "method": report.get("method", "POST"),
        "schema_properties_count": int(report.get("schema_properties_count", 0) or 0),
        "alignment_score": report.get("alignment_score", "0%"),
        "discrepancies_count": len(discrepancies),
        "discrepancies": discrepancies,
    }


def _export_manual_suites_to_xlsx(
    abs_targets: Sequence[str],
    output_path: str,
    template_path: Optional[str] = None,
    sheet_name: Optional[str] = None,
) -> Tuple[bool, Dict[str, Any]]:
    """Exports one or more Markdown manual suites to styled or template-cloned .xlsx."""
    from tools.contrib.md_to_xlsx import create_styled_excel, parse_markdown_tables
    from tools.contrib.template_excel_exporter import (
        clone_and_export_template,
        parse_testcases_from_markdown,
    )

    md_targets = [p for p in abs_targets if p.lower().endswith(".md")]
    if not md_targets:
        return False, {"passed": False, "error": "Excel export requires at least one Markdown (.md) --target suite."}

    combined_parts: List[str] = []
    for p in md_targets:
        try:
            with open(p, "r", encoding="utf-8") as fh:
                combined_parts.append(fh.read())
        except OSError as exc:
            return False, {"passed": False, "error": f"Could not read Markdown target '{p}': {exc}"}
    combined_md = "\n\n".join(combined_parts)

    try:
        if template_path:
            if not os.path.isfile(template_path):
                return False, {"passed": False, "error": f"Excel template workbook not found: {template_path}"}
            rows = parse_testcases_from_markdown(combined_md)
            case_count = sum(1 for r in rows if r.get("type") == "case")
            if case_count == 0:
                return False, {"passed": False, "error": "No test case rows found in Markdown target for template export."}
            out_file = clone_and_export_template(
                rows=rows,
                output_path=output_path,
                template_path=template_path,
                target_sheet_name=sheet_name,
            )
            return True, {
                "passed": True,
                "output_path": os.path.abspath(out_file),
                "case_count": case_count,
                "used_template": True,
                "template_path": os.path.abspath(template_path),
            }

        tables = parse_markdown_tables(combined_md)
        if not tables:
            return False, {"passed": False, "error": "No Markdown test case table found for Excel export."}
        total = create_styled_excel(
            tables,
            output_path,
            sheet_name=sheet_name or "Test Cases",
            exclusive=True,
        )
        return True, {
            "passed": True,
            "output_path": os.path.abspath(output_path),
            "case_count": total,
            "used_template": False,
        }
    except (OSError, ValueError, RuntimeError) as exc:
        return False, {"passed": False, "error": f"Excel export failed: {exc}"}


def _prepare_manual_inputs(
    abs_root: str, norm_mode: str, spec_path: Optional[str], target_files: Sequence[str],
    openapi_path: Optional[str], checklist_fields: Any, checklist_invariants: Any,
    invalid_fields: Any, invalid_invariants: Any,
) -> Union[Dict[str, Any], Tuple[str, List[str], Optional[Dict[str, Any]]]]:
    from tools.orchestration.goldfish_review import review_file
    req_inputs = _MANUAL_MODE_REQUIRED_INPUTS[norm_mode]
    missing_inputs: List[str] = []
    if "spec" in req_inputs and not (spec_path and str(spec_path).strip()):
        missing_inputs.append("--spec")
    if "target" in req_inputs and not target_files:
        missing_inputs.append("--target")
    if missing_inputs:
        missing_phases = _collect_missing_manual_phases(norm_mode, missing_inputs)
        return {
            "workflow": "manual",
            "mode": norm_mode,
            "status": "MISSING_REQUIRED_INPUTS",
            "repo_root": abs_root,
            "checklist_fields": checklist_fields,
            "invalid_fields": invalid_fields,
            "checklist_invariants": checklist_invariants,
            "invalid_invariants": invalid_invariants,
            "missing_inputs": missing_inputs,
            "missing_phases": missing_phases,
            "passed": False,
            "error": f"Manual mode '{norm_mode}' requires {', '.join(missing_inputs)} (missing phases: {', '.join(missing_phases)}).",
        }

    goldfish_brd: Optional[Dict[str, Any]] = None
    abs_spec = ""
    if spec_path:
        abs_spec = _resolve_repo_path(spec_path, abs_root)
        if not os.path.isfile(abs_spec):
            return {
                "workflow": "manual",
                "passed": False,
                "mode": norm_mode,
                "checklist_fields": checklist_fields,
                "invalid_fields": invalid_fields,
                "checklist_invariants": checklist_invariants,
                "invalid_invariants": invalid_invariants,
                "error": f"Spec file not found: {abs_spec}",
            }
        with redirect_stdout(io.StringIO()):
            goldfish_brd = review_file(abs_spec, mode="brd")

    abs_targets: List[str] = []
    for target_entry in target_files:
        abs_target = _resolve_repo_path(target_entry, abs_root)
        if not os.path.isfile(abs_target):
            return {
                "workflow": "manual",
                "passed": False,
                "mode": norm_mode,
                "checklist_fields": checklist_fields,
                "invalid_fields": invalid_fields,
                "checklist_invariants": checklist_invariants,
                "invalid_invariants": invalid_invariants,
                "goldfish_brd": goldfish_brd,
                "error": f"Target manual suite not found: {abs_target}",
            }
        abs_targets.append(abs_target)

    if openapi_path:
        abs_openapi = _resolve_repo_path(openapi_path, abs_root)
        if not os.path.isfile(abs_openapi):
            return {
                "workflow": "manual",
                "passed": False,
                "mode": norm_mode,
                "checklist_fields": checklist_fields,
                "invalid_fields": invalid_fields,
                "checklist_invariants": checklist_invariants,
                "invalid_invariants": invalid_invariants,
                "goldfish_brd": goldfish_brd,
                "error": f"OpenAPI schema file not found: {abs_openapi}",
            }
    return abs_spec, abs_targets, goldfish_brd


def _execute_manual_phases(
    payload: Dict[str, Any], norm_mode: str, spec_path: Optional[str], target_files: Tuple[str, ...],
    abs_root: str, milestone_id: str, linter_profile: Optional[str], strict_semantic: bool,
    threshold: float,
) -> bool:
    from tools.manual.manual_pipeline_adapter import (
        certify_manual_red_phase,
        run_spec_mutation_audit,
        verify_manual_green_phase,
    )
    overall_passed = True
    if norm_mode in ("red", "full") and spec_path:
        red_dto = certify_manual_red_phase(
            spec_path=spec_path,
            milestone_id=milestone_id,
            repo_root=abs_root,
        )
        red_res = asdict(red_dto)
        payload["manual_red"] = red_res
        overall_passed = overall_passed and (red_dto.status == "CERTIFIED_RED")

    if norm_mode in ("green", "full") and spec_path and target_files:
        green_dto = verify_manual_green_phase(
            spec_path=spec_path,
            tc_files=target_files,
            milestone_id=milestone_id,
            repo_root=abs_root,
            linter_profile=linter_profile,
            strict_semantic=strict_semantic,
        )
        green_res = asdict(green_dto)
        payload["manual_green"] = green_res
        overall_passed = overall_passed and bool(green_dto.passed)

    if norm_mode in ("mutation", "full") and spec_path and target_files:
        mut_dto = run_spec_mutation_audit(
            spec_path=spec_path,
            tc_files=target_files,
            repo_root=abs_root,
            threshold=threshold,
            milestone_id=milestone_id,
        )
        mut_res = asdict(mut_dto)
        payload["spec_mutation"] = mut_res
        overall_passed = overall_passed and bool(mut_dto.passed)

    if norm_mode == "full":
        missing_full = [k for k in ("manual_red", "manual_green", "spec_mutation") if k not in payload]
        if missing_full:
            payload["missing_phases"] = missing_full
            overall_passed = False
    return overall_passed


def _record_manual_review(
    review_audit: Any, abs_root: str, target_files: Sequence[str],
) -> Dict[str, Any]:
    from tools.orchestration.plan_review_auditor import (
        CallerCompatibilityDTO,
        compute_review_verdict,
        sign_and_write_review_receipt,
    )

    verdict, review_passed, _ = compute_review_verdict(list(review_audit.findings), strict=False)
    must_cnt = sum(1 for f in review_audit.findings if f.get("severity") == "Must fix")
    should_cnt = sum(1 for f in review_audit.findings if f.get("severity") == "Should fix")
    nice_cnt = sum(1 for f in review_audit.findings if f.get("severity") == "Nice to have")
    receipt_out = os.path.join(abs_root, "reports", "code_review_receipt.json")
    signed = sign_and_write_review_receipt(
        receipt_path=receipt_out,
        repo_root=abs_root,
        verdict=verdict,
        passed=review_passed and bool(review_audit.passed),
        target_scope="manual",
        files_changed=len(target_files) + 1,
        must_fix_count=must_cnt,
        should_fix_count=should_cnt,
        nice_to_have_count=nice_cnt,
        plan_reconciliation=None,
        solo_provenance=None,
        caller_compatibility=CallerCompatibilityDTO((), (), (), (), True),
    )
    return {
        "profile": "manual",
        "verdict": verdict,
        "passed": bool(review_passed and review_audit.passed),
        "must_fix_count": must_cnt,
        "should_fix_count": should_cnt,
        "findings_count": len(review_audit.findings),
        "receipt_path": receipt_out,
        "receipt_hmac": getattr(signed, "receipt_hmac", ""),
    }


def _reconcile_manual_api(
    payload: Dict[str, Any], abs_root: str, openapi_path: str, abs_spec: str,
) -> bool:
    abs_openapi = _resolve_repo_path(openapi_path, abs_root)
    ok_api, api_res = _run_manual_openapi_reconcile(abs_openapi, abs_spec)
    payload["openapi_reconciliation"] = api_res
    if not ok_api:
        payload["error"] = api_res.get("error", "OpenAPI reconciliation failed.")
    return ok_api


def _export_manual_result(
    payload: Dict[str, Any], abs_root: str, abs_targets: List[str], export_xlsx_path: str,
    template_path: Optional[str], sheet_name: Optional[str],
) -> bool:
    abs_out_xlsx = _resolve_repo_path(export_xlsx_path, abs_root)
    abs_tpl = _resolve_repo_path(template_path, abs_root) if template_path else None
    ok_xlsx, xlsx_res = _export_manual_suites_to_xlsx(
        abs_targets=abs_targets,
        output_path=abs_out_xlsx,
        template_path=abs_tpl,
        sheet_name=sheet_name,
    )
    payload["xlsx_export"] = xlsx_res
    if not ok_xlsx:
        payload["error"] = xlsx_res.get("error", "Excel export failed.")
    return ok_xlsx


def _manual_lookup(
    abs_root: str, norm_mode: str, checklist_fields: Any, checklist_invariants: Any,
    invalid_fields: Any, invalid_invariants: Any,
) -> Dict[str, Any]:
    has_any_valid = bool(checklist_fields or checklist_invariants)
    has_any_invalid = bool(invalid_fields or invalid_invariants)
    status = "CHECKLIST_LOOKUP_ONLY"
    if has_any_invalid:
        status = "CHECKLIST_PARTIAL_MATCH" if has_any_valid else "CHECKLIST_NO_MATCH"
    return {
        "workflow": "manual",
        "mode": norm_mode,
        "status": status,
        "repo_root": abs_root,
        "checklist_fields": checklist_fields,
        "invalid_fields": invalid_fields,
        "checklist_invariants": checklist_invariants,
        "invalid_invariants": invalid_invariants,
        "goldfish_brd": None,
        "passed": not has_any_invalid,
    }


def _classify_manual_trace_entry(
    entry: Dict[str, Any],
    local_project: str,
    safe_id_re: re.Pattern[str],
    trace_cls: Any,
    links: List[Any],
    unmapped: List[Dict[str, Any]],
    ambiguous: List[Dict[str, Any]],
    rejected: List[Dict[str, Any]],
) -> None:
    req_id = str(entry.get("requirement_id") or "").strip()
    manual_id = str(entry.get("manual_case_id") or "").strip()
    if not req_id or not manual_id:
        rejected.append({"requirement_id": req_id, "manual_case_id": manual_id, "reason": "missing_identifier"})
        return
    candidates = entry.get("candidates")
    if isinstance(candidates, (list, tuple)) and len(candidates) > 1:
        ambiguous.append({"requirement_id": req_id, "manual_case_id": manual_id, "candidates": list(candidates)})
        return
    keys = entry.get("case_keys") or []
    if not keys:
        unmapped.append({"requirement_id": req_id, "manual_case_id": manual_id, "reason": "missing_case_key"})
        return
    for key in keys:
        proj = str(getattr(key, "project", ""))
        cid = str(getattr(key, "case_id", ""))
        rev = str(getattr(key, "revision", "") or "unknown")
        if proj != local_project:
            rejected.append({"requirement_id": req_id, "manual_case_id": manual_id, "case_id": cid, "reason": "foreign_project"})
        elif not safe_id_re.fullmatch(cid):
            rejected.append({"requirement_id": req_id, "manual_case_id": manual_id, "case_id": cid, "reason": "invalid_case_id"})
        else:
            links.append(trace_cls(project=proj, manual_case_id=manual_id, case_id=cid, requirement_id=req_id, revision=rev))


def reconcile_manual_automation_links(
    repo_root: str = ".",
    *,
    mapping: Optional[Sequence[Dict[str, Any]]] = None,
    approved: bool = False,
    principal: Optional[Any] = None,
    lookup: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Validate, optionally persist approved trace links, and query bidirectionally without changing manual verdicts."""
    from pathlib import Path
    from tools.orchestration import qa_workflow_bridge as bridge
    from tools.orchestration.qa_case import canonical_project_id

    root = Path(repo_root or ".").resolve()
    local_project = canonical_project_id(root)
    eff_principal = principal or bridge.WorkflowPrincipal(workflow="manual", rights=frozenset({"read"}))
    safe_id_re = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")

    links: List[Any] = []
    unmapped: List[Dict[str, Any]] = []
    ambiguous: List[Dict[str, Any]] = []
    rejected: List[Dict[str, Any]] = []
    for entry in mapping or ():
        _classify_manual_trace_entry(
            entry, local_project, safe_id_re, bridge.TraceLink, links, unmapped, ambiguous, rejected,
        )

    inserted = 0
    persisted = False
    if approved and links:
        saved = bridge.save_trace_links(root, principal=eff_principal, links=links, approved=True)
        inserted = int(saved["inserted"])
        persisted = True
    elif approved:
        bridge.check_right(eff_principal, "link")

    found: List[Dict[str, str]] = []
    if lookup:
        rows = bridge.lookup_trace_links(
            root,
            principal=eff_principal,
            project=lookup.get("project"),
            manual_case_id=lookup.get("manual_case_id"),
            case_id=lookup.get("case_id"),
            requirement_id=lookup.get("requirement_id"),
        )
        found = [asdict(row) for row in rows]
    return {
        "project": local_project,
        "persisted": persisted,
        "inserted": inserted,
        "links_valid": len(links),
        "unmapped": unmapped,
        "ambiguous": ambiguous,
        "rejected": rejected,
        "lookup": found,
        "runner_invocations": bridge.get_runner_invocations(),
    }


def _attach_manual_trace(
    payload: Dict[str, Any], abs_root: str, mapping: Optional[Sequence[Dict[str, Any]]],
    approved: bool, lookup: Optional[Dict[str, str]], principal: Optional[Any],
) -> Dict[str, Any]:
    if mapping is not None or lookup is not None:
        payload["qa_traceability"] = reconcile_manual_automation_links(
            abs_root, mapping=mapping, approved=approved, principal=principal, lookup=lookup,
        )
    return payload


def run_manual_workflow(
    repo_root: str = ".", spec_path: Optional[str] = None,
    target_path: Optional[Union[str, Sequence[str]]] = None,
    fields_csv: str = "", invariants_csv: str = "", mode: str = "audit",
    milestone_id: str = "M1", threshold: float = 80.0, linter_profile: Optional[str] = None,
    strict_semantic: bool = False, plan_path: Optional[str] = None, strict_solo: bool = False,
    enforce_brd_score: bool = False, openapi_path: Optional[str] = None,
    export_xlsx_path: Optional[str] = None, template_path: Optional[str] = None,
    sheet_name: Optional[str] = None, run_review: bool = False,
    trace_mapping: Optional[Sequence[Dict[str, Any]]] = None,
    approve_trace_links: bool = False, trace_lookup: Optional[Dict[str, str]] = None,
    qa_principal: Optional[Any] = None,
) -> Dict[str, Any]:
    """Runs Manual QA BRD audit, 25-field/invariant checklist query, OpenAPI reconciliation, RTM audit, spec mutation, XLSX export & manual review."""
    from tools.manual.manual_pipeline_adapter import audit_manual_delivery

    abs_root = os.path.abspath(repo_root or ".")
    norm_mode = (mode or "audit").strip().lower()
    if norm_mode not in _MANUAL_MODE_REQUIRED_INPUTS:
        return {"workflow": "manual", "passed": False, "error": f"Unsupported manual mode: {mode}"}

    target_files = _normalize_manual_targets(target_path)
    checklist_fields, invalid_fields, checklist_invariants, invalid_invariants = _query_checklist_surface(
        fields_csv, invariants_csv,
    )
    has_checklist_query = bool(
        checklist_fields or invalid_fields or checklist_invariants or invalid_invariants
    )
    if norm_mode == "audit" and not spec_path and not target_files and has_checklist_query:
        lookup_payload = _manual_lookup(abs_root, norm_mode, checklist_fields, checklist_invariants, invalid_fields, invalid_invariants)
        return _attach_manual_trace(lookup_payload, abs_root, trace_mapping, approve_trace_links, trace_lookup, qa_principal)

    inputs = _prepare_manual_inputs(
        abs_root, norm_mode, spec_path, target_files, openapi_path, checklist_fields,
        checklist_invariants, invalid_fields, invalid_invariants,
    )
    if isinstance(inputs, dict):
        return inputs
    abs_spec, abs_targets, goldfish_brd = inputs
    payload: Dict[str, Any] = {
        "workflow": "manual",
        "mode": norm_mode,
        "repo_root": abs_root,
        "checklist_fields": checklist_fields,
        "invalid_fields": invalid_fields,
        "checklist_invariants": checklist_invariants,
        "invalid_invariants": invalid_invariants,
        "goldfish_brd": goldfish_brd,
    }
    overall_passed = not (invalid_fields or invalid_invariants)
    if enforce_brd_score and goldfish_brd is not None:
        overall_passed = overall_passed and bool(goldfish_brd.get("passed", False))

    if openapi_path and abs_spec:
        api_passed = _reconcile_manual_api(payload, abs_root, openapi_path, abs_spec)
        overall_passed = overall_passed and api_passed

    phases_passed = _execute_manual_phases(
        payload, norm_mode, spec_path, target_files, abs_root, milestone_id,
        linter_profile, strict_semantic, threshold,
    )
    overall_passed = overall_passed and phases_passed

    def audit_delivery(verified_spec: str) -> Any:
        return audit_manual_delivery(
            repo_root=abs_root,
            plan_path=plan_path,
            changed_files=(verified_spec, *target_files),
            spec_path=verified_spec,
            milestone_id=milestone_id,
            strict_solo=strict_solo,
            linter_profile=linter_profile,
            strict_semantic=strict_semantic,
            threshold=threshold,
        )

    cached_audit_dto = None
    if norm_mode == "audit" and spec_path and target_files:
        cached_audit_dto = audit_delivery(spec_path)
        payload["delivery_audit"] = asdict(cached_audit_dto)
        overall_passed = overall_passed and bool(cached_audit_dto.passed)

    if export_xlsx_path and abs_targets:
        exported = _export_manual_result(payload, abs_root, abs_targets, export_xlsx_path, template_path, sheet_name)
        overall_passed = overall_passed and exported

    if run_review and spec_path and target_files:
        payload["manual_review"] = _record_manual_review(cached_audit_dto or audit_delivery(spec_path), abs_root, target_files)
        overall_passed = overall_passed and payload["manual_review"]["passed"]

    _attach_manual_trace(payload, abs_root, trace_mapping, approve_trace_links, trace_lookup, qa_principal)
    payload["passed"] = overall_passed
    return payload


def _verify_ship_review_receipt(abs_root: str, review_receipt_path: str, requested_plan: Optional[str] = None) -> Tuple[bool, Dict[str, Any]]:
    from tools.orchestration.plan_review_auditor import validate_ship_review_receipt_payload

    receipt_abs = _resolve_repo_path(review_receipt_path, abs_root)
    if not os.path.isfile(receipt_abs):
        return False, {
            "passed": False,
            "receipt_path": receipt_abs,
            "verdict": "MISSING",
            "error": f"Missing mandatory code review receipt at '{receipt_abs}'. Run /review first.",
        }
    try:
        with open(receipt_abs, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        return False, {
            "passed": False,
            "receipt_path": receipt_abs,
            "verdict": "INVALID",
            "error": f"Failed to read code review receipt: {exc}",
        }

    passed, gate_info = validate_ship_review_receipt_payload(data, repo_root=abs_root)
    if passed:
        from tools.orchestration.plan_review_auditor import verify_release_certificates
        evidence = verify_release_certificates(data,abs_root,requested_plan)
        if not evidence["passed"]:
            return False, dict(gate_info, passed=False, error=evidence["error"], receipt_path=receipt_abs)
        gate_info.update(evidence)
    gate_info["receipt_path"] = receipt_abs
    return passed, gate_info


def _cleanup_ship_worktrees(
    abs_root: str,
    cleanup_worktrees: Optional[List[str]],
    dry_run: bool,
) -> Dict[str, Any]:
    from tools.orchestration.worktree_manager import WorktreeManager

    mgr = WorktreeManager(repo_root=abs_root)
    active = mgr.list_worktrees()
    removed: List[str] = []
    skipped: List[Dict[str, str]] = []
    registered_paths = {os.path.realpath(wt.get("path", "")) for wt in active if wt.get("path")}
    root_real = os.path.realpath(abs_root)

    for raw_wt in cleanup_worktrees or []:
        wt_real = os.path.realpath(_resolve_repo_path(raw_wt, abs_root))
        if wt_real == root_real or root_real.startswith(wt_real + os.sep):
            skipped.append({"path": wt_real, "reason": "Protected primary repository root"})
            continue
        if wt_real not in registered_paths:
            if os.path.exists(wt_real):
                skipped.append({"path": wt_real, "reason": "Not a registered secondary git worktree"})
            continue
        if dry_run:
            skipped.append({"path": wt_real, "reason": "Skipped in dry-run mode"})
            continue
        with redirect_stdout(io.StringIO()):
            ok, msg = mgr.cleanup_worktree(wt_real)
        if ok:
            removed.append(wt_real)
        else:
            skipped.append({"path": wt_real, "reason": msg})

    return {
        "active_count": len(active),
        "removed": removed,
        "skipped": skipped,
    }


def _ship_dod_hmac(payload: Dict[str, Any], key: bytes) -> str:
    raw = json.dumps(payload, sort_keys=True).encode()
    return hmac.new(key, raw, hashlib.sha256).hexdigest()


def _has_complete_ship_dod(detail: Any) -> bool:
    if not isinstance(detail, dict) or detail.get("verification_completeness") != "FULL_DOD":
        return False
    summary = detail.get("summary")
    return isinstance(summary, dict) and summary.get("skipped") == 0


def _read_ship_dod_evidence(
    path: str, repo_root: str, snapshot_digest: str, mode: str, tier: str,
) -> Optional[Dict[str, Any]]:
    from tools.orchestration.plan_review_auditor import get_receipt_hmac_key_readonly

    try:
        with open(_resolve_repo_path(path, repo_root), encoding="utf-8") as artifact:
            envelope = json.load(artifact)
        item = envelope["payload"]
        key = get_receipt_hmac_key_readonly(repo_root)
        if not key or not hmac.compare_digest(envelope["hmac"], _ship_dod_hmac(item, key)):
            return None
        scope = (item["repo_root"], item["snapshot_digest"], item["mode"], item["tier"])
        if scope != (os.path.realpath(repo_root), snapshot_digest, mode, tier):
            return None
        verification = item["verification"]
        if verification["passed"] is not True or not _has_complete_ship_dod(verification.get("detail")):
            return None
        return {**verification, "status": "VERIFIED_REUSED"}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _build_ship_sop(
    require_approval: bool,
) -> Any:
    from tools.core.sop_schema import QASOPWorkflow, SOPStageDefinition
    return QASOPWorkflow(
        sop_id="synapse_ship_closure_sop",
        version="2.0.0",
        title="Synapse /ship Closure SOP",
        description="Role-gated review -> DoD -> HITL approval -> ship closure pipeline",
        initial_stage="review_gate",
        final_stage="shipped",
        stages={
            "review_gate": SOPStageDefinition(
                "review_gate", "REVIEWER", "Verify signed /review receipt",
                ["snapshot_digest", "review_approved"], ["dod_gate"],
            ),
            "dod_gate": SOPStageDefinition(
                "dod_gate", "QA_GATEKEEPER", "Verify DoD quality gates",
                ["dod_status"], ["release_approval"], approval_required=bool(require_approval),
            ),
            "release_approval": SOPStageDefinition(
                "release_approval", "RELEASE_MANAGER", "Harvest debt, ADR and cleanup worktrees",
                ["harvest_ready"], ["shipped"],
            ),
            "shipped": SOPStageDefinition("shipped", "SHIP_AUTOMATION", "Closure completed", [], []),
        },
    )


def _ship_verification(
    abs_root: str, review_gate: Dict[str, Any], sop_rt: Any, plan_path: Optional[str],
    review_receipt_path: str, verify_mode: str, verify_tier: str, skip_verify: bool,
    dry_run: bool, dod_evidence: str, dod_evidence_out: str,
) -> Dict[str, Any]:
    from tools.core.verify_all import run_all_gates_detailed
    verify_summary: Dict[str, Any] = {"skipped": bool(skip_verify), "passed": None, "status": ShipDodStatus.SKIPPED.value}
    mode = (verify_mode or "hub").upper()
    tier = verify_tier or "impact"
    if dod_evidence:
        verified = _read_ship_dod_evidence(dod_evidence, abs_root, review_gate["snapshot_digest"], mode, tier)
        if verified is None:
            return {
                "workflow": "ship",
                "passed": False,
                "review_gate": review_gate,
                "state_envelope": _build_ship_envelope(sop_rt.current_stage, blocked_reason="DoD evidence is invalid or stale."),
                "error": "DoD evidence is invalid or stale.",
            }
        verify_summary = verified
    elif not skip_verify:
        with redirect_stdout(io.StringIO()):
            v_code, v_detail = run_all_gates_detailed(
                repo_root=abs_root,
                mode=mode,
                tier=tier,
            )
        complete = _has_complete_ship_dod(v_detail)
        status = (
            ShipDodStatus.FAILED.value
            if v_code != 0
            else (ShipDodStatus.VERIFIED.value if complete else ShipDodStatus.PARTIAL.value)
        )
        verify_summary = {
            "skipped": False, "exit_code": v_code, "detail": v_detail, "status": status,
            "passed": None if status == ShipDodStatus.PARTIAL.value else v_code == 0,
        }
        if v_code != 0:
            err_msg = f"DoD verification failed with exit code {v_code}; aborted harvest/cleanup."
            return {
                "workflow": "ship",
                "passed": False,
                "dry_run": bool(dry_run),
                "review_gate": review_gate,
                "verify_summary": verify_summary,
                "state_envelope": _build_ship_envelope(sop_rt.current_stage, blocked_reason=err_msg),
                "error": err_msg,
            }

    rechecked, latest_gate = _verify_ship_review_receipt(abs_root, review_receipt_path, plan_path)
    if (not rechecked or latest_gate.get("snapshot_digest") != review_gate.get("snapshot_digest")
            or latest_gate.get("certificates") != review_gate.get("certificates")):
        return {
            "workflow": "ship", "passed": False, "dry_run": bool(dry_run),
            "review_gate": latest_gate, "verify_summary": verify_summary,
            "error": "Approved review scope changed during DoD verification.",
        }

    if not dry_run and verify_summary["passed"] is not True:
        return {
            "workflow": "ship", "passed": False, "dry_run": False,
            "review_gate": review_gate, "verify_summary": verify_summary,
            "error": "Complete DoD verification is required before production harvest and cleanup.",
        }

    if dod_evidence_out and verify_summary["status"] == "PARTIAL":
        return {
            "workflow": "ship", "passed": False, "dry_run": bool(dry_run),
            "review_gate": review_gate, "verify_summary": verify_summary,
            "error": "Complete DoD verification is required to sign evidence.",
        }

    if dod_evidence_out and verify_summary["status"] == "VERIFIED":
        from tools.core.file_lock import locked_write
        from tools.orchestration.plan_review_auditor import _get_receipt_hmac_key

        proof = {
            "repo_root": os.path.realpath(abs_root), "snapshot_digest": review_gate["snapshot_digest"],
            "mode": mode, "tier": tier, "verification": verify_summary,
        }
        try:
            out = _resolve_repo_path(dod_evidence_out, abs_root)
            document = {"payload": proof, "hmac": _ship_dod_hmac(proof, _get_receipt_hmac_key(abs_root))}
            locked_write(out, json.dumps(document, indent=2) + "\n")
        except OSError as exc:
            return {"workflow": "ship", "passed": False, "error": f"Could not persist verified DoD evidence: {exc}"}
    return verify_summary


def _harvest_ship_plan(
    abs_root: str, plan_path: Optional[str], dry_run: bool, cleanup_worktrees: Optional[List[str]],
    approval_receipt_dict: Optional[Dict[str, Any]], review_gate: Dict[str, Any],
    verify_summary: Dict[str, Any], ship_sop: Any, sop_rt: Any,
) -> Dict[str, Any]:
    from tools.core.debt_harvester import run_debt_harvest
    from tools.design.plan_harvester import harvest_plan
    debt_res = run_debt_harvest(abs_root, as_json=True, return_payload=True)

    plan_harvest_info: Optional[Dict[str, Any]] = None
    plan_abs = None
    if plan_path:
        plan_abs = _resolve_repo_path(plan_path, abs_root)
        adr_dir = os.path.join(abs_root, "docs", "adr")
        with redirect_stdout(io.StringIO()):
            h_ok, h_msg, h_data = harvest_plan(
                plan_path=plan_abs,
                output_dir=adr_dir,
                dry_run=dry_run,
                repo_root=abs_root,
                cleanup_ephemeral=False,
                status="Accepted (DoD Certified)" if verify_summary["passed"] is True else "Accepted (DoD not verified)",
            )
        plan_harvest_info = {
            "passed": bool(h_ok),
            "message": h_msg,
            **(h_data if isinstance(h_data, dict) else {}),
        }
        if not h_ok:
            return {
                "workflow": "ship",
                "passed": False,
                "dry_run": bool(dry_run),
                "review_gate": review_gate,
                "verify_summary": verify_summary,
                "debt_harvest": debt_res,
                "plan_harvest": plan_harvest_info,
                "error": h_msg,
            }

    wt_cleanup = _cleanup_ship_worktrees(abs_root, cleanup_worktrees, dry_run=dry_run)
    cleanup_error = None
    if not dry_run and wt_cleanup.get("skipped"):
        cleanup_error = "Requested worktree cleanup was refused."
    if not cleanup_error and not dry_run and plan_abs and plan_harvest_info:
        from tools.design.plan_harvester import _is_ephemeral_synapse_plan

        if _is_ephemeral_synapse_plan(plan_abs):
            try:
                os.remove(plan_abs)
                plan_harvest_info["cleaned_up_plan"] = True
            except OSError as exc:
                cleanup_error = f"Cannot remove harvested draft: {exc}"
    sop_final = (
        sop_rt.advance("shipped", {"harvest_ready": True})
        if cleanup_error is None
        else {"allowed": False, "completed": False, "reason": cleanup_error}
    )
    return {
        "workflow": "ship",
        "passed": cleanup_error is None,
        **({"error": cleanup_error} if cleanup_error else {}),
        "dry_run": bool(dry_run),
        "review_gate": review_gate,
        "verify_summary": verify_summary,
        "debt_harvest": debt_res,
        "plan_harvest": plan_harvest_info,
        "plan_harvest_applicable": bool(plan_path),
        "worktree_cleanup": wt_cleanup,
        **({"approval_receipt": approval_receipt_dict} if approval_receipt_dict else {}),
        "sop_runtime": {
            "sop_id": ship_sop.sop_id,
            "current_stage": sop_rt.current_stage,
            "completed": bool(sop_final.get("completed")),
            "history": sop_rt.history,
        },
        "state_envelope": _build_ship_envelope(sop_rt.current_stage, blocked_reason=cleanup_error),
    }


def _evaluate_ship_release_policy(
    release_policy_input: str,
    release_target: str,
    review_gate: Dict[str, Any],
    verify_summary: Dict[str, Any],
) -> Dict[str, Any]:
    from dataclasses import asdict
    from tools.orchestration.qa_policy import evaluate_ship_eligibility, evidence_from_dict, policy_from_dict

    with open(release_policy_input, "r", encoding="utf-8") as fh:
        raw = json.load(fh)
    if not isinstance(raw, dict):
        raise ValueError("Release policy input must be a JSON object.")
    pol = policy_from_dict(raw.get("policy") or {})
    ev_raw = dict(raw.get("evidence") or {})
    expected_digest = str(review_gate.get("snapshot_digest") or "")
    supplied_digest = str(ev_raw.get("artifact_digest") or "")
    if expected_digest and supplied_digest and supplied_digest != expected_digest:
        ev_raw["tampered"] = True
    supplied_target = str(ev_raw.get("target") or "")
    if release_target and supplied_target and supplied_target != release_target:
        ev_raw["tampered"] = True
    ev_raw.setdefault("target", release_target or "staging")
    ev_raw.setdefault("artifact_digest", expected_digest)
    if verify_summary.get("passed") is False:
        ev_raw["tampered"] = True
    ev = evidence_from_dict(ev_raw)
    return asdict(evaluate_ship_eligibility(pol, ev))


def _evaluate_ship_promotion_draft(
    promotion_draft_path: str,
    ship_elig: Optional[Dict[str, Any]],
    review_gate: Dict[str, Any],
    *,
    approver: str,
    hmac_key_env: str,
) -> Dict[str, Any]:
    from dataclasses import asdict
    import importlib

    PromotionDraft = importlib.import_module("tools.harness.promotion_bridge").PromotionDraft
    from tools.orchestration.qa_policy import ShipEligibility, evaluate_promotion

    with open(promotion_draft_path, "r", encoding="utf-8") as fh:
        raw = json.load(fh)
    if not isinstance(raw, dict):
        raise ValueError("Promotion draft file must contain a JSON object.")
    raw_contains_exec = raw.get("contains_executable_plugin_or_hook", False)
    raw_draft_only = raw.get("draft_only", True)
    extra_reasons: list[str] = []
    if not isinstance(raw_contains_exec, bool):
        contains_exec = True
        extra_reasons.append("invalid_boolean_field")
    else:
        contains_exec = raw_contains_exec
    if not isinstance(raw_draft_only, bool):
        draft_only = False
        extra_reasons.append("invalid_boolean_field")
    else:
        draft_only = raw_draft_only
    draft = PromotionDraft(
        draft_id=str(raw.get("draft_id", "")),
        candidate_digest=str(raw.get("candidate_digest", "")),
        policy_hash=str(raw.get("policy_hash", "")),
        receipt_hmac=str(raw.get("receipt_hmac", "")),
        changed_files=tuple(str(p) for p in raw.get("changed_files", ())),
        contains_executable_plugin_or_hook=contains_exec,
        source_sha=str(raw.get("source_sha", "")),
        solo_receipt_digest=str(raw.get("solo_receipt_digest", "")),
        pr_title=str(raw.get("pr_title", "")),
        pr_body=str(raw.get("pr_body", "")),
        draft_only=draft_only,
    )
    if ship_elig is not None:
        elig = ShipEligibility(
            decision_id=str(ship_elig.get("decision_id", "")),
            candidate_digest=str(ship_elig.get("candidate_digest", "")),
            outcome=str(ship_elig.get("outcome", "HOLD")),
            reasons=tuple(str(r) for r in ship_elig.get("reasons", ())),
            build_sha=str(ship_elig.get("build_sha", "")),
            target=str(ship_elig.get("target", "")),
            policy_hash=str(ship_elig.get("policy_hash", "")),
            published=False,
        )
    else:
        elig = ShipEligibility(
            decision_id="ship-local",
            candidate_digest=str(review_gate.get("snapshot_digest") or ""),
            outcome="HOLD",
            reasons=("release_policy_input_required",),
            policy_hash="",
            published=False,
        )
    expected_digest = str(review_gate.get("snapshot_digest") or "").strip() or (
        str(ship_elig.get("candidate_digest") or "").strip() if ship_elig is not None else ""
    )
    if not expected_digest:
        extra_reasons.append("missing_candidate_digest")
    hmac_key = os.environ.get(hmac_key_env, "").encode("utf-8")
    governed = evaluate_promotion(
        draft,
        elig,
        hmac_key=hmac_key,
        expected_candidate_digest=expected_digest,
        human_approved=bool(approver and approver.strip()),
        approver=approver,
    )
    result = asdict(governed)
    if extra_reasons:
        merged_reasons = tuple(dict.fromkeys((*result["reasons"], *extra_reasons)))
        result["allowed"] = False
        result["reasons"] = merged_reasons
    return result


def _check_ship_promotion_gates(
    release_policy_input: str,
    release_target: str,
    promotion_draft_path: str,
    promotion_hmac_key_env: str,
    review_gate: Dict[str, Any],
    verify_summary: Dict[str, Any],
    *,
    approver: str,
    dry_run: bool,
) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    ship_elig: Optional[Dict[str, Any]] = None
    if release_policy_input:
        ship_elig = _evaluate_ship_release_policy(release_policy_input, release_target, review_gate, verify_summary)
        if ship_elig["outcome"] != "ALLOW":
            return ship_elig, None, {
                "workflow": "ship", "passed": False, "dry_run": bool(dry_run),
                "review_gate": review_gate, "verify_summary": verify_summary,
                "ship_eligibility": ship_elig,
                "error": f"Release policy blocked /ship ({ship_elig['outcome']}: {', '.join(ship_elig['reasons'])}).",
            }
    governed_ship: Optional[Dict[str, Any]] = None
    if promotion_draft_path:
        governed_ship = _evaluate_ship_promotion_draft(
            promotion_draft_path, ship_elig, review_gate,
            approver=approver, hmac_key_env=promotion_hmac_key_env,
        )
        if not governed_ship["allowed"]:
            return ship_elig, governed_ship, {
                "workflow": "ship", "passed": False, "dry_run": bool(dry_run),
                "review_gate": review_gate, "verify_summary": verify_summary,
                "ship_eligibility": ship_elig, "governed_ship": governed_ship,
                "error": f"Harness promotion blocked /ship ({', '.join(governed_ship['reasons'])}).",
            }
    return ship_elig, governed_ship, None


def run_ship_workflow(
    repo_root: str = ".",
    plan_path: Optional[str] = None,
    review_receipt_path: str = "reports/code_review_receipt.json",
    verify_mode: str = "hub",
    verify_tier: str = "impact",
    cleanup_worktrees: Optional[List[str]] = None,
    dry_run: bool = False,
    skip_verify: bool = False,
    dod_evidence: str = "",
    dod_evidence_out: str = "",
    require_approval: bool = False,
    approver: str = "",
    approval_reason: str = "",
    release_policy_input: str = "",
    release_target: str = "staging",
    promotion_draft_path: str = "",
    promotion_hmac_key_env: str = "SYNAPSE_PROMOTION_HMAC_KEY",
) -> Dict[str, Any]:
    """Enforces APPROVED review receipt, DoD gates, SOP stage runtime, HITL approval, and cleanup."""
    from tools.orchestration.sop_workflow_runtime import ApprovalGate, SOPWorkflowRuntime

    ship_sop = _build_ship_sop(require_approval)
    sop_rt = SOPWorkflowRuntime(ship_sop)
    approval_receipt_dict: Optional[Dict[str, Any]] = None

    abs_root = os.path.abspath(repo_root or ".")
    gate_ok, review_gate = _verify_ship_review_receipt(abs_root, review_receipt_path, plan_path)
    if not gate_ok:
        err_msg = review_gate.get("error", "Review gate blocked.")
        return {
            "workflow": "ship",
            "passed": False,
            "dry_run": bool(dry_run),
            "review_gate": review_gate,
            "sop_runtime": {"sop_id": ship_sop.sop_id, "current_stage": sop_rt.current_stage, "completed": False, "history": sop_rt.history},
            "state_envelope": _build_ship_envelope(sop_rt.current_stage, blocked_reason=str(err_msg)),
            "error": err_msg,
        }
    sop_rt.advance(
        "dod_gate",
        {"snapshot_digest": review_gate.get("snapshot_digest"), "review_approved": True},
    )

    verify_summary = _ship_verification(
        abs_root, review_gate, sop_rt, plan_path, review_receipt_path, verify_mode,
        verify_tier, skip_verify, dry_run, dod_evidence, dod_evidence_out,
    )
    if "workflow" in verify_summary:
        return verify_summary
    # Enforce SOP transition dod_gate -> release_approval (with optional HITL ApprovalGate)
    approval_obj = None
    if require_approval:
        hitl_gate = ApprovalGate("ship_release_gate", "dod_gate")
        if approver and approver.strip():
            approval_obj = hitl_gate.resolve("approved", approver=approver.strip(), reason=approval_reason or "CLI ship approval")
            approval_receipt_dict = approval_obj.to_dict()
        else:
            pending = hitl_gate.request_approval(reason=approval_reason or "Release ship requires explicit --approver sign-off")
            approval_receipt_dict = pending.to_dict()
            sop_block = sop_rt.advance("release_approval", {"dod_status": verify_summary["status"]}, approval_receipt=pending)
            return {
                "workflow": "ship",
                "passed": False,
                "dry_run": bool(dry_run),
                "review_gate": review_gate,
                "verify_summary": verify_summary,
                "approval_receipt": approval_receipt_dict,
                "sop_runtime": {
                    "sop_id": ship_sop.sop_id,
                    "current_stage": sop_rt.current_stage,
                    "completed": False,
                    "history": sop_rt.history,
                    "blocked_transition": sop_block,
                },
                "error": sop_block.get("reason", "HITL approval required before shipping."),
            }
    sop_rt.advance("release_approval", {"dod_status": verify_summary["status"]}, approval_receipt=approval_obj)
    ship_elig, governed_ship, block = _check_ship_promotion_gates(
        release_policy_input, release_target, promotion_draft_path, promotion_hmac_key_env,
        review_gate, verify_summary, approver=approver, dry_run=dry_run,
    )
    if block is not None:
        return block

    ship_result = _harvest_ship_plan(
        abs_root, plan_path, dry_run, cleanup_worktrees, approval_receipt_dict,
        review_gate, verify_summary, ship_sop, sop_rt,
    )
    if ship_elig is not None:
        ship_result["ship_eligibility"] = ship_elig
    if governed_ship is not None:
        ship_result["governed_ship"] = governed_ship
    return ship_result


def _canonicalize_write_set_path(raw_path: str, abs_root: str) -> Tuple[bool, str, str]:
    """Normalizes a write-set path relative to abs_root and rejects root escapes."""
    cleaned = raw_path.strip().replace("\\", "/")
    if not cleaned:
        return False, "", "Empty path entry in Write Set."
    root_real = os.path.realpath(abs_root)
    if os.path.isabs(cleaned):
        cand_real = os.path.realpath(cleaned)
    else:
        cand_real = os.path.realpath(os.path.join(root_real, cleaned))
    if cand_real != root_real and not cand_real.startswith(root_real + os.sep):
        return False, cleaned, f"Write Set path escapes repository root: '{raw_path}'"
    rel = os.path.relpath(cand_real, root_real).replace("\\", "/")
    if rel == ".":
        return False, ".", f"Write Set path resolves to repository root: '{raw_path}'"
    return True, rel, ""


def _paths_overlap_or_contain(path_a: str, path_b: str) -> bool:
    if path_a == path_b:
        return True
    return path_a.startswith(path_b + "/") or path_b.startswith(path_a + "/")


def _check_disjoint_parallel_write_sets(
    plan_content: str,
    repo_root: str = ".",
) -> Tuple[bool, List[Dict[str, Any]]]:
    """Detects escaping, duplicate, or containment-overlapping write sets across [PARALLEL_OK] milestones."""
    abs_root = os.path.abspath(repo_root or ".")
    overlaps: List[Dict[str, Any]] = []
    parallel_nodes: List[Tuple[str, List[str]]] = []
    _, *sections = re.split(r"^\s{0,3}#{2,6}[ \t]+", plan_content, flags=re.MULTILINE)
    for section in sections:
        heading, _, body = section.partition("\n")
        if "[PARALLEL_OK]" not in heading:
            continue
        node = re.search(r"Node\s+ID\*{0,2}:\*{0,2}\s*`?([A-Za-z0-9_-]+)", body)
        write_set = re.search(r"Write\s+Set\*{0,2}:\*{0,2}[ \t]*(.+)", body)
        node_id = node.group(1) if node else heading
        try:
            raw_files = ast.literal_eval(write_set.group(1).strip().strip("`")) if write_set else None
        except (SyntaxError, ValueError):
            raw_files = None
        if not node or not isinstance(raw_files, list) or not raw_files or not all(isinstance(path, str) for path in raw_files):
            overlaps.append({"nodes": [node_id], "shared_files": [], "error": "Expected a node ID and a nonempty Write Set list of paths."})
            continue
        norm_files: List[str] = []
        for rf in raw_files:
            ok_p, norm_p, err_msg = _canonicalize_write_set_path(rf, abs_root)
            if not ok_p:
                overlaps.append({"nodes": [node_id], "shared_files": [rf], "error": err_msg})
                continue
            norm_files.append(norm_p)
        parallel_nodes.append((node_id, norm_files))

    for i in range(len(parallel_nodes)):
        node_i, files_i = parallel_nodes[i]
        for j in range(i + 1, len(parallel_nodes)):
            node_j, files_j = parallel_nodes[j]
            shared = sorted(
                {
                    f"{fa}" if fa == fb else f"{fa} <-> {fb}"
                    for fa in files_i
                    for fb in files_j
                    if _paths_overlap_or_contain(fa, fb)
                }
            )
            if shared:
                overlaps.append({"nodes": [node_i, node_j], "shared_files": shared})
    if not parallel_nodes and not overlaps:
        overlaps.append({"nodes": [], "shared_files": [], "error": "Plan has no [PARALLEL_OK] milestones."})
    return len(overlaps) == 0, overlaps


@dataclass(frozen=True)
class HostProof:
    """Projection of a verified CI handoff, independent of local worker names."""

    plan_id: str
    distinct_hosts: int
    parity: bool


@dataclass(frozen=True)
class TeamEvidence:
    manifest_id: str
    build_sha: str
    distinct_workers: int
    complete: bool

    def matches(self, proof: HostProof) -> bool:
        """Compare evidence only. Neither worker count nor parity authorizes integration."""
        return (self.complete and self.manifest_id == proof.plan_id and proof.parity
                and 2 <= proof.distinct_hosts <= self.distinct_workers)


def _team_shadow(root: str, request: Dict[str, Any], budget: int,
                 payload: Dict[str, Any]) -> Dict[str, Any]:
    """Only explicit teamwork requests can prepare or ingest isolated shadow runs."""
    from pathlib import Path
    from tools.orchestration import qa_platform, qa_routes

    action = request["action"]
    fields = {"kind", "project", "run_id", "action"}
    if action == "plan":
        fields.add("tests")
    if set(request) != fields or action not in ("plan", "merge"):
        raise ValueError("Invalid shadow request")
    args = argparse.Namespace(distributed=request["run_id"], project=request["project"],
                              workers=budget, heal="off", heal_authority="none", action="run")
    checkout = Path(root).resolve()
    if action == "plan":
        targets = request["tests"]
        if not isinstance(targets, list) or not targets:
            raise ValueError("Empty shadow selection")
        if len(set(targets)) != len(targets):
            raise ValueError("Duplicate shadow targets")
        items = qa_platform.plan(checkout, targets, [])
        result, code = qa_routes.start_shadow(args, checkout, items, qa_platform.review)
        return dict(payload, shadow=result, dispatch_status="SHADOW_PLANNED",
                    integration_ready=False, passed=code == 0)

    result, code = qa_routes.resume_shadow(args, checkout)
    complete = result["missing"] == 0
    evidence = TeamEvidence(result["manifest_id"], result["revision"], len(result["workers"]), complete)
    return dict(payload, team_evidence=asdict(evidence), shadow=result, integration_ready=False,
                worker_completion_verified=complete, passed=code == 0)


def _validate_team_plan(plan_path: str, abs_root: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    plan_abs = _resolve_repo_path(plan_path, abs_root)
    if not os.path.isfile(plan_abs):
        return {
            **payload,
            "passed": False,
            "error": f"Teamwork plan not found: {plan_abs}",
        }
    try:
        with open(plan_abs, "r", encoding="utf-8", errors="strict") as fh:
            plan_text = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        return {
            **payload,
            "passed": False,
            "error": f"Teamwork plan unreadable: {exc}",
        }
    plan_digest = hashlib.sha256(plan_text.encode('utf-8')).hexdigest()
    disjoint_ok, overlaps = _check_disjoint_parallel_write_sets(plan_text, repo_root=abs_root)
    payload["dag_partition"] = {"disjoint": disjoint_ok, "overlaps": overlaps}
    if not disjoint_ok:
        payload["passed"] = False
        payload["error"] = f"Teamwork dispatch blocked before side effects: overlapping or invalid write sets ({overlaps})."
        return payload

    return {"passed": True, "plan_digest": plan_digest}


def run_teamwork_workflow(
    repo_root: str = ".",
    plan_path: Optional[str] = None,
    task: str = "",
    target_files: Optional[List[str]] = None,
    manifest_path: Optional[str] = None,
    shard_count: int = 2,
    check_health: bool = False,
    worktree_branch: str = "",
    run_status: str = "",
) -> Dict[str, Any]:
    """Validates disjoint teamwork plans before side effects, provisions worktrees, and dispatches shards."""
    from tools.design.super_plan_engine import scaffold_super_plan
    from tools.orchestration.autogen_qa_broker import ActorQaBroker, read_shard_manifest
    from tools.orchestration.worktree_manager import WorktreeManager

    abs_root = os.path.abspath(repo_root or ".")
    payload: Dict[str, Any] = {
        "workflow": "teamwork",
        "repo_root": abs_root,
        "dispatch_status": "NOT_DISPATCHED",
        "worker_completion_verified": False,
    }
    overall_passed = True

    plan_digest = ''
    broker_state = os.path.join(abs_root, ".synapse", "actor_broker.db")
    if run_status:
        if not os.path.isfile(broker_state):
            return {**payload, "passed": False, "error": "Teamwork run database not found"}
        from tools.orchestration.plan_review_auditor import get_receipt_hmac_key_readonly

        status = ActorQaBroker(state_file=broker_state).get_run_status(
            run_status, abs_root, key=get_receipt_hmac_key_readonly(abs_root),
        )
        review_ok, _ = _verify_ship_review_receipt(abs_root, "reports/code_review_receipt.json") if status["worker_completion_verified"] else (False, {})
        return {**payload, **status, "integration_ready": review_ok, "passed": review_ok}

    if plan_path:
        validation = _validate_team_plan(plan_path, abs_root, payload)
        if not validation.get("passed"):
            return validation
        plan_digest = validation["plan_digest"]

    man_abs = _resolve_repo_path(manifest_path, abs_root) if manifest_path else None
    items = None
    if man_abs:
        if not os.path.isfile(man_abs):
            return {**payload, "passed": False, "error": f"Shard manifest not found: {man_abs}"}
        try:
            with open(man_abs, encoding="utf-8") as stream:
                request = json.load(stream)
            if isinstance(request, dict) and request.get("kind") == "qa-shadow-v1":
                if any((worktree_branch, task, target_files, check_health)) or shard_count < 1:
                    raise ValueError("Shadow work requires a separate checkout and positive budget")
                return _team_shadow(abs_root, request, shard_count, payload)
            items = read_shard_manifest(man_abs)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return {**payload, "passed": False, "error": f"Invalid shard manifest: {exc}"}

    if task.strip():
        plan_md = scaffold_super_plan(
            task=task.strip(),
            target_files=list(target_files) if target_files else None,
            execution_mode="teamwork",
            repo_root=abs_root,
        )
        payload["scaffolded_plan_preview"] = plan_md[:400]

    if worktree_branch.strip():
        mgr = WorktreeManager(repo_root=abs_root)
        ok, wt_res = mgr.create_worktree(worktree_branch.strip())
        payload["worktree_created"] = {"ok": ok, "result": wt_res}
        if not ok:
            return {**payload, 'passed': False, 'error': str(wt_res)}

    broker = ActorQaBroker(state_file=broker_state)

    if man_abs:
        shard_res = broker.dispatch_shards(
            man_abs, shard_count=max(1, int(shard_count)), preflight_items=items,
            run_key=f"{plan_digest}:{worktree_branch.strip()}",
        )
        payload["shard_dispatch"] = shard_res
        dispatched_ok = shard_res.get("status") == "PASS"
        payload["dispatch_status"] = "DISPATCHED" if dispatched_ok else "DISPATCH_FAILED"
        payload["worker_completion_verified"] = bool(shard_res.get("worker_completion_verified", False))
        overall_passed = overall_passed and dispatched_ok

    if check_health or not (plan_path or task.strip() or manifest_path or worktree_branch.strip()):
        health = broker.check_health()
        payload["broker_health"] = health
        overall_passed = overall_passed and (health.get("status") == "PASS")

    payload["passed"] = overall_passed
    return payload


def _print_manual_text_summary(payload: Dict[str, Any]) -> None:
    """Emits an actionable human-readable summary for /manual when --json is omitted."""
    gf = payload.get("goldfish_brd")
    if isinstance(gf, dict):
        print(f"  Goldfish BRD : {gf.get('score', 0)}/100 ({gf.get('status', 'UNKNOWN')})")
    fields = payload.get("checklist_fields") or {}
    invs = payload.get("checklist_invariants") or {}
    if fields or invs:
        print(f"  Checklist    : {len(fields)} field(s), {len(invs)} invariant(s)")
    if payload.get("invalid_fields"):
        print(f"  Invalid fields     : {', '.join(payload['invalid_fields'])}")
    if payload.get("invalid_invariants"):
        print(f"  Invalid invariants : {', '.join(payload['invalid_invariants'])}")
    red = payload.get("manual_red")
    if isinstance(red, dict):
        print(f"  Manual Red   : {red.get('status')} ({len(red.get('requirement_ids') or [])} requirement(s))")
    green = payload.get("manual_green")
    if isinstance(green, dict):
        cov = len(green.get("covered_req_ids") or [])
        uncov = list(green.get("uncovered_req_ids") or [])
        defects = list(green.get("linter_defects") or [])
        print(
            f"  Manual Green : {green.get('total_test_cases', 0)} TCs | "
            f"RTM {cov}/{cov + len(uncov)} | {len(defects)} linter defect(s)"
        )
        if uncov:
            print(f"  Uncovered    : {', '.join(uncov[:10])}")
        for defect in defects[:5]:
            print(f"    - Linter: {defect}")
    mut = payload.get("spec_mutation")
    if isinstance(mut, dict):
        print(
            f"  Spec-Mutation: {mut.get('kill_score', 0.0)}% "
            f"(threshold {mut.get('threshold', 80.0)}%, "
            f"{mut.get('killed_mutants', 0)}/{mut.get('total_mutants', 0)} killed)"
        )
        survived = list(mut.get("survived_mutants") or [])
        if survived:
            print(f"  Survived     : {', '.join(survived[:5])}")
    audit = payload.get("delivery_audit")
    if isinstance(audit, dict):
        cov_dto = audit.get("coverage_audit") or {}
        cov = len(cov_dto.get("covered_req_ids") or [])
        uncov = list(cov_dto.get("uncovered_req_ids") or [])
        print(
            f"  RTM Audit    : {cov_dto.get('total_test_cases', 0)} TCs | "
            f"{cov}/{cov + len(uncov)} covered | "
            f"{len(cov_dto.get('orphan_tc_ids') or [])} orphan(s)"
        )
        if uncov:
            print(f"  Uncovered    : {', '.join(uncov[:10])}")
        audit_mut = audit.get("spec_mutation")
        if isinstance(audit_mut, dict):
            print(
                f"  Spec-Mutation: {audit_mut.get('kill_score', 0.0)}% "
                f"(threshold {audit_mut.get('threshold', 80.0)}%, "
                f"{audit_mut.get('killed_mutants', 0)}/{audit_mut.get('total_mutants', 0)} killed)"
            )
            survived = list(audit_mut.get("survived_mutants") or [])
            if survived:
                print(f"  Survived     : {', '.join(survived[:5])}")
        for finding in list(audit.get("findings") or [])[:8]:
            print(f"  - [{finding.get('severity', 'Note')}] {finding.get('code', 'FINDING')}: {finding.get('title', '')}")
    api_rec = payload.get("openapi_reconciliation")
    if isinstance(api_rec, dict) and not api_rec.get("error"):
        print(
            f"  OpenAPI Sync : {api_rec.get('method', 'POST')} {api_rec.get('endpoint', 'Unknown')} | "
            f"{api_rec.get('discrepancies_count', 0)} discrepancy(ies)"
        )
    xlsx_exp = payload.get("xlsx_export")
    if isinstance(xlsx_exp, dict) and xlsx_exp.get("passed"):
        print(f"  Excel Export : {xlsx_exp.get('case_count', 0)} case(s) -> {xlsx_exp.get('output_path', '')}")
    mrev = payload.get("manual_review")
    if isinstance(mrev, dict):
        print(f"  Manual Review: {mrev.get('verdict', 'UNKNOWN')} ({mrev.get('findings_count', 0)} finding(s))")


def _emit_output(payload: Dict[str, Any], as_json: bool) -> int:
    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False, default=str))
    else:
        status_label = "PASS" if payload.get("passed") else "FAIL"
        wf_name = payload.get("workflow", "workflow")
        mode_suffix = f" (mode={payload['mode']})" if payload.get("mode") else ""
        print(f"[{status_label}] /{wf_name}{mode_suffix} completed.")
        if payload.get("error"):
            print(f"  Error: {payload['error']}")
        if wf_name == "manual":
            _print_manual_text_summary(payload)
    return 0 if payload.get("passed") else 1


def _add_debug_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--target-dir", default=".", help="Target repository directory")
    p.add_argument("--error", default="", help="Error signature or traceback snippet")
    p.add_argument("--junit", default=None, help="Optional JUnit XML failure report path")
    p.add_argument("--test-cmd", default="", help="Optional test command for repeated flaky runs")
    p.add_argument("--flaky-runs", type=int, default=0, help="Repeat test command N times (max 5)")
    p.add_argument("--no-cache", action="store_true", help="Skip defect cache resolution lookup")
    p.add_argument("--json", action="store_true", help="Output structured JSON")


def _add_manual_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--repo-root", default=".", help="Repository root directory")
    p.add_argument("--spec", default=None, help="BRD/Story specification file (.md, .feature, .docx, .xlsx, .pdf)")
    p.add_argument("--target", nargs="+", default=None, help="One or more Manual QA suite (.md or .xlsx) files")
    p.add_argument("--fields", default="", help="Comma-separated 25-field types (e.g. email,otp)")
    p.add_argument("--invariants", default="", help="Comma-separated resilience invariants (e.g. unicode-ime,payment-ui-latency)")
    p.add_argument("--mode", choices=["audit", "red", "green", "mutation", "full"], default="audit", help="Manual workflow stage")
    p.add_argument("--milestone", default="M1", help="Milestone Node ID")
    p.add_argument("--threshold", type=float, default=80.0, help="Spec-mutation threshold")
    p.add_argument(
        "--linter-profile",
        choices=["default", "crud", "auth-payment", "api-integration", "ui-readonly"],
        default=None,
        help="Golden Ratio & semantic linter context profile",
    )
    p.add_argument("--strict-semantic", action="store_true", help="Enforce compound TC and S1-S3 semantic rules as blocking defects")
    p.add_argument("--plan", default=None, help="Optional Super-Plan path for plan-coupled manual audit")
    p.add_argument("--strict-solo", action="store_true", help="Require a verified HMAC Manual Red receipt in audit mode")
    p.add_argument("--enforce-brd-score", action="store_true", help="Fail workflow when Goldfish BRD readiness score is below threshold")
    p.add_argument("--openapi", default=None, help="Optional OpenAPI/Swagger schema path to cross-check against BRD")
    p.add_argument("--export-xlsx", default=None, help="Optional output .xlsx path to export Markdown manual suite")
    p.add_argument("--template", default=None, help="Optional corporate Excel template workbook for --export-xlsx")
    p.add_argument("--sheet-name", default=None, help="Optional worksheet title for --export-xlsx")
    p.add_argument("--run-review", action="store_true", help="Run zero-trust manual review and emit signed code_review_receipt.json")
    p.add_argument("--json", action="store_true", help="Output structured JSON")


def _add_ship_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--repo-root", default=".", help="Repository root directory")
    p.add_argument("--plan", default=None, help="Executed Super-Plan path to harvest and clean up")
    p.add_argument("--review-receipt", default="reports/code_review_receipt.json", help="Signed /review receipt path")
    p.add_argument("--mode", choices=["hub", "client", "auto"], default="hub", help="verify_all verification mode")
    p.add_argument("--tier", choices=["fast", "impact", "full"], default="impact", help="verify_all gate tier")
    p.add_argument("--cleanup-worktree", nargs="*", default=None, help="Optional secondary worktree path(s) to prune")
    p.add_argument("--dry-run", action="store_true", help="Preview harvesting without deleting drafts/worktrees")
    p.add_argument("--skip-verify", action="store_true", help="Skip verify_all gate step")
    p.add_argument("--json", action="store_true", help="Output structured JSON")
    p.add_argument("--dod-evidence", default="", help="Reuse a signed DoD result for the same review snapshot")
    p.add_argument("--dod-evidence-out", default="", help="Save the verified DoD result for the current review snapshot")
    p.add_argument("--require-approval", action="store_true", help="Enforce SOP HITL ApprovalGate before shipping")
    p.add_argument("--approver", default="", help="Approver identity granting HITL sign-off when --require-approval is set")
    p.add_argument("--approval-reason", default="", help="Reason recorded on the HITL ApprovalReceiptDTO")
    p.add_argument("--release-policy-input", default="", help="Optional JSON policy/evidence bundle for qa_policy /ship eligibility")
    p.add_argument("--release-target", default="staging", help="Target environment or channel for --release-policy-input")
    p.add_argument("--promotion-draft", default="", help="Optional HMAC-signed PromotionDraft JSON checked read-only before /ship cleanup")


def _add_teamwork_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--repo-root", default=".", help="Repository root directory")
    p.add_argument("--plan", default=None, help="Teamwork Super-Plan path for disjoint write-set check")
    p.add_argument("--task", default="", help="Optional task to preview [PARALLEL_OK] scaffold")
    p.add_argument("--files", nargs="*", default=None, help="Target files for teamwork scaffold preview")
    p.add_argument("--manifest", default=None, help="Shard manifest JSON for ActorQaBroker dispatch")
    p.add_argument("--shard-count", type=int, default=2, help="Number of LPT execution shards")
    p.add_argument("--check-health", action="store_true", help="Check ActorQaBroker mailbox health")
    p.add_argument("--worktree-branch", default="", help="Optional branch name to provision an isolated worktree")
    p.add_argument("--json", action="store_true", help="Output structured JSON")
    p.add_argument("--run-status", default="", help="Inspect signed worker results for an assigned run")


def build_parser() -> argparse.ArgumentParser:
    """Builds the unified workflow_cli ArgumentParser supporting debug, manual, ship, and teamwork."""
    parser = argparse.ArgumentParser(description="Synapse-Hub Workflow Lifecycle CLI")
    subparsers = parser.add_subparsers(dest="subcommand", help="Workflow subcommand")
    _add_debug_args(subparsers.add_parser("debug", help="Root-cause triage via pinpoint, cache, flaky & auto-heal"))
    _add_manual_args(subparsers.add_parser("manual", help="Manual QA BRD audit, 25-field query & spec mutation"))
    _add_ship_args(subparsers.add_parser("ship", help="Verify APPROVED receipt, DoD gates, harvest ADR & cleanup"))
    _add_teamwork_args(subparsers.add_parser("teamwork", help="Verify disjoint DAG, worktrees & ActorQaBroker health"))
    imp_p = subparsers.add_parser("improve", help="Run monotonic eval-ratchet self-improvement harness")
    imp_p.add_argument("--cases", default="", help="JSON file defining eval cases, baseline/candidate outputs, and critic scores")
    imp_p.add_argument("--eval-benchmark", action="store_true", help="Run ratchet against live 45-vector benchmarks/qa_eval/eval_runner.py")
    imp_p.add_argument("--baseline-rate", type=float, default=90.0, help="Baseline pass rate %% for --eval-benchmark (default: 90.0)")
    imp_p.add_argument("--demo", action="store_true", help="Run deterministic demo improve ratchet")
    imp_p.add_argument("--json", action="store_true", help="Output structured JSON")
    sop_p = subparsers.add_parser("sop", help="Execute role-gated SOP workflow runtime & HITL approval checks")
    sop_p.add_argument("--spec", default="", help="JSON file defining SOP stages, transitions, and evidence steps")
    sop_p.add_argument("--demo", action="store_true", help="Run deterministic PM->QA SOP demo")
    sop_p.add_argument("--json", action="store_true", help="Output structured JSON")
    from tools.orchestration.delivery_state import add_delivery_status_args

    ds_p = subparsers.add_parser("delivery-status", help="Read-only unified Delivery State Projection (Plan->Solo->Review->Ship)")
    add_delivery_status_args(ds_p)
    return parser


def _dispatch_debug(args: argparse.Namespace) -> int:
    payload = run_debug_workflow(
        target_dir=args.target_dir,
        error_signature=args.error,
        junit_xml=args.junit,
        test_cmd=args.test_cmd,
        flaky_runs=args.flaky_runs,
        query_cache=not args.no_cache,
    )
    return _emit_output(payload, bool(args.json))


def _dispatch_manual(args: argparse.Namespace) -> int:
    payload = run_manual_workflow(
        repo_root=args.repo_root,
        spec_path=args.spec,
        target_path=args.target,
        fields_csv=args.fields,
        invariants_csv=args.invariants,
        mode=args.mode,
        milestone_id=args.milestone,
        threshold=args.threshold,
        linter_profile=args.linter_profile,
        strict_semantic=args.strict_semantic,
        plan_path=args.plan,
        strict_solo=args.strict_solo,
        enforce_brd_score=args.enforce_brd_score,
        openapi_path=args.openapi,
        export_xlsx_path=args.export_xlsx,
        template_path=args.template,
        sheet_name=args.sheet_name,
        run_review=args.run_review,
    )
    return _emit_output(payload, bool(args.json))


def _dispatch_ship(args: argparse.Namespace) -> int:
    payload = run_ship_workflow(
        repo_root=args.repo_root,
        plan_path=args.plan,
        review_receipt_path=args.review_receipt,
        verify_mode=args.mode,
        verify_tier=args.tier,
        cleanup_worktrees=args.cleanup_worktree,
        dry_run=args.dry_run,
        skip_verify=args.skip_verify,
        dod_evidence=args.dod_evidence,
        dod_evidence_out=args.dod_evidence_out,
        require_approval=bool(getattr(args, "require_approval", False)),
        approver=str(getattr(args, "approver", "") or ""),
        approval_reason=str(getattr(args, "approval_reason", "") or ""),
        release_policy_input=str(getattr(args, "release_policy_input", "") or ""),
        release_target=str(getattr(args, "release_target", "staging") or "staging"),
        promotion_draft_path=str(getattr(args, "promotion_draft", "") or ""),
    )
    return _emit_output(payload, bool(args.json))


def _dispatch_teamwork(args: argparse.Namespace) -> int:
    payload = run_teamwork_workflow(
        repo_root=args.repo_root,
        plan_path=args.plan,
        task=args.task,
        target_files=args.files,
        manifest_path=args.manifest,
        shard_count=args.shard_count,
        check_health=args.check_health,
        worktree_branch=args.worktree_branch,
        run_status=args.run_status,
    )
    return _emit_output(payload, bool(args.json))


def _dispatch_improve(args: argparse.Namespace) -> int:
    from tools.orchestration.self_improve_harness import (
        CriticRubricEvaluator,
        EvalCaseDTO,
        EvalRegressionSuite,
        SelfImproveHarness,
        run_demo_improve,
    )

    if getattr(args, "cases", ""):
        with open(args.cases, "r", encoding="utf-8") as cfh:
            cfg = json.load(cfh)
        cases = [
            EvalCaseDTO(str(c["case_id"]), str(c["input_text"]), str(c["expected_substring"]))
            for c in cfg.get("cases", [])
        ]
        suite = EvalRegressionSuite(str(cfg.get("suite_name", "custom_ratchet")), cases)
        critic = CriticRubricEvaluator(
            dict(cfg.get("rubric_weights", {"correctness": 1.0})),
            veto_threshold=float(cfg.get("veto_threshold", 0.75)),
        )
        harness = SelfImproveHarness(suite, critic)
        base_map = dict(cfg.get("baseline_outputs", {}))
        cand_map = dict(cfg.get("candidate_outputs", {}))
        res_dto = harness.evaluate_candidate(
            baseline_solver=lambda text: str(base_map.get(text, "")),
            candidate_solver=lambda text: str(cand_map.get(text, "")),
            critic_scores={k: float(v) for k, v in cfg.get("critic_scores", {"correctness": 1.0}).items()},
        )
        passed = res_dto.verdict in ("accepted", "no_improvement")
        payload = {"workflow": "improve", "mode": "cases", "passed": passed, "result": res_dto.to_dict()}
        return _emit_output(payload, bool(args.json))

    if getattr(args, "eval_benchmark", False):
        from benchmarks.qa_eval.eval_runner import BenchmarkEvaluator

        evaluator = BenchmarkEvaluator(log_stream=None, mode="synapse")
        summary = evaluator.run_all(write_reports=False)
        cand_rate = float(summary.get("resolution_rate_pct", 0.0))
        base_rate = float(getattr(args, "baseline_rate", 90.0))
        passed = cand_rate >= base_rate
        payload = {
            "workflow": "improve",
            "mode": "eval_benchmark",
            "passed": passed,
            "verdict": "accepted" if cand_rate > base_rate else ("no_improvement" if passed else "rejected_regression"),
            "baseline_rate_pct": base_rate,
            "candidate_rate_pct": cand_rate,
            "total_challenges": summary.get("total_challenges", 0),
        }
        return _emit_output(payload, bool(args.json))

    raw = run_demo_improve()
    payload = {"workflow": "improve", "mode": "demo", "passed": True, "result": raw}
    return _emit_output(payload, bool(args.json))


def _dispatch_sop(args: argparse.Namespace) -> int:
    from tools.core.sop_schema import QASOPWorkflow, SOPStageDefinition
    from tools.orchestration.sop_workflow_runtime import ApprovalGate, SOPWorkflowRuntime, run_demo_sop

    if getattr(args, "spec", ""):
        with open(args.spec, "r", encoding="utf-8") as sfh:
            spec_cfg = json.load(sfh)
        stages = {
            sid: SOPStageDefinition(
                stage_id=sid,
                actor_role=str(sdef["actor_role"]),
                description=str(sdef.get("description", "")),
                required_evidence_fields=list(sdef.get("required_evidence_fields", [])),
                transitions=list(sdef.get("transitions", [])),
                approval_required=bool(sdef.get("approval_required", False)),
            )
            for sid, sdef in spec_cfg.get("stages", {}).items()
        }
        wf = QASOPWorkflow(
            sop_id=str(spec_cfg.get("sop_id", "custom_sop")),
            version=str(spec_cfg.get("version", "1.0.0")),
            title=str(spec_cfg.get("title", "Custom SOP")),
            description=str(spec_cfg.get("description", "")),
            initial_stage=str(spec_cfg["initial_stage"]),
            final_stage=str(spec_cfg["final_stage"]),
            stages=stages,
        )
        rt = SOPWorkflowRuntime(wf)
        step_results = []
        all_ok = True
        for step in spec_cfg.get("steps", []):
            approval_obj = None
            if step.get("approver"):
                gate = ApprovalGate(f"gate_{rt.current_stage}", rt.current_stage)
                raw_dec = str(step.get("approval_decision", "approved"))
                norm_dec: Literal["pending", "approved", "rejected"] = (
                    "rejected" if raw_dec == "rejected" else ("pending" if raw_dec == "pending" else "approved")
                )
                approval_obj = gate.resolve(
                    norm_dec,
                    approver=str(step["approver"]),
                    reason=str(step.get("approval_reason", "")),
                )
            adv = rt.advance(
                str(step["next_stage"]),
                dict(step.get("evidence", {})),
                approval_receipt=approval_obj,
            )
            step_results.append(adv)
            if not adv.get("allowed"):
                all_ok = False
                break
        completed = all_ok and (rt.current_stage == wf.final_stage)
        payload = {
            "workflow": "sop",
            "mode": "spec",
            "sop_id": wf.sop_id,
            "passed": completed,
            "current_stage": rt.current_stage,
            "completed": completed,
            "steps": step_results,
            "history": rt.history,
        }
        return _emit_output(payload, bool(args.json))

    raw = run_demo_sop()
    payload = {"workflow": "sop", "mode": "demo", "passed": True, "result": raw}
    return _emit_output(payload, bool(args.json))


def _dispatch_delivery_status(args: argparse.Namespace) -> int:
    from tools.orchestration.delivery_state import resolve_delivery_state

    projection = resolve_delivery_state(
        repo_root=args.repo_root,
        plan_path=args.plan,
        milestone_id=args.milestone,
        plan_slug=args.plan_slug,
        receipt_path=args.receipt_path,
        review_receipt_path=args.review_receipt,
    )
    payload = {"workflow": "delivery-status", "passed": True, **projection}
    return _emit_output(payload, bool(args.json))


def _dispatch_parsed(args: argparse.Namespace) -> int:
    cmd = getattr(args, "subcommand", None)
    if cmd == "debug":
        return _dispatch_debug(args)
    if cmd == "manual":
        return _dispatch_manual(args)
    if cmd == "ship":
        return _dispatch_ship(args)
    if cmd == "teamwork":
        return _dispatch_teamwork(args)
    if cmd == "improve":
        return _dispatch_improve(args)
    if cmd == "sop":
        return _dispatch_sop(args)
    if cmd == "delivery-status":
        return _dispatch_delivery_status(args)
    return 1


def main(argv: Optional[List[str]] = None) -> int:
    """Unified workflow CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.subcommand:
        parser.print_help()
        return 1
    return _dispatch_parsed(args)


def debug_main(argv: Optional[List[str]] = None) -> int:
    """Direct entrypoint for `agent-qa debug`."""
    p = argparse.ArgumentParser(prog="agent-qa debug", description="Systematic root-cause triage (/debug)")
    _add_debug_args(p)
    args = p.parse_args(argv if argv is not None else sys.argv[1:])
    args.subcommand = "debug"
    return _dispatch_parsed(args)


def manual_main(argv: Optional[List[str]] = None) -> int:
    """Direct entrypoint for `agent-qa manual`."""
    p = argparse.ArgumentParser(prog="agent-qa manual", description="Dedicated Manual QA & ISO 29119-3 (/manual)")
    _add_manual_args(p)
    args = p.parse_args(argv if argv is not None else sys.argv[1:])
    args.subcommand = "manual"
    return _dispatch_parsed(args)


def ship_main(argv: Optional[List[str]] = None) -> int:
    """Direct entrypoint for `agent-qa ship`."""
    p = argparse.ArgumentParser(prog="agent-qa ship", description="Post-review DoD closure & cleanup (/ship)")
    _add_ship_args(p)
    args = p.parse_args(argv if argv is not None else sys.argv[1:])
    args.subcommand = "ship"
    return _dispatch_parsed(args)


def teamwork_main(argv: Optional[List[str]] = None) -> int:
    """Direct entrypoint for `agent-qa teamwork`."""
    p = argparse.ArgumentParser(prog="agent-qa teamwork", description="Opt-in parallel execution & broker (/teamwork)")
    _add_teamwork_args(p)
    args = p.parse_args(argv if argv is not None else sys.argv[1:])
    args.subcommand = "teamwork"
    return _dispatch_parsed(args)


if __name__ == "__main__":
    sys.exit(main())
