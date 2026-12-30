#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Unit Tests for infer_linter.py verifying the 8 Golden Test Cases (L1 - L8)
from Enterprise QA Hub roadmap.
"""

import json
import os
import sys
import tempfile
import unittest

import pytest

# Ensure tools directory is in sys.path
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))
TOOLS_DIR = os.path.join(REPO_ROOT, "tools")
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import infer_linter


def test_lexer_masks_single_line_tokens_without_nested_substitution(monkeypatch):
    def unexpected_sub(*args, **kwargs):
        pytest.fail("Single-line masks must not rescan every character with re.sub")

    source = "x = 'abc' // note\r\ny = 2"
    with monkeypatch.context() as patch:
        patch.setattr(infer_linter.re, "sub", unexpected_sub)
        clean = infer_linter.strip_comments_and_strings(source, file_ext=".ts")
    assert clean == "x = " + " " * 13 + "\r\ny = 2"
    assert infer_linter.strip_comments_and_strings("/*a\r\nb*/", file_ext=".ts") == "   \r\n   "


class TestInferLinter8Cases(unittest.TestCase):
    """Verifies all 8 Test Cases from sheet 'Ca kiểm thử linter'."""

    def _analyze_code(self, code: str, extension: str = ".ts"):
        with tempfile.NamedTemporaryFile("w", suffix=extension, delete=False, encoding="utf-8") as f:
            f.write(code)
            tmp_path = f.name
        try:
            res = infer_linter.analyze_script(tmp_path)
            return res
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_l1_empty_catch_ts_and_groovy(self):
        """L1: Empty catch {} in TS and Groovy must be caught as CRITICAL."""
        ts_code = """
        try {
            await page.click('#submit');
        } catch (e) {
        }
        """
        res_ts = self._analyze_code(ts_code, ".ts")
        swallowed = [d for d in res_ts["defects"] if d["type"] == "SWALLOWED_EXCEPTION"]
        self.assertTrue(len(swallowed) > 0, "L1 TS: Empty catch must be caught")
        self.assertEqual(swallowed[0]["severity"], "CRITICAL")

        groovy_code = """
        try {
            WebUI.click(findTestObject('btn_submit'))
        } catch (Exception e) {
        }
        """
        res_gr = self._analyze_code(groovy_code, ".groovy")
        swallowed_gr = [d for d in res_gr["defects"] if d["type"] == "SWALLOWED_EXCEPTION"]
        self.assertTrue(len(swallowed_gr) > 0, "L1 Groovy: Empty catch must be caught")
        self.assertEqual(swallowed_gr[0]["severity"], "CRITICAL")

    def test_l2_groovy_interaction_without_verify(self):
        """L2: Script Groovy with interaction but missing assertion must trigger WARNING."""
        code = """
        CustomKeywords.'com.example.Helper.login'("user", "pass")
        WebUI.click(findTestObject('btn_save'))
        """
        res = self._analyze_code(code, ".groovy")
        warn = [d for d in res["defects"] if d["type"] == "FAKE_PASS_NO_ASSERTION"]
        self.assertTrue(len(warn) > 0, "L2: Interaction without assertion must be warned")
        self.assertEqual(warn[0]["severity"], "WARNING")

    def test_l3_tautological_assertions(self):
        """L3: expect(true).toBe(true), assert True, assert true, assert 1 == 1 caught as CRITICAL."""
        cases = [
            ("expect(true).toBe(true);", ".ts"),
            ("assert True", ".py"),
            ("assert true", ".groovy"),
            ("assert 1 == 1", ".py")
        ]
        for snippet, ext in cases:
            res = self._analyze_code(snippet, ext)
            taut = [d for d in res["defects"] if d["type"] == "TAUTOLOGICAL_ASSERTION"]
            self.assertTrue(len(taut) > 0, f"L3: Tautology '{snippet}' must be detected as CRITICAL")
            self.assertEqual(taut[0]["severity"], "CRITICAL")

    def test_contract_hygiene_rejects_null_bytes_without_crashing(self):
        from unittest.mock import patch

        defects = []
        source = "\x00def broken(:"
        with patch.object(infer_linter.ast, "parse", side_effect=ValueError("source code string cannot contain null bytes")):
            infer_linter._scan_python_contract_hygiene(source, [source], defects)
        self.assertEqual([item["type"] for item in defects], ["INVALID_PYTHON_SOURCE"])
        self.assertEqual(defects[0]["line"], 1)
        self.assertEqual(defects[0]["severity"], "CRITICAL")
        result = self._analyze_code("\n" + source, ".py")
        self.assertEqual([(d["type"], d["line"]) for d in result["defects"]], [("INVALID_PYTHON_SOURCE", 2)])
        self.assertFalse(result["is_clean"])

    def test_contract_hygiene_tautology_and_swallowed_violation(self):
        """Upgrade 3b: flag vacuous @requires/@ensures decorators and silenced ContractViolationError."""
        clean_py = (
            "@requires(lambda x: x > 0, 'pos')\n"
            "@ensures(lambda r: r >= 0, 'non-neg')\n"
            "def f(x):\n"
            "    return x\n"
        )
        res_clean = self._analyze_code(clean_py, ".py")
        contract_defs = [
            d for d in res_clean["defects"]
            if d["type"] in ("TAUTOLOGICAL_CONTRACT", "SWALLOWED_CONTRACT_VIOLATION")
        ]
        self.assertEqual(contract_defs, [])

        bad_py = (
            "@ensures(lambda r: True, 'vacuous')\n"
            "def g(x):\n"
            "    return x\n\n"
            "@ensures(lambda r: r == r, 'reflexive')\n"
            "def h(x):\n"
            "    try:\n"
            "        return x\n"
            "    except ContractViolationError:\n"
            "        pass\n"
        )
        res_bad = self._analyze_code(bad_py, ".py")
        taut_c = [d for d in res_bad["defects"] if d["type"] == "TAUTOLOGICAL_CONTRACT"]
        swallow_c = [d for d in res_bad["defects"] if d["type"] == "SWALLOWED_CONTRACT_VIOLATION"]
        self.assertEqual(len(taut_c), 2)
        self.assertTrue(all(d["severity"] == "CRITICAL" for d in taut_c))
        self.assertEqual(len(swallow_c), 1)
        self.assertEqual(swallow_c[0]["severity"], "CRITICAL")

        # Boundary: syntax error Python and non-Python files do not crash
        res_syn = self._analyze_code("def broken(:", ".py")
        self.assertIsInstance(res_syn["defects"], list)
        res_js = self._analyze_code("const x = 1;", ".js")
        self.assertEqual(
            [d for d in res_js["defects"] if d["type"] == "TAUTOLOGICAL_CONTRACT"],
            [],
        )

    def test_l4_unawaited_playwright_assertion(self):
        """L4: expect(locator).toBeVisible() without await in TS/JS caught as CRITICAL."""
        code = """
        import { test, expect } from '@playwright/test';
        test('example', async ({ page }) => {
            expect(page.locator('#banner')).toBeVisible();
        });
        """
        res = self._analyze_code(code, ".ts")
        unawaited = [d for d in res["defects"] if d["type"] == "UNAWAITED_ASYNC_ASSERTION"]
        self.assertTrue(len(unawaited) > 0, "L4: Unawaited Playwright assertion must be caught")
        self.assertEqual(unawaited[0]["severity"], "CRITICAL")

    def test_l5_python_swallowed_exception(self):
        """L5: except Exception: pass or except: pass caught as CRITICAL."""
        py_code = """
        try:
            perform_login()
        except Exception:
            pass
        """
        res = self._analyze_code(py_code, ".py")
        swallowed = [d for d in res["defects"] if d["type"] == "SWALLOWED_EXCEPTION"]
        self.assertTrue(len(swallowed) > 0, "L5: Python except: pass must be caught")
        self.assertEqual(swallowed[0]["severity"], "CRITICAL")

    def test_l6_test_without_assertions(self):
        """L6: Test Python/TS with logic but no assertions must report WARNING."""
        code = """
        def test_order_flow():
            client = APIClient()
            client.authenticate()
        """
        res = self._analyze_code(code, "test_order.py")
        no_assert = [d for d in res["defects"] if "ASSERTION" in d["type"]]
        self.assertTrue(len(no_assert) > 0, "L6: Test file without assert must trigger warning")

    def test_l7_valid_short_groovy_script(self):
        """L7: Valid 1-2 line Groovy script with assertion must NOT be flagged as empty."""
        code = """
        CustomKeywords.'com.example.Helper.login'("user", "pass")
        assert WebUI.verifyElementPresent(findTestObject('dashboard'), 10)
        """
        res = self._analyze_code(code, ".groovy")
        empty = [d for d in res["defects"] if d["type"] == "EMPTY_TEST_SCRIPT"]
        self.assertEqual(len(empty), 0, "L7: Valid short script must not be flagged as empty")
        self.assertTrue(res["is_clean"], "L7: Script with assert and action should be clean")

    def test_l8_codebase_health_score_bounded(self):
        """L8: Codebase health score must always be bounded in [0.0, 100.0]."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            # Create multiple failing scripts
            for i in range(5):
                fpath = os.path.join(tmp_dir, f"test_fail_{i}.py")
                with open(fpath, "w", encoding="utf-8") as f:
                    f.write("try:\n    pass\nexcept:\n    pass\nassert True\n")

            # Run infer_linter on directory
            infer_linter.run_infer_linter(tmp_dir)
            report_file = os.path.join(tmp_dir, "reports", "infer_linter_report.json")
            with open(report_file, "r", encoding="utf-8") as rf:
                import json
                summary = json.load(rf)
            score = summary.get("health_score_pct", 0.0)
            self.assertGreaterEqual(score, 0.0, "L8: Health score cannot be negative")
            self.assertLessEqual(score, 100.0, "L8: Health score cannot exceed 100%")


    def test_l9_benign_best_effort_guard_not_flagged(self):
        """L9: Empty catch guarding only best-effort compatibility calls
        (reconfigure/chmod) is an accepted idiom, not a swallowed exception."""
        py_code = """
        if hasattr(sys.stdout, 'reconfigure'):
            try:
                sys.stdout.reconfigure(encoding='utf-8')
                sys.stderr.reconfigure(encoding='utf-8')
            except Exception:
                pass
        try:
            os.chmod(sh_path, 0o755)
        except Exception:
            pass
        """
        res = self._analyze_code(py_code, ".py")
        swallowed = [d for d in res["defects"] if d["type"] == "SWALLOWED_EXCEPTION"]
        self.assertEqual(len(swallowed), 0, "L9: Best-effort reconfigure/chmod guard must not be flagged")

    def test_l10_mixed_try_body_still_flagged(self):
        """L10: Empty catch whose try body mixes benign calls with real logic
        must still be reported as CRITICAL (whitelist must not over-reach)."""
        py_code = """
        try:
            save_report(results)
            sys.stdout.reconfigure(encoding='utf-8')
        except Exception:
            pass
        """
        res = self._analyze_code(py_code, ".py")
        swallowed = [d for d in res["defects"] if d["type"] == "SWALLOWED_EXCEPTION"]
        self.assertTrue(len(swallowed) > 0, "L10: Mixed try body must still be caught")
        self.assertEqual(swallowed[0]["severity"], "CRITICAL")

    def test_l11_page_objects_without_assert_not_flagged(self):
        """L11: Page Objects perform UI interactions but contain zero assertions by Clean POM design.
        Must NOT be flagged as missing assertions."""
        po_code = """
        export class LoginPage extends BasePage {
            async login(u: string, p: string) {
                await this.page.fill('#user', u);
                await this.page.fill('#pass', p);
                await this.page.click('#submit');
            }
        }
        """
        with tempfile.TemporaryDirectory() as tmp_dir:
            pages_dir = os.path.join(tmp_dir, "pages")
            os.makedirs(pages_dir, exist_ok=True)
            po_file = os.path.join(pages_dir, "LoginPage.ts")
            with open(po_file, "w", encoding="utf-8") as f:
                f.write(po_code)
            res = infer_linter.analyze_script(po_file)
            self.assertEqual(res["role"], "PAGE_OBJECT")
            self.assertTrue(res["is_clean"], "Page Object with interactions and zero assertions must be clean")
            self.assertEqual(len(res["defects"]), 0)

    def test_l12_config_files_not_flagged(self):
        """L12: Test config files (playwright.config.ts, conftest.py) must be recognized as CONFIG and clean."""
        cfg_code = """
        import { defineConfig } from '@playwright/test';
        export default defineConfig({ timeout: 30000 });
        """
        with tempfile.TemporaryDirectory() as tmp_dir:
            cfg_file = os.path.join(tmp_dir, "playwright.config.ts")
            with open(cfg_file, "w", encoding="utf-8") as f:
                f.write(cfg_code)
            res = infer_linter.analyze_script(cfg_file)
            self.assertEqual(res["role"], "CONFIG")
            self.assertTrue(res["is_clean"], "Config file must be clean")

    def test_l13_health_score_reflects_warning_ratio(self):
        """L13: When only 2 out of 6 scripts are clean (e.g. 4 warnings), health score must NOT be 100%."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            # 2 clean test files with valid dynamic assertions
            for i in range(2):
                fpath = os.path.join(tmp_dir, f"test_clean_{i}.py")
                with open(fpath, "w", encoding="utf-8") as f:
                    f.write("def test_ok():\n    status = 200\n    assert status == 200\n")
            # 4 test files with missing assertions (WARNING)
            for i in range(4):
                fpath = os.path.join(tmp_dir, f"test_warn_{i}.py")
                with open(fpath, "w", encoding="utf-8") as f:
                    f.write("def test_action():\n    client.click('#btn')\n")

            infer_linter.run_infer_linter(tmp_dir)
            report_file = os.path.join(tmp_dir, "reports", "infer_linter_report.json")
            with open(report_file, "r", encoding="utf-8") as rf:
                import json
                summary = json.load(rf)
            score = summary.get("health_score_pct", 0.0)
            self.assertLess(score, 50.0, "Health score must be < 50% when only 2/6 scripts are clean")
            self.assertGreater(score, 0.0, "Health score should be non-zero when some scripts are clean")

    def test_l14_polyglot_hard_delays_detected(self):
        """L14: Detect hard sleep across Playwright (waitForTimeout/wait_for_timeout), Pytest (time.sleep), Cypress (cy.wait), Katalon (WebUI.delay)."""
        cases = [
            ("await page.waitForTimeout(5000);", ".ts", True),
            ("page.wait_for_timeout(4000)", ".py", True),
            ("time.sleep(5)", ".py", True),
            ("time.sleep(3.5)", ".py", True),
            ("cy.wait(5000);", ".js", True),
            ("WebUI.delay(5)", ".groovy", True),
            ("Thread.sleep(3000)", ".java", True),
            # Negative cases: short sleep (< 3s / 3000ms) or Cypress aliased wait
            ("await page.waitForTimeout(500);", ".ts", False),
            ("time.sleep(1)", ".py", False),
            ("cy.wait('@getUsers');", ".js", False),
        ]
        for snippet, ext, should_detect in cases:
            res = self._analyze_code(f"// action\n{snippet}\nassert true", ext)
            delays = [d for d in res["defects"] if d["type"] == "EXCESSIVE_HARD_DELAY"]
            if should_detect:
                self.assertTrue(len(delays) > 0, f"Expected EXCESSIVE_HARD_DELAY for: {snippet}")
                self.assertEqual(delays[0]["severity"], "CRITICAL")
            else:
                self.assertEqual(len(delays), 0, f"Did NOT expect EXCESSIVE_HARD_DELAY for: {snippet}")

    def test_l17_dangling_expect_and_tautology_cases(self):
        """L17: Verify the 3 critical flaw cases:
        1. expect(page) with no matcher is caught as DANGLING_ASSERTION_NO_MATCHER.
        2. assert len(x) >= 0 is caught as TAUTOLOGICAL_ASSERTION.
        3. assert f() == f() is caught as TAUTOLOGICAL_ASSERTION.
        4. sleep < 3000ms is caught as HARD_DELAY_ANTI_PATTERN with WARNING."""
        # 1. expect(page) with no matcher in TS and Python
        res_dangling_ts = self._analyze_code("expect(page);\n", ".ts")
        dangling_ts = [d for d in res_dangling_ts["defects"] if d["type"] == "DANGLING_ASSERTION_NO_MATCHER"]
        self.assertTrue(len(dangling_ts) > 0, "Dangling expect(page) in TS must be caught")
        self.assertEqual(dangling_ts[0]["severity"], "CRITICAL")

        res_dangling_py = self._analyze_code("expect(page)\n", ".py")
        dangling_py = [d for d in res_dangling_py["defects"] if d["type"] == "DANGLING_ASSERTION_NO_MATCHER"]
        self.assertTrue(len(dangling_py) > 0, "Dangling expect(page) in Python must be caught via AST")
        self.assertEqual(dangling_py[0]["severity"], "CRITICAL")

        # 2. assert len(x) >= 0 in Python
        res_len = self._analyze_code("assert len(x) >= 0\n", ".py")
        taut_len = [d for d in res_len["defects"] if d["type"] == "TAUTOLOGICAL_ASSERTION"]
        self.assertTrue(len(taut_len) > 0, "assert len(x) >= 0 must be caught as TAUTOLOGICAL_ASSERTION")

        # 3. assert f() == f() in Python and TS/JS
        res_func_py = self._analyze_code("assert f() == f()\n", ".py")
        taut_func_py = [d for d in res_func_py["defects"] if d["type"] == "TAUTOLOGICAL_ASSERTION"]
        self.assertTrue(len(taut_func_py) > 0, "assert f() == f() must be caught as TAUTOLOGICAL_ASSERTION")

        # 4. Short sleep (< 3000ms) triggers HARD_DELAY_ANTI_PATTERN with WARNING
        res_short = self._analyze_code("time." + "sleep(1)\nassert 1 == 2\n", ".py")
        short_delays = [d for d in res_short["defects"] if d["type"] == "HARD_DELAY_ANTI_PATTERN"]
        self.assertTrue(len(short_delays) > 0, "Sleep < 3000ms must be flagged as HARD_DELAY_ANTI_PATTERN")
        self.assertEqual(short_delays[0]["severity"], "WARNING")

    def test_l15_undistorted_error_messages(self):
        """L15: Defect messages must display raw code with original strings intact, not space-padded."""
        code = """
        import { test, expect } from '@playwright/test';
        test('unawaited', async ({ page }) => {
            expect(page.locator('#submit-button')).toBeVisible();
        });
        """
        res = self._analyze_code(code, ".ts")
        unawaited = [d for d in res["defects"] if d["type"] == "UNAWAITED_ASYNC_ASSERTION"]
        self.assertTrue(len(unawaited) > 0)
        self.assertIn("#submit-button", unawaited[0]["message"], "String literal inside locator must not be blanked out")

    def test_l16_benchmark_role_classification_and_catch_continue(self):
        """L16: Benchmark scripts classified as HELPER; explicit loop continue in catch is not swallowed."""
        # 1. Classification
        self.assertEqual(infer_linter.classify_file_role("benchmarks/qa_eval/build_dataset.py"), "HELPER")
        self.assertEqual(infer_linter.classify_file_role("benchmarks/eval_runner.py"), "HELPER")

        # 2. Loop continue in catch is deliberate flow control, not empty catch
        js_code = """
        for (const cmd of candidates) {
            try {
                exec(cmd);
            } catch {
                continue;
            }
        }
        """
        res = self._analyze_code(js_code, ".js")
        swallowed = [d for d in res["defects"] if d["type"] == "SWALLOWED_EXCEPTION"]
        self.assertEqual(len(swallowed), 0, "Loop continue in catch must not be flagged as swallowed exception")

    def test_l17_unpaired_data_creation_detected(self):
        """L17: Test data creation without paired teardown cleanup must be flagged as ORPHAN_DATA_RISK."""
        unpaired_code = """
        def test_order_creation():
            uid = uniqueCode("ORD_")
            create_customer({"name": "VIP", "id": uid})
            assert uid is not None
        """
        res_bad = self._analyze_code(unpaired_code, ".py")
        orphan_defects = [d for d in res_bad["defects"] if d["type"] == "ORPHAN_DATA_RISK"]
        self.assertTrue(len(orphan_defects) > 0, "Unpaired data creation without teardown must be flagged")

        paired_code = """
        def test_order_creation_clean():
            uid = uniqueCode("ORD_")
            try:
                create_customer({"name": "VIP", "id": uid})
                assert uid is not None
            finally:
                delete_customer(uid)
        """
        res_good = self._analyze_code(paired_code, ".py")
        orphan_good = [d for d in res_good["defects"] if d["type"] == "ORPHAN_DATA_RISK"]
        self.assertEqual(len(orphan_good), 0, "Paired data creation with finally/teardown must not be flagged")

    def test_l18_asyncio_sleep_and_playwright_wait_for_timeout(self):
        """L18 / Boost B6: Catches asyncio.sleep and page.waitForTimeout as static delays."""
        # 1. asyncio.sleep in python test script
        py_code = """
        import asyncio
        async def test_async_flow():
            await asyncio.sleep(5)
            assert True
        """
        res_py = self._analyze_code(py_code, ".py")
        delays_py = [d for d in res_py["defects"] if "DELAY" in d["type"]]
        self.assertTrue(len(delays_py) > 0, "asyncio.sleep must be caught as hard delay")

        # 2. page.waitForTimeout in Playwright TypeScript test script
        ts_code = """
        import { test, expect } from '@playwright/test';
        test('static wait violation', async ({ page }) => {
            await page.waitForTimeout(4000);
            await expect(page.locator('#btn')).toBeVisible();
        });
        """
        res_ts = self._analyze_code(ts_code, ".ts")
        delays_ts = [d for d in res_ts["defects"] if "DELAY" in d["type"]]
        self.assertTrue(len(delays_ts) > 0, "page.waitForTimeout must be caught as hard delay")

    def test_l19_dummy_variable_swallowed_exception(self):
        """L19: Catches dummy variable suppressions like `_ = err`, `_ = e`, `_ = False`, `const _ = err;` as CRITICAL."""
        # 1. Python dummy suppression with except Exception as err: _ = err
        py_code_err = """
        try:
            do_risky_task()
        except Exception as err:
            _ = err
        """
        res_py = self._analyze_code(py_code_err, ".py")
        swallowed = [d for d in res_py["defects"] if d["type"] == "SWALLOWED_EXCEPTION"]
        self.assertTrue(len(swallowed) > 0, "Python `_ = err` must be caught as SWALLOWED_EXCEPTION")
        self.assertEqual(swallowed[0]["severity"], "CRITICAL")

        # 2. Python dummy suppression with except Exception: _ = False
        py_code_false = """
        try:
            do_risky_task()
        except Exception:
            _ = False
        """
        res_py_false = self._analyze_code(py_code_false, ".py")
        swallowed_false = [d for d in res_py_false["defects"] if d["type"] == "SWALLOWED_EXCEPTION"]
        self.assertTrue(len(swallowed_false) > 0, "Python `_ = False` in except must be caught as SWALLOWED_EXCEPTION")

        # 3. TS dummy suppression with const _ = e;
        ts_code = """
        try {
            await page.click('#submit');
        } catch (e) {
            const _ = e;
        }
        """
        res_ts = self._analyze_code(ts_code, ".ts")
        swallowed_ts = [d for d in res_ts["defects"] if d["type"] == "SWALLOWED_EXCEPTION"]
        self.assertTrue(len(swallowed_ts) > 0, "TS `const _ = e;` must be caught as SWALLOWED_EXCEPTION")
        self.assertEqual(swallowed_ts[0]["severity"], "CRITICAL")

        # 4. Legitimate exception handling (logging or re-raise or returning fallback) is NOT flagged
        good_py = """
        try:
            val = parse_json()
        except ValueError:
            return None
        """
        res_good = self._analyze_code(good_py, ".py")
        swallowed_good = [d for d in res_good["defects"] if d["type"] == "SWALLOWED_EXCEPTION"]
        self.assertEqual(len(swallowed_good), 0, "Legitimate return in except block must NOT be flagged")

    def test_strict_mode_rejects_sub_3000ms_static_sleep(self):
        """Verifies that infer_linter with strict=True rejects sub-3000ms sleeps (HARD_DELAY_ANTI_PATTERN)."""
        with tempfile.TemporaryDirectory() as td:
            test_file = os.path.join(td, "test_sleep.py")
            with open(test_file, "w", encoding="utf-8") as f:
                f.write("import time\ndef test_sleep():\n    time.sleep(1)\n    assert True\n")
            exit_code = infer_linter.run_infer_linter(target_dir=td, strict=True)
            self.assertEqual(exit_code, 1, "infer_linter in strict mode must reject static sleeps with exit code 1")

    def test_baseline_line_specific_suppression_prevents_carte_blanche(self):
        """Verifies that baseline suppression is line-specific and does not give whole-file carte blanche."""
        with tempfile.TemporaryDirectory() as td:
            test_file = os.path.join(td, "target.py")
            code = (
                "def func1():\n"
                "    try: pass\n"
                "    except Exception: pass\n"
                "\n"
                "def func2():\n"
                "    try: pass\n"
                "    except Exception:\n"
                "        _ = False\n"
            )
            with open(test_file, "w", encoding="utf-8") as f:
                f.write(code)

            baseline_path = os.path.join(td, "baseline.json")
            with open(baseline_path, "w", encoding="utf-8") as f:
                json.dump({
                    "defects": [
                        {"file": test_file, "type": "SWALLOWED_EXCEPTION", "line": 3}
                    ]
                }, f)

            baseline_set = infer_linter.load_baseline(baseline_path)
            res = infer_linter.analyze_script(test_file, baseline_set=baseline_set)

            active_lines = [d["line"] for d in res["defects"]]
            self.assertNotIn(3, active_lines, "Line 3 must be suppressed by baseline")
            self.assertIn(7, active_lines, "Line 7 must NOT be suppressed by whole-file immunity")

    def test_js_ts_backtick_hash_selector_unawaited_expect_caught(self):
        """Regression (P0-4): JS/TS template literal containing '#id' must not be truncated as a hash comment."""
        code = (
            "import { test, expect } from '@playwright/test';\n"
            "test('checkout submit', async ({ page }) => {\n"
            "    expect(page.locator(`#submit-btn`)).toBeVisible();\n"
            "});\n"
        )
        res = self._analyze_code(code, ".ts")
        unawaited = [d for d in res["defects"] if d["type"] == "UNAWAITED_ASYNC_ASSERTION"]
        self.assertEqual(len(unawaited), 1, f"Expected unawaited assertion on backtick #id selector, got: {res['defects']}")
        self.assertEqual(unawaited[0]["line"], 3)

    def test_js_ts_backtick_hash_selector_dangling_expect_caught(self):
        """Regression (P0-4): Dangling expect(page.locator(`#id`)); must be caught in .ts."""
        code = (
            "import { test, expect } from '@playwright/test';\n"
            "test('dangling backtick', async ({ page }) => {\n"
            "    expect(page.locator(`#submit-btn`));\n"
            "});\n"
        )
        res = self._analyze_code(code, ".ts")
        dangling = [d for d in res["defects"] if d["type"] == "DANGLING_ASSERTION_NO_MATCHER"]
        self.assertEqual(len(dangling), 1, f"Expected DANGLING_ASSERTION_NO_MATCHER, got: {res['defects']}")

    def test_js_ts_backtick_apostrophe_preserves_subsequent_code(self):
        """Regression (P0-4): Apostrophe inside template literal (`User's cart`) must not swallow following lines."""
        code = (
            "import { test, expect } from '@playwright/test';\n"
            "test('apostrophe template', async ({ page }) => {\n"
            "    const label = `User's cart #42`;\n"
            "    expect(page.locator('#checkout-btn')).toBeVisible();\n"
            "});\n"
        )
        clean = infer_linter.strip_comments_and_strings(code, preserve_newlines=True, file_ext=".ts")
        self.assertEqual(len(clean.splitlines()), len(code.splitlines()))
        res = self._analyze_code(code, ".ts")
        unawaited = [d for d in res["defects"] if d["type"] == "UNAWAITED_ASYNC_ASSERTION"]
        self.assertEqual(len(unawaited), 1, f"Expected unawaited assertion after apostrophe template, got: {res['defects']}")
        self.assertEqual(unawaited[0]["line"], 4)

    def test_default_discovery_skips_packaging_scripts_and_artifact_dirs(self):
        """P1-4: Default discovery avoids Hub packaging scripts/ and ignores test-results/playwright-report."""
        with tempfile.TemporaryDirectory() as td:
            # Lowercase packaging scripts/ should not be treated as Katalon Scripts/
            pkg_scripts = os.path.join(td, "scripts")
            os.makedirs(pkg_scripts, exist_ok=True)
            with open(os.path.join(pkg_scripts, "build_dist.py"), "w", encoding="utf-8") as f:
                f.write("print('build')\n")

            hub_core = os.path.join(td, "tools", "core")
            os.makedirs(hub_core, exist_ok=True)
            with open(os.path.join(hub_core, "verify_all.py"), "w", encoding="utf-8") as f:
                f.write("# hub marker\n")

            ex_suite = os.path.join(td, "examples", "crm", "tests")
            os.makedirs(ex_suite, exist_ok=True)
            with open(os.path.join(ex_suite, "auth.spec.ts"), "w", encoding="utf-8") as f:
                f.write("import { test, expect } from '@playwright/test';\ntest('ok', async ({ page }) => { await expect(page).toHaveURL(/dash/); });\n")

            junk_dir = os.path.join(td, "examples", "crm", "test-results")
            os.makedirs(junk_dir, exist_ok=True)
            with open(os.path.join(junk_dir, "bad.spec.ts"), "w", encoding="utf-8") as f:
                f.write("expect(true).toBe(true);\n")

            report_out = os.path.join(td, "lint_out.json")
            rc = infer_linter.run_infer_linter(output_path=report_out, repo_root=td)
            self.assertEqual(rc, 0)
            with open(report_out, "r", encoding="utf-8") as rf:
                data = json.load(rf)
            self.assertEqual(data["total_scripts"], 1)
            self.assertEqual(data["clean_scripts"], 1)
            self.assertEqual(data["critical_defects"], 0)
            self.assertEqual(data["defect_details"], [])

            # Negative: Client repo with lowercase scripts/ + tests/ ignores scripts/ and scans tests/
            client_td = os.path.join(td, "client_repo")
            os.makedirs(os.path.join(client_td, "scripts"), exist_ok=True)
            os.makedirs(os.path.join(client_td, "tests"), exist_ok=True)
            with open(os.path.join(client_td, "scripts", "helper.py"), "w", encoding="utf-8") as f:
                f.write("print('helper')\n")
            with open(os.path.join(client_td, "tests", "test_bad.py"), "w", encoding="utf-8") as f:
                f.write("def test_fail():\n    try:\n        run_step()\n    except Exception:\n        pass\n")
            client_out = os.path.join(td, "client_out.json")
            client_rc = infer_linter.run_infer_linter(output_path=client_out, repo_root=client_td)
            self.assertEqual(client_rc, 1)
            with open(client_out, "r", encoding="utf-8") as cf:
                cdata = json.load(cf)
            self.assertEqual(cdata["total_scripts"], 1)
            self.assertEqual(cdata["critical_defects"], 1)

    def test_v5_cross_file_ts_and_java_pom_assertions_zero_false_positives(self):
        """M3: Cross-file TS & Java POM assertion helpers yield 0 false positives while action-only calls still fail."""
        with tempfile.TemporaryDirectory() as td:
            pages_dir = os.path.join(td, "pages")
            tests_dir = os.path.join(td, "tests")
            os.makedirs(pages_dir, exist_ok=True)
            os.makedirs(tests_dir, exist_ok=True)

            # TS Page Object with non-verify-prefixed assertion method + action-only method
            with open(os.path.join(pages_dir, "CheckoutPage.ts"), "w", encoding="utf-8") as f:
                f.write(
                    "import { expect, Page } from '@playwright/test';\n"
                    "export class CheckoutPage {\n"
                    "  constructor(private page: Page) {}\n"
                    "  async confirmOrderComplete() {\n"
                    "    await expect(this.page.locator('#receipt')).toBeVisible();\n"
                    "  }\n"
                    "  async clickSubmit() {\n"
                    "    await this.page.click('#submit');\n"
                    "  }\n"
                    "}\n"
                )

            # Clean TS spec calling POM assertion helper (non-verify name)
            clean_ts = os.path.join(tests_dir, "checkout_ok.spec.ts")
            with open(clean_ts, "w", encoding="utf-8") as f:
                f.write(
                    "import { test } from '@playwright/test';\n"
                    "import { CheckoutPage } from '../pages/CheckoutPage';\n"
                    "test('order succeeds', async ({ page }) => {\n"
                    "  const checkoutPage = new CheckoutPage(page);\n"
                    "  await checkoutPage.clickSubmit();\n"
                    "  await checkoutPage.confirmOrderComplete();\n"
                    "});\n"
                )

            # Fake-pass TS spec calling ONLY action helper
            fake_ts = os.path.join(tests_dir, "checkout_fake.spec.ts")
            with open(fake_ts, "w", encoding="utf-8") as f:
                f.write(
                    "import { test } from '@playwright/test';\n"
                    "import { CheckoutPage } from '../pages/CheckoutPage';\n"
                    "test('fake pass', async ({ page }) => {\n"
                    "  const checkoutPage = new CheckoutPage(page);\n"
                    "  await checkoutPage.clickSubmit();\n"
                    "});\n"
                )

            # Java Page Object + Test
            with open(os.path.join(pages_dir, "DashboardPage.java"), "w", encoding="utf-8") as f:
                f.write(
                    "import static org.junit.jupiter.api.Assertions.assertTrue;\n"
                    "public class DashboardPage {\n"
                    "  public void ensureHeaderReady() {\n"
                    "    assertTrue(isVisible());\n"
                    "  }\n"
                    "}\n"
                )
            java_test = os.path.join(tests_dir, "DashboardTest.java")
            with open(java_test, "w", encoding="utf-8") as f:
                f.write(
                    "public class DashboardTest {\n"
                    "  @Test public void testDashboard() {\n"
                    "    dashboardPage.open();\n"
                    "    dashboardPage.ensureHeaderReady();\n"
                    "  }\n"
                    "}\n"
                )

            res_clean = infer_linter.analyze_script(clean_ts)
            self.assertTrue(res_clean["is_clean"], f"Expected 0 false positives, got: {res_clean['defects']}")
            self.assertGreaterEqual(res_clean["cross_file_assertions_resolved"], 1)

            res_fake = infer_linter.analyze_script(fake_ts)
            fake_types = [d["type"] for d in res_fake["defects"]]
            self.assertIn("FAKE_PASS_NO_ASSERTION", fake_types)

            res_java = infer_linter.analyze_script(java_test)
            self.assertTrue(res_java["is_clean"], f"Expected Java POM test clean, got: {res_java['defects']}")

    def test_v5_multiline_expect_chains_and_defects(self):
        """M3: Multiline awaited expect chains are clean; multiline unawaited or dangling expects are caught."""
        valid_multiline = (
            "import { test, expect } from '@playwright/test';\n"
            "test('multiline valid', async ({ page }) => {\n"
            "  await page.click('#calc');\n"
            "  await expect(\n"
            "    page.locator('#total')\n"
            "  )\n"
            "    .toHaveText('$42.00');\n"
            "});\n"
        )
        res_ok = self._analyze_code(valid_multiline, ".ts")
        self.assertTrue(res_ok["is_clean"], f"Multiline awaited expect should be clean: {res_ok['defects']}")

        unawaited_multiline = (
            "import { test, expect } from '@playwright/test';\n"
            "test('multiline unawaited', async ({ page }) => {\n"
            "  expect(\n"
            "    page.locator('#banner')\n"
            "  ).toBeVisible();\n"
            "});\n"
        )
        res_unawaited = self._analyze_code(unawaited_multiline, ".ts")
        self.assertIn("UNAWAITED_ASYNC_ASSERTION", [d["type"] for d in res_unawaited["defects"]])

        dangling_multiline = (
            "import { test, expect } from '@playwright/test';\n"
            "test('multiline dangling', async ({ page }) => {\n"
            "  expect(\n"
            "    page.locator('#banner')\n"
            "  );\n"
            "});\n"
        )
        res_dangling = self._analyze_code(dangling_multiline, ".ts")
        self.assertIn("DANGLING_ASSERTION_NO_MATCHER", [d["type"] for d in res_dangling["defects"]])

    def test_infer_linter_zero_scripts_guard(self):
        """Validates that infer_linter handles an empty directory without ZeroDivisionError."""
        with tempfile.TemporaryDirectory() as empty_dir:
            ret = infer_linter.run_infer_linter(target_dir=empty_dir)
            self.assertEqual(ret, 2, "An empty scan cannot certify a clean suite")
            with open(os.path.join(empty_dir, "reports", "infer_linter_report.json"), encoding="utf-8") as report:
                self.assertEqual(json.load(report)["error"], "NO_ELIGIBLE_FILES")

    def test_infer_linter_no_false_positive_on_check_words(self):
        """ASSERTION_PATTERN must have \\b and not match checkbox or checkout."""
        from infer_linter import ASSERTION_PATTERN
        self.assertFalse(bool(ASSERTION_PATTERN.search("WebUI.click(findTestObject('input_checkbox'))")))
        self.assertFalse(bool(ASSERTION_PATTERN.search("checkout()")))
        self.assertFalse(bool(ASSERTION_PATTERN.search("checkAvailability()")))
        self.assertFalse(bool(ASSERTION_PATTERN.search("checkbox.click()")))

        self.assertTrue(bool(ASSERTION_PATTERN.search("assertTrue(isValid)")))
        self.assertTrue(bool(ASSERTION_PATTERN.search("assert expected == actual")))
        self.assertTrue(bool(ASSERTION_PATTERN.search("verifyElementPresent(findTestObject('btn'))")))
        self.assertTrue(bool(ASSERTION_PATTERN.search("waitForToast('Success')")))
        self.assertTrue(bool(ASSERTION_PATTERN.search("checkStatus(200)")))
        self.assertTrue(bool(ASSERTION_PATTERN.search("expect(page).toHaveTitle('Dashboard')")))


if __name__ == "__main__":
    unittest.main()


def test_client_lint_positive_negative_boundary_cli(tmp_path, monkeypatch):
    """Compare default and explicit scans, including empty and multi-suite clients."""
    from pathlib import Path

    client = tmp_path / "client"
    client.mkdir()
    monkeypatch.chdir(client)
    package = tmp_path / "installation"
    package.mkdir()
    monkeypatch.setattr(infer_linter, "REPO_ROOT", str(package))
    monkeypatch.setattr(infer_linter, "OUTPUT_JSON", str(package / "reports" / "infer.json"))

    def lint(*options):
        monkeypatch.setattr(sys, "argv", ["lint", *options])
        return infer_linter.main()

    report = client / "reports" / "infer_linter_report.json"
    assert lint() == 2
    assert report.is_file()
    assert json.loads(report.read_text())["error"] == "NO_ELIGIBLE_FILES"
    assert json.loads(report.read_text())["total_scripts"] == 0
    suite = client / "tests"
    suite.mkdir()
    (suite / "test_total.py").write_text("def test_total():\n    assert True\n")
    assert lint("--html") == 1
    default = json.loads(report.read_text())
    assert default["critical_defects"] > 0
    assert Path(default["all_defects"][0]["file"]) == Path("tests/test_total.py")
    assert (client / "reports" / "synapse_health_scorecard.html").is_file()
    assert lint("tests/test_total.py") == 1
    assert json.loads(report.read_text())["all_defects"] == default["all_defects"]
    (client / "e2e").mkdir()
    (client / "e2e" / "test_clean.py").write_text("def test_clean():\n    assert sum([2, 3]) == 5\n")
    assert lint("--fix") == 1
    assert json.loads(report.read_text())["total_scripts"] == 2
    assert list(package.iterdir()) == []


def test_cli_explicit_nested_source_respects_project_boundary(tmp_path, monkeypatch):
    """Reports for arbitrary nested sources belong to their project, even from a sibling cwd."""
    from pathlib import Path
    from subprocess import run

    script = Path(REPO_ROOT, "tools", "lint", "infer_linter.py")
    project = tmp_path / "service"
    directory = project / "feature" / "checks"
    directory.mkdir(parents=True)
    case = directory / "test_invoice.py"
    case.write_text("def test_invoice():\n    assert True\n")
    report = project / "reports" / "infer_linter_report.json"
    for cwd in (project, tmp_path):
        if cwd == tmp_path:
            (project / "synapse.config.json").write_text("{}")
        result = run([sys.executable, str(script), str(case)], cwd=cwd, capture_output=True, encoding="utf-8",
                     env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        assert result.returncode == 1, result.stdout
        assert report.is_file()
        assert Path(json.loads(report.read_text())["all_defects"][0]["file"]) == case.relative_to(project)
        report.unlink()
        with monkeypatch.context() as context:
            context.chdir(cwd)
            context.setattr(sys, "argv", ["lint", str(case)])
            assert infer_linter.main() == 1
            assert report.is_file()
            assert Path(json.loads(report.read_text())["all_defects"][0]["file"]) == case.relative_to(project)
        report.unlink()


def test_incompatible_constant_does_not_interrupt_ast_assertion_scan(tmp_path):
    source = tmp_path / "test_comparison.py"
    source.write_text('def test_comparison(values):\n    assert len(values) > "0"\n    assert values == values\n')
    report = infer_linter.analyze_script(str(source))
    assert [
        finding["line"] for finding in report["defects"]
        if finding["type"] == "TAUTOLOGICAL_ASSERTION"
    ] == [3]


def test_ast_assertion_reasons_preserve_length_boundaries(tmp_path):
    source = tmp_path / "test_thresholds.py"
    source.write_text("""def test_thresholds(values, measure, limit):
    assert (True)
    assert (False)
    assert (len(values) >= 0)
    assert (len(values) > -1)
    assert (len(values) > -0.25)
    assert (len(values) > -0)
    assert (len(values) >= 1)
    assert (len(values) > -limit)
    assert (measure(values) >= 0)
    assert (0 <= len(values) <= limit)
    assert (values)
