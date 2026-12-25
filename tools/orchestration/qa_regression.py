# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Deterministic regression template generator and red/green/mutation validator (v7.9.0 M45)."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from typing import Any, Mapping, Sequence

from tools.orchestration.qa_case import CaseKey
from tools.orchestration.qa_incidents import (
    Incident,
    contains_executable_text,
    contains_secret_or_credential,
)
from tools.orchestration.qa_repair import TrialExecutionResult, TrialOutcome

DEFAULT_PAGE_METHODS: frozenset[str] = frozenset({
    "CheckoutPage.submit_order",
    "LoginPage.sign_in",
    "SearchPage.apply_filter",
    "CartPage.update_quantity",
})
_SUPPORTED_API_OPS: frozenset[str] = frozenset({
    "cart.load",
    "cart.update",
    "checkout.submit",
    "auth.sign_in",
    "search.filter",
})
_SUPPORTED_UI_OPS: frozenset[str] = frozenset({
    "ui.cart.open",
    "ui.checkout.submit",
    "ui.login.sign_in",
    "ui.search.filter",
})
_NON_BUSINESS_PREFIXES = (
    "importerror",
    "syntaxerror",
    "modulenotfounderror",
    "timeouterror",
    "runnererror",
    "fixtureerror",
    "zerodivisionerror",
    "typeerror",
    "nameerror",
    "attributeerror",
    "runtimeerror",
)
_INFRA_EXC_NAMES = (
    "ImportError",
    "ModuleNotFoundError",
    "SyntaxError",
    "ZeroDivisionError",
    "TypeError",
    "NameError",
    "AttributeError",
    "RuntimeError",
)
_SAFE_ENV_KEYS = (
    "PATH",
    "PATHEXT",
    "SYSTEMROOT",
    "WINDIR",
    "COMSPEC",
    "TEMP",
    "TMP",
    "TMPDIR",
    "LANG",
    "LC_ALL",
)
_TAUTOLOGICAL_ORACLES = frozenset({
    "",
    "ok",
    "pass",
    "passed",
    "fail",
    "failed",
    "error",
    "exception",
    "unknown",
    "none",
    "true",
})
_SLUG_RE = re.compile(r"[^a-z0-9_]+")
SnapshotRunner = Callable[[str, str, str, Path], TrialExecutionResult]


@dataclass(frozen=True)
class OracleContract:
    """Independent expected outcome contract bound to a regression candidate."""

    expected_behavior: str
    expected_status: int | None = None
    expected_field: str = ""
    expected_value: str = ""
    page_method: str = ""
    fixture_budget_rows: int = 3


@dataclass(frozen=True)
class RegressionProof:
    """Immutable proof linking a sanitized incident to red/green/mutation validation."""

    incident_id: str
    case_id: str
    red_sha: str
    green_sha: str
    project: str = ""
    engine: str = "pytest"
    target_path: str = ""
    generated_code: str = ""
    code_sha256: str = ""
    case_key: CaseKey | None = None
    red_failed_expected: bool = False
    green_clean_runs: int = 0
    mutation_caught: bool = False
    cleaned_up: bool = True
    duplicate_of: str | None = None
    verified: bool = False
    evidence_gap: str = ""
    reasons: tuple[str, ...] = ()


def _slug(value: str) -> str:
    cleaned = _SLUG_RE.sub("_", value.strip().lower()).strip("_")
    return cleaned or "incident"


def is_valid_independent_oracle(incident: Incident, oracle: OracleContract) -> tuple[bool, str]:
    """Ensure the oracle is explicit, non-tautological, and bounded."""
    expected = oracle.expected_behavior.strip().lower()
    if not expected:
        return False, "missing_oracle"
    if expected in _TAUTOLOGICAL_ORACLES or expected == incident.outcome_class.strip().lower():
        return False, "tautological_oracle"
    if oracle.fixture_budget_rows < 1 or oracle.fixture_budget_rows > 10:
        return False, "unbounded_fixture"
    if contains_secret_or_credential(oracle.expected_behavior) or contains_executable_text(oracle.expected_behavior):
        return False, "unsafe_oracle"
    if contains_secret_or_credential(oracle.expected_value) or contains_executable_text(oracle.expected_value):
        return False, "unsafe_oracle"
    return True, ""


