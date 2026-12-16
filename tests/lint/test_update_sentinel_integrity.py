# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-scenario TDD suite for M7: Anti-Tag-Hijacking Commit Pinning & SHA256SUMS.txt Verification."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from tools.lint import update_sentinel as us


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# 1. POSITIVE (Valid SHA256SUMS.txt + First-Seen & Matching Tag Commit Pin)
# ---------------------------------------------------------------------------


def test_m7_positive_verifies_valid_sha256sums_and_pins_tag_commit(tmp_path: Path) -> None:
    artifact_a = tmp_path / "dist" / "runner.py"
    artifact_a.parent.mkdir(parents=True)
    payload_a = b"print('hello')\n"
    payload_b = b"# Agents\n"
    artifact_a.write_bytes(payload_a)
    artifact_b = tmp_path / "AGENTS.md"
    artifact_b.write_bytes(payload_b)

    checksums = (
        "# Synapse Hub Release Checksums\n"
        f"{_sha256_bytes(payload_a)}  dist/runner.py\n"
        f"{_sha256_bytes(payload_b)} *AGENTS.md\n"
    )
    known: dict[str, str] = {}
    sha = "a" * 40

    v1 = us.verify_tag_pin_and_checksums("v5.3.0", sha, checksums, str(tmp_path), known, require_checksums=True)
    assert isinstance(v1, us.ReleaseIntegrityVerdictDTO)
    assert v1.passed is True
    assert v1.checksums_verified == 2
    assert v1.error_code is None
    assert known["v5.3.0"] == sha

    # Second run with identical SHA passes against existing pin
    v2 = us.verify_tag_pin_and_checksums("v5.3.0", sha, checksums, str(tmp_path), known, require_checksums=True)
    assert v2.passed is True
    assert v2.pinned_commit_sha == sha


# ---------------------------------------------------------------------------
# 2. NEGATIVE (Force Re-Tagged Commit Hijack, Tampered Digest, Traversal Path)
# ---------------------------------------------------------------------------


def test_m7_negative_refuses_force_retagged_commit_hijack(tmp_path: Path) -> None:
    sha_orig = "1" * 40
    sha_evil = "2" * 40
    known = {"v5.3.0": sha_orig}
    verdict = us.verify_tag_pin_and_checksums("v5.3.0", sha_evil, None, str(tmp_path), known)
    assert verdict.passed is False
    assert verdict.error_code == "TAG_COMMIT_MISMATCH"
    assert known["v5.3.0"] == sha_orig  # Pin must NOT be overwritten


def test_m7_negative_rejects_tampered_file_and_path_traversal_in_checksums(tmp_path: Path) -> None:
    f = tmp_path / "tool.py"
    f.write_bytes(b"tampered\n")
    orig_bytes = b"original\n"
    bad_sums = f"{_sha256_bytes(orig_bytes)}  tool.py\n"
    verdict = us.verify_tag_pin_and_checksums("v5.3.1", "b" * 40, bad_sums, str(tmp_path), {})
    assert verdict.passed is False
    assert verdict.error_code == "CHECKSUM_MISMATCH"

    trav_sums = f"{_sha256_bytes(b'x')}  ../outside.txt\n"
    v_trav = us.verify_tag_pin_and_checksums("v5.3.2", "c" * 40, trav_sums, str(tmp_path), {})
    assert v_trav.passed is False
    assert v_trav.error_code == "INVALID_CHECKSUM_PATH"


# ---------------------------------------------------------------------------
# 3. BOUNDARY (Require Checksums Fail-Closed vs Optional Absent Checksums, Invalid SHA)
# ---------------------------------------------------------------------------


def test_m7_boundary_require_checksums_fail_closed_vs_optional_absent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sha = "d" * 40
    v_opt = us.verify_tag_pin_and_checksums("v5.3.3", sha, None, str(tmp_path), {}, require_checksums=False)
    assert v_opt.passed is True
    assert v_opt.checksums_verified == 0

    v_req = us.verify_tag_pin_and_checksums("v5.3.3", sha, None, str(tmp_path), {}, require_checksums=True)
    assert v_req.passed is False
    assert v_req.error_code == "CHECKSUMS_REQUIRED_MISSING"

    monkeypatch.setenv("SYNAPSE_REQUIRE_CHECKSUMS", "1")
    v_env = us.verify_tag_pin_and_checksums("v5.3.4", sha, None, str(tmp_path), {})
    assert v_env.passed is False
    assert v_env.error_code == "CHECKSUMS_REQUIRED_MISSING"

    v_bad_sha = us.verify_tag_pin_and_checksums("v5.3.5", "not-a-40-char-sha", None, str(tmp_path), {})
    assert v_bad_sha.passed is False
    assert v_bad_sha.error_code == "INVALID_COMMIT_SHA"


# ---------------------------------------------------------------------------
# 4. RESILIENCE / CLI CONTRACT (--verify-integrity CLI Flag & JSON Output)
# ---------------------------------------------------------------------------


def test_m7_cli_contract_verify_integrity_json_flag(tmp_path: Path) -> None:
    f = tmp_path / "payload.txt"
    ok_bytes = b"synapse-ok\n"
    f.write_bytes(ok_bytes)
    sums_file = tmp_path / "SHA256SUMS.txt"
    sums_file.write_text(f"{_sha256_bytes(ok_bytes)}  payload.txt\n", encoding="utf-8")

    proc = subprocess.run(
        [
            sys.executable,
            "tools/lint/update_sentinel.py",
            "--verify-integrity",
            "--tag",
            "v5.3.9",
            "--commit-sha",
            "e" * 40,
            "--checksums-file",
            str(sums_file),
            "--target-dir",
            str(tmp_path),
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["passed"] is True
    assert data["checksums_verified"] == 1
