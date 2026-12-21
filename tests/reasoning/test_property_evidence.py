# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT

import json
from tests.helpers.cli_harness import run_cli_inprocess
import sys
from pathlib import Path



def ledger(root, *args, expected=0):
    proc = run_cli_inprocess([sys.executable, "-c", "from tools.reasoning.property_evidence import main; raise SystemExit(main())", "--root", str(root), *args],
                          capture_output=True, text=True)
    assert proc.returncode == expected, (proc.stdout, proc.stderr)
    return json.loads(proc.stdout)


def test_positive_history_and_negative_stale_dependency(tmp_path: Path):
    source = 'def f(x):\n    """Ensures: result == x"""\n    return x\n'
    for path in ("a.py", "b.py"):
        (tmp_path / path).write_text(source)
    covered = tmp_path / "rule.txt"
    covered.write_text("version one")
    a = ("record", "identity", "a.py", "f", "--predicate", "result == x", "--covers", "rule.txt")
    ledger(tmp_path, *a)
    ledger(tmp_path, "record", "second", "b.py", "f")
    assert ledger(tmp_path, "status", "identity")["state"] == "passed"
    covered.write_text("version two")
    stale = ledger(tmp_path, "status", "identity", expected=1)
    assert stale["state"] == "stale" and stale["changed"] == ["rule.txt"]
    assert ledger(tmp_path, "status", "second")["state"] == "passed"
    ledger(tmp_path, *a)
    versions = ledger(tmp_path, "history", "identity")["history"]
    assert all(v["recorded_at"].endswith("+00:00") for v in versions)
    assert len(versions) == 2 and versions[0]["digest"] != versions[1]["digest"]
    covered.unlink()
    assert ledger(tmp_path, "status", "identity", expected=1)["changed"] == ["rule.txt"]


def test_boundary_unknown_and_resilience_inconclusive(tmp_path: Path):
    assert ledger(tmp_path, "status", "absent", expected=1)["state"] == "unknown"
    assert not (tmp_path / ".synapse").exists()
    (tmp_path / "a.py").write_text('def f(x):\n    """Requires: x == 12345\n    Ensures: result == 1\n    """\n    return 0\n')
    entry = ledger(tmp_path, "record", "one", "a.py", "f", expected=1)
    assert entry["state"] == "inconclusive" and entry["scope"]["cases_exercised"] == 0
    assert ledger(tmp_path, "status", "one", expected=1)["state"] == "inconclusive"


def test_cli_property_specific_evidence_and_rebinding_rejected(tmp_path: Path):
    (tmp_path / "a.py").write_text('def f(x):\n    """Ensures: result == x\n    Invariant: result > 2\n    """\n    return x\n')
    assert ledger(tmp_path, "record", "identity", "a.py", "f", "--predicate", "result == x")["state"] == "passed"
    result = ledger(tmp_path, "record", "minimum", "a.py", "f", "--predicate", "result > 2", expected=1)
    assert result["state"] == "violated" and result["counterexample"] == {"x": 0}
    invalid = ledger(tmp_path, "record", "identity", "a.py", "f", "--predicate", "result > 2", expected=2)
    assert "binding" in invalid["error"]
    assert "outside" in ledger(tmp_path, "record", "escape", "../a.py", "f", expected=2)["error"]


def test_resilience_path_alias_and_project_wide_pending_summary(tmp_path: Path, linked_path):
    import pytest
    from tools.reasoning import property_evidence as evidence
    with pytest.raises(ValueError, match="outside"):
        evidence._covered_path(tmp_path, str(tmp_path / "absolute.py"))
    folder = tmp_path / "project"
    folder.mkdir()
    linked_path(tmp_path, folder / "alias")
    with pytest.raises(ValueError, match="outside"):
        evidence._covered_path(folder, "alias/escaped.py")
    (folder / "a.py").write_text('def f(x):\n    """Ensures: result == x"""\n    return x\n')
    ledger(folder, "record", "one", "a.py", "f")
    assert ledger(folder, "status")["properties"][0]["state"] == "passed"
    (folder / "a.py").unlink()
    assert ledger(folder, "status", expected=1)["state"] == "needs_evidence"


