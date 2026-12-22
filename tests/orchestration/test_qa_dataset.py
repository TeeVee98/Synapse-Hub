# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-scenario tests for chronological, leakage-free QA training datasets (M9)."""
from __future__ import annotations

from contextlib import closing
from dataclasses import FrozenInstanceError
import hashlib
import json
from pathlib import Path
import sqlite3

import pytest

from tools.orchestration.qa_case import canonical_project_id
from tools.orchestration import qa_history


def _require_m9():
    from tools.orchestration import qa_dataset as ds

    assert hasattr(ds, "FEATURE_SCHEMA_VERSION"), "qa_dataset.FEATURE_SCHEMA_VERSION missing"
    assert hasattr(ds, "TrainingWindow"), "qa_dataset.TrainingWindow missing"
    assert hasattr(ds, "build_chronological_dataset"), "qa_dataset.build_chronological_dataset missing"
    assert hasattr(ds, "split_forward_windows"), "qa_dataset.split_forward_windows missing"
    return ds


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_report(
    root: Path,
    *,
    project: str,
    started_ns: int,
    started_utc: str,
    revision: str,
    env: str,
    trust: str,
    attempts: list[dict],
    file_path: str = "tests/test_cart.py",
    exclude_from_product_stats: bool = False,
    producer: str = "local",
    phase: str = "run",
    file_status: str | None = None,
) -> tuple[str, dict]:
    outcomes = {a["outcome"] for a in attempts}
    derived_status = file_status or ("failed" if "failed" in outcomes else "blocked" if "skipped" in outcomes else "passed")
    counts = {"passed": 0, "failed": 0, "skipped": 0}
    for a in attempts:
        if a["outcome"] in counts:
            counts[a["outcome"]] += 1
    report = {
        "schema": 2,
        "project": project,
        "started_ns": started_ns,
        "started_utc": started_utc,
        "env": env,
        "revision": revision,
        "producer": producer,
        "trust": trust,
        "phase": phase,
        "purpose": "verification",
        "receipt_ref": "",
        "binding_digest": "",
        "exclude_from_product_stats": exclude_from_product_stats,
        "status": derived_status,
        "counts": counts,
        "results": [
            {
                "path": file_path,
                "engine": "pytest",
                "sha256": "a" * 64,
                "status": derived_status,
                "exit_code": 0 if derived_status == "passed" else 1,
                "trend": "first_run",
                "cases": [{"name": a["name"], "status": a["outcome"]} for a in attempts],
                "attempts": attempts,
            }
        ],
    }
    raw = json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8")
    digest = _sha256_bytes(raw)
    run_id = f"{started_ns}-{digest[:20]}"
    store = root / ".synapse/runtime/qa"
    store.mkdir(parents=True, exist_ok=True)
    (store / f"{run_id}.json").write_bytes(raw)
    qa_history.record_run(root, report, run_id, digest)
    return run_id, report


def _attempt(
    case_id: str,
    outcome: str,
    duration_ms: int | None = 100,
    attempt: int = 1,
    ordinal: int = 1,
    name: str | None = None,
) -> dict:
    return {
        "case_id": case_id,
        "name": name or case_id,
        "suite": "Suite",
        "param_token": "hmac:abc",
        "attempt": attempt,
        "outcome": outcome,
        "duration_ms": duration_ms,
        "ordinal": ordinal,
        "error_kind": "AssertionError" if outcome == "failed" else "",
    }


def _set_feedback_recorded_at(root: Path, run_id: str, target_type: str, target_id: str, label: str, recorded_at: str) -> None:
    qa_history.record_feedback(root, run_id, target_type, target_id, label)
    db_path = qa_history.index_path(root)
    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute(
            "UPDATE feedback SET recorded_at=? WHERE run_id=? AND target_type=? AND target_id=?",
            (recorded_at, run_id, target_type, target_id),
        )
        conn.commit()


