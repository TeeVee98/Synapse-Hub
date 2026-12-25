# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Requirement traceability, ISO 29119-3 linting, and checklist lookup adapter.

Reuses authoritative Hub modules directly without duplicating scoring or
linting logic:
- tools.manual.requirement_trace
- tools.lint.manual_tc_linter
- tools.manual.checklist_query
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import sys
import tempfile
from typing import Any, Dict, Mapping, Sequence, Tuple

from desktop.qc_store import QCStore
from tools.lint.manual_tc_linter import STANDARD_13_COLUMNS, lint_test_case_file
from tools.manual.checklist_query import query_checklist
from tools.manual.requirement_trace import (
    RequirementLink,
    RequirementRecord,
    build_trace_matrix,
)

CHECKLIST_REL = Path("skills") / "02-test-design" / "rbt-manual-testing" / "references" / "field_validation_checklist.md"

__all__ = [
    "CHECKLIST_REL",
    "CoverageView",
    "resolve_checklist_path",
    "lookup_field_checklist",
    "project_cases_to_iso_markdown",
    "lint_cases",
    "analyze_coverage_gaps",
    "compute_coverage",
]


@dataclass(frozen=True)
class CoverageView:
    designed: int
    total: int
    verified_passed: int
    design_ratio: str
    verified_ratio: str
    candidate_build: str
    rows: tuple[dict[str, Any], ...]
    trace_matrix: dict[str, Any]
    gaps: tuple[dict[str, Any], ...] = ()
    contradictions: tuple[dict[str, Any], ...] = ()
    unresolved_count: int = 0
    role_matrix: tuple[dict[str, Any], ...] = ()


