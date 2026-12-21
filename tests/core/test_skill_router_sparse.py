# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Check sparse routing against the original full-scan BM25 formula."""

import pytest

from tools.core.bm25_retriever import BM25Index, tokenize_bilingual
from tools.core.skill_router import CalibratedUtteranceRouterIndex


def reference(index, query):
    weights = index._query_sif_weights(tokenize_bilingual(query), 1e-4)
    scores = []
    for doc in index.documents:
        freq = doc.bilingual_term_freqs
        norm = index.k1 * (1 - index.b + index.b * (doc.bilingual_length / index.bilingual_avg_doc_len))
        score = sum(weight * (freq[t] / (freq[t] + norm)) for t, weight in weights.items() if t in freq)
        scores.append((doc.doc_id, round(score, 6)))
    return sorted(scores, key=lambda item: (-item[1], item[0]))


@pytest.mark.parametrize("query", ["openapi api", "test case", "qa test qa", "kiem thu hoi quy", "zqxyz"])
def test_positive_sparse_matches_dense_cli_ranking(query):
    index = CalibratedUtteranceRouterIndex().index
    dense = reference(index, query)
    assert index.score_bounded(query) == dense
    assert index.score_bounded(query, positive_only=True) == [hit for hit in dense if hit[1] > 0]


def test_boundary_empty_rebuild_and_negative_no_overlap():
    index = BM25Index()
    assert index.score_bounded("web", positive_only=True) == []
    index.add_document("b", "web", "playwright")
    index.build()
    index.add_document("a", "web", "playwright")
    index.add_document("c", "api", "schema")
    index.build()
    assert index.score_bounded("  ", positive_only=True) == []
    assert index.score_bounded("absent", positive_only=True) == []
    assert index.score_bounded("web", positive_only=True) == reference(index, "web")[:2]
    assert index.score_bounded("web")[-1] == ("c", 0.0)
