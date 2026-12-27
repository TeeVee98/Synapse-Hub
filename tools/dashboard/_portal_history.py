# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Private, bounded completion metadata. Never serialize a process or a transcript."""

from datetime import datetime
import json
import logging
import os
from pathlib import Path
import tempfile
from typing import Any, Callable

from tools.core.file_lock import FileLock
from tools.dashboard import _portal_diagnosis

category = _portal_diagnosis.category
diagnose = _portal_diagnosis.diagnose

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


def _read_rows(path: Path, validate: Callable[[object], dict[str, Any] | None]) -> list[dict[str, Any]]:
    try:
        with path.open("rb") as stream:
            rows = json.loads(stream.read(262144 if validate is _quality_point else 32768))
    except FileNotFoundError:
        return []
    except (ValueError, RecursionError, OSError) as error:
        logging.getLogger(__name__).warning("Run history unavailable (%s)", type(error).__name__)
        return []
    if not isinstance(rows, list):
        return []
    valid = [item for row in rows if (item := validate(row))]
    return valid if validate is _quality_point else valid[-LIMIT:]


def load(path: Path) -> list[dict[str, Any]]:
    return _read_rows(path, summary)


def append(path: Path, item: dict[str, Any]) -> list[dict[str, Any]]:
    return _store(path, item, summary)


def _store(path: Path, item: dict[str, Any], validate: Callable[[object], dict[str, Any] | None]) -> list[dict[str, Any]]:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with FileLock(str(path), timeout=0.5):
        rows = _read_rows(path, validate)
        if "timestamp" in item:
            rows = [row for row in rows if row["timestamp"] != item["timestamp"]]
            rows = sorted(rows + [item], key=lambda r: r["timestamp"])
            closes = {r["timestamp"][:10]: r for r in rows}
            keep = {r["timestamp"] for r in list(closes.values())[-365:] + rows[-LIMIT:]}
            rows = [r for r in rows if r["timestamp"] in keep]
        else:
            rows = (rows + [item])[-LIMIT:]
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            try:
                stream.write(json.dumps(rows, allow_nan=False).encode("utf-8"))
                stream.close()
                os.replace(temp, path)
            finally:
                temp.unlink(missing_ok=True)
        return rows


def _quality_point(row: object) -> dict[str, Any] | None:
    if not isinstance(row, dict):
        return None
    stamp = row.get("timestamp")
    if not isinstance(stamp, str) or len(stamp) > 40:
        return None
    try:
        datetime.fromisoformat(stamp)
    except ValueError:
        return None
    counts = {key: row.get(key) for key in ("passed", "failed", "skipped")}
    if not all(type(n) is int and 0 <= n <= 2147483647 for n in counts.values()) or not any(counts.values()):
        return None
    point: dict[str, Any] = {"timestamp": stamp, **counts}
    causes = row.get("causes")
    if isinstance(causes, dict) and causes and all(
        (key in _portal_diagnosis.SIGNALS or key == "other") and type(n) is int and n > 0 for key, n in causes.items()
    ) and sum(causes.values()) == counts["failed"]:
        point["causes"] = causes
        clues = row.get("clues")
        if isinstance(clues, dict) and clues and all(
            k in _portal_diagnosis.DETAILS and type(n) is int and n > 0 for k, n in clues.items()
        ) and all(sum(n for k, n in clues.items() if _portal_diagnosis.DETAILS[k][0] == group) <= causes.get(group, 0)
                  for group in _portal_diagnosis.SIGNALS):
            point["clues"] = clues
    return point


def _quality_file(root: Path) -> Path:
    return root / ".synapse" / "runtime" / "portal" / "quality.json"


def quality_series(root: Path) -> list[dict[str, Any]]:
    """Expose only bounded, workspace-local counts from full suites."""
    return _read_rows(_quality_file(root), _quality_point)[-LIMIT:]


def daily(root: Path) -> list[dict[str, Any]]:
    """Last full test run of each observed day, never fill missing dates."""
    rows = _read_rows(_quality_file(root), _quality_point)
    return list({row["timestamp"][:10]: row for row in rows}.values())[-365:]


def record_quality(root: Path, report: object) -> None:
    if not isinstance(report, dict) or report.get("verification_scope", "full") != "full":
        return
    metrics = report.get("pytest_metrics")
    if not isinstance(metrics, dict):
        return
    failed, errors = metrics.get("failed"), metrics.get("errors")
    if type(failed) is not int or type(errors) is not int or min(failed, errors) < 0:
        return
    point = _quality_point(dict(metrics, timestamp=report.get("timestamp"), failed=failed + errors))
    if point:
        if metrics.get("junit_report_path") == "reports/junit_test_report.xml" and point["failed"]:
            point.update(_portal_diagnosis.evidence(root, point["failed"], point["timestamp"]))
        _store(_quality_file(root), point, _quality_point)
