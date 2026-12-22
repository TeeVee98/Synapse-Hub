# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Single-writer, project-authenticated pull protocol for trusted shadow runners."""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
import hashlib
import hmac
import os
from pathlib import Path
import site
import subprocess
import sys
import tempfile
from typing import Any

from tools.orchestration.qa_evidence import MAX_XML_BYTES, extract_attempts
from tools.orchestration.qa_execution import confined, digest, invoke
from tools.orchestration.qa_shards import ShardPlan, Work, label, sign, timestamp, verify_plan


@dataclass(frozen=True)
class Lease:
    unit_id: str
    generation: int
    worker: str
    deadline: str
    manifest_id: str
    token: str


def _seal(job: Lease, key: bytes) -> Lease:
    unsigned = asdict(replace(job, token=""))
    return replace(job, token=sign(key, "lease-v1", unsigned))


def check_lease(job: Lease, plan: ShardPlan, key: bytes, now: float) -> tuple[str, ...]:
    if job.manifest_id != plan.plan_id or not hmac.compare_digest(_seal(job, key).token, job.token):
        raise ValueError("Invalid lease signature")
    if not now < timestamp(job.deadline):
        raise ValueError("Lease fenced")
    return {lane[0]: lane for lane in plan.lanes}[job.unit_id]


class Coordinator:
    """Serialize pull, heartbeat and completion. Persist signed state between requests."""

    def __init__(self, plan: ShardPlan, *, project: str, revision: str, source_digest: str,
                 key: bytes, now: float, ttl: int = 300, retries: int = 1):
        verify_plan(plan, project=project, revision=revision, source_digest=source_digest, key=key, now=now)
        if type(retries) is not int or not 0 <= retries <= 10:
            raise ValueError("Invalid retry budget")
        if type(ttl) is not int or ttl < 1:
            raise ValueError("Invalid lease duration")
        self.plan = plan
        self._key = key
        self.ttl = ttl
        self.retries = retries
        self.active: dict[str, Lease] = {}
        self.completed: dict[str, str] = {}
        self.cancelled = False

    def _auth(self, key: bytes) -> None:
        if not hmac.compare_digest(key, self._key):
            raise ValueError("Unauthorized")
        if self.cancelled:
            raise ValueError("Run cancelled")

    def _deadline(self, now: float) -> str:
        end = min(now + self.ttl, timestamp(self.plan.expires_at))
        return datetime.fromtimestamp(end, timezone.utc).isoformat()

    def pull(self, worker: str, *, key: bytes, project: str, revision: str, source_digest: str,
             profile: tuple[str, str, str], now: float) -> Lease | None:
        self._auth(key)
        label(worker)
        verify_plan(self.plan, project=project, revision=revision, source_digest=source_digest, key=key, now=now)
        if profile[1] != "pytest":
            raise ValueError("Unsupported shadow runner")
        profiles = {item.path: item.profile for item in self.plan.work}
        for job in self.active.values():
            if job.worker == worker and job.unit_id not in self.completed and now < timestamp(job.deadline):
                return job if profiles[job.unit_id] == profile else None
        for lane in self.plan.lanes:
            unit = lane[0]
            if unit in self.completed or profiles[unit] != profile:
                continue
            old = self.active.get(unit)
            if old and (now < timestamp(old.deadline) or old.generation > self.retries):
                continue
            generation = old.generation + 1 if old else 1
            lease = Lease(unit, generation, worker, self._deadline(now), self.plan.plan_id, "")
            self.active[unit] = _seal(lease, key)
            return self.active[unit]
        return None

    def _check(self, job: Lease, key: bytes, now: float) -> None:
        self._auth(key)
        if self.active.get(job.unit_id) != job:
            raise ValueError("Attempt fenced")
        check_lease(job, self.plan, key, now)

    def heartbeat(self, job: Lease, *, key: bytes, now: float) -> Lease:
        self._check(job, key, now)
        if job.unit_id in self.completed:
            raise ValueError("Already delivered")
        updated = _seal(replace(job, deadline=self._deadline(now)), key)
        self.active[job.unit_id] = updated
        return updated

    def cancel(self, *, key: bytes) -> None:
        self._auth(key)
        self.cancelled = True

    def complete(self, job: Lease, payload: bytes, *, key: bytes, now: float) -> bool:
        self._check(job, key, now)
        if not payload:
            raise ValueError("Empty delivery")
        fingerprint = hashlib.sha256(payload).hexdigest()
        previous = self.completed.get(job.unit_id)
        if previous and previous != fingerprint:
            raise ValueError("Delivery conflict")
        self.completed[job.unit_id] = fingerprint
        return previous is None

    def snapshot(self) -> dict[str, Any]:
        state = dict(plan=asdict(self.plan), ttl=self.ttl, retries=self.retries, cancelled=self.cancelled,
                     active=[asdict(job) for job in self.active.values()], completed=self.completed.copy())
        return {"state": state, "signature": sign(self._key, "coordinator-v1", state)}

    @classmethod
    def restore(cls, envelope: dict[str, Any], *, project: str, revision: str, source_digest: str,
                key: bytes, now: float) -> Coordinator:
        state = envelope["state"]
        if not hmac.compare_digest(sign(key, "coordinator-v1", state), envelope["signature"]):
            raise ValueError("Invalid coordinator signature")
        data = dict(state["plan"])
        data["work"] = tuple(Work(**item) for item in data["work"])
        data["units"] = tuple(data["units"])
        data["lanes"] = tuple(tuple(row) for row in data["lanes"])
        result = cls(ShardPlan(**data), project=project, revision=revision, source_digest=source_digest,
                     key=key, now=now, ttl=state["ttl"], retries=state["retries"])
        result.active = {row["unit_id"]: Lease(**row) for row in state["active"]}
        result.completed = dict(state["completed"])
        result.cancelled = state["cancelled"]
        return result


