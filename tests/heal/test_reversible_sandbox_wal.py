#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Unit tests for Write-Ahead Logging (WAL) and crash recovery in tools/reversible_sandbox.py
"""

import os
import json
import shutil
import tempfile
import unittest
from tools.heal.reversible_sandbox import (
    ExecutionSandbox,
)


class TestReversibleSandboxWAL(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="wal_test_")
        self.wal_path = os.path.join(self.temp_dir, "undo_wal.jsonl")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_record_mutation_persists_to_wal(self):
        sb = ExecutionSandbox(auto_rollback_on_exit=False, wal_path=self.wal_path)
        sb.record_mutation("DB_INSERT", "test_table", "DELETE FROM test_table WHERE id=1")
        sb.record_mutation("FS_WRITE", "test_file.txt", "FILE_DELETE:test_file.txt")

        self.assertTrue(os.path.exists(self.wal_path))
        with open(self.wal_path, "r", encoding="utf-8") as f:
            lines = [l.strip() for l in f if l.strip()]

        self.assertEqual(len(lines), 2)
        entry1 = json.loads(lines[0])
        self.assertEqual(entry1["action_type"], "DB_INSERT")
        self.assertEqual(entry1["undo_command"], "DELETE FROM test_table WHERE id=1")

    def test_rollback_all_clears_wal(self):
        sb = ExecutionSandbox(auto_rollback_on_exit=False, wal_path=self.wal_path)
        sb.record_mutation("STATE", "key", "NOOP")
        self.assertEqual(sb.stack_size(), 1)
        self.assertTrue(os.path.getsize(self.wal_path) > 0)

        sb.rollback_all(silent=True)
        self.assertEqual(sb.stack_size(), 0)
        # WAL file should be truncated to 0
        self.assertEqual(os.path.getsize(self.wal_path), 0)

    def test_recover_from_wal_after_crash(self):
        # Simulate a crash where the process died leaving unrolled actions in WAL
        tfile = os.path.join(self.temp_dir, "orphan_file.txt")
        with open(tfile, "w", encoding="utf-8") as f:
            f.write("orphan content")
        self.assertTrue(os.path.exists(tfile))

        # Write WAL entry directly simulating crashed process
        with open(self.wal_path, "w", encoding="utf-8") as f:
            f.write(json.dumps({
                "action_type": "FS_WRITE",
                "target_resource": tfile,
                "undo_command": f"FILE_DELETE:{tfile}",
                "metadata": {}
            }) + "\n")

        # Run recovery
        recovered = ExecutionSandbox.recover_from_wal(wal_path=self.wal_path, silent=True)
        self.assertEqual(len(recovered), 1)
        self.assertTrue(recovered[0]["success"])
        # File must be deleted by rollback
        self.assertFalse(os.path.exists(tfile))
        # WAL must be cleared
        self.assertEqual(os.path.getsize(self.wal_path), 0)

    def test_recover_empty_wal(self):
        res = ExecutionSandbox.recover_from_wal(wal_path=self.wal_path, silent=True)
        self.assertEqual(res, [])

    def test_active_sandboxes_tracked_and_rolled_back(self):
        from tools.heal.reversible_sandbox import rollback_all_active_sandboxes
        tfile = os.path.join(self.temp_dir, "multi_instance.tmp")
        with open(tfile, "w") as f:
            f.write("content")

        sb = ExecutionSandbox(auto_rollback_on_exit=False, wal_path=self.wal_path)
        sb.record_mutation("FS_WRITE", tfile, f"FILE_DELETE:{tfile}")
        self.assertEqual(sb.stack_size(), 1)

        # Trigger rollback across all active sandboxes
        rollback_all_active_sandboxes(silent=True)
        self.assertEqual(sb.stack_size(), 0)
        self.assertFalse(os.path.exists(tfile))

    def test_wal_append_only_positive_full_lifecycle_and_summary(self):
        """Positive: execute_stateful_action + rollback_all emit PREPARED -> COMMITTED -> ROLLING_BACK -> ROLLED_BACK."""
        import sys
        from tools.heal.reversible_sandbox import WalEntryState, get_wal_state_summary

        created = os.path.join(self.temp_dir, "created_by_fwd.txt")
        sb = ExecutionSandbox(
            auto_rollback_on_exit=False,
            wal_path=self.wal_path,
            compact_on_complete=False,
        )
        fwd_cmd = f'"{sys.executable}" -c "open(r\'{created}\', \'w\').write(\'ok\')"'
        ok = sb.execute_stateful_action("FS_WRITE", created, fwd_cmd, f"FILE_DELETE:{created}")
        self.assertTrue(ok)
        self.assertTrue(os.path.exists(created))

        # Before rollback: WAL has PREPARED and COMMITTED sharing the same action_id
        with open(self.wal_path, "r", encoding="utf-8") as fh:
            pre_records = [json.loads(line) for line in fh if line.strip()]
        self.assertEqual(
            [r["wal_state"] for r in pre_records],
            [WalEntryState.PREPARED.value, WalEntryState.COMMITTED.value],
        )
        self.assertEqual(pre_records[0]["action_id"], pre_records[1]["action_id"])
        self.assertTrue(bool(pre_records[0]["action_id"]))

        pre_summary = get_wal_state_summary(self.wal_path)
        self.assertEqual(pre_summary["total_actions"], 1)
        self.assertEqual(pre_summary["unresolved_count"], 1)
        self.assertEqual(pre_summary["state_envelope"]["current_state"], WalEntryState.COMMITTED.value)
        self.assertFalse(pre_summary["state_envelope"]["terminal"])

        results = sb.rollback_all(silent=True)
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]["success"])
        self.assertEqual(results[0]["wal_state"], WalEntryState.ROLLED_BACK.value)
        self.assertEqual(results[0]["state_envelope"]["current_state"], WalEntryState.ROLLED_BACK.value)
        self.assertIsNone(results[0]["state_envelope"]["blocked_reason"])
        self.assertTrue(results[0]["state_envelope"]["terminal"])
        self.assertFalse(os.path.exists(created))

        # Full append-only trail preserved because compact_on_complete=False
        with open(self.wal_path, "r", encoding="utf-8") as fh:
            all_records = [json.loads(line) for line in fh if line.strip()]
        self.assertEqual(
            [r["wal_state"] for r in all_records],
            [
                WalEntryState.PREPARED.value,
                WalEntryState.COMMITTED.value,
                WalEntryState.ROLLING_BACK.value,
                WalEntryState.ROLLED_BACK.value,
            ],
        )
        self.assertEqual(len({r["action_id"] for r in all_records}), 1)

        post_summary = get_wal_state_summary(self.wal_path)
        self.assertEqual(post_summary["total_actions"], 1)
        self.assertEqual(post_summary["unresolved_count"], 0)
        self.assertEqual(post_summary["rolled_back_count"], 1)
        self.assertEqual(post_summary["state_envelope"]["current_state"], WalEntryState.ROLLED_BACK.value)
        self.assertTrue(post_summary["state_envelope"]["terminal"])

    def test_wal_append_only_negative_mid_rollback_crash_and_aborted_forward(self):
        """Negative: Crash mid-rollback skips already ROLLED_BACK actions; failed forward records ABORTED."""
        import sys
        from tools.heal.reversible_sandbox import WalEntryState, get_wal_state_summary

        file_pending = os.path.join(self.temp_dir, "still_needs_undo.txt")
        file_already_done = os.path.join(self.temp_dir, "already_undone_marker.txt")
        with open(file_pending, "w", encoding="utf-8") as fh:
            fh.write("pending")
        with open(file_already_done, "w", encoding="utf-8") as fh:
            fh.write("must not be deleted again")

        # Simulate append-only WAL after crash mid-rollback: act-2 finished ROLLED_BACK, act-1 crashed in ROLLING_BACK
        wal_events = [
            {"action_id": "act-1", "action_type": "FS_WRITE", "target_resource": file_pending, "undo_command": f"FILE_DELETE:{file_pending}", "metadata": {}, "status": "COMMITTED", "wal_state": WalEntryState.COMMITTED.value},
            {"action_id": "act-2", "action_type": "FS_WRITE", "target_resource": file_already_done, "undo_command": f"FILE_DELETE:{file_already_done}", "metadata": {}, "status": "COMMITTED", "wal_state": WalEntryState.COMMITTED.value},
            {"action_id": "act-2", "action_type": "FS_WRITE", "target_resource": file_already_done, "undo_command": f"FILE_DELETE:{file_already_done}", "metadata": {}, "status": "ROLLING_BACK", "wal_state": WalEntryState.ROLLING_BACK.value},
            {"action_id": "act-2", "action_type": "FS_WRITE", "target_resource": file_already_done, "undo_command": f"FILE_DELETE:{file_already_done}", "metadata": {}, "status": "ROLLED_BACK", "wal_state": WalEntryState.ROLLED_BACK.value},
            {"action_id": "act-1", "action_type": "FS_WRITE", "target_resource": file_pending, "undo_command": f"FILE_DELETE:{file_pending}", "metadata": {}, "status": "ROLLING_BACK", "wal_state": WalEntryState.ROLLING_BACK.value},
        ]
        with open(self.wal_path, "w", encoding="utf-8") as fh:
            for ev in wal_events:
                fh.write(json.dumps(ev) + "\n")

        mid_summary = get_wal_state_summary(self.wal_path)
        self.assertEqual(mid_summary["total_actions"], 2)
        self.assertEqual(mid_summary["unresolved_count"], 1)
        self.assertEqual(mid_summary["rolled_back_count"], 1)
        self.assertEqual(mid_summary["state_envelope"]["current_state"], WalEntryState.ROLLING_BACK.value)
        self.assertIn("--recover", str(mid_summary["state_envelope"]["recommended_action"]))

        recovered = ExecutionSandbox.recover_from_wal(wal_path=self.wal_path, silent=True)
        self.assertEqual(len(recovered), 1)
        self.assertEqual(recovered[0]["target_resource"], file_pending)
        self.assertFalse(os.path.exists(file_pending))
        self.assertTrue(os.path.exists(file_already_done))

        # Failed forward command appends PREPARED -> ABORTED and is not recovered
        sb = ExecutionSandbox(auto_rollback_on_exit=False, wal_path=self.wal_path, compact_on_complete=False)
        fail_fwd = f'"{sys.executable}" -c "import sys; sys.exit(1)"'
        ok = sb.execute_stateful_action("FS_WRITE", "aborted.tmp", fail_fwd, "NOOP")
        self.assertFalse(ok)
        self.assertEqual(sb.stack_size(), 0)
        with open(self.wal_path, "r", encoding="utf-8") as fh:
            abort_records = [json.loads(line) for line in fh if line.strip()]
        self.assertEqual(
            [r["wal_state"] for r in abort_records],
            [WalEntryState.PREPARED.value, WalEntryState.ABORTED.value],
        )
        abort_summary = get_wal_state_summary(self.wal_path)
        self.assertEqual(abort_summary["aborted_count"], 1)
        self.assertEqual(abort_summary["state_envelope"]["current_state"], WalEntryState.ABORTED.value)
        self.assertTrue(abort_summary["state_envelope"]["terminal"])
        self.assertEqual(ExecutionSandbox.recover_from_wal(wal_path=self.wal_path, silent=True), [])

    def test_wal_append_only_boundary_empty_corrupt_and_failed_state(self):
        """Boundary: Empty WAL, corrupt JSON lines, and ROLLBACK_FAILED preserve legacy FAILED + envelope."""
        import contextlib
        import io
        import sys
        from tools.heal.reversible_sandbox import WalEntryState, get_wal_state_summary

        missing_err = io.StringIO()
        with contextlib.redirect_stderr(missing_err):
            missing_summary = get_wal_state_summary(os.path.join(self.temp_dir, "missing.jsonl"))
        self.assertEqual(missing_summary["total_actions"], 0)
        self.assertEqual(missing_summary["unresolved_count"], 0)
        self.assertEqual(missing_summary["state_envelope"]["current_state"], "IDLE")
        self.assertTrue(missing_summary["state_envelope"]["terminal"])
        self.assertEqual(missing_err.getvalue(), "")

        # OSError during WAL read triggers stderr notice safely
        import unittest.mock as mock
        unreadable_wal = os.path.join(self.temp_dir, "unreadable.jsonl")
        with open(unreadable_wal, "w", encoding="utf-8") as fh:
            fh.write("{}\n")
        dir_err = io.StringIO()
        with contextlib.redirect_stderr(dir_err):
            with mock.patch("builtins.open", side_effect=OSError("disk read failed")):
                dir_summary = get_wal_state_summary(unreadable_wal)
        self.assertEqual(dir_summary["total_actions"], 0)
        self.assertIn("Failed to read WAL journal", dir_err.getvalue())

        # Non-failed state never leaks blocked_reason even if an error string is passed
        from tools.heal.reversible_sandbox import _build_wal_envelope
        clean_env = _build_wal_envelope(WalEntryState.COMMITTED.value, error="non-fatal note")
        self.assertIsNone(clean_env["blocked_reason"])

        empty_existing = os.path.join(self.temp_dir, "empty_existing.jsonl")
        with open(empty_existing, "w", encoding="utf-8") as fh:
            fh.write("")
        empty_summary = get_wal_state_summary(empty_existing)
        self.assertEqual(empty_summary["total_actions"], 0)
        self.assertEqual(empty_summary["state_envelope"]["current_state"], "IDLE")

        # Corrupt line + valid legacy entry without action_id
        with open(self.wal_path, "w", encoding="utf-8") as fh:
            fh.write("{corrupt-json\n")
            fh.write(json.dumps({"action_type": "LEGACY", "target_resource": "r1", "undo_command": "NOOP", "status": "PENDING"}) + "\n")
        err_buf = io.StringIO()
        with contextlib.redirect_stderr(err_buf):
            corrupt_summary = get_wal_state_summary(self.wal_path)
        self.assertEqual(corrupt_summary["total_actions"], 1)
        self.assertEqual(corrupt_summary["unresolved_count"], 1)
        self.assertIn("Failed to parse WAL line", err_buf.getvalue())

        # Failed rollback produces both legacy status=FAILED and wal_state=ROLLBACK_FAILED
        fail_wal = os.path.join(self.temp_dir, "fail_wal.jsonl")
        sb = ExecutionSandbox(auto_rollback_on_exit=False, wal_path=fail_wal, compact_on_complete=True)
        fail_cmd = f'"{sys.executable}" -c "import sys; sys.exit(1)"'
        sb.record_mutation("DB_MUTATION", "orders", fail_cmd)
        results = sb.rollback_all(silent=True)
        self.assertFalse(results[0]["success"])
        self.assertEqual(results[0]["wal_state"], WalEntryState.ROLLBACK_FAILED.value)
        self.assertEqual(results[0]["state_envelope"]["current_state"], WalEntryState.ROLLBACK_FAILED.value)
        self.assertIsNotNone(results[0]["state_envelope"]["blocked_reason"])
        with open(fail_wal, "r", encoding="utf-8") as fh:
            persisted = [json.loads(line) for line in fh if line.strip()]
        self.assertEqual(len(persisted), 1)
        self.assertEqual(persisted[0]["status"], "FAILED")
        self.assertEqual(persisted[0]["wal_state"], WalEntryState.ROLLBACK_FAILED.value)
        fail_summary = get_wal_state_summary(fail_wal)
        self.assertEqual(fail_summary["failed_count"], 1)
        self.assertEqual(fail_summary["state_envelope"]["current_state"], WalEntryState.ROLLBACK_FAILED.value)
        self.assertIsNotNone(fail_summary["state_envelope"]["blocked_reason"])

    def test_wal_resilience_cli_status_and_recover(self):
        """CLI/Resilience: main(--recover) and main(--status) run cleanly with exit code 0."""
        from tools.heal import reversible_sandbox

        rc_status = reversible_sandbox.main(["--status"])
        self.assertEqual(rc_status, 0)
        rc_recover = reversible_sandbox.main(["--recover"])
        self.assertEqual(rc_recover, 0)


if __name__ == "__main__":
    unittest.main()
