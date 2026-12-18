#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/validate_skills_schema.py — Standalone Skill Schema & Policy Validator
Validates all skills against:
  - Layer 1: Upstream Schema Conformance (Agent Skills Specification v1.0)
  - Layer 2: Synapse Policy Extensions (Policies, 5 Sections, Code Blocks, Links & Pinning)
"""
import os
import io
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:  # synapse-ignore: SWALLOWED_EXCEPTION
    pass


import sys
import re
import json
import argparse
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Dict, Any, List, Literal, Tuple, Optional, TypedDict

# Enforce UTF-8 stdout encoding for Windows console compatibility
if isinstance(sys.stdout, io.TextIOWrapper):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if isinstance(sys.stderr, io.TextIOWrapper):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ALLOWED_CATEGORIES = {
    "test_automation_and_execution",
    "architecture_and_analysis",
    "verification_and_resilience",
    "context_and_optimization",
}

ALLOWED_POLICIES = {
    "network": {"none", "localhost-only", "sandbox-only"},
    "shell": {"none", "read-only", "workspace-sandbox"},
    "filesystem": {"read-only", "workspace-sandbox"},
}

SEMVER_REGEX = re.compile(r"^\d+\.\d+\.\d+$")
SKILL_NAME_REGEX = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
MD_LINK_REGEX = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
GITHUB_ACTION_REGEX = re.compile(r"uses:\s*actions/([a-zA-Z0-9_-]+)@([^\s#]+)")
COMMIT_SHA_40_REGEX = re.compile(r"^[0-9a-f]{40}$")

# Unproven quantitative / superlative claims patterns
UNPROVEN_CLAIMS_PATTERNS = [
    re.compile(r"98%\s+of\s+all\s+risky\s+logic", re.IGNORECASE),
    re.compile(r"80%\s+of\s+daily\s+test\s+automation\s+defects", re.IGNORECASE),
    re.compile(r"100%\s+selector\s+hit\s+rate", re.IGNORECASE),
    re.compile(r"100%\s+in\s+200ms", re.IGNORECASE),
    re.compile(r"Infinite\s+CI/CD\s+replays\s+with\s+0\s+LLM\s+Tokens", re.IGNORECASE),
    re.compile(r"100%\s+stable\s+tests\s*\(Zero\s+Flaky\s+Disruptions\)", re.IGNORECASE),
]

REQUIRED_SECTION_PATTERNS = [
    (1, re.compile(r"^##\s+1\.\s+Trigger\s*&\s*Activation", re.IGNORECASE | re.MULTILINE), "1. Trigger & Activation ('Use when...')"),
    (2, re.compile(r"^##\s+2\.\s+Non-Goals?\s*&\s*Boundary\s*Constraints?", re.IGNORECASE | re.MULTILINE), "2. Non-Goals & Boundary Constraints"),
    (3, re.compile(r"^##\s+3\.\s+Ordered\s+Execution\s+Workflow", re.IGNORECASE | re.MULTILINE), "3. Ordered Execution Workflow"),
    (4, re.compile(r"^##\s+4\.\s+Verification\s+Points?\s*&\s*DoD", re.IGNORECASE | re.MULTILINE), "4. Verification Points & DoD"),
    (5, re.compile(r"^##\s+5\.\s+Handoff\s+Protocol", re.IGNORECASE | re.MULTILINE), "5. Handoff Protocol"),
]

# Backtick reference path pattern: matches backtick paths like `dir/file.ext` or `reports/file.json`
BACKTICK_PATH_REGEX = re.compile(r"`([a-zA-Z0-9_.-]+/[a-zA-Z0-9_./-]+\.[a-zA-Z0-9_-]+)`")
ISO_DATE_REGEX = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DEFAULT_FRESHNESS_TTL_DAYS = 90

FreshnessStatus = Literal["fresh", "stale", "untracked", "invalid"]


@dataclass(frozen=True)
class SkillFreshnessReportDTO:
    skill_id: str
    skill_path: str
    baseline_version: Optional[str]
    last_verified: Optional[str]
    freshness_ttl_days: Optional[int]
    days_since_verified: Optional[int]
    status: FreshnessStatus
    errors: Tuple[str, ...] = ()


def _parse_freshness_ttl_days(raw_ttl: Any) -> Tuple[Optional[int], Optional[str]]:
    if raw_ttl is None:
        return None, None
    if isinstance(raw_ttl, bool):
        return None, "Invalid 'freshness_ttl_days': boolean values are not permitted"
    if isinstance(raw_ttl, int):
        if raw_ttl <= 0:
            return None, f"Invalid 'freshness_ttl_days': must be a positive integer > 0, got {raw_ttl}"
        return raw_ttl, None
    if isinstance(raw_ttl, str) and raw_ttl.strip().isdigit():
        parsed_ttl = int(raw_ttl.strip())
        if parsed_ttl <= 0:
            return None, f"Invalid 'freshness_ttl_days': must be a positive integer > 0, got {parsed_ttl}"
        return parsed_ttl, None
    return None, f"Invalid 'freshness_ttl_days': expected positive integer, got {raw_ttl!r}"


def _parse_last_verified_date(raw_verified: Any, ref_day: date) -> Tuple[Optional[str], Optional[int], Optional[str]]:
    if raw_verified is None:
        return None, None, None
    parsed_verified: Optional[date] = None
    last_verified_str: Optional[str] = None
    if isinstance(raw_verified, date):
        parsed_verified = raw_verified
        last_verified_str = raw_verified.isoformat()
    elif isinstance(raw_verified, str):
        cleaned_date = raw_verified.strip().strip("\"'")
        if not ISO_DATE_REGEX.match(cleaned_date):
            return None, None, f"Invalid 'last_verified' date '{raw_verified}': expected YYYY-MM-DD"
        try:
            parsed_verified = date.fromisoformat(cleaned_date)
            last_verified_str = cleaned_date
        except ValueError:
            return None, None, f"Invalid 'last_verified' calendar date '{raw_verified}'"
    else:
        return None, None, f"Invalid 'last_verified' type: expected YYYY-MM-DD string, got {type(raw_verified).__name__}"

    delta_days = (ref_day - parsed_verified).days
    if delta_days < 0:
        return (
            last_verified_str,
            None,
            f"Invalid 'last_verified' date '{last_verified_str}': cannot be in the future relative to {ref_day.isoformat()}",
        )
    return last_verified_str, delta_days, None


def validate_skill_freshness_metadata(
    skill_data: Dict[str, Any],
    skill_path: str,
    reference_date: Optional[str] = None,
) -> SkillFreshnessReportDTO:
    """Validates optional skill freshness frontmatter and computes TTL staleness.

    Optional frontmatter keys:
      - ``baseline_version``: non-empty string identifying the upstream baseline
      - ``last_verified``: ISO-8601 date ``YYYY-MM-DD`` (must not be in the future)
      - ``freshness_ttl_days``: positive integer > 0 (defaults to 90 if ``last_verified`` is set)
      - ``upstream_refs``: list of HTTPS URLs backing this skill

    Skills omitting all freshness keys return ``status='untracked'`` with zero errors.
    """
    skill_id = str(skill_data.get("name") or Path(skill_path).parent.name)
    freshness_keys = ("baseline_version", "last_verified", "freshness_ttl_days", "upstream_refs")
    if not any(k in skill_data and skill_data.get(k) is not None for k in freshness_keys):
        return SkillFreshnessReportDTO(
            skill_id=skill_id,
            skill_path=str(skill_path),
            baseline_version=None,
            last_verified=None,
            freshness_ttl_days=None,
            days_since_verified=None,
            status="untracked",
            errors=(),
        )

    errors: List[str] = []
    if reference_date is not None:
        if not isinstance(reference_date, str) or not ISO_DATE_REGEX.match(reference_date.strip()):
            raise ValueError(f"Invalid reference_date '{reference_date}'. Expected YYYY-MM-DD.")
        ref_day = date.fromisoformat(reference_date.strip())
    else:
        ref_day = date.today()

    baseline_raw = skill_data.get("baseline_version")
    baseline_version: Optional[str] = None
    if baseline_raw is not None:
        if not isinstance(baseline_raw, str) or not baseline_raw.strip():
            errors.append("Invalid 'baseline_version': must be a non-empty string")
        else:
            baseline_version = baseline_raw.strip()

    raw_refs = skill_data.get("upstream_refs")
    if raw_refs is not None and not isinstance(raw_refs, list):
        errors.append(f"Invalid 'upstream_refs': expected list of HTTPS URLs, got {type(raw_refs).__name__}")
    elif isinstance(raw_refs, list):
        for ref in raw_refs:
            if not isinstance(ref, str) or not ref.strip().startswith("https://"):
                errors.append(f"Invalid 'upstream_refs' entry '{ref}': must start with 'https://'")

    ttl_days, ttl_err = _parse_freshness_ttl_days(skill_data.get("freshness_ttl_days"))
    if ttl_err:
        errors.append(ttl_err)

    last_verified_str, days_since_verified, verified_err = _parse_last_verified_date(
        skill_data.get("last_verified"),
        ref_day,
    )
    if verified_err:
        errors.append(verified_err)

    if errors:
        return SkillFreshnessReportDTO(
            skill_id=skill_id,
            skill_path=str(skill_path),
            baseline_version=baseline_version,
            last_verified=last_verified_str,
            freshness_ttl_days=ttl_days,
            days_since_verified=days_since_verified,
            status="invalid",
            errors=tuple(errors),
        )

    if days_since_verified is None:
        return SkillFreshnessReportDTO(
            skill_id=skill_id,
            skill_path=str(skill_path),
            baseline_version=baseline_version,
            last_verified=None,
            freshness_ttl_days=ttl_days,
            days_since_verified=None,
            status="untracked",
            errors=(),
        )

    effective_ttl = ttl_days if ttl_days is not None else DEFAULT_FRESHNESS_TTL_DAYS
    status: FreshnessStatus = "stale" if days_since_verified > effective_ttl else "fresh"
    return SkillFreshnessReportDTO(
        skill_id=skill_id,
        skill_path=str(skill_path),
        baseline_version=baseline_version,
        last_verified=last_verified_str,
        freshness_ttl_days=effective_ttl,
        days_since_verified=days_since_verified,
        status=status,
        errors=(),
    )


@dataclass
class CodeBlockInfo:
    language: str
    classification: str  # "runnable" | "pseudocode" | "illustrative" | "unclassified"
    code: str
    start_line: int
    has_prerequisites: bool = False
    has_test_data: bool = False
    has_expected_output: bool = False


def classify_code_blocks(file_content: str) -> List[CodeBlockInfo]:
    """
    Parses markdown content and extracts all fenced code blocks with language,
    classification (runnable, pseudocode, illustrative), and metadata.
    """
    blocks: List[CodeBlockInfo] = []
    lines = file_content.splitlines()
    in_block = False
    current_lang = ""
    current_lines: List[str] = []
    block_start_line = 0
    preceding_comment_classification: Optional[str] = None
    preceding_comment_line = -10

    for idx, line in enumerate(lines, 1):
        stripped = line.strip()

        # Check for HTML comment classification tag immediately preceding code block
        comment_match = re.search(
            r"<!--\s*classification:\s*(runnable|pseudocode|illustrative)\s*-->",
            stripped,
            re.IGNORECASE,
        )
        if comment_match:
            preceding_comment_classification = comment_match.group(1).lower()
            preceding_comment_line = idx
            continue

        if stripped.startswith("```"):
            if not in_block:
                # Starting a code block
                in_block = True
                current_lang = stripped[3:].strip()
                current_lines = []
                block_start_line = idx
            else:
                # Ending a code block
                in_block = False
                code_text = "\n".join(current_lines)

                # Determine classification
                classification = "unclassified"
                # 1. Check preceding HTML comment if it was within 2 lines
                if preceding_comment_classification and (block_start_line - preceding_comment_line <= 2):
                    classification = preceding_comment_classification

                # 2. Check if first few lines inside code block specify classification
                if classification == "unclassified":
                    for c_line in current_lines[:3]:
                        inline_match = re.search(
                            r"(?:#|//|--|<!--)\s*classification:\s*(runnable|pseudocode|illustrative)",
                            c_line,
                            re.IGNORECASE,
                        )
                        if inline_match:
                            classification = inline_match.group(1).lower()
                            break

                # 3. Check runnable metadata
                has_prereq = bool(
                    re.search(r"(?i)(?:#|//|--)\s*(?:prerequisites?|requirements?):", code_text)
                )
                has_data = bool(
                    re.search(
                        r"(?i)(?:#|//|--)\s*(?:test\s*data|sample\s*payload|seed\s*data|sample\s*data):",
                        code_text,
                    )
                )
                has_output = bool(
                    re.search(
                        r"(?i)(?:#|//|--)\s*(?:expected\s*output|expected\s*result|expected\s*response):",
                        code_text,
                    )
                )

                blocks.append(
                    CodeBlockInfo(
                        language=current_lang,
                        classification=classification,
                        code=code_text,
                        start_line=block_start_line,
                        has_prerequisites=has_prereq,
                        has_test_data=has_data,
                        has_expected_output=has_output,
                    )
                )

                # Reset preceding comment tracking
                preceding_comment_classification = None
                preceding_comment_line = -10
        elif in_block:
            current_lines.append(line)
        else:
            # If line is non-empty and not a comment, invalidate distant preceding comment
            if stripped and not comment_match:
                if idx - preceding_comment_line > 2:
                    preceding_comment_classification = None

    return blocks


try:
    from tools.core.frontmatter_parser import parse_yaml_frontmatter as parse_yaml_frontmatter  # noqa: E402, F401
except ImportError:

    # BEGIN generated catalog helpers (sync_catalog_fallback.py)
    def _scalar(value: str) -> str:
        """Read a single catalog scalar, retaining URL fragments and quoted comments."""
        if value.startswith('"'):
            match = re.fullmatch(r'("(?:[^"\\]|\\.)*")(?:\s+#.*)?', value)
            if not match:
                raise ValueError("invalid double-quoted scalar")
            return str(json.loads(match.group(1)))
        if value.startswith("'"):
            match = re.fullmatch(r"'((?:[^']|'')*)'(?:\s+#.*)?", value)
            if not match:
                raise ValueError("invalid single-quoted scalar")
            return match.group(1).replace("''", "'")
        comment = re.search(r"\s+#", value)
        plain = value[:comment.start()] if comment else value
        if not plain or plain.startswith("#") or re.search(r":(?:\s|$)", plain):
            raise ValueError("expected a scalar, quote text containing ': '")
        return plain

    def _catalog_value(key: str, value: str) -> object:
        if value.startswith("["):
            match = re.fullmatch(r"\[(.*)\](?:\s+#.*)?", value)
            if not match:
                raise ValueError("invalid inline list")
            items = match.group(1).strip()
            result = []
            while items:
                token = re.match(r"""("(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^'",][^,]*)\s*(?:,|$)""", items)
                if not token:
                    raise ValueError("invalid inline list item")
                result.append(_scalar(token.group(1).strip()))
                items = items[token.end():].lstrip()
            return result
        scalar = _scalar(value)
        if key == "freshness_ttl_days" and value.isdecimal():
            return int(scalar)
        return scalar

    def _parse_catalog(text: str) -> Dict[str, Any]:
        """Support top-level scalars, flat maps and ordered scalar lists only."""
        data: Dict[str, Any] = {}
        key = ""
        section = ""
        indent = None
        for number, raw in enumerate(text.splitlines(), start=2):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            try:
                if not raw[0].isspace():
                    indent = None
                    key, sep, value = line.partition(":")
                    key, value = key.strip(), value.strip()
                    if not sep or not key:
                        raise ValueError("expected a field and ':'")
                    if key in data:
                        raise ValueError("duplicate field")
                    if not value or value.startswith("#"):
                        section = key
                        data[key] = None
                    else:
                        section = ""
                        data[key] = _catalog_value(key, value)
                    continue

                if not section:
                    raise ValueError("unexpected indentation")
                prefix = raw[:len(raw) - len(raw.lstrip())]
                if indent is None:
                    indent = prefix
                if prefix != indent:
                    raise ValueError("inconsistent indentation")
                block = data[section]
                if line.startswith("- "):
                    if block is None:
                        block = data[section] = []
                    if not isinstance(block, list):
                        raise ValueError("mixed list and mapping")
                    block.append(_scalar(line[2:].strip()))
                else:
                    child, sep, value = line.partition(":")
                    if not sep or not child:
                        raise ValueError("expected a mapping entry or list item")
                    if block is None:
                        block = data[section] = {}
                    if not isinstance(block, dict):
                        raise ValueError("mixed list and mapping")
                    if child.strip() in block:
                        raise ValueError("duplicate mapping entry")
                    block[child.strip()] = _scalar(value.strip())
            except ValueError as exc:
                raise ValueError(f"Line {number} ({key}): {exc}") from exc
        if not data:
            raise ValueError("Expected a frontmatter mapping")
        return data
    # END generated catalog helpers

    def parse_yaml_frontmatter(content: str) -> Tuple[Optional[Dict[str, Any]], str, List[str]]:
        """Standalone fallback when validate_skills_schema.py is copied outside the repo tree."""
        if not content.startswith("---"):
            return None, "", ["File does not start with '---' delimiter on line 1"]
        match = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", content, re.DOTALL)
        if not match:
            return None, "", ["Frontmatter missing closing '---' delimiter"]
        fm_text, body = match.group(1), match.group(2)
        try:
            return _parse_catalog(fm_text), body, []
        except ValueError as exc:
            return None, "", [str(exc)]


class CatalogParity(TypedDict):
    """Comparable counters for both the installed and standalone validators."""

    checked_skills: int
    invalid_count: int
    passed: bool


def validate_skills_freshness(
    skills_dir: Path,
    reference_date: Optional[str] = None,
) -> Dict[str, Any]:
    """Scans all domain SKILL.md files under ``skills_dir`` and summarizes TTL freshness."""
    root = Path(skills_dir).resolve()
    skill_files = sorted(p for p in root.rglob("SKILL.md") if p.is_file())
    reports: List[SkillFreshnessReportDTO] = []
    for skill_md in skill_files:
        try:
            content = skill_md.read_text(encoding="utf-8")
        except OSError as exc:
            reports.append(
                SkillFreshnessReportDTO(
                    skill_id=skill_md.parent.name,
                    skill_path=str(skill_md),
                    baseline_version=None,
                    last_verified=None,
                    freshness_ttl_days=None,
                    days_since_verified=None,
                    status="invalid",
                    errors=(f"Unable to read skill file: {exc}",),
                )
            )
            continue
        skill_data, _, fm_errors = parse_yaml_frontmatter(content)
        if skill_data is None or fm_errors:
            reports.append(
                SkillFreshnessReportDTO(
                    skill_id=skill_md.parent.name,
                    skill_path=str(skill_md),
                    baseline_version=None,
                    last_verified=None,
                    freshness_ttl_days=None,
                    days_since_verified=None,
                    status="invalid",
                    errors=tuple(fm_errors or ["Missing frontmatter"]),
                )
            )
            continue
        reports.append(
            validate_skill_freshness_metadata(
                skill_data=skill_data,
                skill_path=str(skill_md),
                reference_date=reference_date,
            )
        )

    fresh_count = sum(1 for r in reports if r.status == "fresh")
    stale_count = sum(1 for r in reports if r.status == "stale")
    untracked_count = sum(1 for r in reports if r.status == "untracked")
    invalid_count = sum(1 for r in reports if r.status == "invalid")
    parity: CatalogParity = {
        "checked_skills": len(reports),
        "invalid_count": invalid_count,
        "passed": invalid_count == 0,
    }
    return {
        **parity,
        "fresh_count": fresh_count,
        "stale_count": stale_count,
        "untracked_count": untracked_count,
        "reports": [
            {
                "skill_id": r.skill_id,
                "skill_path": r.skill_path,
                "baseline_version": r.baseline_version,
                "last_verified": r.last_verified,
                "freshness_ttl_days": r.freshness_ttl_days,
                "days_since_verified": r.days_since_verified,
                "status": r.status,
                "errors": list(r.errors),
            }
            for r in reports
        ],
    }


def validate_upstream_schema(skill_data: Dict[str, Any], file_content: Optional[str] = None) -> Tuple[bool, List[str]]:
    """
    Layer 1: Upstream Schema Conformance (Agent Skills Specification v1.0).
    Validates name, description, and markdown AST heading structure.
    """
    errors: List[str] = []

    # 1. Name check
    name = skill_data.get("name")
    if not name or not str(name).strip():
        errors.append("Missing required field: 'name'")
    else:
        name_str = str(name).strip()
        if len(name_str) > 64:
            errors.append(f"Field 'name' length ({len(name_str)}) exceeds 64 characters")
        if not SKILL_NAME_REGEX.match(name_str):
            errors.append(f"Invalid 'name' format: '{name_str}' (must be lowercase alphanumeric + hyphens)")

    # 2. Description check
    desc = skill_data.get("description")
    if not desc or not str(desc).strip():
        errors.append("Missing required field: 'description'")
    else:
        desc_str = str(desc).strip()
        if len(desc_str) > 1024:
            errors.append(f"Description length ({len(desc_str)}) exceeds 1024 characters")
        if "use when" not in desc_str.lower():
            errors.append("Description missing mandatory activation trigger clause ('Use when...')")

    # 3. Heading check if content provided
    if file_content is not None:
        if not re.search(r"^##?\s+", file_content, re.MULTILINE):
            errors.append("Body missing standard markdown section headings ('## ...')")

    return (len(errors) == 0, errors)


def find_repo_root(start_path: Path) -> Path:
    """Finds repository root by searching for .git, pyproject.toml, or tools directory."""
    current = start_path.resolve()
    for parent in [current] + list(current.parents):
        if (parent / ".git").exists() or (parent / "pyproject.toml").exists() or (parent / "tools").exists():
            return parent
    return current.parents[3] if len(current.parents) >= 4 else current


def _validate_code_blocks_meta(file_content: str) -> List[str]:
    """Validates code block language tags, classifications, and runnable metadata."""
    errors: List[str] = []
    for b in classify_code_blocks(file_content):
        if not b.language.strip():
            errors.append(f"Line {b.start_line}: Code block missing language identifier tag (bare ```)")
            continue
        if b.language.lower() == "mermaid":
            continue
        if b.classification not in ("runnable", "pseudocode", "illustrative"):
            errors.append(
                f"Line {b.start_line}: Code block not classified. Must be tagged with "
                "<!-- classification: runnable -->, <!-- classification: pseudocode -->, "
                "or <!-- classification: illustrative -->"
            )
            continue
        if b.classification == "runnable":
            missing_meta = []
            if not b.has_prerequisites:
                missing_meta.append("# Prerequisites:")
            if not b.has_test_data:
                missing_meta.append("# Test Data:")
            if not b.has_expected_output:
                missing_meta.append("# Expected Output:")
            if missing_meta:
                errors.append(
                    f"Line {b.start_line}: Runnable code block missing required execution metadata: "
                    + ", ".join(missing_meta)
                )
    return errors


def validate_synapse_policy_extensions(
    skill_data: Dict[str, Any],
    file_content: str,
    file_path: str,
    check_links: bool = True,
) -> Tuple[bool, List[str]]:
    """
    Layer 2: Synapse Policy Extensions.
    Validates category, version, policies, examples/ directory, 5 required sections,
    code block classification, GitHub Actions SHA pinning, unproven claims heuristic,
    and link & backtick reference resolution.
    """
    errors: List[str] = []
    skill_file = Path(file_path).resolve()
    skill_dir = skill_file.parent
    repo_root = find_repo_root(skill_dir)

    # 1. Category check
    category = skill_data.get("category")
    if not category:
        errors.append("Missing required field: 'category'")
    elif category not in ALLOWED_CATEGORIES:
        errors.append(f"Invalid category '{category}'. Must be one of: {sorted(ALLOWED_CATEGORIES)}")

    # 2. Version check
    version = skill_data.get("version")
    if not version:
        errors.append("Missing required field: 'version'")
    elif not SEMVER_REGEX.match(str(version).strip("\"'")):
        errors.append(f"Invalid version format '{version}'. Must conform to SemVer (e.g. '1.0.0')")

    # 3. Policies check
    policies = skill_data.get("policies")
    if policies is None:
        errors.append("Missing required field: 'policies'")
    if policies is not None and not isinstance(policies, dict):
        errors.append(f"'policies' must be a dictionary object, got {type(policies).__name__}")
    if isinstance(policies, dict):
        for pol_key, allowed_vals in ALLOWED_POLICIES.items():
            val = policies.get(pol_key)
            if not val:
                errors.append(f"Missing required policy: 'policies.{pol_key}'")
                continue
            if val not in allowed_vals:
                errors.append(f"Invalid value '{val}' for 'policies.{pol_key}'. Must be one of: {sorted(allowed_vals)}")

    # 4. Mandatory examples/ directory check
    examples_dir = skill_dir / "examples"
    if not examples_dir.is_dir():
        errors.append("Missing mandatory 'examples/' directory (Progressive Disclosure L3)")
    elif not list(examples_dir.iterdir()):
        errors.append("'examples/' directory is empty")

    for l2_name in ("references", "resources"):
        l2_dir = skill_dir / l2_name
        if l2_dir.is_dir() and not list(l2_dir.iterdir()):
            errors.append(f"Progressive disclosure directory '{l2_name}/' exists but is empty")

    # 5. Standard 5 Required Sections Check
    for sec_num, pattern, sec_title in REQUIRED_SECTION_PATTERNS:
        if not pattern.search(file_content):
            errors.append(f"Missing required section: '## {sec_title}'")

    # 6. Code Block Classification and Language Tag Audit
    errors.extend(_validate_code_blocks_meta(file_content))

    # 7. GitHub Actions Commit SHA Pinning Check
    for match in GITHUB_ACTION_REGEX.finditer(file_content):
        action_name = match.group(1)
        ref = match.group(2)
        if not COMMIT_SHA_40_REGEX.match(ref):
            errors.append(
                f"Unpinned GitHub Action detected: 'actions/{action_name}@{ref}'. "
                "Must be pinned to immutable 40-character commit SHA with version tag comment"
            )

    # 8. Unproven Quantitative Claims Check
    for pat in UNPROVEN_CLAIMS_PATTERNS:
        claim_match = pat.search(file_content)
        if claim_match:
            errors.append(
                f"Unproven quantitative/superlative claim detected: '{claim_match.group(0)}'. "
                "Must be replaced with contextual engineering heuristic"
            )

    # 9. Link and Backtick Reference Resolution
    if check_links:
        errors.extend(_validate_domain_skill_links(skill_dir, repo_root, file_content))

    # 10. Optional Knowledge Freshness Metadata Validation (backward compatible)
    freshness_report = validate_skill_freshness_metadata(skill_data, str(skill_file))
    if freshness_report.status == "invalid":
        errors.extend(freshness_report.errors)

    return (len(errors) == 0, errors)


def _resolve_managed_parent_link(
    clean_target: str,
    skill_dir: Path,
    hub_pkg_root: Path,
    is_managed_skill_tree: bool,
) -> Path:
    """Resolves a relative link in a skill dir, falling back to hub_pkg_root for managed client trees."""
    resolved = (skill_dir / clean_target).resolve()
    if not resolved.exists() and is_managed_skill_tree and clean_target.startswith("../"):
        hub_rel = clean_target
        while hub_rel.startswith("../"):
            hub_rel = hub_rel[3:]
        hub_cand = (hub_pkg_root / hub_rel).resolve()
        if hub_cand.exists():
            return hub_cand
        # Subset profile in managed client .agents/skills/ may reference an optional sibling Hub skill
        skills_root = hub_pkg_root / "skills"
        if skills_root.is_dir():
            for match_cand in skills_root.glob(f"*/{hub_rel}"):
                if match_cand.exists():
                    return match_cand.resolve()
    return resolved


def _validate_domain_skill_links(skill_dir: Path, repo_root: Path, file_content: str) -> List[str]:
    """Validates markdown relative links and internal template/CI backtick references for domain skills."""
    errors: List[str] = []
    hub_pkg_root = Path(__file__).resolve().parents[2]
    is_managed_skill_tree = (skill_dir.parent / ".synapse-managed.json").is_file()

    for match in MD_LINK_REGEX.finditer(file_content):
        target = match.group(2).strip()
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        if "../../../../" in target:
            errors.append(
                f"Excessive root-escaping parent traversal in relative link: '{target}'. "
                "Use direct or intra-skill relative references"
            )
            continue
        clean_target = target.split("#")[0].split("?")[0].strip()
        if not clean_target:
            continue
        resolved = _resolve_managed_parent_link(clean_target, skill_dir, hub_pkg_root, is_managed_skill_tree)
        if not resolved.exists():
            errors.append(f"Broken relative link: '{target}' (resolved to non-existent path: {resolved})")

    for match in BACKTICK_PATH_REGEX.finditer(file_content):
        ref_path = match.group(1).strip()
        if any(ref_path.startswith(prefix) for prefix in ("graphify-out/", "reports/", "Reports/", "Keywords/", "build/", "dist/", "Screenshots/", ".sandbox")):
            continue
        if not any(ref_path.startswith(prefix) for prefix in (".github/", "templates/")):
            continue
        resolved_repo_file = (repo_root / ref_path).resolve()
        if not resolved_repo_file.exists() and is_managed_skill_tree:
            hub_pkg_file = (hub_pkg_root / ref_path).resolve()
            if hub_pkg_file.exists():
                resolved_repo_file = hub_pkg_file
        if not resolved_repo_file.exists():
            errors.append(
                f"Broken internal file reference in backticks: '`{ref_path}`' "
                f"(resolved to non-existent path: {resolved_repo_file})"
            )
    return errors


def validate_skill(
    skill_md_path: Path,
    check_links: bool = True,
    layer: str = "all",
) -> List[str]:
    """Validates a single SKILL.md file against the specification and selected layer."""
    errors: List[str] = []
    try:
        content = skill_md_path.read_text(encoding="utf-8")
    except Exception as e:
        return [f"Cannot read file: {e}"]

    fm, body, parse_errors = parse_yaml_frontmatter(content)
    if parse_errors:
        return parse_errors
    if fm is None:
        return ["Failed to parse frontmatter"]

    expected_name = skill_md_path.parent.name
    actual_name = fm.get("name")

    # Layer 1: Upstream Schema Conformance
    if layer in ("upstream", "all"):
        if actual_name and actual_name != expected_name:
            errors.append(f"Field 'name' ('{actual_name}') does not match directory name ('{expected_name}')")
        ok_up, up_errs = validate_upstream_schema(fm, file_content=body)
        errors.extend(up_errs)

    # Layer 2: Synapse Policy Extensions
    if layer in ("policy", "all"):
        ok_pol, pol_errs = validate_synapse_policy_extensions(
            skill_data=fm,
            file_content=content,
            file_path=str(skill_md_path),
            check_links=check_links,
        )
        errors.extend(pol_errs)

    return errors


def check_handoff_boilerplate_diversity(
    skill_files: List[str],
    max_identical: int = 4,
) -> Tuple[bool, List[str]]:
    """Verifies that SKILL.md Handoff Output Format lines are domain-specific, not copy-pasted boilerplate."""
    from collections import Counter

    counts: Counter[str] = Counter()
    for sf in skill_files:
        try:
            txt = Path(sf).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        m = re.search(r"Output\s+Format:\*\*\s*(.+)", txt, re.IGNORECASE)
        if m:
            norm = re.sub(r"\s+", " ", m.group(1).strip())
            counts[norm] += 1

    violations = [
        f"Boilerplate Output Format duplicated {cnt}x (> {max_identical}): '{fmt}'"
        for fmt, cnt in counts.items()
        if cnt > max_identical
    ]
    return len(violations) == 0, violations


def _validate_workflow_links(
    skill_md_path: Path,
    skill_dir: Path,
    repo_root: Path,
    content: str,
) -> List[str]:
    """Validates markdown relative links and internal template/CI backtick paths for workflow skills."""
    errors: List[str] = []
    hub_pkg_root = Path(__file__).resolve().parents[2]
    is_managed_skill_tree = (skill_dir.parent / ".synapse-managed.json").is_file()
    for match in MD_LINK_REGEX.finditer(content):
        target = match.group(2).strip()
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        clean_target = target.split("#")[0].split("?")[0].strip()
        if not clean_target:
            continue
        resolved = _resolve_managed_parent_link(clean_target, skill_dir, hub_pkg_root, is_managed_skill_tree)
        if not resolved.exists():
            errors.append(
                f"Broken relative link in {skill_md_path.as_posix()}: '{target}' "
                f"(resolved to non-existent path: {resolved})"
            )

    for match in BACKTICK_PATH_REGEX.finditer(content):
        ref_path = match.group(1).strip()
        if any(ch in ref_path for ch in ("<", ">", "*", "{", "}")):
            continue
        if any(ref_path.startswith(p) for p in ("graphify-out/", "reports/", "Reports/", ".synapse/", "build/", "dist/")):
            continue
        if not any(ref_path.startswith(p) for p in (".github/", "templates/")):
            continue
        resolved_repo_file = (repo_root / ref_path).resolve()
        if not resolved_repo_file.exists() and is_managed_skill_tree:
            hub_pkg_file = (hub_pkg_root / ref_path).resolve()
            if hub_pkg_file.exists():
                resolved_repo_file = hub_pkg_file
        if not resolved_repo_file.exists():
            errors.append(
                f"Broken internal file reference in {skill_md_path.as_posix()}: '`{ref_path}`'"
            )
    return errors


def validate_workflow_skill(
    skill_md_path: Path,
    check_links: bool = True,
    layer: str = "all",
) -> List[str]:
    """Validates a 1-level workflow SKILL.md (.agent/skills/<name>/SKILL.md) with entrypoint and link integrity checks."""
    errors: List[str] = []
    try:
        content = skill_md_path.read_text(encoding="utf-8")
    except Exception as e:
        return [f"Cannot read file: {e}"]

    fm, body, parse_errors = parse_yaml_frontmatter(content)
    if parse_errors:
        return parse_errors
    if fm is None:
        return ["Failed to parse frontmatter"]

    expected_name = skill_md_path.parent.name
    actual_name = fm.get("name")
    skill_dir = skill_md_path.parent.resolve()
    repo_root = find_repo_root(skill_dir)

    if layer in ("upstream", "all"):
        if not actual_name or not str(actual_name).strip():
            errors.append("Missing required field: 'name'")
        else:
            name_str = str(actual_name).strip()
            if name_str != expected_name:
                errors.append(f"Field 'name' ('{name_str}') does not match directory name ('{expected_name}')")
            if not SKILL_NAME_REGEX.match(name_str):
                errors.append(f"Invalid 'name' format: '{name_str}'")
        desc = fm.get("description")
        if not desc or not str(desc).strip():
            errors.append("Missing required field: 'description'")
        if not re.search(r"^##?\s+", body or "", re.MULTILINE):
            errors.append("Body missing standard markdown section headings ('## ...')")

    if layer in ("policy", "all"):
        category = fm.get("category")
        if not category:
            errors.append("Missing required field: 'category'")
        elif category not in ALLOWED_CATEGORIES:
            errors.append(f"Invalid category '{category}'. Must be one of: {sorted(ALLOWED_CATEGORIES)}")

        version = fm.get("version")
        if not version:
            errors.append("Missing required field: 'version'")
        elif not SEMVER_REGEX.match(str(version).strip("\"'")):
            errors.append(f"Invalid version format '{version}'. Must conform to SemVer (e.g. '1.0.0')")

        policies = fm.get("policies")
        if not isinstance(policies, dict):
            errors.append("Missing or invalid 'policies' block")
        else:
            for pol_key, allowed_vals in ALLOWED_POLICIES.items():
                val = policies.get(pol_key)
                if not val or val not in allowed_vals:
                    errors.append(f"Invalid or missing policy 'policies.{pol_key}': {val!r}")

        if f"agent-qa {expected_name}" not in content and f"/{expected_name}" not in content:
            errors.append(f"Workflow entrypoint missing for '{expected_name}' (expected 'agent-qa {expected_name}')")

        if check_links:
            errors.extend(_validate_workflow_links(skill_md_path, skill_dir, repo_root, content))

    return errors


def _discover_skills_layout(
    skills_dir: Path,
    allow_manifest_fallback: bool = False,
) -> Tuple[str, List[Path]]:
    """Detects 1-level workflow vs 2-level domain layout under skills_dir without escaping to parent manifests."""
    domain_files = sorted(skills_dir.glob("*/*/SKILL.md")) if skills_dir.is_dir() else []
    workflow_files = sorted(skills_dir.glob("*/SKILL.md")) if skills_dir.is_dir() else []

    if domain_files and (not workflow_files or len(domain_files) >= len(workflow_files)):
        return "domain_catalog_2level", domain_files
    if workflow_files:
        return "workflow_1level", workflow_files

    manifest_direct = skills_dir / "skills_manifest.json"
    if manifest_direct.is_file() and (allow_manifest_fallback or skills_dir.resolve() == find_repo_root(skills_dir).resolve()):
        import json as _json

        with open(manifest_direct, "r", encoding="utf-8") as f:
            manifest_data = _json.load(f)
        manifest_files: List[Path] = []
        for s in manifest_data.get("skills", []):
            sp = skills_dir / s.get("path", "")
            if sp.is_file():
                manifest_files.append(sp)
        if manifest_files:
            return "domain_catalog_2level", sorted(manifest_files)

    return "empty", []


def _is_domain_skill_package(skill_md_path: Path) -> bool:
    """Returns True when a 1-level SKILL.md represents a full domain skill package (examples/ + 'Use when...') rather than a slash workflow."""
    skill_dir = skill_md_path.parent
    if skill_dir.parent.name == "skills" and skill_dir.parent.parent.name == ".agent":
        return False
    if (skill_dir / "examples").is_dir():
        return True
    try:
        content = skill_md_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False
    fm, _, _ = parse_yaml_frontmatter(content)
    desc = str((fm or {}).get("description", "")).lower()
    return "use when" in desc


def run_validation_detailed(
    skills_dir: Path,
    check_links: bool = True,
    layer: str = "all",
    allow_manifest_fallback: bool = False,
) -> Dict[str, Any]:
    """Scans skills_dir using explicit layout profile detection and returns structured validation diagnostics."""
    results: Dict[str, List[str]] = {}
    layout_profile, skill_files = _discover_skills_layout(
        skills_dir, allow_manifest_fallback=allow_manifest_fallback
    )

    if layout_profile == "empty" or not skill_files:
        results["_discovery"] = [f"No SKILL.md files found under '{skills_dir.as_posix()}'."]
        return {
            "skills_dir": skills_dir.as_posix(),
            "layout_profile": "empty",
            "layer": layer,
            "total_skills": 0,
            "scanned_files": [],
            "valid_skills": 0,
            "failed_skills": 1,
            "passed": False,
            "failures": results,
        }

    managed_ids: Optional[set[Any]] = None
    managed_manifest = skills_dir / ".synapse-managed.json"
    if managed_manifest.is_file():
        try:
            m_data = json.loads(managed_manifest.read_text(encoding="utf-8"))
            if isinstance(m_data, dict) and isinstance(m_data.get("skills"), list):
                managed_ids = {str(s) for s in m_data["skills"]}
        except (OSError, ValueError, TypeError):
            managed_ids = None

    for sf in skill_files:
        rel_path = sf.as_posix()
        if managed_ids is not None and sf.parent.name not in managed_ids:
            # Custom user-authored skill in a managed client .agents/skills dir: validate frontmatter syntax & links without enforcing Hub policy enums.
            try:
                u_content = sf.read_text(encoding="utf-8")
                _u_fm, _u_body, u_errs = parse_yaml_frontmatter(u_content)
                errs = list(u_errs)
            except OSError as exc:
                errs = [f"Cannot read file: {exc}"]
        elif layout_profile == "workflow_1level" and not _is_domain_skill_package(sf):
            errs = validate_workflow_skill(sf, check_links=check_links, layer=layer)
        else:
            errs = validate_skill(sf, check_links=check_links, layer=layer)
        if errs:
            results[rel_path] = errs

    if layout_profile == "domain_catalog_2level" and layer in ("policy", "all"):
        ok_div, dup_msgs = check_handoff_boilerplate_diversity([str(sf) for sf in skill_files], max_identical=4)
        if not ok_div:
            results["_catalog_boilerplate_check"] = dup_msgs

    total_scanned = len(skill_files)
    failed_count = len(results)
    return {
        "skills_dir": skills_dir.as_posix(),
        "layout_profile": layout_profile,
        "layer": layer,
        "total_skills": total_scanned,
        "scanned_files": [sf.as_posix() for sf in skill_files],
        "valid_skills": max(0, total_scanned - failed_count),
        "failed_skills": failed_count,
        "passed": failed_count == 0,
        "failures": results,
    }


def run_validation(
    skills_dir: Path,
    check_links: bool = True,
    layer: str = "all",
    allow_manifest_fallback: bool = False,
) -> Tuple[int, Dict[str, List[str]]]:
    """Scans all skills under skills_dir and validates each SKILL.md for the given layer."""
    report = run_validation_detailed(
        skills_dir,
        check_links=check_links,
        layer=layer,
        allow_manifest_fallback=allow_manifest_fallback,
    )
    return int(report["total_skills"]), dict(report["failures"])


@dataclass(frozen=True)
class SkillClientPortabilityFindingDTO:
    skill_id: str
    est_tokens: int
    token_budget_exceeded: bool
    missing_client_mode_fallback: bool
    raw_tool_refs: Tuple[str, ...]


@dataclass(frozen=True)
class SkillClientPortabilityReportDTO:
    passed: bool
    max_tokens_per_skill: int
    checked_skills: int
    findings: Tuple[SkillClientPortabilityFindingDTO, ...]


_RAW_PY_TOOLS_CMD_RE = re.compile(r"\bpython3?\s+(tools/[a-zA-Z0-9_./-]+\.py)\b")
_CLIENT_MODE_FALLBACK_RE = re.compile(
    r"(?:client[- ]project\s+mode|client[- ]mode|SYNAPSE_MODE|npx\s+@teevee98|\bagent-qa\s+[a-z0-9-]+)",
    re.IGNORECASE,
)


def validate_client_mode_portability(
    repo_root: Path | str,
    max_tokens_per_skill: int = 3200,
) -> SkillClientPortabilityReportDTO:
    """Verifies Client-Mode dual-CLI parity and progressive-disclosure token ceilings across skills."""
    root = Path(repo_root)
    skills_dir = root / "skills"
    if not skills_dir.is_dir():
        return SkillClientPortabilityReportDTO(
            passed=True,
            max_tokens_per_skill=max_tokens_per_skill,
            checked_skills=0,
            findings=(),
        )

    skill_files = sorted(skills_dir.glob("*/*/SKILL.md"))
    findings: List[SkillClientPortabilityFindingDTO] = []
    for sf in skill_files:
        skill_id = sf.parent.name
        content = sf.read_text(encoding="utf-8", errors="ignore")
        est_tokens = round(len(content) / 4)
        raw_refs = tuple(sorted(set(_RAW_PY_TOOLS_CMD_RE.findall(content))))
        has_client_fallback = bool(_CLIENT_MODE_FALLBACK_RE.search(content))
        missing_client = bool(raw_refs) and not has_client_fallback
        token_exceeded = est_tokens > max_tokens_per_skill
        if missing_client or token_exceeded:
            findings.append(
                SkillClientPortabilityFindingDTO(
                    skill_id=skill_id,
                    est_tokens=est_tokens,
                    token_budget_exceeded=token_exceeded,
                    missing_client_mode_fallback=missing_client,
                    raw_tool_refs=raw_refs,
                )
            )

    return SkillClientPortabilityReportDTO(
        passed=len(findings) == 0,
        max_tokens_per_skill=max_tokens_per_skill,
        checked_skills=len(skill_files),
        findings=tuple(findings),
    )


@dataclass(frozen=True)
class SkillDepthParityFindingDTO:
    skill_id: str
    est_tokens: int
    code_block_count: int
    table_count: int
    reference_count: int
    under_min_tokens: bool
    over_max_tokens: bool
    missing_structured_artifacts: bool


@dataclass(frozen=True)
class SkillDepthParityReportDTO:
    passed: bool
    min_tokens_per_skill: int
    max_tokens_per_skill: int
    min_structured_artifacts: int
    checked_skills: int
    findings: Tuple[SkillDepthParityFindingDTO, ...]


_FENCE_LINE_RE = re.compile(r"^```", re.MULTILINE)
_TABLE_SEP_RE = re.compile(r"^\|[\s:-]+\|", re.MULTILINE)


def validate_skill_depth_parity(
    repo_root: Path | str,
    min_tokens_per_skill: int = 1500,
    max_tokens_per_skill: int = 3200,
    min_structured_artifacts: int = 2,
) -> SkillDepthParityReportDTO:
    """Enforces uniform enterprise depth across all skills (1,500..3,200 est. tokens + structured artifacts)."""
    root = Path(repo_root)
    skills_dir = root / "skills"
    if not skills_dir.is_dir():
        return SkillDepthParityReportDTO(
            passed=True,
            min_tokens_per_skill=min_tokens_per_skill,
            max_tokens_per_skill=max_tokens_per_skill,
            min_structured_artifacts=min_structured_artifacts,
            checked_skills=0,
            findings=(),
        )

    skill_files = sorted(skills_dir.glob("*/*/SKILL.md"))
    findings: List[SkillDepthParityFindingDTO] = []
    for sf in skill_files:
        content = sf.read_text(encoding="utf-8", errors="ignore")
        est_tokens = round(len(content) / 4)
        code_blocks = len(_FENCE_LINE_RE.findall(content)) // 2
        tables = len(_TABLE_SEP_RE.findall(content))
        refs_dir = sf.parent / "references"
        ref_count = len(list(refs_dir.glob("*.md"))) if refs_dir.is_dir() else 0

        under_min = est_tokens < min_tokens_per_skill
        over_max = est_tokens > max_tokens_per_skill
        structured_total = code_blocks + tables + ref_count
        missing_artifacts = (structured_total < min_structured_artifacts) or (code_blocks == 0 and ref_count == 0)

        if under_min or over_max or missing_artifacts:
            findings.append(
                SkillDepthParityFindingDTO(
                    skill_id=sf.parent.name,
                    est_tokens=est_tokens,
                    code_block_count=code_blocks,
                    table_count=tables,
                    reference_count=ref_count,
                    under_min_tokens=under_min,
                    over_max_tokens=over_max,
                    missing_structured_artifacts=missing_artifacts,
                )
            )

    return SkillDepthParityReportDTO(
        passed=len(findings) == 0,
        min_tokens_per_skill=min_tokens_per_skill,
        max_tokens_per_skill=max_tokens_per_skill,
        min_structured_artifacts=min_structured_artifacts,
        checked_skills=len(skill_files),
        findings=tuple(findings),
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate Agent Skills frontmatter schema and Synapse policies across layers."
    )
    parser.add_argument(
        "--skills-dir",
        type=str,
        default="skills",
        help="Path to the unified skills directory (default: skills)",
    )
    parser.add_argument(
        "--layer",
        choices=["upstream", "policy", "all"],
        default="all",
        help="Validation layer to execute: 'upstream' (Agent Skills v1.0 schema), 'policy' (Synapse extensions), or 'all' (default: all)",
    )
    parser.add_argument(
        "--check-links",
        action="store_true",
        default=True,
        help="Verify existence of relative markdown resource links and backtick paths (default: True)",
    )
    parser.add_argument(
        "--no-check-links",
        action="store_false",
        dest="check_links",
        help="Disable relative markdown resource link checking",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=False,
        help="Output results in JSON format",
    )
    parser.add_argument(
        "--use-manifest",
        action="store_true",
        default=False,
        help="Allow fallback to skills_manifest.json when target directory holds manifest",
    )
    parser.add_argument(
        "--sync-manifest",
        action="store_true",
        default=False,
        help="Synchronize skills frontmatter policies into skills_manifest.json",
    )
    parser.add_argument(
        "--manifest",
        default="skills_manifest.json",
        help="Path to skills_manifest.json (used with --sync-manifest)",
    )
    parser.add_argument(
        "--check-portability",
        action="store_true",
        help="Also enforce Client-Mode portability and <=3200-token progressive-disclosure ceiling",
    )
    parser.add_argument(
        "--check-depth",
        action="store_true",
        help="Also enforce uniform skill depth parity (1500..3200 est. tokens + structured artifacts)",
    )
    parser.add_argument(
        "--check-freshness",
        action="store_true",
        help="Also evaluate optional skill knowledge freshness TTL metadata (last_verified / freshness_ttl_days)",
    )

    args = parser.parse_args()
    skills_path = Path(args.skills_dir).resolve()

    if not skills_path.exists():
        if args.use_manifest and (Path.cwd() / "skills_manifest.json").is_file():
            skills_path = Path.cwd()
        else:
            if args.json:
                print(
                    json.dumps(
                        {
                            "skills_dir": skills_path.as_posix(),
                            "layout_profile": "missing",
                            "layer": args.layer,
                            "total_skills": 0,
                            "scanned_files": [],
                            "valid_skills": 0,
                            "failed_skills": 1,
                            "passed": False,
                            "failures": {"_discovery": [f"Skills directory not found at {skills_path}"]},
                        },
                        indent=2,
                    )
                )
            else:
                print(f"Error: Skills directory not found at {skills_path}", file=sys.stderr)
            return 1

    if args.sync_manifest:
        sync_manifest_fn: Any
        try:
            from tools.hub.sync_skills_manifest import sync_manifest as _sync_manifest
            sync_manifest_fn = _sync_manifest
        except ImportError:
            sync_manifest_fn = None
        if sync_manifest_fn is not None:
            manifest_p = Path(args.manifest).resolve()
            in_sync, diffs = sync_manifest_fn(skills_path, manifest_p, write=True)
            if not in_sync:
                print(f"🔄 Synchronized {len(diffs)} items in {manifest_p}")
            else:
                print(f"✅ skills_manifest.json is in sync with {skills_path}")

    detailed = run_validation_detailed(
        skills_path,
        check_links=args.check_links,
        layer=args.layer,
        allow_manifest_fallback=args.use_manifest,
    )
    if args.check_portability:
        port_report = validate_client_mode_portability(skills_path.parent if skills_path.name == "skills" else skills_path)
        detailed["portability"] = {
            "passed": port_report.passed,
            "max_tokens_per_skill": port_report.max_tokens_per_skill,
            "checked_skills": port_report.checked_skills,
            "findings": [
                {
                    "skill_id": f.skill_id,
                    "est_tokens": f.est_tokens,
                    "token_budget_exceeded": f.token_budget_exceeded,
                    "missing_client_mode_fallback": f.missing_client_mode_fallback,
                    "raw_tool_refs": list(f.raw_tool_refs),
                }
                for f in port_report.findings
            ],
        }
        if not port_report.passed:
            detailed["passed"] = False
            detailed["failures"]["_portability"] = [
                f"{f.skill_id}: tokens={f.est_tokens} (exceeded={f.token_budget_exceeded}), missing_client_mode={f.missing_client_mode_fallback}"
                for f in port_report.findings
            ]
    if args.check_depth:
        depth_report = validate_skill_depth_parity(skills_path.parent if skills_path.name == "skills" else skills_path)
        detailed["depth_parity"] = {
            "passed": depth_report.passed,
            "min_tokens_per_skill": depth_report.min_tokens_per_skill,
            "max_tokens_per_skill": depth_report.max_tokens_per_skill,
            "min_structured_artifacts": depth_report.min_structured_artifacts,
            "checked_skills": depth_report.checked_skills,
            "findings": [
                {
                    "skill_id": f.skill_id,
                    "est_tokens": f.est_tokens,
                    "code_block_count": f.code_block_count,
                    "table_count": f.table_count,
                    "reference_count": f.reference_count,
                    "under_min_tokens": f.under_min_tokens,
                    "over_max_tokens": f.over_max_tokens,
                    "missing_structured_artifacts": f.missing_structured_artifacts,
                }
                for f in depth_report.findings
            ],
        }
        if not depth_report.passed:
            detailed["passed"] = False
            detailed["failures"]["_depth_parity"] = [
                f"{f.skill_id}: tokens={f.est_tokens}, code={f.code_block_count}, tables={f.table_count}, refs={f.reference_count}"
                for f in depth_report.findings
            ]
    if args.check_freshness:
        freshness_summary = validate_skills_freshness(skills_path)
        detailed["freshness"] = freshness_summary
        if not freshness_summary["passed"]:
            detailed["passed"] = False
            detailed["failures"]["_freshness"] = [
                f"{r['skill_id']}: {'; '.join(r['errors'])}"
                for r in freshness_summary["reports"]
                if r["status"] == "invalid"
            ]
    total_scanned = detailed["total_skills"]
    failures = detailed["failures"]

    if args.json:
        print(json.dumps(detailed, indent=2))
        return 0 if detailed["passed"] else 1

    print(
        f"\n🔍 Validating {total_scanned} skills in {skills_path} "
        f"[Profile: {detailed['layout_profile']} | Layer: {args.layer}]..."
    )
    if args.check_links and args.layer in ("policy", "all"):
        print("🔗 Checking relative markdown links and backtick references...")

    if not failures:
        print(f"✅ 100% Verified: All {total_scanned} skills conform to layer '{args.layer}'.")
        return 0

    print(f"❌ Validation failed: {len(failures)}/{total_scanned} skills have errors in layer '{args.layer}':\n")
    for file_path, err_list in failures.items():
        print(f"  • {file_path}:")
        for err in err_list:
            print(f"      - {err}")
    print()
    return 1


if __name__ == "__main__":
    sys.exit(main())