def test_positive_chronological_features_replay_digest_and_forward_splits(tmp_path: Path) -> None:
    ds = _require_m9()
    proj = canonical_project_id(tmp_path)

    base_ns = 1767225600_000_000_000  # 2026-01-01T00:00:00Z
    day_ns = 86400 * 1_000_000_000
    run_ids: list[str] = []
    for i in range(6):
        ts_ns = base_ns + i * day_ns
        ts_utc = f"2026-01-0{i + 1}T00:00:00Z"
        atts = [
            _attempt("case_alpha", "failed" if i in (1, 3, 5) else "passed", duration_ms=120 + i * 10, ordinal=1),
            _attempt("case_beta", "passed", duration_ms=50, ordinal=2),
        ]
        rid, _ = _write_report(
            tmp_path,
            project=proj,
            started_ns=ts_ns,
            started_utc=ts_utc,
            revision=f"rev{i}",
            env="linux",
            trust="local",
            attempts=atts,
        )
        run_ids.append(rid)
        if i in (1, 3, 5):
            # Adjudicated 1 hour after the run, strictly before next day's run
            _set_feedback_recorded_at(tmp_path, rid, "case", "case_alpha", "defect", f"2026-01-0{i + 1}T01:00:00Z")

    snap1 = ds.build_chronological_dataset(tmp_path, cutoff_utc="2026-01-10T00:00:00Z")
    snap2 = ds.build_chronological_dataset(tmp_path, cutoff_utc="2026-01-10T00:00:00Z")

    assert snap1.window.digest == snap2.window.digest
    assert snap1.window.samples == 12
    assert snap1.window.positives == 3
    assert snap1.unlabeled == ()
    assert snap1.rejected_untrusted == 0
    assert snap1.excluded_future_labels == 0
    assert snap1.feature_schema == ds.FEATURE_SCHEMA_VERSION
    assert set(snap1.builds) == {f"{rid}:rev{i}" for i, rid in enumerate(run_ids)}

    # Causal pre-execution feature check: day 0 has zero history; day 2 sees day 1 confirmed defect
    alpha_samples = [s for s in snap1.labeled if s.case_id == "case_alpha"]
    assert len(alpha_samples) == 6
    assert alpha_samples[0].features["prior_fail_rate"] == 0.0
    assert alpha_samples[0].features["prior_defect_rate"] == 0.0
    assert alpha_samples[0].features["prior_support_log"] == 0.0
    assert alpha_samples[1].features["prior_fail_rate"] == 0.0
    assert alpha_samples[2].features["prior_fail_rate"] == pytest.approx(0.5)
    assert alpha_samples[2].features["prior_defect_rate"] == pytest.approx(0.5)
    assert alpha_samples[2].features["prior_duration_log"] > 0.0
    assert alpha_samples[2].features["recency_decay"] > 0.0
    assert tuple(sorted(alpha_samples[2].features.keys())) == tuple(sorted(ds.FEATURE_NAMES))

    # Forward-only build-grouped splits keep each build intact
    splits = ds.split_forward_windows(snap1, num_windows=3)
    assert len(splits) == 3
    for sp in splits:
        assert sp.train and sp.val
        assert set(sp.train_builds).isdisjoint(set(sp.val_builds))
        max_train_ts = max(s.started_ns for s in sp.train)
        min_val_ts = min(s.started_ns for s in sp.val)
        assert max_train_ts < min_val_ts
        assert sp.val_positives == sum(1 for s in sp.val if s.label == 1)


