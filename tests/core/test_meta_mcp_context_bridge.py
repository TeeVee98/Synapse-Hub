#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-Scenario TDD Suite for M3: Meta-MCP Virtual Context Search, Index, Resume & Batch Bridge."""

from __future__ import annotations

import json
import os
import sys
import subprocess
from pathlib import Path
from unittest.mock import patch
import tempfile
import unittest

WORKTREE_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if WORKTREE_ROOT not in sys.path:
    sys.path.insert(0, WORKTREE_ROOT)

from tools.core.token_estimator import count_tokens
from tools.mcp.synapse_meta_mcp import SynapseMetaMCPServer
from tools.runtime.meta_tool_engine import MetaToolEngine


class TestMetaMcpContextBridge(unittest.TestCase):
    """Covers Positive, Negative, Boundary, and Resilience/JSON-RPC for M3."""

    def test_positive_virtual_context_tools_and_batch_exec(self) -> None:
        """Positive: search_tools finds virtual context tools; context_index/search/resume and batch_exec work."""
        with tempfile.TemporaryDirectory() as tmpdir:
            default_engine = MetaToolEngine(repo_root=tmpdir)
            self.assertEqual(default_engine.context_db_path, os.path.join(tmpdir, ".synapse", "context_store.db"))

            db_path = os.path.join(tmpdir, "m3_ctx.db")
            engine = MetaToolEngine(repo_root=WORKTREE_ROOT, context_db_path=db_path)

            found_search = engine.search_tools("context_search")
            self.assertTrue(any(item.get("name") == "context_search" for item in found_search))
            found_batch = engine.search_tools("batch_exec")
            self.assertTrue(any(item.get("name") == "batch_exec" for item in found_batch))
            for vname in ("context_search", "context_index", "context_resume", "batch_exec"):
                self.assertIs(engine._tools_catalog[vname]["virtual"], True)

            # 0. Index via explicit file path + default label fallback
            sample_rel = os.path.relpath(
                os.path.join(WORKTREE_ROOT, "tests", "core", "test_meta_mcp_context_bridge.py"),
                WORKTREE_ROOT,
            )
            file_idx = engine.execute_tool("context_index", {"file": sample_rel, "session_id": "s-m3", "worktree": tmpdir})
            self.assertEqual(file_idx["status"], "SUCCESS")
            self.assertEqual(file_idx["exit_code"], 0)
            self.assertIs(file_idx["masked"], False)
            self.assertEqual(file_idx["label"], sample_rel)

            inline_default = engine.execute_tool("context_index", {"content": "inline_default_label_token", "session_id": "s-m3", "worktree": tmpdir})
            self.assertEqual(inline_default["status"], "SUCCESS")
            self.assertEqual(inline_default["label"], "inline_content")

            # 1. Index a JSON array of 25 objects
            rows = [{"id": i, "service": "billing", "status": "ok"} for i in range(25)]
            rows[12]["status"] = "failed"
            rows[12]["reason"] = "card_declined_m3"
            idx_res = engine.execute_tool(
                "context_index",
                {
                    "content": json.dumps(rows),
                    "label": "billing_events.json",
                    "session_id": "s-m3",
                    "worktree": tmpdir,
                },
            )
            self.assertEqual(idx_res["status"], "SUCCESS")
            self.assertEqual(idx_res["exit_code"], 0)
            self.assertIs(idx_res["masked"], False)
            self.assertTrue(str(idx_res["source_handle"]).startswith("s"))

            # 2. Search indexed content (plus JSON row ranking mode)
            srch_res = engine.execute_tool(
                "context_search",
                {
                    "queries": ["card_declined_m3"],
                    "session_id": "s-m3",
                    "worktree": tmpdir,
                    "scope": "session",
                },
            )
            self.assertEqual(srch_res["status"], "SUCCESS")
            self.assertGreaterEqual(srch_res["hits_count"], 1)
            self.assertIn("card_declined_m3", json.dumps(srch_res["hits"]))

            json_srch = engine.execute_tool(
                "context_search",
                {
                    "queries": ["card_declined_m3"],
                    "source": idx_res["source_handle"],
                    "session_id": "s-m3",
                    "worktree": tmpdir,
                    "json_rows": True,
                },
            )
            self.assertEqual(json_srch["status"], "SUCCESS")
            self.assertIn("card_declined_m3", json_srch.get("stdout", ""))

            # 3. Resume source chunks sequentially
            res_chunks = engine.execute_tool(
                "context_resume",
                {"source": idx_res["source_handle"], "limit": 5, "offset": 0},
            )
            self.assertEqual(res_chunks["status"], "SUCCESS")
            self.assertGreaterEqual(res_chunks["hits_count"], 1)

            # 4. batch_exec runs commands, indexes stdout, and answers queries
            py_cmd = f'"{sys.executable}" -c "print(\'alpha_pass_token\\n\' * 30 + \'beta_fail_token\')"'
            batch_res = engine.execute_tool(
                "batch_exec",
                {
                    "commands": [py_cmd],
                    "queries": ["beta_fail_token"],
                    "session_id": "s-m3",
                    "worktree": tmpdir,
                },
            )
            self.assertEqual(batch_res["status"], "SUCCESS")
            self.assertIn("beta_fail_token", batch_res["stdout"])
            self.assertTrue(str(batch_res["source_handle"]).startswith("s"))

    def test_negative_blocked_batch_and_invalid_virtual_args(self) -> None:
        """Negative: batch_exec blocks destructive commands via pre_bash_guard; invalid args return ERROR."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = MetaToolEngine(repo_root=WORKTREE_ROOT, context_db_path=os.path.join(tmpdir, "neg.db"))

            blocked = engine.execute_tool(
                "batch_exec",
                {"commands": ["rm -rf /"], "queries": ["rm"], "session_id": "s-neg", "worktree": tmpdir},
            )
            self.assertNotEqual(blocked["status"], "SUCCESS")
            self.assertNotEqual(blocked["exit_code"], 0)

            bad_search = engine.execute_tool("context_search", {"queries": [], "session_id": "s-neg"})
            self.assertEqual(bad_search["status"], "ERROR")
            self.assertEqual(bad_search["exit_code"], 1)

            blank_search = engine.execute_tool("context_search", {"queries": ["   "], "session_id": "s-neg"})
            self.assertEqual(blank_search["status"], "ERROR")
            self.assertEqual(blank_search["exit_code"], 1)

            bad_index = engine.execute_tool("context_index", {"label": "empty"})
            self.assertEqual(bad_index["status"], "ERROR")
            self.assertEqual(bad_index["exit_code"], 1)

            bad_type_index = engine.execute_tool("context_index", {"content": 123, "label": "badtype"})
            self.assertEqual(bad_type_index["status"], "ERROR")
            self.assertEqual(bad_type_index["exit_code"], 1)

            missing_file_index = engine.execute_tool("context_index", {"file": "does_not_exist_xyz_987.txt"})
            self.assertEqual(missing_file_index["status"], "ERROR")
            self.assertEqual(missing_file_index["exit_code"], 1)

    def test_boundary_batch_output_cap_and_zero_hits(self) -> None:
        """Boundary: batch_exec output capped & overflow indexed; missing term returns 0 hits cleanly."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = MetaToolEngine(repo_root=WORKTREE_ROOT, context_db_path=os.path.join(tmpdir, "bnd.db"))

            big_cmd = f'"{sys.executable}" -c "for i in range(400): print(f\'row_{{i}}_filler_payload_0123456789\')"'
            batch_res = engine.execute_tool(
                "batch_exec",
                {
                    "commands": [big_cmd],
                    "queries": ["row_395"],
                    "session_id": "s-bnd",
                    "worktree": tmpdir,
                    "output_cap_bytes": 1200,
                },
            )
            self.assertEqual(batch_res["status"], "SUCCESS")
            self.assertLessEqual(len(batch_res["stdout"].encode("utf-8")), 1200)
            self.assertIn("row_395", batch_res["stdout"])

            miss = engine.execute_tool(
                "context_search",
                {"queries": ["nonexistent_xyz_token_999"], "session_id": "s-bnd", "worktree": tmpdir, "include_memory": False},
            )
            self.assertEqual(miss["status"], "SUCCESS")
            self.assertEqual(miss["hits_count"], 0)

    def test_resilience_jsonrpc_dispatch_and_gate11_schema_cap(self) -> None:
        """Resilience & JSON-RPC: SynapseMetaMCPServer stays < 350 tokens and handles virtual calls."""
        with tempfile.TemporaryDirectory() as tmpdir:
            server = SynapseMetaMCPServer(repo_root=WORKTREE_ROOT)
            server.engine = MetaToolEngine(repo_root=WORKTREE_ROOT, context_db_path=os.path.join(tmpdir, "rpc.db"))

            schema_tokens = count_tokens(json.dumps(server.TOOLS))
            self.assertLess(schema_tokens, 350, f"Gate 11 requires < 350 tokens, got {schema_tokens}")

            list_resp = server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
            assert list_resp is not None
            tool_names = [t["name"] for t in list_resp["result"]["tools"]]
            self.assertEqual(tool_names, ["search_tools", "execute_tool"])

            idx_resp = server.handle_request(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "execute_tool",
                        "arguments": {
                            "name": "context_index",
                            "args": {"content": "rpc_indexed_needle", "label": "rpc.log", "session_id": "rpc1", "worktree": tmpdir},
                        },
                    },
                }
            )
            assert idx_resp is not None
            self.assertFalse(idx_resp["result"]["isError"])

            srch_resp = server.handle_request(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "execute_tool",
                        "arguments": {
                            "name": "context_search",
                            "args": {"queries": ["rpc_indexed_needle"], "session_id": "rpc1", "worktree": tmpdir},
                        },
                    },
                }
            )
            assert srch_resp is not None
            self.assertFalse(srch_resp["result"]["isError"])
            payload = json.loads(srch_resp["result"]["content"][0]["text"])
            self.assertGreaterEqual(payload["hits_count"], 1)


