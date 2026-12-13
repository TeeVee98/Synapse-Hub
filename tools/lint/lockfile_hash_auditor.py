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
import subprocess  # nosec B404
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple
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
_PEP503_RE = re.compile(r"[-_.]+")
_FROM_DIGEST_RE = re.compile(r"^FROM\s+\S+@(sha256:[0-9a-fA-F]{64})\b", re.IGNORECASE)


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


@dataclass(frozen=True)
class LockPackageDeltaDTO:
    """Represents a single added, removed, or version-updated pinned package between two lockfiles."""

    package_name: str
    old_version: Optional[str]
    new_version: Optional[str]
    change_kind: str

    def to_dict(self) -> Dict[str, Optional[str]]:
        return {
            "package_name": self.package_name,
            "old_version": self.old_version,
            "new_version": self.new_version,
            "change_kind": self.change_kind,
        }


@dataclass(frozen=True)
class CveAuditSummaryDTO:
    """Summarizes pip-audit JSON findings before and after lockfile refresh."""

    scanned_packages: int
    vulnerabilities_before: int
    vulnerabilities_after: int
    fixed_cve_ids: Tuple[str, ...] = ()
    remaining_cve_ids: Tuple[str, ...] = ()
    audit_available: bool = True

    def to_dict(self) -> Dict[str, object]:
        return {
            "scanned_packages": self.scanned_packages,
            "vulnerabilities_before": self.vulnerabilities_before,
            "vulnerabilities_after": self.vulnerabilities_after,
            "fixed_cve_ids": list(self.fixed_cve_ids),
            "remaining_cve_ids": list(self.remaining_cve_ids),
            "audit_available": self.audit_available,
        }


@dataclass(frozen=True)
class AptPinInventoryItemDTO:
    """Represents one exact-pinned apt-get package extracted from Dockerfile for weekly review."""

    package_name: str
    pinned_version: str
    line_no: int
    base_image_digest: Optional[str] = None

    def to_dict(self) -> Dict[str, Optional[object]]:
        return {
            "package_name": self.package_name,
            "pinned_version": self.pinned_version,
            "line_no": self.line_no,
            "base_image_digest": self.base_image_digest,
        }


@dataclass(frozen=True)
class LockfileRefreshReportDTO:
    """Aggregate result emitted by tools/lint/lockfile_hash_auditor.py --refresh."""

    passed: bool
    lockfile_path: str
    changed: bool
    package_deltas: List[LockPackageDeltaDTO] = field(default_factory=list)
    cve_summary: Optional[CveAuditSummaryDTO] = None
    apt_pins: List[AptPinInventoryItemDTO] = field(default_factory=list)
    pr_labels: Tuple[str, ...] = ("dependencies",)
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, object]:
        return {
            "passed": self.passed,
            "lockfile_path": self.lockfile_path,
            "changed": self.changed,
            "package_deltas": [d.to_dict() for d in self.package_deltas],
            "cve_summary": self.cve_summary.to_dict() if self.cve_summary is not None else None,
            "apt_pins": [p.to_dict() for p in self.apt_pins],
            "pr_labels": list(self.pr_labels),
            "error": self.error,
        }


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


def _normalize_pep503(name: str) -> str:
    return _PEP503_RE.sub("-", name).lower()


def _version_sort_key(version: str) -> Tuple[Tuple[int, int, str], ...]:
    parts = re.findall(r"\d+|[a-zA-Z]+", version)
    return tuple((0, int(p), "") if p.isdigit() else (1, 0, p.lower()) for p in parts)


def _extract_header_lines(lock_text: str) -> List[str]:
    header_lines: List[str] = []
    for line in lock_text.splitlines():
        if line.strip().startswith("#") or not line.strip():
            header_lines.append(line)
        else:
            break
    return header_lines


