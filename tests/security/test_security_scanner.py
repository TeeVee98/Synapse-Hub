#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/security/test_security_scanner.py — Unit Tests for SBOM Generation & Security Scanner
"""

import os
import sys
import unittest
from unittest.mock import patch, MagicMock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS_DIR = os.path.join(REPO_ROOT, "tools")
sys.path.insert(0, TOOLS_DIR)

import generate_sbom
import security_scanner


class TestSecurityScannerAndSBOM(unittest.TestCase):
    """Verifies that SBOM generation and security scanning function correctly."""

    def test_spdx_sbom_generation_conforms_to_standard(self):
        sbom = generate_sbom.build_spdx_sbom(REPO_ROOT)
        self.assertEqual(sbom.get("spdxVersion"), "SPDX-2.3")
        self.assertEqual(sbom.get("dataLicense"), "CC0-1.0")
        self.assertIn("packages", sbom)
        self.assertIn("relationships", sbom)
        self.assertGreaterEqual(len(sbom["packages"]), 1)

        # Verify root package
        root = sbom["packages"][0]
        self.assertEqual(root["name"], "synapse-hub")
        self.assertEqual(root["licenseConcluded"], "MIT")
        self.assertIn("Thế Vị (@TeeVee98)", root["supplier"])

    def test_shannon_entropy_calculation(self):
        low_entropy = security_scanner.calculate_shannon_entropy("aaaaaaaaaaaa")
        high_entropy = security_scanner.calculate_shannon_entropy("xK9$mZ2!pL8@vQ4#wR7*")
        self.assertLess(low_entropy, 1.0)
        self.assertGreater(high_entropy, 3.5)

    def test_run_security_scan_passes(self):
        with patch.object(security_scanner, "audit_python_dependencies", return_value=(True, [])):
            with patch.object(security_scanner, "audit_npm_dependencies", return_value=(True, [])):
                report = security_scanner.run_security_scan(REPO_ROOT)
                self.assertEqual(report["status"], "PASS")
                self.assertTrue(report["checks"]["threat_model_firewall"]["passed"])
                self.assertEqual(len(report["checks"]["threat_model_firewall"]["findings"]), 0)

    def test_audit_python_dependencies_json_banner_resilience(self):
        fake_stdout = 'Found 1 known vulnerabilities in 1 package\n{"dependencies": [{"name": "fake-pkg", "vulns": [{"id": "CVE-TEST-9999", "description": "Synthetic vulnerability"}]}]}'
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = [
                MagicMock(returncode=0),
                MagicMock(returncode=1, stdout=fake_stdout, stderr="")
            ]
            ok, findings = security_scanner.audit_python_dependencies(REPO_ROOT)
            self.assertFalse(ok)
            self.assertEqual(len(findings), 1)
            self.assertIn("CVE-TEST-9999", findings[0])

    def test_audit_python_dependencies_strict_mode_fails_closed_on_missing_tool(self):
        with patch("subprocess.run", side_effect=OSError("pip-audit not found")):
            ok, findings = security_scanner.audit_python_dependencies(REPO_ROOT, strict=True)
            self.assertFalse(ok)
            self.assertTrue(any("CRITICAL" in f for f in findings))

    def test_audit_npm_dependencies_strict_mode_fails_closed_on_missing_lockfile(self):
        with patch("os.path.exists", return_value=False):
            ok, findings = security_scanner.audit_npm_dependencies("/nonexistent/repo", strict=True)
            self.assertFalse(ok)
            self.assertTrue(any("package-lock.json missing" in f for f in findings))

    def test_npm_audit_sarif_and_cli_modes(self):
        """Covers npm audit parsing/errors, SARIF v2.1.0 formatting, and main() CLI flags (--json, --sarif, text)."""
        from contextlib import redirect_stdout
        import io
        import tempfile
        import tools.security.security_scanner as mod

        # 1. npm audit with vulnerabilities, bad JSON, and OSError (strict & non-strict)
        with patch("os.path.exists", return_value=True):
            with patch("subprocess.run", return_value=MagicMock(returncode=1, stdout='{"metadata":{"vulnerabilities":{"total":2}}}')):
                ok, findings = mod.audit_npm_dependencies(REPO_ROOT, strict=True)
                self.assertFalse(ok)
                self.assertIn("2 vulnerable packages", findings[0])

            with patch("subprocess.run", return_value=MagicMock(returncode=1, stdout="not-json")):
                ok, findings = mod.audit_npm_dependencies(REPO_ROOT, strict=True)
                self.assertFalse(ok)
                self.assertIn("parse error", findings[0])

            with patch("subprocess.run", side_effect=OSError("npm missing")):
                ok, findings = mod.audit_npm_dependencies(REPO_ROOT, strict=True)
                self.assertFalse(ok)
                self.assertIn("execution failed", findings[0])

        # 2. pip-audit non-JSON & non-zero version probe in strict mode
        with patch("subprocess.run", return_value=MagicMock(returncode=1, stdout="bad", stderr="")):
            ok, findings = mod.audit_python_dependencies(REPO_ROOT, strict=True)
            self.assertFalse(ok)

        with patch("subprocess.run", side_effect=[MagicMock(returncode=0), MagicMock(returncode=1, stdout="plain error", stderr="")]):
            ok, findings = mod.audit_python_dependencies(REPO_ROOT, strict=True)
            self.assertFalse(ok)

        # 3. format_sarif with findings across all 3 checks
        synthetic_report = {
            "status": "FAIL",
            "timestamp": "2026-12-12T00:00:00Z",
            "checks": {
                "python_dependencies": {"passed": False, "findings": ["CVE-1"]},
                "npm_dependencies": {"passed": False, "findings": ["NPM-1"]},
                "threat_model_firewall": {"passed": False, "findings": ["FW-1"]},
            },
        }
        sarif = mod.format_sarif(synthetic_report)
        self.assertEqual(sarif["version"], "2.1.0")
        self.assertEqual(len(sarif["runs"][0]["results"]), 3)

        # 4. CLI main() with --sarif + --json (PASS) and text scorecard (FAIL)
        with tempfile.TemporaryDirectory() as tmpdir:
            sarif_out = os.path.join(tmpdir, "sec.sarif.json")
            pass_report = {
                "status": "PASS",
                "timestamp": "2026-12-12T00:00:00Z",
                "checks": {
                    "python_dependencies": {"passed": True, "findings": []},
                    "npm_dependencies": {"passed": True, "findings": []},
                    "threat_model_firewall": {"passed": True, "findings": []},
                },
            }
            buf = io.StringIO()
            with patch.object(mod, "run_security_scan", return_value=pass_report), \
                 patch.object(sys, "argv", ["security_scanner.py", "--sarif", sarif_out, "--json"]):
                with redirect_stdout(buf):
                    rc = mod.main()
            self.assertEqual(rc, 0)
            self.assertTrue(os.path.isfile(sarif_out))

            buf = io.StringIO()
            with patch.object(mod, "run_security_scan", return_value=synthetic_report), \
                 patch.object(sys, "argv", ["security_scanner.py"]):
                with redirect_stdout(buf):
                    rc = mod.main()
            self.assertEqual(rc, 1)
            self.assertIn("SECURITY AUDIT FAILED", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
