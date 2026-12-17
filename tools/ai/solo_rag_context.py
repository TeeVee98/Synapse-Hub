#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Conservative, file-free intent selection for offline Solo evaluation."""

from dataclasses import dataclass
import re
import unicodedata


@dataclass(frozen=True)
class RagIntent:
    checks: tuple[str, ...]
    required: tuple[str, ...]
    signals: tuple[str, ...]


CHECKS = ("quality", "citations", "retrieval_scope", "embedding")
POLICIES = {"citation_policy": "citations", "retrieval_scope": "retrieval_scope", "embedding_policy": "embedding"}
_PATTERNS = {
    "citations": r"\b(?:citations?|cite sources|trich dan|nguon trich dan|registered source ids)\b",
    "retrieval_scope": r"\b(?:retrieval scope|filter continuity|metadata filter|restricted search|"
                       r"store isolation|pham vi (?:truy xuat|tim kiem)|bo loc|gioi han kho)\b",
    "embedding": r"\b(?:embeddings?|vector dimensions?|kich thuoc vector)\b",
}
_SUBJECT = r"\b(?:rag|chatbots?|llm|retrieval|file search|tra cuu tai lieu|tim kiem tai lieu|document search|ai answers?|cau tra loi (?:cua )?ai|tro ly ao|chat bot)\b"
_IGNORE = r"\b(?:css|ui|layout|color|button|giao dien|mau nut|bo cuc|font|kich thuoc nut|docs?|documentation|readme|tai lieu huong dan|refactor)\b"
_NEGATION = r"\b(?:no|not|without|skip|exclude|khong|bo qua|tru)\b"
_FIXTURE = re.compile(r"(?:^|/)(?:tests/(?:eval|fixtures/rag)/(?:[^/]+/)?[^/]+|rag/(?:cases|benchmark|cassette|policy|transcript)|rag)\.json$")


def _clauses(task: str) -> list[str]:
    plain = unicodedata.normalize("NFD", task.casefold().replace("\u0111", "d"))
    plain = "".join(ch for ch in plain if not unicodedata.combining(ch))
    plain = re.sub(r"""("[^"\n]*"|'[^'\n]*'|\x60[^\x60\n]*\x60)""", " ", plain)
    return re.split(r"[,.;!\n]|\b(?:but|nhung|except)\b|(?=\b(?:without|skip|exclude|khong|no|do not)\b)",
                    plain.replace("_", " ").replace("-", " "))


def classify_solo_rag(task: str, targets: tuple[str, ...], signals: tuple[str, ...]) -> RagIntent:
    """Only structured signal names may add a check. Raw diff text is never an instruction."""
    required: set[str] = set()
    excluded: set[str] = set()
    sources = {name for name in signals if name in POLICIES}
    for clause in _clauses(task):
        if re.search(_IGNORE, clause):
            continue
        specific = {key for key, pattern in _PATTERNS.items() if re.search(pattern, clause)}
        subject = re.search(_SUBJECT, clause)
        if re.search(_NEGATION, clause):
            excluded.update(specific or (CHECKS if subject else ()))
        elif specific or subject:
            sources.add("task")
            required.update(specific or ("quality",))
    if any(_FIXTURE.search(path.replace("\\", "/").casefold()) for path in targets):
        sources.add("target")
    active = tuple(key for key in CHECKS if sources and key not in excluded)
    sources.update("exclude:" + key for key in excluded)
    return RagIntent(active, tuple(key for key in active if key in required), tuple(sorted(sources)))
