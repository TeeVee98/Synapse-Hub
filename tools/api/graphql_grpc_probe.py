#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""tools/api/graphql_grpc_probe.py — GraphQL Null-Propagation, gRPC Deadline & Protobuf Wire Compatibility Verifier."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple


def _estimate_graphql_depth(query: str) -> int:
    """Estimate maximum brace nesting depth of a GraphQL operation."""
    depth = 0
    max_seen = 0
    in_string = False
    escaped = False
    for ch in query:
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_string:
            escaped = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == "{":
            depth += 1
            if depth > max_seen:
                max_seen = depth
        elif ch == "}":
            depth = max(0, depth - 1)
    return max_seen


def _lookup_path(root: Any, path_parts: List[Any]) -> Tuple[bool, Any]:
    """Traverse nested dict/list structures along a GraphQL error path."""
    cur = root
    for part in path_parts:
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and isinstance(part, int) and 0 <= part < len(cur):
            cur = cur[part]
        else:
            return False, None
    return True, cur


def verify_graphql_null_propagation(payload: Dict[str, Any], max_depth: int = 8) -> Dict[str, Any]:
    """Verify GraphQL partial-data null propagation and enforce query-depth guard."""
    if not isinstance(payload, dict) or not payload:
        return {"passed": False, "depth": 0, "nullable_preserved": False, "violations": ["EMPTY_PAYLOAD"]}

    query = str(payload.get("query") or "")
    depth = _estimate_graphql_depth(query)
    violations: List[str] = []
    if max_depth > 0 and depth > max_depth:
        violations.append(f"QUERY_DEPTH_EXCEEDED:{depth}>{max_depth}")

    data = payload.get("data")
    errors = payload.get("errors")
    if not isinstance(data, dict) or not data:
        violations.append("MISSING_PARTIAL_DATA")

    nullable_preserved = True
    if not isinstance(errors, list) or not errors:
        nullable_preserved = False
        violations.append("MISSING_GRAPHQL_ERRORS_PATH")
    else:
        for idx, err in enumerate(errors):
            err_path = err.get("path") if isinstance(err, dict) else None
            if not isinstance(err_path, list) or not err_path:
                nullable_preserved = False
                violations.append(f"MISSING_ERROR_PATH[{idx}]")
                continue
            found, value = _lookup_path(data, err_path)
            if not found or value is not None:
                nullable_preserved = False
                violations.append(f"ERROR_PATH_NOT_NULL:{'.'.join(str(p) for p in err_path)}")

    return {
        "passed": len(violations) == 0,
        "depth": depth,
        "nullable_preserved": nullable_preserved and len(violations) == 0,
        "violations": violations,
    }


