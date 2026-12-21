# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Adversarial controls for real routing and upgrade evidence."""

import json
from pathlib import Path

import pytest

from tests.report.test_ai_upgrade import invoke, receipts, snapshot
from tools.context.paired_provider_benchmark import load_verified_receipt, save_immutable_receipt
from tests.core.test_skill_router_sparse import reference
from tools.core.bm25_retriever import char_ngrams
from tools.core.skill_router import CalibratedUtteranceRouterIndex, evaluate_skill_first_trigger, strip_vietnamese_diacritics


def test_positive_file_routing_breaks_ties_without_overriding_explicit_skills(tmp_path):
    root = Path(__file__).resolve().parents[2]
    (tmp_path / "skills_index.json").write_bytes((root / "skills_index.json").read_bytes())
    ledger = tmp_path / "reports/session_telemetry_ledger.json"
    ledger.parent.mkdir()

    def select(prompt):
        return evaluate_skill_first_trigger(prompt, ["pages/cart.ts"], repo_root=str(tmp_path))["recommended_skill"]

    original = select("Implement change")
    preferred = "e2e-testing-patterns"
    assert original != preferred
    rows = [
        {
            "task_type": "01-web-automation",
            "session_id": str(i),
            "skill_id": skill,
            "skill_outcome": outcome,
            "skill_read": "observed_true",
            "output_check_completed": "observed_true",
        }
        for skill, outcome in [(original, "FAIL"), (preferred, "PASS")]
        for i in range(3)
    ]
    ledger.write_text(json.dumps(rows), encoding="utf-8")
    assert select("Implement change") == preferred
    assert select("/clean-pom-crafter") == "clean-pom-crafter"
    ledger.write_text(json.dumps([*rows, dict(rows[3], skill_outcome="FAIL")]), encoding="utf-8")
    assert select("Implement change") == original


def test_negative_cli_rejects_explicitly_simulated_envelope(tmp_path, capsys):
    flags = receipts(tmp_path)
    payload = load_verified_receipt(str(tmp_path / "1/edit.json"))
    save_immutable_receipt(dict(payload, provider_observed=False), str(tmp_path / "1"), "edit")
    status, report = invoke(tmp_path, capsys, snapshot("1", []), snapshot("2", ["D1", "D2"]), *flags)
    assert status == 2 and "observed" in report["error"]


def test_boundary_no_detection_cannot_pass_gate(tmp_path, capsys):
    status, report = invoke(tmp_path, capsys, snapshot("1", []), snapshot("2", []), *receipts(tmp_path))
    assert status == 1 and "no_detections" in report["blockers"]


def test_positive_offline_replay_order_and_indeterminate_rates(tmp_path, capsys):
    before, after = snapshot("1", []), snapshot("2", ["D1"])
    after["cases"].reverse()
    after["cases"][1].pop("estimated_tokens")
    status, report = invoke(tmp_path, capsys, before, after)
    assert status == 0 and report["usage"]["estimated_saved"] is None
    assert report["recovered"] == [["edit", "D1"]]
    after["cases"].pop(0)
    before["cases"].pop()
    _, report = invoke(tmp_path, capsys, before, after)
    assert report["candidate"]["false_positive_rate"] is None
    assert "missing_controls_or_defects" in report["blockers"]


@pytest.mark.parametrize("value", [None, -1, 1.5, False])
def test_negative_invalid_token_values(tmp_path, capsys, value):
    after = snapshot("2", [])
    after["cases"][0]["estimated_tokens"] = value
    status, report = invoke(tmp_path, capsys, snapshot("1", []), after)
    assert status == 2 and "Token" in report["error"]


@pytest.mark.parametrize("field,value", [
    ("id", "../outside"), ("steps", [" "]), ("steps", []), ("steps", "save"),
    ("found", "D1"), ("expected", ["D1"]),
])
def test_negative_invalid_in_both_runs_is_not_parity(tmp_path, capsys, field, value):
    before, after = snapshot("1", []), snapshot("2", [])
    for doc in (before, after):
        doc["cases"][0][field] = value
    status, report = invoke(tmp_path, capsys, before, after)
    assert status == 2 and report["error"]


def test_boundary_both_case_lists_empty(tmp_path, capsys):
    before, after = snapshot("1", []), snapshot("2", [])
    for doc in (before, after):
        doc["cases"] = []
    status, report = invoke(tmp_path, capsys, before, after)
    assert status == 2 and "nonempty case list" in report["error"]


def test_positive_sparse_overlap_counts_unseen_characters():
    router = CalibratedUtteranceRouterIndex()
    query = "api validation xyz987unseen"
    terms = char_ngrams(strip_vietnamese_diacritics(query))
    actual = router._score_query_docs(query)
    expected = {}
    for key, score in reference(router.index, query):
        if score > 0:
            title = router.doc_to_skill[key].replace("-", " ")
            grams = char_ngrams(strip_vietnamese_diacritics(f"{title} {router.doc_to_utterance[key]}"))
            expected[key] = 0.8 * score + 0.2 * (len(terms & grams) / len(terms | grams))
    assert expected and actual == expected
