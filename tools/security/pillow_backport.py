# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Verify an installed CI backport without hiding findings in the raw audit report."""

from __future__ import annotations

import hashlib
import importlib.metadata
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

COMMIT = "f1d7ae17507a9131ee5f7599dd045a6ef4d40e08"
ADVISORY = "CVE-2026-137940"
VERSIONS = ("10.4.0", "13.0.0")


def patch_source(source: str) -> str:
    """Backport python-pillow/Pillow#10641's two integer guards (Pillow license)."""
    for op, guard in (
        ("DIV_I", "((v2) == 0) ? 0 : ((v2) == -1 && (v1) == INT32_MIN) ? INT32_MIN : (v1) / (v2)"),
        ("MOD_I", "((v2) == 0 || (v2) == -1) ? 0 : (v1) % (v2)"),
    ):
        symbol = "/" if op == "DIV_I" else "%"
        prefix = f"#define {op}(type, v1, v2) "
        original = prefix + f"((v2) != 0) ? (v1) {symbol} (v2) : 0"
        if source.count(original) != 1:
            raise ValueError("Unexpected Pillow ImageMath source")
        source = source.replace(original, prefix + guard)
    return source.replace("#define DIV_I(", "#include <stdint.h>\n#define DIV_I(", 1)


def installed_library(version: str) -> Path:
    if version not in VERSIONS or importlib.metadata.version("pillow") != version:
        raise ValueError("Unexpected Pillow version")
    spec = importlib.util.find_spec("PIL._imagingmath")
    if not spec or not spec.origin:
        raise ValueError("Missing ImageMath extension")
    return Path(spec.origin).resolve()


def _receipt(library: Path, version: str) -> dict[str, str]:
    return {"version": version, "commit": COMMIT, "sha256": hashlib.sha256(library.read_bytes()).hexdigest()}


def write_receipt(library: Path, version: str) -> None:
    library.with_suffix(".synapse.json").write_text(json.dumps(_receipt(library, version)), encoding="utf-8")


def probe(library: Path) -> bool:
    """Run upstream regression expectations in a separate, isolated interpreter."""
    program = """
import sys
from pathlib import Path
from PIL import Image, ImageMath, _imagingmath
if not Path(_imagingmath.__file__).samefile(sys.argv[1]):
    sys.exit(2)
for a, b, div, mod in [(-(2**31), -1, -(2**31), 0), (7, 2, 3, 1), (7, 0, 0, 0)]:
    data = dict(M=Image.new("I", (1, 1), a), N=Image.new("I", (1, 1), b))
    for op, expected in [(lambda v: v["M"] / v["N"], div), (lambda v: v["M"] % v["N"], mod)]:
        result = ImageMath.lambda_eval(op, **data)
        if result.mode != "I" or result.getpixel((0, 0)) != expected:
            sys.exit(1)
"""
    result = subprocess.run([sys.executable, "-I", "-c", program, str(library)], timeout=30, check=False)
    return result.returncode == 0


def verify_install(version: str) -> bool:
    try:
        library = installed_library(version)
        record = json.loads(library.with_suffix(".synapse.json").read_text(encoding="utf-8"))
        return bool(record == _receipt(library, version) and probe(library))
    except (OSError, ValueError, ImportError, subprocess.SubprocessError) as exc:
        print(f"Missing or invalid Pillow backport evidence: {exc}", file=sys.stderr)
        return False


def remediated(package: dict[str, Any], finding: dict[str, Any]) -> bool:
    """Only attest a verified installed version. Require an upgrade as soon as one is published."""
    if (package.get("name") != "pillow" or package.get("version") not in VERSIONS
            or finding.get("id") != ADVISORY or finding.get("fix_versions") != []):
        return False
    if not verify_install(package["version"]):
        return False
    print(f"{ADVISORY}: verified installed Pillow {package['version']} backport {COMMIT}", file=sys.stderr)
    return True


def audit_resolved(report: dict[str, Any]) -> bool:
    """Reconcile a nonzero audit only when every finding has verified remediation."""
    matched = False
    dependencies = report.get("dependencies")
    if not isinstance(dependencies, list):
        return False
    for package in dependencies:
        if (not isinstance(package, dict) or not package.get("name") or not package.get("version")
                or package.get("skip_reason") or not isinstance(package.get("vulns"), list)):
            return False
        for finding in package["vulns"]:
            if not isinstance(finding, dict) or not remediated(package, finding):
                return False
            matched = True
    return matched


if __name__ == "__main__":
    sys.exit(0 if audit_resolved(json.load(sys.stdin)) else 1)
