#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-Scenario TDD Suite for M4: Submodular Compaction, MMR Recall & Hook Context Guard."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
import os
import sqlite3
from tests.helpers.cli_harness import run_cli_inprocess
import sys
import tempfile
import unittest
from unittest import mock

WORKTREE_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if WORKTREE_ROOT not in sys.path:
    sys.path.insert(0, WORKTREE_ROOT)

from tools.context.content_store import ContentStore
from tools.core.agent_hooks import (
    IDE_ADAPTER_TABLE,
    ContextGuardVerdictDTO,
    build_claude_hooks_settings,
    drain_spool,
    evaluate_context_guard_hook,
)
from tools.core.qa_memory_os import (
    CompactionStateBlockDTO,
    QAMemoryOS,
    render_submodular_compaction_state,
)


class TestContextGuardAndCompaction(unittest.TestCase):
    """Positive, Negative, Boundary, and Resilience/CLI tests for M4."""

    def test_positive_submodular_compaction_mmr_and_context_guard(self) -> None:
        """Positive: submodular compaction respects 2048 B budget & priority, MMR avoids duplicates, hooks replace oversized outputs."""
        with tempfile.TemporaryDirectory() as tmpdir:
            mem_db = os.path.join(tmpdir, "qa_mem.db")
            ctx_db = os.path.join(tmpdir, ".synapse", "context_store.db")
            mem = QAMemoryOS(mem_db)
            store = ContentStore(db_path=ctx_db)
            try:
                for i in range(45):
                    mem.log_recall("index", {"turn": i + 1, "label": f"idx_noise_{i}", "note": f"low_pri_{i} " + ("z" * 40)}, session_id="s-m4")
                mem.log_recall("toolerr", {"turn": 34, "summary": "CRITICAL_TIMEOUT_IN_CHECKOUT_SPEC", "repeat": 4}, session_id="s-m4")
                mem.log_recall("decision", {"turn": 33, "summary": "USE_PLAYWRIGHT_ROLE_LOCATOR"}, session_id="s-m4")
                mem.log_recall("prompt", {"turn": 32, "summary": "Fix flaky login checkout race"}, session_id="s-m4")
                mem.log_recall("edit", {"turn": 31, "file": "pages/checkout.py", "summary": "oversized_payload " + ("X" * 700)}, session_id="s-m4")

                block = render_submodular_compaction_state(mem, session_id="s-m4", current_turn=35, budget_bytes=2048, content_store=store)
                self.assertIsInstance(block, CompactionStateBlockDTO)
                with self.assertRaises(FrozenInstanceError):
                    block.bytes_used = 0  # type: ignore[misc]
                self.assertEqual(block.session_id, "s-m4")
                self.assertLessEqual(block.bytes_used, 2048)
                self.assertEqual(block.bytes_used, len(block.state_xml.encode("utf-8")))
                self.assertIn("<synapse_state", block.state_xml)
                self.assertIn("</synapse_state>", block.state_xml)
                self.assertIn("CRITICAL_TIMEOUT_IN_CHECKOUT_SPEC", block.state_xml)
                self.assertIn("USE_PLAYWRIGHT_ROLE_LOCATOR", block.state_xml)
                self.assertIn("context_resume(seq:", block.state_xml)
                self.assertGreaterEqual(len(block.included_seqs), 2)
                self.assertGreaterEqual(block.upto_seq, block.included_seqs[-1])
                self.assertGreaterEqual(len(block.more_queries), 1)

                resumed = mem.resume_recall_event(seq=block.included_seqs[0], max_bytes=2048)
                assert resumed is not None
                self.assertEqual(resumed["seq"], block.included_seqs[0])
                self.assertTrue(str(resumed["event_id"]).startswith("evt_"))
                self.assertIs(resumed["truncated"], False)
                self.assertIsNone(mem.resume_recall_event(seq=999999))

                oversized_seq = max(block.included_seqs)
                res_zero = mem.resume_recall_event(seq=oversized_seq, max_bytes=0)
                assert res_zero is not None
                self.assertEqual(len(res_zero["preview"].encode("utf-8")), 1)
                res_capped = mem.resume_recall_event(seq=oversized_seq, max_bytes=20)
                assert res_capped is not None
                self.assertIs(res_capped["truncated"], True)
                self.assertLessEqual(len(res_capped["preview"].encode("utf-8")), 20)

                store.index_text(
                    session_id="s-m4",
                    worktree=tmpdir,
                    label="checkout_trace.log",
                    content="line_alpha checkout failure root cause\nline_beta stacktrace",
                )
                push1 = mem.push_turn_recall("s-m4", "checkout failure root cause", budget_bytes=2048, content_store=store)
                self.assertTrue(push1["was_compacted"])
                self.assertGreaterEqual(len(push1["items"]), 2)
                self.assertEqual(push1["items"][0]["kind"], "recall")
                self.assertEqual({it["kind"] for it in push1["items"]}, {"recall", "unit"})
                self.assertLessEqual(push1["bytes_used"], 2048)

                push2 = mem.push_turn_recall("s-m4", "checkout failure root cause", budget_bytes=2048, content_store=store)
                self.assertEqual(len(push2["items"]), 0)

                push_empty = mem.push_turn_recall("s-m4", "", budget_bytes=2048, content_store=store)
                self.assertEqual(len(push_empty["items"]), 0)

                # Recall-only session (no ContentStore) verifies recall_memory candidate extraction & dedup
                mem.log_recall("toolerr", {"turn": 1, "summary": "payment_gateway_timeout_504"}, session_id="s-rec-only")
                rec1 = mem.push_turn_recall("s-rec-only", "payment_gateway_timeout_504", budget_bytes=2048, content_store=None)
                self.assertEqual(len(rec1["items"]), 1)
                self.assertEqual(rec1["items"][0]["kind"], "recall")
                rec2 = mem.push_turn_recall("s-rec-only", "payment_gateway_timeout_504", budget_bytes=2048, content_store=None)
                self.assertEqual(len(rec2["items"]), 0)
            finally:
                mem.close()

            large_output = "\n".join(f"row_{i}: diagnostic output needle_{i}" for i in range(250))
            post_v = evaluate_context_guard_hook(
                "PostToolUse",
                {"tool_name": "Bash", "output": large_output, "session_id": "s-m4", "label": "pytest_log"},
                repo_root=tmpdir,
            )
            self.assertIsInstance(post_v, ContextGuardVerdictDTO)
            with self.assertRaises(FrozenInstanceError):
                post_v.spooled = True  # type: ignore[misc]
            self.assertIs(post_v.spooled, False)
            self.assertEqual(post_v.decision, "replace")
            self.assertTrue(str(post_v.source_handle or "").startswith("s"))
            self.assertTrue(os.path.isfile(os.path.join(tmpdir, ".synapse", "context_store.db")))
            self.assertLess(len(post_v.output_text.encode("utf-8")), len(large_output.encode("utf-8")))
            self.assertIn("context_search", post_v.output_text)

            big_file = os.path.join(tmpdir, "huge_fixture.log")
            with open(big_file, "w", encoding="utf-8") as fh:
                fh.write("log_line_item\n" * 2000)
            read_v = evaluate_context_guard_hook(
                "PreToolUse",
                {"tool_name": "Read", "tool_input": {"file_path": big_file}, "session_id": "s-m4"},
                repo_root=tmpdir,
            )
            self.assertEqual(read_v.decision, "replace")
            self.assertIn("context_search", read_v.output_text)

            web_v = evaluate_context_guard_hook(
                "PreToolUse",
                {"tool_name": "WebFetch", "tool_input": {"url": "https://example.com/docs"}},
                repo_root=tmpdir,
            )
            self.assertEqual(web_v.decision, "replace")
            self.assertIn("context_index", web_v.output_text)

            start_v = evaluate_context_guard_hook(
                "SessionStart",
                {"source": "compact", "session_id": "s-m4", "turn": 35, "mem_db_path": mem_db},
                repo_root=tmpdir,
            )
            self.assertEqual(start_v.decision, "hint")
            self.assertIn("<synapse_state", start_v.output_text)

            prompt_v = evaluate_context_guard_hook(
                "UserPromptSubmit",
                {"prompt": "checkout failure", "session_id": "s-m4", "mem_db_path": mem_db},
                repo_root=tmpdir,
            )
            self.assertEqual(prompt_v.decision, "allow")

    def test_negative_budget_error_db_lock_spool_and_fail_closed_bash(self) -> None:
        """Negative: small budget raises ValueError; SQLite busy spools & fails open; destructive Bash stays deny."""
        with tempfile.TemporaryDirectory() as tmpdir:
            mem = QAMemoryOS(os.path.join(tmpdir, "neg.db"))
            try:
                with self.assertRaises(ValueError):
                    render_submodular_compaction_state(mem, session_id="neg", current_turn=1, budget_bytes=128)
            finally:
                mem.close()

            big_out = "busy_lock_payload_line\n" * 350
            with mock.patch("tools.context.content_store.ContentStore.index_text", side_effect=sqlite3.OperationalError("database is locked")):
                locked_v = evaluate_context_guard_hook(
                    "PostToolUse",
                    {"tool_name": "Bash", "output": big_out, "session_id": "s-lock"},
                    repo_root=tmpdir,
                    db_busy_timeout_ms=250,
                )
            self.assertEqual(locked_v.decision, "allow")
            self.assertTrue(locked_v.spooled)
            pending_dir = os.path.join(tmpdir, ".synapse", "pending")
            self.assertTrue(os.path.isdir(pending_dir))
            self.assertGreaterEqual(len([f for f in os.listdir(pending_dir) if f.endswith(".json")]), 1)

            with mock.patch("tools.context.content_store.ContentStore.index_text", side_effect=RuntimeError("unexpected_boom")):
                crash_v = evaluate_context_guard_hook(
                    "PostToolUse",
                    {"tool_name": "Bash", "output": big_out, "session_id": "s-crash"},
                    repo_root=tmpdir,
                )
            self.assertEqual(crash_v.decision, "allow")

            bash_deny = evaluate_context_guard_hook(
                "PreToolUse",
                {"tool_name": "Bash", "tool_input": {"command": "rm -rf /"}},
                repo_root=tmpdir,
            )
            self.assertEqual(bash_deny.decision, "deny")

            # Corrupt lost_bet_state.json logs DEBUG warning and degrades cleanly
            lb_path = os.path.join(tmpdir, ".synapse", "lost_bet_state.json")
            os.makedirs(os.path.dirname(lb_path), exist_ok=True)
            with open(lb_path, "w", encoding="utf-8") as fh:
                fh.write("{corrupt-json")
            big_read = os.path.join(tmpdir, "corrupt_recovery.log")
            with open(big_read, "wb") as fh:
                fh.write(b"x" * 17000)
            with self.assertLogs("tools.core.agent_hooks", level="DEBUG") as cm:
                rec_v = evaluate_context_guard_hook(
                    "PreToolUse",
                    {"tool_name": "Read", "tool_input": {"file_path": big_read}, "session_id": "s-corrupt"},
                    repo_root=tmpdir,
                )
            self.assertEqual(rec_v.decision, "replace")
            self.assertTrue(any("LostBet" in line for line in cm.output))

    def test_boundary_exact_thresholds_lost_bet_and_matcher_invariants(self) -> None:
        """Boundary: exact 4096/16384 byte thresholds, exempt paths, LostBet bypass, and existing matchers preserved."""
        with tempfile.TemporaryDirectory() as tmpdir:
            v_exact_post = evaluate_context_guard_hook(
                "PostToolUse",
                {"tool_name": "Bash", "output": "a" * 4096, "session_id": "s-bnd"},
                repo_root=tmpdir,
            )
            self.assertEqual(v_exact_post.decision, "allow")

            v_over_post = evaluate_context_guard_hook(
                "PostToolUse",
                {"tool_name": "Bash", "output": "a" * 4097, "session_id": "s-bnd"},
                repo_root=tmpdir,
            )
            self.assertEqual(v_over_post.decision, "replace")

            exact_read_file = os.path.join(tmpdir, "exact_16k.txt")
            with open(exact_read_file, "wb") as fh:
                fh.write(b"b" * 16384)
            v_exact_read = evaluate_context_guard_hook(
                "PreToolUse",
                {"tool_name": "Read", "tool_input": {"file_path": exact_read_file}, "session_id": "s-bnd"},
                repo_root=tmpdir,
            )
            self.assertEqual(v_exact_read.decision, "allow")

            over_read_file = os.path.join(tmpdir, "over_16k.txt")
            with open(over_read_file, "wb") as fh:
                fh.write(b"c" * 16385)
            # Separate fresh directory where .synapse/ does not exist yet verifies makedirs + repo_root binding
            with tempfile.TemporaryDirectory() as fresh_root:
                fresh_big = os.path.join(fresh_root, "fresh_16k.txt")
                with open(fresh_big, "wb") as fh:
                    fh.write(b"c" * 16385)
                v_fresh = evaluate_context_guard_hook(
                    "PreToolUse",
                    {"tool_name": "Read", "tool_input": {"file_path": fresh_big}, "session_id": "s-fresh"},
                    repo_root=fresh_root,
                )
                self.assertEqual(v_fresh.decision, "replace")
                self.assertTrue(os.path.isfile(os.path.join(fresh_root, ".synapse", "lost_bet_state.json")))

            v_first = evaluate_context_guard_hook(
                "PreToolUse",
                {"tool_name": "Read", "tool_input": {"file_path": over_read_file}, "session_id": "s-bnd"},
                repo_root=tmpdir,
            )
            self.assertEqual(v_first.decision, "replace")
            self.assertFalse(v_first.lost_bet_bypass)
            self.assertTrue(os.path.isfile(os.path.join(tmpdir, ".synapse", "lost_bet_state.json")))

            v_ranged = evaluate_context_guard_hook(
                "PreToolUse",
                {"tool_name": "Read", "tool_input": {"file_path": over_read_file, "offset": 1, "limit": 20}, "session_id": "s-bnd"},
                repo_root=tmpdir,
            )
            self.assertEqual(v_ranged.decision, "allow")

            v_lost_bet = evaluate_context_guard_hook(
                "PreToolUse",
                {"tool_name": "Read", "tool_input": {"file_path": over_read_file}, "session_id": "s-bnd"},
                repo_root=tmpdir,
            )
            self.assertEqual(v_lost_bet.decision, "allow")
            self.assertTrue(v_lost_bet.lost_bet_bypass)

            exempt_dir = os.path.join(tmpdir, "standards")
            os.makedirs(exempt_dir, exist_ok=True)
            exempt_file = os.path.join(exempt_dir, "SKILL.md")
            with open(exempt_file, "wb") as fh:
                fh.write(b"s" * 20000)
            v_exempt = evaluate_context_guard_hook(
                "PreToolUse",
                {"tool_name": "Read", "tool_input": {"file_path": exempt_file}, "session_id": "s-bnd"},
                repo_root=tmpdir,
            )
            self.assertEqual(v_exempt.decision, "allow")

            std_guide = os.path.join(exempt_dir, "guide.md")
            with open(std_guide, "wb") as fh:
                fh.write(b"g" * 20000)
            v_std = evaluate_context_guard_hook(
                "PreToolUse",
                {"tool_name": "Read", "tool_input": {"file_path": std_guide}, "session_id": "s-bnd"},
                repo_root=tmpdir,
            )
            self.assertEqual(v_std.decision, "allow")

        cfg = build_claude_hooks_settings()
        self.assertEqual(cfg["hooks"]["PreToolUse"][0]["matcher"], "Bash")
        self.assertEqual(cfg["hooks"]["PostToolUse"][0]["matcher"], "Edit|Write|MultiEdit")

    def test_resilience_ide_adapters_spool_drain_and_cli_json(self) -> None:
        """Resilience & CLI: IDE_ADAPTER_TABLE covers all 10 IDEs, FIFO spool drain works, CLIs emit valid JSON."""
        expected_ides = {"claude", "codex", "gemini", "qwen", "copilot-cli", "vscode", "kiro", "zcode", "antigravity", "cursor"}
        self.assertTrue(expected_ides.issubset(set(IDE_ADAPTER_TABLE.keys())))

        with tempfile.TemporaryDirectory() as tmpdir:
            self.assertEqual(drain_spool(repo_root=tmpdir), 0)

            with mock.patch("tools.context.content_store.ContentStore.index_text", side_effect=sqlite3.OperationalError("database is locked")):
                evaluate_context_guard_hook(
                    "PostToolUse",
                    {"tool_name": "Bash", "output": "spool_drain_needle\n" * 400, "session_id": "s-cli"},
                    repo_root=tmpdir,
                )
            drained = drain_spool(repo_root=tmpdir)
            self.assertGreaterEqual(drained, 1)
            self.assertTrue(os.path.isfile(os.path.join(tmpdir, ".synapse", "context_store.db")))
            self.assertEqual(drain_spool(repo_root=tmpdir), 0)

            mem_db = os.path.join(tmpdir, "cli_mem.db")
            mem = QAMemoryOS(mem_db)
            mem.log_recall("toolerr", {"turn": 1, "summary": "cli_compaction_marker"}, session_id="s-cli")
            mem.close()

            qa_cli = os.path.join(WORKTREE_ROOT, "tools", "core", "qa_memory_os.py")
            proc_qa = run_cli_inprocess(
                [sys.executable, qa_cli, "compact-state", "--session", "s-cli", "--turn", "2", "--budget", "2048", "--db-path", mem_db, "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(proc_qa.returncode, 0, proc_qa.stderr)
            qa_json = json.loads(proc_qa.stdout)
            self.assertEqual(qa_json["session_id"], "s-cli")
            self.assertIn("<synapse_state", qa_json["state_xml"])

            hook_cli = os.path.join(WORKTREE_ROOT, "tools", "core", "agent_hooks.py")
            proc_hook = run_cli_inprocess(
                [sys.executable, hook_cli, "--context-guard-stdin", "--hook-event", "PostToolUse", "--repo-root", tmpdir, "--json"],
                input=json.dumps({"tool_name": "Bash", "output": "z" * 5000, "session_id": "s-cli"}),
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(proc_hook.returncode, 0, proc_hook.stderr)
            hook_json = json.loads(proc_hook.stdout)
            self.assertEqual(hook_json["decision"], "replace")

    def test_auto_hook_wiring_and_multi_ide_sync_all(self) -> None:
        """Auto-wiring: Claude settings wire 4 context hooks; sync_multi_ide_hooks supports all IDEs & preserves auto-updater."""
        from tools.core.agent_hooks import build_multi_ide_hooks, sync_multi_ide_hooks

        cfg = build_claude_hooks_settings(python_cmd="python")
        hooks = cfg["hooks"]
        self.assertEqual(hooks["PreToolUse"][0]["matcher"], "Bash")
        self.assertEqual(hooks["PostToolUse"][0]["matcher"], "Edit|Write|MultiEdit")
        self.assertTrue(any(h.get("matcher") == "Read|WebFetch" and "--hook-event PreToolUse" in json.dumps(h) for h in hooks["PreToolUse"]))
        self.assertTrue(any("--hook-event PostToolUse" in json.dumps(h) for h in hooks["PostToolUse"]))
        self.assertTrue(any(h.get("matcher") == "compact" and "--hook-event SessionStart" in json.dumps(h) for h in hooks.get("SessionStart", [])))
        self.assertTrue(any("--hook-event UserPromptSubmit" in json.dumps(h) for h in hooks.get("UserPromptSubmit", [])))

        bundle = build_multi_ide_hooks(python_cmd="python")
        for ide_meta in IDE_ADAPTER_TABLE.values():
            self.assertIn(ide_meta["manifest"], bundle.manifests)

        with tempfile.TemporaryDirectory() as tmpdir:
            ai_hooks = os.path.join(tmpdir, "ai-agents", "hooks", "hooks.json")
            os.makedirs(os.path.dirname(ai_hooks), exist_ok=True)
            with open(ai_hooks, "w", encoding="utf-8") as fh:
                json.dump({"synapse-auto-updater": {"enabled": True, "SessionStart": [{"type": "command", "command": "python session_start.py"}]}}, fh)

            drift = sync_multi_ide_hooks(repo_root=tmpdir, hosts=["all"], python_cmd="python")
            self.assertFalse(drift)
            for ide_meta in IDE_ADAPTER_TABLE.values():
                self.assertTrue(os.path.isfile(os.path.join(tmpdir, ide_meta["manifest"])))
            merged_ai = json.loads(open(ai_hooks, encoding="utf-8").read())
            self.assertIn("synapse-auto-updater", merged_ai)
            self.assertIn("synapse-lifecycle-guard", merged_ai)


if __name__ == "__main__":
    unittest.main()
