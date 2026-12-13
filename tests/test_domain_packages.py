#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Unit tests validating tools domain packages structure and backwards compatibility.
"""

import unittest
from tools import core, heal, lint, mcp, perf, report


class TestDomainPackages(unittest.TestCase):
    def test_core_package_exports(self):
        self.assertTrue(hasattr(core, "verify_all"))
        self.assertTrue(hasattr(core, "cli"))
        self.assertTrue(hasattr(core, "setup_project"))
        self.assertTrue(hasattr(core, "analyze_project"))
        self.assertTrue(callable(getattr(core.verify_all, "run_all_gates", None)))

    def test_lint_package_exports(self):
        self.assertTrue(hasattr(lint, "infer_linter"))
        self.assertTrue(hasattr(lint, "lint_ai_docs"))
        self.assertTrue(hasattr(lint, "author_integrity"))
        self.assertTrue(callable(getattr(lint.infer_linter, "run_infer_linter", None)))

    def test_retired_module_aliases_preserve_identity_and_console_defaults(self):
        from importlib import import_module

        for old, target in (
            ("core.codemod_tool_imports", "tools.lint.auto_fixer"),
            ("orchestration.synapse_doctor", "tools.core.check_env"),
            ("report.output_formatter", "tools.core.cli_runtime"),
        ):
            name = old.split(".")[-1]
            canonical = import_module(target)
            for alias in (name, "tools." + name, "tools." + old):
                self.assertIs(import_module(alias), canonical)
                self.assertEqual(canonical.__spec__.name, target)
        console = report.output_formatter.console
        self.assertFalse(console.verbose)
        self.assertFalse(console.json_mode)
        self.assertFalse(console.quiet)

    def test_report_package_exports(self):
        self.assertTrue(hasattr(report, "dashboard_generator"))
        self.assertTrue(hasattr(report, "output_formatter"))
        self.assertTrue(hasattr(report, "telemetry_correlator"))
        self.assertTrue(callable(getattr(report.dashboard_generator, "generate_target_project_html", None)))

    def test_heal_package_exports(self):
        self.assertTrue(hasattr(heal, "auto_heal"))
        self.assertTrue(hasattr(heal, "cache_resolver"))
        self.assertTrue(hasattr(heal, "reversible_sandbox"))
        self.assertTrue(callable(getattr(heal.auto_heal, "main", None)))

    def test_perf_package_exports(self):
        self.assertTrue(hasattr(perf, "generate_jmx_plan"))
        self.assertTrue(hasattr(perf, "flaky_detector"))
        self.assertTrue(hasattr(perf, "matrix_sharder"))
        self.assertTrue(callable(getattr(perf.matrix_sharder, "main", None)))

    def test_mcp_package_exports(self):
        self.assertTrue(hasattr(mcp, "mcp_server"))
        self.assertTrue(hasattr(mcp, "mcp_excel_server"))
        self.assertTrue(hasattr(mcp, "mcp_docx_server"))
        self.assertTrue(callable(getattr(mcp.mcp_server, "run_stdio_server", None)))


if __name__ == "__main__":
    unittest.main()


def test_session_sdk_does_not_load_unrelated_transpilers():
    import subprocess
    import sys

    probe = """
import sys
from synapse import SessionVault
from tools.core.session_vault import SessionVault as LegacyVault
assert LegacyVault is SessionVault
assert 'tools.transpiler.omni_transpiler' not in sys.modules
assert 'tools.transpiler.gherkin_suite' not in sys.modules
from tools.transpiler import omni_transpiler
assert omni_transpiler is sys.modules['tools.transpiler.omni_transpiler']
"""
    result = subprocess.run([sys.executable, "-c", probe], text=True, capture_output=True)
    assert result.returncode == 0, result.stderr


def test_lazy_exports_retain_identity_and_reject_unknown_names():
    import importlib
    import pytest

    for domain in ("api", "context", "contrib", "core", "design", "heal", "lint", "mcp",
                   "orchestration", "perf", "report", "security", "transpiler"):
        package = importlib.import_module("tools." + domain)
        assert set(package.__all__).issubset(dir(package))
        with pytest.raises(AttributeError, match="missing_member"):
            getattr(package, "missing_member")
    assert lint.ASTFinding is lint.ast_engine.ASTFinding
    assert heal.cache_resolver is core.cache_resolver


def test_cli_encoding_configures_streams_independently(monkeypatch):
    import io
    import sys
    import tools

    closed = io.TextIOWrapper(io.BytesIO(), encoding="ascii")
    closed.close()
    output = io.TextIOWrapper(io.BytesIO(), encoding="ascii")
    with monkeypatch.context() as patch:
        patch.setattr(sys, "stdout", closed)
        patch.setattr(sys, "stderr", output)
        tools._configure_utf8()
        assert output.encoding == "utf-8"
        patch.setattr(sys, "stdout", io.StringIO())
        patch.setattr(sys, "stderr", None)
        tools._configure_utf8()
        assert sys.stdout.getvalue() == "" and sys.stderr is None


def test_cli_encoding_unicode_from_external_directory(tmp_path):
    import os
    from pathlib import Path
    import subprocess
    import sys

    script = Path(__file__).resolve().parents[1] / "tools/context/lookup_tc.py"
    result = subprocess.run(
        [sys.executable, str(script), "missing", "--file", "absent.json"],
        env=dict(os.environ, PYTHONIOENCODING="ascii"), cwd=tmp_path, capture_output=True,
    )
    assert "Warning: File specified" in result.stdout.decode("utf-8")
    assert "UnicodeEncodeError" not in result.stderr.decode("utf-8")
