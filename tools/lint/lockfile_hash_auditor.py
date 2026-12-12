#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""tools/lint/lockfile_hash_auditor.py — Hermetic Supply-Chain Lockfile & Apt-Pin Auditor.

Provides two deterministic workflows:
  1. `--check` (100% offline): Audits `requirements.lock` so every pinned package uses
     exact `==` pinning AND carries valid 64-hex `--hash=sha256:` digests compatible with
     `pip install --require-hashes`, and optionally audits `Dockerfile` so every
     `apt-get install` package pins an explicit version (`pkg=version`).
  2. `--generate` (online PyPI JSON API): Resolves all cross-platform wheel + sdist
     SHA-256 digests (`Linux`, `macOS`, `Windows`) for every pinned package in
     `requirements.lock` and emits a deterministic `--require-hashes` lockfile.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field
import json
import os
import re
import io
import sys
from typing import Any, Dict, List, Optional, Tuple
import urllib.error
import urllib.request

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass

_SHA256_RE = re.compile(r"^--hash=sha256:([0-9a-fA-F]{64})$")
_HASH_PREFIX_RE = re.compile(r"^--hash=([^\s]+)$")
_PIN_SPEC_RE = re.compile(r"^([A-Za-z0-9_.\-]+)==([^\s;\\]+)(?:\s*;\s*([^\\]+?))?\s*$")
_APT_PKG_RE = re.compile(r"^[a-z0-9][a-z0-9+.\-]+(=[^\s]+)?$")


@dataclass(frozen=True)
class LockfileHashFindingDTO:
    """Single supply-chain audit finding for requirements.lock or Dockerfile."""

    source_file: str
    line_no: int
    package_name: str
    code: str
    message: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class LockfileHashAuditReportDTO:
    """Aggregate report returned by audit_lockfile_hashes()."""

    passed: bool
    packages_checked: int
    hashed_packages: int
    apt_packages_checked: int
    pinned_apt_packages: int
    findings: List[LockfileHashFindingDTO] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "passed": self.passed,
            "packages_checked": self.packages_checked,
            "hashed_packages": self.hashed_packages,
            "apt_packages_checked": self.apt_packages_checked,
            "pinned_apt_packages": self.pinned_apt_packages,
            "findings_count": len(self.findings),
            "findings": [f.to_dict() for f in self.findings],
        }


@dataclass(frozen=True)
class ParsedLockEntryDTO:
    """Parsed logical package block from requirements.lock."""

    line_no: int
    raw_spec: str
    package_name: str
    version: str
    marker: Optional[str]
    hashes: Tuple[str, ...]
    invalid_hashes: Tuple[str, ...]


def parse_requirements_lock_entries(
    lockfile_text: str,
) -> Tuple[List[ParsedLockEntryDTO], List[LockfileHashFindingDTO]]:
    """Parses multiline backslash-continued requirements.lock blocks with hashes."""
    entries: List[ParsedLockEntryDTO] = []
    findings: List[LockfileHashFindingDTO] = []

    raw_lines = lockfile_text.splitlines()
    logical_blocks: List[Tuple[int, str]] = []
    current_start: Optional[int] = None
    current_parts: List[str] = []

    for idx, raw_line in enumerate(raw_lines, 1):
        stripped = raw_line.strip()
        if not current_parts:
            if not stripped or stripped.startswith("#"):
                continue
            current_start = idx

        # Strip inline comment outside hash values
        code_part = stripped.split(" #", 1)[0].strip() if " #" in stripped else stripped
        continued = code_part.endswith("\\")
        if continued:
            code_part = code_part[:-1].strip()
        if code_part:
            current_parts.append(code_part)

        if not continued and current_parts and current_start is not None:
            logical_blocks.append((current_start, " ".join(current_parts)))
            current_parts = []
            current_start = None

    if current_parts and current_start is not None:
        logical_blocks.append((current_start, " ".join(current_parts)))

    for line_no, block in logical_blocks:
        if block.startswith(("-r ", "--requirement", "-i ", "--index-url", "--extra-index-url")):
            continue

        tokens = block.split()
        spec_tokens: List[str] = []
        valid_hashes: List[str] = []
        invalid_hashes: List[str] = []

        for tok in tokens:
            if tok.startswith("--hash="):
                m_sha = _SHA256_RE.match(tok)
                if m_sha:
                    valid_hashes.append(m_sha.group(1).lower())
                else:
                    invalid_hashes.append(tok)
            else:
                spec_tokens.append(tok)

        spec_str = " ".join(spec_tokens).strip()
        m_pin = _PIN_SPEC_RE.match(spec_str)
        if not m_pin:
            pkg_guess = spec_str.split(";")[0].split("=")[0].strip() or "<unknown>"
            findings.append(
                LockfileHashFindingDTO(
                    source_file="requirements.lock",
                    line_no=line_no,
                    package_name=pkg_guess,
                    code="UNPINNED_SPEC",
                    message=f"Requirement is not exact-pinned with '==': {spec_str}",
                )
            )
            continue

        pkg_name = m_pin.group(1)
        version = m_pin.group(2)
        marker = m_pin.group(3).strip() if m_pin.group(3) else None

        entries.append(
            ParsedLockEntryDTO(
                line_no=line_no,
                raw_spec=spec_str,
                package_name=pkg_name,
                version=version,
                marker=marker,
                hashes=tuple(valid_hashes),
                invalid_hashes=tuple(invalid_hashes),
            )
        )

    return entries, findings


