# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Normalize JUnit evidence before recording a QA verdict."""
from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Any
from xml.etree.ElementTree import Element

from tools.core.safe_xml import ParseError, safe_fromstring
from tools.orchestration.qa_case import parse_playwright_case, parse_pytest_node_id, split_test_name

MAX_XML_BYTES = 8 * 1024 * 1024
_MAX_DURATION_MS = 86_400_000
_ERROR_KIND_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
_RETRY_CHILD_TAGS = frozenset({"flakyFailure", "flakyError", "rerunFailure", "rerunError"})
_OUTCOME_TAGS = frozenset({"failure", "error", "skipped"})
_CASE_META_TAGS = frozenset({"system-out", "system-err", "properties"})
_RETRY_PROP_NAMES = frozenset({"retry", "attempt", "rerun"})


@dataclass(frozen=True)
class CaseAttempt:
    """Normalized immutable record for one test case attempt."""

    case_id: str
    attempt: int
    outcome: str
    duration_ms: int | None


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
    return {"name": name[:180], "status": status}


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
    if engine == "pytest":
        suite_label = classname or " > ".join(suite_chain)
        return parse_pytest_node_id(
            project=project,
            file_path=file_path,
            classname=suite_label,
            raw_name=raw_name,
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


def extract_attempts(
    xml: bytes,
    code: int,
    *,
    project: str,
    engine: str,
    file_path: str,
    secret: bytes,
    aliases: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Extract per-case attempts, durations and safe error kinds before discarding XML."""
    if len(xml) > MAX_XML_BYTES:
        return {"status": "blocked", "reason": "oversized_report", "cases": [], "attempts": []}
    try:
        root = safe_fromstring(xml)
        _validate_structure(root, allow_retry_tags=True)
        consistent = all(_consistent(node) for node in root.iter() if node.tag in ("testsuite", "testsuites"))
        suite_cases = _iter_suite_cases(root)
        cases: list[dict[str, str]] = []
        attempts: list[dict[str, Any]] = []
        prior_by_case: dict[str, dict[str, Any]] = {}
        ordinal = 0
        for suite_chain, node in suite_cases:
            identity = _build_identity(
                project=project,
                engine=engine,
                file_path=file_path,
                suite_chain=suite_chain,
                node=node,
                secret=secret,
                aliases=aliases,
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
                attempt_num += 1

            ordinal += 1
            attempts.append({
                "case_id": identity.case_id,
                "name": identity.title,
                "suite": identity.suite,
                "param_token": identity.param_token,
                "attempt": attempt_num,
                "outcome": outcome,
                "duration_ms": duration_ms,
                "ordinal": ordinal,
                "error_kind": error_kind,
            })
            prior_by_case[identity.case_id] = {
                "attempt": attempt_num,
                "outcome": outcome,
                "has_retry": has_retry_prop or bool(retry_nodes),
            }
            case_status = "failed" if retry_nodes else outcome
            cases.append({"name": identity.title, "status": case_status})
    except _DuplicateCaseError:
        return {"status": "blocked", "reason": "duplicate_case_identity", "cases": [], "attempts": []}
    except (ValueError, ParseError, LookupError):
        return {"status": "blocked", "reason": "incomplete_evidence", "cases": [], "attempts": []}

    states = {row["outcome"] for row in attempts}
    if "failed" in states:
        status = "failed"
    elif code == 0 and consistent and states == {"passed"}:
        status = "passed"
    else:
        status = "blocked"
    result: dict[str, Any] = {"status": status, "cases": cases, "attempts": attempts}
    if status == "blocked":
        result["reason"] = "skipped_tests" if "skipped" in states else "incomplete_evidence"
    return result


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
