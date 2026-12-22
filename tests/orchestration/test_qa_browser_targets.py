# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-23 (M23G): Real headless Chromium verification rejecting ambiguous browser targets."""
from __future__ import annotations

import pytest

from tools.orchestration.qa_locator import VerifiedTarget, verify_locator_in_browser


def test_tc23_m23g_real_chromium_rejects_ambiguous_and_wrong_targets() -> None:
    sync_pw = pytest.importorskip("playwright.sync_api")
    with sync_pw.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            # 1. Exact Pay beside Pay later => uniquely accepts Pay without clicking
            page.set_content(
                "<main><button id='b1'>Pay</button><button id='b2'>Pay later</button></main>"
            )
            ok = verify_locator_in_browser(page, role="button", name="Pay", revision="rev-tc23")
            assert isinstance(ok, VerifiedTarget)
            assert ok.accepted is True and ok.match_count == 1

            # 2. Duplicate Pay => rejected as ambiguous_target
            page.set_content("<main><button>Pay</button><button>Pay</button></main>")
            dup = verify_locator_in_browser(page, role="button", name="Pay", revision="rev-tc23")
            assert dup.accepted is False and dup.reason == "ambiguous_target" and dup.match_count == 2

            # 3. Disabled Pay => rejected as target_disabled
            page.set_content("<main><button disabled>Pay</button></main>")
            dis = verify_locator_in_browser(page, role="button", name="Pay", revision="rev-tc23")
            assert dis.accepted is False and dis.reason == "target_disabled"

            # 4. Wrong frame / component => rejected as target_not_found
            page.set_content(
                "<section id='header'><button>Pay</button></section>"
                "<iframe name='checkout' srcdoc=\"<button>Confirm Payment</button>\"></iframe>"
            )
            wrong_comp = verify_locator_in_browser(
                page, role="button", name="Pay", component="#checkout-form", revision="rev-tc23"
            )
            assert wrong_comp.accepted is False and wrong_comp.reason == "target_not_found"

            # 5. Unique valid renamed target inside intended iframe => accepted
            in_frame = verify_locator_in_browser(
                page, role="button", name="Confirm Payment", frame="iframe[name='checkout']", revision="rev-tc23"
            )
            assert in_frame.accepted is True and in_frame.match_count == 1

            # Untrusted origin check rejects before interacting
            untrusted = verify_locator_in_browser(
                page, role="button", name="Pay", trusted_origins={"https://trusted.example"}, revision="rev-tc23"
            )
            assert untrusted.accepted is False and untrusted.reason == "untrusted_origin"
        finally:
            browser.close()
