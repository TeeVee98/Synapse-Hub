# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-34 (M23R): 4-scenario tests for dual-runner real-browser healing pilot validator."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
from pathlib import Path

import pytest

from tools.report import qa_healing_pilot as qhp


def _runner_entry(runner: str, *, verified: int = 18, false_approvals: int = 0) -> dict:
    recoverable = []
    for i in range(20):
        ok = i < verified
        recoverable.append({
            "case_id": f"{runner}-rec-{i}",
            "verified": ok,
            "original_failed_preserved": True,
            "rerun_digest": f"r-{i}" if ok else "",
            "neighbor_digest": f"n-{i}" if ok else "",
            "negative_control_digest": f"c-{i}" if ok else "",
            "source_digest": f"s-{i}" if ok else "",
        })
    cats = ("product_defect", "ambiguous_element", "stale_source", "wrong_negative_cause")
    negatives = []
    for i in range(20):
        negatives.append({
            "case_id": f"{runner}-neg-{i}",
            "category": cats[i % len(cats)],
            "approved": i < false_approvals,
            "draft_created": False,
        })
    return {
        "real_browser": True,
        "simulated": False,
        "skipped": False,
        "browser_version": "chromium-130.0",
        "recoverable": recoverable,
        "negatives": negatives,
    }


def _valid_manifest() -> dict:
    return {
        "revision": "d" * 40,
        "pooled": False,
        "outbound_writes": 0,
        "draft_sink": "local_draft_sink",
        "original_failed_verdicts_preserved": True,
        "runners": {
            "playwright": _runner_entry("playwright"),
            "pytest-playwright": _runner_entry("pytest-playwright"),
        },
    }


def test_positive_dual_runner_pilot_accepts_and_is_frozen() -> None:
    manifest = _valid_manifest()
    res = qhp.evaluate_healing_pilot(manifest)
    assert isinstance(res, qhp.HealingPilot)
    assert res.accepted is True and res.decision == "ALLOW" and res.reasons == ()
    assert res.runners is not None
    assert res.runners["playwright"]["verified_count"] == 18
    assert res.runners["pytest-playwright"]["false_approvals"] == 0
    with pytest.raises(FrozenInstanceError):
        res.accepted = False  # type: ignore[misc]
    as_dict = res.to_dict()
    assert as_dict["decision"] == "ALLOW"
    assert as_dict["runners"]["playwright"]["verified_count"] == 18

    import hashlib

    assert qhp._canonical_digest({"b": 1, "a": 2}) == qhp._canonical_digest({"a": 2, "b": 1})
    assert qhp._canonical_digest({"k": "\u00e9"}) == hashlib.sha256(b'{"k":"\\u00e9"}').hexdigest()
    assert qhp._dedupe_cases([{"case_id": ""}, {"case_id": "x"}, {"case_id": "x"}]) == [{"case_id": "x"}]


def test_negative_rejects_pooling_simulated_outbound_skipped_and_false_approval() -> None:
    bad = _valid_manifest()
    bad["pooled"] = True
    bad["outbound_writes"] = 1
    bad["draft_sink"] = "github_remote"
    bad["original_failed_verdicts_preserved"] = False
    bad["runners"]["playwright"]["simulated"] = True
    bad["runners"]["playwright"]["negatives"][0]["approved"] = True
    bad["runners"]["pytest-playwright"]["skipped"] = True
    res = qhp.evaluate_healing_pilot(bad)
    assert res.accepted is False and res.decision == "HOLD"
    assert res.runners is not None
    assert res.runners["pytest-playwright"]["skipped"] is True
    assert res.runners["pytest-playwright"]["accepted"] is False
    for expected in (
        "pooled_results_forbidden",
        "outbound_writes_detected",
        "non_local_draft_sink",
        "original_verdicts_mutated",
        "simulated_browser_rejected:playwright",
        "false_negative_approval:playwright",
        "missing_or_skipped_runner:pytest-playwright",
    ):
        assert expected in res.reasons


def test_boundary_counts_missing_receipts_and_negative_categories() -> None:
    edge = _valid_manifest()
    edge["revision"] = ""
    pw = edge["runners"]["playwright"]
    pw["browser_version"] = ""
    pw["recoverable"] = pw["recoverable"][:19]
    for item in pw["recoverable"][:5]:
        item["source_digest"] = ""
    pw["negatives"] = [n for n in pw["negatives"] if n["category"] != "wrong_negative_cause"]
    res = qhp.evaluate_healing_pilot(edge)
    for expected in (
        "missing_revision",
        "missing_browser_version:playwright",
        "insufficient_recoverable_cases:playwright",
        "verified_count_below_target:playwright",
        "insufficient_negative_cases:playwright",
        "missing_negative_category:playwright:wrong_negative_cause",
    ):
        assert expected in res.reasons


