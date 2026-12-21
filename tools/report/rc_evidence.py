# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Evidence contract for the release-candidate lane."""
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from tools.core.safe_xml import ParseError, safe_fromstring


SOURCES = {
    "api-suite": {"rc_api"},
    "mobile-som-suite": {"rc_device"},
    "e2e-crm-suite": {"rc_chromium", "rc_firefox", "rc_webkit"},
}


def binding(name: str, mode: str, target: str) -> str:
    """Bind an observation to one attempt without publishing the endpoint."""
    fields = [os.environ.get(key, "") for key in ("GITHUB_SHA", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT")]
    fields.extend([name, mode, target.strip().rstrip("/")])
    if not all(fields):
        raise ValueError("Incomplete release context")
    return hashlib.sha256("|".join(fields).encode()).hexdigest()


def _valid_k6(data: dict[str, Any]) -> bool:
    requests, checks = data["requests"], data["checks"]
    p95, p99 = data["p95"], data["p99"]
    return (
        type(requests) is int and requests > 0
        and type(checks) is int and checks == requests * 2
        and type(data["failures"]) is int and data["failures"] == 0
        and type(p95) in (int, float) and type(p99) in (int, float)
        and 0 <= p95 <= p99 < 500 and p95 < 300
    )


def _valid_junit(name: str, report: bytes, expected: str) -> bool:
    root = safe_fromstring(report.decode("utf-8-sig"))
    cases = root.findall(".//testcase")
    if root.tag not in {"testsuites", "testsuite"} or not cases:
        return False
    if any(node.tag in {"failure", "error", "skipped"} for node in root.iter()):
        return False
    for suite in root.iter():
        if suite.tag in {"testsuites", "testsuite"}:
            if any(int(suite.get(attr, "0")) for attr in ("errors", "failures", "skipped")):
                return False
            if "tests" in suite.attrib and int(suite.attrib["tests"]) != len(suite.findall(".//testcase")):
                return False
    observed = set()
    for prop in root.iter("property"):
        key = prop.get("name", "")
        if key.startswith("rc_"):
            if prop.get("value") != expected:
                return False
            observed.add(key)
    return observed == SOURCES[name]


def verified_digest(name: str, path: Path, expected: str) -> str:
    """Return a digest only for the exact bytes validated for this producer."""
    try:
        report = path.read_bytes()
        if name == "perf-sla-sentinel":
            data = json.loads(report)
            valid = data["binding"] == expected and _valid_k6(data)
        else:
            valid = _valid_junit(name, report, expected)
        return hashlib.sha256(report).hexdigest() if expected and valid else ""
    except (OSError, ValueError, TypeError, ParseError, LookupError):
        return ""


REPORTS = {
    "api-suite": "reports/rc_api_junit.xml",
    "mobile-som-suite": "reports/rc_mobile_junit.xml",
    "e2e-crm-suite": "examples/playwright-crm-suite/reports/junit.xml",
    "perf-sla-sentinel": "reports/rc_k6.json",
}


def verify_bundle(root: Path, manifest: dict[str, Any], attempt: str) -> bool:
    """Recheck the downloaded files, using fixed relative paths from the upload layout."""
    if not attempt or manifest.get("run_attempt") != attempt or manifest.get("lane") != "release-candidate":
        return False
    rows = manifest.get("producers")
    if not isinstance(rows, dict) or set(rows) != set(REPORTS):
        return False
    for name, relative in REPORTS.items():
        row = rows[name]
        if not isinstance(row, dict) or row.get("status") != "success" or row.get("artifact_path") != relative:
            return False
        if any(not row.get(k) or row[k] != manifest.get(k) for k in ("build_id", "run_id")):
            return False
        if row.get("mode") != ("device" if name == "mobile-som-suite" else "staging"):
            return False
        expected = row.get("source_binding")
        if not isinstance(expected, str) or len(expected) != 64:
            return False
        digest = verified_digest(name, root / relative, expected)
        if not digest or digest != row.get("artifact_sha256"):
            return False
    return True
