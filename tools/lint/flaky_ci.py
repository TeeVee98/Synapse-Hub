# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Protected collector. Trust keys and destinations come only from the CI environment."""

from __future__ import annotations
import argparse
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
import glob
import hmac
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from typing import Any, NoReturn

from tools.core.flaky_history import append, history, store
from tools.core.policy_pack import PIN, PolicyReceipt, resolve_policy_pack
from tools.lint.flaky_events import RunEvent, parse_report, read_report, fingerprint, timestamp
from tools.lint.flaky_governance import Verdict, classify_ci
from tools.lint.quarantine_manifest import sign, signature
from tools.report.flaky_outbox import DeliveryError, dispatch, enqueue, render

MODES = ("off", "observe", "enforce")


@dataclass(frozen=True)
class Context:
    repo_id: str
    workflow: str
    env_key: str
    owner: str
    mode: str
    provider: str
    destination: str
    runs_url: str
    writes: bool


def settings() -> tuple[Context, bytes, PolicyReceipt]:
    root = Path.cwd()
    cfg, policy = resolve_policy_pack(root, root / "synapse.config.json", os.environ[PIN])
    options = cfg.get("flaky_ci", {})
    raw = json.loads(os.environ["SYNAPSE_CI_CONTEXT"])
    if not isinstance(options, dict) or set(options) - {"owner", "mode", "tracker"} or not isinstance(raw, dict):
        raise ValueError("Invalid governance context")
    requested = options.get("mode", "off")
    raw["mode"] = MODES[min(MODES.index(requested), MODES.index(raw["mode"]))]
    ctx = Context(**raw)
    if (
        type(ctx.writes) is not bool
        or any(not isinstance(v, str) or not v.strip() for k, v in asdict(ctx).items() if k != "writes")
        or ctx.mode == "off"
        or ctx.provider not in ("github", "jira")
        or (ctx.owner, ctx.provider) != (options.get("owner"), options.get("tracker"))
    ):
        raise ValueError("CI disabled or destination mismatch")
    key = bytes.fromhex(os.environ["SYNAPSE_CI_KEY"])
    if len(key) < 32:
        raise ValueError("Missing signing key")
    return ctx, key, policy


def collect(args: argparse.Namespace, ctx: Context, key: bytes) -> tuple[RunEvent, ...]:
    metadata = json.loads(read_report(Path(args.run_meta)))
    mac = metadata.pop("hmac", None)
    if not isinstance(mac, str) or not hmac.compare_digest(signature(metadata, key), mac):
        raise ValueError("Invalid trusted envelope")
    if any(metadata.get(field) != getattr(ctx, field) for field in ("repo_id", "workflow", "env_key")):
        raise ValueError("Producer mismatch")
    expected = metadata.pop("reports")
    if not isinstance(expected, dict) or not 1 <= len(expected) <= 256 or len(expected) != metadata["shards"]:
        raise ValueError("Invalid inventory")
    events: list[RunEvent] = []
    size = 0
    for name in glob.iglob(args.reports, recursive=True):
        path = Path(name)
        if path.is_symlink() or not path.is_file() or path.name not in expected:
            raise ValueError("Unexpected report")
        data = read_report(path)
        size += len(data)
        if size > 64 * 1024 * 1024 or hashlib.sha256(data).hexdigest() != expected.pop(path.name):
            raise ValueError("Report integrity failure")
        events.extend(parse_report(data, {**metadata, "shard": path.name}))
        if len(events) > 100000:
            raise ValueError("Batch limit")
    if expected or not events:
        raise ValueError("Missing reports")
    return tuple(events)


def save(db: sqlite3.Connection, key: str, row: dict[str, Any]) -> None:
    db.execute("INSERT OR REPLACE INTO episodes VALUES(?,?)", (key, json.dumps(row, sort_keys=True)))


def reconcile(db: sqlite3.Connection, ctx: Context, policy: PolicyReceipt, now: float) -> None:
    for key, payload in db.execute("SELECT test_key,payload FROM episodes").fetchall():
        row = json.loads(payload)
        if row["env_key"] != ctx.env_key:
            continue
        if row["state"] not in ("CANDIDATE", "QUARANTINED", "PROBATION"):
            continue
        if (
            now >= row["expires"]
            or row["policy"] != policy.digest
            or ctx.mode != "enforce"
            or (row["owner"], row["destination"], row["provider"]) != (ctx.owner, ctx.destination, ctx.provider)
        ):
            row.update(state="EXPIRED", reason="EXPIRED_OR_DISABLED")
            db.execute("UPDATE outbox SET state='CANCELLED' WHERE id=? AND state!='SENT'", (row["intent"],))
        elif row["state"] == "CANDIDATE":
            sent = db.execute("SELECT reference FROM outbox WHERE id=? AND state='SENT'", (row["intent"],)).fetchone()
            if not sent:
                continue
            row.update(state="QUARANTINED", reference=sent[0], activated=now)
        else:
            continue
        save(db, key, row)


