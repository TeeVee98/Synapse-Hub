#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Synapse Hub Autonomous AST & Regex Test Code Auto-Fixer
-------------------------------------------------------
Transforms common flaky test anti-patterns and code quality defects into
robust, maintainable test patterns across TypeScript, JavaScript, Python, and Groovy.

Supported Auto-Fix Defect Types:
  1. EXCESSIVE_HARD_DELAY / HARD_DELAY_ANTI_PATTERN:
     Replaces static sleeps (waitForTimeout, Thread.sleep, time.sleep) with dynamic smart waits.
  2. UNAWAITED_ASYNC_ASSERTION:
     Prepends missing `await` to asynchronous Playwright assertions.
  3. SWALLOWED_EXCEPTION:
     Converts empty catch blocks and dummy suppression into transparent error re-throws.
  4. DANGLING_ASSERTION_NO_MATCHER:
     Appends `.toBeVisible()` to dangling unasserted expect() calls.
"""

import os
import sys
import re
import difflib
from typing import Tuple, List, Dict, Any

# Matchers from infer_linter
PLAYWRIGHT_ASYNC_MATCHERS = (
    r'(?:toBeVisible|toBeHidden|toHaveText|toHaveValue|toHaveCount|toBeEnabled|toBeDisabled|'
    r'toBeChecked|toHaveURL|toContainText|toHaveTitle|toHaveAttribute|toHaveClass|toHaveId|'
    r'toBeFocused|toBeEmpty|toBeAttached|toBeInViewport|toBeOK)'
)

UNAWAITED_EXPECT_PATTERN = re.compile(
    r'\bexpect\s*\([^;\n]+\)\s*(?:\.\s*not)?\s*\.\s*' + PLAYWRIGHT_ASYNC_MATCHERS + r'\s*\(',
    re.MULTILINE
)

# Colors for terminal diffs (with standalone/isolated fallback)
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
try:
    from tools.core.ansi import GREEN, RED, CYAN, RESET
except ImportError:
    _no_color = bool(os.environ.get("NO_COLOR")) or os.environ.get("TERM") == "dumb" or not sys.stdout.isatty()
    GREEN = "" if _no_color else "\033[92m"
    RED = "" if _no_color else "\033[91m"
    CYAN = "" if _no_color else "\033[96m"
    RESET = "" if _no_color else "\033[0m"


def colorize_diff(diff_lines: List[str]) -> str:
    """Applies ANSI terminal colors to a unified diff list."""
    colored = []
    for line in diff_lines:
        if line.startswith("+") and not line.startswith("+++"):
            colored.append(f"{GREEN}{line}{RESET}")
        elif line.startswith("-") and not line.startswith("---"):
            colored.append(f"{RED}{line}{RESET}")
        elif line.startswith("@@"):
            colored.append(f"{CYAN}{line}{RESET}")
        else:
            colored.append(line)
    return "\n".join(colored)


def fix_hard_delays(content: str, ext: str) -> Tuple[str, List[str]]:
    """
    Replaces static sleeps with dynamic smart waits depending on language / framework.
    Returns (updated_content, list_of_fix_descriptions).
    """
    fixes = []
    updated = content

    if ext in (".ts", ".tsx", ".js", ".jsx"):
        # Playwright TS/JS: await page.waitForTimeout(...) -> await page.waitForLoadState('domcontentloaded')
        def _replace_pw_sleep(m: Any) -> Any:
            indent = m.group(1) or ""
            has_await = bool(m.group(2))
            fixes.append("Replaced static waitForTimeout with dynamic waitForLoadState('domcontentloaded')")
            kw = "await " if has_await else ""
            return f"{indent}{kw}page.waitForLoadState('domcontentloaded');"

        updated = re.sub(
            r'^([ \t]*)(await\s+)?(?:page\.)?waitForTimeout\s*\(\s*\d+\s*\)\s*;?',
            _replace_pw_sleep,
            updated,
            flags=re.MULTILINE
        )

    elif ext == ".py":
        # Python: page.wait_for_timeout(ms) -> page.wait_for_load_state('domcontentloaded')
        def _replace_py_pw(m: Any) -> Any:
            indent = m.group(1) or ""
            fixes.append("Replaced page.wait_for_timeout() with page.wait_for_load_state('domcontentloaded')")
            return f"{indent}page.wait_for_load_state('domcontentloaded')"

        updated = re.sub(
            r'^([ \t]*)page\.wait_for_timeout\s*\(\s*\d+\s*\)',
            _replace_py_pw,
            updated,
            flags=re.MULTILINE
        )

    return updated, fixes


def fix_unawaited_expect(content: str, ext: str) -> Tuple[str, List[str]]:
    """
    Prepends missing 'await ' to Playwright async assertions in TS/JS.
    """
    fixes: List[Any] = []
    if ext not in (".ts", ".tsx", ".js", ".jsx"):
        return content, fixes

    lines = content.splitlines(keepends=True)
    new_lines = []

    for line in lines:
        stripped = line.lstrip()
        # If line starts with expect(...) without await/return and has an async matcher
        if stripped.startswith("expect(") and not stripped.startswith("await ") and not stripped.startswith("return "):
            if re.search(r'\.' + PLAYWRIGHT_ASYNC_MATCHERS + r'\s*\(', stripped):
                indent = line[:len(line) - len(stripped)]
                line = f"{indent}await {stripped}"
                fixes.append("Prepended missing 'await' to async Playwright assertion")
        new_lines.append(line)

    return "".join(new_lines), fixes


def fix_swallowed_exceptions(content: str, ext: str) -> Tuple[str, List[str]]:
    """
    Transforms empty catch/except blocks and dummy suppressions into explicit re-throws.
    """
    fixes = []
    updated = content

    if ext in (".ts", ".tsx", ".js", ".jsx", ".groovy", ".java"):
        # Pattern: catch (e) { } or catch (e) { console.log(e); }
        def _replace_empty_catch(m: Any) -> Any:
            err_var = m.group(1) or "err"
            fixes.append(f"Fixed swallowed exception in catch ({err_var}) by re-throwing error")
            return f"catch ({err_var}) {{\n    throw {err_var};\n  }}"

        updated = re.sub(
            r'catch\s*\(\s*([a-zA-Z0-9_]+)\s*\)\s*\{\s*(?:(?:console|logger|log)\.[a-zA-Z]+\([^)]*\);?\s*|(?:const|let|var)?\s*_\s*=[^;]+;?\s*)?\}',
            _replace_empty_catch,
            updated
        )

        # Pattern: .catch(() => {}) -> .catch(err => { throw err; })
        def _replace_catch_callback(m: Any) -> Any:
            fixes.append("Fixed swallowed Promise .catch() callback by re-throwing error")
            return ".catch((err) => { throw err; })"

        updated = re.sub(
            r'\.catch\s*\(\s*(?:\([^)]*\)|[a-zA-Z0-9_]+)?\s*=>\s*\{\s*\}\s*\)',
            _replace_catch_callback,
            updated
        )

    elif ext == ".py":
        # Python: except: pass -> except Exception as err: raise err
        def _replace_py_except(m: Any) -> Any:
            indent = m.group(1) or ""
            fixes.append("Fixed swallowed exception in except block by raising error")
            sub_indent = indent + "    "
            return f"{indent}except Exception as err:\n{sub_indent}raise err"

        updated = re.sub(
            r'^([ \t]*)except(?:\s+[A-Za-z0-9_\.]+(?:\s+as\s+[A-Za-z0-9_]+)?)?\s*:\s*(?:pass|\.\.\.|_\s*=\s*[^#\n;]+)(?:\s*$|\s*#.*$)',
            _replace_py_except,
            updated,
            flags=re.MULTILINE
        )

    return updated, fixes


def _find_matching_expect_end(content: str, start_idx: int) -> Tuple[int, int]:
    """Advances from the opening '(' of expect(...) to the matching ')' or line/statement boundary."""
    depth = 1
    curr = start_idx
    while curr < len(content) and depth > 0:
        ch = content[curr]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch in (";", "\n"):
            break
        curr += 1
    return curr, depth


def fix_dangling_expects(content: str, ext: str) -> Tuple[str, List[str]]:
    """
    Fixes dangling expect(locator); by appending .toBeVisible();
    """
    fixes: List[Any] = []
    if ext not in (".ts", ".tsx", ".js", ".jsx"):
        return content, fixes

    pattern = re.compile(r'(?:await\s+)?\bexpect(?:\.soft|\.poll)?\s*\(')
    pos = 0
    updated_parts = []

    while pos < len(content):
        m = pattern.search(content, pos)
        if not m:
            updated_parts.append(content[pos:])
            break

        updated_parts.append(content[pos:m.start()])
        curr, depth = _find_matching_expect_end(content, m.end())

        if depth == 0:
            matched_expect = content[m.start():curr]
            rest = content[curr:]
            rest_lstrip = rest.lstrip()
            if not rest_lstrip.startswith("."):
                fixes.append("Appended missing '.toBeVisible()' matcher to dangling expect() call")
                if rest_lstrip.startswith(";"):
                    semi_idx = rest.find(";")
                    updated_parts.append(f"{matched_expect}{rest[:semi_idx]}.toBeVisible();")
                    pos = curr + semi_idx + 1
                else:
                    updated_parts.append(f"{matched_expect}.toBeVisible()")
                    pos = curr
                continue

        updated_parts.append(content[m.start():curr])
        pos = curr

    return "".join(updated_parts), fixes


def generate_fixes_for_code(content: str, file_path: str, *, eligible: dict[int, set[str]] | None = None) -> Tuple[str, List[str], str]:
    """
    Applies all available auto-fixers in sequence to code content.
    Returns: (new_content, applied_fixes, unified_diff_str)
    """
    ext = os.path.splitext(file_path)[1].lower()
    total_fixes = []
    current_content = content.removeprefix("\ufeff")
    if current_content != content:
        total_fixes.append("Removed UTF-8 byte order mark")

    transformations = (
        ({"UNAWAITED_ASYNC_ASSERTION"}, fix_unawaited_expect),
        ({"HARD_DELAY_ANTI_PATTERN", "EXCESSIVE_HARD_DELAY"}, fix_hard_delays),
        ({"SWALLOWED_EXCEPTION"}, fix_swallowed_exceptions),
        ({"DANGLING_ASSERTION_NO_MATCHER"}, fix_dangling_expects),
    )
    if eligible is None:
        for _, transform in transformations:
            current_content, fixes = transform(current_content, ext)
            total_fixes.extend(fixes)
    else:
        lines = current_content.splitlines(keepends=True)
        for number, rules in eligible.items():
            for names, transform in transformations:
                if names & rules and 1 <= number <= len(lines):
                    lines[number-1], fixes = transform(lines[number-1], ext)
                    total_fixes.extend(fixes)
        current_content = "".join(lines)

    # Generate unified diff
    if current_content != content:
        orig_lines = content.splitlines(keepends=True)
        new_lines = current_content.splitlines(keepends=True)
        diff = list(difflib.unified_diff(
            orig_lines,
            new_lines,
            fromfile=f"a/{os.path.basename(file_path)}",
            tofile=f"b/{os.path.basename(file_path)}",
            lineterm=""
        ))
        diff_str = "\n".join(diff)
    else:
        diff_str = ""

    return current_content, total_fixes, diff_str


def apply_file_fix(file_path: str, dry_run: bool = False, create_backup: bool = True, *, eligible: dict[int, set[str]] | None = None) -> Dict[str, Any]:
    """
    Processes a single file, generating fixes and optionally applying them.
    Returns a result summary dictionary.
    """
    if not os.path.isfile(file_path):
        return {"file": file_path, "fixed": False, "fixes": [], "diff": "", "error": "File not found"}

    try:
        with open(file_path, "r", encoding="utf-8", newline="") as f:
            original_content = f.read()
    except Exception as e:
        return {"file": file_path, "fixed": False, "fixes": [], "diff": "", "error": str(e)}

    new_content, fixes, diff_str = generate_fixes_for_code(original_content, file_path, eligible=eligible)

    if not fixes or new_content == original_content:
        return {"file": file_path, "fixed": False, "fixes": [], "diff": "", "error": None}

    if file_path.lower().endswith(".py"):
        try:
            compile(new_content, file_path, "exec")
        except (SyntaxError, ValueError) as exc:
            return {"file": file_path, "fixed": False, "fixes": [], "diff": "", "error": str(exc)}

    if not dry_run:
        if create_backup:
            bak_path = file_path + ".bak"
            try:
                with open(bak_path, "w", encoding="utf-8", newline="") as f:
                    f.write(original_content)
            except OSError as err:
                sys.stderr.write(f"[WARN] Failed to write backup {bak_path}: {err}\n")
        with open(file_path, "w", encoding="utf-8", newline="") as f:
            f.write(new_content)

    return {
        "file": file_path,
        "fixed": True,
        "dry_run": dry_run,
        "fixes": fixes,
        "diff": diff_str,
        "error": None
    }


# The optional domain migration is separate from normal lint fixes.
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _migrate_tools(file_path: str, dry_run: bool, *, paths: bool) -> int:
    """Rewrite only known tools, preserving comments, line endings and unrelated strings."""
    import ast
    import tools

    with open(file_path, encoding="utf-8", newline="") as source:
        content = source.read()
    tree = ast.parse(content, filename=file_path)
    lines = content.encode().splitlines(keepends=True)
    edits: list[tuple[int, int, bytes]] = []
    domains = tools._TOOL_DOMAIN_MAP
    packages = tools._DOMAINS

    def insert(node: ast.Constant | ast.ImportFrom | ast.alias, name: str, separator: str, offset: int) -> None:
        if name in domains and name not in packages:
            edits.append((node.lineno - 1, node.col_offset + offset, (domains[name] + separator).encode()))

    def migrate_path(node: ast.AST) -> None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.lineno == node.end_lineno:
            raw = lines[node.lineno - 1][node.col_offset:node.end_col_offset]
            match = re.fullmatch(rb"""[rRuU]?(["'])tools(/|\\{1,2})(\w+)\.py\1""", raw)
            if match:
                insert(node, match[3].decode(), match[2].decode(), match.start(3))
            return
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            return
        if node.func.attr != "join" or ast.unparse(node.func) != "os.path.join":
            return
        for folder, item in zip(node.args, node.args[1:]):
            if not isinstance(folder, ast.Constant) or folder.value != "tools":
                continue
            if not isinstance(item, ast.Constant) or not isinstance(item.value, str) or not item.value.endswith(".py"):
                continue
            name = item.value[:-3]
            if name in domains and name not in packages:
                edits.append((item.lineno - 1, item.col_offset, f'"{domains[name]}", '.encode()))

    pending: list[ast.AST] = [tree]
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.Assert, ast.Compare)):
            continue
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr.startswith("assert"):
            continue
        pending.extend(ast.iter_child_nodes(node))
        if paths:
            migrate_path(node)
            continue
        if isinstance(node, ast.ImportFrom) and not node.level and node.module:
            line = lines[node.lineno - 1][node.col_offset:]
            match_from = re.match(rb"from[ \t]+tools\.", line)
            if match_from:
                insert(node, node.module.removeprefix("tools."), ".", match_from.end())
        if isinstance(node, ast.Import):
            for alias in node.names:
                if lines[alias.lineno - 1][alias.col_offset:].startswith(b"tools."):
                    insert(alias, alias.name.removeprefix("tools."), ".", 6)

    if edits and not dry_run:
        for index, column, fragment in sorted(edits, reverse=True):
            line = lines[index]
            lines[index] = line[:column] + fragment + line[column:]
        updated = b"".join(lines)
        compile(updated, file_path, "exec")
        with open(file_path, "wb") as output:
            output.write(updated)
    return len(edits)


