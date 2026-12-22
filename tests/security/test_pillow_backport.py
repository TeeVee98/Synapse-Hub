# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Keep the Pillow patch scoped to verified native builds and one advisory."""

import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from tools.security import security_scanner


def report() -> dict[str, Any]:
    return {"name": "pillow", "version": "13.0.0", "vulns": [{"id": "CVE-2026-137940", "fix_versions": []}]}


def test_positive_verified_build_only() -> None:
    from tools.security import pillow_backport as bp

    row = report()
    with patch.object(bp, "verify_install", return_value=True) as check:
        assert bp.remediated(row, row["vulns"][0])
        check.assert_called_once_with("13.0.0")
    with patch.object(bp, "verify_install", return_value=False):
        assert not bp.remediated(row, row["vulns"][0])


@pytest.mark.parametrize("key,value", [
    ("name", "other"), ("version", "13.0.1"), ("version", None),
    ("id", "CVE-OTHER"), ("fix_versions", ["13.0.1"]), ("fix_versions", None),
])
def test_negative_wrong_target_or_upstream_release(key: str, value: object) -> None:
    from tools.security import pillow_backport as bp

    row = report()
    target = row if key in row else row["vulns"][0]
    target[key] = value
    with patch.object(bp, "verify_install", return_value=True) as check:
        assert not bp.remediated(row, row["vulns"][0])
        check.assert_not_called()


def test_boundary_unrecognized_input() -> None:
    from tools.security import pillow_backport as bp

    with pytest.raises(ValueError):
        bp.patch_source("unrecognized")
    assert not bp.remediated({}, {})
    assert not bp.verify_install("unknown")


def test_cli_audit_never_clears_other_findings() -> None:
    from tools.security import pillow_backport as bp

    row = report()
    with patch.object(bp, "verify_install", return_value=True):
        assert bp.audit_resolved({"dependencies": [row]})
        row["vulns"].append({"id": "OTHER"})
        assert not bp.audit_resolved({"dependencies": [row]})
        assert not bp.audit_resolved({"dependencies": []})
        assert not bp.audit_resolved({"dependencies": [{"name": "broken", "skip_reason": "no data"}, report()]})
        assert not bp.audit_resolved({"dependencies": [report(), {"name": "x", "vulns": [{"id": "NEW"}]}]})
        assert not bp.audit_resolved({"dependencies": [report(), {"vulns": []}]})
        assert not bp.audit_resolved({"dependencies": [report(), None]})
        assert not bp.audit_resolved({"dependencies": None})
        assert not bp.audit_resolved({})


def test_integration_scanner_keeps_unfixed_advisory() -> None:
    from tools.security import pillow_backport as bp

    row = report()
    row["vulns"].append({"id": "OTHER"})
    output = json.dumps({"dependencies": [row]})
    calls = [MagicMock(returncode=0), MagicMock(returncode=1, stdout=output)]
    with patch("subprocess.run", side_effect=calls), patch.object(bp, "verify_install", return_value=True):
        ok, findings = security_scanner.audit_python_dependencies(".", strict=True)
        assert not ok and len(findings) == 1 and "OTHER" in findings[0]
    with patch("subprocess.run", side_effect=calls), patch.object(bp, "verify_install", return_value=False):
        ok, findings = security_scanner.audit_python_dependencies(".", strict=True)
        assert not ok and len(findings) == 2


def test_receipt_rejects_tampering(tmp_path: Path) -> None:
    from tools.security import pillow_backport as bp

    library = tmp_path / "native.so"
    library.write_bytes(b"verified native build")
    with patch.object(bp, "installed_library", return_value=library), patch.object(bp, "probe", return_value=True):
        assert not bp.verify_install("13.0.0")
        bp.write_receipt(library, "13.0.0")
        assert bp.verify_install("13.0.0")
        assert not bp.verify_install("10.4.0")
        library.write_bytes(b"different native build")
        assert not bp.verify_install("13.0.0")
