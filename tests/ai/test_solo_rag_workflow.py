#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Exercise host guidance and actual Solo CLI decisions with offline P3 fixtures."""

import json
import subprocess

import pytest

from tests.ai.test_rag_migration_guide import ROOT, _examples, _guide
from tools.core.frontmatter_parser import parse_yaml_frontmatter


def _skill():
    text = (ROOT / ".agent/skills/solo/SKILL.md").read_text(encoding="utf-8")
    metadata, body, errors = parse_yaml_frontmatter(text)
    assert not errors and metadata and metadata["name"] == "solo"
    assert "--task-context" in body and "--rag-input" in body
    return text


def _client(tmp_path, label="cases", trajectory=False):
    client = tmp_path / "client with spaces"
    folder = client / "tests/eval"
    folder.mkdir(parents=True)
    subprocess.run(["git", "init", "-q"], cwd=client, check=True, timeout=10)
    data = _examples(_guide())
    files = {"cases": data[label]}
    if trajectory:
        files.update({key: data[key] for key in ("policy", "cassette", "transcript")})
    for name, value in files.items():
        (folder / f"{name}.json").write_text(json.dumps(value), encoding="utf-8")
    return client, folder


def _solo(client, context, expected, *refs):
    cmd = ["node", str(ROOT / "bin/agent-qa.js"), "solo", "--task-context", context, "--json"]
    for ref in refs:
        cmd.extend(["--rag-input", ref])
    run = subprocess.run(cmd, cwd=client, capture_output=True, text=True, timeout=25, stdin=subprocess.DEVNULL)
    assert run.returncode == expected, run.stderr
    assert all(value not in run.stdout + run.stderr for value in (context, "department=", "manuals", "30 days"))
    payload = json.loads(run.stdout)
    assert set(payload) == {"rag"}
    assert not (client / "reports/solo_receipts").exists()
    return payload["rag"]


def test_solo_rag_positive(tmp_path):
    text = _skill()
    assert text.index("--task-context") < text.index("### 🔴 Phase 1")
    assert "RAG_EVALUATION_MIGRATION.en.md" in text
    client, _ = _client(tmp_path, trajectory=True)
    result = _solo(client, "kiem thu chatbot tra cuu tai lieu", 0)
    assert result["passed"] and not result["missing"] and result["executed_count"] == 2
    assert {row["check"] for row in result["results"]} == {"quality", "citations", "embedding", "retrieval_scope"}
    assert all(row["status"] == "passed" and row["evaluated"] == 1 for row in result["results"])


@pytest.mark.parametrize("reason", ["FAIL_CITATION@1", "FAIL_EMBEDDING@1", "RETRIEVAL_FILTER_MISMATCH@2"])
def test_solo_rag_negative(tmp_path, reason):
    client, folder = _client(tmp_path, trajectory=True)
    path = folder / ("transcript.json" if reason.startswith("RETRIEVAL") else "cases.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    if reason.startswith("RETRIEVAL"):
        data["observed_calls"][1]["arguments"]["metadata_filter"] = 'department="sales"'
    elif reason.startswith("FAIL_CITATION"):
        data[0]["citation_policy"]["registered_source_ids"] = [1]
    else:
        data[0]["embedding_policy"]["query"]["dimensions"] = 1536
    path.write_text(json.dumps(data), encoding="utf-8")
    result = _solo(client, "audit citations and embedding and retrieval scope", 1)
    assert not result["passed"] and result["status"] == "failed" and result["executed_count"] == 2
    assert [r["reason"] for r in result["results"] if r["failed"]] == [reason]
    assert not result["missing"]


def test_solo_rag_boundary(tmp_path):
    client, _ = _client(tmp_path, "legacy-cases")
    plain = _solo(client, "evaluate chatbot", 0)
    assert plain["executed_count"] == 1 and plain["passed"]
    assert [r["check"] for r in plain["results"]] == ["quality"]
    missing = _solo(client, "audit citations", 1)
    assert missing["status"] == "needs_input" and missing["passed"] is False
    assert missing["missing"] == ["row[1].citation_policy.registered_source_ids"]
    assert _solo(client, "test login", 0) == dict(status="not_applicable", passed=True, executed_count=0)


def test_solo_rag_cli(tmp_path):
    text = _skill()
    assert "one question" in text and "user's language" in text
    assert "unattended" in text and "same session" in text
    for request in ("/solo test login", "/solo evaluate chatbot", "/solo audit citations", "/solo evaluate RAG"):
        assert request in _guide()
    client, folder = _client(tmp_path, "p1-cases")
    path = folder / "cases.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    policy = rows[0].pop("citation_policy")
    original = json.dumps(rows)
    path.write_text(original, encoding="utf-8")
    baseline = _solo(client, "audit citations", 1)
    assert baseline["missing"] == ["row[1].citation_policy.registered_source_ids"]
    # Simulate the host receiving a registry for one case and staging a private copy.
    rows[0]["citation_policy"] = policy
    copy = client / "confirmed.json"
    copy.write_text(json.dumps(rows), encoding="utf-8")
    answer = _solo(client, "audit citations", 0, copy.name)
    assert answer["passed"] and not answer["missing"] and answer["executed_count"] == 1
    assert path.read_text(encoding="utf-8") == original
    assert _solo(client, "audit citations", 1)["missing"] == baseline["missing"]
    assert _solo(client, "test login", 0)["executed_count"] == 0