def test_negative_leakage_future_labels_untrusted_foreign_and_unlabeled(tmp_path: Path) -> None:
    ds = _require_m9()
    proj = canonical_project_id(tmp_path)
    base_ns = 1767225600_000_000_000
    day_ns = 86400 * 1_000_000_000

    # Run 0: trusted local failure with delayed feedback AFTER cutoff
    r0, _ = _write_report(
        tmp_path, project=proj, started_ns=base_ns, started_utc="2026-01-01T00:00:00Z",
        revision="rev0", env="linux", trust="local",
        attempts=[
            _attempt("case_delayed", "failed", 50, attempt=1, ordinal=1),
            _attempt("case_delayed", "passed", 40, attempt=2, ordinal=2),  # retry ignored
            _attempt("case_skip", "skipped", None, attempt=1, ordinal=3),    # skip ignored
        ],
    )
    _set_feedback_recorded_at(tmp_path, r0, "case", "case_delayed", "defect", "2026-02-01T00:00:00Z")

    # Run 1: trusted failure with file-level flaky feedback before cutoff -> label=0 adjudicated_non_defect
    r1, _ = _write_report(
        tmp_path, project=proj, started_ns=base_ns + day_ns, started_utc="2026-01-02T00:00:00Z",
        revision="rev1", env="linux", trust="local",
        attempts=[_attempt("case_flaky", "failed", 60, ordinal=1)],
    )
    _set_feedback_recorded_at(tmp_path, r1, "file", "tests/test_cart.py", "flaky", "2026-01-02T02:00:00Z")

    # Run 2: case-level defect overrides file-level environment feedback
    r2, _ = _write_report(
        tmp_path, project=proj, started_ns=base_ns + 2 * day_ns, started_utc="2026-01-03T00:00:00Z",
        revision="rev2", env="linux", trust="trusted_ci", producer="ci",
        attempts=[_attempt("case_override", "failed", 70, ordinal=1)],
    )
    _set_feedback_recorded_at(tmp_path, r2, "file", "tests/test_cart.py", "environment", "2026-01-03T01:00:00Z")
    _set_feedback_recorded_at(tmp_path, r2, "case", "case_override", "defect", "2026-01-03T02:00:00Z")

    # Untrusted run rejected
    _write_report(
        tmp_path, project=proj, started_ns=base_ns + 3 * day_ns, started_utc="2026-01-04T00:00:00Z",
        revision="rev3", env="linux", trust="untrusted",
        attempts=[_attempt("case_bad_trust", "failed", 10, ordinal=1)],
    )

    # Foreign project rejected
    _write_report(
        tmp_path, project="foreign-proj-999", started_ns=base_ns + 4 * day_ns, started_utc="2026-01-05T00:00:00Z",
        revision="rev4", env="linux", trust="local",
        attempts=[_attempt("case_foreign", "failed", 10, ordinal=1)],
    )

    # Excluded red/mutation run omitted
    _write_report(
        tmp_path, project=proj, started_ns=base_ns + 5 * day_ns, started_utc="2026-01-06T00:00:00Z",
        revision="rev5", env="linux", trust="local", phase="red", exclude_from_product_stats=True,
        attempts=[_attempt("case_red", "failed", 10, ordinal=1)],
    )

    # Cutoff BEFORE r0's delayed feedback (2026-02-01)
    snap = ds.build_chronological_dataset(tmp_path, cutoff_utc="2026-01-10T00:00:00Z")
    assert snap.rejected_untrusted == 1
    assert snap.excluded_future_labels == 1
    assert len(snap.unlabeled) == 1
    assert snap.unlabeled[0].case_id == "case_delayed"
    assert snap.unlabeled[0].label is None
    assert snap.unlabeled[0].label_source == "unlabeled"

    by_case = {s.case_id: s for s in snap.labeled}
    assert set(by_case.keys()) == {"case_flaky", "case_override"}
    assert by_case["case_flaky"].label == 0
    assert by_case["case_flaky"].label_source == "adjudicated_non_defect"
    assert by_case["case_override"].label == 1
    assert by_case["case_override"].label_source == "confirmed_defect"


def test_boundary_empty_project_missing_durations_single_build_and_bad_cutoff(tmp_path: Path) -> None:
    ds = _require_m9()

    # Empty project stays strictly read-only
    empty_snap = ds.build_chronological_dataset(tmp_path)
    assert empty_snap.window.samples == 0
    assert empty_snap.window.positives == 0
    assert empty_snap.labeled == ()
    assert empty_snap.unlabeled == ()
    assert empty_snap.builds == ()
    assert ds.split_forward_windows(empty_snap, num_windows=3) == []
    assert not (tmp_path / ".synapse").exists()

    # Invalid cutoff / num_windows raise ValueError
    with pytest.raises(ValueError):
        ds.parse_utc_ns("not-a-timestamp")
    with pytest.raises(ValueError):
        ds.parse_utc_ns("   ")
    assert ds.parse_utc_ns("2026-01-01T00:00:00") == ds.parse_utc_ns("2026-01-01T00:00:00Z")
    with pytest.raises(ValueError):
        ds.build_chronological_dataset(tmp_path, cutoff_utc="invalid-date")
    with pytest.raises(ValueError):
        ds.split_forward_windows(empty_snap, num_windows=0)

    # Single build with missing duration yields prior_duration_log == 0.0 and 0 forward windows
    proj = canonical_project_id(tmp_path)
    _write_report(
        tmp_path, project=proj, started_ns=1767225600_000_000_000, started_utc="2026-01-01T00:00:00Z",
        revision="rev0", env="win", trust="local",
        attempts=[_attempt("case_nodur", "passed", duration_ms=None, ordinal=1)],
    )
    single = ds.build_chronological_dataset(tmp_path, env="win")
    assert single.window.samples == 1
    assert single.labeled[0].duration_ms is None
    assert single.labeled[0].features["prior_duration_log"] == 0.0
    assert ds.split_forward_windows(single, num_windows=3) == []
    assert ds.build_chronological_dataset(tmp_path, env="linux").window.samples == 0


