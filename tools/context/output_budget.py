#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""tools/context/output_budget.py — Water-Fill UTF-8 Byte Budgeting & Error-Preserving Output Folding.

Clean-room Python 3.10+ stdlib implementation of:
  1. Pure water-filling budget allocator (short sections keep exact size and donate slack).
  2. Codepoint-safe UTF-8 byte-exact head and head-tail truncation (<= 8,800 B inline cap).
  3. Terminal ANSI CSI/OSC & carriage-return spinner normalization.
  4. Benign zero-count phrase stripping & contiguous green build/pass run collapsing.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
import re
import io
import sys
from typing import Dict, List, Literal, Optional, Sequence, Tuple

if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        sys.stderr.write("")
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        sys.stderr.write("")

DEFAULT_INLINE_MAX_BYTES: int = 8_800
MIN_FOLD_RUN_LINES: int = 4
PROTECTED_TAIL_LINES: int = 15

_ANSI_RE = re.compile(
    r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])"
)
_LINE_ERASE_CSI_RE = re.compile(r"\x1b\[(?:2K|0?K)")
_LEADING_CLEAR_TO_EOL_RE = re.compile(
    r"^(?:\x1b\[(?:[0-9;]*m|[01]?G|\?[0-9;]*[hl]))*(?:\x1b\[0?K)+"
)

_ZERO_INDEXED_ENTITY_RE = re.compile(
    r"\b(?:worker|task|step|job|shard|rank|stage|attempt|node|process|test|check|"
    r"thread|agent|container|pod|case|suite|phase|index|slot|cpu|gpu|core|port|"
    r"channel|client|server|host|peer)(?:\s+#?|-)\s*$",
    re.IGNORECASE,
)
_BENIGN_ZERO_LEADING_RE = re.compile(
    r"\b(?:0|no)\s+(?:errors?|warnings?|fail(?:ed|ures?|ing)?)(?:\(s\))?(?=$|[\s,;.)\]|])",
    re.IGNORECASE,
)
_BENIGN_ZERO_TRAILING_RE = re.compile(
    r"\b(?:errors|error\(s\)|warnings|warning\(s\)|failures|failure\(s\)|failed|failing)"
    r"\s*(?:(?::|=)\s*0(?=$|\s*(?:$|[,;)\]|]|\.(?!\d)|"
    r"(?:\b(?:skipped|warnings?|errors?|failures?|total|ignored|pending)\b)))|\(\s*0\s*\))",
    re.IGNORECASE,
)

_DANGER_TOKEN_RE = re.compile(
    r"(?:\berr!|\b(?:errors?|fail(?:ed|ing|ure|ures)?|warns?|warnings?|exceptions?|"
    r"tracebacks?|panics?|fatals?|assertions?|syntaxerror|typeerror|referenceerror|"
    r"validationerror|ts\d{4}|cannot find|not found|unexpected|undefined|killed|"
    r"sigkill|sigsegv|sigabrt|oom|out of memory|timed out|timeout|refused|denied|"
    r"permission|unhandled|mismatched|mismatch)\b|\bexit\s+(?:status|code)\s+[1-9]\d*\b|"
    r"caused by:|application failed to start|compilation error|<<<\s*(?:failure|error)|"
    r"[✖✕✘✗×]\s+)",
    re.IGNORECASE,
)

_PYTEST_VERBOSE_PASS_RE = re.compile(
    r"^(?:[A-Za-z]:)?[^\s:]+\.py(?:::[^\s\[]+(?:\[[^\[\]\r\n]+\])?)?\s+PASSED(?:\s+\[\s*\d+%\])?$"
)
_PYTEST_DOT_PASS_RE = re.compile(r"^\S+\.py\s+\.+(?:\s+\[\s*\d+%\])?$")

_UNAMBIGUOUS_PASS_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"^[✓✔]\s+(?!built\b|done\b|\d+\s+modules?\s+transformed\b)\S"),
    re.compile(r"^---\s+PASS:\s+\S"),
    re.compile(r"^ok\s+\d+\s+-\s+\S"),
    re.compile(r"^ok\t\S"),
    re.compile(r"^test\s+\S+\s+\.\.\.\s+ok\s*$"),
    re.compile(r"^PASS\s+\S+\.(?:[cm]?[jt]sx?|py|go|rs|rb|java|kt|cs|php|vue|svelte)\b"),
    _PYTEST_VERBOSE_PASS_RE,
    _PYTEST_DOT_PASS_RE,
)

