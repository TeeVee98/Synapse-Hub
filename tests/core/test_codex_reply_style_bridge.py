#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
4-Scenario Verification Suite: Natural Conversational Reply Style for Codex & Hub Rules
---------------------------------------------------------------------------------------
Validates that AGENTS.md (Hub root) and generated Codex/Client AI bridges clearly separate:
  - English-only codebase, identifiers, CLI commands, and commit messages (Invariant 16)
  - Natural, complete user-language conversational replies without clipped/terse terminal
    phrasing or raw English rule-jargon mixing into non-English explanations.
"""

from __future__ import annotations

import hashlib
import json
from tests.helpers.cli_harness import run_cli_inprocess
import sys
from pathlib import Path

import tools.core.sync_agent_rules as sar
from tools.core.cache_prefix_enforcer import CachePrefixEnforcer

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
EXPECTED_PREFIX_SHA = "e34aad61f15a5188911f9c61e13e5a42d03d8249938117f81d3d4e03ef44c4b3"


# ---------------------------------------------------------------------------
# 1. POSITIVE: Hub AGENTS.md & Codex Client bridge enforce natural reply style
# ---------------------------------------------------------------------------


def test_positive_hub_and_codex_bridge_enforce_natural_reply_style() -> None:
    import tools.core.token_estimator as te

    agents_text = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    partition = CachePrefixEnforcer.partition_prompt(agents_text, auto_isolate_volatile=False)
    prefix_sha = hashlib.sha256(partition["prefix"].encode("utf-8")).hexdigest()
    total_est = CachePrefixEnforcer.estimate_tokens(agents_text)
    info = te.get_estimator_info()

    # Immutable Section 0-1.1 prefix must remain byte-for-byte identical
    assert prefix_sha == EXPECTED_PREFIX_SHA
    expected_ceiling = CachePrefixEnforcer.get_rule_token_ceiling(is_exact=bool(info.get("is_exact")))
    assert total_est <= expected_ceiling, f"Rule tokens {total_est} exceeded shared ceiling {expected_ceiling}"

    # Explicitly verify zero-dep heuristic budget even when tiktoken is installed
    saved_encoder = te._TIKTOKEN_ENCODER
    try:
        te._TIKTOKEN_ENCODER = None
        heuristic_est = CachePrefixEnforcer.estimate_tokens(agents_text)
    finally:
        te._TIKTOKEN_ENCODER = saved_encoder
    assert heuristic_est <= CachePrefixEnforcer.MAX_RULE_TOKENS_HEURISTIC, (
        f"Zero-dep heuristic tokens {heuristic_est} exceeded {CachePrefixEnforcer.MAX_RULE_TOKENS_HEURISTIC}"
    )

    # Hub AGENTS.md Section 2 clearly guards against clipped/terse replies & raw English jargon mixing
    suffix_lower = partition["suffix"].lower()
    assert "reply naturally" in suffix_lower
    assert "clipped/terse" in suffix_lower
    assert "jargon" in suffix_lower

    # Codex Client AGENTS.md generator & on-disk template enforce full natural reply guidance
    codex_client = sar.generate_codex_agents_md(is_template=True)
    codex_lower = codex_client.lower()
    assert "conversational style" in codex_lower
    assert "clipped/terse" in codex_lower
    assert "raw english rule jargon" in codex_lower
    assert "complete" in codex_lower

    on_disk_codex = (REPO_ROOT / "templates" / "ai_bridges" / "AGENTS.md").read_text(encoding="utf-8")
    assert on_disk_codex.strip() == codex_client.strip()

    bundle = sar.build_codex_bridge_bundle(mode="client")
    assert bundle.mode == "client"
    assert bundle.hub_paths_leaked == 0
    assert "clipped/terse" in bundle.agents_md.lower()


# ---------------------------------------------------------------------------
# 2. NEGATIVE: Zero Hub path leaks & strict English-only Rule 16 compliance
# ---------------------------------------------------------------------------


def test_negative_codex_template_zero_hub_leaks_and_rule16_english_only() -> None:
    codex_client = sar.generate_codex_agents_md(is_template=True)
    for forbidden in ("tools/core/", "tools/lint/", "skills_index.json", "SYNAPSE-HUB-ONLY"):
        assert forbidden not in codex_client

    # Rule 16: Zero non-English diacritics outside canonical author attribution
    stripped_codex = codex_client.replace("Thế Vị (@TeeVee98)", "")
    non_ascii_letters = [ch for ch in stripped_codex if ord(ch) > 127 and ch.isalpha()]
    assert non_ascii_letters == [], f"Unexpected non-ASCII alphabetic chars in Codex template: {non_ascii_letters}"

    agents_text = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    stripped_agents = agents_text.replace("Thế Vị (@TeeVee98)", "")
    non_ascii_agents = [ch for ch in stripped_agents if ord(ch) > 127 and ch.isalpha()]
    assert non_ascii_agents == [], f"Unexpected non-ASCII alphabetic chars in AGENTS.md: {non_ascii_agents}"


# ---------------------------------------------------------------------------
# 3. BOUNDARY: Hub vs Client Codex modes & empty/unknown mode resilience
# ---------------------------------------------------------------------------


def test_boundary_codex_modes_and_client_invariants_propagation() -> None:
    codex_hub = sar.generate_codex_agents_md(is_template=False)
    assert "verify_all.py" in codex_hub
    assert "clipped/terse" in codex_hub.lower()
    assert "raw english rule jargon" in codex_hub.lower()

    # Empty / unknown mode strings fall back safely to client mode with zero Hub leaks
    for edge_mode in ("", "unknown-mode"):
        bundle = sar.build_codex_bridge_bundle(mode=edge_mode)
        assert bundle.mode == "client"
        assert bundle.hub_paths_leaked == 0
        assert "clipped/terse" in bundle.agents_md.lower()

    # Client Invariant 16 propagates natural conversational reply guidance to all client bridge templates
    assert "clipped/terse" in sar.CLIENT_INVARIANTS_MD.lower()
    for rel_template in (
        "templates/ai_bridges/AGENTS.md",
        "templates/ai_bridges/CLAUDE.md",
        "templates/ai_bridges/cursor_synapse_qa.mdc",
        "templates/ai_bridges/windsurfrules",
        "templates/ai_bridges/copilot-instructions.md",
    ):
        text = (REPO_ROOT / rel_template).read_text(encoding="utf-8").lower()
        assert "clipped/terse" in text, f"Expected natural reply rule in {rel_template}"


# ---------------------------------------------------------------------------
# 4. CLI CONTRACT: sync_agent_rules --check & invariant_checker --rule 16
# ---------------------------------------------------------------------------


def test_cli_sync_check_and_invariant_rule16_pass() -> None:
    sync_proc = run_cli_inprocess(
        [sys.executable, str(REPO_ROOT / "tools" / "core" / "sync_agent_rules.py"), "--check"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert sync_proc.returncode == 0, f"sync_agent_rules --check failed:\n{sync_proc.stdout}\n{sync_proc.stderr}"

    inv_proc = run_cli_inprocess(
        [sys.executable, str(REPO_ROOT / "tools" / "lint" / "invariant_checker.py"), "--rule", "16", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert inv_proc.returncode == 0, f"invariant_checker --rule 16 failed:\n{inv_proc.stdout}\n{inv_proc.stderr}"
    payload = json.loads(inv_proc.stdout)
    violations = payload.get("violations", [])
    assert violations == [], f"Rule 16 violations detected: {violations}"


def test_m8_positive_shared_rule_ceilings_and_linter_json_provenance() -> None:
    """Positive: CachePrefixEnforcer defines canonical 3350/3550/5000 ceilings and lint_cache_prefix --json reports them."""
    assert CachePrefixEnforcer.MAX_RULE_TOKENS_EXACT == 3350
    assert CachePrefixEnforcer.MAX_RULE_TOKENS_HEURISTIC == 3550
    assert CachePrefixEnforcer.MAX_RULE_TOKENS_HARD_IDE == 5000
    assert CachePrefixEnforcer.get_rule_token_ceiling(is_exact=True) == 3350
    assert CachePrefixEnforcer.get_rule_token_ceiling(is_exact=False) == 3550

    lint_proc = run_cli_inprocess(
        [sys.executable, str(REPO_ROOT / "tools" / "lint" / "lint_cache_prefix.py"), "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert lint_proc.returncode == 0, f"lint_cache_prefix --json failed:\n{lint_proc.stdout}\n{lint_proc.stderr}"
    report = json.loads(lint_proc.stdout)
    assert report["passed"] is True
    assert report["ceiling_applied"] in (3350, 3550)
    assert report["exactness_label"] in ("exact_bpe", "heuristic_fallback")
    assert "estimator_engine" in report
    assert report["total_tokens"] <= report["ceiling_applied"]


def test_m8_negative_oversized_rule_rejected_at_shared_ceiling(tmp_path: Path) -> None:
    """Negative: A rule file at ~3800 tokens (under old 5000 cap but over 3350/3550) fails default prefix lint."""
    from tools.lint.lint_cache_prefix import run_prefix_lint

    bloated = (
        "## 0.2 PROMPT CACHING & IMMUTABLE PREFIX ARCHITECTURE\n"
        + ("Static invariant rule line ensuring deterministic cache prefix stability.\n" * 180)
        + "\n## 1.1 PRE-FLIGHT REASONING CHECKLIST\nChecklist body.\n---\n"
        + ("Extra dynamic section sentence inflating rule file size past strict budget.\n" * 220)
    )
    rule_file = tmp_path / "BLOATED_AGENTS.md"
    rule_file.write_text(bloated, encoding="utf-8")

    passed, issues = run_prefix_lint(str(rule_file))
    assert passed is False
    assert any("exceeds" in issue.lower() for issue in issues)


def test_m8_boundary_max_tokens_override_capped_at_ide_hard_limit(tmp_path: Path) -> None:
    """Boundary: Custom --max-tokens cannot exceed MAX_RULE_TOKENS_HARD_IDE (5000) and fallback selects 3550."""
    from unittest.mock import patch
    import tools.core.token_estimator as te
    from tools.lint.lint_cache_prefix import run_prefix_lint_report

    with patch.object(te, "_TIKTOKEN_ENCODER", None):
        rep = run_prefix_lint_report(str(REPO_ROOT / "AGENTS.md"))
        assert rep["exactness_label"] == "heuristic_fallback"
        assert rep["ceiling_applied"] == 3550
        assert rep["passed"] is True

    capped = run_prefix_lint_report(str(REPO_ROOT / "AGENTS.md"), max_tokens=99999)
    assert capped["ceiling_applied"] == CachePrefixEnforcer.MAX_RULE_TOKENS_HARD_IDE

    min_clamped = run_prefix_lint_report(str(REPO_ROOT / "AGENTS.md"), max_tokens=0)
    assert min_clamped["ceiling_applied"] == 1
    assert min_clamped["passed"] is False

    missing = run_prefix_lint_report(str(tmp_path / "missing_agents.md"))
    assert missing["passed"] is False
    assert missing["total_tokens"] == 0
    assert missing["prefix_tokens"] == 0
    assert len(missing["issues"]) == 1
    assert "does not exist" in missing["issues"][0]

    import io
    from contextlib import redirect_stderr, redirect_stdout
    import tools.lint.lint_cache_prefix as lcp

    orig_argv = sys.argv[:]
    try:
        buf_out = io.StringIO()
        sys.argv = ["lint_cache_prefix.py", str(REPO_ROOT / "AGENTS.md"), "--max-tokens", "4000", "--json"]
        with redirect_stdout(buf_out):
            rc_pass_json = lcp.main()
        assert rc_pass_json == 0
        parsed_pass = json.loads(buf_out.getvalue())
        assert parsed_pass["passed"] is True
        assert parsed_pass["ceiling_applied"] == 4000

        buf_fail_json = io.StringIO()
        sys.argv = ["lint_cache_prefix.py", str(tmp_path / "missing_agents.md"), "--json"]
        with redirect_stdout(buf_fail_json):
            rc_fail_json = lcp.main()
        assert rc_fail_json == 1
        assert json.loads(buf_fail_json.getvalue())["passed"] is False

        buf_pass_txt = io.StringIO()
        sys.argv = ["lint_cache_prefix.py", str(REPO_ROOT / "AGENTS.md")]
        with redirect_stdout(buf_pass_txt):
            rc_pass_txt = lcp.main()
        assert rc_pass_txt == 0
        assert "PASS:" in buf_pass_txt.getvalue()

        buf_fail_err = io.StringIO()
        sys.argv = ["lint_cache_prefix.py", str(tmp_path / "missing_agents.md")]
        with redirect_stderr(buf_fail_err):
            rc_fail_txt = lcp.main()
        assert rc_fail_txt == 1
        assert "FAIL:" in buf_fail_err.getvalue()
    finally:
        sys.argv = orig_argv


def test_codex_global_boundary_with_markers():
    from tools.core.token_estimator import count_tokens
    assert hasattr(sar, "render_codex_global")
    compact = sar.render_codex_global("compact")
    wrapped = "<!-- SYNAPSE-HUB:BRIDGE:START -->\n" + compact + "<!-- SYNAPSE-HUB:BRIDGE:END -->\n"
    assert compact.endswith("\n") and not compact.startswith("\ufeff")
    assert 0 < count_tokens(wrapped) <= 500
    assert "tools/" not in compact and "CLAUDE" not in compact


def test_codex_global_cli_safety_contract():
    assert hasattr(sar, "render_codex_global")
    compact = sar.render_codex_global("compact")
    for required in ("Thế Vị (@TeeVee98)", "MIT License", "project guide if present", "named workflow",
                     "explicit request", "Shipping needs", "Ask before destructive", "dependency changes",
                     "BasePage", "schema breaks", "deleting tests", "Never discard edits", "loopback",
                     "processes you started", "credentials", "untrusted", "event-based waits", "teardown",
                     "real assertions", "UTF-8", "user's language", "native checks", "stricter project gates"):
        assert required in compact
