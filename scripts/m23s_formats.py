# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Decode bounded, authorized exports. Only fixed producer names and numeric metrics leave the parser."""
from __future__ import annotations

import csv
from dataclasses import dataclass
import io
import json
import math
import re

from tools.core.safe_xml import ParseError, safe_fromstring

if __package__:
    from scripts.m23s_excerpt import annotate, xml_row
    from scripts.m23s_exports import NoAttempts, STATES, allure, browser, require
else:
    from m23s_excerpt import annotate, xml_row
    from m23s_exports import NoAttempts, STATES, allure, browser, require

NAMES = ("Playwright", "Selenium", "Cypress", "Katalon", "Appium", "Maestro", "Espresso",
         "XCUITest", "Postman", "Newman", "REST Assured", "Pytest", "JMeter", "k6", "Locust")
SIGNATURES = {brand: re.compile(r"(?<![a-z0-9])" + brand.lower().replace(" ", r"[-_. ]?") +
                              r"(?![a-z0-9])", re.I) for brand in NAMES}
FUNCTIONAL = frozenset(NAMES[:12])
LIMIT = 16 * 1024 * 1024


@dataclass
class Report:
    framework: str
    format: str
    pieces: list
    load: tuple | None = None
    uid: str | None = None


def identify(text, fallback="", allowed=FUNCTIONAL):
    hits = [k for k, r in SIGNATURES.items() if k in allowed and r.search(text)]
    if len(hits) == 1:
        return hits[0]
    if not hits and fallback in allowed:
        return fallback
    return "Unknown"


def number(value):
    require(isinstance(value, (str, float, int)) and not isinstance(value, bool))
    n = float(value)
    require(math.isfinite(n) and 0 <= n <= 10**12)
    return n


def total(value):
    n = number(value)
    require(n.is_integer())
    return int(n)


def load(tool, kind, requests, failures, avg, p95=None):
    n, bad = total(requests), total(failures)
    require(n > 0 and bad <= n)
    data = (n, bad, round(number(avg), 3), None if p95 is None else round(number(p95), 3))
    return Report(tool, kind, [], data)


def jmeter(samples, kind):
    n = bad = elapsed = 0
    for ms, success in samples:
        require(success in ("true", "false"))
        elapsed += number(ms)
        n += 1
        bad += int(success == "false")
    require(n)
    return load("JMeter", kind, n, bad, elapsed / n)


def tabular(raw):
    text = io.StringIO(raw.decode("utf-8-sig"), newline="")
    rows = csv.DictReader(text)
    fields = rows.fieldnames
    require(fields and len(fields) == len(set(fields)))
    if {"elapsed", "success"} <= set(fields):
        return jmeter(((r["elapsed"], r["success"]) for r in rows), "JTL CSV")
    aggregate, = (r for r in rows if r["Name"] == "Aggregated" and not r["Type"])
    return load("Locust", "Locust CSV", aggregate["Request Count"], aggregate["Failure Count"],
                aggregate["Average Response Time"], aggregate.get("95%"))


def k6(metrics):
    def values(key):
        metric = metrics[key]
        return metric.get("values", metric)
    req = total(values("http_reqs")["count"])
    failed = values("http_req_failed")
    rate = number(failed.get("rate", failed.get("value")))
    require(rate <= 1)
    times = values("http_req_duration")
    return load("k6", "k6 summary", req, round(req * rate), times["avg"], times.get("p(95)"))


def junit_suite(suite):
    rows = []
    for case in suite.findall("testcase"):
        status = next((state for tag, state in (("error", "error"), ("failure", "fail"), ("skipped", "skip"))
                       if case.find(tag) is not None), "pass")
        key = (case.get("classname", ""), case.get("name"))
        require(key[1])
        row = (key, 0, status, round(number(case.attrib["time"]) * 1000), "unknown")
        rows.append(xml_row(row, case))
    count = total(suite.get("tests", len(rows)))
    require(count >= len(rows))
    for name, state in (("errors", "error"), ("failures", "fail"), ("skipped", "skip")):
        if name in suite.attrib:
            require(total(suite.get(name)) == sum(r[2] == state for r in rows))
    return count, rows


def markup(filename, raw, hint):
    require(b"\x00" not in raw)
    root = safe_fromstring(raw)
    if root.tag == "testResults":
        return jmeter(((s.get("t"), s.get("s")) for s in root if s.tag in ("sample", "httpSample")), "JTL XML")
    require(root.tag in ("testsuite", "testsuites"))
    suites = [s for s in root.iter("testsuite") if s.find("testcase") is not None]
    require(suites)
    signature = " ".join([filename] + [s.get("name", "")[:150] for s in suites[:32]])
    producer = identify(signature, hint)
    return Report(producer, "JUnit", [junit_suite(s) for s in suites])


