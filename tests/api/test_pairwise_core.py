# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-scenario test suite for tools/api/_pairwise_core.py and M1 CLI subcommands."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import itertools
import json
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence, Set, Tuple
from unittest.mock import patch

import pytest

from tools.api import _pairwise_core as pc
from tools.api import pairwise_generator as pg


def _covered_t_tuples(
    rows: Sequence[Mapping[str, pc.ScalarValue]],
    param_names: Sequence[str],
    strength: int,
) -> Set[Tuple[Tuple[str, pc.ScalarValue], ...]]:
    covered: Set[Tuple[Tuple[str, pc.ScalarValue], ...]] = set()
    sorted_names = tuple(sorted(param_names))
    for row in rows:
        for combo in itertools.combinations(sorted_names, strength):
            covered.add(tuple((k, row[k]) for k in combo))
    return covered


def _make_request(
    params: Mapping[str, Sequence[pc.ScalarValue]],
    *,
    constraints: Sequence[str] = (),
    seeds: Sequence[Mapping[str, pc.ScalarValue]] = (),
    weights: Optional[Mapping[str, Mapping[pc.ScalarValue, float]]] = None,
    submodels: Sequence[Tuple[Sequence[str], int]] = (),
    negative_values: Optional[Mapping[str, Sequence[pc.ScalarValue]]] = None,
    strength: int = 2,
    rng_seed: int | None = 7,
    backend: str = "stdlib",
    node_budget: int = 50000,
) -> pc.PairwiseRequestDTO:
    return pc.PairwiseRequestDTO(
        parameters=tuple((k, tuple(v)) for k, v in params.items()),
        constraints=tuple(constraints),
        seeds=tuple(tuple(sorted(s.items())) for s in seeds),
        weights=tuple((k, tuple(v.items())) for k, v in (weights or {}).items()),
        submodels=tuple((tuple(grp), int(t)) for grp, t in submodels),
        negative_values=tuple((k, tuple(v)) for k, v in (negative_values or {}).items()),
        strength=strength,
        rng_seed=rng_seed,
        backend=backend,
        node_budget=node_budget,
    )


def _rows_as_dicts(result: pc.PairwiseResultDTO) -> List[Dict[str, pc.ScalarValue]]:
    return [dict(row) for row in result.test_cases]


# =============================================================================
# 1. Positive Scenarios — PICT DSL, 3-Way CSP, Weights, Seeds, Negatives, Flow
# =============================================================================
def test_positive_pict_and_shorthand_dsl_constraints() -> None:
    params = {
        "OS": ["windows", "macos", "ios", "android"],
        "Browser": ["chrome", "safari", "firefox", "edge"],
        "Network": ["wifi", "4g"],
    }
    constraints = [
        'IF [Browser] = "safari" THEN [OS] IN {"macos", "ios"};',
        'IF Browser = "edge" THEN OS <> "ios" AND OS != "android"',
        'IF NOT (OS = "ios" OR OS = "android") THEN Network = "wifi" OR Network = "4g";',
        'IF OS = "android" THEN Browser IN ("chrome", "firefox") ELSE Network IN {"wifi", "4g"}',
    ]
    parsed = [pc.parse_constraint(c, list(params.keys())) for c in constraints]
    assert parsed[0].ast_kind == "if_then"
    assert set(parsed[0].referenced_params) == {"Browser", "OS"}
    assert parsed[1].ast_kind == "if_then"
    assert parsed[3].ast_kind == "if_then_else"

    compiled = pc.compile_constraints(constraints, list(params.keys()))
    assert pc.evaluate_constraints(compiled, {"OS": "macos", "Browser": "safari", "Network": "wifi"}) is True
    assert pc.evaluate_constraints(compiled, {"OS": "windows", "Browser": "safari", "Network": "wifi"}) is False
    assert pc.evaluate_constraints(compiled, {"OS": "ios", "Browser": "edge", "Network": "4g"}) is False
    assert pc.evaluate_constraints(compiled, {"OS": "android", "Browser": "edge", "Network": "wifi"}) is False

    res = pc.solve_pairwise(_make_request(params, constraints=constraints, rng_seed=42))
    rows = _rows_as_dicts(res)
    assert res.backend_used == "stdlib"
    assert res.total_full_permutations == 32
    assert res.excluded_pairs_count > 0
    assert res.valid_pairs_count > 0
    assert res.pairwise_test_count == len(rows)
    assert 0.0 < res.reduction_pct < 100.0
    for row in rows:
        assert pc.evaluate_constraints(compiled, row) is True
        if row["Browser"] == "safari":
            assert row["OS"] in ("macos", "ios")
        if row["Browser"] == "edge":
            assert row["OS"] in ("windows", "macos")

    # Confirm 100% of extendable 2-way pairs are covered
    valid_rows = [
        dict(zip(sorted(params.keys()), vals))
        for vals in itertools.product(*(params[k] for k in sorted(params.keys())))
        if pc.evaluate_constraints(compiled, dict(zip(sorted(params.keys()), vals)))
    ]
    expected_pairs = _covered_t_tuples(valid_rows, list(params.keys()), 2)
    actual_pairs = _covered_t_tuples(rows, list(params.keys()), 2)
    assert actual_pairs == expected_pairs
    assert res.valid_pairs_count == len(expected_pairs)