def checkout(root: Path) -> tuple[str, str]:
    """Require a clean Git root, including untracked sources. Bind tracked file bytes."""
    def git(*args: str) -> bytes:
        try:
            return subprocess.check_output(["git", *args], cwd=root, stderr=subprocess.PIPE, timeout=30)
        except subprocess.SubprocessError as exc:
            raise ValueError("Cannot verify checkout") from exc

    if git("rev-parse", "--show-prefix").strip() or git("status", "--porcelain", "--untracked-files=all"):
        raise ValueError("stale_base")
    revision = git("rev-parse", "HEAD").decode().strip()
    tree = hashlib.sha256()
    for path in git("ls-files", "-z").split(b"\0"):
        if path:
            file = root / os.fsdecode(path)
            content = os.fsencode(os.readlink(file)) if file.is_symlink() else file.read_bytes()
            tree.update(path + b"\0" + hashlib.sha256(content).digest())
    return revision, tree.hexdigest()


def _pytest(root: Path, item: Work, data: Path, worker: str, project: str,
            key: bytes, timeout: int) -> dict[str, Any]:
    test = confined(root, item.path)
    if item.engine != "pytest" or digest(test) != item.sha256:
        raise ValueError("Unexpected runner or source change")
    report = data / "result.xml"
    env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "LANG", "VIRTUAL_ENV") if k in os.environ}
    # The Hub sandbox redirects HOME and exposes installed runners through sys.path.
    # Do not forward arbitrary project paths or the complete parent environment.
    packages = [p for p in sys.path if Path(p).is_absolute() and Path(p).name == "site-packages"
                and not Path(p).resolve().is_relative_to(root)]
    if packages:
        env["PYTHONPATH"] = os.pathsep.join(packages)
    env.update(SYNAPSE_QA_DATA=str(data), SYNAPSE_QA_WORKER=worker, HOME=str(data),
               PYTHONUSERBASE=site.getuserbase(),
               USERPROFILE=str(data), TMPDIR=str(data), TEMP=str(data), TMP=str(data))
    args = [sys.executable, "-m", "pytest", "-q", f"--junitxml={report}", "--", str(test)]
    try:
        code = invoke(args, root, env, timeout)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Worker timeout") from exc
    if report.is_symlink() or not report.is_file() or report.stat().st_size > MAX_XML_BYTES:
        raise ValueError("Missing or unsafe JUnit evidence")
    result = extract_attempts(report.read_bytes(), code, project=project, engine=item.engine,
                              file_path=item.path, secret=key, env="shadow")
    return dict(result, path=item.path, sha256=item.sha256, exit_code=code)


def run_lease(root: Path, plan: ShardPlan, job: Lease, *, now: float, project: str,
              key: bytes, timeout: int) -> list[dict[str, Any]]:
    revision, tree = checkout(root)
    verify_plan(plan, project=project, revision=revision, source_digest=tree, key=key, now=now)
    paths = check_lease(job, plan, key, now)
    if not 1 <= timeout <= 3600:
        raise ValueError("Invalid worker timeout")
    files = {item.path: item for item in plan.work}
    rows = []
    with tempfile.TemporaryDirectory(prefix="qa-shadow-") as tmp:
        for index, path in enumerate(paths):
            folder = Path(tmp) / str(index)
            folder.mkdir()
            rows.append(_pytest(root, files[path], folder, job.worker, project, key, timeout))
    if checkout(root) != (revision, tree):
        raise ValueError("stale_base")
    return rows
