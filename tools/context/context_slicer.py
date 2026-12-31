#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/context/context_slicer.py — Tier 3 AST-Aware Micro-Context & Skeleton Slicer
---------------------------------------------------------------------------------
Performs precision AST parsing and structural skeleton extraction across Python,
TypeScript/JavaScript, and Groovy/Java.
Outputs:
  1. Targeted domain micro-rules (< 60 tokens).
  2. AST Code Skeleton (Class, Method signatures, parameter types, LineRange L<start>-L<end>).

Eliminates full-file reading by enabling targeted 20-50 line slice reads.

Usage:
  python3 tools/context/context_slicer.py tools/core/verify_all.py
  python3 tools/context/context_slicer.py pages/LoginPage.ts
  python3 tools/context/context_slicer.py --diff
"""

from __future__ import annotations

import argparse
import ast
from dataclasses import dataclass
import os
import re
import subprocess
import io
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

# Enforce UTF-8 stdout encoding
if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from tools.core.repo_map import CLASS_DECL_PATTERN, strip_comments_and_strings
from tools.core.token_estimator import count_tokens, get_estimator_info


# Match the declaration immediately preceding a body, including wrapped parameter lists.
_GROOVY_METHOD_HEADER = re.compile(
    r"(?:^|;)[ \t]*(?:@[\w.]+(?:\([^()\n]*\))?[ \t]+)*"
    r"(?P<prefix>(?:[\w$.<>?,\[\]]+[ \t]+)*)"
    r"(?P<name>[A-Za-z_$][\w$]*)\s*\((?P<params>(?:[^();{}]|\([^();{}]*\))*)\)"
    r"(?:\s+throws\s+[\w., \t]+)?\s*\Z", re.MULTILINE,
)


class ASTSkeletonExtractor:
    """Extracts compact structural skeletons with exact line-range spans."""

    @classmethod
    def parse_python_ast(cls, source_code: str) -> List[str]:
        """Parses Python code using stdlib ast module."""
        lines = []
        try:
            tree = ast.parse(source_code)
        except Exception as e:
            return [f"# AST Parse Error: {e}"]

        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                base_names = [ast.unparse(b) for b in node.bases]
                bases_str = f"({', '.join(base_names)})" if base_names else ""
                end_line = getattr(node, "end_lineno", node.lineno)
                lines.append(f"class {node.name}{bases_str} [L{node.lineno}-L{end_line}]:")

                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        is_async = "async " if isinstance(item, ast.AsyncFunctionDef) else ""
                        args = [a.arg for a in item.args.args if a.arg != "self"]
                        ret_annot = f" -> {ast.unparse(item.returns)}" if item.returns else ""
                        item_end = getattr(item, "end_lineno", item.lineno)
                        lines.append(f"    {is_async}def {item.name}({', '.join(args)}){ret_annot} [L{item.lineno}-L{item_end}]")

            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                is_async = "async " if isinstance(node, ast.AsyncFunctionDef) else ""
                args = [a.arg for a in node.args.args]
                ret_annot = f" -> {ast.unparse(node.returns)}" if node.returns else ""
                end_line = getattr(node, "end_lineno", node.lineno)
                lines.append(f"{is_async}def {node.name}({', '.join(args)}){ret_annot} [L{node.lineno}-L{end_line}]")

        return lines

    @classmethod
    def parse_ts_js_groovy(cls, source_code: str) -> List[str]:
        """Parses TypeScript/JavaScript/Groovy using token-aware regex scanner."""
        lines = []
        raw_lines = source_code.splitlines()

        class_pat = re.compile(
            r'^(?:export\s+|public\s+|default\s+|abstract\s+)*class\s+([A-Za-z0-9_]+)(?:\s+extends\s+([A-Za-z0-9_]+))?'
        )
        method_pat = re.compile(
            r'^\s*(?:(?:export|public|private|protected|async|static|override)\s+)*(?:def\s+)?([A-Za-z0-9_]+)\s*\(([^)]*)\)(?:\s*:\s*([A-Za-z0-9_<>\[\]]+))?'
        )

        current_class = None
        current_indent = 0

        for idx, line in enumerate(raw_lines, start=1):
            sline = line.strip()
            if not sline or sline.startswith(("//", "/*", "*", "#")):
                continue

            c_match = class_pat.match(sline)
            if c_match:
                c_name = c_match.group(1)
                c_ext = f" extends {c_match.group(2)}" if c_match.group(2) else ""
                lines.append(f"class {c_name}{c_ext} [Start: L{idx}]:")
                current_class = c_name
                continue

            m_match = method_pat.match(line)
            if m_match:
                m_name = m_match.group(1)
                if m_name in ("if", "for", "while", "switch", "catch", "function", "return", "super", "this", "throw", "import", "export", "new", "typeof", "delete"):
                    continue
                m_params = m_match.group(2).strip()
                m_ret = f": {m_match.group(3)}" if m_match.group(3) else ""
                # Simplify parameter string
                p_summary = ", ".join([p.split(":")[0].strip() for p in m_params.split(",") if p.strip()])
                indent = "    " if current_class else ""
                lines.append(f"{indent}{m_name}({p_summary}){m_ret} [L{idx}]")

        return lines

    @staticmethod
    def parse_groovy(source_code: str) -> List[str]:
        """Outline declarations at script or class scope, retaining original parameter text."""
        clean = strip_comments_and_strings(source_code)
        outline: List[str] = []
        # A class name marks its member scope. None marks a method, closure or other block.
        scopes: List[Optional[str]] = []
        start = 0
        line = 1
        for brace in re.finditer(r"[{}]", clean):
            header = clean[start:brace.start()]
            header_start, header_line = start, line
            start = brace.end()
            line += header.count("\n")
            if brace.group() == "}":
                if scopes:
                    scopes.pop()
                continue

            inside_body = bool(scopes) and scopes[-1] is None
            owner = scopes[-1] if scopes else None
            scopes.append(None)
            if inside_body:
                continue

            cls = CLASS_DECL_PATTERN.search(header)
            if cls:
                scopes[-1] = cls.group(1)
                base = f" extends {cls.group(2)}" if cls.group(2) else ""
                number = header_line + header.count("\n", 0, cls.start(1))
                outline.append(f"class {cls.group(1)}{base} [Start: L{number}]:")
                continue

            method = _GROOVY_METHOD_HEADER.search(header)
            if method:
                name = method.group("name")
                prefix = method.group("prefix").split()
                if name != owner and (not prefix or prefix[0] in {"return", "new", "throw", "else"}):
                    continue
                first, last = method.span("params")
                params = source_code[header_start + first:header_start + last].strip()
                params = re.sub(r"\s*\n\s*", " ", params)
                number = header_line + header.count("\n", 0, method.start("name"))
                indent = "    " if owner else ""
                outline.append(f"{indent}{name}({params}) [L{number}]")
        return outline

    @classmethod
    def extract_skeleton(cls, file_path: str) -> str:
        """Extracts code skeleton with line numbers from target file."""
        if not os.path.exists(file_path):
            return f"# File not found on disk: {file_path}"

        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()
        except Exception as e:
            return f"# Read error: {e}"

        norm = file_path.lower()
        if norm.endswith(".py"):
            skeleton_lines = cls.parse_python_ast(content)
        elif norm.endswith((".groovy", ".gvy")):
            skeleton_lines = cls.parse_groovy(content)
        else:
            skeleton_lines = cls.parse_ts_js_groovy(content)

        if not skeleton_lines:
            total_lines = len(content.splitlines())
            return f"# [No top-level class/function signatures detected. Total lines: {total_lines}]"

        return "\n".join(skeleton_lines)

    @classmethod
    def extract_spec_micro_context(cls, file_path: str, max_tokens: int = 250) -> Dict[str, Any]:
        """
        Milestone 1 (MCI Swarm): Extracts compact AST skeleton and signature metadata bounded within max_tokens.
        Uses unified token_estimator.count_tokens and attaches estimator provenance.
        """
        skeleton = cls.extract_skeleton(file_path)
        lines = skeleton.splitlines()
        est_tokens = count_tokens(skeleton)
        trunc_marker = "... [truncated to respect micro-context ceiling]"
        if est_tokens > max_tokens and lines:
            pruned: List[str] = []
            marker_tokens = count_tokens(trunc_marker)
            effective_budget = max(1, max_tokens - marker_tokens)
            for line in lines:
                candidate = "\n".join(pruned + [line])
                if pruned and count_tokens(candidate) > effective_budget:
                    break
                if not pruned and count_tokens(line) > effective_budget:
                    pruned.append(line)
                    break
                pruned.append(line)
            pruned.append(trunc_marker)
            skeleton = "\n".join(pruned)
            est_tokens = count_tokens(skeleton)

        return {
            "file_path": file_path,
            "skeleton": skeleton,
            "symbols_count": len(lines),
            "estimated_tokens": est_tokens,
            "estimator_info": get_estimator_info(),
        }


class ContextSlicer:
    """Slices domain-specific micro-contexts and AST skeletons."""

    SLICES = {
        "PAGE_CLASS": (
            "## Micro-Context: Clean POM Page Class\n"
            "- Inherit from `BasePage` (max 1 level inheritance).\n"
            "- 6-Tier Locator Hierarchy: Role > Label > Text > TestID > Semantic CSS > XPath (last resort).\n"
            "- Encapsulate all locators and element actions. Zero raw locators in test scripts.\n"
            "- Dynamic smart waits: `expect(locator).toBeVisible()` (prohibit static sleep)."
        ),
        "TEST_SCRIPT": (
            "## Micro-Context: Clean Test Script\n"
            "- Scripts call ONLY business workflow methods on Page Classes.\n"
            "- Zero raw XPaths, CSS selectors, or `findTestObject` in scripts.\n"
            "- Truth Anchor: real assertions, no swallowed exceptions, no fake passes.\n"
            "- Dynamic test data: randomized codes with `AUTO_` + automated teardown."
        ),
        "API_CONTRACT": (
            "## Micro-Context: API & Contract Testing\n"
            "- Validate request/response payloads against OpenAPI / JSON schemas.\n"
            "- Assert exact HTTP status codes and contract boundaries.\n"
            "- Randomize test payloads to eliminate database state collisions."
        ),
        "GENERAL_CODE": (
            "## Micro-Context: Lean Senior Dev\n"
            "- Solve problem with minimal code (7-rung ladder & YAGNI).\n"
            "- 100% UTF-8 No BOM across all source and test files.\n"
            "- Mark deliberate simplifications: `shortcut: <limit>, <when to upgrade>`."
        )
    }

    @classmethod
    def classify_file(cls, file_path: str) -> str:
        """Determines the appropriate micro-context domain for a file."""
        norm = file_path.lower().replace("\\", "/")
        if "page" in norm or norm.startswith("pages/") or "/pages/" in norm:
            return "PAGE_CLASS"
        elif any(k in norm for k in ["spec.", "test.", "tc-", "scripts/"]):
            return "TEST_SCRIPT"
        elif any(k in norm for k in ["api", "contract", "endpoint", "swagger", "openapi"]):
            return "API_CONTRACT"
        return "GENERAL_CODE"

    @classmethod
    def _enforce_token_ceiling(cls, text: str, max_tokens: int) -> str:
        """Enforces a strict token ceiling on returned slice payloads, closing open code fences."""
        if max_tokens <= 0:
            return ""
        if count_tokens(text) <= max_tokens:
            return text

        marker = "... [truncated]"
        lines = text.splitlines()
        kept: List[str] = []
        in_fence = False

        for line in lines:
            next_in_fence = not in_fence if line.strip().startswith("```") else in_fence
            closing = "\n```" if next_in_fence else ""
            candidate_body = "\n".join(kept + [line])
            candidate = f"{candidate_body}{closing}\n{marker}" if candidate_body else marker
            if count_tokens(candidate) <= max_tokens:
                kept.append(line)
                in_fence = next_in_fence
            else:
                break

        if kept:
            closing = "\n```" if in_fence else ""
            result = "\n".join(kept) + f"{closing}\n{marker}"
            if count_tokens(result) <= max_tokens:
                return result

        if count_tokens(marker) <= max_tokens:
            lo, hi = 0, len(text)
            best = ""
            while lo <= hi:
                mid = (lo + hi) // 2
                prefix = text[:mid].rstrip()
                cand = f"{prefix}\n{marker}" if prefix else marker
                if count_tokens(cand) <= max_tokens:
                    best = cand
                    lo = mid + 1
                else:
                    hi = mid - 1
            return best or marker

        lo, hi = 0, len(text)
        best = ""
        while lo <= hi:
            mid = (lo + hi) // 2
            cand = text[:mid]
            if count_tokens(cand) <= max_tokens:
                best = cand
                lo = mid + 1
            else:
                hi = mid - 1
        return best

    @classmethod
    def slice_context(
        cls,
        file_path: str,
        include_skeleton: bool = True,
        max_tokens: Optional[int] = None,
    ) -> str:
        """Returns the micro-context string along with AST skeleton for the target file."""
        domain = cls.classify_file(file_path)
        rule_text = cls.SLICES.get(domain, cls.SLICES["GENERAL_CODE"])

        if not include_skeleton:
            payload = rule_text
        else:
            skeleton = ASTSkeletonExtractor.extract_skeleton(file_path)
            payload = (
                f"{rule_text}\n\n"
                f"### AST Structural Skeleton & Line Spans (`{os.path.basename(file_path)}`):\n"
                f"```text\n{skeleton}\n```\n"
                f"> [TIP] Use StartLine/EndLine with read_file to inspect only the targeted function slice."
            )

        if max_tokens is not None:
            return cls._enforce_token_ceiling(payload, max_tokens)
        return payload

    @classmethod
    def read_compact_slice(
        cls,
        file_path: str,
        start_line: int = 1,
        end_line: Optional[int] = None,
        max_tokens: Optional[int] = None,
        compact_comments: bool = True,
    ) -> Dict[str, Any]:
        """Reads a targeted line slice and applies Tier 8 comment-only compaction when net BPE savings > 0."""
        if not os.path.isfile(file_path):
            return {
                "status": "ERROR",
                "error": f"File not found: {file_path}",
                "file_path": file_path,
                "content": "",
                "compacted": False,
                "saved_tokens": 0,
                "original_tokens": 0,
                "final_tokens": 0,
            }

        with open(file_path, "r", encoding="utf-8") as fh:
            lines = fh.read().splitlines(keepends=True)

        start = max(1, start_line)
        end = min(end_line, len(lines)) if end_line is not None else len(lines)
        raw_slice = "".join(lines[start - 1 : end])
        orig_tokens = count_tokens(raw_slice) if raw_slice else 0
        content = raw_slice
        compacted = False
        saved_tokens = 0

        if compact_comments and file_path.lower().endswith(".py"):
            from tools.context.ast_symbol_minifier import ASTSymbolMinifier

            comp_res = ASTSymbolMinifier.compact_comments_only(raw_slice)
            if comp_res["activated"]:
                content = comp_res["compacted_code"]
                compacted = True
                saved_tokens = comp_res["saved_tokens"]

        if max_tokens is not None:
            content = cls._enforce_token_ceiling(content, max_tokens)

        final_tokens = count_tokens(content) if content else 0
        return {
            "status": "OK",
            "file_path": file_path,
            "start_line": start,
            "end_line": end,
            "total_lines": len(lines),
            "compacted": compacted,
            "saved_tokens": saved_tokens,
            "original_tokens": orig_tokens,
            "final_tokens": final_tokens,
            "content": content,
        }

    @classmethod
    def slice_git_diff(cls, repo_root: str = REPO_ROOT) -> Dict[str, str]:
        """Slices micro-contexts for all currently modified files in git."""
        try:
            res = subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=repo_root,
                capture_output=True,
                text=True,
                check=True
            )
            modified_files = []
            for line in res.stdout.strip().splitlines():
                parts = line.strip().split(maxsplit=1)
                if len(parts) == 2:
                    modified_files.append(parts[1])

            return {f: cls.slice_context(f, include_skeleton=True) for f in modified_files}
        except Exception:
            return {}


@dataclass(frozen=True)
class ContextCapsuleDTO:
    """Budget-capped task-aware context capsule composed from attributed AST skeletons."""

    intent: str
    confidence: float
    matched_keywords: Tuple[str, ...]
    entries: Tuple[Dict[str, Any], ...]
    total_tokens: int
    budget_tokens: int


_INTENT_KEYWORDS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("debug", ("fix", "bug", "error", "fail", "crash", "traceback", "exception", "broken", "debug")),
    ("review", ("review", "diff", "pr", "patch", "critique", "feedback")),
    ("refactor", ("refactor", "rename", "extract", "cleanup", "simplify", "dedupe")),
    ("audit", ("audit", "security", "vuln", "owasp", "compliance", "cve", "license")),
    ("extend", ("add", "implement", "create", "build", "extend", "feature", "support")),
    ("explore", ("explore", "explain", "how", "where", "find", "overview", "map", "understand")),
)


def classify_task_intent(task: str) -> Tuple[str, float, Tuple[str, ...]]:
    """Classifies a natural-language task into one of 6 intents with confidence and matched keywords."""
    words = set(re.findall(r"[a-z0-9_]+", (task or "").lower()))
    best_intent = "explore"
    best_matches: Tuple[str, ...] = ()
    for intent, kw_list in _INTENT_KEYWORDS:
        matched = tuple(sorted(kw for kw in kw_list if kw in words))
        if len(matched) > len(best_matches):
            best_intent = intent
            best_matches = matched
    if not best_matches:
        return ("explore", 0.2, ())
    confidence = min(1.0, round(0.4 + 0.2 * len(best_matches), 2))
    return (best_intent, confidence, best_matches)


def assemble_task_context(
    task: str,
    files: Sequence[str],
    token_budget: int = 2000,
) -> ContextCapsuleDTO:
    """Greedy-packs AST skeleton entries within token_budget, attributing each entry to its source tool."""
    intent, confidence, matched = classify_task_intent(task)
    budget = max(0, int(token_budget))
    entries: List[Dict[str, Any]] = []
    total_tokens = 0
    if budget > 0:
        for file_path in files:
            snippet = ASTSkeletonExtractor.extract_skeleton(file_path)
            est = count_tokens(snippet)
            if total_tokens + est > budget:
                continue
            entries.append(
                {
                    "file_path": file_path,
                    "source_tool": "context_slicer.extract_skeleton",
                    "tokens": est,
                    "snippet": snippet,
                }
            )
            total_tokens += est
    return ContextCapsuleDTO(
        intent=intent,
        confidence=confidence,
        matched_keywords=matched,
        entries=tuple(entries),
        total_tokens=total_tokens,
        budget_tokens=budget,
    )


def extract_spec_micro_context(file_path: str, max_tokens: int = 250) -> Dict[str, Any]:
    """Milestone 1 (MCI Swarm): Module-level helper for extracting compact AST skeleton."""
    return ASTSkeletonExtractor.extract_spec_micro_context(file_path, max_tokens=max_tokens)


def main() -> int:
    parser = argparse.ArgumentParser(description="Tier 3 AST-Aware Micro-Context & Skeleton Slicer")
    parser.add_argument("target", nargs="?", help="Target file path to slice context for")
    parser.add_argument("--diff", action="store_true", help="Slice micro-contexts for current git diff")
    parser.add_argument("--skeleton-only", action="store_true", help="Print only AST skeleton")
    args = parser.parse_args()

    if args.diff:
        diff_contexts = ContextSlicer.slice_git_diff()
        if not diff_contexts:
            print("Working tree clean. No modified files to slice context for.")
            return 0
        for f, ctx in diff_contexts.items():
            print(f"=== [Target: {f}] ===")
            print(ctx)
        return 0

    if not args.target:
        print("Usage: python3 tools/context/context_slicer.py <file_path> | --diff")
        return 1

    if args.skeleton_only:
        print(ASTSkeletonExtractor.extract_skeleton(args.target))
    else:
        print(ContextSlicer.slice_context(args.target))
    return 0


if __name__ == "__main__":
    sys.exit(main())
