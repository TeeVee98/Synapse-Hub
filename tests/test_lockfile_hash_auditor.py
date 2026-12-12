#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-Scenario TDD Suite for tools/lint/lockfile_hash_auditor.py."""

from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import tools.lint.lockfile_hash_auditor as lha

VALID_HASH_A = "a" * 64
VALID_HASH_B = "b" * 64


class TestLockfileHashAuditor(unittest.TestCase):
    def test_positive_hashed_lockfile_and_pinned_dockerfile(self) -> None:
        """Positive: fully hashed cross-platform lockfile + pinned apt-get Dockerfile pass cleanly."""
        with tempfile.TemporaryDirectory() as tmpdir:
            lock = Path(tmpdir) / "requirements.lock"
            lock.write_text(
                "# Header\n"
                f"pytest==9.2.0 \\\n    --hash=sha256:{VALID_HASH_A} \\\n    --hash=sha256:{VALID_HASH_B}\n"
                f"coverage==7.17.1; python_version >= '3.11' \\\n    --hash=sha256:{VALID_HASH_A}\n",
                encoding="utf-8",
            )
            docker = Path(tmpdir) / "Dockerfile"
            docker.write_text(
                "FROM python:3.12-slim-bookworm@sha256:" + ("0" * 64) + "\n"
                "RUN apt-get update && apt-get install -y --no-install-recommends \\\n"
                "    curl=7.88.1-10+deb12u15 \\\n"
                "    git=1:2.39.5-0+deb12u3 \\\n"
                "    && rm -rf /var/lib/apt/lists/*\n",
                encoding="utf-8",
            )
            report = lha.audit_lockfile_hashes(str(lock), dockerfile_path=str(docker))
            self.assertTrue(report.passed, report.findings)
            self.assertEqual(report.packages_checked, 2)
            self.assertEqual(report.hashed_packages, 2)
            self.assertEqual(report.apt_packages_checked, 2)
            self.assertEqual(report.pinned_apt_packages, 2)

    def test_negative_missing_hash_invalid_hash_and_unpinned_apt(self) -> None:
        """Negative: unhashed package, malformed sha256, unpinned range, and unpinned apt package fail closed."""
        with tempfile.TemporaryDirectory() as tmpdir:
            lock = Path(tmpdir) / "requirements.lock"
            lock.write_text(
                "requests==2.34.2\n"
                "ruff==0.17.3 \\\n    --hash=sha256:not_a_real_hex\n"
                "bandit>=1.9.0\n",
                encoding="utf-8",
            )
            docker = Path(tmpdir) / "Dockerfile"
            docker.write_text(
                "RUN apt-get update && apt-get install -y --no-install-recommends curl git=1:2.39.5-0+deb12u3\n",
                encoding="utf-8",
            )
            report = lha.audit_lockfile_hashes(str(lock), dockerfile_path=str(docker))
            self.assertFalse(report.passed)
            codes = {f.code for f in report.findings}
            self.assertIn("MISSING_HASH", codes)
            self.assertIn("INVALID_SHA256", codes)
            self.assertIn("UNPINNED_SPEC", codes)
            self.assertIn("UNPINNED_APT_PACKAGE", codes)

    def test_boundary_empty_and_missing_files(self) -> None:
        """Boundary: empty lockfile fails with EMPTY_LOCKFILE; missing file raises FileNotFoundError."""
        with self.assertRaises(FileNotFoundError):
            lha.audit_lockfile_hashes("/nonexistent/requirements.lock")

        with tempfile.TemporaryDirectory() as tmpdir:
            empty_lock = Path(tmpdir) / "requirements.lock"
            empty_lock.write_text("# comment only\n\n", encoding="utf-8")
            report = lha.audit_lockfile_hashes(str(empty_lock))
            self.assertFalse(report.passed)
            self.assertEqual(report.findings[0].code, "EMPTY_LOCKFILE")

    def test_cli_json_and_generate_mocked_pypi(self) -> None:
        """CLI & Generate: --generate attaches sorted sha256 hashes from PyPI and --check --json passes."""
        with tempfile.TemporaryDirectory() as tmpdir:
            lock = Path(tmpdir) / "requirements.lock"
            lock.write_text("# Header\npytest==9.2.0\n", encoding="utf-8")

            with patch.object(lha, "fetch_pypi_sha256_hashes", return_value=[VALID_HASH_A, VALID_HASH_B]):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = lha.main(["--lockfile", str(lock), "--generate", "--write", "--json"])
                self.assertEqual(rc, 0)
                gen_out = json.loads(buf.getvalue())
                self.assertEqual(gen_out["status"], "GENERATED")
                self.assertTrue(gen_out["written"])

            chk_buf = io.StringIO()
            with redirect_stdout(chk_buf):
                rc2 = lha.main(["--lockfile", str(lock), "--check", "--json"])
            self.assertEqual(rc2, 0)
            chk_out = json.loads(chk_buf.getvalue())
            self.assertTrue(chk_out["passed"])
            self.assertEqual(chk_out["hashed_packages"], 1)


if __name__ == "__main__":
    unittest.main()
