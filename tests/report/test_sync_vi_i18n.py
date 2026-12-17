#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/report/test_sync_vi_i18n.py — 4-Scenario TDD Suite for Multi-Provider Vietnamese i18n
Auto-Sync (with 404/429/503 model failover + RPM pacing) and .github/workflows/auto_translate_vi.yml.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import io
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import patch
import urllib.error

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


def _make_http_error(code: int, url: str = "https://generativelanguage.googleapis.com/v1beta/models/x", body: str = "quota") -> urllib.error.HTTPError:
    return urllib.error.HTTPError(url, code, f"HTTP {code}", hdrs=None, fp=io.BytesIO(body.encode("utf-8")))  # type: ignore[arg-type]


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
# 1. POSITIVE: Stale Detection, Frontmatter-Exempt Hashing & Multi-Model Failover
# ---------------------------------------------------------------------------


def test_positive_detects_and_translates_new_and_modified_skills_and_adrs(tmp_path: Path) -> None:
    import tools.report.sync_vi_i18n as mod

    assert mod.DEFAULT_MODEL == "gemini-3.8-flash"
    assert mod.GEMINI_API_FALLBACK_MODELS == (
        "gemini-3.8-flash",
        "gemini-4-hydrogen",
        "gemini-3.5-flash-lite",
        "gemini-flash-latest",
    )

    repo = _make_mini_repo(tmp_path / "repo")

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

    report = mod.sync_translations(str(repo), translator=fake_translator, model="gemini-3.8-flash", min_interval_sec=0.0)
    with pytest.raises(FrozenInstanceError):
        report.translated_count = 99  # type: ignore[misc]
    assert report.pending_count == 2
    assert report.translated_count == 2
    assert report.skipped_count == 0
    assert report.failed_items == ()
    assert len(calls) == 2

    vi_skill = repo / "website" / "i18n" / "skills-vi" / "alpha-skill.md"
    vi_adr = repo / "website" / "i18n" / "adrs-vi" / "ADR-0001-demo.md"
    assert vi_skill.is_file() and "# Alpha Skill VI" in vi_skill.read_text(encoding="utf-8")
    assert not vi_skill.read_bytes().startswith(b"\xef\xbb\xbf")
    assert vi_adr.is_file() and "# ADR-0001: Quyết định demo" in vi_adr.read_text(encoding="utf-8")

    # Updating ONLY YAML frontmatter must NOT trigger re-translation
    (repo / "skills" / "01-demo" / "alpha-skill" / "SKILL.md").write_text(
        '---\nname: alpha-skill\nversion: 1.0.0\nlast_verified: "2026-12-16"\nfreshness_ttl_days: 90\n---\n# Alpha Skill\n\nRun `synapse verify`.\n',
        encoding="utf-8",
    )
    assert mod.detect_stale_translations(repo) == []

    # Editing the English Markdown body DOES trigger re-translation for ONLY that skill
    (repo / "skills" / "01-demo" / "alpha-skill" / "SKILL.md").write_text(
        '---\nname: alpha-skill\nversion: 1.1.0\nlast_verified: "2026-12-16"\n---\n# Alpha Skill Updated\n\nNew step.\n',
        encoding="utf-8",
    )
    stale_after_edit = mod.detect_stale_translations(repo)
    assert [(p.kind, p.item_id, p.reason) for p in stale_after_edit] == [
        ("skill", "alpha-skill", "source_changed"),
    ]
    third_report = mod.sync_translations(str(repo), translator=fake_translator, min_interval_sec=0.0)
    assert third_report.translated_count == 1
    assert len(calls) == 3


