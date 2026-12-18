# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

from pathlib import Path

import pytest


def health():
    assert Path(__file__).resolve().parents[2].joinpath("tools/report/macos_ci_health.py").is_file()
    from tools.report import macos_ci_health
    return macos_ci_health


JOB = dict(id=10, run_id=42, run_attempt=1, head_sha="a" * 40, runner_name="", steps=[],
           name="Seven-workflow acceptance on macos-latest", conclusion="cancelled",
           status="completed", started_at="2026-12-17T12:00:00Z")
NOTES = [{"message": "The job was not acquired by Runner of type hosted even after multiple attempts"}]


def test_positive_capacity():
    m = health()
    ev = m.classify_job(JOB, NOTES)
    assert ev.reason == "capacity" and ev.execution_seconds is None
    assert m.retry_eligible(ev, JOB["head_sha"])
    assert not m.retry_eligible(ev, "b"*40)
    assert not m.retry_eligible(m.classify_job(dict(JOB, run_attempt=2), NOTES), JOB["head_sha"])


@pytest.mark.parametrize("change", [
    {"runner_name": "runner"}, {"steps": [{}]}, {"steps": None}, {"runner_name": None},
    {"conclusion": "failure"}, {"status": "queued"}, {"id": True}, {"run_id": 0},
    {"name": "Other"}, {"run_attempt": None}, {"head_sha": "bad"},
])
def test_negative_ambiguous_job(change):
    m = health()
    assert not m.retry_eligible(m.classify_job(dict(JOB, **change), NOTES), JOB["head_sha"])


def test_boundary_missing():
    m = health()
    assert m.classify_job({}, []).reason == "unknown"
    assert m.classify_job(JOB, []).reason == "unknown"
    assert m.classify_job(JOB, [{"message": "Cancelled by user"}]).reason == "cancelled"
    assert m.classify_job(JOB, [{"message": "Superseded by a newer run"}]).reason == "superseded"


def test_cli_attempts_and_durations():
    m = health()
    job = dict(JOB, runner_name="mac", conclusion="success", created_at=JOB["started_at"],
               started_at="2026-12-17T12:01:30Z", completed_at="2026-12-17T12:02:00Z",
               steps=[{"started_at": "2026-12-17T12:01:30Z"}])
    ev = m.classify_job(job, [])
    assert ev.dispatch_to_step_seconds == 90 and ev.execution_seconds == 30
    for missing in (None, "bad", "2026-12-17T12:01:31Z"):
        assert m.classify_job(dict(job, created_at=missing), []).dispatch_to_step_seconds is None
    assert m.classify_job(dict(job, conclusion="failure"), [{"message":"AssertionError"}]).reason == "assertion"
    assert m.classify_job(dict(job, conclusion="failure"), [{"message":"subprocess.TimeoutExpired"}]).reason == "process_timeout"
    assert list(m.unique_jobs([[job], [dict(job, id=12, run_attempt=2)]])) == [job]
    assert len(list(m.unique_jobs([[job], [dict(job, id=13, started_at="2026-12-17T12:03:00Z")]]))) == 2


def test_positive_recovery_scope():
    m = health()
    summary = dict(JOB, id=11, name="Final DoD: Quality Gatekeeper Acceptance", conclusion="failure")
    assert m.candidate([JOB, summary], NOTES, 42, JOB["head_sha"]) == 10
    for other in (dict(summary, name="Tests"), JOB, dict(summary, status="in_progress")):
        assert m.candidate([JOB, other], NOTES, 42, JOB["head_sha"]) is None
    assert m.candidate([JOB], NOTES, 41, JOB["head_sha"]) is None