def compute_lockfile_deltas(
    old_lock_text: str,
    new_lock_text: str,
) -> List[LockPackageDeltaDTO]:
    """Computes deterministic sorted package version deltas between two lockfile contents."""
    old_entries, _ = parse_requirements_lock_entries(old_lock_text)
    new_entries, _ = parse_requirements_lock_entries(new_lock_text)

    old_map: Dict[str, ParsedLockEntryDTO] = {_normalize_pep503(e.package_name): e for e in old_entries}
    new_map: Dict[str, ParsedLockEntryDTO] = {_normalize_pep503(e.package_name): e for e in new_entries}

    deltas: List[LockPackageDeltaDTO] = []
    for norm_name in sorted(set(old_map.keys()) | set(new_map.keys())):
        old_e = old_map.get(norm_name)
        new_e = new_map.get(norm_name)
        if old_e is None and new_e is not None:
            deltas.append(
                LockPackageDeltaDTO(
                    package_name=new_e.package_name,
                    old_version=None,
                    new_version=new_e.version,
                    change_kind="added",
                )
            )
        elif new_e is None and old_e is not None:
            deltas.append(
                LockPackageDeltaDTO(
                    package_name=old_e.package_name,
                    old_version=old_e.version,
                    new_version=None,
                    change_kind="removed",
                )
            )
        elif old_e is not None and new_e is not None and old_e.version != new_e.version:
            kind = "upgraded" if _version_sort_key(new_e.version) > _version_sort_key(old_e.version) else "downgraded"
            deltas.append(
                LockPackageDeltaDTO(
                    package_name=new_e.package_name,
                    old_version=old_e.version,
                    new_version=new_e.version,
                    change_kind=kind,
                )
            )
    return deltas


def parse_pip_audit_json(
    raw_json: str,
) -> Tuple[int, Tuple[str, ...]]:
    """Parses `pip-audit -f json` stdout into `(scanned_packages, sorted_unique_vuln_ids)`."""
    try:
        payload = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid pip-audit JSON payload: {exc}") from exc

    if not isinstance(payload, dict) or not isinstance(payload.get("dependencies"), list):
        raise ValueError("pip-audit JSON payload must be an object containing a 'dependencies' list.")

    deps = payload["dependencies"]
    vuln_ids: set[str] = set()
    for dep in deps:
        if not isinstance(dep, dict):
            continue
        vulns = dep.get("vulns")
        if not isinstance(vulns, list):
            continue
        for vuln in vulns:
            if isinstance(vuln, dict) and isinstance(vuln.get("id"), str) and vuln["id"].strip():
                vuln_ids.add(vuln["id"].strip())
    return len(deps), tuple(sorted(vuln_ids))


def _extract_apt_pins_from_segment(
    seg: str,
    start_line: int,
    base_digest: Optional[str],
) -> List[AptPinInventoryItemDTO]:
    seg_clean = re.sub(r"^RUN\s+", "", seg.strip())
    if not re.match(r"^apt-get\s+.*\binstall\b", seg_clean):
        return []
    tokens = seg_clean.split()
    try:
        install_idx = tokens.index("install")
    except ValueError:
        return []

    found: List[AptPinInventoryItemDTO] = []
    for tok in tokens[install_idx + 1 :]:
        if tok.startswith("-") or tok.startswith("$") or "=" not in tok or not _APT_PKG_RE.match(tok):
            continue
        pkg_name, pinned_ver = tok.split("=", 1)
        if not pinned_ver:
            continue
        found.append(
            AptPinInventoryItemDTO(
                package_name=pkg_name,
                pinned_version=pinned_ver,
                line_no=start_line,
                base_image_digest=base_digest,
            )
        )
    return found


def extract_dockerfile_apt_inventory(
    dockerfile_text: str,
) -> List[AptPinInventoryItemDTO]:
    """Extracts pinned `pkg=version` entries and base `FROM ...@sha256:` digest from Dockerfile."""
    base_digest: Optional[str] = None
    items: List[AptPinInventoryItemDTO] = []
    raw_lines = dockerfile_text.splitlines()
    idx = 0
    while idx < len(raw_lines):
        stripped = raw_lines[idx].strip()
        if not stripped or stripped.startswith("#"):
            idx += 1
            continue
        m_from = _FROM_DIGEST_RE.match(stripped)
        if m_from and base_digest is None:
            base_digest = m_from.group(1)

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

        for seg in re.split(r"\s*(?:&&|\|\||;)\s*", full_cmd):
            items.extend(_extract_apt_pins_from_segment(seg, start_line, base_digest))
    return items