def audit_dockerfile_apt_pins(
    dockerfile_text: str,
    source_file: str = "Dockerfile",
) -> Tuple[int, int, List[LockfileHashFindingDTO]]:
    """Audits every `apt-get install` package in Dockerfile for explicit `pkg=version` pinning."""
    findings: List[LockfileHashFindingDTO] = []
    total_pkgs = 0
    pinned_pkgs = 0

    raw_lines = dockerfile_text.splitlines()
    idx = 0
    while idx < len(raw_lines):
        line = raw_lines[idx]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            idx += 1
            continue

        # Collapse multiline RUN continuation blocks
        start_line = idx + 1
        combined_parts = [stripped]
        while combined_parts[-1].endswith("\\") and idx + 1 < len(raw_lines):
            combined_parts[-1] = combined_parts[-1][:-1].strip()
            idx += 1
            nxt = raw_lines[idx].strip()
            if nxt and not nxt.startswith("#"):
                combined_parts.append(nxt)
        idx += 1

        full_cmd = " ".join(combined_parts)
        if "apt-get" not in full_cmd or "install" not in full_cmd:
            continue

        # Split chained shell commands on &&, ;, ||
        segments = re.split(r"\s*(?:&&|\|\||;)\s*", full_cmd)
        for seg in segments:
            seg_clean = re.sub(r"^RUN\s+", "", seg.strip())
            if not re.match(r"^apt-get\s+.*\binstall\b", seg_clean):
                continue
            tokens = seg_clean.split()
            try:
                install_idx = tokens.index("install")
            except ValueError:
                continue
            for tok in tokens[install_idx + 1 :]:
                if tok.startswith("-"):
                    continue
                if tok.startswith("$"):
                    continue
                if not _APT_PKG_RE.match(tok):
                    continue
                total_pkgs += 1
                if "=" in tok and tok.split("=", 1)[1]:
                    pinned_pkgs += 1
                else:
                    findings.append(
                        LockfileHashFindingDTO(
                            source_file=source_file,
                            line_no=start_line,
                            package_name=tok,
                            code="UNPINNED_APT_PACKAGE",
                            message=f"Dockerfile apt-get package '{tok}' is missing an explicit '=version' pin.",
                        )
                    )

    return total_pkgs, pinned_pkgs, findings


def audit_lockfile_hashes(
    lockfile_path: str,
    dockerfile_path: Optional[str] = None,
) -> LockfileHashAuditReportDTO:
    """Offline audit verifying SHA-256 lockfile hashes and optional Dockerfile apt-get pins."""
    if not lockfile_path or not os.path.isfile(lockfile_path):
        raise FileNotFoundError(f"Lockfile not found: {lockfile_path}")

    with open(lockfile_path, "r", encoding="utf-8") as fh:
        lock_text = fh.read()

    entries, findings = parse_requirements_lock_entries(lock_text)
    hashed_count = 0
    for entry in entries:
        if entry.invalid_hashes:
            for bad in entry.invalid_hashes:
                findings.append(
                    LockfileHashFindingDTO(
                        source_file=os.path.basename(lockfile_path),
                        line_no=entry.line_no,
                        package_name=entry.package_name,
                        code="INVALID_SHA256",
                        message=f"Invalid hash format for {entry.package_name}=={entry.version}: {bad}",
                    )
                )
        if entry.hashes:
            hashed_count += 1
        else:
            findings.append(
                LockfileHashFindingDTO(
                    source_file=os.path.basename(lockfile_path),
                    line_no=entry.line_no,
                    package_name=entry.package_name,
                    code="MISSING_HASH",
                    message=f"Package {entry.package_name}=={entry.version} is missing '--hash=sha256:' digest(s).",
                )
            )

    if not entries and not findings:
        findings.append(
            LockfileHashFindingDTO(
                source_file=os.path.basename(lockfile_path),
                line_no=1,
                package_name="<empty>",
                code="EMPTY_LOCKFILE",
                message="Lockfile contains zero pinned package entries.",
            )
        )

    apt_checked = 0
    apt_pinned = 0
    if dockerfile_path is not None:
        if not os.path.isfile(dockerfile_path):
            raise FileNotFoundError(f"Dockerfile not found: {dockerfile_path}")
        with open(dockerfile_path, "r", encoding="utf-8") as dfh:
            docker_text = dfh.read()
        apt_checked, apt_pinned, apt_findings = audit_dockerfile_apt_pins(
            docker_text,
            source_file=os.path.basename(dockerfile_path),
        )
        findings.extend(apt_findings)

    return LockfileHashAuditReportDTO(
        passed=len(findings) == 0,
        packages_checked=len(entries),
        hashed_packages=hashed_count,
        apt_packages_checked=apt_checked,
        pinned_apt_packages=apt_pinned,
        findings=findings,
    )


