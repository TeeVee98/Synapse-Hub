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


def test_tc26_m23j_static_parameterized_queries_and_filters(tmp_path: Path) -> None:
    """TC-26 (M23J): Filtered/unfiltered SQL reads match across projects, limits, and combined filters with zero #nosec."""
    qh = _qa_history()
    src = (Path(__file__).resolve().parents[2] / "tools/orchestration/qa_history.py").read_text(encoding="utf-8")
    assert "nosec" not in src.lower()

    # Empty project reads return [] cleanly
    assert qh.list_runs(tmp_path, limit=5) == []
    assert qh.load_attempts(tmp_path, env="linux", revision="r1", trust="local") == []

    # Multi-run, multi-env, multi-trust, trace links filtered vs unfiltered parity
    rep1, id1, sha1 = _sample_schema2_report(1700000000000001000, trust="local", producer="local")
    rep2, id2, sha2 = _sample_schema2_report(1700000000000002000, trust="trusted_ci", producer="ci")
    qh.record_run(tmp_path, rep1, id1, sha1)
    qh.record_run(tmp_path, rep2, id2, sha2)
    assert len(qh.list_runs(tmp_path, limit=1)) == 1
    assert len(qh.list_runs(tmp_path, limit=10)) == 2
    assert len(qh.list_runs(tmp_path, trust="trusted_ci")) == 1
    assert len(qh.load_attempts(tmp_path, case_id="case_tax_001", trust="local")) == 2
    assert qh.load_attempts(tmp_path, case_id="nonexistent") == []

    with closing(qh._connect(qh.index_path(tmp_path))) as db, db:
        qh.store_trace_links_db(db, [
            {"project": "proj-a", "manual_case_id": "M-1", "case_id": "c1", "requirement_id": "REQ-1", "revision": "r1"},
            {"project": "proj-b", "manual_case_id": "M-2", "case_id": "c2", "requirement_id": "REQ-2", "revision": "r1"},
        ])
        assert len(qh.query_trace_links_db(db)) == 2
        assert [r["project"] for r in qh.query_trace_links_db(db, project="proj-a")] == ["proj-a"]
        assert [r["case_id"] for r in qh.query_trace_links_db(db, manual_case_id="M-2", requirement_id="REQ-2")] == ["c2"]
        assert qh.query_trace_links_db(db, project="proj-a", case_id="c2") == []


