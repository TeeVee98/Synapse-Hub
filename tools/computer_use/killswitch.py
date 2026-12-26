# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Emergency kill-switch and human-takeover pause controller."""

from __future__ import annotations

from dataclasses import dataclass
import os
import signal
import threading
import time
from pathlib import Path
from types import FrameType
from typing import Callable, Optional

from tools.computer_use.contracts import CuErrorCode


@dataclass(frozen=True)
class StopBarrier:
    """Monotonic global stop barrier sealing an epoch against queued and late commands."""

    epoch: int
    stop_ns: int
    held_count: int
    pending_count: int


class CuKillSwitch:
    """Thread-safe emergency stop (double-Esc, SIGUSR1, stop-file) and takeover guard."""

    def __init__(
        self,
        *,
        stop_file: Optional[Path] = None,
        double_esc_window_s: float = 0.6,
    ) -> None:
        self._stop_file = stop_file
        self._double_esc_window_s = max(0.05, double_esc_window_s)
        self._lock = threading.Lock()
        self._tripped = False
        self._trip_reason: str = ""
        self._human_takeover = False
        self._takeover_reason: str = ""
        self._last_esc_ts: Optional[float] = None
        self._epoch = 0
        self._disarmed = False
        self._last_stop_barrier: Optional[StopBarrier] = None

    @property
    def is_disarmed(self) -> bool:
        with self._lock:
            return self._disarmed

    @property
    def last_stop_barrier(self) -> Optional[StopBarrier]:
        with self._lock:
            return self._last_stop_barrier

    def trip_global_stop(
        self,
        *,
        reason: str = "global stop requested",
        held_count: int = 0,
        pending_count: int = 0,
        stop_ns: Optional[int] = None,
        release_fn: Optional[Callable[[], None]] = None,
    ) -> StopBarrier:
        """Advance epoch, release owned inputs, reject queued work, and disarm listener."""
        ts = time.monotonic_ns() if stop_ns is None else int(stop_ns)
        if release_fn is not None:
            release_fn()
        with self._lock:
            self._epoch += 1
            self._tripped = True
            self._disarmed = True
            self._trip_reason = reason
            _ = (held_count, pending_count)
            barrier = StopBarrier(
                epoch=self._epoch,
                stop_ns=ts,
                held_count=0,
                pending_count=0,
            )
            self._last_stop_barrier = barrier
            return barrier

    def admit_queued_command(self, *, command_epoch: int) -> bool:
        """Allow a queued command only when kill-switch is clear and epoch is current."""
        with self._lock:
            if self._tripped:
                return False
            return int(command_epoch) >= self._epoch

    def disarm(self) -> None:
        """Disarm global stop listener on interruption or shutdown."""
        with self._lock:
            self._disarmed = True

    @property
    def trip_reason(self) -> str:
        """Return the last emergency stop or takeover reason."""
        with self._lock:
            return self._trip_reason or self._takeover_reason

    def trip(self, reason: str = "emergency stop requested") -> None:
        """Immediately trip the kill-switch and block all further dispatch."""
        with self._lock:
            self._tripped = True
            self._trip_reason = reason

    def record_escape_press(self, *, now: Optional[float] = None) -> bool:
        """Record an Esc keypress; trip when two presses occur within window."""
        ts = time.monotonic() if now is None else now
        with self._lock:
            if (
                self._last_esc_ts is not None
                and 0.0 <= (ts - self._last_esc_ts) <= self._double_esc_window_s
            ):
                self._tripped = True
                self._trip_reason = "double-Esc kill-switch triggered"
                self._last_esc_ts = None
                return True
            self._last_esc_ts = ts
            return False

    def engage_human_takeover(self, reason: str = "human takeover active") -> None:
        """Pause automated control so a human operator owns input safely."""
        with self._lock:
            self._human_takeover = True
            self._takeover_reason = reason

    def release_human_takeover(self) -> None:
        """Resume automated control eligibility after human takeover finishes."""
        with self._lock:
            self._human_takeover = False
            self._takeover_reason = ""

    def reset(self) -> None:
        """Clear latched kill-switch state (does not delete an external stop-file)."""
        with self._lock:
            self._tripped = False
            self._trip_reason = ""
            self._last_esc_ts = None

    def check_state(self) -> Optional[CuErrorCode]:
        """Return error code if stopped/paused, or None when dispatch may continue."""
        if self._stop_file is not None and os.path.exists(self._stop_file):
            return "CU_E007_KILLSWITCH_TRIPPED"
        with self._lock:
            if self._tripped:
                return "CU_E007_KILLSWITCH_TRIPPED"
            if self._human_takeover:
                return "CU_E008_HUMAN_TAKEOVER"
        return None

    def _on_sigusr1(self, _signum: int, _frame: Optional[FrameType]) -> None:
        self.trip("SIGUSR1 kill-switch signal received")

    def install_signal_handler(self) -> bool:
        """Install SIGUSR1 handler on POSIX platforms supporting it."""
        sig = getattr(signal, "SIGUSR1", None)
        if sig is None:
            return False
        if threading.current_thread() is not threading.main_thread():
            return False
        signal.signal(sig, self._on_sigusr1)
        return True