def _render_api_pytest(incident: Incident, oracle: OracleContract, case_id: str) -> tuple[str, str]:
    slug = _slug(incident.incident_id)
    target = f"tests/regressions/test_{slug}.py"
    items = list(incident.synthetic_inputs[: oracle.fixture_budget_rows])
    inputs_repr = repr(dict(items))
    field_name = oracle.expected_field.strip() or "result"
    expected_val = oracle.expected_value.strip() or oracle.expected_behavior.strip()
    status_line = (
        f"    assert response['status'] == {int(oracle.expected_status)}\n"
        if oracle.expected_status is not None
        else ""
    )
    code = (
        "# SPDX-License-Identifier: MIT\n"
        f'"""Regression test for sanitized incident {incident.incident_id}."""\n'
        "from collections.abc import Iterator\n"
        "import pytest\n"
        "from sut_app import execute_operation\n\n\n"
        "@pytest.fixture\n"
        f"def fx_{slug}() -> Iterator[dict[str, str]]:\n"
        f"    data = {inputs_repr}\n"
        "    try:\n"
        "        yield data\n"
        "    finally:\n"
        "        data.clear()\n\n\n"
        f"def test_{slug}(fx_{slug}: dict[str, str]) -> None:\n"
        f"    # Case ID: {case_id}\n"
        f"    response = execute_operation({incident.operation!r}, fx_{slug})\n"
        f"{status_line}"
        f"    assert str(response[{field_name!r}]) == {expected_val!r}\n"
    )
    return target, code


def _render_ui_playwright(
    incident: Incident,
    oracle: OracleContract,
    case_id: str,
    known_page_methods: frozenset[str],
) -> tuple[str, str, str]:
    method_ref = oracle.page_method.strip()
    if not method_ref or method_ref not in known_page_methods or "." not in method_ref:
        return "", "", "missing_page_method"
    page_cls, method_name = method_ref.split(".", 1)
    slug = _slug(incident.incident_id)
    target = f"tests/regressions/{slug}.spec.ts"
    items = dict(incident.synthetic_inputs[: oracle.fixture_budget_rows])
    expected_val = oracle.expected_value.strip() or oracle.expected_behavior.strip()
    code = (
        "// SPDX-License-Identifier: MIT\n"
        "import { expect, test } from '@playwright/test';\n"
        f"import {{ {page_cls} }} from '../pages/{page_cls}';\n\n"
        f"test.describe('regression {incident.incident_id}', () => {{\n"
        "  test.afterEach(async ({ page }) => {\n"
        "    await page.context().clearCookies();\n"
        "  });\n\n"
        f"  test('{case_id}', async ({{ page }}) => {{\n"
        f"    const po = new {page_cls}(page);\n"
        f"    const result = await po.{method_name}({items!r});\n"
        f"    await expect(result).toContainText({expected_val!r});\n"
        "  });\n"
        "});\n"
    )
    return target, code, ""


def generate_regression_template(
    incident: Incident,
    oracle: OracleContract,
    *,
    known_page_methods: frozenset[str] = DEFAULT_PAGE_METHODS,
) -> tuple[str, str, str, str]:
    """Generate a deterministic pytest or Playwright regression template or report an evidence gap."""
    ok_oracle, oracle_reason = is_valid_independent_oracle(incident, oracle)
    if not ok_oracle:
        return "pytest", "", "", oracle_reason
    slug = _slug(incident.incident_id)
    case_id = f"reg::{incident.project or 'default'}::{slug}"
    if incident.shape == "api" and incident.operation in _SUPPORTED_API_OPS:
        target, code = _render_api_pytest(incident, oracle, case_id)
        return "pytest", target, code, ""
    if incident.shape == "ui" and incident.operation in _SUPPORTED_UI_OPS:
        target, code, gap = _render_ui_playwright(incident, oracle, case_id, known_page_methods)
        return "playwright", target, code, gap
    return "pytest", "", "", "unsupported_pattern"


def _has_canary_leak(code: str, forbidden_canaries: Sequence[str]) -> bool:
    if contains_secret_or_credential(code):
        return True
    return any(canary and canary in code for canary in forbidden_canaries)


def _is_expected_business_failure(res: TrialExecutionResult) -> bool:
    if res.outcome != TrialOutcome.FAIL:
        return False
    sig = res.failure_signature.strip().lower()
    return not any(sig.startswith(prefix) for prefix in _NON_BUSINESS_PREFIXES)


