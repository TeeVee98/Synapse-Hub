#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Context controls for Solo, including fileless client requests."""

import importlib.util

import pytest

from tools.core.skill_router import resolve_context_skills_and_tools


def _intent(task="", files=(), signals=()):
    assert importlib.util.find_spec("tools.ai.solo_rag_context"), "Missing Solo RAG classifier"
    from tools.ai.solo_rag_context import classify_solo_rag
    return classify_solo_rag(task, files, signals)


@pytest.mark.parametrize("task", [
    "test chatbot document retrieval", "kiem thu chatbot tra cuu tai lieu",
    "ki\u1ec3m th\u1eed chatbot tra c\u1ee9u t\u00e0i li\u1ec7u", "evaluate RAG answers",
])
def test_solo_rag_positive(task):
    route = resolve_context_skills_and_tools(task=task)
    assert "11-ai-and-prompting" in route["matched_domains"]
    assert "ai-rag-and-llm-eval" in {s["id"] for s in route["recommended_skills"]}
    assert _intent(task).required == ("quality",)
    assert "citations" in _intent(task).checks


@pytest.mark.parametrize("text", [
    "login", "storage.py", "edit chatbot CSS", "fix chatbot layout", "update RAG documentation",
    'rewrite "test chatbot" label', "no RAG but test login", "khong kiem thu RAG, kiem thu login",
    "refactor RAG classifier", "test storage", "test chatbot button color", "test baggage claim",
])
def test_solo_rag_negative(text):
    assert not _intent(text, ("storage.py", "README.md"), ("# embedding_policy",)).checks


def test_solo_rag_boundary():
    assert not _intent().checks
    assert not _intent("  ", ("docs/rag.md",)).checks
    assert _intent("", ("tests/eval/cases.json",)).checks
    assert _intent("", (), ("embedding_policy",)).required == ()
    assert _intent("check citations and embedding").required == ("citations", "embedding")
    assert _intent("check filter continuity").required == ("retrieval_scope",)
    assert _intent("kiem tra pham vi truy xuat va trich dan").required == ("citations", "retrieval_scope")
    assert _intent("test chatbot, no embeddings").required == ("quality",)
    assert "embedding" not in _intent("test chatbot, no embeddings").checks
    assert "exclude:embedding" in _intent("test chatbot, no embeddings").signals


def test_solo_rag_cli_mixed():
    route = resolve_context_skills_and_tools(task="check OpenAPI and RAG citations", max_tools=1)
    assert {"03-api-and-contracts", "11-ai-and-prompting"} <= set(route["matched_domains"])
    assert len(route["recommended_tools"]) == 1
    assert _intent("audit citations").required == ("citations",)
    assert _intent("test chatbot").required == ("quality",)
    assert _intent("check embedding_policy").required == ("embedding",)
    assert not _intent("test login", ("docs/RAG.md",), ("unrelated",)).checks


@pytest.mark.parametrize("task", [
    "test AI answer quality", "danh gia cau tra loi AI", "kiem thu tim kiem tai lieu",
    "kiem tra chatbot noi bo", "evaluate document search",
])
def test_solo_rag_positive_answer_variants(task):
    assert _intent(task).required == ("quality",)


def test_solo_rag_negative_ui_and_non_evaluation_policy():
    from dataclasses import FrozenInstanceError

    for text in ("doi mau nut chatbot", "sua bo cuc chatbot", "doi font chatbot", "resize chatbot UI"):
        assert not _intent(text).checks
    assert not _intent("test login", ("app/policy.json",)).checks
    assert not _intent("update policy", ("auth/cases.json",)).checks
    assert _intent("", ("tests/fixtures/rag/order/benchmark.json",)).checks
    assert _intent("check citations, skip embedding").required == ("citations",)
    assert _intent("test chatbot, do not check citations").required == ("quality",)
    with pytest.raises(FrozenInstanceError):
        _intent("test chatbot").checks = ()
