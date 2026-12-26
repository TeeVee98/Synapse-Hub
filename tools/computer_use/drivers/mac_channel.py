# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Private bounded stdin/stdout framed channel for the macOS LiveHelper child process."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import hashlib
import json
import logging
from pathlib import Path
import subprocess
import threading
from typing import Any, Callable, Deque, Dict, Optional, Set, Tuple

_LOGGER = logging.getLogger(__name__)

PROTOCOL_VERSION = 1
MAX_CONTROL_BYTES = 65536
MAX_CROP_BYTES = 4194304
MAX_PENDING_INPUT = 1
MAX_IMAGE_BUFFERS = 2
MAX_COALESCED_STATUS = 128

ALLOWED_OPERATIONS = frozenset({
    "handshake",
    "ping",
    "stop",
    "action",
    "latest_frame",
    "audio",
    "panel",
    "observe_ax",
})

REQUIRED_ENVELOPE_KEYS = ("version", "run_id", "epoch", "sequence", "operation", "request_id")


@dataclass(frozen=True)
class NativeSessionProof:
    """Immutable verification proof for one LiveHelper process lifecycle."""

    helper_hash: str
    pid: int
    verified: bool
    transport: str = "native_helper"
    capabilities: Tuple[str, ...] = ()


@dataclass(frozen=True)
class PortableHelper:
    """Immutable compatibility descriptor for a Studio-independent native Mac helper."""

    identity: str
    compatible: bool
    helper_path: str = ""
    transport: str = "jxa_legacy"
    reason: str = ""


def verify_helper_trust(binary_path: Path, expected_sha256: str) -> str:
    """Reject missing, symlinked, unhashed, or digest-mismatched helper binaries."""
    target = Path(binary_path)
    want = (expected_sha256 or "").strip().lower()
    if not want:
        raise ValueError("LiveHelper expected SHA-256 digest is required")
    if not target.is_file() or target.is_symlink():
        raise ValueError("LiveHelper binary missing or symlinked")
    actual = _sha256_file(target).lower()
    if actual != want:
        raise ValueError("LiveHelper binary SHA-256 digest mismatch")
    return actual


@dataclass(frozen=True)
class RunBarrier:
    """Serialized cross-stack stop/pause/redirect barrier with terminal finality."""

    run_seq: int
    epoch: int
    stopped: bool
    pending_approval: Optional[str]


class RunBarrierController:
    """Thread-safe controller enforcing terminal finality and fresh resume verification."""

    def __init__(self, *, run_seq: int = 0, epoch: int = 0) -> None:
        self._lock = threading.Lock()
        self._run_seq = int(run_seq)
        self._epoch = int(epoch)
        self._stopped = False
        self._paused = False
        self._pending_approval: Optional[str] = None
        self._redirect_goal: Optional[str] = None

    def snapshot(self) -> RunBarrier:
        with self._lock:
            return RunBarrier(
                run_seq=self._run_seq,
                epoch=self._epoch,
                stopped=self._stopped,
                pending_approval=self._pending_approval,
            )

    def set_pending_approval(self, approval_id: Optional[str]) -> bool:
        with self._lock:
            if self._stopped:
                return False
            self._pending_approval = str(approval_id) if approval_id else None
            return True

    def pause(self) -> bool:
        with self._lock:
            if self._stopped:
                return False
            self._paused = True
            return True

    def resume(self, *, fresh_verified: bool) -> bool:
        with self._lock:
            if self._stopped or not fresh_verified:
                return False
            self._paused = False
            return True

    def redirect(self, new_goal: str) -> bool:
        clean = (new_goal or "").strip()
        if not clean:
            return False
        with self._lock:
            if self._stopped:
                return False
            self._epoch += 1
            self._pending_approval = None
            self._redirect_goal = clean
            return True

    def stop(self) -> bool:
        """Seal the run permanently; return False if already stopped."""
        with self._lock:
            if self._stopped:
                return False
            self._stopped = True
            self._paused = False
            self._pending_approval = None
            self._epoch += 1
            return True

    def on_helper_lost(self) -> bool:
        """Fail closed into terminal stopped state if native helper dies."""
        return self.stop()

    def admit_dispatch(self, *, epoch: int) -> bool:
        with self._lock:
            return (not self._stopped) and (not self._paused) and int(epoch) == self._epoch

    def reactivate_from_checkpoint(self, *, checkpoint_epoch: int) -> bool:
        """Terminal finality forbids stale checkpoints from reviving a stopped run."""
        _ = checkpoint_epoch
        with self._lock:
            return not self._stopped


