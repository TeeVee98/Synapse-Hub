#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Consolidated plan/solo/review reconciliation tests."""

from __future__ import annotations

import ast
from dataclasses import FrozenInstanceError
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Dict
import pytest
from tools.orchestration.solo_contracts import compute_red_receipt_hmac
from tools.orchestration.plan_review_auditor import (
    CallerCompatibilityDTO,
    PlanReconciliationDTO,
    SoloProvenanceAuditDTO,
    UnifiedReviewReceiptDTO,
    _is_frozen_dataclass,
    _is_test_file,
    _parse_section1_targets,
    audit_plan_and_solo_execution,
    compute_review_verdict,
    sign_and_write_review_receipt,
    verify_review_receipt_hmac,
)
import tempfile


# === Consolidated from tests/orchestration/test_review_plan_solo_reconciliation.py ===

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)



def _write_file(base: Path, rel_path: str, content: str) -> Path:
    target = base / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


def _make_signed_red_receipt(
    repo_root: Path,
    test_rel_path: str,
    milestone_id: str = "M1",
    key: bytes = b"test-hmac-secret-key-0123456789abcdef",
) -> Dict[str, object]:
    test_file = repo_root / test_rel_path
    file_hash = hashlib.sha256(test_file.read_bytes()).hexdigest()
    norm_rel = test_rel_path.replace("\\", "/")
    tree_body = f"{norm_rel}:{file_hash}\n"
    tree_hash = hashlib.sha256(tree_body.encode("utf-8")).hexdigest()
    payload: Dict[str, object] = {
        "status": "CERTIFIED_RED",
        "certified_at": "2026-11-26T10:00:00+00:00",
        "commit_hash": "deadbeef12345678",
        "normalized_cmd": f"python -m pytest {norm_rel}",
        "executed_tests": [norm_rel],
        "test_tree_hash": tree_hash,
        "test_files": {norm_rel: file_hash},
        "failure_sha256": "a" * 64,
        "ttl_seconds": 1800,
        "milestone_id": milestone_id,
    }
    payload["receipt_hmac"] = compute_red_receipt_hmac(payload, key=key)
    return payload


def _make_valid_plan_md() -> str:
    return """# Spec-Driven Implementation Plan: Sample Payment Service

## 1. Affected Files & Blast Radius

### Target Files & Structural Anchors
| Action | File Path & Structural Anchor | Scope & Responsibility |
|---|---|---|
| `[CREATE]` | `src/payment.py` (New) | Payment processing engine |
| `[CREATE]` | `tests/test_payment.py` (New) | Unit test suite |

## 2. Data Flow & Interface Signatures

```python
from dataclasses import dataclass

@dataclass(frozen=True)
class PaymentResultDTO:
    tx_id: str
    amount: float
    approved: bool

def process_payment(tx_id: str, amount: float) -> PaymentResultDTO:
    ...
```

## 3. Atomic Milestones (Execution DAG)

### Milestone 1: Payment Engine
- **Node ID:** `M1` | **depends_on:** `[]`
- **Write Set:** `['src/payment.py', 'tests/test_payment.py']`
- **Pass Gate:** `python3 -m pytest tests/test_payment.py -q`

## 4. Verification Matrix ("Define the Exam in the Plan")

| ID | Test Scenario | Input / Precondition | Expected Output / Assertion | Verification Command |
|---|---|---|---|---|
| **TC-01** | Positive payment | Valid positive amount | Approved DTO | `python3 -m pytest tests/test_payment.py -k "test_process_payment_positive"` |
"""


# ==============================================================================
# 1. POSITIVE SCENARIO (TC-01)
# ==============================================================================


def test_positive_clean_solo_matches_super_plan(tmp_path: Path, monkeypatch):
    """Positive (TC-01): Clean /solo execution matching /super-plan returns APPROVED and 100% scores."""
    secret = "unit-test-review-hmac-secret-123456"
    monkeypatch.setenv("SYNAPSE_RECEIPT_HMAC_KEY", secret)

    _write_file(tmp_path, "plan.md", _make_valid_plan_md())
    _write_file(
        tmp_path,
        "src/payment.py",
        """from dataclasses import dataclass

@dataclass(frozen=True)
class PaymentResultDTO:
    tx_id: str
    amount: float
    approved: bool

def process_payment(tx_id: str, amount: float) -> PaymentResultDTO:
    return PaymentResultDTO(tx_id=tx_id, amount=amount, approved=amount > 0)
""",
    )
    _write_file(
        tmp_path,
        "tests/test_payment.py",
        """from src.payment import process_payment

def test_process_payment_positive():
    res = process_payment("TX-1", 42.5)
    assert res.approved is True
    assert res.amount == 42.5
""",
    )

    red_payload = _make_signed_red_receipt(
        tmp_path, "tests/test_payment.py", milestone_id="M1", key=secret.encode("utf-8")
    )
    _write_file(tmp_path, "reports/solo_receipts/M1_red.json", json.dumps(red_payload, indent=2))
    _write_file(
        tmp_path,
        "reports/solo_receipts/M1_mutation.json",
        json.dumps(
            {
                "status": "CERTIFIED_MUTATION",
                "passed": True,
                "mutation_score": 92.5,
                "required_threshold": 80.0,
                "killed": 37,
                "survived": 3,
                "target_details": {},
            }
        ),
    )
    _write_file(
        tmp_path,
        "decisions.tsv",
        "ts\tphase\tdecision\twhy\tevidence\tresult\n"
        "2026-11-26T10:00:00Z\tM1\tImplemented PaymentResultDTO\tPlan M1\ttests/test_payment.py\tPASS\n",
    )

    plan_dto, solo_dto, caller_dto, findings = audit_plan_and_solo_execution(
        repo_root=str(tmp_path),
        changed_files=["src/payment.py", "tests/test_payment.py"],
        diff_text="",
        plan_path="plan.md",
        milestone_id=None,
        strict_solo=True,
    )

    assert isinstance(plan_dto, PlanReconciliationDTO)
    assert plan_dto.passed is True
    assert plan_dto.alignment_score_pct == 100.0
    assert plan_dto.missing_planned_files == ()
    assert plan_dto.undeleted_files == ()
    assert plan_dto.unplanned_modified_files == ()
    assert plan_dto.drifted_contracts == ()
    assert plan_dto.missing_matrix_tests == ()

    assert isinstance(solo_dto, SoloProvenanceAuditDTO)
    assert solo_dto.solo_detected is True
    assert solo_dto.passed is True
    assert solo_dto.provenance_score_pct == 100.0
    assert solo_dto.decision_log_valid is True
    assert solo_dto.tampered_or_invalid_receipts == ()
    assert solo_dto.post_red_tampered_tests == ()
    assert solo_dto.mutation_scores.get("M1") == 92.5

    assert isinstance(caller_dto, CallerCompatibilityDTO)
    assert caller_dto.passed is True
    assert findings == []

    verdict, passed, exit_code = compute_review_verdict(findings, strict=False)
    assert verdict == "APPROVED"
    assert passed is True
    assert exit_code == 0

    receipt_path = tmp_path / "reports" / "code_review_receipt.json"
    receipt = sign_and_write_review_receipt(
        receipt_path=str(receipt_path),
        repo_root=str(tmp_path),
        verdict=verdict,
        passed=passed,
        target_scope="uncommitted",
        files_changed=2,
        must_fix_count=0,
        should_fix_count=0,
        nice_to_have_count=0,
        plan_reconciliation=plan_dto,
        solo_provenance=solo_dto,
        caller_compatibility=caller_dto,
    )
    assert isinstance(receipt, UnifiedReviewReceiptDTO)
    assert receipt.verdict == "APPROVED"
    assert len(receipt.receipt_hmac) == 64
    assert receipt_path.is_file()
    loaded = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert verify_review_receipt_hmac(loaded, key=secret.encode("utf-8")) is True

    # Verify all 4 DTOs enforce @dataclass(frozen=True) immutability
    with pytest.raises(FrozenInstanceError):
        plan_dto.passed = False  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        solo_dto.passed = False  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        caller_dto.passed = False  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        receipt.passed = False  # type: ignore[misc]


# ==============================================================================
# 2. NEGATIVE SCENARIOS (TC-02, TC-03, TC-04)
# ==============================================================================


