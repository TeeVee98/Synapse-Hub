#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Universal QA Static Defect & Assertion Sentinel (Inspired by facebook/infer)
-------------------------------------------------------------------
Performs AST-level static analysis across test scripts, specs, and Page Classes.
Detects:
  1. FAKE_PASS_NO_ASSERTION : Test cases that interact with AUT but lack assertions / verifications.
  2. SWALLOWED_EXCEPTION    : Empty catch blocks that hide failures silently.
  3. EXCESSIVE_HARD_DELAY   : Thread.sleep >= 3000ms or WebUI.delay >= 5s (flaky anti-pattern).
  4. RESOURCE_LEAK_RISK     : Unclosed streams or driver handles lacking finally blocks.
  5. EMPTY_TEST_SCRIPT      : Test cases with zero executable statements.
"""
import os
from pathlib import Path
import io
import sys
import tempfile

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
import re
import json
import glob
import ast
import html as html_lib
import argparse
from collections import Counter
from difflib import SequenceMatcher
import logging
from datetime import datetime
from dataclasses import dataclass
from typing import Any, Dict, List, TypedDict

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

import copy
import hashlib

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "Scripts")
REPORTS_DIR = os.path.join(REPO_ROOT, "reports")
OUTPUT_JSON = os.path.join(REPORTS_DIR, "infer_linter_report.json")

# ANSI Color codes (NO_COLOR / FORCE_COLOR / TTY aware)
_use_color = (
    os.environ.get("NO_COLOR") is None
    and os.environ.get("TERM") != "dumb"
    and (
        os.environ.get("FORCE_COLOR") in ("1", "true", "TRUE")
        or (hasattr(sys.stdout, "isatty") and sys.stdout.isatty())
    )
)
GREEN = "\033[92m" if _use_color else ""
RED = "\033[91m" if _use_color else ""
YELLOW = "\033[93m" if _use_color else ""
CYAN = "\033[96m" if _use_color else ""
BOLD = "\033[1m" if _use_color else ""
RESET = "\033[0m" if _use_color else ""

apply_file_fix: Any
colorize_diff: Any
try:
    from tools.lint.auto_fixer import apply_file_fix as _apply_file_fix, colorize_diff as _colorize_diff
    apply_file_fix = _apply_file_fix
    colorize_diff = _colorize_diff
except ImportError:
    apply_file_fix = None
    colorize_diff = None

generate_html_scorecard: Any
try:
    from tools.report.health_scorecard import generate_html_scorecard as _gen_html_sc
    generate_html_scorecard = _gen_html_sc
except ImportError:
    generate_html_scorecard = None


def get_git_changed_files(repo_root: Any) -> Any:
    """Discovers modified, staged, and untracked files using standard git command."""
    import subprocess
    try:
        res = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=5
        )
        if res.returncode == 0:
            changed = set()
            for line in res.stdout.splitlines():
                if len(line) > 3:
                    f = line[3:].strip()
                    if " -> " in f:
                        f = f.split(" -> ")[1].strip()
                    changed.add(os.path.abspath(os.path.join(repo_root, f)))
            return changed
    except (subprocess.SubprocessError, OSError) as err:
        sys.stderr.write(f"[DEBUG] Git status check unavailable: {err}\n")
    return None


def format_mentorship_card(defect: Any, file_rel: Any) -> Any:
    """
    Renders a bilingual, empathetic, actionable Mentorship Diagnostic card.
    """
    d_type = defect.get("type", "UNKNOWN_DEFECT")
    severity = defect.get("severity", "WARNING")
    line = defect.get("line", 1)
    msg = defect.get("message", "")

    color = RED if severity == "CRITICAL" else YELLOW

    guidance = {
        "EXCESSIVE_HARD_DELAY": {
            "why_vi": "Hard sleep làm test chạy chậm lãng phí và dễ gãy trên CI khi mạng hoặc CPU tải cao.",
            "why_en": "Static sleep causes slow test execution and non-deterministic flaky failures on CI.",
            "fix_diff": "- await page.waitForTimeout(5000);\n+ await page.waitForLoadState('domcontentloaded'); // or expect(locator).toBeVisible()"
        },
        "HARD_DELAY_ANTI_PATTERN": {
            "why_vi": "Sleep cố định tạo ra nợ kỹ thuật và làm giảm độ tin cậy của test suite.",
            "why_en": "Fixed delay anti-pattern introduces flakiness and slows down execution.",
            "fix_diff": "- time.sleep(2)\n+ page.wait_for_load_state('domcontentloaded') # or dynamic assertion"
        },
        "UNAWAITED_ASYNC_ASSERTION": {
            "why_vi": "Thiếu 'await' khiến assertion trả về Promise Pending mà không kiểm tra, dẫn đến test luôn pass ảo (false green).",
            "why_en": "Missing 'await' returns an unvalidated pending Promise, causing false-positive passes.",
            "fix_diff": "- expect(locator).toBeVisible();\n+ await expect(locator).toBeVisible();"
        },
        "SWALLOWED_EXCEPTION": {
            "why_vi": "Nuốt lỗi try-catch rỗng che giấu bug thật của hệ thống, khiến test xanh giả tạo.",
            "why_en": "Empty catch block silently swallows exceptions, hiding genuine application defects.",
            "fix_diff": "- catch (e) {}\n+ catch (e) { throw e; }"
        },
        "DANGLING_ASSERTION_NO_MATCHER": {
            "why_vi": "expect() không có matcher (.toBeVisible, .toHaveText) không thực hiện bất kỳ kiểm tra nào.",
            "why_en": "expect() without a chained matcher does not evaluate system state.",
            "fix_diff": "- expect(locator);\n+ expect(locator).toBeVisible();"
        },
        "TAUTOLOGICAL_ASSERTION": {
            "why_vi": "Assert luôn đúng (1==1, true==true) không kiểm tra logic thực tế, là biểu hiện của test rác.",
            "why_en": "Tautological assertion always evaluates to True without testing actual system behavior.",
            "fix_diff": "- expect(true).toBe(true);\n+ await expect(page.locator('#success')).toBeVisible();"
        },
        "FAKE_PASS_NO_ASSERTION": {
            "why_vi": "Test script chỉ tương tác nhưng không có câu lệnh assert xác minh kết quả mong đợi.",
            "why_en": "Test script interacts with AUT but lacks assertions to verify expected outcome.",
            "fix_diff": "+ await expect(page.locator('#dashboard')).toBeVisible();"
        }
    }

    info = guidance.get(d_type, {
        "why_vi": "Vi phạm tiêu chuẩn chất lượng kiểm thử trong AGENTS.md.",
        "why_en": "Violates test quality standards defined in AGENTS.md.",
        "fix_diff": f"# Vui lòng kiểm tra và sửa lỗi: {msg}"
    })

    card = []
    card.append(f"  {BOLD}╭─ {color}⚠️  [{severity}] {d_type}{RESET} ──────────────────────────────────────────{RESET}")
    card.append(f"  │ 📍 {BOLD}{file_rel}:{line}{RESET}")
    card.append(f"  │ ❌ {BOLD}Vấn đề / Problem:{RESET} {msg}")
    card.append(f"  │ 💡 {BOLD}Tại sao cần sửa / Why it matters:{RESET}")
    card.append(f"  │    🇻🇳 {info['why_vi']}")
    card.append(f"  │    🇬🇧 {info['why_en']}")
    card.append(f"  │ 🛠️  {BOLD}Gợi ý sửa nhanh / Suggested Fix:{RESET}")
    for diff_line in info['fix_diff'].splitlines():
        if diff_line.startswith("+"):
            card.append(f"  │    {GREEN}{diff_line}{RESET}")
        elif diff_line.startswith("-"):
            card.append(f"  │    {RED}{diff_line}{RESET}")
        else:
            card.append(f"  │    {CYAN}{diff_line}{RESET}")
    card.append(f"  {BOLD}╰──────────────────────────────────────────────────────────────────────────{RESET}\n")
    return "\n".join(card)

CrossFileAssertionMapDTO: Any
build_pom_assertion_index: Any
load_optional_tree_sitter_parser: Any
try:
    from tools.context.pom_assertion_indexer import (
        CrossFileAssertionMapDTO as _CFAMDTO,
        build_pom_assertion_index as _b_pom_idx,
        load_optional_tree_sitter_parser as _load_ts,
    )
    CrossFileAssertionMapDTO = _CFAMDTO
    build_pom_assertion_index = _b_pom_idx
    load_optional_tree_sitter_parser = _load_ts
except ImportError:
    CrossFileAssertionMapDTO = None
    build_pom_assertion_index = None
    load_optional_tree_sitter_parser = None

def parse_with_tree_sitter(file_path: Any, content: Any) -> Any:
    """
    Optional compiler-grade AST parsing via tree-sitter-language-pack when installed.
    Extracts syntactic AST trees for TypeScript, JavaScript, Java, Groovy, and C#.
    Returns None cleanly if tree-sitter-language-pack is unavailable or grammar is unsupported.
    """
    if load_optional_tree_sitter_parser is None:
        return None
    try:
        ext = os.path.splitext(file_path)[1].lower()
        parser = load_optional_tree_sitter_parser(ext)
        if parser is None:
            return None
        return parser.parse(bytes(content, "utf-8"))
    except Exception:
        return None


GENERIC_COLLISION_METHOD_NAMES = frozenset({
    "validate", "check", "verify", "ensure", "run", "execute", "process", "handle", "test", "init", "setup",
})

_JS_NEW_RE = re.compile(
    r"\b(?:const|let|var|final)\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?::\s*[A-Za-z_][A-Za-z0-9_<>]*\s*)?=\s*new\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("
)
_JAVA_NEW_RE = re.compile(
    r"\b([A-Z][A-Za-z0-9_]*)\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*new\s+[A-Za-z_][A-Za-z0-9_]*\s*\("
)
_PY_CALL_NEW_RE = re.compile(
    r"\b([A-Za-z_][A-Za-z0-9_]*)\s*=\s*([A-Z][A-Za-z0-9_]*)\s*\("
)
_RECEIVER_TYPE_ANNOT_RE = re.compile(
    r"\b([A-Za-z_][A-Za-z0-9_]*)\s*:\s*([A-Z][A-Za-z0-9_]*)\b"
)


_IMPORT_AS_ALIAS_RE = re.compile(
    r"\b([A-Z][A-Za-z0-9_]*)\s+as\s+([A-Z][A-Za-z0-9_]*)\b"
)


def _resolve_import_alias(class_name: Any, alias_map: Any) -> Any:
    current = class_name
    visited = set()
    for _ in range(5):
        if current in visited or current not in alias_map:
            break
        visited.add(current)
        current = alias_map[current]
    return current


def _extract_receiver_class_bindings(clean_code: Any, fixture_bindings: Any=None, barrel_aliases: Any=None) -> Any:
    """Infers local/fixture variable -> ClassName bindings from instantiations, type annotations, fixtures, and aliased imports."""
    alias_map = dict(barrel_aliases or {})
    if clean_code:
        for m in _IMPORT_AS_ALIAS_RE.finditer(clean_code):
            alias_map[m.group(2)] = m.group(1)

    bindings = {}
    if fixture_bindings:
        for fname, cls_name in fixture_bindings.items():
            bindings[fname] = _resolve_import_alias(cls_name, alias_map)

    if not clean_code:
        return bindings
    for m in _RECEIVER_TYPE_ANNOT_RE.finditer(clean_code):
        bindings[m.group(1)] = _resolve_import_alias(m.group(2), alias_map)
    for m in _JS_NEW_RE.finditer(clean_code):
        bindings[m.group(1)] = _resolve_import_alias(m.group(2), alias_map)
    for m in _JAVA_NEW_RE.finditer(clean_code):
        bindings[m.group(2)] = _resolve_import_alias(m.group(1), alias_map)
    for m in _PY_CALL_NEW_RE.finditer(clean_code):
        bindings[m.group(1)] = _resolve_import_alias(m.group(2), alias_map)
    return bindings


def _receiver_matches_class_stem(receiver: Any, class_name: Any) -> Any:
    """True when `receiver` (e.g. `orderPage`, `my_order_page`) matches `class_name` (`OrderPage`)."""
    r_norm = receiver.replace("_", "").lower()
    c_norm = class_name.replace("_", "").lower()
    return bool(c_norm) and r_norm.endswith(c_norm)


def extract_tree_sitter_test_spans(ts_tree: Any, source_bytes: Any) -> Any:
    """
    Walks a Tree-Sitter CST/AST tree to extract `(start_line_1_based, block_text)`
    for top-level/nested `test(...)`, `it(...)`, and `@Test` method declarations.
    """
    if ts_tree is None:
        return []
    root = getattr(ts_tree, "root_node", None)
    if root is None or bool(getattr(root, "has_error", False)):
        return []

    spans = []
    seen = set()

    def _slice(node: Any) -> Any:
        return source_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="replace")

    def _walk(node: Any) -> None:
        ntype = getattr(node, "type", "")
        if ntype == "call_expression":
            child_by_field = getattr(node, "child_by_field_name", None)
            fn_node = child_by_field("function") if callable(child_by_field) else None
            if fn_node is not None:
                fn_txt = _slice(fn_node).strip()
                if fn_txt in ("test", "it", "test.only", "it.only", "test.skip", "it.skip"):
                    sp = getattr(node, "start_point", None)
                    line_1 = (int(sp[0]) + 1) if (isinstance(sp, tuple) and len(sp) >= 1) else (
                        source_bytes[: int(getattr(node, "start_byte", 0))].count(b"\n") + 1
                    )
                    key = (line_1, int(getattr(node, "start_byte", 0)))
                    if key not in seen:
                        seen.add(key)
                        spans.append((line_1, _slice(node)))
                    return
        elif ntype == "method_declaration":
            txt = _slice(node)
            if "@Test" in txt or re.search(r"\b(?:void|def)\s+test[A-Za-z0-9_]*\s*\(", txt):
                sp = getattr(node, "start_point", None)
                line_1 = (int(sp[0]) + 1) if (isinstance(sp, tuple) and len(sp) >= 1) else (
                    source_bytes[: int(getattr(node, "start_byte", 0))].count(b"\n") + 1
                )
                key = (line_1, int(getattr(node, "start_byte", 0)))
                if key not in seen:
                    seen.add(key)
                    spans.append((line_1, txt))
                return

        for child in getattr(node, "children", None) or ():
            _walk(child)

    _walk(root)
    return spans


@dataclass
class _FileReceivers:
    """Resolve receiver bindings lazily, scoped to one file and its assertion index."""

    source: str
    bindings: dict[str, str] | None = None

    def lookup(self, receiver: str, assertion_map: Any) -> str | None:
        if self.bindings is None:
            self.bindings = _extract_receiver_class_bindings(
                self.source,
                fixture_bindings=getattr(assertion_map, "fixture_class_bindings", None),
                barrel_aliases=getattr(assertion_map, "barrel_aliases", None),
            )
        return self.bindings.get(receiver)


def _match_cross_file_assertions(
    clean_code: Any, assertion_map: Any, file_clean_code: Any = None, *, receivers: _FileReceivers | None = None,
) -> Any:
    """
    Counts invocations of verified cross-file Page Object assertion helpers in `clean_code`
    with receiver-class disambiguation to prevent unqualified method collisions.
    """
    if not assertion_map or not getattr(assertion_map, "assertion_methods", None):
        return 0
    methods = assertion_map.assertion_methods
    if not methods:
        return 0
    qualified_map = getattr(assertion_map, "qualified_class_methods", None) or {}
    unqualified_set = getattr(assertion_map, "unqualified_assertion_methods", None)
    if receivers is None:
        receivers = _FileReceivers(file_clean_code if file_clean_code is not None else clean_code)

    hits = 0
    call_re = re.compile(r'(?:(\b[A-Za-z_][A-Za-z0-9_]*)\s*\.\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*\(')
    for m in call_re.finditer(clean_code):
        receiver = m.group(1)
        callee = m.group(2)
        if callee not in methods:
            continue

        if not qualified_map:
            hits += 1
            continue

        owning_classes = [cls_name for cls_name, cls_methods in qualified_map.items() if callee in cls_methods]

        if not receiver:
            if unqualified_set is not None and callee in unqualified_set:
                hits += 1
            elif not owning_classes and callee not in GENERIC_COLLISION_METHOD_NAMES:
                hits += 1
            continue

        if receiver in ("this", "self", "super"):
            hits += 1
            continue

        bound_cls = receivers.lookup(receiver, assertion_map)
        if bound_cls:
            if callee in qualified_map.get(bound_cls, set()):
                hits += 1
            continue

        if any(_receiver_matches_class_stem(receiver, cls_name) for cls_name in owning_classes):
            hits += 1
            continue

        if callee not in GENERIC_COLLISION_METHOD_NAMES and owning_classes:
            hits += 1

    return hits


def _discover_lazy_assertion_map(file_path: Any) -> Any:
    """Lazily builds a small local POM assertion index for standalone analyze_script() calls."""
    if build_pom_assertion_index is None:
        return None
    import tempfile
    abs_file = os.path.abspath(file_path)
    parent = os.path.dirname(abs_file)
    sys_tmp = os.path.abspath(tempfile.gettempdir())
    if not parent or parent == sys_tmp or parent == os.path.dirname(parent) or parent == REPO_ROOT:
        return None
    base_name = os.path.basename(parent).lower()
    candidate_root = parent
    if base_name in ("tests", "test", "e2e", "specs", "spec", "cypress", "scripts"):
        grandparent = os.path.dirname(parent)
        if grandparent and grandparent != sys_tmp and grandparent != REPO_ROOT and grandparent != os.path.dirname(grandparent):
            candidate_root = grandparent
    return build_pom_assertion_index(candidate_root, max_depth=3, max_files=200)

from tools.lint.assertion_evidence import (
    TAUTOLOGY_PATTERN, has_assertion,
    mock_latency_lines, test_spans, without_action_calls, python_action_names,
)
from tools.lint import assertion_evidence, managed_tests
from tools.lint.lint_policy import FilePolicy, compile_policy, read_config

# Public pattern used by legacy CLI clients.
ASSERTION_PATTERN = assertion_evidence.ASSERTION_PATTERN

# Rule L1 & L5: Empty catch / swallowed exceptions across JS/TS/Groovy/Java and Python
# Also catches try/catch that only console.log/logger.error, promise .catch(() => {}),
# or dummy assignment bypasses like `_ = err`, `_ = e`, `_ = False`, `const _ = err;`
EMPTY_CATCH_PATTERN = re.compile(
    r'(?:catch\s*(?:\([^\)]*\))?\s*\{\s*(?:(?:console|logger|log)\.(?:log|warn|error|info)\([^)]*\);?\s*|(?:const|let|var|def)?\s*_\s*=\s*[^;]+;?\s*)?\}'
    r'|\.catch\s*\(\s*(?:\([^)]*\)|[a-zA-Z0-9_]+)?\s*=>\s*\{\s*(?:(?:console|logger|log)\.(?:log|warn|error|info)\([^)]*\);?\s*|(?:const|let|var|def)?\s*_\s*=\s*[^;]+;?\s*)?\}\s*\)'
    r'|\bexcept(?:\s+[^:]*)?:\s*(?:pass|\.\.\.|_\s*=\s*[^#\n;]+)(?:\s*$|\s*#))',
    re.MULTILINE
)

# Whitelisted best-effort compatibility calls (UTF-8 console reconfigure, file
# permission chmod, stream flush, stream set_blocking). An empty catch guarding ONLY these is an
# intentional no-op-on-failure idiom, not a swallowed test failure.
BENIGN_TRY_CALL_PATTERN = re.compile(
    r'^[\w\.]*\.(?:reconfigure|chmod|flush|set_blocking)\s*\('
)

OPTIONAL_IMPORT_STMT_PATTERN = re.compile(
    r'^(?:import\s+[^;\n]+|from\s+[^;\s]+\s+import\s+[^;\n]+)$'
)

IMPORT_ERROR_EXCEPT_PATTERN = re.compile(
    r'^except\s+(?:ImportError|ModuleNotFoundError'
    r'|\(\s*(?:ImportError|ModuleNotFoundError)(?:\s*,\s*(?:ImportError|ModuleNotFoundError))*\s*\))'
    r'(?:\s+as\s+[A-Za-z_]\w*)?\s*:'
)

def find_dangling_expects(clean_code: Any, raw_lines: Any) -> Any:
    """
    Detects dangling expect(...) calls lacking chained matchers (e.g. expect(page) without .toBeVisible()).
    Correctly handles nested parentheses and multiline expect(...) chains.
    """
    dangling = []
    pattern = re.compile(r'(?:await\s+)?\bexpect(?:\.soft|\.poll)?\s*\(')
    for m in pattern.finditer(clean_code):
        start_idx = m.end()
        depth = 1
        pos = start_idx
        max_scan = min(len(clean_code), start_idx + 1200)
        while pos < max_scan and depth > 0:
            ch = clean_code[pos]
            if ch == '(':
                depth += 1
            elif ch == ')':
                depth -= 1
            elif ch == ';' and depth > 0:
                # Malformed unclosed expect terminated by statement semicolon
                break
            pos += 1
        if depth == 0:
            rest = clean_code[pos:].lstrip()
            if not rest.startswith('.'):
                line_no = clean_code[:m.start()].count("\n") + 1
                raw_line = raw_lines[line_no - 1].strip() if line_no <= len(raw_lines) else ""
                dangling.append((line_no, raw_line))
    return dangling

# Rule L4: Unawaited Playwright assertions in JS/TS
# Expanded with all standard Playwright async matchers, optional .not modifier, and multiline chains
PLAYWRIGHT_ASYNC_MATCHERS = (
    r'(?:toBeVisible|toBeHidden|toHaveText|toHaveValue|toHaveCount|toBeEnabled|toBeDisabled|'
    r'toBeChecked|toHaveURL|toContainText|toHaveTitle|toHaveAttribute|toHaveClass|toHaveId|'
    r'toBeFocused|toBeEmpty|toBeAttached|toBeInViewport|toBeOK)'
)
UNAWAITED_EXPECT_PATTERN = re.compile(
    r'\bexpect(?:\.soft|\.poll)?\s*\([^;]{1,300}?\)\s*(?:\.\s*not)?\s*\.\s*' + PLAYWRIGHT_ASYNC_MATCHERS + r'\s*\(',
    re.MULTILINE | re.DOTALL
)

# Rule 3: Flaky Static Delays across Groovy, Java, Playwright (JS/TS/Python), Pytest/Python, Cypress
# Millisecond-based delays: Thread.sleep(ms), waitForTimeout(ms), wait_for_timeout(ms), cy.wait(ms)
MS_DELAY_PATTERN = re.compile(
    r'\b(?:Thread\.[sS]leep|Task\.Delay|WaitForTimeoutAsync|(?:page\.)?waitForTimeout|(?:page\.)?wait_for_timeout|cy\.wait)\s*\(\s*([^)]+)\s*\)'
)

# Second-based delays: WebUI.delay(sec), time.sleep(sec), asyncio.sleep(sec)
SEC_DELAY_PATTERN = re.compile(
    r'\b(?:WebUI\.delay|time\.sleep|asyncio\.sleep)\s*\(\s*([^)]+)\s*\)'
)

# Backward-compatibility alias
THREAD_SLEEP_PATTERN = MS_DELAY_PATTERN


_HASH_COMMENT_EXTS = frozenset({".py", ".sh", ".bash", ".zsh", ".yaml", ".yml", ".rb", ".r", ".toml"})
_JS_TS_EXTS = frozenset({".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"})

_LEXER_HASH_PATTERN = re.compile(
    r'(?P<TRIPLE_DOUBLE>"""[\s\S]*?""")|'
    r'(?P<TRIPLE_SINGLE>\'\'\'[\s\S]*?\'\'\')|'
    r'(?P<DOUBLE_STRING>"(?:\\.|[^"\\])*")|'
    r'(?P<SINGLE_STRING>\'(?:\\.|[^\'\\])*\')|'
    r'(?P<HASH_COMMENT>#[^\r\n]*)',
    re.DOTALL,
)

_LEXER_JS_PATTERN = re.compile(
    r'(?P<TEMPLATE_LITERAL>`(?:\\.|[^`\\])*`)|'
    r'(?P<DOUBLE_STRING>"(?:\\.|[^"\\])*")|'
    r'(?P<SINGLE_STRING>\'(?:\\.|[^\'\\])*\')|'
    r'(?P<BLOCK_COMMENT>/\*.*?\*/)|'
    r'(?P<LINE_COMMENT>//[^\r\n]*)',
    re.DOTALL,
)

_LEXER_CSTYLE_PATTERN = re.compile(
    r'(?P<VERBATIM>@"(?:[^"]|"")*")|'
    r'(?P<TRIPLE_DOUBLE>"""[\s\S]*?""")|'
    r'(?P<TRIPLE_SINGLE>\'\'\'[\s\S]*?\'\'\')|'
    r'(?P<DOUBLE_STRING>"(?:\\.|[^"\\])*")|'
    r'(?P<SINGLE_STRING>\'(?:\\.|[^\'\\])*\')|'
    r'(?P<BLOCK_COMMENT>/\*.*?\*/)|'
    r'(?P<LINE_COMMENT>//[^\r\n]*)',
    re.DOTALL,
)


def strip_comments_and_strings(source_code: Any, preserve_newlines: bool=True, file_ext: str=".py") -> Any:
    """
    Lexically strips block comments, line comments, multiline strings,
    and quoted literals scoped by file extension while preserving line numbering.
    Supports JS/TS backtick template literals and avoids treating '#' inside
    JS/TS/Java/Groovy selectors as hash comments.
    """
    ext = (file_ext or ".py").lower()
    if ext in _JS_TS_EXTS:
        pattern = _LEXER_JS_PATTERN
    elif ext in _HASH_COMMENT_EXTS:
        pattern = _LEXER_HASH_PATTERN
    else:
        pattern = _LEXER_CSTYLE_PATTERN

    def replacer(match: Any) -> Any:
        text = match.group(0)
        if preserve_newlines:
            if "\n" not in text and "\r" not in text:
                return " " * len(text)
            return re.sub(r'[^\r\n]', ' ', text)
        return ' '

    return pattern.sub(replacer, source_code)


def _is_benign_empty_catch(clean_code: Any, match_start: Any, match_text: str = "") -> bool:
    """
    True when an empty catch block exclusively guards whitelisted best-effort
    calls (e.g. sys.stdout.reconfigure(), os.chmod()) or Python optional-import
    guards (`try: import ... except ImportError: pass`).
    """
    except_header = (match_text or clean_code[match_start:]).lstrip()
    is_import_error_except = bool(IMPORT_ERROR_EXCEPT_PATTERN.match(except_header))
    body_lines: List[Any] = []
    for line in reversed(clean_code[:match_start].splitlines()):
        stripped = line.strip()
        if not stripped:
            continue
        if re.match(r'try\s*(?:[:{]|$)', stripped):
            if not body_lines:
                return False
            if all(BENIGN_TRY_CALL_PATTERN.match(bl) for bl in body_lines):
                return True
            return is_import_error_except and all(OPTIONAL_IMPORT_STMT_PATTERN.match(bl) for bl in body_lines)
        body_lines.append(stripped)
    return False


def _format_display_relpath(file_path: str, base_root: str) -> str:
    """Compute forward-slash display path without emitting parent-escape '../' prefixes."""
    try:
        real_file = os.path.realpath(file_path)
        real_root = os.path.realpath(base_root)
        rel = os.path.relpath(real_file, real_root)
    except ValueError:
        return os.path.abspath(file_path).replace("\\", "/")
    if rel == ".." or rel.startswith(".." + os.sep):
        return os.path.abspath(file_path).replace("\\", "/")
    return rel.replace("\\", "/")


def load_config(repo_root: Any=None, config_path: Any=None) -> Any:
    return read_config(Path(repo_root or REPO_ROOT), Path(config_path) if config_path else None)


def load_baseline(baseline_path: Any) -> Any:
    """Loads existing baseline findings to suppress known technical debt."""
    if not baseline_path or not os.path.exists(baseline_path):
        return set()
    try:
        with open(baseline_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            items = data.get("defects", data) if isinstance(data, dict) else data
            signatures = set()
            for it in items:
                f_path = it.get("file", "").replace("\\", "/")
                d_type = it.get("type", "").upper()
                d_line = it.get("line")
                if d_line is not None:
                    try:
                        signatures.add((f_path, d_type, int(d_line)))
                    except (ValueError, TypeError):
                        signatures.add((f_path, d_type, d_line))
            return signatures
    except (OSError, json.JSONDecodeError):
        return set()


def save_baseline(baseline_path: Any, all_defects: Any) -> None:
    """Saves current findings into a baseline JSON file."""
    os.makedirs(os.path.dirname(os.path.abspath(baseline_path)), exist_ok=True)
    with open(baseline_path, "w", encoding="utf-8") as f:
        json.dump({
            "generated_at": datetime.now().isoformat(),
            "total_defects": len(all_defects),
            "defects": all_defects
        }, f, indent=2, ensure_ascii=False)


def format_sarif(report_data: Any) -> Any:
    """Formats findings in standard SARIF 2.1.0 JSON format for GitHub Code Scanning."""
    results = []
    rules_dict = {}
    for d in report_data.get("all_defects", []):
        rule_id = d.get("type", "STATIC_DEFECT")
        if rule_id not in rules_dict:
            rules_dict[rule_id] = {
                "id": rule_id,
                "shortDescription": {"text": d.get("message", rule_id)},
                "defaultConfiguration": {
                    "level": "error" if d.get("severity") == "CRITICAL" else "warning"
                }
            }
        results.append({
            "ruleId": rule_id,
            "level": "error" if d.get("severity") == "CRITICAL" else "warning",
            "message": {"text": d.get("message", "")},
            "locations": [{
                "physicalLocation": {
                    "artifactLocation": {"uri": d.get("file", "")},
                    "region": {"startLine": max(1, d.get("line", 1))}
                }
            }]
        })
    sarif_doc = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{
            "tool": {
                "driver": {
                    "name": "synapse-infer-linter",
                    "version": "2.3.0",
                    "rules": list(rules_dict.values())
                }
            },
            "results": results
        }]
    }
    return json.dumps(sarif_doc, indent=2, ensure_ascii=False)


def format_junit(report_data: Any) -> Any:
    """Formats findings in standard JUnit XML format."""
    total = max(1, report_data.get("total_scripts", 0))
    defects = report_data.get("all_defects", [])
    failures = len([d for d in defects if d.get("severity") == "CRITICAL"])
    warnings = len([d for d in defects if d.get("severity") != "CRITICAL"])
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        f'<testsuite name="synapse-infer-linter" tests="{max(total, len(defects))}" failures="{failures}" errors="{warnings}">'
    ]
    for d in defects:
        cname = d.get("file", "").replace("/", ".").replace("\\", ".")
        tname = f"{d.get('type')}_L{d.get('line', 1)}"
        msg = html_lib.escape(d.get("message", ""))
        tag = "failure" if d.get("severity") == "CRITICAL" else "error"
        lines.append(f'  <testcase classname="{cname}" name="{tname}">')
        lines.append(f'    <{tag} message="{msg}" type="{d.get("type")}">Line {d.get("line", 1)}: {msg}</{tag}>')
        lines.append('  </testcase>')
    if not defects:
        lines.append('  <testcase classname="synapse.linter" name="clean_run"/>')
    lines.append('</testsuite>')
    return "\n".join(lines)


def classify_file_role(file_path: str, content: str = "") -> str:
    """
    Classifies a source file into:
      - 'CONFIG': Configuration files (playwright.config, cypress.config, conftest, wdio.conf, jest.config)
      - 'PAGE_OBJECT': Page Classes / POM (files in pages/, ending in Page.ts/js/py/groovy/java, or BasePage)
      - 'HELPER': Utilities / Fixtures / Custom Keywords (files in helpers/, fixtures/, utils/, support/)
      - 'TEST_SCRIPT': Test specifications / test cases (test_*, *test, *.spec, *.cy, *.tc, files in tests/, Scripts/)
    """
    norm = file_path.replace("\\", "/").lower()
    base = os.path.basename(norm)
    parts = norm.split("/")[:-1]

    # 1. Config files
    if any(cfg in base for cfg in ["playwright.config", "cypress.config", "wdio.conf", "jest.config", "karma.conf", "conftest.py", "tsconfig"]):
        return "CONFIG"
    if any(p in ("config", ".config") for p in parts):
        return "CONFIG"

    if (base.startswith("test_") and base.endswith(".py")) or base.endswith("_test.py"):
        return "TEST_SCRIPT"
    if base.endswith((".ts", ".tsx", ".js", ".jsx")) and re.search(
            r"(?<![\w.])(?:it|test)(?:\.(?:only|skip|fixme))?\s*\(.+?\)", content, re.DOTALL):
        return "TEST_SCRIPT"
    if base.startswith("mock-server.") or "mocks" in parts:
        return "HELPER"

    # 2. Page Objects (Clean POM)
    if any(p in ("pages", "page_objects", "page-objects", "po") for p in parts) or \
       ("keywords" in parts and "pages" in norm):
        return "PAGE_OBJECT"
    if re.search(r'(^|_)basepage\b', base) or re.search(r'[a-z0-9_]page\.(ts|js|py|groovy|java)$', base):
        return "PAGE_OBJECT"
    if content and (re.search(r'\bclass\s+[A-Za-z0-9_]*Page\b', content) or re.search(r'\bextends\s+BasePage\b', content)):
        return "PAGE_OBJECT"

    # 3. Helpers & Fixtures / Tools & Utilities / Benchmarks
    if any(p in ("fixtures", "helpers", "utils", "support", "tools", "bin", "benchmarks", "benchmark") for p in parts):
        return "HELPER"
    if any(base.endswith(sfx) for sfx in ("helper.ts", "helper.js", "helper.py", "helper.groovy", "utils.ts", "utils.js", "utils.py", "fixture.ts", "fixture.js")):
        return "HELPER"

    # 4. Test Scripts
    test_suffixes = ("_test.py", ".spec.ts", ".spec.js", ".test.ts", ".test.js", ".cy.js", ".cy.ts", ".spec.jsx", ".test.jsx", ".tc", "test.java", "tests.java", "spec.groovy")
    if base.startswith("test_") or base.endswith(test_suffixes):
        return "TEST_SCRIPT"
    if any(p in ("tests", "test", "e2e", "specs", "cypress") for p in parts):
        return "TEST_SCRIPT"
    if "scripts" in parts:
        if file_path.endswith((".groovy", ".tc")) or base.startswith("test_") or base.endswith(test_suffixes):
            return "TEST_SCRIPT"
        return "HELPER"

    # Default fallback: standalone script without directory context
    return "TEST_SCRIPT"


def _python_assertion_reason(test: Any) -> Any:
    if isinstance(test, ast.Constant) and test.value is True:
        return "Constant True assertion. Assert the observed result against the expected value instead."
    if not isinstance(test, ast.Compare) or len(test.ops) != 1:
        return None
    op, right = test.ops[0], test.comparators[0]
    if isinstance(op, ast.Eq) and ast.dump(test.left) == ast.dump(right):
        return "Both sides use the same expression, so there is no independent expected value. Compare the actual result with an expected value from the test case."
    if not isinstance(test.left, ast.Call) or getattr(test.left.func, "id", None) != "len":
        return None
    if isinstance(op, ast.GtE) and isinstance(right, ast.Constant) and right.value == 0:
        return "len() is non-negative by definition. Compare the length with the expected count."
    if isinstance(op, ast.Gt) and isinstance(right, ast.UnaryOp) and isinstance(right.op, ast.USub):
        magnitude = right.operand
        if isinstance(magnitude, ast.Constant) and isinstance(magnitude.value, (int, float)) and magnitude.value > 0:
            return "len() is non-negative by definition. Compare the length with the expected count."
    return None


def _calls_without_teardown(function: Any) -> Any:
    first_creation = None
    for node in ast.walk(function):
        if isinstance(node, ast.Try) and node.finalbody:
            return None
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "id", getattr(node.func, "attr", ""))
        if re.search(r"^(?:delete|teardown|cleanup|drop|purge|remove)\w*", name, re.I) or name == "addCleanup":
            return None
        if first_creation is None and (
            re.search(r"^(?:create_entity|insert_entity|seed_data|generate_user|create_customer)\b", name, re.I)
            or name in ("uniqueCode", "DataGenerator")
        ):
            first_creation = node
    return first_creation


def _scan_python_test_ast(content: Any, file_path: Any, raw_lines: Any) -> Any:
    try:
        try:
            tree = ast.parse(content, filename=file_path)
        except IndentationError:
            import textwrap
            tree = ast.parse(textwrap.dedent(content), filename=file_path)
    except (SyntaxError, ValueError) as err:
        logging.getLogger("infer_linter").debug("AST parse skipped due to syntax error: %s", err)
        return []

    findings = []
    for node in ast.walk(tree):
        line = node.lineno if hasattr(node, "lineno") else 1
        raw = raw_lines[line - 1].strip() if line <= len(raw_lines) else ""
        if isinstance(node, ast.Assert):
            reason = _python_assertion_reason(node.test)
            if reason:
                findings.append({"type": "TAUTOLOGICAL_ASSERTION", "severity": "CRITICAL", "line": line,
                                 "message": f"Tautological assertion detected via AST ('{raw}'). {reason}"})
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and getattr(node.value.func, "id", None) == "expect":
            findings.append({"type": "DANGLING_ASSERTION_NO_MATCHER", "severity": "CRITICAL", "line": line,
                             "message": f"Dangling expect() call without matcher detected via AST ('{raw}')."})
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not (node.name.startswith("test_") or node.name.endswith("_test")):
            continue
        creation = _calls_without_teardown(node)
        if creation is not None:
            line = creation.lineno
            raw = raw_lines[line - 1].strip() if line <= len(raw_lines) else ""
            findings.append({"type": "ORPHAN_DATA_RISK", "severity": "WARNING", "line": line,
                             "message": f"Test data creation detected without paired teardown cleanup ('{raw}'). Risk of DB state pollution per AGENTS.md Rule 1.3."})
    return findings


def _is_suppressed(line: Any, defect_type: Any) -> Any:
    match = re.search(r"synapse-ignore:\s*([A-Za-z0-9_,\s*\-]+)", line, re.I)
    if not match:
        return False
    rules = {rule.strip().upper() for rule in match[1].split(",")}
    return bool(rules & {"*", "ALL", defect_type})


def analyze_script(
    file_path: str,
    baseline_set: Any = None,
    disabled_rules: Any = None,
    assertion_map: Any = None,
    source_content: Any = None,
    repo_root: Any = None,
    *, policy: FilePolicy = FilePolicy(),
    assertion_map_loader: Any = None,
) -> Dict[str, Any]:
    """Performs static rule scanning on a single test script or automation asset (on-disk or in-memory)."""
    rel_path = _format_display_relpath(file_path, repo_root or REPO_ROOT)

    if source_content is not None:
        content = source_content
    else:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()

    file_ext = os.path.splitext(file_path)[1].lower() or ".py"
    clean_code = strip_comments_and_strings(content, preserve_newlines=True, file_ext=file_ext)
    role = classify_file_role(file_path, content=clean_code)
    managed = file_ext in (".java", ".cs")
    methods = managed_tests.spans(clean_code, file_ext) if managed else []
    if methods:
        role = "TEST_SCRIPT"
    elif file_ext == ".cs" and role == "TEST_SCRIPT" and not re.search(r"Tests?\.cs$", file_path):
        role = "HELPER"

    # Config files have zero test assertions by definition
    if role == "CONFIG":
        return {
            "file": rel_path,
            "role": role,
            "defects": [],
            "is_clean": True,
            "ast_backend": "none",
            "cross_file_assertions_resolved": 0,
        }

    defects: List[dict[str, Any]] = []

    clean_lines = [line.strip() for line in clean_code.splitlines()]

    raw_lines = content.splitlines()

    # Optional Tree-Sitter AST pass for non-Python polyglot languages
    ast_backend = "python_ast" if file_ext == ".py" else "stdlib_state_machine"
    ts_tree = None
    if file_ext in (".ts", ".tsx", ".js", ".jsx", ".java", ".groovy", ".cs"):
        ts_tree = parse_with_tree_sitter(file_path, content)
        if ts_tree is not None:
            ast_backend = "tree_sitter"

    _scan_common_rules(clean_code, raw_lines, role, defects)
    if file_ext == ".py":
        _scan_python_contract_hygiene(content, raw_lines, defects)
    cross_file_resolved = _scan_test_rules(
        file_path, content, clean_code, clean_lines, raw_lines, file_ext, role,
        managed, methods, ts_tree, policy, assertion_map, defects,
        assertion_map_loader=assertion_map_loader,
    )
    return _visible_findings(
        defects, disabled_rules, policy, raw_lines, baseline_set, file_path, rel_path,
        role, ast_backend, cross_file_resolved,
    )


def _is_vacuous_lambda_body(node: ast.AST) -> str | None:
    """Returns reason when a contract lambda body is vacuously true."""
    if isinstance(node, ast.Constant) and bool(node.value):
        return "constant truthy literal"
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        if isinstance(node.operand, ast.Constant) and not bool(node.operand.value):
            return "negated falsy constant"
    if isinstance(node, ast.Compare) and len(node.ops) == 1 and len(node.comparators) == 1:
        if isinstance(node.ops[0], (ast.Eq, ast.LtE, ast.GtE, ast.Is)):
            if ast.dump(node.left) == ast.dump(node.comparators[0]):
                return "reflexive comparison"
    if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
        for val in node.values:
            if _is_vacuous_lambda_body(val) is not None:
                return "disjunction with tautology"
    return None


def _is_silent_contract_handler(handler: ast.ExceptHandler) -> bool:
    exc = handler.type
    if exc is None:
        return False
    items = exc.elts if isinstance(exc, ast.Tuple) else [exc]
    catches_contract = any(
        (item.id if isinstance(item, ast.Name) else (item.attr if isinstance(item, ast.Attribute) else ""))
        == "ContractViolationError"
        for item in items
    )
    if not catches_contract or not handler.body:
        return False
    for stmt in handler.body:
        if isinstance(stmt, ast.Pass):
            continue
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and stmt.value.value is Ellipsis:
            continue
        if isinstance(stmt, ast.Assign) and all(isinstance(t, ast.Name) and t.id == "_" for t in stmt.targets):
            continue
        return False
    return True


def _decorator_contract_name(dec: ast.expr) -> str:
    if not isinstance(dec, ast.Call) or not dec.args:
        return ""
    func = dec.func
    name = func.id if isinstance(func, ast.Name) else (func.attr if isinstance(func, ast.Attribute) else "")
    return name if name in ("requires", "ensures") else ""


def _scan_python_contract_hygiene(content: str, raw_lines: List[str], defects: List[dict[str, Any]]) -> None:
    """Flags vacuous @requires/@ensures decorators and silenced ContractViolationError blocks."""
    try:
        tree = ast.parse(content)
    except (SyntaxError, ValueError):
        # Python 3.10 raises ValueError for NUL bytes, newer versions raise SyntaxError.
        if "\x00" in content:
            defects.append({
                "type": "INVALID_PYTHON_SOURCE",
                "severity": "CRITICAL",
                "line": content.count("\n", 0, content.index("\x00")) + 1,
                "message": "Python source contains a null byte and cannot be parsed.",
            })
        return

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in node.decorator_list:
                name = _decorator_contract_name(dec)
                if not name:
                    continue
                assert isinstance(dec, ast.Call)
                lam = dec.args[0]
                reason = _is_vacuous_lambda_body(lam.body) if isinstance(lam, ast.Lambda) else None
                if reason is not None:
                    defects.append({
                        "type": "TAUTOLOGICAL_CONTRACT",
                        "severity": "CRITICAL",
                        "line": dec.lineno,
                        "message": f"@{name} decorator is vacuously true ({reason}).",
                    })
        elif isinstance(node, ast.ExceptHandler) and _is_silent_contract_handler(node):
            line_text = raw_lines[node.lineno - 1] if node.lineno <= len(raw_lines) else ""
            if _is_suppressed(line_text, "SWALLOWED_CONTRACT_VIOLATION"):
                continue
            defects.append({
                "type": "SWALLOWED_CONTRACT_VIOLATION",
                "severity": "CRITICAL",
                "line": node.lineno,
                "message": "ContractViolationError caught and silenced without handling.",
            })


def _scan_common_rules(clean_code: str, raw_lines: List[str], role: str, defects: List[dict[str, Any]]) -> None:
    """Inspect delay and exception patterns for all non-configuration assets."""
    # Code quality checks across all automation assets (Test Scripts, Page Objects, Helpers)
    # Rule 2: Swallowed Exceptions (empty catch blocks)
    for match in EMPTY_CATCH_PATTERN.finditer(clean_code):
        if _is_benign_empty_catch(clean_code, match.start(), match.group(0)):
            continue
        line_no = clean_code[:match.start()].count("\n") + 1
        defects.append({
            "type": "SWALLOWED_EXCEPTION",
            "severity": "CRITICAL",
            "line": line_no,
            "message": "Empty catch block or dummy suppression (_ = err) detected. Swallowed exceptions cause false-pass test runs."
        })

    simulated = mock_latency_lines(clean_code) if role == "HELPER" else set()
    # Rule 3: Flaky Static Delays (Playwright, Cypress, Pytest, Katalon, Java/Groovy)
    for idx, line in enumerate(clean_code.splitlines(), 1):
        # Both delay patterns require a call with a nonempty argument.
        if idx in simulated or "(" not in line or ")" not in line:
            continue
        raw_line = raw_lines[idx - 1].strip() if idx <= len(raw_lines) else line.strip()
        # Millisecond delays
        m_ms = MS_DELAY_PATTERN.search(line)
        if m_ms:
            arg = m_ms.group(1).strip()
            # F08: Ignore Cypress route alias waits like cy.wait('@getUsers')
            delay_val = int(arg) if arg.isdigit() else 0
            if delay_val > 0:
                is_excessive = delay_val >= 3000
                d_type = "EXCESSIVE_HARD_DELAY" if is_excessive else "HARD_DELAY_ANTI_PATTERN"
                sev = "CRITICAL" if (is_excessive and role == "TEST_SCRIPT") else "WARNING"
                defects.append({
                    "type": d_type,
                    "severity": sev,
                    "line": idx,
                    "message": f"Static sleep of {delay_val}ms found ('{raw_line}'). {'Prohibited in test scripts by AGENTS.md Rule 1.4. ' if is_excessive else ''}Replace with dynamic Smart Wait (waitForElement/networkidle)."
                })
                continue
            if re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", arg) and not line.strip().startswith("cy.wait"):
                defects.append({
                    "type": "HARD_DELAY_ANTI_PATTERN",
                    "severity": "WARNING",
                    "line": idx,
                    "message": f"Static sleep with variable/expression '{arg}' found ('{raw_line}'). Replace with dynamic Smart Wait."
                })
                continue

        # Second delays
        m_sec = SEC_DELAY_PATTERN.search(line)
        if m_sec:
            arg = m_sec.group(1).strip()
            try:
                delay_sec = float(arg)
                if delay_sec > 0:
                    delay_ms = int(delay_sec * 1000)
                    delay_str = f"{delay_sec:g}"
                    is_excessive = delay_ms >= 3000
                    d_type = "EXCESSIVE_HARD_DELAY" if is_excessive else "HARD_DELAY_ANTI_PATTERN"
                    sev = "CRITICAL" if (is_excessive and role == "TEST_SCRIPT") else "WARNING"
                    defects.append({
                        "type": d_type,
                        "severity": sev,
                        "line": idx,
                        "message": f"Static sleep of {delay_str}s ({delay_ms}ms) found ('{raw_line}'). {'Prohibited in test scripts by AGENTS.md Rule 1.4. ' if is_excessive else ''}Replace with dynamic Smart Wait (waitForElement/networkidle)."
                    })
            except ValueError:
                if re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', arg):
                    defects.append({
                        "type": "HARD_DELAY_ANTI_PATTERN",
                        "severity": "WARNING",
                        "line": idx,
                        "message": f"Static sleep with variable/expression '{arg}' found ('{raw_line}'). Replace with dynamic Smart Wait."
                    })


def _scan_tautologies(clean_code: str, raw_lines: List[str], defects: List[dict[str, Any]]) -> None:
    # Rule 4 (L3): Tautological Assertions
    for idx, line in enumerate(clean_code.splitlines(), 1):
        # All alternatives start with assert or expect. Preserve Unicode IGNORECASE semantics.
        folded = line.lower()
        if "assert" not in folded and "expect" not in folded and line.isascii():
            continue
        if TAUTOLOGY_PATTERN.search(line):
            raw_line = raw_lines[idx - 1].strip() if idx <= len(raw_lines) else line.strip()
            defects.append({
                "type": "TAUTOLOGICAL_ASSERTION",
                "severity": "CRITICAL",
                "line": idx,
                "message": f"Tautological assertion detected ('{raw_line}'). This check cannot distinguish the expected behavior from an incorrect result. Compare the actual result with an independent expected value."
            })


def _scan_test_rules(
    file_path: str, content: str, clean_code: str, clean_lines: List[str], raw_lines: List[str],
    file_ext: str, role: str, managed: bool, methods: Any, ts_tree: Any, policy: FilePolicy,
    assertion_map: Any, defects: List[dict[str, Any]], *, assertion_map_loader: Any = None,
) -> int:
    """Append assertion diagnostics in rule order and count indirect checks."""
    cross_file_resolved = 0
    # Test Script Specific Invariants (Do NOT apply to Page Objects or Helpers)
    if role == "TEST_SCRIPT":
        executable_lines = [
            line for line in clean_lines
            if line and not line.startswith("import ") and not line.startswith("package ") and not line.startswith("from ")
        ]
        # Rule 1: Empty Test Script
        if len(executable_lines) == 0:
            defects.append({
                "type": "EMPTY_TEST_SCRIPT",
                "severity": "CRITICAL",
                "line": 1,
                "message": "Test script is empty or contains only comments/imports."
            })

        _scan_tautologies(clean_code, raw_lines, defects)

        # Rule 4.1: Dangling expect(...) calls without chained matcher
        for d_line, d_raw in find_dangling_expects(clean_code, raw_lines):
            defects.append({
                "type": "DANGLING_ASSERTION_NO_MATCHER",
                "severity": "CRITICAL",
                "line": d_line,
                "message": f"Dangling expect() call without matcher detected ('{d_raw}'). expect() returns an expectation object and does not perform any assertion without a matcher (e.g. .toBeVisible(), .toHaveText())."
            })

        if file_path.endswith(".py"):
            defects.extend(_scan_python_test_ast(content, file_path, raw_lines))

        # Rule 5 (L4): Unawaited Playwright Assertions in JS/TS
        if file_path.endswith((".ts", ".tsx", ".js", ".jsx")):
            for match in UNAWAITED_EXPECT_PATTERN.finditer(clean_code):
                prefix = clean_code[max(0, match.start() - 40):match.start()]
                if re.search(r'\b(?:await|return)\s+$', prefix):
                    continue
                surrounding = clean_code[max(0, match.start() - 150):match.start()]
                if any(w in surrounding for w in ("Promise.all", "Promise.allSettled", "return ")):
                    continue
                line_no = clean_code[:match.start()].count("\n") + 1
                line_text = raw_lines[line_no - 1].strip() if line_no <= len(raw_lines) else ""
                defects.append({
                    "type": "UNAWAITED_ASYNC_ASSERTION",
                    "severity": "CRITICAL",
                    "line": line_no,
                    "message": f"Unawaited async Playwright assertion detected: '{line_text}'. Without 'await', assertion returns a Pending Promise that never validates."
                })

        # Rule 6 (L2 & L6): Missing Assertions / Fake-Pass (with Cross-File POM Assertion Indexer)
        if file_ext == ".cs":
            for offset in managed_tests.unawaited(clean_code):
                defects.append({"type": "UNAWAITED_ASYNC_ASSERTION", "severity": "CRITICAL",
                                "line": clean_code.count("\n", 0, offset)+1,
                                "message": "Await or return the Playwright assertion."})
        spans = methods or test_spans(clean_code, file_ext, content)
        if not spans and ts_tree is not None:
            spans = [(line, strip_comments_and_strings(raw, file_ext=file_ext))
                     for line, raw in extract_tree_sitter_test_spans(ts_tree, content.encode("utf-8"))]
        receivers = _FileReceivers(clean_code)
        resolved_map = assertion_map
        explicit = any(t in os.path.basename(file_path).lower() for t in ("test", "spec", "tc-", "tc_"))
        actions_only = python_action_names(content) if file_ext == ".py" else set()
        for span_line, block in spans or [(1, clean_code)]:
            for name in actions_only:
                block = re.sub(r"(?<![\w.])" + re.escape(name) + r"(?=\s*\()", "action", block)
            block = without_action_calls(block, clean_code)
            if managed:
                real = managed_tests.verified(block, file_ext) or managed_tests.custom_call(block, policy.patterns)
            else:
                real = has_assertion(block, policy)
            if not real and resolved_map is None:
                resolved_map = assertion_map_loader() if callable(assertion_map_loader) else _discover_lazy_assertion_map(file_path)
            hits = _match_cross_file_assertions(block, resolved_map, receivers=receivers)
            cross_file_resolved += hits
            if real or hits:
                continue
            actions = ("click", "select", "save", "delete", "create", "search", "navigate", "open", "fill", "goto", "post", "get")
            interaction = any(kw in block.lower() for kw in actions)
            if interaction or (executable_lines and (explicit or spans)):
                defects.append({
                    "type": "FAKE_PASS_NO_ASSERTION" if interaction else "NO_ASSERTION_IN_TEST",
                    "severity": "WARNING", "line": span_line,
                    "message": "Test contains no verification or assertion statements."
                })
    return cross_file_resolved


def _visible_findings(
    defects: List[dict[str, Any]], disabled_rules: Any, policy: FilePolicy,
    raw_lines: List[str], baseline_set: Any, file_path: str, rel_path: str,
    role: str, ast_backend: str, cross_file_resolved: int,
) -> Dict[str, Any]:
    """Deduplicate before filtering suppressions, disabled rules and the baseline."""
    seen_keys = set()
    deduped = []
    for d in defects:
        k = (d.get("type"), d.get("line"))
        if k not in seen_keys:
            seen_keys.add(k)
            deduped.append(d)
    defects = deduped

    active_defects = []
    disabled = {r.upper() for r in (disabled_rules or [])} | policy.ignored

    for d in defects:
        d_type = d.get("type", "").upper()
        if d_type in disabled:
            continue
        line_idx = d.get("line", 1)

        # Check suppression comment (# synapse-ignore or // synapse-ignore)
        candidates = raw_lines[max(0, line_idx - 2):line_idx] if 1 <= line_idx <= len(raw_lines) + 1 else []
        if any(_is_suppressed(line, d_type) for line in candidates):
            continue

        # Check baseline suppression
        if baseline_set:
            norm_abs = os.path.abspath(file_path).replace("\\", "/")
            if (rel_path, d_type, line_idx) in baseline_set or (norm_abs, d_type, line_idx) in baseline_set:
                continue

        active_defects.append(d)

    defects = active_defects

    return {
        "file": rel_path,
        "role": role,
        "defects": defects,
        "is_clean": len(defects) == 0,
        "ast_backend": ast_backend,
        "cross_file_assertions_resolved": cross_file_resolved,
    }



_EDITOR_DELAY_START = re.compile(r"\b\w+\s*\??\.\s*waitForTimeout\s*(?:\?\.\s*)?\(")


def _editor_delimiters(code: str) -> dict[int, int]:
    """Pair delimiters once on masked text. Unfinished expressions have no closing offset."""
    pairs: dict[int, int] = {}
    stack: list[int] = []
    closing = {")": "(", "}": "{", "]": "["}
    for pos, token in enumerate(code):
        if token in "({[":
            stack.append(pos)
        elif token in closing and stack:
            start = stack.pop()
            if code[start] == closing[token]:
                pairs[start] = pos
            else:
                stack.clear()
    return pairs


def _editor_blocks(code: str, pairs: dict[int, int]) -> list[tuple[int, int, int]]:
    """Return complete test callbacks only. A sibling assertion cannot cover another test."""
    blocks = []
    for match in re.finditer(r"(?<![\w.])(?:test|it)(?:\.(?:only|skip|fixme))?\s*\(", code):
        end = pairs.get(match.end() - 1)
        if end is None:
            continue
        callback = re.search(r"(?:=>|function\s*\([^)]*\))\s*\{", code[match.end():end])
        if callback:
            brace = match.end() + callback.end() - 1
            if brace in pairs:
                blocks.append((match.start(), brace + 1, pairs[brace]))
    return blocks


class EditorFinding(TypedDict):
    line: int
    start_utf16: int
    end_utf16: int
    code: str
    severity: int
    message: str


def analyze_editor_document(
    path: str, text: str, assertions: "CrossFileAssertionMapDTO | None", *,
    policy: FilePolicy = FilePolicy(), repo_root: str | None = None,
) -> list[EditorFinding]:
    """Map user-visible defects to zero-based UTF-16 offsets without changing CLI scoring."""
    from bisect import bisect_right

    ext = Path(path).suffix.lower()
    report = analyze_script(path, assertion_map=assertions, source_content=text, policy=policy, repo_root=repo_root)
    if not text.strip() or report["role"] == "CONFIG":
        return []
    code = strip_comments_and_strings(text, file_ext=ext)
    offsets = [0] + [m.end() for m in re.finditer("\n", text)]
    lines = text.split("\n")
    results: list[EditorFinding] = []
    js = ext in _JS_TS_EXTS
    pairs = _editor_delimiters(code) if js else {}
    spec = report["role"] == "TEST_SCRIPT" and re.search(
        r"(?:^|[/\\])(?:tests?|specs|e2e|__tests__|Scripts|cypress)[/\\]|\.(?:spec|test|cy)\.[jt]sx?$",
        path, re.I)

    def emit(start: int, end: int, rule: str, message: str, severity: int = 2) -> None:
        line = bisect_right(offsets, start) - 1
        if rule in policy.ignored or any(_is_suppressed(s, rule) for s in lines[max(0, line - 1):line + 1]):
            return
        base = offsets[line]
        stop = min(end, base + len(lines[line].rstrip("\r")))
        if stop <= start:
            return
        results.append(dict(line=line, start_utf16=len(text[base:start].encode("utf-16-le")) // 2,
                            end_utf16=len(text[base:stop].encode("utf-16-le")) // 2,
                            code=rule, severity=severity, message=message))

    if js and spec:
        receivers = _FileReceivers(code)
        for declaration, start, end in _editor_blocks(code, pairs):
            body = code[start:end]
            checked = re.search(r"\bexpect(?:\.soft|\.poll)?\s*\([^;]*?\)\s*\.(?:not\.)?to\w+\s*\(|"
                                r"\bassert(?:\.\w+)?\s*\(|\.should\s*\(", TAUTOLOGY_PATTERN.sub(" ", body), re.S)
            if checked or (policy.patterns and managed_tests.custom_call(body, policy.patterns)):
                continue
            if _match_cross_file_assertions(body, assertions, receivers=receivers):
                continue
            rule = "EMPTY_TEST_SCRIPT" if not body.strip() else "NO_ASSERTION_IN_TEST"
            if re.search(r"\.(?:click|fill|goto|select|post|get|save|open)\s*\(", body):
                rule = "FAKE_PASS_NO_ASSERTION"
            emit(declaration, code.index("(", declaration), rule,
                 "This test never verifies the result. Choose a Page check or assert the expected outcome.")
        for match in re.finditer(r"\bpage\.(?:locator|click|fill|check|selectOption)\s*\(", code):
            literal = re.match(r"""\s*(['"\x60])([^\r\n]+?)\1\s*[,)]""", text[match.end():])
            if literal and "\x24{" not in literal[2]:
                emit(match.start(), match.end() + literal.end(), "CLEAN_POM_VIOLATION",
                     "Move this selector into a named Page action so other tests can reuse it.")
    if js:
        for match in _EDITOR_DELAY_START.finditer(code):
            close = pairs.get(match.end() - 1)
            if close is None:
                continue
            argument = code[match.end():close].strip()
            if not argument:
                continue
            digits = argument.lstrip("0")
            high = digits.isascii() and digits.isdecimal() and (len(digits) > 4 or int(digits) >= 3000)
            emit(match.start(), close + 1, "EXCESSIVE_HARD_DELAY" if high else "HARD_DELAY_ANTI_PATTERN",
                 "A fixed delay can expire too early. Wait for the expected result.", 1 if high else 2)
    for defect in report["defects"]:
        rule = defect["type"]
        line = int(defect["line"]) - 1
        if not 0 <= line < len(lines):
            continue
        if js and rule in {"FAKE_PASS_NO_ASSERTION", "NO_ASSERTION_IN_TEST", "EMPTY_TEST_SCRIPT"}:
            continue
        if js and "HARD_DELAY" in rule and re.search(r"\.\s*waitForTimeout\b", lines[line]):
            continue
        start = offsets[line] + len(lines[line]) - len(lines[line].lstrip())
        emit(start, offsets[line] + len(lines[line]), rule, defect["message"].split(" ('")[0],
             1 if defect["severity"] in {"CRITICAL", "ERROR"} else 2)
    return sorted(results, key=lambda item: (item["line"], item["start_utf16"]))

def _filter_script_paths(raw_files: Any, scan_dir: Any, extra_ignored: Any) -> Any:
    """Filters out tool/build/artifact directories and non-test setup files."""
    ignored_parts = {
        "tools", "bin", "node_modules", ".git", "__pycache__", "venv", ".venv",
        "claude-ecosystem-repos", "dist", "build", ".idea", ".vscode", "editors",
        ".mypy_cache", ".pytest_cache", ".ruff_cache", ".sandbox_snapshots",
        "graphify-out", "test-results", "playwright-report", "allure-results"
    } | extra_ignored
    return [
        f for f in raw_files
        if not any(part.lower() in ignored_parts for part in os.path.relpath(f, scan_dir).replace("\\", "/").split("/")[:-1])
        and os.path.basename(f) not in {"__init__.py", "setup.py"}
    ]


def _scan_project_root(target_dir: Any, repo_root: Any) -> Any:
    if repo_root:
        return os.path.abspath(repo_root)
    cwd = Path.cwd()
    if not target_dir:
        return str(cwd)
    target = Path(target_dir).resolve()
    directory = target if target.is_dir() else target.parent
    boundary_stops = {Path.home().resolve(), Path(tempfile.gettempdir()).resolve()}
    cwd_resolved = cwd.resolve()
    bounded = []
    for parent in (directory, *directory.parents):
        if parent in boundary_stops:
            break
        bounded.append(parent)
    for parent in bounded:
        if parent == cwd_resolved or any((parent / marker).exists() for marker in
                                         (".git", "synapse.config.json", ".synapse.json")):
            return str(parent)
    for parent in bounded:
        if parent.name in ("Scripts", "tests", "test", "e2e", "specs", "cypress"):
            return str(parent.parent)
    return str(directory)


_INFER_CACHE_SCHEMA = "1"
_NO_CACHE_FLAGS = frozenset({"1", "true", "yes", "on"})


def _il_cache_disabled(use_cache: bool) -> bool:
    return (not use_cache) or os.environ.get("SYNAPSE_NO_LINT_CACHE", "").strip().lower() in _NO_CACHE_FLAGS


def _il_sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _il_file_sha(path: Any) -> str:
    try:
        return _il_sha(Path(path).read_bytes())
    except OSError:
        return ""


def _il_load_cache(cache_path: Path, ctx: str) -> Dict[str, Dict[str, Any]]:
    try:
        if cache_path.is_file():
            raw = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and raw.get("v") == _INFER_CACHE_SCHEMA and raw.get("ctx") == ctx and isinstance(raw.get("e"), dict):
                return {k: v for k, v in raw["e"].items() if isinstance(k, str) and isinstance(v, dict)}
    except (OSError, ValueError, TypeError):
        return {}
    return {}


def _il_save_cache(cache_path: Path, ctx: str, entries: Dict[str, Dict[str, Any]]) -> bool:
    tmp_path: Any = None
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        fd, raw_tmp = tempfile.mkstemp(dir=str(cache_path.parent), prefix=f".{cache_path.name}.", suffix=".tmp")
        tmp_path = Path(raw_tmp)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"v": _INFER_CACHE_SCHEMA, "ctx": ctx, "e": entries}, fh, separators=(",", ":"))
        os.replace(str(tmp_path), str(cache_path))
        return True
    except OSError:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                return False
        return False


