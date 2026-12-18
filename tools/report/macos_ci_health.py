# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Classify GitHub job snapshots without retaining annotations or invoking GitHub."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime

ARM_JOB = "Seven-workflow acceptance on macos-latest"
SUMMARY = "Final DoD: Quality Gatekeeper Acceptance"
ACQUISITION = "the job was not acquired by runner of type hosted even after multiple attempts"


@dataclass(frozen=True)
class MacJobEvidence:
    run_id: int
    attempt: int
    job_id: int
    sha: str
    lane: str
    reason: str
    dispatch_to_step_seconds: float | None
    execution_seconds: float | None


def _positive(value: object) -> int:
    return value if type(value) is int and value > 0 else 0


def _seconds(start: object, end: object) -> float | None:
    if not isinstance(start, str) or not isinstance(end, str):
        return None
    try:
        a, b = (datetime.fromisoformat(value.replace("Z", "+00:00")) for value in (start, end))
    except ValueError:
        return None
    return (b - a).total_seconds() if a.tzinfo and b.tzinfo and b >= a else None


def unique_jobs(pages: Iterable[list[dict[str, object]]]) -> Iterator[dict[str, object]]:
    """GitHub copies completed jobs into later attempts with new database IDs."""
    seen = set()
    for page in pages:
        for job in page:
            started = job.get("started_at")
            key = (job.get("run_id"), job.get("name"), started or job.get("id"),
                   job.get("completed_at"), job.get("runner_name"), str(job.get("steps")))
            if key not in seen:
                seen.add(key)
                yield job


def classify_job(job: dict[str, object], annotations: list[dict[str, object]]) -> MacJobEvidence:
    steps = job.get("steps")
    first = steps[0].get("started_at") if isinstance(steps, list) and steps and isinstance(steps[0], dict) else None
    result = job.get("conclusion")
    messages = [str(a.get("message", "")).strip().lower() for a in annotations if isinstance(a, dict)]
    text = "\n".join(messages)
    reason = "unknown"
    if result == "cancelled":
        if "superseded" in text:
            reason = "superseded"
        elif "cancelled by" in text or "canceled by" in text:
            reason = "cancelled"
        elif (job.get("status") == "completed" and job.get("runner_name") == "" and steps == []
              and ACQUISITION in messages):
            reason = "capacity"
    elif result == "failure":
        if "timeoutexpired" in text:
            reason = "process_timeout"
        elif "assertionerror" in text:
            reason = "assertion"
    elif result in ("success", "timed_out", "skipped"):
        reason = str(result)
    sha = str(job.get("head_sha", ""))
    return MacJobEvidence(
        _positive(job.get("run_id")), _positive(job.get("run_attempt")), _positive(job.get("id")),
        sha if re.fullmatch("[0-9a-f]{40}", sha) else "", str(job.get("name", ""))[:128], reason,
        _seconds(job.get("started_at"), first), _seconds(first, job.get("completed_at")),
    )


def retry_eligible(evidence: MacJobEvidence, current_sha: str) -> bool:
    return (evidence.reason == "capacity" and evidence.lane == ARM_JOB and evidence.attempt == 1
            and evidence.job_id > 0 and evidence.run_id > 0 and evidence.sha != "" and evidence.sha == current_sha)


def candidate(jobs: list[dict[str, object]], annotations: list[dict[str, object]],
              run_id: int, current_sha: str) -> int | None:
    """Return one abandoned job only when all independent jobs are accounted for."""
    targets = [job for job in jobs if job.get("name") == ARM_JOB]
    if len(targets) != 1:
        return None
    for job in jobs:
        if job.get("run_id") != run_id or job.get("status") != "completed" or job.get("head_sha") != current_sha:
            return None
        if job.get("name") == SUMMARY and job.get("conclusion") == "failure":
            continue
        if job is not targets[0] and job.get("conclusion") not in ("success", "skipped"):
            return None
    evidence = classify_job(targets[0], annotations)
    return evidence.job_id if retry_eligible(evidence, current_sha) else None