def refactor_file(file_path: str, dry_run: bool = False) -> int:
    return _migrate_tools(file_path, dry_run, paths=False)


def refactor_test_paths(file_path: str, dry_run: bool = False) -> int:
    return _migrate_tools(file_path, dry_run, paths=True)


def main() -> None:
    """Preview or explicitly apply the historical flat-to-domain import migration."""
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Migrate legacy Hub imports and test paths.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Preview replacements (default).")
    mode.add_argument("--apply", action="store_true", help="Write the replacements.")
    args = parser.parse_args()
    if REPO_ROOT not in sys.path:
        sys.path.insert(0, REPO_ROOT)
    imports = paths = 0
    for folder in ("tests", "tools"):
        for file in (Path(REPO_ROOT) / folder).rglob("*.py"):
            if file.is_symlink() or not file.is_file():
                continue
            changes = refactor_file(str(file), dry_run=not args.apply)
            replacements = refactor_test_paths(str(file), dry_run=not args.apply) if folder == "tests" else 0
            if changes or replacements:
                print(f"{file.relative_to(REPO_ROOT)}: {changes} imports, {replacements} paths")
            imports += changes
            paths += replacements
    print(f"[DONE] Total import replacements: {imports}")
    print(f"[DONE] Total path replacements: {paths}")


if __name__ == "__main__":
    main()
