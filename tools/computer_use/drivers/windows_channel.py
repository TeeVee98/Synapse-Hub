# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""One serialized JSON-lines UIA bridge per workspace. Never replay failed input."""
import json
import threading
from typing import Any, Callable, Dict, Optional


class WindowsChannel:
    def __init__(self, launch: Callable[[], Any]) -> None:
        self.launch = launch
        self.child: Optional[Any] = None
        self.lock = threading.Lock()

    def close(self) -> None:
        child, self.child = self.child, None
        if child is not None:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=2)
            child.stdin.close()
            child.stdout.close()

    def request(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        with self.lock:
            timer = None
            try:
                if self.child is None or self.child.poll() is not None:
                    self.close()
                    self.child = self.launch()
                child = self.child
                timer = threading.Timer(28, child.kill)
                timer.daemon = True
                timer.start()
                child.stdin.write(json.dumps(payload, ensure_ascii=True).encode("ascii") + b"\n")
                child.stdin.flush()
                raw = child.stdout.readline(524288)
                if raw.endswith(b"\n"):
                    reply = json.loads(raw)
                    if isinstance(reply, dict):
                        return reply
            except (OSError, ValueError) as exc:
                return self._failed(type(exc).__name__)
            finally:
                if timer:
                    timer.cancel()
            return self._failed("Incomplete reply")

    def _failed(self, reason: str) -> Dict[str, Any]:
        self.close()
        return {"error": "Windows did not confirm the action. " + reason}
