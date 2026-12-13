#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/core/generate_homebrew_formula.py — Fail-Closed Multi-Arch Homebrew Formula Generator
--------------------------------------------------------------------------------------------
Generates and verifies a canonical Ruby Homebrew Formula (`Formula/synapse-hub.rb`)
pointing directly at SLSA-attested Standalone Binaries on GitHub Releases:
  - macOS ARM64 (`synapse-macos-arm64`)
  - macOS Intel (`synapse-macos-x64`)
  - Linux ARM64 (`synapse-linux-arm64`)
  - Linux x64   (`synapse-linux-x64`)

Usage:
  python3 tools/core/generate_homebrew_formula.py --version 5.6.0 --checksums dist/bin/SHA256SUMS.txt --output dist/Formula/synapse-hub.rb --verify --json
  python3 tools/core/generate_homebrew_formula.py --version 5.6.0 --bin-dir dist/bin --write-checksums dist/bin/SHA256SUMS.txt --output dist/Formula/synapse-hub.rb --json
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Dict, List, Optional, Sequence, Tuple

SEMVER_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?$")
SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
SAFE_REPO_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$")

REQUIRED_UNIX_ASSETS: Tuple[Tuple[str, str], ...] = (
    ("macos-arm64", "synapse-macos-arm64"),
    ("macos-x64", "synapse-macos-x64"),
    ("linux-arm64", "synapse-linux-arm64"),
    ("linux-x64", "synapse-linux-x64"),
)


@dataclass(frozen=True)
class HomebrewFormulaInputDTO:
    """Validated inputs for generating Formula/synapse-hub.rb."""

    version: str
    repo_slug: str
    checksums_by_asset: Dict[str, str]
    homepage: str = "https://teevee98.github.io/Synapse-Hub/"


@dataclass(frozen=True)
class HomebrewFormulaResultDTO:
    """Observable verification receipt for a generated Homebrew Formula."""

    formula_path: str
    version: str
    platforms_included: Tuple[str, ...]
    ruby_syntax_verified: bool


def normalize_version(raw_version: str) -> str:
    """Normalizes a tag or version string (strips leading 'v') and enforces strict SemVer."""
    ver = (raw_version or "").strip()
    if ver.startswith("v"):
        ver = ver[1:]
    if not SEMVER_RE.fullmatch(ver):
        raise ValueError(f"Invalid SemVer version: {raw_version!r}")
    return ver


