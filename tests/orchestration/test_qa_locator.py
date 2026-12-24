# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-scenario verification suite for M19 constrained locator candidates."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from tools.orchestration.qa_diagnosis import Diagnosis
from tools.orchestration.qa_locator import (
    SUPPORTED_RUNNERS,
    BrokenLocatorSpec,
    DomNode,
    LocatorCandidate,
    apply_candidate_to_sandbox,
    select_locator_candidate,
    validate_locator_patch,
    verify_unchanged_assertions,
)


def _auto_diag(cluster_id: str = "clu-0001") -> Diagnosis:
    return Diagnosis(cluster_id=cluster_id, category="automation", confidence=0.90, reason="locator_drift")


def _write_ts_page(root: Path, rel: str, old_loc: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "export class CheckoutPage {\n"
        "  constructor(private readonly page: any) {}\n"
        f"  submitButton() {{ return {old_loc}; }}\n"
        "}\n",
        encoding="utf-8",
        newline="\n",
    )
    return path


def _write_py_page(root: Path, rel: str, old_loc: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "class CheckoutPage:\n"
        "    def __init__(self, page):\n"
        "        self.page = page\n"
        "    def submit_button(self):\n"
        f"        return {old_loc}\n",
        encoding="utf-8",
        newline="\n",
    )
    return path


# ---------------------------------------------------------------------------
# 1. POSITIVE: Playwright TS + pytest-Playwright (20 seeded each = 40 total)
# ---------------------------------------------------------------------------


def test_positive_playwright_and_pytest_playwright_20_seeded_each(tmp_path: Path) -> None:
    assert SUPPORTED_RUNNERS == frozenset({"playwright", "pytest-playwright"})
    for idx in range(20):
        ts_rel = f"pages/checkout_{idx}.page.ts"
        ts_old = f"this.page.locator('#stale-btn-{idx}')"
        _write_ts_page(tmp_path, ts_rel, ts_old)
        nodes = (
            DomNode(node_id=f"n-{idx}", role="button", name=f"Confirm Order {idx}", context="checkout-form"),
            DomNode(node_id=f"other-{idx}", role="link", name="Back", context="header"),
        )
        spec = BrokenLocatorSpec(old_locator=ts_old, role="button", name=f"Confirm Order {idx}", context="checkout-form")
        cand = select_locator_candidate(
            tmp_path,
            target=ts_rel,
            runner="playwright",
            spec=spec,
            dom_nodes=nodes,
            diagnosis=_auto_diag(f"clu-ts-{idx}"),
            reviewed_page_objects={ts_rel},
            trusted_reproduction=True,
        )
        assert isinstance(cand, LocatorCandidate)
        assert cand.eligible is True, cand.reasons
        assert cand.runner == "playwright"
        assert cand.strategy == "role"
        assert f"this.page.getByRole('button', {{ name: 'Confirm Order {idx}', exact: true }})" == cand.new_locator
        assert len(cand.old_hash) == 16 and len(cand.patch_hash) == 16
        assert cand.match_score >= 0.70
        # Replay produces identical candidate hashes
        replay = select_locator_candidate(
            tmp_path,
            target=ts_rel,
            runner="playwright",
            spec=spec,
            dom_nodes=nodes,
            diagnosis=_auto_diag(f"clu-ts-{idx}"),
            reviewed_page_objects={ts_rel},
        )
        assert replay.patch_hash == cand.patch_hash

        py_rel = f"pages/checkout_{idx}_page.py"
        py_old = f'self.page.locator("#stale-btn-{idx}")'
        _write_py_page(tmp_path, py_rel, py_old)
        py_spec = BrokenLocatorSpec(old_locator=py_old, role="button", name=f"Confirm Order {idx}", context="checkout-form")
        py_cand = select_locator_candidate(
            tmp_path,
            target=py_rel,
            runner="pytest-playwright",
            spec=py_spec,
            dom_nodes=nodes,
            diagnosis=_auto_diag(f"clu-py-{idx}"),
            reviewed_page_objects={py_rel},
        )
        assert py_cand.eligible is True, py_cand.reasons
        assert py_cand.runner == "pytest-playwright"
        assert f'self.page.get_by_role("button", name="Confirm Order {idx}", exact=True)' == py_cand.new_locator
        assert len(py_cand.patch_hash) == 16