_GREEN_BUILD_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"^(?:vite|rollup|esbuild|webpack|rspack|parcel|tsup|rolldown)\s+v?\d[\w.-]*\b", re.IGNORECASE),
    re.compile(r"^transforming(?:\.\.\.|\s*\(\d+\).*|\s+\d+\s+modules?)?$", re.IGNORECASE),
    re.compile(r"^(?:[✓✔]\s*)?\d+\s+modules?\s+transformed\.?$", re.IGNORECASE),
    re.compile(r"^(?:rendering chunks|computing (?:gzip|brotli) size|building (?:for |SSR )?production|bundling|minifying|emitting assets)(?:\.{0,3})$", re.IGNORECASE),
    re.compile(r"^(?:\.\.?/)?(?:dist|build|out|\.next|\.output|public|assets|lib)/\S+\s+\d+(?:\.\d+)?\s*(?:B|kB|KB|MB|GB|KiB|MiB|bytes)\b", re.IGNORECASE),
    re.compile(r"^(?:[✓✔⚡]\s*)?built\b.*\bin\s+\d+(?:\.\d+)?\s*(?:ms|s|m)\b", re.IGNORECASE),
    re.compile(r"^(?:[✓✔⚡]\s*)?(?:done in\s+\d+(?:\.\d+)?\s*(?:ms|s|m)\.?|build (?:succeeded|completed|finished)\b|compiled successfully\b)", re.IGNORECASE),
    re.compile(r"^(?:Compiling|Checking|Downloading|Downloaded|Updating|Fresh|Locking|Packaging|Finished)\s+\S"),
    re.compile(r"^>\s+Task\s+:[\w:.-]+\s+(?:UP-TO-DATE|FROM-CACHE|NO-SOURCE|SKIPPED)\s*$"),
    re.compile(r"^running\s+\d+\s+tests?$", re.IGNORECASE),
    *_UNAMBIGUOUS_PASS_PATTERNS,
)


@dataclass(frozen=True)
class BudgetFitResultDTO:
    """Result of fitting normalized output sections into an exact UTF-8 byte budget."""

    text: str
    byte_length: int
    truncated: bool
    collapsed_green_lines: int
    spill_path: Optional[str] = None

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


def strip_ansi(text: str) -> str:
    """Removes standard ANSI CSI/OSC escape sequences."""
    return _ANSI_RE.sub("", text)


def normalize_terminal_output(raw: str) -> str:
    """Strips ANSI escape codes and resolves carriage-return / erase-line progress overwrites."""
    if not raw:
        return ""
    raw_lines = raw.replace("\r\n", "\n").split("\n")
    normalized: List[str] = []
    for raw_line in raw_lines:
        if not raw_line:
            normalized.append("")
            continue
        had_erase = bool(_LINE_ERASE_CSI_RE.search(raw_line))
        working = raw_line
        last_full_erase = working.rfind("\x1b[2K")
        if last_full_erase != -1:
            working = working[last_full_erase + 4 :]

        if "\r" not in working and not had_erase:
            normalized.append(strip_ansi(working))
            continue

        current_frame = ""
        for idx, seg in enumerate(working.split("\r")):
            if idx > 0 and _LEADING_CLEAR_TO_EOL_RE.search(seg):
                seg = _LEADING_CLEAR_TO_EOL_RE.sub("", seg)
                current_frame = strip_ansi(seg)
                continue
            clean_seg = strip_ansi(seg)
            if clean_seg:
                current_frame = clean_seg

        if had_erase and not current_frame:
            continue
        normalized.append(current_frame)

    return "\n".join(normalized).rstrip()


def strip_benign_zero_counts(line: str) -> str:
    """Strips benign zero-count summaries (e.g. '0 errors') while preserving zero-indexed entity failures."""
    def _replace_leading(match: re.Match[str]) -> str:
        start = match.start()
        prefix = line[max(0, start - 24) : start]
        if _ZERO_INDEXED_ENTITY_RE.search(prefix):
            return match.group(0)
        return " "

    after_leading = _BENIGN_ZERO_LEADING_RE.sub(_replace_leading, line)
    return _BENIGN_ZERO_TRAILING_RE.sub(" ", after_leading)


def _is_green_build_or_pass_line(line: str) -> bool:
    trimmed = line.strip()
    if not trimmed:
        return False
    if any(ch in trimmed for ch in ("✖", "✕", "✘", "✗", "×")):
        return False
    if any(pat.search(trimmed) for pat in _UNAMBIGUOUS_PASS_PATTERNS):
        return True
    cleaned = strip_benign_zero_counts(trimmed)
    if _DANGER_TOKEN_RE.search(cleaned):
        return False
    return any(pat.search(trimmed) for pat in _GREEN_BUILD_PATTERNS)