def test_negative_plan_drift_and_missing_contracts(tmp_path: Path):
    """Negative (TC-02): Detects missing files, undeleted files, contract Any-widening, arity break, and tautology."""
    plan_md = """# Spec-Driven Implementation Plan: Drift Fixture

## 1. Affected Files & Blast Radius

| Action | File Path & Structural Anchor | Scope & Responsibility |
|---|---|---|
| `[CREATE]` | `src/missing_mod.py` (New) | Never created |
| `[DELETE]` | `src/legacy_old.py` (Delete) | Should have been removed |
| `[CREATE]` | `src/service.py` (New) | Core service |
| `[CREATE]` | `tests/test_service.py` (New) | Tests |

## 2. Data Flow & Interface Signatures

```python
from dataclasses import dataclass

@dataclass(frozen=True)
class OrderDTO:
    order_id: str
    total: float

def submit_order(order_id: str, total: float) -> OrderDTO:
    ...
```

## 3. Atomic Milestones (Execution DAG)

### Milestone 1: Service
- **Node ID:** `M1` | **depends_on:** `[]`
- **Write Set:** `['src/missing_mod.py', 'src/legacy_old.py', 'src/service.py', 'tests/test_service.py']`

## 4. Verification Matrix ("Define the Exam in the Plan")

| ID | Test Scenario | Input / Precondition | Expected Output / Assertion | Verification Command |
|---|---|---|---|---|
| **TC-01** | Real behavior | Valid | Pass | `python3 -m pytest tests/test_service.py -k "test_real_behavior"` |
| **TC-02** | Tautology check | Bad | Catch | `python3 -m pytest tests/test_service.py -k "test_tautology"` |
"""
    _write_file(tmp_path, "plan.md", plan_md)
    _write_file(tmp_path, "src/legacy_old.py", "OLD = True\n")
    _write_file(
        tmp_path,
        "src/service.py",
        """from dataclasses import dataclass
from typing import Any

@dataclass
class OrderDTO:
    order_id: str
    total: Any

def submit_order(order_id: str) -> OrderDTO:
    return OrderDTO(order_id=order_id, total=0)
""",
    )
    _write_file(
        tmp_path,
        "tests/test_service.py",
        """def test_tautology():
    assert False
""",
    )
    _write_file(tmp_path, "src/unrelated_creep.py", "X = 1\n")

    plan_dto, _, _, findings = audit_plan_and_solo_execution(
        repo_root=str(tmp_path),
        changed_files=["src/service.py", "tests/test_service.py", "src/unrelated_creep.py"],
        diff_text="",
        plan_path="plan.md",
        strict_solo=False,
    )

    assert plan_dto is not None
    assert plan_dto.passed is False
    assert plan_dto.alignment_score_pct < 100.0
    assert "src/missing_mod.py" in plan_dto.missing_planned_files
    assert "src/legacy_old.py" in plan_dto.undeleted_files
    assert "src/unrelated_creep.py" in plan_dto.unplanned_modified_files
    assert len(plan_dto.drifted_contracts) >= 2
    assert len(plan_dto.missing_matrix_tests) >= 2

    codes = {f["code"] for f in findings}
    assert "UNIMPLEMENTED_PLANNED_FILES" in codes
    assert "UNDELETED_PLANNED_FILES" in codes
    assert "CONTRACT_SIGNATURE_DRIFT" in codes
    assert "UNFROZEN_DTO_CONTRACT" in codes
    assert "UNVERIFIED_MATRIX_SCENARIOS" in codes
    assert "UNPLANNED_SCOPE_CREEP" in codes

    verdict, passed, exit_code = compute_review_verdict(findings, strict=False)
    assert verdict == "CHANGES_REQUESTED"
    assert passed is False
    assert exit_code == 1


def test_negative_tampered_solo_receipt_and_post_red_edit(tmp_path: Path, monkeypatch):
    """Negative (TC-03): Flags forged HMAC, post-Red test file relaxation, failed mutation, and strict missing solo."""
    secret = "unit-test-tamper-hmac-secret-99999"
    monkeypatch.setenv("SYNAPSE_RECEIPT_HMAC_KEY", secret)

    # Case A: Forged HMAC in M1_red.json
    _write_file(tmp_path, "tests/test_alpha.py", "def test_a():\n    assert 1 + 1 == 2\n")
    forged = _make_signed_red_receipt(
        tmp_path, "tests/test_alpha.py", milestone_id="M1", key=secret.encode("utf-8")
    )
    forged["receipt_hmac"] = "0" * 64
    _write_file(tmp_path, "reports/solo_receipts/M1_red.json", json.dumps(forged))

    # Case B: Valid HMAC in M2_red.json, then test_beta.py edited AFTER Red certification
    _write_file(tmp_path, "tests/test_beta.py", "def test_b():\n    assert compute(2) == 4\n")
    valid_m2 = _make_signed_red_receipt(
        tmp_path, "tests/test_beta.py", milestone_id="M2", key=secret.encode("utf-8")
    )
    _write_file(tmp_path, "reports/solo_receipts/M2_red.json", json.dumps(valid_m2))
    # Tamper test_beta.py after Red receipt was signed
    _write_file(tmp_path, "tests/test_beta.py", "def test_b():\n    assert True\n")

    # Case C: Mutation receipt below threshold with survived mutants
    _write_file(
        tmp_path,
        "reports/solo_receipts/M2_mutation.json",
        json.dumps(
            {
                "status": "MUTATION_REJECTED",
                "passed": False,
                "mutation_score": 60.0,
                "required_threshold": 80.0,
                "survived": 2,
                "target_details": {
                    "src/beta.py": {
                        "survived_mutants": [
                            {"line": 12, "operator": "Gt->GtE", "description": "Boundary condition survived"}
                        ]
                    }
                },
            }
        ),
    )

    _, solo_dto, _, findings = audit_plan_and_solo_execution(
        repo_root=str(tmp_path),
        changed_files=["tests/test_alpha.py", "tests/test_beta.py"],
        diff_text="",
        plan_path=None,
        strict_solo=True,
    )

    assert solo_dto is not None
    assert solo_dto.solo_detected is True
    assert solo_dto.passed is False
    assert solo_dto.provenance_score_pct < 100.0
    assert any("M1_red.json" in r for r in solo_dto.tampered_or_invalid_receipts)
    assert "tests/test_beta.py" in solo_dto.post_red_tampered_tests
    assert solo_dto.mutation_scores.get("M2") == 60.0
    assert len(solo_dto.survived_mutant_summaries) >= 1

    codes = {f["code"] for f in findings}
    assert "TAMPERED_RED_RECEIPT" in codes
    assert "TEST_DRIFT_AFTER_RED" in codes
    assert "MUTATION_THRESHOLD_FAILED" in codes

    verdict, passed, exit_code = compute_review_verdict(findings, strict=False)
    assert verdict == "CHANGES_REQUESTED"
    assert passed is False
    assert exit_code == 1

    # Case D: strict_solo=True in empty repo with zero receipts -> MISSING_SOLO_RECEIPTS
    empty_repo = tmp_path / "empty_strict"
    empty_repo.mkdir()
    _, empty_solo, _, empty_findings = audit_plan_and_solo_execution(
        repo_root=str(empty_repo),
        changed_files=[],
        diff_text="",
        plan_path=None,
        strict_solo=True,
    )
    assert empty_solo is not None
    assert empty_solo.passed is False
    assert any(f["code"] == "MISSING_SOLO_RECEIPTS" for f in empty_findings)


def test_negative_broken_downstream_caller_and_cycle(tmp_path: Path):
    """Negative (TC-04): Detects broken downstream call sites beyond diff and circular imports."""
    _write_file(
        tmp_path,
        "src/client.py",
        """def connect(host: str) -> str:
    return f"tcp://{host}"
""",
    )
    _write_file(
        tmp_path,
        "src/service_b.py",
        """from src.client import connect

def boot() -> str:
    return connect("db.internal", timeout=5)
""",
    )
    _write_file(
        tmp_path,
        "src/cycle_a.py",
        """import src.cycle_b

def ping():
    return "a"
""",
    )
    _write_file(
        tmp_path,
        "src/cycle_b.py",
        """import src.cycle_a

def pong():
    return "b"
""",
    )

    sample_diff = """diff --git a/src/client.py b/src/client.py
--- a/src/client.py
+++ b/src/client.py
@@ -1,2 +1,2 @@
-def connect(host: str, timeout: int = 5) -> str:
+def connect(host: str) -> str:
     return f"tcp://{host}"
"""

    _, _, caller_dto, findings = audit_plan_and_solo_execution(
        repo_root=str(tmp_path),
        changed_files=["src/client.py", "src/cycle_a.py", "src/cycle_b.py"],
        diff_text=sample_diff,
        plan_path=None,
        strict_solo=False,
    )

    assert caller_dto.passed is False
    assert "connect" in caller_dto.modified_symbols
    assert any("service_b.py:4" in site for site in caller_dto.broken_call_sites)
    assert len(caller_dto.import_cycles) >= 1

    codes = {f["code"] for f in findings}
    assert "BROKEN_DOWNSTREAM_CALLER" in codes
    assert "CIRCULAR_IMPORT_DETECTED" in codes


# ==============================================================================
# 3. BOUNDARY SCENARIO (TC-05)
# ==============================================================================


def test_boundary_clean_diff_no_plan_and_corrupt_receipt(tmp_path: Path):
    """Boundary (TC-05): Clean diff without plan, corrupt JSON receipt, missing plan, and syntax errors never crash."""
    # 1. Clean empty repo, no plan, no diff
    plan_dto, solo_dto, caller_dto, findings = audit_plan_and_solo_execution(
        repo_root=str(tmp_path),
        changed_files=[],
        diff_text="",
        plan_path=None,
        strict_solo=False,
    )
    assert plan_dto is None
    assert solo_dto is None
    assert caller_dto.passed is True
    assert findings == []

    # 2. Corrupt / truncated JSON in reports/solo_receipts/M1_red.json
    _write_file(tmp_path, "reports/solo_receipts/M1_red.json", "{truncated_json...")
    _, solo_corrupt, _, findings_corrupt = audit_plan_and_solo_execution(
        repo_root=str(tmp_path),
        changed_files=[],
        diff_text="",
        plan_path=None,
        strict_solo=False,
    )
    assert solo_corrupt is not None
    assert solo_corrupt.passed is False
    assert any(f["code"] == "CORRUPT_SOLO_RECEIPT" for f in findings_corrupt)

    # 3. Missing plan file path + syntax-broken Python file
    _write_file(tmp_path, "src/broken.py", "def broken(:\n    pass\n")
    plan_missing, _, caller_syntax, findings_missing = audit_plan_and_solo_execution(
        repo_root=str(tmp_path),
        changed_files=["src/broken.py"],
        diff_text="",
        plan_path="non_existent_plan.md",
        strict_solo=False,
    )
    assert plan_missing is not None
    assert plan_missing.passed is False
    assert caller_syntax.passed is False
    codes = {f["code"] for f in findings_missing}
    assert "PLAN_FILE_NOT_FOUND" in codes
    assert "SYNTAX_ERROR" in codes


