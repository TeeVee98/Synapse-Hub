# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-scenario TDD suite for M7: Epistemic Call-Graph Safety & Untested-Symbol Tokenizer."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import importlib
from pathlib import Path

import pytest


MODULE = "tools.context.call_graph_indexer"


def _load_mod():
    assert importlib.util.find_spec(MODULE) is not None, f"{MODULE} missing"
    return importlib.import_module(MODULE)


def test_m7_positive_tokenizer_untested_and_safe_verdict(tmp_path: Path) -> None:
    """Positive: extracts code identifiers incl. nested f-strings, ignores comments/docstrings/imports, flags untested."""
    mod = _load_mod()
    for sym in (
        "SafetyVerdict",
        "EpistemicSafetyVerdictDTO",
        "extract_python_code_identifiers",
        "find_untested_symbols",
        "assess_symbol_delete_safety",
    ):
        assert hasattr(mod, sym), f"{sym} missing"

    dto = mod.EpistemicSafetyVerdictDTO(symbol="foo", verdict="safe_to_delete", blockers=(), caveats=())
    assert dto.untested is False
    with pytest.raises(FrozenInstanceError):
        dto.verdict = "blocked_by_callers"  # type: ignore[misc]

    sample_src = '''"""Docstring mentions ghost_doc."""
from pkg.sub import (
    imported_only,
)
import fake_mod
# comment mentions ghost_comment
plain = "ghost_plain"
def run_check(alpha):
    msg = f"literal_word {alpha(f'{inner_sym}')}"
    return msg
'''
    ids = mod.extract_python_code_identifiers(sample_src)
    assert "run_check" in ids
    assert "alpha" in ids
    assert "inner_sym" in ids
    assert "msg" in ids
    for ignored in (
        "ghost_doc",
        "ghost_comment",
        "ghost_plain",
        "literal_word",
        "imported_only",
        "fake_mod",
        "pkg",
        "sub",
        "from",
        "import",
        "def",
        "return",
    ):
        assert ignored not in ids, f"{ignored} should not be extracted"

    # Untested symbol detection
    (tmp_path / "svc.py").write_text(
        "def tested_fn():\n    return 1\n\ndef orphan_fn():\n    return 2\n\ndef _private_fn():\n    return 3\n\nclass UnusedCls:\n    pass\n",
        encoding="utf-8",
    )
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_svc.py").write_text(
        '"""orphan_fn is only in a docstring"""\nfrom svc import tested_fn, orphan_fn\n# UnusedCls comment\ndef test_ok():\n    assert tested_fn() == 1\n',
        encoding="utf-8",
    )
    untested = mod.find_untested_symbols(str(tmp_path), "svc.py")
    assert untested == ("UnusedCls", "orphan_fn")

    verdict = mod.assess_symbol_delete_safety(str(tmp_path), "orphan_fn", "svc.py")
    assert verdict.symbol == "orphan_fn"
    assert verdict.verdict == "safe_to_delete"
    assert verdict.blockers == ()
    assert verdict.caveats == ()
    assert verdict.untested is True

    tested_verdict = mod.assess_symbol_delete_safety(str(tmp_path), "tested_fn", "svc.py")
    assert tested_verdict.verdict == "blocked_by_callers"
    assert tested_verdict.blockers == ("caller:tests/test_svc.py",)
    assert tested_verdict.untested is False


def test_ci_fix_py310_py311_single_token_fstring_identifiers() -> None:
    """Regression: extracts nested f-string exprs, attrs, and kwargs even when tokenize emits a single STRING token."""
    import tokenize
    from unittest.mock import patch

    mod = _load_mod()
    sample_src = '''def run_check(alpha, obj):
    msg = f"literal_word {alpha(f'{inner_sym}', kw_arg=obj.nested_attr, **{}) if True else None}"
    return msg
'''
    # Simulate Python 3.10/3.11 tokenize behavior where f-strings stay a single tokenize.STRING token
    real_gen = tokenize.generate_tokens
    fstr_tok = tokenize.TokenInfo(
        tokenize.STRING,
        """f"literal_word {alpha(f'{inner_sym}', kw_arg=obj.nested_attr, **{}) if True else None}" """,
        (2, 10),
        (2, 92),
        "    msg = f\"literal_word {alpha(f'{inner_sym}', kw_arg=obj.nested_attr, **{}) if True else None}\"\n",
    )

    def fake_gen(readline):
        for tok in real_gen(readline):
            if tok.start[0] == 2 and tok.start[1] >= 10:
                if tok.type == tokenize.NEWLINE:
                    yield fstr_tok
                    yield tok
                continue
            yield tok

    with patch.object(tokenize, "generate_tokens", side_effect=fake_gen):
        ids = mod.extract_python_code_identifiers(sample_src)

    assert "run_check" in ids
    assert "alpha" in ids
    assert "inner_sym" in ids
    assert "obj" in ids
    assert "nested_attr" in ids
    assert "kw_arg" in ids
    assert "literal_word" not in ids
    assert "ghost_inner" not in ids
    assert "True" not in ids
    assert "None" not in ids
    assert "if" not in ids
    assert "else" not in ids
    assert None not in ids



