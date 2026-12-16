# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Unit tests for tools/lint/mipro_assertion_tuner.py (DSPy v2 MIPROv2 Prompt Tuner)."""

import json
import os
import shutil
from tests.helpers.cli_harness import run_cli_inprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS_DIR = os.path.join(ROOT_DIR, "tools")
for _p in (ROOT_DIR, TOOLS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tools.lint.mipro_assertion_tuner as mipro_mod
from tools.lint.mipro_assertion_tuner import MiproAssertionTuner


@pytest.fixture
def temp_module_dir():
    tmp_dir = tempfile.mkdtemp()
    yield tmp_dir
    shutil.rmtree(tmp_dir, ignore_errors=True)


def test_compile_module(temp_module_dir):
    """Positive: Offline compile_module emits heuristic screening fields and UNMEASURED mutation status."""
    tuner = MiproAssertionTuner(repo_root=temp_module_dir)
    out_file = os.path.join(temp_module_dir, "optimized_module.json")

    res = tuner.compile_module(signature_name="AssertionGenerator", trials=10, out_module=out_file)

    assert res["status"] == "PASS"
    assert res["module"] == "AssertionGenerator"
    assert res["measurement_kind"] == "heuristic_screening"
    assert res["heuristic_screening_score"] >= 0.85
    assert res["applicable_mutants"] == 0
    assert res["killed_mutants"] == 0
    assert res["mutation_score"] is None
    assert res["mutation_status"] == "UNMEASURED"
    assert res["certification"] == "SCREENED_ONLY"
    assert "optimized_mutation_score" not in res
    assert res["estimated_token_footprint"] <= 800
    assert os.path.exists(out_file)


def test_evaluate_compiled_module_negative_refuses_approved_when_screened_only(temp_module_dir):
    """Negative: evaluate() must refuse APPROVED on a screened-only artifact without live mutation."""
    tuner = MiproAssertionTuner(repo_root=temp_module_dir)
    out_file = os.path.join(temp_module_dir, "compiled_test.json")
    tuner.compile_module(signature_name="AssertionGenerator", trials=5, out_module=out_file)

    eval_res = tuner.evaluate(out_file)
    assert eval_res["status"] == "FAIL"
    assert eval_res["certification"] == "SCREENED_ONLY"
    assert eval_res["certification"] != "APPROVED"
    assert eval_res["mutation_status"] == "UNMEASURED"
    assert eval_res["mutation_score"] is None


def test_evaluate_measured_module_positive_approves_real_mutation(temp_module_dir):
    """Positive: evaluate() returns APPROVED only when mutation_status=MEASURED and applicable_mutants > 0."""
    tuner = MiproAssertionTuner(repo_root=temp_module_dir)
    measured_file = os.path.join(temp_module_dir, "measured_module.json")
    with open(measured_file, "w", encoding="utf-8") as f:
        json.dump(
            {
                "module": "AssertionGenerator",
                "measurement_kind": "live_mutation",
                "heuristic_screening_score": 0.91,
                "applicable_mutants": 10,
                "killed_mutants": 9,
                "mutation_score": 0.90,
                "mutation_status": "MEASURED",
                "certification": "APPROVED",
            },
            f,
        )

    eval_res = tuner.evaluate(measured_file)
    assert eval_res["status"] == "PASS"
    assert eval_res["certification"] == "APPROVED"
    assert eval_res["mutation_status"] == "MEASURED"
    assert eval_res["mutation_score"] == 0.90
    assert eval_res["applicable_mutants"] == 10


def test_evaluate_with_mutator_negative_zero_mutants_unmeasured(temp_module_dir, monkeypatch):
    """Negative & Boundary: total_mutants == 0 must NOT fallback to 0.85; must return UNMEASURED/FAIL."""
    target = Path(temp_module_dir) / "empty_target.py"
    target.write_text("# comment only\n", encoding="utf-8")

    import tools.lint.micro_mutator as mm

    monkeypatch.setattr(mm, "analyze_file", lambda path: [], raising=False)
    tuner = MiproAssertionTuner(repo_root=temp_module_dir)
    res = tuner.evaluate_with_mutator(
        target_file=str(target),
        instruction="Generate defensive assertions avoiding tautologies.",
    )
    assert res["status"] == "FAIL"
    assert res["applicable_mutants"] == 0
    assert res["killed_mutants"] == 0
    assert res["mutation_score"] is None
    assert res["mutation_status"] == "UNMEASURED"
    assert res["certification"] == "REJECTED"


def test_evaluate_with_mutator_positive_and_boundary_missing_target(temp_module_dir, monkeypatch):
    """Positive & Boundary: Real mutants >= 80% approve; missing target fails closed as UNMEASURED."""
    target = Path(temp_module_dir) / "real_target.py"
    target.write_text("x = 1\n", encoding="utf-8")

    import tools.lint.micro_mutator as mm

    monkeypatch.setattr(
        mm,
        "analyze_file",
        lambda path: [{"caught": True}, {"caught": True}, {"caught": True}, {"caught": True}, {"caught": False}],
        raising=False,
    )
    tuner = MiproAssertionTuner(repo_root=temp_module_dir)
    res_ok = tuner.evaluate_with_mutator(target_file=str(target), instruction="Generate defensive assertions.")
    assert res_ok["status"] == "PASS"
    assert res_ok["measurement_kind"] == "live_mutation"
    assert res_ok["applicable_mutants"] == 5
    assert res_ok["killed_mutants"] == 4
    assert res_ok["mutation_score"] == 0.8
    assert res_ok["mutation_status"] == "MEASURED"
    assert res_ok["certification"] == "APPROVED"

    res_missing = tuner.evaluate_with_mutator(
        target_file="does_not_exist.py",
        instruction="Generate defensive assertions.",
    )
    assert res_missing["status"] == "FAIL"
    assert res_missing["applicable_mutants"] == 0
    assert res_missing["killed_mutants"] == 0
    assert res_missing["total_mutants"] == 0
    assert res_missing["caught_mutants"] == 0
    assert res_missing["mutation_status"] == "UNMEASURED"
    assert res_missing["mutation_score"] is None
    assert res_missing["certification"] == "SCREENED_ONLY"


def test_evaluate_with_mutator_evaluate_target_path_and_dto_frozen(temp_module_dir, monkeypatch):
    """Positive, Negative & Boundary: Covers evaluate_target path, 0.80 boundary, and frozen DTO."""
    from dataclasses import FrozenInstanceError

    dto_cls = getattr(mipro_mod, "MiproCompileReceiptDTO", None)
    assert dto_cls is not None
    dto = dto_cls(
        status="PASS",
        module="AssertionGenerator",
        measurement_kind="heuristic_screening",
        heuristic_screening_score=0.95,
        applicable_mutants=0,
        killed_mutants=0,
        mutation_score=None,
        mutation_status="UNMEASURED",
        certification="SCREENED_ONLY",
    )
    with pytest.raises(FrozenInstanceError):
        setattr(dto, "status", "FAIL")

    target = Path(temp_module_dir) / "sample_target.py"
    target.write_text("x = 1\n", encoding="utf-8")

    import tools.lint.micro_mutator as mm

    # Explicitly verify analyze_file missing 'caught' key defaults to False (1/2 = 0.5 -> FAIL)
    monkeypatch.setattr(mm, "analyze_file", lambda _p: [{"caught": True}, {}], raising=False)
    tuner = MiproAssertionTuner(repo_root=temp_module_dir)
    res_half = tuner.evaluate_with_mutator(str(target), "Generate defensive assertions.")
    assert res_half["status"] == "FAIL"
    assert res_half["killed_mutants"] == 1
    assert res_half["applicable_mutants"] == 2
    assert res_half["mutation_score"] == 0.5
    assert res_half["certification"] == "REJECTED"

    # Now test real evaluate_target path (no analyze_file attribute)
    monkeypatch.delattr(mm, "analyze_file", raising=False)
    monkeypatch.setattr(mm, "evaluate_target", lambda _p: {"total_mutants": 5, "killed_mutants": 4})
    res_pass = tuner.evaluate_with_mutator(str(target), "Generate defensive assertions.")
    assert res_pass["status"] == "PASS"
    assert res_pass["applicable_mutants"] == 5
    assert res_pass["killed_mutants"] == 4
    assert res_pass["mutation_score"] == 0.8
    assert res_pass["certification"] == "APPROVED"

    monkeypatch.setattr(mm, "evaluate_target", lambda _p: {"total_mutants": 5, "killed_mutants": 3})
    res_low = tuner.evaluate_with_mutator(str(target), "Generate defensive assertions.")
    assert res_low["status"] == "FAIL"
    assert res_low["mutation_score"] == 0.6
    assert res_low["certification"] == "REJECTED"

    monkeypatch.setattr(mm, "evaluate_target", lambda _p: {"total_mutants": 0, "killed_mutants": 0})
    res_zero = tuner.evaluate_with_mutator(str(target), "Generate defensive assertions.")
    assert res_zero["status"] == "FAIL"
    assert res_zero["applicable_mutants"] == 0
    assert res_zero["killed_mutants"] == 0
    assert res_zero["total_mutants"] == 0
    assert res_zero["caught_mutants"] == 0
    assert res_zero["mutation_score"] is None
    assert res_zero["mutation_status"] == "UNMEASURED"

    monkeypatch.setattr(mm, "evaluate_target", lambda _p: {"total_mutants": None, "killed_mutants": None})
    res_none = tuner.evaluate_with_mutator(str(target), "Generate defensive assertions.")
    assert res_none["status"] == "FAIL"
    assert res_none["applicable_mutants"] == 0
    assert res_none["killed_mutants"] == 0


def test_mipro_cli_compile_and_evaluate_flags(temp_module_dir):
    """CLI: compile-module exits 0 with SCREENED_ONLY; evaluate on screened-only artifact exits 1."""
    script = Path(ROOT_DIR) / "tools" / "lint" / "mipro_assertion_tuner.py"
    out_file = os.path.join(temp_module_dir, "cli_compiled.json")

    comp = run_cli_inprocess(
        [sys.executable, str(script), "compile-module", "--signature", "AssertionGenerator", "--trials", "5", "--out-module", out_file],
        capture_output=True,
        text=True,
        check=False,
    )
    assert comp.returncode == 0, comp.stderr
    comp_data = json.loads(comp.stdout)
    assert comp_data["certification"] == "SCREENED_ONLY"
    assert comp_data["mutation_status"] == "UNMEASURED"

    ev = run_cli_inprocess(
        [sys.executable, str(script), "evaluate", "--module", out_file],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ev.returncode == 1
    ev_data = json.loads(ev.stdout)
    assert ev_data["status"] == "FAIL"
    assert ev_data["certification"] == "SCREENED_ONLY"
