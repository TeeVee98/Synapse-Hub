# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Hybrid DOM AOM + Desktop AX + Visual dHash + VLM self-healing bridge (Truth Anchor locked)."""

from __future__ import annotations

from typing import Dict, Mapping, Optional, Tuple

from tools.computer_use.contracts import CuHealProposalDTO
from tools.computer_use.grounding.ax_matcher import match_ax_unicode

DHASH_CACHE_THRESHOLD: float = 0.98
AUTO_APPLY_CONFIDENCE_THRESHOLD: float = 0.90


def dhash_similarity(hash_a: int, hash_b: int, *, bits: int = 64) -> float:
    """Compute normalized Hamming similarity between two integer perceptual hashes."""
    if bits <= 0:
        return 0.0
    mask = (1 << bits) - 1
    diff_bits = ((hash_a & mask) ^ (hash_b & mask)).bit_count()
    return round(1.0 - (diff_bits / float(bits)), 6)


def capture_optional_aom_snapshot(url: str, *, timeout_s: float = 10.0) -> Optional[Dict[str, object]]:
    """Lazily delegate live AOM snapshot capture to tools.heal.auto_heal."""
    from tools.heal.auto_heal import capture_live_aom_snapshot

    raw = capture_live_aom_snapshot(url, timeout=timeout_s)
    return dict(raw) if isinstance(raw, dict) else None


def lookup_visual_som_cache(
    component_name: str,
    image_source: str,
    *,
    db_path: Optional[str] = None,
    threshold: float = DHASH_CACHE_THRESHOLD,
) -> Optional[Dict[str, object]]:
    """Lazily query Synapse Hub's VisualSoMHelper perceptual dHash SQLite cache."""
    from tools.heal.visual_som_helper import VisualSoMHelper

    helper = VisualSoMHelper(db_path=db_path)
    hit = helper.lookup_cached_coordinates(component_name, image_source, threshold=threshold)
    return dict(hit) if isinstance(hit, dict) else None


def propose_visual_ax_heal(
    broken_locator: str,
    target_label: str,
    *,
    aom_nodes: Tuple[Dict[str, object], ...] = (),
    ax_nodes: Tuple[Dict[str, object], ...] = (),
    screenshot_dhash: Optional[int] = None,
    dhash_cache: Optional[Mapping[int, str]] = None,
    vlm_candidate: Optional[Tuple[str, float]] = None,
    diff_touches_assertion: bool = False,
) -> CuHealProposalDTO:
    """Propose a locator-only repair while rejecting any assertion mutation."""
    if diff_touches_assertion:
        return CuHealProposalDTO(
            original_locator=broken_locator,
            proposed_locator=None,
            tier_used="none",
            confidence=0.0,
            cache_hit=False,
            requires_human_review=True,
            error_code="CU_E010_ASSERTION_MUTATION_FORBIDDEN",
        )

    # Tier 1: DOM Accessibility Object Model
    dom_match = match_ax_unicode(target_label, aom_nodes)
    if dom_match is not None:
        raw_score = dom_match["score"]
        score = float(raw_score) if isinstance(raw_score, (int, float)) else 0.0
        return CuHealProposalDTO(
            original_locator=broken_locator,
            proposed_locator=str(dom_match["locator"]),
            tier_used="dom_aom",
            confidence=score,
            cache_hit=False,
            requires_human_review=score < AUTO_APPLY_CONFIDENCE_THRESHOLD,
        )

    # Tier 2: Native Desktop Accessibility Tree
    ax_match = match_ax_unicode(target_label, ax_nodes)
    if ax_match is not None:
        raw_score = ax_match["score"]
        score = float(raw_score) if isinstance(raw_score, (int, float)) else 0.0
        return CuHealProposalDTO(
            original_locator=broken_locator,
            proposed_locator=str(ax_match["locator"]),
            tier_used="desktop_ax",
            confidence=score,
            cache_hit=False,
            requires_human_review=score < AUTO_APPLY_CONFIDENCE_THRESHOLD,
        )

    # Tier 3: Zero-token perceptual dHash cache (>= 0.98)
    if screenshot_dhash is not None and dhash_cache:
        best_locator: Optional[str] = None
        best_sim = -1.0
        for cached_hash, cached_locator in dhash_cache.items():
            sim = dhash_similarity(screenshot_dhash, cached_hash)
            if sim >= DHASH_CACHE_THRESHOLD and sim > best_sim:
                best_sim = sim
                best_locator = cached_locator
        if best_locator is not None:
            return CuHealProposalDTO(
                original_locator=broken_locator,
                proposed_locator=best_locator,
                tier_used="visual_dhash",
                confidence=best_sim,
                cache_hit=True,
                requires_human_review=best_sim < AUTO_APPLY_CONFIDENCE_THRESHOLD,
            )

    # Tier 4: Optional VLM grounding fallback
    if vlm_candidate is not None:
        locator, conf = vlm_candidate
        bounded = max(0.0, min(1.0, float(conf)))
        if locator.strip():
            return CuHealProposalDTO(
                original_locator=broken_locator,
                proposed_locator=locator.strip(),
                tier_used="vlm_grounder",
                confidence=bounded,
                cache_hit=False,
                requires_human_review=bounded < AUTO_APPLY_CONFIDENCE_THRESHOLD,
            )

    return CuHealProposalDTO(
        original_locator=broken_locator,
        proposed_locator=None,
        tier_used="none",
        confidence=0.0,
        cache_hit=False,
        requires_human_review=True,
    )
