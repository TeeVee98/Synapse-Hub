# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Bounded project-local evidence for advisory repair suggestions."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
from typing import Any

MAX_EVENTS = 2048
MAX_AGE = 90 * 86400
MAX_PATCH_BYTES = 4096
_SENSITIVE = re.compile(
    r"""(?ix)(?:bearer\s+\S+|-----BEGIN[^-]*PRIVATE\s+KEY|https?://[^/\s]+@"""
    r"""|(?:password|passwd|pwd|secret|token|api[_-]?key|authorization|credential)["']?\s*[:=]"""
    r"""|(?:gh[pousr]_|github_pat_|sk-)[a-z0-9_-]{12,})"""
)


def enabled() -> bool:
    return os.environ.get("SYNAPSE_REPAIR_LEARNING", "1").strip().lower() not in ("0", "false", "off", "no")


def _now() -> int:
    return int(time.time())


def _digest(*fields: str) -> str:
    return hashlib.sha256(json.dumps(fields, ensure_ascii=True).encode()).hexdigest()


def normalize(error: str) -> str:
    """Ignore line numbers and elapsed time, preserving identifiers and status codes."""
    normalized = re.sub(r"(?<!\S)line \d+\b", "line #", error.strip(), flags=re.IGNORECASE)
    return re.sub(r"(?<=after )\d+(?:\.\d+)?(?:ms|s)\b", "<duration>", normalized)


def _key(error: str, module: str) -> str:
    return _digest(module.strip(), normalize(error))


def initialize(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS repair_outcomes (
            id INTEGER PRIMARY KEY,
            context_key TEXT NOT NULL,
            run_key TEXT NOT NULL,
            patch TEXT NOT NULL,
            outcome TEXT NOT NULL CHECK(outcome IN ('pass','fail')),
            verified INTEGER NOT NULL,
            observed_at INTEGER NOT NULL,
            UNIQUE(context_key, run_key, patch)
        )
    """)


def validate(error: str, module: str, patch: str, outcome: str, run_id: str) -> None:
    fields = (error, module, patch, run_id)
    if any(not isinstance(v, str) or not v.strip() or "\0" in v for v in fields):
        raise ValueError("A signature, module, patch and run ID are required")
    if outcome not in ("pass", "fail"):
        raise ValueError("Expected pass or fail")
    if len(patch.encode("utf-8")) > MAX_PATCH_BYTES or _SENSITIVE.search(patch):
        raise ValueError("Refusing a sensitive or oversized repair")


def record(conn: sqlite3.Connection, error: str, module: str, patch: str, outcome: str,
           run_id: str, verified: bool) -> bool:
    """Insert once per patch and run. A conflicting replay cannot change a vote."""
    now = _now()
    key = (_key(error, module), _digest(run_id.strip()), patch.strip())
    conn.execute("DELETE FROM repair_outcomes WHERE observed_at <= ?", (now - MAX_AGE,))
    added = conn.execute("""
        INSERT INTO repair_outcomes(context_key,run_key,patch,outcome,verified,observed_at)
        VALUES (?,?,?,?,?,?) ON CONFLICT(context_key,run_key,patch) DO NOTHING
    """, (*key, outcome, int(verified), now))
    if not added.rowcount:
        previous = conn.execute(
            "SELECT outcome FROM repair_outcomes WHERE context_key=? AND run_key=? AND patch=?", key
        ).fetchone()
        if previous[0] != outcome:
            raise ValueError("Conflicting outcome for an existing run and repair")
        return False
    conn.execute("""
        DELETE FROM repair_outcomes WHERE id IN (
            SELECT id FROM repair_outcomes ORDER BY id DESC LIMIT -1 OFFSET ?
        )
    """, (MAX_EVENTS,))
    return True


def rank(conn: sqlite3.Connection, error: str, module: str,
         denied: set[str]) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
    """Use the last observation as a veto and smooth small samples with one prior per outcome."""
    rows = conn.execute("""
        SELECT patch, outcome, verified, id FROM repair_outcomes
        WHERE context_key=? AND observed_at>? ORDER BY id DESC
    """, (_key(error, module), _now() - MAX_AGE))
    history: dict[str, dict[str, int]] = {}
    for patch, outcome, verified, event_id in rows:
        if patch in denied:
            continue
        counts = history.setdefault(patch, dict(passes=0, failures=0, verified_passes=0))
        passed = outcome == "pass"
        counts["passes" if passed else "failures"] += 1
        counts["verified_passes"] += int(passed and verified)
        counts.setdefault("last_pass", event_id if passed else 0)

    options = []
    rejected = []
    for patch, counts in history.items():
        last_pass = counts.pop("last_pass")
        if not last_pass:
            rejected.append({"attempted_patch": patch, "agent_role": "repair-memory",
                             "failure_reason": "Latest recorded outcome failed"})
            continue
        score = (counts["passes"] + 1) / (counts["passes"] + counts["failures"] + 2)
        options.append((score, counts["verified_passes"], last_pass, patch, counts))
    if not options:
        return None, rejected
    score, _, _, patch, evidence = max(options)
    return {
        "code_patch": patch, "groovy_patch": patch, "confidence": score, "evidence": evidence,
        "match_type": "OUTCOME_MEMORY", "module_name": module,
        "symptom": "Previously observed failure", "root_cause": "Prior repair, re-verification required",
    }, rejected
