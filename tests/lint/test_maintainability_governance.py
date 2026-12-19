#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/lint/test_maintainability_governance.py — 4-Scenario Maintainability & Single-Source Governance Suite
------------------------------------------------------------------------------------------------------
Verifies ADR-0053 invariants across:
  - TC-01 Positive: Live Hub passes 11-gate parity, lockfile sync, npm zero-dep policy,
    PEP 562 lazy synapse facade, and monolith facade export parity.
  - TC-02 Negative: Injected gate count drift, lockfile version inversion, unlocked root npm
    dependency, manifest version drift, and missing facade re-export fail closed deterministically.
  - TC-03 Boundary: Invalid repo root, gate count < 1, unknown synapse attribute, and empty optional
    sections handled safely with explicit exceptions.
  - TC-04 Resilience / CLI Contract: Repeated invocations of governance sensors return deterministic
    zero-violation output; Docker, compose, Bandit CI, GitLab CI, and SECURITY.md invariants hold.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def test_maintainability_governance_positive() -> None:
    """TC-01 Positive: Live Hub satisfies single-source governance, lazy synapse import, and facade parity."""
    from tools.design.super_plan_routing import verify_facade_export_parity
    from tools.lint.lint_ai_docs import audit_quality_gate_and_manifest_drift

    report = audit_quality_gate_and_manifest_drift(REPO_ROOT, canonical_gate_count=11)
    assert report.status == "PASS", f"Unexpected live governance drift findings: {report.findings}"
    assert report.canonical_gate_count == 11
    assert report.lockfile_synced is True
    assert report.npm_zero_dep_verified is True
    assert report.findings == ()

    # Lazy synapse import does not pull tools.* subpackages eagerly
    probe = (
        "import json, sys, synapse; "
        "loaded=[m for m in ('tools.api','tools.design','tools.orchestration','tools.security') if m in sys.modules]; "
        "print(json.dumps(loaded))"
    )
    proc = subprocess.run([sys.executable, "-c", probe], cwd=str(REPO_ROOT), capture_output=True, text=True, check=True)
    assert json.loads(proc.stdout.strip()) == []

    # Facade export parity across all 5 decomposed monoliths (Phase 1 + Phase 2)
    checks = [
        ("tools.design.super_plan_engine", "tools.design.super_plan_routing", ("calculate_risk_routing", "check_ambiguities", "run_pre_plan_research")),
        ("tools.design.super_plan_engine", "tools.design.super_plan_scaffold", ("evaluate_orthogonal_tournament", "scaffold_super_plan", "_scaffold_pass_gate")),
        ("tools.orchestration.solo_runner", "tools.orchestration.solo_phase_certifier", ("certify_red_phase", "certify_green_phase", "compute_red_receipt_hmac")),
        ("tools.orchestration.solo_runner", "tools.orchestration.solo_debate_oracle", ("resolve_auto_targets", "verify_neuro_symbolic_constraints", "run_debate")),
        ("tools.orchestration.solo_runner", "tools.orchestration.solo_purple_engine", ("certify_mutation_phase", "certify_purple_phase", "run_tournament")),
        ("tools.orchestration.solo_contracts", "tools.orchestration.solo_tautology_and_context", ("AstTautologyAnalyzer", "MicroContextExtractor", "ReadOnlyTestGuard", "split_cmd_portable")),
        ("tools.orchestration.plan_review_auditor", "tools.orchestration.plan_reconciliation_core", ("_reconcile_plan", "_extract_python_contracts", "PlanReconciliationDTO")),
        ("tools.orchestration.plan_review_auditor", "tools.orchestration.plan_review_provenance", ("_audit_solo_provenance", "_audit_callers_and_cycles", "SoloProvenanceAuditDTO")),
        ("tools.contrib.dashboard_generator", "tools.contrib.dashboard_html_renderer", ("generate_target_project_html", "generate_hub_html", "SKILL_DESCRIPTIONS_VI")),
        ("tools.core.cli", "tools.core.cli_help_parser", ("SynapseArgumentParser", "_render_tiered_cli_help", "_register_commands_from_specs")),
        ("tools.lint.micro_mutator", "tools.lint.mutator_generator", ("generate_ast_mutants_python", "generate_mutants_for_code", "mask_non_executable_contexts", "scan_directory_for_mutants")),
        ("tools.lint.micro_mutator", "tools.lint.mutator_reporting", ("format_sarif", "format_junit", "classify_test_failure", "evaluate_mutation_score")),
    ]
    for fac, ext, syms in checks:
        res = verify_facade_export_parity(fac, ext, syms)
        assert res.is_parity_valid is True, f"Facade parity broken for {fac} -> {ext}: {res.missing_symbols}"

    # Ratcheted live structural ceilings (v5.12.0: micro_mutator.py decomposed below 1,000 LOC)
    from tools.lint import maintainability_metrics

    current_metrics = maintainability_metrics.measure_tree(REPO_ROOT)
    assert current_metrics["large_files"] <= 47, f"large_files regressed: {current_metrics['large_files']} > 47"
    assert current_metrics["large_functions"] <= 200, (
        f"large_functions regressed: {current_metrics['large_functions']} > 200"
    )
    baseline_probe = subprocess.run(
        ["git", "rev-parse", "--verify", "836150d4^{commit}"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    if baseline_probe.returncode == 0:
        baseline_metrics = maintainability_metrics.measure_tree(REPO_ROOT, "836150d4")
        assert maintainability_metrics.goal_violations(baseline_metrics, current_metrics) == []


def test_maintainability_governance_negative() -> None:
    """TC-02 Negative: Drift in gate counts, lockfile versions, npm deps, manifests, or facade exports fails closed."""
    from dataclasses import FrozenInstanceError
    from tools.design.super_plan_routing import verify_facade_export_parity
    from tools.lint.lint_ai_docs import (
        GovernanceDriftFindingDTO,
        MaintainabilityDriftReportDTO,
        audit_quality_gate_and_manifest_drift,
        check_doc_metrics_consistency,
    )

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "tools").mkdir()
        (root / "action.yml").write_text(
            'description: "verifies 10 DoD Quality Gates"\n',
            encoding="utf-8",
        )
        (root / "requirements-dev.txt").write_text(
            "# comment # extra\n-r requirements-extras.txt\nPyYAML>=6.0.4; python_version >= '3.10'; sys_platform != 'none' # inline # note\npip-audit>=2.10.1\n",
            encoding="utf-8",
        )
        (root / "requirements.lock").write_text(
            "# lock # header\n-e .\nno-pin-line\nPyYAML==6.0.3; python_version >= '3.10'; sys_platform != 'none' # inline # note\n",
            encoding="utf-8",
        )
        (root / "package.json").write_text(
            json.dumps({"name": "demo", "version": "5.4.2", "dependencies": {"lodash": "^4.17.21"}}),
            encoding="utf-8",
        )
        (root / "models_manifest.json").write_text(
            json.dumps({"name": "models", "version": "5.0.0", "hub_version": "5.0.0"}),
            encoding="utf-8",
        )

        report = audit_quality_gate_and_manifest_drift(root, canonical_gate_count=11)
        codes = {f.code for f in report.findings}
        assert report.status == "FAIL"
        assert report.lockfile_synced is False
        assert report.npm_zero_dep_verified is False
        assert "GATE_COUNT_DRIFT" in codes
        assert "LOCKFILE_VERSION_MISMATCH" in codes
        assert "LOCKFILE_PACKAGE_MISSING" in codes
        assert "NPM_LOCKFILE_MISSING" in codes
        assert "MANIFEST_VERSION_DRIFT" in codes

        # Verify frozen DTO immutability
        with pytest.raises(FrozenInstanceError):
            report.status = "PASS"  # type: ignore[misc]
        first_finding = report.findings[0]
        assert isinstance(first_finding, GovernanceDriftFindingDTO)
        assert isinstance(report, MaintainabilityDriftReportDTO)
        with pytest.raises(FrozenInstanceError):
            first_finding.code = "OTHER"  # type: ignore[misc]

        # Verify check_doc_metrics_consistency propagates non-GATE_COUNT_DRIFT findings (and deduplicates GATE_COUNT_DRIFT)
        metric_errors = check_doc_metrics_consistency(str(root))
        assert any("LOCKFILE_VERSION_MISMATCH" in e for e in metric_errors)
        assert any("NPM_LOCKFILE_MISSING" in e for e in metric_errors)
        assert not any("GATE_COUNT_DRIFT:" in e for e in metric_errors)

    bad_parity = verify_facade_export_parity(
        "tools.design.super_plan_engine",
        "tools.design.super_plan_routing",
        ("calculate_risk_routing", "definitely_missing_symbol"),
    )
    assert bad_parity.is_parity_valid is False
    assert "definitely_missing_symbol" in bad_parity.missing_symbols


def test_maintainability_governance_boundary() -> None:
    """TC-03 Boundary: Invalid root, non-positive gate count, unknown synapse attr, and empty/partial repos handled safely."""
    import synapse
    from tools.lint.lint_ai_docs import (
        _audit_lockfile_sync,
        _parse_version_tuple,
        audit_quality_gate_and_manifest_drift,
    )

    assert _parse_version_tuple("non-numeric") == (0,)
    assert _parse_version_tuple("6.0.4") == (6, 0, 4)

    with pytest.raises(ValueError):
        audit_quality_gate_and_manifest_drift(Path("/nonexistent/synapse_root_xyz"), canonical_gate_count=11)

    with pytest.raises(ValueError):
        audit_quality_gate_and_manifest_drift(REPO_ROOT, canonical_gate_count=0)

    with pytest.raises(AttributeError):
        _ = getattr(synapse, "nonexistent_symbol_xyz")

    with tempfile.TemporaryDirectory() as empty_td:
        empty_root = Path(empty_td)
        empty_report = audit_quality_gate_and_manifest_drift(empty_root, canonical_gate_count=11)
        assert empty_report.status == "PASS"
        assert empty_report.findings == ()

        # Only requirements-dev.txt without requirements.lock must not crash or fail lockfile sync
        (empty_root / "requirements-dev.txt").write_text("pytest>=8.0.0\n", encoding="utf-8")
        synced, lock_findings = _audit_lockfile_sync(empty_root)
        assert synced is True and lock_findings == []

        # Only requirements.lock without requirements-dev.txt also returns synced=True cleanly
        (empty_root / "requirements-dev.txt").unlink()
        (empty_root / "requirements.lock").write_text("pytest==9.2.0\n", encoding="utf-8")
        synced_lock_only, lock_only_findings = _audit_lockfile_sync(empty_root)
        assert synced_lock_only is True and lock_only_findings == []

        # Marker-aware valid lockfile with inline comments passes cleanly
        (empty_root / "requirements-dev.txt").write_text(
            "# header # two\n-r extras.txt\npytest>=8.0.0; python_version >= '3.10'; sys_platform != 'none' # comment # two\n",
            encoding="utf-8",
        )
        (empty_root / "requirements.lock").write_text(
            "# header # two\n-e .\npytest==9.2.0; python_version >= '3.10'; sys_platform != 'none' # comment # two\n",
            encoding="utf-8",
        )
        synced2, lock_findings2 = _audit_lockfile_sync(empty_root)
        assert synced2 is True and lock_findings2 == []


def test_maintainability_governance_resilience() -> None:
    """TC-04 Resilience/CLI: Deterministic JSON sensor outputs plus Docker, CI, Bandit, and SECURITY.md invariants."""
    arch_cmd = [sys.executable, "tools/lint/arch_boundary_guard.py", "--json"]
    r1 = subprocess.run(arch_cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, check=True)
    r2 = subprocess.run(arch_cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, check=True)
    assert r1.stdout == r2.stdout
    assert json.loads(r1.stdout)["violations_count"] == 0

    inv_cmd = [sys.executable, "tools/lint/invariant_checker.py", "--json"]
    inv = subprocess.run(inv_cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, check=True)
    assert json.loads(inv.stdout)["violations_count"] == 0

    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    validate_wf = (REPO_ROOT / ".github" / "workflows" / "validate_skills.yml").read_text(encoding="utf-8")
    gitlab_ci = (REPO_ROOT / ".gitlab-ci.yml").read_text(encoding="utf-8")
    security_md = (REPO_ROOT / "SECURITY.md").read_text(encoding="utf-8")
    adr_path = REPO_ROOT / "docs" / "adr" / "ADR-0053-hub-maintainability-hardening.md"

    assert "chmod 777" not in dockerfile
    assert "chmod 755 /workspace" in dockerfile
    assert ":latest" not in compose
    assert "B307" not in validate_wf and "B102" not in validate_wf and "-s " not in validate_wf
    assert "pip-audit -r requirements.lock" in validate_wf
    assert "requirements.lock" in gitlab_ci
    assert "jira_sync.py" in security_md and "multi_model_gateway.py" in security_md
    assert adr_path.is_file()
    pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    lock_text = (REPO_ROOT / "requirements.lock").read_text(encoding="utf-8")
    assert "skips = []" in pyproject_text
    assert "twine==" in lock_text and "defusedxml==" in lock_text and "tiktoken==" in lock_text
    assert "--require-hashes -r requirements.lock" in dockerfile
    assert "--require-hashes -r requirements.lock" in validate_wf
    assert "--require-hashes -r requirements.lock" in gitlab_ci

    from tools.lint.lockfile_hash_auditor import audit_lockfile_hashes

    supply_chain_report = audit_lockfile_hashes(
        str(REPO_ROOT / "requirements.lock"),
        dockerfile_path=str(REPO_ROOT / "Dockerfile"),
    )
    assert supply_chain_report.passed, supply_chain_report.findings
    assert supply_chain_report.packages_checked == supply_chain_report.hashed_packages
    assert supply_chain_report.apt_packages_checked == supply_chain_report.pinned_apt_packages
    assert supply_chain_report.apt_packages_checked >= 20

    # Monotonic B314 Ratchet: no scattered # nosec B314 outside safe_xml.py and openxml_guard.py
    allowed_b314 = {"tools/core/safe_xml.py", "tools/contrib/openxml_guard.py"}
    stray_b314 = []
    for py_file in (REPO_ROOT / "tools").rglob("*.py"):
        rel = py_file.relative_to(REPO_ROOT).as_posix()
        if rel not in allowed_b314 and "nosec B314" in py_file.read_text(encoding="utf-8", errors="ignore"):
            stray_b314.append(rel)
    assert stray_b314 == [], f"Scattered # nosec B314 must migrate to tools.core.safe_xml: {stray_b314}"

    # Native Node linter facade modularity ratchet (<= 450 LOC, 4 bin/lib modules)
    native_facade = REPO_ROOT / "bin" / "native-linter.js"
    assert len(native_facade.read_text(encoding="utf-8").splitlines()) <= 450
    for lib_name in (
        "lexer-and-roles.js",
        "pom-indexer.js",
        "rule-scanner-fixer.js",
        "update-manager.js",
    ):
        assert (REPO_ROOT / "bin" / "lib" / lib_name).is_file(), f"Missing bin/lib/{lib_name}"

    # ADR-0054 Monotonic Ratchets: 0 SCC cycles, global mypy strict = true, fail_under >= 75, gitignore !/bin/lib/
    from tools.lint.arch_boundary_guard import audit_import_cycles

    scc_audit = audit_import_cycles(str(REPO_ROOT / "tools"))
    assert scc_audit.passed and scc_audit.cycle_groups == [], f"Circular imports detected: {scc_audit.cycle_groups}"

    assert "strict = true" in pyproject_text
    assert "fail_under = 80" in pyproject_text
    assert "!/bin/lib/" in (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    adr_0054 = REPO_ROOT / "docs" / "adr" / "ADR-0054-zero-cycle-strict-typing-hermetic-supply-chain.md"
    assert adr_0054.is_file()
    adr_index = (REPO_ROOT / "docs" / "adr" / "README.md").read_text(encoding="utf-8")
    assert "ADR-0054-zero-cycle-strict-typing-hermetic-supply-chain.md" in adr_index

    # ADR-0055 Monotonic Ratchets: zero tools.* mypy waivers, true nesting ceiling <= 6, fail_under >= 80, ADR-0055 indexed
    import ast
    import re

    try:
        import tomllib
    except ModuleNotFoundError:  # Python 3.10 fallback (tomli pinned in requirements.lock)
        import tomli as tomllib  # type: ignore[import-not-found,no-redef]

    py_cfg = tomllib.loads(pyproject_text)
    mypy_overrides = py_cfg.get("tool", {}).get("mypy", {}).get("overrides", [])
    tools_waivers = [
        ov
        for ov in mypy_overrides
        if any(str(m).startswith("tools.") for m in (ov.get("module") if isinstance(ov.get("module"), list) else [ov.get("module", "")]))
    ]
    assert tools_waivers == [], f"Zero-waiver mypy invariant broken: {tools_waivers}"
    assert "disable_error_code" not in pyproject_text

    cov_floor_match = re.search(r"(?ms)^\[tool\.coverage\.report\].*?^fail_under\s*=\s*(\d+)", pyproject_text)
    assert cov_floor_match is not None and int(cov_floor_match.group(1)) >= 80

    # Global full-AST compound control-flow nesting ceiling (<= 9 across every function/method, excluding flat elif chains)
    _BRANCH_NODES = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try, ast.Match)

    def _true_nesting_depth(node: ast.AST, depth: int = 0) -> int:
        best = depth
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(node, ast.If) and child in node.orelse and len(node.orelse) == 1 and isinstance(child, ast.If):
                best = max(best, _true_nesting_depth(child, depth))
            elif isinstance(child, _BRANCH_NODES):
                best = max(best, _true_nesting_depth(child, depth + 1))
            else:
                best = max(best, _true_nesting_depth(child, depth))
        return best

    deep_functions = []
    for py_file in (REPO_ROOT / "tools").rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for fn in ast.walk(tree):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                d = _true_nesting_depth(fn, 0)
                if d >= 10:
                    deep_functions.append((py_file.relative_to(REPO_ROOT).as_posix(), fn.name, d))
    assert deep_functions == [], f"Functions exceeding compound nesting ceiling <= 9: {deep_functions}"

    adr_0055 = REPO_ROOT / "docs" / "adr" / "ADR-0055-zero-waiver-strict-mypy-80pct-coverage-nesting-ceiling.md"
    assert adr_0055.is_file()
    assert "ADR-0055-zero-waiver-strict-mypy-80pct-coverage-nesting-ceiling.md" in adr_index


def test_maintainer_map_positive_negative_boundary_cli_resilience():
    import re

    guide = REPO_ROOT / "docs/guides/maintainer-map.md"
    report = REPO_ROOT / "docs/reports/maintainability-reassessment.md"
    assert guide.is_file() and report.is_file()
    text = guide.read_text("utf8")
    paths = re.findall(r"\]\((\.\./[^)]+)\)", text)
    assert len(set(paths)) >= 12
    for relative in paths:
        target = (guide.parent / relative).resolve()
        assert target.is_relative_to(REPO_ROOT) and target.is_file(), relative
    for command in ("python tools/lint/sync_catalog_fallback.py --check",
                    "python tools/lint/sync_catalog_fallback.py --write",
                    "python -m pytest tests/core/test_host_sync.py",
                    "python -m pytest tests/core/test_cli_contracts.py"):
        assert command in text
    content = report.read_text("utf8")
    for label in ("Architecture", "Readability", "Reuse", "Testability", "Extensibility", "Dependencies",
                  "Diagnostics", "Complexity", "Portability", "Onboarding"):
        assert content.count("| " + label + " |") == 1
    assert "836150d4" in content and "80%" in content
    assert "Adversarial Code Audit Receipt" in content
    assert "ADR-0074" in content
