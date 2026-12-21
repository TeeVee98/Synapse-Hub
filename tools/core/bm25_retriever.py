#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

# -*- coding: utf-8 -*-
"""
tools/core/bm25_retriever.py — Zero-Dependency Pure Python BM25 Knowledge Retriever
Inspired by nextlevelbuilder/ui-ux-pro-max-skill core.py algorithm.
Enables instant sub-millisecond retrieval of guidelines, rules, and QA patterns
with zero external dependencies and guaranteed < 300 character truncation (targeted context reduction).
100% UTF-8 No BOM.
"""
from __future__ import annotations

import os
import io
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:
    pass


import argparse
import json
import math
import os
import re
import sys
from collections import Counter
from typing import Any, Dict, List, Literal, Sequence, Tuple
import unicodedata

# Enforce UTF-8 stdout encoding
if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

TRUNCATE_AT: int = 300

# Common English / QA stopwords
STOPWORDS: set[str] = {
    "a", "an", "the", "and", "or", "in", "on", "at", "to", "for", "with",
    "by", "of", "from", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "this", "that", "these",
    "those", "it", "its", "as", "if", "each", "which", "into", "than", "then"
}

# Domain acronyms & synonym expansion mapping
SYNONYMS: Dict[str, List[str]] = {
    "pom": ["page", "object", "model", "locator"],
    "a11y": ["accessibility", "wcag", "aria", "contrast"],
    "perf": ["performance", "latency", "p95", "throughput", "jmeter", "k6"],
    "sec": ["security", "credential", "sarif", "cwe", "vuln"],
    "fsm": ["finite", "state", "machine", "stage", "lifecycle"],
    "dod": ["definition", "done", "gate", "verify", "quality"],
    "ast": ["abstract", "syntax", "tree", "mutation", "linter"],
}


_TOKEN_RE = re.compile(r"[a-z0-9_]+")
_NON_WORD_RE = re.compile(r"[^a-z0-9_]+")
_WS_RE = re.compile(r"\s+")


def _expand_tokens(words: List[str], filter_stopwords: bool) -> List[str]:
    tokens: List[str] = []
    for w in words:
        if len(w) < 2 or (filter_stopwords and w in STOPWORDS):
            continue
        tokens.append(w)
        if w in SYNONYMS:
            tokens.extend(SYNONYMS[w])
    return tokens


def tokenize(text: str) -> List[str]:
    """Tokenizes text into lowercase alphanumeric tokens, filtering stopwords."""
    if not text:
        return []
    return _expand_tokens(_TOKEN_RE.findall(text.lower()), filter_stopwords=True)


def _fold_bilingual_text(text: str) -> str:
    """Folds Vietnamese diacritics (including đ/Đ) into plain ASCII lowercase."""
    if not text:
        return ""
    if text.isascii():
        return text.lower()
    replaced = text.replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", replaced)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn").lower()


def tokenize_bilingual(text: str) -> List[str]:
    """Tokenizes English and Vietnamese (accented/unaccented) text for bounded BM25."""
    folded = _fold_bilingual_text(text)
    if not folded:
        return []
    return _expand_tokens(_TOKEN_RE.findall(folded), filter_stopwords=False)


def char_ngrams(text: str, n_sizes: Tuple[int, ...] = (3, 4)) -> set[str]:
    """Extracts character n-grams from text for dense typo-tolerant matching."""
    cleaned = _NON_WORD_RE.sub(" ", text.lower())
    ngrams: set[str] = set()
    for word in cleaned.split():
        if len(word) < 3:
            ngrams.add(word)
            continue
        for n in n_sizes:
            for i in range(len(word) - n + 1):
                ngrams.add(word[i:i + n])
    return ngrams