def compute_sha256_file(file_path: Path) -> str:
    """Computes lowercase 64-hex SHA-256 digest of a binary file."""
    h = hashlib.sha256()
    with open(file_path, "rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_checksums_file(checksums_path: Path) -> Dict[str, str]:
    """Parses GNU coreutils / shasum `SHA256SUMS.txt` lines (`<sha256>  <filename>`)."""
    if not checksums_path.is_file():
        raise ValueError(f"Checksums file not found: {checksums_path}")
    mapping: Dict[str, str] = {}
    for line_no, raw in enumerate(checksums_path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 2:
            raise ValueError(f"Malformed checksum line {line_no}: {raw!r}")
        digest = parts[0].strip().lower()
        asset_name = os.path.basename(parts[-1].strip().lstrip("*"))
        if not SHA256_HEX_RE.fullmatch(digest):
            raise ValueError(f"Invalid SHA-256 digest on line {line_no} for {asset_name}: {digest!r}")
        mapping[asset_name] = digest
    return mapping


def collect_checksums_from_bin_dir(bin_dir: Path, write_sums_path: Optional[Path] = None) -> Dict[str, str]:
    """Computes SHA-256 digests for all synapse-* standalone binaries in bin_dir."""
    if not bin_dir.is_dir():
        raise ValueError(f"Binary directory not found: {bin_dir}")
    mapping: Dict[str, str] = {}
    for entry in sorted(bin_dir.iterdir()):
        if entry.is_file() and entry.name.startswith("synapse-") and not entry.name.endswith(".sha256"):
            mapping[entry.name] = compute_sha256_file(entry)
    if write_sums_path is not None:
        write_sums_path.parent.mkdir(parents=True, exist_ok=True)
        lines = [f"{digest}  {name}" for name, digest in sorted(mapping.items())]
        write_sums_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return mapping


def build_homebrew_formula_source(formula_input: HomebrewFormulaInputDTO) -> Tuple[str, Tuple[str, ...]]:
    """Validates inputs fail-closed and returns (ruby_formula_source, platforms_included)."""
    ver = normalize_version(formula_input.version)
    slug = (formula_input.repo_slug or "").strip()
    if not SAFE_REPO_SLUG_RE.fullmatch(slug) or ".." in slug:
        raise ValueError(f"Invalid GitHub repository slug: {formula_input.repo_slug!r}")
    homepage = (formula_input.homepage or "").strip()
    if not homepage.startswith("https://"):
        raise ValueError(f"Homepage must be an HTTPS URL: {homepage!r}")

    missing: List[str] = []
    validated: Dict[str, str] = {}
    for _plat, asset_name in REQUIRED_UNIX_ASSETS:
        digest = str(formula_input.checksums_by_asset.get(asset_name, "")).strip().lower()
        if not digest:
            missing.append(asset_name)
            continue
        if not SHA256_HEX_RE.fullmatch(digest):
            raise ValueError(f"Invalid 64-hex SHA-256 digest for {asset_name}: {digest!r}")
        validated[asset_name] = digest

    if missing:
        raise ValueError(f"Missing required Unix standalone binary digest(s): {', '.join(missing)}")

    base_url = f"https://github.com/{slug}/releases/download/v{ver}"
    ruby_src = f'''# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/{slug})

class SynapseHub < Formula
  desc "Enterprise AI Agent QA Hub: 51 Skills, 11 DoD Quality Gates, SARIF & MCP"
  homepage "{homepage}"
  version "{ver}"
  license "MIT"

  on_macos do
    on_arm do
      url "{base_url}/synapse-macos-arm64"
      sha256 "{validated['synapse-macos-arm64']}"
    end

    on_intel do
      url "{base_url}/synapse-macos-x64"
      sha256 "{validated['synapse-macos-x64']}"
    end
  end

  on_linux do
    on_arm do
      url "{base_url}/synapse-linux-arm64"
      sha256 "{validated['synapse-linux-arm64']}"
    end

    on_intel do
      url "{base_url}/synapse-linux-x64"
      sha256 "{validated['synapse-linux-x64']}"
    end
  end

  def install
    binary_name = if OS.mac?
      Hardware::CPU.arm? ? "synapse-macos-arm64" : "synapse-macos-x64"
    else
      Hardware::CPU.arm? ? "synapse-linux-arm64" : "synapse-linux-x64"
    end

    bin.install binary_name => "synapse"
    bin.install_symlink "synapse" => "synapse-hub"
    bin.install_symlink "synapse" => "agent-qa"
  end

  test do
    assert_match version.to_s, shell_output("#{{bin}}/synapse version")
  end
end
'''
    platforms = tuple(plat for plat, _ in REQUIRED_UNIX_ASSETS)
    return ruby_src, platforms


def verify_ruby_syntax(formula_path: Path) -> bool:
    """Verifies Ruby syntax via `ruby -c` when Ruby is available on PATH."""
    ruby_bin = shutil.which("ruby")
    if not ruby_bin:
        return False
    proc = subprocess.run(
        [ruby_bin, "-c", str(formula_path)],
        capture_output=True,
        text=True,
        timeout=10.0,
        check=False,
    )
    if proc.returncode != 0:
        raise ValueError(f"Ruby syntax check failed for {formula_path}: {proc.stderr.strip()}")
    return True


def render_homebrew_formula(
    formula_input: HomebrewFormulaInputDTO,
    output_path: str,
    verify: bool = True,
) -> HomebrewFormulaResultDTO:
    """Renders and validates a multi-arch macOS/Linux Homebrew Ruby Formula from verified SHA-256 digests."""
    if not output_path or not str(output_path).strip():
        raise ValueError("output_path must be a non-empty file path")

    ruby_src, platforms = build_homebrew_formula_source(formula_input)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(ruby_src, encoding="utf-8")

    ruby_ok = verify_ruby_syntax(out) if verify else False
    return HomebrewFormulaResultDTO(
        formula_path=str(out),
        version=normalize_version(formula_input.version),
        platforms_included=platforms,
        ruby_syntax_verified=ruby_ok,
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Generate & verify Synapse Hub Homebrew Formula")
    parser.add_argument("--version", required=True, help="Release SemVer version (e.g. 5.6.0 or v5.6.0)")
    parser.add_argument("--repo", default="TeeVee98/Synapse-Hub", help="GitHub owner/repo slug")
    parser.add_argument("--homepage", default="https://teevee98.github.io/Synapse-Hub/", help="Formula homepage HTTPS URL")
    parser.add_argument("--checksums", default=None, help="Path to SHA256SUMS.txt file")
    parser.add_argument("--bin-dir", default=None, help="Directory containing standalone synapse-* binaries")
    parser.add_argument("--write-checksums", default=None, help="Optional output path to write computed SHA256SUMS.txt")
    parser.add_argument("--output", default="dist/Formula/synapse-hub.rb", help="Output path for Ruby Formula")
    parser.add_argument("--verify", action="store_true", help="Run ruby -c syntax check when ruby is installed")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Print JSON summary to stdout")
    args = parser.parse_args(argv)

    if args.checksums:
        checksums = parse_checksums_file(Path(args.checksums))
    elif args.bin_dir:
        write_sums = Path(args.write_checksums) if args.write_checksums else None
        checksums = collect_checksums_from_bin_dir(Path(args.bin_dir), write_sums_path=write_sums)
    else:
        raise ValueError("Either --checksums or --bin-dir must be provided")

    dto = HomebrewFormulaInputDTO(
        version=args.version,
        repo_slug=args.repo,
        checksums_by_asset=checksums,
        homepage=args.homepage,
    )
    result = render_homebrew_formula(dto, args.output, verify=args.verify)
    if args.as_json:
        print(json.dumps(asdict(result), indent=2))
    else:
        print(
            f"[HOMEBREW FORMULA] Generated {result.formula_path} for v{result.version} "
            f"({', '.join(result.platforms_included)})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
