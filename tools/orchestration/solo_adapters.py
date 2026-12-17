#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/orchestration/solo_adapters.py — Test Runner Adapters & Shard Command Builders

Extracted from tools/orchestration/solo_runner.py (facade-preserving decomposition).
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
from typing import Any, Dict, List, Optional, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.core.safe_xml import safe_parse  # noqa: E402
from tools.orchestration.matrix_sharder import shard_tests_lpt
from tools.orchestration.solo_contracts import (
    detect_tautological_red,
    is_literal_constant,
    is_tautological_assertion,
    split_cmd_portable,
)


def _normalize_python_command(
    cmd_parts: List[str],
    platform_name: Optional[str] = None,
    resolved_which: Optional[str] = None,
    executable: Optional[str] = None,
) -> List[str]:
    """Rewrites Windows 'python3' / Store WindowsApps stub invocations to sys.executable."""
    if not cmd_parts:
        return []
    active_platform = sys.platform if platform_name is None else platform_name
    if active_platform != "win32":
        return list(cmd_parts)
    binary_name = os.path.basename(cmd_parts[0]).lower()
    if binary_name not in ("python3", "python3.exe"):
        return list(cmd_parts)
    effective_which = shutil.which(cmd_parts[0]) if resolved_which is None else resolved_which
    if not effective_which or "windowsapps" in effective_which.lower() or "windowsapps" in cmd_parts[0].lower():
        effective_executable = executable if executable is not None else sys.executable
        return [effective_executable, *cmd_parts[1:]]
    return list(cmd_parts)


class BaseTestAdapter:
    """Abstract interface for test runners across languages and frameworks."""

    name: str = "base"

    def execute(self, test_cmd: str, cwd: str, timeout: float = 120.0) -> Tuple[int, str]:
        cmd_parts = _normalize_python_command(split_cmd_portable(test_cmd))
        if not cmd_parts:
            return 1, "Execution exception: Empty test command"
        try:
            proc = subprocess.run(
                cmd_parts,
                cwd=cwd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=timeout,
                encoding="utf-8",
                errors="replace",
            )
            return proc.returncode, proc.stdout
        except subprocess.TimeoutExpired as e:
            return 124, f"TIMEOUT_ERROR: Execution timed out after {timeout}s: {e}"
        except FileNotFoundError as e:
            return 127, f"COMMAND_NOT_FOUND: Command '{cmd_parts[0]}' not found: {e}"
        except Exception as e:
            return 1, f"Execution exception: {e}"

    def check_tautology(self, output: str, test_cmd: str = "") -> Tuple[bool, Optional[str]]:
        return False, None


class PytestAdapter(BaseTestAdapter):
    """Native Python / Pytest Adapter with AST constant-propagation guard."""

    name: str = "pytest"

    def check_tautology(self, output: str, test_cmd: str = "") -> Tuple[bool, Optional[str]]:
        return detect_tautological_red(output, test_cmd=test_cmd)


class JestPlaywrightAdapter(BaseTestAdapter):
    """JavaScript / TypeScript Adapter for Jest, Vitest, and Playwright test runners."""

    name: str = "jest_playwright"

    def check_tautology(self, output: str, test_cmd: str = "") -> Tuple[bool, Optional[str]]:
        if re.search(
            r"expect\s*\(\s*(true|false|1|0|null|undefined)\s*\)\s*\.\s*(toBe|toEqual)\s*\(\s*(true|false|1|0|null|undefined)\s*\)",
            test_cmd,
            re.I,
        ):
            return True, "Jest/Playwright Tautology: Literal constant expect assertion in test command."

        for line in output.splitlines():
            line_s = line.strip()
            m = re.search(r"expect\s*\(\s*([^)]+)\s*\)\s*\.\s*toBe\s*\(\s*([^)]+)\s*\)", line_s)
            if m:
                l_val, r_val = m.group(1).strip(), m.group(2).strip()
                if is_literal_constant(l_val) and is_literal_constant(r_val) and l_val != r_val:
                    return True, f"Jest/Playwright Tautology: Literal comparison expect({l_val}).toBe({r_val}) in source."

            if "test.fail()" in line_s or "expect(true).toBe(false)" in line_s or "expect(false).toBeTruthy()" in line_s:
                return True, "Jest/Playwright Tautology: Forced failure without domain assertion."

        return False, None


class JUnitXMLAdapter(BaseTestAdapter):
    """JUnit XML Adapter for Katalon Studio, Groovy, Gradle, Maven, and XML test reports."""

    name: str = "junit_xml"

    def parse_xml_report(self, xml_path: str) -> Tuple[int, int, List[str]]:
        """Parses JUnit XML report file and returns (failures_count, errors_count, failure_messages)."""
        if not os.path.isfile(xml_path):
            return 0, 0, []
        try:
            tree = safe_parse(xml_path)
            root = tree.getroot()
            failures: List[str] = []
            failures_count = int(root.attrib.get("failures", 0))
            errors_count = int(root.attrib.get("errors", 0))

            for tc in root.iter("testcase"):
                for fail in tc.iter("failure"):
                    msg = fail.attrib.get("message", "") or (fail.text or "").strip()
                    if msg:
                        failures.append(msg)
                for err in tc.iter("error"):
                    msg = err.attrib.get("message", "") or (err.text or "").strip()
                    if msg:
                        failures.append(msg)
            return failures_count, errors_count, failures
        except Exception:
            return 0, 0, []

    def check_tautology(self, output: str, test_cmd: str = "") -> Tuple[bool, Optional[str]]:
        xml_match = re.search(r"([a-zA-Z0-9_\-./\\:~]+\.xml)", test_cmd + " " + output)
        if xml_match:
            xml_file = xml_match.group(1)
            if os.path.isfile(xml_file):
                _fails, _errs, msgs = self.parse_xml_report(xml_file)
                for m in msgs:
                    is_t, reason = is_tautological_assertion(m)
                    if is_t:
                        return True, f"JUnit XML Tautology: {reason} in failure report."

        return detect_tautological_red(output, test_cmd=test_cmd)