def test_m7_negative_blockers_outrank_dynamic_and_stale_caveats(tmp_path: Path) -> None:
    """Negative: positive callers & entry points outrank absence caveats; dynamic import blocks safe_to_delete."""
    mod = _load_mod()
    for sym in ("assess_symbol_delete_safety", "EpistemicSafetyVerdictDTO"):
        assert hasattr(mod, sym), f"{sym} missing"

    (tmp_path / "target.py").write_text(
        "def active_helper():\n    return 1\n\ndef lonely_plugin():\n    return 2\n\ndef main():\n    return 0\n",
        encoding="utf-8",
    )
    (tmp_path / "caller.py").write_text("active_helper()\n", encoding="utf-8")
    (tmp_path / "loader.py").write_text("import importlib\nmod = importlib.import_module('target')\n", encoding="utf-8")

    # Caller blocker beats both corpus_stale and dynamic_import_boundary
    v_caller = mod.assess_symbol_delete_safety(str(tmp_path), "active_helper", "target.py", corpus_stale=True)
    assert v_caller.verdict == "blocked_by_callers"
    assert "caller:caller.py" in v_caller.blockers
    assert "corpus_stale" in v_caller.caveats
    assert any(c.startswith("dynamic_import_boundary:loader.py") for c in v_caller.caveats)

    # Entry point beats corpus_stale and dynamic_import_boundary
    v_main = mod.assess_symbol_delete_safety(str(tmp_path), "main", "target.py", corpus_stale=True)
    assert v_main.verdict == "entry_point"
    assert "entry_point:main" in v_main.blockers

    # Zero callers + stale corpus -> corpus_inadequate (never safe_to_delete)
    v_stale = mod.assess_symbol_delete_safety(str(tmp_path), "lonely_plugin", "target.py", corpus_stale=True)
    assert v_stale.verdict == "corpus_inadequate"
    assert "corpus_stale" in v_stale.caveats

    # Zero callers + dynamic import -> dynamic_import_boundary (never safe_to_delete)
    v_dyn = mod.assess_symbol_delete_safety(str(tmp_path), "lonely_plugin", "target.py", corpus_stale=False)
    assert v_dyn.verdict == "dynamic_import_boundary"
    assert v_dyn.caveats == ("dynamic_import_boundary:loader.py",)

    # Also detect __import__
    (tmp_path / "loader.py").write_text("x = __import__('target')\n", encoding="utf-8")
    v_dunder = mod.assess_symbol_delete_safety(str(tmp_path), "lonely_plugin", "target.py")
    assert v_dunder.verdict == "dynamic_import_boundary"
    assert v_dunder.caveats == ("dynamic_import_boundary:loader.py",)


def test_m7_boundary_short_names_dunder_and_missing_target(tmp_path: Path) -> None:
    """Boundary: short names (<3 chars) or non-identifiers return name_not_searchable; dunder/test_ are entry points."""
    mod = _load_mod()
    for sym in ("assess_symbol_delete_safety", "find_untested_symbols", "extract_python_code_identifiers"):
        assert hasattr(mod, sym), f"{sym} missing"

    assert mod.extract_python_code_identifiers("") == set()
    assert mod.extract_python_code_identifiers("def broken(:\n") == set()
    assert mod.find_untested_symbols(str(tmp_path), "does_not_exist.py") == ()

    (tmp_path / "edge.py").write_text("def xy():\n    return 1\n\ndef __init__():\n    pass\n\ndef test_auto():\n    pass\n", encoding="utf-8")
    v_short = mod.assess_symbol_delete_safety(str(tmp_path), "xy", "edge.py")
    assert v_short.verdict == "name_not_searchable"
    assert "name_not_searchable:xy" in v_short.caveats

    v_bad = mod.assess_symbol_delete_safety(str(tmp_path), "bad-name", "edge.py")
    assert v_bad.verdict == "name_not_searchable"

    v_init = mod.assess_symbol_delete_safety(str(tmp_path), "__init__", "edge.py")
    assert v_init.verdict == "entry_point"

    v_test = mod.assess_symbol_delete_safety(str(tmp_path), "test_auto", "edge.py")
    assert v_test.verdict == "entry_point"

    v_missing = mod.assess_symbol_delete_safety(str(tmp_path), "absent_sym", "missing.py")
    assert v_missing.verdict == "safe_to_delete"
    assert v_missing.untested is False


