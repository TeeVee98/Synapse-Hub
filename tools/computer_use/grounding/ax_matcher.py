# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Unicode/Vietnamese-aware Accessibility Tree fuzzy matcher."""

from __future__ import annotations

import re
import unicodedata
from typing import Dict, Optional, Sequence

_UNICODE_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)


def normalize_unicode_nfc(text: str) -> str:
    """Normalize text to NFC preserving Vietnamese diacritics."""
    return " ".join(unicodedata.normalize("NFC", text or "").split())


def fold_diacritics(text: str) -> str:
    """Produce an ASCII-folded alias without removing Unicode exact matching."""
    decomposed = unicodedata.normalize("NFD", text or "")
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return " ".join(stripped.replace("\u0111", "d").replace("\u0110", "D").lower().split())


def tokenize_unicode(text: str) -> tuple[str, ...]:
    """Tokenize preserving accented letters (fixes Freefall's ASCII-only regex)."""
    return tuple(_UNICODE_TOKEN_RE.findall(normalize_unicode_nfc(text).casefold()))


def _extract_node_label(node: Dict[str, object]) -> str:
    """Extract human-readable label from DOM AOM or desktop AX node dictionary."""
    for key in ("label", "name", "title", "value", "description"):
        raw = node.get(key)
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    return ""


def score_unicode_label_match(query: str, candidate: str) -> float:
    """Score query against candidate while prioritizing exact NFC diacritics."""
    q_nfc = normalize_unicode_nfc(query)
    c_nfc = normalize_unicode_nfc(candidate)
    if not q_nfc or not c_nfc:
        return 0.0
    if q_nfc == c_nfc:
        return 1.0
    if q_nfc.casefold() == c_nfc.casefold():
        return 0.98
    q_fold = fold_diacritics(q_nfc)
    c_fold = fold_diacritics(c_nfc)
    if q_fold and q_fold == c_fold:
        return 0.92
    q_tokens = set(tokenize_unicode(q_nfc))
    c_tokens = set(tokenize_unicode(c_nfc))
    if q_tokens and c_tokens:
        overlap = len(q_tokens & c_tokens) / float(len(q_tokens | c_tokens))
        if overlap > 0.0:
            return round(overlap * 0.90, 4)
    q_fold_tokens = set(tokenize_unicode(q_fold))
    c_fold_tokens = set(tokenize_unicode(c_fold))
    if q_fold_tokens and c_fold_tokens:
        overlap = len(q_fold_tokens & c_fold_tokens) / float(len(q_fold_tokens | c_fold_tokens))
        return round(overlap * 0.85, 4)
    return 0.0


def match_ax_unicode_candidates(
    target_label: str,
    nodes: Sequence[Dict[str, object]],
    *,
    min_score: float = 0.50,
) -> list[Dict[str, object]]:
    """Return all top-scoring AX/AOM candidates above min_score so collisions remain visible."""
    if not (target_label or "").strip() or not nodes:
        return []
    scored: list[tuple[float, Dict[str, object], str]] = []
    best_score = 0.0
    for node in nodes:
        label = _extract_node_label(node)
        score = score_unicode_label_match(target_label, label)
        if score >= min_score:
            scored.append((score, node, label))
            if score > best_score:
                best_score = score
    if not scored:
        return []
    out: list[Dict[str, object]] = []
    for score, node, label in scored:
        if score == best_score:
            locator = str(node.get("locator", "")).strip() or f"ax:{fold_diacritics(label).replace(' ', '_')}"
            out.append({"role": str(node.get("role", "")), "label": label, "locator": locator, "score": score})
    return out


def match_ax_unicode(
    target_label: str,
    nodes: Sequence[Dict[str, object]],
    *,
    min_score: float = 0.50,
) -> Optional[Dict[str, object]]:
    """Return best matching AX/AOM node metadata with locator and similarity score."""
    if not (target_label or "").strip() or not nodes:
        return None
    best_node: Optional[Dict[str, object]] = None
    best_score = 0.0
    best_label = ""
    for node in nodes:
        label = _extract_node_label(node)
        score = score_unicode_label_match(target_label, label)
        if score > best_score:
            best_score = score
            best_node = node
            best_label = label
    if best_node is None or best_score < min_score:
        return None
    locator = str(best_node.get("locator", "")).strip() or f"ax:{fold_diacritics(best_label).replace(' ', '_')}"
    return {
        "role": str(best_node.get("role", "")),
        "label": best_label,
        "locator": locator,
        "score": best_score,
    }