def resolve_test_adapter(test_cmd: str, runner_override: Optional[str] = None) -> BaseTestAdapter:
    """Factory to resolve the appropriate test runner adapter."""
    if runner_override and runner_override.lower().strip() != "auto":
        ro = runner_override.lower().strip()
        if ro in ("jest", "playwright", "ts", "js"):
            return JestPlaywrightAdapter()
        elif ro in ("junit", "xml", "katalon", "groovy"):
            return JUnitXMLAdapter()
        elif ro == "pytest":
            return PytestAdapter()

    cmd_lower = test_cmd.lower()
    if any(k in cmd_lower for k in ("playwright", "jest", "vitest", "npm test", "npx ")):
        return JestPlaywrightAdapter()
    if any(k in cmd_lower for k in ("--junitxml", "katalon", "gradle", "mvn")):
        return JUnitXMLAdapter()
    return PytestAdapter()


def _format_shard_command(cmd_parts: List[str]) -> str:
    """Portably formats argv tokens into a command string preserving paths with spaces."""
    if os.name == "nt":
        return subprocess.list2cmdline(cmd_parts)
    return shlex.join(cmd_parts)


def _resolve_shard_tmp_root(sandbox_dir: str) -> str:
    """Places isolated shard scratch dirs alongside workspace/ to avoid polluting the sandbox checkout."""
    sbx_abs = os.path.abspath(sandbox_dir)
    sbx_parent = os.path.dirname(sbx_abs) if os.path.basename(sbx_abs) == "workspace" else sbx_abs
    return os.path.join(sbx_parent, ".shard_tmp")


def _build_shard_command_args(
    prefix_words: List[str],
    shard_tests: List[str],
    adapter_name: str,
    shard_index: int,
    shard_tmp_root: Optional[str] = None,
) -> List[str]:
    """Builds per-shard argv with isolated pytest cache_dir and basetemp to prevent parallel contention."""
    args = list(prefix_words)
    if adapter_name == "pytest" and shard_tmp_root:
        shard_dir = os.path.join(shard_tmp_root, f"shard_{shard_index}")
        has_cache_dir = any("cache_dir=" in tok for tok in args)
        has_basetemp = any(tok == "--basetemp" or tok.startswith("--basetemp=") for tok in args)
        if not has_cache_dir:
            args.extend(["-o", f"cache_dir={os.path.join(shard_dir, 'cache')}"])
        if not has_basetemp:
            args.append(f"--basetemp={os.path.join(shard_dir, 'basetemp')}")
    args.extend(shard_tests)
    return args


def shard_test_execution(
    test_files: List[str],
    num_shards: int = 2,
    target_dir: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Splits test suite into balanced shards using Longest Processing Time (LPT) bin-packing."""
    root = target_dir or _REPO_ROOT
    return shard_tests_lpt(test_files, target_dir=root, num_shards=num_shards)


def _walk_test_directory(directory: str, test_exts: Tuple[str, ...]) -> List[str]:
    collected: List[str] = []
    for dirpath, _, filenames in os.walk(directory):
        for fn in filenames:
            if fn.endswith(test_exts) or fn.startswith("conftest"):
                collected.append(os.path.join(dirpath, fn))
    return collected


def extract_test_files_from_cmd(test_cmd: str, working_dir: Optional[str] = None) -> List[str]:
    """Extracts physical test file paths referenced in a test command."""
    cmd_str = (test_cmd or "").strip()
    if not cmd_str:
        return []
    root = working_dir or _REPO_ROOT
    raw_tokens = split_cmd_portable(test_cmd)
    found_files: List[str] = []
    test_exts: Tuple[str, ...] = (".py", ".ts", ".js", ".jsx", ".tsx", ".groovy", ".java")

    for index, tok in enumerate(raw_tokens):
        if tok.startswith("-"):
            continue
        clean_tok = tok.strip("'\"").split("::")[0]
        if not (clean_tok.endswith(test_exts) or "test" in clean_tok.lower()):
            continue
        resolved = clean_tok if os.path.isabs(clean_tok) else os.path.join(root, clean_tok)
        if os.path.isfile(resolved):
            # A launcher under a path such as testenv/bin is not a test input.
            if index == 0 and (clean_tok == sys.executable or re.fullmatch(
                r"(?:python(?:3(?:\.\d+)?)?|py\.?test)(?:\.exe)?", os.path.basename(clean_tok), re.I
            )):
                continue
            found_files.append(resolved)
        elif os.path.isdir(resolved):
            found_files.extend(_walk_test_directory(resolved, test_exts))

    return sorted(list(set(found_files)))
