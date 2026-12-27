# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Classify local failure signals without retaining log text or case names."""

from collections import Counter
from datetime import datetime
from pathlib import Path
from xml.etree.ElementTree import ParseError

from tools.core.safe_xml import safe_fromstring

SIGNALS = {
    "package": ("byte mismatch", "tarball", "package_dist.py", "wheel for"),
    "budget": ("large_files regressed", "large_functions regressed", "budget exceeded"),
    "dependency": ("modulenotfounderror", "importerror", "no module named"),
    "network": ("connection refused", "connectionerror", "name resolution", "connection reset"),
    "locator": ("strict mode violation", "locator resolved", "waiting for locator"),
    "timeout": ("timeouterror", "timed out", "timeoutexpired"),
    "assertion": ("assert ", "assertionerror"),
}


def category(message: str) -> str:
    text = message.lower()
    for key, signals in SIGNALS.items():
        if any(signal in text for signal in signals):
            return key
    return "other"


DETAILS = {
    "wheel": ("package", "byte mismatch"),
    "archive": ("package", "package_dist.py"),
    "file_limit": ("budget", "large_files regressed"),
    "function_limit": ("budget", "large_functions regressed"),
    "import": ("dependency", "modulenotfounderror"),
    "refused": ("network", "connection refused"),
    "ambiguous": ("locator", "strict mode violation"),
    "waiting": ("locator", "waiting for locator"),
    "process": ("timeout", "timeoutexpired"),
    "missing": ("assertion", "not found in"),
}


def signatures(messages: list[str]) -> dict[str, dict[str, int]]:
    causes: Counter[str] = Counter()
    clues: Counter[str] = Counter()
    for message in messages:
        key = category(message)
        causes[key] += 1
        for code, (group, token) in DETAILS.items():
            if group == key and token in message.lower():
                clues[code] += 1
                break
    result = {"causes": dict(causes)}
    if clues:
        result["clues"] = dict(clues)
    return result


def evidence(root: Path, failed: int, stamp: str = "") -> dict[str, dict[str, int]]:
    if not failed:
        return {}
    try:
        with (root / "reports/junit_test_report.xml").open("rb") as stream:
            xml = safe_fromstring(stream.read(4194304))
        if stamp:
            for suite in xml.iter("testsuite"):
                start = suite.get("timestamp")
                if not start:
                    continue
                age = datetime.fromisoformat(stamp).timestamp() - datetime.fromisoformat(start).timestamp()
                if not -5 <= age <= 7200:
                    return {}
        messages = [node.get("message", "") + " " + (node.text or "")[-2048:]
                    for case in xml.iter("testcase") for node in case if node.tag in ("failure", "error")]
    except (ParseError, OSError, ValueError, OverflowError):
        return {}
    return signatures(messages) if len(messages) == failed else {}


def diagnose(root: Path, failed: int) -> dict[str, int]:
    return evidence(root, failed).get("causes", {})