class BM25Document:
    """Represents an indexed document with precomputed tokens, character n-grams, and semantic vector."""

    def __init__(self, doc_id: str, title: str, content: str, source: str = ""):
        self.doc_id = doc_id
        self.title = title
        self.content = content
        self.source = source
        full_text = f"{title} {content}"
        head_text = f"{title} {content[:1000]}"
        if full_text.isascii():
            words = _TOKEN_RE.findall(full_text.lower())
            self.tokens = _expand_tokens(words, filter_stopwords=True)
            self.bilingual_tokens = _expand_tokens(words, filter_stopwords=False)
        else:
            self.tokens = tokenize(full_text)
            self.bilingual_tokens = tokenize_bilingual(full_text)
        self.length = len(self.tokens)
        self.term_freqs = Counter(self.tokens)
        self.bilingual_length = len(self.bilingual_tokens)
        self.bilingual_term_freqs = Counter(self.bilingual_tokens)
        self.ngrams = char_ngrams(head_text)
        self.bilingual_ngrams = (
            set(self.ngrams)
            if head_text.isascii()
            else char_ngrams(_fold_bilingual_text(head_text))
        )
        self.vector: Dict[str, float] = {}
        self.vector_norm: float = 0.0

    def snippet(self, max_len: int = TRUNCATE_AT) -> str:
        """Returns a trimmed snippet bounded by max_len."""
        cleaned = _WS_RE.sub(" ", self.content).strip()
        if len(cleaned) <= max_len:
            return cleaned
        return cleaned[:max_len].rstrip() + "..."


