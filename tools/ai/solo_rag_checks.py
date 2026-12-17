#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Run fixed offline evaluators against private snapshots. Never retain evaluator payloads."""

from dataclasses import asdict, dataclass
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from tools.ai.solo_rag_context import RagIntent, classify_solo_rag
from tools.ai.solo_rag_inputs import Bundle, RagInputs, inspect_inputs, resolve_solo_rag_inputs


@dataclass(frozen=True)
class RagResult:
    check: str
    status: str
    reason: str
    evaluated: int
    failed: int


_TOOLS = Path(__file__).resolve().parents[1]
_BENCH = "tools/lint/ai_eval_sentinel.py"
_AGENT = "tools/ai/agent_aut_harness.py"
_FIELDS = {"citations": "citation_policy", "embedding": "embedding_policy"}
_VERDICTS = {"PASS", "BLOCKED_SECURITY", "FAIL_HALLUCINATION", "FAIL_IRRELEVANT", "FAIL_CITATION", "FAIL_EMBEDDING"}


def _error(reason: str) -> RagResult:
    return RagResult("evaluation", "error", reason, 0, 0)


def select_rag(root: str, task: str, targets: tuple[str, ...], references: tuple[str, ...]) -> tuple[RagIntent, RagInputs] | None:
    intent = classify_solo_rag(task, targets, ())
    if not intent.checks and not references and "target" not in intent.signals:
        return None
    selected = references
    if not selected:
        files = [Path(t) for t in targets if t.endswith(".json") and "openapi" not in t.lower()]
        names = ("cases.json", "cassette.json", "transcript.json", "policy.json")
        folders = {f.parent for f in files if f.name in names and (Path(root) / f).is_file()}
        selected = tuple(str(folder / name) for folder in sorted(folders) for name in names
                         if (Path(root) / folder / name).is_file())
    return intent, resolve_solo_rag_inputs(root, intent, selected)


def _benchmark_results(rows: list[Bundle], report: Bundle, checks: list[str]) -> list[RagResult]:
    evaluated = report["evaluations"]
    if not isinstance(evaluated, list) or len(evaluated) != len(rows) or not rows:
        raise ValueError("coverage")
    results = []
    # A targeted policy audit must still expose a blocked safety verdict.
    if "quality" not in checks and any(item["evaluation"]["verdict"] == "BLOCKED_SECURITY" for item in evaluated):
        checks = ["safety", *checks]
    for check in checks:
        failures: list[str] = []
        count = 0
        for number, (row, output) in enumerate(zip(rows, evaluated, strict=True), 1):
            verdict = output["evaluation"]["verdict"]
            if verdict not in _VERDICTS:
                raise ValueError("verdict")
            if check in _FIELDS:
                if _FIELDS[check] not in row:
                    continue
                key = "citation_check" if check == "citations" else "embedding_check"
                passed = output[key]["passed"]
            elif check == "safety":
                passed = verdict != "BLOCKED_SECURITY"
            else:
                passed = verdict in {"PASS", "FAIL_CITATION", "FAIL_EMBEDDING"}
            if type(passed) is not bool:
                raise ValueError("malformed")
            count += 1
            if not passed:
                reason = verdict if check in ("quality", "safety") else "FAIL_" + ("CITATION" if check == "citations" else "EMBEDDING")
                failures.append(f"{reason}@{number}")
        if not count:
            raise ValueError("empty")
        results.append(RagResult(check, "failed" if failures else "passed",
                                 ",".join(sorted(set(failures))), count, len(failures)))
    return results


def _agent_result(report: Bundle) -> RagResult:
    if type(report["passed"]) is not bool or type(report["trajectory_ok"]) is not bool:
        raise ValueError("malformed")
    passed = report["passed"] and report["trajectory_ok"]
    rules = [f"{v['rule_id']}@{int(v['turn_index'])}" for v in report["violations"]]
    return RagResult("retrieval_scope", "passed" if passed else "failed", ",".join(rules), 1, int(not passed))


