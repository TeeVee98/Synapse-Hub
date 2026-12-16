#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Unit tests for Gate 10: Performance & SLA Sentinel."""

import json
import os
import shutil
import tempfile
import time
import unittest

from tools.core.gates.gate_10_perf_sla import Gate10PerfSLA, gate_10_performance_sla


class TestGate10PerfSLA(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="synapse_test_gate10_")
        self.perf_dir = os.path.join(self.temp_dir, "Reports", "perf")
        os.makedirs(self.perf_dir, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_gate_10_class_wrapper(self):
        gate = Gate10PerfSLA()
        self.assertEqual(gate.gate_id, 10)
        self.assertEqual(gate.name, "Gate 10: Performance & SLA Sentinel")
        self.assertEqual(gate.key, "gate_10_performance_sla")

    def test_gate_10_compliant_k6_summary(self):
        k6_path = os.path.join(self.perf_dir, "k6_summary.json")
        data = {
            "metrics": {
                "http_req_duration": {"values": {"p(95)": 150.0, "p(99)": 280.0}},
                "http_req_failed": {"values": {"rate": 0.005}}
            },
            "metadata": {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        }
        with open(k6_path, "w", encoding="utf-8") as f:
            json.dump(data, f)

        gate = Gate10PerfSLA()
        res = gate.execute(self.temp_dir, mode="TARGET")
        self.assertTrue(res.passed)

    def test_gate_10_breached_k6_summary(self):
        k6_path = os.path.join(self.perf_dir, "k6_summary.json")
        # SLA breach: P95 = 1200ms (> 500ms default)
        data = {
            "metrics": {
                "http_req_duration": {"values": {"p(95)": 1200.0, "p(99)": 2400.0}},
                "http_req_failed": {"values": {"rate": 0.05}}
            },
            "metadata": {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        }
        with open(k6_path, "w", encoding="utf-8") as f:
            json.dump(data, f)

        self.assertFalse(gate_10_performance_sla(self.temp_dir, mode="TARGET"))


if __name__ == "__main__":
    unittest.main()


def test_m13_positive_negative_boundary_and_cli_load_evidence(tmp_path):
    import json
    import subprocess
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from tools.perf.benchmark_perf_runner import run_benchmark

    import inspect

    assert "http_url" in inspect.signature(run_benchmark).parameters

    class Fixture(BaseHTTPRequestHandler):
        count = 0
        disable_nagle_algorithm = True

        def do_GET(self):
            type(self).count += 1
            body = b'{"status":"ready"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            return

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "-c", "user.email=qa@example.test", "-c", "user.name=QA",
                    "commit", "--allow-empty", "-qm", "base"], check=True)
    output = tmp_path / "reports" / "perf"
    with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            report = run_benchmark(
                iterations=6, concurrency=2, output_dir=str(output),
                http_url=f"http://127.0.0.1:{server.server_port}/health", repo_root=str(tmp_path),
            )
        finally:
            server.shutdown()
            thread.join()
    assert Fixture.count == 6
    assert report["metadata"]["sample_count"] == 6
    assert report["metadata"]["fixture_environment"]["benchmark_kind"] == "http_loopback"
    from tools.core.gates.gate_10_perf_sla import gate_10_performance_sla

    assert gate_10_performance_sla(str(tmp_path), mode="HUB")
    summary = output / "k6_summary.json"
    original = summary.read_text(encoding="utf-8")
    over_budget = json.loads(original)
    over_budget["metrics"]["http_req_duration"]["values"]["p(99)"] = 2000.0
    summary.write_text(json.dumps(over_budget), encoding="utf-8")
    assert not gate_10_performance_sla(str(tmp_path), mode="HUB")
    summary.write_text(original, encoding="utf-8")
    metadata_path = output / "perf_metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["commit"] = "f" * 40
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
    assert not gate_10_performance_sla(str(tmp_path), mode="HUB")


def test_m13_rejects_invalid_loopback_parameters(tmp_path):
    import inspect

    import pytest

    from tools.perf.benchmark_perf_runner import run_benchmark

    assert "http_url" in inspect.signature(run_benchmark).parameters
    for iterations, concurrency in ((0, 2), (2, 0), (1001, 2), (2, 33)):
        with pytest.raises(ValueError):
            run_benchmark(iterations=iterations, concurrency=concurrency,
                          output_dir=str(tmp_path), http_url="http://127.0.0.1:1")
    for url in ("https://127.0.0.1", "http://example.invalid", "http://user@127.0.0.1"):
        with pytest.raises(ValueError, match="loopback"):
            run_benchmark(iterations=1, output_dir=str(tmp_path), http_url=url)


def test_m13_preserves_http_and_connection_errors(monkeypatch):
    from types import SimpleNamespace
    from urllib.error import HTTPError, URLError

    from tools.perf import benchmark_perf_runner as benchmark

    assert hasattr(benchmark, "_measure_http")
    for error, code in ((HTTPError("http://127.0.0.1", 503, "fixture", {}, None), 503),
                        (URLError("fixture connection refused"), 0)):
        def open_fixture(*args, **kwargs):
            raise error

        monkeypatch.setattr(benchmark, "build_opener", lambda *args: SimpleNamespace(open=open_fixture))
        clock = iter([1.0, 1.25])
        monkeypatch.setattr(benchmark.time, "perf_counter", lambda: next(clock))
        elapsed, status, size, timestamp = benchmark._measure_http("http://127.0.0.1")
        assert (elapsed, status, size) == (250.0, code, 0)
        assert timestamp > 0


def test_m13_gate_rejects_unverifiable_metadata(tmp_path, monkeypatch):
    import json
    import subprocess

    from tools.core.gates import gate_10_perf_sla as gate
    from tools.core.gates.base import get_gate_metrics_snapshot

    output = tmp_path / "reports/perf"
    output.mkdir(parents=True)
    artifact = output / "k6_summary.json"
    metadata = {
        "commit": "candidate",
        "fixture_environment": {"benchmark_kind": "http_loopback"},
    }
    for samples, count, expected in ((None, 1, False), (0, 0, False), (1, 2, False), (1, 1, True)):
        artifact.write_text(json.dumps({
            "metadata": {**metadata, "sample_count": samples},
            "metrics": {
                "http_reqs": {"values": {"count": count}},
                "http_req_duration": {"values": {"p(95)": 1, "p(99)": 2}},
            },
        }), encoding="utf-8")
        monkeypatch.setattr(subprocess, "check_output", lambda *args, **kwargs: "candidate")
        assert gate.gate_10_performance_sla(str(tmp_path), mode="HUB") is expected
        if expected:
            assert get_gate_metrics_snapshot()["gate_10"]["is_fresh_measurement"] is True

    def missing_git(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "git")

    monkeypatch.setattr(subprocess, "check_output", missing_git)
    assert not gate.gate_10_performance_sla(str(tmp_path), mode="HUB")


def test_gate_10_enforces_k6_p99_and_records_sarif_findings(tmp_path):
    from tools.core.gates.base import clear_gate_findings, get_gate_findings_snapshot

    clear_gate_findings()
    perf_dir = tmp_path / "Reports" / "perf"
    perf_dir.mkdir(parents=True)
    # P95 is compliant (200ms <= 500ms) and error rate is 0%, but P99 breaches 1000ms SLA
    (perf_dir / "k6_summary.json").write_text(json.dumps({
        "metrics": {
            "http_req_duration": {"values": {"p(95)": 200.0, "p(99)": 1500.0}},
            "http_req_failed": {"values": {"rate": 0.0}},
        },
        "metadata": {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
    }), encoding="utf-8")

    assert gate_10_performance_sla(str(tmp_path), mode="TARGET") is False
    findings = [f for f in get_gate_findings_snapshot() if f.gate_key == "gate_10_performance_sla"]
    assert len(findings) >= 1
    assert any("P99" in f.message for f in findings)


def test_gate_10_fast_mode_skips_stale_loopback_in_hub_but_full_fails_closed(tmp_path, monkeypatch):
    import subprocess
    from tools.core.gates.base import get_gate_metrics_snapshot

    perf_dir = tmp_path / "reports" / "perf"
    perf_dir.mkdir(parents=True)
    (perf_dir / "perf_metadata.json").write_text(json.dumps({
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "commit": "0" * 40,
        "sample_count": 10,
        "fixture_environment": {"benchmark_kind": "http_loopback"},
    }), encoding="utf-8")
    (perf_dir / "k6_summary.json").write_text(json.dumps({
        "metrics": {
            "http_reqs": {"values": {"count": 10}},
            "http_req_duration": {"values": {"p(95)": 5.0, "p(99)": 10.0}},
            "http_req_failed": {"values": {"rate": 0.0}},
        },
    }), encoding="utf-8")
    monkeypatch.setattr(subprocess, "check_output", lambda *args, **kwargs: "a" * 40)

    # Full HUB mode must remain strictly fail-closed on commit mismatch
    assert gate_10_performance_sla(str(tmp_path), mode="HUB", fast=False) is False
    # Fast HUB mode skips stale loopback artifact cleanly without blocking sub-3s feedback
    assert gate_10_performance_sla(str(tmp_path), mode="HUB", fast=True) is True
    assert get_gate_metrics_snapshot()["gate_10"]["status"] == "SKIPPED_STALE_FAST_MODE"
    # Target mode stays fail-closed even with fast=True
    assert gate_10_performance_sla(str(tmp_path), mode="TARGET", fast=True) is False