# ==============================================================================
# 4. RESILIENCE & ARCHITECTURAL INVARIANTS (ACYCLIC + MILESTONE SCOPING)
# ==============================================================================


def test_resilience_acyclic_imports_and_milestone_scoping(tmp_path: Path):
    """Resilience: plan_review_auditor never imports solo_runner; milestone scoping isolates M1 from M2."""
    auditor_path = Path(REPO_ROOT) / "tools" / "orchestration" / "plan_review_auditor.py"
    tree = ast.parse(auditor_path.read_text(encoding="utf-8"))
    imported_modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported_modules.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported_modules.add(node.module)
    assert not any("solo_runner" in m for m in imported_modules), (
        f"Circular import guard violated: plan_review_auditor imports solo_runner ({imported_modules})"
    )

    # Milestone scoping: M1 implemented, M2 not yet created -> scoping to M1 passes 100%
    plan_md = """# Spec-Driven Implementation Plan: Two Milestones

## 1. Affected Files & Blast Radius

| Action | File Path & Structural Anchor | Scope & Responsibility |
|---|---|---|
| `[CREATE]` | `src/m1.py` (New) | Milestone 1 |
| `[CREATE]` | `src/m2.py` (New) | Milestone 2 |

## 2. Data Flow & Interface Signatures

```python
def run_m1(val: int) -> int:
    ...
```

## 3. Atomic Milestones (Execution DAG)

### Milestone 1: First
- **Node ID:** `M1` | **depends_on:** `[]`
- **Write Set:** `['src/m1.py']`

### Milestone 2: Second
- **Node ID:** `M2` | **depends_on:** `[M1]`
- **Write Set:** `['src/m2.py']`

## 4. Verification Matrix

| ID | Test Scenario | Input / Precondition | Expected Output / Assertion | Verification Command |
|---|---|---|---|---|
"""
    _write_file(tmp_path, "plan.md", plan_md)
    _write_file(tmp_path, "src/m1.py", "def run_m1(val: int) -> int:\n    return val + 1\n")

    plan_dto, _, _, findings = audit_plan_and_solo_execution(
        repo_root=str(tmp_path),
        changed_files=["src/m1.py"],
        diff_text="",
        plan_path="plan.md",
        milestone_id="M1",
        strict_solo=False,
    )
    assert plan_dto is not None
    assert plan_dto.milestone_scope == "M1"
    assert plan_dto.passed is True
    assert "src/m2.py" not in plan_dto.missing_planned_files
    assert findings == []

    # Tiered verdict strict vs non-strict on Should fix
    should_only = [{"severity": "Should fix", "code": "UNPLANNED_SCOPE_CREEP", "title": "x"}]
    v_norm, p_norm, rc_norm = compute_review_verdict(should_only, strict=False)
    assert (v_norm, p_norm, rc_norm) == ("APPROVED_WITH_NOTES", True, 0)
    v_strict, p_strict, rc_strict = compute_review_verdict(should_only, strict=True)
    assert (v_strict, p_strict, rc_strict) == ("CHANGES_REQUESTED", False, 1)

    # Helper boundary assertions (test-path matching, Section 1 tags, frozen dataclass AST detection)
    for test_path in (
        "tests/unit.py",
        "pkg/tests/unit.py",
        "test_unit.py",
        "unit_test.py",
        "login.spec.ts",
        "login.test.js",
    ):
        assert _is_test_file(test_path) is True, f"Expected test path: {test_path}"
    assert _is_test_file("src/payment.py") is False

    cm, dl = _parse_section1_targets(
        "| `[CREATE]` | `src/new.py` | a |\n"
        "| `[MODIFY]` | `src/existing.py` | b |\n"
        "| `[DELETE]` | `src/old.py` | c |\n"
    )
    assert cm == ["src/new.py", "src/existing.py"]
    assert dl == ["src/old.py"]

    dc_tree = ast.parse(
        "@dataclass(frozen=True)\nclass A:\n    x: int\n"
        "@dataclasses.dataclass(frozen=True)\nclass B:\n    x: int\n"
        "@dataclass(frozen=False)\nclass C:\n    x: int\n"
        "@dataclass\nclass D:\n    x: int\n"
        "@other_dec(frozen=True)\nclass E:\n    x: int\n"
        "@mod.other_dec(frozen=True)\nclass F:\n    x: int\n"
        "class G:\n    x: int\n"
    )
    cls_nodes = {n.name: n for n in dc_tree.body if isinstance(n, ast.ClassDef)}
    assert _is_frozen_dataclass(cls_nodes["A"]) is True
    assert _is_frozen_dataclass(cls_nodes["B"]) is True
    assert _is_frozen_dataclass(cls_nodes["C"]) is False
    assert _is_frozen_dataclass(cls_nodes["D"]) is False
    assert _is_frozen_dataclass(cls_nodes["E"]) is False
    assert _is_frozen_dataclass(cls_nodes["F"]) is False
    assert _is_frozen_dataclass(cls_nodes["G"]) is False


def test_standalone_strict_solo_receipt_scoping_without_milestone_or_plan(tmp_path: Path, monkeypatch):
    """Standalone --strict-solo scoping: global tdd_red/mutation receipts isolate stale M* receipts without skipping tamper checks."""
    secret = "standalone-receipt-scope-hmac-secret-01"
    monkeypatch.setenv("SYNAPSE_RECEIPT_HMAC_KEY", secret)

    # 1. Positive: valid global tdd_red_receipt.json + tdd_mutation_receipt.json pass even if stale M1_* receipts exist
    pos_repo = tmp_path / "pos_global"
    _write_file(pos_repo, "src/new_mod.py", "def ok() -> int:\n    return 1\n")
    _write_file(pos_repo, "tests/test_new_mod.py", "from src.new_mod import ok\n\ndef test_ok():\n    assert ok() == 1\n")
    _write_file(pos_repo, "tests/test_old_task.py", "def test_old():\n    assert True\n")

    global_red = _make_signed_red_receipt(pos_repo, "tests/test_new_mod.py", milestone_id="global", key=secret.encode("utf-8"))
    global_red.pop("milestone_id", None)
    global_red["receipt_hmac"] = compute_red_receipt_hmac(global_red, key=secret.encode("utf-8"))
    _write_file(pos_repo, "reports/tdd_red_receipt.json", json.dumps(global_red))
    _write_file(
        pos_repo,
        "reports/tdd_mutation_receipt.json",
        json.dumps(
            {
                "status": "CERTIFIED_MUTATION",
                "passed": True,
                "mutation_score": 90.0,
                "required_threshold": 80.0,
                "targets_evaluated": ["src/new_mod.py"],
                "target_details": {},
            }
        ),
    )
    # Leftover stale/forged milestone receipts from a previous task in reports/solo_receipts/
    stale_m1 = _make_signed_red_receipt(pos_repo, "tests/test_old_task.py", milestone_id="M1", key=secret.encode("utf-8"))
    stale_m1["receipt_hmac"] = "f" * 64
    _write_file(pos_repo, "reports/solo_receipts/M1_red.json", json.dumps(stale_m1))
    _write_file(
        pos_repo,
        "reports/solo_receipts/M1_mutation.json",
        json.dumps({"status": "MUTATION_REJECTED", "passed": False, "mutation_score": 20.0, "required_threshold": 80.0}),
    )

    _, solo_pos, _, findings_pos = audit_plan_and_solo_execution(
        repo_root=str(pos_repo),
        changed_files=["src/new_mod.py", "tests/test_new_mod.py"],
        diff_text="",
        plan_path=None,
        milestone_id=None,
        strict_solo=True,
    )
    assert solo_pos is not None
    assert solo_pos.passed is True
    assert findings_pos == []

    # 2. Negative: tampered tdd_red_receipt.json still fails even if a valid leftover M1_red.json exists
    tamper_repo = tmp_path / "neg_tampered_global"
    _write_file(tamper_repo, "tests/test_new_mod.py", "def test_ok():\n    assert 1 == 1\n")
    _write_file(tamper_repo, "tests/test_old_task.py", "def test_old():\n    assert 2 == 2\n")
    bad_global = _make_signed_red_receipt(tamper_repo, "tests/test_new_mod.py", key=secret.encode("utf-8"))
    bad_global.pop("milestone_id", None)
    bad_global["receipt_hmac"] = "0" * 64
    _write_file(tamper_repo, "reports/tdd_red_receipt.json", json.dumps(bad_global))
    valid_old_m1 = _make_signed_red_receipt(tamper_repo, "tests/test_old_task.py", milestone_id="M1", key=secret.encode("utf-8"))
    _write_file(tamper_repo, "reports/solo_receipts/M1_red.json", json.dumps(valid_old_m1))

    _, solo_tamper, _, findings_tamper = audit_plan_and_solo_execution(
        repo_root=str(tamper_repo),
        changed_files=["tests/test_new_mod.py"],
        diff_text="",
        plan_path=None,
        milestone_id=None,
        strict_solo=True,
    )
    assert solo_tamper is not None
    assert solo_tamper.passed is False
    assert any(f["code"] == "TAMPERED_RED_RECEIPT" for f in findings_tamper)

    # 3. Negative: global mutation receipt without global Red receipt must fail (stale M1_red cannot mask missing Red)
    missing_red_repo = tmp_path / "neg_missing_global_red"
    _write_file(missing_red_repo, "tests/test_old_task.py", "def test_old():\n    assert 2 == 2\n")
    _write_file(
        missing_red_repo,
        "reports/tdd_mutation_receipt.json",
        json.dumps({"status": "CERTIFIED_MUTATION", "passed": True, "mutation_score": 95.0, "required_threshold": 80.0}),
    )
    valid_old_m1_2 = _make_signed_red_receipt(
        missing_red_repo, "tests/test_old_task.py", milestone_id="M1", key=secret.encode("utf-8")
    )
    _write_file(missing_red_repo, "reports/solo_receipts/M1_red.json", json.dumps(valid_old_m1_2))

    _, solo_missing_red, _, findings_missing_red = audit_plan_and_solo_execution(
        repo_root=str(missing_red_repo),
        changed_files=["src/new_mod.py"],
        diff_text="",
        plan_path=None,
        milestone_id=None,
        strict_solo=True,
    )
    assert solo_missing_red is not None
    assert solo_missing_red.passed is False
    assert any(f["code"] == "MISSING_SOLO_RECEIPTS" for f in findings_missing_red)
    verdict, passed, exit_code = compute_review_verdict(findings_missing_red, strict=False)
    assert (verdict, passed, exit_code) == ("CHANGES_REQUESTED", False, 1)

    # 4. Negative: no global receipts and only unrelated leftover M1_red.json -> skipped by changed_files -> MISSING_SOLO_RECEIPTS
    unrelated_repo = tmp_path / "neg_unrelated_m1"
    _write_file(unrelated_repo, "tests/test_old_task.py", "def test_old():\n    assert 2 == 2\n")
    valid_old_m1_3 = _make_signed_red_receipt(
        unrelated_repo, "tests/test_old_task.py", milestone_id="M1", key=secret.encode("utf-8")
    )
    _write_file(unrelated_repo, "reports/solo_receipts/M1_red.json", json.dumps(valid_old_m1_3))
    # Edit test_old_task.py later; unrelated to current diff on src/new_mod.py + tests/test_new_mod.py
    _write_file(unrelated_repo, "tests/test_old_task.py", "def test_old():\n    assert 3 == 3\n")

    _, solo_unrel, _, findings_unrel = audit_plan_and_solo_execution(
        repo_root=str(unrelated_repo),
        changed_files=["src/new_mod.py", "tests/test_new_mod.py"],
        diff_text="",
        plan_path=None,
        milestone_id=None,
        strict_solo=True,
    )
    assert solo_unrel is not None
    assert solo_unrel.passed is False
    codes_unrel = {f["code"] for f in findings_unrel}
    assert "MISSING_SOLO_RECEIPTS" in codes_unrel
    assert "TEST_DRIFT_AFTER_RED" not in codes_unrel