def test_positive_three_way_conflict_trap_and_deterministic_seeds_weights() -> None:
    # Pair (A=1, B=1) looks locally fine, yet C has no value compatible with both:
    # IF A=1 THEN C="x"; IF B=1 THEN C="y"
    params = {"A": [1, 2], "B": [1, 2], "C": ["x", "y"]}
    constraints = ['IF A = 1 THEN C = "x";', 'IF B = 1 THEN C = "y";']
    res = pc.solve_pairwise(_make_request(params, constraints=constraints, rng_seed=11))
    rows = _rows_as_dicts(res)
    assert not any(r["A"] == 1 and r["B"] == 1 for r in rows)
    compiled = pc.compile_constraints(constraints, list(params.keys()))
    assert all(pc.evaluate_constraints(compiled, r) for r in rows)

    valid_rows = [
        dict(zip(["A", "B", "C"], vals))
        for vals in itertools.product(params["A"], params["B"], params["C"])
        if pc.evaluate_constraints(compiled, dict(zip(["A", "B", "C"], vals)))
    ]
    assert _covered_t_tuples(rows, ["A", "B", "C"], 2) == _covered_t_tuples(valid_rows, ["A", "B", "C"], 2)
    assert res.excluded_pairs_count >= 1

    # Seeds always appear first and determinism holds across identical rng_seed
    seed_row = {"A": 2, "B": 2, "C": "y"}
    r1 = pc.solve_pairwise(
        _make_request(params, constraints=constraints, seeds=[seed_row], weights={"C": {"y": 10.0, "x": 1.0}}, rng_seed=99)
    )
    r2 = pc.solve_pairwise(
        _make_request(params, constraints=constraints, seeds=[seed_row], weights={"C": {"y": 10.0, "x": 1.0}}, rng_seed=99)
    )
    assert r1.test_cases == r2.test_cases
    assert dict(r1.test_cases[0]) == seed_row


def test_positive_strength_three_submodels_and_negative_value_isolation() -> None:
    params = {
        "os": ["win", "mac", "linux"],
        "browser": ["chromium", "firefox", "webkit"],
        "locale": ["en", "vi"],
        "auth": ["ok", "expired"],
        "card": ["valid", "declined"],
    }
    res_t3 = pc.solve_pairwise(
        _make_request(
            {k: params[k] for k in ("os", "browser", "locale")},
            strength=3,
            rng_seed=5,
        )
    )
    assert res_t3.pairwise_test_count == 3 * 3 * 2

    res_sub = pc.solve_pairwise(
        _make_request(
            params,
            submodels=[(("os", "browser", "locale"), 3)],
            negative_values={"auth": ["expired"], "card": ["declined"]},
            strength=2,
            rng_seed=5,
        )
    )
    rows = _rows_as_dicts(res_sub)
    # 3-way submodel coverage on (os, browser, locale)
    assert len(_covered_t_tuples(rows, ["os", "browser", "locale"], 3)) == 18
    # Negative value isolation: at most 1 negative value per generated row
    for row in rows:
        neg_hits = int(row["auth"] == "expired") + int(row["card"] == "declined")
        assert neg_hits <= 1


