#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/heal/test_live_visual_healer.py — Unit Tests for Live Visual Self-Healing
-------------------------------------------------------------------------
Verifies:
1. LiveVisualHealer transparently passes successful primary locator actions.
2. Intercepts broken locator failures and falls back to Layer 3.5 SoM coordinates.
3. Successfully dispatches physical mouse clicks and updates visual healing ledger.
"""

import os
import sys
import json
import unittest
from unittest.mock import MagicMock, patch

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)
TOOLS_DIR = os.path.join(REPO_ROOT, "tools")
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

from tools.heal.live_visual_healer import LiveVisualHealer, record_healing_event


class TestLiveVisualHealer(unittest.TestCase):
    """Test suite for Playwright Live Visual Healer."""

    def setUp(self):
        self.healer = LiveVisualHealer(debug_shots=False)

    def test_primary_locator_success(self):
        """When primary locator succeeds, no visual fallback is needed."""
        mock_page = MagicMock()
        mock_locator = MagicMock()
        mock_page.locator.return_value = mock_locator

        success = self.healer.heal_and_click_sync(mock_page, "button#active-btn", timeout_ms=500)
        self.assertTrue(success)
        mock_locator.click.assert_called_once_with(timeout=500)
        mock_page.screenshot.assert_not_called()
        mock_page.mouse.click.assert_not_called()

    @patch("tools.heuristic_locator_matcher.HeuristicLocatorMatcher.match")
    def test_visual_fallback_intercepts_failure(self, mock_match):
        """When primary locator throws TimeoutError, SoM fallback clicks center coordinates."""
        mock_page = MagicMock()
        mock_locator = MagicMock()
        mock_locator.click.side_effect = TimeoutError("Locator timeout")
        mock_page.locator.return_value = mock_locator

        # Mock HeuristicLocatorMatcher returning Layer 3.5 visual match
        mock_match.return_value = {
            "matched": True,
            "layer": 3.5,
            "strategy": "VISUAL_SOM_GROUNDING",
            "coordinates": {"x": 300, "y": 500},
            "confidence": 0.94,
        }

        # Test the direct fallback logic
        healer = LiveVisualHealer(debug_shots=False)
        with patch.object(healer.som_helper, "detect_canvas_interactive_regions", return_value=[{"x": 200, "y": 400}]):
            res = healer.heal_and_click_sync(mock_page, "button#broken-cta", timeout_ms=100)

        self.assertTrue(res)
        mock_page.screenshot.assert_called_once()
        mock_page.mouse.click.assert_called_once_with(300, 500)

    @patch("tools.heuristic_locator_matcher.HeuristicLocatorMatcher.match")
    def test_visual_fallback_dpi_normalization(self, mock_match):
        """When devicePixelRatio is 2.0 (Retina display), image coordinates are scaled down by 2x."""
        mock_page = MagicMock()
        mock_locator = MagicMock()
        mock_locator.click.side_effect = TimeoutError("Locator timeout")
        mock_page.locator.return_value = mock_locator
        # Simulate Retina 2x DPI
        mock_page.evaluate.return_value = 2.0

        mock_match.return_value = {
            "matched": True,
            "layer": 3.5,
            "strategy": "VISUAL_SOM_GROUNDING",
            "coordinates": {"x": 600, "y": 800},
            "confidence": 0.95,
        }

        healer = LiveVisualHealer(debug_shots=False)
        with patch.object(healer.som_helper, "detect_canvas_interactive_regions", return_value=[{"x": 600, "y": 800}]):
            res = healer.heal_and_click_sync(mock_page, "button#retina-cta", timeout_ms=100)

        self.assertTrue(res)
        # Should click normalized CSS pixels: (600 / 2, 800 / 2) -> (300, 400)
        mock_page.mouse.click.assert_called_once_with(300, 400)

    def test_record_healing_event(self):
        """Verify healing telemetry records valid JSON entry inside an isolated temp reports dir."""
        import tempfile
        import shutil
        tmp_dir = tempfile.mkdtemp()
        try:
            with patch("tools.heal.live_visual_healer.REPORTS_DIR", tmp_dir):
                record_healing_event(
                    broken_locator="button#submit-order",
                    action="click",
                    coordinates={"x": 250, "y": 450},
                    strategy="VISUAL_SOM_GROUNDING",
                    confidence=0.92,
                )
            ledger_path = os.path.join(tmp_dir, "visual_healing_ledger.json")
            self.assertTrue(os.path.exists(ledger_path))
            with open(ledger_path, "r", encoding="utf-8") as f:
                ledger = json.load(f)
            self.assertEqual(len(ledger), 1)
            latest = ledger[-1]
            self.assertEqual(latest["broken_locator"], "button#submit-order")
            self.assertEqual(latest["coordinates"], {"x": 250, "y": 450})
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()


def test_positive_sdk_and_legacy_imports_share_visual_engine():
    import synapse
    from tools import live_visual_healer
    from tools.heal import heuristic_locator_matcher

    assert live_visual_healer is heuristic_locator_matcher
    assert synapse.LiveVisualHealer is LiveVisualHealer is heuristic_locator_matcher.LiveVisualHealer
    assert record_healing_event is heuristic_locator_matcher.record_healing_event


def test_async_click_normalizes_and_logs_only_after_dispatch(tmp_path):
    import asyncio
    from unittest.mock import AsyncMock

    healer = LiveVisualHealer()
    page = MagicMock()
    page.locator.return_value.click = AsyncMock(side_effect=TimeoutError("missing"))
    page.screenshot = AsyncMock()
    page.evaluate = AsyncMock(return_value=2)
    page.mouse.click = AsyncMock()
    match = {"matched": True, "coordinates": {"x": 60, "y": 20}}
    with patch("tools.heal.live_visual_healer.REPORTS_DIR", str(tmp_path)), \
         patch.object(healer.som_helper, "detect_canvas_interactive_regions", return_value=[]), \
         patch("tools.heuristic_locator_matcher.HeuristicLocatorMatcher.match", return_value=match):
        assert asyncio.run(healer.heal_and_click_async(page, "Save", 42))
    page.locator.return_value.click.assert_awaited_once_with(timeout=42)
    page.mouse.click.assert_awaited_once_with(30, 10)
    assert not os.path.exists(page.screenshot.await_args.kwargs["path"])
    events = json.loads((tmp_path / "visual_healing_ledger.json").read_text(encoding="utf-8"))
    assert len(events) == 1
    assert events[0]["coordinates"] == {"x": 30, "y": 10}
    assert events[0]["screenshot_saved"] is False


def test_negative_incomplete_visual_match_preserves_original_error(tmp_path):
    import pytest

    healer = LiveVisualHealer()
    page = MagicMock()
    failure = TimeoutError("missing")
    page.locator.return_value.click.side_effect = failure
    with patch("tools.heal.live_visual_healer.REPORTS_DIR", str(tmp_path)), \
         patch.object(healer.som_helper, "detect_canvas_interactive_regions", return_value=[]), \
         patch("tools.heuristic_locator_matcher.HeuristicLocatorMatcher.match") as match:
        invalid = (None, True, "2", float("nan"), float("inf"))
        for result in (None, {}, {"matched": True, "coordinates": {"x": 1}},
                       *({"matched": True, "coordinates": {"x": x, "y": 1}} for x in invalid)):
            match.return_value = result
            with pytest.raises(TimeoutError) as error:
                healer.heal_and_click_sync(page, "Save")
            assert error.value is failure
            assert not os.path.exists(page.screenshot.call_args.kwargs["path"])
    page.mouse.click.assert_not_called()
    assert not list(tmp_path.iterdir())


def test_debug_shot_retained_with_missing_pixel_ratio(tmp_path):
    import tempfile

    healer = LiveVisualHealer(debug_shots=True)
    page = MagicMock()
    page.locator.return_value.click.side_effect = TimeoutError("missing")
    page.evaluate.side_effect = RuntimeError("unavailable")
    match = {"matched": True, "strategy": "CANVAS", "confidence": 0.97, "coordinates": {"x": 20.0, "y": 0}}
    with patch("tools.heal.live_visual_healer.REPORTS_DIR", str(tmp_path)), \
         patch.object(tempfile, "tempdir", str(tmp_path)), \
         patch.object(healer.som_helper, "detect_canvas_interactive_regions", return_value=[]), \
         patch("tools.heuristic_locator_matcher.HeuristicLocatorMatcher.match", return_value=match):
        assert healer.heal_and_click_sync(page, "Submit")
    page.mouse.click.assert_called_once_with(20, 0)
    assert os.path.isfile(page.screenshot.call_args.kwargs["path"])
    event, = json.loads((tmp_path / "visual_healing_ledger.json").read_text(encoding="utf-8"))
    assert event["screenshot_saved"] is True
    assert event["strategy"] == "CANVAS" and event["confidence"] == 0.97


def test_async_dispatch_error_cleans_up_without_logging_success(tmp_path):
    import asyncio
    import pytest
    from unittest.mock import AsyncMock

    healer = LiveVisualHealer()
    page = MagicMock()
    page.locator.return_value.click = AsyncMock(side_effect=TimeoutError("missing"))
    page.screenshot = AsyncMock()
    page.evaluate = AsyncMock(return_value=0)
    page.mouse.click = AsyncMock(side_effect=RuntimeError("page closed"))
    match = {"matched": True, "coordinates": {"x": 0, "y": 20}}
    with patch("tools.heal.live_visual_healer.REPORTS_DIR", str(tmp_path)), \
         patch.object(healer.som_helper, "detect_canvas_interactive_regions", return_value=[]), \
         patch("tools.heuristic_locator_matcher.HeuristicLocatorMatcher.match", return_value=match), \
         pytest.raises(RuntimeError, match="page closed"):
        asyncio.run(healer.heal_and_click_async(page, "Submit"))
    page.mouse.click.assert_awaited_once_with(0, 20)
    assert not os.path.exists(page.screenshot.await_args.kwargs["path"])
    assert not list(tmp_path.iterdir())


def test_ledger_retains_history_and_does_not_clobber_invalid_data(tmp_path, caplog):
    tmp_path = tmp_path / "nested" / "reports"
    ledger = tmp_path / "visual_healing_ledger.json"
    with patch("tools.heal.live_visual_healer.REPORTS_DIR", str(tmp_path)):
        for name in ("Save", "Submit"):
            record_healing_event(name, "click", {"x": 20, "y": 0}, "CANVAS", 0.97)
        events = json.loads(ledger.read_text(encoding="utf-8"))
        assert [e["broken_locator"] for e in events] == ["Save", "Submit"]
        for invalid in ("{", "null"):
            ledger.write_text(invalid, encoding="utf-8")
            record_healing_event("Save", "click", {"x": 20, "y": 0}, "CANVAS", 0.97)
            assert ledger.read_text(encoding="utf-8") == invalid
            assert "Could not update visual healing ledger" in caplog.text
            caplog.clear()


def test_cleanup_missing_and_locked_screenshot(tmp_path, caplog):
    from pathlib import Path
    import tempfile

    healer = LiveVisualHealer()
    with patch.object(tempfile, "tempdir", str(tmp_path)):
        with healer._screenshot_path() as name:
            Path(name).unlink()
        assert not caplog.records
        with patch.object(Path, "unlink", side_effect=PermissionError("locked")):
            with healer._screenshot_path() as name:
                assert Path(name).is_file()
        assert "Could not remove screenshot" in caplog.text


def test_fractional_pixel_ratio_scales_up():
    match = {"coordinates": {"x": 16, "y": 12}}
    assert LiveVisualHealer._position(match, 0.5) == (32, 24)
