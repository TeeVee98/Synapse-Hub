#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

# -*- coding: utf-8 -*-
"""
tests/contrib/test_ecosystem_integrations.py — Unit Tests for 20-Repo Ecosystem Integrations
Verifies all newly adopted tools, sentinels, and standards from Part 1 & Part 2 evaluations.
100% UTF-8 No BOM.
"""

import unittest
import os
import sys
import json
from tests.helpers.cli_harness import run_cli_inprocess

# Ensure tools directory is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "tools")))

from tools.core.circuit_breaker import RunawaySentinel
from pairwise_generator import generate_pairwise, generate_all_pairs
from mechanical_ui_gate import MechanicalUIGate
from tools.contrib.diagram_architect import generate_fsm_diagram, generate_clean_pom_diagram
from distill_log import shrink_tokens
from tools.contrib.interview_story import PocockGriller

class TestEcosystemIntegrations(unittest.TestCase):

    def test_runaway_stopper_clean(self):
        sentinel = RunawaySentinel({"max_turns": 10, "max_tokens": 50000})
        turns = [
            {"turn_index": i, "tokens_est": 1000, "command": f"cmd_{i}"}
            for i in range(5)
        ]
        res = sentinel.evaluate_transcript(turns)
        self.assertEqual(res["verdict"], "OK")
        self.assertFalse(res["is_runaway"])

    def test_runaway_stopper_turn_limit(self):
        sentinel = RunawaySentinel({"max_turns": 5, "max_tokens": 50000})
        turns = [
            {"turn_index": i, "tokens_est": 100, "command": f"cmd_{i}"}
            for i in range(6)
        ]
        res = sentinel.evaluate_transcript(turns)
        self.assertEqual(res["verdict"], "STOP")
        self.assertTrue(res["is_runaway"])

    def test_runaway_stopper_repeated_loop(self):
        sentinel = RunawaySentinel({"max_repeated_calls": 3})
        turns = [
            {"turn_index": 0, "command": "run pytest"},
            {"turn_index": 1, "command": "run pytest"},
            {"turn_index": 2, "command": "run pytest"},
        ]
        res = sentinel.evaluate_transcript(turns)
        self.assertEqual(res["verdict"], "STOP")
        self.assertTrue(any(f["type"] == "TOOL_LOOP_DETECTED" for f in res["flags"]))

    def test_pairwise_generator_coverage(self):
        params = {
            "browser": ["chromium", "firefox", "webkit"],
            "role": ["admin", "editor"],
            "resolution": ["1080p", "720p"]
        }
        all_pairs = generate_all_pairs(params)
        self.assertEqual(len(all_pairs), (3*2) + (3*2) + (2*2)) # 6 + 6 + 4 = 16 pairs
        cases = generate_pairwise(params)
        # Total combinations: 3 * 2 * 2 = 12. Pairwise should be <= 8.
        self.assertLessEqual(len(cases), 8)

        # Verify all 2-way pairs are covered by the generated test cases
        covered = set()
        param_keys = sorted(params.keys())
        for c in cases:
            for i in range(len(param_keys)):
                for j in range(i + 1, len(param_keys)):
                    k1, k2 = param_keys[i], param_keys[j]
                    pair = ((k1, c[k1]), (k2, c[k2]))
                    covered.add(pair)
        self.assertEqual(len(covered), len(all_pairs))

    def test_mechanical_ui_gate_clean_html(self):
        gate = MechanicalUIGate()
        html = """<!DOCTYPE html>
<html>
<head>
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Test Page</title>
</head>
<body>
  <h1>Title</h1>
  <button aria-label="Submit Form">Click me</button>
</body>
</html>"""
        res = gate.audit_html_content(html)
        self.assertTrue(res["passed"])
        self.assertEqual(res["fail_count"], 0)

    def test_mechanical_ui_gate_catches_empty_button_and_missing_viewport(self):
        gate = MechanicalUIGate()
        html = """<!DOCTYPE html>
<html>
<head><title>No Viewport</title></head>
<body>
  <button></button>
  <!-- TODO: add content -->
</body>
</html>"""
        res = gate.audit_html_content(html)
        self.assertFalse(res["passed"])
        fail_ids = [f["id"] for f in res["findings"] if f["severity"] == "FAIL"]
        self.assertIn("empty-button", fail_ids)
        self.assertIn("ai-placeholder-comment", fail_ids)

    def test_diagram_architect_fsm_and_clean_pom(self):
        fsm_svg = generate_fsm_diagram()
        self.assertIn("SYNAPSE HUB — 5-STAGE AUTONOMOUS FSM ENGINE", fsm_svg)
        self.assertIn("STAGE 1: DISCOVERY", fsm_svg)

        pom_svg = generate_clean_pom_diagram()
        self.assertIn("CLEAN POM / FLAT ARCHITECTURE INVARIANT", pom_svg)
        self.assertIn("ZERO Raw XPaths / CSS", pom_svg)

    def test_distill_log_shrink_tokens(self):
        raw_log = """
        at Script1.groovy:25
        at Script1.groovy:25
        at Script1.groovy:25
        FAILED: Assertion failed
        """
        shrunk = shrink_tokens(raw_log)
        self.assertIn("at Script1.groovy:25", shrunk)
        self.assertIn("FAILED: Assertion failed", shrunk)
        # Deduplication should ensure it only appears once
        self.assertEqual(shrunk.count("at Script1.groovy:25"), 1)

    def test_runaway_stopper_token_limit_without_turns(self):
        sentinel = RunawaySentinel({"max_tokens": 100000})
        turns = [{"turn_index": 0, "tokens_est": 120000}]
        res = sentinel.evaluate_transcript(turns)
        self.assertEqual(res["verdict"], "STOP")
        self.assertTrue(res["is_runaway"])
        self.assertTrue(any(f["type"] == "TOKEN_BUDGET_EXCEEDED" for f in res["flags"]))

    def test_pairwise_generator_empty_params(self):
        self.assertEqual(generate_pairwise({}), [])
        self.assertEqual(generate_pairwise({"a": []}), [])
        self.assertEqual(generate_pairwise({"a": [1], "b": []}), [])

    def test_mechanical_ui_gate_contrast_audit(self):
        gate = MechanicalUIGate(min_contrast=4.5)
        bad_html = '<span style="color: #999999; background-color: #ffffff;">low contrast</span>'
        res_bad = gate.audit_html_content(bad_html)
        self.assertFalse(res_bad["passed"])
        self.assertIn("low-contrast-text", [f["id"] for f in res_bad["findings"]])

        good_html = '<span style="color: #000000; background-color: #ffffff;">high contrast</span>'
        res_good = gate.audit_html_content(good_html)
        self.assertTrue(res_good["passed"])

    def test_interview_story_grill_me_mode(self):
        griller = PocockGriller()
        q_normal = griller.generate_frontier_questions("Story", grill_me=False)
        q_grill = griller.generate_frontier_questions("Story", grill_me=True)
        self.assertGreater(len(q_grill), len(q_normal))
        self.assertTrue(any("Concurrency" in q["question"] for q in q_grill))
        self.assertTrue(any("Fuzzing" in q["question"] for q in q_grill))

    def test_skills_lock_file_validity(self):
        self.assertTrue(os.path.exists("skills-lock.json"))
        with open("skills-lock.json", "r", encoding="utf-8") as f:
            lock = json.load(f)
        self.assertEqual(lock["version"], 3)
        with open("skills_index.json", encoding="utf-8") as f:
            indexed_skills = json.load(f)["skills"]
        self.assertCountEqual(lock["skills"], [skill["id"] for skill in indexed_skills])
        self.assertIn("clean-pom-crafter", lock["skills"])
        self.assertIn("playwright-live-interaction", lock["skills"])
        self.assertIn("verification-before-completion", lock["skills"])
        self.assertIn("systematic-debugging", lock["skills"])

    def test_positive_mechanical_ui_gate_critique_warns_and_preserves_pass(self):
        gate = MechanicalUIGate()
        html = """<!DOCTYPE html>
<html>
<head>
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <style>
    @keyframes pulse { from { opacity: 0.5; } to { opacity: 1; } }
    .card { transition: all 0.3s ease; animation: pulse 2s infinite; font-size: 10px; }
    .a { font-family: "Playfair Display", serif; }
    .b { font-family: "Montserrat", sans-serif; }
    .c { font-family: "Fira Code", monospace; }
    .d { font-family: "Merriweather", serif; }
  </style>
</head>
<body><h1>Dashboard</h1><p class="card">Metric</p></body>
</html>"""
        res = gate.audit_html_content(html)
        self.assertTrue(res["passed"])
        self.assertEqual(res["fail_count"], 0)
        warn_ids = {f["id"] for f in res["findings"] if f["severity"] == "WARN"}
        self.assertIn("transition-all-antipattern", warn_ids)
        self.assertIn("missing-reduced-motion", warn_ids)
        self.assertIn("excessive-font-families", warn_ids)
        self.assertIn("tiny-font-size", warn_ids)
        by_id = {f["id"]: f for f in res["findings"]}
        self.assertIn("fira code", by_id["excessive-font-families"]["snippet"])
        self.assertNotIn("font-family", by_id["excessive-font-families"]["snippet"])
        self.assertTrue(by_id["tiny-font-size"]["snippet"].lower().startswith("font-size"))

        from dataclasses import FrozenInstanceError
        from tools.design.mechanical_ui_gate import UiCritiqueFindingDTO
        dto = UiCritiqueFindingDTO("tiny-font-size", "WARN", "msg", "font-size: 10px")
        with self.assertRaises(FrozenInstanceError):
            dto.severity = "FAIL"  # type: ignore[misc]

    def test_negative_mechanical_ui_gate_clean_css_and_reduced_motion_zero_warns(self):
        gate = MechanicalUIGate()
        html = """<!DOCTYPE html>
<html>
<head>
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <style>
    @keyframes fadeIn { from { opacity: 0; } to { opacity: 1; } }
    @media (prefers-reduced-motion: reduce) { .card { animation: none; } }
    .card { transition: opacity 0.2s ease, transform 0.2s ease; animation: fadeIn 0.3s; font-size: 14px; font-family: "Inter", sans-serif; }
    .g1 { font-family: sans-serif; }
    .g2 { font-family: serif; }
    .g3 { font-family: monospace; }
    .g4 { font-family: system-ui; }
    code { font-family: "JetBrains Mono", monospace; }
  </style>
</head>
<body><h1>Clean</h1><p class="card">Readable</p></body>
</html>"""
        res = gate.audit_html_content(html)
        self.assertTrue(res["passed"])
        self.assertEqual(res["fail_count"], 0)
        self.assertEqual(res["warn_count"], 0)

    def test_boundary_mechanical_ui_gate_font_size_and_family_thresholds(self):
        gate = MechanicalUIGate()
        tiny = '<p style="font-size: 11px;">Small</p>'
        res_tiny = gate.audit_html_content(tiny)
        self.assertTrue(res_tiny["passed"])
        self.assertIn("tiny-font-size", [f["id"] for f in res_tiny["findings"]])

        ok_size = '<p style="font-size: 13px;">Readable</p>'
        res_ok = gate.audit_html_content(ok_size)
        self.assertTrue(res_ok["passed"])
        self.assertNotIn("tiny-font-size", [f["id"] for f in res_ok["findings"]])

        three_fonts = """<style>
            .a { font-family: "Inter", sans-serif; }
            .b { font-family: "Lora", serif; }
            .c { font-family: "JetBrains Mono", monospace; }
        </style><p>Three families ok</p>"""
        self.assertNotIn("excessive-font-families", [f["id"] for f in gate.audit_html_content(three_fonts)["findings"]])

        empty_res = gate.audit_html_content("")
        self.assertTrue(empty_res["passed"])
        self.assertEqual(empty_res["warn_count"], 0)

    def test_cli_json_mechanical_ui_gate_critique_warnings(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as fh:
            fh.write('<meta name="viewport" content="width=device-width"><p style="transition: all 0.2s; font-size: 11px;">Hi</p>')
            tmp_html = fh.name
        try:
            script = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "tools", "design", "mechanical_ui_gate.py"))
            proc = run_cli_inprocess([sys.executable, script, tmp_html, "--json"], capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["overall_passed"])
            self.assertGreaterEqual(payload["total_warns"], 2)
            ids = {f["id"] for f in payload["results"][0]["findings"]}
            self.assertIn("transition-all-antipattern", ids)
            self.assertIn("tiny-font-size", ids)
        finally:
            if os.path.exists(tmp_html):
                os.remove(tmp_html)


if __name__ == "__main__":
    unittest.main()
