# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Unit tests for M7 Vietnamese-aware AX matcher and visual/AX self-healing bridge."""

from __future__ import annotations

import importlib
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[2]
AX_PATH = REPO_ROOT / "tools" / "computer_use" / "grounding" / "ax_matcher.py"
BRIDGE_PATH = REPO_ROOT / "tools" / "computer_use" / "grounding" / "visual_healer_bridge.py"


def _load_ax() -> ModuleType:
    assert AX_PATH.is_file(), f"Missing module: {AX_PATH}"
    return importlib.import_module("tools.computer_use.grounding.ax_matcher")


def _load_bridge() -> ModuleType:
    assert BRIDGE_PATH.is_file(), f"Missing module: {BRIDGE_PATH}"
    return importlib.import_module("tools.computer_use.grounding.visual_healer_bridge")


def test_visual_healer_positive_unicode_vi_match_and_dom_ax_tiers() -> None:
    """Positive: preserves Vietnamese diacritics and heals via DOM AOM, desktop AX, or dHash."""
    ax = _load_ax()
    bridge = _load_bridge()

    # Exact NFC accented Vietnamese label vs folded ASCII query
    vn_login = "\u0110\u0103ng nh\u1eadp"
    nodes: tuple[dict[str, object], ...] = (
        {"role": "button", "label": vn_login, "locator": "button[data-testid='login']"},
        {"role": "button", "label": "\u0110\u0103ng k\u00fd", "locator": "button[data-testid='signup']"},
    )
    exact_match = ax.match_ax_unicode(vn_login, nodes)
    assert exact_match is not None
    assert exact_match["locator"] == "button[data-testid='login']"
    assert exact_match["score"] == 1.0

    folded_match = ax.match_ax_unicode("dang nhap", nodes)
    assert folded_match is not None
    assert folded_match["locator"] == "button[data-testid='login']"
    assert float(folded_match["score"]) >= 0.90

    # DOM AOM heal wins before AX / VLM
    prop_dom = bridge.propose_visual_ax_heal(
        "#old-login",
        vn_login,
        aom_nodes=nodes,
        ax_nodes=(),
        diff_touches_assertion=False,
    )
    assert prop_dom.tier_used == "dom_aom"
    assert prop_dom.proposed_locator == "button[data-testid='login']"
    assert prop_dom.confidence >= 0.90
    assert prop_dom.cache_hit is False
    assert prop_dom.requires_human_review is False
    assert prop_dom.error_code is None


def test_visual_healer_negative_forbids_assertion_mutation() -> None:
    """Negative: Truth Anchor blocks any heal proposal touching test assertions."""
    bridge = _load_bridge()
    prop = bridge.propose_visual_ax_heal(
        "#old-login",
        "Login",
        aom_nodes=({"role": "button", "label": "Login", "locator": "#new-login"},),
        diff_touches_assertion=True,
    )
    assert prop.proposed_locator is None
    assert prop.tier_used == "none"
    assert prop.confidence == 0.0
    assert prop.cache_hit is False
    assert prop.requires_human_review is True
    assert prop.error_code == "CU_E010_ASSERTION_MUTATION_FORBIDDEN"


def test_visual_healer_boundary_dhash_cache_empty_nodes_and_low_confidence() -> None:
    """Boundary: dHash >= 0.98 returns 0-token cache hit; low confidence flags human review."""
    ax = _load_ax()
    bridge = _load_bridge()

    assert ax.match_ax_unicode("", ()) is None
    assert ax.match_ax_unicode("Submit", ()) is None
    assert bridge.dhash_similarity(0, 0, bits=0) == 0.0

    # Empty nodes with no cache or VLM -> tier none
    miss = bridge.propose_visual_ax_heal("#missing", "Nonexistent", aom_nodes=(), ax_nodes=())
    assert miss.tier_used == "none"
    assert miss.proposed_locator is None
    assert miss.cache_hit is False
    assert miss.requires_human_review is True

    # Screenshot hash without cache dictionary must not hit cache
    no_cache = bridge.propose_visual_ax_heal("#missing", "Save", screenshot_dhash=0x01, dhash_cache=None)
    assert no_cache.tier_used == "none"
    assert no_cache.cache_hit is False

    # Low-similarity hash must not hit cache
    far_miss = bridge.propose_visual_ax_heal(
        "#missing",
        "Save",
        screenshot_dhash=0xFFFFFFFFFFFFFFFF,
        dhash_cache={0x0: "button.unrelated"},
    )
    assert far_miss.tier_used == "none"
    assert far_miss.cache_hit is False

    # dHash cache hit (similarity 1.0 >= 0.98 -> 0-token hit)
    cache = {0x0F0F0F0F0F0F0F0F: "button[data-testid='cached-save']"}
    hit = bridge.propose_visual_ax_heal(
        "#broken-save",
        "Save",
        screenshot_dhash=0x0F0F0F0F0F0F0F0F,
        dhash_cache=cache,
    )
    assert hit.tier_used == "visual_dhash"
    assert hit.cache_hit is True
    assert hit.proposed_locator == "button[data-testid='cached-save']"
    assert hit.confidence >= 0.98
    assert hit.requires_human_review is False

    # Low-confidence VLM fallback forces requires_human_review=True
    low = bridge.propose_visual_ax_heal(
        "#broken-btn",
        "Maybe Pay",
        vlm_candidate=("button.maybe-pay", 0.72),
    )
    assert low.tier_used == "vlm_grounder"
    assert low.proposed_locator == "button.maybe-pay"
    assert low.requires_human_review is True