def test_v21_strict_solo_requires_mutation_decisions_and_guards_waiver(tmp_path: Path, monkeypatch):
    """TC-04: --strict-solo rejects missing mutation receipt, missing decisions.tsv, tampered mutation HMAC, and fake AST waiver."""
    from tools.orchestration.solo_contracts import compute_mutation_receipt_hmac

    secret = "v21-strict-solo-secret-key-0123456"
    monkeypatch.setenv("SYNAPSE_RECEIPT_HMAC_KEY", secret)

    # A. Valid Red receipt + plan, missing M1_mutation.json -> MISSING_MUTATION_RECEIPT
    repo_a = tmp_path / "missing_mut"
    _write_file(repo_a, "plan.md", _make_valid_plan_md())
    _write_file(
        repo_a,
        "src/payment.py",
        "from dataclasses import dataclass\n\n@dataclass(frozen=True)\nclass PaymentResultDTO:\n"
        "    tx_id: str\n    amount: float\n    approved: bool\n\n"
        "def process_payment(tx_id: str, amount: float) -> PaymentResultDTO:\n"
        "    return PaymentResultDTO(tx_id=tx_id, amount=amount, approved=amount > 0)\n",
    )
    _write_file(
        repo_a,
        "tests/test_payment.py",
        'from src.payment import process_payment\n\ndef test_process_payment_positive():\n    assert process_payment("TX", 5.0).approved is True\n',
    )
    red_a = _make_signed_red_receipt(repo_a, "tests/test_payment.py", milestone_id="M1", key=secret.encode("utf-8"))
    _write_file(repo_a, "reports/solo_receipts/M1_red.json", json.dumps(red_a))
    _write_file(
        repo_a,
        "decisions.tsv",
        "ts\tphase\tdecision\twhy\tevidence\tresult\n2026-11-26T10:00:00Z\tM1\tDone\tPlan\ttests/test_payment.py\tPASS\n",
    )

    _, solo_a, _, findings_a = audit_plan_and_solo_execution(
        repo_root=str(repo_a),
        changed_files=["src/payment.py", "tests/test_payment.py"],
        diff_text="",
        plan_path="plan.md",
        milestone_id="M1",
        strict_solo=True,
    )
    assert solo_a is not None
    assert solo_a.passed is False
    assert "MISSING_MUTATION_RECEIPT" in {f["code"] for f in findings_a}

    # B. Signed valid mutation receipt, missing decisions.tsv with --plan -> MISSING_DECISION_LOG
    mut_ok = {
        "status": "CERTIFIED_MUTATION",
        "passed": True,
        "mutation_score": 90.0,
        "required_threshold": 80.0,
        "total_generated": 10,
        "killed": 9,
        "survived": 1,
        "targets_evaluated": ["src/payment.py"],
        "milestone_id": "M1",
    }
    mut_ok["receipt_hmac"] = compute_mutation_receipt_hmac(mut_ok, key=secret.encode("utf-8"))
    _write_file(repo_a, "reports/solo_receipts/M1_mutation.json", json.dumps(mut_ok))
    os.remove(repo_a / "decisions.tsv")

    _, solo_b, _, findings_b = audit_plan_and_solo_execution(
        repo_root=str(repo_a),
        changed_files=["src/payment.py", "tests/test_payment.py"],
        diff_text="",
        plan_path="plan.md",
        milestone_id="M1",
        strict_solo=True,
    )
    assert solo_b is not None
    assert solo_b.passed is False
    assert solo_b.decision_log_valid is False
    assert "MISSING_DECISION_LOG" in {f["code"] for f in findings_b}

    # C. AST_CONTRACT_VERIFIED bypass when total_generated > 0 & low score -> MUTATION_THRESHOLD_FAILED
    _write_file(
        repo_a,
        "decisions.tsv",
        "ts\tphase\tdecision\twhy\tevidence\tresult\n2026-11-26T10:00:00Z\tM1\tDone\tPlan\ttests/test_payment.py\tPASS\n",
    )
    fake_waiver = {
        "status": "AST_CONTRACT_VERIFIED",
        "passed": True,
        "mutation_score": 40.0,
        "required_threshold": 80.0,
        "total_generated": 5,
        "killed": 2,
        "survived": 3,
        "targets_evaluated": ["src/payment.py"],
        "milestone_id": "M1",
    }
    _write_file(repo_a, "reports/solo_receipts/M1_mutation.json", json.dumps(fake_waiver))
    _, solo_c, _, findings_c = audit_plan_and_solo_execution(
        repo_root=str(repo_a),
        changed_files=["src/payment.py"],
        diff_text="",
        plan_path="plan.md",
        milestone_id="M1",
        strict_solo=True,
    )
    assert solo_c is not None and solo_c.passed is False
    assert "MUTATION_THRESHOLD_FAILED" in {f["code"] for f in findings_c}

    # D. Tampered mutation receipt HMAC -> TAMPERED_MUTATION_RECEIPT
    tampered_mut = dict(mut_ok)
    tampered_mut["receipt_hmac"] = "0" * 64
    _write_file(repo_a, "reports/solo_receipts/M1_mutation.json", json.dumps(tampered_mut))
    _, solo_d, _, findings_d = audit_plan_and_solo_execution(
        repo_root=str(repo_a),
        changed_files=["src/payment.py"],
        diff_text="",
        plan_path="plan.md",
        milestone_id="M1",
        strict_solo=True,
    )
    assert solo_d is not None and solo_d.passed is False
    assert "TAMPERED_MUTATION_RECEIPT" in {f["code"] for f in findings_d}

    # E. Red receipt with non-CERTIFIED_RED status or empty test_tree_hash -> INVALID_RED_RECEIPT
    bad_red = dict(red_a, status="RED_FAILED", test_tree_hash="", test_files={})
    bad_red["receipt_hmac"] = compute_red_receipt_hmac(bad_red, key=secret.encode("utf-8"))
    _write_file(repo_a, "reports/solo_receipts/M1_red.json", json.dumps(bad_red))
    _write_file(repo_a, "reports/solo_receipts/M1_mutation.json", json.dumps(mut_ok))
    _, solo_e, _, findings_e = audit_plan_and_solo_execution(
        repo_root=str(repo_a),
        changed_files=["src/payment.py"],
        diff_text="",
        plan_path="plan.md",
        milestone_id="M1",
        strict_solo=True,
    )
    assert solo_e is not None and solo_e.passed is False
    assert "INVALID_RED_RECEIPT" in {f["code"] for f in findings_e}


