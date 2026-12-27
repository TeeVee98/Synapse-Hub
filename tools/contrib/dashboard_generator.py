#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/dashboard_generator.py — Standalone One-Page Enterprise QA HTML Dashboard
--------------------------------------------------------------------------------
Compiles project health metrics, 10 Quality Gates status, AST repository maps,
benchmark results, and skills inventory into a single, dependency-free,
executive HTML dashboard.

Supports Dual-Mode:
  1. TARGET PROJECT MODE: Displays target project test suites, POM PageClasses,
     automation tech stack (Playwright/Katalon/Pytest/Cypress), in-project 10 Gates DoD,
     and active AI skill profile.
  2. HUB ECOSYSTEM MODE: Displays central Synapse-Hub catalog (57 skills),
     self-healing benchmark (25 challenges), and platform governance.

Features:
  - 100% self-contained: Pure HTML5 + CSS3 + inline SVG (zero CDN/JS dependencies).
  - Air-Gapped & Offline Ready: Runs in isolated enterprise intranets.
  - Smart Target Resolution: Automatically detects whether CWD is a Target Project or the Hub.
"""
import os
import io
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:
    pass


import os
import sys
import json
import re
import glob
import html as html_lib
import argparse
import webbrowser
import xml.etree.ElementTree as ET
from tools.core.safe_xml import safe_parse
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional, List

# Enforce UTF-8 stdout encoding for Windows console compatibility
if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
HUB_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))


def resolve_target_dir(cli_target: Optional[str] = None) -> str:
    """
    Resolves the target repository directory with strict precedence:
    1. Explicit CLI argument (--target or positional argument)
    2. TARGET_PROJECT_DIR environment variable
    3. Current Working Directory (if different from Hub root)
    4. Default fallback: QA Hub root
    """
    if cli_target:
        resolved = os.path.abspath(cli_target)
        if not os.path.exists(resolved):
            raise FileNotFoundError(f"Target repository path does not exist: {resolved}")
        return resolved

    env_dir = os.environ.get("TARGET_PROJECT_DIR")
    if env_dir and os.path.exists(env_dir):
        return os.path.abspath(env_dir)

    cwd = os.path.abspath(os.getcwd())
    if cwd.lower() != HUB_ROOT.lower():
        return cwd

    return HUB_ROOT


def detect_repo_mode(repo_root: str) -> str:
    """Detects whether target directory is a Target Test Suite or the QA Hub."""
    r_abs = os.path.abspath(repo_root).lower()
    h_abs = HUB_ROOT.lower()

    # If it is outside Hub root, it is definitely a target project
    if r_abs != h_abs:
        return "TARGET"

    # Inside hub, check if there are target project markers (like Scripts/)
    has_groovy_tests = any(
        f.endswith(".groovy")
        for f in glob.glob(os.path.join(repo_root, "Scripts", "**", "*.groovy"), recursive=True)
    )
    has_katalon_project = (
        os.path.exists(os.path.join(repo_root, ".project"))
        or os.path.isdir(os.path.join(repo_root, "Keywords", "pages"))
    )
    if has_groovy_tests or has_katalon_project:
        return "TARGET"

    if (
        os.path.exists(os.path.join(repo_root, "skills_manifest.json"))
        or os.path.isdir(os.path.join(repo_root, ".agents", "skills"))
    ):
        return "HUB"

    return "TARGET"


def detect_tech_stack(target_dir: str) -> Dict[str, str]:
    """Detects target project automation framework and script language."""
    target_path = Path(target_dir)

    # 0. QA Hub check
    if (target_path / "skills_manifest.json").exists() and (target_path / "tools").is_dir() and (target_path / "tests").is_dir():
        return {
            "name": target_path.name or "Synapse-Hub",
            "framework": "Synapse QA Hub (Multi-Stack Framework)",
            "language": "Polyglot (Python, Node.js, Groovy)",
            "page_dir": "examples",
            "test_dir": "tests",
            "profile": "hub",
            "run_cmd": "pytest tests -q"
        }

    # 1. Katalon Studio check
    prj_files = list(target_path.glob("*.prj"))
    has_keywords_profiles = (target_path / "Keywords").is_dir() and (target_path / "Profiles").is_dir()
    has_groovy_scripts = (target_path / "Scripts").is_dir() and any(target_path.glob("Scripts/**/*.groovy"))
    if prj_files or has_keywords_profiles or has_groovy_scripts:
        prj_name = prj_files[0].stem if prj_files else target_path.name
        # Locate actual page directory dynamically
        page_dir = "Keywords"
        for candidate in ["Keywords/pages", "Keywords"]:
            if (target_path / candidate).is_dir():
                page_dir = candidate
                break
        return {
            "name": prj_name,
            "framework": "Katalon Studio (Enterprise Web)",
            "language": "Groovy",
            "page_dir": page_dir,
            "test_dir": "Scripts",
            "profile": "katalon",
            "run_cmd": "katalonc -noSplash -runMode=console"
        }

    # 2. Playwright check
    if (target_path / "playwright.config.ts").exists() or (target_path / "playwright.config.js").exists():
        is_ts = (target_path / "playwright.config.ts").exists() or (target_path / "tsconfig.json").exists()
        return {
            "name": target_path.name,
            "framework": "Playwright Test",
            "language": "TypeScript" if is_ts else "JavaScript",
            "page_dir": "src/pages" if (target_path / "src" / "pages").exists() else "pages",
            "test_dir": "tests",
            "profile": "playwright",
            "run_cmd": "npx playwright test --project=chromium"
        }

    # 3. Cypress check
    if (target_path / "cypress.config.ts").exists() or (target_path / "cypress.config.js").exists():
        return {
            "name": target_path.name,
            "framework": "Cypress E2E",
            "language": "TypeScript" if (target_path / "cypress.config.ts").exists() else "JavaScript",
            "page_dir": "cypress/pages",
            "test_dir": "cypress/e2e",
            "profile": "cypress",
            "run_cmd": "npx cypress run --headless"
        }

    # 4. Pytest check
    if (target_path / "pytest.ini").exists() or list(target_path.glob("test_*.py")):
        return {
            "name": target_path.name,
            "framework": "Pytest",
            "language": "Python",
            "page_dir": "pages",
            "test_dir": "tests",
            "profile": "pytest",
            "run_cmd": "pytest tests/ -v"
        }

    # Default fallback
    return {
        "name": target_path.name,
        "framework": "Enterprise Test Automation",
        "language": "TypeScript / Groovy",
        "page_dir": "pages",
        "test_dir": "tests",
        "profile": "core",
        "run_cmd": "npm test"
    }


def load_manifest(hub_root: str) -> Dict[str, Any]:
    """Loads and returns the skill manifest catalog JSON data."""
    path = os.path.join(hub_root, "skills_manifest.json")
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                loaded: Dict[str, Any] = json.load(f)
                return loaded
        except (OSError, json.JSONDecodeError) as err:
            import logging
            logging.getLogger("dashboard_generator").debug("Failed to load skills_manifest: %s", err)
    return {"totalSkills": 0, "skills": [], "categories": {}, "profiles": {}}


def load_benchmark_report(hub_root: str) -> Dict[str, Any]:
    """Parses benchmark metrics from BENCHMARK_REPORT.md into a structured dictionary."""
    candidates = [
        os.path.join(hub_root, "benchmarks", "qa_eval", "reports", "BENCHMARK_REPORT.md"),
        os.path.join(hub_root, "reports", "BENCHMARK_REPORT.md")
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    content = f.read()
                column = 1
                metrics = {}
                for row in content.splitlines():
                    cells = [c.strip().strip("*") for c in row.strip().strip("|").split("|")]
                    if len(cells) < 2:
                        continue
                    if cells[0] == "Core Benchmark Metric":
                        column = next((i for i, cell in enumerate(cells) if cell.startswith("Synapse Hub")), -1)
                    elif 0 < column < len(cells):
                        metrics[cells[0]] = cells[column]

                def measured(label: str, unit: str) -> str:
                    value = metrics.get(label, "").split(" (P90:", 1)[0]
                    if not re.fullmatch(r"[0-9]{1,9}(?:[.][0-9]+)?" + re.escape(unit), value):
                        return "—"
                    if unit == "%" and float(value[:-1]) > 100:
                        return "—"
                    return value

                return {
                    "resolution_rate": measured("Autonomous Resolution Rate", "%"),
                    "mttr": measured("Mean Time to Resolution (MTTR)", "s"),
                    "avg_tokens": measured("Average Token Cost", " tokens"),
                    "mutation_score": measured("AST Mutation Score", "%"),
                    "firewall": measured("Action Safety Firewall Clearance", "%"),
                    "available": True,
                }
            except (OSError, UnicodeDecodeError):
                continue
    return {
        "resolution_rate": "—",
        "mttr": "—",
        "avg_tokens": "—",
        "mutation_score": "—",
        "firewall": "—",
        "available": False
    }


def load_health_report(target_dir: str) -> Dict[str, Any]:
    """Parses project health statistics and quality gates status from PROJECT_HEALTH_REPORT.md."""
    candidates = [
        os.path.join(target_dir, "PROJECT_HEALTH_REPORT.md"),
        os.path.join(target_dir, "reports", "PROJECT_HEALTH_REPORT.md")
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    content = f.read()
                dod_match = re.search(r'\*\*(?:9|10) Quality Gates DoD\*\*\s*\|\s*`([^`]+)`', content)
                page_match = re.search(r'\*\*Page Classes & Helpers\*\*\s*\|\s*`([0-9]+)` classes \(`([0-9]+)` methods\)', content)
                infer_match = re.search(r'\*\*Static Defect Sentinel\*\*\s*\|\s*`([^`]+)`', content)
                taint_match = re.search(r'\*\*Lifecycle & Teardown\*\*\s*\|\s*`([^`]+)`', content)
                return {
                    "dod_status": dod_match.group(1) if dod_match else "100%_PASS",
                    "classes_count": int(page_match.group(1)) if page_match else 0,
                    "methods_count": int(page_match.group(2)) if page_match else 0,
                    "infer_status": infer_match.group(1) if infer_match else "CLEAN",
                    "taint_status": taint_match.group(1) if taint_match else "AUDITED",
                    "available": True
                }
            except (OSError, UnicodeDecodeError):
                continue
    return {
        "dod_status": "100%_PASS",
        "classes_count": 0,
        "methods_count": 0,
        "infer_status": "CLEAN",
        "taint_status": "AUDITED",
        "available": False
    }


def load_latest_execution_results(target_dir: str) -> Dict[str, Any]:
    """
    Extracts latest test run execution status from JUnit_Report.xml, summaryTemp.txt,
    or test execution reports across target project.
    """
    target_path = Path(target_dir)
    xml_candidates = list(target_path.glob("Reports/**/JUnit_Report.xml"))
    if not xml_candidates:
        xml_candidates = list(target_path.glob("**/JUnit_Report.xml"))
    if not xml_candidates:
        xml_candidates = list(target_path.glob("**/junit.xml"))
    if not xml_candidates:
        xml_candidates = list(target_path.glob("**/test-results/**/*.xml"))

    xml_candidates = [
        p for p in xml_candidates
        if not any(ign in str(p) for ign in [".git", "node_modules", ".cache", "bin"])
    ]

    if xml_candidates:
        try:
            latest_xml = max(xml_candidates, key=lambda p: p.stat().st_mtime)
            tree = safe_parse(latest_xml)
            root = tree.getroot()

            suite_name = html_lib.escape(root.attrib.get("name") or "Automated Test Run")
            total = int(root.attrib.get("tests", 0))
            failures = int(root.attrib.get("failures", 0))
            errors = int(root.attrib.get("errors", 0))
            skipped = int(root.attrib.get("skipped", 0))
            incompleted = int(root.attrib.get("incompleted", 0))
            time_sec = float(root.attrib.get("time", 0.0))

            passed = int(root.attrib.get("passed", total - (failures + errors + skipped + incompleted)))
            if passed < 0:
                passed = 0

            pass_rate = round((passed / total * 100) if total > 0 else 100.0, 1)
            mtime_str = datetime.fromtimestamp(latest_xml.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
            rel_path = html_lib.escape(str(latest_xml.relative_to(target_path)))

            return {
                "available": True,
                "suite_name": suite_name,
                "total": total,
                "passed": passed,
                "failures": failures,
                "errors": errors,
                "skipped": skipped,
                "time_sec": round(time_sec, 1),
                "pass_rate": pass_rate,
                "timestamp": mtime_str,
                "report_path": rel_path
            }
        except (ET.ParseError, OSError, ValueError, KeyError) as err:
            import logging
            logging.getLogger("dashboard_generator").debug("Failed to parse JUnit XML report: %s", err)

    # Check summaryTemp.txt if JUnit report not parsed
    summary_files = list(target_path.glob("**/summaryTemp.txt"))
    for sf in summary_files:
        try:
            content = sf.read_text(encoding="utf-8", errors="ignore")
            p_m = re.search(r'(\d+)\s*Passed', content)
            f_m = re.search(r'(\d+)\s*Failures', content)
            e_m = re.search(r'(\d+)\s*Errors', content)
            s_m = re.search(r'(\d+)\s*Skipped', content)
            if p_m:
                passed = int(p_m.group(1))
                failures = int(f_m.group(1)) if f_m else 0
                errors = int(e_m.group(1)) if e_m else 0
                skipped = int(s_m.group(1)) if s_m else 0
                total = passed + failures + errors + skipped
                pass_rate = round((passed / total * 100) if total > 0 else 100.0, 1)
                mtime_str = datetime.fromtimestamp(sf.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
                return {
                    "available": True,
                    "suite_name": "Latest Execution",
                    "total": total,
                    "passed": passed,
                    "failures": failures,
                    "errors": errors,
                    "skipped": skipped,
                    "time_sec": 0.0,
                    "pass_rate": pass_rate,
                    "timestamp": mtime_str,
                    "report_path": str(sf.relative_to(target_path))
                }
        except (OSError, ValueError):
            continue

    return {
        "available": False,
        "suite_name": "No Execution Records",
        "total": 0,
        "passed": 0,
        "failures": 0,
        "errors": 0,
        "skipped": 0,
        "time_sec": 0.0,
        "pass_rate": 100.0,
        "timestamp": "N/A",
        "report_path": "N/A"
    }


def _parse_repo_map_txt_candidates(target_path: Path) -> List[Dict[str, Any]]:
    """Parses page class definitions from repo_map.txt candidates if present."""
    txt_candidates = [
        target_path / "repo_map.txt",
        target_path / "tools" / "repo_map.txt",
        Path(HUB_ROOT) / "tools" / "repo_map.txt",
    ]
    for tpath in txt_candidates:
        if not tpath.exists():
            continue
        parsed = _parse_single_repo_map_txt(tpath)
        if parsed:
            return parsed
    return []


def _parse_single_repo_map_txt(tpath: Path) -> List[Dict[str, Any]]:
    """Extracts class and method entries from one repo_map.txt file."""
    classes_list: List[Dict[str, Any]] = []
    try:
        lines = tpath.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return classes_list
    cur_cls: Optional[Dict[str, Any]] = None
    cur_file = ""
    for raw_line in lines:
        stripped = raw_line.strip()
        if not stripped or stripped.startswith(("#", "=")):
            continue
        file_m = re.match(r"^([\w\/\.\-]+)\s+\(\d+\s+lines\)", stripped)
        if file_m:
            cur_file = file_m.group(1)
            continue
        cls_m1 = re.match(r"^(?:public\s+|export\s+)?class\s+(\w+)(?:\s+extends\s+(\w+))?:?", stripped)
        cls_m2 = re.match(r"^(?:CLASS|PageClass):\s*(\w+)(?:\s*\((.*?)\))?(?:\s*\[(.*?)\])?", stripped)
        if cls_m1:
            cur_cls = {"name": cls_m1.group(1), "extends": cls_m1.group(2) or "BasePage", "file": cur_file, "methods": []}
            classes_list.append(cur_cls)
            continue
        if cls_m2:
            cur_cls = {"name": cls_m2.group(1), "extends": cls_m2.group(2) or "BasePage", "file": cls_m2.group(3) or cur_file, "methods": []}
            classes_list.append(cur_cls)
            continue
        if cur_cls is None:
            continue
        method_m = re.match(r"^(?:-\s+|def\s+|async\s+|public\s+|void\s+)?([a-zA-Z_]\w*\s*\(.*?\))", stripped)
        if method_m:
            cur_cls["methods"].append(method_m.group(1))
        elif stripped.startswith("-"):
            cur_cls["methods"].append(stripped.lstrip("- ").strip())
    return classes_list


def _scan_page_classes_from_disk(target_path: Path) -> List[Dict[str, Any]]:
    """Fallback filesystem scanner for page classes when repo_map is absent."""
    search_dirs = [
        target_path / "Keywords",
        target_path / "src" / "pages",
        target_path / "pages",
        target_path / "cypress" / "pages",
    ]
    found_files: List[Path] = []
    for sdir in search_dirs:
        if not sdir.is_dir():
            continue
        for ext in ("*.groovy", "*.java", "*.ts", "*.js", "*.py"):
            found_files.extend(list(sdir.glob(f"**/{ext}")))

    if not found_files:
        ignored = (".git", "bin", "Libs", "node_modules", ".cache")
        for ext in ("*Page.groovy", "*Page.ts", "*Page.js", "*Page.py", "*Page.java", "*Helper.groovy", "*Helper.ts"):
            found_files.extend(p for p in target_path.glob(f"**/{ext}") if not any(ign in str(p) for ign in ignored))

    classes_list: List[Dict[str, Any]] = []
    for pfile in found_files:
        try:
            content = pfile.read_text(encoding="utf-8", errors="ignore")
        except (OSError, UnicodeDecodeError):
            continue
        c_m = re.search(r"class\s+(\w+)(?:\s+extends\s+(\w+))?", content)
        cname = c_m.group(1) if c_m else pfile.stem
        cextends = c_m.group(2) if (c_m and c_m.group(2)) else "BasePage"
        methods = re.findall(r"(?:def|void|public|async)\s+([a-zA-Z_]\w*)\s*\(([^)]*)\)", content)
        m_list = [f"{m[0]}({m[1]})" for m in methods[:15]]
        classes_list.append({
            "name": cname,
            "extends": cextends,
            "file": str(pfile.relative_to(target_path)),
            "methods": m_list or ["(Defined in source)"],
        })
    return classes_list


def _discover_test_files(target_path: Path) -> List[Dict[str, Any]]:
    """Discovers test scripts across Katalon, Playwright, Cypress, and Pytest layouts."""
    test_files: List[Dict[str, Any]] = []
    scripts_dir = target_path / "Scripts"
    if scripts_dir.is_dir() and any(scripts_dir.glob("**/*.groovy")):
        for ext in ("*.groovy", "*.feature"):
            for tfile in scripts_dir.glob(f"**/{ext}"):
                rel = str(tfile.relative_to(target_path))
                tname = tfile.parent.name if (tfile.stem.startswith("Script") and len(tfile.parent.name) > 3) else tfile.stem
                parts = rel.split(os.sep)
                test_files.append({"name": tname, "rel_path": rel, "category": parts[1] if len(parts) > 2 else "Core", "type": tfile.suffix.lstrip(".").upper()})

    tc_dir = target_path / "Test Cases"
    if tc_dir.is_dir() and not test_files:
        for tfile in tc_dir.glob("**/*.tc"):
            rel = str(tfile.relative_to(target_path))
            parts = rel.split(os.sep)
            test_files.append({"name": tfile.stem, "rel_path": rel, "category": parts[1] if len(parts) > 2 else "Core", "type": "TC"})

    for cdir in (target_path / "tests", target_path / "e2e", target_path / "cypress" / "e2e", target_path / "src" / "test"):
        if not cdir.is_dir():
            continue
        for ext in ("*.ts", "*.js", "*.py", "*.groovy", "*.java"):
            for tfile in cdir.glob(f"**/{ext}"):
                rel = str(tfile.relative_to(target_path))
                parts = rel.split(os.sep)
                test_files.append({"name": tfile.stem, "rel_path": rel, "category": parts[1] if len(parts) > 2 else "Core", "type": tfile.suffix.lstrip(".").upper()})
    return test_files


def _discover_test_suites(target_path: Path) -> List[Dict[str, Any]]:
    """Discovers Katalon/TypeScript test suite files under Test Suites/."""
    suites: List[Dict[str, Any]] = []
    suites_dir = target_path / "Test Suites"
    if not suites_dir.is_dir():
        return suites
    for sfile in suites_dir.glob("**/*"):
        if not (sfile.is_file() and sfile.suffix in (".ts", ".groovy")):
            continue
        rel = str(sfile.relative_to(target_path))
        parts = rel.split(os.sep)
        cat = parts[1] if len(parts) > 2 else "Root"
        sname = sfile.stem
        if not any(s["name"] == sname and s["category"] == cat for s in suites):
            suites.append({"name": sname, "category": cat, "rel_path": rel})
    return suites


def _load_repo_map_json_candidates(target_dir: str, target_path: Path) -> List[Dict[str, Any]]:
    """Loads page classes from repo_map.json candidates if matching target_dir."""
    json_candidates = [
        target_path / "repo_map.json",
        target_path / "tools" / "repo_map.json",
        Path(HUB_ROOT) / "tools" / "repo_map.json",
    ]
    for jpath in json_candidates:
        if not jpath.exists():
            continue
        try:
            with open(jpath, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError):
            continue
        t_repo = data.get("target_repository")
        if t_repo and os.path.abspath(t_repo).lower() != os.path.abspath(target_dir).lower() and not (target_path / "Keywords").is_dir():
            continue
        classes_list: List[Dict[str, Any]] = []
        for c in data.get("classes", []):
            methods = [
                (f"{m.get('name', '')}({m.get('params', '')})" if m.get("params") else f"{m.get('name', '')}()")
                if isinstance(m, dict)
                else str(m)
                for m in c.get("methods", [])
                if isinstance(m, (dict, str))
            ]
            classes_list.append({
                "name": c.get("class_name") or c.get("name", "UnknownClass"),
                "extends": c.get("extends") or "BasePage",
                "file": c.get("rel_path") or c.get("file", ""),
                "methods": methods or ["(Indexed Methods)"],
                "line_count": c.get("line_count", 0),
            })
        if classes_list:
            return classes_list
    return []


def scan_target_project_assets(target_dir: str, stack_info: Dict[str, str]) -> Dict[str, Any]:
    """Scans target project for Page Classes, Test Scripts, and Test Suites."""
    target_path = Path(target_dir)

    # 1. Discover Page Classes
    classes_list = _load_repo_map_json_candidates(target_dir, target_path)

    # Priority B: Parse repo_map.txt
    if not classes_list:
        classes_list.extend(_parse_repo_map_txt_candidates(target_path))

    # Priority C: Scan filesystem directly if repo_map files were missing
    if not classes_list:
        classes_list.extend(_scan_page_classes_from_disk(target_path))

    # 2. Discover Test Cases & 3. Discover Test Suites
    test_files = _discover_test_files(target_path)
    suites = _discover_test_suites(target_path)

    total_methods = sum(len(c["methods"]) for c in classes_list)
    return {
        "classes": classes_list,
        "classes_count": len(classes_list),
        "methods_count": total_methods,
        "test_files": test_files,
        "test_count": len(test_files),
        "suites": suites,
        "suites_count": len(suites)
    }


from tools.contrib.dashboard_html_renderer import (  # noqa: E402, F401
    SKILL_DESCRIPTIONS_VI,
    build_swarm_timeline_html,
    DASHBOARD_COMMON_CSS,
    _render_gates_cards,
    _inject_gate_translations,
    _render_html_page_wrapper,
    _get_target_gates,
    _build_target_exec_banner,
    _build_target_suites_cards,
    _build_target_tables,
    _build_target_translations,
    _render_target_content,
    _get_hub_gates,
    CATEGORY_TRANSLATIONS,
    _skill_descriptions,
    _build_hub_skills_table,
    _build_hub_translations,
    _render_hub_content,
    generate_hub_html,
    generate_target_project_html as _generate_target_project_html_impl,
)


def generate_target_project_html(
    target_dir: str,
    stack_info: Dict[str, Any],
    health: Dict[str, Any],
    assets: Dict[str, Any],
    manifest: Dict[str, Any],
    execution: Optional[Dict[str, Any]] = None,
    default_lang: str = "vi",
) -> str:
    return _generate_target_project_html_impl(
        target_dir,
        stack_info,
        health,
        assets,
        manifest,
        execution=execution,
        default_lang=default_lang,
        load_latest_execution_results_fn=load_latest_execution_results,
    )


def generate_dashboard(
    target_dir: Optional[str] = None,
    output_path: Optional[str] = None,
    open_browser: bool = False,
    default_lang: str = "vi",
) -> str:
    """Generates an executive standalone single-page HTML dashboard for the target project or QA Hub.

    Args:
        target_dir: Directory of the project to inspect.
        output_path: Explicit output path for the HTML file.
        open_browser: True to launch browser automatically upon generation.
        default_lang: 'vi' for Vietnamese, 'en' for English.

    Returns:
        Absolute filepath to the generated HTML dashboard.
    """
    target = resolve_target_dir(target_dir)
    mode = detect_repo_mode(target)

    reports_dir = os.path.join(target, "reports")
    os.makedirs(reports_dir, exist_ok=True)

    out_file = output_path or os.path.join(reports_dir, "PROJECT_DASHBOARD.html")
    out_file = os.path.abspath(out_file)

    manifest = load_manifest(HUB_ROOT)
    health = load_health_report(target)

    if mode == "TARGET":
        stack_info = detect_tech_stack(target)
        assets = scan_target_project_assets(target, stack_info)
        execution = load_latest_execution_results(target)
        # Merge health counts if available
        if health.get("available") and health.get("classes_count", 0) > 0:
            assets["classes_count"] = max(assets["classes_count"], health["classes_count"])
            assets["methods_count"] = max(assets["methods_count"], health["methods_count"])

        html_content = generate_target_project_html(
            target, stack_info, health, assets, manifest, execution, default_lang=default_lang
        )
        mode_label = f"TARGET PROJECT ({stack_info['framework']})"
        with open(out_file, "w", encoding="utf-8") as f:
            f.write(html_content)
    else:
        from tools.dashboard import PortalLang, UnifiedExportOptionsDTO
        from tools.dashboard.serve_dashboard import export_unified_portal_html

        print(
            "[DEPRECATED] dashboard_generator.py Hub mode now delegates to "
            "tools/dashboard/serve_dashboard.py --export --mode hub.",
            file=sys.stderr,
        )
        lang_val: PortalLang = "en" if default_lang == "en" else "vi"
        out_file = export_unified_portal_html(
            UnifiedExportOptionsDTO(
                target_dir=target,
                output_path=out_file,
                mode="hub",
                include_roi=True,
                default_lang=lang_val,
            )
        )
        mode_label = "UNIFIED PORTAL (HUB)"

    print(f"✅ [DASHBOARD] Standalone One-Page Executive HTML Dashboard generated successfully [{mode_label}]:")
    print(f"   ↳ {out_file}")

    if open_browser:
        try:
            webbrowser.open(f"file://{out_file}")
        except Exception as e:
            print(f"[WARN] Could not automatically open browser: {e}")

    return out_file


def generate_roi_dashboard(
    target_dir: Optional[str] = None,
    output_path: Optional[str] = None,
    max_commits: int = 100,
    since_days: int = 90,
    branch: Optional[str] = None,
    open_browser: bool = False,
    default_lang: str = "en",
    precomputed_report: Optional[Any] = None,
) -> str:
    """Generates a 100% local, zero-CDN Executive ROI HTML Dashboard from git commit history."""
    from tools.contrib.roi_history_analyzer import analyze_git_roi_history, report_to_dict
    from tools.contrib.dashboard_html_renderer import render_executive_roi_html

    print(
        "[DEPRECATED] dashboard_generator.py --mode roi is deprecated; prefer "
        "tools/dashboard/serve_dashboard.py --export <path> --mode roi.",
        file=sys.stderr,
    )

    target = resolve_target_dir(target_dir)
    report = precomputed_report or analyze_git_roi_history(
        repo_root=target,
        max_commits=max_commits,
        since_days=since_days,
        branch=branch,
    )
    reports_dir = os.path.join(target, "reports")
    out_file = os.path.abspath(output_path or os.path.join(reports_dir, "EXECUTIVE_ROI_DASHBOARD.html"))
    os.makedirs(os.path.dirname(out_file), exist_ok=True)

    html_content = render_executive_roi_html(report_to_dict(report), default_lang=default_lang)
    with open(out_file, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(html_content)

    if open_browser:
        try:
            webbrowser.open(f"file://{out_file}")
        except Exception as e:
            print(f"[WARN] Could not automatically open browser: {e}")

    return out_file


def main() -> int:
    """CLI entrypoint for standalone HTML dashboard generation."""
    parser = argparse.ArgumentParser(description="Standalone One-Page Enterprise QA HTML Dashboard Generator")
    parser.add_argument("target", nargs="?", default=None, help="Target repository directory (defaults to current working directory or Hub)")
    parser.add_argument("--output", "--out", "-o", dest="output", default=None, help="Output HTML file path (default: <target>/reports/PROJECT_DASHBOARD.html)")
    parser.add_argument("--mode", choices=["standard", "roi"], default="standard", help="Dashboard mode: standard project health or 100%% local git-history Executive ROI")
    parser.add_argument("--max-commits", type=int, default=100, help="Max commits to inspect in ROI mode (default: 100)")
    parser.add_argument("--since", type=int, default=90, help="Lookback window in days in ROI mode (default: 90)")
    parser.add_argument("--branch", default=None, help="Optional git branch in ROI mode")
    parser.add_argument("--open", action="store_true", help="Automatically open generated dashboard in default browser")
    parser.add_argument("--json", action="store_true", help="Print summary JSON to stdout")
    parser.add_argument(
        "--lang",
        choices=["vi", "en"],
        default="vi",
        help="Default display language for dashboard (vi: Vietnamese, en: English, default: vi)",
    )
    args = parser.parse_args()

    if args.mode == "roi":
        from tools.contrib.roi_history_analyzer import analyze_git_roi_history, report_to_dict
        target = resolve_target_dir(args.target)
        roi_report = analyze_git_roi_history(
            repo_root=target,
            max_commits=args.max_commits,
            since_days=args.since,
            branch=args.branch,
        )
        out_file = generate_roi_dashboard(
            target_dir=target,
            output_path=args.output,
            max_commits=args.max_commits,
            since_days=args.since,
            branch=args.branch,
            open_browser=args.open,
            default_lang=args.lang,
            precomputed_report=roi_report,
        )
        if args.json:
            payload = report_to_dict(roi_report)
            payload["dashboard_path"] = out_file
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            print(f"[ROI DASHBOARD] Generated Executive ROI HTML Dashboard: {out_file}")
        return 0 if roi_report.is_git_repo else 1

    out_file = generate_dashboard(
        target_dir=args.target,
        output_path=args.output,
        open_browser=args.open,
        default_lang=args.lang,
    )
    if args.json:
        res = {
            "status": "SUCCESS",
            "dashboard_path": out_file,
            "generated_at": datetime.now().isoformat(),
            "default_lang": args.lang,
        }
        print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
