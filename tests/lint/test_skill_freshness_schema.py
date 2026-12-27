#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-scenario TDD suite for Skill Freshness TTL metadata and docs/knowledge_sources.json."""

from __future__ import annotations

import json
from tests.helpers.cli_harness import run_cli_inprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SKILLS_INDEX_PATH = REPO_ROOT / "skills_index.json"
SOURCES_REGISTRY_PATH = REPO_ROOT / "docs" / "knowledge_sources.json"
VALIDATOR_SCRIPT = REPO_ROOT / "tools" / "lint" / "validate_skills_schema.py"


def _write_minimal_valid_skill(skill_dir: Path, extra_frontmatter: str = "") -> Path:
    skill_dir.mkdir(parents=True, exist_ok=True)
    examples_dir = skill_dir / "examples"
    examples_dir.mkdir(exist_ok=True)
    (examples_dir / "sample.md").write_text("# Sample\n", encoding="utf-8")
    skill_md = skill_dir / "SKILL.md"
    content = (
        "---\n"
        f"name: {skill_dir.name}\n"
        'description: "Verify sample skill freshness validation behavior. Use when auditing skill freshness TTL."\n'
        "category: verification_and_resilience\n"
        'version: "1.0.0"\n'
        "policies:\n"
        "  network: none\n"
        "  shell: read-only\n"
        "  filesystem: read-only\n"
        f"{extra_frontmatter}"
        "---\n"
        "# Sample Skill\n\n"
        "## 1. Trigger & Activation\nUse when testing freshness.\n\n"
        "## 2. Non-Goals & Boundary Constraints\nDo not skip checks.\n\n"
        "## 3. Ordered Execution Workflow\nRun validator.\n\n"
        "## 4. Verification Points & DoD\nAll assertions pass.\n\n"
        "## 5. Handoff Protocol\nHand off JSON report.\n"
    )
    skill_md.write_text(content, encoding="utf-8")
    return skill_md


# ---------------------------------------------------------------------------
# 1. POSITIVE SCENARIOS
# ---------------------------------------------------------------------------
def test_freshness_positive_valid_metadata_and_legacy_compat(tmp_path: Path) -> None:
    from tools.lint.validate_skills_schema import (
        validate_skill_freshness_metadata,
        validate_synapse_policy_extensions,
    )

    skill_md = _write_minimal_valid_skill(
        tmp_path / "sample-fresh-skill",
        extra_frontmatter=(
            'baseline_version: "WCAG 2.2"\n'
            'last_verified: "2026-12-01"\n'
            "freshness_ttl_days: 90\n"
            "upstream_refs:\n"
            '  - "https://github.com/w3c/wcag"\n'
        ),
    )

    report = validate_skill_freshness_metadata(
        skill_data={
            "name": "sample-fresh-skill",
            "baseline_version": "WCAG 2.2",
            "last_verified": "2026-12-01",
            "freshness_ttl_days": 90,
            "upstream_refs": ["https://github.com/w3c/wcag"],
        },
        skill_path=str(skill_md),
        reference_date="2026-12-16",
    )
    assert report.skill_id == "sample-fresh-skill"
    assert report.status == "fresh"
    assert report.days_since_verified == 15
    assert report.baseline_version == "WCAG 2.2"
    assert report.freshness_ttl_days == 90
    assert report.errors == ()

    # Legacy skill omitting freshness keys remains backward compatible
    legacy_md = _write_minimal_valid_skill(tmp_path / "legacy-skill")
    legacy_report = validate_skill_freshness_metadata(
        skill_data={"name": "legacy-skill"},
        skill_path=str(legacy_md),
        reference_date="2026-12-16",
    )
    assert legacy_report.status == "untracked"
    assert legacy_report.days_since_verified is None
    assert legacy_report.errors == ()

    ok, errors = validate_synapse_policy_extensions(
        skill_data={
            "name": "legacy-skill",
            "category": "verification_and_resilience",
            "version": "1.0.0",
            "policies": {
                "network": "none",
                "shell": "read-only",
                "filesystem": "read-only",
            },
        },
        file_content=legacy_md.read_text(encoding="utf-8"),
        file_path=str(legacy_md),
        check_links=False,
    )
    assert ok is True
    assert errors == []