def test_v21_multiline_def_caller_method_contract_and_init_cycle(tmp_path: Path):
    """TC-05: Multi-line def caller breaks, class method & return type drift, milestone Section 2 scoping, and pkg/__init__.py cycle."""
    plan_md = """# Spec-Driven Implementation Plan: Wallet & Client

## 1. Affected Files & Blast Radius
| Action | File Path & Structural Anchor | Scope & Responsibility |
|---|---|---|
| `[CREATE]` | `src/wallet.py` (New) | Wallet service |
| `[CREATE]` | `src/m2_extra.py` (New) | Milestone 2 only |

## 2. Data Flow & Interface Signatures
```python
class WalletService:
    def debit(self, amount: int) -> bool:
        ...

def m2_only(x: int) -> int:
    ...
```

## 3. Atomic Milestones (Execution DAG)
### Milestone 1: Wallet
- **Node ID:** `M1` | **depends_on:** `[]`
- **Write Set:** `['src/wallet.py']`

### Milestone 2: Extra
- **Node ID:** `M2` | **depends_on:** `[M1]`
- **Write Set:** `['src/m2_extra.py']`

## 4. Verification Matrix
| ID | Test Scenario | Input / Precondition | Expected Output / Assertion | Verification Command |
|---|---|---|---|---|
"""
    _write_file(tmp_path, "plan.md", plan_md)
    # Method return type widened to Any -> CONTRACT_SIGNATURE_DRIFT
    _write_file(
        tmp_path,
        "src/wallet.py",
        "from typing import Any\n\nclass WalletService:\n    def debit(self, amount: int) -> Any:\n        return True\n",
    )
    # Milestone M1 scoping: m2_only belongs to M2 -> must NOT fail M1, while WalletService.debit return drift MUST fail
    plan_m1, _, _, findings_m1 = audit_plan_and_solo_execution(
        repo_root=str(tmp_path),
        changed_files=["src/wallet.py"],
        diff_text="",
        plan_path="plan.md",
        milestone_id="M1",
        strict_solo=False,
    )
    assert plan_m1 is not None and plan_m1.passed is False
    assert any("WalletService.debit" in d for d in plan_m1.drifted_contracts), plan_m1.drifted_contracts
    assert not any("m2_only" in d for d in plan_m1.drifted_contracts), plan_m1.drifted_contracts

    # Multi-line def signature removal + pkg/__init__.py circular import + unrelated receiver guard
    _write_file(tmp_path, "src/client.py", "def connect(\n    host: str,\n) -> str:\n    return host\n")
    _write_file(
        tmp_path,
        "src/service_b.py",
        'from src.client import connect\n\ndef boot() -> str:\n    return connect("db.internal", timeout=5)\n',
    )
    _write_file(
        tmp_path,
        "src/unrelated_obj.py",
        "class Other:\n    def connect(self, a: str, timeout: int = 1) -> str:\n        return a\n"
        "def run() -> str:\n    return Other().connect('x', timeout=2)\n",
    )
    _write_file(tmp_path, "src/pkg/__init__.py", "from src.pkg import helper\n")
    _write_file(tmp_path, "src/pkg/helper.py", "import src.pkg\n\ndef ping() -> int:\n    return 1\n")

    multiline_diff = """diff --git a/src/client.py b/src/client.py
--- a/src/client.py
+++ b/src/client.py
@@ -1,4 +1,3 @@
 def connect(
     host: str,
-    timeout: int = 5,
 ) -> str:
     return host
"""
    _, _, caller_dto, findings_caller = audit_plan_and_solo_execution(
        repo_root=str(tmp_path),
        changed_files=["src/client.py", "src/pkg/__init__.py", "src/pkg/helper.py"],
        diff_text=multiline_diff,
        plan_path=None,
        strict_solo=False,
    )
    assert caller_dto.passed is False
    assert "connect" in caller_dto.modified_symbols
    assert any("service_b.py:4" in site for site in caller_dto.broken_call_sites), caller_dto.broken_call_sites
    assert not any("unrelated_obj.py" in site for site in caller_dto.broken_call_sites), caller_dto.broken_call_sites
    assert len(caller_dto.import_cycles) >= 1, caller_dto.import_cycles
    codes = {f["code"] for f in findings_caller}
    assert "BROKEN_DOWNSTREAM_CALLER" in codes
    assert "CIRCULAR_IMPORT_DETECTED" in codes


def test_v21_verification_matrix_and_k_true_tautology_and_polyglot(tmp_path: Path):
    """TC-06: Matrix enforces AND-ed -k tokens, catches assert True fake passes, and verifies polyglot spec paths."""
    plan_md = """# Spec-Driven Implementation Plan: Matrix Hardening

## 1. Affected Files & Blast Radius
| Action | File Path & Structural Anchor | Scope & Responsibility |
|---|---|---|
| `[CREATE]` | `tests/test_app.py` (New) | Unit tests |
| `[CREATE]` | `e2e/login.spec.ts` (New) | Playwright spec |

## 3. Atomic Milestones (Execution DAG)
### Milestone 1: Tests
- **Node ID:** `M1` | **depends_on:** `[]`
- **Write Set:** `['tests/test_app.py', 'e2e/login.spec.ts']`

## 4. Verification Matrix
| ID | Test Scenario | Input / Precondition | Expected Output / Assertion | Verification Command |
|---|---|---|---|---|
| **TC-01** | Both tests required | Valid | Both exist and assert | `python3 -m pytest tests/test_app.py -k "test_alpha and test_beta"` |
| **TC-02** | E2E Playwright spec | Login page | Spec exists | `npx playwright test e2e/login.spec.ts` |
"""
    _write_file(tmp_path, "plan.md", plan_md)
    # test_alpha uses fake-pass assert True, test_beta is missing, and e2e/login.spec.ts is missing
    _write_file(
        tmp_path,
        "tests/test_app.py",
        "def test_alpha():\n    assert True\n\n"
        "class TestWalletFlow:\n    def test_debit_ok(self):\n        assert 1 + 1 == 2\n",
    )

    plan_dto, _, _, findings = audit_plan_and_solo_execution(
        repo_root=str(tmp_path),
        changed_files=["tests/test_app.py"],
        diff_text="",
        plan_path="plan.md",
        strict_solo=False,
    )
    assert plan_dto is not None and plan_dto.passed is False
    joined_missing = " | ".join(plan_dto.missing_matrix_tests)
    assert "test_beta" in joined_missing, plan_dto.missing_matrix_tests
    assert "test_alpha" in joined_missing, plan_dto.missing_matrix_tests
    assert "e2e/login.spec.ts" in joined_missing, plan_dto.missing_matrix_tests
    assert any(f["code"] == "UNVERIFIED_MATRIX_SCENARIOS" for f in findings)

    # TestCase class -k matching, duplicate OR deduplication, and milestone scoping of .spec.ts
    scoped_plan = """# Spec-Driven Implementation Plan: Scoped Matrix
## 1. Affected Files & Blast Radius
| Action | File Path & Structural Anchor | Scope & Responsibility |
|---|---|---|
| `[CREATE]` | `tests/test_app.py` (New) | Unit tests |
| `[CREATE]` | `e2e/login.spec.ts` (New) | M2 spec |

## 3. Atomic Milestones (Execution DAG)
### Milestone 1: Unit
- **Node ID:** `M1` | **depends_on:** `[]`
- **Write Set:** `['tests/test_app.py']`

### Milestone 2: E2E
- **Node ID:** `M2` | **depends_on:** `[M1]`
- **Write Set:** `['e2e/login.spec.ts']`

## 4. Verification Matrix
| ID | Test Scenario | Input / Precondition | Expected Output / Assertion | Verification Command |
|---|---|---|---|---|
| **TC-01** | Class filter | Valid | Class method matches | `python3 -m pytest tests/test_app.py -k "TestWalletFlow"` |
| **TC-02** | OR dedup | Valid | Single tautology entry | `python3 -m pytest tests/test_app.py -k "test_alpha or alpha"` |
| **TC-03** | M2 spec | Login | Checked only in M2 | `npx playwright test e2e/login.spec.ts` |
"""
    _write_file(tmp_path, "scoped_plan.md", scoped_plan)
    scoped_dto, _, _, _ = audit_plan_and_solo_execution(
        repo_root=str(tmp_path),
        changed_files=["tests/test_app.py"],
        diff_text="",
        plan_path="scoped_plan.md",
        milestone_id="M1",
        strict_solo=False,
    )
    assert scoped_dto is not None
    # M2's missing e2e/login.spec.ts must be excluded when scoped to M1; TestWalletFlow must pass;
    # test_alpha must appear only once despite matching both OR branches.
    assert not any("e2e/login.spec.ts" in m for m in scoped_dto.missing_matrix_tests), scoped_dto.missing_matrix_tests
    assert not any("TestWalletFlow" in m for m in scoped_dto.missing_matrix_tests), scoped_dto.missing_matrix_tests
    alpha_hits = [m for m in scoped_dto.missing_matrix_tests if "test_alpha" in m]
    assert len(alpha_hits) == 1, scoped_dto.missing_matrix_tests