def test_relative_spelling_preserves_property_binding(tmp_path: Path):
    (tmp_path / "a.py").write_text('def f(x):\n    """Ensures: result == x"""\n    return x\n')
    ledger(tmp_path, "record", "one", "a.py", "f")
    row = ledger(tmp_path, "record", "one", "./a.py", "f", "--covers", "./a.py")
    assert row["binding"]["module"] == "a.py"
    assert row["binding"]["covers"] == ["a.py"]


def test_opaque_symbol_ast_cache_and_decorator_bridge(tmp_path: Path):
    """Upgrade 2: AnTT-style symbol AST hashing ignores comments/siblings and opaque callee bodies."""
    mod = tmp_path / "calc.py"
    mod.write_text(
        "from tools.core.contract_verifier import ensures, requires\n\n"
        "@requires(lambda n: n >= 0, 'non-neg')\n"
        "@ensures(lambda r: r >= 1, 'at least one')\n"
        "def helper(n: int) -> int:\n"
        "    return n + 1\n\n"
        "@requires(lambda x: x >= 0, 'non-neg')\n"
        "@ensures(lambda r, x: r >= x, 'monotonic')\n"
        "def caller(x: int) -> int:\n"
        "    return helper(x)\n\n"
        "def unrelated(z: int) -> int:\n"
        "    return z * 2\n",
        encoding="utf-8",
    )
    rec = ledger(tmp_path, "record", "caller_sym", "calc.py", "caller", "--granularity", "symbol")
    assert rec["state"] == "passed"
    assert rec["binding"]["granularity"] == "symbol"
    assert "calc.py::caller" in rec["snapshot"]
    assert "calc.py::helper#contract" in rec["snapshot"]

    # 1. Editing comment and unrelated sibling keeps symbol evidence PASSED (cache hit)
    mod.write_text(
        "# Added explanatory comment\n"
        "from tools.core.contract_verifier import ensures, requires\n\n"
        "@requires(lambda n: n >= 0, 'non-neg')\n"
        "@ensures(lambda r: r >= 1, 'at least one')\n"
        "def helper(n: int) -> int:\n"
        "    return n + 1\n\n"
        "@requires(lambda x: x >= 0, 'non-neg')\n"
        "@ensures(lambda r, x: r >= x, 'monotonic')\n"
        "def caller(x: int) -> int:\n"
        "    return helper(x)\n\n"
        "def unrelated(z: int) -> int:\n"
        "    return z * 99\n",
        encoding="utf-8",
    )
    assert ledger(tmp_path, "status", "caller_sym")["state"] == "passed"

    # 2. Refactoring internal body of contracted callee keeps caller evidence PASSED (opaque-by-default)
    mod.write_text(
        "# Added explanatory comment\n"
        "from tools.core.contract_verifier import ensures, requires\n\n"
        "@requires(lambda n: n >= 0, 'non-neg')\n"
        "@ensures(lambda r: r >= 1, 'at least one')\n"
        "def helper(n: int) -> int:\n"
        "    total = n + 2\n"
        "    return total - 1\n\n"
        "@requires(lambda x: x >= 0, 'non-neg')\n"
        "@ensures(lambda r, x: r >= x, 'monotonic')\n"
        "def caller(x: int) -> int:\n"
        "    return helper(x)\n\n"
        "def unrelated(z: int) -> int:\n"
        "    return z * 99\n",
        encoding="utf-8",
    )
    assert ledger(tmp_path, "status", "caller_sym")["state"] == "passed"

    # 3. Changing callee contract invalidates caller evidence (STALE)
    mod.write_text(
        "from tools.core.contract_verifier import ensures, requires\n\n"
        "@requires(lambda n: n >= 0, 'non-neg')\n"
        "@ensures(lambda r: r >= 5, 'changed contract')\n"
        "def helper(n: int) -> int:\n"
        "    return n + 5\n\n"
        "@requires(lambda x: x >= 0, 'non-neg')\n"
        "@ensures(lambda r, x: r >= x, 'monotonic')\n"
        "def caller(x: int) -> int:\n"
        "    return helper(x)\n",
        encoding="utf-8",
    )
    stale = ledger(tmp_path, "status", "caller_sym", expected=1)
    assert stale["state"] == "stale"
    assert stale["changed"] == ["calc.py::helper#contract"]

    # 4. Removing target function marks evidence STALE
    mod.write_text("def other(): return 1\n", encoding="utf-8")
    stale_removed = ledger(tmp_path, "status", "caller_sym", expected=1)
    assert stale_removed["state"] == "stale"
    assert "calc.py::caller" in stale_removed["changed"]
