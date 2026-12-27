# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Private, bounded completion metadata. Never serialize a process or a transcript."""

import json
import logging
import os
from pathlib import Path
import tempfile
from typing import Any

from tools.core.file_lock import FileLock

LIMIT = 12


def summary(row: object) -> dict[str, Any] | None:
    if not isinstance(row, dict) or row.get("status") not in ("PASSED", "FAILED", "CANCELLED"):
        return None
    command = row.get("command")
    if not isinstance(command, str) or len(command) > 32 or not command.replace("-", "").isalnum():
        return None
    start, end = row.get("start_time"), row.get("end_time")
    if not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
        return None
    if isinstance(start, bool) or isinstance(end, bool) or not 0 <= start <= end <= 253402300799:
        return None
    return dict(command=command, status=row["status"], start_time=start, end_time=end)


def load(path: Path) -> list[dict[str, Any]]:
    try:
        with path.open("rb") as stream:
            rows = json.loads(stream.read(32768))
    except FileNotFoundError:
        return []
    except (ValueError, RecursionError, OSError) as error:
        logging.getLogger(__name__).warning("Run history unavailable (%s)", type(error).__name__)
        return []
    if not isinstance(rows, list):
        return []
    return [item for row in rows if (item := summary(row))][-LIMIT:]


def append(path: Path, item: dict[str, Any]) -> list[dict[str, Any]]:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with FileLock(str(path), timeout=0.5):
        rows = (load(path) + [item])[-LIMIT:]
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            try:
                stream.write(json.dumps(rows, allow_nan=False).encode("utf-8"))
                stream.close()
                os.replace(temp, path)
            finally:
                temp.unlink(missing_ok=True)
        return rows