def test_m3_signed_review_snapshot_digest_and_legacy_compat(tmp_path: Path, monkeypatch):
    """M3 Red/Green: Binds HMAC review receipt to version, repo identity, scope, base/head, and 1-byte sensitive digest."""
    import subprocess
    from tools.orchestration.plan_review_auditor import (
        compute_review_receipt_hmac,
        compute_review_snapshot_digest,
    )
    from tools.orchestration.senior_code_review import evaluate_review

    secret = "m3-review-snapshot-secret-key-123456"
    monkeypatch.setenv("SYNAPSE_RECEIPT_HMAC_KEY", secret)

    repo = tmp_path / "m3_repo"
    repo.mkdir()
    subprocess.run(["git", "init"], cwd=str(repo), capture_output=True, check=True)
    subprocess.run(["git", "config", "user.name", "Tester"], cwd=str(repo), capture_output=True, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=str(repo), capture_output=True, check=True)

    _write_file(repo, "a.py", "def fa():\n    return 1\n")
    _write_file(repo, "b.py", "def fb():\n    return 2\n")
    _write_file(repo, "to_delete.py", "OLD = 1\n")
    subprocess.run(["git", "add", "."], cwd=str(repo), capture_output=True, check=True)
    subprocess.run(["git", "commit", "-m", "base"], cwd=str(repo), capture_output=True, check=True)

    # Create uncommitted changes: tracked edit, deletion, staged edit, and untracked file
    _write_file(repo, "a.py", "def fa():\n    return 10\n")
    (repo / "to_delete.py").unlink()
    _write_file(repo, "b.py", "def fb():\n    return 20\n")
    subprocess.run(["git", "add", "b.py"], cwd=str(repo), capture_output=True, check=True)
    _write_file(repo, "new_untracked.py", "X = 1\n")

    # 1. Positive: Snapshot digest distinguishes scopes & captures untracked + deletions
    d_uncommitted, base_u, head_u = compute_review_snapshot_digest(str(repo), target_scope="uncommitted")
    d_staged, base_s, head_s = compute_review_snapshot_digest(str(repo), target_scope="staged")
    assert len(d_uncommitted) == 64 and len(d_staged) == 64
    assert d_uncommitted != d_staged
    assert len(head_u) == 40 and base_u == head_u

    # Order-independent stability when untracked file list order varies
    d_order_a, _, _ = compute_review_snapshot_digest(
        str(repo), target_scope="uncommitted", untracked_paths=["z.py", "new_untracked.py"]
    )
    d_order_b, _, _ = compute_review_snapshot_digest(
        str(repo), target_scope="uncommitted", untracked_paths=["new_untracked.py", "z.py"]
    )
    assert d_order_a == d_order_b

    # 2. Boundary: 1-byte change with same file count changes digest
    _write_file(repo, "new_untracked.py", "X = 2\n")
    d_one_byte, _, _ = compute_review_snapshot_digest(str(repo), target_scope="uncommitted")
    assert d_one_byte != d_uncommitted

    # Deletion state changes digest too
    _write_file(repo, "to_delete.py", "OLD = 1\n")
    d_restored, _, _ = compute_review_snapshot_digest(str(repo), target_scope="uncommitted")
    assert d_restored != d_one_byte
    (repo / "to_delete.py").unlink()

    # 3. evaluate_review writes v2 signed receipt with snapshot_digest, repo_identity, base/head
    rcpt_path = repo / "reports" / "code_review_receipt.json"
    exit_c, payload, _, _ = evaluate_review(
        repo_dir=str(repo),
        target="uncommitted",
        receipt_out=str(rcpt_path),
        write_receipt=True,
    )
    assert exit_c == 0
    assert payload.get("snapshot_digest")
    loaded = json.loads(rcpt_path.read_text(encoding="utf-8"))
    assert loaded.get("receipt_version") == 2
    assert loaded.get("repo_identity")
    assert loaded.get("snapshot_digest") == payload["snapshot_digest"]
    assert verify_review_receipt_hmac(loaded, key=secret.encode("utf-8")) is True

    # 4. Negative: Tampering scope, digest, or repo_identity fails HMAC verification
    for field, bad_val in (
        ("target_scope", "staged"),
        ("snapshot_digest", "0" * 64),
        ("repo_identity", "f" * 64),
    ):
        tampered = dict(loaded)
        tampered[field] = bad_val
        assert verify_review_receipt_hmac(tampered, key=secret.encode("utf-8")) is False

    # 5. Backward compat: Legacy v1 receipt (no receipt_version/snapshot_digest) still verifies cleanly for history inspection
    legacy_payload = {
        "verdict": "APPROVED",
        "passed": True,
        "target_scope": "uncommitted",
        "files_changed": 1,
        "must_fix_count": 0,
        "should_fix_count": 0,
        "nice_to_have_count": 0,
        "plan_reconciliation": None,
        "solo_provenance": None,
        "caller_compatibility": {
            "modified_symbols": [],
            "broken_call_sites": [],
            "import_cycles": [],
            "high_fan_in_targets": [],
            "passed": True,
        },
    }
    legacy_payload["receipt_hmac"] = compute_review_receipt_hmac(legacy_payload, key=secret.encode("utf-8"))
    assert verify_review_receipt_hmac(legacy_payload, key=secret.encode("utf-8")) is True




def test_m5_review_rejects_workspace_change_during_analysis(tmp_path, monkeypatch):
    import subprocess

    from tools.orchestration import senior_code_review as review

    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], capture_output=True, check=True)

    git("init", "-q")
    file = tmp_path / "app.py"
    file.write_text("VALUE = 1\n", encoding="utf-8")
    git("add", "app.py")
    git("-c", "user.email=qa@example.test", "-c", "user.name=QA", "commit", "-qm", "base")
    file.write_text("VALUE = 2\n", encoding="utf-8")
    original = review.analyze_diff

    def moving_diff(files, repo_dir):
        file.write_text("VALUE = 3\n", encoding="utf-8")
        return original(files, repo_dir)

    monkeypatch.setattr(review, "analyze_diff", moving_diff)
    rc, payload, _, _ = review.evaluate_review(str(tmp_path), write_receipt=True, offline=True)
    assert rc == 1
    assert payload["verdict"] == "CHANGES_REQUESTED"
    finding, = [item for item in payload["findings"] if item["title"] == "Review scope changed during inspection"]
    assert (finding["file"], finding["line"]) == (".", 1)

def test_strict_certificate_positive_negative_boundary_and_cli_resilience(tmp_path):
    import hashlib
    import json
    import subprocess
    import sys
    from test_certificate_red import make_candidate, certify
    from test_certificate_green import green
    from tools.orchestration import solo_contracts, solo_runner, plan_review_auditor as auditor

    root, config, test = make_candidate(tmp_path)
    policy = json.loads(config.read_bytes())
    policy.update(critical_faults={"calc.py":[]},purple_required=["topology","behavior"],caller_cases=[])
    config.write_text(json.dumps(policy),encoding="utf8")
    assert certify(root)["passed"]
    (root/"calc.py").write_text("def amount():\n    return 2 if 1 < 2 else 0\n",encoding="utf8")
    gr = green(root)
    assert gr["passed"]
    kwargs = dict(milestone_id="M1",repo_root=str(root),target_file="calc.py")
    assert solo_runner.certify_mutation_phase(**kwargs,test_cmd="python -m pytest test_calc.py -q",diff_only=False,sandbox_mode="host")["passed"]
    purple = solo_runner.certify_purple_phase(**kwargs)
    assert purple["passed"], purple
    def measure():
        return auditor.reconcile_certificate_chain(str(root),"M1")
    current = measure()
    assert current["passed"] and set(current["phases"]) == {"red","green","mutation","purple"}, current
    cli = [sys.executable,str(Path(auditor.__file__).with_name("senior_code_review.py")),str(root),"--milestone","M1","--strict-solo","--json"]
    def review():
        proc = subprocess.run(cli,cwd=root,capture_output=True,text=True,encoding="utf8",timeout=90)
        body = json.loads(proc.stdout)
        assert (proc.returncode == 0) == body["passed"]
        return body
    from tools.orchestration import senior_code_review
    code, direct, _, _ = senior_code_review.evaluate_review(str(root), strict_solo=True, milestone_id="M1", write_receipt=False)
    assert code == 0 and direct["certificate_chain"] == current
    approved = review()
    assert approved["verdict"] == "APPROVED" and approved["certificate_chain"] == current
    signed_decision = root/"reports"/"code_review_receipt.json"
    first = json.loads(signed_decision.read_bytes())
    assert first["solo_provenance"]["certificate_chain"]["phases"] == current["phases"]
    green_path = Path(gr["receipt_file"])
    held = green_path.read_bytes()
    green_path.rename(green_path.with_suffix(".hold"))
    absent = measure()
    assert not absent["passed"] and absent["phase"] == "green"
    assert review()["verdict"] == "CHANGES_REQUESTED"
    assert json.loads(signed_decision.read_bytes())["verdict"] == "CHANGES_REQUESTED"
    green_path.write_bytes(held)
    purple_path = Path(purple["receipt_file"])
    saved = purple_path.read_bytes()
    def refuse(path,data,phase):
        old=path.read_bytes()
        path.write_bytes(data)
        try:
            result=measure()
            assert not result["passed"] and result["phase"] == phase, result
        finally:
            path.write_bytes(old)
    unsigned=json.loads(saved)
    unsigned.pop("receipt_hmac")
    refuse(purple_path,json.dumps(unsigned).encode(),"purple")
    red_path=solo_runner._phase_path(str(root),"M1",None,"red")
    refuse(red_path,b'{"format_version":2}',"red")
    mutation_path=solo_runner._phase_path(str(root),"M1",None,"mutation")
    other=json.loads(mutation_path.read_bytes())
    other["target_paths"]=["other.py"]
    other=solo_contracts.sign_phase_receipt(other,key=solo_contracts.get_receipt_hmac_key_readonly(str(root)))
    refuse(mutation_path,json.dumps(other).encode(),"mutation")
    journal=root/"reports"/"solo_receipts"/hashlib.sha256(b"sample").hexdigest()/"events.jsonl"
    refuse(journal,journal.read_bytes()+b"{bad\n","policy")
    refuse(test,test.read_bytes()+b"\n# modified\n","red")
    assert measure() == current


@pytest.mark.parametrize("phase",["red","green","mutation","purple"])
def test_strict_certificate_missing_key_and_empty_selection(tmp_path,phase):
    import json
    from tools.orchestration import plan_review_auditor as auditor
    directory=tmp_path/".synapse"/"certificates"
    directory.mkdir(parents=True)
    (directory/"M1.json").write_text(json.dumps({"phase":phase,"targets":[]}),encoding="utf8")
    result=auditor.reconcile_certificate_chain(str(tmp_path),"M1")
    assert result["passed"] is False
    assert result["phase"] == "policy" and result["error"]