def test_positive_fallback_strategies_and_assertion_check(tmp_path: Path) -> None:
    strategies = [
        ("label", DomNode("l1", label="Billing Email", context="form"), BrokenLocatorSpec("page.locator('#e')", label="Billing Email", context="form"), "page.getByLabel('Billing Email', { exact: true })"),
        ("testid", DomNode("t1", testid="order-total", context="summary"), BrokenLocatorSpec("page.locator('#t')", testid="order-total", context="summary"), "page.getByTestId('order-total')"),
        ("placeholder", DomNode("p1", placeholder="Coupon code", context="cart"), BrokenLocatorSpec("page.locator('#c')", placeholder="Coupon code", context="cart"), "page.getByPlaceholder('Coupon code', { exact: true })"),
    ]
    for name, node, spec, expected_loc in strategies:
        rel = f"pages/{name}.page.ts"
        _write_ts_page(tmp_path, rel, spec.old_locator)
        cand = select_locator_candidate(tmp_path, target=rel, runner="playwright", spec=spec, dom_nodes=(node,))
        assert cand.eligible is True, cand.reasons
        assert cand.strategy == name
        assert cand.new_locator == expected_loc

    py_before = "def test_tax(page):\n    page.click('#go')\n    assert page.text_content('#tax') == '$12.00'\n"
    py_after = "def test_tax(page):\n    page.get_by_role('button', name='Go').click()\n    assert page.text_content('#tax') == '$12.00'\n"
    assert verify_unchanged_assertions(py_before, py_after) is True
    ts_before = "test('tax', async ({ page }) => {\n  await page.click('#go');\n  await expect(page.locator('#tax')).toHaveText('$12.00');\n});\n"
    ts_after = "test('tax', async ({ page }) => {\n  await page.getByRole('button', { name: 'Go' }).click();\n  await expect(page.locator('#tax')).toHaveText('$12.00');\n});\n"
    assert verify_unchanged_assertions(ts_before, ts_after) is True


def test_positive_pytest_playwright_label_testid_placeholder(tmp_path: Path) -> None:
    cases = [
        ("label", DomNode("l1", label="Tax ID"), BrokenLocatorSpec('self.page.locator("#a")', label="Tax ID"), 'self.page.get_by_label("Tax ID", exact=True)'),
        ("testid", DomNode("t1", testid="pay-now"), BrokenLocatorSpec('self.page.locator("#b")', testid="pay-now"), 'self.page.get_by_test_id("pay-now")'),
        ("placeholder", DomNode("p1", placeholder="Search"), BrokenLocatorSpec('self.page.locator("#c")', placeholder="Search"), 'self.page.get_by_placeholder("Search", exact=True)'),
    ]
    for name, node, spec, expected_loc in cases:
        rel = f"pages/{name}_page.py"
        _write_py_page(tmp_path, rel, spec.old_locator)
        cand = select_locator_candidate(tmp_path, target=rel, runner="pytest-playwright", spec=spec, dom_nodes=(node,))
        assert cand.eligible is True, cand.reasons
        assert cand.new_locator == expected_loc


# ---------------------------------------------------------------------------
# 2. NEGATIVE: 20 negative controls rejecting unsafe or ambiguous candidates
# ---------------------------------------------------------------------------