@dataclass(frozen=True)
class MacPacket:
    """Typed envelope exchanged over the private LiveHelper stdio channel."""

    version: int
    run_id: str
    epoch: int
    sequence: int
    operation: str
    request_id: str


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def encode_frame(payload: Dict[str, Any]) -> bytes:
    """Validate and encode a control envelope to bounded UTF-8 NDJSON bytes."""
    if not isinstance(payload, dict):
        raise ValueError("Packet payload must be a JSON object")
    for key in REQUIRED_ENVELOPE_KEYS:
        if key not in payload:
            raise ValueError(f"Missing required packet field: {key}")
    if payload["version"] != PROTOCOL_VERSION or isinstance(payload["version"], bool):
        raise ValueError(f"Unsupported protocol version: {payload['version']}")
    op = str(payload["operation"])
    if op not in ALLOWED_OPERATIONS:
        raise ValueError(f"Unknown helper operation: {op}")
    raw = (json.dumps(payload, separators=(",", ":"), ensure_ascii=True) + "\n").encode("utf-8")
    limit = MAX_CROP_BYTES if op == "latest_frame" else MAX_CONTROL_BYTES
    if len(raw) > limit:
        raise ValueError(f"Oversized control frame ({len(raw)} > {limit})")
    return raw


def decode_frame(raw: bytes) -> Dict[str, Any]:
    """Decode and validate one complete NDJSON line from the helper channel."""
    if not raw or not raw.endswith(b"\n"):
        raise ValueError("Incomplete or empty frame")
    if len(raw) > MAX_CROP_BYTES:
        raise ValueError("Oversized frame received")
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError(f"Malformed frame JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError("Decoded frame must be a JSON object")
    for key in REQUIRED_ENVELOPE_KEYS:
        if key not in parsed:
            raise ValueError(f"Missing required packet field: {key}")
    return parsed


class RequestTracker:
    """Prevents duplicate request_id replay within a helper session."""

    def __init__(self, max_seen: int = 4096) -> None:
        self._seen: Set[str] = set()
        self._order: Deque[str] = deque(maxlen=max_seen)
        self._lock = threading.Lock()

    def register(self, request_id: str) -> bool:
        clean = (request_id or "").strip()
        if not clean:
            return False
        with self._lock:
            if clean in self._seen:
                return False
            if self._order.maxlen is not None and len(self._order) >= self._order.maxlen:
                evicted = self._order.popleft()
                self._seen.discard(evicted)
            self._order.append(clean)
            self._seen.add(clean)
            return True


class CoalescedStatusBuffer:
    """Bounded status queue preserving latest updates plus a non-droppable priority stop lane."""

    def __init__(self, limit: int = MAX_COALESCED_STATUS) -> None:
        self._limit = max(1, int(limit))
        self._items: Deque[Dict[str, Any]] = deque(maxlen=self._limit)
        self._stops: Deque[Dict[str, Any]] = deque()
        self._lock = threading.Lock()

    def push(self, item: Dict[str, Any]) -> None:
        with self._lock:
            self._items.append(dict(item))

    def push_priority_stop(self, item: Dict[str, Any]) -> None:
        with self._lock:
            self._stops.append(dict(item))

    def has_pending_stop(self) -> bool:
        with self._lock:
            return bool(self._stops)

    def snapshot(self) -> list[Dict[str, Any]]:
        with self._lock:
            return list(self._items)

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)


