#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-Scenario TDD Suite for M3: Read-Only PromQL, LogQL & Local JSONL Observability Adapter."""

from contextlib import redirect_stdout
from dataclasses import FrozenInstanceError
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import tools.core.observability_query as oq
from tools.core.observability_query import (
    ObservabilityQueryInputDTO,
    ObservabilityQueryResultDTO,
    execute_observability_query,
    validate_endpoint_url,
)
import tools.core.telemetry as telemetry


class _FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class TestObservabilityQuery(unittest.TestCase):
    def test_observability_query_positive(self):
        """Positive: local JSONL filtering, mocked PromQL & LogQL HTTP queries return structured results."""
        with tempfile.TemporaryDirectory() as tmpdir:
            log_path = os.path.join(tmpdir, "app.jsonl")
            rows = [
                {"timestamp": "2026-12-01T10:00:00Z", "level": "INFO", "event": "boot"},
                {"timestamp": "2026-12-01T10:00:01Z", "level": "ERROR", "event": "db_timeout"},
                {"timestamp": "2026-12-01T10:00:02Z", "level": "ERROR", "event": "retry_failed"},
            ]
            with open(log_path, "w", encoding="utf-8") as fh:
                for row in rows:
                    fh.write(json.dumps(row) + "\n")

            local_req = ObservabilityQueryInputDTO(
                backend="local_jsonl",
                query="ERROR",
                endpoint_url=log_path,
                limit=1,
            )
            with self.assertRaises(FrozenInstanceError):
                local_req.query = "OTHER"  # type: ignore[misc]
            local_res = execute_observability_query(local_req)
            self.assertIsInstance(local_res, ObservabilityQueryResultDTO)
            self.assertTrue(local_res.success)
            self.assertEqual(local_res.backend, "local_jsonl")
            self.assertEqual(local_res.matched_count, 1)
            self.assertEqual(local_res.records[0]["event"], "db_timeout")
            self.assertIsNone(local_res.error_code)
            with self.assertRaises(FrozenInstanceError):
                local_res.success = False  # type: ignore[misc]

        prom_payload = {
            "status": "success",
            "data": {
                "resultType": "vector",
                "result": [
                    {"metric": {"__name__": "http_requests_total", "status": "500"}, "value": [1700000000, "12"]}
                ],
            },
        }
        with patch("urllib.request.urlopen", return_value=_FakeResponse(prom_payload)) as mock_open:
            prom_res = execute_observability_query(
                ObservabilityQueryInputDTO(
                    backend="promql",
                    query="rate(http_requests_total[5m])",
                    endpoint_url="https://metrics.example.com",
                    timeout_sec=3.0,
                )
            )
        self.assertTrue(prom_res.success)
        self.assertEqual(prom_res.matched_count, 1)
        self.assertEqual(prom_res.records[0]["value"], "12")
        self.assertIn("/api/v1/query", mock_open.call_args[0][0].full_url)

        loki_payload = {
            "status": "success",
            "data": {
                "resultType": "streams",
                "result": [
                    {
                        "stream": {"app": "checkout"},
                        "values": [
                            ["1700000000000000000", "payment gateway 502"],
                            ["1700000000000000001", "second line"],
                        ],
                    }
                ],
            },
        }
        with patch("urllib.request.urlopen", return_value=_FakeResponse(loki_payload)) as mock_loki:
            loki_res = execute_observability_query(
                ObservabilityQueryInputDTO(
                    backend="logql",
                    query='{app="checkout"} |= "502"',
                    endpoint_url="https://logs.example.com",
                    limit=1,
                )
            )
        self.assertTrue(loki_res.success)
        self.assertEqual(loki_res.matched_count, 1)
        self.assertEqual(loki_res.records[0]["line"], "payment gateway 502")
        self.assertIn("/loki/api/v1/query_range", mock_loki.call_args[0][0].full_url)

    def test_observability_query_negative(self):
        """Negative: SSRF metadata/private IPs and non-HTTP schemes are blocked; private IP requires explicit opt-in."""
        # Default allow_private_net must block loopback
        default_loopback = execute_observability_query(
            ObservabilityQueryInputDTO(backend="promql", query="up", endpoint_url="http://127.0.0.1:9090")
        )
        self.assertFalse(default_loopback.success)
        self.assertEqual(default_loopback.error_code, "SSRF_BLOCKED")
        with self.assertRaises(ValueError):
            validate_endpoint_url("http://127.0.0.1:9090")
        with self.assertRaises(ValueError):
            validate_endpoint_url("")

        for bad_url in (
            "http://169.254.169.254/latest/meta-data",
            "http://127.0.0.1:9090",
            "http://10.0.0.5:3100",
            "file:///etc/passwd",
        ):
            res = execute_observability_query(
                ObservabilityQueryInputDTO(
                    backend="promql",
                    query="up",
                    endpoint_url=bad_url,
                    allow_private_net=False,
                )
            )
            self.assertFalse(res.success)
            self.assertEqual(res.error_code, "SSRF_BLOCKED")
            self.assertEqual(res.matched_count, 0)

        # Explicit opt-in allows localhost dev Prometheus/Loki, still blocks file:// and link-local 169.254.*
        validate_endpoint_url("http://127.0.0.1:9090", allow_private_net=True)
        with self.assertRaises(ValueError):
            validate_endpoint_url("file:///etc/passwd", allow_private_net=True)
        with self.assertRaises(ValueError):
            validate_endpoint_url("http://169.254.169.254", allow_private_net=True)

        # Network errors are caught cleanly without crashing
        with patch("urllib.request.urlopen", side_effect=OSError("connection refused")):
            err_res = execute_observability_query(
                ObservabilityQueryInputDTO(
                    backend="logql",
                    query='{app="api"}',
                    endpoint_url="https://logs.example.com",
                )
            )
        self.assertFalse(err_res.success)
        self.assertEqual(err_res.error_code, "QUERY_EXECUTION_ERROR")

    def test_observability_query_boundary(self):
        """Boundary: empty query raises ValueError, missing local log file returns empty success or controlled result, invalid limit/timeout rejected."""
        with self.assertRaises(ValueError):
            execute_observability_query(
                ObservabilityQueryInputDTO(backend="local_jsonl", query="")
            )
        with self.assertRaises(ValueError):
            execute_observability_query(
                ObservabilityQueryInputDTO(backend="local_jsonl", query="ERROR", limit=0)
            )
        with self.assertRaises(ValueError):
            execute_observability_query(
                ObservabilityQueryInputDTO(backend="local_jsonl", query="ERROR", timeout_sec=0.0)
            )

        res = execute_observability_query(
            ObservabilityQueryInputDTO(
                backend="local_jsonl",
                query="ERROR",
                endpoint_url="/nonexistent/path/missing.jsonl",
            )
        )
        self.assertTrue(res.success)
        self.assertEqual(res.matched_count, 0)
        self.assertEqual(res.records, [])

    def test_observability_query_cli_and_resilience(self):
        """CLI & Resilience: observability_query CLI --json and telemetry.py query-runtime subcommand succeed."""
        with tempfile.TemporaryDirectory() as tmpdir:
            log_path = os.path.join(tmpdir, "events.jsonl")
            with open(log_path, "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"level": "ERROR", "event": "probe_ok"}) + "\n")

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = oq.main(["--backend", "local_jsonl", "--query", "ERROR", "--endpoint", log_path, "--json"])
            self.assertEqual(rc, 0)
            parsed = json.loads(buf.getvalue())
            self.assertTrue(parsed["success"])
            self.assertEqual(parsed["matched_count"], 1)

            t_buf = io.StringIO()
            with redirect_stdout(t_buf):
                t_rc = telemetry.run_cli(
                    ["query-runtime", "--backend", "local_jsonl", "--query", "ERROR", "--endpoint", log_path, "--json"]
                )
            self.assertEqual(t_rc, 0)
            t_parsed = json.loads(t_buf.getvalue())
            self.assertTrue(t_parsed["success"])
            self.assertEqual(t_parsed["matched_count"], 1)

            script = os.path.join(REPO_ROOT, "tools", "core", "observability_query.py")
            proc = subprocess.run(
                [sys.executable, script, "--backend", "local_jsonl", "--query", "ERROR", "--endpoint", log_path, "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["matched_count"], 1)


if __name__ == "__main__":
    unittest.main()
