#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
tools/mcp/synapse_meta_mcp.py — Tier 2 Ultra-Lean Meta-Tool MCP Server
----------------------------------------------------------------------
Complies with Model Context Protocol (MCP) JSON-RPC 2.0 over stdio.
Exposes strictly TWO Meta-Tools to reduce schema context consumption by 90%:
  1. search_tools: On-demand search across 233 CLI tools and 57 skills.
  2. execute_tool: Sandboxed on-demand tool execution with automatic observation masking.

Total Schema Footprint: < 350 tokens (compared to 15,000–30,000 tokens for 50+ tools).
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import logging
import math
import os
import io
import stat
import sys
from typing import Any, Dict, List, Literal, Optional, Sequence, Set, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.context.output_budget import DEFAULT_INLINE_MAX_BYTES
from tools.mcp.mcp_schema_utils import enforce_mcp_inline_cap, sanitize_schema_to_minimal_subset

# Enforce UTF-8 stdio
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
if isinstance(sys.stdin, io.TextIOWrapper):
    try:
        sys.stdin.reconfigure(encoding="utf-8")
    except Exception:
        pass

from tools.runtime.meta_tool_engine import MetaToolEngine

logger = logging.getLogger("synapse.meta_mcp")


class SynapseMetaMCPServer:
    """Ultra-lean JSON-RPC 2.0 MCP 2025/2026 Server exposing 2 meta-tools + Resources/Prompts."""

    SUPPORTED_PROTOCOL_VERSIONS: Tuple[str, ...] = ("2025-06-18", "2025-03-26", "2024-11-05")
    DEFAULT_PROTOCOL_VERSION: str = "2025-06-18"

    SERVER_INFO = {
        "name": "synapse-meta-hub",
        "version": "2.1.0",
        "description": "Tier 2 Meta-Tool Lazy Loading MCP 2025/2026 Server"
    }

    TOOLS = [
        {
            "name": "search_tools",
            "description": "Search on-demand CLI automations and QA skills by keyword or domain",
            "annotations": {"readOnlyHint": True, "idempotentHint": True},
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Keyword to match tool name, command, or capability"
                    },
                    "domain": {
                        "type": "string",
                        "description": "Optional category or skill domain filter"
                    },
                    "format": {
                        "type": "string",
                        "enum": ["json", "toon"],
                        "description": "Output format (json or toon)"
                    }
                },
                "required": ["query"]
            }
        },
        {
            "name": "execute_tool",
            "description": "Execute a tool or action batch with observation masking and optional in-memory filtering",
            "annotations": {"readOnlyHint": False},
            "inputSchema": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": "Canonical tool name (e.g. verify_all)"
                    },
                    "args": {
                        "type": "object",
                        "description": "Tool CLI flags and parameters"
                    },
                    "actions": {
                        "type": "array",
                        "description": "Optional parallel action batch"
                    },
                    "filter_expr": {
                        "type": "string",
                        "description": "Optional predicate to filter output in memory"
                    }
                }
            }
        }
    ]

    def __init__(
        self,
        repo_root: str = _REPO_ROOT,
        context_db_path: Optional[str] = None,
        schema_compat: Literal["standard", "minimal"] = "standard",
        inline_max_bytes: int = DEFAULT_INLINE_MAX_BYTES,
        spill_dir: Optional[str] = None,
        read_only_default: bool = False,
    ):
        self.repo_root = repo_root
        self.engine = MetaToolEngine(repo_root, context_db_path=context_db_path)
        self.schema_compat = schema_compat
        self.inline_max_bytes = max(256, int(inline_max_bytes))
        self.spill_dir = spill_dir
        self.read_only_default = bool(read_only_default)

    @staticmethod
    def build_corrected_call_hint(tool_name: str, provided_args: Dict[str, Any]) -> Dict[str, Any]:
        """Builds a corrected retry payload when a call is blocked by read_only_default."""
        if tool_name == "search_tools":
            return {"tool": "search_tools", "arguments": dict(provided_args)}
        return {
            "tool": "execute_tool",
            "arguments": {**provided_args, "name": tool_name, "allow_state_change": True},
        }

    @staticmethod
    def _extract_records_for_filter(raw_text: str) -> List[Dict[str, Any]]:
        """Parses tool stdout as JSON records, falling back to line-indexed text records."""
        try:
            parsed = json.loads(raw_text)
        except (ValueError, TypeError):
            parsed = None
        if isinstance(parsed, list):
            return parsed
        if isinstance(parsed, dict) and isinstance(parsed.get("records"), list):
            records: List[Dict[str, Any]] = parsed["records"]
            return records
        return [{"line": idx + 1, "text": ln} for idx, ln in enumerate(raw_text.splitlines())]

    def _apply_filter_to_result(self, res: Dict[str, Any], records: List[Dict[str, Any]], filter_expr: str) -> None:
        """Applies in-memory CodeAct filtering to records and merges metrics into result dict."""
        flt = self.engine.filter_output_in_memory(records, filter_expr)
        if flt.get("status") != "SUCCESS":
            res["status"] = flt.get("status", "ERROR")
            res["error"] = flt.get("error", "In-memory filtering failed")
            res["filter_result"] = flt
            return
        res["filtered"] = flt["filtered"]
        res["matched_count"] = flt["matched_count"]
        res["tokens_saved"] = flt["tokens_saved"]
        res["stdout"] = json.dumps(flt["filtered"], ensure_ascii=False)

    def _execute_tool_call(self, tool_args: Dict[str, Any]) -> Dict[str, Any]:
        """Executes an MCP `execute_tool` payload with optional batch or CodeAct filter."""
        name = tool_args.get("name", "")
        args = tool_args.get("args") or {}
        mask_obs = tool_args.get("mask_observations", True)
        actions = tool_args.get("actions")
        filter_expr = tool_args.get("filter_expr")

        if filter_expr and not name and "records" in tool_args:
            return self.engine.filter_output_in_memory(tool_args["records"], filter_expr)

        if self.read_only_default and not bool(tool_args.get("allow_state_change", False)):
            target_name = str(name or "execute_tool")
            return {
                "status": "BLOCKED",
                "read_only_enforced": True,
                "error": "Mutating execute_tool blocked under read_only_default; pass allow_state_change=true.",
                "corrected_call": self.build_corrected_call_hint(target_name, tool_args),
            }

        if actions is not None:
            res = self.engine.execute_batch(actions, mask_observations=mask_obs)
            if filter_expr and res.get("status") == "SUCCESS":
                self._apply_filter_to_result(res, list(res.get("results", {}).values()), filter_expr)
            return res

        res = self.engine.execute_tool(name, args, mask_observations=mask_obs)
        if filter_expr and res.get("status") == "SUCCESS":
            raw_text = res.get("stdout", "")
            log_file = res.get("log_file")
            if res.get("masked") and log_file and os.path.isfile(log_file):
                with open(log_file, "r", encoding="utf-8", errors="replace") as lf:
                    raw_text = lf.read()
            records = self._extract_records_for_filter(raw_text)
            self._apply_filter_to_result(res, records, filter_expr)
        return res

    def _handle_tools_call(self, req_id: Any, params: Dict[str, Any]) -> Dict[str, Any]:
        """Dispatches JSON-RPC `tools/call` for `search_tools` and `execute_tool`."""
        tool_name = params.get("name")
        tool_args = params.get("arguments") or {}

        if tool_name == "search_tools":
            query = tool_args.get("query", "")
            domain = tool_args.get("domain")
            fmt = tool_args.get("format", "json")
            results = self.engine.search_tools(query, domain, compact_format=fmt)
            text_out = results if isinstance(results, str) else json.dumps(results, indent=2, ensure_ascii=False)
            capped = enforce_mcp_inline_cap(
                "search_tools",
                text_out,
                max_bytes=self.inline_max_bytes,
                spill_dir=self.spill_dir,
            )
            return {"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": capped.text}]}}

        if tool_name != "execute_tool":
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method or tool '{tool_name}' not found"}}

        res = self._execute_tool_call(tool_args)
        raw_payload = json.dumps(res, indent=2, ensure_ascii=False)
        capped = enforce_mcp_inline_cap(
            str(tool_args.get("name") or "execute_tool"),
            raw_payload,
            max_bytes=self.inline_max_bytes,
            spill_dir=self.spill_dir,
        )
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [{"type": "text", "text": capped.text}],
                "isError": res.get("status") not in ("SUCCESS", "PARTIAL"),
                "masked": bool(res.get("masked")) or capped.truncated,
                "log_file": res.get("log_file") or capped.spill_path,
                "source_handle": res.get("source_handle"),
            },
        }

    def _negotiate_protocol_version(self, params: Any) -> str:
        client_ver = params.get("protocolVersion") if isinstance(params, dict) else None
        if isinstance(client_ver, str) and client_ver.strip() in self.SUPPORTED_PROTOCOL_VERSIONS:
            return client_ver.strip()
        return self.DEFAULT_PROTOCOL_VERSION

    def _handle_resources_and_prompts(
        self,
        method: str,
        req_id: Any,
        params: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        if method == "resources/list":
            from tools.mcp.mcp_resources import McpResourceError, list_resources

            try:
                listing = list_resources(
                    hub_root=_REPO_ROOT,
                    workspace_root=self.repo_root,
                    cursor=params.get("cursor") if isinstance(params, dict) else None,
                    page_size=params.get("pageSize", 100) if isinstance(params, dict) else 100,
                )
                return {"jsonrpc": "2.0", "id": req_id, "result": listing.to_mcp_dict()}
            except McpResourceError as exc:
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": exc.code, "message": str(exc)}}

        if method == "resources/templates/list":
            from tools.mcp.mcp_resources import list_resource_templates

            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"resourceTemplates": [t.to_mcp_dict() for t in list_resource_templates()]},
            }

        if method == "resources/read":
            from tools.mcp.mcp_resources import McpResourceError, read_resource

            uri = params.get("uri") if isinstance(params, dict) else None
            try:
                content = read_resource(uri=uri, hub_root=_REPO_ROOT, workspace_root=self.repo_root)  # type: ignore[arg-type]
                return {"jsonrpc": "2.0", "id": req_id, "result": {"contents": [content.to_mcp_dict()]}}
            except McpResourceError as exc:
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": exc.code, "message": str(exc)}}

        if method == "prompts/list":
            from tools.mcp.mcp_prompts import list_prompts

            return {"jsonrpc": "2.0", "id": req_id, "result": {"prompts": [p.to_mcp_dict() for p in list_prompts(_REPO_ROOT)]}}

        if method == "prompts/get":
            from tools.mcp.mcp_prompts import McpPromptError, get_prompt

            try:
                res = get_prompt(
                    name=params.get("name") if isinstance(params, dict) else None,  # type: ignore[arg-type]
                    arguments=params.get("arguments") if isinstance(params, dict) else None,
                    hub_root=_REPO_ROOT,
                )
                return {"jsonrpc": "2.0", "id": req_id, "result": res.to_mcp_dict()}
            except McpPromptError as exc:
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": exc.code, "message": str(exc)}}

        if method == "completion/complete":
            ref = params.get("ref") if isinstance(params, dict) else None
            argument = params.get("argument") if isinstance(params, dict) else None
            if not isinstance(ref, dict) or not isinstance(argument, dict):
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": "Expected 'ref' and 'argument' objects."}}
            ref_type = ref.get("type")
            arg_name = str(argument.get("name") or "")
            arg_val = str(argument.get("value") or "")
            if ref_type == "ref/resource":
                from tools.mcp.mcp_resources import McpResourceError, complete_resource_argument

                try:
                    return {"jsonrpc": "2.0", "id": req_id, "result": complete_resource_argument(str(ref.get("uri") or ""), arg_name, arg_val, _REPO_ROOT)}
                except McpResourceError as exc:
                    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": exc.code, "message": str(exc)}}
            if ref_type == "ref/prompt":
                from tools.mcp.mcp_prompts import McpPromptError, complete_prompt_argument

                try:
                    return {"jsonrpc": "2.0", "id": req_id, "result": complete_prompt_argument(str(ref.get("name") or ""), arg_name, arg_val)}
                except McpPromptError as exc:
                    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": exc.code, "message": str(exc)}}
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": f"Unsupported completion ref type: {ref_type!r}"}}

        return None

    def handle_request(self, request: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Processes a single JSON-RPC request and returns the response."""
        req_id = request.get("id")
        method = request.get("method")
        params = request.get("params", {})

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": self._negotiate_protocol_version(params),
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"subscribe": False, "listChanged": False},
                        "prompts": {"listChanged": False},
                        "completions": {},
                    },
                    "serverInfo": self.SERVER_INFO,
                },
            }
        if method in ("notifications/initialized", "initialized"):
            return None
        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}
        if method == "tools/list":
            tools_payload = (
                [
                    {
                        **t,
                        "inputSchema": sanitize_schema_to_minimal_subset(raw_s)
                        if isinstance((raw_s := t.get("inputSchema")), dict)
                        else raw_s,
                    }
                    for t in self.TOOLS
                ]
                if self.schema_compat == "minimal"
                else self.TOOLS
            )
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": tools_payload}}
        if method == "tools/call":
            return self._handle_tools_call(req_id, params)
        if isinstance(method, str):
            delegated = self._handle_resources_and_prompts(method, req_id, params if isinstance(params, dict) else {})
            if delegated is not None:
                return delegated
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unsupported method: {method}"}}

    def run_stdio(self) -> None:
        """Runs the MCP server loop reading from stdin and writing to stdout."""
        for line in sys.stdin:
            line_str = line.strip()
            if not line_str:
                continue
            try:
                req = json.loads(line_str)
                resp = self.handle_request(req)
                if resp is not None:
                    sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
                    sys.stdout.flush()
            except Exception as e:
                err_resp = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse error or exception: {e}"}
                }
                sys.stdout.write(json.dumps(err_resp) + "\n")
                sys.stdout.flush()


@dataclass(frozen=True)
class RetrievalReplayReceiptDTO:
    """Immutable receipt emitted by the frozen retrieval replay gate."""

    corpus_name: str
    query_count: int
    ndcg_at_5: float
    mrr_at_5: float
    recall_at_5: float
    checksum_verified: bool
    passed: bool


def _ndcg_at_k(ranked_ids: Sequence[str], relevant_ids: Set[str], k: int = 5) -> float:
    if not relevant_ids or k <= 0:
        return 0.0
    dcg = sum(1.0 / math.log2(idx + 2) for idx, doc_id in enumerate(ranked_ids[:k]) if doc_id in relevant_ids)
    idcg = sum(1.0 / math.log2(idx + 2) for idx in range(min(len(relevant_ids), k)))
    return (dcg / idcg) if idcg > 0 else 0.0


def _mrr_at_k(ranked_ids: Sequence[str], relevant_ids: Set[str], k: int = 5) -> float:
    if not relevant_ids or k <= 0:
        return 0.0
    for idx, doc_id in enumerate(ranked_ids[:k]):
        if doc_id in relevant_ids:
            return 1.0 / float(idx + 1)
    return 0.0


def _recall_at_k(ranked_ids: Sequence[str], relevant_ids: Set[str], k: int = 5) -> float:
    if not relevant_ids or k <= 0:
        return 0.0
    return len(set(ranked_ids[:k]) & relevant_ids) / float(len(relevant_ids))


def _parse_sha256sums(sums_file: str) -> Optional[Dict[str, str]]:
    expected: Dict[str, str] = {}
    try:
        with open(sums_file, "r", encoding="utf-8") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line:
                    continue
                parts = line.split(None, 1)
                if len(parts) != 2:
                    return None
                digest, rel = parts[0].lower(), parts[1].lstrip("*")
                if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
                    return None
                if os.path.isabs(rel) or "\\" in rel:
                    return None
                norm_rel = os.path.normpath(rel).replace(os.sep, "/")
                if norm_rel in (".", "") or norm_rel.startswith("../") or "/../" in norm_rel or norm_rel in expected:
                    return None
                expected[norm_rel] = digest
    except OSError:
        return None
    return expected if expected else None


def _collect_regular_files(root: str, sums_real: str) -> Optional[Set[str]]:
    actual: Set[str] = set()
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for dname in dirnames:
            if stat.S_ISLNK(os.lstat(os.path.join(dirpath, dname)).st_mode):
                return None
        for fname in filenames:
            abs_p = os.path.join(dirpath, fname)
            if not stat.S_ISREG(os.lstat(abs_p).st_mode):
                return None
            if os.path.realpath(abs_p) != sums_real:
                actual.add(os.path.relpath(abs_p, root).replace(os.sep, "/"))
    return actual


def _file_sha256(abs_p: str) -> Optional[str]:
    if not stat.S_ISREG(os.lstat(abs_p).st_mode):
        return None
    hasher = hashlib.sha256()
    with open(abs_p, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _collect_scoped_regular_files(root: str, sums_real: str, scoped_entries: Sequence[str]) -> Optional[Set[str]]:
    if not scoped_entries:
        return None
    actual: Set[str] = set()
    for rel in scoped_entries:
        if not isinstance(rel, str) or not rel or os.path.isabs(rel) or "\\" in rel:
            return None
        norm_rel = os.path.normpath(rel).replace(os.sep, "/")
        if norm_rel in (".", "") or norm_rel.startswith("../") or "/../" in norm_rel or norm_rel in actual:
            return None
        abs_p = os.path.join(root, norm_rel)
        try:
            st = os.lstat(abs_p)
        except OSError:
            return None
        if not stat.S_ISREG(st.st_mode):
            return None
        real_p = os.path.realpath(abs_p)
        if os.path.commonpath([real_p, root]) != root or real_p == sums_real:
            return None
        actual.add(norm_rel)
    return actual


def verify_release_sha256sums(
    release_dir: str,
    sums_file: str,
    *,
    scoped_entries: Optional[Sequence[str]] = None,
) -> bool:
    """Strictly verifies 1-to-1 SHA256SUMS bijection while rejecting symlinks, FIFOs, and path traversal."""
    root = os.path.realpath(release_dir)
    if not os.path.isdir(root) or not os.path.isfile(sums_file):
        return False
    expected = _parse_sha256sums(sums_file)
    if expected is None:
        return False
    sums_real = os.path.realpath(sums_file)
    actual = (
        _collect_regular_files(root, sums_real)
        if scoped_entries is None
        else _collect_scoped_regular_files(root, sums_real, scoped_entries)
    )
    if actual is None or actual != set(expected.keys()):
        return False
    return all(_file_sha256(os.path.join(root, rel_p)) == want_hex for rel_p, want_hex in expected.items())


def run_ndcg_replay_gate(
    db_path: str,
    corpus_docs: Sequence[Tuple[str, str]],
    queries: Sequence[Tuple[Sequence[str], Set[str]]],
    min_ndcg: float = 0.95,
) -> RetrievalReplayReceiptDTO:
    """Indexes frozen corpus docs in ContentStore and evaluates binary nDCG@5, MRR@5, and Recall@5."""
    from tools.context.content_store import ContentStore

    if not queries:
        return RetrievalReplayReceiptDTO("frozen", 0, 0.0, 0.0, 0.0, False, False)
    store = ContentStore(db_path=db_path)
    worktree = os.path.dirname(os.path.abspath(db_path))
    for label, text in corpus_docs:
        store.index_text("replay", worktree, label, text, content_type="md")

    ndcgs: List[float] = []
    mrrs: List[float] = []
    recalls: List[float] = []
    for q_terms, relevant in queries:
        hits = store.search(q_terms, scope="session", session_id="replay", limit=5, include_memory=False)
        ranked = [h.source_label for h in hits]
        ndcgs.append(_ndcg_at_k(ranked, relevant, k=5))
        mrrs.append(_mrr_at_k(ranked, relevant, k=5))
        recalls.append(_recall_at_k(ranked, relevant, k=5))
    n = float(len(queries))
    avg_ndcg = round(sum(ndcgs) / n, 4)
    avg_mrr = round(sum(mrrs) / n, 4)
    avg_recall = round(sum(recalls) / n, 4)
    passed = avg_ndcg >= min_ndcg and avg_mrr >= min_ndcg and avg_recall >= 0.90
    return RetrievalReplayReceiptDTO("frozen", len(queries), avg_ndcg, avg_mrr, avg_recall, True, passed)


def parse_server_cli_options(argv: Sequence[str], repo_root: str = _REPO_ROOT) -> Dict[str, bool]:
    """Parses opt-in server runtime flags with precedence: CLI flags > env var > synapse.config.json."""
    if "--allow-mutations" in argv:
        return {"read_only_default": False}
    if "--read-only-default" in argv:
        return {"read_only_default": True}
    env_val = os.environ.get("SYNAPSE_MCP_READ_ONLY", "").strip().lower()
    if env_val in ("1", "true", "yes"):
        return {"read_only_default": True}
    if env_val in ("0", "false", "no"):
        return {"read_only_default": False}
    from tools.core.agent_hooks import load_context_runtime_config

    return {"read_only_default": bool(load_context_runtime_config(repo_root)["read_only_mcp_default"])}


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if any(arg in args for arg in ("--help", "-h")):
        print("Synapse Hub Tier-2 Ultra-Lean Meta-Tool MCP 2025/2026 Server.")
        print(
            "Usage: python tools/mcp/synapse_meta_mcp.py "
            "[--transport stdio|http] [--host 127.0.0.1] [--port 8765] "
            "[--auth-token TOKEN] [--allowed-origins CSV] [--read-only-default]"
        )
        return 0
    opts = parse_server_cli_options(args)
    server = SynapseMetaMCPServer(read_only_default=opts["read_only_default"])
    if "--transport" in args or any(a.startswith("--transport=") for a in args) or os.environ.get("SYNAPSE_MCP_TRANSPORT", "").strip().lower() == "http":
        from tools.mcp.mcp_http_transport import parse_http_transport_cli_args, run_http_server

        transport, http_cfg = parse_http_transport_cli_args(args)
        if transport == "http":
            run_http_server(http_cfg, server.handle_request)
            return 0
    server.run_stdio()
    return 0


if __name__ == "__main__":
    sys.exit(main())
