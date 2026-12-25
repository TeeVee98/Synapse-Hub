#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
tests/core/test_synapse_package.py — Unit tests for PEP 517 synapse package
---------------------------------------------------------------------
Verifies that `synapse` namespace imports cleanly, matches version 10.0.0,
and exposes core SDK modules and classes without broken references.
"""

import json
import os
import subprocess
import sys
import unittest
import synapse


class TestSynapsePackage(unittest.TestCase):

    def test_synapse_version_and_author(self):
        pkg_path = os.path.join(os.path.dirname(__file__), "..", "..", "package.json")
        with open(pkg_path, "r", encoding="utf-8") as f:
            expected_ver = json.load(f)["version"]
        self.assertEqual(synapse.__version__, expected_ver)
        self.assertIn("Thế Vị (@TeeVee98)", synapse.__author__)

    def test_synapse_core_engines_imported(self):
        self.assertIsNotNone(synapse.SessionVault)
        self.assertIsNotNone(synapse.VisualSoMHelper)
        self.assertIsNotNone(synapse.LiveVisualHealer)

    def test_synapse_namespaces(self):
        self.assertTrue(hasattr(synapse, "core"))
        self.assertTrue(hasattr(synapse, "lint"))
        self.assertTrue(hasattr(synapse, "mcp"))
        self.assertTrue(hasattr(synapse, "orchestration"))
        self.assertTrue(hasattr(synapse, "security"))
        self.assertTrue(hasattr(synapse, "sentinels"))
        self.assertTrue(hasattr(synapse, "healing"))
        self.assertIs(synapse.sentinels, synapse.lint)
        self.assertIs(synapse.healing, synapse.heal)

    def test_synapse_pep562_lazy_import_defers_subpackages(self):
        repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        probe = (
            "import json, sys; "
            "import synapse; "
            "loaded = [m for m in ("
            "'tools.api', 'tools.context', 'tools.contrib', 'tools.core', 'tools.design', "
            "'tools.heal', 'tools.lint', 'tools.mcp', 'tools.orchestration', 'tools.perf', "
            "'tools.report', 'tools.security', 'tools.transpiler'"
            ") if m in sys.modules]; "
            "print(json.dumps({'loaded': loaded, 'ver': synapse.__version__}))"
        )
        proc = subprocess.run(
            [sys.executable, "-c", probe],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=True,
        )
        payload = json.loads(proc.stdout.strip())
        self.assertEqual(
            payload["loaded"],
            [],
            f"Bare `import synapse` must defer subpackage imports via PEP 562, eagerly loaded: {payload['loaded']}",
        )

    def test_synapse_lazy_resolver_boundary_and_dir(self):
        self.assertTrue(callable(getattr(synapse, "resolve_lazy_synapse_attribute", None)))
        with self.assertRaises(AttributeError):
            _ = synapse.nonexistent_symbol_xyz
        with self.assertRaises(AttributeError):
            synapse.resolve_lazy_synapse_attribute("")
        with self.assertRaises(AttributeError):
            synapse.resolve_lazy_synapse_attribute(["lint"])  # type: ignore[arg-type]
        exported_dir = set(dir(synapse))
        for sym in synapse.__all__:
            self.assertIn(sym, exported_dir)


if __name__ == "__main__":
    unittest.main()