def dispatch_without_write_retry(
    send_fn: Callable[[Dict[str, Any]], Dict[str, Any]],
    packet: Dict[str, Any],
    *,
    is_write: bool,
) -> Dict[str, Any]:
    """Send a packet once; never automatically retry an uncertain write after a lost receipt."""
    reply = send_fn(packet)
    if reply.get("ok") is True:
        return reply
    if is_write and reply.get("write_dispatched") is True:
        return {
            "ok": False,
            "error": str(reply.get("error") or "lost_write_receipt"),
            "retry_allowed": False,
        }
    return {
        "ok": False,
        "error": str(reply.get("error") or "helper_error"),
        "retry_allowed": not is_write,
    }


class MacChannel:
    """Serialized private stdio child manager bound to a SHA-256-verified LiveHelper binary."""

    def __init__(
        self,
        *,
        binary_path: Path,
        expected_sha256: str,
        run_id: str,
        timeout_s: float = 5.0,
    ) -> None:
        self.binary_path = Path(binary_path)
        self.expected_sha256 = verify_helper_trust(self.binary_path, expected_sha256)
        self.run_id = (run_id or "").strip()
        self.timeout_s = max(0.2, float(timeout_s))
        self._proc: Optional[subprocess.Popen[bytes]] = None
        self._write_lock = threading.Lock()
        self._epoch = 1
        self._seq = 0
        self._tracker = RequestTracker()
        self.status_buffer = CoalescedStatusBuffer()
        self.stopped = False

    def __enter__(self) -> "MacChannel":
        self._ensure_started()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def is_alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    @property
    def pid(self) -> int:
        return int(self._proc.pid) if self._proc is not None else 0

    def _ensure_started(self) -> subprocess.Popen[bytes]:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        proc = subprocess.Popen(  # nosec B603
            [str(self.binary_path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            shell=False,
        )
        self._proc = proc
        return proc

    def _next_envelope(self, operation: str, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        self._seq += 1
        req_id = f"{self.run_id}-e{self._epoch}-s{self._seq}"
        env: Dict[str, Any] = {
            "version": PROTOCOL_VERSION,
            "run_id": self.run_id,
            "epoch": self._epoch,
            "sequence": self._seq,
            "operation": operation,
            "request_id": req_id,
        }
        if extra:
            env.update(extra)
        return env

    def request(self, operation: str, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        with self._write_lock:
            env = self._next_envelope(operation, extra)
            if not self._tracker.register(str(env["request_id"])):
                return {"ok": False, "error": "duplicate_request_id"}
            frame = encode_frame(env)
            proc = self._ensure_started()
            timer = threading.Timer(self.timeout_s, proc.kill)
            timer.daemon = True
            timer.start()
            try:
                assert proc.stdin is not None and proc.stdout is not None
                proc.stdin.write(frame)
                proc.stdin.flush()
                raw = proc.stdout.readline(MAX_CONTROL_BYTES + 1)
                if not raw:
                    return {"ok": False, "error": "helper_exited", "write_dispatched": operation == "action"}
                reply = decode_frame(raw)
                if not isinstance(reply.get("ok"), bool):
                    reply["ok"] = False
                return reply
            except (OSError, ValueError) as exc:
                _LOGGER.debug("MacChannel request failed (%s): %s", operation, exc)
                self.close()
                return {"ok": False, "error": str(exc), "write_dispatched": operation == "action"}
            finally:
                timer.cancel()

    def handshake(self) -> Dict[str, Any]:
        return self.request("handshake")

    def send_priority_stop(self, *, reason: str = "user_stop") -> Dict[str, Any]:
        self._epoch += 1
        self.stopped = True
        pkt = self._next_envelope("stop", {"reason": reason})
        self.status_buffer.push_priority_stop(pkt)
        return self.request("stop", {"reason": reason})

    def close(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            if proc.stdin is not None and not proc.stdin.closed:
                proc.stdin.close()
        except OSError as exc:
            _LOGGER.debug("MacChannel stdin close error: %s", exc)
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=1.5)
        try:
            if proc.stdout is not None and not proc.stdout.closed:
                proc.stdout.close()
        except OSError as exc:
            _LOGGER.debug("MacChannel stdout close error: %s", exc)
