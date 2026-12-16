#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-Scenario Red-First Pytest Suite for Paraphrase Skill Routing Precision (Reaudit 7.1.1)."""

from __future__ import annotations

import json
import os
import subprocess
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from tools.core.skill_router import classify_intent_stateless, evaluate_skill_first_trigger  # noqa: E402
from tools.core.skill_utterances_registry import SKILL_ROUTE_SPECS  # noqa: E402


def test_positive_all_utterances_meet_90_percent_and_disambiguate():
    """Positive: Full paraphrase set exceeds 90% EN & VI, and key overlapping pairs route accurately."""
    en_total = vi_total = en_hit = vi_hit = 0
    for spec in SKILL_ROUTE_SPECS:
        for u in spec.utterances_en:
            en_total += 1
            if evaluate_skill_first_trigger(u, repo_root=REPO_ROOT).get("recommended_skill") == spec.skill_id:
                en_hit += 1
        for u in spec.utterances_vi:
            vi_total += 1
            if evaluate_skill_first_trigger(u, repo_root=REPO_ROOT).get("recommended_skill") == spec.skill_id:
                vi_hit += 1

    assert (en_hit / en_total) >= 0.90, f"EN paraphrase accuracy too low: {en_hit}/{en_total}"
    assert (vi_hit / vi_total) >= 0.90, f"VI paraphrase accuracy too low: {vi_hit}/{vi_total}"

    for prompt, expected in (
        ("debug complex production bug with hypothesis testing reproduction and evidence logs", "systematic-debugging"),
        ("conduct senior developer adversarial code review before merging changes", "senior-code-review"),
        ("execute --from-plan DAG milestones sequentially with adversarial self-audit", "solo"),
        ("audit completed /solo implementation for plan compliance bugs and simplify lenses", "review"),
        ("Check partial GraphQL data and error paths on nullable fields", "graphql-and-grpc-testing"),
        ("Check CLDR number formats and locale fallback", "localization-and-i18n-qa"),
        ("Check abstention on unanswerable questions in a held-out RAG corpus", "ai-rag-and-llm-eval"),
    ):
        got = evaluate_skill_first_trigger(prompt, repo_root=REPO_ROOT).get("recommended_skill")
        assert got == expected, f"Expected {expected}, got {got} for: {prompt}"


def test_negative_conceptual_inquiry_stays_exempt():
    """Negative: Conceptual questions containing QA verbs remain INQUIRY without triggering a skill."""
    for question in (
        "What does check mean in Playwright?",
        "How does automated GraphQL schema verification work?",
        "Explain how to compress context tokens conceptually",
        "Hàm chuẩn hóa này hoạt động như thế nào?",
    ):
        res = evaluate_skill_first_trigger(question, target_files=[], repo_root=REPO_ROOT)
        assert res["intent"] == "INQUIRY", question
        assert res["is_triggered"] is False, question
        assert res["recommended_skill"] is None, question


def test_boundary_empty_whitespace_and_unknown():
    """Boundary: Empty, whitespace, and punctuation prompts return INQUIRY cleanly."""
    for prompt in ("", "   ", "..."):
        assert classify_intent_stateless(prompt) == "INQUIRY"


def test_cli_paraphrase_routing_json():
    """CLI / Resilience: CLI invocation handles previously-missed EN paraphrase cleanly with exit 0."""
    script = os.path.join(REPO_ROOT, "tools", "core", "skill_router.py")
    proc = subprocess.run(
        [sys.executable, script, "--prompt", "automate headless Katalon CLI runner and JUnit report generation", "--json"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["is_triggered"] is True
    assert data["recommended_skill"] == "katalon-cli-runner"
