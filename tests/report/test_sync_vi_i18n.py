#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/report/test_sync_vi_i18n.py — 4-Scenario TDD Suite for Multi-Provider Vietnamese i18n
Auto-Sync and .github/workflows/auto_translate_vi.yml security contract.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import patch

import pytest

from tests.helpers.cli_harness import run_cli_inprocess

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "auto_translate_vi.yml"
BASELINE_HASHES_PATH = REPO_ROOT / "website" / "i18n" / ".translation-hashes.json"

PINNED_SHA_RE = re.compile(r"^[^@\s]+@[0-9a-f]{40}$")
USES_LINE_RE = re.compile(r"^\s*-?\s*uses:\s*([^\s#]+)")


class _FakeHTTPResp:
    """Minimal stdlib urllib response stub for deterministic provider tests."""

    def __init__(self, raw_bytes: bytes, status: int = 200, content_type: Optional[str] = "application/json") -> None:
        self._raw = raw_bytes
        self.status = status
        self.headers: Optional[Dict[str, str]] = {"Content-Type": content_type} if content_type is not None else None

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> "_FakeHTTPResp":
        return self

    def __exit__(self, *_args: Any) -> None:
        return None


def _make_mini_repo(root: Path) -> Path:
    """Creates a minimal synthetic Hub repo with 1 skill and 1 ADR."""
    (root / "skills" / "01-demo" / "alpha-skill").mkdir(parents=True)
    (root / "skills" / "01-demo" / "alpha-skill" / "SKILL.md").write_text(
        '---\nname: alpha-skill\nversion: 1.0.0\nlast_verified: "2026-12-01"\n---\n# Alpha Skill\n\nRun `synapse verify`.\n',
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
# 1. POSITIVE: Stale Detection, Frontmatter-Exempt Skill Hashing & Providers
# ---------------------------------------------------------------------------


def test_positive_detects_and_translates_new_and_modified_skills_and_adrs(tmp_path: Path) -> None:
    import tools.report.sync_vi_i18n as mod

    assert mod.DEFAULT_MODEL == "gemini-3.8-flash"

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

    report = mod.sync_translations(str(repo), translator=fake_translator, model="gemini-3.8-flash")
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

    # Re-running immediately detects ZERO stale items (0 API calls)
    assert mod.detect_stale_translations(repo) == []
    second_report = mod.sync_translations(str(repo), translator=fake_translator)
    assert second_report.pending_count == 0
    assert second_report.translated_count == 0
    assert len(calls) == 2

    # Updating ONLY YAML frontmatter (e.g. last_verified / freshness_ttl_days) must NOT trigger re-translation
    (repo / "skills" / "01-demo" / "alpha-skill" / "SKILL.md").write_text(
        '---\nname: alpha-skill\nversion: 1.0.0\nlast_verified: "2026-12-16"\nfreshness_ttl_days: 90\n---\n# Alpha Skill\n\nRun `synapse verify`.\n',
        encoding="utf-8",
    )
    assert mod.detect_stale_translations(repo) == []

    # Editing the English Markdown body DOES trigger re-translation for ONLY that skill (not the ADR)
    (repo / "skills" / "01-demo" / "alpha-skill" / "SKILL.md").write_text(
        '---\nname: alpha-skill\nversion: 1.1.0\nlast_verified: "2026-12-16"\n---\n# Alpha Skill Updated\n\nNew step.\n',
        encoding="utf-8",
    )
    stale_after_edit = mod.detect_stale_translations(repo)
    assert [(p.kind, p.item_id, p.reason) for p in stale_after_edit] == [
        ("skill", "alpha-skill", "source_changed"),
    ]
    third_report = mod.sync_translations(str(repo), translator=fake_translator)
    assert third_report.translated_count == 1
    assert len(calls) == 3


def test_positive_provider_routing_and_gemini_anthropic_openai_payloads() -> None:
    import tools.report.sync_vi_i18n as mod

    assert mod.resolve_provider_route("gemini-3.8-flash") == (
        "gemini",
        "GEMINI_API_KEY",
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent",
    )
    assert mod.resolve_provider_route("claude-haiku-5.5") == (
        "anthropic",
        "ANTHROPIC_API_KEY",
        "https://api.anthropic.com/v1/messages",
    )
    assert mod.resolve_provider_route("deepseek-v4.1-flash") == (
        "deepseek",
        "DEEPSEEK_API_KEY",
        "https://api.deepseek.com/chat/completions",
    )
    assert mod.resolve_provider_route("gpt-6-luna") == (
        "openai",
        "OPENAI_API_KEY",
        "https://api.openai.com/v1/chat/completions",
    )

    # Gemini call passes key strictly via x-goog-api-key header (never query string) and extracts candidates text
    seen_reqs: List[Any] = []

    def fake_gemini_open(req: Any, timeout: float = 90.0) -> _FakeHTTPResp:
        seen_reqs.append((req, timeout))
        body = {"candidates": [{"content": {"parts": [{"text": "SUMMARY: Tom tat\n---BODY---\n# Noi dung\n"}]}}]}
        return _FakeHTTPResp(json.dumps(body).encode("utf-8"))

    with patch("urllib.request.urlopen", side_effect=fake_gemini_open):
        out = mod.call_llm_provider("sys prompt", "user doc", model="gemini-3.8-flash", token="gem-secret")

    assert out.startswith("SUMMARY: Tom tat")
    req_obj, _to = seen_reqs[0]
    assert "gem-secret" not in req_obj.full_url
    assert req_obj.get_header("X-goog-api-key") == "gem-secret"
    sent_payload = json.loads(req_obj.data.decode("utf-8"))
    assert sent_payload["generationConfig"]["maxOutputTokens"] == 8192

    # Anthropic call extracts content text blocks
    anth_payload = {"content": [{"type": "text", "text": "SUMMARY: Anth\n---BODY---\n# Anth\n"}]}
    with patch("urllib.request.urlopen", return_value=_FakeHTTPResp(json.dumps(anth_payload).encode("utf-8"))):
        anth_out = mod.call_llm_provider("sys", "usr", model="claude-haiku-5.5", token="anth-secret")
    assert anth_out.startswith("SUMMARY: Anth")

    # OpenAI / DeepSeek routes through OpenAI-compatible choices extraction
    oai_payload = {"choices": [{"message": {"content": "SUMMARY: OAI\n---BODY---\n# OAI\n"}}]}
    with patch("urllib.request.urlopen", return_value=_FakeHTTPResp(json.dumps(oai_payload).encode("utf-8"))):
        oai_out = mod.call_llm_provider("sys", "usr", model="gpt-6-luna", token="oai-secret")
    assert oai_out.startswith("SUMMARY: OAI")


def test_positive_live_repo_baseline_hashes_and_workflow_security_contract() -> None:
    import tools.report.sync_vi_i18n as mod

    # Live repo has committed baseline hash manifest and zero stale translations today
    assert BASELINE_HASHES_PATH.is_file(), "Missing website/i18n/.translation-hashes.json baseline"
    assert not BASELINE_HASHES_PATH.read_bytes().startswith(b"\xef\xbb\xbf")
    assert mod.detect_stale_translations(REPO_ROOT) == []

    # Workflow exists, uses multi-provider secrets (Gemini default), removes retired GitHub Models,
    # preserves least-privilege top-level permissions, SHA pinning, error-log visibility, and strict allowlist
    assert WORKFLOW_PATH.is_file(), "Missing .github/workflows/auto_translate_vi.yml"
    wf_text = WORKFLOW_PATH.read_text(encoding="utf-8")
    top_section = wf_text.split("jobs:", 1)[0]
    assert "contents: write" not in top_section
    assert "pull-requests: write" not in top_section
    assert "models: read" not in wf_text
    assert "openai/gpt-4o-mini" not in wf_text
    assert "GEMINI_API_KEY" in wf_text
    assert "gemini-3.8-flash" in wf_text
    assert "SYNC_EXIT" in wf_text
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
# 2. NEGATIVE: Missing Credentials, Non-HTTPS Endpoint, Plain-Text / Malformed Output Fail Closed
# ---------------------------------------------------------------------------


def test_negative_missing_credentials_bad_endpoint_and_malformed_response_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import tools.report.sync_vi_i18n as mod

    repo = _make_mini_repo(tmp_path / "neg_repo")

    for key in ("GEMINI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "DEEPSEEK_API_KEY", "GITHUB_TOKEN", "GH_TOKEN"):
        monkeypatch.delenv(key, raising=False)

    # Missing provider credentials when stale items exist raises ValueError fail-closed
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        mod.sync_translations(str(repo), token="")

    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        mod.call_llm_provider("sys", "user", model="gemini-3.8-flash", token="")

    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        mod.call_gemini_api("sys", "user", api_key="")

    with pytest.raises(ValueError, match="ANTHROPIC_API_KEY"):
        mod.call_anthropic_api("sys", "user", api_key="", model="claude-haiku-5.5")

    # Custom endpoint without any API token fails closed; with explicit token routes to call_openai_compatible
    with pytest.raises(ValueError, match="Missing API token"):
        mod.sync_translations(str(repo), endpoint="https://api.example.com/v1/chat/completions", token="")

    custom_calls: List[Tuple[str, str, str]] = []

    def fake_openai(sys_p: str, usr_p: str, token: str, model: str = "", endpoint: str = "", timeout: float = 90.0) -> str:
        custom_calls.append((token, model, endpoint))
        return "SUMMARY: Custom VI\n---BODY---\n# Custom VI Body\n"

    with patch.object(mod, "call_openai_compatible", side_effect=fake_openai):
        custom_rep = mod.sync_translations(
            str(repo),
            token="explicit-tok",
            model="custom-model",
            endpoint="https://api.example.com/v1/chat/completions",
            max_items=1,
        )
    assert custom_rep.translated_count == 1
    assert custom_calls == [("explicit-tok", "custom-model", "https://api.example.com/v1/chat/completions")]

    # Non-HTTPS custom endpoint rejected fail-closed (SSRF defense)
    with pytest.raises(ValueError, match="HTTPS"):
        mod.call_openai_compatible("sys", "user", token="tok", endpoint="http://127.0.0.1/v1")

    with pytest.raises(ValueError, match="HTTPS"):
        mod._post_json_https("http://127.0.0.1/v1", {}, {})

    # Empty token on call_openai_compatible rejected
    with pytest.raises(ValueError, match="Missing API token"):
        mod.call_openai_compatible("sys", "user", token="", endpoint="https://api.openai.com/v1/chat/completions")

    # Non-object JSON payload rejected fail-closed
    with patch("urllib.request.urlopen", return_value=_FakeHTTPResp(b'["not-an-object"]')):
        with pytest.raises(ValueError, match="JSON object"):
            mod._post_json_https("https://api.example.com/v1", {}, {})

    # Malformed Gemini and Anthropic payloads fail closed
    for bad_gem in ({"candidates": []}, {"candidates": [{}]}, {"candidates": [{"content": {"parts": [{"text": "  "}]}}]}):
        with patch("urllib.request.urlopen", return_value=_FakeHTTPResp(json.dumps(bad_gem).encode("utf-8"))):
            with pytest.raises(ValueError):
                mod.call_gemini_api("sys", "user", api_key="k")

    for bad_anth in ({"content": []}, {"content": [{"text": "   "}]}):
        with patch("urllib.request.urlopen", return_value=_FakeHTTPResp(json.dumps(bad_anth).encode("utf-8"))):
            with pytest.raises(ValueError):
                mod.call_anthropic_api("sys", "user", api_key="k", model="claude-haiku-5.5")

    # Malformed translation response (missing body or separator) raises ValueError and does not corrupt disk
    with pytest.raises(ValueError):
        mod._parse_translation_response("just plain text without marker")
    with pytest.raises(ValueError):
        mod._parse_translation_response("SUMMARY: only summary\n---BODY---\n   ")

    # Failing translator records item in failed_items and does NOT update its hash
    repo2 = _make_mini_repo(tmp_path / "neg_repo_2")

    def broken_translator(_sys: str, _usr: str) -> str:
        return "broken output"

    report = mod.sync_translations(str(repo2), translator=broken_translator)
    assert report.translated_count == 0
    assert len(report.failed_items) == 2
    assert mod.load_hash_manifest(repo2) == {}


# ---------------------------------------------------------------------------
# 3. BOUNDARY: CRLF Normalization, Max-Items Cap, Fenced Output & Non-JSON Endpoint Guard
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

    # OpenAI-compatible HTTP response validation branches (valid, non-JSON plain text like retired API, invalid payloads)
    with patch(
        "urllib.request.urlopen",
        return_value=_FakeHTTPResp(json.dumps({"choices": [{"message": {"content": "OK"}}]}).encode("utf-8")),
    ):
        assert (
            mod.call_openai_compatible("sys", "usr", token="tok", endpoint="https://api.openai.com/v1/chat/completions")
            == "OK"
        )
        assert (
            mod.call_llm_provider(
                "sys", "usr", model="custom", token="tok", endpoint="https://api.openai.com/v1/chat/completions"
            )
            == "OK"
        )

    # Retired endpoints returning HTTP 200 text/plain "OK" raise clear ValueError including content-type
    with patch("urllib.request.urlopen", return_value=_FakeHTTPResp(b"OK", content_type="text/plain")):
        with pytest.raises(ValueError, match=r"non-JSON.*text/plain"):
            mod.call_openai_compatible("sys", "usr", token="tok", endpoint="https://example.invalid/v1/chat/completions")

    # Non-JSON response with missing headers degrades safely without AttributeError
    with patch("urllib.request.urlopen", return_value=_FakeHTTPResp(b"OK", content_type=None)):
        with pytest.raises(ValueError, match="non-JSON"):
            mod.call_openai_compatible("sys", "usr", token="tok", endpoint="https://example.invalid/v1/chat/completions")

    bad_payloads: Tuple[Dict[str, Any], ...] = (
        {"choices": []},
        {"choices": "not-a-list"},
        {"choices": [{"message": {"content": "   "}}]},
        {"choices": [{"message": {"content": 42}}]},
    )
    for bad_payload in bad_payloads:
        with patch("urllib.request.urlopen", return_value=_FakeHTTPResp(json.dumps(bad_payload).encode("utf-8"))):
            with pytest.raises(ValueError):
                mod.call_openai_compatible(
                    "sys", "usr", token="tok", endpoint="https://api.openai.com/v1/chat/completions"
                )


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