@pytest.mark.parametrize(("issue","expected"), [
    ("clean",True),("archive",True),("wrong_phase",False),("wrong_milestone",False),("wrong_repo",False),
    ("wrong_run",False),("wrong_attempt",False),("wrong_sha",False),("wrong_policy_version",False),
    ("wrong_policy",False),("wrong_target",False),("wrong_parent",False),("wrong_status",False),
    ("stale_candidate",False),("missing_event",False),("moving_snapshot",False)])
def test_strict_certificate_readonly_reconciliation_matrix(tmp_path,monkeypatch,issue,expected):
    from tools.orchestration import plan_review_auditor as audit, solo_contracts as contract
    from tools.orchestration.qa_event_stream import QaEventStream
    from test_certificate_red import make_candidate
    import secrets

    root,manifest,_ = make_candidate(tmp_path)
    policy=json.loads(manifest.read_bytes())
    policy.update(critical_faults={"calc.py":[]},purple_required=["topology"])
    if issue=="archive":
        policy["plan_digest"]="e"*64
    manifest.write_text(json.dumps(policy),encoding="utf8")
    key=secrets.token_hex(32)
    monkeypatch.setenv("SYNAPSE_RECEIPT_HMAC_KEY",key)
    base="a"*40
    snapshot="b"*64
    values=iter([(snapshot,base,base),("c"*64 if issue=="moving_snapshot" else snapshot,base,base)])
    monkeypatch.setattr(audit,"compute_review_snapshot_digest",lambda root:next(values))
    inputs=contract.certificate_input_hashes(root,policy["test_inputs"])
    tree=hashlib.sha256("".join(f"{p}:{h}\n" for p,h in sorted(inputs.items())).encode()).hexdigest()
    base_path=Path(contract.resolve_red_receipt_path(str(root),milestone_id="M1"))
    base_path.parent.mkdir(parents=True)
    journal=base_path.parent/hashlib.sha256(b"sample").hexdigest()/"events.jsonl"
    if issue=="archive":
        namespace=audit.certificate_archive_dir(root,"M1",policy)
        namespace.mkdir(parents=True)
        journal=namespace.parent.parent/"events.jsonl"
    rows={name:{"executions":1,"outcome":"passed","when":"call","targets":["calc.py"],
                "assertions":[case["expected"]]} for name,case in policy["cases"].items()}
    failure="test_calc.py::test_price"
    results={name:dict(row) for name,row in rows.items()}
    results[failure].update(outcome="failed",exception="AssertionError",failing_assertion="amount() == 2")
    one={"id":"a","line":2,"operator":"flip","status":"KILLED","reason":"assertion"}
    sample={"passed":True,"score":100.0,"killed":1,"denominator":1,"generated":1,"critical_gaps":[],
            "targets":{"calc.py":{"scope":"full","baseline_exit":0,"killed":1,"denominator":1,"rows":[one]}}}
    bodies={"red":{"outcomes":results},"green":{"outcomes":rows,"executed_shards":[list(rows)],"case_count":len(rows)},
            "mutation":{"sample":sample,"threshold":80},"purple":{"passed":True,"missing":[],"checks":{
                "topology":{"input_digest":snapshot,"outcome":"exhaustive","required":True,"witness_count":1}}}}
    parents=[]
    for phase, extra in bodies.items():
        identity={"phase":phase,"repo_identity":audit.compute_repo_identity_hash(str(root)),"milestone_id":"M1",
                  "run_id":"sample","attempt":1,"base_sha":base,"policy_version":policy["policy_version"],
                  "snapshot_digest":snapshot,"test_manifest_digest":tree,"parent_digests":parents}
        body=dict(extra,format_version=3,status="CERTIFIED_"+phase.upper(),target_paths=["calc.py"],
                  identity=identity,policy=policy,normalized_cmd="pytest test_calc.py")
        if phase=="green":
            changes={"wrong_phase":("phase","mutation"),"wrong_milestone":("milestone_id","M2"),
                     "wrong_repo":("repo_identity","other"),"wrong_run":("run_id","other"),"wrong_attempt":("attempt",2),
                     "wrong_sha":("base_sha","d"*40),"wrong_policy_version":("policy_version","v0"),
                     "wrong_parent":("parent_digests",[]),"stale_candidate":("snapshot_digest","f"*64)}
            if issue in changes:
                field,value=changes[issue]
                identity[field]=value
            body.update({"wrong_policy":{"policy":{}},"wrong_target":{"target_paths":["other.py"]},
                         "wrong_status":{"status":"PARTIAL"}}.get(issue,{}))
        sealed=contract.sign_phase_receipt(body,key=key.encode())
        parents=[sealed["payload_digest"]]
        path=base_path if phase=="red" else base_path.with_name(base_path.stem+f".{phase}.json")
        if issue=="archive":
            path=namespace/(phase+".json")
        path.write_text(json.dumps(sealed),encoding="utf8")
        if not (issue=="missing_event" and phase=="green"):
            checkpoint = QaEventStream(repo_root=str(root)).append_certificate_event(journal,"sample",json.dumps(["M1",phase,1]),
                {"phase":phase,"digest":parents[0]},key=key.encode())
            assert checkpoint["status"]=="PASS", checkpoint
    result=audit.reconcile_certificate_chain(str(root),"M1")
    assert result["passed"] == expected,result


@pytest.mark.parametrize(("field","value"),[("plan_digest","gg"),("plan_digest",None),("id","../escape"),("attempt",0),("attempt",True)])
def test_strict_certificate_archive_bounds(tmp_path,field,value):
    from tools.orchestration.plan_review_auditor import certificate_archive_dir

    policy={"plan_digest":"a"*64,"run_id":"run-a","attempt":1}
    resolved=certificate_archive_dir(tmp_path,"M1",policy)
    namespace=hashlib.sha256(json.dumps(["a"*64,"run-a"],separators=(",",":")).encode()).hexdigest()
    assert resolved.parts[-6:] == ("reports","solo_receipts","archive",namespace,"M1","1")
    assert resolved.parents[5].samefile(tmp_path)
    if field != "id":
        policy[field]=value
    with pytest.raises(ValueError):
        certificate_archive_dir(tmp_path,value if field=="id" else "M1",policy)


@pytest.mark.parametrize("change", ["command","tree","outcome","counts","ids","skip","repeat","shard","valid_green",
    "mutant","targets","valid_mutation","purple_missing","purple_failed","purple_empty","purple_required","purple_count","purple_input","valid_purple"])
def test_strict_certificate_independent_phase_checks(tmp_path,change):
    from tools.orchestration.plan_review_auditor import _validate_strict_phase

    root=tmp_path
    policy={"cases":{"t":{}},"critical_faults":{"app.py":[]},"targets":["app.py"],"purple_required":["topology"]}
    red={"normalized_cmd":"pytest","identity":{"test_manifest_digest":"d"*64}}
    body=dict(red)
    snap="a"*64
    phase="green"
    if change in ("mutant","targets","valid_mutation"):
        phase="mutation"
        row={"id":"A","line":1,"operator":"flip","status":"KILLED","reason":"assertion"}
        body.update(threshold=80,sample={"passed":True,"score":100,"killed":1 if change!="mutant" else 2,"denominator":1,
            "generated":1,"critical_gaps":[],"targets":{"app.py":{"rows":[row],"baseline_exit":0,"scope":"full","killed":1,"denominator":1}}})
        if change=="targets":
            policy["targets"]=["another.py"]
    elif "purple" in change:
        phase="purple"
        body.update(passed=change!="purple_failed",missing=["topology"] if change=="purple_missing" else [],
                    checks={"topology":{"outcome":"exhaustive","required":change!="purple_required",
                        "witness_count":0 if change=="purple_count" else 1,"input_digest":"" if change=="purple_input" else snap}})
        if change=="purple_empty":
            policy["purple_required"]=[]
    else:
        body.update(outcomes={"t":{"outcome":"skipped" if change=="skip" else "passed","executions":2 if change=="repeat" else 1}},
                    case_count=2 if change=="counts" else 1,executed_shards=[] if change=="shard" else [["t"]])
        if change=="command":
            body["normalized_cmd"]="pytest -v"
        if change=="tree":
            body["identity"]={"test_manifest_digest":"e"*64}
        if change=="ids":
            policy["cases"]={"other":{}}
        if change=="outcome":
            body["outcomes"]={}
    if change.startswith("valid_"):
        assert _validate_strict_phase(phase,body,policy,root,snap,red) is None
    else:
        with pytest.raises(ValueError):
            _validate_strict_phase(phase,body,policy,root,snap,red)


@pytest.mark.parametrize("mode",["policy","alias","no_strict","invalid_log","missing_log","named_log","refusal"])
def test_strict_certificate_review_routing_and_decisions(tmp_path,monkeypatch,mode):
    from tools.orchestration import plan_review_auditor as audit
    from tools.core.decision_log import append_decision_row, DecisionRowDTO
    from tools.orchestration.solo_contracts import resolve_red_receipt_path
    findings=[]
    root=str(tmp_path)
    red=Path(resolve_red_receipt_path(root,milestone_id="M1"))
    if mode=="alias":
        red.parent.mkdir(parents=True)
        red.with_name(red.stem+".green.json").write_text("{}",encoding="utf8")
    else:
        policy=tmp_path/".synapse"/"certificates"/"M1.json"
        policy.parent.mkdir(parents=True)
        policy.write_text("{}",encoding="utf8")
    if mode=="invalid_log":
        (tmp_path/"decisions.tsv").write_text("invalid",encoding="utf8")
    if mode=="named_log":
        append_decision_row(str(tmp_path/"custom.tsv"),DecisionRowDTO("now","M1","use","why","proof","PASS"))
    monkeypatch.setattr(audit,"reconcile_certificate_chain",lambda *args:{"passed":mode!="refusal"})
    result=audit._audit_solo_provenance(root,"M1",mode!="no_strict",findings,
        has_plan=mode in ("missing_log","named_log"),decision_log_path="custom.tsv" if mode=="named_log" else None)
    if mode=="no_strict":
        assert result is None, result
        return
    approved=mode in ("policy","alias","named_log")
    assert result.passed == approved and result.solo_detected
    assert result.provenance_score_pct == (100.0 if approved else 0.0)
    assert result.decision_log_valid == (mode not in ("invalid_log","missing_log"))
    if approved:
        assert not findings and result.valid_red_receipts == (str(red),)
    else:
        assert len(findings)==1 and str(findings[0]["line"])=="1"
        assert findings[0]["severity"]=="Must fix"