def test_m7_resilience_preserves_existing_call_graph_api_and_semicolon_import(tmp_path: Path) -> None:
    """CLI/Resilience: existing get_fan_in API remains unchanged; semicolon after import resumes identifier scan."""
    mod = _load_mod()
    assert hasattr(mod, "extract_python_code_identifiers"), "extract_python_code_identifiers missing"

    ids = mod.extract_python_code_identifiers("from pkg import alpha; from pkg2 import skip_two; alpha()\n")
    assert "alpha" in ids
    assert "pkg" not in ids
    assert "pkg2" not in ids
    assert "skip_two" not in ids

    multi_ids = mod.extract_python_code_identifiers("from pkg import (\n    one,\n)\nafter_paren()\n")
    assert "one" not in multi_ids
    assert "after_paren" in multi_ids

    (tmp_path / "base.py").write_text("def base_fn():\n    return 1\n", encoding="utf-8")
    (tmp_path / "app.py").write_text("import base\nbase.base_fn()\n", encoding="utf-8")
    graph = mod.get_or_build_call_graph(str(tmp_path), force_rebuild=True)
    assert graph.get_fan_in("base.py") == 1
    assert graph.get_dependents("base.py") == ["app.py"]
    assert graph.get_dependencies("app.py") == ["base.py"]


def test_p2w2_positive_polyglot_ts_js_and_groovy_identifiers_and_safety(tmp_path: Path) -> None:
    """Positive: extracts TS/JS and Groovy code identifiers (incl. interpolations), skips comments/strings/imports."""
    mod = _load_mod()
    for sym in ("extract_ts_js_code_identifiers", "extract_groovy_code_identifiers", "extract_code_identifiers"):
        assert hasattr(mod, sym), f"{sym} missing"

    ts_src = (
        "// comment ts_ghost_line\n"
        "/* block ts_ghost_block */\n"
        "import { Page, expect } from '@playwright/test';\n"
        "import type { Helper } from './types';\n"
        "export class LoginPage {\n"
        "  async submit(user: string) {\n"
        "    const msg = `literal_ts ${formatUser(user)}`;\n"
        "    const s = 'ts_ghost_str';\n"
        "    return msg;\n"
        "  }\n"
        "}\n"
    )
    ts_ids = mod.extract_ts_js_code_identifiers(ts_src)
    for expected in ("LoginPage", "submit", "user", "msg", "formatUser"):
        assert expected in ts_ids, f"{expected} missing in {ts_ids}"
    for ignored in ("ts_ghost_line", "ts_ghost_block", "ts_ghost_str", "literal_ts", "Page", "expect", "Helper", "import", "class", "return"):
        assert ignored not in ts_ids, f"{ignored} should be excluded from {ts_ids}"

    groovy_src = (
        "// groovy_ghost_line\n"
        "/* groovy_ghost_block */\n"
        "import com.kms.katalon.core.webui.keyword.WebUiBuiltInKeywords as WebUI\n"
        "package pages\n"
        "class CheckoutPage {\n"
        "  def pay(amount) {\n"
        '    def note = "groovy_literal ${fmtAmount(amount)} $currency"\n'
        "    def raw = 'groovy_ghost_single'\n"
        "    return note\n"
        "  }\n"
        "}\n"
    )
    gv_ids = mod.extract_groovy_code_identifiers(groovy_src)
    for expected in ("CheckoutPage", "pay", "amount", "note", "fmtAmount", "currency", "raw"):
        assert expected in gv_ids, f"{expected} missing in {gv_ids}"
    for ignored in ("groovy_ghost_line", "groovy_ghost_block", "groovy_ghost_single", "groovy_literal", "WebUI", "pages", "package", "import", "class", "def", "return"):
        assert ignored not in gv_ids, f"{ignored} should be excluded from {gv_ids}"

    assert mod.extract_code_identifiers(ts_src, "LoginPage.ts") == ts_ids
    assert mod.extract_code_identifiers(groovy_src, "CheckoutPage.groovy") == gv_ids
    assert mod.extract_code_identifiers("def py_fn():\n    return 1\n", "a.py") >= {"py_fn"}

    # Playwright TS untested & delete safety
    pages_dir = tmp_path / "pages"
    pages_dir.mkdir()
    (pages_dir / "LoginPage.ts").write_text(
        "export class LoginPage {}\nexport function usedHelper() { return 1; }\nexport function unusedHelper() { return 2; }\n",
        encoding="utf-8",
    )
    specs_dir = tmp_path / "tests"
    specs_dir.mkdir(exist_ok=True)
    (specs_dir / "login.spec.ts").write_text(
        "import { usedHelper, unusedHelper } from '../pages/LoginPage';\n// unusedHelper comment\nusedHelper();\n",
        encoding="utf-8",
    )
    assert mod.find_untested_symbols(str(tmp_path), "pages/LoginPage.ts") == ("LoginPage", "unusedHelper")
    assert mod.assess_symbol_delete_safety(str(tmp_path), "usedHelper", "pages/LoginPage.ts").verdict == "blocked_by_callers"
    assert mod.assess_symbol_delete_safety(str(tmp_path), "unusedHelper", "pages/LoginPage.ts").verdict == "safe_to_delete"

    # Katalon Groovy untested & delete safety
    gv_page = tmp_path / "CheckoutPage.groovy"
    gv_page.write_text(
        "class CheckoutPage {}\ndef orphanStep() { return 1 }\n",
        encoding="utf-8",
    )
    scripts_dir = tmp_path / "Scripts"
    scripts_dir.mkdir()
    (scripts_dir / "CheckoutTest.groovy").write_text(
        "import CheckoutPage\ndef p = new CheckoutPage()\n",
        encoding="utf-8",
    )
    assert mod.find_untested_symbols(str(tmp_path), "CheckoutPage.groovy") == ("orphanStep",)
    assert mod.assess_symbol_delete_safety(str(tmp_path), "CheckoutPage", "CheckoutPage.groovy").verdict == "blocked_by_callers"


