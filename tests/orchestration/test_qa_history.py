# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Acceptance contract for immutable schema 2 reports and disposable SQLite history index."""
from __future__ import annotations

from contextlib import closing
from dataclasses import FrozenInstanceError
import hashlib
import importlib
import json
from pathlib import Path
from typing import Any

import pytest

_MODULE_PATH = Path(__file__).resolve().parents[2] / "tools" / "orchestration" / "qa_history.py"


def _qa_history() -> Any:
    assert _MODULE_PATH.is_file(), "tools/orchestration/qa_history.py is not implemented yet"
    return importlib.import_module("tools.orchestration.qa_history")


def _write_schema1_report(root: Path, started_ns: int = 1700000000000000001) -> str:
    payload = {
        "schema": 1,
        "started_ns": started_ns,
        "status": "passed",
        "counts": {"passed": 1, "failed": 0, "skipped": 0},
        "results": [
            {
                "path": "tests/test_legacy.py",
                "engine": "pytest",
                "sha256": "0" * 64,
                "previous_status": "",
                "previous_run": "",
                "priority": 0,
                "reasons": [],
                "status": "passed",
                "exit_code": 0,
                "trend": "first_run",
                "duration_ms": 42,
                "cases": [{"name": "test_legacy", "status": "passed"}],
            }
        ],
    }
    raw = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    key = f"{started_ns}-{hashlib.sha256(raw).hexdigest()[:20]}"
    store = root / ".synapse/runtime/qa"
    store.mkdir(parents=True, exist_ok=True)
    (store / f"{key}.json").write_bytes(raw)
    return key