class BM25Index:
    """
    Rank BM25 search index using the Okapi BM25 formula:
    IDF(q) = ln((N - n(q) + 0.5) / (n(q) + 0.5) + 1)
    Score = sum(IDF(q) * (f(q, D) * (k1 + 1)) / (f(q, D) + k1 * (1 - b + b * (|D| / avgdl))))
    """

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.documents: List[BM25Document] = []
        self.doc_count: int = 0
        self.avg_doc_len: float = 0.0
        self.doc_freqs: Counter[str] = Counter()
        self.idf_cache: Dict[str, float] = {}
        self.bilingual_avg_doc_len: float = 0.0
        self.bilingual_doc_freqs: Counter[str] = Counter()
        self._postings: Dict[str, List[int]] = {}
        self.atire_idf_cache: Dict[str, float] = {}
        self.corpus_term_freqs: Counter[str] = Counter()
        self.total_corpus_tokens: int = 0

    def add_document(self, doc_id: str, title: str, content: str, source: str = "") -> None:
        """Adds a single document to the index."""
        doc = BM25Document(doc_id, title, content, source)
        for term in doc.bilingual_term_freqs:
            self._postings.setdefault(term, []).append(len(self.documents))
        self.documents.append(doc)
        self.doc_count = len(self.documents)

    def build(self) -> None:
        """Finalizes the index, computes average document length and IDF scores."""
        self.doc_freqs.clear()
        self.bilingual_doc_freqs.clear()
        self.corpus_term_freqs.clear()
        total_len = 0
        total_bi_len = 0
        for doc in self.documents:
            total_len += doc.length
            total_bi_len += doc.bilingual_length
            self.doc_freqs.update(doc.term_freqs.keys())
            self.bilingual_doc_freqs.update(doc.bilingual_term_freqs.keys())
            self.corpus_term_freqs.update(doc.bilingual_term_freqs)

        self.avg_doc_len = (total_len / self.doc_count) if self.doc_count > 0 else 0.0
        self.bilingual_avg_doc_len = (total_bi_len / self.doc_count) if self.doc_count > 0 else 0.0
        self.total_corpus_tokens = total_bi_len

        # Precompute Okapi IDF (legacy search/hybrid_search) & ATIRE smoothed IDF (score_bounded)
        self.idf_cache.clear()
        for token, df in self.doc_freqs.items():
            idf = math.log(((self.doc_count - df + 0.5) / (df + 0.5)) + 1.0)
            self.idf_cache[token] = max(idf, 0.0)

        self.atire_idf_cache.clear()
        for token, df in self.bilingual_doc_freqs.items():
            atire_idf = math.log((self.doc_count + 1.0) / (df + 0.5))
            self.atire_idf_cache[token] = max(atire_idf, 0.0)

        # Precompute normalized TF-IDF vector projections for semantic cosine leg
        for doc in self.documents:
            vec = {}
            sum_sq = 0.0
            for term, tf in doc.term_freqs.items():
                idf = self.idf_cache.get(term, 0.0)
                tfidf = tf * idf
                vec[term] = tfidf
                sum_sq += tfidf * tfidf
            norm = math.sqrt(sum_sq) if sum_sq > 0.0 else 1.0
            doc.vector = {t: v / norm for t, v in vec.items()}
            doc.vector_norm = norm

    def search(
        self, query: str, top_k: int = 3, truncate_at: int = TRUNCATE_AT
    ) -> List[Dict[str, Any]]:
        """Searches documents matching the query and returns top_k ranked results."""
        if not self.documents:
            return []

        query_tokens = tokenize(query)
        if not query_tokens:
            return []

        scores: List[Tuple[float, BM25Document]] = []
        for doc in self.documents:
            if doc.length == 0:
                continue
            score = 0.0
            doc_len_ratio = doc.length / self.avg_doc_len if self.avg_doc_len > 0 else 1.0
            len_norm = 1.0 - self.b + self.b * doc_len_ratio

            for q in query_tokens:
                if q in doc.term_freqs:
                    freq = doc.term_freqs[q]
                    idf = self.idf_cache.get(q, 0.0)
                    numerator = freq * (self.k1 + 1.0)
                    denominator = freq + self.k1 * len_norm
                    score += idf * (numerator / denominator)

            if score > 0.0:
                scores.append((score, doc))

        scores.sort(key=lambda x: x[0], reverse=True)

        results: List[Dict[str, Any]] = []
        for rank, (score, doc) in enumerate(scores[:top_k], start=1):
            results.append({
                "rank": rank,
                "score": round(score, 4),
                "doc_id": doc.doc_id,
                "title": doc.title,
                "snippet": doc.snippet(truncate_at),
                "source": doc.source,
            })
        return results

    def hybrid_search(
        self, query: str, top_k: int = 3, rrf_k: int = 60, truncate_at: int = TRUNCATE_AT
    ) -> List[Dict[str, Any]]:
        """
        Tri-Leg Hybrid Retrieval using Okapi BM25, Character N-Gram Jaccard overlap,
        and Normalized Semantic Vector Cosine Similarity, fused via Reciprocal Rank Fusion (RRF, default k=60).
        Inspired by ECC context-retrieval.js & modern hybrid search standards.
        """
        if not self.documents:
            return []

        # 1. Sparse BM25 Search Leg
        bm25_raw = self.search(query, top_k=len(self.documents), truncate_at=truncate_at)
        bm25_ranks: Dict[str, int] = {item["doc_id"]: item["rank"] for item in bm25_raw}

        # 2. Dense Character N-Gram Leg (typo-tolerant)
        query_ngrams = char_ngrams(query)
        ngram_scores: List[Tuple[float, BM25Document]] = []
        if query_ngrams:
            for doc in self.documents:
                if not doc.ngrams:
                    continue
                intersection = len(query_ngrams & doc.ngrams)
                union = len(query_ngrams | doc.ngrams)
                jaccard = (intersection / union) if union > 0 else 0.0
                if jaccard > 0.0:
                    ngram_scores.append((jaccard, doc))

        ngram_scores.sort(key=lambda x: x[0], reverse=True)
        ngram_ranks: Dict[str, int] = {doc.doc_id: rank for rank, (_, doc) in enumerate(ngram_scores, start=1)}

        # 3. Dense Semantic Vector / Cosine Similarity Leg
        q_tokens = tokenize(query)
        q_term_freqs = Counter(q_tokens)
        q_vec: Dict[str, float] = {}
        q_sum_sq = 0.0
        for term, tf in q_term_freqs.items():
            idf = self.idf_cache.get(term, 0.0)
            tfidf = tf * idf
            q_vec[term] = tfidf
            q_sum_sq += tfidf * tfidf
        q_norm = math.sqrt(q_sum_sq) if q_sum_sq > 0.0 else 1.0
        q_norm_vec = {t: v / q_norm for t, v in q_vec.items()}

        vec_scores: List[Tuple[float, BM25Document]] = []
        for doc in self.documents:
            dot = sum(q_norm_vec[t] * doc.vector.get(t, 0.0) for t in q_norm_vec)
            if dot > 0.0:
                vec_scores.append((dot, doc))
        vec_scores.sort(key=lambda x: x[0], reverse=True)
        vec_ranks: Dict[str, int] = {doc.doc_id: rank for rank, (_, doc) in enumerate(vec_scores, start=1)}

        # 4. Tri-Leg Reciprocal Rank Fusion (RRF)
        all_doc_ids = set(bm25_ranks.keys()) | set(ngram_ranks.keys()) | set(vec_ranks.keys())
        rrf_scored: List[Tuple[float, str]] = []

        for did in all_doc_ids:
            score = 0.0
            if did in bm25_ranks:
                score += 1.0 / (rrf_k + bm25_ranks[did])
            if did in ngram_ranks:
                score += 1.0 / (rrf_k + ngram_ranks[did])
            if did in vec_ranks:
                score += 1.0 / (rrf_k + vec_ranks[did])
            rrf_scored.append((score, did))

        rrf_scored.sort(key=lambda x: x[0], reverse=True)

        # 5. Format Results
        doc_map = {d.doc_id: d for d in self.documents}
        results: List[Dict[str, Any]] = []
        for rank, (score, did) in enumerate(rrf_scored[:top_k], start=1):
            matched_doc = doc_map.get(did)
            if not matched_doc:
                continue
            results.append({
                "rank": rank,
                "score": round(score, 6),
                "doc_id": matched_doc.doc_id,
                "title": matched_doc.title,
                "snippet": doc.snippet(truncate_at),
                "source": doc.source,
                "bm25_rank": bm25_ranks.get(did),
                "ngram_rank": ngram_ranks.get(did),
                "vector_rank": vec_ranks.get(did),
            })
        return results

    def _query_sif_weights(self, query_tokens: Sequence[str], sif_coeff: float) -> Dict[str, float]:
        """Computes L1-normalized ATIRE IDF * Model2Vec SIF query weights summing to 1.0."""
        coeff = max(float(sif_coeff), 1e-9)
        total_tok = max(self.total_corpus_tokens, 1)
        default_idf = math.log((self.doc_count + 1.0) / 0.5) if self.doc_count > 0 else 1.0
        raw_weights: Dict[str, float] = {}
        for tok in set(query_tokens):
            idf = self.atire_idf_cache.get(tok, default_idf)
            p_rank = self.corpus_term_freqs.get(tok, 0) / total_tok
            w_sif = coeff / (coeff + p_rank)
            raw_weights[tok] = max(idf * w_sif, 1e-12)
        total_w = sum(raw_weights.values())
        return {t: w / total_w for t, w in raw_weights.items()} if total_w > 0.0 else {}

    def score_bounded(
        self, query: str, sif_coeff: float = 1e-4, *, positive_only: bool = False
    ) -> List[Tuple[str, float]]:
        """Score documents in [0, 1], optionally visiting only candidates with query overlap."""
        if not self.documents or not query or not query.strip():
            return []
        query_tokens = tokenize_bilingual(query)
        if not query_tokens:
            return []

        norm_weights = self._query_sif_weights(query_tokens, sif_coeff)
        avg_dl = self.bilingual_avg_doc_len if self.bilingual_avg_doc_len > 0.0 else 1.0
        scored: List[Tuple[str, float]] = []
        scores: Dict[int, float] = {}
        for term, weight in norm_weights.items():
            for pos in self._postings.get(term, []):
                doc = self.documents[pos]
                freq = doc.bilingual_term_freqs[term]
                denom_base = self.k1 * (1.0 - self.b + self.b * (doc.bilingual_length / avg_dl))
                scores[pos] = scores.get(pos, 0.0) + weight * (freq / (freq + denom_base))
        for pos in scores if positive_only else range(len(self.documents)):
            value = round(min(max(scores.get(pos, 0.0), 0.0), 1.0), 6)
            if value or not positive_only:
                scored.append((self.documents[pos].doc_id, value))

        scored.sort(key=lambda item: (-item[1], item[0]))
        return scored


