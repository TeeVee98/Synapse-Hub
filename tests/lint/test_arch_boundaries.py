#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-Scenario TDD Suite for M4: Structural Architecture Layer Boundary Enforcer."""

from contextlib import redirect_stdout
from dataclasses import FrozenInstanceError
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import tools.lint.arch_boundary_guard as abg
from tools.lint.arch_boundary_guard import (
    AcyclicGraphAuditDTO,
    ArchBoundaryViolationDTO,
    audit_import_cycles,
    audit_layer_boundaries,
)
from tools.lint.invariant_checker import evaluate_invariants


class TestArchBoundaries(unittest.TestCase):
    def test_arch_boundaries_positive(self):
        """Positive: live tools/ directory and clean layered temp repo produce zero violations."""
        live_violations = audit_layer_boundaries(os.path.join(REPO_ROOT, "tools"))
        self.assertEqual(live_violations, [])

        with tempfile.TemporaryDirectory() as tmpdir:
            for sub in ("core", "lint", "orchestration"):
                os.makedirs(os.path.join(tmpdir, sub), exist_ok=True)
            with open(os.path.join(tmpdir, "core", "a.py"), "w", encoding="utf-8") as fh:
                fh.write("import json\nfrom tools.lint import b\n")
            with open(os.path.join(tmpdir, "orchestration", "runner.py"), "w", encoding="utf-8") as fh:
                fh.write("from tools.core import a\nimport tools.lint.b\n")
            self.assertEqual(audit_layer_boundaries(tmpdir), [])

    def test_arch_boundaries_negative(self):
        """Negative: core/lint/gates importing forbidden upper layers emit ArchBoundaryViolationDTO with remediation."""
        with tempfile.TemporaryDirectory() as tmpdir:
            for sub in ("core", os.path.join("core", "gates"), "lint", "design", "orchestration"):
                os.makedirs(os.path.join(tmpdir, sub), exist_ok=True)

            # core -> orchestration (top-level forbidden)
            with open(os.path.join(tmpdir, "core", "bad_core.py"), "w", encoding="utf-8") as fh:
                fh.write("from tools.orchestration.solo_runner import main\n")
            # lint -> design (forbidden)
            with open(os.path.join(tmpdir, "lint", "bad_lint.py"), "w", encoding="utf-8") as fh:
                fh.write("import tools.design.super_plan_engine\n")
            # core/gates -> orchestration (forbidden even indented)
            with open(os.path.join(tmpdir, "core", "gates", "bad_gate.py"), "w", encoding="utf-8") as fh:
                fh.write("def run():\n    from tools.orchestration import solo_runner\n")

            violations = audit_layer_boundaries(tmpdir)
            self.assertEqual(len(violations), 3)
            by_layer = {v.source_layer: v for v in violations}
            self.assertIn("core", by_layer)
            self.assertIn("lint", by_layer)
            self.assertIn("gates", by_layer)
            self.assertEqual(by_layer["core"].target_layer, "orchestration")
            self.assertEqual(by_layer["lint"].target_layer, "design")
            self.assertGreaterEqual(by_layer["core"].line_no, 1)
            self.assertIn("tools/core", by_layer["core"].remediation)
            self.assertIsInstance(by_layer["core"], ArchBoundaryViolationDTO)
            with self.assertRaises(FrozenInstanceError):
                by_layer["core"].line_no = 99  # type: ignore[misc]

            # invariant_checker rule 18 surfaces architectural violations
            fake_repo = os.path.join(tmpdir, "repo")
            os.makedirs(os.path.join(fake_repo, "tools", "lint"), exist_ok=True)
            with open(os.path.join(fake_repo, "tools", "lint", "bad.py"), "w", encoding="utf-8") as fh:
                fh.write("from tools.orchestration import solo_runner\n")
            report, code = evaluate_invariants(repo_root=fake_repo, rule_scope=18)
            self.assertEqual(code, 1)
            self.assertEqual(report["violations_count"], 1)

    def test_arch_boundaries_boundary(self):
        """Boundary: missing tools_root raises FileNotFoundError; empty/syntax-error files do not crash."""
        with self.assertRaises(FileNotFoundError):
            audit_layer_boundaries("/nonexistent/tools_dir")

        with tempfile.TemporaryDirectory() as tmpdir:
            os.makedirs(os.path.join(tmpdir, "core"), exist_ok=True)
            with open(os.path.join(tmpdir, "core", "empty.py"), "w", encoding="utf-8") as fh:
                fh.write("")
            with open(os.path.join(tmpdir, "core", "bad_syntax.py"), "w", encoding="utf-8") as fh:
                fh.write("def broken(:\n")
            self.assertEqual(audit_layer_boundaries(tmpdir), [])

    def test_arch_boundaries_cli_and_resilience(self):
        """CLI & Resilience: arch_boundary_guard --json and subprocess return 0 on clean tools/, 1 on violation."""
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = abg.main(["--tools-root", os.path.join(REPO_ROOT, "tools"), "--json"])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertEqual(data["status"], "PASS")
        self.assertEqual(data["violations_count"], 0)

        with tempfile.TemporaryDirectory() as tmpdir:
            os.makedirs(os.path.join(tmpdir, "lint"), exist_ok=True)
            with open(os.path.join(tmpdir, "lint", "leak.py"), "w", encoding="utf-8") as fh:
                fh.write("import tools.orchestration.solo_runner\n")
            bad_buf = io.StringIO()
            with redirect_stdout(bad_buf):
                bad_rc = abg.main(["--tools-root", tmpdir, "--json"])
            self.assertEqual(bad_rc, 1)
            self.assertEqual(json.loads(bad_buf.getvalue())["violations_count"], 1)

        script = os.path.join(REPO_ROOT, "tools", "lint", "arch_boundary_guard.py")
        proc = subprocess.run(
            [sys.executable, script, "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["status"], "PASS")

    def test_m4_expanded_layers_and_core_lazy_import_block(self):
        """M4: security/runtime/context/report forbid design/orchestration; non-router core lazy imports are blocked."""
        self.assertTrue(hasattr(abg, "_LAZY_ROUTER_ALLOWLIST"), "_LAZY_ROUTER_ALLOWLIST must be declared")
        with tempfile.TemporaryDirectory() as tmpdir:
            for sub in ("core", "security", "runtime", "context", "report", "design", "orchestration"):
                os.makedirs(os.path.join(tmpdir, sub), exist_ok=True)

            # Non-router core file hiding lazy import inside function must be flagged
            with open(os.path.join(tmpdir, "core", "sneaky_core.py"), "w", encoding="utf-8") as fh:
                fh.write("def sneaky():\n    from tools.orchestration import solo_runner\n")
            # Explicit allowlisted router (cli.py) lazy import remains permitted
            with open(os.path.join(tmpdir, "core", "cli.py"), "w", encoding="utf-8") as fh:
                fh.write("def dispatch():\n    from tools.orchestration import workflow_cli\n")
            # Top-level import in cli.py is still forbidden
            with open(os.path.join(tmpdir, "security", "bad_sec.py"), "w", encoding="utf-8") as fh:
                fh.write("import tools.design.super_plan_engine\n")
            with open(os.path.join(tmpdir, "runtime", "bad_rt.py"), "w", encoding="utf-8") as fh:
                fh.write("from tools.orchestration import matrix_sharder\n")
            with open(os.path.join(tmpdir, "context", "bad_ctx.py"), "w", encoding="utf-8") as fh:
                fh.write("from tools.design import super_plan_engine\n")
            with open(os.path.join(tmpdir, "report", "bad_rep.py"), "w", encoding="utf-8") as fh:
                fh.write("import tools.orchestration.solo_runner\n")

            violations = audit_layer_boundaries(tmpdir)
            flagged_layers = {v.source_layer for v in violations}
            self.assertEqual(flagged_layers, {"core", "security", "runtime", "context", "report"})
            flagged_files = {v.source_file for v in violations}
            self.assertTrue(any("sneaky_core.py" in f for f in flagged_files))
            self.assertFalse(any(f.endswith("cli.py") for f in flagged_files))

    def test_no_circular_import_sccs(self):
        """Tarjan SCC ratchet: live tools/ has zero circular imports; synthetic cycles are caught fail-closed."""
        live_audit = audit_import_cycles(os.path.join(REPO_ROOT, "tools"))
        self.assertIsInstance(live_audit, AcyclicGraphAuditDTO)
        self.assertGreater(live_audit.modules_scanned, 300)
        self.assertTrue(live_audit.passed, f"Detected circular import SCCs: {live_audit.cycle_groups}")
        self.assertEqual(live_audit.cycle_groups, [])

        # Negative: synthetic 2-node cycle is detected and fails CLI exit code
        with tempfile.TemporaryDirectory() as tmpdir:
            os.makedirs(os.path.join(tmpdir, "alpha"), exist_ok=True)
            with open(os.path.join(tmpdir, "alpha", "one.py"), "w", encoding="utf-8") as fh:
                fh.write("import tools.alpha.two\n")
            with open(os.path.join(tmpdir, "alpha", "two.py"), "w", encoding="utf-8") as fh:
                fh.write("from tools.alpha.one import x\n")
            bad_audit = audit_import_cycles(tmpdir)
            self.assertFalse(bad_audit.passed)
            self.assertEqual(len(bad_audit.cycle_groups), 1)
            self.assertEqual(bad_audit.cycle_groups[0].nodes, ["tools.alpha.one", "tools.alpha.two"])
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = abg.main(["--tools-root", tmpdir, "--json"])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["cycles_count"], 1)

        # Boundary: missing tools_root raises FileNotFoundError
        with self.assertRaises(FileNotFoundError):
            audit_import_cycles("/nonexistent/tools_root_scc")


if __name__ == "__main__":
    unittest.main()