def test_strict_certificate_legacy_public_report_has_no_chain(tmp_path):
    from tools.orchestration import senior_code_review
    from test_certificate_red import make_candidate
    root,manifest,_=make_candidate(tmp_path)
    manifest.rename(root/".synapse"/"detached.json")
    _,output,_,_=senior_code_review.evaluate_review(str(root),strict_solo=True,milestone_id="M1",write_receipt=False)
    assert not output["passed"]
    assert "certificate_chain" not in output


def test_strict_certificate_deep_archive_supports_atomic_journal(tmp_path):
    from tools.orchestration.plan_review_auditor import certificate_archive_dir
    from tools.orchestration.qa_event_stream import QaEventStream
    root=tmp_path/("a"*40)/("b"*40)
    root.mkdir(parents=True)
    policy={"plan_digest":"a"*64,"run_id":"deep","attempt":1}
    archive=certificate_archive_dir(root,"M1",policy)
    archive.mkdir(parents=True)
    journal=archive.parent.parent/"events.jsonl"
    result=QaEventStream(repo_root=str(root)).append_certificate_event(journal,"deep","red",{"digest":"abc"},key=b"fixture")
    assert result["status"]=="PASS", result
    assert QaEventStream(repo_root=str(root)).verify_certificate_stream(journal,key=b"fixture")["verified"]


def test_audit_plan_and_solo_execution_normalizes_whitespace_and_slug(tmp_path: Path, monkeypatch):
    from tools.orchestration import plan_review_auditor as audit

    captured_slugs = []

    def _fake_solo(*args, **kwargs):
        captured_slugs.append(kwargs.get("plan_slug"))
        return None

    monkeypatch.setattr(audit, "_audit_solo_provenance", _fake_solo)
    monkeypatch.setattr(
        audit,
        "_audit_callers_and_cycles",
        lambda **kwargs: CallerCompatibilityDTO((), (), (), (), True),
    )

    plan_file = tmp_path / ".synapse" / "plans" / "my-feature.md"
    plan_file.parent.mkdir(parents=True, exist_ok=True)
    plan_file.write_text("# Plan\n", encoding="utf-8")

    p_ws, _, _, findings_ws = audit_plan_and_solo_execution(
        repo_root=str(tmp_path),
        changed_files=[],
        diff_text="",
        plan_path="   ",
    )
    assert p_ws is None
    assert findings_ws == []

    p_named, _, _, _ = audit_plan_and_solo_execution(
        repo_root=str(tmp_path),
        changed_files=[],
        diff_text="",
        plan_path=" .synapse/plans/my-feature.md ",
    )
    assert p_named is not None
    assert captured_slugs == [None, "my-feature"]


# === Consolidated from tests/orchestration/test_plan_review_reconciliation.py ===

M1_REPO_ROOT = Path(__file__).resolve().parent.parent.parent

REQUIRED_RECONCILIATION_SYMBOLS = (
    "PlanReconciliationDTO",
    "_norm_rel",
    "_safe_relpath",
    "_is_test_file",
    "_make_finding",
    "_extract_section",
    "_parse_section1_targets",
    "_extract_python_contracts",
    "_collect_actual_python_symbols",
    "_audit_verification_matrix",
    "_reconcile_class_fields_and_methods",
    "_reconcile_plan",
)


def test_plan_reconciliation_positive_facade_and_contract_extraction() -> None:
    """M8 Positive: Facade parity valid and Python contracts reconcile cleanly against matching code."""
    from tools.design.super_plan_routing import verify_facade_export_parity
    from tools.orchestration import plan_reconciliation_core, plan_review_auditor

    parity = verify_facade_export_parity(
        facade_module="tools.orchestration.plan_review_auditor",
        extracted_module="tools.orchestration.plan_reconciliation_core",
        required_symbols=REQUIRED_RECONCILIATION_SYMBOLS,
    )
    assert parity.is_parity_valid is True
    assert parity.missing_symbols == ()

    plan_md = """## 1. Affected Files & Blast Radius
| Action | File Path | Scope |
|---|---|---|
| `[CREATE]` | `pkg/sample.py` | Sample module |
| `[CREATE]` | `tests/test_sample.py` | Sample test suite |

## 2. Data Flow & Interface Signatures
```python
from dataclasses import dataclass

@dataclass(frozen=True)
class SampleDTO:
    item_id: str
    active: bool

def run_sample(item_id: str) -> SampleDTO:
    ...
```

## 4. Verification Matrix
| ID | Test Scenario | Input | Expected | Verification Command |
|---|---|---|---|---|
| **TC-01** | Positive | valid | ok | `pytest tests/test_sample.py -k "test_sample_ok"` |
"""
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "pkg").mkdir()
        (root / "tests").mkdir()
        (root / "pkg" / "sample.py").write_text(
            "from dataclasses import dataclass\n\n"
            "@dataclass(frozen=True)\n"
            "class SampleDTO:\n"
            "    item_id: str\n"
            "    active: bool\n\n"
            "def run_sample(item_id: str) -> SampleDTO:\n"
            "    return SampleDTO(item_id=item_id, active=True)\n",
            encoding="utf-8",
        )
        (root / "tests" / "test_sample.py").write_text(
            "from pkg.sample import run_sample\n\n"
            "def test_sample_ok():\n"
            "    res = run_sample('item-1')\n"
            "    assert res.item_id == 'item-1' and res.active is True\n",
            encoding="utf-8",
        )
        plan_file = root / "sample_plan.md"
        plan_file.write_text(plan_md, encoding="utf-8")

        findings: list = []
        dto = plan_reconciliation_core._reconcile_plan(
            repo_root=str(root),
            changed_files=["pkg/sample.py", "tests/test_sample.py"],
            plan_path=str(plan_file),
            milestone_id=None,
            findings=findings,
        )
        assert dto.passed is True
        assert dto.drifted_contracts == ()
        assert findings == []
        assert plan_review_auditor._reconcile_plan is plan_reconciliation_core._reconcile_plan


def test_plan_reconciliation_negative_detects_missing_symbol_and_dto_drift() -> None:
    """M8 Negative: Missing planned function or mutable dataclass triggers drift findings."""
    from tools.orchestration import plan_reconciliation_core

    plan_md = """## 1. Affected Files & Blast Radius
| Action | File Path | Scope |
|---|---|---|
| `[CREATE]` | `pkg/broken.py` | Broken module |

## 2. Data Flow & Interface Signatures
```python
from dataclasses import dataclass

@dataclass(frozen=True)
class StrictDTO:
    name: str

def required_handler(name: str) -> StrictDTO:
    ...
```
"""
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "pkg").mkdir()
        (root / "pkg" / "broken.py").write_text(
            "from dataclasses import dataclass\n\n"
            "@dataclass\n"
            "class StrictDTO:\n"
            "    name: str\n",
            encoding="utf-8",
        )
        plan_file = root / "broken_plan.md"
        plan_file.write_text(plan_md, encoding="utf-8")

        findings: list = []
        dto = plan_reconciliation_core._reconcile_plan(
            repo_root=str(root),
            changed_files=["pkg/broken.py"],
            plan_path=str(plan_file),
            milestone_id=None,
            findings=findings,
        )
        assert dto.passed is False
        assert any("required_handler" in item for item in dto.drifted_contracts)
        assert len(findings) >= 1


def test_plan_reconciliation_boundary_empty_markdown_and_safe_relpath() -> None:
    """M8 Boundary: Empty sections and normalized relative paths handle edge cases without crash."""
    from tools.orchestration import plan_reconciliation_core

    assert plan_reconciliation_core._extract_section("", 2) == ""
    assert plan_reconciliation_core._extract_python_contracts("") == ({}, {})
    assert plan_reconciliation_core._norm_rel("./a\\b/c.py") == "a/b/c.py"
    assert plan_reconciliation_core._is_test_file("tests/test_alpha.py") is True
    assert plan_reconciliation_core._is_test_file("tools/core/cli.py") is False


def test_plan_reconciliation_resilience_acyclic_and_size_reduction() -> None:
    """M8 Resilience: plan_reconciliation_core must stay acyclic (no solo_runner/auditor import) and shrink auditor."""
    core_path = M1_REPO_ROOT / "tools" / "orchestration" / "plan_reconciliation_core.py"
    auditor_path = M1_REPO_ROOT / "tools" / "orchestration" / "plan_review_auditor.py"
    assert core_path.is_file()

    tree = ast.parse(core_path.read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name)
    assert not any("plan_review_auditor" in m or "solo_runner" in m for m in imported), (
        f"Prohibited circular or layering import detected: {imported}"
    )

    auditor_loc = len(auditor_path.read_text(encoding="utf-8").splitlines())
    assert auditor_loc < 2250, f"Expected plan_review_auditor.py < 2250 LOC after M8, got {auditor_loc}"