def test_rebuild_index_applies_triage_ledger_and_include_excluded(tmp_path: Path) -> None:
    """Verify rebuild_index reconciles cluster/case/file triage ledger heads and pops withdrawn labels."""
    from tools.orchestration import qa_platform as qp

    qh = _qa_history()
    rep, run_id, _ = _sample_schema2_report(1700000000000003000)
    store = tmp_path / ".synapse/runtime/qa"
    store.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(rep, ensure_ascii=False, indent=2).encode("utf-8")
    run_id = f"{rep['started_ns']}-{hashlib.sha256(raw).hexdigest()[:20]}"
    (store / f"{run_id}.json").write_bytes(raw)
    # Seed stale defect labels for both case and file
    f_path = rep["results"][0]["path"]
    (store / f"{run_id}.{hashlib.sha256(f_path.encode('utf-8')).hexdigest()[:16]}.label").write_text("defect", encoding="utf-8")
    # Build diagnoses to get real cluster_id
    rev = qp.review(tmp_path, run_id)
    cid = rev["diagnoses"][0]["cluster_id"] if rev["diagnoses"] else "clu-missing"
    proj = rep["project"]
    ledger_rows = [
        {"triage_id": "t-clu", "project": proj, "run_id": run_id, "target_type": "cluster", "target_id": cid, "label": "environment", "trusted": True, "supersedes": None, "recorded_at": "2026-12-22T01:00:00Z"},
        {"triage_id": "t-file-a", "project": proj, "run_id": run_id, "target_type": "file", "target_id": f_path, "label": "product", "trusted": True, "supersedes": None, "recorded_at": "2026-12-22T01:02:00Z"},
        {"triage_id": "t-file-b", "project": proj, "run_id": run_id, "target_type": "file", "target_id": f_path, "label": "environment", "trusted": True, "supersedes": None, "recorded_at": "2026-12-22T01:03:00Z"},
    ]
    (store / "triage_ledger.jsonl").write_text("\n".join(json.dumps(r) for r in ledger_rows) + "\n", encoding="utf-8")
    qh.rebuild_index(tmp_path)
    with closing(qh._connect(qh.index_path(tmp_path))) as db:
        fb_rows = {
            (r["target_type"], r["target_id"]): r["label"]
            for r in db.execute("SELECT target_type, target_id, label FROM feedback WHERE run_id = ?", (run_id,)).fetchall()
        }
    assert rev["diagnoses"] and fb_rows.get(("case", "case_tax_001")) == "environment"
    assert ("file", f_path) not in fb_rows

    # Direct case + file overrides ('defect') on a separate run
    rep_c, _, _ = _sample_schema2_report(1700000000000003500)
    raw_c = json.dumps(rep_c, ensure_ascii=False, indent=2).encode("utf-8")
    run_c = f"{rep_c['started_ns']}-{hashlib.sha256(raw_c).hexdigest()[:20]}"
    (store / f"{run_c}.json").write_bytes(raw_c)
    f_c = rep_c["results"][0]["path"]
    ledger_rows.append({"triage_id": "t-case-ok", "project": proj, "run_id": run_c, "target_type": "case", "target_id": "case_tax_001", "label": "product", "trusted": True, "supersedes": None, "recorded_at": "2026-12-22T01:05:00Z"})
    ledger_rows.append({"triage_id": "t-file-ok", "project": proj, "run_id": run_c, "target_type": "file", "target_id": f_c, "label": "product", "trusted": True, "supersedes": None, "recorded_at": "2026-12-22T01:06:00Z"})
    ledger_rows.append({"triage_id": "t-foreign", "project": "foreign-proj", "run_id": run_c, "target_type": "case", "target_id": "case_tax_001", "label": "environment", "trusted": True, "supersedes": None, "recorded_at": "2026-12-22T01:07:00Z"})
    (store / "triage_ledger.jsonl").write_text("\n".join(json.dumps(r) for r in ledger_rows) + "\n", encoding="utf-8")
    qh.rebuild_index(tmp_path)
    with closing(qh._connect(qh.index_path(tmp_path))) as db:
        fb_c = {
            (r["target_type"], r["target_id"]): r["label"]
            for r in db.execute("SELECT target_type, target_id, label FROM feedback WHERE run_id = ?", (run_c,)).fetchall()
        }
    assert fb_c.get(("case", "case_tax_001")) == "defect"
    assert fb_c.get(("file", f_c)) == "defect"

    # Confirm excluded run visibility toggles properly via list_runs(include_excluded=...)
    exc_rep, exc_id, exc_sha = _sample_schema2_report(1700000000000004000, exclude_from_product_stats=True)
    qh.record_run(tmp_path, exc_rep, exc_id, exc_sha)
    assert all(r["run_id"] != exc_id for r in qh.list_runs(tmp_path, include_excluded=False))
    assert any(r["run_id"] == exc_id for r in qh.list_runs(tmp_path, include_excluded=True))

    # Schema-1 non-excluded report bypasses triage ledger cleanly
    s1_raw = json.dumps({"schema": 1, "project": proj, "started_ns": 1700000000000005000, "started_utc": "2026-12-22T02:00:00Z", "env": "linux", "revision": "r1", "status": "passed", "counts": {"passed": 1, "failed": 0, "skipped": 0}, "results": [{"path": "tests/s1.py", "engine": "pytest", "sha256": "1" * 64, "status": "passed", "exit_code": 0, "cases": [{"name": "test_s1", "status": "passed"}]}]}).encode("utf-8")
    s1_id = f"1700000000000005000-{hashlib.sha256(s1_raw).hexdigest()[:20]}"
    (store / f"{s1_id}.json").write_bytes(s1_raw)
    assert qh.rebuild_index(tmp_path)["schema1_runs"] == 1


