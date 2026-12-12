# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""FIFO permits held by consumers for the lifetime of an open stream."""

from __future__ import annotations
from typing import Any

from collections import deque
from dataclasses import dataclass
from threading import Condition


@dataclass(frozen=True)
class AdmissionStatsDTO:
    limit: int
    active: int
    queued: int
    admitted_total: int
    cancelled_total: int


class _Permit:
    def __init__(self, pool: StreamAdmissionPool):
        self._pool = pool

    def release(self) -> None:
        self._pool._release(self)

    def __enter__(self) -> _Permit:
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.release()


class StreamAdmissionPool:
    def __init__(self, limit: int):
        self._condition = Condition()
        self._queue: deque[_Permit] = deque()
        self._active: set[_Permit] = set()
        self._admitted = 0
        self._cancelled = 0
        self.set_limit(limit)

    def set_limit(self, limit: int) -> None:
        if type(limit) is not int or limit <= 0:
            raise ValueError("Stream limit must be a positive integer")
        with self._condition:
            self._limit = limit
            self._condition.notify_all()

    def stats(self) -> AdmissionStatsDTO:
        with self._condition:
            return AdmissionStatsDTO(self._limit, len(self._active), len(self._queue),
                                     self._admitted, self._cancelled)

    def acquire(self, timeout: float | None = None) -> _Permit:
        permit = _Permit(self)
        with self._condition:
            self._queue.append(permit)
            try:
                granted = self._condition.wait_for(
                    lambda: self._queue[0] is permit and len(self._active) < self._limit, timeout,
                )
                if not granted:
                    raise TimeoutError("Stream admission timed out")
            except BaseException:
                self._queue.remove(permit)
                self._cancelled += 1
                self._condition.notify_all()
                raise
            self._queue.popleft()
            self._active.add(permit)
            self._admitted += 1
            self._condition.notify_all()
            return permit

    def _release(self, permit: _Permit) -> None:
        with self._condition:
            self._active.discard(permit)
            self._condition.notify_all()
