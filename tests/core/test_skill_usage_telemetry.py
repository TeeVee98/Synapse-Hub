#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Release-window metrics, CLI evidence and atomic ledger integration tests."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError, fields
import json
import os
from pathlib import Path
from tests.helpers.cli_harness import run_cli_inprocess
import sys
from threading import Barrier

import pytest

from tools.core import telemetry


CLI = Path(telemetry.__file__).resolve()


def cli(command, ledger, *flags, check=True):
    return run_cli_inprocess([sys.executable, str(CLI), command, "--ledger", str(ledger),
                           "--json", *flags], check=check, capture_output=True, text=True)


def test_positive_cli_records_and_filters(tmp_path):
    ledger = tmp_path / "ledger.json"
    args = ("--skill-id", "solo", "--skill-version", "2", "--task-type", "qa",
            "--release-window", "wave4", "--recommended", "observed_true",
            "--output-checked", "observed_true")
    for read, outcome in [("observed_false", "FAIL"), ("observed_true", "PASS")]:
        row = json.loads(cli("record-skill-usage", ledger, *args, "--read", read, "--outcome", outcome).stdout)
        assert row["task_type"] == "qa" and row["skill_version"] == "2"
        assert row["skill_read"] == read and row["skill_outcome"] == outcome
    report = json.loads(cli("skill-usage-report", ledger, "--release-window", "wave4").stdout)
    assert (report["overall_used_numerator"], report["overall_applicable_denominator"],
            report["overall_usage_rate"]) == (1, 2, 0.5)
    assert (report["overall_pass_numerator"], report["overall_checked_denominator"],
            report["overall_output_pass_rate"]) == (1, 2, 0.5)
    assert report["observation_coverage"] == 1.0
    other = json.loads(cli("skill-usage-report", ledger, "--release-window", "other").stdout)
    assert other["overall_usage_rate"] is None and other["per_skill"] == []


@pytest.mark.parametrize("flag,value", [("--recommended", "False"), ("--read", "True"),
                                         ("--output-checked", "PASS"), ("--outcome", "unknown")])
def test_negative_cli_invalid_enum_preserves_ledger(tmp_path, flag, value):
    path = tmp_path / "ledger.json"
    result = cli("record-skill-usage", path, "--skill-id", "solo", flag, value, check=False)
    assert result.returncode == 2 and flag in result.stderr
    assert not path.exists()


@pytest.mark.parametrize("raw", [b"[", b"null", b"{}", bytes([255])])
def test_corrupt_ledger_quarantined_and_recovered(tmp_path, raw):
    path = tmp_path / "ledger.json"
    path.write_bytes(raw)
    result = cli("skill-usage-report", path)
    assert json.loads(result.stdout)["overall_usage_rate"] is None
    backup, = tmp_path.glob("ledger.json.corrupted.*")
    assert str(backup) in result.stderr and backup.read_bytes() == raw
    cli("record-skill-usage", path, "--skill-id", "solo")
    assert len(json.loads(path.read_text(encoding="utf-8"))) == 1


@pytest.mark.parametrize("rows", [None, [], [{"session_id": "legacy"}], [{"skill_id": "solo"}]])
def test_boundary_empty_unknown_zero_denominators(tmp_path, rows):
    path = tmp_path / "ledger.json"
    if rows is not None:
        path.write_text(json.dumps(rows), encoding="utf-8")
    report = json.loads(cli("skill-usage-report", path).stdout)
    assert report["total_sessions"] == len(rows or [])
    assert report["unobserved_steps_count"] == 4 * len(rows or [])
    assert report["overall_used_numerator"] == report["overall_applicable_denominator"] == 0
    assert report["overall_pass_numerator"] == report["overall_checked_denominator"] == 0
    assert report["overall_usage_rate"] is None and report["overall_output_pass_rate"] is None
    assert report["observation_coverage"] == 0.0


def test_unchecked_outcome_and_unobserved_read(tmp_path):
    path = tmp_path / "ledger.json"
    telemetry.record_skill_telemetry_event("solo", skill_recommended="observed_true",
                                          output_check_completed="observed_false", skill_outcome="PASS",
                                          ledger_file=str(path))
    telemetry.record_skill_telemetry_event("solo", skill_recommended="observed_false",
                                          skill_read="observed_true", output_check_completed="observed_true",
                                          ledger_file=str(path))
    report = telemetry.get_skill_usage_report(str(path))
    assert report["overall_usage_rate"] is None
    assert (report["overall_pass_numerator"], report["overall_checked_denominator"]) == (0, 1)
    assert report["overall_output_pass_rate"] == 0.0


def test_eight_concurrent_writers_preserve_every_record(tmp_path, monkeypatch):
    path = tmp_path / "ledger.json"
    start = Barrier(8)
    names = []
    replace = os.replace

    def capture_replace(source, target):
        names.append(Path(source).name)
        return replace(source, target)

    monkeypatch.setattr(telemetry.os, "replace", capture_replace)

    def append(worker):
        start.wait(timeout=10)
        for sample in range(3):
            telemetry.record_skill_telemetry_event("solo", task_type=f"{worker}/{sample}",
                                                  ledger_file=str(path))

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(append, range(8)))
    rows = json.loads(path.read_text(encoding="utf-8"))
    assert len(rows) == len({row["session_id"] for row in rows}) == 24
    assert {row["task_type"] for row in rows} == {f"{w}/{s}" for w in range(8) for s in range(3)}
    assert len(set(names)) == 24 and not list(tmp_path.glob("*.tmp.*"))


def test_atomic_failure_leaves_previous_snapshot_and_removes_temp(tmp_path, monkeypatch):
    path = tmp_path / "ledger.json"
    telemetry.record_skill_telemetry_event("solo", ledger_file=str(path))
    snapshot = path.read_bytes()

    def fail_sync(fd):
        assert os.fstat(fd).st_size > 0
        raise OSError("sync failed")

    monkeypatch.setattr(telemetry.os, "fsync", fail_sync)
    with pytest.raises(OSError, match="sync failed"):
        telemetry.record_skill_telemetry_event("solo", ledger_file=str(path))
    assert path.read_bytes() == snapshot
    assert not list(tmp_path.glob("*.tmp.*"))


@pytest.mark.parametrize("dto", [telemetry.SkillUsageMetricDTO, telemetry.SkillUsageWindowReportDTO])
def test_report_dtos_are_immutable(dto):
    instance = dto(**dict.fromkeys(field.name for field in fields(dto)))
    with pytest.raises(FrozenInstanceError):
        instance.observation_coverage = 1.0