def test_w1_06_history_sanitizes_canary_in_name_and_suite_before_db_and_on_load(tmp_path: Path) -> None:
    """W1-06 (RC-018): Raw canaries in suite/name never leak into history.sqlite3 or load_attempts."""
    qh = _qa_history()
    rep, run_id, _ = _sample_schema2_report(1700000000000006000)
    rep["results"][0]["attempts"][0]["name"] = "test_checkout_CUSTOMER_DEMO_182"
    rep["results"][0]["attempts"][0]["suite"] = "Suite_CUSTOMER_DEMO_182"
    rep["results"][0]["attempts"][1]["name"] = "test_checkout_CUSTOMER_DEMO_182"
    rep["results"][0]["attempts"][1]["suite"] = "Suite_CUSTOMER_DEMO_182"
    store = tmp_path / ".synapse/runtime/qa"
    store.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(rep, ensure_ascii=False, indent=2).encode("utf-8")
    run_id = f"{rep['started_ns']}-{hashlib.sha256(raw).hexdigest()[:20]}"
    (store / f"{run_id}.json").write_bytes(raw)

    # Read-only scan (before DB exists) must sanitize name and suite
    ro_rows = qh.load_attempts(tmp_path, case_id="case_tax_001")
    assert len(ro_rows) == 2
    for row in ro_rows:
        assert "CUSTOMER_DEMO_182" not in row["name"]
        assert "CUSTOMER_DEMO_182" not in row["suite"]

    # After rebuild_index, raw SQLite bytes and load_attempts must contain zero canary
    qh.rebuild_index(tmp_path)
    db_bytes = qh.index_path(tmp_path).read_bytes()
    assert b"CUSTOMER_DEMO_182" not in db_bytes
    db_rows = qh.load_attempts(tmp_path, case_id="case_tax_001")
    assert len(db_rows) == 2
    for row in db_rows:
        assert "CUSTOMER_DEMO_182" not in row["name"]
        assert "CUSTOMER_DEMO_182" not in row["suite"]

    # Clean non-sensitive suite/name values are preserved verbatim in read-only scan, SQLite, and load_attempts
    clean_dir = tmp_path / "clean_proj"
    clean_store = clean_dir / ".synapse/runtime/qa"
    clean_store.mkdir(parents=True, exist_ok=True)
    clean_rep, _, _ = _sample_schema2_report(1700000000000006500)
    clean_raw = json.dumps(clean_rep, ensure_ascii=False, indent=2).encode("utf-8")
    clean_id = f"{clean_rep['started_ns']}-{hashlib.sha256(clean_raw).hexdigest()[:20]}"
    (clean_store / f"{clean_id}.json").write_bytes(clean_raw)
    clean_ro = qh.load_attempts(clean_dir, case_id="case_tax_001")
    assert clean_ro[0]["suite"] == "TestTax"
    assert clean_ro[0]["name"] == "test_tax"
    qh.rebuild_index(clean_dir)
    with closing(qh._connect(qh.index_path(clean_dir))) as db:
        raw_att = db.execute("SELECT suite, name FROM attempts WHERE case_id='case_tax_001'").fetchone()
    assert raw_att["suite"] == "TestTax"
    assert raw_att["name"] == "test_tax"
    clean_db = qh.load_attempts(clean_dir, case_id="case_tax_001")
    assert clean_db[0]["suite"] == "TestTax"
    assert clean_db[0]["name"] == "test_tax"


def test_m16_positive_business_trace_edges_and_deterministic_rebuild(tmp_path: Path) -> None:
    from tools.orchestration import qa_case

    qh = _qa_history()
    e_fail = qa_case.BusinessTraceEdge(
        edge_id=qa_case.build_business_edge_id(
            project="proj_a", requirement_id="AC-10", role="admin",
            case_id="TC-10", build_id="B1", env="staging", revision="r1",
            edge_kind="defect", outcome="failed",
        ),
        project="proj_a", requirement_id="AC-10", role="admin",
        case_id="TC-10", build_id="B1", env="staging", revision="r1",
        edge_kind="defect", outcome="failed", provenance="manual:run_1", grant_id="g_a",
    )
    e_retest = qa_case.BusinessTraceEdge(
        edge_id=qa_case.build_business_edge_id(
            project="proj_a", requirement_id="AC-10", role="admin",
            case_id="TC-10", build_id="B2", env="staging", revision="r2",
            edge_kind="retest", outcome="passed", retest_of=e_fail.edge_id,
        ),
        project="proj_a", requirement_id="AC-10", role="admin",
        case_id="TC-10", build_id="B2", env="staging", revision="r2",
        edge_kind="retest", outcome="passed", retest_of=e_fail.edge_id,
        provenance="manual:run_2", grant_id="g_a",
    )
    # Rebuild projection from approved evidence and verify sorted edge IDs
    receipt = qh.rebuild_business_trace_projection(tmp_path, [e_retest, e_fail])
    assert receipt["edges"] == 2
    expected_ids = sorted([e_fail.edge_id, e_retest.edge_id])
    assert receipt["edge_ids"] == expected_ids

    with closing(qh._connect(qh.index_path(tmp_path))) as db:
        rows = qh.query_business_trace_edges_db(db, project="proj_a", active_grants=frozenset({"g_a"}))
        assert [r["edge_id"] for r in rows] == expected_ids
        assert rows[0]["provenance"] in ("manual:run_1", "manual:run_2")
        # Idempotent re-insert inserts 0 duplicates
        assert qh.store_business_trace_edges_db(db, [vars(e_fail)]) == 0
        # Revoking grant hides derived detail immediately
        assert qh.query_business_trace_edges_db(db, project="proj_a", active_grants=frozenset()) == []