def _amap_to_dict(amap: Any) -> Dict[str, Any]:
    return {
        "r": str(getattr(amap, "repo_root", "")), "n": int(getattr(amap, "indexed_files_count", 0)),
        "a": sorted(getattr(amap, "assertion_methods", set())), "d": int(getattr(amap, "max_call_depth", 3)),
        "q": {str(k): sorted(v) for k, v in sorted(getattr(amap, "qualified_class_methods", {}).items())},
        "t": bool(getattr(amap, "used_tree_sitter", False)), "u": sorted(getattr(amap, "unqualified_assertion_methods", set())),
        "f": {str(k): str(v) for k, v in sorted(getattr(amap, "fixture_class_bindings", {}).items())},
        "p": {str(k): list(v) for k, v in sorted(getattr(amap, "class_parents", {}).items())},
        "b": {str(k): str(v) for k, v in sorted(getattr(amap, "barrel_aliases", {}).items())},
    }


def _scan_assertion_map(scan_dir: Any, cache_root: Any = None, use_cache: bool = True) -> Any:
    if build_pom_assertion_index is None or not os.path.isdir(scan_dir):
        return None
    index_root = str(scan_dir)
    if os.path.basename(os.path.abspath(index_root)).lower() in ("tests", "test", "e2e", "specs", "spec", "cypress", "scripts"):
        parent_dir = os.path.dirname(os.path.abspath(index_root))
        if parent_dir and parent_dir != os.path.dirname(parent_dir) and parent_dir != REPO_ROOT:
            index_root = parent_dir
    if not cache_root or _il_cache_disabled(use_cache):
        return build_pom_assertion_index(index_root, max_depth=3)
    abs_idx = os.path.abspath(index_root)
    ctx = _il_sha(f"{_INFER_CACHE_SCHEMA}|{_il_file_sha(os.path.join(REPO_ROOT, 'tools', 'context', 'pom_assertion_indexer.py'))}|{abs_idx}".encode())
    cpath = Path(cache_root) / ".synapse" / "runtime" / "cache" / f"amap_{_il_sha(abs_idx.encode())[:12]}.json"
    entries, h = _il_load_cache(cpath, ctx), hashlib.sha256()
    skip = {".git", ".venv", "venv", "node_modules", "__pycache__", ".synapse", ".pytest_cache", "dist", "build", "reports", "Reports"}
    exts = (".py", ".ts", ".tsx", ".js", ".jsx", ".groovy", ".java", ".cs")
    for wr, dirs, files in os.walk(index_root):
        dirs[:] = sorted(d for d in dirs if d not in skip)
        for fn in sorted(files):
            if fn.endswith(exts):
                fp = os.path.join(wr, fn)
                h.update(f"{os.path.relpath(fp, index_root)}:{_il_file_sha(fp)}\n".encode())
    tfp, hit = h.hexdigest(), entries.get("m")
    if isinstance(hit, dict) and hit.get("s") == tfp and isinstance(hit.get("p"), dict):
        try:
            from tools.context.pom_assertion_indexer import CrossFileAssertionMapDTO
            d = hit["p"]
            return CrossFileAssertionMapDTO(
                repo_root=d["r"], indexed_files_count=d["n"], assertion_methods=set(d["a"]),
                qualified_class_methods={k: set(v) for k, v in d["q"].items()}, max_call_depth=d["d"],
                used_tree_sitter=d["t"], unqualified_assertion_methods=set(d["u"]),
                fixture_class_bindings=d["f"], class_parents={k: tuple(v) for k, v in d["p"].items()}, barrel_aliases=d["b"],
            )
        except (ImportError, KeyError, TypeError, ValueError) as exc:
            logging.getLogger("infer_linter").debug("Assertion map cache decode skipped: %s", exc)
    amap = build_pom_assertion_index(index_root, max_depth=3)
    if amap is not None:
        _il_save_cache(cpath, ctx, {"m": {"s": tfp, "p": _amap_to_dict(amap)}})
    return amap


