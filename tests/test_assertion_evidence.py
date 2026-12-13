# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
import pytest
from tools.lint import assertion_evidence as ev


@pytest.mark.parametrize("code", ["await assertCheckoutOk(page)", "verifyInvoice()", "order.checkTotalUSD()", "receiptOk ()", "assert x == 1"])
def test_positive_evidence(code):
    assert ev.has_assertion(code, ("order.checkTotal*", "receiptOk"))


@pytest.mark.parametrize("code", ["const verifyInvoice = 123", "function receiptOk() {}", "import { assertThat }", "x.receiptOk()", "x.order.checkTotal()", "void verifyInvoice() {}", "def verifyInvoice():", "assertTrue(true)"])
def test_negative_non_calls(code):
    assert not ev.has_assertion(code, ("order.checkTotal*", "receiptOk"))


def test_boundary_python_spans():
    spans = ev.test_spans("def test_one():\n    page.click()\n\ndef unrelated():\n    assert value\n", ".py")
    assert len(spans) == 1 and "unrelated" not in spans[0][1]
    assert not ev.has_assertion(spans[0][1], ())
    assert ev.test_spans("", ".js") == []


def test_cli_balanced_js_blocks():
    spans = ev.test_spans("test(  , async () => { if (ok) { page.click() } }); it( , () => { verifyInvoice() });", ".ts")
    assert len(spans) == 2
    assert not ev.has_assertion(spans[0][1], ())
    assert ev.has_assertion(spans[1][1], ())

def test_span_and_exact_proven_call():
    from tools.lint.lint_policy import FilePolicy
    span = ev.TestSpan("checkout", 1, 1, "receipt.Ok()")
    assert ev.has_assertion(span, FilePolicy(), frozenset({"receipt.Ok"}))
    assert not ev.has_assertion(span, FilePolicy(), frozenset({"other.Ok"}))
    assert ev.test_spans("def test_one(): assert x", ".py") == [(1, " assert x")]
    assert ev.balanced_end("((x))", 0) == 5