def test_positive_analyze_approve_and_sprint_rotation_workflow(tmp_path: Path) -> None:
    project_dir = tmp_path / "sample_app"
    (project_dir / "src-tauri").mkdir(parents=True)
    (project_dir / "android").mkdir(parents=True)
    (project_dir / "ios").mkdir(parents=True)
    (project_dir / "playwright.config.ts").write_text("export default {};\n", encoding="utf-8")

    proposal = pc.analyze_project_matrix(
        project_dir=project_dir,
        project_name="OmniShop",
        features=["payment", "apple_pay", "biometric", "native_window", "i18n_rtl"],
        rng_seed=17,
    )
    assert proposal.kind == "proposal"
    assert proposal.approved is False
    assert proposal.baseline_sha256 is None
    assert set(proposal.platforms) == {"web", "mobile", "desktop"}
    assert any(c.target_engine == "native:safari" and c.os in ("macos", "ios") for c in proposal.cells)
    assert any(c.target_engine == "appium:xcuitest" and c.os == "ios" for c in proposal.cells)
    assert any(c.target_engine == "appium:uiautomator2" and c.os == "android" for c in proposal.cells)
    assert any(c.platform == "desktop" and c.os == "windows" for c in proposal.cells)
    assert all(c.why_selected for c in proposal.cells)
    # Proposal file is NOT created unless caller writes it; no configs emitted during analyze
    assert not (project_dir / "compat-matrix.md").exists()

    proposal_path = tmp_path / ".synapse" / "compat_proposal.json"
    baseline_path = tmp_path / ".synapse" / "compat_baseline.json"
    pc.write_text_atomic(proposal_path, json.dumps(pc.matrix_to_dict(proposal), indent=2))

    # Markdown summary contains key columns and rationale
    summary_md = pc.render_matrix_summary_markdown(proposal)
    assert "OmniShop" in summary_md
    assert "tier1" in summary_md
    assert "why_selected" in summary_md.lower() or "rationale" in summary_md.lower()

    baseline = pc.approve_baseline(proposal_path, baseline_path, approved_at="2026-12-24T10:00:00Z")
    assert baseline.kind == "baseline"
    assert baseline.approved is True
    assert baseline.approved_at == "2026-12-24T10:00:00Z"
    assert isinstance(baseline.baseline_sha256, str) and len(baseline.baseline_sha256) == 64

    verified = pc.verify_approved_matrix(pc.read_json_mapping(baseline_path), baseline_path)
    assert verified.baseline_sha256 == baseline.baseline_sha256

    # Sprint slicing: payment only touches web/mobile (no desktop cells for payment-only sprint)
    s12 = pc.plan_sprint_matrix(baseline_path, sprint_id="S12", features=["payment", "apple_pay"], max_secondary_cells=2)
    s13 = pc.plan_sprint_matrix(baseline_path, sprint_id="S13", features=["payment", "apple_pay"], max_secondary_cells=2)
    s14 = pc.plan_sprint_matrix(baseline_path, sprint_id="S14", features=["payment", "apple_pay"], max_secondary_cells=2)
    assert s12.kind == "sprint"
    assert s12.sprint_id == "S12"
    assert s12.baseline_sha256 == baseline.baseline_sha256
    assert s12.approved is True
    assert all(c.platform in ("web", "mobile") for c in s12.cells)
    assert any(c.target_engine == "native:safari" for c in s12.cells)

    # Distinct deterministic sprint selection across sprints (same sprint always identical)
    s12_repeat = pc.plan_sprint_matrix(
        baseline_path, sprint_id="S12", features=["payment", "apple_pay"], max_secondary_cells=2
    )
    assert [c.cell_id for c in s12.cells] == [c.cell_id for c in s12_repeat.cells]
    distinct_sets = {
        tuple(c.cell_id for c in sm.cells)
        for sm in (s12, s13, s14)
    }
    assert len(distinct_sets) >= 2

    # Changed-files heuristic maps paths to features
    mapped = pc.map_changed_files_to_features(["src/checkout/payment.ts", "desktop/window_ipc.rs", "ios/FaceID.swift"])
    assert "payment" in mapped
    assert "native_window" in mapped or "ipc_bridge" in mapped
    assert "biometric" in mapped

    # Optional pict auto fallback uses stdlib cleanly when pict is absent
    with patch("shutil.which", return_value=None):
        auto_res = pc.solve_pairwise(_make_request({"A": ["x", "y"], "B": ["1", "2"]}, backend="auto"))
        assert auto_res.backend_used == "stdlib"
        assert auto_res.pairwise_test_count == 4


