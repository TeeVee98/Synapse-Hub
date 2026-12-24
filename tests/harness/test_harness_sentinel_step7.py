# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-41 unit tests for M73 HarnessSentinel Step 7 recursive evolution health."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
from pathlib import Path
import pytest

from tools.hub.harness_sentinel import HarnessSentinel, SentinelHealth


def test_m73_tc41_healthy_telemetry_and_legacy_six_step_keys_preserved(tmp_path: Path) -> None:
    sentinel = HarnessSentinel(str(tmp_path))
    healthy = {
        "keep_base_rate": 0.25,
        "fallback_rate": 0.1,
        "mean_line_jaccard": 0.42,
        "confounded_ratio": 0.15,
        "usd_drift": 0.05,
        "token_drift": 0.08,
        "noise_floor_pt": 1.5,
    }
    step = sentinel.audit_step7_evolution_health(healthy)
    assert step["step"] == 7
    assert "Evolution" in step["name"]
    assert step["passed"] is True
    assert step["status"] == "PASS"
    assert step["metrics"]["keep_base_rate"] == pytest.approx(0.25)
    assert step["metrics"]["fallback_rate"] == pytest.approx(0.1)
    assert step["metrics"]["mean_line_jaccard"] == pytest.approx(0.42)
    assert step["metrics"]["confounded_ratio"] == pytest.approx(0.15)
    assert step["metrics"]["usd_drift"] == pytest.approx(0.05)
    assert step["metrics"]["token_drift"] == pytest.approx(0.08)
    assert step["metrics"]["noise_floor_pt"] == pytest.approx(1.5)
    assert not (tmp_path / ".synapse").exists()

    health_obj = SentinelHealth(step_count=7, keep_base_rate=0.25, fallback_rate=0.1, noise_floor_pt=1.5)
    assert health_obj.mean_line_jaccard == 0.0
    assert health_obj.confounded_ratio == 0.0
    assert health_obj.usd_drift == 0.0
    assert health_obj.token_drift == 0.0
    assert any("supplied evolution telemetry" in d for d in step["details"])
    with pytest.raises(FrozenInstanceError):
        health_obj.step_count = 6  # type: ignore[misc]

    real_sentinel = HarnessSentinel()
    report = real_sentinel.run_full_audit(evolution_telemetry=healthy)
    for key in ("timestamp", "harness", "readiness_score", "overall_status", "steps"):
        assert key in report
    assert len(report["steps"]) == 7
    assert report["readiness_score"] == 100.0
    assert report["overall_status"] == "READY"
    assert report["evolution_health"]["step_count"] == 7
    assert report["evolution_health"]["noise_floor_pt"] == pytest.approx(1.5)
    assert report["evolution_health"]["degraded_reasons"] == []


def test_m73_tc41_degraded_telemetry_and_file_loading_read_only(tmp_path: Path) -> None:
    telem_file = tmp_path / ".synapse" / "runtime" / "harness_telemetry.json"
    telem_file.parent.mkdir(parents=True)
    payload = {
        "keep_base_rate": 0.85,
        "fallback_rate": 0.6,
        "mean_line_jaccard": 0.05,
        "confounded_ratio": 0.55,
        "usd_drift": 0.4,
        "token_drift": 0.3,
        "noise_floor_pt": 2.0,
    }
    telem_file.write_text(json.dumps(payload), encoding="utf-8")
    before = telem_file.read_bytes()

    sentinel = HarnessSentinel(str(tmp_path))
    step = sentinel.audit_step7_evolution_health()
    assert step["passed"] is False
    assert step["status"] == "FAIL"
    reasons = set(step["degraded_reasons"])
    assert "high_keep_base_rate" in reasons
    assert "high_fallback_rate" in reasons
    assert "high_confounded_ratio" in reasons
    assert "usd_drift_exceeded" in reasons
    assert "token_drift_exceeded" in reasons
    assert any("harness_telemetry.json" in d for d in step["details"])
    assert telem_file.read_bytes() == before


