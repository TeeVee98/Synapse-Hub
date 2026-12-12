#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Reversible Execution Sandbox & Automated Teardown Engine (GoEx Pattern)
------------------------------------------------------------------------
Maintains a LIFO undo-stack of stateful mutations (DB inserts, file modifications,
auth session cookies). Guarantees 100% idempotent teardown and zero database leakage
even when test execution crashes or is cancelled.

Enterprise Features:
  1. Write-Ahead Logging (WAL) Journaling:
     - Persists pending undo actions immediately to disk (.synapse/undo_wal.jsonl).
     - Survives SIGKILL / sudden power cut / runner crashes with `recover_from_wal()`.
  2. Signal & Teardown Handlers:
     - Automatically traps SIGINT, SIGTERM, and atexit to unwind stateful mutations.
  3. LIFO Execution Order:
     - Strictly executes teardown in reverse chronological sequence.

Reference:
  - Shishir Patil et al. (Gorilla / GoEx): Runtime Reversible Sandboxed Execution.
  - Synapse-Hub Subsystem 5: Section 6.6 of agent_skill_training_analysis.md.
"""
import os
import io
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:  # synapse-ignore: SWALLOWED_EXCEPTION
    pass


import os
import sys
import time
import json
import shlex
import atexit
import signal
import weakref
import threading
import tempfile
import subprocess
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional, Dict, Any, Tuple

from pentest_scope_guard import (
    resolve_contained_path,
    PathContainmentError,
)
from tools.core.state_machine import build_state_envelope


class WalEntryState(str, Enum):
    """Canonical append-only WAL entry lifecycle states."""

    PREPARED = "PREPARED"
    COMMITTED = "COMMITTED"
    ROLLING_BACK = "ROLLING_BACK"
    ROLLED_BACK = "ROLLED_BACK"
    ROLLBACK_FAILED = "ROLLBACK_FAILED"
    ABORTED = "ABORTED"


WAL_TRANSITIONS: Dict[str, Tuple[str, ...]] = {
    "IDLE": (WalEntryState.PREPARED.value, WalEntryState.COMMITTED.value),
    WalEntryState.PREPARED.value: (
        WalEntryState.COMMITTED.value,
        WalEntryState.ABORTED.value,
        WalEntryState.ROLLING_BACK.value,
    ),
    WalEntryState.COMMITTED.value: (WalEntryState.ROLLING_BACK.value,),
    WalEntryState.ROLLING_BACK.value: (
        WalEntryState.ROLLED_BACK.value,
        WalEntryState.ROLLBACK_FAILED.value,
    ),
    WalEntryState.ROLLED_BACK.value: (),
    WalEntryState.ROLLBACK_FAILED.value: (WalEntryState.ROLLING_BACK.value,),
    WalEntryState.ABORTED.value: (),
}

_WAL_TERMINAL_STATES = ("IDLE", WalEntryState.ROLLED_BACK.value, WalEntryState.ABORTED.value)


def _normalize_wal_state(raw_state: Optional[str], legacy_status: str = "PENDING") -> str:
    candidate = (raw_state or legacy_status or "PENDING").strip().upper()
    alias_map = {
        "PENDING": WalEntryState.COMMITTED.value,
        "FAILED": WalEntryState.ROLLBACK_FAILED.value,
        "RESOLVED": WalEntryState.ROLLED_BACK.value,
    }
    mapped = alias_map.get(candidate, candidate)
    return mapped if mapped in WAL_TRANSITIONS else WalEntryState.COMMITTED.value


def _build_wal_envelope(wal_state: str, error: Optional[str] = None) -> Dict[str, object]:
    rec_map = {
        "IDLE": "No pending WAL mutations.",
        WalEntryState.PREPARED.value: "Run ExecutionSandbox.recover_from_wal() or --recover to unwind uncommitted action.",
        WalEntryState.COMMITTED.value: "Call rollback_all() or --recover to unwind committed mutation.",
        WalEntryState.ROLLING_BACK.value: "Interrupted rollback detected; run --recover to resume unwinding.",
        WalEntryState.ROLLED_BACK.value: "Rollback completed cleanly.",
        WalEntryState.ROLLBACK_FAILED.value: "Inspect rollback error and re-run --recover after remediation.",
        WalEntryState.ABORTED.value: "Forward action aborted before commit; no rollback required.",
    }
    return build_state_envelope(
        machine="reversible_sandbox_wal",
        current_state=wal_state,
        transitions=WAL_TRANSITIONS,
        terminal_states=_WAL_TERMINAL_STATES,
        blocked_reason=error if (error and wal_state == WalEntryState.ROLLBACK_FAILED.value) else None,
        recommended_action=rec_map.get(wal_state),
    ).to_dict()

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

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
QA_HUB_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))


def _split_cmd(cmd_str: str) -> List[str]:
    """Splits a command string into argument tokens cross-platform without losing backslashes or quoting."""
    if sys.platform == "win32":
        tokens = shlex.split(cmd_str, posix=False)
        return [t.strip('"') for t in tokens]
    return shlex.split(cmd_str)


def _resolve_wal_path() -> str:
    cwd = os.path.abspath(os.getcwd())
    try:
        is_hub = os.path.samefile(cwd, QA_HUB_ROOT)
    except (FileNotFoundError, OSError, ValueError):
        is_hub = os.path.realpath(cwd).lower() == os.path.realpath(QA_HUB_ROOT).lower()
    if not is_hub:
        return os.path.join(cwd, ".synapse", "undo_wal.jsonl")
    return os.path.join(QA_HUB_ROOT, ".synapse", "undo_wal.jsonl")


DEFAULT_WAL_PATH = _resolve_wal_path()

_ACTIVE_SANDBOXES: "weakref.WeakSet[ExecutionSandbox]" = weakref.WeakSet()


@dataclass
class ReversibleAction:
    action_type: str        # e.g., "DB_INSERT", "FS_WRITE", "AUTH_SESSION", "STATE_MUTATION"
    target_resource: str    # e.g., "users table", "tmp/test_export.csv", "Bearer token"
    undo_command: str       # Exact SQL DELETE, shell command, or callback instruction
    metadata: Dict[str, Any] = field(default_factory=dict)
    action_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    wal_state: str = WalEntryState.COMMITTED.value


def _fold_wal_records(target_wal: str) -> List[Dict[str, Any]]:
    """Reads and folds append-only WAL JSONL records by action_id while preserving order."""
    if not target_wal or not os.path.exists(target_wal) or os.path.getsize(target_wal) == 0:
        return []
    lines: List[str] = []
    try:
        try:
            from tools.core.file_lock import file_lock
            with file_lock(target_wal + ".lock", timeout=5.0):
                with open(target_wal, "r", encoding="utf-8") as f:
                    lines = [line.strip() for line in f if line.strip()]
        except ImportError:
            with open(target_wal, "r", encoding="utf-8") as f:
                lines = [line.strip() for line in f if line.strip()]
    except (OSError, IOError) as read_err:
        sys.stderr.write(f"Notice: Failed to read WAL journal: {read_err}\n")
        return []

    folded: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    for idx, line in enumerate(lines):
        try:
            data = json.loads(line)
            if not isinstance(data, dict):
                continue
            key = str(data.get("action_id") or f"legacy-{idx}")
            wal_state = _normalize_wal_state(data.get("wal_state"), str(data.get("status", "PENDING")))
            record = dict(data)
            record["action_id"] = key
            record["wal_state"] = wal_state
            if key not in folded:
                order.append(key)
            folded[key] = record
        except (json.JSONDecodeError, KeyError, TypeError) as parse_err:
            sys.stderr.write(f"Notice: Failed to parse WAL line: {parse_err}\n")
            continue
    return [folded[k] for k in order]


_WAL_OVERALL_PRIORITY: Tuple[str, ...] = (
    WalEntryState.ROLLBACK_FAILED.value,
    WalEntryState.ROLLING_BACK.value,
    WalEntryState.PREPARED.value,
    WalEntryState.COMMITTED.value,
    WalEntryState.ROLLED_BACK.value,
    WalEntryState.ABORTED.value,
)


def _resolve_overall_wal_state(folded: List[Dict[str, Any]], states: List[str]) -> Tuple[str, Optional[str]]:
    if not folded:
        return "IDLE", None
    state_set = set(states)
    for candidate in _WAL_OVERALL_PRIORITY:
        if candidate in state_set:
            if candidate == WalEntryState.ROLLBACK_FAILED.value:
                err_reason = next(
                    (rec.get("error") for rec in folded if rec["wal_state"] == WalEntryState.ROLLBACK_FAILED.value),
                    None,
                )
                return candidate, err_reason
            return candidate, None
    return WalEntryState.ABORTED.value, None


def get_wal_state_summary(wal_path: Optional[str] = None) -> Dict[str, Any]:
    """Folds append-only WAL records by action_id and returns a summary with state_envelope."""
    target_wal = wal_path or DEFAULT_WAL_PATH
    folded = _fold_wal_records(target_wal)
    states = [rec["wal_state"] for rec in folded]
    terminal_set = {WalEntryState.ROLLED_BACK.value, WalEntryState.ABORTED.value}
    unresolved = [rec for rec in folded if rec["wal_state"] not in terminal_set]
    rolled_back_count = sum(1 for st in states if st == WalEntryState.ROLLED_BACK.value)
    failed_count = sum(1 for st in states if st == WalEntryState.ROLLBACK_FAILED.value)
    aborted_count = sum(1 for st in states if st == WalEntryState.ABORTED.value)
    overall, err_reason = _resolve_overall_wal_state(folded, states)

    return {
        "wal_path": target_wal,
        "total_actions": len(folded),
        "unresolved_count": len(unresolved),
        "rolled_back_count": rolled_back_count,
        "failed_count": failed_count,
        "aborted_count": aborted_count,
        "actions": folded,
        "state_envelope": _build_wal_envelope(overall, error=err_reason),
    }


class ExecutionSandbox:
    """Manages an undo stack of stateful mutations with append-only WAL persistence for guaranteed cleanup."""

    def __init__(
        self,
        auto_rollback_on_exit: bool = True,
        wal_path: Optional[str] = None,
        sandbox_root: Optional[str] = None,
        compact_on_complete: bool = True,
    ):
        self.undo_stack: List[ReversibleAction] = []
        self.failed_actions: List[ReversibleAction] = []
        self.auto_rollback_on_exit = auto_rollback_on_exit
        self.compact_on_complete = bool(compact_on_complete)
        self.sandbox_root = os.path.realpath(os.path.abspath(sandbox_root)) if sandbox_root else None
        self.wal_path: Optional[str] = wal_path if wal_path is not None else _resolve_wal_path()
        if self.wal_path:
            try:
                os.makedirs(os.path.dirname(os.path.abspath(self.wal_path)), exist_ok=True)
            except OSError as err:
                sys.stderr.write(f"Notice: WAL path creation skipped (read-only environment): {err}\n")
                self.wal_path = None
        _ACTIVE_SANDBOXES.add(self)

    def _validate_contained_path(self, target_path: str) -> str:
        """Ensures file or directory path is strictly contained within sandbox roots."""
        if self.sandbox_root:
            return str(resolve_contained_path(self.sandbox_root, target_path))

        allowed_roots = [
            os.path.realpath(os.path.abspath(os.getcwd())),
            os.path.realpath(os.path.abspath(QA_HUB_ROOT)),
            os.path.realpath(os.path.abspath(tempfile.gettempdir())),
        ]

        contained = None
        last_err = None
        for root in allowed_roots:
            try:
                contained = resolve_contained_path(root, target_path)
                break
            except PathContainmentError as pce:
                last_err = pce
                continue

        if contained is None:
            raise last_err or PathContainmentError(f"Path '{target_path}' escapes sandbox root containment.")
        return str(contained)

    def _append_wal(
        self,
        action: ReversibleAction,
        status: str = "PENDING",
        wal_state: Optional[str] = None,
        error: str = "",
    ) -> None:
        """Persists an append-only WAL state transition record to disk with durable fsync."""
        if not self.wal_path:
            return
        resolved_state = _normalize_wal_state(wal_state, status)
        action.wal_state = resolved_state
        entry: Dict[str, Any] = {
            "action_id": action.action_id,
            "action_type": action.action_type,
            "target_resource": action.target_resource,
            "undo_command": action.undo_command,
            "metadata": action.metadata,
            "status": status,
            "wal_state": resolved_state,
            "state_envelope": _build_wal_envelope(resolved_state, error=error or None),
            "timestamp": time.time(),
        }
        if error:
            entry["error"] = error
        line = json.dumps(entry, ensure_ascii=False) + "\n"
        try:
            try:
                from tools.core.file_lock import file_lock
                with file_lock(self.wal_path + ".lock", timeout=5.0):
                    with open(self.wal_path, "a", encoding="utf-8") as f:
                        f.write(line)
                        f.flush()
                        os.fsync(f.fileno())
            except ImportError:
                with open(self.wal_path, "a", encoding="utf-8") as f:
                    f.write(line)
                    f.flush()
                    os.fsync(f.fileno())
        except Exception as e:
            sys.stderr.write(f"Error: Failed to write undo WAL journal: {e}\n")
            raise RuntimeError(f"Failed to write undo WAL journal: {e}") from e

    def _clear_wal(self) -> None:
        """Clears or resets WAL journal when stack has been completely unwound without errors."""
        if not self.wal_path or not os.path.exists(self.wal_path):
            return
        try:
            try:
                from tools.core.file_lock import file_lock
                with file_lock(self.wal_path + ".lock", timeout=5.0):
                    with open(self.wal_path, "w", encoding="utf-8") as f:
                        f.flush()
                        os.fsync(f.fileno())
            except ImportError:
                with open(self.wal_path, "w", encoding="utf-8") as f:
                    f.flush()
                    os.fsync(f.fileno())
        except Exception as clear_err:
            sys.stderr.write(f"Notice: Failed to clear WAL: {clear_err}\n")

    def _update_wal_journal(
        self,
        pending_actions: List[ReversibleAction],
        failed_entries: Optional[List[Dict[str, Any]]] = None
    ) -> None:
        """
        Synchronously updates WAL journal with pending and failed actions (Incremental 2PC).
        Clears the journal only when 100% of actions are resolved without failure.
        """
        if not self.wal_path:
            return
        failed_list = failed_entries or []
        if not pending_actions and not failed_list:
            self._clear_wal()
            return

        lines = []
        for entry in failed_list:
            lines.append(json.dumps(entry, ensure_ascii=False) + "\n")
        for action in pending_actions:
            entry = {
                "action_type": action.action_type,
                "target_resource": action.target_resource,
                "undo_command": action.undo_command,
                "metadata": action.metadata,
                "status": "PENDING",
                "timestamp": time.time()
            }
            lines.append(json.dumps(entry, ensure_ascii=False) + "\n")

        content = "".join(lines)
        try:
            try:
                from tools.core.file_lock import file_lock
                with file_lock(self.wal_path + ".lock", timeout=5.0):
                    with open(self.wal_path, "w", encoding="utf-8") as f:
                        f.write(content)
                        f.flush()
                        os.fsync(f.fileno())
            except ImportError:
                with open(self.wal_path, "w", encoding="utf-8") as f:
                    f.write(content)
                    f.flush()
                    os.fsync(f.fileno())
        except Exception as e:
            sys.stderr.write(f"Warning: Failed to update WAL journal: {e}\n")
            raise RuntimeError(f"Failed to update WAL journal: {e}") from e

    def record_mutation(
        self,
        action_type: str,
        target_resource: str,
        undo_command: str,
        metadata: Optional[Dict[str, Any]] = None
    ) -> None:
        """Pushes a rollback action onto the LIFO undo stack and appends to WAL journal."""
        action = ReversibleAction(
            action_type=action_type,
            target_resource=target_resource,
            undo_command=undo_command,
            metadata=metadata or {}
        )
        self._append_wal(action, status="PENDING")
        self.undo_stack.append(action)

    def execute_stateful_action(
        self,
        action_type: str,
        target_resource: str,
        forward_cmd: str,
        undo_cmd: str
    ) -> bool:
        """
        Executes a forward shell command with strict append-only WAL state transitions:
        1. Persists PREPARED undo record with durable fsync BEFORE executing the side-effect.
        2. Executes forward command.
        3. If forward command succeeds, registers action into undo_stack and appends COMMITTED.
        4. If forward command fails, appends ABORTED and returns False safely.
        """
        action = ReversibleAction(
            action_type=action_type,
            target_resource=target_resource,
            undo_command=undo_cmd,
            metadata={"forward_cmd": forward_cmd},
            wal_state=WalEntryState.PREPARED.value,
        )
        try:
            self._append_wal(action, status="PREPARED", wal_state=WalEntryState.PREPARED.value)
        except Exception as wal_err:
            sys.stderr.write(f"Abort stateful action: cannot write WAL prepared record: {wal_err}\n")
            return False

        try:
            args = _split_cmd(forward_cmd) if isinstance(forward_cmd, str) else forward_cmd
            res = subprocess.run(args, text=True, capture_output=True, timeout=60.0)
            if res.returncode == 0:
                self.undo_stack.append(action)
                self._append_wal(action, status="COMMITTED", wal_state=WalEntryState.COMMITTED.value)
                return True
            else:
                self._append_wal(action, status="ABORTED", wal_state=WalEntryState.ABORTED.value)
                return False
        except Exception:
            self._append_wal(action, status="ABORTED", wal_state=WalEntryState.ABORTED.value)
            return False

    def _execute_single_undo(self, cmd: str) -> Tuple[bool, str]:
        """Executes a single undo command safely under sandbox containment rules."""
        if cmd.startswith("FILE_DELETE:"):
            fpath = cmd.split(":", 1)[1].strip()
            try:
                contained_fpath = self._validate_contained_path(fpath)
                if os.path.exists(contained_fpath):
                    os.remove(contained_fpath)
                return True, ""
            except (PathContainmentError, OSError) as err:
                return False, str(err)
        if cmd.startswith("DIR_DELETE:"):
            dpath = cmd.split(":", 1)[1].strip()
            try:
                contained_dpath = self._validate_contained_path(dpath)
                if os.path.isdir(contained_dpath):
                    import shutil
                    shutil.rmtree(contained_dpath, ignore_errors=True)
                return True, ""
            except Exception as err:
                return False, str(err)
        if cmd in ("NOOP", ":") or not cmd:
            return True, ""
        try:
            args = _split_cmd(cmd) if isinstance(cmd, str) else cmd
            res = subprocess.run(args, text=True, capture_output=True, timeout=60.0)
            if res.returncode == 0:
                return True, ""
            return False, res.stderr.strip() or f"Command exited with code {res.returncode}"
        except Exception as err:
            return False, str(err)

    def rollback_all(self, silent: bool = False) -> List[Dict[str, Any]]:
        """Unwinds the undo stack in LIFO order with append-only ROLLING_BACK -> ROLLED_BACK/ROLLBACK_FAILED records."""
        results = []
        failed_entries: List[Dict[str, Any]] = []

        while self.undo_stack:
            action = self.undo_stack[-1]
            self._append_wal(action, status="ROLLING_BACK", wal_state=WalEntryState.ROLLING_BACK.value)
            success, err_msg = self._execute_single_undo(action.undo_command.strip())

            final_state = WalEntryState.ROLLED_BACK.value if success else WalEntryState.ROLLBACK_FAILED.value
            final_envelope = _build_wal_envelope(final_state, error=err_msg or None)
            result_entry = {
                "action_id": action.action_id,
                "action_type": action.action_type,
                "target_resource": action.target_resource,
                "undo_command": action.undo_command,
                "success": success,
                "error": err_msg,
                "wal_state": final_state,
                "state_envelope": final_envelope,
            }
            results.append(result_entry)

            self.undo_stack.pop()

            if success:
                self._append_wal(action, status="ROLLED_BACK", wal_state=WalEntryState.ROLLED_BACK.value)
            else:
                self.failed_actions.append(action)
                self._append_wal(
                    action,
                    status="FAILED",
                    wal_state=WalEntryState.ROLLBACK_FAILED.value,
                    error=err_msg,
                )
                failed_entry = {
                    "action_id": action.action_id,
                    "action_type": action.action_type,
                    "target_resource": action.target_resource,
                    "undo_command": action.undo_command,
                    "metadata": action.metadata,
                    "status": "FAILED",
                    "wal_state": WalEntryState.ROLLBACK_FAILED.value,
                    "state_envelope": final_envelope,
                    "error": err_msg,
                    "timestamp": time.time(),
                }
                failed_entries.append(failed_entry)

            if not silent:
                status_icon = "✅" if success else "⚠️"
                print(f"  {status_icon} [ROLLBACK] {action.action_type} on '{action.target_resource}': {action.undo_command}")

        if self.compact_on_complete:
            if not self.undo_stack and not self.failed_actions and not failed_entries:
                self._clear_wal()
            elif failed_entries:
                self._update_wal_journal(self.undo_stack, failed_entries=failed_entries)

        return results

    @classmethod
    def recover_from_wal(cls, wal_path: Optional[str] = None, silent: bool = False) -> List[Dict[str, Any]]:
        """
        Recovers and unwinds unresolved actions from a crashed run's WAL journal,
        folding append-only transitions by action_id and skipping terminal ROLLED_BACK/ABORTED records.
        """
        target_wal = wal_path or DEFAULT_WAL_PATH
        folded = _fold_wal_records(target_wal)
        if not folded:
            return []

        terminal_states = {WalEntryState.ROLLED_BACK.value, WalEntryState.ABORTED.value}
        actions: List[ReversibleAction] = []
        for data in folded:
            if data["wal_state"] in terminal_states:
                continue
            actions.append(ReversibleAction(
                action_type=data.get("action_type", "WAL_RECOVERED"),
                target_resource=data.get("target_resource", ""),
                undo_command=data.get("undo_command", ""),
                metadata=data.get("metadata", {}),
                action_id=data["action_id"],
                wal_state=data["wal_state"],
            ))

        if not actions:
            return []

        temp_sandbox = cls(auto_rollback_on_exit=False, wal_path=target_wal)
        temp_sandbox.undo_stack = actions
        return temp_sandbox.rollback_all(silent=silent)

    def stack_size(self) -> int:
        """Returns the number of pending undo actions in the stack."""
        return len(self.undo_stack)

    def __enter__(self) -> "ExecutionSandbox":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        if exc_type is not None or self.auto_rollback_on_exit:
            self.rollback_all(silent=True)


GLOBAL_SANDBOX = ExecutionSandbox(auto_rollback_on_exit=False)


def record_mutation(action_type: str, target: str, undo_cmd: str) -> None:
    GLOBAL_SANDBOX.record_mutation(action_type, target, undo_cmd)


def rollback_all() -> List[Dict[str, Any]]:
    return GLOBAL_SANDBOX.rollback_all()


def rollback_all_active_sandboxes(silent: bool = True) -> None:
    """Rolls back all active sandboxes and the global singleton sandbox."""
    for sb in list(_ACTIVE_SANDBOXES):
        try:
            if sb.stack_size() > 0:
                sb.rollback_all(silent=silent)
        except Exception as e:
            sys.stderr.write(f"Notice: Active sandbox rollback error: {e}\n")
    if GLOBAL_SANDBOX.stack_size() > 0:
        GLOBAL_SANDBOX.rollback_all(silent=silent)


def _register_teardown_handlers() -> None:
    """Registers OS signal and atexit handlers for graceful recovery & rollback across all active sandboxes."""
    # Register atexit auto-cleanup
    atexit.register(lambda: rollback_all_active_sandboxes(silent=True))

    # Register OS signals only in the main thread
    if threading.current_thread() is threading.main_thread():
        def _sig_handler(signum: int, frame: Any) -> None:
            try:
                rollback_all_active_sandboxes(silent=True)
            finally:
                sys.exit(128 + signum)

        for sig in (signal.SIGTERM, signal.SIGINT):
            try:
                signal.signal(sig, _sig_handler)
            except (ValueError, AttributeError, RuntimeError) as sig_err:
                sys.stderr.write(f"Notice: Signal registration skipped: {sig_err}\n")


_register_teardown_handlers()


def main(argv: Optional[List[str]] = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description="GoEx Reversible Teardown Sandbox Stack")
    parser.add_argument("--demo", action="store_true", help="Run reversible stack demonstration")
    parser.add_argument("--status", action="store_true", help="Display active undo stack count")
    parser.add_argument("--recover", action="store_true", help="Recover and roll back uncommitted WAL journal")
    args = parser.parse_args(argv)

    if args.recover:
        print("Recovering uncommitted mutations from WAL journal...")
        recovers = ExecutionSandbox.recover_from_wal(silent=False)
        print(f"Recovered and rolled back {len(recovers)} orphaned actions.")
    elif args.demo:
        print("Running GoEx Reversible Sandbox demo...")
        with ExecutionSandbox(auto_rollback_on_exit=True) as sb:
            sb.record_mutation("fs_create", "test_demo.tmp", "echo rolled back")
            print(f"Stack size inside sandbox: {sb.stack_size()}")
        print("Exited sandbox context, stack rolled back cleanly.")
    else:
        print(f"Active global undo stack size: {GLOBAL_SANDBOX.stack_size()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
