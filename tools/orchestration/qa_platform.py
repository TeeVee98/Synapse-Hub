# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Plan, execute and review project QA workflows."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.orchestration.qa_execution import confined, digest, engine, run_file

Record = dict[str, Any]
_RUN = re.compile(r"[0-9]{19}-[a-f0-9]{20}")
_LABELS = ("defect", "flaky", "environment")
_IGNORE = {".git", ".synapse", ".venv", "node_modules", "__pycache__", "venv"}
_MAX_REPORT = 8 * 1024 * 1024


def _store(root: Path) -> Path:
    return confined(root, ".synapse/runtime/qa")


def _history(root: Path) -> list[str]:
    return sorted((p.stem for p in _store(root).glob("*.json") if _RUN.fullmatch(p.stem)), reverse=True)


def _hash(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()[:20]


def _label_file(root: Path, key: str, name: str) -> Path:
    return confined(root, f".synapse/runtime/qa/{key}-{_hash(name.encode())}.label")


def _next_action(row: Record, label: str) -> str:
    if label:
        return {"defect": "fix_and_retest", "flaky": "isolate_and_repeat",
                "environment": "restore_environment"}[label]
    if row["status"] == "blocked":
        return "inspect_runner"
    if row["status"] == "failed":
        return "compare_last_pass" if row["trend"] == "regression" else "classify_failure"
    return "none"


def _summary(results: list[Record]) -> tuple[str, dict[str, int]]:
    counts = {"passed": 0, "failed": 0, "skipped": 0}
    states = set()
    for row in results:
        cases = row.get("cases")
        if not isinstance(cases, list):
            raise ValueError("Invalid QA cases")
        for case in cases:
            if not isinstance(case, dict) or case.get("status") not in tuple(counts) or not isinstance(case.get("name"), str):
                raise ValueError("Invalid QA case")
            counts[case["status"]] += 1
        outcomes = {case["status"] for case in cases}
        state = row.get("status")
        if (state not in ("passed", "failed", "blocked") or ("failed" in outcomes) != (state == "failed")
                or (state == "passed" and (outcomes != {"passed"} or row.get("exit_code") != 0))):
            raise ValueError("Inconsistent file verdict")
        states.add(state)
    status = "failed" if "failed" in states else "blocked" if "blocked" in states else "passed"
    return status, counts


def review(root: Path, run_id: str | None = None) -> Record:
    """Read a run without executing its contents or creating project files."""
    key = next(iter(_history(root)), "") if run_id is None else run_id
    if not isinstance(key, str) or not _RUN.fullmatch(key):
        raise ValueError("No matching QA run. Use qa run first.")
    path = confined(root, f".synapse/runtime/qa/{key}.json")
    if not path.is_file() or path.stat().st_size > _MAX_REPORT:
        raise ValueError("Missing or oversized QA report")
    raw = path.read_bytes()
    if key.split("-")[1] != _hash(raw):
        raise ValueError("QA report integrity check failed")
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("schema") != 1 or str(data.get("started_ns")) != key.split("-")[0]:
        raise ValueError("Invalid QA report")
    results = data.get("results")
    if not isinstance(results, list) or not results or not all(isinstance(x, dict) and isinstance(x.get("path"), str)
                                                               for x in results):
        raise ValueError("Invalid QA results")
    if _summary(results) != (data.get("status"), data.get("counts")):
        raise ValueError("Inconsistent QA report")
    feedback_map = {}
    for row in results:
        label = _label_file(root, key, row["path"])
        if label.is_file():
            if label.stat().st_size > 32:
                raise ValueError("Invalid feedback")
            value = label.read_text(encoding="utf-8")
            if value not in _LABELS or row["status"] == "passed":
                raise ValueError("Invalid feedback")
            feedback_map[row["path"]] = value
        row["next_action"] = _next_action(row, feedback_map.get(row["path"], ""))
    return {**data, "feedback": feedback_map, "run_id": key}


def feedback(root: Path, key: str, test: str, label: str) -> Record:
    """An explicit classification never replaces the original test verdict."""
    data = review(root, key)
    if label not in _LABELS or not any(row["path"] == test and row["status"] != "passed"
                                       for row in data["results"]):
        raise ValueError("Choose a failed or blocked test file and a valid label")
    target = _label_file(root, key, test)
    try:
        with target.open("x", encoding="utf-8") as stream:
            stream.write(label)
    except FileExistsError as exc:
        if target.read_text(encoding="utf-8") != label:
            raise ValueError("This result was already classified") from exc
    return review(root, key)


def _scan(root: Path, directory: Path) -> set[str]:
    def unreadable(exc: OSError) -> None:
        raise exc

    found = set()
    for base, dirs, files in os.walk(directory, onerror=unreadable):
        dirs[:] = [d for d in dirs if d not in _IGNORE and not d.startswith(".")]
        for filename in files:
            target = Path(base) / filename
            if engine(target):
                found.add(target.relative_to(root).as_posix())
    return found


def _files(root: Path, paths: list[str]) -> list[str]:
    selected: set[str] = set()
    for raw in paths:
        path = confined(root, raw)
        if path.is_file() and engine(path):
            selected.add(path.relative_to(root).as_posix())
        elif path.is_dir():
            found = _scan(root, path)
            if not found:
                raise ValueError(f"No supported test files in {raw}")
            selected.update(found)
        else:
            raise ValueError(f"Missing or unsupported test target: {raw}")
    if not selected:
        raise ValueError("No supported test files")
    return sorted(selected)


def plan(root: Path, paths: list[str], changed: list[str]) -> list[Record]:
    """Order the full selection using project impact and the latest result per file."""
    selected = _files(root, paths)
    impacted = {confined(root, name).relative_to(root).as_posix() for name in changed}
    if impacted:
        from tools.core.test_impact import get_impacted_test_files
        try:
            impacted.update(get_impacted_test_files(sorted(impacted), str(root)))
        except (AttributeError, TypeError, ValueError, KeyError) as exc:
            raise ValueError("Invalid impact graph. Check graphify-out/graph.json.") from exc
    prior: dict[str, tuple[str, str, str]] = {}
    for key in _history(root)[:30]:
        previous = review(root, key)
        for row in previous["results"]:
            name = row["path"]
            prior.setdefault(name, (row["status"], previous["feedback"].get(name, ""), key))
    items = []
    for name in selected:
        path = confined(root, name)
        state, label, previous_key = prior.get(name, ("", "", ""))
        reasons = [reason for reason in (label, state if state in ("failed", "blocked") else "",
                                         "changed" if name in impacted else "") if reason]
        weight = {"defect": 100, "flaky": 20, "environment": 10}.get(label, 0)
        score = weight + {"failed": 40, "blocked": 15}.get(state, 0) + (50 if name in impacted else 0)
        items.append({"path": name, "engine": engine(path), "sha256": digest(path),
                      "previous_status": state, "previous_run": previous_key,
                      "priority": score, "reasons": reasons})
    return sorted(items, key=lambda item: (-item["priority"], item["path"]))


def _trend(previous: str, current: str) -> str:
    if not previous:
        return "first_run"
    if previous == current:
        return "unchanged"
    if current == "blocked" or previous == "blocked":
        return "inconclusive"
    return "regression" if current == "failed" else "recovered"


def execute(root: Path, items: list[Record], timeout: int) -> Record:
    if not 1 <= timeout <= 3600:
        raise ValueError("Timeout must be between 1 and 3600 seconds per file")
    if not items:
        raise ValueError("Empty QA plan")
    started = time.time_ns()
    results = []
    for item in items:
        begin = time.monotonic()
        outcome = run_file(root, item, timeout)
        outcome["trend"] = _trend(item["previous_status"], outcome["status"])
        results.append({**item, **outcome, "duration_ms": round((time.monotonic() - begin) * 1000)})
    status, counts = _summary(results)
    raw = json.dumps({"schema": 1, "started_ns": started, "status": status, "counts": counts,
                      "results": results}, ensure_ascii=False, indent=2).encode()
    if len(raw) > _MAX_REPORT:
        raise ValueError("QA report exceeds 8 MiB. Select a smaller suite.")
    key = f"{started}-{_hash(raw)}"
    folder = _store(root)
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as staging:
        pending = Path(staging) / "report"
        pending.write_bytes(raw)
        os.replace(pending, folder / (key + ".json"))
    return review(root, key)


def _render(data: Record) -> str:
    if "plan" in data:
        return "\n".join(f"{row['priority']:>3}  {row['path']}  ({', '.join(row['reasons']) or 'baseline'})"
                         for row in data["plan"])
    lines = [f"QA {data['status']}  {data['run_id']}", "  ".join(f"{k}={v}" for k, v in data["counts"].items())]
    for row in data["results"]:
        detail = data["feedback"].get(row["path"], row.get("reason", ""))
        lines.append(f"{row['status']:>7}  {row['path']}  {row['trend']}  {detail}".rstrip())
        if row["next_action"] != "none":
            lines.append(f"         Next: {row['next_action'].replace('_', ' ')}")
        lines.extend(f"         {case['status']}  {case['name']}" for case in row["cases"] if case["status"] != "passed")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="synapse-hub qa", description="Plan, run and review trusted local test suites.")
    commands = parser.add_subparsers(dest="action", required=True)
    preview = commands.add_parser("plan", help="Preview every file in priority order")
    preview.add_argument("paths", nargs="*", default=["tests"], help="Project-relative test targets")
    preview.add_argument("--changed", action="append", default=[], help="Prioritize impacted tests (repeatable)")
    preview.add_argument("--json", action="store_true", help="Print JSON")

    run = commands.add_parser("run", help="Run trusted project tests and save the evidence")
    run.add_argument("paths", nargs="*", default=["tests"], help="Project-relative test targets")
    run.add_argument("--changed", action="append", default=[], help="Prioritize impacted tests (repeatable)")
    run.add_argument("--timeout", type=int, default=120, help="Seconds per test file")
    run.add_argument("--json", action="store_true", help="Print JSON")

    inspect = commands.add_parser("review", help="Read a saved report")
    inspect.add_argument("run_id", nargs="?", help="Defaults to the latest local run")
    inspect.add_argument("--json", action="store_true", help="Print JSON")

    classify = commands.add_parser("feedback", help="Classify one failed or blocked file")
    classify.add_argument("run_id", help="Run identifier")
    classify.add_argument("--test", required=True, help="Relative test file recorded in the report")
    classify.add_argument("--label", required=True, choices=("defect", "flaky", "environment"), help="Failure classification")
    classify.add_argument("--json", action="store_true", help="Print JSON")
    args = parser.parse_args(argv)
    root = Path.cwd().resolve()
    data: Record
    try:
        if args.action in ("plan", "run"):
            items = plan(root, args.paths, args.changed)
            data = execute(root, items, args.timeout) if args.action == "run" else {"plan": items}
        elif args.action == "review":
            data = review(root, args.run_id)
        else:
            data = feedback(root, args.run_id, args.test, args.label)
        print(json.dumps(data, ensure_ascii=False) if args.json else _render(data))
        return 0 if args.action in ("feedback", "plan") else {"passed": 0, "failed": 1, "blocked": 2}[data["status"]]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"error": str(exc)}) if args.json else f"QA error: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