""")
    report = infer_linter.analyze_script(str(source))
    ast_findings = [item for item in report["defects"] if "via AST" in item["message"]]
    assert [item["line"] for item in ast_findings] == [2, 4, 5, 6]
    assert all("len() is non-negative" in item["message"] for item in ast_findings[1:])
    assert any(item["line"] == 2 and item["type"] == "TAUTOLOGICAL_ASSERTION" for item in report["defects"])
    assert not any(item["line"] == 3 and item["type"] == "TAUTOLOGICAL_ASSERTION" for item in report["defects"])


def test_scan_project_root_stops_before_home_and_temp_markers(tmp_path, monkeypatch):
    """Home and system temp directory markers must not hijack project root discovery."""
    fake_home = tmp_path / "home"
    fake_temp = fake_home / "AppData" / "Temp"
    workspace = fake_home / "workspace" / "app"
    scratch = fake_temp / "run1"
    other_cwd = tmp_path / "other"
    for folder in (fake_home, fake_temp, workspace, scratch, other_cwd):
        folder.mkdir(parents=True)
    (fake_home / ".synapse.json").write_text("{}")

    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("USERPROFILE", str(fake_home))
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(fake_temp))
    monkeypatch.chdir(other_cwd)

    assert infer_linter._scan_project_root(str(workspace), None) == str(workspace.resolve())
    assert infer_linter._scan_project_root(str(scratch), None) == str(scratch.resolve())

def test_cli_windows_paths_use_portable_report_order(tmp_path, capsys):
    for folder in ("billing2", "billing"):
        script = tmp_path / (folder + r"\order.spec.ts")
        script.parent.mkdir(exist_ok=True)
        script.write_text("test('one', () => { page.click(); });\n", encoding="utf-8")
    assert infer_linter.run_infer_linter(str(tmp_path), repo_root=str(tmp_path), output_format="json") == 0
    report = json.loads(capsys.readouterr().out)
    assert [row["file"] for row in report["all_defects"]] == ["billing/order.spec.ts", "billing2/order.spec.ts"]


def test_positive_scoped_wrapper_negative_sibling_and_cli(tmp_path, capsys):
    for folder in ("billing", "billing2"):
        suite = tmp_path / folder
        suite.mkdir()
        (suite / "order.spec.ts").write_text("test('one', () => { page.click(); invoice.receiptOk() });\n"
                                             "test('two', () => { page.click(); const verifyInvoice = 123 });")
    (tmp_path / "synapse.config.json").write_text(json.dumps({"infer_linter": {"overrides": [
        {"directory": "billing", "custom_assertion_patterns": ["invoice.receipt*"]}]}}))
    assert infer_linter.run_infer_linter(str(tmp_path), output_format="json") == 0
    data = json.loads(capsys.readouterr().out)
    assert [(d["file"], d["line"]) for d in data["all_defects"]] == [
        ("billing/order.spec.ts", 2), ("billing2/order.spec.ts", 1), ("billing2/order.spec.ts", 2)]


@pytest.mark.parametrize("delay", ["time.sleep", "asyncio.sleep"])
def test_boundary_helper_lag_and_test_delays(tmp_path, capsys, delay):
    helpers = tmp_path / "helpers"
    helpers.mkdir()
    (helpers / "server.py").write_text(f"def latency():\n    {delay}(3)\ntry:\n    work()\nexcept Exception:\n    pass")
    (tmp_path / "test_flow.py").write_text(f"def test_flow():\n    {delay}(3)\n    assert result")
    (tmp_path / "synapse.config.json").write_text(json.dumps({"infer_linter": {
        "ignore_rules": {"helpers": ["EXCESSIVE_HARD_DELAY"]}}}))
    assert infer_linter.run_infer_linter(str(tmp_path), output_format="json") == 1
    rows = json.loads(capsys.readouterr().out)["all_defects"]
    assert [(d["type"], d["severity"]) for d in rows] == [
        ("SWALLOWED_EXCEPTION", "CRITICAL"), ("EXCESSIVE_HARD_DELAY", "CRITICAL")]


def test_mock_server_only_and_action_wrapper():
    scan = infer_linter.analyze_script
    handler = "server.use(http.get('/x', async () => { await page.waitForTimeout(5000); }));"
    assert scan("helpers/mock-server.ts", source_content=handler)["is_clean"]
    assert not scan("helpers/mock-server.ts", source_content="page.waitForTimeout(5000)")["is_clean"]
    source = "function verifyInvoice() { page.click() }\ntest('x', () => { page.click(); verifyInvoice() })"
    assert "FAKE_PASS_NO_ASSERTION" in {d["type"] for d in scan("helpers/retry.spec.ts", source_content=source)["defects"]}


def test_utility_test_prefix_requires_pytest_collection_context():
    code = "def test_memory_main():\n    run_cli()\n"
    assert infer_linter.classify_file_role("tools/core/qa_memory_os.py", code) == "HELPER"
    assert infer_linter.classify_file_role("tools/lint/parser.py", "def test_spans(text): return parse(text)") == "HELPER"
    assert infer_linter.classify_file_role("helpers/test_memory.py", code) == "TEST_SCRIPT"
    assert infer_linter.classify_file_role("support/re.py", "regex.test(input)") == "HELPER"


def test_python_local_action_never_counts_as_verification():
    source = "def verifyTotal():\n    client.post('order')\n\ndef test_save():\n    verifyTotal()\n"
    rows = infer_linter.analyze_script("test_order.py", source_content=source)["defects"]
    assert any(d["line"] == 4 and d["type"] == "NO_ASSERTION_IN_TEST" for d in rows)


def test_classify_test_and_helper_boundaries():
    role = infer_linter.classify_file_role
    assert role("helpers/test_invoice.py") == "TEST_SCRIPT"
    assert role("helpers/test_invoice.ts") == "HELPER"
    assert role("helpers/invoice_test.py") == "TEST_SCRIPT"
    assert role("mocks/router.ts") == "HELPER"
    assert role("tests/mock-server.ts") == "HELPER"
    assert role("mocks/router.ts", "it('demo', run)") == "TEST_SCRIPT"
    assert role("helpers/router.py", "it('demo', run)") == "HELPER"
    assert role("helpers/parser.cs") == "HELPER"
    scan = infer_linter.analyze_script
    assert scan("tests/Server.cs", source_content="class Server {}")["role"] == "HELPER"
    assert scan("tests/OrderTests.cs", source_content="class OrderTests {}")["role"] == "TEST_SCRIPT"
    unawaited = "[Test] public async Task A() {\n  Expect(Page).ToBeVisibleAsync();\n}"
    rows = scan("tests/OrderTests.cs", source_content=unawaited)["defects"]
    assert [row["line"] for row in rows if row["type"] == "UNAWAITED_ASYNC_ASSERTION"] == [2]


def test_positive_lint_slice_function_boundaries():
    import ast
    from pathlib import Path

    source = Path(__file__).resolve().parents[2] / "tools/lint/infer_linter.py"
    tree = ast.parse(source.read_text("utf8"))
    spans = {n.name: n.end_lineno - n.lineno + 1 for n in tree.body if isinstance(n, ast.FunctionDef)}
    for name in ["analyze_script","run_infer_linter"]:
        assert spans[name] <= 100, (name, spans[name])


@pytest.mark.parametrize("text,expected", [
    ("def test_ok():\n    assert len([2]) == 1\n", []),
    ("", [("EMPTY_TEST_SCRIPT", "CRITICAL", 1)]),
    ("def test_(:\n", [("NO_ASSERTION_IN_TEST", "WARNING", 1)]),
    ("def test_bad():\n    assert True\n",
     [("TAUTOLOGICAL_ASSERTION", "CRITICAL", 2), ("NO_ASSERTION_IN_TEST", "WARNING", 1)]),
])
def test_lint_slice_negative_boundary_editor(text, expected, tmp_path):
    path = str(tmp_path / "test_unit.py")
    result = infer_linter.analyze_script(path, source_content=text, assertion_map={})
    assert [(d["type"], d["severity"], d["line"]) for d in result["defects"]] == expected
    editor = infer_linter.analyze_editor_document(path, text, {})
    assert [(d["line"], d["code"]) for d in editor] == (
        sorted((line - 1, rule) for rule, _, line in expected) if text else [])
    if expected:
        filtered = infer_linter.analyze_script(path, source_content=text, assertion_map={},
                                               disabled_rules={expected[0][0]})
        assert [d["type"] for d in filtered["defects"]] == [row[0] for row in expected[1:]]


def test_lint_slice_cli_resilience(tmp_path):
    directory = tmp_path / "tests"
    directory.mkdir()
    out = tmp_path / "out.json"

    def scan():
        status = infer_linter.run_infer_linter(str(directory), str(out), output_format="json",
                                               repo_root=str(tmp_path), use_cache=False)
        return status, json.loads(out.read_text("utf8"))

    assert scan()[0] == 2
    script = directory / "test_unit.py"
    script.write_text("def test_bad():\n    assert True\n", encoding="utf8")
    rc, data = scan()
    assert rc == 1 and data["critical_defects"] == data["warnings"] == 1
    assert data["health_score_pct"] == 0.0
    script.write_text("def test_valid():\n    assert len([2]) == 1\n", encoding="utf8")
    rc, data = scan()
    assert rc == 0 and data["clean_scripts"] == 1 and data["health_score_pct"] == 100.0


def test_lint_slice_stable_defaults_and_common_rules(tmp_path):
    import inspect
    args = inspect.signature(infer_linter.run_infer_linter).parameters
    for key in ("strict", "fix", "dry_run", "changed_only"):
        assert args[key].default is False
    assert args["use_cache"].default is True
    src = "try:\n    run()\nexcept Exception:\n    pass\n"
    report = infer_linter.analyze_script(str(tmp_path / "test_item.py"), assertion_map={}, source_content=src)
    assert report["defects"][0]["type"] == "SWALLOWED_EXCEPTION"
    assert report["cross_file_assertions_resolved"] == 0


@pytest.mark.parametrize("fmt", ["json", "junit", "sarif", "html", "text"])
def test_lint_slice_serializers(tmp_path, fmt, monkeypatch):
    from unittest.mock import Mock
    from xml.etree import ElementTree
    render = Mock()
    monkeypatch.setattr(infer_linter, "generate_html_scorecard", render)
    path = tmp_path / "test_example.py"
    path.write_text("def test_ok():\n    assert len([2]) == 1\n", encoding="utf8")
    dest = tmp_path / "reports" / fmt / "out"
    for _ in range(2):
        rc = infer_linter.run_infer_linter(str(path), str(dest), output_format=fmt,
                                          repo_root=str(tmp_path), use_cache=False)
        assert rc == 0
        if fmt == "html":
            assert render.call_args.args[1] == str(dest)
            continue
        render.assert_not_called()
        raw = dest.read_text("utf8")
        if fmt == "sarif":
            assert json.loads(raw)["version"] == "2.1.0"
        elif fmt == "junit":
            assert ElementTree.fromstring(raw).tag in {"testsuites", "testsuite"}
        else:
            assert json.loads(raw)["clean_scripts"] == 1


def test_lint_slice_positive_negative_boundary_cli_binding_scope(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    index = SimpleNamespace(assertion_methods={"readyState"}, qualified_class_methods={"ReadyPage": {"readyState"}},
                            fixture_class_bindings={"fixture": "Alias"}, barrel_aliases={"Alias": "ReadyPage"})
    extract = Mock(wraps=infer_linter._extract_receiver_class_bindings)
    monkeypatch.setattr(infer_linter, "_extract_receiver_class_bindings", extract)
    path = str(tmp_path / "sample.spec.ts")
    body = "\n".join(f"test('case {i}', async () => {{ await view.readyState(); }});" for i in range(5))
    source = "const view = new ReadyPage();\n" + body
    good = infer_linter.analyze_script(path, source_content=source, assertion_map=index)
    assert not any(d["type"] == "NO_ASSERTION_IN_TEST" for d in good["defects"])
    assert good["cross_file_assertions_resolved"] == 5
    assert extract.call_count == 1
    assert extract.call_args.kwargs == {"fixture_bindings": index.fixture_class_bindings,
                                        "barrel_aliases": index.barrel_aliases}
    bad = infer_linter.analyze_script(path, source_content=source.replace("ReadyPage", "OtherPage"), assertion_map=index)
    assert bad["cross_file_assertions_resolved"] == 0
    assert sum(d["type"] == "NO_ASSERTION_IN_TEST" for d in bad["defects"]) == 5
    assert extract.call_count == 2
    extract.reset_mock()
    assert infer_linter._match_cross_file_assertions("fixture.readyState()", index) == 1
    assert infer_linter._match_cross_file_assertions("view.readyState()", index, "const view = new OtherPage();") == 0
    assert extract.call_count == 2
    extract.reset_mock()
    assert infer_linter._match_cross_file_assertions("", index) == 0
    assert infer_linter._match_cross_file_assertions("view.unrelated()", index) == 0
    assert infer_linter._match_cross_file_assertions("this.readyState()", index) == 1
    extract.assert_not_called()


def test_pytest_exception_and_warning_assertions_not_flagged(tmp_path):
    """Positive: pytest.raises/warns/deprecated_call count as real assertions."""
    src = (
        "import pytest\n\n"
        "def test_invalid_input_raises():\n"
        "    with pytest.raises(ValueError, match='bad'):\n"
        "        int('bad')\n\n"
        "def test_emits_warning():\n"
        "    with pytest.warns(UserWarning):\n"
        "        pass\n"
    )
    res = infer_linter.analyze_script(str(tmp_path / "test_exc.py"), source_content=src, repo_root=str(tmp_path))
    assert [d for d in res["defects"] if d["type"] in ("NO_ASSERTION_IN_TEST", "FAKE_PASS_NO_ASSERTION")] == []


def test_optional_import_guard_benign_vs_real_swallowed_exception(tmp_path):
    """Positive optional-import guards pass; negative bare/Exception/mixed bodies still fail."""
    benign = (
        "try:\n"
        "    import optional_pkg\n"
        "except ImportError:\n"
        "    pass\n\n"
        "try:\n"
        "    from optional_pkg import helper\n"
        "except (ImportError, ModuleNotFoundError) as exc:\n"
        "    pass\n\n"
        "def test_ok():\n"
        "    assert 1 == 1\n"
    )
    res_ok = infer_linter.analyze_script(str(tmp_path / "test_opt.py"), source_content=benign, repo_root=str(tmp_path))
    assert [d for d in res_ok["defects"] if d["type"] == "SWALLOWED_EXCEPTION"] == []

    bad_cases = [
        "try:\n    import optional_pkg\nexcept Exception:\n    pass\n",
        "try:\n    import optional_pkg\nexcept:\n    pass\n",
        "try:\n    import optional_pkg\n    run_side_effect()\nexcept ImportError:\n    pass\n",
        "try:\n    import optional_pkg; run_side_effect()\nexcept ImportError:\n    pass\n",
        "try:\n    from optional_pkg import helper; run_side_effect()\nexcept ImportError:\n    pass\n",
    ]
    for idx, src in enumerate(bad_cases):
        res_bad = infer_linter.analyze_script(str(tmp_path / f"test_bad_{idx}.py"), source_content=src, repo_root=str(tmp_path))
        swallowed = [d for d in res_bad["defects"] if d["type"] == "SWALLOWED_EXCEPTION"]
        assert len(swallowed) == 1 and swallowed[0]["severity"] == "CRITICAL", f"Case {idx} must fail: {src}"


def test_display_path_avoids_parent_escape_and_resolves_symlinks(tmp_path):
    """Boundary: out-of-root target never emits '../' escape prefix; symlinked root stays relative."""
    target_dir = tmp_path / "target"
    other_dir = tmp_path / "other"
    target_dir.mkdir()
    other_dir.mkdir()
    test_file = target_dir / "test_sample.py"
    test_file.write_text("def test_ok():\n    assert 1 == 1\n", encoding="utf-8")

    res_out = infer_linter.analyze_script(str(test_file), repo_root=str(other_dir))
    assert not res_out["file"].startswith("../"), f"Unexpected parent escape path: {res_out['file']}"
    assert res_out["file"].endswith("target/test_sample.py")

    link_dir = tmp_path / "link_target"
    link_dir.symlink_to(target_dir)
    res_sym = infer_linter.analyze_script(str(test_file), repo_root=str(link_dir))
    assert res_sym["file"] == "test_sample.py"