def _filter_base_findings(result: Any, current: Any, previous: Any, base_map: Any, disabled_rules: Any, policy: FilePolicy = FilePolicy()) -> None:
    """Pair findings on unchanged source lines, preserving duplicate occurrences."""
    if not previous.exists():
        return
    old_source = previous.read_text(encoding="utf-8", errors="ignore")
    old = analyze_script(str(previous), source_content=old_source, assertion_map=base_map,
                         disabled_rules=disabled_rules, policy=policy)
    current_lines = current.read_text(encoding="utf-8", errors="ignore").splitlines()
    previous_lines = old_source.splitlines()
    matches = SequenceMatcher(None, previous_lines, current_lines, autojunk=False)
    old_lines = {}
    if previous_lines == current_lines:
        old_lines = {line: line for line in range(1, len(current_lines) + 1)}
    else:
        for before, after, count in matches.get_matching_blocks():
            old_lines.update((after + n + 1, before + n + 1) for n in range(count))
    existing = Counter((d["type"], d["line"]) for d in old["defects"])
    new = []
    for defect in result["defects"]:
        # File-wide rules use line one as a display location.
        line = old_lines.get(defect["line"])
        if defect["line"] == 1 and defect["type"] in (
            "EMPTY_TEST_SCRIPT", "FAKE_PASS_NO_ASSERTION", "NO_ASSERTION_IN_TEST"
        ):
            line = 1
        key = (defect["type"], line)
        if existing[key]:
            existing[key] -= 1
        else:
            new.append(defect)
    result.update(defects=new, is_clean=not new)


