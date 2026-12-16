#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/orchestration/test_plan_review_reconciliation.py — 4-Scenario Unit Suite for M8
-----------------------------------------------------------------------
Covers AST contract extraction, plan-vs-code reconciliation, verification matrix
auditing, and facade re-export parity between `plan_review_auditor.py` and
`plan_reconciliation_core.py`.
"""

from __future__ import annotations

import ast
from pathlib import Path
import tempfile

REPO_ROOT = Path(__file__).resolve().parent.parent.parent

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
    core_path = REPO_ROOT / "tools" / "orchestration" / "plan_reconciliation_core.py"
    auditor_path = REPO_ROOT / "tools" / "orchestration" / "plan_review_auditor.py"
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