def fold_green_build_lines(lines: Sequence[str]) -> Tuple[List[str], int]:
    """Collapses contiguous runs (>= 4 lines) of green build/pass progress outside protected tail or before failures."""
    total = len(lines)
    foldable_end = max(0, total - PROTECTED_TAIL_LINES)
    for idx, line in enumerate(lines):
        if _DANGER_TOKEN_RE.search(strip_benign_zero_counts(line)) and not _is_green_build_or_pass_line(line):
            foldable_end = max(foldable_end, idx)
            break
    if foldable_end < MIN_FOLD_RUN_LINES:
        return list(lines), 0

    out: List[str] = []
    collapsed_total = 0
    idx = 0
    while idx < foldable_end:
        if not _is_green_build_or_pass_line(lines[idx]):
            out.append(lines[idx])
            idx += 1
            continue

        start = idx
        last_green = idx
        green_count = 1
        idx += 1
        while idx < foldable_end:
            cur = lines[idx]
            if _is_green_build_or_pass_line(cur):
                last_green = idx
                green_count += 1
                idx += 1
            elif not cur.strip():
                idx += 1
            else:
                break

        run_len = last_green - start + 1
        if green_count >= MIN_FOLD_RUN_LINES:
            preview = lines[last_green].strip()
            if len(preview) > 120:
                preview = preview[:117] + "..."
            placeholder = f"... (collapsed {run_len} build/pass lines; last: {preview})"
            orig_chars = sum(len(lines[j]) for j in range(start, last_green + 1)) + (run_len - 1)
            if len(placeholder) < orig_chars:
                out.append(placeholder)
                collapsed_total += run_len
            else:
                out.extend(lines[start : last_green + 1])
        else:
            out.extend(lines[start : last_green + 1])
        idx = last_green + 1

    out.extend(lines[foldable_end:])
    return out, collapsed_total


def _slice_utf8_head(text: str, max_bytes: int) -> str:
    if max_bytes <= 0 or not text:
        return ""
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text
    # Step back at most 3 bytes to avoid cutting a multi-byte UTF-8 sequence.
    cut = max_bytes
    while cut > 0 and (encoded[cut] & 0xC0) == 0x80:
        cut -= 1
    return encoded[:cut].decode("utf-8")


def _slice_utf8_tail(text: str, max_bytes: int) -> str:
    if max_bytes <= 0 or not text:
        return ""
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text
    start = len(encoded) - max_bytes
    while start < len(encoded) and (encoded[start] & 0xC0) == 0x80:
        start += 1
    return encoded[start:].decode("utf-8")


def truncate_utf8_bytes(text: str, max_bytes: int) -> str:
    """Truncates text from the end so UTF-8 byte length is strictly <= max_bytes."""
    limit = int(max_bytes)
    if limit <= 0 or not text:
        return ""
    total_bytes = len(text.encode("utf-8"))
    if total_bytes <= limit:
        return text

    if limit < 56:
        if limit <= 3:
            return _slice_utf8_head(text, limit)
        return f"{_slice_utf8_head(text, limit - 3)}..."

    max_notice = len(f"\n... [truncated: showed {total_bytes} of {total_bytes} bytes]".encode("utf-8"))
    cutoff = max(0, limit - max_notice)
    if cutoff < 8:
        return f"{_slice_utf8_head(text, limit - 3)}..."

    head = _slice_utf8_head(text, cutoff)
    last_nl = head.rfind("\n")
    if last_nl > 0 and len(head[:last_nl].encode("utf-8")) > int(cutoff * 0.6):
        head = head[:last_nl]
    shown = len(head.encode("utf-8"))
    result = f"{head}\n... [truncated: showed {shown} of {total_bytes} bytes]"
    if len(result.encode("utf-8")) <= limit:
        return result
    return _slice_utf8_head(result, limit)


def truncate_head_tail_utf8_bytes(text: str, max_bytes: int) -> str:
    """Preserves both initial context (38%) and final error/summary tail (62%) within max_bytes UTF-8."""
    limit = int(max_bytes)
    if limit <= 0 or not text:
        return ""
    total_bytes = len(text.encode("utf-8"))
    if total_bytes <= limit:
        return text

    if limit < 120:
        return truncate_utf8_bytes(text, limit)

    max_marker = len(
        f"\n... [truncated: folded {total_bytes} middle bytes; total {total_bytes} bytes] ...\n".encode("utf-8")
    )
    content_bytes = limit - max_marker
    if content_bytes < 40:
        return truncate_utf8_bytes(text, limit)

    head_budget = max(16, int(content_bytes * 0.38))
    tail_budget = max(24, content_bytes - head_budget)

    head = _slice_utf8_head(text, head_budget)
    last_nl = head.rfind("\n")
    if last_nl > 0 and len(head[:last_nl].encode("utf-8")) > int(head_budget * 0.5):
        head = head[:last_nl]

    tail = _slice_utf8_tail(text, tail_budget)
    first_nl = tail.find("\n")
    if first_nl != -1 and len(tail[first_nl + 1 :].encode("utf-8")) > int(tail_budget * 0.5):
        tail = tail[first_nl + 1 :]

    head_b = len(head.encode("utf-8"))
    tail_b = len(tail.encode("utf-8"))
    omitted = max(1, total_bytes - head_b - tail_b)
    marker = f"\n... [truncated: folded {omitted} middle bytes; total {total_bytes} bytes] ...\n"
    result = f"{head}{marker}{tail}"
    if len(result.encode("utf-8")) <= limit:
        return result
    return truncate_utf8_bytes(result, limit)