@dataclass
class _LintScope:
    """Resolved policy and paths shared by the scan and report stages."""

    base_root: str
    scan_dir: str
    baseline_set: Any
    disabled_rules: set[str]
    policies: dict[str, FilePolicy]
    script_files: list[str]
    ordered_files: list[str]
    empty_scope: bool
    strict: bool


def _prepare_scan(target_dir: Any, repo_root: Any, base_dir: Any, config_path: Any,
                  baseline_path: Any, generate_baseline_path: Any, fix: bool, dry_run: bool,
                  changed_only: bool, strict: bool) -> _LintScope | int:
    """Validate the target and compile file-specific policy before opening reports."""
    EXTENSIONS = ("*.groovy", "*.ts", "*.tsx", "*.js", "*.jsx", "*.py", "*.java", "*.cs")
    base_root = _scan_project_root(target_dir, repo_root)

    if base_dir:
        if not target_dir or not os.path.isdir(target_dir) or not os.path.isdir(base_dir):
            print("Baseline comparison unavailable: both target and base directories must exist.", file=sys.stderr)
            return 2
        if os.path.samefile(target_dir, base_dir):
            print("Baseline comparison unavailable: target and base must be distinct directories.", file=sys.stderr)
            return 2
        if fix or dry_run or changed_only or generate_baseline_path or baseline_path:
            print("Baseline comparison requires a full read-only scan.", file=sys.stderr)
            return 2

    try:
        cfg = load_config(repo_root=base_root, config_path=config_path)
        linter_cfg = cfg.get("infer_linter", {})
        project = compile_policy(Path(base_root), linter_cfg)
    except ValueError as exc:
        print(f"Invalid lint configuration: {exc}", file=sys.stderr)
        return 2
    extra_ignored = set(linter_cfg.get("exclude_paths", []))
    disabled_rules = set(linter_cfg.get("disabled_rules", []))
    baseline_set = load_baseline(baseline_path)

    if linter_cfg.get("strict") is not None and not strict:
        strict = bool(linter_cfg.get("strict"))

    if target_dir:
        if os.path.isfile(target_dir):
            suffix = Path(target_dir).suffix.lower()
            script_files = [target_dir] if "*" + suffix in EXTENSIONS else []
            scan_dir = os.path.dirname(target_dir)
        elif os.path.isdir(target_dir):
            scan_dir = target_dir
            raw_files = []
            for ext in EXTENSIONS:
                raw_files.extend(glob.glob(os.path.join(scan_dir, "**", ext), recursive=True))
            script_files = _filter_script_paths(raw_files, scan_dir, extra_ignored)
        else:
            scan_dir = target_dir
            script_files = []
    else:
        # Search candidate test directories (skip case-folded lowercase packaging scripts/ on Windows)
        script_files = []
        scan_dir = os.path.join(base_root, "Scripts")
        is_hub = os.path.isfile(os.path.join(base_root, "tools", "core", "verify_all.py"))
        candidates = ["examples", "tests", "test", "e2e", "specs", "cypress"] if is_hub else ["Scripts", "tests", "test", "e2e", "specs", "cypress"]
        root_entries = set(os.listdir(base_root)) if os.path.isdir(base_root) else set()
        for cand in candidates:
            if cand == "Scripts" and cand not in root_entries:
                continue
            cand_path = os.path.join(base_root, cand)
            if not os.path.isdir(cand_path):
                continue
            raw_files = []
            for ext in EXTENSIONS:
                raw_files.extend(glob.glob(os.path.join(cand_path, "**", ext), recursive=True))
            filtered = _filter_script_paths(raw_files, cand_path, extra_ignored)
            if not filtered:
                continue
            script_files.extend(filtered)
            scan_dir = cand_path if is_hub else base_root
            if is_hub:
                break

    # An empty diff is valid only if the underlying scan scope exists.
    empty_scope = not script_files
    if empty_scope:
        print(f"No eligible source files found in {scan_dir}. Check the target and exclusions.", file=sys.stderr)
        if generate_baseline_path:
            return 2

    if changed_only:
        changed_files = get_git_changed_files(base_root)
        if changed_files is not None:
            script_files = [f for f in script_files if os.path.abspath(f) in changed_files]

    try:
        policies = {f: project.for_file(Path(f)) for f in script_files}
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Invalid lint target: {exc}", file=sys.stderr)
        return 2

    # Sort by the portable report path while keeping native paths for file access.
    ordered_files = sorted(set(script_files), key=lambda path: os.fspath(path).replace("\\", "/"))
    return _LintScope(base_root, scan_dir, baseline_set, disabled_rules, policies,
                      script_files, ordered_files, empty_scope, strict)