def test_p2w2_negative_polyglot_dynamic_boundaries_and_empty(tmp_path: Path) -> None:
    """Negative & Boundary: TS import()/require() and Groovy forName/Eval trigger dynamic_import_boundary."""
    mod = _load_mod()
    for sym in ("extract_ts_js_code_identifiers", "extract_groovy_code_identifiers", "extract_code_identifiers"):
        assert hasattr(mod, sym), f"{sym} missing"

    assert mod.extract_ts_js_code_identifiers("") == set()
    assert mod.extract_groovy_code_identifiers("") == set()
    assert mod.extract_code_identifiers("plain text", "notes.md") == set()

    ts_dir = tmp_path / "ts_dyn"
    ts_dir.mkdir()
    (ts_dir / "plugin.ts").write_text("export function dynTarget() { return 1; }\n", encoding="utf-8")
    (ts_dir / "loader.js").write_text("const m = require('./plugin');\n", encoding="utf-8")
    v_ts = mod.assess_symbol_delete_safety(str(ts_dir), "dynTarget", "plugin.ts")
    assert v_ts.verdict == "dynamic_import_boundary"
    assert v_ts.caveats == ("dynamic_import_boundary:loader.js",)

    gv_dir = tmp_path / "gv_dyn"
    gv_dir.mkdir()
    (gv_dir / "action.groovy").write_text("def dynAction() { return 1 }\n", encoding="utf-8")
    (gv_dir / "runner.groovy").write_text("Class.forName('action')\n", encoding="utf-8")
    v_gv = mod.assess_symbol_delete_safety(str(gv_dir), "dynAction", "action.groovy")
    assert v_gv.verdict == "dynamic_import_boundary"
    assert v_gv.caveats == ("dynamic_import_boundary:runner.groovy",)


def test_p3_ts_js_regex_literal_with_quotes_and_division() -> None:
    """P3: JS/TS regex literals with quotes/escaped slashes never swallow code; division stays intact."""
    mod = _load_mod()
    src = (
        "const re = /foo'bar\\/baz\"qux/gi;\n"
        "const bracket = /[a'b/c]+/u;\n"
        "const ratio = total / count;\n"
        "const afterRegex = runAfter(ratio);\n"
    )
    ids = mod.extract_ts_js_code_identifiers(src)
    for expected in ("re", "bracket", "ratio", "total", "count", "afterRegex", "runAfter"):
        assert expected in ids, f"{expected} missing from {ids}"
    for ghost in ("foo", "baz", "qux"):
        assert ghost not in ids, f"{ghost} leaked out of regex literal into {ids}"
    assert mod._is_regex_start([]) is True
    assert mod._is_regex_start(["const", "re", "="]) is True
    assert mod._is_regex_start(["return"]) is True
    assert mod._is_regex_start(["total"]) is False
    assert mod._is_regex_start(["a", ")"]) is False
    assert mod._consume_js_regex_literal("/unclosed\nnext", 0) == 1
    assert mod.extract_ts_js_code_identifiers("/abc'def/i.test(okVal)") >= {"test", "okVal"}