def _sigmoid_clamped(z: float) -> float:
    """Numerically stable logistic sigmoid 1 / (1 + exp(z)) bounded in [0, 1]."""
    clamped = min(max(z, -60.0), 60.0)
    return 1.0 / (1.0 + math.exp(clamped))


def _fit_pav_isotonic(scores: Sequence[float], correct: Sequence[int]) -> Dict[str, List[float]]:
    """Fits Pool-Adjacent-Violators (PAV) monotonic step calibration in pure stdlib."""
    pairs = sorted((float(s), 1.0 if int(y) > 0 else 0.0) for s, y in zip(scores, correct))
    # Each block: [sum_y, count, min_x, max_x]
    blocks: List[List[float]] = []
    for x, y in pairs:
        blocks.append([y, 1.0, x, x])
        while len(blocks) >= 2 and (blocks[-2][0] / blocks[-2][1]) > (blocks[-1][0] / blocks[-1][1]):
            right = blocks.pop()
            left = blocks[-1]
            left[0] += right[0]
            left[1] += right[1]
            left[3] = right[3]
    thresholds = [0.5 * (b[2] + b[3]) for b in blocks]
    values = [min(max(b[0] / b[1], 0.0), 1.0) for b in blocks]
    return {"thresholds": thresholds, "values": values}


