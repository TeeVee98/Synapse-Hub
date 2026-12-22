# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Metadata-only permission preview for one explicitly selected local project."""
from __future__ import annotations

from fnmatch import fnmatchcase
from itertools import islice
import os
from pathlib import Path
import re
import time

FOLDERS = ("reports", "test-results", "results", "playwright-report", "allure-results", "reports/allure-results",
           "reports/perf", "newman", "target/surefire-reports", "target/failsafe-reports", "target/allure-results",
           "cypress/results", "cypress/reports", "build/test-results/test", "build/outputs/androidTest-results/connected",
           "mochawesome-report", "performance-reports")
MARKERS = {
    "Playwright": ("playwright.config.*", "playwright-report"), "Selenium": ("selenium.*", "selenium-*"),
    "Cypress": ("cypress.config.*", "cypress"), "Katalon": ("*.prj", "katalon.*"),
    "Appium": ("appium.*", ".appiumrc*"), "Maestro": (".maestro", "maestro.*"),
    "Espresso": ("espresso.*",), "XCUITest": ("*.xcodeproj", "*.xcworkspace", "*.xcresult"),
    "Postman": ("*.postman_collection.json",), "Newman": ("newman", "newman*.json"),
    "REST Assured": ("rest-assured.*", "restassured.*"), "Pytest": ("pytest.ini", "conftest.py"),
    "JMeter": ("*.jtl", "*.jmx"), "k6": ("k6.*", "k6-*.json", "*.k6.js"), "Locust": ("locustfile.py", "*_stats.csv"),
}
REPORT = re.compile(
    r"(?:index\.html|.+-result\.json|(?:tests|test[-_]?results?|results?|summary|output|report|newman|postman|"
    r"xcresult|xcuitest|mochawesome|cypress|k6|playwright)(?:[-_.][\w.-]+)?\.json|"
    r"(?:test|results?|report|xunit|junit|pytest|maestro|katalon|appium|espresso|selenium|cypress|"
    r"xcuitest|mac|rest[-_]?assured)[\w.-]*\.xml|[\w.-]+\.jtl|(?:[\w.-]+_stats|jmeter[\w.-]*|stats)\.csv)", re.I)


def candidate(name):
    return (0 < len(name) <= 255 and not name.startswith(".") and
            ".postman_" not in name.lower() and REPORT.fullmatch(name) is not None)


def stamp(path):
    if path.is_absolute() and path.resolve() == path and path.is_dir():
        info = path.stat()
        if ((os.name == "nt" or info.st_uid == os.getuid())
                and not getattr(info, "st_file_attributes", 0) & 0x441400
                and not getattr(info, "st_flags", 0) & 0x40000000):
            return [info.st_dev, info.st_ino]
    return None


def names(folder):
    with os.scandir(folder) as items:
        return [item.name.lower() for item in islice(items, 2048) if not item.is_symlink()]


def format_hint(name):
    if name.endswith("-result.json"):
        return "Allure"
    if name.endswith("_stats.csv"):
        return "Locust CSV"
    return {".html": "Playwright HTML", ".xml": "XML", ".jtl": "JTL",
            ".csv": "CSV", ".json": "JSON"}.get(Path(name).suffix, "Unknown")


def preview(folder, cfg):
    if not stamp(folder):
        raise ValueError("invalid path")
    items = names(folder)
    hints = [brand for brand, rules in MARKERS.items() if any(fnmatchcase(n, pat) for pat in rules for n in items)]
    used = set()
    decision = "denied" if str(folder) in cfg.get("denied", []) else "ask"
    for entry in cfg["sources"].values():
        if entry.get("kind") == "auto" and "folders" in entry:
            if entry["folder"] == str(folder):
                decision = "allowed"
            used.update(entry["folders"])
        elif "folder" in entry:
            used.add(entry["folder"])
    paths = [folder / d for d in FOLDERS if stamp(folder / d)]
    if any(candidate(n) for n in items) or folder.name.lower() in FOLDERS:
        paths.insert(0, folder)
    available = [p for p in paths if str(p) not in used]
    formats = {format_hint(n) for path in available for n in (items if path == folder else names(path)) if candidate(n)}
    return {"decision": decision, "hints": hints, "formats": sorted(formats),
            "folders": [str(p) for p in available]}


def register(cfg, request):
    root = Path(request["folder"])
    allow = request.get("allow")
    if type(allow) is not bool:
        raise ValueError("choice required")
    found = preview(root, cfg)
    if found["decision"] == "allowed":
        raise ValueError("already registered")
    denied = set(cfg.get("denied", []))
    if allow:
        paths = request["folders"]
        if not paths or not set(paths).issubset(found["folders"]):
            raise ValueError("scope changed")
        slot = str(cfg["next"])
        cfg["sources"][slot] = {"folder": str(root), "identity": stamp(root), "kind": "auto",
                                 "folders": {p: stamp(Path(p)) for p in paths}, "hints": found["hints"],
                                 "since": time.time_ns()}
        cfg["next"] += 1
        denied.discard(str(root))
    else:
        denied.add(str(root))
    cfg["denied"] = sorted(denied)


def authorized(entry):
    root = Path(entry["folder"])
    if not entry.get("identity") or stamp(root) != entry["identity"] or not entry.get("folders"):
        return False
    permitted = {root, *(root / suffix for suffix in FOLDERS)}
    return all(token and Path(p) in permitted and stamp(Path(p)) == token for p, token in entry["folders"].items())


def watches(entry):
    paths = list(entry["folders"])
    if not authorized(entry):
        return paths
    for path in entry["folders"]:
        folder = Path(path)
        with os.scandir(folder) as items:
            for item in islice(items, 2048):
                if candidate(item.name) and not item.is_symlink() and not item.name.endswith("-result.json"):
                    paths.append(str(folder / item.name))
                if len(paths) >= 64:
                    return paths
    return paths