def run_pytest_snapshot_phase(
    phase: str,
    snapshot_dir: Path,
    generated_code: str,
    case_id: str,
    work_dir: Path,
    *,
    timeout_s: int = 20,
) -> TrialExecutionResult:
    """Execute a generated pytest regression inside an isolated temp snapshot phase."""
    phase_dir = work_dir / f"phase_{phase}"
    phase_dir.mkdir(parents=True, exist_ok=True)
    test_file = phase_dir / f"test_{_slug(case_id)}.py"
    test_file.write_text(generated_code, encoding="utf-8", newline="\n")
    env = {k: os.environ[k] for k in _SAFE_ENV_KEYS if k in os.environ}
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    env["PYTHONPATH"] = str(Path(snapshot_dir).resolve())
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", str(test_file)],
            cwd=str(phase_dir),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return TrialExecutionResult(outcome=TrialOutcome.INFRA_ERROR, failure_signature="TimeoutError: pytest_timeout")
    duration_ms = int((time.monotonic() - t0) * 1000)
    combined = (proc.stdout + "\n" + proc.stderr).strip()
    if proc.returncode == 0:
        return TrialExecutionResult(outcome=TrialOutcome.PASS, duration_ms=duration_ms)
    if proc.returncode in (2, 3, 4):
        return TrialExecutionResult(outcome=TrialOutcome.INFRA_ERROR, failure_signature=combined[:160], duration_ms=duration_ms)
    matched_exc = next((err for err in _INFRA_EXC_NAMES if err in combined), None)
    if matched_exc is not None and "AssertionError" not in combined:
        return TrialExecutionResult(
            outcome=TrialOutcome.INFRA_ERROR,
            failure_signature=f"{matched_exc}: {combined[:140]}",
            duration_ms=duration_ms,
        )
    sig = "AssertionError: business_assertion_failed" if "AssertionError" in combined else combined[:120]
    return TrialExecutionResult(outcome=TrialOutcome.FAIL, failure_signature=sig, duration_ms=duration_ms)


def _unverified_proof(
    incident: Incident,
    case_id: str,
    red_sha: str,
    green_sha: str,
    engine: str,
    target: str,
    code: str,
    reason: str,
    *,
    duplicate_of: str | None = None,
    evidence_gap: str = "",
    red_failed: bool = False,
    green_clean: int = 0,
    mutation_caught: bool = False,
    cleaned_up: bool = True,
) -> RegressionProof:
    digest = hashlib.sha256(code.encode("utf-8")).hexdigest() if code else ""
    return RegressionProof(
        incident_id=incident.incident_id,
        case_id=case_id,
        red_sha=red_sha,
        green_sha=green_sha,
        project=incident.project,
        engine=engine,
        target_path=target,
        generated_code=code,
        code_sha256=digest,
        case_key=CaseKey(project=incident.project, case_id=case_id, env="regression", revision=green_sha),
        red_failed_expected=red_failed,
        green_clean_runs=green_clean,
        mutation_caught=mutation_caught,
        cleaned_up=cleaned_up,
        duplicate_of=duplicate_of,
        verified=False,
        evidence_gap=evidence_gap,
        reasons=(reason,),
    )