def run_infer_linter(target_dir: Any=None, output_path: Any=None, strict: bool = False,
                     output_format: str="text", baseline_path: Any=None, generate_baseline_path: Any=None, config_path: Any=None,
                     fix: bool = False, dry_run: bool = False, changed_only: bool = False,
                     html_report: Any=None, repo_root: Any=None, base_dir: Any=None,
                     use_cache: bool = True) -> Any:
    """Scans test scripts across Groovy, TypeScript, JavaScript, Python, and Java with baseline, auto-fix, and SARIF support."""
    scope = _prepare_scan(target_dir, repo_root, base_dir, config_path, baseline_path,
                          generate_baseline_path, fix, dry_run, changed_only, strict)
    if isinstance(scope, int):
        return scope
    base_root, scan_dir = scope.base_root, scope.scan_dir
    ordered_files, policies, baseline_set = scope.ordered_files, scope.policies, scope.baseline_set
    # Auto-Fix execution if requested
    if (fix or dry_run) and apply_file_fix is not None:
        print(f"\n{BOLD}{CYAN}⚡ Synapse Autonomous Test Code Auto-Fixer {'(DRY RUN)' if dry_run else ''}{RESET}")
        print(f"{CYAN}──────────────────────────────────────────────────────────────────────{RESET}")
        fixed_files_count = 0
        total_fixes_count = 0

        for s in ordered_files:
            preview = analyze_script(s, baseline_set=baseline_set, repo_root=base_root, policy=policies[s])
            eligible: dict[int, set[str]] = {}
            for finding in preview["defects"]:
                eligible.setdefault(finding["line"], set()).add(finding["type"])
            fix_res = apply_file_fix(s, dry_run=dry_run, eligible=eligible)
            if fix_res.get("fixed"):
                fixed_files_count += 1
                total_fixes_count += len(fix_res["fixes"])
                rel = os.path.relpath(s, scan_dir)
                print(f"  {BOLD}📄 {rel}:{RESET}")
                for fix_msg in fix_res["fixes"]:
                    print(f"     {GREEN}✔ {fix_msg}{RESET}")
                if fix_res["diff"]:
                    print(colorize_diff(fix_res["diff"].splitlines()))
                print()

        mode_str = "Previewed (Dry-run)" if dry_run else "Successfully applied"
        print(f"{GREEN}✨ {mode_str} {total_fixes_count} fix(es) across {fixed_files_count} file(s).{RESET}\n")

    return _scan_files(scope, target_dir, base_dir, changed_only, fix, dry_run, use_cache,
                       generate_baseline_path, output_format, output_path, html_report)


