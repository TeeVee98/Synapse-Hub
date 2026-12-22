# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Plan, execute and review project QA workflows."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.orchestration.qa_case import canonical_project_id, project_secret
from tools.orchestration.qa_execution import confined, digest, engine, run_file
from tools.orchestration import qa_history, qa_routes, qa_stability

Record = dict[str, Any]
_RUN = re.compile(r"[0-9]{19}-[a-f0-9]{20}")
_ENV_RE = re.compile(r"^[A-Za-z0-9_.:/-]{1,128}$")
_LABELS = ("defect", "flaky", "environment")
_LABEL_WEIGHT = {"defect": 100, "flaky": 20, "environment": 10}
_STATE_WEIGHT = {"failed": 40, "blocked": 15}
_IGNORE = {".git", ".synapse", ".venv", "node_modules", "__pycache__", "venv"}
_MAX_REPORT = 8 * 1024 * 1024


@dataclass(frozen=True)
class BaselineRisk:
    """Rules-based per-case priority projection rolled up to file order."""

    case_id: str
    priority: float
    reasons: tuple[str, ...]


def _validate_env(env: str | None) -> str | None:
    if env is None:
        return None
    if not isinstance(env, str) or not _ENV_RE.fullmatch(env):
        raise ValueError("Invalid environment identifier")
    return env


def _store(root: Path) -> Path:
    return confined(root, ".synapse/runtime/qa")


def _history(root: Path) -> list[str]:
    return sorted((p.stem for p in _store(root).glob("*.json") if _RUN.fullmatch(p.stem)), reverse=True)