def test_negative_20_controls_rejected(tmp_path: Path) -> None:
    rel = "pages/order.page.ts"
    old_loc = "this.page.locator('#pay')"
    _write_ts_page(tmp_path, rel, old_loc)
    good_node = DomNode("b1", role="button", name="Pay", context="checkout")
    good_spec = BrokenLocatorSpec(old_locator=old_loc, role="button", name="Pay", context="checkout")

    # 1-4: Non-automation diagnoses
    for cat in ("product", "environment", "data", "unknown"):
        cand = select_locator_candidate(
            tmp_path, target=rel, runner="playwright", spec=good_spec, dom_nodes=(good_node,),
            diagnosis=Diagnosis(cluster_id="clu-neg", category=cat, confidence=0.95, reason="not_auto"),
        )
        assert cand.eligible is False
        assert f"diagnosis_not_automation:{cat}" in cand.reasons

    # 5-6: Ambiguous exact tie and near-tie
    tie_nodes = (
        DomNode("b1", role="button", name="Pay", context="checkout"),
        DomNode("b2", role="button", name="Pay", context="checkout"),
    )
    cand_tie = select_locator_candidate(tmp_path, target=rel, runner="playwright", spec=good_spec, dom_nodes=tie_nodes)
    assert cand_tie.eligible is False and "ambiguous_target" in cand_tie.reasons

    near_nodes = (
        DomNode("b1", role="button", name="Pay", context="checkout"),
        DomNode("b2", role="button", name="Pay", context="footer"),
    )
    cand_near = select_locator_candidate(tmp_path, target=rel, runner="playwright", spec=good_spec, dom_nodes=near_nodes)
    assert cand_near.eligible is False and "ambiguous_target" in cand_near.reasons

    # 7-8: Hidden / disabled DOM element
    hidden = (DomNode("h1", role="button", name="Pay", context="checkout", visible=False),)
    cand_hidden = select_locator_candidate(tmp_path, target=rel, runner="playwright", spec=good_spec, dom_nodes=hidden)
    assert cand_hidden.eligible is False and cand_hidden.match_score == 0.0 and "no_confident_match" in cand_hidden.reasons
    disabled = (DomNode("d1", role="button", name="Pay", context="checkout", enabled=False),)
    cand_disabled = select_locator_candidate(tmp_path, target=rel, runner="playwright", spec=good_spec, dom_nodes=disabled)
    assert cand_disabled.eligible is False and cand_disabled.match_score == 0.0 and "no_confident_match" in cand_disabled.reasons

    # 9-10: Shared BasePage forbidden (TS and Python)
    _write_ts_page(tmp_path, "pages/BasePage.ts", old_loc)
    _write_py_page(tmp_path, "pages/base_page.py", 'self.page.locator("#pay")')
    assert "shared_base_page_forbidden" in select_locator_candidate(
        tmp_path, target="pages/BasePage.ts", runner="playwright", spec=good_spec, dom_nodes=(good_node,)
    ).reasons
    assert "shared_base_page_forbidden" in select_locator_candidate(
        tmp_path, target="pages/base_page.py", runner="pytest-playwright",
        spec=BrokenLocatorSpec('self.page.locator("#pay")', role="button", name="Pay"), dom_nodes=(good_node,),
    ).reasons

    # 11: Test spec files instead of page objects (TS + Python variants)
    _write_ts_page(tmp_path, "tests/order.spec.ts", old_loc)
    assert "not_page_object" in select_locator_candidate(
        tmp_path, target="tests/order.spec.ts", runner="playwright", spec=good_spec, dom_nodes=(good_node,)
    ).reasons
    for py_test_rel in ("tests/test_order.py", "tests/order_test.py"):
        _write_py_page(tmp_path, py_test_rel, 'self.page.locator("#pay")')
        assert "not_page_object" in select_locator_candidate(
            tmp_path, target=py_test_rel, runner="pytest-playwright",
            spec=BrokenLocatorSpec('self.page.locator("#pay")', role="button", name="Pay"), dom_nodes=(good_node,),
        ).reasons

    # 12-13: Unsupported drivers
    for drv in ("katalon", "selenium"):
        assert "unsupported_driver" in select_locator_candidate(
            tmp_path, target=rel, runner=drv, spec=good_spec, dom_nodes=(good_node,)
        ).reasons

    # 14: Untrusted reproduction
    assert "untrusted_reproduction" in select_locator_candidate(
        tmp_path, target=rel, runner="playwright", spec=good_spec, dom_nodes=(good_node,), trusted_reproduction=False
    ).reasons

    # 15-16: Unmasked raw HTML and credential-like data in DOM
    html_node = (DomNode("x1", role="button", name="<button>Pay</button>", context="checkout"),)
    assert "unmasked_dom_data" in select_locator_candidate(
        tmp_path, target=rel, runner="playwright", spec=good_spec, dom_nodes=html_node
    ).reasons
    secret_val = "Bearer " + "xyz987654321"
    secret_node = (DomNode("x2", role="button", name=secret_val, context="checkout"),)
    assert "unmasked_dom_data" in select_locator_candidate(
        tmp_path, target=rel, runner="playwright", spec=good_spec, dom_nodes=secret_node
    ).reasons

    # 17: Unreviewed page object
    assert "unreviewed_page_object" in select_locator_candidate(
        tmp_path, target=rel, runner="playwright", spec=good_spec, dom_nodes=(good_node,),
        reviewed_page_objects={"pages/other.page.ts"},
    ).reasons

    # 18: Path traversal
    assert select_locator_candidate(
        tmp_path, target="../escape.page.ts", runner="playwright", spec=good_spec, dom_nodes=(good_node,)
    ).eligible is False

    # 19-20: Arbitrary diff, modified assertion, disabled assertion, forced click, sleep, brittle xpath
    base_src = "def f(self):\n    return self.page.locator('#old')\n"
    xpath_expr = "/" + "/div[2]/button[1]"
    ok_bad_cases = [
        (base_src, "def f(self):\n    x = 1\n    return self.page.get_by_role('button', name='Go')\n", "arbitrary_diff"),
        ("assert total == 10\n", "assert total == 99\n", "business_assertion_modified"),
        ("def f(self):\n    return self.page.locator('#old')\n", "def f(self):\n    return self.page.locator('#new').click(force=True)\n", "forced_click_or_sleep_forbidden"),
        ("def f(self):\n    return self.page.locator('#old')\n", "def f(self):\n    return self.page.wait_for_timeout(500)\n", "forced_click_or_sleep_forbidden"),
        ("def f(self):\n    return self.page.locator('#old')\n", f"def f(self):\n    return self.page.locator('{xpath_expr}')\n", "brittle_xpath_forbidden"),
        ("def f(self):\n    return self.page.locator('#old')\n", "def f(self):\n    return pytest.skip('bypass')\n", "disabled_assertion"),
    ]
    for before, after, expected_reason in ok_bad_cases:
        valid, reasons = validate_locator_patch(
            before, after, runner="pytest-playwright", old_locator="self.page.locator('#old')",
            new_locator="self.page.get_by_role('button', name='Go')",
        )
        assert valid is False and expected_reason in reasons, (expected_reason, reasons)

    assert verify_unchanged_assertions("assert a == 1\nassert b == 2\n", "assert a == 1\n") is False
    assert verify_unchanged_assertions("x = 1\n", "x = 1\n") is False