def fetch_pypi_sha256_hashes(
    package_name: str,
    version: str,
    timeout_sec: float = 10.0,
) -> List[str]:
    """Fetches all cross-platform wheel and sdist SHA-256 digests for package==version from PyPI JSON API."""
    url = f"https://pypi.org/pypi/{package_name}/{version}/json"
    req = urllib.request.Request(url, headers={"User-Agent": "Synapse-Hub-Lockfile-Auditor/5.4.2"})
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:  # PyPI HTTPS JSON API (owner:@TeeVee98 review:2027-06-30)  # nosec B310
        payload = json.loads(resp.read().decode("utf-8"))

    digests = sorted(
        {
            str(item["digests"]["sha256"]).lower()
            for item in payload.get("urls", [])
            if isinstance(item, dict)
            and isinstance(item.get("digests"), dict)
            and re.fullmatch(r"[0-9a-fA-F]{64}", str(item["digests"].get("sha256", "")))
        }
    )
    if not digests:
        raise ValueError(f"PyPI returned zero valid sha256 digests for {package_name}=={version}")
    return digests


def generate_cross_platform_hashes(
    lockfile_path: str,
    timeout_sec: float = 10.0,
) -> str:
    """Rewrites requirements.lock text preserving header comments and attaching all cross-platform SHA-256 hashes."""
    if not os.path.isfile(lockfile_path):
        raise FileNotFoundError(f"Lockfile not found: {lockfile_path}")

    with open(lockfile_path, "r", encoding="utf-8") as fh:
        lock_text = fh.read()

    header_lines: List[str] = []
    for line in lock_text.splitlines():
        if line.strip().startswith("#") or not line.strip():
            header_lines.append(line)
        else:
            break

    entries, parse_findings = parse_requirements_lock_entries(lock_text)
    if parse_findings:
        msgs = "; ".join(f.message for f in parse_findings)
        raise ValueError(f"Cannot generate hashes for invalid lockfile: {msgs}")

    out_lines: List[str] = list(header_lines)
    if out_lines and out_lines[-1].strip() != "":
        out_lines.append("")

    for entry in entries:
        hashes = fetch_pypi_sha256_hashes(entry.package_name, entry.version, timeout_sec=timeout_sec)
        spec = f"{entry.package_name}=={entry.version}"
        if entry.marker:
            spec = f"{spec}; {entry.marker}"
        out_lines.append(f"{spec} \\")
        for h_idx, digest in enumerate(hashes):
            suffix = " \\" if h_idx < len(hashes) - 1 else ""
            out_lines.append(f"    --hash=sha256:{digest}{suffix}")

    return "\n".join(out_lines) + "\n"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Hermetic Supply-Chain Lockfile (--hash=sha256) & Dockerfile Apt-Pin Auditor"
    )
    parser.add_argument(
        "--lockfile",
        default=os.path.join(_REPO_ROOT, "requirements.lock"),
        help="Path to requirements.lock",
    )
    parser.add_argument(
        "--dockerfile",
        default=None,
        help="Optional path to Dockerfile for apt-get version-pin auditing",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Run offline supply-chain verification (default mode)",
    )
    parser.add_argument(
        "--generate",
        action="store_true",
        help="Fetch all cross-platform PyPI SHA-256 digests and write hashed lockfile",
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="With --generate, overwrite --lockfile in place instead of printing to stdout",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=10.0,
        help="Per-package HTTP timeout in seconds for --generate",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    try:
        if args.generate:
            rendered = generate_cross_platform_hashes(args.lockfile, timeout_sec=args.timeout)
            if args.write:
                with open(args.lockfile, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(rendered)
            if args.json:
                print(
                    json.dumps(
                        {
                            "status": "GENERATED",
                            "lockfile": os.path.abspath(args.lockfile),
                            "written": bool(args.write),
                            "lines": len(rendered.splitlines()),
                        },
                        indent=2,
                    )
                )
            elif not args.write:
                print(rendered, end="")
            else:
                print(f"[OK] Wrote cross-platform SHA-256 hashes to {args.lockfile}")
            return 0

        report = audit_lockfile_hashes(args.lockfile, dockerfile_path=args.dockerfile)
    except (FileNotFoundError, ValueError, urllib.error.URLError, OSError) as exc:
        if args.json:
            print(json.dumps({"passed": False, "error": str(exc)}, indent=2))
        else:
            print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        if report.passed:
            print(
                f"[PASS] Supply-chain lockfile verified: {report.hashed_packages}/{report.packages_checked} "
                f"Python packages hashed, {report.pinned_apt_packages}/{report.apt_packages_checked} apt packages pinned."
            )
        else:
            print(f"[FAIL] {len(report.findings)} supply-chain violation(s) found:")
            for finding in report.findings:
                print(f"  - [{finding.code}] {finding.source_file}:{finding.line_no} ({finding.package_name}): {finding.message}")
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
