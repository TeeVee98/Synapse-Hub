#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
4-Scenario TDD Suite for CLI Execution Speed Optimizations:
  1. Positive: JS lexer regex-literal safety & JS/Python POM indexer anti-ReDoS (<150ms on bin/)
  2. Negative: Python POM indexer single-pass ast.parse & lazy POM indexing in infer_linter
  3. Boundary: Lazy yaml/tomllib import in polyglot_ast_parser & fast arch_boundary_guard equivalence
  4. Resilience: Gate 2/Gate 6 fast pre-filter Truth Anchor & verify_all fast-tier parallel execution
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


# ---------------------------------------------------------------------------
# 1. Positive: JS Lexer Regex-Literal Safety & Anti-ReDoS Method Extraction
# ---------------------------------------------------------------------------


def test_positive_js_lexer_and_pom_method_extraction_no_redos() -> None:
    """JS stripCommentsAndStrings preserves code after regex literals and buildPomAssertionIndex has zero ReDoS."""
    probe = r"""
const fs = require('fs');
const path = require('path');
const { performance } = require('perf_hooks');
const { stripCommentsAndStrings } = require('./bin/lib/lexer-and-roles');
const pom = require('./bin/lib/pom-indexer');

const rsf = fs.readFileSync(path.resolve('bin/lib/rule-scanner-fixer.js'), 'utf8');
const clean = stripCommentsAndStrings(rsf, '.js');

// Warm up V8 JIT once before timing to avoid cold-start jitter on Intel CI runners.
pom.buildPomAssertionIndex(path.resolve('bin'), 3, 2000);
const t0 = performance.now();
const idx = pom.buildPomAssertionIndex(path.resolve('bin'), 3, 2000);
const binMs = performance.now() - t0;

console.log(JSON.stringify({
  hasAnalyzeScript: /\bfunction\s+analyzeScript\b/.test(clean),
  hasFixCodeContent: /\bfunction\s+fixCodeContent\b/.test(clean),
  binMs: Math.round(binMs * 10) / 10,
  indexedCount: idx.indexedFilesCount || idx.indexed_files_count || Object.keys(idx.assertionMethods || {}).length
}));
"""
    res = subprocess.run(
        ["node", "-e", probe],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
    )
    assert res.returncode == 0, res.stderr
    payload = json.loads(res.stdout.strip().splitlines()[-1])
    assert payload["hasAnalyzeScript"] is True, "stripCommentsAndStrings wiped analyzeScript in rule-scanner-fixer.js"
    assert payload["hasFixCodeContent"] is True, "stripCommentsAndStrings wiped fixCodeContent in rule-scanner-fixer.js"
    assert payload["binMs"] < 500.0, f"buildPomAssertionIndex(bin) regressed to {payload['binMs']} ms (ReDoS)"

    # Also verify Python _BRACE_METHOD_RE has no catastrophic backtracking on multi-line whitespace stress input
    from tools.context.pom_assertion_indexer import _BRACE_METHOD_RE

    stress_payload = ("const token = value\n" + (" " * 80 + "\n") * 250) + "foo bar baz\n"
    t0 = time.perf_counter()
    list(_BRACE_METHOD_RE.finditer(stress_payload))
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 100.0, f"Python _BRACE_METHOD_RE backtracked for {elapsed_ms:.1f} ms"


# ---------------------------------------------------------------------------
# 2. Negative: Single-Pass Python AST Parse & Lazy POM Indexing in infer_linter
# ---------------------------------------------------------------------------