def validate_regression_candidate(
    incident: Incident,
    oracle: OracleContract,
    *,
    red_sha: str,
    green_sha: str,
    runner: SnapshotRunner,
    existing_signatures: Mapping[str, str] | None = None,
    existing_case_ids: set[str] | None = None,
    known_page_methods: frozenset[str] = DEFAULT_PAGE_METHODS,
    repeat_green: int = 2,
    forbidden_canaries: Sequence[str] = (),
) -> RegressionProof:
    """Validate red failure, repeated green passes, mutation kill, dedup and cleanup."""
    case_id = f"reg::{incident.project or 'default'}::{_slug(incident.incident_id)}"
    if existing_signatures and incident.signature in existing_signatures:
        return _unverified_proof(
            incident, case_id, red_sha, green_sha, "pytest", "", "", "duplicate_case",
            duplicate_of=existing_signatures[incident.signature],
        )
    if existing_case_ids and case_id in existing_case_ids:
        return _unverified_proof(
            incident, case_id, red_sha, green_sha, "pytest", "", "", "duplicate_case", duplicate_of=case_id,
        )
    if not red_sha.strip() or not green_sha.strip() or red_sha.strip() == green_sha.strip():
        return _unverified_proof(incident, case_id, red_sha, green_sha, "pytest", "", "", "missing_snapshots")

    engine, target, code, gap = generate_regression_template(incident, oracle, known_page_methods=known_page_methods)
    if gap:
        return _unverified_proof(incident, case_id, red_sha, green_sha, engine, target, "", gap, evidence_gap=gap)
    if _has_canary_leak(code, forbidden_canaries):
        return _unverified_proof(incident, case_id, red_sha, green_sha, engine, target, "", "canary_leak_detected")

    clean_runs = 0
    red_failed = False
    mutation_caught = False
    work_path: Path | None = None
    with tempfile.TemporaryDirectory(prefix="synapse_reg_") as tmp:
        work_path = Path(tmp)
        red_res = runner("red", code, case_id, work_path)
        red_failed = _is_expected_business_failure(red_res)
        if not red_failed:
            return _unverified_proof(incident, case_id, red_sha, green_sha, engine, target, code, "red_did_not_fail")
        for _ in range(max(2, repeat_green)):
            g_res = runner("green", code, case_id, work_path)
            if g_res.outcome != TrialOutcome.PASS:
                return _unverified_proof(
                    incident, case_id, red_sha, green_sha, engine, target, code, "green_failed_or_flaky",
                    red_failed=True, green_clean=clean_runs,
                )
            clean_runs += 1
        mut_res = runner("mutation", code, case_id, work_path)
        mutation_caught = _is_expected_business_failure(mut_res)
        if not mutation_caught:
            return _unverified_proof(
                incident, case_id, red_sha, green_sha, engine, target, code, "mutation_not_caught",
                red_failed=True, green_clean=clean_runs,
            )

    cleaned_up = work_path is not None and not work_path.exists()
    code_digest = hashlib.sha256(code.encode("utf-8")).hexdigest()
    return RegressionProof(
        incident_id=incident.incident_id,
        case_id=case_id,
        red_sha=red_sha,
        green_sha=green_sha,
        project=incident.project,
        engine=engine,
        target_path=target,
        generated_code=code,
        code_sha256=code_digest,
        case_key=CaseKey(project=incident.project, case_id=case_id, env="regression", revision=green_sha),
        red_failed_expected=True,
        green_clean_runs=clean_runs,
        mutation_caught=True,
        cleaned_up=cleaned_up,
        verified=cleaned_up,
        evidence_gap="",
        reasons=("verified_red_green_mutation",) if cleaned_up else ("cleanup_failed",),
    )


def evaluate_incident_batch(
    items: Sequence[tuple[Incident, OracleContract]],
    *,
    red_sha: str,
    green_sha: str,
    runner: SnapshotRunner,
    known_page_methods: frozenset[str] = DEFAULT_PAGE_METHODS,
    forbidden_canaries: Sequence[str] = (),
) -> dict[str, Any]:
    """Evaluate a batch of incidents and report verified vs unsupported counts separately."""
    proofs: list[RegressionProof] = []
    seen_sigs: dict[str, str] = {}
    unsupported_reasons: dict[str, int] = {}
    rejected_reasons: dict[str, int] = {}
    for incident, oracle in items:
        proof = validate_regression_candidate(
            incident,
            oracle,
            red_sha=red_sha,
            green_sha=green_sha,
            runner=runner,
            existing_signatures=seen_sigs,
            known_page_methods=known_page_methods,
            forbidden_canaries=forbidden_canaries,
        )
        proofs.append(proof)
        if proof.verified:
            seen_sigs[incident.signature] = proof.case_id
        elif proof.evidence_gap:
            unsupported_reasons[proof.evidence_gap] = unsupported_reasons.get(proof.evidence_gap, 0) + 1
        else:
            key = proof.reasons[0] if proof.reasons else "rejected"
            rejected_reasons[key] = rejected_reasons.get(key, 0) + 1
    verified_count = sum(1 for p in proofs if p.verified)
    unsupported_count = sum(1 for p in proofs if p.evidence_gap)
    return {
        "total": len(items),
        "supported": len(items) - unsupported_count,
        "verified_count": verified_count,
        "unsupported_count": unsupported_count,
        "unsupported_reasons": unsupported_reasons,
        "rejected_reasons": rejected_reasons,
        "proofs": tuple(proofs),
    }


@dataclass(frozen=True)
class SelectionPairRecord:
    """Single chronological same-build full-vs-selected shadow comparison pair."""

    pair_id: str
    project: str
    build_sha: str
    full_wall_ms: int
    selected_wall_ms: int
    full_confirmed_defects: tuple[str, ...] = ()
    selected_confirmed_defects: tuple[str, ...] = ()
    critical_defects: tuple[str, ...] = ()
    flaky_ids: tuple[str, ...] = ()
    fallback_used: bool = False
    independent_oracle: bool = False
    full_receipt_digest: str = ""
    change_kind: str = "code"


