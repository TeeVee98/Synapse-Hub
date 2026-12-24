#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Pure Playwright Trace and Chrome DevTools Recorder entry parser helpers."""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

from tools.transpiler.traffic_session_converter import AUTH_HEADER_REGEX, TrafficConverter

_SENSITIVE_FIELD_RE = re.compile(
    r"(?:password|passwd|passcode|secret|token|otp|cvv|cvc|pin|api[-_]?key|ssn|credit[-_]?card)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TraceActionEventDTO:
    action: str
    page_url: str
    selector_candidates: Tuple[str, ...]
    input_value: Optional[str] = None
    timestamp_ms: float = 0.0
    is_sensitive: bool = False
    raw_target: str = ""


@dataclass(frozen=True)
class TraceNetworkStubDTO:
    method: str
    url_pattern: str
    status_code: int
    sanitized_response_body: str


def _is_sensitive_selector(candidates: Sequence[str]) -> bool:
    return any(bool(_SENSITIVE_FIELD_RE.search(c)) for c in candidates if c)


def _extract_url_glob(raw_url: str) -> str:
    parsed = urlparse(raw_url)
    path = parsed.path or "/"
    return f"**{path}" if path.startswith("/") else f"**/{path}"


def _parse_ndjson_dicts(raw_text: str) -> List[Dict[str, object]]:
    records: List[Dict[str, object]] = []
    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(entry, dict):
            records.append(entry)
    return records


def _parse_playwright_trace_entry(
    entry: Dict[str, Any],
    current_url: str,
    sanitize_pii: bool,
) -> Tuple[Optional[TraceActionEventDTO], str, int]:
    if entry.get("type") != "before":
        return None, current_url, 0

    api_name = str(entry.get("apiName") or entry.get("method") or "").lower()
    raw_params = entry.get("params")
    params: Dict[str, Any] = raw_params if isinstance(raw_params, dict) else {}
    wall_time = float(entry.get("wallTime", 0.0) or 0.0)

    if api_name.endswith(".goto") or api_name == "goto":
        url = str(params.get("url") or "").strip()
        if not url:
            return None, current_url, 0
        return (
            TraceActionEventDTO(action="goto", page_url=url, selector_candidates=(), timestamp_ms=wall_time),
            url,
            0,
        )

    if api_name.endswith(".fill") or api_name.endswith(".type") or api_name in ("fill", "type"):
        selector = str(params.get("selector") or "").strip()
        raw_val = params.get("value")
        if raw_val is None:
            raw_val = params.get("text", "")
        candidates = (selector,) if selector else ()
        sensitive = _is_sensitive_selector(candidates)
        redacted = 1 if (sensitive and sanitize_pii) else 0
        stored_val = "REDACTED_SECRET" if redacted else str(raw_val)
        return (
            TraceActionEventDTO(
                action="fill",
                page_url=current_url,
                selector_candidates=candidates,
                input_value=stored_val,
                timestamp_ms=wall_time,
                is_sensitive=sensitive,
            ),
            current_url,
            redacted,
        )

    if api_name.endswith(".click") or api_name.endswith(".dblclick") or api_name in ("click", "dblclick"):
        selector = str(params.get("selector") or "").strip()
        candidates = (selector,) if selector else ()
        return (
            TraceActionEventDTO(
                action="click",
                page_url=current_url,
                selector_candidates=candidates,
                timestamp_ms=wall_time,
            ),
            current_url,
            0,
        )

    return None, current_url, 0


def _count_redacted_headers(headers: object, sanitize_pii: bool) -> int:
    if not sanitize_pii or not isinstance(headers, list):
        return 0
    count = 0
    for hdr in headers:
        if not isinstance(hdr, dict):
            continue
        h_name = str(hdr.get("name") or "").lower()
        h_val = str(hdr.get("value") or "")
        if h_name in ("authorization", "cookie", "x-api-key") or AUTH_HEADER_REGEX.match(h_val):
            count += 1
    return count


def _parse_playwright_network_entry(
    entry: Dict[str, Any],
    converter: TrafficConverter,
    sanitize_pii: bool,
    seen_stub_keys: set[Tuple[str, str]],
) -> Tuple[Optional[TraceNetworkStubDTO], int, int]:
    if entry.get("type") != "resource-snapshot":
        return None, 0, 0

    raw_snapshot = entry.get("snapshot")
    snapshot: Dict[str, Any] = raw_snapshot if isinstance(raw_snapshot, dict) else {}
    raw_req = snapshot.get("request")
    req: Dict[str, Any] = raw_req if isinstance(raw_req, dict) else {}
    raw_resp = snapshot.get("response")
    resp: Dict[str, Any] = raw_resp if isinstance(raw_resp, dict) else {}
    url = str(req.get("url") or "").strip()
    if not url:
        return None, 0, 0
    if converter.is_static_or_tracking(url):
        return None, 1, 0

    redactions = _count_redacted_headers(req.get("headers"), sanitize_pii)
    raw_content = resp.get("content")
    content: Dict[str, Any] = raw_content if isinstance(raw_content, dict) else {}
    raw_body = str(content.get("text") or "{}")
    sanitized_body = converter.sanitize_payload(raw_body) if sanitize_pii else raw_body
    if sanitized_body != raw_body:
        redactions += 1

    method = str(req.get("method") or "GET").upper()
    status_code = int(resp.get("status") or 200)
    url_glob = _extract_url_glob(url)
    stub_key = (method, url_glob)
    if stub_key in seen_stub_keys:
        return None, 0, redactions

    seen_stub_keys.add(stub_key)
    stub = TraceNetworkStubDTO(
        method=method,
        url_pattern=url_glob,
        status_code=status_code,
        sanitized_response_body=sanitized_body,
    )
    return stub, 0, redactions


def _flatten_devtools_selectors(raw_selectors: object) -> Tuple[str, ...]:
    if not isinstance(raw_selectors, list):
        return ()
    flattened: List[str] = []
    for item in raw_selectors:
        if isinstance(item, str) and item.strip():
            flattened.append(item.strip())
        elif isinstance(item, list):
            parts = [str(sub).strip() for sub in item if isinstance(sub, str) and sub.strip()]
            if parts:
                flattened.append(" >> ".join(parts))
    return tuple(flattened)


def _parse_devtools_step(
    step: object,
    idx: int,
    current_url: str,
    sanitize_pii: bool,
) -> Tuple[Optional[TraceActionEventDTO], str, int]:
    if not isinstance(step, dict):
        return None, current_url, 0

    step_type = str(step.get("type") or "").lower()
    ts = float(idx * 100)

    if step_type == "navigate":
        url = str(step.get("url") or "").strip()
        if not url:
            return None, current_url, 0
        return TraceActionEventDTO(action="goto", page_url=url, selector_candidates=(), timestamp_ms=ts), url, 0

    if step_type in ("click", "doubleclick"):
        candidates = _flatten_devtools_selectors(step.get("selectors"))
        return (
            TraceActionEventDTO(action="click", page_url=current_url, selector_candidates=candidates, timestamp_ms=ts),
            current_url,
            0,
        )

    if step_type == "change":
        candidates = _flatten_devtools_selectors(step.get("selectors"))
        sensitive = _is_sensitive_selector(candidates)
        redacted = 1 if (sensitive and sanitize_pii) else 0
        stored_val = "REDACTED_SECRET" if redacted else str(step.get("value") or "")
        return (
            TraceActionEventDTO(
                action="fill",
                page_url=current_url,
                selector_candidates=candidates,
                input_value=stored_val,
                timestamp_ms=ts,
                is_sensitive=sensitive,
            ),
            current_url,
            redacted,
        )

    return None, current_url, 0
