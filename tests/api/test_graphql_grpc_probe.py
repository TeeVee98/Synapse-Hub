#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-Scenario Red-First Pytest Suite for tools/api/graphql_grpc_probe.py."""

from __future__ import annotations

import json
import os
from tests.helpers.cli_harness import run_cli_inprocess
import sys
from pathlib import Path

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from tools.api.graphql_grpc_probe import (  # noqa: E402
    check_proto_wire_compat,
    verify_graphql_null_propagation,
    verify_grpc_deadline_contract,
    verify_stream_frames,
)


def test_positive_graphql_grpc_proto_and_stream():
    """Positive: Partial GraphQL data, gRPC OK/DEADLINE_EXCEEDED, safe proto evolution, and clean stream pass."""
    gql = verify_graphql_null_propagation(
        {
            "query": 'query(msg: "escaped \\"quote\\" {ignored}") { user { id } order { id note } orders { note } }',
            "data": {"user": {"id": "U-1"}, "order": {"id": "ORD-101", "note": None}, "orders": [{"note": None}]},
            "errors": [
                {"message": "note backend timeout", "path": ["order", "note"]},
                {"message": "list item null", "path": ["orders", 0, "note"]},
            ],
        },
        max_depth=2,
    )
    assert gql["passed"] is True
    assert gql["depth"] == 2
    assert gql["nullable_preserved"] is True

    grpc = verify_grpc_deadline_contract(
        [
            {"method": "GetOrder", "deadline_ms": 200, "elapsed_ms": 45, "status": "OK"},
            {"method": "GetOrder", "deadline_ms": 50, "elapsed_ms": 120, "status": "DEADLINE_EXCEEDED"},
        ]
    )
    assert grpc["passed"] is True

    compat = check_proto_wire_compat(
        {"fields": {"1": {"name": "id", "type": "string"}, "2": {"name": "total", "type": "int64"}}},
        {"fields": {"1": {"name": "id", "type": "string"}, "2": {"name": "total", "type": "int64"}, "3": {"name": "currency", "type": "string"}}},
    )
    assert compat["passed"] is True

    stream = verify_stream_frames(
        [{"seq": 1, "event": "chunk"}, {"seq": 2, "event": "chunk"}, {"seq": 3, "event": "done", "close_code": 1000}],
        expected_close_code=1000,
    )
    assert stream["passed"] is True


def test_negative_breaking_wire_and_deadline_breach_rejected():
    """Negative: Reused proto tag, missing GraphQL error path, and late gRPC OK fail closed."""
    gql_bad = verify_graphql_null_propagation(
        {
            "query": "query { order { id note } }",
            "data": {"order": {"id": "ORD-101", "note": None}},
            "errors": [],
        }
    )
    assert gql_bad["passed"] is False

    gql_missing_path = verify_graphql_null_propagation(
        {
            "query": "query { orders { note } }",
            "data": {"orders": [{"note": None}]},
            "errors": [
                {"message": "oob", "path": ["orders", 2, "note"]},
                {"message": "bad key", "path": ["orders", "bad", "note"]},
                {"message": "missing key", "path": ["unknown", "note"]},
            ],
        }
    )
    assert gql_missing_path["passed"] is False
    assert gql_missing_path["nullable_preserved"] is False
    assert "ERROR_PATH_NOT_NULL:orders.2.note" in gql_missing_path["violations"]
    assert "ERROR_PATH_NOT_NULL:unknown.note" in gql_missing_path["violations"]

    grpc_bad = verify_grpc_deadline_contract(
        [{"method": "Charge", "deadline_ms": 50, "elapsed_ms": 180, "status": "OK"}]
    )
    assert grpc_bad["passed"] is False

    compat_bad = check_proto_wire_compat(
        {"fields": {"1": {"name": "id", "type": "string"}, "2": {"name": "amount", "type": "int64"}}},
        {"fields": {"1": {"name": "id", "type": "string"}, "2": {"name": "amount", "type": "string"}}},
    )
    assert compat_bad["passed"] is False
    assert compat_bad["breaking_changes"]

    stream_bad = verify_stream_frames(
        [{"seq": 1, "event": "a"}, {"seq": 1, "event": "dup"}, {"seq": 2, "event": "end", "close_code": 1006}],
        expected_close_code=1000,
    )
    assert stream_bad["passed"] is False


def test_boundary_empty_payloads_and_query_depth_limit():
    """Boundary: Empty payloads/cases fail closed; excessive GraphQL query depth triggers violation."""
    deep_query = "query { a { b { c { d { e { f { id } } } } } } }"
    res = verify_graphql_null_propagation({"query": deep_query, "data": {"a": {}}, "errors": []}, max_depth=4)
    assert res["passed"] is False
    assert res["depth"] > 4

    assert verify_grpc_deadline_contract([])["passed"] is False
    assert verify_stream_frames([])["passed"] is False


def test_cli_sample_and_missing_file_fail_closed(tmp_path: Path):
    """CLI / Resilience: --sample --json exits 0; missing fixture fails closed with exit code 2."""
    script = os.path.join(REPO_ROOT, "tools", "api", "graphql_grpc_probe.py")
    ok = run_cli_inprocess(
        [sys.executable, script, "--sample", "--json"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
    )
    assert ok.returncode == 0, ok.stderr
    payload = json.loads(ok.stdout)
    assert payload["passed"] is True

    missing = tmp_path / "does_not_exist.json"
    bad = run_cli_inprocess(
        [sys.executable, script, "--graphql", str(missing), "--json"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
    )
    assert bad.returncode == 2
