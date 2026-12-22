# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Reusable Allure, JUnit and Playwright readers shared by both import modes."""
import base64
from collections import Counter
import io
import json
import re
import zipfile

from tools.core.safe_xml import safe_fromstring

if __package__:
    from scripts.m23s_excerpt import annotate, xml_row
else:
    from m23s_excerpt import annotate, xml_row

LIMIT = 48 * 1024 * 1024
STATES = {"passed": "pass", "failed": "fail", "skipped": "skip", "broken": "error",
          "unknown": "unknown", "timedOut": "fail", "interrupted": "error"}


def require(ok):
    if not ok:
        raise ValueError("invalid observation")


def member(z, name):
    require(z.getinfo(name).file_size <= LIMIT)
    return z.read(name)


def unpack(raw):
    require(len(raw) <= LIMIT)
    z = zipfile.ZipFile(io.BytesIO(raw))
    names = z.namelist()
    require(len(names) == len(set(names)) <= 10000)
    require(sum(i.file_size for i in z.infolist() if i.filename.endswith((".xml", ".json", "index.html"))) <= 4 * LIMIT)
    return z


def junit(raw):
    require(b"\x00" not in raw)
    root = safe_fromstring(raw)
    for suite in root.iter("testsuite"):
        rows = []
        for case in suite.findall("testcase"):
            # JUnit can count multiple subreports for one parent. Keep both
            # denominators and never manufacture the missing case identities.
            status = next((state for tag, state in (("error", "error"), ("failure", "fail"), ("skipped", "skip"))
                           if case.find(tag) is not None), "pass")
            duration = float(case.attrib["time"])
            require(0 <= duration <= 86400 and case.get("name"))
            row = ((case.get("classname", ""), case.get("name")), 0, status, round(duration * 1000), "unknown")
            rows.append(xml_row(row, case))
        counts = Counter(row[2] for row in rows)
        for attr, state in (("errors", "error"), ("failures", "fail"), ("skipped", "skip")):
            require(int(suite.attrib[attr]) == counts[state])
        yield int(suite.attrib["tests"]), rows


class NoAttempts(ValueError):
    """A valid local summary with no attempts to import."""


def browser(raw):
    match = re.search(rb"UEsDB[A-Za-z0-9+/=]{64,}", raw)
    require(match)
    z = unpack(base64.b64decode(match[0], validate=True))
    info = json.loads(member(z, "report.json"))
    rows = []
    empty = 0
    for group in info["files"]:
        for test in json.loads(member(z, group["fileId"] + ".json"))["tests"]:
            require(test["testId"] and isinstance(test["results"], list))
            if not test["results"]:
                empty += 1
            for i, attempt in enumerate(test["results"]):
                require(attempt["retry"] == i)
                row = (test["testId"], i + 1, STATES[attempt["status"]], attempt["duration"], "unknown")
                rows.append(annotate(row, test.get("title"), attempt.get("errors") or attempt.get("error")))
    if empty and not rows and empty == info["stats"]["total"] == info["stats"]["skipped"]:
        raise NoAttempts(empty)
    require(not empty)
    return info["stats"]["total"], rows


def allure(raw):
    obj = json.loads(raw)
    require(isinstance(obj, dict) and obj["uuid"] and obj["historyId"])
    tags = {x["value"].lower() for x in obj.get("labels", []) if x.get("name") == "tag"}
    tier = "live" if "live" in tags else "unknown"
    if any(t.startswith(("stub", "mock")) for t in tags):
        tier = "stub"
    attempt = next((int(p["value"]) + 1 for p in obj.get("parameters", []) if p["name"].lower() == "retry"), 0)
    row = obj["historyId"], attempt, STATES[obj["status"]], obj["stop"] - obj["start"], tier
    row = annotate(row, obj.get("name") or obj.get("fullName"), obj.get("statusDetails"))
    return obj["uuid"], [(int(attempt <= 1), [row])]