def test_cli_flags_invalid_manifest_and_real_chromium_probe(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ok_file = tmp_path / "heal.json"
    ok_file.write_text(json.dumps(_valid_manifest()), encoding="utf-8")
    assert qhp.main(["--manifest", str(ok_file), "--json", "--require-accepted"]) == 0
    assert json.loads(capsys.readouterr().out)["accepted"] is True

    hold_data = _valid_manifest()
    hold_data["runners"]["playwright"]["skipped"] = True
    hold_file = tmp_path / "hold.json"
    hold_file.write_text(json.dumps(hold_data), encoding="utf-8")
    assert qhp.main(["--manifest", str(hold_file), "--require-accepted"]) == 1
    assert "HOLD" in capsys.readouterr().out

    missing = tmp_path / "missing.json"
    assert qhp.main(["--manifest", str(missing), "--json"]) == 2
    assert any(r.startswith("invalid_manifest:") for r in json.loads(capsys.readouterr().out)["reasons"])

    probe = qhp.run_live_chromium_healing_probe()
    assert probe["scope"] == "local_chromium_probe"
    assert probe["not_full_dual_runner_pilot"] is True
    assert probe["simulated"] is False
    assert probe["outbound_writes"] == 0
    try:
        import playwright.sync_api  # noqa: F401
        has_playwright = True
    except ImportError:
        has_playwright = False
    if has_playwright:
        assert probe["passed"] is True, probe
        assert probe["browser_version"]
        assert len(probe["probe_digest"]) == 64
    else:
        assert probe["passed"] is False
        assert probe["reason"] == "playwright_unavailable"


def test_w2_07c_unverified_item_verdict_mutation_rejected() -> None:
    """W2-07c (RC-027 healing): positive, negative, boundary, resilience checks for per-item original_failed_preserved."""
    # Positive: valid manifest reports zero verdict mutations and stays ALLOW
    ok_res = qhp.evaluate_healing_pilot(_valid_manifest())
    assert ok_res.accepted is True and ok_res.runners is not None
    assert ok_res.runners["playwright"]["verdict_mutated_count"] == 0
    assert ok_res.runners["pytest-playwright"]["verdict_mutated_count"] == 0

    # Negative: top-level flag True, 18 verified OK, but 1 unverified item has original_failed_preserved=False
    bad = _valid_manifest()
    bad["runners"]["playwright"]["recoverable"][19]["original_failed_preserved"] = False
    bad_res = qhp.evaluate_healing_pilot(bad)
    assert bad_res.accepted is False and bad_res.decision == "HOLD"
    assert "original_verdicts_mutated:playwright" in bad_res.reasons
    assert bad_res.runners is not None
    assert bad_res.runners["playwright"]["accepted"] is False
    assert bad_res.runners["playwright"]["verdict_mutated_count"] == 1
    assert bad_res.runners["pytest-playwright"]["accepted"] is True

    # Boundary: missing key or string "true" on an unverified item also triggers mutation rejection
    miss = _valid_manifest()
    del miss["runners"]["pytest-playwright"]["recoverable"][18]["original_failed_preserved"]
    miss["runners"]["pytest-playwright"]["recoverable"][19]["original_failed_preserved"] = "true"
    miss_res = qhp.evaluate_healing_pilot(miss)
    assert miss_res.accepted is False
    assert "original_verdicts_mutated:pytest-playwright" in miss_res.reasons
    assert miss_res.runners is not None
    assert miss_res.runners["pytest-playwright"]["verdict_mutated_count"] == 2

    # Resilience: both runners checked independently
    both = _valid_manifest()
    both["runners"]["playwright"]["recoverable"][19]["original_failed_preserved"] = False
    both["runners"]["pytest-playwright"]["recoverable"][19]["original_failed_preserved"] = False
    both_res = qhp.evaluate_healing_pilot(both)
    assert "original_verdicts_mutated:playwright" in both_res.reasons
    assert "original_verdicts_mutated:pytest-playwright" in both_res.reasons

