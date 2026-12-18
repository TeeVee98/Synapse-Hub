# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
"""Regression cases for strict CLI byte capture on legacy locales."""

import os
import re
import subprocess
import sys
import unittest

import test_cli_contracts as contracts


class TestStrictCapture(unittest.TestCase):
    def setUp(self):
        self.assertTrue(callable(getattr(contracts, "_probe_utf8", None)), "Expected a strict UTF-8 subprocess probe")

    def test_positive_utf8_parent_independent(self):
        cmd = [sys.executable, "-c", "import sys; print(chr(0x410)); print(chr(0x410), file=sys.stderr)"]
        env = dict(os.environ, PYTHONIOENCODING="cp1252")
        result = contracts._probe_utf8(cmd, env=env, timeout=10)
        self.assertEqual((result.stdout, result.stderr), ("\u0410\n", "\u0410\n"))
        self.assertEqual(env["PYTHONIOENCODING"], "cp1252")

    def test_negative_invalid_bytes_name_stream(self):
        for stream in ("stdout", "stderr"):
            cmd = [sys.executable, "-c", f"import sys; sys.{stream}.buffer.write(bytes([255]))"]
            with self.assertRaisesRegex(ValueError, rf"^{re.escape(sys.executable)} -c {stream} invalid UTF-8 at byte 0$"):
                contracts._probe_utf8(cmd, timeout=10)

    def test_boundary_empty_streams_nonzero(self):
        result = contracts._probe_utf8([sys.executable, "-c", "raise SystemExit(7)"], timeout=10)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (7, "", ""))

    def test_cli_timeout_propagates(self):
        from unittest.mock import patch
        with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("probe", 1)):
            with self.assertRaises(subprocess.TimeoutExpired):
                contracts._probe_utf8(["probe"], timeout=1)

    def test_boundary_single_binary_stream_diagnostic(self):
        from unittest.mock import patch
        result = subprocess.CompletedProcess(["binary"], 0, b"\xff", b"")
        with patch.object(subprocess, "run", return_value=result):
            with self.assertRaisesRegex(ValueError, "^binary  stdout invalid UTF-8 at byte 0$"):
                contracts._probe_utf8(["binary"], timeout=1)