def _hash(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()[:20]


def _label_file(root: Path, key: str, name: str) -> Path:
    return confined(root, f".synapse/runtime/qa/{key}-{_hash(name.encode())}.label")


def _case_label_file(root: Path, key: str, case_id: str) -> Path:
    return confined(root, f".synapse/runtime/qa/{key}-case-{_hash(case_id.encode())}.label")


def _resolve_revision(root: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "untracked"
    rev = proc.stdout.strip()
    return rev if proc.returncode == 0 and rev else "untracked"


def _read_case_feedback_map(root: Path, key: str, row: Record) -> dict[str, str]:
    found: dict[str, str] = {}
    for att in row.get("attempts") or []:
        cid = att.get("case_id")
        if not isinstance(cid, str):
            continue
        clabel = _case_label_file(root, key, cid)
        if not clabel.is_file():
            continue
        if clabel.stat().st_size > 32:
            raise ValueError("Invalid feedback")
        cvalue = clabel.read_text(encoding="utf-8")
        if cvalue not in _LABELS:
            raise ValueError("Invalid feedback")
        found[cid] = cvalue
    return found


def _payload_digest(body: Record) -> str:
    clean = {k: v for k, v in body.items() if k != "payload_digest"}
    raw = json.dumps(clean, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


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
    if not isinstance(data, dict) or data.get("schema") not in (1, 2) or str(data.get("started_ns")) != key.split("-")[0]:
        raise ValueError("Invalid QA report")
    results = data.get("results")
    if not isinstance(results, list) or not results or not all(isinstance(x, dict) and isinstance(x.get("path"), str)
                                                               for x in results):
        raise ValueError("Invalid QA results")
    if _summary(results) != (data.get("status"), data.get("counts")):
        raise ValueError("Inconsistent QA report")
    feedback_map = {}
    case_feedback_map = {}
    for row in results:
        label = _label_file(root, key, row["path"])
        if label.is_file():
            if label.stat().st_size > 32:
                raise ValueError("Invalid feedback")
            value = label.read_text(encoding="utf-8")
            if value not in _LABELS or row["status"] == "passed":
                raise ValueError("Invalid feedback")
            feedback_map[row["path"]] = value
        case_feedback_map.update(_read_case_feedback_map(root, key, row))
        row["next_action"] = _next_action(row, feedback_map.get(row["path"], ""))
    out = {**data, "feedback": feedback_map, "run_id": key}
    if data.get("schema") == 2 or case_feedback_map:
        out["case_feedback"] = case_feedback_map
    return out


def _write_label_once(target: Path, label: str) -> None:
    try:
        with target.open("x", encoding="utf-8") as stream:
            stream.write(label)
    except FileExistsError as exc:
        if target.read_text(encoding="utf-8") != label:
            raise ValueError("This result was already classified") from exc


def feedback(root: Path, key: str, test: str, label: str, *, case_id: str | None = None) -> Record:
    """An explicit classification never replaces the original test verdict."""
    data = review(root, key)
    if label not in _LABELS:
        raise ValueError("Choose a failed or blocked test file and a valid label")
    row = next((r for r in data["results"] if r["path"] == test), None)
    if row is None or row["status"] == "passed":
        raise ValueError("Choose a failed or blocked test file and a valid label")
    if case_id is not None:
        matching = [a for a in (row.get("attempts") or []) if a.get("case_id") == case_id]
        if not matching or all(a.get("outcome") == "passed" for a in matching):
            raise ValueError("Choose a recorded failed or skipped case ID from the report")
        _write_label_once(_case_label_file(root, key, case_id), label)
        qa_history.record_feedback(root, key, "case", case_id, label)
        return review(root, key)
    _write_label_once(_label_file(root, key, test), label)
    qa_history.record_feedback(root, key, "file", test, label)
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


def _merge_row_attempts(
    bucket: dict[str, dict[str, Any]],
    attempts: list[dict[str, Any]],
    case_fb: dict[str, str],
    run_key: str,
) -> None:
    for att in attempts:
        cid = str(att.get("case_id") or "")
        if not cid:
            continue
        existing = bucket.get(cid)
        if existing is None:
            bucket[cid] = {
                "case_id": cid,
                "name": str(att.get("name") or ""),
                "outcome": str(att.get("outcome") or ""),
                "label": str(case_fb.get(cid) or ""),
                "run_id": run_key,
            }
        elif existing["run_id"] == run_key and att.get("outcome") == "failed":
            existing["outcome"] = "failed"


def _collect_case_prior_and_stability(
    root: Path,
    selected: set[str],
    *,
    env: str | None,
) -> tuple[dict[str, dict[str, dict[str, Any]]], dict[str, Any]]:
    prior_cases: dict[str, dict[str, dict[str, Any]]] = {}
    for key in _history(root)[:30]:
        previous = review(root, key)
        if env is not None and previous.get("env") != env:
            continue
        case_fb = previous.get("case_feedback") or {}
        for row in previous["results"]:
            fpath = row["path"]
            if fpath not in selected:
                continue
            bucket = prior_cases.setdefault(fpath, {})
            _merge_row_attempts(bucket, row.get("attempts") or [], case_fb, key)
    obs = qa_history.query_stability_observations(root, env=env)
    by_case: dict[str, list[dict[str, Any]]] = {}
    for item in obs:
        if item.get("file_path") in selected:
            by_case.setdefault(str(item["case_id"]), []).append(item)
    stab_map = {
        cid: qa_stability.evaluate_case_stability(cid, rows, env=env or "")
        for cid, rows in by_case.items()
    }
    return prior_cases, stab_map


def _build_case_risk_entries(
    file_path: str,
    file_impacted: bool,
    prior_bucket: dict[str, dict[str, Any]],
    stab_map: dict[str, Any],
) -> list[Record]:
    entries: list[Record] = []
    for cid, meta in prior_bucket.items():
        outcome = meta["outcome"]
        label = meta["label"]
        metrics = stab_map.get(cid)
        reasons = tuple(
            r for r in (
                label,
                outcome if outcome in ("failed", "blocked") else "",
                "changed" if file_impacted else "",
            ) if r
        )
        score = float(_LABEL_WEIGHT.get(label, 0) + _STATE_WEIGHT.get(outcome, 0) + (50 if file_impacted else 0))
        risk = BaselineRisk(case_id=cid, priority=score, reasons=reasons)
        entries.append({
            "case_id": risk.case_id,
            "name": meta["name"],
            "priority": risk.priority,
            "reasons": list(risk.reasons),
            "stability": metrics.state if metrics else "insufficient",
            "p50_ms": metrics.p50_ms if metrics else None,
            "p95_ms": metrics.p95_ms if metrics else None,
            "impact_source": "file_baseline",
        })
    entries.sort(key=lambda c: (-c["priority"], c["case_id"]))
    return entries


def plan(root: Path, paths: list[str], changed: list[str], *, env: str | None = None) -> list[Record]:
    """Order the full selection using project impact and the latest result per file and case."""
    eff_env = _validate_env(env)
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
        if eff_env is not None and previous.get("env") != eff_env:
            continue
        for row in previous["results"]:
            name = row["path"]
            prior.setdefault(name, (row["status"], previous["feedback"].get(name, ""), key))
    prior_cases, stab_map = _collect_case_prior_and_stability(root, set(selected), env=eff_env)
    items = []
    for name in selected:
        path = confined(root, name)
        state, label, previous_key = prior.get(name, ("", "", ""))
        is_impacted = name in impacted
        reasons = [reason for reason in (label, state if state in ("failed", "blocked") else "",
                                         "changed" if is_impacted else "") if reason]
        file_score = _LABEL_WEIGHT.get(label, 0) + _STATE_WEIGHT.get(state, 0) + (50 if is_impacted else 0)
        case_entries = _build_case_risk_entries(name, is_impacted, prior_cases.get(name, {}), stab_map)
        case_max = max((entry["priority"] for entry in case_entries), default=0.0)
        score = max(file_score, int(case_max))
        items.append({"path": name, "engine": engine(path), "sha256": digest(path),
                      "previous_status": state, "previous_run": previous_key,
                      "priority": score, "reasons": reasons, "cases": case_entries})
    return sorted(items, key=lambda item: (-item["priority"], item["path"]))


def history(
    root: Path,
    paths: list[str] | None = None,
    *,
    case_id: str | None = None,
    env: str | None = None,
    limit: int = 30,
    rebuild: bool = False,
) -> Record:
    """Inspect project runs and per-case stability metrics (read-only unless rebuild=True)."""
    eff_env = _validate_env(env)
    if type(limit) is not int or limit <= 0:
        raise ValueError("limit must be a positive integer")
    rebuilt_info: Record | None = None
    if rebuild:
        rebuilt_info = qa_history.rebuild_index(root)
    allowed_paths = set(_files(root, paths)) if paths else None
    runs = qa_history.list_runs(root, limit=limit, env=eff_env)
    obs = qa_history.query_stability_observations(root, case_id=case_id, env=eff_env)
    if allowed_paths is not None:
        obs = [row for row in obs if row.get("file_path") in allowed_paths]
    metrics = qa_stability.summarize_stability(obs)
    cases = [
        {**m.to_dict(), "trust": key[3]}
        for key, m in metrics.items()
    ]
    out: Record = {"runs": runs, "cases": cases}
    if rebuilt_info is not None:
        out["rebuilt"] = rebuilt_info
    return out


def _trend(previous: str, current: str) -> str:
    if not previous:
        return "first_run"
    if previous == current:
        return "unchanged"
    if current == "blocked" or previous == "blocked":
        return "inconclusive"
    return "regression" if current == "failed" else "recovered"


def execute(
    root: Path,
    items: list[Record],
    timeout: int,
    *,
    env: str | None = None,
    revision: str | None = None,
    producer: str = "local",
    trust: str = "local",
) -> Record:
    if not 1 <= timeout <= 3600:
        raise ValueError("Timeout must be between 1 and 3600 seconds per file")
    if not items:
        raise ValueError("Empty QA plan")
    project_id = canonical_project_id(root)
    secret = project_secret(root, create=True)
    eff_env = _validate_env(env) or "local"
    eff_rev = revision or _resolve_revision(root)
    started = time.time_ns()
    started_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    results = []
    for item in items:
        begin = time.monotonic()
        outcome = run_file(root, item, timeout, project_id=project_id, secret=secret)
        outcome["trend"] = _trend(item["previous_status"], outcome["status"])
        results.append({**item, **outcome, "duration_ms": round((time.monotonic() - begin) * 1000)})
    status, counts = _summary(results)
    binding = hashlib.sha256(
        json.dumps(
            [project_id, eff_env, eff_rev, sorted((r["path"], r.get("sha256", "")) for r in results)],
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()[:24]
    report: Record = {
        "schema": 2,
        "project": project_id,
        "started_ns": started,
        "started_utc": started_utc,
        "env": eff_env,
        "revision": eff_rev,
        "producer": producer,
        "trust": trust,
        "phase": "run",
        "purpose": "verification",
        "receipt_ref": "",
        "binding_digest": binding,
        "exclude_from_product_stats": False,
        "status": status,
        "counts": counts,
        "results": results,
    }
    report["payload_digest"] = _payload_digest(report)
    raw = json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8")
    if len(raw) > _MAX_REPORT:
        raise ValueError("QA report exceeds 8 MiB. Select a smaller suite.")
    key = f"{started}-{_hash(raw)}"
    folder = _store(root)
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as staging:
        pending = Path(staging) / "report"
        pending.write_bytes(raw)
        os.replace(pending, folder / (key + ".json"))
    qa_history.record_run(root, report, key, hashlib.sha256(raw).hexdigest())
    return review(root, key)


def _render(data: Record) -> str:
    if "plan" in data:
        return "\n".join(f"{row['priority']:>3}  {row['path']}  ({', '.join(row['reasons']) or 'baseline'})"
                         for row in data["plan"])
    if "runs" in data and "cases" in data:
        lines = [f"QA history  runs={len(data['runs'])}  cases={len(data['cases'])}"]
        for c in data["cases"]:
            lines.append(
                f"  {c['case_id']}  {c['state']}  n={c['support']}  fail={c['failures']}  "
                f"flips={c['flips']}  ci=[{c['wilson_low']},{c['wilson_high']}]"
            )
        return "\n".join(lines)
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
    preview.add_argument("--env", default=None, help="Filter history by execution environment")
    preview.add_argument("--json", action="store_true", help="Print JSON")

    run = commands.add_parser("run", help="Run trusted project tests and save the evidence")
    run.add_argument("paths", nargs="*", default=["tests"], help="Project-relative test targets")
    run.add_argument("--changed", action="append", default=[], help="Prioritize impacted tests (repeatable)")
    run.add_argument("--env", default=None, help="Execution environment label")
    run.add_argument("--timeout", type=int, default=120, help="Seconds per test file")
    run.add_argument("--json", action="store_true", help="Print JSON")

    inspect = commands.add_parser("review", help="Read a saved report")
    inspect.add_argument("run_id", nargs="?", help="Defaults to the latest local run")
    inspect.add_argument("--json", action="store_true", help="Print JSON")

    classify = commands.add_parser("feedback", help="Classify one failed or blocked file or case")
    classify.add_argument("run_id", help="Run identifier")
    classify.add_argument("--test", required=True, help="Relative test file recorded in the report")
    classify.add_argument("--case", default=None, help="Optional native case_id recorded in the report")
    classify.add_argument("--label", required=True, choices=("defect", "flaky", "environment"), help="Failure classification")
    classify.add_argument("--json", action="store_true", help="Print JSON")

    hist = commands.add_parser("history", help="Inspect case stability and run history")
    hist.add_argument("paths", nargs="*", default=[], help="Optional project-relative test targets")
    hist.add_argument("--case", default=None, help="Filter by logical case_id")
    hist.add_argument("--env", default=None, help="Filter by execution environment")
    hist.add_argument("--limit", type=int, default=30, help="Maximum number of runs to return")
    hist.add_argument("--rebuild", action="store_true", help="Rebuild disposable SQLite index from verified reports")
    hist.add_argument("--json", action="store_true", help="Print JSON")
    args = parser.parse_args(argv)
    root = Path.cwd().resolve()
    try:
        data, exit_code = qa_routes.dispatch(args.action, args, root)
        print(json.dumps(data, ensure_ascii=False) if args.json else _render(data))
        return exit_code
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"error": str(exc)}) if args.json else f"QA error: {exc}")
        return 2


def _register_default_routes() -> None:
    def _route_plan(args: Any, root: Path) -> tuple[Record, int]:
        return {"plan": plan(root, args.paths, args.changed, env=getattr(args, "env", None))}, 0

    def _route_run(args: Any, root: Path) -> tuple[Record, int]:
        env = getattr(args, "env", None)
        data = execute(root, plan(root, args.paths, args.changed, env=env), args.timeout, env=env)
        return data, qa_routes.exit_for_status(data)

    def _route_review(args: Any, root: Path) -> tuple[Record, int]:
        data = review(root, args.run_id)
        return data, qa_routes.exit_for_status(data)

    def _route_feedback(args: Any, root: Path) -> tuple[Record, int]:
        return feedback(root, args.run_id, args.test, args.label, case_id=getattr(args, "case", None)), 0

    def _route_history(args: Any, root: Path) -> tuple[Record, int]:
        return history(
            root,
            getattr(args, "paths", None),
            case_id=getattr(args, "case", None),
            env=getattr(args, "env", None),
            limit=getattr(args, "limit", 30),
            rebuild=bool(getattr(args, "rebuild", False)),
        ), 0

    for name, fn in (
        ("plan", _route_plan),
        ("run", _route_run),
        ("review", _route_review),
        ("feedback", _route_feedback),
        ("history", _route_history),
    ):
        qa_routes.register_route(name, fn)


_register_default_routes()


if __name__ == "__main__":
    raise SystemExit(main())
