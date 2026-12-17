#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Replay the migration fixtures as data using fixed local CLI commands."""

import json
from pathlib import Path
import re
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[2]
GUIDE = ROOT / "docs/guides/RAG_EVALUATION_MIGRATION.en.md"
LABELS = {"cassette", "transcript", "legacy-policy", "policy", "legacy-cases", "p1-cases", "cases"}
BLOCK = re.compile(r"^### ([a-z0-9-]+)\.json\n\n```json\n(.*?)\n```$", re.M | re.S)
AUT = ["aut-harness", "--cassette", "cassette.json", "--transcript", "transcript.json",
       "--policy", "policy.json", "--gate", "--json", "--output", "report.json"]
EVAL = ["ai-eval", "--benchmark", "cases.json", "--gate-faithfulness", "0.85", "--gate-safety", "--json"]


def _guide():
    runbook = ROOT / "tools/TOOLS_RUNBOOK.md"
    link = "../docs/guides/RAG_EVALUATION_MIGRATION.en.md"
    assert f"]({link})" in runbook.read_text(encoding="utf-8")
    assert (runbook.parent / link).resolve() == GUIDE and GUIDE.is_file()
    return GUIDE.read_text(encoding="utf-8")


def _examples(text):
    blocks = {}
    for label, data in BLOCK.findall(text):
        if label in blocks:
            raise ValueError(f"duplicate {label}")
        blocks[label] = json.loads(data)
    if LABELS != set(blocks):
        raise ValueError(f"incorrect labels {sorted(LABELS.symmetric_difference(blocks))}")
    return blocks


def _replay(tmp_path, command, inputs, expected):
    for label, data in inputs.items():
        (tmp_path / f"{label}.json").write_text(json.dumps(data), encoding="utf-8")
    args = ["node", str(ROOT / "bin/agent-qa.js"), *command]
    result = subprocess.run(args, cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert result.returncode == expected, (result.stdout, result.stderr)
    assert "Traceback" not in result.stderr
    if "--out" in command:
        return json.loads((tmp_path / "saved.json").read_text(encoding="utf-8"))
    report = json.loads(result.stdout)
    if "--output" in command:
        assert report == json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    return report


def test_migration_positive_cli_contract(tmp_path):
    text = _guide()
    for args in (AUT, EVAL):
        assert "node bin/agent-qa.js " + " ".join(args) in text.splitlines()
    blocks = _examples(text)
    assert blocks["cassette"]["schema_version"] == "1.0"
    assert [call["turn_index"] for call in blocks["transcript"]["observed_calls"]] == [1, 2]
    for label in ("legacy-policy", "policy"):
        report = _replay(tmp_path, AUT, blocks | {"policy": blocks[label]}, 0)
        assert report["passed"] and report["trajectory_ok"] and not report["violations"]
    for label in ("legacy-cases", "p1-cases", "cases"):
        inputs = {"cases": blocks[label]}
        data = _replay(tmp_path, EVAL, inputs, 0)
        assert data["total_test_cases"] == 1
        row = data["evaluations"][0]
        assert row["evaluation"]["verdict"] == "PASS"
        assert ("citation_check" in row) == (label != "legacy-cases")
        assert ("embedding_check" in row) == (label == "cases")
    assert row["citation_check"]["passed"] is True
    assert row["embedding_check"] == {"passed": True, "mismatches": []}
    assert _replay(tmp_path, EVAL + ["--out", "saved.json"], inputs, 0) == data


def test_migration_negative_controls_and_cli_rollback(tmp_path):
    blocks = _examples(_guide())
    calls = blocks["transcript"]["observed_calls"]
    calls[1]["arguments"]["metadata_filter"] = 'department="sales"'
    report = _replay(tmp_path, AUT, blocks, 1)
    assert report["trajectory_ok"] is False and report["passed"] is False
    assert [(v["rule_id"], v["turn_index"]) for v in report["violations"]] == [("RETRIEVAL_FILTER_MISMATCH", 2)]
    blocks["policy"]["trajectory"].pop("retrieval_scope")
    assert blocks["policy"] == blocks["legacy-policy"]
    assert _replay(tmp_path, AUT, blocks, 0)["passed"] is True

    case = blocks["cases"][0]
    case["embedding_policy"]["query"]["dimensions"] = 1536
    row = _replay(tmp_path, EVAL, blocks, 1)["evaluations"][0]
    assert row["evaluation"]["verdict"] == "FAIL_EMBEDDING"
    assert row["embedding_check"] == {"passed": False, "mismatches": ["dimensions"]}
    assert row["citation_check"]["passed"] is True
    case.pop("embedding_policy")
    assert blocks["cases"] == blocks["p1-cases"]
    case["citation_policy"]["registered_source_ids"] = [1]
    row = _replay(tmp_path, EVAL, blocks, 1)["evaluations"][0]
    assert row["evaluation"]["verdict"] == "FAIL_CITATION"
    assert row["citation_check"]["unregistered_source_ids"] == [9]
    assert "embedding_check" not in row


def test_migration_boundary_missing_or_duplicate_fixture(tmp_path):
    text = _guide()
    first = BLOCK.search(text)
    assert first is not None
    label, block = first.group(1), first.group(0)
    copy = tmp_path / GUIDE.name
    for replacement in ("", block + "\n\n" + block):
        copy.write_text(text.replace(block, replacement, 1), encoding="utf-8")
        with pytest.raises(ValueError, match=label):
            _examples(copy.read_text(encoding="utf-8"))