def test_resilience_corrupt_sqlite_falls_back_to_reports_and_frozen_dtos(tmp_path: Path) -> None:
    ds = _require_m9()
    proj = canonical_project_id(tmp_path)
    rid, _ = _write_report(
        tmp_path, project=proj, started_ns=1767225600_000_000_000, started_utc="2026-01-01T00:00:00Z",
        revision="rev0", env="linux", trust="local",
        attempts=[_attempt("case_fb", "failed", duration_ms=15, ordinal=1)],
    )
    # Write sidecar .label files (case + file, plus an invalid oversized/unknown label and excluded run label)
    key_hash = hashlib.sha256(b"case_fb").hexdigest()[:20]
    (tmp_path / f".synapse/runtime/qa/{rid}-case-{key_hash}.label").write_text("defect", encoding="utf-8")
    file_hash = hashlib.sha256(b"tests/test_cart.py").hexdigest()[:20]
    (tmp_path / f".synapse/runtime/qa/{rid}-{file_hash}.label").write_text("environment", encoding="utf-8")
    r_excl, _ = _write_report(
        tmp_path, project=proj, started_ns=1767225600_000_000_000 + 86400 * 1_000_000_000,
        started_utc="2026-01-02T00:00:00Z", revision="rev1", env="linux", trust="local",
        phase="red", exclude_from_product_stats=True,
        attempts=[_attempt("case_excl", "failed", duration_ms=10, ordinal=1)],
    )
    excl_hash = hashlib.sha256(b"case_excl").hexdigest()[:20]
    (tmp_path / f".synapse/runtime/qa/{r_excl}-case-{excl_hash}.label").write_text("flaky", encoding="utf-8")
    # Invalid label on another case must be ignored
    r_bad, _ = _write_report(
        tmp_path, project=proj, started_ns=1767225600_000_000_000 + 2 * 86400 * 1_000_000_000,
        started_utc="2026-01-03T00:00:00Z", revision="rev2", env="linux", trust="local",
        attempts=[_attempt("case_badlbl", "failed", duration_ms=10, ordinal=1)],
    )
    bad_hash = hashlib.sha256(b"case_badlbl").hexdigest()[:20]
    (tmp_path / f".synapse/runtime/qa/{r_bad}-case-{bad_hash}.label").write_text("bogus", encoding="utf-8")
    bad_fhash = hashlib.sha256(b"tests/test_cart.py").hexdigest()[:20]
    (tmp_path / f".synapse/runtime/qa/{r_bad}-{bad_fhash}.label").write_text("bogus", encoding="utf-8")

    # Corrupt SQLite file
    db_file = qa_history.index_path(tmp_path)
    db_file.write_bytes(b"corrupted sqlite bytes")

    fb_records = ds.load_feedback_records(tmp_path)
    assert any(r["target_type"] == "case" and r["target_id"] == "case_fb" and r["label"] == "defect" for r in fb_records)
    assert any(r["target_type"] == "file" and r["target_id"] == "tests/test_cart.py" and r["label"] == "environment" for r in fb_records)
    assert any(r["target_id"] == "case_excl" and r["label"] == "flaky" for r in fb_records)
    assert not any(r["label"] == "bogus" for r in fb_records)
    assert len(fb_records) == 3

    snap = ds.build_chronological_dataset(tmp_path, cutoff_utc="2027-01-01T00:00:00Z")
    assert snap.window.samples == 1
    assert snap.window.positives == 1
    assert snap.labeled[0].label == 1

    with pytest.raises(FrozenInstanceError):
        snap.window.samples = 99  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        snap.labeled[0].label = 0  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        snap.rejected_untrusted = 5  # type: ignore[misc]
    split = ds.ForwardWindowSplit(window_index=0, train=(), val=(), train_builds=(), val_builds=(), val_positives=0)
    with pytest.raises(FrozenInstanceError):
        split.val_positives = 1  # type: ignore[misc]