def test_m73_tc41_idle_baseline_invalid_metrics_and_corrupt_file(tmp_path: Path) -> None:
    sentinel = HarnessSentinel(str(tmp_path))
    idle = sentinel.audit_step7_evolution_health()
    assert idle["passed"] is True
    assert idle["status"] == "PASS"
    assert idle["metrics"]["keep_base_rate"] == 0.0
    assert idle["metrics"]["noise_floor_pt"] == 0.0
    assert any("idle baseline" in d for d in idle["details"])
    assert not (tmp_path / ".synapse").exists()

    bad = sentinel.audit_step7_evolution_health({"keep_base_rate": -0.1, "noise_floor_pt": True})
    assert bad["passed"] is False
    assert bad["status"] == "FAIL"
    assert bad["metrics"]["keep_base_rate"] == 0.0
    assert bad["metrics"]["noise_floor_pt"] == 0.0
    assert "invalid_keep_base_rate" in bad["degraded_reasons"]
    assert "invalid_noise_floor_pt" in bad["degraded_reasons"]

    # Boundary: exact threshold triggers fail for >= thresholds, passes for > thresholds
    exact = sentinel.audit_step7_evolution_health({
        "keep_base_rate": 0.8,
        "fallback_rate": 0.5,
        "confounded_ratio": 0.5,
        "usd_drift": 0.25,
        "token_drift": 0.25,
        "noise_floor_pt": 0.0,
    })
    assert exact["passed"] is False
    assert "high_keep_base_rate" in exact["degraded_reasons"]
    assert "high_fallback_rate" in exact["degraded_reasons"]
    assert "high_confounded_ratio" in exact["degraded_reasons"]
    assert "usd_drift_exceeded" not in exact["degraded_reasons"]
    assert "token_drift_exceeded" not in exact["degraded_reasons"]

    corrupt_file = tmp_path / ".synapse" / "runtime" / "harness_telemetry.json"
    corrupt_file.parent.mkdir(parents=True)
    corrupt_file.write_text("{not-json", encoding="utf-8")
    corrupt = sentinel.audit_step7_evolution_health()
    assert corrupt["passed"] is False
    assert "corrupt_telemetry_json" in corrupt["degraded_reasons"]
    corrupt_file.write_text("[1, 2, 3]", encoding="utf-8")
    non_dict = sentinel.audit_step7_evolution_health()
    assert non_dict["passed"] is False
    assert "corrupt_telemetry_json" in non_dict["degraded_reasons"]


def test_w4_08_boundary_cli_and_resilience_nan_inf_and_7_step_banner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """W4-08 (RC-069): Reject NaN/Inf Step 7 telemetry metrics and update CLI banner/description to 7-Step."""
    import sys
    from tools.hub import harness_sentinel

    sentinel = HarnessSentinel(str(tmp_path))
    bad = sentinel.audit_step7_evolution_health({
        "keep_base_rate": float("nan"),
        "usd_drift": float("inf"),
        "token_drift": float("-inf"),
    })
    assert bad["passed"] is False
    assert bad["status"] == "FAIL"
    assert "invalid_keep_base_rate" in bad["degraded_reasons"]
    assert "invalid_usd_drift" in bad["degraded_reasons"]
    assert "invalid_token_drift" in bad["degraded_reasons"]
    assert bad["metrics"]["keep_base_rate"] == 0.0
    assert bad["metrics"]["usd_drift"] == 0.0
    assert bad["metrics"]["token_drift"] == 0.0

    monkeypatch.setattr(sys, "argv", ["harness_sentinel.py", "--help"])
    with pytest.raises(SystemExit):
        harness_sentinel.main()
    help_txt = capsys.readouterr().out
    assert "7-Step" in help_txt and "6-Step" not in help_txt

    monkeypatch.setattr(sys, "argv", ["harness_sentinel.py"])
    with pytest.raises(SystemExit):
        harness_sentinel.main()
    banner_txt = capsys.readouterr().out
    assert "7-STEP" in banner_txt and "6-STEP" not in banner_txt