def resolve_checklist_path() -> Path:
    """Resolve field_validation_checklist.md from checkout or PyInstaller _MEIPASS."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / CHECKLIST_REL


def lookup_field_checklist(
    fields: list[str] | None = None,
    invariants: list[str] | None = None,
) -> dict[str, Any]:
    """Query the Hub 25-field validation checklist offline."""
    checklist = resolve_checklist_path()
    return query_checklist(fields=fields, invariants=invariants, checklist_path=str(checklist))


def _cell(value: Any) -> str:
    return str(value or "").replace("\r\n", "<br>").replace("\n", "<br>").replace("|", "\\|").strip()


def project_cases_to_iso_markdown(cases_meta: Sequence[Mapping[str, Any]]) -> tuple[str, list[str]]:
    """Project manual cases to the full 13-column ISO 29119-3 Markdown template.

    Never fabricates missing fields; records gaps explicitly in `missing_fields`.
    """
    lines = [
        "| " + " | ".join(STANDARD_13_COLUMNS) + " |",
        "| " + " | ".join(["---"] * len(STANDARD_13_COLUMNS)) + " |",
    ]
    missing_fields: list[str] = []
    for case in cases_meta:
        cid = str(case.get("case_id", "")).strip()
        refs = ", ".join(str(r).strip() for r in (case.get("requirement_refs") or ()) if str(r).strip())
        pre = str(case.get("preconditions") or "").strip()
        tdata = str(case.get("test_data") or "").strip()
        prio = str(case.get("priority") or "").strip()
        title = str(case.get("title") or "").strip()
        if not refs:
            missing_fields.append(f"{cid}: requirement_refs")
        if not pre:
            missing_fields.append(f"{cid}: preconditions")
        if not tdata:
            missing_fields.append(f"{cid}: test_data")
        steps = case.get("steps") or ()
        step_text = " ".join(f"{idx + 1}. {s.get('action', '')}" for idx, s in enumerate(steps))
        exp_text = " ".join(f"{idx + 1}. {s.get('expected', '')}" for idx, s in enumerate(steps))
        row_values = [
            cid,
            refs,
            "",
            "",
            title,
            pre,
            step_text,
            exp_text,
            prio,
            tdata,
            "",
            "",
            "",
        ]
        lines.append("| " + " | ".join(_cell(v) for v in row_values) + " |")
    return "\n".join(lines) + "\n", missing_fields


def lint_cases(cases_meta: Sequence[Mapping[str, Any]], *, profile: str | None = None) -> dict[str, Any]:
    """Lint manual cases through the authoritative Hub linter without guessing metadata."""
    markdown, missing_fields = project_cases_to_iso_markdown(cases_meta)
    missing_oracles: list[str] = []
    for case in cases_meta:
        cid = str(case.get("case_id", "")).strip()
        steps = case.get("steps") or ()
        if not steps or any(not str(s.get("expected") or "").strip() for s in steps):
            missing_oracles.append(cid)
    with tempfile.TemporaryDirectory(prefix="synapse-qc-lint-") as tmp:
        md_path = Path(tmp) / "cases.md"
        md_path.write_text(markdown, encoding="utf-8")
        result = lint_test_case_file(str(md_path), profile=profile)
    return {
        "lint_result": result,
        "missing_fields": missing_fields,
        "missing_oracles": missing_oracles,
        "markdown_preview": markdown,
    }


def _evaluate_requirement_state(
    rec_raw: Mapping[str, Any],
    matching_links: Sequence[Mapping[str, Any]],
    build_results: Mapping[Tuple[str, str], str],
    candidate_build: str,
    case_info_fn: Any,
) -> tuple[str, bool, bool, bool]:
    """Return (state, missing_oracle, is_designed, is_verified_passed) for one requirement."""
    if not matching_links:
        return "untested", False, False, False
    is_stale = any(
        str(lk["req_digest"]) != str(rec_raw["content_digest"])
        or str(lk["doc_version"]) != str(rec_raw["doc_version"])
        for lk in matching_links
    )
    statuses = [case_info_fn(str(lk["case_id"]), int(lk["case_revision"])) for lk in matching_links]
    missing_oracle = any(not has_oracle for st, has_oracle in statuses if st != "archived")
    approved_ids = sorted({
        str(lk["case_id"])
        for lk, (st, _) in zip(matching_links, statuses)
        if st == "approved"
    })
    draft_ids = sorted({
        str(lk["case_id"])
        for lk, (st, _) in zip(matching_links, statuses)
        if st == "draft"
    })
    if is_stale:
        return "stale", missing_oracle, False, False
    if approved_ids:
        all_passed = all(build_results.get((cid, candidate_build)) == "passed" for cid in approved_ids)
        return ("covered", missing_oracle, True, True) if all_passed else ("reviewed", missing_oracle, True, False)
    if draft_ids:
        return "proposed", missing_oracle, False, False
    return "untested", missing_oracle, False, False


def _collect_role_matrix(
    role_observations: Sequence[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    matrix: list[dict[str, Any]] = []
    contradictions: list[dict[str, Any]] = []
    for obs in role_observations:
        if not isinstance(obs, Mapping):
            continue
        role = str(obs.get("role") or "").strip()
        stage = str(obs.get("stage") or "").strip()
        if not role or not stage:
            continue
        ui_visible = bool(obs.get("ui_visible", False))
        allowed_op = bool(obs.get("allowed_op", False))
        persisted_effect = bool(obs.get("persisted_effect", False))
        entry = {
            "role": role,
            "stage": stage,
            "ui_visible": ui_visible,
            "allowed_op": allowed_op,
            "persisted_effect": persisted_effect,
        }
        matrix.append(entry)
        if stage != "before_revoke" and (allowed_op or persisted_effect):
            contradictions.append({"kind": "revoked_role_effect", **entry})
        if not ui_visible and persisted_effect:
            contradictions.append({"kind": "visibility_effect_mismatch", **entry})
    return matrix, contradictions


def analyze_coverage_gaps(
    store: QCStore,
    project_id: str,
    *,
    candidate_build: str,
    expected_roles: Sequence[str] = (),
    role_observations: Sequence[Mapping[str, Any]] = (),
    junit_results: Mapping[Tuple[str, str], str] | None = None,
    verified_evidence_refs: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Identify missing cases, unknown requirements, role gaps, and permission contradictions."""
    reqs_raw = store.list_requirements(project_id)
    links_raw = store.list_links(project_id)
    cases_raw = store.list_cases(project_id)
    build_results = dict(junit_results or {})
    ev_refs = {str(k).upper(): str(v) for k, v in (verified_evidence_refs or {}).items() if v}
    known_req_ids = {str(r["external_id"]).upper() for r in reqs_raw}
    exp_roles = {str(r).strip().lower() for r in expected_roles if str(r).strip()}

    case_roles: dict[str, str] = {}
    for c in cases_raw:
        cid = str(c["case_id"])
        rev = int(c["revision"])
        case_roles[cid] = store.get_case_revision(project_id, cid, rev).role.strip().lower()

    gaps: list[dict[str, Any]] = []
    contradictions: list[dict[str, Any]] = []
    seen_reqs: set[str] = set()
    for r in reqs_raw:
        rid = str(r["external_id"]).upper()
        if rid in seen_reqs:
            if r.get("conflict_flag"):
                contradictions.append({"kind": "requirement_conflict", "requirement_id": rid, "doc_version": r["doc_version"]})
            continue
        seen_reqs.add(rid)
        if r.get("conflict_flag"):
            contradictions.append({"kind": "requirement_conflict", "requirement_id": rid, "doc_version": r["doc_version"]})
        linked = [lk for lk in links_raw if str(lk["requirement_id"]).upper() == rid]
        if not linked:
            gaps.append({"kind": "missing_case", "requirement_id": rid, "detail": "No linked case"})
            continue
        covered_roles = {case_roles.get(str(lk["case_id"]), "") for lk in linked}
        missing_roles = sorted(role for role in exp_roles if role not in covered_roles)
        if missing_roles:
            gaps.append({"kind": "missing_role", "requirement_id": rid, "missing_roles": missing_roles})
        if ev_refs.get(rid) and any(build_results.get((str(lk["case_id"]), candidate_build)) == "failed" for lk in linked):
            contradictions.append({"kind": "evidence_outcome_conflict", "requirement_id": rid, "build_id": candidate_build})

    for c in cases_raw:
        for ref in c.get("requirement_refs") or ():
            ref_u = str(ref).strip().upper()
            if ref_u and ref_u not in known_req_ids:
                gaps.append({"kind": "unknown_requirement", "requirement_id": ref_u, "case_id": str(c["case_id"])})

    role_matrix, role_contradictions = _collect_role_matrix(role_observations)
    contradictions.extend(role_contradictions)
    return {
        "gaps": gaps,
        "contradictions": contradictions,
        "role_matrix": role_matrix,
        "unresolved_count": len(gaps) + len(contradictions),
    }