def test_positive_gemini_429_503_and_cross_provider_failover(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import tools.report.sync_vi_i18n as mod

    for key in ("GEMINI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "DEEPSEEK_API_KEY", "SYNAPSE_GEMINI_API_MODEL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "gem-live-key")

    # Verify candidate ordering, deduplication, empty-model default, and SYNAPSE_GEMINI_API_MODEL override
    monkeypatch.setenv("OPENAI_API_KEY", "oai-key")
    cands_default = [m for m, _p, _k in mod._build_candidate_models("")]
    assert cands_default[0] == "gemini-3.8-flash"
    assert len(cands_default) == len(set(cands_default))
    assert "" not in cands_default

    cands_custom = [m for m, _p, _k in mod._build_candidate_models("gemini-custom-preview")]
    assert cands_custom[0] == "gemini-custom-preview"
    assert len(cands_custom) == len(set(cands_custom))

    monkeypatch.setenv("SYNAPSE_GEMINI_API_MODEL", "gemini-env-pinned")
    cands_override_gem = [m for m, _p, _k in mod._build_candidate_models("gemini-3.8-flash")]
    assert cands_override_gem[0] == "gemini-env-pinned"
    cands_override_oai = [m for m, _p, _k in mod._build_candidate_models("gpt-6-luna")]
    assert cands_override_oai[0] == "gpt-6-luna"
    assert "gemini-env-pinned" not in cands_override_oai
    monkeypatch.delenv("SYNAPSE_GEMINI_API_MODEL", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    # Verify _InferenceHTTPError string message preserves exact message (not raw tuple args)
    http_err = mod._InferenceHTTPError(429, "quota exceeded exact")
    assert str(http_err) == "quota exceeded exact"
    assert http_err.status_code == 429

    # Case A: 429 on gemini-3.8-flash permanently exhausts it for this run and seamlessly fails over to gemini-4-hydrogen
    repo = _make_mini_repo(tmp_path / "failover_repo")
    attempted_urls: List[str] = []

    def fake_urlopen_429(req: Any, timeout: float = 90.0) -> _FakeHTTPResp:
        attempted_urls.append(req.full_url)
        if "gemini-3.8-flash" in req.full_url:
            raise _make_http_error(429, req.full_url, "Quota exceeded")
        payload = {"candidates": [{"content": {"parts": [{"text": "SUMMARY: Ban dich VI\n---BODY---\n# Noi dung VI\n"}]}}]}
        return _FakeHTTPResp(json.dumps(payload).encode("utf-8"))

    with patch("urllib.request.urlopen", side_effect=fake_urlopen_429):
        rep = mod.sync_translations(str(repo), model="gemini-3.8-flash", min_interval_sec=0.0)

    assert rep.translated_count == 2
    assert rep.failed_items == ()
    assert "gemini-4-hydrogen" in rep.models_used
    # Item 1 hit 3.8-flash (429) -> 4-hydrogen (200); Item 2 skipped exhausted 3.8-flash -> went straight to 4-hydrogen (200)
    assert len(attempted_urls) == 3
    assert "gemini-3.8-flash" in attempted_urls[0]
    assert "gemini-4-hydrogen" in attempted_urls[1]
    assert "gemini-4-hydrogen" in attempted_urls[2]

    # Case B: Transient 503 fails over for that call WITHOUT permanently exhausting the model
    exhausted: set[str] = set()
    urls_503: List[str] = []

    def fake_urlopen_503(req: Any, timeout: float = 90.0) -> _FakeHTTPResp:
        urls_503.append(req.full_url)
        if "gemini-3.8-flash" in req.full_url:
            raise _make_http_error(503, req.full_url, "Service unavailable")
        payload = {"candidates": [{"content": {"parts": [{"text": "OK_503_RECOVERY"}]}}]}
        return _FakeHTTPResp(json.dumps(payload).encode("utf-8"))

    with patch("urllib.request.urlopen", side_effect=fake_urlopen_503):
        out_503, used_model = mod.call_llm_with_failover(
            "sys", "usr", model="gemini-3.8-flash", exhausted_models=exhausted, min_interval_sec=0.0
        )
    assert out_503 == "OK_503_RECOVERY"
    assert used_model == "gemini-4-hydrogen"
    assert "gemini-3.8-flash" not in exhausted

    # Case C: All Gemini models hit 429 -> automatically fails over across provider to OpenAI when OPENAI_API_KEY is set
    monkeypatch.setenv("OPENAI_API_KEY", "oai-fallback-key")
    cross_urls: List[str] = []

    def fake_cross_provider(req: Any, timeout: float = 90.0) -> _FakeHTTPResp:
        cross_urls.append(req.full_url)
        if "generativelanguage.googleapis.com" in req.full_url:
            raise _make_http_error(429, req.full_url, "Gemini RPD exhausted")
        payload = {"choices": [{"message": {"content": "OK_OPENAI_FALLBACK"}}]}
        return _FakeHTTPResp(json.dumps(payload).encode("utf-8"))

    with patch("urllib.request.urlopen", side_effect=fake_cross_provider):
        out_cross, cross_model = mod.call_llm_with_failover(
            "sys", "usr", model="gemini-3.8-flash", exhausted_models=set(), min_interval_sec=0.0
        )
    assert out_cross == "OK_OPENAI_FALLBACK"
    assert cross_model == "gpt-6-luna"
    assert cross_urls[-1] == mod.OPENAI_API_URL

    # Case D: GEMINI_API_KEY absent but OPENAI_API_KEY present -> sync_translations auto-selects configured provider
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    repo_oai = _make_mini_repo(tmp_path / "oai_only_repo")
    with patch(
        "urllib.request.urlopen",
        return_value=_FakeHTTPResp(
            json.dumps({"choices": [{"message": {"content": "SUMMARY: OAI\n---BODY---\n# OAI\n"}}]}).encode("utf-8")
        ),
    ):
        rep_oai = mod.sync_translations(str(repo_oai), model="gemini-3.8-flash", max_items=1, min_interval_sec=0.0)
    assert rep_oai.translated_count == 1
    assert rep_oai.models_used == ("gpt-6-luna",)


def test_positive_live_repo_baseline_hashes_and_workflow_security_contract() -> None:
    import tools.report.sync_vi_i18n as mod

    assert BASELINE_HASHES_PATH.is_file(), "Missing website/i18n/.translation-hashes.json baseline"
    assert not BASELINE_HASHES_PATH.read_bytes().startswith(b"\xef\xbb\xbf")
    baseline = mod.load_hash_manifest(REPO_ROOT)
    assert len(baseline) >= 100
    assert all(re.fullmatch(r"[0-9a-f]{64}", digest) for digest in baseline.values())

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
    assert "--min-interval" in wf_text
    assert "translate-and-verify:" in wf_text
    assert "publish-translation-pr:" in wf_text
    assert "needs: [translate-and-verify]" in wf_text
    assert "website/i18n/" in wf_text
    assert "persist-credentials: false" in wf_text
    assert "skills/**/SKILL.md" in wf_text
    assert "docs/adr/ADR-*.md" in wf_text
    # Job 2 must stage downloaded patch bundle under runner.temp so actions/checkout cannot wipe it
    publish_section = wf_text.split("publish-translation-pr:", 1)[1]
    assert "${{ runner.temp }}/incoming_bundle" in publish_section
    assert "$RUNNER_TEMP/incoming_bundle/vi_i18n.patch" in publish_section
    assert "path: incoming_bundle/" not in publish_section

    unpinned: List[str] = []
    for line_no, line in enumerate(wf_text.splitlines(), 1):
        m = USES_LINE_RE.match(line)
        if m:
            ref = m.group(1).strip().strip("\"'")
            if not ref.startswith("./") and not PINNED_SHA_RE.fullmatch(ref):
                unpinned.append(f"{line_no}:{ref}")
    assert unpinned == [], f"Unpinned actions in auto_translate_vi.yml: {unpinned}"


# ---------------------------------------------------------------------------
# 2. NEGATIVE: Missing Credentials, 401 Fast-Fail, Non-HTTPS & Malformed Output
# ---------------------------------------------------------------------------


def test_negative_missing_credentials_401_fast_fail_and_malformed_response_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import tools.report.sync_vi_i18n as mod

    repo = _make_mini_repo(tmp_path / "neg_repo")

    for key in ("GEMINI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "DEEPSEEK_API_KEY", "GITHUB_TOKEN", "GH_TOKEN"):
        monkeypatch.delenv(key, raising=False)

    # Missing all provider credentials raises ValueError fail-closed
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        mod.sync_translations(str(repo), token="", min_interval_sec=0.0)

    # Custom endpoint without token fails closed
    with pytest.raises(ValueError, match="Missing API token"):
        mod.sync_translations(str(repo), endpoint="https://api.example.com/v1/chat/completions", token="", min_interval_sec=0.0)

    # HTTP 401 invalid key stops hammering remaining Gemini models (fast-fail per provider)
    monkeypatch.setenv("GEMINI_API_KEY", "bad-key")
    urls_401: List[str] = []

    def fake_401(req: Any, timeout: float = 90.0) -> _FakeHTTPResp:
        urls_401.append(req.full_url)
        raise _make_http_error(401, req.full_url, "API key not valid")

    with patch("urllib.request.urlopen", side_effect=fake_401):
        with pytest.raises(RuntimeError, match="401"):
            mod.call_llm_with_failover("sys", "usr", model="gemini-3.8-flash", min_interval_sec=0.0)
    assert len(urls_401) == 1

    # Non-HTTPS custom endpoint rejected fail-closed (SSRF defense)
    with pytest.raises(ValueError, match="HTTPS"):
        mod.call_openai_compatible("sys", "user", token="tok", endpoint="http://127.0.0.1/v1")

    with pytest.raises(ValueError, match="HTTPS"):
        mod._post_json_https("http://127.0.0.1/v1", {}, {})

    # Non-object JSON payload rejected fail-closed
    with patch("urllib.request.urlopen", return_value=_FakeHTTPResp(b'["not-an-object"]')):
        with pytest.raises(ValueError, match="JSON object"):
            mod._post_json_https("https://api.example.com/v1", {}, {})

    # Malformed translation output fails closed and does not update hashes
    repo2 = _make_mini_repo(tmp_path / "neg_repo_2")
    report = mod.sync_translations(str(repo2), translator=lambda _s, _u: "broken output", min_interval_sec=0.0)
    assert report.translated_count == 0
    assert len(report.failed_items) == 2
    assert mod.load_hash_manifest(repo2) == {}


# ---------------------------------------------------------------------------
# 3. BOUNDARY: CRLF, RPM Pacing, Max-Items Cap, Fenced Output & Non-JSON Guard
# ---------------------------------------------------------------------------


def test_boundary_pacing_crlf_max_items_and_non_json_endpoint_guard(tmp_path: Path) -> None:
    import tools.report.sync_vi_i18n as mod

    # RPM pacing waits strictly for remaining window when min_interval_sec > 0, skips on first call & when elapsed >= interval
    waited: List[float] = []

    class _FakeEvent:
        def wait(self, sec: float) -> bool:
            waited.append(round(sec, 2))
            return False

    # Fractional interval (0.5s) and fractional _LAST_LIVE_CALL_MONOTONIC (0.5) must still pace accurately
    mod._LAST_LIVE_CALL_MONOTONIC = 0.5
    with patch("tools.report.sync_vi_i18n.threading.Event", return_value=_FakeEvent()):
        with patch("tools.report.sync_vi_i18n.time.monotonic", side_effect=[0.7, 1.0]):
            mod._pace_live_request(0.5)
    assert waited == [0.3]

    # First call (_LAST_LIVE_CALL_MONOTONIC == 0.0) must NOT wait
    waited.clear()
    mod._LAST_LIVE_CALL_MONOTONIC = 0.0
    with patch("tools.report.sync_vi_i18n.threading.Event", return_value=_FakeEvent()):
        with patch("tools.report.sync_vi_i18n.time.monotonic", side_effect=[5.0, 5.0]):
            mod._pace_live_request(13.0)
    assert waited == []

    # Elapsed >= min_interval_sec must NOT wait
    waited.clear()
    mod._LAST_LIVE_CALL_MONOTONIC = 100.0
    with patch("tools.report.sync_vi_i18n.threading.Event", return_value=_FakeEvent()):
        with patch("tools.report.sync_vi_i18n.time.monotonic", side_effect=[120.0, 120.0]):
            mod._pace_live_request(13.0)
    assert waited == []

    # min_interval_sec <= 0 skips pacing completely
    waited.clear()
    with patch("tools.report.sync_vi_i18n.threading.Event", return_value=_FakeEvent()):
        mod._pace_live_request(0.0)
    assert waited == []

    # CRLF vs LF produces identical SHA-256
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
        min_interval_sec=0.0,
    )
    assert report.pending_count == 2
    assert report.translated_count == 1
    assert report.skipped_count == 1
    assert len(mod.detect_stale_translations(repo)) == 1

    # Retired endpoints returning HTTP 200 text/plain "OK" raise clear ValueError including content-type
    with patch("urllib.request.urlopen", return_value=_FakeHTTPResp(b"OK", content_type="text/plain")):
        with pytest.raises(ValueError, match=r"non-JSON.*text/plain"):
            mod.call_openai_compatible("sys", "usr", token="tok", endpoint="https://example.invalid/v1/chat/completions")

    # Non-JSON response with missing headers degrades safely without AttributeError
    with patch("urllib.request.urlopen", return_value=_FakeHTTPResp(b"OK", content_type=None)):
        with pytest.raises(ValueError, match="non-JSON"):
            mod.call_openai_compatible("sys", "usr", token="tok", endpoint="https://example.invalid/v1/chat/completions")


# ---------------------------------------------------------------------------
# 4. RESILIENCE & CLI CONTRACT: --check --json and --dry-run --json Modes
# ---------------------------------------------------------------------------


def test_resilience_cli_check_and_dry_run_json_contract(tmp_path: Path) -> None:
    # Live repo --check --json emits valid structured contract
    proc_live = run_cli_inprocess(
        [sys.executable, "tools/report/sync_vi_i18n.py", "--check", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    live_payload = json.loads(proc_live.stdout)
    assert isinstance(live_payload["pending_count"], int)
    assert live_payload["failed_items"] == []
    assert len(live_payload["stale_items"]) == live_payload["pending_count"]
    assert proc_live.returncode == (1 if live_payload["pending_count"] > 0 else 0)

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