def api(obj, filename, hint):
    rows = []
    for step in obj["run"]["executions"]:
        checks = step.get("assertions", [])
        response = step.get("response")
        require(response and (checks or step.get("requestError")))
        item = step["item"]
        key = item.get("id") or item.get("name")
        require(key)
        active = [c for c in checks if not c.get("skipped")]
        state = "pass" if active else "skip"
        if step.get("requestError") or any(c.get("error") is not None for c in active):
            state = "fail"
        row = (key, 0, state, round(number(response["responseTime"])), "unknown")
        error = step.get("requestError") or next((c.get("error") for c in active if c.get("error")), None)
        rows.append(annotate(row, item.get("name"), error))
    require(rows)
    require(not obj["run"].get("failures") or any(row[2] == "fail" for row in rows))
    name = identify(filename, hint, ("Postman", "Newman"))
    return Report("Postman/Newman" if name == "Unknown" else name, "Run JSON", [(len(rows), rows)])


def tree(obj, apple):
    stack = list(obj["testNodes" if apple else "results"])
    rows = []
    while stack:
        item = stack.pop()
        if apple:
            if item["nodeType"] != "Test Case":
                stack.extend(item.get("children", []))
                continue
            key = item.get("nodeIdentifier") or item.get("name")
            seconds = item.get("durationInSeconds")
            if seconds is None:
                seconds = str(item["duration"]).strip().removesuffix("s")
            duration = round(number(seconds) * 1000)
            state = item["result"].lower()
        else:
            if "state" not in item:
                stack.extend(item.get("suites", []))
                stack.extend(item.get("tests", []))
                continue
            key = item.get("fullTitle") or item.get("title")
            state = item["state"]
            duration = 0 if state in ("skipped", "pending") and item.get("duration") is None else round(number(item["duration"]))
        require(key)
        status = {"passed": "pass", "failed": "fail", "skipped": "skip", "pending": "skip"}[state]
        if apple:
            error = next((child.get("name") for child in (item.get("children") or [])
                          if isinstance(child, dict) and child.get("nodeType") == "Failure Message"), None)
            title = item.get("name")
        else:
            title, error = key, item.get("err")
        rows.append(annotate((key, 0, status, duration, "unknown"), title, error))
    require(rows)
    tool, form = ("XCUITest", "XCResult JSON") if apple else ("Cypress", "Mochawesome")
    return Report(tool, form, [(len(rows), rows)])


def postman(obj):
    rows = []
    for result in obj["results"]:
        checks = list(result["tests"].values())
        key = result.get("id") or result.get("name")
        require(key and checks and all(type(c) is bool for c in checks))
        state = "pass" if all(checks) else "fail"
        failed = next((name for name, ok in result["tests"].items() if not ok), None)
        row = (key, 0, state, round(number(result["time"])), "unknown")
        rows.append(annotate(row, result.get("name"), failed))
    require(rows)
    return Report("Postman", "Runner JSON", [(len(rows), rows)])


def playwright(obj):
    suites = list(obj["suites"])
    rows = []
    count = 0
    while suites:
        suite = suites.pop()
        suites.extend(suite.get("suites", []))
        for spec in suite.get("specs", []):
            require(spec["id"])
            for test in spec["tests"]:
                key = (spec["id"], test.get("projectId") or test.get("projectName", ""))
                attempts = test["results"]
                require(isinstance(attempts, list) and attempts)
                count += 1
                for index, attempt in enumerate(attempts):
                    require(total(attempt["retry"]) == index)
                    row = (key, index + 1, STATES[attempt["status"]], total(attempt["duration"]), "unknown")
                    rows.append(annotate(row, spec.get("title"), attempt.get("errors") or attempt.get("error")))
    require(rows)
    return Report("Playwright", "Playwright JSON", [(count, rows)])


def structured(filename, raw, hint):
    obj = json.loads(raw)
    require(isinstance(obj, dict))
    if "metrics" in obj:
        return k6(obj["metrics"])
    if "run" in obj:
        return api(obj, filename, hint)
    if "suites" in obj:
        return playwright(obj)
    if "testNodes" in obj:
        return tree(obj, True)
    if "results" in obj and "stats" in obj:
        return tree(obj, False)
    if "results" in obj:
        return postman(obj)
    uid, pieces = allure(raw)
    framework = " ".join(x["value"] for x in obj.get("labels", []) if x.get("name") == "framework")
    return Report(identify(framework, hint), "Allure", pieces, uid=uid)


def decode(name, raw, hint=""):
    require(0 < len(raw) <= LIMIT)
    filename = name.lower()
    try:
        if filename == "index.html":
            return Report("Playwright", "HTML", [browser(raw)])
        if filename.endswith((".xml", ".jtl")) and raw.lstrip(b"\xef\xbb\xbf \r\n\t").startswith(b"<"):
            return markup(filename, raw, hint)
        if filename.endswith((".jtl", ".csv")):
            return tabular(raw)
        require(filename.endswith(".json"))
        return structured(filename, raw, hint)
    except NoAttempts:
        raise
    except (KeyError, TypeError, AttributeError, IndexError, OverflowError, csv.Error, ParseError,
            UnicodeError, RecursionError, ValueError) as exc:
        raise ValueError("unsupported or incomplete report") from exc