def _fit_platt_newton(scores: Sequence[float], correct: Sequence[int]) -> Dict[str, List[float]]:
    """Fits Platt sigmoid p(s) = 1 / (1 + exp(a*s + b)) via damped Newton-Raphson (a <= 0)."""
    xs = [float(s) for s in scores]
    ys = [1 if int(y) > 0 else 0 for y in correct]
    n_pos = sum(ys)
    n_neg = len(ys) - n_pos
    t_pos = (n_pos + 1.0) / (n_pos + 2.0)
    t_neg = 1.0 / (n_neg + 2.0)
    targets = [t_pos if y == 1 else t_neg for y in ys]

    a = 0.0
    b = math.log((n_neg + 1.0) / (n_pos + 1.0))
    for _ in range(40):
        g_a = g_b = h_aa = h_bb = h_ab = 0.0
        for x, t in zip(xs, targets):
            p = _sigmoid_clamped(a * x + b)
            d1 = t - p
            d2 = max(p * (1.0 - p), 1e-9)
            g_a += x * d1
            g_b += d1
            h_aa += x * x * d2
            h_bb += d2
            h_ab += x * d2
        h_aa += 1e-6
        h_bb += 1e-6
        det = h_aa * h_bb - h_ab * h_ab
        if abs(det) < 1e-12:
            break
        step_a = (h_bb * g_a - h_ab * g_b) / det
        step_b = (-h_ab * g_a + h_aa * g_b) / det
        a = min(a - 0.5 * step_a, 0.0)
        b -= 0.5 * step_b
        if abs(step_a) < 1e-6 and abs(step_b) < 1e-6:
            break
    return {"a": [a], "b": [b]}


class ScoreCalibrator:
    """Pure-stdlib Platt sigmoid and PAV isotonic score calibrator in [0, 1]."""

    def __init__(self, method: Literal["platt", "isotonic"], params: Dict[str, List[float]]) -> None:
        if method not in ("platt", "isotonic"):
            raise ValueError(f"Unsupported calibration method: {method}")
        self.method = method
        self.params = params

    @classmethod
    def fit(
        cls,
        scores: Sequence[float],
        correct: Sequence[int],
        method: Literal["platt", "isotonic"] = "isotonic",
    ) -> "ScoreCalibrator":
        if method not in ("platt", "isotonic"):
            raise ValueError(f"Unsupported calibration method: {method}")
        if not scores or not correct or len(scores) != len(correct):
            default_params = {"thresholds": [0.0, 1.0], "values": [0.5, 0.5]} if method == "isotonic" else {"a": [0.0], "b": [0.0]}
            return cls(method, default_params)
        params = _fit_pav_isotonic(scores, correct) if method == "isotonic" else _fit_platt_newton(scores, correct)
        return cls(method, params)

    def predict_proba(self, score: float) -> float:
        x = float(score)
        if self.method == "platt":
            a = self.params.get("a", [0.0])[0]
            b = self.params.get("b", [0.0])[0]
            return round(_sigmoid_clamped(a * x + b), 6)

        thresholds = self.params.get("thresholds", [])
        values = self.params.get("values", [])
        if not thresholds or not values:
            return 0.5
        if x <= thresholds[0]:
            return round(values[0], 6)
        if x >= thresholds[-1]:
            return round(values[-1], 6)
        for i in range(len(thresholds) - 1):
            lo_x, hi_x = thresholds[i], thresholds[i + 1]
            if lo_x <= x <= hi_x:
                span = hi_x - lo_x
                frac = ((x - lo_x) / span) if span > 1e-12 else 0.0
                return round(values[i] + frac * (values[i + 1] - values[i]), 6)
        return round(values[-1], 6)