def compute_coverage(
    store: QCStore,
    project_id: str,
    *,
    candidate_build: str,
    junit_results: Mapping[Tuple[str, str], str] | None = None,
    verified_evidence_refs: Mapping[str, str] | None = None,
    expected_roles: Sequence[str] = (),
    role_observations: Sequence[Mapping[str, Any]] = (),
) -> CoverageView:
    """Compute requirement coverage keeping design coverage distinct from build verification."""
    reqs_raw = store.list_requirements(project_id)
    links_raw = store.list_links(project_id)
    build_results: Dict[Tuple[str, str], str] = dict(junit_results or {})
    ev_refs = {str(k).upper(): str(v) for k, v in (verified_evidence_refs or {}).items() if v}

    req_records = [
        RequirementRecord(
            document_id=str(r["doc_id"]),
            document_version=str(r["doc_version"]),
            source_anchor=str(r["source_anchor"]),
            requirement_id=str(r["external_id"]).upper(),
            content_digest=str(r["content_digest"]),
        )
        for r in reqs_raw
    ]
    req_links = [
        RequirementLink(
            document_version=str(lk["doc_version"]),
            source_anchor=str(lk["source_anchor"]),
            requirement_id=str(lk["requirement_id"]).upper(),
            case_id=str(lk["case_id"]),
            build_id=lk.get("build_id"),
        )
        for lk in links_raw
    ]

    matrix = build_trace_matrix(req_records, req_links, build_results, candidate_build)

    case_status_cache: dict[tuple[str, int], tuple[str, bool]] = {}

    def _case_info(cid: str, rev: int) -> tuple[str, bool]:
        key = (cid, rev)
        if key not in case_status_cache:
            try:
                cr = store.get_case_revision(project_id, cid, rev)
                has_oracle = bool(cr.steps) and all(bool((s.expected or "").strip()) for s in cr.steps)
                case_status_cache[key] = (cr.status, has_oracle)
            except Exception:
                case_status_cache[key] = ("missing", False)
        return case_status_cache[key]

    rows_out: list[dict[str, Any]] = []
    designed_ids: set[str] = set()
    passed_ids: set[str] = set()
    for rec_raw, m_row in zip(reqs_raw, matrix["rows"]):
        rid = m_row["requirement_id"]
        matching_links = [lk for lk in links_raw if str(lk["requirement_id"]).upper() == rid]
        state, missing_oracle, is_designed, is_passed = _evaluate_requirement_state(
            rec_raw, matching_links, build_results, candidate_build, _case_info
        )
        approved_ids = [
            str(lk["case_id"])
            for lk in matching_links
            if _case_info(str(lk["case_id"]), int(lk["case_revision"]))[0] == "approved"
        ]
        if is_designed:
            designed_ids.add(rid)
        if is_passed:
            passed_ids.add(rid)
        row_copy = dict(m_row)
        row_copy["state"] = state
        row_copy["missing_oracle"] = missing_oracle
        row_copy["has_case"] = bool(matching_links)
        row_copy["has_approved_case"] = bool(approved_ids)
        row_copy["executed_on_build"] = any((cid, candidate_build) in build_results for cid in approved_ids)
        row_copy["passed_on_build"] = state == "covered"
        row_copy["verified_evidence_ref"] = ev_refs.get(rid, "") if state == "covered" else ""
        rows_out.append(row_copy)

    gap_analysis = analyze_coverage_gaps(
        store,
        project_id,
        candidate_build=candidate_build,
        expected_roles=expected_roles,
        role_observations=role_observations,
        junit_results=build_results,
        verified_evidence_refs=ev_refs,
    )
    designed_count = len(designed_ids)
    verified_passed = len(passed_ids)
    total = len({r["requirement_id"] for r in rows_out})
    design_ratio = f"{designed_count}/{total}" if total > 0 else "unknown"
    verified_ratio = f"{verified_passed}/{total}" if total > 0 else "unknown"
    return CoverageView(
        designed=designed_count,
        total=total,
        verified_passed=verified_passed,
        design_ratio=design_ratio,
        verified_ratio=verified_ratio,
        candidate_build=candidate_build,
        rows=tuple(rows_out),
        trace_matrix=matrix,
        gaps=tuple(gap_analysis["gaps"]),
        contradictions=tuple(gap_analysis["contradictions"]),
        unresolved_count=int(gap_analysis["unresolved_count"]),
        role_matrix=tuple(gap_analysis["role_matrix"]),
    )