def _sample_schema2_report(
    started_ns: int,
    *,
    project: str = "shop",
    env: str = "linux",
    revision: str = "rev1",
    trust: str = "local",
    producer: str = "local",
    duration_ms: int | None = 120,
    outcome_retry: str = "passed",
    exclude_from_product_stats: bool = False,
) -> tuple[dict[str, Any], str, str]:
    attempts = [
        {
            "case_id": "case_tax_001",
            "name": "test_tax",
            "suite": "TestTax",
            "param_token": "hmac:aaaa1111bbbb2222cccc",
            "attempt": 1,
            "outcome": "failed",
            "duration_ms": duration_ms,
            "ordinal": 1,
            "error_kind": "AssertionError",
        },
        {
            "case_id": "case_tax_001",
            "name": "test_tax",
            "suite": "TestTax",
            "param_token": "hmac:aaaa1111bbbb2222cccc",
            "attempt": 2,
            "outcome": outcome_retry,
            "duration_ms": None,
            "ordinal": 2,
            "error_kind": "",
        },
    ]
    report = {
        "schema": 2,
        "project": project,
        "started_ns": started_ns,
        "started_utc": "2026-12-22T04:00:00Z",
        "env": env,
        "revision": revision,
        "producer": producer,
        "trust": trust,
        "phase": "run",
        "purpose": "verification",
        "receipt_ref": "",
        "binding_digest": "bind_abc",
        "exclude_from_product_stats": exclude_from_product_stats,
        "status": "failed",
        "counts": {"passed": 1, "failed": 1, "skipped": 0},
        "results": [
            {
                "path": "tests/test_tax.py",
                "engine": "pytest",
                "sha256": "1" * 64,
                "junit_sha256": "2" * 64,
                "previous_status": "",
                "previous_run": "",
                "priority": 0,
                "reasons": [],
                "status": "failed",
                "exit_code": 1,
                "trend": "first_run",
                "duration_ms": 200,
                "runner_duration_ms": 180,
                "cases": [
                    {"name": "test_tax", "status": "failed"},
                    {"name": "test_tax", "status": outcome_retry},
                ],
                "attempts": attempts,
            }
        ],
    }
    body_bytes = json.dumps(report, sort_keys=True, separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256(body_bytes).hexdigest()
    report["payload_digest"] = digest
    raw = json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8")
    run_id = f"{started_ns}-{hashlib.sha256(raw).hexdigest()[:20]}"
    return report, run_id, hashlib.sha256(raw).hexdigest()


def test_positive_schema2_execute_idempotent_ingest_and_rebuild(tmp_path: Path) -> None:
    import sqlite3
    from tools.orchestration import qa_platform as qa

    qh = _qa_history()
    legacy_key = _write_schema1_report(tmp_path)
    legacy = qa.review(tmp_path, legacy_key)
    assert legacy["schema"] == 1 and legacy["status"] == "passed"
    assert "case_feedback" not in legacy

    test_file = tmp_path / "tests/test_m3.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("def test_ok() -> None: assert 2 + 2 == 4\n", encoding="utf-8")
    executed = qa.execute(tmp_path, qa.plan(tmp_path, ["tests"], []), 30, env="win-py312", revision="abc123")
    assert executed["schema"] == 2
    assert executed["status"] == "passed"
    assert executed["env"] == "win-py312"
    assert executed["revision"] == "abc123"
    assert executed["trust"] == "local"
    assert qa.review(tmp_path, executed["run_id"]) == executed
    db_file = qh.index_path(tmp_path)
    assert db_file.is_file()

    # Double import yields identical row counts
    rep, run_id, sha = _sample_schema2_report(1700000000000000100)
    raw_bytes = json.dumps(rep, ensure_ascii=False, indent=2).encode("utf-8")
    run_id = f"{rep['started_ns']}-{hashlib.sha256(raw_bytes).hexdigest()[:20]}"
    sha = hashlib.sha256(raw_bytes).hexdigest()
    (tmp_path / ".synapse/runtime/qa" / f"{run_id}.json").write_bytes(raw_bytes)
    batch1 = qh.record_run(tmp_path, rep, run_id, sha)
    batch2 = qh.record_run(tmp_path, rep, run_id, sha)
    assert isinstance(batch1, qh.HistoryBatch)
    assert batch1 == batch2
    assert batch1.schema == 2 and batch1.complete is True
    with pytest.raises(FrozenInstanceError):
        batch1.schema = 1  # type: ignore[misc]

    # Preserves attempt 1 failure before attempt 2 retry and NULL duration_ms
    attempts = qh.load_attempts(tmp_path, case_id="case_tax_001")
    assert [(a["attempt"], a["outcome"], a["duration_ms"]) for a in attempts] == [
        (1, "failed", 120),
        (2, "passed", None),
    ]

    # Separate trusted_ci producer from local
    ci_rep, _, _ = _sample_schema2_report(1700000000000000200, trust="trusted_ci", producer="ci")
    ci_raw = json.dumps(ci_rep, ensure_ascii=False, indent=2).encode("utf-8")
    ci_id = f"{ci_rep['started_ns']}-{hashlib.sha256(ci_raw).hexdigest()[:20]}"
    ci_sha = hashlib.sha256(ci_raw).hexdigest()
    (tmp_path / ".synapse/runtime/qa" / f"{ci_id}.json").write_bytes(ci_raw)
    qh.record_run(tmp_path, ci_rep, ci_id, ci_sha)
    assert len(qh.load_attempts(tmp_path, case_id="case_tax_001", trust="local")) == 2
    assert len(qh.load_attempts(tmp_path, case_id="case_tax_001", trust="trusted_ci")) == 2

    # Trace links stored in the SAME database survive rebuild
    with closing(sqlite3.connect(db_file)) as conn, conn:
        qh.store_trace_links_db(conn, [
            {"project": "shop", "manual_case_id": "TC-01", "case_id": "case_tax_001", "requirement_id": "REQ-01", "revision": "rev1"}
        ])
        assert len(qh.query_trace_links_db(conn, project="shop", manual_case_id="TC-01")) == 1

    # Record feedback and verify crash recovery rebuild after deleting/corrupting SQLite
    qa.feedback(tmp_path, run_id, "tests/test_tax.py", "defect")
    db_file.write_bytes(b"corrupted sqlite bytes")
    rebuilt = qh.rebuild_index(tmp_path)
    assert rebuilt["runs_indexed"] == 4
    assert rebuilt["schema1_runs"] == 1
    assert rebuilt["schema2_runs"] == 3
    assert rebuilt["rejected"] == []
    assert len(qh.load_attempts(tmp_path, case_id="case_tax_001")) == 4
    runs_after = qh.list_runs(tmp_path, limit=10)
    assert len(runs_after) == 4

    # Verify DB integrity invariants: meta project_id, index, foreign keys, payload_digest, started_utc
    assert qh._digest_obj({"b": 1, "a": 2}) == qh._digest_obj({"a": 2, "b": 1})
    assert qh._digest_obj({"k": "\u00e9"}) == hashlib.sha256(b'{"k":"\\u00e9"}').hexdigest()
    target_run = next(r for r in runs_after if r["run_id"] == run_id)
    assert target_run["started_utc"] == "2026-12-22T04:00:00Z"
    assert target_run["payload_digest"] == rep["payload_digest"]
    assert target_run["complete"] == 1
    with closing(qh._connect(db_file)) as conn:
        assert conn.execute("SELECT value FROM meta WHERE key='project_id'").fetchone()[0]
        assert conn.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='idx_attempts_case'").fetchone()
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO file_outcomes VALUES('missing_run', 'a.py', 'passed', 1, 'x')")

    # Inconsistent blocked child under passed header must mark batch complete=False
    blocked_rep = {**rep, "status": "passed", "results": [{**rep["results"][0], "status": "blocked", "attempts": []}]}
    blocked_fields = qh._extract_run_fields(blocked_rep, run_id, sha)
    assert blocked_fields["complete"] == 0
    assert len(blocked_rep["results"]) == 1
    assert qh._extract_run_fields({**rep, "status": "blocked", "results": [{**rep["results"][0], "status": "passed"}]}, run_id, sha)["complete"] == 0


def test_negative_conflicting_replay_and_tampered_report_rejected(tmp_path: Path) -> None:
    qh = _qa_history()
    rep, run_id, sha = _sample_schema2_report(1700000000000000300, outcome_retry="passed")
    qh.record_run(tmp_path, rep, run_id, sha)

    # Conflicting payload under same run_id / execution key raises ValueError
    conflict_rep, _, _ = _sample_schema2_report(1700000000000000300, outcome_retry="failed")
    with pytest.raises(ValueError, match="[Cc]onflict"):
        qh.record_run(tmp_path, conflict_rep, run_id, "deadbeef" * 8)

    # Tampered JSON file on disk is rejected during rebuild_index
    store = tmp_path / ".synapse/runtime/qa"
    bad_raw = json.dumps({**rep, "status": "passed"}).encode("utf-8")
    bad_id = f"{rep['started_ns'] + 1}-{hashlib.sha256(b'original').hexdigest()[:20]}"
    (store / f"{bad_id}.json").write_bytes(bad_raw)
    rebuilt = qh.rebuild_index(tmp_path)
    assert bad_id in rebuilt["rejected"]


def test_boundary_empty_project_excluded_runs_and_missing_durations(tmp_path: Path) -> None:
    qh = _qa_history()
    # Read-only queries on empty project create ZERO files under .synapse
    assert qh.load_attempts(tmp_path) == []
    assert qh.list_runs(tmp_path) == []
    assert not (tmp_path / ".synapse").exists()

    # Excluded runs (e.g. Red/Mutation/diagnostic) omitted by default unless include_excluded=True
    rep, run_id, sha = _sample_schema2_report(
        1700000000000000400,
        duration_ms=None,
        exclude_from_product_stats=True,
    )
    qh.record_run(tmp_path, rep, run_id, sha)
    assert qh.load_attempts(tmp_path, include_excluded=False) == []
    incl = qh.load_attempts(tmp_path, include_excluded=True)
    assert len(incl) == 2
    assert incl[0]["duration_ms"] is None and incl[1]["duration_ms"] is None


def test_resilience_read_only_fallback_without_sqlite_and_feedback_preservation(tmp_path: Path) -> None:
    qh = _qa_history()
    rep, _, _ = _sample_schema2_report(1700000000000000500)
    raw = json.dumps(rep, ensure_ascii=False, indent=2).encode("utf-8")
    run_id = f"{rep['started_ns']}-{hashlib.sha256(raw).hexdigest()[:20]}"
    store = tmp_path / ".synapse/runtime/qa"
    store.mkdir(parents=True)
    (store / f"{run_id}.json").write_bytes(raw)

    # Reading before SQLite exists scans verified JSON without creating history.sqlite3
    loaded = qh.load_attempts(tmp_path, case_id="case_tax_001")
    assert len(loaded) == 2
    assert not qh.index_path(tmp_path).exists()
    runs = qh.list_runs(tmp_path)
    assert len(runs) == 1 and runs[0]["run_id"] == run_id
    assert not qh.index_path(tmp_path).exists()
