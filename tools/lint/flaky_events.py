# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Normalize a bounded JUnit shard without persisting arbitrary log text."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Literal
from xml.etree.ElementTree import Element

from tools.core.safe_xml import ParseError, safe_fromstring

LIMIT = 10 * 1024 * 1024
Outcome = Literal["PASS", "FAIL", "SKIP", "INFRA"]


@dataclass(frozen=True)
class RunEvent:
    repo_id: str
    workflow: str
    run_id: str
    attempt: int
    pr: int | None
    sha: str
    started_utc: str
    completed_utc: str
    test_key: str
    env_key: str
    outcome: Outcome
    failure_hash: str | None
    safe_excerpt: str
    trusted: bool
    shard: str
    shards: int
    definition: str
    retried: bool = False
    lane: str = "main"
    headless: bool = True
    critical: bool = False
    freeze: bool = False


def fingerprint(*parts: str) -> str:
    return hashlib.sha256(json.dumps(parts, ensure_ascii=True, separators=(",", ":")).encode()).hexdigest()


def test_identity(repo: str, framework: str, suite: str, name: str, environment: str) -> str:
    return fingerprint(repo, framework, suite, name, environment)


def timestamp(value: object) -> datetime:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value):
        raise ValueError("Invalid UTC timestamp")
    return datetime.fromisoformat(value[:-1]).replace(tzinfo=timezone.utc)


def validate_metadata(meta: dict[str, Any]) -> None:
    if not isinstance(meta, dict) or meta.get("completed") is not True:
        raise ValueError("Incomplete run")
    for key in ("repo_id", "workflow", "run_id", "env_key", "framework", "shard"):
        if not isinstance(meta.get(key), str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", meta[key]):
            raise ValueError("Invalid run identifier")
    for key in ("trusted", "headless", "critical", "freeze"):
        if type(meta.get(key, False)) is not bool:
            raise ValueError("Invalid run flag")
    for key in ("attempt", "shards", "pr"):
        if key == "pr" and meta.get(key) is None:
            continue
        if type(meta.get(key)) is not int or not 1 <= meta[key] <= 2**63 - 1:
            raise ValueError("Invalid run number")
    if meta["shards"] > 256 or meta.get("lane", "main") not in ("main", "lab"):
        raise ValueError("Invalid shard or lane")
    for key in ("sha", "definition"):
        if not isinstance(meta.get(key), str) or not re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", meta[key]):
            raise ValueError("Invalid revision")
    if timestamp(meta.get("started_utc")) > timestamp(meta.get("completed_utc")):
        raise ValueError("Inverted run times")


def read_report(path: Path) -> bytes:
    with path.open("rb") as source:
        data = source.read(LIMIT + 1)
    if len(data) > LIMIT or b"\0" in data:
        raise ValueError("Oversized or binary JUnit")
    return data


def ingest_junit(report: Path, metadata: dict[str, Any]) -> tuple[RunEvent, ...]:
    return parse_report(read_report(report), metadata)


def parse_report(data: bytes, meta: dict[str, Any]) -> tuple[RunEvent, ...]:
    validate_metadata(meta)
    if len(data) > LIMIT or b"\0" in data:
        raise ValueError("Invalid XML encoding or size")
    try:
        root = safe_fromstring(data)
    except (ParseError, LookupError, UnicodeError) as exc:
        raise ValueError("Malformed JUnit") from exc
    if root.tag not in ("testsuite", "testsuites"):
        raise ValueError("Expected JUnit")
    result = []
    counts: dict[Element, int] = {}
    for suite in reversed(list(root.iter("testsuite"))):
        count = len(suite.findall("testcase")) + sum(counts[s] for s in suite.findall("testsuite"))
        if int(suite.get("tests", count)) != count:
            raise ValueError("Partial JUnit suite")
        counts[suite] = count
    for suite in root.iter("testsuite"):
        cases = suite.findall("testcase")
        for case in cases:
            result.append(_case_event(case, suite, meta))
            if len(result) > 100000:
                raise ValueError("Too many test cases")
    if not result or int(root.get("tests", len(result))) != len(result):
        raise ValueError("Empty or partial report")
    return tuple(result)


def _case_event(case: Element, suite: Element, meta: dict[str, Any]) -> RunEvent:
    name = case.get("name", "")
    group = case.get("classname") or case.get("file") or suite.get("name") or ""
    if not name.strip() or not group.strip() or len(name) + len(group) > 4096:
        raise ValueError("Ambiguous test identity")
    identity = test_identity(meta["repo_id"], meta["framework"], group, name, meta["env_key"])
    if sum(tag.tag in ("error", "failure", "skipped") for tag in case) > 1:
        raise ValueError("Conflicting JUnit outcomes")
    failure = case.find("failure")
    retried = any(tag.tag in ("rerunFailure", "flakyFailure", "rerunError", "flakyError") for tag in case)
    status: Outcome = "PASS"
    signature = None
    excerpt = ""
    if case.find("error") is not None:
        status = "INFRA"
    elif failure is not None:
        status = "FAIL"
        kind = failure.get("type", "").split(".")[-1]
        safe_kind = (
            kind
            if kind in {"AssertionError", "TimeoutError", "ValueError", "TypeError", "IndexError", "KeyError"}
            else "Failure"
        )
        # Only allow known classes and source line numbers into the excerpt.
        trace = (failure.text or "")[:16384]
        frames = re.findall(r"\bline (\d{1,7})\b", trace)[:10]
        excerpt = "\n".join([safe_kind] + ["line " + n for n in frames])
        signature = fingerprint(kind, failure.get("message", ""), trace)
    elif case.find("skipped") is not None:
        status = "SKIP"
    elif retried:
        status = "INFRA"
    return RunEvent(
        meta["repo_id"],
        meta["workflow"],
        meta["run_id"],
        meta["attempt"],
        meta.get("pr"),
        meta["sha"],
        meta["started_utc"],
        meta["completed_utc"],
        identity,
        meta["env_key"],
        status,
        signature,
        excerpt,
        meta.get("trusted", False),
        meta["shard"],
        meta["shards"],
        meta["definition"],
        retried,
        meta.get("lane", "main"),
        meta.get("headless", True),
        meta.get("critical", False),
        meta.get("freeze", False),
    )
