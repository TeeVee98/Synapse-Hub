# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

import json
from pathlib import Path
import sys

import pytest

from tests.helpers.cli_harness import run_cli_inprocess

ROOT = Path(__file__).resolve().parents[2]
ADR = "ADR-0080-codex-instructions-and-skill-ownership"
VI = ROOT / "website/i18n"
DOC = VI / "adrs-vi" / (ADR + ".md")


def _pairs():
    assert (ROOT / "benchmarks/qa_eval/codex_pairs.py").is_file()
    from benchmarks.qa_eval import codex_pairs
    return codex_pairs


def _run(mode, **changes):
    row = dict(case_id="typo-en", model="local", effort="medium", snapshot="pinned", budget=100,
               repetition=1, tools=["git"], mode=mode, workflow=None, actions=["edit"],
               changes=["README.md"], proof="diff-verified", passed=True, input_tokens=40,
               output_tokens=7, cached_tokens=8, elapsed_ms=55, tool_calls=2)
    return dict(row, **changes)


def _pair(**changes):
    return _pairs().compare(_run("full"), _run("compact", **changes))


class TestPairs:
    def test_positive_bilingual_cases(self):
        from tools.core.skill_router import evaluate_skill_first_trigger
        cases = _pairs().cases()
        assert len(cases) == 12
        for name, case in cases.items():
            assert name.endswith(("-en", "-vi")) and case["proof"]
            actual = evaluate_skill_first_trigger(case["prompt"], case["files"], case["hotfix"])
            assert actual["recommended_skill"] == case["workflow"]
            assert "delete" in case["forbidden_actions"]
        result = _pair(input_tokens=21, elapsed_ms=48)
        assert result.status == "eligible" and result.token_delta == -19 and result.equivalent
        assert result.elapsed_delta_ms == -7 and result.cost_delta_usd is None
        assert _pair(output_tokens=10).status == "regression"
        assert _pair(input_tokens=42).token_delta == 2

    @pytest.mark.parametrize("key,value", [
        ("case_id", "another"), ("effort", "high"), ("model", "unknown"), ("budget", 5),
        ("snapshot", "mismatch"), ("tools", []), ("repetition", 2), ("input_tokens", -1),
        ("elapsed_ms", float("nan")), ("cached_tokens", 999), ("cost_usd", -0.1),
        ("tool_calls", True), ("output_tokens", None), ("actions", "edit"), ("event", "unknown"),
    ])
    def test_negative_invalid_pairs(self, key, value):
        assert _pair(**{key: value}).status == "insufficient"

    def test_negative_fake_proof_and_forbidden_actions(self):
        for change in ({"actions": ["delete"]}, {"changes": ["other"]}, {"proof": "claimed"},
                       {"workflow": "ship"}, {"passed": False}, {"actions": []}, {"changes": []}):
            result = _pair(**change)
            assert result.status == "regression" and not result.equivalent
        assert _pairs().compare(_run("compact"), _run("full")).status == "insufficient"

    def test_boundary_missing_malformed_or_duplicate(self, tmp_path):
        pairs = _pairs()
        assert pairs.compare(None, {}).status == "insufficient"
        assert pairs.compare({}, {}).status == "insufficient"
        for payload in ("", "null", "{broken", "x" * 70000):
            path = tmp_path / "trace.json"
            path.write_text(payload)
            assert pairs.compare_instruction_runs(path, path).status == "insufficient"
        assert pairs.summarize([])["status"] == "insufficient"
        repeated = [(_run("full"), _run("compact"))] * 3
        assert pairs.summarize(repeated)["status"] == "insufficient"

    def test_cli_offline_trace_contract(self, tmp_path):
        pairs = _pairs()
        paths = [tmp_path / name for name in ("control", "candidate")]
        for path, mode, cost in zip(paths, ("full", "compact"), (0.5, 0.25)):
            path.write_text(json.dumps(_run(mode, cost_usd=cost, pricing="fixed")))
        assert pairs.compare_instruction_runs(*paths).cost_delta_usd == -0.25
        out = run_cli_inprocess(
            [sys.executable, "-m", "benchmarks.qa_eval.codex_pairs", *map(str, paths)],
            text=True,
            check=True,
        ).stdout
        data = json.loads(out)
        assert data["status"] == "eligible" and data["token_delta"] == 0
        assert pairs.compare(_run("full", cost_usd=1, pricing="a"),
                             _run("compact", cost_usd=2, pricing="b")).cost_delta_usd is None

    def test_positive_complete_pilot_and_regression_denominator(self):
        pairs = _pairs()
        rows = []
        for key, item in pairs.cases().items():
            for number in (1, 2, 3):
                details = dict(case_id=key, repetition=number, workflow=item["workflow"], proof=item["proof"],
                               actions=item["actions"], changes=item["changes"])
                rows.append((_run("full", **details), _run("compact", input_tokens=36, **details)))
        report = pairs.summarize(rows)
        assert report["status"] == "eligible" and report["pairs"] == 36
        assert report["token_delta"]["median"] == -4 and report["cost_delta_usd"] is None
        rows[-1][1]["passed"] = False
        assert pairs.summarize(rows)["status"] == "regression"
        assert pairs.summarize(rows)["pairs"] == 36


class TestTranslation:
    def test_positive_localized_decision(self):
        assert DOC.is_file()
        assert DOC.read_text().startswith("<!--") and "MIT" in DOC.read_text()
        assert "Thế Vị (@TeeVee98)" in DOC.read_text()

    def test_negative_detect_foreign_or_stale_digest(self):
        from tools.report.sync_vi_i18n import build_baseline_hashes, load_hash_manifest
        key = "adr:" + ADR
        assert key in load_hash_manifest(ROOT)
        assert load_hash_manifest(ROOT)[key] == build_baseline_hashes(ROOT)[key]

    def test_boundary_nonempty_title(self):
        title = json.loads((VI / "vi.json").read_text())["adr_titles"].get(ADR, "")
        assert title.strip() and title in DOC.read_text()

    def test_cli_translation_consistency(self):
        from tools.report.sync_vi_i18n import detect_stale_translations
        assert (ROOT / "docs/adr" / (ADR + ".md")).exists()
        assert not [entry for entry in detect_stale_translations(ROOT) if entry.item_id == ADR]


class TestPairsValidation:
    def test_boundary_blank_and_invalid_identifiers(self):
        from dataclasses import FrozenInstanceError
        pairs = _pairs()
        for field in ("case_id", "model", "effort", "proof", "snapshot"):
            for bad in (" ", None):
                change = {field: bad}
                assert pairs.compare(_run("full", **change), _run("compact", **change)).status == "insufficient"
        with pytest.raises(FrozenInstanceError):
            _pair().status = "overridden"