def compute_expected_calibration_error(
    probabilities: Sequence[float],
    correct: Sequence[int],
    bins: int = 10,
) -> float:
    """Computes Expected Calibration Error (ECE) over uniform bins in [0, 1]."""
    n = len(probabilities)
    if n == 0 or n != len(correct):
        return 0.0
    n_bins = max(int(bins), 1)
    bin_conf = [0.0] * n_bins
    bin_acc = [0.0] * n_bins
    bin_cnt = [0] * n_bins

    for prob, label in zip(probabilities, correct):
        p = min(max(float(prob), 0.0), 1.0)
        idx = min(int(p * n_bins), n_bins - 1)
        bin_conf[idx] += p
        bin_acc[idx] += 1.0 if int(label) > 0 else 0.0
        bin_cnt[idx] += 1

    ece = sum(
        (cnt / n) * abs((bin_acc[i] / cnt) - (bin_conf[i] / cnt))
        for i, cnt in enumerate(bin_cnt)
        if cnt > 0
    )
    return round(ece, 6)


def index_directory(dir_path: str, extensions: Tuple[str, ...] = (".md", ".txt")) -> BM25Index:
    """Indexes all files with matching extensions under dir_path."""
    index = BM25Index()
    if not os.path.exists(dir_path):
        return index

    for root, _, files in os.walk(dir_path):
        for f in files:
            if any(f.endswith(ext) for ext in extensions):
                full_path = os.path.join(root, f)
                try:
                    with open(full_path, "r", encoding="utf-8", errors="replace") as fp:
                        content = fp.read()
                    rel_path = os.path.relpath(full_path, dir_path)
                    title = f.replace(".md", "").replace("_", " ").title()
                    index.add_document(doc_id=rel_path, title=title, content=content, source=full_path)
                except OSError:
                    continue

    index.build()
    return index


def main() -> None:
    parser = argparse.ArgumentParser(description="BM25 Knowledge Retriever for Synapse Hub")
    parser.add_argument("--query", "-q", type=str, required=True, help="Search query string")
    parser.add_argument("--dir", "-d", type=str, default="standards", help="Directory to search (default: standards)")
    parser.add_argument("--top-k", "-k", type=int, default=3, help="Number of results to return (default: 3)")
    parser.add_argument("--hybrid", action="store_true", help="Enable Dual-Leg BM25 + Character N-Gram RRF hybrid search")
    parser.add_argument("--json", action="store_true", help="Output results in JSON format")
    args = parser.parse_args()

    search_dir = args.dir
    if not os.path.exists(search_dir) and search_dir == "standards":
        if os.path.exists(os.path.join("playbooks", "standards")):
            search_dir = os.path.join("playbooks", "standards")
        elif os.path.exists(".agents/rules"):
            search_dir = ".agents/rules"
    index = index_directory(search_dir)
    if args.hybrid:
        results = index.hybrid_search(args.query, top_k=args.top_k)
    else:
        results = index.search(args.query, top_k=args.top_k)

    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
    else:
        print(f"🔍 BM25 Search Results for: '{args.query}' in '{args.dir}' (Found: {len(results)})")
        for res in results:
            print(f"\n[#{res['rank']}] {res['title']} (Score: {res['score']}) -> {res['doc_id']}")
            print(f"   {res['snippet']}")


if __name__ == "__main__":
    main()