def test_visual_healer_cli_resilience_desktop_ax_and_similarity() -> None:
    """Resilience & Contract: desktop_ax tier and 64-bit dHash similarity behave accurately."""
    bridge = _load_bridge()
    assert bridge.dhash_similarity(0xFFFF, 0xFFFF) == 1.0
    assert bridge.dhash_similarity(0x0, 0xFFFFFFFFFFFFFFFF) == 0.0

    # 1 bit flipped out of 64 -> 63/64 = 0.984375 >= 0.98
    near_sim = bridge.dhash_similarity(0x0000000000000000, 0x0000000000000001)
    assert near_sim >= 0.98

    ax_prop = bridge.propose_visual_ax_heal(
        "#legacy",
        "X\u00e1c nh\u1eadn",
        aom_nodes=(),
        ax_nodes=({"role": "AXButton", "title": "X\u00e1c nh\u1eadn", "locator": "ax:btn_confirm"},),
    )
    assert ax_prop.tier_used == "desktop_ax"
    assert ax_prop.proposed_locator == "ax:btn_confirm"
    assert ax_prop.cache_hit is False
    assert ax_prop.requires_human_review is False


def test_m21_positive_safe_crop_redaction_scoped_cache_and_driver_roi(tmp_path: Path) -> None:
    """Positive: scrubs password pixels before egress/disk, caches only under matching scope+geometry, expires on cancel."""
    from dataclasses import FrozenInstanceError
    import hashlib
    import pytest
    from tools.computer_use.drivers.native_desktop_driver import NativeDesktopDriver

    bridge = _load_bridge()
    assert hasattr(bridge, "SafeCrop")
    assert hasattr(bridge, "redact_masked_crop_regions")
    assert hasattr(bridge, "build_safe_crop")
    assert hasattr(bridge, "is_safe_crop_valid")
    assert hasattr(bridge, "expire_safe_crop")
    assert hasattr(bridge, "ScopedProposalCache")

    # 4x4 RGBA frame with bright secret pixels at (1,1)-(2,2)
    raw = bytearray([200, 100, 50, 255] * 16)
    redacted, digest = bridge.redact_masked_crop_regions(bytes(raw), width=4, height=4, mask_boxes=((1, 1, 2, 2),))
    assert digest == hashlib.sha256(redacted).hexdigest()
    assert redacted != bytes(raw)
    # Masked pixel (1,1) is opaque black (0,0,0,255); unmasked (0,0) preserved
    px_masked = (1 * 4 + 1) * 4
    assert redacted[px_masked : px_masked + 4] == b"\x00\x00\x00\xff"
    assert redacted[0:4] == bytes([200, 100, 50, 255])

    crop = bridge.build_safe_crop(
        frame_id=7,
        masked_pixels=redacted,
        mask_verified=True,
        consent_id="consent-1",
        region={"x": 0, "y": 0, "width": 4, "height": 4},
        geometry_hash="geom-A",
        scope_id="ws-1",
        now_ns=100,
        ttl_ns=500,
        ephemeral_dir=tmp_path,
    )
    assert isinstance(crop, bridge.SafeCrop)
    assert crop.masked_digest == digest
    assert crop.expires_ns == 600
    assert len(redacted) == len(raw)
    assert bridge.SafeCrop(frame_id=1, masked_digest="d", consent_id="c", bounds_hash="b", expires_ns=10).mask_verified is True
    assert Path(crop.ephemeral_path).read_bytes() == redacted
    assert bridge.is_safe_crop_valid(crop, now_ns=200, expected_bounds_hash=crop.bounds_hash, active_consent_id="consent-1") is True
    with pytest.raises(FrozenInstanceError):
        crop.mask_verified = False  # type: ignore[misc]

    # Proposal cache hits ONLY on identical (scope_id, geometry_hash, bounds_hash)
    cache = bridge.ScopedProposalCache()
    prop = bridge.propose_visual_ax_heal("#old", "Save", ax_nodes=({"role": "button", "label": "Save", "locator": "ax:save"},))
    cache.store(scope_id="ws-1", geometry_hash="geom-A", bounds_hash=crop.bounds_hash, proposal=prop)
    assert cache.lookup(scope_id="ws-1", geometry_hash="geom-A", bounds_hash=crop.bounds_hash) == prop
    assert cache.lookup(scope_id="ws-1", geometry_hash="geom-B", bounds_hash=crop.bounds_hash) is None
    assert cache.lookup(scope_id="ws-2", geometry_hash="geom-A", bounds_hash=crop.bounds_hash) is None

    # Driver capture_visual_roi builds SafeCrop and revokes ephemeral file cleanly
    driver = NativeDesktopDriver(platform="darwin", external_vision_consent=True)
    driver._binding = {"hwnd": 42, "pid": 999, "window_id": 42}
    res = driver.capture_visual_roi(
        region={"x": 0, "y": 0, "width": 4, "height": 4},
        external_vision=True,
        frame_id=9,
        raw_rgba=bytes(raw),
        mask_boxes=((1, 1, 2, 2),),
        mask_verified=True,
        consent_id="consent-drv",
        geometry_hash="geom-drv",
        scope_id="ws-drv",
        now_ns=100,
        ttl_ns=500,
        ephemeral_dir=tmp_path,
    )
    assert res["ok"] is True
    sc = res["safe_crop"]
    assert sc["masked_digest"] == digest
    eph = Path(sc["ephemeral_path"])
    assert eph.is_file()
    assert eph.read_bytes() == redacted
    # Revoke deletes ephemeral file and clears internal list
    assert driver.revoke_visual_crops() == 1
    assert driver.revoke_visual_crops() == 0
    assert not eph.exists()

    # interrupt() also revokes active ephemeral crops
    res2 = driver.capture_visual_roi(
        region={"x": 0, "y": 0, "width": 4, "height": 4},
        raw_rgba=bytes(raw),
        mask_verified=True,
        ephemeral_dir=tmp_path,
    )
    assert res2["ok"] is True
    assert res2["safe_crop"]["frame_id"] == 0
    eph2 = Path(res2["safe_crop"]["ephemeral_path"])
    assert eph2.is_file()
    driver.interrupt()
    assert not eph2.exists()

    # Default driver forbids external vision consent
    default_drv = NativeDesktopDriver(platform="darwin")
    assert default_drv.external_vision_consent is False
    default_drv._binding = {"hwnd": 42, "pid": 999}
    assert default_drv.capture_visual_roi(region={"x": 0, "y": 0, "width": 2, "height": 2}, external_vision=True)["ok"] is False