def refresh_universal_lockfile(
    input_path: str,
    lockfile_path: str,
    uv_executable: str = "uv",
    python_version: str = "3.10",
    preserve_header: bool = True,
    timeout_sec: float = 120.0,
) -> Tuple[str, List[LockPackageDeltaDTO]]:
    """Invokes `uv pip compile --universal --generate-hashes` to produce cross-platform lockfile text."""
    if not input_path or not os.path.isfile(input_path):
        raise FileNotFoundError(f"Input requirements file not found: {input_path}")

    old_text = ""
    if lockfile_path and os.path.isfile(lockfile_path):
        with open(lockfile_path, "r", encoding="utf-8") as fh:
            old_text = fh.read()

    cmd = [
        uv_executable,
        "pip",
        "compile",
        "--universal",
        "--generate-hashes",
        "--python-version",
        python_version,
        "--no-header",
        input_path,
    ]
    try:
        proc = subprocess.run(  # Verified hermetic uv executable (owner:@TeeVee98 review:2027-06-30)  # nosec B603
            cmd,
            capture_output=True,
            text=True,
            check=False,
            shell=False,
            timeout=timeout_sec,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"uv pip compile timed out after {timeout_sec}s for {input_path}") from exc

    if proc.returncode != 0:
        err_msg = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"uv pip compile failed (exit {proc.returncode}): {err_msg}")

    compiled_body = proc.stdout.strip()
    if preserve_header and old_text:
        header_lines = _extract_header_lines(old_text)
        if header_lines and header_lines[-1].strip() != "":
            header_lines.append("")
        rendered = "\n".join(header_lines) + ("\n" if header_lines else "") + compiled_body + "\n"
    else:
        rendered = compiled_body + "\n"

    entries, parse_findings = parse_requirements_lock_entries(rendered)
    if parse_findings or not entries:
        msgs = "; ".join(f.message for f in parse_findings) if parse_findings else "empty compiled lockfile"
        raise ValueError(f"Compiled lockfile failed validation: {msgs}")
    missing_hashes = [e.package_name for e in entries if not e.hashes or e.invalid_hashes]
    if missing_hashes:
        raise ValueError(f"Compiled lockfile contains entries without valid sha256 hashes: {', '.join(missing_hashes)}")

    deltas = compute_lockfile_deltas(old_text, rendered)
    return rendered, deltas


def render_refresh_pr_markdown(
    reports: Sequence[LockfileRefreshReportDTO],
    apt_pins: Sequence[AptPinInventoryItemDTO],
) -> Tuple[Tuple[str, ...], str]:
    """Builds PR labels (`('dependencies',)` or `('dependencies', 'security')`) and Markdown body."""
    fixed_cves: List[str] = []
    remaining_cves: List[str] = []
    for rep in reports:
        if rep.cve_summary is not None:
            fixed_cves.extend(rep.cve_summary.fixed_cve_ids)
            remaining_cves.extend(rep.cve_summary.remaining_cve_ids)

    unique_fixed = sorted(set(fixed_cves))
    unique_remaining = sorted(set(remaining_cves))
    labels: Tuple[str, ...] = ("dependencies", "security") if unique_fixed else ("dependencies",)

    lines: List[str] = [
        "## Weekly Hermetic Lockfile & CVE Refresh",
        "",
        "Automated cross-platform lockfile refresh generated via locked `uv pip compile --universal --generate-hashes` and audited with `lockfile_hash_auditor.py` + `pip-audit`.",
        "",
    ]

    if unique_fixed or unique_remaining:
        lines.append("### CVE Remediation (`pip-audit`)")
        lines.append(f"- **Fixed CVEs ({len(unique_fixed)}):** {', '.join(f'`{c}`' for c in unique_fixed) if unique_fixed else 'None'}")
        lines.append(
            f"- **Remaining CVEs ({len(unique_remaining)}):** {', '.join(f'`{c}`' for c in unique_remaining) if unique_remaining else 'None'}"
        )
        lines.append("")

    lines.append("### Python Lockfile Package Deltas")
    any_deltas = False
    for rep in reports:
        if not rep.package_deltas:
            continue
        any_deltas = True
        lines.append(f"#### `{rep.lockfile_path}`")
        lines.append("| Package | Change | Old Version | New Version |")
        lines.append("|---|---|---|---|")
        for delta in rep.package_deltas:
            old_v = delta.old_version or "-"
            new_v = delta.new_version or "-"
            lines.append(f"| `{delta.package_name}` | `{delta.change_kind}` | `{old_v}` | `{new_v}` |")
        lines.append("")
    if not any_deltas:
        lines.append("No Python package changes detected.")
        lines.append("")

    lines.append("### Dockerfile Apt-Pin Manual Review Inventory")
    if apt_pins:
        base_digest = apt_pins[0].base_image_digest or "unpinned"
        lines.append(f"- **Base Image Digest:** `{base_digest}`")
        lines.append("- **Policy:** Apt-get pins remain manually curated to preserve Debian Bookworm / Chromium ABI stability.")
        lines.append("")
        lines.append("| Package | Pinned Version | Dockerfile Line |")
        lines.append("|---|---|---|")
        for pin in apt_pins:
            lines.append(f"| `{pin.package_name}` | `{pin.pinned_version}` | L{pin.line_no} |")
        lines.append("")
    else:
        lines.append("No pinned `apt-get` packages reported.")
        lines.append("")

    return labels, "\n".join(lines)