def test_freshness_positive_knowledge_sources_registry_integrity() -> None:
    assert SOURCES_REGISTRY_PATH.is_file(), "docs/knowledge_sources.json must exist"
    registry = json.loads(SOURCES_REGISTRY_PATH.read_text(encoding="utf-8"))
    skills_index = json.loads(SKILLS_INDEX_PATH.read_text(encoding="utf-8"))

    valid_skill_ids = {entry["id"] for entry in skills_index["skills"]}
    expected_domains = {entry["domain"] for entry in skills_index["skills"]}

    assert registry.get("schema_version") == "1.0.0"
    sources = registry.get("sources")
    assert isinstance(sources, list)
    assert len(sources) >= 20

    seen_ids = set()
    covered_domains = set()
    allowed_kinds = {"github_release", "atom_rss", "llms_txt", "spec_url"}
    for src in sources:
        sid = src["source_id"]
        assert sid not in seen_ids, f"Duplicate source_id: {sid}"
        seen_ids.add(sid)
        assert src["source_kind"] in allowed_kinds
        assert src["feed_url"].startswith("https://"), f"Non-HTTPS feed_url: {src['feed_url']}"
        if src.get("live_docs_url") is not None:
            assert src["live_docs_url"].startswith("https://")
        assert isinstance(src["check_cadence_days"], int) and src["check_cadence_days"] >= 1
        assert len(src["target_skills"]) >= 1
        for skill_id in src["target_skills"]:
            assert skill_id in valid_skill_ids, f"Unknown skill_id {skill_id} in source {sid}"
        covered_domains.add(src["domain"])

    assert covered_domains == expected_domains, (
        f"Missing domains in docs/knowledge_sources.json: {expected_domains - covered_domains}"
    )


# ---------------------------------------------------------------------------
# 2. NEGATIVE SCENARIOS
# ---------------------------------------------------------------------------
def test_freshness_negative_malformed_fields() -> None:
    from tools.lint.validate_skills_schema import validate_skill_freshness_metadata

    bad_date = validate_skill_freshness_metadata(
        skill_data={
            "name": "bad-date-skill",
            "last_verified": "2026-13-45",
            "freshness_ttl_days": 90,
        },
        skill_path="skills/bad-date-skill/SKILL.md",
        reference_date="2026-12-16",
    )
    assert bad_date.status == "invalid"
    assert any("last_verified" in err for err in bad_date.errors)

    for invalid_ttl in (0, -10, True, "ninety"):
        bad_ttl = validate_skill_freshness_metadata(
            skill_data={
                "name": "bad-ttl-skill",
                "last_verified": "2026-12-01",
                "freshness_ttl_days": invalid_ttl,
            },
            skill_path="skills/bad-ttl-skill/SKILL.md",
            reference_date="2026-12-16",
        )
        assert bad_ttl.status == "invalid"
        assert any("freshness_ttl_days" in err for err in bad_ttl.errors)

    bad_ref = validate_skill_freshness_metadata(
        skill_data={
            "name": "bad-ref-skill",
            "last_verified": "2026-12-01",
            "freshness_ttl_days": 90,
            "upstream_refs": ["http://insecure.example.com/spec"],
        },
        skill_path="skills/bad-ref-skill/SKILL.md",
        reference_date="2026-12-16",
    )
    assert bad_ref.status == "invalid"
    assert any("upstream_refs" in err for err in bad_ref.errors)

    bad_ref_type = validate_skill_freshness_metadata(
        skill_data={
            "name": "bad-ref-type",
            "last_verified": "2026-12-01",
            "freshness_ttl_days": 90,
            "upstream_refs": 123,
        },
        skill_path="skills/bad-ref-type/SKILL.md",
        reference_date="2026-12-16",
    )
    assert bad_ref_type.status == "invalid"
    assert any("upstream_refs" in err for err in bad_ref_type.errors)


