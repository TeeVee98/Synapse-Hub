# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Transactional delivery intents and reconciliation after uncertain writes."""

from __future__ import annotations
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import secrets
import sqlite3
from typing import Literal, Protocol
from urllib.parse import urlsplit
from tools.core.flaky_history import store
from tools.lint.flaky_events import RunEvent, fingerprint


class DeliveryError(RuntimeError):
    def __init__(self, message: str = "Delivery needs reconciliation", *, status: int = 0, retry_after: int = 60):
        super().__init__(message)
        self.status = status
        self.retry_after = max(1, min(3600, retry_after))


@dataclass(frozen=True)
class IssueDraft:
    provider: Literal["github", "jira"]
    destination: str
    dedupe_key: str
    title: str
    body: str
    owner: str
    episode: str
    reference: str | None = None


class Tracker(Protocol):
    def find(self, key: str) -> list[str]: ...
    def create(self, draft: IssueDraft) -> str: ...
    def update(self, ref: str, draft: IssueDraft) -> None: ...


def render(
    provider: str,
    destination: str,
    owner: str,
    episode: str,
    window: tuple[RunEvent, ...],
    version: str,
    base_url: str,
    reference: str | None = None,
) -> IssueDraft:
    if provider == "github":
        typed_provider: Literal["github", "jira"] = "github"
    elif provider == "jira":
        typed_provider = "jira"
    else:
        raise ValueError("Invalid ticket input")
    if len(window) != 5:
        raise ValueError("Invalid ticket input")
    if len({(r.repo_id, r.test_key, r.env_key) for r in window}) != 1:
        raise ValueError("Mixed ticket evidence")
    for value in (owner, episode, version):
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", value):
            raise ValueError("Invalid ticket metadata")
    if not re.fullmatch(r"[a-zA-Z0-9_.-]+(/[a-zA-Z0-9_.-]+)?", destination):
        raise ValueError("Invalid destination")
    url = urlsplit(base_url)
    if url.scheme != "https" or not url.hostname or not re.fullmatch(r"https://[a-zA-Z0-9./_-]+", base_url):
        raise ValueError("Untrusted links")
    e = window[-1]
    key = fingerprint(e.repo_id, e.test_key, e.env_key, episode, reference or "open")
    outcomes = "".join(r.outcome[0] for r in window)
    flips = sum(a != b for a, b in zip(outcomes, outcomes[1:]))
    failure = next((r for r in reversed(window) if r.outcome == "FAIL"), None)
    excerpt = ""
    if failure:
        allowed = r"AssertionError|TimeoutError|ValueError|KeyError|IndexError|TypeError|Failure|line [0-9]{1,7}"
        excerpt = "\n".join(s for s in failure.safe_excerpt.splitlines() if re.fullmatch(allowed, s))[:2048]
        excerpt = "\n".join(excerpt.splitlines()[:12])
    links = "\n".join(f"PR {r.pr} {base_url.rstrip('/')}/{r.run_id} {r.sha[:12]}" for r in window)
    title = f"{'Recovered' if reference else 'Flaky test'} {e.test_key[:16]} on {e.env_key}"
    body = f"synapse-{key}\nEpisode {episode} | Owner {owner} | Policy {version}\n{outcomes} ({flips} transitions)\n{links}\n{excerpt}"
    return IssueDraft(typed_provider, destination, key, title, body, owner, episode, reference)


def enqueue(db: sqlite3.Connection, draft: IssueDraft) -> bool:
    return (
        db.execute(
            "INSERT OR IGNORE INTO outbox(id,state,payload) VALUES(?,?,?)",
            (draft.dedupe_key, "PENDING", json.dumps(asdict(draft))),
        ).rowcount
        == 1
    )


def claim(
    db: sqlite3.Connection, provider: str, destination: str, now: float
) -> tuple[IssueDraft, str, bool, int] | None:
    rows = db.execute(
        "SELECT id,state,payload,attempts FROM outbox WHERE state IN ('PENDING','UNKNOWN','SENDING') AND lease_until<=? ORDER BY attempts,rowid",
        (now,),
    )
    for key, state, payload, count in rows:
        draft = IssueDraft(**json.loads(payload))
        if (draft.provider, draft.destination) != (provider, destination):
            continue
        lease = secrets.token_hex(16)
        db.execute(
            "UPDATE outbox SET state='SENDING',lease_id=?,lease_until=?, attempts=attempts+1 WHERE id=?",
            (lease, now + 120, key),
        )
        return draft, lease, state != "PENDING", count + 1
    return None


def deliver(tracker: Tracker, item: IssueDraft, uncertain: bool) -> str:
    matches = tracker.find(item.dedupe_key)
    if len(matches) > 1 or (not matches and uncertain):
        raise DeliveryError()
    if matches:
        return matches[0]
    if item.reference:
        tracker.update(item.reference, item)
        return item.reference
    return tracker.create(item)


def dispatch(database: Path, repo_id: str, tracker: Tracker, provider: str, destination: str, now: float) -> str | None:
    with store(database, repo_id) as db:
        job = claim(db, provider, destination, now)
    if not job:
        return None
    draft, lease, uncertain, count = job
    state = "SENT"
    delay = 0
    ref = None
    try:
        ref = deliver(tracker, draft, uncertain)
        if not isinstance(ref, str) or not re.fullmatch("[A-Za-z0-9_-]{1,128}", ref):
            raise DeliveryError()
    except (DeliveryError, OSError, ValueError) as exc:
        ref = None
        status = getattr(exc, "status", 0)
        state = "UNKNOWN"
        if status in (400, 401, 403, 404, 422) or count >= 5:
            state = "DEAD"
        elif status == 429 and not uncertain:
            state = "PENDING"
        delay = max(getattr(exc, "retry_after", 60), min(3600, 2**count))
    with store(database, repo_id) as db:
        changed = db.execute(
            "UPDATE outbox SET state=?,reference=?,lease_until=? WHERE id=? AND lease_id=? AND state='SENDING'",
            (state, ref, now + delay, draft.dedupe_key, lease),
        )
        if changed.rowcount != 1:
            raise DeliveryError("Lease lost")
    if state != "SENT":
        raise DeliveryError()
    return ref
