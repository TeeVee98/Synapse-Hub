# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Authenticated, closed-world merge for shadow executions only."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hmac
import json
import re
from typing import Any, Iterable

from tools.orchestration.qa_shards import ShardPlan, sign, verify_plan
from tools.orchestration.qa_workers import Coordinator, Lease, check_lease

Attempt = tuple[str, str, str, int, str]


@dataclass(frozen=True)
class RunBundle:
    manifest_id: str
    received: int
    missing: int
    verdict: str
    workers: tuple[str, ...]
    attempts: tuple[Attempt, ...]


def delivery(plan: ShardPlan, job: Lease, rows: list[dict[str, Any]], key: bytes) -> bytes:
    """Bind normalized evidence to the exact assignment, project and source."""
    body = dict(lease=asdict(job), project=plan.project, source=plan.source_digest, rows=rows)
    return json.dumps([body, sign(key, "shard-v1", body)], allow_nan=False).encode()


def _open(raw: bytes, plan: ShardPlan, key: bytes, now: float) -> tuple[Lease, list[dict[str, Any]]]:
    try:
        body, signature = json.loads(raw)
        if not hmac.compare_digest(sign(key, "shard-v1", body), signature):
            raise ValueError("Invalid delivery signature")
        job = Lease(**body["lease"])
        paths = check_lease(job, plan, key, now)
        if (body["project"], body["source"]) != (plan.project, plan.source_digest):
            raise ValueError("Foreign delivery")
        rows = body["rows"]
        if tuple(row["path"] for row in rows) != paths:
            raise ValueError("Incomplete or foreign lane")
        return job, rows
    except (TypeError, KeyError, RecursionError) as exc:
        raise ValueError("Malformed delivery") from exc


def _attempts(row: dict[str, Any], digest: str) -> list[Attempt]:
    if row.get("sha256") != digest or row.get("status") not in ("passed", "failed", "blocked"):
        raise ValueError("Invalid file evidence")
    entries = row.get("attempts")
    if not isinstance(entries, list) or not entries:
        raise ValueError("Missing attempts")
    counters: dict[str, int] = {}
    tokens: dict[str, str] = {}
    result = []
    for item in entries:
        if not isinstance(item, dict):
            raise ValueError("Malformed attempt")
        case, token = item.get("case_id"), item.get("param_token")
        if not isinstance(case, str) or not re.fullmatch("[a-f0-9]{24}", case):
            raise ValueError("Invalid case")
        if not isinstance(token, str) or tokens.setdefault(case, token) != token:
            raise ValueError("Inconsistent parameter identity")
        number, outcome = item.get("attempt"), item.get("outcome")
        if type(number) is not int or number != counters.get(case, 0) + 1:
            raise ValueError("Duplicate or missing attempt")
        if outcome not in ("passed", "failed", "skipped", "blocked"):
            raise ValueError("Invalid outcome")
        counters[case] = number
        result.append((row["path"], case, token, number, outcome))
    return result


def merge(coordinator: Coordinator, deliveries: Iterable[bytes], *, project: str, revision: str,
          source_digest: str, key: bytes, now: float) -> RunBundle:
    """Validate the complete batch before committing any new delivery fingerprints."""
    plan = coordinator.plan
    verify_plan(plan, project=project, revision=revision, source_digest=source_digest, key=key, now=now)
    if coordinator.cancelled:
        raise ValueError("Run cancelled")
    staged = Coordinator.restore(coordinator.snapshot(), project=project, revision=revision,
                                 source_digest=source_digest, key=key, now=now)
    expected = {item.path: item.sha256 for item in plan.work}
    seen: set[str] = set()
    workers: set[str] = set()
    attempts: list[Attempt] = []
    states: set[str] = set()
    for raw in deliveries:
        job, rows = _open(raw, plan, key, now)
        staged.complete(job, raw, key=key, now=now)
        if job.unit_id in seen:
            continue
        seen.add(job.unit_id)
        workers.add(job.worker)
        for row in rows:
            evidence = _attempts(row, expected[row["path"]])
            attempts.extend(evidence)
            states.update(a[-1] for a in evidence)
            states.add(row["status"])
            if row.get("exit_code") != 0:
                states.add("blocked")
    coordinator.completed.update(staged.completed)
    received = len({a[0] for a in attempts})
    missing = len(expected) - received
    verdict = "failed" if "failed" in states else "passed" if states == {"passed"} else "blocked"
    return RunBundle(plan.plan_id, received, missing, "blocked" if missing else verdict,
                     tuple(sorted(workers)), tuple(sorted(attempts)))
