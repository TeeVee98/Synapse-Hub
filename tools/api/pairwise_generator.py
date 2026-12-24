#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

# -*- coding: utf-8 -*-
"""
tools/pairwise_generator.py — Pairwise (2-Way) Combinatorial Test Case Generator
Inspired by Composio / pypict / Microsoft PICT combinatorial testing patterns.
Provides deterministic constraint-aware t-way generation plus Compatibility Matrix
workflows (analyze, approve, sprint, emit, report) via tools/api/_pairwise_core.py
and tools/api/_compat_io.py.
100% UTF-8 No BOM.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

_TOOLS_ROOT = str(Path(__file__).resolve().parent.parent)
_REPO_ROOT = str(Path(__file__).resolve().parent.parent.parent)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tools  # noqa: E402
from tools.api import _compat_io as _io  # noqa: E402
from tools.api import _pairwise_core as _core  # noqa: E402

tools._configure_utf8()

VALID_BACKENDS = ("stdlib", "pict", "auto")
VALID_APPIUM_PROVIDERS = ("local", "browserstack", "saucelabs")
VALID_MERGE_STRATEGIES = ("sum", "latest")
ScalarValue = _core.ScalarValue


def generate_all_pairs(
    parameters: Mapping[str, Sequence[ScalarValue]],
) -> Set[Tuple[Tuple[str, ScalarValue], Tuple[str, ScalarValue]]]:
    """Generates all 2-way parameter value pairs."""
    param_keys = sorted(parameters.keys())
    all_pairs: Set[Tuple[Tuple[str, ScalarValue], Tuple[str, ScalarValue]]] = set()
    for i in range(len(param_keys)):
        for j in range(i + 1, len(param_keys)):
            p1, p2 = param_keys[i], param_keys[j]
            for v1 in parameters[p1]:
                for v2 in parameters[p2]:
                    all_pairs.add(((p1, v1), (p2, v2)))
    return all_pairs


def score_candidate(
    candidate: Mapping[str, ScalarValue],
    uncovered_pairs: Set[Tuple[Tuple[str, ScalarValue], Tuple[str, ScalarValue]]],
) -> int:
    """Calculates how many uncovered pairs a complete candidate test case satisfies."""
    keys = sorted(candidate.keys())
    count = 0
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            p1, p2 = keys[i], keys[j]
            if ((p1, candidate[p1]), (p2, candidate[p2])) in uncovered_pairs:
                count += 1
    return count


def _parse_json_arg(raw: str) -> Any:
    if raw.lstrip().startswith(("{", "[")):
        return json.loads(raw)
    return json.loads(Path(raw).read_text(encoding="utf-8"))


def _build_request_from_mapping(
    parameters: Mapping[str, Sequence[ScalarValue]],
    *,
    constraints: Sequence[str] = (),
    seeds: Sequence[Mapping[str, ScalarValue]] = (),
    weights: Optional[Mapping[str, Mapping[ScalarValue, float]]] = None,
    strength: int = 2,
    rng_seed: Optional[int] = None,
    backend: str = "stdlib",
) -> _core.PairwiseRequestDTO:
    w_tuple = tuple((k, tuple(v.items())) for k, v in (weights or {}).items())
    return _core.PairwiseRequestDTO(
        parameters=tuple((k, tuple(v)) for k, v in parameters.items()),
        constraints=tuple(constraints),
        seeds=tuple(tuple(sorted(s.items())) for s in seeds),
        weights=w_tuple,
        strength=strength,
        rng_seed=rng_seed,
        backend=backend,
    )


def generate_pairwise(
    parameters: Mapping[str, Sequence[ScalarValue]],
    *,
    constraints: Sequence[str] = (),
    seeds: Sequence[Mapping[str, ScalarValue]] = (),
    weights: Optional[Mapping[str, Mapping[ScalarValue, float]]] = None,
    strength: int = 2,
    rng_seed: Optional[int] = None,
    backend: str = "stdlib",
) -> List[Dict[str, ScalarValue]]:
    """Generate deterministic constraint-aware pairwise (or t-way) test configurations."""
    req = _build_request_from_mapping(
        parameters,
        constraints=constraints,
        seeds=seeds,
        weights=weights,
        strength=strength,
        rng_seed=rng_seed,
        backend=backend,
    )
    res = _core.solve_pairwise(req)
    return [dict(row) for row in res.test_cases]


def _add_analyze_args(p_analyze: argparse.ArgumentParser) -> None:
    p_analyze.add_argument("--project-dir", help="Project directory to inspect for platform signals.")
    p_analyze.add_argument("--project-name", help="Display name for the product or service.")
    p_analyze.add_argument("--platforms", default="", help="Comma-separated platforms (web,mobile,desktop).")
    p_analyze.add_argument("--features", default="", help="Comma-separated feature risk tags.")
    p_analyze.add_argument("--constraints", default="", help="JSON string or file path of extra DSL constraints.")
    p_analyze.add_argument("--strength", type=int, default=2, help="Combinatorial strength t (default: 2).")
    p_analyze.add_argument("--seed", type=int, default=42, help="Deterministic RNG tie-breaking seed.")
    p_analyze.add_argument("--backend", choices=VALID_BACKENDS, default="stdlib", help="Solver backend.")
    p_analyze.add_argument("--out", help="Write proposal JSON to this path.")
    p_analyze.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="Output JSON format.")


def _add_approve_args(p_approve: argparse.ArgumentParser) -> None:
    p_approve.add_argument("--proposal", required=True, help="Path to analyzed compat_proposal.json.")
    p_approve.add_argument("--baseline", default=".synapse/compat_baseline.json", help="Output locked baseline JSON path.")
    p_approve.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="Output JSON format.")


def _add_sprint_args(p_sprint: argparse.ArgumentParser) -> None:
    p_sprint.add_argument("--baseline", default=".synapse/compat_baseline.json", help="Path to approved baseline JSON.")
    p_sprint.add_argument("--sprint", required=True, help="Sprint identifier (e.g. S12) for deterministic rotation.")
    p_sprint.add_argument("--features", default="", help="Comma-separated impacted feature tags for this sprint.")
    p_sprint.add_argument("--changed-files", default="", help="Comma-separated changed file paths for auto mapping.")
    p_sprint.add_argument("--max-secondary", type=int, default=4, help="Max rotated secondary cells per sprint.")
    p_sprint.add_argument("--out", help="Write sprint matrix JSON to this path.")
    p_sprint.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="Output JSON format.")


def _add_emit_args(p_emit: argparse.ArgumentParser) -> None:
    p_emit.add_argument("--matrix", required=True, help="Approved baseline or sprint matrix JSON path.")
    p_emit.add_argument("--baseline", default="", help="Locked baseline JSON path for sprint verification.")
    p_emit.add_argument("--out-dir", required=True, help="Output directory for generated config files.")
    p_emit.add_argument("--targets", default="playwright,github,markdown", help="Comma-separated emit targets.")
    p_emit.add_argument("--appium-provider", choices=VALID_APPIUM_PROVIDERS, default="local", help="Appium capability provider.")
    p_emit.add_argument("--playwright-image", default="mcr.microsoft.com/playwright:v1.52.0-noble", help="Pinned GitLab Playwright image.")
    p_emit.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="Output JSON format.")


def _add_report_args(p_report: argparse.ArgumentParser) -> None:
    p_report.add_argument("--matrix", required=True, help="Planned baseline or sprint matrix JSON path.")
    p_report.add_argument("--inputs", default="", help="Comma-separated JUnit XML or JSON report files.")
    p_report.add_argument("--merge", choices=VALID_MERGE_STRATEGIES, default="sum", help="Duplicate cell merge policy.")
    p_report.add_argument("--cell-map", default="", help="Optional JSON object or file mapping filename to cell_id.")
    p_report.add_argument("--gate-tier1", type=float, default=100.0, help="Required Tier-1 pass rate percentage.")
    p_report.add_argument("--gate-overall", type=float, default=0.0, help="Required overall pass rate percentage.")
    p_report.add_argument("--out-json", default="", help="Optional path to write compact JSON report.")
    p_report.add_argument("--out-md", default="", help="Optional path to write Markdown report table.")
    p_report.add_argument("--html", default="", help="Optional opt-in path to write HTML heatmap.")
    p_report.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="Output JSON format.")


def build_parser() -> argparse.ArgumentParser:
    """Build hybrid CLI parser preserving legacy root flags alongside subcommands."""
    parser = argparse.ArgumentParser(description="Generate pairwise (t-way) matrices and compatibility plans.")
    parser.add_argument("--params", "-p", help="JSON string or file path containing parameter domains.")
    parser.add_argument("--constraints", help="JSON array or file path of PICT-style constraint rules.")
    parser.add_argument("--seeds", help="JSON array or file path of mandatory Tier-1 seed row objects.")
    parser.add_argument("--weights", help="JSON object or file path of parameter value tie-break weights.")
    parser.add_argument("--strength", type=int, default=2, help="Combinatorial strength t (default: 2).")
    parser.add_argument("--seed", type=int, default=None, help="Deterministic RNG seed for tie-breaking.")
    parser.add_argument("--backend", choices=VALID_BACKENDS, default="stdlib", help="Solver backend.")
    parser.add_argument("--json", action="store_true", help="Output JSON format.")

    subparsers = parser.add_subparsers(dest="command")
    p_analyze = subparsers.add_parser("analyze", help="Analyze project stack/features into an unapproved proposal.")
    _add_analyze_args(p_analyze)
    p_approve = subparsers.add_parser("approve", help="Approve and SHA-256 lock a compatibility proposal.")
    _add_approve_args(p_approve)
    p_sprint = subparsers.add_parser("sprint", help="Derive a feature-scoped matrix rotated for one sprint.")
    _add_sprint_args(p_sprint)
    p_emit = subparsers.add_parser("emit", help="Emit runnable config artifacts from an approved matrix.")
    _add_emit_args(p_emit)
    p_report = subparsers.add_parser("report", help="Aggregate JUnit/JSON results into a compact matrix report.")
    _add_report_args(p_report)
    return parser


def _emit_matrix_output(matrix: _core.CompatibilityMatrixDTO, as_json: bool) -> None:
    if as_json:
        print(json.dumps(_core.matrix_to_dict(matrix), indent=2))
    else:
        print(_core.render_matrix_summary_markdown(matrix))


def _csv_items(raw: str) -> List[str]:
    return [part.strip() for part in raw.split(",") if part.strip()]


def _handle_legacy(args: argparse.Namespace) -> int:
    if not args.params:
        params: Mapping[str, Sequence[ScalarValue]] = {
            "browser": ["chromium", "firefox", "webkit"],
            "viewport": ["desktop_1920x1080", "mobile_390x844"],
            "user_role": ["admin", "editor", "viewer"],
            "auth_state": ["logged_in", "anonymous"],
        }
    else:
        params = _parse_json_arg(args.params)
    constraints = _parse_json_arg(args.constraints) if args.constraints else []
    seeds = _parse_json_arg(args.seeds) if args.seeds else []
    weights = _parse_json_arg(args.weights) if args.weights else None
    all_pairs = generate_all_pairs(params)
    req = _build_request_from_mapping(
        params,
        constraints=constraints,
        seeds=seeds,
        weights=weights,
        strength=args.strength,
        rng_seed=args.seed,
        backend=args.backend,
    )
    res = _core.solve_pairwise(req)
    cases = [dict(row) for row in res.test_cases]
    if args.json:
        print(json.dumps({
            "total_full_permutations": res.total_full_permutations,
            "pairwise_test_count": res.pairwise_test_count,
            "total_2way_pairs": len(all_pairs),
            "valid_pairs_count": res.valid_pairs_count,
            "excluded_pairs_count": res.excluded_pairs_count,
            "reduction_pct": res.reduction_pct,
            "backend_used": res.backend_used,
            "test_cases": cases,
        }, indent=2))
    else:
        print(f"[PAIRWISE GENERATOR] Parameters: {len(params)} | Total Permutations: {res.total_full_permutations}")
        print(f"  Optimized Cases: {res.pairwise_test_count} (Valid tuples: {res.valid_pairs_count}, Excluded: {res.excluded_pairs_count})")
        print(f"  Reduction: {res.reduction_pct}% test case reduction! (backend={res.backend_used})")
        print("\nGenerated Test Matrix:")
        for idx, tc in enumerate(cases, 1):
            print(f"  TC-{idx:02d}: " + ", ".join(f"{k}={v}" for k, v in tc.items()))
    return 0


def _handle_subcommand(args: argparse.Namespace) -> int:
    as_json = bool(getattr(args, "json", False))
    if args.command == "analyze":
        extra_constraints = _parse_json_arg(args.constraints) if args.constraints else []
        matrix = _core.analyze_project_matrix(
            Path(args.project_dir) if args.project_dir else None,
            project_name=args.project_name,
            platforms=_csv_items(args.platforms),
            features=_csv_items(args.features),
            custom_constraints=extra_constraints,
            strength=args.strength,
            rng_seed=args.seed,
            backend=args.backend,
        )
        if args.out:
            _core.write_text_atomic(Path(args.out), json.dumps(_core.matrix_to_dict(matrix), indent=2) + "\n")
        _emit_matrix_output(matrix, as_json)
        return 0
    if args.command == "approve":
        locked = _core.approve_baseline(Path(args.proposal), Path(args.baseline))
        _emit_matrix_output(locked, as_json)
        return 0
    if args.command == "emit":
        written = _io.emit_configs(
            _core.read_json_mapping(Path(args.matrix)),
            out_dir=Path(args.out_dir),
            targets=_csv_items(args.targets),
            appium_provider=args.appium_provider,
            playwright_image=args.playwright_image,
            baseline_path=Path(args.baseline) if args.baseline else None,
        )
        paths_out = [str(p) for p in written]
        if as_json:
            print(json.dumps({"files": paths_out}, indent=2))
        else:
            for item in paths_out:
                print(f"Emitted: {item}")
        return 0
    if args.command == "report":
        inputs = [Path(p) for p in _csv_items(args.inputs)]
        cell_map = _parse_json_arg(args.cell_map) if args.cell_map else None
        rep = _io.aggregate_matrix_report(
            Path(args.matrix),
            inputs=inputs,
            merge_strategy=args.merge,
            cell_map=cell_map,
            gate_tier1=args.gate_tier1,
            gate_overall=args.gate_overall,
        )
        rep_json = json.dumps(_io.report_to_dict(rep), indent=2)
        rep_md = _io.render_report_markdown(rep)
        if args.out_json:
            _core.write_text_atomic(Path(args.out_json), rep_json + "\n")
        if args.out_md:
            _core.write_text_atomic(Path(args.out_md), rep_md)
        if args.html:
            _core.write_text_atomic(Path(args.html), _io.render_report_html(rep))
        print(rep_json if as_json else rep_md)
        return 0 if rep.gate_passed else 1
    sprint = _core.plan_sprint_matrix(
        Path(args.baseline),
        sprint_id=args.sprint,
        features=_csv_items(args.features),
        changed_files=_csv_items(args.changed_files),
        max_secondary_cells=args.max_secondary,
        out_path=Path(args.out) if args.out else None,
    )
    _emit_matrix_output(sprint, as_json)
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entrypoint preserving zero-arg sys.argv compatibility."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return _handle_subcommand(args) if args.command else _handle_legacy(args)
    except (ValueError, RuntimeError, OSError, json.JSONDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2 if isinstance(exc, _core.ApprovalRequiredError) else 1


if __name__ == "__main__":
    sys.exit(main())