def verify_grpc_deadline_contract(cases: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Verify gRPC canonical status codes against explicit deadline_ms budgets."""
    if not isinstance(cases, list) or not cases:
        return {"passed": False, "checked": 0, "violations": ["EMPTY_GRPC_CASES"]}

    canonical_statuses = {
        "OK", "CANCELLED", "UNKNOWN", "INVALID_ARGUMENT", "DEADLINE_EXCEEDED",
        "NOT_FOUND", "ALREADY_EXISTS", "PERMISSION_DENIED", "RESOURCE_EXHAUSTED",
        "FAILED_PRECONDITION", "ABORTED", "OUT_OF_RANGE", "UNIMPLEMENTED",
        "INTERNAL", "UNAVAILABLE", "DATA_LOSS", "UNAUTHENTICATED",
    }
    violations: List[str] = []
    for idx, item in enumerate(cases):
        if not isinstance(item, dict):
            violations.append(f"INVALID_CASE_TYPE[{idx}]")
            continue
        method = str(item.get("method") or f"case_{idx}")
        status = str(item.get("status") or "").strip().upper()
        deadline = item.get("deadline_ms")
        elapsed = item.get("elapsed_ms")
        if status not in canonical_statuses:
            violations.append(f"NON_CANONICAL_STATUS:{method}:{status}")
            continue
        if isinstance(deadline, (int, float)) and isinstance(elapsed, (int, float)):
            if elapsed > deadline and status == "OK":
                violations.append(f"DEADLINE_BREACH_RETURNED_OK:{method}:{elapsed}>{deadline}")
            if status == "DEADLINE_EXCEEDED" and elapsed < deadline:
                violations.append(f"PREMATURE_DEADLINE_EXCEEDED:{method}:{elapsed}<{deadline}")

    return {"passed": len(violations) == 0, "checked": len(cases), "violations": violations}


def _normalize_proto_fields(schema: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    raw = schema.get("fields", schema) if isinstance(schema, dict) else {}
    if not isinstance(raw, dict):
        return {}
    return {str(tag): spec for tag, spec in raw.items() if isinstance(spec, dict)}


def check_proto_wire_compat(baseline_schema: Dict[str, Any], candidate_schema: Dict[str, Any]) -> Dict[str, Any]:
    """Verify backward wire compatibility of candidate protobuf field tags vs baseline."""
    base_fields = _normalize_proto_fields(baseline_schema)
    cand_fields = _normalize_proto_fields(candidate_schema)
    if not base_fields or not cand_fields:
        return {"passed": False, "breaking_changes": ["EMPTY_PROTO_SCHEMA"]}

    reserved_tags = {str(t) for t in candidate_schema.get("reserved_tags", [])} if isinstance(candidate_schema, dict) else set()
    breaking: List[str] = []
    for tag, spec in base_fields.items():
        if tag not in cand_fields:
            if tag not in reserved_tags:
                breaking.append(f"REMOVED_UNRESERVED_TAG:{tag}({spec.get('name', '?')})")
            continue
        cand_spec = cand_fields[tag]
        if cand_spec.get("type") != spec.get("type"):
            breaking.append(f"WIRE_TYPE_CHANGED:{tag}:{spec.get('type')}->{cand_spec.get('type')}")
        if cand_spec.get("label", "optional") != spec.get("label", "optional"):
            breaking.append(f"WIRE_LABEL_CHANGED:{tag}")

    for tag in reserved_tags:
        if tag in cand_fields:
            breaking.append(f"REUSED_RESERVED_TAG:{tag}")

    return {
        "passed": len(breaking) == 0,
        "checked_tags": len(base_fields),
        "breaking_changes": breaking,
    }


def verify_stream_frames(frames: List[Dict[str, Any]], expected_close_code: int = 1000) -> Dict[str, Any]:
    """Verify ordered stream frame sequence numbers and terminal close code."""
    if not isinstance(frames, list) or not frames:
        return {"passed": False, "frame_count": 0, "violations": ["EMPTY_STREAM"]}

    violations: List[str] = []
    prev_seq: Optional[int] = None
    last_close: Optional[int] = None
    for idx, frame in enumerate(frames):
        if not isinstance(frame, dict):
            violations.append(f"INVALID_FRAME[{idx}]")
            continue
        seq = frame.get("seq")
        if isinstance(seq, int):
            if prev_seq is not None and seq <= prev_seq:
                violations.append(f"OUT_OF_ORDER_SEQ:{prev_seq}->{seq}")
            prev_seq = seq
        if "close_code" in frame:
            last_close = frame["close_code"]

    if last_close is None or last_close != expected_close_code:
        violations.append(f"UNEXPECTED_CLOSE_CODE:{last_close}!={expected_close_code}")

    return {"passed": len(violations) == 0, "frame_count": len(frames), "violations": violations}


def _load_json_arg(arg_value: str) -> Any:
    """Load JSON payload from a file path or inline JSON string, failing closed on errors."""
    stripped = arg_value.strip()
    if stripped.startswith(("{", "[")):
        return json.loads(stripped)
    if not os.path.isfile(arg_value):
        raise FileNotFoundError(f"Fixture file not found: {arg_value}")
    with open(arg_value, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _run_sample_suite(max_depth: int) -> Dict[str, Any]:
    gql = verify_graphql_null_propagation(
        {
            "query": "query { order { id note } }",
            "data": {"order": {"id": "ORD-101", "note": None}},
            "errors": [{"message": "note resolver timeout", "path": ["order", "note"]}],
        },
        max_depth=max_depth,
    )
    grpc = verify_grpc_deadline_contract(
        [
            {"method": "GetOrder", "deadline_ms": 200, "elapsed_ms": 42, "status": "OK"},
            {"method": "GetOrder", "deadline_ms": 50, "elapsed_ms": 115, "status": "DEADLINE_EXCEEDED"},
        ]
    )
    wire = check_proto_wire_compat(
        {"fields": {"1": {"name": "id", "type": "string"}, "2": {"name": "total", "type": "int64"}}},
        {"fields": {"1": {"name": "id", "type": "string"}, "2": {"name": "total", "type": "int64"}, "3": {"name": "currency", "type": "string"}}},
    )
    stream = verify_stream_frames(
        [{"seq": 1, "event": "chunk"}, {"seq": 2, "event": "chunk"}, {"seq": 3, "event": "done", "close_code": 1000}],
        expected_close_code=1000,
    )
    passed = all(r["passed"] for r in (gql, grpc, wire, stream))
    return {"passed": passed, "status": "PASS" if passed else "FAIL", "graphql": gql, "grpc": grpc, "wire_compat": wire, "stream": stream}


def _dispatch_probe(args: argparse.Namespace) -> Optional[Dict[str, Any]]:
    """Dispatch the requested GraphQL, gRPC, wire-diff, or stream probe."""
    if args.sample:
        return _run_sample_suite(args.max_depth)
    if args.graphql:
        return verify_graphql_null_propagation(_load_json_arg(args.graphql), max_depth=args.max_depth)
    if args.grpc:
        return verify_grpc_deadline_contract(_load_json_arg(args.grpc))
    if args.wire_diff:
        return check_proto_wire_compat(_load_json_arg(args.wire_diff[0]), _load_json_arg(args.wire_diff[1]))
    if args.stream:
        return verify_stream_frames(_load_json_arg(args.stream), expected_close_code=args.close_code)
    return None


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="GraphQL Null-Propagation, gRPC Deadline & Protobuf Wire Verifier")
    parser.add_argument("--graphql", help="GraphQL response payload JSON string or file path")
    parser.add_argument("--grpc", help="gRPC deadline cases JSON list or file path")
    parser.add_argument("--wire-diff", nargs=2, metavar=("BASELINE", "CANDIDATE"), help="Two proto JSON schema files")
    parser.add_argument("--stream", help="Stream frame events JSON list or file path")
    parser.add_argument("--max-depth", type=int, default=8, help="Maximum GraphQL query nesting depth")
    parser.add_argument("--close-code", type=int, default=1000, help="Expected stream terminal close code")
    parser.add_argument("--sample", action="store_true", help="Run built-in deterministic verification fixture")
    parser.add_argument("--json", action="store_true", help="Emit JSON verdict report")
    args = parser.parse_args(argv)

    try:
        result = _dispatch_probe(args)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        err_payload = {"passed": False, "status": "INPUT_ERROR", "error": str(exc)}
        print(json.dumps(err_payload, ensure_ascii=False) if args.json else f"ERROR: {exc}", file=sys.stderr)
        return 2

    if result is None:
        parser.print_help(sys.stderr)
        return 2

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(f"[graphql_grpc_probe] passed={result['passed']}")
    return 0 if result.get("passed") else 2


if __name__ == "__main__":
    sys.exit(main())
