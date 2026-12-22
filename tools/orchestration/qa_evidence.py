# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Normalize JUnit evidence before recording a QA verdict."""
from typing import Any
from xml.etree.ElementTree import Element

from tools.core.safe_xml import ParseError, safe_fromstring


def _consistent(suite: Element) -> bool:
    expected = {"tests": "testcase", "errors": "error", "failures": "failure", "skipped": "skipped"}
    return all(int(suite.attrib[key]) == sum(1 for _ in suite.iter(tag))
               for key, tag in expected.items() if key in suite.attrib)


def _validate_structure(root: Element) -> None:
    if root.tag not in ("testsuite", "testsuites"):
        raise ValueError("Unexpected report format")
    outcomes = {"failure", "error", "skipped"}
    for parent in root.iter():
        for node in parent:
            if node.tag == "testcase" and parent.tag != "testsuite":
                raise ValueError("Test case outside a suite")
            if node.tag in outcomes and parent.tag != "testcase":
                raise ValueError("Outcome outside a test case")
            if parent.tag == "testcase" and node.tag not in outcomes | {"system-out", "system-err", "properties"}:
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
