# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Keep the host pipe open across isolated stdio worker failures."""

import json
import os
import subprocess
import sys
import time
from collections import deque
from collections.abc import Callable, Sequence
from contextlib import suppress
from pathlib import Path
from threading import Timer
from typing import Any

Message = dict[str, Any]
WORKER_ENV = "_SYNAPSE_MCP_STDIO_WORKER"


class Worker:
    """One synchronous RPC at a time. Private null acknowledgements frame notifications."""

    def __init__(self, args: Sequence[str], timeout: float = 300.0):
        self.timeout = timeout
        self.process = subprocess.Popen(
            [sys.executable, "-u", str(Path(__file__).with_name("mcp_server.py")), *args],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8",
            env={**os.environ, WORKER_ENV: "1", "PYTHONIOENCODING": "utf-8"},
        )

    def alive(self) -> bool:
        return self.process.poll() is None

    def exchange(self, msg: Message) -> Message | None:
        writer, reader = self.process.stdin, self.process.stdout
        if writer is None or reader is None:
            raise BrokenPipeError("Missing worker pipe")
        watchdog = Timer(self.timeout, self.process.kill)
        watchdog.start()
        try:
            writer.write(json.dumps(msg) + "\n")
            writer.flush()
            response = json.loads(reader.readline())
        finally:
            watchdog.cancel()
            watchdog.join()
        if response is None and "id" not in msg:
            return None
        if (not isinstance(response, dict) or response.get("jsonrpc") != "2.0"
                or "id" not in response or response["id"] != msg.get("id")
                or ("error" in response) == ("result" in response)):
            raise ValueError("Invalid worker reply")
        return response

    def close(self) -> None:
        if self.process.stdin:
            with suppress(OSError):
                self.process.stdin.close()
        try:
            self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        if self.process.stdout:
            self.process.stdout.close()


def _error(msg_id: Any, code: int, message: str) -> Message:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


class Session:
    """Recover only the negotiated handshake. Never resubmit an interrupted request."""

    def __init__(self, factory: Callable[[], Worker]):
        self.factory = factory
        self.worker: Worker | None = None
        self.initial: Message | None = None
        self.ready: Message | None = None
        self.protocol: str | None = None
        self.starts: deque[float] = deque(maxlen=3)

    def close(self) -> None:
        if self.worker is not None:
            self.worker.close()
            self.worker = None

    def _start(self, method: Any) -> Worker:
        self.close()
        now = time.monotonic()
        if len(self.starts) == self.starts.maxlen and now - self.starts[0] < 60:
            raise OSError("Worker restart limit reached")
        self.starts.append(now)
        worker = self.worker = self.factory()
        if self.initial is not None and method != "initialize":
            reply = worker.exchange(self.initial)
            result = reply.get("result") if reply else None
            if not isinstance(result, dict) or result.get("protocolVersion") != self.protocol:
                raise ValueError("Could not restore negotiated protocol")
            if self.ready is not None:
                worker.exchange(self.ready)
        return worker

    def request(self, msg: Message) -> Message | None:
        method = msg.get("method")
        try:
            worker = self.worker
            if worker is None or not worker.alive():
                worker = self._start(method)
            reply = worker.exchange(msg)
        except (OSError, ValueError, RecursionError):
            self.close()
            if "id" not in msg and isinstance(method, str):
                return None
            return _error(msg.get("id"), -32603, "MCP worker unavailable. Check the operation before retrying.")
        if method == "initialize" and reply and isinstance(reply.get("result"), dict):
            self.initial, self.ready = msg, None
            self.protocol = reply["result"].get("protocolVersion")
        elif method in ("notifications/initialized", "initialized") and isinstance(msg.get("params", {}), dict):
            self.ready = msg
        return reply


def serve(args: Sequence[str]) -> None:
    session = Session(lambda: Worker(args))
    try:
        for line in sys.stdin:
            reply: Message | None
            if not line.strip():
                continue
            try:
                msg = json.loads(line)
            except (ValueError, RecursionError):
                reply = _error(None, -32700, "Parse error")
            else:
                reply = session.request(msg) if isinstance(msg, dict) else _error(None, -32600, "Expected an object.")
            if reply is not None:
                print(json.dumps(reply), flush=True)
    except (KeyboardInterrupt, BrokenPipeError):
        return
    finally:
        session.close()