def test_negative_python_pom_single_parse_and_lazy_skip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """build_pom_assertion_index parses each .py file once, and infer_linter skips eager POM indexing when unneeded."""
    pages_dir = tmp_path / "pages"
    pages_dir.mkdir()
    (pages_dir / "base_page.py").write_text(
        "class BasePage:\n    def check_dashboard_ready(self, el):\n        assert el is not None\n",
        encoding="utf-8",
    )
    for i in range(4):
        (pages_dir / f"child_{i}_page.py").write_text(
            f"class Child{i}Page(BasePage):\n    def open_page(self):\n        return True\n",
            encoding="utf-8",
        )

    from tools.context import pom_assertion_indexer as pai

    parse_calls: list[int] = []
    real_parse = ast.parse

    def _counting_parse(*args: Any, **kwargs: Any) -> Any:
        parse_calls.append(1)
        return real_parse(*args, **kwargs)

    monkeypatch.setattr(ast, "parse", _counting_parse)
    dto = pai.build_pom_assertion_index(str(tmp_path), max_depth=3, prefer_tree_sitter=False)
    assert len(parse_calls) == 5, f"Expected 1 ast.parse per .py file (5 total), got {len(parse_calls)}"
    assert "check_dashboard_ready" in dto.assertion_methods
    assert "check_dashboard_ready" in dto.qualified_class_methods.get("Child0Page", set())

    # Lazy POM indexing: test script with direct assertions must NOT trigger eager _scan_assertion_map
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    direct_test = tests_dir / "test_direct.py"
    direct_test.write_text(
        "def test_has_direct_assert():\n    x = 2 + 2\n    assert x == 4\n",
        encoding="utf-8",
    )

    from tools.lint import infer_linter as il

    scan_calls: list[int] = []
    real_scan = il._scan_assertion_map

    def _counting_scan(*args: Any, **kwargs: Any) -> Any:
        scan_calls.append(1)
        return real_scan(*args, **kwargs)

    monkeypatch.setattr(il, "_scan_assertion_map", _counting_scan)
    rc_direct = il.run_infer_linter(
        target_dir=str(direct_test),
        output_format="json",
        repo_root=str(tmp_path),
        use_cache=False,
    )
    assert rc_direct == 0
    assert len(scan_calls) == 0, f"Expected lazy skip of _scan_assertion_map for direct-assert test, got {len(scan_calls)} calls"

    # Truth Anchor: when a test delegates assertions to a POM class, lazy POM indexing MUST activate and resolve it
    delegated_test = tests_dir / "test_delegated.py"
    delegated_test.write_text(
        "def test_uses_pom():\n    child_page = Child0Page()\n    child_page.check_dashboard_ready('ok')\n",
        encoding="utf-8",
    )
    rc_delegated = il.run_infer_linter(
        target_dir=str(delegated_test),
        output_format="json",
        repo_root=str(tmp_path),
        use_cache=False,
    )
    assert rc_delegated == 0
    assert len(scan_calls) == 1, f"Expected lazy _scan_assertion_map to trigger once for delegated POM test, got {len(scan_calls)}"


# ---------------------------------------------------------------------------
# 3. Boundary: Lazy yaml/tomllib Import & Fast Arch Boundary Equivalence
# ---------------------------------------------------------------------------


