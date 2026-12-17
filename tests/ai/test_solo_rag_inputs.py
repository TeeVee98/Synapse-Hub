#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Trusted fixture selection must not learn expectations from observations."""

import importlib.util
import json

import pytest

from tools.ai.solo_rag_context import classify_solo_rag


def _resolve(root, task="check citations", paths=()):
    assert importlib.util.find_spec("tools.ai.solo_rag_inputs"), "No trusted input resolver"
    from tools.ai.solo_rag_inputs import resolve_solo_rag_inputs
    return resolve_solo_rag_inputs(str(root), classify_solo_rag(task, (), ()), paths)


def _case(path, **values):
    path.parent.mkdir(parents=True, exist_ok=True)
    row = dict(query="How many?", context="42 items", answer="42 items [9]")
    path.write_text(json.dumps([row | values]), encoding="utf-8")


def test_solo_rag_positive(tmp_path):
    path = tmp_path / "tests/eval/cases.json"
    _case(path, citation_policy={"registered_source_ids": [9]})
    result = _resolve(tmp_path)
    assert result.paths == ("tests/eval/cases.json",)
    assert result.missing == result.conflicts == ()
    assert _resolve(tmp_path) == result
    _case(path, citation_policy={"registered_source_ids": [2]})
    assert _resolve(tmp_path).digest != result.digest
    assert _resolve(tmp_path, "test login").paths == ()
    assert _resolve(tmp_path, "test chatbot").missing == ()
    other = tmp_path / "other.json"
    _case(other)
    assert _resolve(tmp_path, paths=("other.json",)).paths == ("other.json",)
    assert _resolve(tmp_path, paths=("other.json",)).missing == ("row[1].citation_policy.registered_source_ids",)


def test_solo_rag_negative(tmp_path):
    root = tmp_path / "client"
    root.mkdir()
    outside = tmp_path / "cases.json"
    _case(outside)
    for name in ("../cases.json", str(outside), "https://example.org/data", "C:\\outside\\cases.json", "."):
        assert _resolve(root, paths=(name,)).conflicts == ("invalid:path",)
    if hasattr(__import__("os"), "symlink"):
        import os
        if os.name != "nt":
            (root / "linked.json").symlink_to(outside)
            assert _resolve(root, paths=("linked.json",)).conflicts == ("invalid:path",)
    for data in ("{", "null", "[42]", '{"answer":"guess"}'):
        (root / "bad.json").write_text(data, encoding="utf-8")
        assert _resolve(root, paths=("bad.json",)).conflicts == ("invalid:fixture",)
    assert _resolve(root, paths=("absent.json",)).missing == ("absent.json",)
    assert _resolve(root).missing == ("cases.json",)


def test_solo_rag_boundary(tmp_path):
    path = tmp_path / "tests/eval/cases.json"
    _case(path, citation_policy=None)
    assert _resolve(tmp_path).conflicts == ("invalid:citation_policy",)
    path.write_text("[]", encoding="utf-8")
    assert _resolve(tmp_path).conflicts == ("invalid:empty",)
    desc = {"model_id": "a", "dimensions": 1, "normalization": "l2"}
    _case(path, embedding_policy={"index": desc})
    assert _resolve(tmp_path, "check embeddings").missing == ("row[1].embedding_policy.query",)
    _case(path, embedding_policy={"index": desc, "query": dict(desc, dimensions=True)})
    assert _resolve(tmp_path, "check embeddings").conflicts == ("invalid:embedding_policy",)
    _case(path, citation_policy={"registered_source_ids": [9]})
    assert _resolve(tmp_path, "test chatbot without citations").conflicts == ("excluded:citations",)
    _case(tmp_path / "tests/fixtures/rag/cases.json")
    assert _resolve(tmp_path).conflicts == ("choose_bundle",)
    assert len(_resolve(tmp_path, paths=("tests/eval/cases.json", "tests/fixtures/rag/cases.json")).paths) == 2
    assert _resolve(tmp_path, paths=("tests/eval/cases.json",)).missing == ()


def test_solo_rag_cli_scope(tmp_path):
    base = tmp_path / "tests/eval/agent"
    base.mkdir(parents=True)
    (base / "transcript.json").write_text('{"observed_calls":[]}', encoding="utf-8")
    result = _resolve(tmp_path, "audit retrieval scope")
    assert result.missing == ("cassette.json", "policy.json")
    path = base / "policy.json"
    path.write_text('{"trajectory":{"retrieval_scope":{"tool_name":"search"}}}', encoding="utf-8")
    assert _resolve(tmp_path, "audit retrieval scope").missing == (
        "cassette.json", "trajectory.retrieval_scope.file_search_store_names",
        "trajectory.retrieval_scope.metadata_filter", "trajectory.retrieval_scope.required_turns")
    path.write_text('{"trajectory":{"retrieval_scope":null}}', encoding="utf-8")
    assert "invalid:retrieval_scope" in _resolve(tmp_path, "audit retrieval scope").conflicts


def test_solo_rag_boundary_limits(tmp_path):
    names = tuple(f"{n}/cases.json" for n in range(33))
    for name in names:
        _case(tmp_path / name)
    assert len(_resolve(tmp_path, "test chatbot", names[:32]).paths) == 32
    assert _resolve(tmp_path, "test chatbot", names).conflicts == ("invalid:limit",)
    for name in names[:4]:
        path = tmp_path / name
        path.write_bytes(path.read_bytes().ljust(2 * 1024 * 1024))
    assert len(_resolve(tmp_path, "test chatbot", names[:4]).paths) == 4
    assert _resolve(tmp_path, "test chatbot", names[:5]).conflicts == ("invalid:limit",)
    (tmp_path / names[0]).write_bytes(b"x" * (2 * 1024 * 1024 + 1))
    assert _resolve(tmp_path, "test chatbot", names[:1]).conflicts == ("invalid:limit",)


def test_solo_rag_boundary_frozen_and_nested(tmp_path):
    from dataclasses import FrozenInstanceError

    path = tmp_path / "tests/eval/case-one/cases.json"
    _case(path)
    with pytest.raises(FrozenInstanceError):
        _resolve(tmp_path).paths = ()
    assert _resolve(tmp_path).paths == ("tests/eval/case-one/cases.json",)
    _case(path, embedding_policy={"query": {"model_id": "x"}, "index": {"model_id": "x"}})
    assert len(_resolve(tmp_path, "audit embedding").missing) == 4
    _case(path, embedding_policy={"query": None})
    assert "invalid:embedding_policy" in _resolve(tmp_path, "audit embedding").conflicts
    _case(path, citation_policy={"typo": []})
    assert "invalid:citation_policy" in _resolve(tmp_path).conflicts


def test_solo_rag_boundary_incomplete_text_rows(tmp_path):
    path = tmp_path / "tests/eval/cases.json"
    _case(path)
    valid = json.loads(path.read_text(encoding="utf-8"))[0]
    path.write_text(json.dumps([valid, {}]), encoding="utf-8")
    assert _resolve(tmp_path, "evaluate chatbot").missing == (
        "row[2].answer", "row[2].context", "row[2].query")
    for field in ("query", "context", "answer"):
        for value in ("", "  ", None, False, []):
            _case(path, **{field: value})
            result = _resolve(tmp_path, "evaluate chatbot")
            assert result.conflicts == ("invalid:row[1]." + field,)
    path.write_text('[{"citation_policy":{"registered_source_ids":[9]}}]', encoding="utf-8")
    result = _resolve(tmp_path)
    assert not result.conflicts
    assert result.missing == ("row[1].answer", "row[1].context", "row[1].query")