def _build_lazy_amap_accessors(
    script_files: List[str], has_test_scripts: bool, scan_dir: str, base_root: str, cache_enabled: bool,
) -> tuple[Any, Any]:
    """Build lazy cross-file POM assertion map loader and deterministic signature getter."""
    state: Dict[str, Any] = {"loaded": False, "map": None, "sig": None}

    def _get_assertion_map() -> Any:
        if not state["loaded"]:
            state["loaded"] = True
            if script_files and has_test_scripts:
                state["map"] = _scan_assertion_map(scan_dir, cache_root=base_root, use_cache=cache_enabled)
        return state["map"]

    def _get_amap_sig() -> str:
        if state["sig"] is None:
            amap = _get_assertion_map()
            state["sig"] = (
                "none"
                if amap is None
                else _il_sha(json.dumps(_amap_to_dict(amap), sort_keys=True, separators=(",", ":")).encode())
            )
        return str(state["sig"])

    return _get_assertion_map, _get_amap_sig


def _load_infer_cache_state(
    cache_enabled: bool, ordered_files: List[str], scan_dir: str, base_root: str,
    disabled_rules: Any, baseline_set: Any,
) -> tuple[Any, Any, str]:
    """Load incremental infer linter cache metadata for the active scan scope."""
    if not (cache_enabled and ordered_files):
        return None, None, ""
    abs_scan = os.path.abspath(scan_dir)
    infer_ctx = _il_sha(
        f"{_INFER_CACHE_SCHEMA}|v2_lazy_amap|{_il_file_sha(__file__)}|{os.path.abspath(base_root)}|"
        f"{abs_scan}|{sorted(disabled_rules)}|{sorted(baseline_set)}".encode()
    )
    infer_cpath = Path(base_root) / ".synapse" / "runtime" / "cache" / f"infer_{_il_sha(abs_scan.encode())[:12]}.json"
    return _il_load_cache(infer_cpath, infer_ctx), infer_cpath, infer_ctx