class TestBatchEvidence(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.server = SynapseMetaMCPServer(repo_root=str(self.root))

    def call(self, name, **args):
        request = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                   "params": {"name": "execute_tool", "arguments": {"name": name, "args": args}}}
        reply = self.server.handle_request(request)["result"]
        return reply["isError"], json.loads(reply["content"][0]["text"])

    def run_codes(self, codes):
        commands = [f'"{sys.executable}" -c "raise SystemExit({code})"' for code in codes]
        return self.call("batch_exec", commands=commands, queries=["SystemExit"])

    def test_positive_batch_outcomes(self):
        failed, result = self.run_codes([0, 0])
        self.assertFalse(failed)
        self.assertEqual(result.get("command_results"), [{"index": 0, "exit_code": 0}, {"index": 1, "exit_code": 0}])
        self.assertTrue(result["source_handle"])

    def test_negative_batch_outcomes(self):
        for codes in ([7, 0], [0, 7], [7, 9]):
            with self.subTest(codes=codes):
                failed, result = self.run_codes(codes)
                self.assertTrue(failed)
                self.assertEqual(result["status"], "FAILED")
                self.assertEqual(result["exit_code"], 7)
                self.assertEqual([r["exit_code"] for r in result["command_results"]], list(codes))

    def test_boundary_batch_outcomes(self):
        failed, result = self.run_codes([])
        self.assertTrue(failed)
        self.assertEqual(result["status"], "ERROR")

    def test_resilience_batch_outcomes(self):
        failed, result = self.call("batch_exec", commands=["synapse-missing-check-binary", f'"{sys.executable}" -V'],
                                   queries=["ERROR"])
        self.assertTrue(failed)
        self.assertNotEqual(result["exit_code"], 0)
        self.assertIn("ERROR", result["stdout"])
        with patch("tools.runtime.meta_tool_engine.subprocess.run", side_effect=subprocess.TimeoutExpired("check", 60)):
            failed, result = self.run_codes([0])
        self.assertTrue(failed)
        self.assertEqual(result["command_results"][0]["exit_code"], 124)

    def make_search_repo(self, text):
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        source = self.root / "case file.txt"
        source.write_text(text, encoding="utf-8", newline="\n")
        (self.root / "ignored.txt").write_text("needle", encoding="utf-8")
        (self.root / "binary.dat").write_bytes(b"needle\x00")
        subprocess.run(["git", "add", "--", source.name, "binary.dat"], cwd=self.root, check=True)
        return source

    def test_positive_workspace_search(self):
        source = self.make_search_repo("old line")
        source.write_text("--needle [literal]\nother [literal]\n", encoding="utf-8")
        failed, result = self.call("workspace_search", queries=["--needle", "[literal]"])
        self.assertFalse(failed)
        self.assertEqual(result["stdout"].splitlines(),
                         ["case file.txt:1:--needle [literal]", "case file.txt:2:other [literal]"])
        self.assertEqual(result["raw_bytes"], len(result["stdout"].encode()))
        self.assertFalse(result["masked"])
        self.assertIsNone(result["log_file"])
        names = MetaToolEngine(WORKTREE_ROOT).search_tools("workspace_search")
        descriptor = next(item for item in names if item.get("name") == "workspace_search")
        self.assertEqual(descriptor["args"]["queries"]["minItems"], 1)
        self.assertEqual(descriptor["args"]["queries"]["maxItems"], 20)
        self.assertFalse(list(self.root.rglob("search-*.log")))

    def test_negative_workspace_search(self):
        for queries in (None, [], [" "], [42], ["a\nb"], ["a\x00b"], ["z" * 513], ["x"] * 21):
            with self.subTest(queries=queries):
                failed, result = self.call("workspace_search", queries=queries)
                self.assertTrue(failed)
                self.assertEqual(result["exit_code"], 1)
                self.assertIn("queries", result["error"])

    def test_boundary_workspace_search(self):
        self.make_search_repo("needle" + chr(0x1F642) * 400 + "\n")
        failed, result = self.call("workspace_search", queries=["needle"] + ["unused"] * 19, output_cap_bytes=256)
        self.assertFalse(failed)
        self.assertTrue(result["masked"])
        self.assertLessEqual(len(result["stdout"].encode()), 256)
        full = Path(result["log_file"]).read_bytes()
        self.assertTrue(full.startswith(result["stdout"].encode()))
        self.assertEqual(result["raw_bytes"], len(full))
        self.assertEqual(full.decode(), "case file.txt:1:needle" + chr(0x1F642) * 400 + "\n")
        failed, miss = self.call("workspace_search", queries=["not present"])
        self.assertFalse(failed)
        self.assertEqual(miss["stdout"], "")
        self.assertEqual(miss["raw_bytes"], 0)
        for cap in (True, [], 255, 16385):
            with self.subTest(cap=cap):
                rejected, error = self.call("workspace_search", queries=["needle"], output_cap_bytes=cap)
                self.assertTrue(rejected)
                self.assertEqual(error["exit_code"], 1)

    def test_resilience_workspace_search(self):
        failed, result = self.call("workspace_search", queries=["demo"])
        self.assertTrue(failed)
        self.assertIn("git", result["error"].lower())
        self.assertNotEqual(result["exit_code"], 0)
        self.assertFalse(list(self.root.rglob("search-*.log")))


if __name__ == "__main__":
    unittest.main()