def evaluate(db: sqlite3.Connection, event: RunEvent, ctx: Context, policy: PolicyReceipt, now: float) -> None:
    key = event.test_key
    old = db.execute("SELECT payload FROM episodes WHERE test_key=?", (key,)).fetchone()
    prior = json.loads(old[0]) if old else {}
    runs = sorted(history(db, key), key=lambda r: (r.started_utc, r.workflow, r.run_id, r.attempt))
    latest = runs[-1]
    active = prior.get("state") in ("QUARANTINED", "PROBATION")
    if active:
        previous = Verdict(**{k: prior[k] for k in Verdict.__annotations__})
        checks = tuple(r for r in runs if timestamp(r.started_utc).timestamp() > prior["activated"])
        if not checks:
            return
        verdict = classify_ci(checks, previous)
        if any(r.critical or r.freeze or r.definition != prior["definition"] for r in checks) or any(
            r.outcome == "FAIL" and r.failure_hash != prior["signature"] for r in checks
        ):
            verdict = Verdict("BLOCKED", verdict.samples, verdict.flips, 0, "CHANGED_FAILURE", previous.episode)
        prior.update(asdict(verdict), last=[latest.started_utc, latest.run_id])
        clean = [r for r in checks if r.attempt == 1 and r.outcome in ("PASS", "FAIL") and not r.retried][-5:]
        prior.update(
            outcomes="".join(r.outcome[0] for r in clean),
            prs=sorted({r.pr for r in clean if r.pr}),
            commits=sorted({r.sha for r in clean}),
            pass_fraction=sum(r.outcome == "PASS" for r in clean) / len(clean) if clean else None,
            retry_count=sum(r.attempt > 1 or r.retried for r in checks),
        )
        if verdict.state == "RECOVERED":
            draft = render(
                ctx.provider,
                ctx.destination,
                ctx.owner,
                prior["episode"],
                tuple(runs[-5:]),
                policy.version,
                ctx.runs_url,
                prior["reference"],
            )
            enqueue(db, draft)
        save(db, key, prior)
        return
    if prior.get("state") in ("RECOVERED", "EXPIRED", "BLOCKED"):
        prior["reset"] = prior["last"]
    if "reset" in prior:
        runs = [r for r in runs if (r.started_utc, r.run_id) > tuple(prior["reset"])]
        if not runs:
            return
    verdict = classify_ci(tuple(runs))
    window = tuple(r for r in runs if r.attempt == 1 and r.outcome in ("PASS", "FAIL") and not r.retried)[-5:]
    row = {
        **asdict(verdict),
        "test_key": key,
        "env_key": event.env_key,
        "last": [latest.started_utc, latest.run_id],
        "pass_fraction": sum(r.outcome == "PASS" for r in window) / len(window) if window else None,
        "retry_count": sum(r.attempt > 1 or r.retried for r in runs),
        "policy": policy.digest,
        "prs": sorted({r.pr for r in window if r.pr}),
        "commits": sorted({r.sha for r in window}),
        "outcomes": "".join(r.outcome[0] for r in window),
        "version": policy.version,
    }
    if (
        prior.get("state") == "RECOVERED"
        and latest.lane == "main"
        and latest.outcome == "PASS"
        and not latest.retried
        and latest.attempt == 1
    ):
        row.update(state="STABLE", reason="CLEAN_MAIN")
    previous_ref = prior.get("reference", prior.get("previous_reference"))
    if previous_ref:
        row["previous_reference"] = previous_ref
    if "reset" in prior:
        row["reset"] = prior["reset"]
    if prior.get("state") == "CANDIDATE":
        if verdict.state == "CANDIDATE" and prior["signature"] == next(
            r.failure_hash for r in window if r.outcome == "FAIL"
        ):
            prior.update(row)
            prior["episode"] = json.loads(old[0])["episode"]
            save(db, key, prior)
            return
        db.execute("UPDATE outbox SET state='CANCELLED' WHERE id=? AND state!='SENT'", (prior["intent"],))
    if verdict.state == "CANDIDATE":
        episode = fingerprint(ctx.repo_id, key, latest.run_id, latest.started_utc)
        draft = render(ctx.provider, ctx.destination, ctx.owner, episode, window, policy.version, ctx.runs_url)
        if previous_ref:
            draft = replace(draft, body=draft.body + "\nPrevious issue " + previous_ref)
        if ctx.mode == "enforce":
            row.pop("reset", None)
            enqueue(db, draft)
            row.update(
                episode=episode,
                intent=draft.dedupe_key,
                signature=next(r.failure_hash for r in window if r.outcome == "FAIL"),
                owner=ctx.owner,
                provider=ctx.provider,
                destination=ctx.destination,
                expires=now + 604800,
                definition=latest.definition,
                start=latest.started_utc,
                run_id=latest.run_id,
            )
        else:
            row.update(state="OBSERVE", preview=draft.body)
    save(db, key, row)


def snapshot(db: sqlite3.Connection, ctx: Context) -> list[dict[str, Any]]:
    return [
        row
        for (payload,) in db.execute("SELECT payload FROM episodes ORDER BY test_key")
        if (row := json.loads(payload))["env_key"] == ctx.env_key
    ]