def _lookup_cached_infer_result(
    script_path: str, infer_entries: Any, seen_infer_keys: set[str],
    policy: FilePolicy, get_amap_sig: Any,
) -> tuple[Any, str, str]:
    """Return cached analysis result, normalized cache key, and content/policy digest."""
    if infer_entries is None:
        return None, "", ""
    c_key = os.path.abspath(script_path).replace("\\", "/")
    seen_infer_keys.add(c_key)
    raw_sha = _il_file_sha(script_path)
    if not raw_sha:
        return None, c_key, ""
    f_sha = _il_sha(f"{raw_sha}|{policy!r}".encode())
    hit = infer_entries.get(c_key)
    if not (isinstance(hit, dict) and hit.get("s") == f_sha and isinstance(hit.get("r"), dict)):
        return None, c_key, f_sha
    cached_amap_sig = hit.get("a")
    if cached_amap_sig is not None and cached_amap_sig != get_amap_sig():
        return None, c_key, f_sha
    return copy.deepcopy(hit["r"]), c_key, f_sha


def _scan_files(
    scope: _LintScope, target_dir: Any, base_dir: Any, changed_only: bool, fix: bool,
    dry_run: bool, use_cache: bool, generate_baseline_path: Any, output_format: str,
    output_path: Any, html_report: Any,
) -> int:
    """Collect deterministic findings while maintaining the incremental cache."""
    base_root, scan_dir = scope.base_root, scope.scan_dir
    ordered_files, policies = scope.ordered_files, scope.policies
    baseline_set, disabled_rules = scope.baseline_set, scope.disabled_rules
    script_files = scope.script_files
    # Lazily build cross-file POM assertion map only if a test script lacks direct assertions or cache requires it
    cache_enabled = (not fix) and (not dry_run) and (not base_dir) and (not _il_cache_disabled(use_cache))
    has_test_scripts = any(classify_file_role(s) == "TEST_SCRIPT" for s in ordered_files)
    _get_assertion_map, _get_amap_sig = _build_lazy_amap_accessors(
        script_files, has_test_scripts, scan_dir, base_root, cache_enabled,
    )
    base_map = _scan_assertion_map(base_dir, use_cache=False) if (base_dir and has_test_scripts) else None
    infer_entries, infer_cpath, infer_ctx = _load_infer_cache_state(
        cache_enabled, ordered_files, scan_dir, base_root, disabled_rules, baseline_set,
    )
    infer_dirty = False

    results = []
    critical_count = 0
    warning_count = 0
    clean_count = 0
    total_cross_file_resolved = 0
    all_defects = []
    seen_infer_keys: set[str] = set()

    for s in ordered_files:
        res, cache_key, file_sha = _lookup_cached_infer_result(
            s, infer_entries, seen_infer_keys, policies[s], _get_amap_sig,
        )
        if res is None:
            res = analyze_script(
                s,
                baseline_set=baseline_set,
                disabled_rules=disabled_rules,
                assertion_map=None,
                repo_root=base_root,
                policy=policies[s],
                assertion_map_loader=_get_assertion_map if (script_files and has_test_scripts) else None,
            )
            if infer_entries is not None and file_sha:
                needs_amap = (
                    int(res.get("cross_file_assertions_resolved", 0)) > 0
                    or any(
                        d.get("type") in ("NO_ASSERTION_IN_TEST", "FAKE_PASS_NO_ASSERTION")
                        for d in res.get("defects", [])
                    )
                )
                infer_entries[cache_key] = {
                    "s": file_sha,
                    "r": res,
                    "a": _get_amap_sig() if needs_amap else None,
                }
                infer_dirty = True
        if base_dir:
            previous = Path(base_dir) / os.path.relpath(s, target_dir)
            try:
                _filter_base_findings(res, Path(s), previous, base_map, disabled_rules, policies[s])
            except OSError as exc:
                print(f"Baseline comparison unavailable: {exc}", file=sys.stderr)
                return 2
        results.append(res)
        total_cross_file_resolved += int(res.get("cross_file_assertions_resolved", 0))
        crit = sum(1 for d in res["defects"] if d["severity"] == "CRITICAL")
        warn = sum(1 for d in res["defects"] if d["severity"] == "WARNING")
        critical_count += crit
        warning_count += warn
        if res["is_clean"]:
            clean_count += 1
        for d in res["defects"]:
            all_defects.append({
                "file": res["file"],
                "role": res["role"],
                "type": d["type"],
                "severity": d["severity"],
                "line": d["line"],
                "message": d["message"]
            })

    if infer_entries is not None and infer_cpath is not None:
        if not changed_only:
            for stale_k in [k for k in infer_entries if k not in seen_infer_keys]:
                del infer_entries[stale_k]
                infer_dirty = True
        if infer_dirty or not infer_cpath.is_file():
            _il_save_cache(infer_cpath, infer_ctx, infer_entries)

    # If requested to generate a baseline file, save and exit
    if generate_baseline_path:
        save_baseline(generate_baseline_path, all_defects)
        print(f"✅ Generated baseline file with {len(all_defects)} defects at: {generate_baseline_path}")
        return 0

    return _summarize_scan(scope, results, all_defects, critical_count, warning_count,
                           clean_count, total_cross_file_resolved, output_format, output_path,
                           html_report, base_dir)