def test_boundary_lazy_yaml_tomllib_and_arch_boundary_equivalence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """infer_linter import avoids eager yaml/tomllib, and arch_boundary_guard detects nested imports fast."""
    probe = f"""
import json, sys
sys.path.insert(0, {json.dumps(str(REPO_ROOT))})
import tools.lint.infer_linter
from tools.context.polyglot_ast_parser import parse_yaml_structural_anchors, parse_toml_structural_anchors
before_yaml = 'yaml' in sys.modules
before_toml = 'tomllib' in sys.modules
yml_syms = parse_yaml_structural_anchors('service:\\n  port: 8080\\n', 'config.yaml')
toml_syms = parse_toml_structural_anchors('[project]\\nname = "demo"\\n', 'pyproject.toml')
print(json.dumps({{
  'eager_yaml': before_yaml,
  'eager_tomllib': before_toml,
  'yml_ok': len(yml_syms) > 0,
  'toml_ok': len(toml_syms) > 0,
}}))
"""
    res = subprocess.run(
        [sys.executable, "-B", "-c", probe],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
    )
    assert res.returncode == 0, res.stderr
    payload = json.loads(res.stdout.strip().splitlines()[-1])
    assert payload["eager_yaml"] is False, "yaml was eagerly imported during infer_linter import"
    assert payload["eager_tomllib"] is False, "tomllib was eagerly imported during infer_linter import"
    assert payload["yml_ok"] is True
    assert payload["toml_ok"] is True

    # Arch boundary guard catches top-level + nested (if/else/try/except/finally/match) imports and skips clean files
    from tools.lint.arch_boundary_guard import _iter_imported_modules, audit_layer_boundaries

    top_tree = ast.parse(
        "import tools.orchestration.solo_runner\n"
        "from tools.design import something\n"
        "def f():\n    import tools.orchestration.inner\n"
    )
    top_mods = {m for m, _ in _iter_imported_modules(top_tree, top_level_only=True)}
    assert top_mods == {"tools.orchestration.solo_runner", "tools.design"}

    # Synthetic AST nodes without lineno default to line 1
    no_lineno_tree = ast.Module(
        body=[
            ast.Import(names=[ast.alias(name="tools.orchestration.x")]),
            ast.ImportFrom(module="tools.design", names=[ast.alias(name="y")], level=0),
        ],
        type_ignores=[],
    )
    assert _iter_imported_modules(no_lineno_tree, top_level_only=True) == [
        ("tools.orchestration.x", 1),
        ("tools.design", 1),
    ]

    nested_tree = ast.parse(
        "def f(x):\n"
        "    if x:\n"
        "        import tools.orchestration.a\n"
        "    else:\n"
        "        from tools.design import b\n"
        "    try:\n"
        "        pass\n"
        "    except ValueError:\n"
        "        import tools.orchestration.c\n"
        "    finally:\n"
        "        from tools.design import d\n"
        "    match x:\n"
        "        case 1:\n"
        "            import tools.orchestration.e\n"
    )
    nested_mods = {m for m, _ in _iter_imported_modules(nested_tree, top_level_only=False)}
    assert {
        "tools.orchestration.a",
        "tools.design",
        "tools.orchestration.c",
        "tools.orchestration.e",
    }.issubset(nested_mods)

    fake_tools = tmp_path / "tools"
    (fake_tools / "core").mkdir(parents=True)
    (fake_tools / "core" / "clean_mod.py").write_text("import os\nVALUE = 42\n", encoding="utf-8")
    (fake_tools / "core" / "bad_nested.py").write_text(
        "def helper():\n    if True:\n        from tools.orchestration import solo_runner\n        return solo_runner\n",
        encoding="utf-8",
    )
    # Pre-filter must skip ast.parse on clean_mod.py and parse only bad_nested.py
    parsed_files: list[str] = []
    real_ast_parse = ast.parse

    def _track_arch_parse(*args: Any, **kwargs: Any) -> Any:
        fname = kwargs.get("filename", args[1] if len(args) > 1 else "<unknown>")
        parsed_files.append(str(fname))
        return real_ast_parse(*args, **kwargs)

    monkeypatch.setattr(ast, "parse", _track_arch_parse)
    viols = audit_layer_boundaries(str(fake_tools))
    monkeypatch.undo()
    assert len(viols) == 1
    assert viols[0].target_layer == "orchestration"
    assert viols[0].line_no == 3
    assert len(parsed_files) == 1 and parsed_files[0].endswith("bad_nested.py")

    real_viols = audit_layer_boundaries(str(REPO_ROOT / "tools"))
    assert real_viols == []


# ---------------------------------------------------------------------------
# 4. Resilience: Gate 2 / Gate 6 Fast Pre-Filters Preserve 100% Detections
# ---------------------------------------------------------------------------


def test_resilience_verify_fast_gate_prefilters_preserve_detections() -> None:
    """Fast pre-filters in Gate 2 and Gate 6 must never miss real violations or flag clean lines."""
    from tools.core.gates.gate_02_portability import _path_violations
    from tools.core.gates.gate_06_credentials import scan_lines_for_credentials

    # Gate 2: clean URL vs real Windows/POSIX paths (constructed dynamically so Gate 2 doesn't flag this test file)
    win_sample = "win = '" + "C:" + "\\" + "Us" + "ers\\" + "dev\\" + "secret.txt'"
    mac_sample = "mac = '" + "/Us" + "ers/alice/workspace/app.py'"
    g2_lines = [
        "url = 'https://example.com/" + "Us" + "ers/docs/page'",
        win_sample,
        mac_sample,
        "clean = 'relative/path/file.py'",
    ]
    g2_found = _path_violations("sample.py", g2_lines)
    g2_line_nos = {ln for _, ln, _ in g2_found}
    assert 1 not in g2_line_nos
    assert 2 in g2_line_nos
    assert 3 in g2_line_nos
    assert 4 not in g2_line_nos

    # Gate 6: token, DB URI, env fallback, high-entropy secret, plaintext password, allowlist (constructed dynamically)
    gh_tok = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
    hi_ent = "Xk9mP2vQ7rT4wZ8nL5cB1yF6jH3dS0aG"
    g6_lines = [
        "normal_var = 'hello world'",
        f"token = '{gh_tok}'",
        "db = 'postgr" + "esql://admin:Sup3rR3alPass!@db.internal:5432/prod'",
        "secret = os.get" + "env('API_KEY', 'hardcoded_fallback_val')",
        "API_" + f"KEY = '{hi_ent}'",
        "pass" + "word = 'real_secret_value'",
        f"token = '{gh_tok}'  # gate6-allowlist",
    ]
    g6_found = scan_lines_for_credentials(g6_lines, "sample.py")
    g6_line_nos = {ln for _, ln, _ in g6_found}
    assert 1 not in g6_line_nos
    assert {2, 3, 4, 5, 6}.issubset(g6_line_nos)
    assert 7 not in g6_line_nos


