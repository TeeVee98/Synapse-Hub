# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Normalize JUnit evidence before recording a QA verdict."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
import hashlib
import hmac
import json
import math
from pathlib import Path
import re
from typing import Any
from xml.etree.ElementTree import Element

from tools.core.safe_xml import ParseError, safe_fromstring
from tools.orchestration.qa_case import (
    parse_playwright_case,
    parse_pytest_node_id,
    sanitize_display_name,
    split_test_name,
)

MAX_XML_BYTES = 8 * 1024 * 1024
_MAX_DURATION_MS = 86_400_000
_ERROR_KIND_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
_RETRY_CHILD_TAGS = frozenset({"flakyFailure", "flakyError", "rerunFailure", "rerunError"})
_OUTCOME_TAGS = frozenset({"failure", "error", "skipped"})
_CASE_META_TAGS = frozenset({"system-out", "system-err", "properties"})
_RETRY_PROP_NAMES = frozenset({"retry", "attempt", "rerun"})
_REPEAT_PROP_NAMES = frozenset({"repeat", "repeat_index", "repeat-index", "iteration"})

ALLOWED_EXCEPTION_FAMILIES = frozenset({
    "AssertionError",
    "TimeoutError",
    "LocatorError",
    "ClickInterceptedError",
    "NetworkError",
    "HttpServerError",
    "HttpClientError",
    "DatabaseError",
    "FixtureError",
    "DataError",
    "KeyError",
    "ValueError",
    "TypeError",
    "AttributeError",
    "ZeroDivisionError",
    "PermissionError",
    "ResourceError",
    "RunnerError",
    "SyntaxOrImportError",
    "unknown",
})
ALLOWED_ENV_HEALTH = frozenset({
    "ok",
    "http_5xx",
    "http_4xx",
    "network_error",
    "timeout",
    "db_unavailable",
    "permission_denied",
    "resource_exhausted",
    "runner_error",
    "unknown",
})
_FAMILY_EXACT_MAP = {
    "assertionerror": "AssertionError",
    "assertequals": "AssertionError",
    "timeouterror": "TimeoutError",
    "readtimeout": "TimeoutError",
    "connecttimeout": "TimeoutError",
    "locatorerror": "LocatorError",
    "nosuchelementexception": "LocatorError",
    "staleelementreferenceexception": "LocatorError",
    "clickinterceptederror": "ClickInterceptedError",
    "elementclickinterceptedexception": "ClickInterceptedError",
    "connectionerror": "NetworkError",
    "connectionrefusederror": "NetworkError",
    "connectionreseterror": "NetworkError",
    "networkerror": "NetworkError",
    "keyerror": "KeyError",
    "indexerror": "DataError",
    "valueerror": "ValueError",
    "jsondecodeerror": "DataError",
    "typeerror": "TypeError",
    "attributeerror": "AttributeError",
    "zerodivisionerror": "ZeroDivisionError",
    "permissionerror": "PermissionError",
    "memoryerror": "ResourceError",
    "oserror": "ResourceError",
    "syntaxerror": "SyntaxOrImportError",
    "importerror": "SyntaxOrImportError",
    "modulenotfounderror": "SyntaxOrImportError",
    "operationalerror": "DatabaseError",
    "databaseerror": "DatabaseError",
    "integrityerror": "DatabaseError",
}
_SAFE_ENV_RE = re.compile(r"^[A-Za-z0-9_.:/-]{1,64}$")
_SAFE_IDENT_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_UUID_RE = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
_ISO_TS_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?\b")
_HEX_RE = re.compile(r"\b0x[0-9a-fA-F]+\b")
_HEX_TOKEN_RE = re.compile(r"\b[0-9a-fA-F]{12,}\b")
_NUM_RE = re.compile(r"\b\d{4,}\b")
_PY_FRAME_RE = re.compile(r'File "([^"\n]+)", line \d+, in ([A-Za-z_][A-Za-z0-9_.]*)')
_JS_FRAME_RE = re.compile(r"\bat\s+([A-Za-z_$][A-Za-z0-9_$.]*)\s*\(([^()\n]+?):\d+(?::\d+)?\)")
_LOCATOR_RE = re.compile(r"""(?:locator|getByTestId|getByRole|getByLabel|getByText|get_by_test_id|get_by_role|get_by_label|get_by_text)\(\s*['"]([^'"]{1,160})['"]""")
_HTTP_REQ_RE = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+(?:https?://[^\s/]+)?(/[^?\s#\"'<>]{1,160})(?:[?#][^\s\"'<>]*)?\s+(?:status\s+)?([1-5]\d\d)\b", re.I)
_HTTP_STATUS_ONLY_RE = re.compile(r"\b(?:http|status)\s*[:=]?\s*([45]\d\d)\b", re.I)
_PATH_ID_SEG_RE = re.compile(r"^(?:\d+|[0-9a-fA-F]{8}-[0-9a-fA-F-]{27}|[0-9a-fA-F]{16,})$")
_SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_NOISE_PATH_PARTS = frozenset({"src", "tests", "test", "app", "lib", "pkg", "pages", "specs", "e2e", "unit", "integration", "api", "service", "services"})
_MAX_COMPONENT_LEN = 48


@dataclass(frozen=True)
class CaseAttempt:
    """Normalized immutable record for one test case attempt."""

    case_id: str
    attempt: int
    outcome: str
    duration_ms: int | None


@dataclass(frozen=True)
class FailureSignal:
    """Allowlisted, redacted diagnostic signal safe to persist and cluster."""

    case_id: str
    family: str
    frame_hash: str
    env: str
    frame_token: str = "unknown"
    locator_fingerprint: str = "unknown"
    env_health: str = "unknown"
    request_signature: str = "unknown"
    assertion_signature: str = "unknown"
    step_token: str = "unknown"
    component: str = "unknown"


class _DuplicateCaseError(ValueError):
    """Raised when indistinguishable duplicate test cases appear without retry metadata."""


def _consistent(suite: Element) -> bool:
    expected = {"tests": "testcase", "errors": "error", "failures": "failure", "skipped": "skipped"}
    return all(int(suite.attrib[key]) == sum(1 for _ in suite.iter(tag))
               for key, tag in expected.items() if key in suite.attrib)


def _validate_structure(root: Element, *, allow_retry_tags: bool = False) -> None:
    if root.tag not in ("testsuite", "testsuites"):
        raise ValueError("Unexpected report format")
    allowed_case_children = _OUTCOME_TAGS | _CASE_META_TAGS | (_RETRY_CHILD_TAGS if allow_retry_tags else frozenset())
    for parent in root.iter():
        for node in parent:
            if node.tag == "testcase" and parent.tag != "testsuite":
                raise ValueError("Test case outside a suite")
            if node.tag in _OUTCOME_TAGS and parent.tag != "testcase":
                raise ValueError("Outcome outside a test case")
            if parent.tag == "testcase" and node.tag not in allowed_case_children:
                raise ValueError("Unknown test outcome")


def _case(node: Element) -> dict[str, str]:
    name = node.get("name", "").partition("[")[0].strip()
    if not name or not name.isprintable():
        raise ValueError("Missing test identity")
    if node.find("failure") is not None or node.find("error") is not None:
        status = "failed"
    else:
        status = "skipped" if node.find("skipped") is not None else "passed"
    return {"name": sanitize_display_name(name, kind="case"), "status": status}


def summarize(xml: bytes, code: int) -> dict[str, Any]:
    """Only a complete, consistent suite with a clean exit can pass."""
    try:
        root = safe_fromstring(xml)
        _validate_structure(root)
        cases = [_case(node) for node in root.iter("testcase")]
        consistent = all(_consistent(node) for node in root.iter() if node.tag in ("testsuite", "testsuites"))
    except (ValueError, ParseError, LookupError):
        return {"status": "blocked", "cases": []}
    states = {row["status"] for row in cases}
    if "failed" in states:
        status = "failed"
    elif code == 0 and consistent and states == {"passed"}:
        status = "passed"
    else:
        status = "blocked"
    return {"status": status, "cases": cases}


def _parse_duration_ms(raw: str | None) -> int | None:
    if raw is None or not raw.strip():
        return None
    val = float(raw.strip())
    if not math.isfinite(val) or val < 0:
        raise ValueError("Invalid JUnit duration")
    ms = round(val * 1000)
    if ms > _MAX_DURATION_MS:
        raise ValueError("JUnit duration exceeds allowed bound")
    return ms


def _sanitize_error_kind(node: Element | None) -> str:
    if node is None:
        return ""
    raw = (node.get("type") or "").strip()
    return raw if _ERROR_KIND_RE.fullmatch(raw) else ""


def _has_retry_property(node: Element) -> bool:
    for prop in node.findall("properties/property"):
        prop_name = (prop.get("name") or "").strip().lower()
        prop_val = (prop.get("value") or "").strip()
        if prop_name in _RETRY_PROP_NAMES and prop_val:
            return True
    return False


def _iter_suite_cases(root: Element) -> list[tuple[tuple[str, ...], Element]]:
    collected: list[tuple[tuple[str, ...], Element]] = []

    def walk(node: Element, chain: tuple[str, ...]) -> None:
        if node.tag == "testsuite":
            suite_name = (node.get("name") or "").strip()
            next_chain = (*chain, suite_name) if suite_name else chain
            for child in node:
                if child.tag == "testcase":
                    collected.append((next_chain, child))
                elif child.tag == "testsuite":
                    walk(child, next_chain)
        else:
            for child in node:
                if child.tag == "testsuite":
                    walk(child, chain)

    walk(root, ())
    return collected


def _parse_repeat_value(raw: str) -> int:
    cleaned = raw.strip()
    if not cleaned or not cleaned.isascii() or not cleaned.isdigit():
        raise ValueError("Invalid repeat_index value")
    return int(cleaned)


def _extract_repeat_index(node: Element) -> int:
    for attr in ("repeat", "repeat_index", "repeat-index", "iteration"):
        if attr in node.attrib:
            return _parse_repeat_value(node.attrib[attr])
    for prop in node.findall("properties/property"):
        prop_name = (prop.get("name") or "").strip().lower()
        if prop_name in _REPEAT_PROP_NAMES:
            return _parse_repeat_value(prop.get("value") or "")
    return 0


def _build_identity(
    *,
    project: str,
    engine: str,
    file_path: str,
    suite_chain: tuple[str, ...],
    node: Element,
    secret: bytes,
    aliases: dict[str, str] | None,
) -> Any:
    raw_name = node.get("name", "")
    classname = (node.get("classname") or "").strip()
    repeat_index = _extract_repeat_index(node)
    if engine == "pytest":
        suite_label = classname or " > ".join(suite_chain)
        return parse_pytest_node_id(
            project=project,
            file_path=file_path,
            classname=suite_label,
            raw_name=raw_name,
            repeat_index=repeat_index,
            secret=secret,
            aliases=aliases,
        )
    parts = list(suite_chain)
    if classname and classname not in parts:
        parts.append(classname)
    pw_title, pw_param = split_test_name(raw_name)
    return parse_playwright_case(
        project=project,
        file_path=file_path,
        suite=" > ".join(parts),
        title=pw_title,
        raw_param=pw_param,
        repeat_index=repeat_index,
        secret=secret,
        aliases=aliases,
    )


def _node_outcome(node: Element) -> tuple[str, str]:
    failure = node.find("failure")
    error = node.find("error")
    if failure is not None or error is not None:
        primary = failure if failure is not None else error
        return "failed", _sanitize_error_kind(primary)
    if node.find("skipped") is not None:
        return "skipped", ""
    return "passed", ""


def normalize_volatile_tokens(text: str) -> str:
    """Replace UUIDs, timestamps, hex pointers and long numeric IDs with stable tokens."""
    if not isinstance(text, str) or not text:
        return ""
    cleaned = _UUID_RE.sub("<uuid>", text)
    cleaned = _ISO_TS_RE.sub("<ts>", cleaned)
    cleaned = _HEX_RE.sub("<hex>", cleaned)
    cleaned = _HEX_TOKEN_RE.sub("<hex>", cleaned)
    return _NUM_RE.sub("<id>", cleaned)


def _normalize_frame_path(raw_path: str, project_root: Path | None) -> str:
    norm = raw_path.replace("\\", "/").strip()
    if project_root is not None:
        root_norm = str(project_root).replace("\\", "/").rstrip("/")
        if norm.lower().startswith(root_norm.lower() + "/"):
            norm = norm[len(root_norm) + 1:]
    if norm.startswith("/") or re.match(r"^[A-Za-z]:/", norm):
        return norm.rsplit("/", 1)[-1]
    parts = [p for p in norm.split("/") if p not in ("", ".")]
    if ".." in parts:
        return parts[-1] if parts else "unknown"
    return "/".join(parts) if parts else "unknown"


def _extract_frame(trace_text: str, project_root: Path | None) -> tuple[str, str]:
    frames: list[tuple[str, str]] = []
    for match in _PY_FRAME_RE.finditer(trace_text):
        rel = _normalize_frame_path(match.group(1), project_root)
        func = match.group(2)
        if _SAFE_IDENT_RE.fullmatch(func):
            frames.append((rel, func))
    if not frames:
        for match in _JS_FRAME_RE.finditer(trace_text):
            func = match.group(1)
            rel = _normalize_frame_path(match.group(2), project_root)
            if _SAFE_IDENT_RE.fullmatch(func):
                frames.append((rel, func))
    if not frames:
        return "unknown", "unknown"
    rel, func = frames[-1]
    return f"{rel}:{func}", func


def _infer_family(error_type: str, text_lower: str, exit_code: int) -> str:
    clean_type = error_type.strip().rsplit(".", 1)[-1].lower()
    if clean_type in _FAMILY_EXACT_MAP:
        return _FAMILY_EXACT_MAP[clean_type]
    if exit_code in (2, 3, 4, 5) or "usage error" in text_lower:
        return "RunnerError"
    rules = (
        (("click intercepted", "intercepted by", "obscures", "not clickable"), "ClickInterceptedError"),
        (("waiting for locator", "locator.", "getby", "no such element", "stale element"), "LocatorError"),
        (("timeout", "timed out", "waitfor"), "TimeoutError"),
        (("econnrefused", "connection refused", "net::err", "dns", "econnreset", "network error"), "NetworkError"),
        (("deadlock", "postgres", "sqlite", "mysql", "database", "db_unavailable"), "DatabaseError"),
        (("fixture", "conftest", "setup failed"), "FixtureError"),
        (("seed data", "invalid schema", "malformed json", "missing fixture data", "test data"), "DataError"),
        (("no space left", "out of memory", "oom", "resource exhausted"), "ResourceError"),
        (("permission denied", "access denied", "unauthorized", "forbidden"), "PermissionError"),
        (("modulenotfounderror", "importerror", "syntaxerror"), "SyntaxOrImportError"),
        (("http 5", "500", "502", "503", "504", "server error"), "HttpServerError"),
        (("http 4", "400", "401", "403", "404", "422", "429"), "HttpClientError"),
        (("assertionerror", "assert ", "expect(", "tobevisible", "tohavetext"), "AssertionError"),
    )
    for needles, family in rules:
        if any(needle in text_lower for needle in needles):
            return family
    return "unknown"


def _infer_env_health(family: str, text_lower: str, req_sig: str) -> str:
    if req_sig.endswith((" 500", " 502", " 503", " 504")) or family == "HttpServerError":
        return "http_5xx"
    if req_sig.endswith((" 400", " 401", " 403", " 404", " 422", " 429")) or family == "HttpClientError":
        return "http_4xx"
    if family == "NetworkError":
        return "network_error"
    if family == "DatabaseError":
        return "db_unavailable"
    if family == "TimeoutError" or "timed out" in text_lower:
        return "timeout"
    if family == "PermissionError":
        return "permission_denied"
    if family == "ResourceError":
        return "resource_exhausted"
    if family == "RunnerError":
        return "runner_error"
    return "ok" if family in ("AssertionError", "LocatorError", "ClickInterceptedError") else "unknown"


def _extract_request_signature(text: str) -> str:
    match = _HTTP_REQ_RE.search(text)
    if match:
        method = match.group(1).upper()
        raw_path = match.group(2)
        status = match.group(3)
        norm_segs: list[str] = []
        for seg in raw_path.split("/"):
            if not seg:
                continue
            if _PATH_ID_SEG_RE.fullmatch(seg):
                norm_segs.append(":id")
            elif _SAFE_SEGMENT_RE.fullmatch(seg):
                norm_segs.append(seg.lower())
            else:
                norm_segs.append(":seg")
        return f"{method} /{'/'.join(norm_segs[:6])} {status}"
    status_match = _HTTP_STATUS_ONLY_RE.search(text)
    if status_match:
        return f"HTTP {status_match.group(1)}"
    return "unknown"


def _extract_locator_fingerprint(text: str, secret: bytes) -> str:
    match = _LOCATOR_RE.search(text)
    if not match:
        return "unknown"
    normalized = normalize_volatile_tokens(match.group(1)).strip().lower()
    key = bytes(secret) if secret else b"synapse-signal-default"
    digest = hmac.new(key, normalized.encode("utf-8"), hashlib.sha256).hexdigest()[:16]
    return f"loc:{digest}"


def _extract_assertion_signature(family: str, text_lower: str) -> str:
    if "status" in text_lower and any(code in text_lower for code in ("200", "400", "401", "403", "404", "500", "502", "503")):
        return "status_mismatch"
    if "tobevisible" in text_lower or "visible" in text_lower:
        return "visibility_mismatch"
    if "tohavetext" in text_lower or "text mismatch" in text_lower:
        return "text_mismatch"
    if family == "KeyError" or "keyerror" in text_lower:
        return "missing_key"
    if family == "AssertionError" or "assert " in text_lower or "!=" in text_lower or "==" in text_lower:
        return "equality_mismatch"
    return "unknown"


def _infer_component(file_path: str, frame_token: str) -> str:
    source = frame_token.split(":", 1)[0] if frame_token != "unknown" else file_path
    norm = source.replace("\\", "/").strip()
    if not norm or norm.startswith("/") or ".." in norm.split("/"):
        return "unknown"
    parts = [p for p in norm.split("/") if p and p != "."]
    for part in parts[:-1]:
        low = part.lower()
        if low not in _NOISE_PATH_PARTS and _SAFE_SEGMENT_RE.fullmatch(low):
            return low[:_MAX_COMPONENT_LEN]
    if parts:
        stem = parts[-1].split(".", 1)[0].lower()
        stem = re.sub(r"^(?:test_|spec_)|(?:_test|_spec|\.spec)$", "", stem)
        if stem and _SAFE_SEGMENT_RE.fullmatch(stem):
            return stem[:_MAX_COMPONENT_LEN]
    return "unknown"


def extract_failure_signal(
    *,
    case_id: str,
    file_path: str,
    env: str,
    error_type: str = "",
    message: str = "",
    trace_text: str = "",
    exit_code: int = 0,
    secret: bytes = b"",
    project_root: Path | None = None,
) -> FailureSignal:
    """Extract a strictly allowlisted, redacted FailureSignal without keeping raw payloads."""
    combined = "\n".join(part for part in (message, trace_text) if part)
    text_lower = combined.lower()
    clean_env = env.strip() if isinstance(env, str) and _SAFE_ENV_RE.fullmatch(env.strip()) else "unknown"
    frame_token, step_token = _extract_frame(combined, project_root)
    family = _infer_family(error_type, text_lower, exit_code)
    req_sig = _extract_request_signature(combined)
    env_health = _infer_env_health(family, text_lower, req_sig)
    locator_fp = _extract_locator_fingerprint(combined, secret)
    assertion_sig = _extract_assertion_signature(family, text_lower)
    component = _infer_component(file_path, frame_token)
    hash_seed = f"{family}|{frame_token}|{step_token}|{component}|{assertion_sig}"
    frame_hash = hashlib.sha256(hash_seed.encode("utf-8")).hexdigest()[:16]
    return FailureSignal(
        case_id=str(case_id),
        family=family if family in ALLOWED_EXCEPTION_FAMILIES else "unknown",
        frame_hash=frame_hash,
        env=clean_env,
        frame_token=frame_token,
        locator_fingerprint=locator_fp,
        env_health=env_health if env_health in ALLOWED_ENV_HEALTH else "unknown",
        request_signature=req_sig,
        assertion_signature=assertion_sig,
        step_token=step_token,
        component=component,
    )


def _node_failure_signal(
    el: Element,
    *,
    case_id: str,
    file_path: str,
    env: str,
    exit_code: int,
    secret: bytes,
) -> dict[str, Any]:
    sig = extract_failure_signal(
        case_id=case_id,
        file_path=file_path,
        env=env,
        error_type=el.get("type") or "",
        message=el.get("message") or "",
        trace_text=el.text or "",
        exit_code=exit_code,
        secret=secret,
    )
    return asdict(sig)


def _append_retry_entries(
    retry_nodes: list[Element],
    *,
    identity: Any,
    attempt_num: int,
    ordinal: int,
    file_path: str,
    env: str,
    code: int,
    secret: bytes,
    attempts: list[dict[str, Any]],
    signals: list[dict[str, Any]],
) -> tuple[int, int]:
    for retry_el in retry_nodes:
        ordinal += 1
        attempts.append({
            "case_id": identity.case_id,
            "name": identity.title,
            "suite": identity.suite,
            "param_token": identity.param_token,
            "attempt": attempt_num,
            "outcome": "failed",
            "duration_ms": None,
            "ordinal": ordinal,
            "error_kind": _sanitize_error_kind(retry_el),
        })
        signals.append(
            _node_failure_signal(
                retry_el, case_id=identity.case_id, file_path=file_path,
                env=env, exit_code=code, secret=secret,
            )
        )
        attempt_num += 1
    return attempt_num, ordinal


def _process_suite_case(
    suite_chain: tuple[str, ...],
    node: Element,
    *,
    project: str,
    engine: str,
    file_path: str,
    env: str,
    code: int,
    secret: bytes,
    aliases: dict[str, str] | None,
    prior_by_case: dict[str, dict[str, Any]],
    cases: list[dict[str, str]],
    attempts: list[dict[str, Any]],
    signals: list[dict[str, Any]],
    ordinal: int,
) -> int:
    identity = _build_identity(
        project=project, engine=engine, file_path=file_path,
        suite_chain=suite_chain, node=node, secret=secret, aliases=aliases,
    )
    duration_ms = _parse_duration_ms(node.get("time"))
    retry_nodes = [child for child in node if child.tag in _RETRY_CHILD_TAGS]
    has_retry_prop = _has_retry_property(node)
    outcome, error_kind = _node_outcome(node)
    prev = prior_by_case.get(identity.case_id)
    if prev is not None:
        allow_retry = prev["outcome"] == "failed" or prev["has_retry"] or has_retry_prop or bool(retry_nodes)
        if not allow_retry:
            raise _DuplicateCaseError(f"Indistinguishable duplicate test case: {identity.case_id}")
        attempt_num = prev["attempt"] + 1
    else:
        attempt_num = 1
    attempt_num, ordinal = _append_retry_entries(
        retry_nodes, identity=identity, attempt_num=attempt_num, ordinal=ordinal,
        file_path=file_path, env=env, code=code, secret=secret,
        attempts=attempts, signals=signals,
    )
    ordinal += 1
    attempts.append({
        "case_id": identity.case_id, "name": identity.title, "suite": identity.suite,
        "param_token": identity.param_token, "attempt": attempt_num, "outcome": outcome,
        "duration_ms": duration_ms, "ordinal": ordinal, "error_kind": error_kind,
    })
    if outcome == "failed":
        primary_el = node.find("failure")
        if primary_el is None:
            primary_el = node.find("error")
        if primary_el is not None:
            signals.append(
                _node_failure_signal(
                    primary_el, case_id=identity.case_id, file_path=file_path,
                    env=env, exit_code=code, secret=secret,
                )
            )
    prior_by_case[identity.case_id] = {
        "attempt": attempt_num, "outcome": outcome, "has_retry": has_retry_prop or bool(retry_nodes),
    }
    cases.append({"name": identity.title, "status": "failed" if retry_nodes else outcome})
    return ordinal


def _finalize_attempt_result(
    code: int,
    consistent: bool,
    cases: list[dict[str, str]],
    attempts: list[dict[str, Any]],
    signals: list[dict[str, Any]],
) -> dict[str, Any]:
    states = {row["outcome"] for row in attempts}
    if "failed" in states:
        status = "failed"
    elif code == 0 and consistent and states == {"passed"}:
        status = "passed"
    else:
        status = "blocked"
    result: dict[str, Any] = {"status": status, "cases": cases, "attempts": attempts, "signals": signals}
    if status == "blocked":
        result["reason"] = "skipped_tests" if "skipped" in states else "incomplete_evidence"
    return result


def extract_attempts(
    xml: bytes,
    code: int,
    *,
    project: str,
    engine: str,
    file_path: str,
    secret: bytes,
    aliases: dict[str, str] | None = None,
    env: str = "unknown",
) -> dict[str, Any]:
    """Extract per-case attempts, durations, safe error kinds and redacted failure signals."""
    if len(xml) > MAX_XML_BYTES:
        return {"status": "blocked", "reason": "oversized_report", "cases": [], "attempts": [], "signals": []}
    cases: list[dict[str, str]] = []
    attempts: list[dict[str, Any]] = []
    signals: list[dict[str, Any]] = []
    prior_by_case: dict[str, dict[str, Any]] = {}
    ordinal = 0
    try:
        root = safe_fromstring(xml)
        _validate_structure(root, allow_retry_tags=True)
        consistent = all(_consistent(node) for node in root.iter() if node.tag in ("testsuite", "testsuites"))
        for suite_chain, node in _iter_suite_cases(root):
            ordinal = _process_suite_case(
                suite_chain, node, project=project, engine=engine, file_path=file_path,
                env=env, code=code, secret=secret, aliases=aliases, prior_by_case=prior_by_case,
                cases=cases, attempts=attempts, signals=signals, ordinal=ordinal,
            )
    except _DuplicateCaseError:
        return {"status": "blocked", "reason": "duplicate_case_identity", "cases": [], "attempts": [], "signals": []}
    except (ValueError, ParseError, LookupError):
        return {"status": "blocked", "reason": "incomplete_evidence", "cases": [], "attempts": [], "signals": []}
    return _finalize_attempt_result(code, consistent, cases, attempts, signals)


def to_case_attempts(rows: list[dict[str, Any]]) -> list[CaseAttempt]:
    """Convert normalized attempt dicts into frozen CaseAttempt records."""
    return [
        CaseAttempt(
            case_id=str(row["case_id"]),
            attempt=int(row["attempt"]),
            outcome=str(row["outcome"]),
            duration_ms=row.get("duration_ms"),
        )
        for row in rows
    ]


ALLOWED_ATTEMPT_SOURCES = frozenset({"manual", "pytest", "browser", "junit"})
_OUTCOME_ALIASES = {
    "passed": "passed",
    "pass": "passed",
    "failed": "failed",
    "fail": "failed",
    "error": "failed",
    "skipped": "skipped",
    "skip": "skipped",
    "blocked": "blocked",
}
_MAX_ACTUAL_RESULT_LEN = 500


@dataclass(frozen=True)
class NormalizedAttempt:
    """Immutable normalized attempt across manual, pytest, browser, and JUnit sources."""

    case_id: str
    name: str
    source: str
    param_token: str
    env: str
    run_id: str
    runner_version: str
    outcome: str
    actual_result: str
    artifact_ref: str
    duration_ms: int | None = None
    attempt: int = 1
    exit_code: int = 0
    killed: bool = False
    require_artifact: bool = False
    blocked_reason: str = ""


@dataclass(frozen=True)
class AttemptSet:
    """Scoped immutable attempt collection with explicit collector gaps and digest."""

    candidate_sha: str
    evidence_digest: str
    status: str
    attempts: int
    records: tuple[NormalizedAttempt, ...]
    missing_collectors: tuple[str, ...]
    blocked_reasons: tuple[str, ...]
    expected_env: str


def _attempt_set_digest(
    candidate_sha: str,
    expected_env: str,
    status: str,
    attempts: int,
    missing_collectors: tuple[str, ...],
    blocked_reasons: tuple[str, ...],
    records: tuple[NormalizedAttempt, ...],
) -> str:
    raw = json.dumps(
        {
            "candidate_sha": candidate_sha,
            "expected_env": expected_env,
            "status": status,
            "attempts": attempts,
            "missing_collectors": list(missing_collectors),
            "blocked_reasons": list(blocked_reasons),
            "records": [asdict(r) for r in records],
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _normalize_single_attempt(
    entry: Mapping[str, Any],
    *,
    expected_env: str,
    secret: bytes,
) -> NormalizedAttempt:
    source = str(entry.get("source") or "").strip().lower()
    name = sanitize_display_name(str(entry.get("name") or ""), kind="case")
    raw_param = entry.get("param")
    existing_token = str(entry.get("param_token") or "").strip()
    key = bytes(secret) if secret else b"synapse-attempt-default"
    if existing_token:
        param_token = existing_token[:32]
    elif raw_param is not None and str(raw_param) != "":
        param_token = hmac.new(key, str(raw_param).encode("utf-8"), hashlib.sha256).hexdigest()[:16]
    else:
        param_token = ""
    base_case_id = str(entry.get("case_id") or "").strip()
    if not base_case_id:
        seed = f"{source}|{name}|{param_token}"
        case_id = "case_" + hmac.new(key, seed.encode("utf-8"), hashlib.sha256).hexdigest()[:16]
    elif param_token and raw_param is not None and str(raw_param) != "":
        case_id = f"{base_case_id}:{param_token[:8]}"
    else:
        case_id = base_case_id
    env = str(entry.get("env") or "unknown").strip() or "unknown"
    run_id = str(entry.get("run_id") or "").strip()
    runner_version = str(entry.get("runner_version") or "").strip()[:64]
    artifact_ref = str(entry.get("artifact_ref") or "").strip()
    require_artifact = bool(entry.get("require_artifact", False))
    killed = bool(entry.get("killed", False))
    exit_code = int(entry.get("exit_code", 0) or 0)
    raw_outcome = str(entry.get("outcome") or "").strip().lower()
    outcome = _OUTCOME_ALIASES.get(raw_outcome, "")
    actual_result = normalize_volatile_tokens(str(entry.get("actual_result") or "")).strip()[:_MAX_ACTUAL_RESULT_LEN]
    duration_raw = entry.get("duration_ms")
    duration_ms = int(duration_raw) if isinstance(duration_raw, int) and not isinstance(duration_raw, bool) and duration_raw >= 0 else None
    attempt_num = int(entry.get("attempt", 1) or 1)
    blocked_reason = str(entry.get("blocked_reason") or "").strip()
    if source not in ALLOWED_ATTEMPT_SOURCES:
        outcome, blocked_reason = "blocked", "unsupported_source"
    elif env != expected_env:
        outcome, blocked_reason = "blocked", "env_mismatch"
    elif killed:
        outcome, blocked_reason = "blocked", "process_killed"
    elif not outcome:
        outcome, blocked_reason = "blocked", blocked_reason or "unknown_outcome"
    elif outcome == "passed" and exit_code != 0:
        outcome, blocked_reason = "blocked", "nonzero_exit"
    elif require_artifact and not artifact_ref:
        outcome, blocked_reason = "blocked", "missing_attachment"
    elif outcome == "blocked" and not blocked_reason:
        blocked_reason = "blocked_attempt"
    return NormalizedAttempt(
        case_id=case_id,
        name=name,
        source=source,
        param_token=param_token,
        env=env,
        run_id=run_id,
        runner_version=runner_version,
        outcome=outcome,
        actual_result=actual_result,
        artifact_ref=artifact_ref,
        duration_ms=duration_ms,
        attempt=attempt_num,
        exit_code=exit_code,
        killed=killed,
        require_artifact=require_artifact,
        blocked_reason=blocked_reason,
    )


def normalize_scoped_attempts(
    entries: Sequence[Mapping[str, Any]],
    *,
    candidate_sha: str,
    expected_env: str,
    required_collectors: Sequence[str] = (),
    secret: bytes = b"",
    extra_blocked_reasons: Sequence[str] = (),
) -> AttemptSet:
    """Normalize scoped multi-runner attempts with fail-closed env, artifact, and collector gates."""
    clean_env = str(expected_env or "").strip()
    if not clean_env:
        raise ValueError("expected_env must be a non-empty string")
    req_cols = tuple(sorted({str(c).strip().lower() for c in required_collectors if str(c).strip()}))
    records = tuple(_normalize_single_attempt(item, expected_env=clean_env, secret=secret) for item in entries)
    reasons = {str(r).strip() for r in extra_blocked_reasons if str(r).strip()}
    if not records:
        reasons.add("empty_report")
    seen_valid_collectors: set[str] = set()
    for rec in records:
        if rec.blocked_reason:
            reasons.add(rec.blocked_reason)
        if rec.source in ALLOWED_ATTEMPT_SOURCES and rec.env == clean_env and not rec.killed:
            seen_valid_collectors.add(rec.source)
    missing_collectors = tuple(c for c in req_cols if c not in seen_valid_collectors)
    blocked_reasons = tuple(sorted(reasons))
    outcomes = {rec.outcome for rec in records}
    if "failed" in outcomes:
        status = "failed"
    elif records and not blocked_reasons and not missing_collectors and outcomes == {"passed"}:
        status = "passed"
    else:
        status = "blocked"
    ev_digest = _attempt_set_digest(
        str(candidate_sha), clean_env, status, len(records), missing_collectors, blocked_reasons, records
    )
    return AttemptSet(
        candidate_sha=str(candidate_sha),
        evidence_digest=ev_digest,
        status=status,
        attempts=len(records),
        records=records,
        missing_collectors=missing_collectors,
        blocked_reasons=blocked_reasons,
        expected_env=clean_env,
    )