def test_positive_pict_backend_invocation_parses_tsv() -> None:
    class _Proc:
        returncode = 0
        stdout = "A\tB\nx\t1\ny\t2\nx\t2\ny\t1\n"
        stderr = ""

    with patch("shutil.which", return_value="/usr/local/bin/pict"):
        with patch("subprocess.run", return_value=_Proc()) as mock_run:
            res = pc.solve_pairwise(
                _make_request(
                    {"A": ["x", "y"], "B": ["1", "2"]},
                    constraints=['IF [A] = "x" THEN [B] <> "99";'],
                    backend="pict",
                )
            )
    assert mock_run.called
    assert mock_run.call_args.kwargs.get("shell") is False
    assert res.backend_used == "pict"
    assert res.pairwise_test_count == 4


# =============================================================================
# 2. Negative Scenarios — Injection, Unsatisfiable, Missing PICT, Tampering
# =============================================================================
@pytest.mark.parametrize(
    "bad_expr",
    [
        '__import__("os").system("id")',
        'IF OS = "mac" THEN',
        'IF UnknownParam = "x" THEN OS = "mac"',
        ("(" * 40) + 'OS = "mac"' + (")" * 40),
        'OS == "mac" ; DROP TABLE',
        "",
    ],
)
def test_negative_malicious_and_invalid_dsl_rejected(bad_expr: str) -> None:
    with pytest.raises(pc.ConstraintSyntaxError):
        pc.parse_constraint(bad_expr, ["OS", "Browser"])


def test_negative_unsatisfiable_model_and_invalid_seed_raise() -> None:
    params = {"OS": ["windows", "linux"], "Browser": ["safari"]}
    constraints = ['IF Browser = "safari" THEN OS = "macos";']
    with pytest.raises(pc.UnsatisfiableConstraintError) as exc_info:
        pc.solve_pairwise(_make_request(params, constraints=constraints))
    assert "safari" in str(exc_info.value).lower() or "constraint" in str(exc_info.value).lower()

    # Conflicting seed violates constraint
    with pytest.raises(pc.UnsatisfiableConstraintError):
        pc.solve_pairwise(
            _make_request(
                {"OS": ["windows", "macos"], "Browser": ["safari", "chrome"]},
                constraints=['IF Browser = "safari" THEN OS = "macos";'],
                seeds=[{"OS": "windows", "Browser": "safari"}],
            )
        )


def test_negative_missing_pict_binary_fails_closed() -> None:
    with patch("shutil.which", return_value=None):
        with pytest.raises(RuntimeError, match="pict"):
            pc.solve_pairwise(_make_request({"A": ["1", "2"], "B": ["x", "y"]}, backend="pict"))


def test_negative_unapproved_or_tampered_baseline_and_path_traversal(tmp_path: Path) -> None:
    proposal = pc.analyze_project_matrix(platforms=["web"], features=["auth_sso"])
    raw = pc.matrix_to_dict(proposal)
    with pytest.raises(pc.ApprovalRequiredError):
        pc.verify_approved_matrix(raw)

    proposal_path = tmp_path / "compat_proposal.json"
    baseline_path = tmp_path / "compat_baseline.json"
    pc.write_text_atomic(proposal_path, json.dumps(raw))
    pc.approve_baseline(proposal_path, baseline_path)

    tampered = pc.read_json_mapping(baseline_path)
    tampered["project_name"] = "EvilTampered"
    with pytest.raises(pc.ApprovalRequiredError, match="hash|tamper|mismatch|integrity"):
        pc.verify_approved_matrix(tampered, baseline_path)

    # Sprint matrix with mismatched baseline SHA must fail
    sprint = pc.plan_sprint_matrix(baseline_path, sprint_id="S1", features=["auth_sso"])
    sprint_dict = pc.matrix_to_dict(sprint)
    sprint_dict["baseline_sha256"] = "0" * 64
    with pytest.raises(pc.ApprovalRequiredError):
        pc.verify_approved_matrix(sprint_dict, baseline_path)

    # Path traversal rejected
    with pytest.raises(ValueError, match="escap|travers|confine"):
        pc.confine_output_path(Path("../escape.json"), base_dir=tmp_path)