def _invoke(tool: str, group: Bundle, checks: list[str]) -> list[RagResult]:
    benchmark = tool == _BENCH
    command = [sys.executable, str(_TOOLS.parent / tool), "--json"]
    roles = ("cases",) if benchmark else ("cassette", "transcript", "policy")
    try:
        with TemporaryDirectory(prefix="solo-eval-") as work:
            for role in roles:
                path = Path(work) / (role + ".json")
                path.write_text(json.dumps(group[role]), encoding="utf-8")
                command.extend(["--benchmark" if benchmark else "--" + role, str(path)])
            if not benchmark:
                command.append("--gate")
            elif "quality" in checks:
                command.extend(["--gate-safety", "--gate-faithfulness", "0.85"])
            proc = subprocess.run(command, cwd=work, capture_output=True, text=True, encoding="utf-8", timeout=20)
        if proc.returncode == 2:
            return [_error("invalid_input")]
        report = json.loads(proc.stdout)
        if report.get("error_code") == "INVALID_INPUT":
            return [_error("invalid_input")]
        results = _benchmark_results(group["cases"], report, checks) if benchmark else [_agent_result(report)]
        if proc.returncode not in (0, 1) or (proc.returncode and all(r.status == "passed" for r in results)):
            return [_error("evaluator_exit")]
        return results
    except subprocess.TimeoutExpired:
        return [_error("timeout")]
    except OSError:
        return [_error("unavailable")]
    except (ValueError, KeyError, TypeError, AttributeError):
        return [_error("invalid_report")]


def _run_group(group: Bundle, intent: RagIntent, missing: tuple[str, ...]) -> list[tuple[str, list[RagResult]]]:
    runs = []
    rows = group.get("cases", [])
    checks = [key for key, field in _FIELDS.items() if any(field in row for row in rows)]
    if "quality" in intent.required or not checks:
        checks.insert(0, "quality")
    if rows and not any("row[" in gap for gap in missing):
        runs.append((_BENCH, _invoke(_BENCH, group, checks)))
    scope = group.get("policy", {}).get("trajectory", {})
    if "retrieval_scope" in scope and {"cassette", "transcript"} <= group.keys():
        if not any("trajectory." in gap for gap in missing):
            runs.append((_AGENT, _invoke(_AGENT, group, ["retrieval_scope"])))
    return runs


def _verify(root: str, intent: RagIntent, inputs: RagInputs) -> tuple[list[RagResult], list[dict[str, object]]]:
    if inputs.conflicts:
        return [], []
    current, groups = inspect_inputs(root, intent, inputs.paths)
    if inputs != current:
        return [_error("inputs_changed")], []
    results: list[RagResult] = []
    adapters: list[dict[str, object]] = []
    for folder, group in groups.items():
        gaps = tuple(gap for gap in inputs.missing if len(groups) == 1 or gap.startswith(folder + "/"))
        for tool, outcomes in _run_group(group, intent, gaps):
            results.extend(outcomes)
            ok = all(r.status == "passed" for r in outcomes)
            adapters.append(dict(tool=tool, domain="11-ai-and-prompting", input_file=folder,
                                 exit_code=0 if ok else 1, passed=ok, evidence=[asdict(r) for r in outcomes]))
    if resolve_solo_rag_inputs(root, intent, inputs.paths) != current:
        results.append(_error("inputs_changed"))
    return results, adapters


def evaluate_solo_rag(root: str, intent: RagIntent, inputs: RagInputs) -> tuple[RagResult, ...]:
    return tuple(_verify(root, intent, inputs)[0])


def rag_evidence(root: str, intent: RagIntent, inputs: RagInputs) -> tuple[Bundle, list[dict[str, object]]]:
    results, adapters = _verify(root, intent, inputs)
    status = "passed"
    if inputs.conflicts or inputs.missing:
        status = "invalid" if any(c.startswith("invalid:") for c in inputs.conflicts) else "needs_input"
    elif not results or any(r.status == "error" for r in results):
        status = "error"
    elif any(r.failed for r in results):
        status = "failed"
    return dict(status=status, passed=status == "passed", digest=inputs.digest, paths=list(inputs.paths),
                signals=list(intent.signals), missing=list(inputs.missing), conflicts=list(inputs.conflicts),
                results=[asdict(r) for r in results]), adapters