def _build_cve_summary(
    audit_before_path: Optional[str],
    audit_after_path: Optional[str],
) -> Optional[CveAuditSummaryDTO]:
    if not audit_before_path and not audit_after_path:
        return None
    before_ids: Tuple[str, ...] = ()
    after_ids: Tuple[str, ...] = ()
    scanned = 0
    if audit_before_path:
        with open(audit_before_path, "r", encoding="utf-8") as fh:
            scanned_b, before_ids = parse_pip_audit_json(fh.read())
            scanned = max(scanned, scanned_b)
    if audit_after_path:
        with open(audit_after_path, "r", encoding="utf-8") as fh:
            scanned_a, after_ids = parse_pip_audit_json(fh.read())
            scanned = scanned_a
    before_set = set(before_ids)
    after_set = set(after_ids)
    fixed = tuple(sorted(before_set - after_set))
    remaining = tuple(sorted(after_set))
    return CveAuditSummaryDTO(
        scanned_packages=scanned,
        vulnerabilities_before=len(before_set),
        vulnerabilities_after=len(after_set),
        fixed_cve_ids=fixed,
        remaining_cve_ids=remaining,
        audit_available=True,
    )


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
        "--refresh",
        action="store_true",
        help="Compile and refresh a cross-platform lockfile via uv pip compile --universal --generate-hashes",
    )
    parser.add_argument(
        "--input",
        default=None,
        help="Input requirements file for --refresh (e.g. requirements-dev.txt or .github/release-tools/pyinstaller.in)",
    )
    parser.add_argument(
        "--python-version",
        default="3.10",
        help="Minimum target Python version passed to uv pip compile during --refresh",
    )
    parser.add_argument(
        "--uv-bin",
        default="uv",
        help="Path or executable name for uv during --refresh",
    )
    parser.add_argument(
        "--audit-before",
        default=None,
        help="Optional path to pip-audit -f json output captured before refresh",
    )
    parser.add_argument(
        "--audit-after",
        default=None,
        help="Optional path to pip-audit -f json output captured after refresh",
    )
    parser.add_argument(
        "--pr-body-out",
        default=None,
        help="Optional path to write rendered Markdown PR body for --refresh",
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="With --generate or --refresh, overwrite --lockfile in place instead of printing to stdout",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=10.0,
        help="Per-package HTTP timeout (or uv compile timeout when >= 10s) in seconds",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    try:
        if args.refresh:
            if not args.input:
                raise ValueError("--refresh requires --input <requirements_file>")
            prior_text = ""
            if os.path.isfile(args.lockfile):
                with open(args.lockfile, "r", encoding="utf-8") as fh:
                    prior_text = fh.read()
            compile_timeout = max(float(args.timeout), 120.0) if args.timeout == 10.0 else float(args.timeout)
            rendered, deltas = refresh_universal_lockfile(
                input_path=args.input,
                lockfile_path=args.lockfile,
                uv_executable=args.uv_bin,
                python_version=args.python_version,
                preserve_header=True,
                timeout_sec=compile_timeout,
            )
            changed = rendered != prior_text
            if args.write and changed:
                with open(args.lockfile, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(rendered)

            apt_pins: List[AptPinInventoryItemDTO] = []
            if args.dockerfile:
                if not os.path.isfile(args.dockerfile):
                    raise FileNotFoundError(f"Dockerfile not found: {args.dockerfile}")
                with open(args.dockerfile, "r", encoding="utf-8") as dfh:
                    apt_pins = extract_dockerfile_apt_inventory(dfh.read())

            cve_summary = _build_cve_summary(args.audit_before, args.audit_after)
            draft_report = LockfileRefreshReportDTO(
                passed=True,
                lockfile_path=args.lockfile,
                changed=changed,
                package_deltas=deltas,
                cve_summary=cve_summary,
                apt_pins=apt_pins,
            )
            labels, pr_markdown = render_refresh_pr_markdown([draft_report], apt_pins)
            final_report = LockfileRefreshReportDTO(
                passed=True,
                lockfile_path=args.lockfile,
                changed=changed,
                package_deltas=deltas,
                cve_summary=cve_summary,
                apt_pins=apt_pins,
                pr_labels=labels,
            )
            if args.pr_body_out:
                with open(args.pr_body_out, "w", encoding="utf-8", newline="\n") as pfh:
                    pfh.write(pr_markdown)

            if args.json:
                print(json.dumps(final_report.to_dict(), indent=2))
            else:
                print(
                    f"[OK] Refreshed {args.lockfile}: changed={changed}, deltas={len(deltas)}, labels={','.join(labels)}"
                )
            return 0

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
    except (FileNotFoundError, ValueError, RuntimeError, urllib.error.URLError, OSError) as exc:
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