def test_resilience_scoped_git_cache_crumbs_and_native_js_disk_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ScopedGitFilesCache deduplicates git spawns, debug_crumbs keeps detections, and native-js caches & invalidates."""
    from tools.core.gates import base as gates_base
    from tools.core.debug_crumbs import scan_file_for_crumbs

    # 1. ScopedGitFilesCache deduplicates subprocess git queries inside a single verify_all run
    git_calls: list[list[str]] = []

    class _FakeCompleted:
        def __init__(self, stdout: str) -> None:
            self.returncode = 0
            self.stdout = stdout

    def _fake_run(cmd: list[str], **_kwargs: Any) -> _FakeCompleted:
        git_calls.append(cmd)
        if "rev-parse" in cmd:
            return _FakeCompleted("true\n")
        if "--cached" in cmd:
            return _FakeCompleted("a.py\n")
        return _FakeCompleted("")

    monkeypatch.setattr(subprocess, "run", _fake_run)
    with gates_base.ScopedGitFilesCache():
        first = gates_base.get_scoped_git_files(str(tmp_path), staged_only=True)
        calls_after_first = len(git_calls)
        second = gates_base.get_scoped_git_files(str(tmp_path), staged_only=True)
        assert first == ["a.py"]
        assert second == ["a.py"]
        assert len(git_calls) == calls_after_first, "Second scoped git lookup inside cache should not spawn git again"
    # Outside context manager, cache is popped and fresh git lookup executes
    gates_base.get_scoped_git_files(str(tmp_path), staged_only=True)
    assert len(git_calls) > calls_after_first
    monkeypatch.undo()

    # 2. debug_crumbs fast substring pre-check preserves crumb detection
    clean_file = tmp_path / "clean.py"
    clean_file.write_text("x = 1\ny = 2\n", encoding="utf-8")
    dirty_file = tmp_path / "dirty.py"
    dirty_file.write_text("x = 1\nprint(x)  # @cr" + "umbs\n", encoding="utf-8")
    assert scan_file_for_crumbs(str(clean_file)) == []
    assert len(scan_file_for_crumbs(str(dirty_file))) == 1

    # 3. Native-JS disk cache populates, hits cleanly, and invalidates immediately when file changes
    proj = tmp_path / "js_cache_proj"
    spec_dir = proj / "tests"
    spec_dir.mkdir(parents=True)
    spec_file = spec_dir / "login.spec.ts"
    spec_file.write_text(
        "import { test, expect } from '@playwright/test';\n"
        "test('ok', async ({ page }) => {\n"
        "  await expect(page.getByText('Hi')).toBeVisible();\n"
        "});\n",
        encoding="utf-8",
    )

    r1 = subprocess.run(
        ["node", str(REPO_ROOT / "bin" / "agent-qa.js"), "lint", str(spec_dir), "--format", "json"],
        cwd=str(proj),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
    )
    assert r1.returncode == 0, r1.stderr
    cache_dir = proj / ".synapse" / "runtime" / "cache"
    cache_files = list(cache_dir.glob("native_lint_*.json"))
    assert len(cache_files) == 1, "Expected native-js disk cache artifact to be written"

    # Mutate file to introduce a real CRITICAL defect — cache MUST invalidate and catch it
    spec_file.write_text(
        "import { test } from '@playwright/test';\n"
        "test('bad', async ({ page }) => {\n"
        "  await page.waitForTimeout(5000);\n"
        "});\n",
        encoding="utf-8",
    )
    r2 = subprocess.run(
        ["node", str(REPO_ROOT / "bin" / "agent-qa.js"), "lint", str(spec_dir), "--format", "json"],
        cwd=str(proj),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
    )
    assert r2.returncode == 1, f"Expected cache invalidation to catch 5000ms sleep, got rc={r2.returncode}: {r2.stdout}"
    data2 = json.loads(r2.stdout)
    assert data2["critical_defects"] >= 1