# ---------------------------------------------------------------------------
# 3. BOUNDARY: Empty DOM, missing locator, empty source, low score, AST drift
# ---------------------------------------------------------------------------


def test_boundary_empty_inputs_and_missing_locator(tmp_path: Path) -> None:
    rel = "pages/cart.page.ts"
    _write_ts_page(tmp_path, rel, "this.page.locator('#present')")
    spec = BrokenLocatorSpec(old_locator="this.page.locator('#absent')", role="button", name="Checkout")
    assert "empty_dom" in select_locator_candidate(
        tmp_path, target=rel, runner="playwright", spec=spec, dom_nodes=()
    ).reasons
    node = (DomNode("b1", role="button", name="Checkout"),)
    assert "old_locator_not_found" in select_locator_candidate(
        tmp_path, target=rel, runner="playwright", spec=spec, dom_nodes=node
    ).reasons
    low_spec = BrokenLocatorSpec(old_locator="this.page.locator('#present')", role="button", name="Completely Different")
    assert "no_confident_match" in select_locator_candidate(
        tmp_path, target=rel, runner="playwright", spec=low_spec, dom_nodes=node
    ).reasons
    valid, reasons = validate_locator_patch("", "x", runner="playwright", old_locator="a", new_locator="b")
    assert valid is False and "empty_source" in reasons
    valid_syn, syn_reasons = validate_locator_patch(
        "def f(self):\n    return self.page.locator('#old')\n",
        "def f(self):\n    return self.page.get_by_role('button', name='Bad'(\n",
        runner="pytest-playwright",
        old_locator="self.page.locator('#old')",
        new_locator="self.page.get_by_role('button', name='Bad'(",
    )
    assert valid_syn is False and "python_syntax_invalid" in syn_reasons