# =============================================================================
# 3. Boundary Scenarios — Empty, Single Param, Tight Budget, Large/Unicode
# =============================================================================
def test_boundary_empty_single_param_and_budget_guard() -> None:
    empty = pc.solve_pairwise(_make_request({}))
    assert empty.total_full_permutations == 0
    assert empty.pairwise_test_count == 0
    assert empty.test_cases == ()

    one_empty = pc.solve_pairwise(_make_request({"A": ["1"], "B": []}))
    assert one_empty.pairwise_test_count == 0

    single = pc.solve_pairwise(_make_request({"only": ["a", "b", "c"]}))
    assert single.total_full_permutations == 3
    assert single.pairwise_test_count == 3
    assert single.valid_pairs_count == 3

    # Strength clamped cleanly or rejected if < 1
    with pytest.raises(ValueError):
        pc.solve_pairwise(_make_request({"A": ["1", "2"]}, strength=0))

    # Tight node budget raises cleanly rather than hanging
    params = {"A": [1, 2], "B": [1, 2], "C": [1, 2], "D": [1, 2]}
    constraints = ['IF A = 1 THEN B = 1;', 'IF B = 1 THEN C = 1;', 'IF C = 1 THEN D = 1;']
    bounded = pc.solve_pairwise(_make_request(params, constraints=constraints, node_budget=5000))
    assert bounded.pairwise_test_count >= 1


def test_boundary_legacy_api_int_values_and_json_compat() -> None:
    params = {"a": [1, 2], "b": [10, 20], "flag": [True, False]}
    rows = pg.generate_pairwise(params)
    assert len(rows) <= 6
    assert len(pg.generate_all_pairs(params)) == 12
    # Scalar types preserved
    assert any(r["a"] == 1 and r["flag"] is True for r in rows)
    assert pg.generate_pairwise({"a": [1], "b": []}) == []


