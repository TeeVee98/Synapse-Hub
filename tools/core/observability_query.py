#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""tools/core/observability_query.py — Read-Only PromQL, LogQL & Local JSONL Adapter.

Enables AI agents to query live runtime metrics (Prometheus PromQL), application logs
(Grafana Loki LogQL), and local structured JSONL logs with SSRF protection, bounded
timeouts, and compact output suitable for context windows.
"""

from __future__ import annotations

import argparse
import base64
from dataclasses import asdict, dataclass
import ipaddress
import json
import os
import socket
import io
import sys
from typing import Any, Dict, List, Literal, Optional
import urllib.error
import urllib.parse
import urllib.request

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass

DEFAULT_LOCAL_LOG = os.path.join(_REPO_ROOT, ".synapse", "telemetry.jsonl")


@dataclass(frozen=True)
class ObservabilityAuthSpecDTO:
    """Non-secret reference to auth credentials read from environment variables."""

    scheme: Literal["none", "bearer", "basic", "header"] = "none"
    token_env_var: str = ""
    header_name: str = "Authorization"


@dataclass(frozen=True)
class ObservabilityQueryInputDTO:
    """Validated input request for runtime observability queries."""

    backend: Literal["promql", "logql", "local_jsonl"]
    query: str
    endpoint_url: str = ""
    limit: int = 50
    timeout_sec: float = 5.0
    allow_private_net: bool = False
    auth: Optional[ObservabilityAuthSpecDTO] = None
    severity_filter: str = ""
    since_iso: str = ""
    newest_first: bool = False


@dataclass(frozen=True)
class ObservabilityQueryResultDTO:
    """Bounded structured query result returned to agents."""

    backend: str
    success: bool
    matched_count: int
    records: List[Dict[str, str]]
    error_code: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def resolve_auth_headers(auth: Optional[ObservabilityAuthSpecDTO]) -> Dict[str, str]:
    """Resolves HTTP auth headers from configured environment variables without storing raw secrets."""
    if auth is None or auth.scheme == "none":
        return {}
    env_var = auth.token_env_var.strip()
    if not env_var:
        raise ValueError("token_env_var must be set when auth scheme is not 'none'.")
    secret = os.environ.get(env_var, "")
    if not secret:
        raise ValueError(f"Auth environment variable '{env_var}' is unset or empty.")
    if auth.scheme == "bearer":
        return {"Authorization": f"Bearer {secret}"}
    if auth.scheme == "basic":
        encoded = base64.b64encode(secret.encode("utf-8")).decode("ascii")
        return {"Authorization": f"Basic {encoded}"}
    if auth.scheme == "header":
        hdr = auth.header_name.strip()
        if not hdr:
            raise ValueError("header_name must be non-empty for custom header auth.")
        return {hdr: secret}
    raise ValueError(f"Unsupported auth scheme: {auth.scheme}")


def _assert_safe_ip(ip_obj: Any, host: str, allow_private_net: bool) -> None:
    if ip_obj.is_link_local:
        raise ValueError(f"Blocked link-local SSRF IP: {host}")
    if not allow_private_net and (ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_reserved):
        raise ValueError(f"Blocked private/loopback IP without allow_private_net: {host}")


def validate_endpoint_url(
    endpoint_url: str,
    allow_private_net: bool = False,
    resolve_dns: bool = True,
) -> None:
    """Validates HTTP/HTTPS endpoint URL and enforces SSRF/metadata/DNS-rebinding protection."""
    if not isinstance(endpoint_url, str) or not endpoint_url.strip():
        raise ValueError("endpoint_url must be a non-empty HTTP/HTTPS URL.")
    parsed = urllib.parse.urlparse(endpoint_url.strip())
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"Unsupported URL scheme '{parsed.scheme}'; only http/https allowed.")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("endpoint_url is missing a hostname.")
    if host in ("metadata.google.internal", "169.254.169.254"):
        raise ValueError(f"Blocked metadata SSRF host: {host}")

    if host in ("localhost", "::1"):
        if not allow_private_net:
            raise ValueError(f"Blocked loopback host without allow_private_net: {host}")
        return

    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        if resolve_dns:
            try:
                infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
            except socket.gaierror:
                return
            for info in infos:
                addr = str(info[4][0]) if isinstance(info[4], tuple) and info[4] else ""
                if not addr:
                    continue
                try:
                    resolved_ip = ipaddress.ip_address(addr.split("%", 1)[0])
                except ValueError:
                    continue
                _assert_safe_ip(resolved_ip, host, allow_private_net)
        return

    _assert_safe_ip(ip_obj, host, allow_private_net)


def _record_matches_filters(
    rec: Dict[str, str],
    severity_filter: str,
    since_iso: str,
) -> bool:
    if severity_filter:
        rec_sev = str(rec.get("level") or rec.get("severity") or "").strip().upper()
        if rec_sev != severity_filter.strip().upper():
            return False
    if since_iso:
        rec_ts = str(rec.get("timestamp") or rec.get("ts") or "").strip()
        if not rec_ts or rec_ts < since_iso.strip():
            return False
    return True


def _query_local_jsonl(request: ObservabilityQueryInputDTO) -> ObservabilityQueryResultDTO:
    log_path = request.endpoint_url.strip() or DEFAULT_LOCAL_LOG
    if not os.path.isfile(log_path):
        return ObservabilityQueryResultDTO(
            backend="local_jsonl",
            success=True,
            matched_count=0,
            records=[],
        )

    needle = request.query.strip().lower()
    records: List[Dict[str, str]] = []
    with open(log_path, "r", encoding="utf-8", errors="replace") as fh:
        raw_lines = list(reversed(fh.readlines())) if request.newest_first else fh
        for raw_line in raw_lines:
            line = raw_line.strip()
            if not line or needle not in line.lower():
                continue
            try:
                parsed = json.loads(line)
                rec = (
                    {str(k): str(v) for k, v in parsed.items()}
                    if isinstance(parsed, dict)
                    else {"line": line}
                )
            except json.JSONDecodeError:
                rec = {"line": line}
            if not _record_matches_filters(rec, request.severity_filter, request.since_iso):
                continue
            records.append(rec)
            if len(records) >= request.limit:
                break

    return ObservabilityQueryResultDTO(
        backend="local_jsonl",
        success=True,
        matched_count=len(records),
        records=records,
    )


def _fetch_json(
    url: str,
    timeout_sec: float,
    auth_headers: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    headers = {"Accept": "application/json"}
    if auth_headers:
        headers.update(auth_headers)
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:  # validated scheme outbound HTTP client (owner:@TeeVee98 review:2027-06-30)  # nosec B310
        data = json.loads(resp.read().decode("utf-8"))
    return data if isinstance(data, dict) else {}


def _extract_promql_records(payload: Dict[str, Any], limit: int) -> List[Dict[str, str]]:
    raw_data = payload.get("data")
    data: Dict[str, Any] = raw_data if isinstance(raw_data, dict) else {}
    raw_items = data.get("result")
    items: List[Any] = raw_items if isinstance(raw_items, list) else []
    records: List[Dict[str, str]] = []
    for item in items[:limit]:
        if not isinstance(item, dict):
            continue
        raw_metric = item.get("metric")
        metric: Dict[str, Any] = raw_metric if isinstance(raw_metric, dict) else {}
        val = item.get("value")
        val_str = str(val[1]) if isinstance(val, list) and len(val) >= 2 else ""
        rec = {str(k): str(v) for k, v in metric.items()}
        rec["value"] = val_str
        records.append(rec)
    return records


def _extract_logql_records(payload: Dict[str, Any], limit: int) -> List[Dict[str, str]]:
    raw_data = payload.get("data")
    data: Dict[str, Any] = raw_data if isinstance(raw_data, dict) else {}
    raw_streams = data.get("result")
    streams: List[Any] = raw_streams if isinstance(raw_streams, list) else []
    records: List[Dict[str, str]] = []
    for stream in streams:
        if not isinstance(stream, dict):
            continue
        raw_labels = stream.get("stream")
        labels: Dict[str, Any] = raw_labels if isinstance(raw_labels, dict) else {}
        raw_values = stream.get("values")
        values: List[Any] = raw_values if isinstance(raw_values, list) else []
        for entry in values:
            if not isinstance(entry, list) or len(entry) < 2:
                continue
            rec = {str(k): str(v) for k, v in labels.items()}
            rec["timestamp"] = str(entry[0])
            rec["line"] = str(entry[1])
            records.append(rec)
            if len(records) >= limit:
                return records
    return records


def execute_observability_query(request: ObservabilityQueryInputDTO) -> ObservabilityQueryResultDTO:
    """Executes a bounded, read-only PromQL, LogQL, or local JSONL log query."""
    if not isinstance(request.query, str) or not request.query.strip():
        raise ValueError("query must be a non-empty string.")
    if request.limit <= 0:
        raise ValueError("limit must be a positive integer.")
    if request.timeout_sec <= 0.0:
        raise ValueError("timeout_sec must be positive.")

    if request.backend == "local_jsonl":
        return _query_local_jsonl(request)

    try:
        validate_endpoint_url(request.endpoint_url, allow_private_net=request.allow_private_net)
    except ValueError:
        return ObservabilityQueryResultDTO(
            backend=request.backend,
            success=False,
            matched_count=0,
            records=[],
            error_code="SSRF_BLOCKED",
        )

    base = request.endpoint_url.rstrip("/")
    if request.backend == "promql":
        qs = urllib.parse.urlencode({"query": request.query})
        url = f"{base}/api/v1/query?{qs}"
    elif request.backend == "logql":
        qs = urllib.parse.urlencode({"query": request.query, "limit": str(request.limit)})
        url = f"{base}/loki/api/v1/query_range?{qs}"
    else:
        raise ValueError(f"Unsupported observability backend: {request.backend}")

    auth_headers = resolve_auth_headers(request.auth)
    try:
        payload = _fetch_json(url, timeout_sec=request.timeout_sec, auth_headers=auth_headers)
    except (OSError, urllib.error.URLError, json.JSONDecodeError, ValueError):
        return ObservabilityQueryResultDTO(
            backend=request.backend,
            success=False,
            matched_count=0,
            records=[],
            error_code="QUERY_EXECUTION_ERROR",
        )

    records = (
        _extract_promql_records(payload, request.limit)
        if request.backend == "promql"
        else _extract_logql_records(payload, request.limit)
    )
    return ObservabilityQueryResultDTO(
        backend=request.backend,
        success=True,
        matched_count=len(records),
        records=records,
    )


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Read-Only PromQL, LogQL & Local JSONL Query Adapter")
    parser.add_argument("--backend", choices=["promql", "logql", "local_jsonl"], default="local_jsonl")
    parser.add_argument("--query", required=True, help="Query string (PromQL, LogQL, or log substring)")
    parser.add_argument("--endpoint", default="", help="HTTP endpoint URL or local JSONL path")
    parser.add_argument("--limit", type=int, default=50, help="Max records to return")
    parser.add_argument("--timeout", type=float, default=5.0, help="HTTP timeout in seconds")
    parser.add_argument("--allow-private-net", action="store_true", help="Allow localhost/private HTTP endpoints")
    parser.add_argument("--auth-scheme", choices=["none", "bearer", "basic", "header"], default="none")
    parser.add_argument("--auth-env", default="", help="Env var name holding auth token/credential")
    parser.add_argument("--auth-header", default="Authorization", help="Custom header name for auth-scheme=header")
    parser.add_argument("--severity", default="", help="Filter local JSONL records by level/severity")
    parser.add_argument("--since", default="", help="Filter local JSONL records with timestamp >= ISO prefix")
    parser.add_argument("--newest-first", action="store_true", help="Scan local JSONL from newest lines first")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    auth_spec = (
        ObservabilityAuthSpecDTO(
            scheme=args.auth_scheme,
            token_env_var=args.auth_env,
            header_name=args.auth_header,
        )
        if args.auth_scheme != "none"
        else None
    )
    req = ObservabilityQueryInputDTO(
        backend=args.backend,
        query=args.query,
        endpoint_url=args.endpoint,
        limit=args.limit,
        timeout_sec=args.timeout,
        allow_private_net=args.allow_private_net,
        auth=auth_spec,
        severity_filter=args.severity,
        since_iso=args.since,
        newest_first=args.newest_first,
    )
    res = execute_observability_query(req)
    if args.json:
        print(json.dumps(res.to_dict(), indent=2, ensure_ascii=False))
    else:
        print(f"[{res.backend}] success={res.success} matched={res.matched_count}")
    return 0 if res.success else 1


if __name__ == "__main__":
    sys.exit(main())
