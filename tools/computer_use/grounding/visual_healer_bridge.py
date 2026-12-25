# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Hybrid DOM AOM + Desktop AX + Visual dHash + VLM self-healing bridge (Truth Anchor locked)."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import logging
import os
from pathlib import Path
from typing import Dict, Mapping, Optional, Tuple

_LOGGER = logging.getLogger(__name__)

from tools.computer_use.contracts import CuHealProposalDTO
from tools.computer_use.grounding.ax_matcher import match_ax_unicode

DHASH_CACHE_THRESHOLD: float = 0.98
AUTO_APPLY_CONFIDENCE_THRESHOLD: float = 0.90


@dataclass(frozen=True)
class SafeCrop:
    """Verified masked crop handle carrying zero raw unredacted pixels."""

    frame_id: int
    masked_digest: str
    consent_id: str
    bounds_hash: str
    expires_ns: int
    ephemeral_path: str = ""
    mask_verified: bool = True


def redact_masked_crop_regions(
    pixels: bytes,
    *,
    width: int,
    height: int,
    mask_boxes: Tuple[Tuple[int, int, int, int], ...] = (),
) -> Tuple[bytes, str]:
    """Scrub masked RGBA regions to opaque black before model egress, evidence, log, or disk write."""
    if width <= 0 or height <= 0:
        raise ValueError(f"Crop dimensions must be positive, got ({width}, {height})")
    expected_len = width * height * 4
    if len(pixels) != expected_len:
        raise ValueError(f"RGBA buffer size mismatch: expected {expected_len}, got {len(pixels)}")
    buf = bytearray(pixels)
    for mx, my, mw, mh in mask_boxes:
        x0 = max(0, int(mx))
        y0 = max(0, int(my))
        x1 = min(width, x0 + max(0, int(mw)))
        y1 = min(height, y0 + max(0, int(mh)))
        for py in range(y0, y1):
            row = py * width * 4
            for px in range(x0, x1):
                idx = row + px * 4
                buf[idx : idx + 4] = b"\x00\x00\x00\xff"
    redacted = bytes(buf)
    digest = hashlib.sha256(redacted).hexdigest()
    return redacted, digest


def build_safe_crop(
    *,
    frame_id: int,
    masked_pixels: bytes,
    mask_verified: bool,
    consent_id: str,
    region: Mapping[str, int],
    geometry_hash: str,
    scope_id: str,
    now_ns: int,
    ttl_ns: int = 15_000_000_000,
    ephemeral_dir: Optional[Path] = None,
) -> SafeCrop:
    """Create an expiring SafeCrop handle; optionally persist redacted bytes with mode 0600."""
    if not mask_verified:
        raise ValueError("Unverified mask rejected before crop egress")
    clean_consent = str(consent_id or "").strip()
    if not clean_consent:
        raise ValueError("Explicit consent_id is required for SafeCrop")
    if not masked_pixels:
        raise ValueError("SafeCrop requires non-empty masked_pixels")
    width = int(region.get("width", 0))
    height = int(region.get("height", 0))
    if width <= 0 or height <= 0 or frame_id < 0 or ttl_ns <= 0:
        raise ValueError("Invalid SafeCrop bounds, frame_id, or ttl_ns")
    if not str(geometry_hash or "").strip() or not str(scope_id or "").strip():
        raise ValueError("geometry_hash and scope_id are required")
    masked_digest = hashlib.sha256(masked_pixels).hexdigest()
    bounds_key = f"{scope_id}|{geometry_hash}|{int(region.get('x', 0))},{int(region.get('y', 0))},{width},{height}"
    bounds_hash = hashlib.sha256(bounds_key.encode("utf-8")).hexdigest()[:16]
    eph_path = ""
    if ephemeral_dir is not None:
        ephemeral_dir.mkdir(parents=True, exist_ok=True)
        dest = ephemeral_dir / f"crop_{int(frame_id)}_{bounds_hash}.bin"
        dest.write_bytes(masked_pixels)
        try:
            os.chmod(dest, 0o600)
        except OSError as exc:
            _LOGGER.debug("Could not tighten permissions on ephemeral crop %s: %s", dest.name, exc)
        eph_path = str(dest)
    return SafeCrop(
        frame_id=int(frame_id),
        masked_digest=masked_digest,
        consent_id=clean_consent,
        bounds_hash=bounds_hash,
        expires_ns=int(now_ns) + int(ttl_ns),
        ephemeral_path=eph_path,
        mask_verified=True,
    )


def is_safe_crop_valid(
    crop: Optional[SafeCrop],
    *,
    now_ns: int,
    expected_bounds_hash: str = "",
    active_consent_id: str = "",
) -> bool:
    """Return True iff crop is mask-verified, unexpired, and matches active consent and geometry bounds."""
    if crop is None or not crop.mask_verified or not crop.consent_id:
        return False
    if int(now_ns) >= crop.expires_ns:
        return False
    if active_consent_id and crop.consent_id != active_consent_id:
        return False
    if expected_bounds_hash and crop.bounds_hash != expected_bounds_hash:
        return False
    return True


def expire_safe_crop(crop: SafeCrop) -> bool:
    """Remove any ephemeral redacted file linked to this crop; return True if deleted."""
    if not crop.ephemeral_path:
        return False
    target = Path(crop.ephemeral_path)
    if target.is_file():
        target.unlink()
        return True
    return False


class ScopedProposalCache:
    """Proposal cache scoped strictly by (scope_id, geometry_hash, bounds_hash)."""

    def __init__(self) -> None:
        self._entries: Dict[Tuple[str, str, str], CuHealProposalDTO] = {}

    def store(
        self,
        *,
        scope_id: str,
        geometry_hash: str,
        bounds_hash: str,
        proposal: CuHealProposalDTO,
    ) -> None:
        self._entries[(str(scope_id), str(geometry_hash), str(bounds_hash))] = proposal

    def lookup(
        self,
        *,
        scope_id: str,
        geometry_hash: str,
        bounds_hash: str,
    ) -> Optional[CuHealProposalDTO]:
        return self._entries.get((str(scope_id), str(geometry_hash), str(bounds_hash)))

    def revoke_scope(self, scope_id: str) -> None:
        target = str(scope_id)
        for key in [k for k in self._entries if k[0] == target]:
            self._entries.pop(key, None)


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