def blocked(events: tuple[RunEvent, ...], rows: list[dict[str, Any]]) -> bool:
    current = {row["test_key"]: row for row in rows}
    for event in events:
        if event.outcome == "PASS":
            continue
        row = current[event.test_key]
        if (
            event.outcome != "FAIL"
            or event.lane != "lab"
            or row["state"] not in ("QUARANTINED", "PROBATION")
            or event.failure_hash != row["signature"]
            or timestamp(event.started_utc).timestamp() <= row["activated"]
        ):
            return True
    return False


def execute(args: argparse.Namespace, now: datetime) -> tuple[int, dict[str, Any]]:
    ctx, key, policy = settings()
    database = Path(args.db)
    op = args.ci
    clock = now.timestamp()
    result: dict[str, Any] = {"schema_version": 1, "status": "OK", "policy": asdict(policy), "inserted": 0}
    events = collect(args, ctx, key) if op == "ingest" else ()
    if events and not events[0].trusted:
        return 0, {**result, "status": "ADVISORY"}
    if not events and not database.is_file():
        raise DeliveryError("Missing history")
    with store(database, ctx.repo_id) as db:
        producer = db.execute("SELECT workflow FROM producers WHERE environment=?", (ctx.env_key,)).fetchone()
        if producer and producer[0] != ctx.workflow:
            raise ValueError("Workflow mismatch")
        reconcile(db, ctx, policy, clock)
        if events:
            result["inserted"] = append(db, events, now)
            if result["inserted"]:
                for event in events:
                    evaluate(db, event, ctx, policy, clock)
    if op == "dispatch" and args.apply:
        if ctx.mode != "enforce" or ctx.writes is not True:
            raise ValueError("Writes disabled")
        from tools.contrib.flaky_trackers import IssueTracker, protected_transport

        tracker = IssueTracker(ctx.provider, ctx.destination, protected_transport(ctx.provider))
        result["reference"] = dispatch(database, ctx.repo_id, tracker, ctx.provider, ctx.destination, clock)
    with store(database, ctx.repo_id) as db:
        reconcile(db, ctx, policy, clock)
        rows = snapshot(db, ctx)
        result["tests"] = rows
        result["queue"] = dict(db.execute("SELECT state,count(*) FROM outbox GROUP BY state"))
        oldest = db.execute("SELECT min(created) FROM outbox WHERE state NOT IN ('SENT','CANCELLED')").fetchone()[0]
        result["oldest_undelivered_seconds"] = max(0, int(clock - oldest)) if oldest is not None else None
        result["overdue"] = sum(r["state"] == "EXPIRED" for r in rows)
        if op == "dispatch" and not args.apply:
            result["status"] = "DRY_RUN"
            result["drafts"] = [
                json.loads(payload) for (payload,) in db.execute("SELECT payload FROM outbox WHERE state='PENDING'")
            ]
    if op == "manifest":
        entries = {row["test_key"]: row for row in rows if row["state"] in ("QUARANTINED", "PROBATION")}
        manifest = sign(
            {
                "repo_id": ctx.repo_id,
                "policy": policy.digest,
                "env_key": ctx.env_key,
                "issued": clock,
                "expires": clock + 3600,
                "entries": entries,
            },
            key,
        )
        output = Path(args.output)
        if output.resolve() == database.resolve() or output.is_symlink():
            raise ValueError("Unsafe output")
        import tempfile

        with tempfile.NamedTemporaryFile(mode="w", encoding="utf8", dir=output.parent, delete=False) as stream:
            json.dump(manifest, stream)
        os.replace(stream.name, output)
        result["isolated"] = len(entries)
    if blocked(events, rows):
        return 1, {**result, "status": "BLOCKED"}
    return 0, result


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise ValueError("Invalid CI flags")


def main() -> int:
    parser = Parser(description="Cross-PR flaky governance", allow_abbrev=False)
    parser.add_argument("--ci", choices=("ingest", "report", "dispatch", "manifest"), required=True)
    parser.add_argument("--db", required=True)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--run-meta")
    parser.add_argument("--reports")
    parser.add_argument("--output")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    try:
        args = parser.parse_args()
        if (
            bool(args.run_meta) != (args.ci == "ingest")
            or bool(args.reports) != (args.ci == "ingest")
            or bool(args.output) != (args.ci == "manifest")
            or ((args.apply or args.dry_run) and args.ci != "dispatch")
        ):
            raise ValueError("Incompatible flags")
        rc, payload = execute(args, datetime.now(timezone.utc))
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError, OverflowError):
        rc, payload = 2, {"schema_version": 1, "status": "INVALID_INPUT_OR_POLICY"}
    except (OSError, sqlite3.Error, DeliveryError):
        rc, payload = 3, {"schema_version": 1, "status": "STATE_OR_DELIVERY_UNAVAILABLE"}
    print(json.dumps(payload, sort_keys=True))
    return rc