def test_m21_negative_rejects_unmasked_revoked_expired_and_bad_dimensions(tmp_path: Path) -> None:
    """Negative: rejects unverified masks, missing consent, expired crops, and mismatched buffer size."""
    import pytest
    from tools.computer_use.drivers.native_desktop_driver import NativeDesktopDriver

    bridge = _load_bridge()
    good_px = b"\x01\x02\x03\xff" * 4

    with pytest.raises(ValueError, match="size|dimension"):
        bridge.redact_masked_crop_regions(b"\x00\x00", width=2, height=2)
    with pytest.raises(ValueError, match="width|height|dimension"):
        bridge.redact_masked_crop_regions(good_px, width=0, height=2)

    with pytest.raises(ValueError, match="mask"):
        bridge.build_safe_crop(
            frame_id=1, masked_pixels=good_px, mask_verified=False, consent_id="c1",
            region={"x": 0, "y": 0, "width": 2, "height": 2}, geometry_hash="g1", scope_id="s1", now_ns=10,
        )
    with pytest.raises(ValueError, match="consent"):
        bridge.build_safe_crop(
            frame_id=1, masked_pixels=good_px, mask_verified=True, consent_id="  ",
            region={"x": 0, "y": 0, "width": 2, "height": 2}, geometry_hash="g1", scope_id="s1", now_ns=10,
        )
    for bad_kw in (
        {"region": {"x": 0, "y": 0, "width": 0, "height": 2}},
        {"region": {"x": 0, "y": 0, "width": 2, "height": 0}},
        {"frame_id": -1},
        {"ttl_ns": 0},
        {"geometry_hash": ""},
        {"scope_id": ""},
    ):
        kw: dict[str, object] = dict(
            frame_id=1, masked_pixels=good_px, mask_verified=True, consent_id="c1",
            region={"x": 0, "y": 0, "width": 2, "height": 2}, geometry_hash="g1", scope_id="s1", now_ns=10,
        )
        kw.update(bad_kw)
        with pytest.raises(ValueError):
            bridge.build_safe_crop(**kw)  # type: ignore[arg-type]

    crop = bridge.build_safe_crop(
        frame_id=1, masked_pixels=good_px, mask_verified=True, consent_id="c1",
        region={"x": 0, "y": 0, "width": 2, "height": 2}, geometry_hash="g1", scope_id="s1", now_ns=10, ttl_ns=50,
        ephemeral_dir=tmp_path,
    )
    assert bridge.is_safe_crop_valid(crop, now_ns=60, active_consent_id="c1") is False
    assert bridge.is_safe_crop_valid(crop, now_ns=20, active_consent_id="c-other") is False
    assert bridge.is_safe_crop_valid(crop, now_ns=20, expected_bounds_hash="wrong") is False
    assert bridge.expire_safe_crop(crop) is True
    assert bridge.expire_safe_crop(crop) is False

    # Driver rejects unverified mask when raw pixels are supplied
    driver = NativeDesktopDriver(platform="darwin", external_vision_consent=True)
    driver._binding = {"hwnd": 42, "pid": 999, "window_id": 42}
    bad_roi = driver.capture_visual_roi(
        region={"x": 0, "y": 0, "width": 2, "height": 2},
        external_vision=True,
        raw_rgba=good_px,
        mask_verified=False,
        consent_id="c1",
        geometry_hash="g1",
        scope_id="s1",
        now_ns=10,
    )
    assert bad_roi["ok"] is False
    assert "mask" in str(bad_roi["error"]).lower()