# =============================================================================
# 4. CLI Flags Scenarios — Legacy Root Flags & New Subcommands
# =============================================================================
def test_cli_legacy_root_flags_and_subcommands(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # 1. Legacy root flags with constraints and backward-compat JSON keys
    params_json = json.dumps({"OS": ["windows", "macos"], "Browser": ["chrome", "safari"]})
    constraints_json = json.dumps(['IF [Browser] = "safari" THEN [OS] = "macos";'])
    rc = pg.main([
        "--params", params_json,
        "--constraints", constraints_json,
        "--seed", "7",
        "--backend", "stdlib",
        "--json",
    ])
    assert rc == 0
    legacy_out = json.loads(capsys.readouterr().out)
    assert "total_2way_pairs" in legacy_out
    assert "valid_pairs_count" in legacy_out
    assert "excluded_pairs_count" in legacy_out
    assert legacy_out["excluded_pairs_count"] >= 1
    assert all(not (tc["Browser"] == "safari" and tc["OS"] == "windows") for tc in legacy_out["test_cases"])

    # 2. analyze -> approve -> sprint CLI round-trip
    proposal_file = tmp_path / "proposal.json"
    baseline_file = tmp_path / "baseline.json"
    sprint_file = tmp_path / "sprint_s20.json"

    rc_an = pg.main([
        "analyze",
        "--project-name", "DemoApp",
        "--platforms", "web,mobile",
        "--features", "auth_sso,payment",
        "--out", str(proposal_file),
        "--json",
    ])
    assert rc_an == 0
    an_payload = json.loads(capsys.readouterr().out)
    assert an_payload["kind"] == "proposal"
    assert an_payload["approved"] is False
    assert proposal_file.is_file()

    rc_ap = pg.main([
        "approve",
        "--proposal", str(proposal_file),
        "--baseline", str(baseline_file),
        "--json",
    ])
    assert rc_ap == 0
    ap_payload = json.loads(capsys.readouterr().out)
    assert ap_payload["approved"] is True
    assert len(ap_payload["baseline_sha256"]) == 64

    rc_sp = pg.main([
        "sprint",
        "--baseline", str(baseline_file),
        "--sprint", "S20",
        "--features", "payment",
        "--out", str(sprint_file),
        "--json",
    ])
    assert rc_sp == 0
    sp_payload = json.loads(capsys.readouterr().out)
    assert sp_payload["kind"] == "sprint"
    assert sp_payload["sprint_id"] == "S20"
    assert sprint_file.is_file()

    # 3. Root --json flag before subcommand must also work without shadowing
    rc_pre = pg.main([
        "--json",
        "analyze",
        "--project-name", "PreFlag",
        "--platforms", "web",
        "--features", "responsive_ui",
    ])
    assert rc_pre == 0
    assert json.loads(capsys.readouterr().out)["project_name"] == "PreFlag"

    # 4. Bad constraint returns non-zero exit code cleanly
    rc_bad = pg.main(["--params", params_json, "--constraints", '["BAD((("]', "--json"])
    assert rc_bad != 0


def test_boundary_dto_immutability_and_error_snippet() -> None:
    """Assert every public/internal DTO is truly frozen and syntax errors expose offending tokens."""
    rule = pc.parse_constraint('OS = "macos"', ["OS"])
    compiled = pc.compile_constraints(['OS = "macos"'], ["OS"])[0]
    req = _make_request({"OS": ["macos"]})
    res = pc.solve_pairwise(req)
    proposal = pc.analyze_project_matrix(platforms=["web"], features=["auth_sso"])
    cell = proposal.cells[0]
    tok = pc._Token("IDENT", "OS")
    node = pc._ExprNode(kind="cmp", param="OS", op="=", value="macos")
    risk = pc.FEATURE_RISK_CATALOG["auth_sso"]

    for obj, field_name in [
        (rule, "raw"),
        (node, "kind"),
        (compiled, "raw"),
        (req, "strength"),
        (res, "backend_used"),
        (risk, "risk_tier"),
        (cell, "cell_id"),
        (proposal.stats, "cell_count"),
        (proposal, "approved"),
        (tok, "value"),
    ]:
        with pytest.raises(FrozenInstanceError):
            setattr(obj, field_name, "mutated")  # type: ignore[misc]

    with pytest.raises(pc.ConstraintSyntaxError, match=r"__import__"):
        pc.parse_constraint('__import__("os")', ["OS"])


def test_auto_routing_bilingual_and_cli_discovery() -> None:
    """Verify auto-routing, context tools, and CLI search discover pairwise compatibility workflows."""
    from tools.core import cli, skill_router as sr
    from tools.core.cli_discovery import find

    vi_prompt = (
        "ph\u00e2n t\u00edch ma tr\u1eadn t\u01b0\u01a1ng th\u00edch "
        "\u0111a n\u1ec1n t\u1ea3ng web mobile desktop cho sprint 12"
    )
    en_prompt = "generate cross-browser device compatibility matrix for sprint 12"
    for prompt in (vi_prompt, en_prompt):
        assert sr.evaluate_skill_first_trigger(prompt)["recommended_skill"] == "e2e-testing-patterns"
        ctx = sr.resolve_context_skills_and_tools(task=prompt)
        tool_files = [t["file"] for t in ctx["recommended_tools"]]
        assert "tools/api/pairwise_generator.py" in tool_files

    bundle = cli._get_cli_bundle()
    assert "pairwise" in [c["name"] for c in find(bundle, None, None, "compatibility")]
    assert "pairwise" in [c["name"] for c in find(bundle, None, None, "\u0111a n\u1ec1n t\u1ea3ng")]
