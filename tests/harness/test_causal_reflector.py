# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Unit tests for M68 causal edit reflection and confounded suppression."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import pytest

from tools.harness import causal_reflector as cr
from tools.harness import leak_tripwire
from tools.harness.adapter_qa import ProbeResult
from tools.harness.selection import SelectionVerdict


def _base() -> dict[str, str]:
    return {
        "AGENTS.md": "## 2. RECOMMENDED\nBase rule.\n",
        "tools/harness/helper.py": "def ok():\n    return True\n",
    }


def test_m68_positive_classifies_helped_hurt_and_no_effect_including_rejected() -> None:
    base = _base()
    cands = {
        "inv-1": {**base, "tools/harness/helper.py": "def ok():\n    return bool(1)\n"},
        "dom-1": {**base, "AGENTS.md": "## 2. RECOMMENDED\nWorse guidance.\n"},
        "noop-1": {**base, "tools/harness/helper.py": "def ok():\n    return True  # comment\n"},
    }
    probes = {
        "base-1": ProbeResult("base-1", True, True, True, 82.0),
        "inv-1": ProbeResult("inv-1", True, True, True, 90.0),
        "dom-1": ProbeResult("dom-1", False, False, True, 70.0),
        "noop-1": ProbeResult("noop-1", True, True, True, 82.0),
    }
    sel = SelectionVerdict("inv-1", False, True, 90.0, rejected=("dom-1",))
    lessons = cr.extract_causal_lessons(
        "t1",
        "web_pom",
        base,
        cands,
        probes,
        selection_verdict=sel,
        cue="locator wait refinement",
    )
    assert isinstance(lessons, tuple)
    by_label = {item.candidate_label: item for item in lessons}
    assert by_label["inv-1"].verdict == "helped"
    assert by_label["inv-1"].adopted is True
    assert by_label["inv-1"].isolated is True
    assert by_label["inv-1"].delta_mutation == pytest.approx(8.0)
    assert by_label["inv-1"].component == "tools/harness/helper.py"

    assert by_label["dom-1"].verdict == "hurt"
    assert by_label["dom-1"].adopted is False
    assert by_label["dom-1"].delta_mutation == pytest.approx(-12.0)

    assert by_label["noop-1"].verdict == "no observed effect"
    assert by_label["noop-1"].delta_mutation == pytest.approx(0.0)

    for item in lessons:
        assert isinstance(item, cr.CausalLesson)
        assert item.task_id == "t1"
        assert item.domain == "web_pom"
        assert len(item.source_hash) == 16
        verdict = leak_tripwire.scan_tree_for_leaks(
            {"lesson.txt": f"{item.cue}\n{item.lesson}\n{item.evidence}"},
            mode="full",
            prompt_fields={"cue": item.cue, "lesson": item.lesson, "evidence": item.evidence},
        )
        assert verdict.clean is True, verdict.hits
    with pytest.raises(FrozenInstanceError):
        lessons[0].verdict = "helped"  # type: ignore[misc]


def test_m68_positive_tier1_improvement_and_isolated_proof_override() -> None:
    base = _base()
    multi = {
        "AGENTS.md": "## 2. RECOMMENDED\nBetter rule.\n",
        "tools/harness/helper.py": "def ok():\n    return bool(1)\n",
    }
    probes = {
        "base-1": ProbeResult("base-1", False, False, True, 85.0),
        "compose-1": ProbeResult("compose-1", True, True, True, 85.0),
        "hurt-mut": ProbeResult("hurt-mut", False, False, True, 80.0),
        "same-fail": ProbeResult("same-fail", False, False, True, 85.0),
    }
    cands = {
        "compose-1": multi,
        "hurt-mut": {**base, "tools/harness/helper.py": "def ok():\n    return 1 == 1\n"},
        "same-fail": {**base, "AGENTS.md": "## 2. RECOMMENDED\nAlt rule.\n"},
    }
    # Without isolated proof, multi-component compose-1 MUST be confounded
    res_conf = cr.extract_causal_lessons(
        "t2", "api_contract", base, cands, probes,
        selection_verdict=SelectionVerdict("compose-1", False, True, 85.0),
        cue="contract check",
    )
    assert isinstance(res_conf, tuple)
    by_conf = {item.candidate_label: item for item in res_conf}
    assert by_conf["compose-1"].verdict == "confounded"
    assert by_conf["compose-1"].adopted is True
    assert by_conf["compose-1"].isolated is False
    assert by_conf["compose-1"].component == ""
    assert by_conf["hurt-mut"].verdict == "hurt"
    assert by_conf["same-fail"].verdict == "no observed effect"

    # With explicit isolated proof, compose-1 classifies as helped (Tier-1 False -> True)
    res_iso = cr.extract_causal_lessons(
        "t2", "api_contract", base, {"compose-1": multi}, probes,
        isolated_proofs={"compose-1": True},
        cue="contract check",
    )
    assert isinstance(res_iso, tuple)
    assert res_iso[0].verdict == "helped"
    assert res_iso[0].isolated is True