def _summarize_scan(
    scope: _LintScope, results: list[dict[str, Any]], all_defects: list[dict[str, Any]],
    critical_count: int, warning_count: int, clean_count: int, total_cross_file_resolved: int,
    output_format: str, output_path: Any, html_report: Any, base_dir: Any,
) -> int:
    """Apply score policy once and route the resulting report to the requested format."""
    script_files, empty_scope = scope.script_files, scope.empty_scope
    base_root, scan_dir, strict = scope.base_root, scope.scan_dir, scope.strict
    baseline_set = scope.baseline_set
    total_scripts = len(script_files)
    if total_scripts == 0:
        health_score = 0.0
        clean_pct = 0.0
    else:
        clean_pct = round((clean_count / total_scripts) * 100, 1)
        critical_penalty = (critical_count * 20.0) / total_scripts
        raw_score = (clean_count / total_scripts) * 100.0 - critical_penalty
        health_score = max(0.0, min(100.0, round(raw_score, 1)))

        if clean_count < total_scripts and health_score >= 100.0:
            health_score = 99.0
        if clean_count == 0 and total_scripts > 0:
            health_score = 0.0

    defect_scripts = [r for r in results if not r["is_clean"]]
    report_data = {
        "timestamp": datetime.now().isoformat(),
        "total_scripts": total_scripts,
        "clean_scripts": clean_count,
        "critical_defects": critical_count,
        "warnings": warning_count,
        "health_score_pct": health_score,
        "cross_file_assertions_resolved": total_cross_file_resolved,
        "defect_details": defect_scripts,
        "all_defects": all_defects
    }

    if empty_scope:
        report_data["error"] = "NO_ELIGIBLE_FILES"
    exit_code = 2 if empty_scope else int(critical_count > 0)

    rendered = _emit_report(report_data, output_format, output_path, html_report, base_root, exit_code)
    if rendered is not None:
        return rendered
    # Default: Text output with ANSI banner
    print(f"\n{BOLD}{CYAN}======================================================================{RESET}")
    print(f"{BOLD}{CYAN}    ENTERPRISE STATIC DEFECT & FAKE-PASS SENTINEL (Meta Infer-Style)        {RESET}")
    print(f"{BOLD}{CYAN}======================================================================{RESET}")
    if total_scripts == 0:
        print(f"  Target Scope            : 0 Test Scripts discovered in {os.path.basename(scan_dir)}/ (No tests found)")
        print(f"  Critical Defects        : {GREEN}0{RESET}")
        print(f"  Warnings / Suggestions  : {GREEN}0{RESET}")
        print("  Clean Scripts           : 0/0 (N/A)")
        print(f"  Codebase Health Score   : {YELLOW}N/A (0 test scripts discovered){RESET}")
    else:
        print(f"  Target Scope            : {total_scripts} Test Scripts in {os.path.basename(scan_dir)}/ (Polyglot)")
        if baseline_set:
            print(f"  Baseline Filter         : {CYAN}ACTIVE ({len(baseline_set)} known debt items suppressed){RESET}")
        print(f"  Critical Defects        : {RED if critical_count > 0 else GREEN}{critical_count}{RESET} (Swallowed exceptions, empty scripts)")
        print(f"  Warnings / Suggestions  : {YELLOW if warning_count > 0 else GREEN}{warning_count}{RESET} (Missing explicit asserts, excessive delays)")
        print(f"  Clean Scripts           : {GREEN}{clean_count}/{total_scripts} ({clean_pct:.1f}%){RESET}")
        print(f"  Codebase Health Score   : {GREEN if health_score == 100 else YELLOW}{health_score:.1f}%{RESET}")
    print(f"{BOLD}{CYAN}======================================================================{RESET}\n")

    if defect_scripts:
        print(f"{BOLD}Detected Items ({len(defect_scripts)} scripts):{RESET}\n")
        for r in (defect_scripts if base_dir else defect_scripts[:10]):
            for d in r["defects"]:
                print(format_mentorship_card(d, r["file"]))
        if not base_dir and len(defect_scripts) > 10:
            print(f"  ... and {len(defect_scripts) - 10} more scripts (see full JSON report).\n")
        print(f"  {BOLD}💡 Mẹo thực thi / Pro Tip:{RESET} Chạy {CYAN}python tools/lint/infer_linter.py <target> --fix{RESET} (hoặc {CYAN}synapse fix{RESET}) để tự động sửa các lỗi phổ biến!\n")

    if output_path:
        dest_json = os.path.abspath(output_path)
    else:
        dest_json = os.path.join(base_root, "reports", "infer_linter_report.json")

    os.makedirs(os.path.dirname(dest_json), exist_ok=True)
    with open(dest_json, "w", encoding="utf-8") as f:
        json.dump(report_data, f, indent=2, ensure_ascii=False)
    print(f"Detailed audit saved to: {dest_json}\n")

    if empty_scope:
        return exit_code
    if strict:
        anti_pattern_count = sum(1 for r in results for d in r["defects"] if d["type"] in (
            "FAKE_PASS_NO_ASSERTION", "NO_ASSERTION_IN_TEST", "DANGLING_ASSERTION_NO_MATCHER",
            "HARD_DELAY_ANTI_PATTERN", "EXCESSIVE_HARD_DELAY"
        ))
        return 0 if (critical_count == 0 and anti_pattern_count == 0) else 1
    return 0 if critical_count == 0 else 1



def _emit_report(report_data: dict[str, Any], output_format: str, output_path: Any,
                 html_report: Any, base_root: str, exit_code: int) -> int | None:
    """Write structured formats, falling through for the default console report."""
    if output_format in ("sarif", "junit", "json"):
        if output_format == "sarif":
            label, output = "SARIF 2.1.0", format_sarif(report_data)
        elif output_format == "junit":
            label, output = "JUnit XML", format_junit(report_data)
        else:
            label, output = "JSON", json.dumps(report_data, indent=2, ensure_ascii=False)
        if output_path:
            os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(output)
            print(f"{label} report saved to: {output_path}")
        else:
            print(output)
        return exit_code

    if (html_report or output_format == "html") and generate_html_scorecard is not None:
        if isinstance(html_report, str) and html_report not in ("True", "true", "1"):
            target_html = os.path.abspath(html_report)
        elif output_format == "html" and output_path:
            target_html = os.path.abspath(output_path)
        else:
            target_html = os.path.join(base_root, "reports", "synapse_health_scorecard.html")
        generate_html_scorecard(report_data, target_html)
        print(f"✨ Executive Quality Scorecard saved to: {target_html}")
        if output_format == "html":
            return exit_code
    return None


def main() -> Any:
    parser = argparse.ArgumentParser(description="Universal QA Static Defect & Assertion Sentinel")
    parser.add_argument("target", nargs="?", default=None, help="Target directory or script to scan")
    parser.add_argument("--dir", help="Target directory to scan (defaults to Scripts/)")
    parser.add_argument("--repo", help="Target repository root containing Scripts/")
    parser.add_argument("--out", "--output", dest="output_file", help="Path to save report")
    parser.add_argument("--format", choices=["text", "json", "sarif", "junit", "html"], default="text", help="Output format (default: text)")
    parser.add_argument("--html", nargs="?", const=True, default=False, help="Generate interactive single-file HTML health scorecard (optional destination path)")
    parser.add_argument("--base-dir", help="Corresponding scan directory in a checkout of the PR base")
    parser.add_argument("--baseline", help="Path to baseline JSON file to ignore known technical debt")
    parser.add_argument("--generate-baseline", dest="generate_baseline", help="Generate a baseline JSON file from current findings")
    parser.add_argument("--config", help="Path to synapse.config.json")
    parser.add_argument("--strict", action="store_true", default=True, help="Treat missing assertions / fake-passes as fatal errors (default: True)")
    parser.add_argument("--no-strict", "--lenient", action="store_false", dest="strict", help="Allow missing assertions with warning only")
    parser.add_argument("--fix", action="store_true", help="Automatically fix supported test defects (sleeps, unawaited expect, swallowed catch)")
    parser.add_argument("--dry-run", action="store_true", help="Preview fixes as a diff without modifying files on disk")
    parser.add_argument("--changed-only", action="store_true", help="Only scan files modified in Git working tree")
    parser.add_argument("--no-cache", action="store_true", default=False, help="Bypass content-hashed incremental scan cache")
    args = parser.parse_args()

    target_dir = args.dir or args.target
    if not target_dir and args.repo:
        for cand in ["tests", "e2e", "cypress/e2e", "cypress", "Scripts", "test"]:
            cpath = os.path.join(args.repo, cand)
            if os.path.isdir(cpath):
                target_dir = cpath
                break
        if not target_dir:
            target_dir = args.repo

    return run_infer_linter(
        target_dir=target_dir,
        repo_root=args.repo,
        output_path=args.output_file,
        strict=args.strict,
        output_format=args.format,
        baseline_path=args.baseline,
        generate_baseline_path=args.generate_baseline,
        config_path=args.config,
        fix=args.fix,
        dry_run=args.dry_run,
        changed_only=args.changed_only,
        base_dir=args.base_dir,
        html_report=args.html,
        use_cache=not args.no_cache,
    )


if __name__ == "__main__":
    sys.exit(main())