# ---------------------------------------------------------------------------
# 4. RESILIENCE: Immutability, untouched source tree, confined sandbox apply
# ---------------------------------------------------------------------------


def test_resilience_frozen_candidate_and_sandbox_apply(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    sandbox = tmp_path / "sandbox"
    rel = "pages/login.page.ts"
    src_file = _write_ts_page(proj, rel, "this.page.locator('#old-login')")
    original_bytes = src_file.read_bytes()
    spec = BrokenLocatorSpec(old_locator="this.page.locator('#old-login')", role="button", name="Sign in")
    cand = select_locator_candidate(
        proj, target=rel, runner="playwright", spec=spec, dom_nodes=(DomNode("s1", role="button", name="Sign in"),)
    )
    assert cand.eligible is True
    assert src_file.read_bytes() == original_bytes
    with pytest.raises(FrozenInstanceError):
        cand.eligible = False  # type: ignore[misc]
    dom = DomNode("s1", role="button", name="Sign in")
    with pytest.raises(FrozenInstanceError):
        dom.visible = False  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        spec.role = "link"  # type: ignore[misc]

    _write_ts_page(sandbox, rel, "this.page.locator('#old-login')")
    written = apply_candidate_to_sandbox(sandbox, cand)
    assert written == sandbox / rel
    assert "getByRole('button', { name: 'Sign in', exact: true })" in written.read_text(encoding="utf-8")
    assert src_file.read_bytes() == original_bytes

    ineligible = LocatorCandidate(target=rel, old_hash="0", patch_hash="0", eligible=False, patched_source="bad")
    with pytest.raises(ValueError, match="ineligible"):
        apply_candidate_to_sandbox(sandbox, ineligible)


def test_w2_03_expect_ast_extraction_and_frame_component_scoping(tmp_path: Path) -> None:
    """W2-03 (RC-012, RC-013): positive, negative, boundary, resilience checks for expect AST and frame/component scope."""
    # Positive: unchanged Python expect-only test passes; matching frame/component synthesizes scoped locator
    exp_src = "from playwright.sync_api import expect\ndef test_ok(page):\n    expect(page.get_by_text('Saved')).to_be_visible()\n"
    assert verify_unchanged_assertions(exp_src, exp_src) is True
    exp_soft = "def test_soft(page):\n    expect.soft(page.get_by_role('status')).to_have_text('OK')\n"
    assert verify_unchanged_assertions(exp_soft, exp_soft) is True

    py_rel = "pages/checkout.py"
    py_file = tmp_path / py_rel
    py_file.parent.mkdir(parents=True, exist_ok=True)
    py_file.write_text("def pay(self):\n    return self.page.locator('#old-pay')\n", encoding="utf-8")
    ts_rel = "pages/checkout.page.ts"
    _write_ts_page(tmp_path, ts_rel, "this.page.locator('#old-pay')")

    scoped_spec = BrokenLocatorSpec(
        old_locator="self.page.locator('#old-pay')",
        role="button",
        name="Pay now",
        frame="iframe[name='checkout']",
        component="#checkout",
    )
    scoped_node = DomNode(
        "n_ok",
        role="button",
        name="Pay now",
        frame="iframe[name='checkout']",
        component="#checkout",
    )
    cand_py = select_locator_candidate(
        tmp_path, target=py_rel, runner="pytest-playwright", spec=scoped_spec, dom_nodes=(scoped_node,),
    )
    assert cand_py.eligible is True
    assert "frame_locator(\"iframe[name='checkout']\").locator(\"#checkout\").get_by_role(" in cand_py.new_locator

    ts_spec = BrokenLocatorSpec(
        old_locator="this.page.locator('#old-pay')",
        role="button",
        name="Pay now",
        frame="iframe[name='checkout']",
        component="#checkout",
    )
    cand_ts = select_locator_candidate(
        tmp_path, target=ts_rel, runner="playwright", spec=ts_spec, dom_nodes=(scoped_node,),
    )
    assert cand_ts.eligible is True
    assert "frameLocator(\"iframe[name='checkout']\")" not in cand_ts.new_locator
    assert "frameLocator('iframe[name=\\'checkout\\']').locator('#checkout').getByRole(" in cand_ts.new_locator

    # Negative: mixed assert + mutated expect or deleted expect rejected; wrong frame/component rejected
    mixed_before = "def test_m(page):\n    assert 1 == 1\n    expect(page.get_by_text('Saved')).to_be_visible()\n"
    mixed_after_matcher = "def test_m(page):\n    assert 1 == 1\n    expect(page.get_by_text('Saved')).to_be_attached()\n"
    mixed_after_arg = "def test_m(page):\n    assert 1 == 1\n    expect(page.get_by_text('Other')).to_be_visible()\n"
    mixed_after_deleted = "def test_m(page):\n    assert 1 == 1\n"
    assert verify_unchanged_assertions(mixed_before, mixed_after_matcher) is False
    assert verify_unchanged_assertions(mixed_before, mixed_after_arg) is False
    assert verify_unchanged_assertions(mixed_before, mixed_after_deleted) is False
    assert verify_unchanged_assertions(exp_soft, "def test_soft(page):\n    expect.soft(page.get_by_role('status')).to_have_text('BAD')\n") is False

    wrong_frame_node = DomNode("n_bad_frame", role="button", name="Pay now", frame="main", component="#checkout")
    wrong_comp_node = DomNode("n_bad_comp", role="button", name="Pay now", frame="iframe[name='checkout']", component="#header")
    assert select_locator_candidate(
        tmp_path, target=py_rel, runner="pytest-playwright", spec=scoped_spec, dom_nodes=(wrong_frame_node,),
    ).eligible is False
    assert select_locator_candidate(
        tmp_path, target=py_rel, runner="pytest-playwright", spec=scoped_spec, dom_nodes=(wrong_comp_node,),
    ).eligible is False

    # Boundary: default frame='main' and component='' does not add redundant wrappers; secrets in frame/component rejected
    plain_spec = BrokenLocatorSpec(old_locator="this.page.locator('#old-pay')", role="button", name="Pay now")
    plain_node = DomNode("n_plain", role="button", name="Pay now")
    plain_cand = select_locator_candidate(
        tmp_path, target=ts_rel, runner="playwright", spec=plain_spec, dom_nodes=(plain_node,),
    )
    assert plain_cand.eligible is True
    assert "frameLocator" not in plain_cand.new_locator and ".locator(" not in plain_cand.new_locator

    dirty_frame = DomNode("n_dirty", role="button", name="Pay now", frame="user@example.com")
    assert "unmasked_dom_data" in select_locator_candidate(
        tmp_path, target=ts_rel, runner="playwright", spec=plain_spec, dom_nodes=(dirty_frame,),
    ).reasons
    dirty_comp = DomNode("n_dirty2", role="button", name="Pay now", component="<div id='x'>")
    assert "unmasked_dom_data" in select_locator_candidate(
        tmp_path, target=ts_rel, runner="playwright", spec=plain_spec, dom_nodes=(dirty_comp,),
    ).reasons

    # Resilience: non-expect calls do not spoof assertions
    non_expect = "def test_helper(page):\n    helper(page).run()\n"
    assert verify_unchanged_assertions(non_expect, non_expect) is False

