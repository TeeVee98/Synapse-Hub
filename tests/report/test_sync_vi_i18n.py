#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/report/test_sync_vi_i18n.py — 4-Scenario TDD Suite for GitHub Models Vietnamese i18n Auto-Sync
and .github/workflows/auto_translate_vi.yml security contract.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
import re
from tests.helpers.cli_harness import run_cli_inprocess
import sys
from pathlib import Path
from typing import Any, List, Tuple
from unittest.mock import patch

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "auto_translate_vi.yml"
BASELINE_HASHES_PATH = REPO_ROOT / "website" / "i18n" / ".translation-hashes.json"

PINNED_SHA_RE = re.compile(r"^[^@\s]+@[0-9a-f]{40}$")
USES_LINE_RE = re.compile(r"^\s*-?\s*uses:\s*([^\s#]+)")


def _make_mini_repo(root: Path) -> Path:
    """Creates a minimal synthetic Hub repo with 1 skill and 1 ADR."""
    (root / "skills" / "01-demo" / "alpha-skill").mkdir(parents=True)
    (root / "skills" / "01-demo" / "alpha-skill" / "SKILL.md").write_text(
        "---\nname: alpha-skill\nversion: 1.0.0\n---\n# Alpha Skill\n\nRun `synapse verify`.\n",
        encoding="utf-8",
    )
    (root / "skills_index.json").write_text(
        json.dumps(
            {
                "skills": [
                    {
                        "id": "alpha-skill",
                        "domain": "01-demo",
                        "path": "skills/01-demo/alpha-skill/SKILL.md",
                        "stack_triggers": ["demo"],
                        "summary": "Verify alpha flows",
                    }
                ]
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (root / "docs" / "adr").mkdir(parents=True)
    (root / "docs" / "adr" / "ADR-0001-demo.md").write_text(
        "# ADR-0001: Demo Decision\n\n## Context\nKeep things simple.\n",
        encoding="utf-8",
    )
    (root / "website" / "i18n" / "skills-vi").mkdir(parents=True)
    (root / "website" / "i18n" / "adrs-vi").mkdir(parents=True)
    (root / "website" / "i18n" / "vi.json").write_text(
        json.dumps({"skill_summaries": {}, "adr_titles": {}}, indent=2),
        encoding="utf-8",
    )
    return root


# ---------------------------------------------------------------------------
# 1. POSITIVE: Stale Detection, Incremental Translation & Baseline Parity
# ---------------------------------------------------------------------------


def test_positive_detects_and_translates_new_and_modified_skills_and_adrs(tmp_path: Path) -> None:
    import tools.report.sync_vi_i18n as mod

    repo = _make_mini_repo(tmp_path / "repo")

    # Initially both skill and ADR are missing VI translations
    pending = mod.detect_stale_translations(repo)
    assert [(p.kind, p.item_id, p.reason) for p in pending] == [
        ("skill", "alpha-skill", "missing_translation"),
        ("adr", "ADR-0001-demo", "missing_translation"),
    ]
    with pytest.raises(FrozenInstanceError):
        pending[0].reason = "mutated"  # type: ignore[misc]

    calls: List[Tuple[str, str]] = []

    def fake_translator(system_prompt: str, user_prompt: str) -> str:
        calls.append((system_prompt, user_prompt))
        if "alpha-skill" in user_prompt:
            return "SUMMARY: Kiểm thử luồng alpha\n---BODY---\n# Alpha Skill VI\n\nChạy `synapse verify`.\n"
        return "SUMMARY: ADR-0001: Quyết định demo\n---BODY---\n# ADR-0001: Quyết định demo\n\nGiữ mọi thứ gọn gàng.\n"

    report = mod.sync_translations(str(repo), translator=fake_translator, model="openai/gpt-4o-mini")
    with pytest.raises(FrozenInstanceError):
        report.translated_count = 99  # type: ignore[misc]
    assert report.pending_count == 2
    assert report.translated_count == 2
    assert report.skipped_count == 0
    assert report.failed_items == ()
    assert len(calls) == 2
    assert calls[0][0] == mod.SYSTEM_PROMPT_SKILL
    assert "English Specification:" in calls[0][1]
    assert "---" not in calls[0][1]
    assert calls[1][0] == mod.SYSTEM_PROMPT_ADR
    assert "English ADR:" in calls[1][1]

    # Translated files, vi.json entries, and .translation-hashes.json written cleanly (UTF-8 No BOM, unescaped UTF-8)
    vi_skill = repo / "website" / "i18n" / "skills-vi" / "alpha-skill.md"
    vi_adr = repo / "website" / "i18n" / "adrs-vi" / "ADR-0001-demo.md"
    assert vi_skill.is_file() and "# Alpha Skill VI" in vi_skill.read_text(encoding="utf-8")
    assert not vi_skill.read_bytes().startswith(b"\xef\xbb\xbf")
    assert vi_adr.is_file() and "# ADR-0001: Quyết định demo" in vi_adr.read_text(encoding="utf-8")

    vi_json_raw = (repo / "website" / "i18n" / "vi.json").read_text(encoding="utf-8")
    assert "Kiểm thử luồng alpha" in vi_json_raw
    vi_json = json.loads(vi_json_raw)
    assert vi_json["skill_summaries"]["alpha-skill"] == "Kiểm thử luồng alpha"
    assert vi_json["adr_titles"]["ADR-0001-demo"] == "ADR-0001: Quyết định demo"

    # Re-running immediately detects ZERO stale items (0 API calls!)
    assert mod.detect_stale_translations(repo) == []
    second_report = mod.sync_translations(str(repo), translator=fake_translator)
    assert second_report.pending_count == 0
    assert second_report.translated_count == 0
    assert len(calls) == 2

    # Editing ONLY the English SKILL.md triggers re-translation for ONLY that skill (not the ADR)
    (repo / "skills" / "01-demo" / "alpha-skill" / "SKILL.md").write_text(
        "---\nname: alpha-skill\nversion: 1.1.0\n---\n# Alpha Skill Updated\n\nNew step.\n",
        encoding="utf-8",
    )
    stale_after_edit = mod.detect_stale_translations(repo)
    assert [(p.kind, p.item_id, p.reason) for p in stale_after_edit] == [
        ("skill", "alpha-skill", "source_changed"),
    ]
    third_report = mod.sync_translations(str(repo), translator=fake_translator)
    assert third_report.translated_count == 1
    assert len(calls) == 3


def test_positive_live_repo_baseline_hashes_and_workflow_security_contract() -> None:
    import tools.report.sync_vi_i18n as mod

    # Live repo has committed baseline hash manifest and zero stale translations today
    assert BASELINE_HASHES_PATH.is_file(), "Missing website/i18n/.translation-hashes.json baseline"
    assert not BASELINE_HASHES_PATH.read_bytes().startswith(b"\xef\xbb\xbf")
    assert mod.detect_stale_translations(REPO_ROOT) == []

    # Workflow exists, enforces least-privilege top-level permissions, models: read, SHA pinning, and strict allowlist
    assert WORKFLOW_PATH.is_file(), "Missing .github/workflows/auto_translate_vi.yml"
    wf_text = WORKFLOW_PATH.read_text(encoding="utf-8")
    top_section = wf_text.split("jobs:", 1)[0]
    assert "contents: write" not in top_section
    assert "pull-requests: write" not in top_section
    assert "models: read" in wf_text
    assert "translate-and-verify:" in wf_text
    assert "publish-translation-pr:" in wf_text
    assert "needs: [translate-and-verify]" in wf_text
    assert "website/i18n/" in wf_text
    assert "persist-credentials: false" in wf_text
    assert "skills/**/SKILL.md" in wf_text
    assert "docs/adr/ADR-*.md" in wf_text

    unpinned: List[str] = []
    for line_no, line in enumerate(wf_text.splitlines(), 1):
        m = USES_LINE_RE.match(line)
        if m:
            ref = m.group(1).strip().strip("\"'")
            if not ref.startswith("./") and not PINNED_SHA_RE.fullmatch(ref):
                unpinned.append(f"{line_no}:{ref}")
    assert unpinned == [], f"Unpinned actions in auto_translate_vi.yml: {unpinned}"


# ---------------------------------------------------------------------------
# 2. NEGATIVE: Missing Token, Non-HTTPS Endpoint, Malformed LLM Output Fail Closed
# ---------------------------------------------------------------------------


def test_negative_missing_token_bad_endpoint_and_malformed_response_fail_closed(tmp_path: Path) -> None:
    import tools.report.sync_vi_i18n as mod

    repo = _make_mini_repo(tmp_path / "neg_repo")

    # Missing token when stale items exist raises ValueError
    with pytest.raises(ValueError, match="GITHUB_TOKEN"):
        mod.sync_translations(str(repo), token="")

    # Non-HTTPS endpoint rejected fail-closed (SSRF defense)
    with pytest.raises(ValueError, match="HTTPS"):
        mod.call_github_models("sys", "user", token="tok", endpoint="http://127.0.0.1/v1")

    # Malformed response (missing body or separator) raises ValueError and does not corrupt disk
    with pytest.raises(ValueError):
        mod._parse_translation_response("just plain text without marker")
    with pytest.raises(ValueError):
        mod._parse_translation_response("SUMMARY: only summary\n---BODY---\n   ")

    # Failing translator records item in failed_items and does NOT update its hash
    def broken_translator(_sys: str, _usr: str) -> str:
        return "broken output"

    report = mod.sync_translations(str(repo), translator=broken_translator)
    assert report.translated_count == 0
    assert len(report.failed_items) == 2
    assert mod.load_hash_manifest(repo) == {}


# ---------------------------------------------------------------------------
# 3. BOUNDARY: CRLF Normalization, Max-Items Cap, Fenced Output & Corrupted Hash File
# ---------------------------------------------------------------------------


def test_boundary_crlf_hash_parity_max_items_cap_and_corrupted_hashes(tmp_path: Path) -> None:
    import tools.report.sync_vi_i18n as mod

    # CRLF vs LF produces identical SHA-256 (cross-platform Windows/Linux determinism)
    assert mod._sha256_text("line1\r\nline2\r\n") == mod._sha256_text("line1\nline2\n")

    # Corrupted .translation-hashes.json degrades cleanly to empty dict
    repo = _make_mini_repo(tmp_path / "bnd_repo")
    (repo / "website" / "i18n" / ".translation-hashes.json").write_text("{bad-json", encoding="utf-8")
    assert mod.load_hash_manifest(repo) == {}

    # Response wrapped in outer ```markdown fence is cleanly unwrapped
    summary, body = mod._parse_translation_response(
        "```markdown\nSUMMARY: Tom tat gon\n---BODY---\n# Tieu de\n\n```bash\necho hi\n```\n```"
    )
    assert summary == "Tom tat gon"
    assert body.startswith("# Tieu de")
    assert "echo hi" in body

    # max_items=1 translates strictly 1 item and leaves remaining pending
    report = mod.sync_translations(
        str(repo),
        translator=lambda _s, _u: "SUMMARY: One\n---BODY---\n# Translated One\n",
        max_items=1,
    )
    assert report.pending_count == 2
    assert report.translated_count == 1
    assert report.skipped_count == 1
    assert len(mod.detect_stale_translations(repo)) == 1

    # dry_run=True makes zero API calls and zero writes
    dry_calls: List[str] = []

    def should_not_run(_s: str, usr: str) -> str:
        dry_calls.append(usr)
        return ""

    dry = mod.sync_translations(str(repo), translator=should_not_run, dry_run=True)
    assert dry.dry_run is True
    assert dry.pending_count == 1
    assert dry.translated_count == 0
    assert dry_calls == []

    # init_baseline populates hashes ONLY for items that already have VI translations
    hashes = mod.build_baseline_hashes(repo)
    assert list(hashes.keys()) == ["skill:alpha-skill"]

    # Frontmatter stripping boundaries
    assert mod._strip_frontmatter_body("") == ""
    assert mod._strip_frontmatter_body("# Plain only") == "# Plain only"
    assert mod._strip_frontmatter_body("---\nname: demo\n---\n# Body") == "# Body"

    # Hash manifest filters non-string values and preserves unescaped UTF-8 keys
    (repo / "website" / "i18n" / ".translation-hashes.json").write_text(
        json.dumps({"ok": "abc", "bad_int": 123, "bad_none": None}),
        encoding="utf-8",
    )
    assert mod.load_hash_manifest(repo) == {"ok": "abc"}
    saved_hash = mod.save_hash_manifest(repo, {"skill:tiếng-việt": "deadbeef"})
    assert "tiếng-việt" in saved_hash.read_text(encoding="utf-8")

    # Malformed skills_index.json entries are strictly filtered out
    (repo / "skills_index.json").write_text(
        json.dumps(
            {
                "skills": [
                    "not-a-dict",
                    {"id": "no-path"},
                    {"path": "skills/01-demo/alpha-skill/SKILL.md"},
                    {"id": "missing-file", "path": "skills/01-demo/nope/SKILL.md"},
                    {"id": "   ", "path": "skills/01-demo/alpha-skill/SKILL.md"},
                    {"id": "alpha-skill", "path": "skills/01-demo/alpha-skill/SKILL.md"},
                ]
            }
        ),
        encoding="utf-8",
    )
    entries = mod._iter_source_entries(repo)
    assert [e[1] for e in entries if e[0] == "skill"] == ["alpha-skill"]

    # GitHub Models HTTP response validation branches (valid, empty/non-list choices, empty/non-str content)
    class _FakeResp:
        def __init__(self, payload: Any) -> None:
            self._raw = json.dumps(payload).encode("utf-8")

        def read(self) -> bytes:
            return self._raw

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *_args: Any) -> None:
            return None

    with patch("urllib.request.urlopen", return_value=_FakeResp({"choices": [{"message": {"content": "OK"}}]})):
        assert mod.call_github_models("sys", "usr", token="tok") == "OK"
    for bad_payload in (
        {"choices": []},
        {"choices": "not-a-list"},
        {"choices": [{"message": {"content": "   "}}]},
        {"choices": [{"message": {"content": 42}}]},
    ):
        with patch("urllib.request.urlopen", return_value=_FakeResp(bad_payload)):
            with pytest.raises(ValueError):
                mod.call_github_models("sys", "usr", token="tok")


# ---------------------------------------------------------------------------
# 4. RESILIENCE & CLI CONTRACT: --check --json and --dry-run --json Modes
# ---------------------------------------------------------------------------


def test_resilience_cli_check_and_dry_run_json_contract(tmp_path: Path) -> None:
    # Live repo --check --json exits 0 with pending_count == 0
    proc_live = run_cli_inprocess(
        [sys.executable, "tools/report/sync_vi_i18n.py", "--check", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_live.returncode == 0, proc_live.stderr
    live_payload = json.loads(proc_live.stdout)
    assert live_payload["pending_count"] == 0
    assert live_payload["failed_items"] == []

    # Synthetic repo with missing translations: --check exits 1, --dry-run exits 0 without writing
    repo = _make_mini_repo(tmp_path / "cli_repo")
    proc_check = run_cli_inprocess(
        [sys.executable, "tools/report/sync_vi_i18n.py", "--repo-root", str(repo), "--check", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_check.returncode == 1
    chk_payload = json.loads(proc_check.stdout)
    assert chk_payload["pending_count"] == 2
    assert not (repo / "website" / "i18n" / ".translation-hashes.json").exists()

    proc_dry = run_cli_inprocess(
        [sys.executable, "tools/report/sync_vi_i18n.py", "--repo-root", str(repo), "--dry-run", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_dry.returncode == 0
    dry_payload = json.loads(proc_dry.stdout)
    assert dry_payload["dry_run"] is True
    assert dry_payload["pending_count"] == 2
    assert dry_payload["translated_count"] == 0
