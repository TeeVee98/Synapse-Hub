# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""CI benchmark contract for GitHub Actions and GitLab runners."""

import csv
import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_positive_http_samples_are_bound_to_local_fixture(tmp_path):
    from scripts import ci_http_benchmark as bench

    assert bench.measure(tmp_path) == 0
    metadata = json.loads((tmp_path / "perf_metadata.json").read_text())
    assert metadata["fixture_environment"]["benchmark_kind"] == "http_loopback"
    with (tmp_path / "perf_results.jtl").open() as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == metadata["sample_count"] == 100
    assert {row["responseCode"] for row in rows} == {"200"}
    assert all(row["URL"].startswith("http://127.0.0.1:") and row["URL"].endswith("/health") for row in rows)


def test_negative_sla_violation_is_fatal(monkeypatch, tmp_path):
    from scripts import ci_http_benchmark as bench

    monkeypatch.setattr(bench, "run_benchmark", lambda **kwargs: {"sla_pass": False})
    assert bench.measure(tmp_path) == 1


def test_boundary_missing_verdict_is_not_success(monkeypatch, tmp_path):
    from scripts import ci_http_benchmark as bench

    monkeypatch.setattr(bench, "run_benchmark", lambda **kwargs: {})
    assert bench.measure(tmp_path) == 1


def test_resilience_server_closed_after_benchmark_error(monkeypatch, tmp_path):
    from scripts import ci_http_benchmark as bench

    servers = []
    constructor = bench.ThreadingHTTPServer

    def capture(address, handler):
        assert address == ("127.0.0.1", 0)
        servers.append(constructor(address, handler))
        return servers[-1]

    def fail(**kwargs):
        raise OSError("Cannot write report")

    monkeypatch.setattr(bench, "ThreadingHTTPServer", capture)
    monkeypatch.setattr(bench, "run_benchmark", fail)
    with pytest.raises(OSError, match="Cannot write report"):
        bench.measure(tmp_path)
    assert servers[0].fileno() == -1


def test_cli_both_providers_require_fresh_loopback_evidence():
    github = yaml.safe_load((ROOT / ".github/workflows/ci_quality_gates.yml").read_text(encoding="utf-8"))
    gitlab = yaml.safe_load((ROOT / ".gitlab-ci.yml").read_text(encoding="utf-8"))
    for job in (github["jobs"]["perf-sla-sentinel"], gitlab["perf-sla-sentinel"]):
        assert job.get("env", job.get("variables", {})).get("SYNAPSE_PERF_FRESH") == "1"
        commands = str(job)
        assert commands.count("python -m scripts.ci_http_benchmark") == 1
        assert "gate_10_performance_sla" in commands
        assert "benchmark_perf_runner.py" not in commands
