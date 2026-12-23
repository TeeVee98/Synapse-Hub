#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/transpiler/trace_to_pom.py — Playwright Trace (.zip) & DevTools Recorder JSON to Clean POM
-------------------------------------------------------------------------------------------------
Converts recorded Playwright trace archives (.zip) and Chrome DevTools Recorder JSON sessions
into sanitized, Flat Architecture Clean POM Page Classes and E2E specs via Universal IR and
OmniEmitter, with built-in zip-slip/zip-bomb defense, PII redaction, and infer_linter gating.
"""

from __future__ import annotations

import argparse
import json
import os
import posixpath
import re
import io
import sys
import zipfile
from dataclasses import dataclass
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple
from urllib.parse import urlparse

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

from tools.lint import infer_linter
from tools.transpiler.omni_emitter import OmniEmitter, _to_pascal_ident, _to_prop_ident, escape_js
from tools.transpiler.traffic_session_converter import AUTH_HEADER_REGEX, TrafficConverter
from tools.transpiler.universal_ir import (
    ActionType,
    AssertionType,
    HermeticFixture,
    LocatorIR,
    LocatorStrategy,
    MethodIR,
    PageClassIR,
    ProjectIR,
    StepIR,
    TestCaseIR,
)

TraceInputFormat = Literal["auto", "playwright_zip", "devtools_json"]
EmitTargetFramework = Literal["playwright-ts", "playwright-python", "cypress-js"]

SUPPORTED_TARGETS: Tuple[str, ...] = ("playwright-ts", "playwright-python", "cypress-js")
MAX_TRACE_ZIP_BYTES: int = 50 * 1024 * 1024
MAX_TRACE_ZIP_ENTRIES: int = 2000
LOCATOR_PRIORITY_ORDER: Tuple[str, ...] = (
    "role",
    "test_id",
    "label",
    "placeholder",
    "text",
    "css",
    "xpath",
)

_PRIORITY_RANK: Dict[str, int] = {name: idx for idx, name in enumerate(LOCATOR_PRIORITY_ORDER)}

_SENSITIVE_FIELD_RE = re.compile(
    r"(?:password|passwd|passcode|secret|token|otp|cvv|cvc|pin|api[-_]?key|ssn|credit[-_]?card)",
    re.IGNORECASE,
)
_PW_ROLE_RE = re.compile(
    r"^(?:internal:)?role=([a-zA-Z0-9_-]+)(?:\[name=(['\"])(.*?)\2[iI]?\])?$"
)
_PW_TESTID_RE = re.compile(
    r"^(?:(?:internal:)?(?:attr|testid)=)?\[?data-(?:testid|test|cy)=(['\"])(.*?)\1\]?$",
    re.IGNORECASE,
)
_PW_LABEL_RE = re.compile(
    r"^(?:(?:internal:)?label=|\[aria-label=)(['\"]?)(.*?)\1\]?$",
    re.IGNORECASE,
)
_PW_PLACEHOLDER_RE = re.compile(
    r"^(?:(?:internal:)?placeholder=|\[placeholder=)(['\"]?)(.*?)\1\]?$",
    re.IGNORECASE,
)
_PW_TEXT_RE = re.compile(
    r"^(?:internal:)?text=(['\"]?)(.*?)\1[iI]?$",
    re.IGNORECASE,
)
_DEVTOOLS_ARIA_RE = re.compile(
    r"^aria/(.+?)(?:\[role=(['\"])([a-zA-Z0-9_-]+)\2\])?$"
)
_DEVTOOLS_XPATH_RE = re.compile(r"^(?:xpath//?|//)")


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


@dataclass(frozen=True)
class Trace2PomConfigDTO:
    input_path: str
    input_format: TraceInputFormat = "auto"
    target_framework: EmitTargetFramework = "playwright-ts"
    page_class_prefix: str = "Recorded"
    sanitize_pii: bool = True
    emit_network_stubs: bool = True
    run_lint_gate: bool = True


@dataclass(frozen=True)
class Trace2PomResultDTO:
    success: bool
    detected_format: str
    pages_generated: Tuple[str, ...]
    tests_generated: Tuple[str, ...]
    emitted_files: Dict[str, str]
    actions_captured: int
    noise_requests_filtered: int
    pii_redactions_applied: int
    lint_defects_count: int
    error_code: Optional[str] = None
    error_message: Optional[str] = None


def _is_sensitive_selector(candidates: Sequence[str]) -> bool:
    return any(bool(_SENSITIVE_FIELD_RE.search(c)) for c in candidates if c)


def _validate_zip_member_path(member_name: str) -> None:
    normalized = member_name.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise ValueError(f"ZIP_SLIP_DETECTED: Absolute path in archive: {member_name}")
    parts = [part for part in normalized.split("/") if part]
    if ".." in parts:
        raise ValueError(f"ZIP_SLIP_DETECTED: Path traversal entry in archive: {member_name}")
    collapsed = posixpath.normpath(normalized)
    if collapsed.startswith("../") or collapsed == "..":
        raise ValueError(f"ZIP_SLIP_DETECTED: Escaping path in archive: {member_name}")


def _extract_url_glob(raw_url: str) -> str:
    parsed = urlparse(raw_url)
    path = parsed.path or "/"
    return f"**{path}" if path.startswith("/") else f"**/{path}"


def detect_trace_format(input_path: str) -> Literal["playwright_zip", "devtools_json"]:
    """Inspects file magic/extension and structure to classify Playwright trace .zip vs DevTools Recorder JSON."""
    if not input_path or not os.path.isfile(input_path):
        raise FileNotFoundError(f"Trace input file not found: {input_path}")

    with open(input_path, "rb") as fh:
        magic = fh.read(4)

    lower_path = input_path.lower()
    if magic.startswith(b"PK\x03\x04") or lower_path.endswith(".zip"):
        if not zipfile.is_zipfile(input_path):
            raise ValueError(f"CORRUPT_ARCHIVE: File is not a valid ZIP archive: {input_path}")
        return "playwright_zip"

    try:
        with open(input_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"INVALID_SCHEMA: Unable to parse JSON trace: {exc}") from exc

    if isinstance(data, dict) and isinstance(data.get("steps"), list):
        return "devtools_json"
    raise ValueError("INVALID_SCHEMA: Unsupported trace format (expected Playwright .zip or DevTools Recorder JSON with 'steps' list)")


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


def _ingest_trace_zip_member(
    fname: str,
    raw_text: str,
    current_url: str,
    converter: TrafficConverter,
    sanitize_pii: bool,
    seen_stub_keys: set[Tuple[str, str]],
    events: List[TraceActionEventDTO],
    stubs: List[TraceNetworkStubDTO],
) -> Tuple[str, int, int]:
    noise_inc_total = 0
    redacted_total = 0
    records = _parse_ndjson_dicts(raw_text)
    if fname.endswith(".trace"):
        for entry in records:
            ev, current_url, redacted = _parse_playwright_trace_entry(entry, current_url, sanitize_pii)
            redacted_total += redacted
            if ev is not None:
                events.append(ev)
        return current_url, noise_inc_total, redacted_total

    for entry in records:
        stub, noise_inc, redacted = _parse_playwright_network_entry(
            entry, converter, sanitize_pii, seen_stub_keys
        )
        noise_inc_total += noise_inc
        redacted_total += redacted
        if stub is not None:
            stubs.append(stub)
    return current_url, noise_inc_total, redacted_total


def _parse_playwright_trace_zip_detailed(
    zip_path: str,
    sanitize_pii: bool = True,
) -> Tuple[List[TraceActionEventDTO], List[TraceNetworkStubDTO], int, int]:
    if not os.path.isfile(zip_path):
        raise FileNotFoundError(f"Trace archive not found: {zip_path}")

    try:
        zf_ctx = zipfile.ZipFile(zip_path, "r")
    except (zipfile.BadZipFile, OSError) as exc:
        raise ValueError(f"CORRUPT_ARCHIVE: Failed to open zip archive: {exc}") from exc

    events: List[TraceActionEventDTO] = []
    stubs: List[TraceNetworkStubDTO] = []
    noise_filtered = 0
    pii_redactions = 0
    converter = TrafficConverter(sanitize_pii=sanitize_pii)

    with zf_ctx as zf:
        infos = zf.infolist()
        if len(infos) > MAX_TRACE_ZIP_ENTRIES:
            raise ValueError(
                f"ARCHIVE_LIMIT_EXCEEDED: Archive contains {len(infos)} entries (limit {MAX_TRACE_ZIP_ENTRIES})"
            )

        total_uncompressed = 0
        for info in infos:
            _validate_zip_member_path(info.filename)
            total_uncompressed += max(0, int(info.file_size))
            if total_uncompressed > MAX_TRACE_ZIP_BYTES:
                raise ValueError(
                    f"ARCHIVE_LIMIT_EXCEEDED: Uncompressed size {total_uncompressed} exceeds limit {MAX_TRACE_ZIP_BYTES}"
                )

        current_url = "https://app.local/"
        seen_stub_keys: set[Tuple[str, str]] = set()

        for info in sorted(infos, key=lambda item: item.filename):
            fname = info.filename.lower()
            if not fname.endswith((".trace", ".network")):
                continue
            raw_text = zf.read(info.filename).decode("utf-8", errors="replace")
            current_url, noise_inc, redacted = _ingest_trace_zip_member(
                fname, raw_text, current_url, converter, sanitize_pii, seen_stub_keys, events, stubs
            )
            noise_filtered += noise_inc
            pii_redactions += redacted

    return events, stubs, noise_filtered, pii_redactions


def parse_playwright_trace_zip(zip_path: str) -> Tuple[List[TraceActionEventDTO], List[TraceNetworkStubDTO], int]:
    """Safely parses Playwright trace .zip NDJSON events enforcing zip-slip & size ceilings."""
    events, stubs, noise_filtered, _ = _parse_playwright_trace_zip_detailed(zip_path, sanitize_pii=True)
    return events, stubs, noise_filtered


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


def _parse_devtools_recorder_detailed(
    json_path: str,
    sanitize_pii: bool = True,
) -> Tuple[List[TraceActionEventDTO], List[TraceNetworkStubDTO], int, int]:
    if not os.path.isfile(json_path):
        raise FileNotFoundError(f"Recorder JSON not found: {json_path}")

    try:
        with open(json_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"INVALID_SCHEMA: Failed to read DevTools Recorder JSON: {exc}") from exc

    if not isinstance(data, dict) or not isinstance(data.get("steps"), list):
        raise ValueError("INVALID_SCHEMA: DevTools Recorder JSON must be an object with a 'steps' list")

    events: List[TraceActionEventDTO] = []
    current_url = "https://app.local/"
    pii_redactions = 0

    for idx, step in enumerate(data["steps"]):
        ev, current_url, redacted = _parse_devtools_step(step, idx, current_url, sanitize_pii)
        pii_redactions += redacted
        if ev is not None:
            events.append(ev)

    return events, [], 0, pii_redactions


def parse_devtools_recorder_json(json_path: str) -> Tuple[List[TraceActionEventDTO], List[TraceNetworkStubDTO], int]:
    """Parses Chrome DevTools Recorder JSON `steps` array into normalized TraceActionEventDTO records."""
    events, stubs, noise_filtered, _ = _parse_devtools_recorder_detailed(json_path, sanitize_pii=True)
    return events, stubs, noise_filtered


def _classify_single_candidate(raw_candidate: str) -> Tuple[str, LocatorStrategy, str]:
    cleaned = raw_candidate.strip()
    if cleaned.startswith("internal:"):
        cleaned = cleaned[len("internal:") :]

    m_role = _PW_ROLE_RE.match(cleaned)
    if m_role:
        role_name = m_role.group(1)
        acc_name = m_role.group(3) or ""
        return "role", LocatorStrategy.ROLE, f"{role_name}[name='{acc_name}']"

    m_aria = _DEVTOOLS_ARIA_RE.match(cleaned)
    if m_aria:
        acc_name = m_aria.group(1).strip()
        role_name = m_aria.group(3) or "button"
        return "role", LocatorStrategy.ROLE, f"{role_name}[name='{acc_name}']"

    m_testid = _PW_TESTID_RE.match(cleaned)
    if m_testid:
        return "test_id", LocatorStrategy.TEST_ID, m_testid.group(2)

    m_label = _PW_LABEL_RE.match(cleaned)
    if m_label and m_label.group(2):
        return "label", LocatorStrategy.LABEL, m_label.group(2)

    m_placeholder = _PW_PLACEHOLDER_RE.match(cleaned)
    if m_placeholder and m_placeholder.group(2):
        return "placeholder", LocatorStrategy.PLACEHOLDER, m_placeholder.group(2)

    m_text = _PW_TEXT_RE.match(cleaned)
    if m_text and m_text.group(2):
        return "text", LocatorStrategy.TEXT, m_text.group(2)

    if _DEVTOOLS_XPATH_RE.match(cleaned):
        xpath_val = cleaned[len("xpath") :] if cleaned.startswith("xpath") else cleaned
        return "xpath", LocatorStrategy.XPATH, xpath_val

    return "css", LocatorStrategy.CSS, cleaned


def rank_best_locator(candidates: Tuple[str, ...], element_index: int) -> LocatorIR:
    """Selects the highest-resilience semantic locator according to LOCATOR_PRIORITY_ORDER."""
    valid_candidates = [c.strip() for c in candidates if isinstance(c, str) and c.strip()]
    if not valid_candidates:
        return LocatorIR(
            name=f"elTarget{element_index}",
            strategy=LocatorStrategy.CSS,
            value="body",
            description="Fallback locator for empty selector candidates",
        )

    best_rank = len(LOCATOR_PRIORITY_ORDER) + 1
    best_strategy = LocatorStrategy.CSS
    best_value = valid_candidates[0]

    for cand in valid_candidates:
        key, strat, val = _classify_single_candidate(cand)
        rank = _PRIORITY_RANK.get(key, len(LOCATOR_PRIORITY_ORDER))
        if rank < best_rank:
            best_rank = rank
            best_strategy = strat
            best_value = val

    prop_name = _to_prop_ident(best_value, prefix="el")
    if prop_name == "el":
        prop_name = f"elTarget{element_index}"
    return LocatorIR(
        name=prop_name,
        strategy=best_strategy,
        value=best_value,
        description=f"Ranked semantic locator ({best_strategy.value})",
    )


def _derive_page_name(page_url: str, prefix: str) -> str:
    parsed = urlparse(page_url)
    segments = [seg for seg in parsed.path.split("/") if seg and not seg.isdigit()]
    route_token = _to_pascal_ident(segments[-1]) if segments else "Home"
    clean_prefix = _to_pascal_ident(prefix) if prefix else "Recorded"
    if route_token.lower().startswith(clean_prefix.lower()):
        base = route_token
    else:
        base = f"{clean_prefix}{route_token}"
    return base if base.endswith("Page") else f"{base}Page"


def _build_stub_fixture(stub: TraceNetworkStubDTO, idx: int, target_framework: str) -> HermeticFixture:
    escaped_body = escape_js(stub.sanitized_response_body)
    escaped_pattern = escape_js(stub.url_pattern)
    if target_framework == "playwright-python":
        snippet = (
            f"page.route('{escaped_pattern}', lambda route: route.fulfill("
            f"status={stub.status_code}, content_type='application/json', body='{escaped_body}'))"
        )
    elif target_framework == "cypress-js":
        snippet = (
            f"cy.intercept('{stub.method}', '{escaped_pattern}', "
            f"{{ statusCode: {stub.status_code}, body: '{escaped_body}' }});"
        )
    else:
        snippet = (
            f"await page.route('{escaped_pattern}', async (route) => {{\n"
            f"  await route.fulfill({{ status: {stub.status_code}, contentType: 'application/json', body: '{escaped_body}' }});\n"
            f"}});"
        )
    return HermeticFixture(
        variable_name=f"stubApi{idx}",
        fixture_type="synthetic_mock",
        seed_endpoint=stub.url_pattern,
        mock_data={"method": stub.method, "status": stub.status_code},
        code_snippet=snippet,
    )


def _verified_selector(raw: str, metadata: object) -> str:
    if not re.fullmatch(r"@?(?:f\d+:)?e\d+", raw, re.I):
        return raw
    if not isinstance(metadata, dict) or not metadata.get("selector"):
        raise ValueError("Missing stable reference locator")
    frames = metadata.get("frames", [])
    if not isinstance(frames, list) or (raw.startswith("@f") and not frames):
        raise ValueError("Missing frame locator")
    return " >> internal:control=enter-frame >> ".join([*frames, metadata["selector"]])


def convert_verified_session(
    rows: List[Dict[str, object]],
    recorded: Optional[List[TraceActionEventDTO]],
    config: Trace2PomConfigDTO,
) -> Dict[str, str]:
    """Align native trace actions with verified receipts, including assertions absent from Playwright traces."""
    events: List[TraceActionEventDTO] = []
    trace = iter(recorded or [])
    url = ""
    for row in rows:
        action = str(row["action"])
        raw = str(row["selector"])
        data = row["replay"]
        if not isinstance(data, dict):
            raise ValueError("Invalid action metadata")
        value = str(data["value"])
        if action == "type":
            action = "fill"
        if action == "goto" or (action == "tab_new" and (raw or value)):
            url = (raw or value) if action == "goto" else (value or raw)
        if recorded is not None and (action in ("goto", "click", "fill") or (action == "tab_new" and (raw or value))):
            native = next(trace, None)
            if native is None or native.action != ("goto" if action == "tab_new" else action):
                raise ValueError("Trace and verified actions diverged")
            if native.action == "goto":
                if native.page_url.rstrip("/") != url.rstrip("/"):
                    raise ValueError("Trace navigation mismatch")
                url = native.page_url
            else:
                selector = native.selector_candidates[0].removesuffix(" >> nth=0") if native.selector_candidates else ""
                expected = f'[data-synapse-ref="{raw.lower().lstrip("@")}"]' if data.get("locator") else raw
                if selector != expected:
                    raise ValueError("Trace selector mismatch")
                raw = raw if data.get("locator") else selector
        if not url:
            raise ValueError("Missing initial navigation")
        candidates: Tuple[str, ...] = ()
        if action == "assert_text":
            raw, value = ("body" if not value or raw in ("", "page") else raw), value or raw
        if action in ("click", "fill", "check", "uncheck", "press", "select", "hover", "wait_for",
                      "upload_file", "drag_drop", "assert_text") or (action == "scroll" and value == "into_view"):
            candidates = (_verified_selector(raw, data.get("locator")),)
        if action == "drag_drop":
            value = _verified_selector(value, data.get("destination"))
        if action == "assert_url":
            value = value or raw
        events.append(TraceActionEventDTO(action, url, candidates, value, raw_target=raw))
    if next(trace, None) is not None:
        raise ValueError("Unexpected extra trace action")
    project = build_project_ir_from_trace(events, [], config, verified=True)
    files = OmniEmitter.emit(project, config.target_framework)
    if _count_lint_defects(files):
        raise ValueError("Generated suite failed infer_linter")
    return files


def build_project_ir_from_trace(
    events: List[TraceActionEventDTO],
    stubs: List[TraceNetworkStubDTO],
    config: Trace2PomConfigDTO,
    *, verified: bool = False,
) -> ProjectIR:
    """Groups trace actions by URL route into Clean POM PageClassIR objects + TestCaseIR workflows."""
    pages_by_name: Dict[str, PageClassIR] = {}
    loc_keys_by_page: Dict[str, Dict[Tuple[LocatorStrategy, str], str]] = {}
    name_counts_by_page: Dict[str, Dict[str, int]] = {}
    test_steps: List[StepIR] = []

    for idx, ev in enumerate(events, start=1):
        page_name = _derive_page_name(events[0].page_url if verified else ev.page_url, config.page_class_prefix)
        if page_name not in pages_by_name:
            pages_by_name[page_name] = PageClassIR(
                name=page_name,
                base_class="BasePage",
                url=ev.page_url,
                description=f"Auto-synthesized Clean POM page for {ev.page_url}",
            )
            loc_keys_by_page[page_name] = {}
            name_counts_by_page[page_name] = {}

        page_ir = pages_by_name[page_name]
        if ev.action == "goto":
            test_steps.append(StepIR(action=ActionType.GOTO, value=ev.page_url, description=f"Navigate to {ev.page_url}"))
            continue

        if verified and not ev.selector_candidates:
            test_steps.append(StepIR(action=ActionType.CUSTOM_CALL, target=ev.raw_target,
                                     description=ev.action, value=ev.input_value))
            continue
        ranked = rank_best_locator(ev.selector_candidates, element_index=idx)
        loc_key = (ranked.strategy, ranked.value)
        existing_map = loc_keys_by_page[page_name]
        if loc_key in existing_map:
            prop_name = existing_map[loc_key]
        else:
            counts = name_counts_by_page[page_name]
            dup = counts.get(ranked.name, 0)
            counts[ranked.name] = dup + 1
            prop_name = f"{ranked.name}_{dup}" if dup else ranked.name
            page_ir.locators.append(
                LocatorIR(
                    name=prop_name,
                    strategy=ranked.strategy,
                    value=ranked.value,
                    description=ranked.description,
                )
            )
            existing_map[loc_key] = prop_name

        if verified:
            if ev.action == "drag_drop":
                page_ir.locators.append(LocatorIR(name=f"dropTarget{idx}", strategy=LocatorStrategy.CSS,
                                                  value=ev.input_value or ""))
            test_steps.append(StepIR(action=ActionType.CUSTOM_CALL, target=prop_name,
                                     description=ev.action, value=ev.input_value))
        elif ev.action == "fill":
            step_val = "REDACTED_SECRET" if (ev.is_sensitive and config.sanitize_pii) else (ev.input_value or "")
            step = StepIR(action=ActionType.FILL, target=prop_name, value=step_val, description=f"Fill {prop_name}")
            test_steps.append(step)
        elif ev.action == "click":
            step = StepIR(action=ActionType.CLICK, target=prop_name, description=f"Click {prop_name}")
            test_steps.append(step)

    if verified:
        return ProjectIR(name="VerifiedTraceFlow", source_language="trace", source_framework="verified-session",
                         pages=list(pages_by_name.values()), test_cases=[
                             TestCaseIR(id="TC_VERIFIED", title="Verified browser journey", steps=test_steps)
                         ])

    # Add workflow method stub per page and a web-first assertion to test case
    for page_ir in pages_by_name.values():
        method_steps: List[StepIR] = []
        if page_ir.url:
            method_steps.append(StepIR(action=ActionType.GOTO, value=page_ir.url))
        method_steps.append(StepIR(action=ActionType.ASSERT, assertion_type=AssertionType.URL_CONTAINS))
        page_ir.methods.append(
            MethodIR(
                name="verifyLoaded",
                steps=method_steps,
                description=f"Verifies {page_ir.name} is loaded with web-first assertion",
            )
        )

    test_steps.append(
        StepIR(
            action=ActionType.ASSERT,
            assertion_type=AssertionType.URL_CONTAINS,
            description="Verify recorded workflow completed cleanly",
        )
    )

    fixtures: List[HermeticFixture] = []
    if config.emit_network_stubs:
        for stub_idx, stub in enumerate(stubs, start=1):
            fixtures.append(_build_stub_fixture(stub, stub_idx, config.target_framework))

    project_name = f"{_to_pascal_ident(config.page_class_prefix)}TraceFlow"
    test_case = TestCaseIR(
        id="TC_TRACE_001",
        title=f"Recorded {config.page_class_prefix} User Journey",
        steps=test_steps,
        tags=["@trace2pom", "@clean-pom"],
        hermetic_fixtures=fixtures,
    )

    return ProjectIR(
        name=project_name,
        source_language="trace",
        source_framework="trace2pom",
        pages=list(pages_by_name.values()),
        test_cases=[test_case],
    )


def _count_lint_defects(emitted_files: Dict[str, str]) -> int:
    total_defects = 0
    for rel_path, content in emitted_files.items():
        if not rel_path.endswith((".ts", ".js", ".py")):
            continue
        if rel_path.startswith("helpers/"):
            continue
        report = infer_linter.analyze_script(rel_path, source_content=content)
        total_defects += len(report.get("defects", []))
    return total_defects


def _error_result(detected_format: str, error_code: str, message: str) -> Trace2PomResultDTO:
    return Trace2PomResultDTO(
        success=False,
        detected_format=detected_format,
        pages_generated=(),
        tests_generated=(),
        emitted_files={},
        actions_captured=0,
        noise_requests_filtered=0,
        pii_redactions_applied=0,
        lint_defects_count=0,
        error_code=error_code,
        error_message=message,
    )


def _classify_value_error_code(message: str, default_code: str) -> str:
    for prefix in ("ZIP_SLIP_DETECTED", "ARCHIVE_LIMIT_EXCEEDED", "CORRUPT_ARCHIVE", "INVALID_SCHEMA"):
        if prefix in message:
            return prefix
    return default_code


def convert_trace_to_pom(config: Trace2PomConfigDTO) -> Trace2PomResultDTO:
    """End-to-end deterministic converter: parse -> PII sanitize -> rank locators -> ProjectIR -> OmniEmitter -> lint gate."""
    if config.target_framework not in SUPPORTED_TARGETS:
        return _error_result(
            detected_format=config.input_format,
            error_code="UNSUPPORTED_TARGET",
            message=f"Unsupported target framework '{config.target_framework}'. Supported: {SUPPORTED_TARGETS}",
        )

    if not config.input_path or not os.path.isfile(config.input_path):
        return _error_result(
            detected_format=config.input_format,
            error_code="FILE_NOT_FOUND",
            message=f"Input trace file not found: {config.input_path}",
        )

    detected_format: str = config.input_format
    if config.input_format == "auto":
        try:
            detected_format = detect_trace_format(config.input_path)
        except FileNotFoundError as exc:
            return _error_result("auto", "FILE_NOT_FOUND", str(exc))
        except ValueError as exc:
            return _error_result("auto", _classify_value_error_code(str(exc), "INVALID_SCHEMA"), str(exc))

    try:
        if detected_format == "playwright_zip":
            events, stubs, noise_filtered, pii_redactions = _parse_playwright_trace_zip_detailed(
                config.input_path, sanitize_pii=config.sanitize_pii
            )
        elif detected_format == "devtools_json":
            events, stubs, noise_filtered, pii_redactions = _parse_devtools_recorder_detailed(
                config.input_path, sanitize_pii=config.sanitize_pii
            )
        else:
            return _error_result(detected_format, "INVALID_SCHEMA", f"Unsupported input format: {detected_format}")
    except FileNotFoundError as exc:
        return _error_result(detected_format, "FILE_NOT_FOUND", str(exc))
    except ValueError as exc:
        default_code = "CORRUPT_ARCHIVE" if detected_format == "playwright_zip" else "INVALID_SCHEMA"
        return _error_result(detected_format, _classify_value_error_code(str(exc), default_code), str(exc))

    if not events:
        return Trace2PomResultDTO(
            success=False,
            detected_format=detected_format,
            pages_generated=(),
            tests_generated=(),
            emitted_files={},
            actions_captured=0,
            noise_requests_filtered=noise_filtered,
            pii_redactions_applied=pii_redactions,
            lint_defects_count=0,
            error_code="EMPTY_TRACE",
            error_message="No actionable browser events found in trace input.",
        )

    project_ir = build_project_ir_from_trace(events, stubs, config)
    emitted_files = OmniEmitter.emit(project_ir, config.target_framework)
    normalized_files = {k: v.replace("\r\n", "\n") for k, v in sorted(emitted_files.items())}

    lint_defects = _count_lint_defects(normalized_files) if config.run_lint_gate else 0
    pages_generated = tuple(k for k in normalized_files if k.startswith("pages/"))
    tests_generated = tuple(k for k in normalized_files if k.startswith("tests/") or k.startswith("cypress/e2e/"))

    if config.run_lint_gate and lint_defects > 0:
        return Trace2PomResultDTO(
            success=False,
            detected_format=detected_format,
            pages_generated=pages_generated,
            tests_generated=tests_generated,
            emitted_files=normalized_files,
            actions_captured=len(events),
            noise_requests_filtered=noise_filtered,
            pii_redactions_applied=pii_redactions,
            lint_defects_count=lint_defects,
            error_code="LINT_GATE_FAILED",
            error_message=f"Generated code reported {lint_defects} static lint defect(s).",
        )

    return Trace2PomResultDTO(
        success=True,
        detected_format=detected_format,
        pages_generated=pages_generated,
        tests_generated=tests_generated,
        emitted_files=normalized_files,
        actions_captured=len(events),
        noise_requests_filtered=noise_filtered,
        pii_redactions_applied=pii_redactions,
        lint_defects_count=lint_defects,
    )


def _write_emitted_files(output_dir: str, emitted_files: Dict[str, str]) -> List[str]:
    base_dir = os.path.abspath(output_dir)
    written: List[str] = []
    for rel_path in sorted(emitted_files.keys()):
        _validate_zip_member_path(rel_path)
        dest_path = os.path.abspath(os.path.join(base_dir, rel_path))
        if not dest_path.startswith(base_dir + os.sep) and dest_path != base_dir:
            raise ValueError(f"ZIP_SLIP_DETECTED: Escaping output path: {rel_path}")
        os.makedirs(os.path.dirname(dest_path), exist_ok=True)
        with open(dest_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(emitted_files[rel_path])
        written.append(rel_path)
    return written


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Convert Playwright Trace (.zip) or Chrome DevTools Recorder JSON into Clean POM code."
    )
    parser.add_argument("--input", required=True, help="Path to Playwright trace .zip or DevTools Recorder .json file")
    parser.add_argument(
        "--format",
        choices=("auto", "playwright_zip", "devtools_json"),
        default="auto",
        help="Input trace format (default: auto)",
    )
    parser.add_argument(
        "--target",
        choices=SUPPORTED_TARGETS,
        default="playwright-ts",
        help="Target framework for OmniEmitter code generation (default: playwright-ts)",
    )
    parser.add_argument("--prefix", default="Recorded", help="Page Class name prefix (default: Recorded)")
    parser.add_argument("--output-dir", default=None, help="Directory to write generated Page Classes and tests")
    parser.add_argument("--no-sanitize-pii", action="store_true", help="Disable PII/credential redaction")
    parser.add_argument("--no-stubs", action="store_true", help="Disable network route stub synthesis")
    parser.add_argument("--no-lint-gate", action="store_true", help="Skip post-emit infer_linter validation")
    parser.add_argument("--gate", action="store_true", help="Exit non-zero if conversion or lint gate fails")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit structured JSON output")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    config = Trace2PomConfigDTO(
        input_path=args.input,
        input_format=args.format,
        target_framework=args.target,
        page_class_prefix=args.prefix,
        sanitize_pii=not args.no_sanitize_pii,
        emit_network_stubs=not args.no_stubs,
        run_lint_gate=not args.no_lint_gate,
    )
    result = convert_trace_to_pom(config)

    written_files: List[str] = []
    if result.success and args.output_dir:
        written_files = _write_emitted_files(args.output_dir, result.emitted_files)

    payload = {
        "success": result.success,
        "detected_format": result.detected_format,
        "pages_generated": list(result.pages_generated),
        "tests_generated": list(result.tests_generated),
        "actions_captured": result.actions_captured,
        "noise_requests_filtered": result.noise_requests_filtered,
        "pii_redactions_applied": result.pii_redactions_applied,
        "lint_defects_count": result.lint_defects_count,
        "written_files": written_files,
        "error_code": result.error_code,
        "error_message": result.error_message,
    }

    if args.as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        if result.success:
            print(
                f"[trace2pom] OK ({result.detected_format} -> {args.target}): "
                f"{len(result.pages_generated)} page(s), {len(result.tests_generated)} test(s), "
                f"{result.actions_captured} action(s), {result.noise_requests_filtered} noise filtered, "
                f"{result.pii_redactions_applied} PII redacted, {result.lint_defects_count} lint defects."
            )
        else:
            print(f"[trace2pom] FAILED ({result.error_code}): {result.error_message}", file=sys.stderr)

    if not result.success:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
