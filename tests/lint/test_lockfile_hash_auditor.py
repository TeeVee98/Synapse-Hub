#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-Scenario TDD Suite for tools/lint/lockfile_hash_auditor.py."""

from __future__ import annotations

from contextlib import redirect_stdout
from dataclasses import FrozenInstanceError
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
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

    def test_refresh_positive_uv_compile_and_cve_delta(self) -> None:
        """Positive: compute_lockfile_deltas, pip-audit parser, apt inventory, uv refresh, and security PR labels."""
        old_lock = (
            "# SPDX-License-Identifier: MIT\n\n"
            f"PyYAML==6.0.3 \\\n    --hash=sha256:{VALID_HASH_A}\n"
            f"pytest==9.0.0 \\\n    --hash=sha256:{VALID_HASH_A}\n"
            f"urllib3==2.9.0 \\\n    --hash=sha256:{VALID_HASH_A}\n"
            f"old-pkg==0.5.0 \\\n    --hash=sha256:{VALID_HASH_A}\n"
        )
        new_lock = (
            f"pyyaml==6.0.3 \\\n    --hash=sha256:{VALID_HASH_A}\n"
            f"pytest==9.2.0 \\\n    --hash=sha256:{VALID_HASH_B}\n"
            f"urllib3==2.8.0 \\\n    --hash=sha256:{VALID_HASH_B}\n"
            f"new_pkg==1.0.0 \\\n    --hash=sha256:{VALID_HASH_B}\n"
        )
        deltas = lha.compute_lockfile_deltas(old_lock, new_lock)
        by_name = {d.package_name: d for d in deltas}
        self.assertEqual(set(by_name.keys()), {"pytest", "urllib3", "old-pkg", "new_pkg"})
        self.assertEqual(by_name["pytest"].change_kind, "upgraded")
        self.assertEqual(by_name["pytest"].old_version, "9.0.0")
        self.assertEqual(by_name["pytest"].new_version, "9.2.0")
        self.assertEqual(by_name["urllib3"].change_kind, "downgraded")
        self.assertEqual(by_name["old-pkg"].change_kind, "removed")
        self.assertIsNone(by_name["old-pkg"].new_version)
        self.assertEqual(by_name["new_pkg"].change_kind, "added")
        self.assertIsNone(by_name["new_pkg"].old_version)
        self.assertEqual(by_name["pytest"].to_dict()["change_kind"], "upgraded")

        audit_json = json.dumps(
            {
                "dependencies": [
                    {
                        "name": "urllib3",
                        "version": "2.8.0",
                        "vulns": [
                            {"id": "GHSA-1111"},
                            {"id": "CVE-2026-0001"},
                            {"id": "GHSA-1111"},
                        ],
                    },
                    {"name": "pytest", "version": "9.2.0", "vulns": []},
                ]
            }
        )
        scanned, vuln_ids = lha.parse_pip_audit_json(audit_json)
        self.assertEqual(scanned, 2)
        self.assertEqual(vuln_ids, ("CVE-2026-0001", "GHSA-1111"))

        base_digest = "sha256:" + ("1" * 64)
        dockerfile_text = (
            f"FROM python:3.12-slim-bookworm@{base_digest}\n"
            "RUN apt-get update && apt-get install -y --no-install-recommends \\\n"
            "    curl=7.88.1-10+deb12u15 \\\n"
            "    git=1:2.39.5-0+deb12u3 \\\n"
            "    && rm -rf /var/lib/apt/lists/*\n"
        )
        apt_pins = lha.extract_dockerfile_apt_inventory(dockerfile_text)
        self.assertEqual(len(apt_pins), 2)
        self.assertEqual(apt_pins[0].package_name, "curl")
        self.assertEqual(apt_pins[0].pinned_version, "7.88.1-10+deb12u15")
        self.assertEqual(apt_pins[0].base_image_digest, base_digest)
        self.assertEqual(apt_pins[0].to_dict()["package_name"], "curl")

        with tempfile.TemporaryDirectory() as tmpdir:
            req_in = Path(tmpdir) / "requirements-dev.txt"
            req_in.write_text("pytest>=9.0.0\n", encoding="utf-8")
            lock = Path(tmpdir) / "requirements.lock"
            lock.write_text(old_lock, encoding="utf-8")

            proc = MagicMock(returncode=0, stdout=new_lock, stderr="")
            with patch("tools.lint.lockfile_hash_auditor.subprocess.run", return_value=proc) as mock_run:
                rendered, refresh_deltas = lha.refresh_universal_lockfile(
                    str(req_in), str(lock), uv_executable="uv", python_version="3.10", timeout_sec=30.0
                )

            cmd = mock_run.call_args.args[0]
            self.assertEqual(cmd[0], "uv")
            self.assertIn("--universal", cmd)
            self.assertIn("--generate-hashes", cmd)
            self.assertIn("--python-version", cmd)
            self.assertIn("3.10", cmd)
            self.assertFalse(mock_run.call_args.kwargs.get("shell", False))
            self.assertEqual(mock_run.call_args.kwargs.get("timeout"), 30.0)
            self.assertTrue(rendered.startswith("# SPDX-License-Identifier: MIT"))
            self.assertEqual(len(refresh_deltas), 4)

            cve = lha.CveAuditSummaryDTO(
                scanned_packages=2,
                vulnerabilities_before=1,
                vulnerabilities_after=0,
                fixed_cve_ids=("CVE-2026-0001",),
                remaining_cve_ids=(),
                audit_available=True,
            )
            self.assertEqual(cve.to_dict()["fixed_cve_ids"], ["CVE-2026-0001"])
            report = lha.LockfileRefreshReportDTO(
                passed=True,
                lockfile_path="requirements.lock",
                changed=True,
                package_deltas=refresh_deltas,
                cve_summary=cve,
                apt_pins=apt_pins,
                pr_labels=("dependencies", "security"),
            )
            labels, body = lha.render_refresh_pr_markdown([report], apt_pins)
            self.assertEqual(labels, ("dependencies", "security"))
            self.assertIn("CVE-2026-0001", body)
            self.assertIn("pytest", body)
            self.assertIn("curl", body)
            self.assertIn("7.88.1-10+deb12u15", body)
            self.assertTrue(report.to_dict()["changed"])

    def test_refresh_negative_missing_uv_and_malformed_audit_json(self) -> None:
        """Negative: missing input/uv, subprocess error/timeout, unhashed output, and invalid audit JSON fail closed."""
        with tempfile.TemporaryDirectory() as tmpdir:
            lock = Path(tmpdir) / "requirements.lock"
            lock.write_text(f"pytest==9.0.0 \\\n    --hash=sha256:{VALID_HASH_A}\n", encoding="utf-8")
            with self.assertRaises(FileNotFoundError):
                lha.refresh_universal_lockfile(str(Path(tmpdir) / "missing.in"), str(lock))

            req_in = Path(tmpdir) / "requirements-dev.txt"
            req_in.write_text("pytest>=9.0.0\n", encoding="utf-8")

            with patch("tools.lint.lockfile_hash_auditor.subprocess.run", side_effect=FileNotFoundError("no uv")):
                with self.assertRaises(FileNotFoundError):
                    lha.refresh_universal_lockfile(str(req_in), str(lock))

            with patch(
                "tools.lint.lockfile_hash_auditor.subprocess.run",
                side_effect=subprocess.TimeoutExpired(cmd=["uv"], timeout=5.0),
            ):
                with self.assertRaises(RuntimeError):
                    lha.refresh_universal_lockfile(str(req_in), str(lock), timeout_sec=5.0)

            failed = MagicMock(returncode=2, stdout="", stderr="resolution conflict")
            with patch("tools.lint.lockfile_hash_auditor.subprocess.run", return_value=failed):
                with self.assertRaises(RuntimeError) as ctx:
                    lha.refresh_universal_lockfile(str(req_in), str(lock))
                self.assertIn("resolution conflict", str(ctx.exception))

            unhashed = MagicMock(returncode=0, stdout="pytest==9.2.0\n", stderr="")
            with patch("tools.lint.lockfile_hash_auditor.subprocess.run", return_value=unhashed):
                with self.assertRaises(ValueError):
                    lha.refresh_universal_lockfile(str(req_in), str(lock))

            for bad_json in ("{not-json", "[]", json.dumps({"dependencies": "bad"})):
                with self.assertRaises(ValueError):
                    lha.parse_pip_audit_json(bad_json)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = lha.main(["--refresh", "--input", str(Path(tmpdir) / "nope.in"), "--lockfile", str(lock), "--json"])
            self.assertEqual(rc, 1)
            out = json.loads(buf.getvalue())
            self.assertFalse(out["passed"])
            self.assertIn("error", out)

    def test_refresh_boundary_no_diff_and_empty_apt_inventory(self) -> None:
        """Boundary: unchanged lockfile, empty audit/apt inventory, and preserve_header=False on brand-new lockfile."""
        same = f"pytest==9.2.0 \\\n    --hash=sha256:{VALID_HASH_A}\n"
        self.assertEqual(lha.compute_lockfile_deltas(same, same), [])
        self.assertEqual(lha._version_sort_key("1.0a1"), ((0, 1, ""), (0, 0, ""), (1, 0, "a"), (0, 1, "")))
        self.assertEqual(lha.parse_pip_audit_json(json.dumps({"dependencies": []})), (0, ()))
        self.assertEqual(lha.extract_dockerfile_apt_inventory("FROM python:3.12-slim\nRUN echo ok\n"), [])

        default_cve = lha.CveAuditSummaryDTO(scanned_packages=0, vulnerabilities_before=0, vulnerabilities_after=0)
        self.assertTrue(default_cve.audit_available)
        delta_dto = lha.LockPackageDeltaDTO("pkg", "1.0", "2.0", "upgraded")
        apt_dto = lha.AptPinInventoryItemDTO("curl", "7.88.1", 10)
        report = lha.LockfileRefreshReportDTO(
            passed=True,
            lockfile_path="requirements.lock",
            changed=False,
            package_deltas=[],
            cve_summary=None,
            apt_pins=[],
        )
        for frozen_obj, attr, val in (
            (delta_dto, "change_kind", "removed"),
            (default_cve, "audit_available", False),
            (apt_dto, "pinned_version", "0.0"),
            (report, "changed", True),
        ):
            with self.assertRaises(FrozenInstanceError):
                setattr(frozen_obj, attr, val)
        labels, body = lha.render_refresh_pr_markdown([report], [])
        self.assertEqual(labels, ("dependencies",))
        self.assertNotIn("security", labels)
        self.assertIn("No Python package changes", body)

        with tempfile.TemporaryDirectory() as tmpdir:
            req_in = Path(tmpdir) / "uv.in"
            req_in.write_text("uv==0.13.15\n", encoding="utf-8")
            new_lock_path = Path(tmpdir) / "uv.lock"
            compiled = f"uv==0.13.15 \\\n    --hash=sha256:{VALID_HASH_A}\n"
            proc = MagicMock(returncode=0, stdout=compiled, stderr="")
            with patch("tools.lint.lockfile_hash_auditor.subprocess.run", return_value=proc):
                rendered, deltas = lha.refresh_universal_lockfile(
                    str(req_in), str(new_lock_path), preserve_header=False
                )
            self.assertTrue(rendered.startswith("uv==0.13.15"))
            self.assertEqual(len(deltas), 1)
            self.assertEqual(deltas[0].change_kind, "added")

    def test_refresh_cli_json_and_pr_markdown_labels(self) -> None:
        """CLI & Resilience: --refresh --write --audit-before --audit-after --pr-body-out --json works deterministically."""
        with tempfile.TemporaryDirectory() as tmpdir:
            req_in = Path(tmpdir) / "requirements-dev.txt"
            req_in.write_text("pytest>=9.0.0\n", encoding="utf-8")
            lock = Path(tmpdir) / "requirements.lock"
            lock.write_text(
                "# SPDX-License-Identifier: MIT\n\n"
                f"pytest==9.0.0 \\\n    --hash=sha256:{VALID_HASH_A}\n",
                encoding="utf-8",
            )
            docker = Path(tmpdir) / "Dockerfile"
            docker.write_text(
                "FROM python:3.12-slim-bookworm@sha256:" + ("2" * 64) + "\n"
                "RUN apt-get update && apt-get install -y --no-install-recommends bash=5.2.15-2+b13\n",
                encoding="utf-8",
            )
            audit_before = Path(tmpdir) / "before.json"
            audit_before.write_text(
                json.dumps({"dependencies": [{"name": "pytest", "version": "9.0.0", "vulns": [{"id": "CVE-2026-9999"}]}]}),
                encoding="utf-8",
            )
            audit_after = Path(tmpdir) / "after.json"
            audit_after.write_text(
                json.dumps({"dependencies": [{"name": "pytest", "version": "9.2.0", "vulns": []}]}),
                encoding="utf-8",
            )
            pr_body = Path(tmpdir) / "pr_body.md"
            compiled = f"pytest==9.2.0 \\\n    --hash=sha256:{VALID_HASH_B}\n"
            proc = MagicMock(returncode=0, stdout=compiled, stderr="")

            with patch("tools.lint.lockfile_hash_auditor.subprocess.run", return_value=proc):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = lha.main(
                        [
                            "--refresh",
                            "--input",
                            str(req_in),
                            "--lockfile",
                            str(lock),
                            "--dockerfile",
                            str(docker),
                            "--audit-before",
                            str(audit_before),
                            "--audit-after",
                            str(audit_after),
                            "--pr-body-out",
                            str(pr_body),
                            "--write",
                            "--json",
                        ]
                    )
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["passed"])
            self.assertTrue(payload["changed"])
            self.assertEqual(payload["pr_labels"], ["dependencies", "security"])
            self.assertEqual(payload["cve_summary"]["fixed_cve_ids"], ["CVE-2026-9999"])
            self.assertEqual(payload["cve_summary"]["remaining_cve_ids"], [])
            self.assertTrue(pr_body.is_file())
            pr_text = pr_body.read_text(encoding="utf-8")
            self.assertIn("CVE-2026-9999", pr_text)
            self.assertIn("bash", pr_text)

            chk_buf = io.StringIO()
            with redirect_stdout(chk_buf):
                rc2 = lha.main(["--lockfile", str(lock), "--dockerfile", str(docker), "--check", "--json"])
            self.assertEqual(rc2, 0)
            self.assertTrue(json.loads(chk_buf.getvalue())["passed"])


if __name__ == "__main__":
    unittest.main()
