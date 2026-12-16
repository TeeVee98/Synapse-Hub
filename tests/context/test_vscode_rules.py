# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
from pathlib import Path

import pytest

from tools.context.pom_assertion_indexer import build_pom_assertion_index
from tools.lint import infer_linter as lint


@pytest.fixture
def inspect_source(tmp_path):
    pages = tmp_path / "pages"
    pages.mkdir()
    (pages / "InvoicePage.ts").write_text(
        "export class InvoicePage {\n async verifyAmount() {\n"
        " await expect(this.total).toHaveText('12');\n }\n}\n")
    index = build_pom_assertion_index(str(tmp_path))

    def inspect(text, name="tests/payment.spec.ts"):
        assert hasattr(lint, "analyze_editor_document"), "Expected editor-specific spans"
        return lint.analyze_editor_document(str(tmp_path / name), text, index)
    return inspect


@pytest.mark.parametrize("suffix", ["ts", "tsx", "js", "jsx"])
@pytest.mark.parametrize("selector", ["#ok", ".receipt", "//button", "xpath=//a", "[role=tab]"])
def test_positive_exact_spans_and_negative_comments(inspect_source, suffix, selector):
    line = f"  /* \U0001f600 */ await page.locator('{selector}').click(); await page.waitForTimeout(delay);"
    source = "test('pay', async ({page}) => {\r\n" + line + "\r\n});"
    name = "tests/order.spec." + suffix
    found = inspect_source(source, name)
    assert [f["code"] for f in found] == ["FAKE_PASS_NO_ASSERTION", "CLEAN_POM_VIOLATION", "HARD_DELAY_ANTI_PATTERN"]
    assert found[1]["line"] == 1
    assert found[1]["start_utf16"] == line.index("page.locator") + 1
    assert found[2]["end_utf16"] == len(line)
    assert not inspect_source("// " + line + "\nconst note = 'page.waitForTimeout(10)';", name)
    assert not inspect_source("page.locator('#ok');", "tests/pages/OrderPage.ts")


def test_boundary_empty_incomplete_and_siblings(inspect_source):
    assert not inspect_source("")
    assert not inspect_source("test('x', async () => {")
    result = inspect_source("describe('d',()=>{ it('a',()=>{}); it('b',()=>{ expect(out).toBe(1); }); });")
    assert [f["code"] for f in result] == ["EMPTY_TEST_SCRIPT"]
    assert inspect_source("test('x',()=>{expect(true).toBe(true);})")[0]["code"] == "NO_ASSERTION_IN_TEST"
    assert inspect_source("test('x',()=>{expect(out);})")[0]["code"] == "NO_ASSERTION_IN_TEST"


def test_cli_resilience_and_pom(inspect_source):
    assert not inspect_source("test('pay', async () => { await invoicePage.verifyAmount(); });")
    source = "test('a',async()=>{await page.click('#ok');});"
    assert not any(d["type"] == "CLEAN_POM_VIOLATION" for d in lint.analyze_script(
        str(Path("tests/login.spec.ts")), source_content=source)["defects"])
    assert "CLEAN_POM_VIOLATION" in {d["code"] for d in inspect_source(source)}

def test_dangling_assertion_cannot_borrow_a_matcher_from_another_statement(inspect_source):
    result = inspect_source("test('x',()=>{expect(x); f().toBe(1);});")
    assert [item["code"] for item in result] == ["NO_ASSERTION_IN_TEST", "DANGLING_ASSERTION_NO_MATCHER"]


