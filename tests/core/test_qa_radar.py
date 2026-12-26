#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-scenario TDD suite for tools/hub/qa_radar.py (Zero-Token Global QA Radar Engine)."""

from __future__ import annotations

import json
import sys
import urllib.error
from pathlib import Path
from typing import Any, Dict

import pytest
from tests.helpers.cli_harness import run_cli_inprocess

REPO_ROOT = Path(__file__).resolve().parents[2]
RADAR_SCRIPT = REPO_ROOT / "tools" / "hub" / "qa_radar.py"


def _write_registry(path: Path, sources: list[Dict[str, Any]]) -> Path:
    payload = {
        "schema_version": "1.0.0",
        "sources": sources,
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def _write_skill(skills_dir: Path, name: str, last_verified: str, ttl: int) -> Path:
    sdir = skills_dir / "01-web-automation" / name
    sdir.mkdir(parents=True, exist_ok=True)
    md = sdir / "SKILL.md"
    md.write_text(
        "---\n"
        f"name: {name}\n"
        'description: "Sample skill. Use when testing radar stale scan."\n'
        "category: test_automation_and_execution\n"
        'version: "1.0.0"\n'
        f'last_verified: "{last_verified}"\n'
        f"freshness_ttl_days: {ttl}\n"
        "policies:\n"
        "  network: none\n"
        "  shell: read-only\n"
        "  filesystem: read-only\n"
        "---\n# Sample\n",
        encoding="utf-8",
    )
    return md


# ---------------------------------------------------------------------------
# 1. POSITIVE SCENARIOS
# ---------------------------------------------------------------------------
def test_radar_delta_positive_github_atom_and_llmstxt(tmp_path: Path) -> None:
    from tools.hub.qa_radar import load_knowledge_sources, scan_knowledge_sources

    registry = _write_registry(
        tmp_path / "knowledge_sources.json",
        [
            {
                "source_id": "playwright-releases",
                "domain": "01-web-automation",
                "source_kind": "github_release",
                "feed_url": "https://api.github.com/repos/microsoft/playwright/releases/latest",
                "live_docs_url": "https://playwright.dev/docs/intro",
                "target_skills": ["playwright-live-interaction", "e2e-testing-patterns"],
                "check_cadence_days": 7,
            },
            {
                "source_id": "w3c-wcag-updates",
                "domain": "05-security-and-compliance",
                "source_kind": "atom_rss",
                "feed_url": "https://github.com/w3c/wcag/commits/main.atom",
                "live_docs_url": "https://www.w3.org/WAI/standards-guidelines/wcag/",
                "target_skills": ["wcag-audit-patterns"],
                "check_cadence_days": 14,
            },
            {
                "source_id": "mcp-llms-txt",
                "domain": "10-agent-orchestration",
                "source_kind": "llms_txt",
                "feed_url": "https://modelcontextprotocol.io/llms.txt",
                "live_docs_url": "https://modelcontextprotocol.io/llms.txt",
                "target_skills": ["mcp-server-and-bridge-qa"],
                "check_cadence_days": 7,
            },
        ],
    )
    loaded = load_knowledge_sources(registry)
    assert len(loaded) == 3

    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    (fixtures / "playwright-releases.json").write_text(
        json.dumps(
            {
                "tag_name": "v1.54.0",
                "html_url": "https://github.com/microsoft/playwright/releases/tag/v1.54.0",
                "published_at": "2026-12-15T10:00:00Z",
                "body": "Added aria snapshot assertions and improved locator clock mocks.",
            }
        ),
        encoding="utf-8",
    )
    (fixtures / "playwright-releases_doc.html").write_text(
        "<html><head><style>.nav{display:none}</style></head><body>"
        "<h1>Playwright\u200b ARIA Snapshots</h1>"
        "<p>Use expect(locator).toMatchAriaSnapshot() for semantic accessibility assertions.</p>"
        "</body></html>",
        encoding="utf-8",
    )
    (fixtures / "w3c-wcag-updates.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>'
        '<feed xmlns="http://www.w3.org/2005/Atom">'
        "<entry>"
        "<id>tag:github.com,2008:Grit::Commit/abc12345</id>"
        "<title>Clarify Focus Not Obscured 2.4.11 guidance</title>"
        '<link href="https://github.com/w3c/wcag/commit/abc12345"/>'
        "<updated>2026-12-14T08:00:00Z</updated>"
        "</entry>"
        "</feed>",
        encoding="utf-8",
    )
    (fixtures / "mcp-llms-txt.txt").write_text(
        "# Model Context Protocol\n- Streamable HTTP transport updates\n",
        encoding="utf-8",
    )

    state_path = tmp_path / "qa_radar_state.json"
    state_path.write_text(
        json.dumps(
            {
                "sources": {
                    "playwright-releases": {"latest_ref": "v1.53.0"},
                }
            }
        ),
        encoding="utf-8",
    )

    skills_dir = tmp_path / "skills"
    _write_skill(skills_dir, "playwright-live-interaction", "2026-01-01", 90)
    _write_skill(skills_dir, "e2e-testing-patterns", "2026-12-10", 90)

    report = scan_knowledge_sources(
        registry_path=registry,
        state_path=state_path,
        skills_dir=skills_dir,
        offline_fixtures_dir=fixtures,
        reference_date="2026-12-16",
    )
    assert report.sources_checked == 3
    assert report.errors == ()
    assert len(report.deltas) == 3

    pw_delta = next(d for d in report.deltas if d.source_id == "playwright-releases")
    assert pw_delta.previous_ref == "v1.53.0"
    assert pw_delta.latest_ref == "v1.54.0"
    assert pw_delta.release_url == "https://github.com/microsoft/playwright/releases/tag/v1.54.0"
    assert "playwright-live-interaction" in pw_delta.impacted_skills
    assert "aria snapshot" in pw_delta.summary_excerpt
    assert "toMatchAriaSnapshot" in pw_delta.deep_doc_excerpt
    assert "\u200b" not in pw_delta.deep_doc_excerpt

    # Stale skill detection
    assert len(report.stale_skills) == 1
    assert report.stale_skills[0].skill_id == "playwright-live-interaction"

    # Second scan with identical fixtures must emit ZERO deltas (idempotent, 0 token)
    second_report = scan_knowledge_sources(
        registry_path=registry,
        state_path=state_path,
        skills_dir=skills_dir,
        offline_fixtures_dir=fixtures,
        reference_date="2026-12-16",
    )
    assert second_report.sources_checked == 3
    assert second_report.deltas == ()
    assert second_report.errors == ()


# ---------------------------------------------------------------------------
# 2. NEGATIVE & SECURITY SCENARIOS
# ---------------------------------------------------------------------------
def test_radar_security_and_negative_ssrf_and_network_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tools.hub.qa_radar import load_knowledge_sources, scan_knowledge_sources, validate_allowlisted_https_url

    # SSRF / insecure scheme rejections (every guard class exercised individually)
    for bad_url in (
        "",
        "   ",
        "http://api.github.com/repos/microsoft/playwright/releases/latest",
        "https://svc.local/feed",
        "https://api.internal/feed",
        "https://169.254.169.254/latest/meta-data/",
        "https://127.0.0.1/admin",
        "https://localhost/internal",
        "https://10.0.0.5/secret",
        "https://224.0.0.1/multicast",
        "https://0.0.0.0/unspecified",
        "https://240.0.0.1/reserved",
        "file:///etc/passwd",
    ):
        with pytest.raises(ValueError):
            validate_allowlisted_https_url(bad_url)

    # Frozen DTO immutability contracts
    from dataclasses import FrozenInstanceError
    from tools.hub.qa_radar import KnowledgeSourceDTO, RadarDeltaEventDTO, RadarScanReportDTO

    src_dto = KnowledgeSourceDTO("s", "01", "github_release", "https://example.com", None, ("a",))
    delta_dto = RadarDeltaEventDTO("s", "01", None, "v1", "https://example.com", "", ("a",), "ok")
    rep_dto = RadarScanReportDTO("2026-12-16", 1, (), (), ())
    for obj, field in ((src_dto, "source_id"), (delta_dto, "latest_ref"), (rep_dto, "sources_checked")):
        with pytest.raises(FrozenInstanceError):
            setattr(obj, field, "mutated")

    # Registry with duplicate source_id rejected
    dup_registry = _write_registry(
        tmp_path / "dup.json",
        [
            {
                "source_id": "dup-id",
                "domain": "01-web-automation",
                "source_kind": "github_release",
                "feed_url": "https://api.github.com/repos/a/b/releases/latest",
                "live_docs_url": None,
                "target_skills": ["e2e-testing-patterns"],
                "check_cadence_days": 7,
            },
            {
                "source_id": "dup-id",
                "domain": "01-web-automation",
                "source_kind": "github_release",
                "feed_url": "https://api.github.com/repos/c/d/releases/latest",
                "live_docs_url": None,
                "target_skills": ["e2e-testing-patterns"],
                "check_cadence_days": 7,
            },
        ],
    )
    with pytest.raises(ValueError, match="Duplicate source_id"):
        load_knowledge_sources(dup_registry)

    # Simulated HTTP 429 / timeout must retry boundedly and record structured error without crashing
    good_registry = _write_registry(
        tmp_path / "good.json",
        [
            {
                "source_id": "rate-limited",
                "domain": "01-web-automation",
                "source_kind": "github_release",
                "feed_url": "https://api.github.com/repos/microsoft/playwright/releases/latest",
                "live_docs_url": None,
                "target_skills": ["e2e-testing-patterns"],
                "check_cadence_days": 7,
            }
        ],
    )
    attempts = {"count": 0}

    def fake_urlopen(req: Any, timeout: float = 8.0) -> Any:
        attempts["count"] += 1
        raise urllib.error.HTTPError(
            url=req.full_url,
            code=429,
            msg="Too Many Requests",
            hdrs=None,  # type: ignore[arg-type]
            fp=None,
        )

    monkeypatch.setattr("tools.hub.qa_radar._urlopen_allowlisted", fake_urlopen)
    monkeypatch.setattr("tools.hub.qa_radar._sleep_backoff", lambda _sec: None)

    report = scan_knowledge_sources(
        registry_path=good_registry,
        state_path=tmp_path / "state.json",
        skills_dir=tmp_path / "empty_skills",
        timeout_seconds=1.0,
        max_retries=2,
        reference_date="2026-12-16",
    )
    assert attempts["count"] == 3  # 1 initial + 2 retries
    assert report.deltas == ()
    assert len(report.errors) == 1
    assert "429" in report.errors[0]


# ---------------------------------------------------------------------------
# 3. BOUNDARY SCENARIOS
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(("feed", "expected_error"), [
    ('<?xml version="1.0" encoding="utf-8"?><feed xmlns="http://www.w3.org/2005/Atom"></feed>', "Empty Atom/RSS"),
    ("<!DOCTYPE rss><rss/>", "DOCTYPE/ENTITY"),
    ("<! ENTITY sample 'value'><rss/>", "DOCTYPE/ENTITY"),
])
def test_radar_boundary_empty_feed_and_corrupt_state_recovery(
    tmp_path: Path, feed: str, expected_error: str
) -> None:
    from tools.hub.qa_radar import scan_knowledge_sources

    registry = _write_registry(
        tmp_path / "reg.json",
        [
            {
                "source_id": "empty-atom",
                "domain": "02-test-design",
                "source_kind": "atom_rss",
                "feed_url": "https://testing.googleblog.com/feeds/posts/default",
                "live_docs_url": None,
                "target_skills": ["review-spec"],
                "check_cadence_days": 14,
            }
        ],
    )
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    (fixtures / "empty-atom.xml").write_text(feed, encoding="utf-8")

    # Corrupt prior state file must recover cleanly without crashing
    state_path = tmp_path / "corrupt_state.json"
    state_path.write_text("{corrupt json", encoding="utf-8")

    report = scan_knowledge_sources(
        registry_path=registry,
        state_path=state_path,
        skills_dir=tmp_path / "no_skills",
        offline_fixtures_dir=fixtures,
        reference_date="2026-12-16",
    )
    assert report.sources_checked == 1
    assert report.deltas == ()
    assert len(report.errors) == 1
    assert "empty-atom" in report.errors[0]
    assert expected_error in report.errors[0]
    assert "empty-atom" not in json.loads(state_path.read_text(encoding="utf-8"))["sources"]


# ---------------------------------------------------------------------------
# 4. CLI & RESILIENCE SCENARIOS
# ---------------------------------------------------------------------------
def test_radar_cli_check_stale_and_offline_fixtures_json(tmp_path: Path) -> None:
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    registry = _write_registry(
        tmp_path / "reg.json",
        [
            {
                "source_id": "playwright-releases",
                "domain": "01-web-automation",
                "source_kind": "github_release",
                "feed_url": "https://api.github.com/repos/microsoft/playwright/releases/latest",
                "live_docs_url": "https://playwright.dev/docs/intro",
                "target_skills": ["e2e-testing-patterns"],
                "check_cadence_days": 7,
            }
        ],
    )
    (fixtures / "playwright-releases.json").write_text(
        json.dumps(
            {
                "tag_name": "v1.55.0",
                "html_url": "https://github.com/microsoft/playwright/releases/tag/v1.55.0",
                "published_at": "2026-12-16T00:00:00Z",
                "body": "WebDriver BiDi support improvements.",
            }
        ),
        encoding="utf-8",
    )

    proc = run_cli_inprocess(
        [
            sys.executable,
            str(RADAR_SCRIPT),
            "--registry",
            str(registry),
            "--state",
            str(tmp_path / "state.json"),
            "--offline-fixtures",
            str(fixtures),
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr={proc.stderr}\nstdout={proc.stdout}"
    data = json.loads(proc.stdout)
    assert data["sources_checked"] == 1
    assert len(data["deltas"]) == 1
    assert data["deltas"][0]["latest_ref"] == "v1.55.0"

    proc_stale = run_cli_inprocess(
        [
            sys.executable,
            str(RADAR_SCRIPT),
            "--check-stale",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_stale.returncode == 0, f"stderr={proc_stale.stderr}"
    stale_data = json.loads(proc_stale.stdout)
    assert "stale_skills" in stale_data
    assert "sources_checked" in stale_data
