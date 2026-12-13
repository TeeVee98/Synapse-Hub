#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
tools/runtime/meta_tool_engine.py — Tier 2 Meta-Tool Lazy Loading Runtime
-------------------------------------------------------------------------
Replaces 50+ monolithic tool schemas in the LLM context with exactly TWO Meta-Tools:
  1. search_tools(query, domain) -> returns compact descriptors for matched tools only.
  2. execute_tool(name, args) -> executes tool on-demand via isolated subprocess.

Reduces schema overhead from 15,000–30,000 tokens down to < 400 tokens per turn.

Usage:
  python3 tools/runtime/meta_tool_engine.py search "linter"
  python3 tools/runtime/meta_tool_engine.py execute verify_all '{"--tier": "fast"}'
"""

from __future__ import annotations

import argparse
import ast
import codecs
import json
import logging
import os
import re
import shlex
import subprocess
import io
import sys
import tempfile
from typing import Any, Dict, List, Optional, Tuple, TypedDict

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

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from tools.context.content_store import ContentStore
from tools.context.high_density_encoder import HighDensityEncoder
from tools.context.shape_digest import ShapeDigestEngine
from tools.core.bilingual_intent_normalizer import normalize_bilingual_intent
from tools.core.bm25_retriever import BM25Index
from tools.lint.pre_bash_guard import normalize_and_inspect_shell
from tools.runtime.action_bundler import ActionBundler
from tools.runtime.argument_healer import heal_encoded_arguments
from tools.runtime.codeact_engine import CodeActEngine
from tools.runtime.trajectory_compressor import TrajectoryCompressor

_logger = logging.getLogger(__name__)


class CommandOutcome(TypedDict):
    index: int
    exit_code: int


class BatchEvidence(TypedDict):
    status: str
    exit_code: int
    command_results: List[CommandOutcome]
    source_handle: str


_VIRTUAL_CONTEXT_TOOLS: Dict[str, Dict[str, Any]] = {
    "workspace_search": {
        "command": "virtual:workspace_search",
        "path": "tools/runtime/meta_tool_engine.py",
        "summary": "Search 1-20 literal patterns together in Git-tracked working-tree text; return matching path:line:text and a log_file for overflow.",
        "category": "Context & Retrieval",
        "risk_level": "read_only",
        "virtual": True,
        "args": {
            "queries": {"type": "array", "items": {"type": "string", "maxLength": 512}, "minItems": 1, "maxItems": 20},
            "output_cap_bytes": {"type": "integer", "minimum": 256, "maximum": 16384, "default": 8192},
        },
    },
    "context_search": {
        "command": "virtual:context_search",
        "path": "tools/context/content_store.py",
        "summary": "Search indexed tool outputs and workspace memory via dual Porter+Trigram FTS5 and JSON row ranking",
        "category": "Context & Retrieval",
        "risk_level": "read_only",
        "virtual": True,
        "args": {
            "queries": {"type": "array"},
            "scope": {"type": "string"},
            "source": {"type": "string"},
            "json_rows": {"type": "boolean"},
        },
    },
    "context_index": {
        "command": "virtual:context_index",
        "path": "tools/context/content_store.py",
        "summary": "Index large text, JSON, or file content into local FTS5 ContentStore",
        "category": "Context & Retrieval",
        "risk_level": "read_only",
        "virtual": True,
        "args": {
            "content": {"type": "string"},
            "file": {"type": "string"},
            "label": {"type": "string"},
        },
    },
    "context_resume": {
        "command": "virtual:context_resume",
        "path": "tools/context/content_store.py",
        "summary": "List sequential chunks of a stored ContentStore source handle",
        "category": "Context & Retrieval",
        "risk_level": "read_only",
        "virtual": True,
        "args": {
            "source": {"type": "string"},
            "limit": {"type": "integer"},
            "offset": {"type": "integer"},
        },
    },
    "batch_exec": {
        "command": "virtual:batch_exec",
        "path": "tools/runtime/meta_tool_engine.py",
        "summary": "Run guarded commands in order, report each exit code and the first failure, and index stdout for query-filtered evidence",
        "category": "Context & Retrieval",
        "risk_level": "workspace_write",
        "virtual": True,
        "args": {
            "commands": {"type": "array"},
            "queries": {"type": "array"},
            "output_cap_bytes": {"type": "integer"},
        },
    },
}

_NUMERIC_DOMAIN_PREFIX_RE = re.compile(r"^\d+[-_]+")
_AGENT_LOCAL_SKILL_DEFAULTS: Dict[str, Dict[str, Any]] = {
    "super-plan": {
        "id": "super-plan",
        "domain": "10-agent-orchestration",
        "path": ".agent/skills/super-plan/SKILL.md",
        "stack_triggers": ["super-plan", "plan", "roadmap", "dag", "architecture", "milestone"],
        "summary": "Deep Spec-Driven Planning Pipeline: Risk Routing, Ambiguity Gate, Execution DAG, Plan Mutation, and Harvesting",
    },
    "solo": {
        "id": "solo",
        "domain": "10-agent-orchestration",
        "path": ".agent/skills/solo/SKILL.md",
        "stack_triggers": ["solo", "tdd", "red", "green", "mutation", "purple", "from-plan"],
        "summary": "Single-Agent Verification Loop with 4 Pillars: Red QA -> Blue Dev -> Live Mutation -> Purple Auditor",
    },
}

TOOLS_SCHEMA_PATH = os.path.join(_REPO_ROOT, "tools", "tools_schema.json")
SKILLS_INDEX_PATH = os.path.join(_REPO_ROOT, "skills_index.json")

_SAFE_PREDICATE_NAMES = frozenset({
    "r", "item", "record", "True", "False", "None",
    "len", "str", "int", "float", "bool", "abs", "min", "max", "any", "all",
})
_SAFE_PREDICATE_ATTRS = frozenset({
    "get", "lower", "upper", "strip", "startswith", "endswith", "keys", "values", "items",
})
_SAFE_PREDICATE_NODES = (
    ast.Expression, ast.BoolOp, ast.BinOp, ast.UnaryOp, ast.Compare, ast.IfExp,
    ast.Constant, ast.Name, ast.Load, ast.Subscript, ast.Slice,
    ast.List, ast.Tuple, ast.Set, ast.Dict, ast.Attribute, ast.Call,
    ast.And, ast.Or, ast.Not, ast.Eq, ast.NotEq, ast.Lt, ast.LtE,
    ast.Gt, ast.GtE, ast.In, ast.NotIn, ast.Is, ast.IsNot,
    ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.USub, ast.UAdd,
)


def _validate_predicate_expr(expr: str) -> Optional[Tuple[bool, str]]:
    """Validates that a filter predicate is a deterministic, AST-safe Python expression.
    Returns None when valid, or (is_security_violation, error_message) when rejected.
    """
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as err:
        return False, f"Invalid predicate syntax: {err}"

    for node in ast.walk(tree):
        if not isinstance(node, _SAFE_PREDICATE_NODES):
            return True, f"Disallowed AST node in predicate: {type(node).__name__}"
        if isinstance(node, ast.Name) and node.id not in _SAFE_PREDICATE_NAMES:
            return True, f"Disallowed identifier in predicate: {node.id}"
        if isinstance(node, ast.Attribute) and node.attr not in _SAFE_PREDICATE_ATTRS:
            return True, f"Disallowed attribute in predicate: {node.attr}"
    return None


class MetaToolEngine:
    """Dynamic Meta-Tool Runtime for lazy schema loading and execution."""

    META_TOOLS_DEFINITION = [
        {
            "name": "search_tools",
            "desc": "Search on-demand tool/skill catalog by keyword or domain",
            "params": {
                "query": {"type": "string", "req": True},
                "domain": {"type": "string", "req": False}
            }
        },
        {
            "name": "execute_tool",
            "desc": "Execute a matched tool on-demand with args",
            "params": {
                "name": {"type": "string", "req": True},
                "args": {"type": "object", "req": False}
            }
        }
    ]

    def __init__(self, repo_root: str = _REPO_ROOT, context_db_path: Optional[str] = None):
        self.repo_root = repo_root
        self.context_db_path = context_db_path or os.path.join(self.repo_root, ".synapse", "context_store.db")
        self.schema_source: Optional[str] = None
        self._tools_catalog: Dict[str, Any] = {}
        self._skills_catalog: List[Dict[str, Any]] = []
        self._bm25_index: Optional[BM25Index] = None
        self._load_catalogs()

    def _load_json_dict(self, path: str) -> Optional[Dict[str, Any]]:
        """Loads a JSON object file safely, returning None if missing or malformed."""
        if not os.path.exists(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                tools_obj = data.get("tools", data)
                if isinstance(tools_obj, dict):
                    return tools_obj
        except (OSError, json.JSONDecodeError, ValueError):
            return None
        return None

    def _merge_tool_catalog_json(self) -> None:
        catalog_path = os.path.join(self.repo_root, "tools", "TOOL_CATALOG.json")
        if not os.path.isfile(catalog_path):
            return
        try:
            with open(catalog_path, "r", encoding="utf-8") as cf:
                cat_data = json.load(cf)
            cat_entries = cat_data.get("tools", []) if isinstance(cat_data, dict) else []
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            sys.stderr.write(f"[MetaToolEngine] Skipped TOOL_CATALOG.json merge: {exc}\n")
            return
        if not isinstance(cat_entries, list):
            return
        for entry in cat_entries:
            if not isinstance(entry, dict):
                continue
            rel_file = str(entry.get("file", "")).strip()
            stem = os.path.splitext(os.path.basename(rel_file))[0] if rel_file else ""
            module = re.fullmatch(r"python3? -m tools(?:\.\w+)*\.(\w+)", str(entry.get("command", "")))
            if module:
                stem = module.group(1)
            if not stem or stem in self._tools_catalog:
                continue
            raw_inputs = entry.get("inputs", [])
            self._tools_catalog[stem] = {
                "command": entry.get("command") or f"python3 {rel_file}",
                "path": rel_file,
                "summary": str(entry.get("description", "")),
                "category": str(entry.get("category", "")),
                "risk_level": str(entry.get("risk_level", "read_only")),
                "args": {str(i): {"type": "string"} for i in raw_inputs if isinstance(i, str) and i.startswith("-")},
            }
        if self.schema_source is None and self._tools_catalog:
            self.schema_source = "TOOL_CATALOG.json"

    def _load_skills_catalog(self) -> None:
        skills_path = os.path.join(self.repo_root, "skills_index.json")
        self._skills_catalog = []
        if os.path.exists(skills_path):
            try:
                with open(skills_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    val = data.get("skills", [])
                    self._skills_catalog = list(val) if isinstance(val, list) else []
                elif isinstance(data, list):
                    self._skills_catalog = list(data)
            except (OSError, json.JSONDecodeError, ValueError):
                self._skills_catalog = []

        agent_skills_dir = os.path.join(self.repo_root, ".agent", "skills")
        if not os.path.isdir(agent_skills_dir):
            return
        seen_ids = {str(s.get("id", "")) for s in self._skills_catalog if isinstance(s, dict)}
        try:
            entries = sorted(os.listdir(agent_skills_dir))
        except OSError as exc:
            sys.stderr.write(f"[MetaToolEngine] Skipped .agent/skills scan: {exc}\n")
            return
        for entry in entries:
            skill_md = os.path.join(agent_skills_dir, entry, "SKILL.md")
            if not os.path.isfile(skill_md) or entry in seen_ids:
                continue
            default_meta = _AGENT_LOCAL_SKILL_DEFAULTS.get(entry)
            meta = dict(default_meta) if default_meta is not None else {
                "id": entry,
                "domain": "10-agent-orchestration",
                "path": f".agent/skills/{entry}/SKILL.md",
                "stack_triggers": [entry, *entry.split("-")],
                "summary": f"Local agent workflow skill: {entry}",
            }
            self._skills_catalog.append(meta)
            seen_ids.add(entry)

    def _load_catalogs(self) -> None:
        self._tools_catalog = {}
        self.schema_source = None
        self._bm25_index = None

        schema_candidates = (
            ("tools_schema.min.json", os.path.join(self.repo_root, "tools", "tools_schema.min.json")),
            ("tools_schema.json", os.path.join(self.repo_root, "tools", "tools_schema.json")),
        )
        for source_name, candidate_path in schema_candidates:
            loaded = self._load_json_dict(candidate_path)
            if loaded is not None:
                self._tools_catalog = dict(loaded)
                self.schema_source = source_name
                break

        self._merge_tool_catalog_json()
        self._load_skills_catalog()
        if self.schema_source is not None:
            for v_name, v_def in _VIRTUAL_CONTEXT_TOOLS.items():
                if v_name not in self._tools_catalog:
                    self._tools_catalog[v_name] = dict(v_def)

    def _ensure_bm25_index(self) -> BM25Index:
        """Lazily builds and caches a BM25Index over all loaded CLI tools and skills."""
        if self._bm25_index is not None:
            return self._bm25_index

        index = BM25Index()
        for name, defn in self._tools_catalog.items():
            if not isinstance(defn, dict):
                continue
            raw_summary = defn.get("summary", "")
            category = defn.get("category", "")
            cmd_raw = defn.get("command", defn.get("cmd")) or ""
            arg_keys = " ".join(defn.get("args", {}).keys()) if isinstance(defn.get("args"), dict) else ""
            name_words = name.replace("_", " ").replace("-", " ")
            index.add_document(
                doc_id=f"tool:{name}",
                title=f"{name} {name_words}",
                content=f"{raw_summary} {category} {cmd_raw} {arg_keys}",
                source="tool",
            )

        for skill in self._skills_catalog:
            if not isinstance(skill, dict):
                continue
            s_id = str(skill.get("id", ""))
            # Strip leading numeric prefix (e.g. '11-ai-and-prompting' -> 'ai-and-prompting')
            # so bare numeric tokens like '11' never hijack skill domain ranking.
            s_dom_clean = _NUMERIC_DOMAIN_PREFIX_RE.sub("", str(skill.get("domain", "")))
            s_sum = str(skill.get("summary", ""))
            triggers = " ".join(str(t) for t in skill.get("stack_triggers", []))
            index.add_document(
                doc_id=f"skill:{s_id}",
                title=s_id,
                content=f"{s_dom_clean} {triggers} {s_sum}",
                source="skill",
            )

        index.build()
        self._bm25_index = index
        return index

    def search_tools(
        self,
        query: str,
        domain: Optional[str] = None,
        compact_format: str = "json",
    ) -> Any:
        """Searches tools and skills using lazy BM25 ranking + bilingual normalization + exact keyword boosts."""
        raw_q = query.strip() if isinstance(query, str) else ""
        q = raw_q.lower()
        dom = domain.lower().strip() if isinstance(domain, str) else ""
        fmt = (compact_format or "json").strip().lower()
        if not q and not dom:
            return HighDensityEncoder.encode_records_to_toon([]) if fmt == "toon" else []

        norm_dto = normalize_bilingual_intent(raw_q) if raw_q else None
        effective_q = norm_dto.canonical_text.lower() if norm_dto and norm_dto.canonical_text else q
        canonical_tokens = [
            tok for tok in (norm_dto.canonical_tokens if norm_dto else ())
            if not tok.isdigit() and len(tok) >= 3
        ]
        is_bilingual = bool(norm_dto and norm_dto.has_vietnamese)

        bm25 = self._ensure_bm25_index()
        bm25_scores: Dict[str, float] = {}
        if effective_q and bm25.doc_count > 0:
            hits = bm25.search(effective_q, top_k=bm25.doc_count)
            bm25_scores = {h["doc_id"]: float(h["score"]) for h in hits}

        results: List[Dict[str, Any]] = []

        # 1. Search CLI Tools
        if q:
            for name, defn in self._tools_catalog.items():
                if not isinstance(defn, dict):
                    continue
                score = bm25_scores.get(f"tool:{name}", 0.0)
                name_lower = name.lower()
                raw_summary = defn.get("summary", "")
                summary = raw_summary.lower()
                cmd_raw = defn.get("command", defn.get("cmd"))
                cmd = (cmd_raw or "").lower()

                if q in name_lower:
                    score += 10.0
                if q in summary:
                    score += 5.0
                if q in cmd:
                    score += 3.0
                if is_bilingual and canonical_tokens:
                    for tok in canonical_tokens:
                        if tok in name_lower:
                            score += 4.0
                        elif tok in summary:
                            score += 2.0

                if score > 0:
                    results.append({
                        "kind": "tool",
                        "name": name,
                        "command": cmd_raw,
                        "summary": raw_summary,
                        "args": defn.get("args", {}),
                        "score": score,
                    })

        # 2. Search Skills
        for skill in self._skills_catalog:
            if not isinstance(skill, dict):
                continue
            s_id_raw = skill.get("id", "")
            s_id = s_id_raw.lower()
            s_dom = (skill.get("domain") or "").lower()
            s_sum = (skill.get("summary") or "").lower()
            triggers = [t.lower() for t in skill.get("stack_triggers", [])]
            score = bm25_scores.get(f"skill:{s_id_raw}", 0.0)

            if dom and dom in s_dom:
                score += 8.0
            if q:
                if q in s_id:
                    score += 10.0
                if any(q in t for t in triggers):
                    score += 8.0
                if q in s_sum:
                    score += 4.0
                if norm_dto and norm_dto.slash_skill and norm_dto.slash_skill == s_id:
                    score += 15.0
                if is_bilingual and canonical_tokens:
                    for tok in canonical_tokens:
                        if tok in s_id or any(tok == t for t in triggers):
                            score += 4.0
                        elif tok in s_sum:
                            score += 1.5

            if score > 0:
                results.append({
                    "kind": "skill",
                    "id": s_id_raw,
                    "domain": skill.get("domain"),
                    "summary": skill.get("summary"),
                    "score": score,
                })

        results.sort(key=lambda x: x["score"], reverse=True)
        compact_results = [{k: v for k, v in r.items() if k != "score"} for r in results[:5]]
        if fmt == "toon":
            return HighDensityEncoder.encode_records_to_toon(compact_results)
        return compact_results

    def _get_content_store(self) -> ContentStore:
        return ContentStore(db_path=self.context_db_path)

    def _exec_context_index(self, args: Dict[str, Any]) -> Dict[str, Any]:
        content = args.get("content")
        file_arg = args.get("file")
        if content is None and file_arg:
            resolved = os.path.abspath(os.path.join(self.repo_root, str(file_arg)))
            if not os.path.isfile(resolved):
                return {"status": "ERROR", "exit_code": 1, "error": f"File not found: {file_arg}"}
            with open(resolved, "r", encoding="utf-8", errors="replace") as fh:
                content = fh.read()
        if not isinstance(content, str) or not content:
            return {"status": "ERROR", "exit_code": 1, "error": "context_index requires non-empty 'content' or 'file'."}

        label = str(args.get("label") or file_arg or "inline_content")
        session_id = str(args.get("session_id") or "default")
        worktree = str(args.get("worktree") or self.repo_root)
        ctype: Any = "md" if label.lower().endswith(".md") else "text"
        receipt = self._get_content_store().index_text(
            session_id=session_id,
            worktree=worktree,
            label=label,
            content=content,
            kind="path" if file_arg else "content",
            content_type=ctype,
        )
        return {
            "status": "SUCCESS",
            "exit_code": 0,
            "source_id": receipt.source_id,
            "source_handle": receipt.source_handle,
            "label": receipt.label,
            "chunk_count": receipt.chunk_count,
            "unit_count": receipt.unit_count,
            "bytes_total": receipt.bytes_total,
            "stdout": f"Indexed {receipt.source_handle} ({receipt.label}, {receipt.chunk_count} chunks, {receipt.bytes_total} B)",
            "masked": False,
            "log_file": None,
        }

    def _exec_context_search(self, args: Dict[str, Any]) -> Dict[str, Any]:
        raw_queries = args.get("queries")
        if not isinstance(raw_queries, list) or not raw_queries or not all(isinstance(q, str) and q.strip() for q in raw_queries):
            return {"status": "ERROR", "exit_code": 1, "error": "context_search requires a non-empty list of 'queries'."}

        scope = str(args.get("scope") or "worktree")
        if scope not in ("session", "worktree", "project"):
            scope = "worktree"
        session_id = str(args.get("session_id") or "default")
        worktree = str(args.get("worktree") or self.repo_root)
        source_filter = str(args["source"]) if args.get("source") else None
        limit = max(1, int(args.get("limit") or 5))
        offset = max(0, int(args.get("offset") or 0))
        include_memory = bool(args.get("include_memory", True))
        store = self._get_content_store()

        if args.get("json_rows") and source_filter:
            chunks = store.list_source_chunks(source_filter, limit=200, offset=0)
            joined = "".join(c.snippet for c in chunks)
            digest = ShapeDigestEngine().query_json_rows(
                joined,
                query=" ".join(raw_queries),
                max_rows=limit,
                offset=offset,
            )
            if digest is not None:
                return {
                    "status": "SUCCESS",
                    "exit_code": 0,
                    "hits": [{"source_label": source_filter, "snippet": digest.digest_text, "score": 1.0}],
                    "hits_count": digest.rare_units_count,
                    "stdout": digest.digest_text,
                    "masked": False,
                    "log_file": None,
                }

        hits = store.search(
            raw_queries,
            scope="project" if scope == "project" else ("worktree" if scope == "worktree" else "session"),
            session_id=session_id,
            worktree=worktree,
            source_filter=source_filter,
            limit=limit,
            offset=offset,
            include_memory=include_memory,
        )
        serialized = [
            {
                "source_id": h.source_id,
                "source_handle": f"s{h.source_id}" if h.source_id > 0 else "memory",
                "source_label": h.source_label,
                "ord_index": h.ord_index,
                "snippet": h.snippet,
                "score": h.score,
                "origin": h.origin,
            }
            for h in hits
        ]
        summary_lines = [f"[{item['source_handle']}#{item['ord_index']} {item['source_label']}]\n{item['snippet']}" for item in serialized]
        return {
            "status": "SUCCESS",
            "exit_code": 0,
            "hits": serialized,
            "hits_count": len(serialized),
            "stdout": "\n---\n".join(summary_lines),
            "masked": False,
            "log_file": None,
        }

    def _exec_context_resume(self, args: Dict[str, Any]) -> Dict[str, Any]:
        source = args.get("source")
        if not isinstance(source, str) or not source.strip():
            return {"status": "ERROR", "exit_code": 1, "error": "context_resume requires non-empty 'source'."}
        limit = max(1, int(args.get("limit") or 20))
        offset = max(0, int(args.get("offset") or 0))
        hits = self._get_content_store().list_source_chunks(source, limit=limit, offset=offset)
        serialized = [{"ord_index": h.ord_index, "snippet": h.snippet, "source_label": h.source_label} for h in hits]
        return {
            "status": "SUCCESS",
            "exit_code": 0,
            "hits": serialized,
            "hits_count": len(serialized),
            "stdout": "\n".join(h.snippet for h in hits),
            "masked": False,
            "log_file": None,
        }

    @staticmethod
    def _split_cmd_argv(cmd: str) -> List[str]:
        parts = shlex.split(cmd, posix=(os.name != "nt"))
        cleaned: List[str] = []
        for p in parts:
            if len(p) >= 2 and p[0] == p[-1] and p[0] in ('"', "'"):
                cleaned.append(p[1:-1])
            else:
                cleaned.append(p)
        return cleaned

    @staticmethod
    def _trim_utf8_cap(text: str, max_bytes: int) -> str:
        encoded = text.encode("utf-8", errors="replace")
        if len(encoded) <= max_bytes:
            return text
        return encoded[:max_bytes].decode("utf-8", errors="ignore")

    def _exec_workspace_search(self, args: Dict[str, Any]) -> Dict[str, Any]:
        """Find literal patterns in a single pass through tracked working-tree text."""
        queries = args.get("queries")
        if not isinstance(queries, list) or not 1 <= len(queries) <= 20 or not all(
            isinstance(q, str) and q.strip() and len(q) <= 512 and not re.search(r"[\r\n\x00]", q)
            for q in queries
        ):
            return {"status": "ERROR", "exit_code": 1, "error": "Expected queries: 1-20 single-line literals of at most 512 characters."}
        cap = args.get("output_cap_bytes", 8192)
        if type(cap) is not int or not 256 <= cap <= 16384:
            return {"status": "ERROR", "exit_code": 1, "error": "output_cap_bytes must be an integer from 256 to 16384."}

        argv = ["git", "grep", "--no-color", "--no-heading", "--no-break", "--no-column", "-n", "-H", "-I", "-F"]
        for pattern in queries:
            argv.extend(["-e", pattern])
        argv.extend(["--", "."])
        log_path = None
        keep_log = False
        try:
            directory = os.path.join(self.repo_root, ".synapse", "observations")
            os.makedirs(directory, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=directory, prefix="search-", suffix=".log", delete=False) as stream:
                log_path = stream.name
                result = subprocess.run(argv, cwd=self.repo_root, stdout=stream, stderr=subprocess.PIPE, timeout=30)
                if result.returncode not in (0, 1):
                    return {"status": "ERROR", "exit_code": result.returncode,
                            "error": result.stderr[:2048].decode("utf-8", errors="replace")}
                size = stream.tell()
                stream.seek(0)
                decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
                decoded = decoder.decode(stream.read(cap), final=size <= cap)
                preview = self._trim_utf8_cap(decoded, cap)
                keep_log = size > cap or preview != decoded
                return {"status": "SUCCESS", "exit_code": 0, "stdout": preview, "raw_bytes": size,
                        "masked": keep_log, "log_file": log_path if keep_log else None}
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            return {"status": "ERROR", "exit_code": 1, "error": f"git grep failed: {exc}"}
        finally:
            if log_path and not keep_log:
                os.unlink(log_path)

    def _exec_batch_exec(self, args: Dict[str, Any]) -> Dict[str, Any]:
        commands = args.get("commands")
        queries = args.get("queries")
        if not isinstance(commands, list) or not commands or not all(isinstance(c, str) and c.strip() for c in commands):
            return {"status": "ERROR", "exit_code": 1, "error": "batch_exec requires non-empty 'commands' list."}
        if not isinstance(queries, list) or not queries or not all(isinstance(q, str) and q.strip() for q in queries):
            return {"status": "ERROR", "exit_code": 1, "error": "batch_exec requires non-empty 'queries' list."}

        worktree = str(args.get("worktree") or self.repo_root)
        session_id = str(args.get("session_id") or "default")
        cap_bytes = max(256, int(args.get("output_cap_bytes") or 16384))

        for cmd in commands:
            verdict = normalize_and_inspect_shell(cmd, cwd=worktree)
            if not verdict.allowed:
                return {
                    "status": "BLOCKED",
                    "exit_code": 126,
                    "error": verdict.reason,
                    "violation_code": verdict.violation_code,
                    "masked": False,
                    "log_file": None,
                }

        blocks: List[str] = []
        command_results: List[CommandOutcome] = []
        first_failure = 0
        child_env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
        for index, cmd in enumerate(commands):
            try:
                argv = self._split_cmd_argv(cmd)
                proc = subprocess.run(
                    argv,
                    cwd=worktree,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    env=child_env,
                    timeout=60,
                )
                exit_code = proc.returncode
                combined = proc.stdout + (proc.stderr if proc.returncode != 0 else "")
                blocks.append(f"$ {cmd}\n{combined.strip()}")
            except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                exit_code = 124 if isinstance(exc, subprocess.TimeoutExpired) else 1
                blocks.append(f"$ {cmd}\nERROR: {exc}")

            command_results.append({"index": index, "exit_code": exit_code})
            first_failure = first_failure or exit_code

        full_output = "\n\n".join(blocks)
        store = self._get_content_store()
        receipt = store.index_text(
            session_id=session_id,
            worktree=worktree,
            label=f"batch_exec:{len(commands)}cmd",
            content=full_output,
            kind="content",
            content_type="text",
        )
        hits = store.search(
            queries,
            scope="session",
            session_id=session_id,
            worktree=worktree,
            source_filter=receipt.source_handle,
            limit=5,
            include_memory=False,
        )
        body = "\n---\n".join(h.snippet for h in hits)
        footer = f"\n[indexed {receipt.source_handle} ({receipt.bytes_total} B)]"
        avail = max(64, cap_bytes - len(footer.encode("utf-8")))
        stdout_final = self._trim_utf8_cap(body, avail) + footer
        evidence: BatchEvidence = {
            "status": "SUCCESS" if first_failure == 0 else "FAILED",
            "exit_code": first_failure,
            "command_results": command_results,
            "source_handle": receipt.source_handle,
        }
        return {
            **evidence,
            "raw_bytes": receipt.bytes_total,
            "hits_count": len(hits),
            "stdout": self._trim_utf8_cap(stdout_final, cap_bytes),
            "masked": receipt.bytes_total > len(stdout_final.encode("utf-8")),
            "log_file": None,
        }

    def execute_tool(
        self,
        name: str,
        args: Optional[Dict[str, Any]] = None,
        mask_observations: bool = True,
    ) -> Dict[str, Any]:
        """Executes a tool by name with arguments via Python subprocess and optional observation masking."""
        original_args = args or {}
        if name == "workspace_search":
            return self._exec_workspace_search(original_args)
        if name == "context_index":
            return self._exec_context_index(original_args)
        if name == "context_search":
            return self._exec_context_search(original_args)
        if name == "context_resume":
            return self._exec_context_resume(original_args)
        if name == "batch_exec":
            return self._exec_batch_exec(original_args)
        args = original_args
        tool_def = self._tools_catalog.get(name)
        if not isinstance(tool_def, dict):
            # Check if name is a script path directly
            candidate = os.path.join(self.repo_root, name if name.endswith(".py") else f"tools/{name}.py")
            if not os.path.exists(candidate):
                return {
                    "status": "ERROR",
                    "exit_code": 127,
                    "error": f"Tool '{name}' not found in catalog or filesystem.",
                    "masked": False,
                    "log_file": None,
                }
            cmd_parts = [sys.executable, candidate]
        else:
            schema = tool_def.get("args")
            if isinstance(schema, dict):
                args = heal_encoded_arguments(args, schema).arguments
            raw_cmd = tool_def.get("command") or tool_def.get("cmd")
            if raw_cmd:
                exe_prefix = f"{sys.executable} "
                if sys.executable and raw_cmd.startswith(exe_prefix):
                    cmd_parts = [sys.executable] + raw_cmd[len(exe_prefix):].split()
                else:
                    cmd_parts = raw_cmd.split()
                    if cmd_parts and cmd_parts[0] in ("python", "python3"):
                        cmd_parts[0] = sys.executable
            else:
                cmd_parts = [sys.executable, str(tool_def.get("path"))]
        for k, v in args.items():
            if isinstance(v, bool):
                if v:
                    cmd_parts.append(k)
            else:
                if k.startswith("-"):
                    cmd_parts.append(k)
                # A decoded container or null still needs its original JSON on the CLI.
                wire_value = v if isinstance(v, str) else original_args[k]
                cmd_parts.append(str(wire_value))

        try:
            child_env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
            res = subprocess.run(
                cmd_parts,
                cwd=self.repo_root,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=child_env,
                timeout=60,
            )
            stdout = res.stdout.strip()
            stderr = res.stderr.strip()
            is_truncated = len(stdout) > 2000 or len(stderr) > 1000
            out_stdout = stdout[:2000] if len(stdout) > 2000 else stdout
            masked = False
            log_file: Optional[str] = None

            if mask_observations and stdout:
                obs_dir = os.path.join(self.repo_root, ".synapse", "observations")
                obs_res = TrajectoryCompressor.mask_tool_observation(
                    name,
                    args,
                    stdout,
                    log_dir=obs_dir,
                )
                if obs_res.get("masked"):
                    masked = True
                    log_file = obs_res.get("log_file")
                    out_stdout = obs_res.get("content", out_stdout)

            return {
                "status": "SUCCESS" if res.returncode == 0 else "FAILED",
                "exit_code": res.returncode,
                "stdout": out_stdout,
                "stderr": stderr[:1000] if len(stderr) > 1000 else stderr,
                "truncated": is_truncated,
                "masked": masked,
                "log_file": log_file,
            }
        except subprocess.TimeoutExpired:
            return {
                "status": "TIMEOUT",
                "exit_code": 124,
                "error": "Execution timed out after 60s",
                "masked": False,
                "log_file": None,
            }
        except Exception as e:
            return {
                "status": "EXCEPTION",
                "exit_code": 1,
                "error": str(e),
                "masked": False,
                "log_file": None,
            }

    def execute_batch(
        self,
        actions: List[Dict[str, Any]],
        mask_observations: bool = True,
    ) -> Dict[str, Any]:
        """Executes a batch of actions concurrently via ActionBundler with optional observation masking."""
        if not isinstance(actions, list) or not all(isinstance(a, dict) for a in actions):
            return {
                "status": "ERROR",
                "error": "actions must be a list of action dictionaries.",
                "batch_size": 0,
                "completed": 0,
                "round_trips_saved": 0,
                "results": {},
                "masked": False,
                "masked_count": 0,
                "log_file": None,
                "log_files": [],
            }
        if not actions:
            return {
                "status": "SUCCESS",
                "batch_size": 0,
                "completed": 0,
                "round_trips_saved": 0,
                "results": {},
                "masked": False,
                "masked_count": 0,
                "log_file": None,
                "log_files": [],
            }

        batch_res = ActionBundler.execute_batch(actions, repo_root=self.repo_root)
        obs_dir = os.path.join(self.repo_root, ".synapse", "observations")
        masked_count = 0
        log_files: List[str] = []
        success_count = 0

        for op_id, item in batch_res["results"].items():
            if item.get("status") == "SUCCESS":
                success_count += 1
            item["masked"] = False
            item["log_file"] = None
            item["truncated"] = False

            for field in ("content", "stdout", "skeleton"):
                raw_val = item.get(field)
                if isinstance(raw_val, str) and raw_val:
                    if mask_observations:
                        obs_res = TrajectoryCompressor.mask_tool_observation(
                            f"batch_{op_id}",
                            {"action": item.get("action", "op")},
                            raw_val,
                            log_dir=obs_dir,
                        )
                        if obs_res.get("masked"):
                            item[field] = obs_res["content"]
                            item["masked"] = True
                            item["log_file"] = obs_res.get("log_file")
                            masked_count += 1
                            if item["log_file"]:
                                log_files.append(item["log_file"])
                            continue
                    if len(raw_val) > 2000:
                        item[field] = raw_val[:2000]
                        item["truncated"] = True

        total_items = len(batch_res["results"])
        if success_count == total_items:
            overall_status = "SUCCESS"
        elif success_count > 0:
            overall_status = "PARTIAL"
        else:
            overall_status = "FAILED"

        return {
            "status": overall_status,
            "batch_size": batch_res["batch_size"],
            "completed": batch_res["completed"],
            "round_trips_saved": batch_res["round_trips_saved"],
            "results": batch_res["results"],
            "masked": masked_count > 0,
            "masked_count": masked_count,
            "log_file": log_files[0] if log_files else None,
            "log_files": log_files,
        }

    def filter_output_in_memory(
        self,
        records: List[Dict[str, Any]],
        predicate_expr: str,
    ) -> Dict[str, Any]:
        """Filters structured records in memory via CodeActEngine using an AST-safe predicate."""
        if not isinstance(records, list):
            return {
                "status": "ERROR",
                "error": "records must be a list of dictionaries.",
                "filtered": [],
                "input_count": 0,
                "matched_count": 0,
                "tokens_saved": 0,
                "savings_percent": 0.0,
                "security_violation": False,
            }
        if not isinstance(predicate_expr, str) or not predicate_expr.strip():
            return {
                "status": "ERROR",
                "error": "predicate_expr must be a non-empty string.",
                "filtered": [],
                "input_count": len(records),
                "matched_count": 0,
                "tokens_saved": 0,
                "savings_percent": 0.0,
                "security_violation": False,
            }

        expr = predicate_expr.strip()
        validation_err = _validate_predicate_expr(expr)
        if validation_err is not None:
            is_sec_violation, err_msg = validation_err
            return {
                "status": "ERROR",
                "error": err_msg,
                "filtered": [],
                "input_count": len(records),
                "matched_count": 0,
                "tokens_saved": 0,
                "savings_percent": 0.0,
                "security_violation": is_sec_violation,
            }

        if not records:
            return {
                "status": "SUCCESS",
                "filtered": [],
                "input_count": 0,
                "matched_count": 0,
                "tokens_saved": 0,
                "savings_percent": 0.0,
                "security_violation": False,
            }

        raw_json = json.dumps(records, ensure_ascii=False)
        filter_script = (
            "import json, sys\n"
            "data = json.loads(sys.stdin.read())\n"
            "out = []\n"
            "for r in data:\n"
            "    item = record = r\n"
            f"    if bool({expr}):\n"
            "        out.append(r)\n"
            "print(json.dumps(out, ensure_ascii=False))\n"
        )
        codeact = CodeActEngine(working_dir=self.repo_root)
        exec_res = codeact.filter_in_memory(raw_data=raw_json, filter_script=filter_script)
        if exec_res.get("security_violation") or exec_res.get("exit_code") != 0:
            return {
                "status": "ERROR",
                "error": exec_res.get("stderr") or "In-memory filter execution failed.",
                "filtered": [],
                "input_count": len(records),
                "matched_count": 0,
                "tokens_saved": 0,
                "savings_percent": 0.0,
                "security_violation": bool(exec_res.get("security_violation")),
            }

        filtered = json.loads(exec_res["stdout"])
        savings = codeact.calculate_token_savings(raw_json, filter_script, exec_res["stdout"])
        return {
            "status": "SUCCESS",
            "filtered": filtered,
            "input_count": len(records),
            "matched_count": len(filtered),
            "tokens_saved": savings["tokens_saved"],
            "savings_percent": savings["savings_percent"],
            "security_violation": False,
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="Tier 2 Meta-Tool Lazy Loading Runtime")
    subparsers = parser.add_subparsers(dest="action", help="Action to perform")

    search_p = subparsers.add_parser("search", help="Search tools catalog")
    search_p.add_argument("query", help="Keyword to search")
    search_p.add_argument("--domain", help="Filter by domain")
    search_p.add_argument("--json", action="store_true", help="Output JSON")

    exec_p = subparsers.add_parser("execute", help="Execute a tool on-demand")
    exec_p.add_argument("name", help="Tool name")
    exec_p.add_argument("params", nargs="?", default="{}", help="JSON string of arguments")

    args = parser.parse_args()
    engine = MetaToolEngine()

    if args.action == "search":
        matches = engine.search_tools(args.query, args.domain)
        if args.json or True:
            print(json.dumps(matches, indent=2, ensure_ascii=False))
        return 0

    elif args.action == "execute":
        try:
            param_dict = json.loads(args.params)
        except Exception:
            param_dict = {}
        result = engine.execute_tool(args.name, param_dict)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0 if result.get("status") == "SUCCESS" else 1

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
