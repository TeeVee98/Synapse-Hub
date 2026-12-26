# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Scoped persistent `codex app-server --stdio` JSON-RPC session manager."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import hashlib
import json
import logging
import os
import queue
import re
import subprocess
import tempfile
import threading
import time
from typing import Any, Callable, Deque, Dict, List, Mapping, Optional, Tuple

_LOGGER = logging.getLogger(__name__)

MAX_RPC_LINE_BYTES: int = 1_048_576
MAX_EVENT_QUEUE_SIZE: int = 256
MAX_STDERR_LINES: int = 20

_STRIP_KEY_RE = re.compile(
    r"(?:_API_KEY$|_TOKEN$|^(?:OPENAI|ANTHROPIC|GEMINI|GOOGLE|DEEPSEEK|AZURE_OPENAI)_.*KEY$)",
    re.IGNORECASE,
)

SpawnFn = Callable[[List[str], str, Dict[str, str]], Any]


@dataclass(frozen=True)
class PlannerLease:
    """Immutable scoped lease binding one warm Codex session to profile, project, model, and grant."""

    scope_hash: str
    thread_id: str
    turn_id: str
    generation: int
    expires_ns: int


def compute_scope_hash(
    *,
    profile_id: str,
    project_id: str,
    model_id: str,
    grant_digest: str,
) -> str:
    """Compute a deterministic scope digest across all authorization dimensions."""
    raw = f"{profile_id}|{project_id}|{model_id}|{grant_digest}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def can_reuse_planner_lease(
    lease: Optional[PlannerLease],
    *,
    scope_hash: str,
    now_ns: int,
    expected_generation: Optional[int] = None,
) -> bool:
    """Return True iff lease matches scope, generation (when specified), and has not expired."""
    if lease is None or not scope_hash or lease.scope_hash != scope_hash:
        return False
    if int(now_ns) >= lease.expires_ns:
        return False
    if expected_generation is not None and lease.generation != int(expected_generation):
        return False
    return True


def build_stripped_codex_env(parent_env: Optional[Mapping[str, str]] = None) -> Dict[str, str]:
    """Strip API keys, tokens, and parent Codex session pipes while preserving CODEX_HOME."""
    source = os.environ if parent_env is None else parent_env
    cleaned: Dict[str, str] = {}
    for key, val in source.items():
        if _STRIP_KEY_RE.search(key):
            continue
        upper = key.upper()
        if upper.startswith("CODEX_") and upper != "CODEX_HOME":
            continue
        cleaned[str(key)] = str(val)
    return cleaned


def validate_handshake_restrictions(init_result: Mapping[str, object]) -> Tuple[bool, str]:
    """Verify server enforces read-only sandbox, zero delegated tools, and no approval bypass."""
    if init_result.get("delegated_tools") is True:
        return False, "delegated_tools_forbidden"
    if init_result.get("approval_bypass") is True:
        return False, "approval_bypass_forbidden"
    sandbox = str(init_result.get("sandbox") or "").strip().lower()
    if sandbox and sandbox != "read-only":
        return False, f"unsafe_sandbox:{sandbox}"
    return True, "ok"


def correlate_rpc_event(
    event: Mapping[str, object],
    *,
    expected_request_id: Optional[int] = None,
    expected_thread_id: str = "",
    expected_turn_id: str = "",
    expected_epoch: Optional[int] = None,
) -> bool:
    """Strictly verify request, thread, turn, and epoch fields before accepting an event."""
    if expected_request_id is not None and event.get("id") != expected_request_id:
        return False
    if expected_thread_id and str(event.get("thread_id") or "") != expected_thread_id:
        return False
    if expected_turn_id and str(event.get("turn_id") or "") != expected_turn_id:
        return False
    if expected_epoch is not None and event.get("epoch") != expected_epoch:
        return False
    return True


def should_fallback_to_exec(
    *,
    emitted_output: bool,
    provider_error: bool,
    cancelled: bool,
    quota_exhausted: bool,
) -> bool:
    """Allow one-shot `codex exec` fallback strictly before output; never on cancel/quota/post-output."""
    return bool(provider_error and not emitted_output and not cancelled and not quota_exhausted)


def _default_spawn(argv: List[str], cwd: str, env: Dict[str, str]) -> subprocess.Popen[str]:
    return subprocess.Popen(  # nosec B603
        argv,
        cwd=cwd,
        env=env,
        shell=False,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        start_new_session=True,
    )


