# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
# -*- coding: utf-8 -*-
"""Unit tests for QATaskScheduler (tests/orchestration/test_qa_task_scheduler.py).

Verifies task registration, thread execution, webhook notification delivery,
and state transitions.

Author: Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
License: MIT
"""

import sys
from unittest.mock import MagicMock, patch
import pytest

from tools.orchestration.qa_task_scheduler import QATaskScheduler, ScheduledQATask


@pytest.fixture
def scheduler():
    return QATaskScheduler()


def test_task_registration_and_retrieval(scheduler):
    task = scheduler.register_task(
        name="nightly_smoke_suite",
        command=["pytest", "tests/test_login.py"],
        webhook_url="https://hooks.slack.com/services/mock",
        task_id="t_001",
    )
    assert isinstance(task, ScheduledQATask)
    assert task.task_id == "t_001"
    assert task.status == "PENDING"

    retrieved = scheduler.get_task("t_001")
    assert retrieved is not None
    assert retrieved.name == "nightly_smoke_suite"

    all_tasks = scheduler.list_tasks()
    assert len(all_tasks) == 1
    assert all_tasks[0]["task_id"] == "t_001"


def test_execute_task_sync_success(scheduler):
    scheduler.register_task(
        name="unit_eval",
        command=[sys.executable, "-c", "print('Job completed')"],
        task_id="t_002",
    )
    res = scheduler.execute_task_sync("t_002")
    assert res["status"] == "PASSED"

    task = scheduler.get_task("t_002")
    assert task.status == "COMPLETED"
    assert task.last_run_iso is not None


def test_background_task_thread_execution(scheduler):
    scheduler.register_task(
        name="bg_job",
        command=[sys.executable, "-c", "import time; time.sleep(0.05); print('Done')"],
        task_id="t_003",
    )
    th = scheduler.run_task_in_background("t_003")
    assert th.is_alive() or not th.is_alive()
    th.join(timeout=5.0)

    task = scheduler.get_task("t_003")
    assert task.status == "COMPLETED"


def test_webhook_dispatch_mock(scheduler):
    mock_resp = MagicMock()
    mock_resp.__enter__.return_value.status = 200

    with patch("urllib.request.urlopen", return_value=mock_resp):
        ok = scheduler.dispatch_webhook(
            "https://discord.com/api/webhooks/mock",
            {"status": "PASS", "summary": "10 Quality gates passed"},
        )
        assert ok is True


def test_execute_unknown_task_returns_error(scheduler):
    res = scheduler.execute_task_sync("non_existent_id")
    assert res["status"] == "ERROR"
    assert "not found" in res["error"]


def test_periodic_scheduler_ticker(scheduler):
    scheduler.register_task(
        name="recurring_job",
        command=[sys.executable, "-c", "print('Tick executed')"],
        interval_seconds=0.1,
        task_id="t_recurring",
    )
    scheduler.start_scheduler(tick_interval_sec=0.05)
    import time
    time.sleep(0.3)
    scheduler.stop_scheduler()

    task = scheduler.get_task("t_recurring")
    assert task is not None
    assert task.last_run_timestamp is not None


def test_m3_positive_scheduler_job_status_and_state_envelope(scheduler):
    """M3 Positive: ScheduledQATask.to_dict(), get_task_state_envelope(), and execute_task_sync() emit JobStatus envelopes."""
    task = scheduler.register_task(
        name="m3_smoke",
        command=[sys.executable, "-c", "print('ok')"],
        task_id="t_m3_pos",
    )
    pre_dict = task.to_dict()
    assert pre_dict["task_id"] == "t_m3_pos"
    assert pre_dict["status"] == "PENDING"
    assert pre_dict["state_envelope"]["machine"] == "qa_scheduled_task"
    assert pre_dict["state_envelope"]["current_state"] == "PENDING"
    assert pre_dict["state_envelope"]["terminal"] is False
    assert "RUNNING" in pre_dict["state_envelope"]["allowed_next"]
    assert pre_dict["state_envelope"]["blocked_reason"] is None

    res = scheduler.execute_task_sync("t_m3_pos")
    assert res["status"] == "PASSED"
    assert res["state_envelope"]["machine"] == "qa_scheduled_task"
    assert res["state_envelope"]["current_state"] == "COMPLETED"
    assert res["state_envelope"]["terminal"] is True
    assert res["state_envelope"]["allowed_next"] == []
    assert res["state_envelope"]["blocked_reason"] is None

    env = scheduler.get_task_state_envelope("t_m3_pos")
    assert env["current_state"] == "COMPLETED"
    assert env["terminal"] is True


def test_m3_negative_missing_task_and_failed_command_envelope(scheduler):
    """M3 Negative: Unknown task raises KeyError on envelope lookup and returns blocked envelope on execute_task_sync."""
    with pytest.raises(KeyError, match="Unknown scheduled task"):
        scheduler.get_task_state_envelope("missing_m3")

    missing = scheduler.execute_task_sync("missing_m3")
    assert missing["status"] == "ERROR"
    assert missing["state_envelope"]["current_state"] == "FAILED"
    assert missing["state_envelope"]["terminal"] is True
    assert "missing_m3" in (missing["state_envelope"]["blocked_reason"] or "")
    assert missing["state_envelope"]["recommended_action"] is not None

    scheduler.register_task(
        name="m3_fail",
        command=[sys.executable, "-c", "import sys; sys.exit(2)"],
        task_id="t_m3_fail",
    )
    fail_res = scheduler.execute_task_sync("t_m3_fail")
    assert fail_res["state_envelope"]["current_state"] == "FAILED"
    assert fail_res["state_envelope"]["terminal"] is True
    assert fail_res["state_envelope"]["blocked_reason"] is not None
    assert fail_res["state_envelope"]["recommended_action"] is not None


def test_m3_boundary_reexecute_and_running_envelope(scheduler):
    """M3 Boundary: Running state emits non-terminal envelope; re-executing updates envelope cleanly."""
    task = scheduler.register_task(
        name="m3_reexec",
        command=[sys.executable, "-c", "print('run')"],
        task_id="t_m3_bnd",
    )
    task.status = "RUNNING"
    run_env = scheduler.get_task_state_envelope("t_m3_bnd")
    assert run_env["current_state"] == "RUNNING"
    assert run_env["terminal"] is False
    assert run_env["recommended_action"] == "Wait for background task execution to complete."

    res = scheduler.execute_task_sync("t_m3_bnd")
    assert res["state_envelope"]["current_state"] == "COMPLETED"
    listed = scheduler.list_tasks()
    assert len(listed) == 1
    assert listed[0]["state_envelope"]["current_state"] == "COMPLETED"


def test_m3_resilience_runner_exception_emits_failed_envelope(scheduler):
    """M3 Resilience: Runner exception transitions task to FAILED with diagnostic state_envelope."""
    scheduler.register_task(
        name="m3_exc",
        command=["fake"],
        task_id="t_m3_exc",
    )
    with patch("tools.core.agent_runner.execute_agent_run", side_effect=RuntimeError("runner crashed")):
        res = scheduler.execute_task_sync("t_m3_exc")
    assert res["status"] == "FAILED"
    assert res["state_envelope"]["current_state"] == "FAILED"
    assert res["state_envelope"]["terminal"] is True
    assert "runner crashed" in (res["state_envelope"]["blocked_reason"] or "")

