# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Unit tests for tools/orchestration/swe_qa_aci.py (SWE-agent QA Agent-Computer Interface)."""

import json
import os
import shutil
from tests.helpers.cli_harness import run_cli_inprocess
import sys
import tempfile
import pytest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS_DIR = os.path.join(ROOT_DIR, "tools")
for _p in (ROOT_DIR, TOOLS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tools.orchestration.swe_qa_aci as swe_aci_mod
from tools.orchestration.swe_qa_aci import SweQaAci


@pytest.fixture
def temp_repo():
    tmp_dir = tempfile.mkdtemp()
    yield tmp_dir
    shutil.rmtree(tmp_dir, ignore_errors=True)


def test_view_window_bounded(temp_repo):
    sample = os.path.join(temp_repo, "sample.ts")
    lines = [f"const line_{i} = {i};" for i in range(1, 101)]
    with open(sample, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    aci = SweQaAci(repo_root=temp_repo)
    res = aci.view_window("sample.ts", start_line=20, window_size=30)

    assert res["status"] == "PASS"
    assert res["start_line"] == 20
    assert res["end_line"] == 49
    assert res["window_size"] == 30
    assert res["total_lines"] == 100
    assert "  20 | const line_20 = 20;" in res["content"]
    assert "  49 | const line_49 = 49;" in res["content"]


def test_view_window_file_not_found():
    aci = SweQaAci()
    res = aci.view_window("non_existent_file.ts")
    assert res["status"] == "FAIL"
    assert "not found" in res["error"].lower()


def test_surgical_edit_success(temp_repo):
    """Positive & Boundary: TypeScript edits emit BRACKET_BALANCE_ONLY (never fake SYNTAX_VALID)."""
    sample = os.path.join(temp_repo, "LoginPage.ts")
    with open(sample, "w", encoding="utf-8") as f:
        f.write("\n".join([
            "export class LoginPage {",
            "  async login() {",
            "    await this.page.click('#old-btn');",
            "  }",
            "}"
        ]))

    aci = SweQaAci(repo_root=temp_repo)
    res = aci.surgical_edit(
        file_path="LoginPage.ts",
        target_chunk="await this.page.click('#old-btn');",
        replacement_chunk="await this.clickSafe(this.loginButton);",
        validate_syntax=True,
        enforce_clean_pom=True
    )

    assert res["status"] == "PASS"
    assert res["ast_validation"] == "BRACKET_BALANCE_ONLY"
    assert res["syntax_check_level"] == "bracket_balance_only"
    assert res["utf8_nobom_verified"] is True
    assert res["lines_replaced"]["start"] == 3
    assert res["lines_replaced"]["end"] == 3

    with open(sample, "r", encoding="utf-8") as f:
        new_content = f.read()
    assert "await this.clickSafe(this.loginButton);" in new_content
    assert "#old-btn" not in new_content


def test_validate_syntax_positive_py_json_and_js_node_check(temp_repo):
    """Positive: Python uses ast_parser, JSON uses json_parser, JS uses node_check -> SYNTAX_VALID."""
    aci = SweQaAci(repo_root=temp_repo)

    py_ok, py_code = aci.validate_syntax("def ok(x):\n    return x + 1\n", "good.py")
    assert py_ok is True
    assert py_code == "SYNTAX_VALID"
    py_verdict = aci.validate_syntax_detailed("def ok(x):\n    return x + 1\n", "good.py")
    assert py_verdict.validation_level == "ast_parser"
    assert py_verdict.validation_code == "SYNTAX_VALID"

    json_ok, json_code = aci.validate_syntax('{"a": 1}', "good.json")
    assert json_ok is True
    assert json_code == "SYNTAX_VALID"
    json_verdict = aci.validate_syntax_detailed('{"a": 1}', "good.json")
    assert json_verdict.validation_level == "json_parser"

    js_file = os.path.join(temp_repo, "good.js")
    with open(js_file, "w", encoding="utf-8") as f:
        f.write("const answer = 41;\n")
    js_edit = aci.surgical_edit(
        file_path="good.js",
        target_chunk="const answer = 41;",
        replacement_chunk="const answer = 42;",
        validate_syntax=True,
    )
    assert js_edit["status"] == "PASS"
    assert js_edit["ast_validation"] == "SYNTAX_VALID"
    assert js_edit["syntax_check_level"] == "node_check"


def test_validate_syntax_negative_js_node_check_rejects_const_eq_1(temp_repo):
    """Negative: Invalid JS (`const = 1;`) with balanced brackets MUST fail via node --check."""
    aci = SweQaAci(repo_root=temp_repo)
    ok, msg = aci.validate_syntax("const = 1;\n", "bad.js")
    assert ok is False
    assert msg != "SYNTAX_VALID"

    bad_js = os.path.join(temp_repo, "bad.js")
    with open(bad_js, "w", encoding="utf-8") as f:
        f.write("const x = 1;\n")
    res = aci.surgical_edit(
        file_path="bad.js",
        target_chunk="const x = 1;",
        replacement_chunk="const = 1;",
        validate_syntax=True,
    )
    assert res["status"] == "FAIL"
    assert res["ast_validation"] == "SYNTAX_INVALID"
    assert res["syntax_check_level"] == "node_check"
    with open(bad_js, "r", encoding="utf-8") as f:
        assert "const x = 1;" in f.read()


def test_validate_syntax_boundary_ts_and_missing_node_fallback(monkeypatch, temp_repo):
    """Boundary: .ts returns BRACKET_BALANCE_ONLY; .js falls back to BRACKET_BALANCE_ONLY when node missing."""
    aci = SweQaAci(repo_root=temp_repo)

    ts_ok, ts_code = aci.validate_syntax("export const x: number = 1;\n", "LoginPage.ts")
    assert ts_ok is True
    assert ts_code == "BRACKET_BALANCE_ONLY"
    ts_verdict = aci.validate_syntax_detailed("export const x: number = 1;\n", "LoginPage.ts")
    assert ts_verdict.validation_level == "bracket_balance_only"
    assert ts_verdict.validation_code == "BRACKET_BALANCE_ONLY"

    monkeypatch.setattr(shutil, "which", lambda _name: None)
    js_ok, js_code = aci.validate_syntax("const x = 1;\n", "fallback.js")
    assert js_ok is True
    assert js_code == "BRACKET_BALANCE_ONLY"
    fb_verdict = aci.validate_syntax_detailed("const x = 1;\n", "fallback.js")
    assert fb_verdict.validation_level == "bracket_balance_only"
    assert fb_verdict.validation_code == "BRACKET_BALANCE_ONLY"


def test_surgical_edit_cli_json_exposes_syntax_check_level(temp_repo):
    """CLI: surgical-edit CLI outputs syntax_check_level and truthful ast_validation."""
    js_file = os.path.join(temp_repo, "cli_sample.js")
    with open(js_file, "w", encoding="utf-8") as f:
        f.write("const flag = false;\n")
    script = os.path.join(ROOT_DIR, "tools", "orchestration", "swe_qa_aci.py")
    proc = run_cli_inprocess(
        [
            sys.executable,
            script,
            "surgical-edit",
            "--file",
            js_file,
            "--target-chunk",
            "const flag = false;",
            "--replacement-chunk",
            "const flag = true;",
            "--validate-syntax",
        ],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["ast_validation"] == "SYNTAX_VALID"
    assert payload["syntax_check_level"] == "node_check"


def test_surgical_edit_syntax_rejection(temp_repo):
    sample = os.path.join(temp_repo, "util.py")
    with open(sample, "w", encoding="utf-8") as f:
        f.write("def calculate(x):\n    return x + 1\n")

    aci = SweQaAci(repo_root=temp_repo)
    res = aci.surgical_edit(
        file_path="util.py",
        target_chunk="return x + 1",
        replacement_chunk="return (x +",  # syntax error
        validate_syntax=True
    )

    assert res["status"] == "FAIL"
    assert res["ast_validation"] == "SYNTAX_INVALID"

    # Verify file was NOT modified
    with open(sample, "r", encoding="utf-8") as f:
        content = f.read()
    assert "return x + 1" in content


def test_surgical_edit_clean_pom_rejection(temp_repo):
    test_script = os.path.join(temp_repo, "tests", "checkout.spec.ts")
    os.makedirs(os.path.dirname(test_script), exist_ok=True)
    with open(test_script, "w", encoding="utf-8") as f:
        f.write("test('checkout', async () => {\n  await page.click('#pay');\n});\n")

    aci = SweQaAci(repo_root=temp_repo)
    raw_xpath = "/" * 2 + 'button[@id="pay"]'
    res = aci.surgical_edit(
        file_path="tests/checkout.spec.ts",
        target_chunk="await page.click('#pay');",
        replacement_chunk=f"await page.locator('{raw_xpath}').click();",
        enforce_clean_pom=True
    )

    assert res["status"] == "FAIL"
    assert "Clean POM violation" in res["error"]


def test_run_distilled_command():
    aci = SweQaAci()
    res = aci.run_distilled(command=[sys.executable, "-c", "for i in range(100): print(f'line {i}')"], max_lines=20)
    assert res["status"] == "PASS"
    assert res["total_lines"] == 100
    assert res["distilled_lines"] == 20
    assert "TRUNCATED" in res["distilled_output"]


def test_m7_bracket_balance_mjs_review_and_dto_frozen(temp_repo):
    """Negative & Boundary: Kills mutants in _check_bracket_balance, .mjs submit review, and AciSyntaxVerdictDTO."""
    from dataclasses import FrozenInstanceError

    dto_cls = getattr(swe_aci_mod, "AciSyntaxVerdictDTO", None)
    assert dto_cls is not None
    dto = dto_cls(True, "ast_parser", "SYNTAX_VALID", "SYNTAX_VALID")
    with pytest.raises(FrozenInstanceError):
        setattr(dto, "passed", False)

    aci = SweQaAci(repo_root=temp_repo)

    # Bracket balance edge cases: quoted unbalanced char ok; stray closing / mismatch / unclosed fail
    assert aci._check_bracket_balance("const s = '([)'; const a = (1 + [2]);") == (True, "BRACKET_BALANCE_ONLY")
    ok_close, msg_close = aci._check_bracket_balance("const a = );")
    assert ok_close is False and "Unbalanced bracket ')'" in msg_close
    ok_mis, msg_mis = aci._check_bracket_balance("const a = (1];")
    assert ok_mis is False and "Unbalanced bracket ']'" in msg_mis
    ok_open, msg_open = aci._check_bracket_balance("const a = (1 + 2;")
    assert ok_open is False and "Unclosed bracket" in msg_open

    # review_on_submit validates .mjs/.cjs via node --check
    mjs_bad = aci.review_on_submit({"mod.mjs": "const = 1;\n"})
    assert mjs_bad.approved is False
    assert mjs_bad.syntax_valid is False

    # validate_syntax_detailed returns non-empty error detail for invalid JS
    bad_verdict = aci.validate_syntax_detailed("const = 1;\n", "bad.js")
    assert bad_verdict.passed is False
    assert bad_verdict.validation_level == "node_check"
    assert bad_verdict.validation_code == "SYNTAX_INVALID"
    assert len(bad_verdict.detail.strip()) > 0



def test_python_review_distinguishes_fixture_text_from_locator_calls(temp_repo):
    aci = SweQaAci(repo_root=temp_repo)
    path = "tests/test_invoice.py"
    fixture = '''sample = "WebUI.click(findTestObject('receipt'))"
assert "css=.receipt" in diagnostic
# page.locator("//button")
'''
    assert aci.check_clean_pom(path, fixture)[0]
    assert aci.check_clean_pom(path, "")[0]
    rejected_examples = """page.locator("xpath=//button")
findTestObject("receipt")
browser.find_element("xpath", "//button")
"""
    for code in rejected_examples.splitlines():
        assert not aci.check_clean_pom(path, code)[0], code
    assert aci.check_clean_pom("pages/invoice.py", 'page.locator("css=.receipt")')[0]


def test_python_review_checks_keyword_selectors_and_incomplete_edits(temp_repo):
    aci = SweQaAci(repo_root=temp_repo)
    test_file = "tests/test_invoice.py"
    accepted = """card.confirm_receipt()
card.click("confirm")
card.fill(selector="named field")
"""
    assert aci.check_clean_pom(test_file, accepted)[0]
    rejected = """card.click(selector="xpath=//button")
card.fill("css=.example", "value")
card.click(selector="xpath=//button"
"""
    for code in rejected.splitlines():
        allowed, message = aci.check_clean_pom(test_file, code)
        assert not allowed and "Clean POM violation" in message