# ---------------------------------------------------------------------------
# 3. BOUNDARY SCENARIOS
# ---------------------------------------------------------------------------
def test_freshness_boundary_exact_ttl_and_future_date() -> None:
    from tools.lint.validate_skills_schema import validate_skill_freshness_metadata

    # Exact day == ttl (90 days between 2026-09-17 and 2026-12-16) -> still fresh
    at_limit = validate_skill_freshness_metadata(
        skill_data={
            "name": "edge-fresh",
            "last_verified": "2026-09-17",
            "freshness_ttl_days": 90,
        },
        skill_path="skills/edge-fresh/SKILL.md",
        reference_date="2026-12-16",
    )
    assert at_limit.days_since_verified == 90
    assert at_limit.status == "fresh"
    assert at_limit.errors == ()

    # One day past ttl (91 days) -> stale
    past_limit = validate_skill_freshness_metadata(
        skill_data={
            "name": "edge-stale",
            "last_verified": "2026-09-16",
            "freshness_ttl_days": 90,
        },
        skill_path="skills/edge-stale/SKILL.md",
        reference_date="2026-12-16",
    )
    assert past_limit.days_since_verified == 91
    assert past_limit.status == "stale"
    assert past_limit.errors == ()

    # Same day (0 days) -> fresh
    same_day = validate_skill_freshness_metadata(
        skill_data={
            "name": "edge-zero",
            "last_verified": "2026-12-16",
            "freshness_ttl_days": 1,
            "upstream_refs": [],
        },
        skill_path="skills/edge-zero/SKILL.md",
        reference_date="2026-12-16",
    )
    assert same_day.days_since_verified == 0
    assert same_day.status == "fresh"

    # Future date -> invalid
    future = validate_skill_freshness_metadata(
        skill_data={
            "name": "edge-future",
            "last_verified": "2027-01-01",
            "freshness_ttl_days": 90,
        },
        skill_path="skills/edge-future/SKILL.md",
        reference_date="2026-12-16",
    )
    assert future.status == "invalid"
    assert any("future" in err.lower() for err in future.errors)


# ---------------------------------------------------------------------------
# 4. CLI & RESILIENCE SCENARIOS
# ---------------------------------------------------------------------------
def test_freshness_cli_check_freshness_json(tmp_path: Path) -> None:
    skills_dir = tmp_path / "skills"
    _write_minimal_valid_skill(
        skills_dir / "fresh-one",
        extra_frontmatter=(
            'baseline_version: "Playwright 1.52"\n'
            'last_verified: "2026-12-10"\n'
            "freshness_ttl_days: 90\n"
        ),
    )
    _write_minimal_valid_skill(
        skills_dir / "stale-one",
        extra_frontmatter=(
            'last_verified: "2025-01-01"\n'
            "freshness_ttl_days: 30\n"
        ),
    )
    _write_minimal_valid_skill(skills_dir / "legacy-one")

    proc = run_cli_inprocess(
        [
            sys.executable,
            str(VALIDATOR_SCRIPT),
            "--skills-dir",
            str(skills_dir),
            "--no-check-links",
            "--check-freshness",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr={proc.stderr}\nstdout={proc.stdout}"
    payload = json.loads(proc.stdout)
    assert payload["passed"] is True
    freshness = payload["freshness"]
    assert freshness["checked_skills"] == 3
    assert freshness["fresh_count"] == 1
    assert freshness["stale_count"] == 1
    assert freshness["untracked_count"] == 1
    assert freshness["invalid_count"] == 0

    # Adding a skill with malformed freshness metadata must fail closed (exit 1)
    _write_minimal_valid_skill(
        skills_dir / "invalid-one",
        extra_frontmatter='last_verified: "not-a-date"\nfreshness_ttl_days: -5\n',
    )
    proc_fail = run_cli_inprocess(
        [
            sys.executable,
            str(VALIDATOR_SCRIPT),
            "--skills-dir",
            str(skills_dir),
            "--no-check-links",
            "--check-freshness",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_fail.returncode == 1
    fail_payload = json.loads(proc_fail.stdout)
    assert fail_payload["passed"] is False
    assert fail_payload["freshness"]["invalid_count"] == 1