def test_m68_negative_returns_no_entry_on_unscored_or_no_diff_and_rejects_bad_inputs() -> None:
    base = _base()
    # Unscored base probe -> NO_ENTRY
    res_unscored_base = cr.extract_causal_lessons(
        "t3",
        "flaky_triage",
        base,
        {"inv-1": {**base, "tools/harness/helper.py": "x = 1\n"}},
        {"base-1": ProbeResult("base-1", False, True, True, None), "inv-1": ProbeResult("inv-1", True, True, True, 90.0)},
    )
    assert res_unscored_base == cr.NO_ENTRY

    # Unscored candidate probe -> NO_ENTRY
    res_unscored_cand = cr.extract_causal_lessons(
        "t3",
        "flaky_triage",
        base,
        {"inv-1": {**base, "tools/harness/helper.py": "x = 1\n"}},
        {"base-1": ProbeResult("base-1", True, True, True, 85.0), "inv-1": ProbeResult("inv-1", False, None, True, 90.0)},
    )
    assert res_unscored_cand == cr.NO_ENTRY

    # Identical tree diff -> NO_ENTRY
    res_same = cr.extract_causal_lessons(
        "t3",
        "flaky_triage",
        base,
        {"base-1": dict(base), "inv-1": dict(base)},
        {"base-1": ProbeResult("base-1", True, True, True, 85.0), "inv-1": ProbeResult("inv-1", True, True, True, 90.0)},
    )
    assert res_same == cr.NO_ENTRY

    # Missing base probe -> NO_ENTRY
    assert cr.extract_causal_lessons(
        "t3", "flaky_triage", base,
        {"inv-1": {**base, "tools/harness/helper.py": "x = 1\n"}},
        {"inv-1": ProbeResult("inv-1", True, True, True, 90.0)},
    ) == cr.NO_ENTRY

    # Unknown domain rejected
    with pytest.raises(ValueError, match="Unknown QA domain"):
        cr.extract_causal_lessons("t3", "unknown_domain", base, {}, {})

    # Empty task_id rejected
    with pytest.raises(ValueError, match="task_id"):
        cr.extract_causal_lessons("  ", "web_pom", base, {}, {})

    # Leaking cue rejected
    with pytest.raises(ValueError, match="leak|banned_term"):
        cr.extract_causal_lessons(
            "t3", "web_pom", base,
            {"inv-1": {**base, "tools/harness/helper.py": "x = 1\n"}},
            {"base-1": ProbeResult("base-1", True, True, True, 85.0), "inv-1": ProbeResult("inv-1", True, True, True, 90.0)},
            cue="improve grader score with CANARY_SECRET_1",
        )

    # Boolean mutation_score treated as invalid/unscored
    assert cr.extract_causal_lessons(
        "t3", "flaky_triage", base,
        {"inv-1": {**base, "tools/harness/helper.py": "x = 1\n"}},
        {"base-1": ProbeResult("base-1", True, True, True, True), "inv-1": ProbeResult("inv-1", True, True, True, 90.0)},  # type: ignore[arg-type]
    ) == cr.NO_ENTRY


def test_m68_boundary_diff_surface_components_handles_add_delete_and_posix_paths() -> None:
    base = {"a\\b.py": "v1", "del.py": "old", "same.py": "ok"}
    cand = {"a/b.py": "v2", "add.py": "new", "same.py": "ok"}
    assert cr.diff_surface_components(base, cand) == ("a/b.py", "add.py", "del.py")
    assert cr.diff_surface_components(base, {"a/b.py": "v1", "del.py": "old", "same.py": "ok"}) == ()

    # Both failing Tier-1 with lower mutation is hurt
    res_both_fail = cr.extract_causal_lessons(
        "t4", "manual_rbt",
        {"AGENTS.md": "v1"},
        {"c1": {"AGENTS.md": "v2"}},
        {"base-1": ProbeResult("base-1", False, False, True, 80.0), "c1": ProbeResult("c1", False, False, True, 75.0)},
        cue="boundary check",
    )
    assert isinstance(res_both_fail, tuple)
    assert res_both_fail[0].verdict == "hurt"
    assert res_both_fail[0].delta_mutation == pytest.approx(-5.0)
