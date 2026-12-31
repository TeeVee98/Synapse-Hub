#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/distill_log.py — Enterprise Multi-Framework Log Distiller (Token & Failure Sentinel)
------------------------------------------------------------------------------------------
Distills massive, repetitive execution logs (Katalon Studio, Gradle, Playwright, Jest, Pytest)
down to exact failure triage blocks without false passes, false failures on info logs, or dropped assertion diffs.

Key Guarantees:
  1. Case-insensitive failure keyword scanning.
  2. Exit code Truth Anchor (nonzero -> RUNNER_NONZERO_EXIT; missing -> NO_FAILURE_SIGNATURE_DETECTED;
     clean 0 with failure text -> CONFLICTING_SIGNALS).
  3. Informational logging filter ([INFO], [DEBUG]) preventing false-positive assertion detection.
  4. Genuine token_budget enforcement via calibrated tokenizer (default: 800 tokens).
  5. 15-line block bounding and noise suppression, compressing repetitive log volume.
  6. Provenance retention: points back to raw log file for forensic tracing.
"""
from __future__ import annotations

import os
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import argparse
import hashlib
import json
import re
from typing import Any, Dict, List, Optional, Set

import tools

tools._configure_utf8()


def count_tokens(text: str, model_hint: str = "cl100k") -> int:
    """Resolve the current estimator on each call so temporary overrides stay temporary."""
    try:
        from tools.core.token_estimator import count_tokens as estimate
    except ImportError:
        return max(1, len(text) // 4)
    return estimate(text, model_hint)


def truncate_to_tokens(text: str, max_tokens: int) -> str:
    """Hard token truncate guaranteeing count_tokens(result) <= max_tokens."""
    if max_tokens <= 0:
        return ""
    if max_tokens == 1:
        return "!"
    if count_tokens(text) <= max_tokens:
        return text
    try:
        import tiktoken
        enc = tiktoken.get_encoding("cl100k_base")
        toks = enc.encode(text)
        return enc.decode(toks[:max_tokens], errors="ignore")
    except Exception:
        lines = text.splitlines(keepends=True)
        curr: List[str] = []
        for line in lines:
            curr.append(line)
            if count_tokens("".join(curr)) > max_tokens:
                curr.pop()
                break
        res = "".join(curr)
        while res and count_tokens(res) > max_tokens:
            res = res[:-1]
        return res

# Universal noise patterns (passing steps, zero failures summary, timestamps, system initialization)
NOISE_PATTERNS = [
    re.compile(r"^\s*$"),
    re.compile(r"\b0\s+failed\b", re.IGNORECASE),
    re.compile(r"\b0\s+failures?\b", re.IGNORECASE),
    re.compile(r"\b0\s+errors?\b", re.IGNORECASE),
    re.compile(r"\b(?:no|zero)\s+failures?\b", re.IGNORECASE),
    re.compile(r"\b(?:no|zero)\s+errors?\b", re.IGNORECASE),
    re.compile(r"\[INFO\b|\bINFO:|\bINFO\s+", re.IGNORECASE),
    re.compile(r"\[DEBUG\b|\bDEBUG:|\bDEBUG\s+", re.IGNORECASE),
    re.compile(r"\[TRACE\b|\bTRACE:|\bTRACE\s+", re.IGNORECASE),
    re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}.*\b(?:INFO|DEBUG|TRACE)\b", re.IGNORECASE),
    re.compile(r"\bPASSED\b", re.IGNORECASE),
    re.compile(r"> Task :"),
    re.compile(r"SLF4J:"),
    re.compile(r"Loading class `com\.mysql"),
    re.compile(r"Starting ChromeDriver"),
    re.compile(r"Only local connections are allowed"),
    re.compile(r"DevTools listening on"),
    re.compile(r"Fontconfig warning:"),
    re.compile(r"Katalon Studio.*licensed to"),
]

# Informational logging prefix pattern (prevents informational lines from initiating failure blocks)
INFO_LOG_LINE = re.compile(
    r"^\s*(?:\[?(?:INFO|DEBUG|NOTICE|TRACE|VERBOSE|LOG)\]?|\d{4}-\d{2}-\d{2}[T\s]\S+\s+\[?(?:INFO|DEBUG|NOTICE|TRACE|VERBOSE|LOG)\]?)\b",
    re.IGNORECASE,
)

# Explicit false-indicator filter (phrases like "without failure", "0 failures")
PASSING_PHRASES = re.compile(
    r"\b(?:without|zero|0|no)\s+(?:obvious\s+)?(?:failures?|errors?|exceptions?)\b",
    re.IGNORECASE,
)

# Performance telemetry line matchers (JMeter summariser, k6 thresholds, Locust summary)
JMETER_SUMMARY_RE = re.compile(
    r"^\s*summary\s*[+=]\s*.*\bAvg:\s*\d+.*\bErr:\s*(\d+)\s*\(([\d.]+)%\)",
    re.IGNORECASE,
)
K6_PERF_RE = re.compile(
    r"^\s*(?:✓|✗|http_req_duration\b|http_req_failed\b|iterations\b|ERRO\[\d+\]|thresholds on metrics\b)",
    re.IGNORECASE,
)
K6_FAIL_RE = re.compile(
    r"(?:^\s*✗\s+|ERRO\[\d+\]|thresholds on metrics .* have been crossed)",
    re.IGNORECASE,
)

# Case-insensitive failure indicator patterns
FAILURE_INDICATORS = [
    re.compile(r"\bFAILED\b", re.IGNORECASE),
    re.compile(r"\bFAILURES?\b", re.IGNORECASE),
    re.compile(r"\bERRORS?\b", re.IGNORECASE),
    re.compile(r"\bExceptions?\b", re.IGNORECASE),
    re.compile(r"\bAssertionError\b", re.IGNORECASE),
    re.compile(r"Caused by:", re.IGNORECASE),
    re.compile(r"at (?:Enterprise\.|Script\d+|com\.kms|\S+\.(?:groovy|ts|js|py|java))", re.IGNORECASE),
    re.compile(r"TC-\d+.*FAILED", re.IGNORECASE),
    re.compile(r"FAIL\s+.*(?:\.spec|\.test)", re.IGNORECASE),
    re.compile(r"===+\s*FAILURES\s*===+", re.IGNORECASE),
    re.compile(r"E\s+assert\b", re.IGNORECASE),
    re.compile(r"(?:^|\s)(?:E\s+|>\s+|AssertionError:\s*)assert\s+.*==\s*", re.IGNORECASE),
    re.compile(r"expect\(.*\)\.", re.IGNORECASE),
    re.compile(r"Timeout \d+ms exceeded", re.IGNORECASE),
    re.compile(r"Traceback \(most recent call last\):", re.IGNORECASE),
    re.compile(r"panic:\s+", re.IGNORECASE),
    re.compile(r"fatal(?:\s+error)?:\s+", re.IGNORECASE),
]

# Test Case Identifiers
TC_PATTERN = re.compile(
    r"([A-Za-z0-9_.-]+::[A-Za-z0-9_]+|TC-\d+[A-Za-z0-9_]*|test_[A-Za-z0-9_]+|"
    r"[A-Za-z0-9_-]+\.(?:spec|test)\.[jt]sx?)"
)

# Line number pattern
LINE_NUM_PATTERN = re.compile(
    r"((?:Script\d+|\w+Page|\w+\.(?:groovy|ts|js|py|java)):(\d+))|File \"([^\"]+)\", line (\d+)"
)


def _prepend_prev_context_line(
    lines: List[str],
    index: int,
    current_block: List[str],
    failing_tcs: Set[str],
) -> None:
    """Prepends the immediately preceding non-noise line to a newly opened failure block."""
    if index <= 0:
        return
    prev_line = lines[index - 1].strip()
    if not prev_line or any(p.search(prev_line) for p in NOISE_PATTERNS):
        return
    current_block.append(prev_line)
    m_prev_tc = TC_PATTERN.search(prev_line)
    if m_prev_tc:
        failing_tcs.add(m_prev_tc.group(1))


def _extract_failure_blocks(
    lines: List[str],
) -> tuple[List[List[str]], Set[str], List[str], List[str]]:
    """Extracts bounded failure blocks, failing TCs, script locations, and perf summary lines."""
    captured_failures: List[List[str]] = []
    failing_tcs: Set[str] = set()
    failing_locs: List[str] = []
    perf_summary_lines: List[str] = []

    in_failure_block = False
    current_block: List[str] = []
    last_seen_tc: Optional[str] = None

    for i, line in enumerate(lines):
        m_jm = JMETER_SUMMARY_RE.search(line)
        if m_jm:
            perf_summary_lines.append(line.strip())
            if int(m_jm.group(1)) == 0:
                continue

        if K6_PERF_RE.search(line):
            perf_summary_lines.append(line.strip())

        if PASSING_PHRASES.search(line):
            continue

        m_tc = TC_PATTERN.search(line)
        if m_tc:
            last_seen_tc = m_tc.group(1)

        is_info = bool(INFO_LOG_LINE.search(line))
        is_perf_fail = bool(m_jm and int(m_jm.group(1)) > 0) or bool(K6_FAIL_RE.search(line))
        is_fail_line = is_perf_fail or ((not is_info or in_failure_block) and any(p.search(line) for p in FAILURE_INDICATORS))
        is_noise = any(p.search(line) for p in NOISE_PATTERNS) and not is_fail_line

        if is_fail_line and (not is_info or is_perf_fail):
            if not in_failure_block:
                in_failure_block = True
                current_block = []
                _prepend_prev_context_line(lines, i, current_block, failing_tcs)
            current_block.append(line.rstrip())
            if m_tc:
                failing_tcs.add(m_tc.group(1))
            elif last_seen_tc:
                failing_tcs.add(last_seen_tc)
            m_loc = LINE_NUM_PATTERN.search(line)
            if m_loc:
                failing_locs.append(m_loc.group(1) or f"{m_loc.group(3)}:{m_loc.group(4)}")
            continue

        if not in_failure_block:
            continue

        if is_noise or (line.startswith("---") and not line.startswith("--- Distilled")) or line.startswith("==="):
            in_failure_block = False
            if current_block:
                captured_failures.append(current_block[:15])
                current_block = []
            continue

        current_block.append(line.rstrip())
        if m_tc:
            failing_tcs.add(m_tc.group(1))
        m_loc = LINE_NUM_PATTERN.search(line)
        if m_loc:
            failing_locs.append(m_loc.group(1) or f"{m_loc.group(3)}:{m_loc.group(4)}")
        if len(current_block) >= 15:
            in_failure_block = False
            captured_failures.append(current_block)
            current_block = []

    if current_block:
        captured_failures.append(current_block[:15])

    return captured_failures, failing_tcs, failing_locs, perf_summary_lines


def decode_stream_lines_lossy(raw_bytes: bytes) -> List[str]:
    """Decodes raw byte stream per line with replacement chars so bad OEM bytes never drop trailing lines."""
    if not raw_bytes:
        return []
    out: List[str] = []
    parts = raw_bytes.split(b"\n")
    if parts and parts[-1] == b"":
        parts.pop()
    for chunk in parts:
        if chunk.endswith(b"\r"):
            chunk = chunk[:-1]
        out.append(chunk.decode("utf-8", errors="replace"))
    return out


def compute_recall_pointer(raw_output: str) -> str:
    """Returns a deterministic 12-hex SHA-256 reference pointer for raw log recovery."""
    digest = hashlib.sha256(raw_output.encode("utf-8", errors="replace")).hexdigest()[:12]
    return f"[full output ref: {digest}]"


def _extract_embedded_json_object(raw_output: str) -> Optional[Dict[str, Any]]:
    stripped = raw_output.strip()
    if not stripped:
        return None
    if stripped.startswith("{"):
        try:
            parsed = json.loads(stripped)
            return parsed if isinstance(parsed, dict) else None
        except ValueError:
            return None
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(stripped[start : end + 1])
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        return None


def _extract_exec_failures(title: str, test_exec: object, out: List[str]) -> None:
    if not isinstance(test_exec, dict):
        return
    for res in test_exec.get("results") or ():
        if not (isinstance(res, dict) and res.get("status") in ("failed", "timedOut", "interrupted")):
            continue
        errs = [str(e.get("message") or "").strip() for e in (res.get("errors") or ()) if isinstance(e, dict)]
        msg = " | ".join(e for e in errs if e) or "failed"
        out.append(f"FAILED {title}: {msg}")


def _collect_playwright_failures(suites: List[Any], out: List[str]) -> None:
    for suite in suites:
        if not isinstance(suite, dict):
            continue
        for spec in suite.get("specs") or ():
            if not isinstance(spec, dict):
                continue
            title = str(spec.get("title") or "unnamed")
            for test_exec in spec.get("tests") or ():
                _extract_exec_failures(title, test_exec, out)
        _collect_playwright_failures(suite.get("suites") or [], out)


def parse_qa_json_report(raw_output: str) -> Optional[str]:
    """Tier-1 structured extractor for Playwright and Vitest JSON reporters (returns None to fall back)."""
    data = _extract_embedded_json_object(raw_output)
    if data is None:
        return None
    if isinstance(data.get("stats"), dict) and isinstance(data.get("suites"), list):
        stats = data["stats"]
        passed = int(stats.get("expected", 0))
        failed = int(stats.get("unexpected", 0))
        skipped = int(stats.get("skipped", 0))
        failures: List[str] = []
        _collect_playwright_failures(data["suites"], failures)
        header = f"[PLAYWRIGHT JSON] passed={passed} failed={failed} skipped={skipped}"
        return "\n".join([header] + failures)
    if isinstance(data.get("testResults"), list) and "numFailedTests" in data:
        passed = int(data.get("numPassedTests", 0))
        failed = int(data.get("numFailedTests", 0))
        skipped = int(data.get("numPendingTests", 0))
        failures = []
        for tr in data["testResults"]:
            if not isinstance(tr, dict):
                continue
            for ar in tr.get("assertionResults") or ():
                if isinstance(ar, dict) and ar.get("status") == "failed":
                    name = str(ar.get("fullName") or "unnamed")
                    msgs = " | ".join(str(m).strip() for m in (ar.get("failureMessages") or ()) if str(m).strip())
                    failures.append(f"FAILED {name}: {msgs or 'failed'}")
        header = f"[VITEST JSON] passed={passed} failed={failed} skipped={skipped}"
        return "\n".join([header] + failures)
    return None


def _apply_command_pre_filters(log_text: str, command: Optional[str], project_root: Optional[str]) -> str:
    if not command:
        return log_text
    json_summary = parse_qa_json_report(log_text)
    if json_summary is not None:
        return json_summary
    from tools.core.declarative_filters import apply_declarative_filter, load_declarative_filters

    for spec in load_declarative_filters(project_root or ""):
        filtered = apply_declarative_filter(command, log_text, spec)
        if filtered != log_text:
            return filtered
    return log_text


def _format_no_failure_output(
    output: List[str],
    lines: List[str],
    total_raw_lines: int,
    perf_summary_lines: List[str],
    exit_code: Optional[int],
    raw_log_path: Optional[str],
    token_budget: Optional[int],
) -> str:
    if exit_code is not None and exit_code != 0:
        output.append(f"❌ RUNNER_NONZERO_EXIT: Process exited with non-zero code {exit_code}.")
        output.append("   No standard failure keyword matched in log. Attached head and tail of raw log:")
        output.append("\n--- Raw Log Head & Tail ---")
        head_lines = [l.strip() for l in lines[:5] if l.strip()]
        tail_lines = [l.strip() for l in lines[-15:] if l.strip()]
        output.extend(head_lines)
        output.append("... [omitted middle passing steps] ...")
        output.extend(tail_lines)
    elif exit_code is None:
        output.append("⚠️ NO_FAILURE_SIGNATURE_DETECTED: No recognized failure patterns found.")
        output.append("   (Exit code unverified; verify test execution status directly).")
    else:
        output.append(f"✅ ALL TESTS PASSED (Exit Code: 0): Zero errors or failed steps detected across {total_raw_lines:,} lines.")
    if perf_summary_lines:
        output.append("\n--- Performance Telemetry Summary ---")
        output.extend(perf_summary_lines[-5:])
    if raw_log_path:
        output.append(f"[RAW LOG ARTIFACT] file://{os.path.abspath(raw_log_path)}")
    clean_text = "\n".join(output)
    if token_budget is not None and token_budget >= 0 and count_tokens(clean_text) > token_budget:
        return truncate_to_tokens(clean_text, token_budget)
    return clean_text


def _assemble_failure_blocks(
    captured_failures: List[List[str]],
    output: List[str],
    max_lines: int,
    token_budget: Optional[int],
    is_compact_envelope: bool,
    raw_log_path: Optional[str],
) -> tuple[List[str], bool, int]:
    max_payload_lines = max(5, max_lines - len(output))
    footer_reserve = (20 if is_compact_envelope else 35) + (15 if raw_log_path else 0)
    header_tokens = count_tokens("\n".join(output) + "\n\n--- Distilled Failure Block(s) ---\n")
    max_payload_tokens = (
        max(10, token_budget - header_tokens - footer_reserve)
        if (token_budget is not None and token_budget > 0)
        else 999999
    )
    assembled_blocks: List[str] = []
    current_lines = 0
    current_payload_tokens = 0
    truncated = False
    emitted_block_count = 0
    for block in captured_failures[:5]:
        block_text = "\n".join(block)
        block_lines = len(block)
        block_tokens = count_tokens(block_text)
        if current_lines + block_lines > max_payload_lines:
            allowed = max_payload_lines - current_lines
            if allowed > 2:
                assembled_blocks.append("\n".join(block[:allowed]))
                assembled_blocks.append("... [truncated by max_lines budget] ...")
            truncated = True
            break
        if token_budget is not None and token_budget > 0 and (current_payload_tokens + block_tokens > max_payload_tokens):
            avail = max(0, max_payload_tokens - current_payload_tokens - 18)
            if avail > 5:
                assembled_blocks.append(truncate_to_tokens(block_text, avail))
            assembled_blocks.append(f"... [truncated: constrained by token_budget={token_budget} tokens] ...")
            truncated = True
            break
        assembled_blocks.append(block_text)
        current_lines += block_lines
        current_payload_tokens += block_tokens
        emitted_block_count += 1
    omitted_failure_blocks = max(0, len(captured_failures) - emitted_block_count)
    return assembled_blocks, (truncated or omitted_failure_blocks > 0), omitted_failure_blocks


def _build_failure_header(
    output: List[str],
    failing_tcs: Set[str],
    failing_locs: List[str],
    captured_failures: List[List[str]],
    exit_code: Optional[int],
    is_compact_envelope: bool,
) -> List[str]:
    if exit_code == 0:
        output.append("⚠️ CONFLICTING_SIGNALS [Exit Code: 0]: Test runner exited with code 0, but failure indicators were detected in log.")
        output.append("   (Check whether failures were swallowed by an outer test harness, or if informational text matched failure patterns).")
    elif is_compact_envelope:
        exit_badge = f" [Exit Code: {exit_code}]" if exit_code is not None else ""
        tcs_hint = f": {sorted(failing_tcs)[0]}" if failing_tcs else ""
        output = [f"❌ FAILURES DETECTED{exit_badge}{tcs_hint}"]
    elif exit_code is not None:
        exit_badge = f" [Exit Code: {exit_code}]"
        msg = f": {len(failing_tcs)} Test Case(s) marked FAILED." if failing_tcs else f": {len(captured_failures)} failure block(s) isolated."
        prefix = "FAILURES DETECTED" if failing_tcs else "FAILURES / ERRORS DETECTED"
        output.append(f"❌ {prefix}{exit_badge}{msg}")
    else:
        msg = f": {len(failing_tcs)} Test Case(s) marked FAILED." if failing_tcs else f": {len(captured_failures)} failure block(s) isolated."
        prefix = "FAILURES DETECTED" if failing_tcs else "FAILURES / ERRORS DETECTED"
        output.append(f"❌ {prefix}{msg}")
    if not is_compact_envelope:
        if failing_tcs:
            output.append(f"   Targeted TCs: {', '.join(sorted(failing_tcs))}")
        if failing_locs:
            output.append(f"   Failing Script Location(s): {', '.join(sorted(set(failing_locs))[:5])}")
    output.append("\n--- Distilled Failure Block(s) ---")
    return output


def distill(
    log_text: str,
    max_lines: int = 40,
    exit_code: Optional[int] = None,
    raw_log_path: Optional[str] = None,
    token_budget: Optional[int] = 800,
    command: Optional[str] = None,
    project_root: Optional[str] = None,
) -> str:
    """
    Distills raw execution logs down to high-signal failure blocks while guaranteeing
    zero false passes, zero false-positive assertions on info logs, and enforcing token budgets.
    """
    if token_budget is not None and (isinstance(token_budget, bool) or not isinstance(token_budget, int) or token_budget < 0):
        raise ValueError(f"token_budget must be a non-negative integer (>= 0), got {token_budget}")

    original_log = log_text
    log_text = _apply_command_pre_filters(log_text, command, project_root)
    raw_bytes = len(original_log.encode("utf-8"))
    lines = log_text.splitlines()
    captured_failures, failing_tcs, failing_locs, perf_summary_lines = _extract_failure_blocks(lines)
    output: List[str] = [f"[LOG DISTILLER] Analyzed {len(lines):,} lines ({raw_bytes:,} bytes)."]

    if not (failing_tcs or captured_failures):
        return _format_no_failure_output(output, lines, len(lines), perf_summary_lines, exit_code, raw_log_path, token_budget)

    if token_budget == 0:
        return ""
    if token_budget is not None and token_budget < 35:
        tc_info = f": {', '.join(sorted(failing_tcs)[:2])}" if failing_tcs else ""
        summary = f"❌ [BUDGET_BELOW_MINIMUM: budget={token_budget}]{tc_info}"
        if raw_log_path and count_tokens(summary + f" | log: {raw_log_path}") <= token_budget:
            summary += f" | log: {raw_log_path}"
        return truncate_to_tokens(summary, token_budget)

    is_compact_envelope = token_budget is not None and token_budget < 90
    output = _build_failure_header(output, failing_tcs, failing_locs, captured_failures, exit_code, is_compact_envelope)
    assembled_blocks, truncated, omitted = _assemble_failure_blocks(
        captured_failures, output, max_lines, token_budget, is_compact_envelope, raw_log_path
    )
    output.append("\n---\n".join(assembled_blocks))
    body_lines = len(output)
    distilled_body_text = "\n".join(output)
    distilled_body_bytes = len(distilled_body_text.encode("utf-8"))
    distilled_tokens = count_tokens(distilled_body_text)
    reduction_pct = round(((raw_bytes - distilled_body_bytes) / max(1, raw_bytes)) * 100, 1)
    omitted_clause = f" | Omitted Failure Blocks: {omitted}" if omitted > 0 else ""

    if is_compact_envelope:
        output.append(f"\n[DISTILLER METRICS] Truncated: {truncated}{omitted_clause} | Token Budget: {token_budget}")
        if raw_log_path and token_budget is not None and count_tokens("\n".join(output) + f"\n[RAW LOG ARTIFACT] {raw_log_path}") <= token_budget:
            output.append(f"[RAW LOG ARTIFACT] file://{os.path.abspath(raw_log_path)}")
    else:
        output.append(
            f"\n[DISTILLER METRICS] Distilled Body: {body_lines} lines ({distilled_body_bytes:,} bytes, ~{distilled_tokens} tokens) | "
            f"Reduction: {reduction_pct}% | Truncated: {truncated}{omitted_clause} | Token Budget: {token_budget if token_budget is not None else 'unlimited'}"
        )
        if raw_log_path:
            output.append(f"[RAW LOG ARTIFACT] file://{os.path.abspath(raw_log_path)}")
        elif command:
            output.append(compute_recall_pointer(original_log))

    final_result = "\n".join(output)
    if token_budget is not None and token_budget > 0 and count_tokens(final_result) > token_budget:
        return truncate_to_tokens(final_result, token_budget)
    return final_result


# Public alias for MCP server compatibility
distill_log_content = distill


def shrink_tokens(text: str, max_chars_per_line: int = 140) -> str:
    """
    Caveman / shrink compression: drops verbose metadata, collapses repetitive traces,
    and truncates stack noise while preserving 100% error names, line locations,
    assertion mismatches, and UUIDs (Julius Brussee caveman/shrink pattern).
    """
    lines = text.splitlines()
    shrunk_lines = []
    seen_signatures = set()

    uuid_pattern = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue

        # Keep assertion diffs intact with exact indentation
        is_diff_line = any(stripped.startswith(p) for p in ("E ", "assert ", "Expected:", "Received:", "> ", "- ", "+ "))

        if is_diff_line:
            shrunk_lines.append(line.rstrip())
            continue

        cleaned = re.sub(r"\s+", " ", stripped)

        # Deduplicate repeated identical trace lines
        if cleaned.startswith("at ") or cleaned.startswith("File "):
            sig = cleaned[:60]
            if sig in seen_signatures:
                continue
            seen_signatures.add(sig)

        # Replace non-UUID hex hashes of 16-64 chars with <hash>
        def _replace_hash(match: re.Match[str]) -> str:
            token = match.group(0)
            if uuid_pattern.match(token):
                return token
            return "<hash>"

        cleaned = re.sub(r"\b[0-9a-fA-F]{16,64}\b", _replace_hash, cleaned)

        if len(cleaned) > max_chars_per_line:
            cleaned = cleaned[:max_chars_per_line] + "..."
        shrunk_lines.append(cleaned)

    return "\n".join(shrunk_lines)


def _non_negative_int(val: str) -> int:
    try:
        ival = int(val)
    except ValueError:
        raise argparse.ArgumentTypeError(f"Invalid integer value: {val!r}")
    if ival < 0:
        raise argparse.ArgumentTypeError(f"token-budget must be a non-negative integer (>= 0), got {ival}")
    return ival


def main() -> None:
    parser = argparse.ArgumentParser(description="Distill terminal execution logs into high-signal failure blocks.")
    parser.add_argument("--file", "-f", help="Path to raw log file (reads from stdin if omitted).")
    parser.add_argument("--exit-code", "-e", type=int, default=None, help="Process exit code from test runner.")
    parser.add_argument("--save-raw", "-s", default=None, help="Path to preserve raw log.")
    parser.add_argument("--max-lines", "-m", type=int, default=40, help="Maximum number of output lines.")
    parser.add_argument(
        "--token-budget",
        "-b",
        type=_non_negative_int,
        default=800,
        help="Maximum token budget for distilled output (must be >= 0).",
    )
    parser.add_argument("--shrink", action="store_true", help="Apply caveman/shrink token compression.")
    args = parser.parse_args()

    if args.file:
        if not os.path.exists(args.file):
            print(f"Error: Log file not found: {args.file}", file=sys.stderr)
            sys.exit(1)
        with open(args.file, "r", encoding="utf-8", errors="ignore") as fp:
            log_text = fp.read()
    else:
        if sys.stdin.isatty():
            print("Usage: python3 tools/distill_log.py --file <path> OR pipe stdout via stdin.")
            sys.exit(0)
        log_text = sys.stdin.read()

    # Preserve raw log on disk if explicitly requested
    if args.save_raw:
        try:
            os.makedirs(os.path.dirname(os.path.abspath(args.save_raw)), exist_ok=True)
            with open(args.save_raw, "w", encoding="utf-8") as fp:
                fp.write(log_text)
        except OSError as err:
            sys.stderr.write(f"Warning: Could not save raw log: {err}\n")

    summary = distill(
        log_text,
        max_lines=args.max_lines,
        exit_code=args.exit_code,
        raw_log_path=args.save_raw,
        token_budget=args.token_budget,
    )
    if args.shrink:
        summary = shrink_tokens(summary)
    print(summary)


if __name__ == "__main__":
    main()