def compute_water_fill_budgets(sizes: Sequence[int], total_budget: int) -> List[int]:
    """Allocates integer budgets via pure water-filling; small items keep exact size and donate slack."""
    count = len(sizes)
    if count == 0:
        return []
    budgets = [0] * count
    remaining = int(total_budget)
    if remaining <= 0:
        return budgets

    ordered = sorted(
        ((max(0, int(sz)), idx) for idx, sz in enumerate(sizes)),
        key=lambda item: (item[0], item[1]),
    )
    for pos, (size, idx) in enumerate(ordered):
        rem_count = count - pos
        fair_share = remaining // rem_count
        if size <= fair_share:
            budgets[idx] = size
            remaining -= size
        else:
            for j in range(pos, count):
                rem = count - j
                alloc = remaining // rem
                budgets[ordered[j][1]] = alloc
                remaining -= alloc
            break
    return budgets


def fit_sections_to_utf8_budget(
    sections: Sequence[str],
    max_bytes: int = DEFAULT_INLINE_MAX_BYTES,
    separator: str = "\n\n",
    truncate_mode: Literal["head", "head-tail"] = "head-tail",
) -> BudgetFitResultDTO:
    """Normalizes terminal output, folds green build/pass runs, and fits sections strictly <= max_bytes UTF-8."""
    limit = int(max_bytes)
    if not sections or limit <= 0:
        return BudgetFitResultDTO(text="", byte_length=0, truncated=False, collapsed_green_lines=0)

    cleaned_sections: List[str] = []
    collapsed_total = 0
    for sec in sections:
        norm = normalize_terminal_output(sec)
        folded_lines, collapsed = fold_green_build_lines(norm.split("\n"))
        collapsed_total += collapsed
        cleaned_sections.append("\n".join(folded_lines))

    trunc_fn = truncate_head_tail_utf8_bytes if truncate_mode == "head-tail" else truncate_utf8_bytes
    joined = separator.join(cleaned_sections)
    joined_bytes = len(joined.encode("utf-8"))
    if joined_bytes <= limit:
        return BudgetFitResultDTO(
            text=joined,
            byte_length=joined_bytes,
            truncated=False,
            collapsed_green_lines=collapsed_total,
        )

    sep_bytes = len(separator.encode("utf-8")) * max(0, len(cleaned_sections) - 1)
    if sep_bytes >= limit:
        fitted = trunc_fn(joined, limit)
        return BudgetFitResultDTO(
            text=fitted,
            byte_length=len(fitted.encode("utf-8")),
            truncated=True,
            collapsed_green_lines=collapsed_total,
        )

    section_byte_sizes = [len(sec.encode("utf-8")) for sec in cleaned_sections]
    budgets = compute_water_fill_budgets(section_byte_sizes, limit - sep_bytes)
    fitted_sections = [
        trunc_fn(sec, budgets[i]) if section_byte_sizes[i] > budgets[i] else sec
        for i, sec in enumerate(cleaned_sections)
    ]
    fitted = separator.join(fitted_sections)
    if len(fitted.encode("utf-8")) > limit:
        fitted = trunc_fn(fitted, limit)
    return BudgetFitResultDTO(
        text=fitted,
        byte_length=len(fitted.encode("utf-8")),
        truncated=True,
        collapsed_green_lines=collapsed_total,
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Water-Fill UTF-8 Output Budget & Error Folding CLI")
    parser.add_argument("--max-bytes", type=int, default=DEFAULT_INLINE_MAX_BYTES, help="Max UTF-8 byte cap")
    parser.add_argument(
        "--mode",
        choices=("head", "head-tail"),
        default="head-tail",
        help="Truncation strategy when exceeding max-bytes",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON result payload")
    args = parser.parse_args(argv)

    raw_input = sys.stdin.read()
    result = fit_sections_to_utf8_budget([raw_input], max_bytes=args.max_bytes, truncate_mode=args.mode)
    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False))
    else:
        print(result.text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