@dataclass(frozen=True)
class SelectionTrial:
    """Immutable R95 shadow-mode SelectionTrial verdict comparing selection vs full truth."""

    candidate_sha: str
    evidence_digest: str
    status: str
    decision: str
    reduction_enabled: bool
    missed_critical: int
    pair_count: int
    project_count: int
    confirmed_defect_count: int
    critical_recall: float | None
    overall_recall: float | None
    median_time_saving: float | None
    fallback_count: int
    flaky_resolved_count: int
    full_receipt_digests: tuple[str, ...]
    reasons: tuple[str, ...]


def evaluate_selection_trial(
    pairs: Sequence[SelectionPairRecord],
    *,
    candidate_sha: str = "",
    min_pairs: int = 20,
    min_projects: int = 2,
    min_confirmed_defects: int = 10,
    min_overall_recall: float = 0.95,
    min_median_saving: float = 0.25,
) -> SelectionTrial:
    """Recompute deduplicated defect recall, critical misses, and saving from full-suite truth."""
    import json
    import statistics

    projects = sorted({p.project for p in pairs if p.project})
    flaky_all = {fid for p in pairs for fid in p.flaky_ids if fid}
    full_defects = {d for p in pairs for d in p.full_confirmed_defects if d and d not in flaky_all}
    sel_defects = {d for p in pairs for d in p.selected_confirmed_defects if d and d not in flaky_all} & full_defects
    crit_all = {d for p in pairs for d in p.critical_defects if d and d not in flaky_all} & full_defects
    missed_crit = len(crit_all - sel_defects)
    crit_recall = round(len(crit_all & sel_defects) / len(crit_all), 6) if crit_all else None
    overall_recall = round(len(sel_defects) / len(full_defects), 6) if full_defects else None
    savings = [
        (p.full_wall_ms - p.selected_wall_ms) / p.full_wall_ms
        for p in pairs
        if p.full_wall_ms > 0
    ]
    med_saving = round(float(statistics.median(savings)), 6) if savings else None
    receipts = tuple(p.full_receipt_digest for p in pairs if p.full_receipt_digest)
    fallback_count = sum(1 for p in pairs if p.fallback_used)

    reasons: list[str] = []
    if missed_crit > 0:
        reasons.append("critical_defect_missed")
    if len(pairs) < min_pairs:
        reasons.append("insufficient_pairs")
    if len(projects) < min_projects:
        reasons.append("insufficient_projects")
    if not all(p.independent_oracle for p in pairs):
        reasons.append("missing_independent_oracle")
    if len(receipts) < len(pairs) or not pairs:
        reasons.append("missing_full_receipt")
    if not full_defects:
        reasons.append("empty_truth_set")
    elif len(full_defects) < min_confirmed_defects:
        reasons.append("insufficient_defects")
    if overall_recall is not None and overall_recall < min_overall_recall:
        reasons.append("overall_recall_below_target")
    if med_saving is None or med_saving < min_median_saving:
        reasons.append("time_saving_below_target")

    if missed_crit > 0:
        status, decision, enabled = "critical_miss", "DENY", False
    elif not full_defects:
        status, decision, enabled = "inconclusive", "HOLD", False
    elif reasons:
        status, decision, enabled = "hold", "HOLD", False
    else:
        status, decision, enabled = "eligible_opt_in", "ALLOW", True

    payload = {
        "candidate_sha": candidate_sha,
        "status": status,
        "decision": decision,
        "pair_count": len(pairs),
        "project_count": len(projects),
        "full_defects": sorted(full_defects),
        "selected_defects": sorted(sel_defects),
        "critical_defects": sorted(crit_all),
        "missed_critical": missed_crit,
        "overall_recall": overall_recall,
        "median_time_saving": med_saving,
        "fallback_count": fallback_count,
        "receipts": list(receipts),
        "reasons": reasons,
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()
    return SelectionTrial(
        candidate_sha=candidate_sha,
        evidence_digest=digest,
        status=status,
        decision=decision,
        reduction_enabled=enabled,
        missed_critical=missed_crit,
        pair_count=len(pairs),
        project_count=len(projects),
        confirmed_defect_count=len(full_defects),
        critical_recall=crit_recall,
        overall_recall=overall_recall,
        median_time_saving=med_saving,
        fallback_count=fallback_count,
        flaky_resolved_count=len(flaky_all),
        full_receipt_digests=receipts,
        reasons=tuple(reasons),
    )