def test_m16_negative_cross_project_isolation_and_provenance_required(tmp_path: Path) -> None:
    from tools.orchestration import qa_case

    qh = _qa_history()
    id_a = qa_case.build_business_edge_id(
        project="proj_alpha", requirement_id="AC-01", role="buyer",
        case_id="Checkout", build_id="B1", env="prod", revision="r1",
        edge_kind="execution", outcome="passed",
    )
    id_b = qa_case.build_business_edge_id(
        project="proj_beta", requirement_id="AC-01", role="buyer",
        case_id="Checkout", build_id="B1", env="prod", revision="r1",
        edge_kind="execution", outcome="passed",
    )
    assert id_a != id_b

    db_path = tmp_path / "iso.sqlite3"
    with closing(qh._connect(db_path)) as db, db:
        qh.init_db(db, "proj_alpha")
        qh.store_business_trace_edges_db(db, [
            {"project": "proj_alpha", "requirement_id": "AC-01", "role": "buyer", "case_id": "Checkout",
             "build_id": "B1", "env": "prod", "revision": "r1", "edge_kind": "execution",
             "outcome": "passed", "provenance": "ev:alpha"},
        ])
        assert qh.query_business_trace_edges_db(db, project="proj_beta") == []
        with pytest.raises(ValueError, match="provenance"):
            qh.store_business_trace_edges_db(db, [
                {"project": "proj_alpha", "requirement_id": "AC-02", "provenance": ""},
            ])
        with pytest.raises(ValueError, match="project"):
            qh.query_business_trace_edges_db(db, project="")


def test_m16_boundary_unknown_edges_and_field_sensitivity(tmp_path: Path) -> None:
    from tools.orchestration import qa_case

    base_kw = dict(
        project="p1", requirement_id="AC-1", role="editor", case_id="TC-1",
        build_id="B1", env="local", revision="r1", edge_kind="trace", outcome="passed", retest_of="e0",
    )
    base_id = qa_case.build_business_edge_id(**base_kw)
    for k, alt in (
        ("project", "p2"), ("requirement_id", "AC-2"), ("role", "viewer"),
        ("case_id", "TC-2"), ("build_id", "B2"), ("env", "ci"),
        ("revision", "r2"), ("edge_kind", "defect"), ("outcome", "failed"), ("retest_of", "e9"),
    ):
        changed = dict(base_kw)
        changed[k] = alt
        assert qa_case.build_business_edge_id(**changed) != base_id

    # Absent optional fields stay explicit "unknown" (never inferred)
    unk_id = qa_case.build_business_edge_id(project="p1", requirement_id="", role="", case_id="")
    assert unk_id.startswith("bte_")
    assert qa_case.build_business_edge_id(project="p1", requirement_id=None, role=None, case_id=None) == unk_id  # type: ignore[arg-type]
    # Exact ASCII-escaped digest check with Unicode fields
    uni_expected = "bte_" + hashlib.sha256(
        json.dumps(["p1", "AC-1", "quản trị", "TC-1", "B1", "local", "r1", "trace", "passed", ""], separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()[:20]
    assert qa_case.build_business_edge_id(
        project="p1", requirement_id="AC-1", role="quản trị", case_id="TC-1",
        build_id="B1", env="local", revision="r1", edge_kind="trace", outcome="passed",
    ) == uni_expected
    assert qa_case.build_business_edge_id(project="  p1  ") == qa_case.build_business_edge_id(project="p1")
    with pytest.raises(ValueError, match="project"):
        qa_case.build_business_edge_id(project="")
    with pytest.raises(ValueError, match="project"):
        qa_case.build_business_edge_id(project="   ")

    db_path = tmp_path / "unk.sqlite3"
    qh = _qa_history()
    with closing(qh._connect(db_path)) as db, db:
        qh.init_db(db, "p1")
        assert qh.store_business_trace_edges_db(db, [{"project": "p1", "provenance": "audit:1"}]) == 1
        rows = qh.query_business_trace_edges_db(db, project="p1")
        assert len(rows) == 1
        assert rows[0]["requirement_id"] == "unknown"
        assert rows[0]["role"] == "unknown"
        assert rows[0]["case_id"] == "unknown"
        assert rows[0]["build_id"] == "unknown"
        assert rows[0]["env"] == "unknown"
        assert rows[0]["outcome"] == "unknown"


def test_m16_resilience_rebuild_restores_edges_after_db_delete(tmp_path: Path) -> None:
    qh = _qa_history()
    qh.rebuild_business_trace_projection(tmp_path, [
        {"project": "p1", "requirement_id": "AC-9", "role": "owner", "case_id": "TC-9",
         "build_id": "B9", "env": "ci", "revision": "r9", "edge_kind": "retest",
         "outcome": "passed", "provenance": "ci:9"},
    ])
    qh.index_path(tmp_path).unlink()
    qh.rebuild_index(tmp_path)
    with closing(qh._connect(qh.index_path(tmp_path))) as db:
        rows = qh.query_business_trace_edges_db(db, project="p1")
        assert len(rows) == 1 and rows[0]["requirement_id"] == "AC-9"
