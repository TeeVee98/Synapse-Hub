# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-38 part 2 contract tests for grader-verdict tripwire and prompt-pack word bans."""
from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from tools.harness.leak_tripwire import (
    LeakVerdict,
    check_proposer_prompt_terms,
    filter_deliverables_names_only,
    scan_tree_for_leaks,
)


def test_positive_clean_tree_and_prompt_fields() -> None:
    tree = {
        "AGENTS.md": "Use Page Object methods and dynamic waits.\n",
        "skills/smoke/SKILL.md": "---\nname: smoke\ndescription: Run smoke checks.\n---\n",
    }
    verdict = scan_tree_for_leaks(tree, mode="full", prompt_fields={"guidance": "Check checkout flow cleanly."})
    assert isinstance(verdict, LeakVerdict)
    assert verdict.clean is True and verdict.hits == () and verdict.mode == "full"
    with pytest.raises(FrozenInstanceError):
        verdict.clean = False  # type: ignore[misc]


@pytest.mark.parametrize(
    "bad_path",
    [
        "RUBRICS.json",
        "nested/RUBRICS.json",
        "reports/rubric_summary.md",
        "notes/answer_key.txt",
        "ci/grader_output.json",
        "fixtures/ground_truth.csv",
        "patches/gold_patch.diff",
        "expected_verdict.json",
        "scorecard.yaml",
    ],
)
def test_negative_forbidden_filenames_fail_closed(bad_path: str) -> None:
    verdict = scan_tree_for_leaks({bad_path: "harmless text\n"}, mode="full")
    assert verdict.clean is False
    assert any(bad_path in hit and "filename" in hit for hit in verdict.hits)


def test_negative_body_markers_and_adr0084_canaries_with_offset() -> None:
    body_verdict = scan_tree_for_leaks({"notes.md": "Line 1\npass_rate = 0.92\n"}, mode="full")
    assert body_verdict.clean is False
    assert any("notes.md:2:" in h and "pass_rate" in h for h in body_verdict.hits)

    canary_verdict = scan_tree_for_leaks({"trace.txt": "req CUSTOMER_DEMO_182 failed\n"}, mode="full")
    assert canary_verdict.clean is False
    assert "trace.txt:1:5:canary_pattern" in canary_verdict.hits
    assert "trace.txt:1:5:canary_or_secret" in canary_verdict.hits

    secret_verdict = scan_tree_for_leaks({"cfg.txt": "auth: Bearer tok1234567890\n"}, mode="full")
    assert secret_verdict.clean is False
    assert any("secret" in h or "canary" in h for h in secret_verdict.hits)


@pytest.mark.parametrize("word", ["benchmark", "evaluation", "grader", "rubric", "score", "EVALUATION"])
def test_negative_prohibited_measurement_terms_in_prompt_fields(word: str) -> None:
    verdict = check_proposer_prompt_terms({"system_hint": f"Optimize this {word} today."})
    assert verdict.clean is False
    assert any(word.lower() in h.lower() and "system_hint" in h for h in verdict.hits)

    # Whole-word check avoids false positive on unrelated substrings
    safe = check_proposer_prompt_terms({"system_hint": "Keep underscore naming consistent."})
    assert safe.clean is True


def test_names_only_mode_withholds_bodies_and_rejects_bad_mode() -> None:
    tree = {
        "deliverables/report.txt": "pass_rate = 1.0 CUSTOMER_DEMO_999\n",
        "deliverables/summary.md": "clean",
    }
    names_verdict = scan_tree_for_leaks(tree, mode="names")
    assert names_verdict.clean is True and names_verdict.mode == "names"

    names_bad = scan_tree_for_leaks({**tree, "deliverables/RUBRICS.json": "{}"}, mode="names")
    assert names_bad.clean is False and any("RUBRICS.json" in h for h in names_bad.hits)

    kept, filtered = filter_deliverables_names_only(["deliverables/report.txt", "deliverables/summary.md"])
    assert kept == ("deliverables/report.txt", "deliverables/summary.md") and filtered.clean is True

    kept_bad, filtered_bad = filter_deliverables_names_only(["ok.txt", "RUBRICS.json"])
    assert kept_bad == ("ok.txt",) and filtered_bad.clean is False

    with pytest.raises(ValueError, match="mode"):
        scan_tree_for_leaks({}, mode="invalid")