def test_editor_lsp_and_local_have_identical_spans_and_severity(tmp_path):
    """CLI integration compares normalized findings for the same unsaved TS and JS buffers."""
    import json
    import subprocess
    from tools.mcp.qa_lsp_server import QALanguageServer

    server = QALanguageServer(str(tmp_path))
    cases = [
        ("test('a', async()=>{await cartPage.save();});", ["missing"]),
        ("it('b', async()=>{await cartPage.checkTotal();});", ["missing"]),
        ("test('c', async()=>{await cartPage.save(); expect(amount).toBe(5);});", []),
        ("test('x',async()=>{await cartPage.save(); await page.waitForTimeout(getDelay());});",
         ["missing", "delay"]),
        ("page.waitForTimeout(2999); page.waitForTimeout(3000);", ["delay", "excessive"]),
        ("page.waitForTimeout(\r\n retryDelay(nextAttempt())\r\n);", ["delay"]),
        ("page.waitForTimeout(getDelay()", []),
        ("page.waitForTimeout(/* pending */)", []),
        ("page.waitForTimeout(12", []),
        ("page.waitForTimeout(getDelay(])", []),
        ("// page.waitForTimeout(f())\nconst doc = 'page.waitForTimeout(f())';", []),
        ("page.waitForResponse(getURL());", []),
    ]
    for argument in ("getDelay()", "Math.min(getDelay(), 5)", "delay(')')", "getDelay(/* ) */attempt)",
                     "backoff({tries: [1, 2]})", "getDelay(\x60)\x60)", "config?.delay() ?? 50"):
        cases.append((f"/* \U0001f600 */ await page.waitForTimeout({argument});", ["delay"]))
    probe = """
    const lint = require('./editors/vscode/src/linter').lintDocumentText;
    const items = JSON.parse(require('node:fs').readFileSync(0,'utf8'));
    const results = items.map(([text,language,file]) => lint(text,language,file,null)
      .map(d=>[d.code,d.range,d.severity==='Error'?1:2]));
    process.stdout.write(JSON.stringify(results));
    """
    inputs = [(text, language, "cart.spec." + ext)
              for ext, language in (("ts", "typescript"), ("tsx", "typescriptreact"),
                                    ("js", "javascript"), ("jsx", "javascriptreact")) for text, _ in cases]
    completed = subprocess.run(["node", "-e", probe], input=json.dumps(inputs), capture_output=True,
                               text=True, check=True, cwd=Path(__file__).resolve().parents[2], timeout=12)
    codes = {"synapse-empty-test": "missing", "synapse-static-sleep": "delay",
             "NO_ASSERTION_IN_TEST": "missing", "FAKE_PASS_NO_ASSERTION": "missing",
             "HARD_DELAY_ANTI_PATTERN": "delay", "EXCESSIVE_HARD_DELAY": "excessive"}
    for i, ((source, _, name), local) in enumerate(zip(inputs, json.loads(completed.stdout), strict=True)):
        document = {"uri": (tmp_path / name).as_uri(), "text": source, "version": i + 1}
        _, notices = server.handle_message({"method": "textDocument/didOpen", "params": {"textDocument": document}})
        packet = notices[0]["params"]
        assert packet["version"] == i + 1
        remote = [(codes[d["code"]], d["range"], d["severity"]) for d in packet["diagnostics"]]
        assert [key for key, _, _ in remote] == cases[i % len(cases)][1], source
        normalized = [("excessive" if severity == 1 and codes[key] == "delay" else codes[key], span, severity)
                      for key, span, severity in local]
        assert sorted(normalized, key=str) == sorted(remote, key=str), source
        assert all(span["start"]["line"] == span["end"]["line"] for _, span, _ in remote)


def test_editor_precise_nested_wait_with_a_verified_page_call(inspect_source):
    prefix = "  /* \U0001f600 */ await "
    wait = "page.waitForTimeout(backoff(getDelay(), 25))"
    findings = inspect_source("test('amount',async()=>{\n" + prefix + wait +
                              ";\n  await invoicePage.verifyAmount();\n});")
    assert [item["code"] for item in findings] == ["HARD_DELAY_ANTI_PATTERN"]
    assert findings[0]["start_utf16"] == len(prefix) + 1
    assert findings[0]["end_utf16"] == len(prefix + wait) + 1
    assert findings[0]["line"] == 1