class CodexAppServerSession:
    """Managed persistent stdio JSON-RPC session for `codex app-server --stdio`."""

    def __init__(
        self,
        *,
        binary_path: str,
        scope_hash: str,
        generation: int = 1,
        ttl_ns: int = 300_000_000_000,
        parent_env: Optional[Mapping[str, str]] = None,
        spawn_fn: Optional[SpawnFn] = None,
    ) -> None:
        self.binary_path = str(binary_path)
        self.scope_hash = str(scope_hash)
        self.generation = int(generation)
        self.ttl_ns = max(1, int(ttl_ns))
        self._env = build_stripped_codex_env(parent_env)
        self._spawn_fn: SpawnFn = spawn_fn or _default_spawn
        self._proc: Any = None
        self._tmp_dir: Optional[tempfile.TemporaryDirectory[str]] = None
        self._events: queue.Queue[Optional[Dict[str, Any]]] = queue.Queue(maxsize=MAX_EVENT_QUEUE_SIZE)
        self._stderr_tail: Deque[str] = deque(maxlen=MAX_STDERR_LINES)
        self._write_lock = threading.Lock()
        self._next_id = 1
        self._overflowed = False
        self.active_lease: Optional[PlannerLease] = None
        self.turn_count: int = 0
        self.last_bound_turn: Optional[Any] = None

    def _alloc_id(self) -> int:
        rid = self._next_id
        self._next_id += 1
        return rid

    def _reader_loop(self, proc: Any, q: "queue.Queue[Optional[Dict[str, Any]]]") -> None:
        try:
            stdout = getattr(proc, "stdout", None)
            if stdout is None:
                return
            while True:
                line = stdout.readline()
                if not line:
                    break
                if len(line.encode("utf-8", errors="replace")) > MAX_RPC_LINE_BYTES:
                    self._overflowed = True
                    break
                text = line.strip()
                if not text:
                    continue
                try:
                    msg = json.loads(text)
                except ValueError:
                    continue
                if not isinstance(msg, dict):
                    continue
                try:
                    q.put(msg, timeout=0.5)
                except queue.Full:
                    self._overflowed = True
                    break
        finally:
            try:
                q.put_nowait(None)
            except queue.Full:
                _LOGGER.debug("Codex event queue full while signalling EOF")

    def _stderr_loop(self, proc: Any) -> None:
        stderr = getattr(proc, "stderr", None)
        if stderr is None:
            return
        try:
            for line in stderr:
                text = line.strip()
                if text:
                    self._stderr_tail.append(text[:240])
        except OSError as exc:
            _LOGGER.debug("Codex stderr drain stopped: %s", exc)

    def _send(self, payload: Mapping[str, Any]) -> None:
        with self._write_lock:
            if self._proc is None or self._proc.stdin is None:
                raise RuntimeError("codex app-server is not running")
            self._proc.stdin.write(json.dumps(payload) + "\n")
            self._proc.stdin.flush()

    def _wait_reply(self, request_id: int, timeout_s: float) -> Optional[Dict[str, Any]]:
        deadline = time.monotonic() + max(0.1, float(timeout_s))
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or self._overflowed:
                return None
            try:
                msg = self._events.get(timeout=min(remaining, 0.2))
            except queue.Empty:
                continue
            if msg is None:
                return None
            if correlate_rpc_event(msg, expected_request_id=request_id):
                return msg

    def start_and_handshake(self, *, timeout_s: float = 15.0) -> PlannerLease:
        """Start isolated read-only app-server process and verify effective restrictions."""
        if not self.scope_hash:
            raise ValueError("scope_hash is required")
        self.close()
        self._overflowed = False
        self._stderr_tail.clear()
        self._events = queue.Queue(maxsize=MAX_EVENT_QUEUE_SIZE)
        self._tmp_dir = tempfile.TemporaryDirectory(prefix="synapse_codex_ro_")
        try:
            os.chmod(self._tmp_dir.name, 0o500)
        except OSError as exc:
            _LOGGER.debug("Could not mark codex temp cwd read-only: %s", exc)
        argv = [self.binary_path, "app-server", "--stdio"]
        proc = self._spawn_fn(argv, self._tmp_dir.name, dict(self._env))
        self._proc = proc
        threading.Thread(target=self._reader_loop, args=(proc, self._events), daemon=True).start()
        threading.Thread(target=self._stderr_loop, args=(proc,), daemon=True).start()

        rid = self._alloc_id()
        self._send(
            {
                "jsonrpc": "2.0",
                "id": rid,
                "method": "initialize",
                "params": {"clientInfo": {"name": "synapse-hub", "version": "1.0"}},
            }
        )
        reply = self._wait_reply(rid, timeout_s)
        if reply is None or "error" in reply:
            self.close()
            raise RuntimeError("codex app-server handshake failed or timed out")
        result = reply.get("result")
        if not isinstance(result, Mapping):
            self.close()
            raise RuntimeError("codex app-server handshake returned invalid result")
        ok, reason = validate_handshake_restrictions(result)
        if not ok:
            self.close()
            raise RuntimeError(f"codex app-server failed restriction check: {reason}")
        self._send({"jsonrpc": "2.0", "method": "initialized", "params": {}})
        thread_id = str(result.get("thread_id") or "")
        now_ns = time.monotonic_ns()
        self.active_lease = PlannerLease(
            scope_hash=self.scope_hash,
            thread_id=thread_id,
            turn_id="",
            generation=self.generation,
            expires_ns=now_ns + self.ttl_ns,
        )
        return self.active_lease

    def start(self, *, timeout_s: float = 15.0) -> PlannerLease:
        """Convenience alias for start_and_handshake."""
        return self.start_and_handshake(timeout_s=timeout_s)

    def run_turn(self, prompt: str, *, timeout_s: float = 30.0) -> Tuple[str, str]:
        """Execute one turn over the persistent stdio session without spawning a new process."""
        if self._proc is None or self.active_lease is None:
            raise RuntimeError("codex app-server session is not started")
        rid = self._alloc_id()
        self._send(
            {
                "jsonrpc": "2.0",
                "id": rid,
                "method": "turn/start",
                "params": {
                    "thread_id": self.active_lease.thread_id,
                    "prompt": str(prompt),
                },
            }
        )
        reply = self._wait_reply(rid, timeout_s)
        if reply is None or "error" in reply:
            self.cancel_turn(f"pending-{rid}", timeout_s=1.0)
            raise RuntimeError("codex app-server turn failed or timed out")
        res = reply.get("result")
        if not isinstance(res, Mapping):
            raise RuntimeError("codex app-server turn returned invalid result")
        turn_id = str(res.get("turn_id") or f"turn-{rid}")
        content = str(res.get("content") or "")
        self.turn_count += 1
        return turn_id, content

    def cancel_turn(self, turn_id: str, *, timeout_s: float = 2.0) -> bool:
        """Send turn/interrupt and close owned process if acknowledgement does not arrive."""
        if self._proc is None or self.active_lease is None:
            return False
        rid = self._alloc_id()
        try:
            self._send(
                {
                    "jsonrpc": "2.0",
                    "id": rid,
                    "method": "turn/interrupt",
                    "params": {
                        "thread_id": self.active_lease.thread_id,
                        "turn_id": str(turn_id),
                    },
                }
            )
        except OSError as exc:
            _LOGGER.debug("turn/interrupt send failed: %s", exc)
            self.close()
            return False
        reply = self._wait_reply(rid, timeout_s)
        if reply is None or "error" in reply:
            self.close()
            return False
        res = reply.get("result")
        if isinstance(res, Mapping) and res.get("interrupted") is True:
            return True
        self.close()
        return False

    def stderr_tail(self) -> Tuple[str, ...]:
        """Return bounded stderr tail captured from the owned process."""
        return tuple(self._stderr_tail)

    def close(self) -> None:
        """Terminate owned process and clean isolated read-only temp directory."""
        proc, self._proc = self._proc, None
        self.active_lease = None
        if proc is not None:
            try:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=1.0)
            except (OSError, subprocess.SubprocessError) as exc:
                _LOGGER.debug("codex terminate fallback to kill: %s", exc)
                try:
                    proc.kill()
                except OSError as kill_exc:
                    _LOGGER.debug("codex kill failed: %s", kill_exc)
        td, self._tmp_dir = self._tmp_dir, None
        if td is not None:
            try:
                os.chmod(td.name, 0o700)
            except OSError as exc:
                _LOGGER.debug("Could not restore temp dir mode before cleanup: %s", exc)
            try:
                td.cleanup()
            except OSError as exc:
                _LOGGER.debug("Temp dir cleanup deferred: %s", exc)