def test_m21_boundary_empty_consent_scope_revocation_and_legacy_roi() -> None:
    """Boundary: None crop invalid, scope revocation clears only target scope, legacy metadata ROI stays compatible."""
    from tools.computer_use.drivers.native_desktop_driver import NativeDesktopDriver

    bridge = _load_bridge()
    assert bridge.is_safe_crop_valid(None, now_ns=0) is False

    cache = bridge.ScopedProposalCache()
    prop = bridge.propose_visual_ax_heal("#x", "OK", ax_nodes=({"role": "button", "label": "OK", "locator": "ax:ok"},))
    cache.store(scope_id="s1", geometry_hash="g1", bounds_hash="b1", proposal=prop)
    cache.store(scope_id="s2", geometry_hash="g1", bounds_hash="b1", proposal=prop)
    cache.revoke_scope("s1")
    assert cache.lookup(scope_id="s1", geometry_hash="g1", bounds_hash="b1") is None
    assert cache.lookup(scope_id="s2", geometry_hash="g1", bounds_hash="b1") == prop

    driver = NativeDesktopDriver(platform="darwin", external_vision_consent=False)
    driver._binding = {"hwnd": 11, "pid": 22}
    legacy = driver.capture_visual_roi(region={"x": 0, "y": 0, "width": 10, "height": 10}, external_vision=False)
    assert legacy["ok"] is True
    assert legacy["roi_count"] == 1


def test_m21_resilience_window_scoped_capture_avoids_unbounded_screencapture(tmp_path: Path) -> None:
    """Resilience: Mac _capture_shot scopes screencapture to bound window ID and refuses unbounded capture when restricted."""
    from tools.computer_use.drivers.native_desktop_driver import NativeDesktopDriver

    seen_cmds: list[list[str]] = []

    def fake_runner(cmd: list[str]) -> tuple[int, str, str]:
        seen_cmds.append(list(cmd))
        dest = Path(cmd[-1])
        dest.write_bytes(b"png")
        return 0, "", ""

    driver = NativeDesktopDriver(platform="darwin", screenshot_dir=tmp_path, runner=fake_runner)
    driver._binding = {"hwnd": 77, "pid": 123, "window_id": 77, "require_window_only": True}
    shot = driver._capture_shot()
    assert shot is not None
    assert "-l" in seen_cmds[0]
    assert "77" in seen_cmds[0]

    # When require_window_only=True without a window_id, refuse unbounded capture
    driver._binding = {"hwnd": 0, "pid": 123, "require_window_only": True}
    assert driver._capture_shot() is None
    assert len(seen_cmds) == 1

    # When _binding is empty, fallback must not pass bogus window ID -l 1
    driver._binding = {}
    assert driver._capture_shot() is not None
    assert "-l" not in seen_cmds[1]
