# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Trusted non-frozen Hub project regression adapter.

Delegates planning, execution, and read-only quality projections to
`tools.orchestration.{qa_platform, qa_brief, qa_view}` while enforcing:
- Separate non-frozen Python interpreter (never inside the target project)
- SHA-256 selection digest verification prior to launch (drift fails closed)
- Explicit user confirmation before executing project code
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any, Callable, Sequence

from tools.orchestration import qa_brief, qa_platform, qa_view

_LOGGER = logging.getLogger(__name__)

MAX_OUTPUT_CHARS = 262_144
RunnerFn = Callable[[list[str], Path, int], tuple[int, str, str]]

__all__ = [
    "MAX_OUTPUT_CHARS",
    "ProjectPlan",
    "probe_trusted_runtime",
    "plan_project_regression",
    "verify_selection_digest",
    "execute_project_regression",
    "project_quality_projection",
]


@dataclass(frozen=True)
class ProjectPlan:
    project_root: str
    interpreter: str
    selection_digest: str
    paths: tuple[str, ...]
    runtime_ready: bool
    reason: str = ""
    file_reasons: dict[str, list[str]] | None = None
    excluded_inventory: tuple[str, ...] = ()
    runtime_estimate_ms: int = 0
    risk_floor: dict[str, Any] | None = None
    source_revisions: dict[str, str] | None = None
    shadow_result: dict[str, Any] | None = None
    policy_digest: str = ""
    selection_mode: str = "full"
    candidate_sha: str = ""
    evidence_digest: str = ""
    status: str = ""


def _file_digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _compute_selection_digest(
    root: Path,
    ordered_paths: Sequence[str],
    *,
    policy_digest: str = "",
    selection_mode: str = "full",
    source_revisions: dict[str, str] | None = None,
) -> str:
    entries: list[dict[str, str]] = []
    for rel in ordered_paths:
        target = (root / rel).resolve()
        if not target.is_file() or root.resolve() not in target.parents:
            raise ValueError(f"Selected test file missing or outside root: {rel}")
        entries.append({"path": rel, "sha256": _file_digest(target)})
    body: dict[str, Any] = {"root": str(root.resolve()), "files": entries}
    if policy_digest or selection_mode != "full" or source_revisions is not None:
        body["policy_digest"] = str(policy_digest or "")
        body["selection_mode"] = str(selection_mode or "full")
        body["source_revisions"] = dict(source_revisions or {})
    payload = json.dumps(body, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def probe_trusted_runtime(hub_python: str, *, project_root: Path | None = None) -> dict[str, Any]:
    """Verify a non-frozen Hub Python interpreter located outside the target project."""
    if getattr(sys, "frozen", False):
        return {"ready": False, "reason": "Frozen bundle cannot execute project code directly"}
    if not hub_python or not isinstance(hub_python, str):
        return {"ready": False, "reason": "Missing Python interpreter"}
    py_path = Path(hub_python)
    if not py_path.is_absolute() or os.path.normcase(str(py_path)) != os.path.normcase(str(Path(sys.executable))):
        return {"ready": False, "reason": "Use the verified Hub interpreter"}
    if not py_path.is_file():
        return {"ready": False, "reason": "Interpreter not found"}
    if project_root is not None:
        root = Path(project_root).resolve()
        if root in (py_path.resolve(), *py_path.resolve().parents, *py_path.parents):
            return {"ready": False, "reason": "Interpreter inside target project is forbidden"}
    try:
        proc = subprocess.run(
            [
                str(py_path),
                "-I",
                "-c",
                "import os,sys; sys.path.insert(0,os.getcwd()); "
                "import tools.orchestration.qa_platform,pytest; sys.exit(sys.version_info < (3,10))",
            ],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {"ready": False, "reason": "Runtime probe failed"}
    if proc.returncode != 0:
        return {"ready": False, "reason": "Hub qa_platform unavailable in selected interpreter"}
    return {"ready": True, "interpreter": str(py_path), "reason": ""}


def plan_project_regression(
    project_root: Path,
    paths: Sequence[str],
    changed: Sequence[str],
    *,
    hub_python: str,
    base_rev: str = "",
    candidate_sha: str = "",
    env: str = "local",
    role: str = "qa",
    budget_ms: int | None = None,
    selection_mode: str = "full",
    floor_inputs: dict[str, Any] | None = None,
    durations_ms: dict[str, int] | None = None,
) -> ProjectPlan:
    """Create a read-only regression plan bound to exact file hashes and scope policy."""
    root = Path(project_root).resolve()
    if not root.is_dir() or Path(project_root).is_symlink():
        raise ValueError("Invalid project root")
    ordered = tuple(str(p).strip() for p in paths if str(p).strip())
    if not ordered:
        raise ValueError("At least one test path is required")
    for rel in ordered:
        p = Path(rel)
        if rel.startswith("-") or p.is_absolute() or p.drive or ".." in p.parts or p.suffix != ".py":
            raise ValueError(f"Invalid relative test path: {rel}")
    if selection_mode not in ("full", "mandatory", "shadow"):
        raise ValueError(f"Unsupported selection_mode: {selection_mode}")
    probe = probe_trusted_runtime(hub_python, project_root=root)
    expl: dict[str, Any] = {}
    try:
        expl = qa_platform.explain_regression_scope(
            root,
            list(ordered),
            list(changed),
            base_rev=base_rev,
            candidate_sha=candidate_sha,
            env=env,
            role=role,
            budget_ms=budget_ms,
            selection_mode=selection_mode,
            floor_inputs=floor_inputs,
            durations_ms=durations_ms,
        )
    except Exception as exc:
        _LOGGER.debug("Hub qa_platform.explain_regression_scope unavailable for %s: %s", root, exc)
    policy_digest = str(expl.get("policy_digest") or "")
    source_revisions = dict(expl.get("source_revisions") or {}) if expl else None
    bind_policy = bool(expl and (base_rev or candidate_sha or floor_inputs or durations_ms or budget_ms is not None or selection_mode != "full" or env != "local" or role != "qa"))
    digest = _compute_selection_digest(
        root,
        ordered,
        policy_digest=policy_digest if bind_policy else "",
        selection_mode=selection_mode,
        source_revisions=source_revisions if bind_policy else None,
    )
    if probe["ready"]:
        try:
            qa_platform.plan(root, list(ordered), list(changed))
        except Exception as exc:
            _LOGGER.debug("Hub qa_platform.plan unavailable for %s: %s", root, exc)
    risk_floor = expl.get("risk_floor") if isinstance(expl.get("risk_floor"), dict) else None
    ev_digest = str((risk_floor or {}).get("evidence_digest") or policy_digest)
    eff_sha = str((source_revisions or {}).get("candidate_sha") or candidate_sha)
    status = "ready" if probe["ready"] else "manual_review_ready"
    return ProjectPlan(
        project_root=str(root),
        interpreter=str(probe.get("interpreter", "")),
        selection_digest=digest,
        paths=ordered,
        runtime_ready=bool(probe["ready"]),
        reason=str(probe.get("reason") or ""),
        file_reasons=dict(expl.get("file_reasons") or {}),
        excluded_inventory=tuple(str(x) for x in expl.get("excluded_inventory") or ()),
        runtime_estimate_ms=int(expl.get("runtime_estimate_ms") or 0),
        risk_floor=risk_floor,
        source_revisions=source_revisions if bind_policy else None,
        shadow_result=dict(expl.get("shadow_result") or {"merged_into_approved": False}),
        policy_digest=policy_digest if bind_policy else "",
        selection_mode=selection_mode,
        candidate_sha=eff_sha,
        evidence_digest=ev_digest,
        status=status,
    )


def verify_selection_digest(plan: ProjectPlan) -> bool:
    """Return True iff every planned file and bound policy/revision metadata match."""
    try:
        bind_policy = bool(plan.policy_digest and (plan.selection_mode != "full" or plan.source_revisions is not None))
        actual = _compute_selection_digest(
            Path(plan.project_root),
            plan.paths,
            policy_digest=plan.policy_digest if bind_policy else "",
            selection_mode=plan.selection_mode,
            source_revisions=plan.source_revisions if bind_policy else None,
        )
        return actual == plan.selection_digest
    except (ValueError, OSError):
        return False


def _default_runner(cmd: list[str], cwd: Path, timeout: int) -> tuple[int, str, str]:
    proc = subprocess.run(
        cmd,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    return proc.returncode, (proc.stdout or "")[:MAX_OUTPUT_CHARS], (proc.stderr or "")[:MAX_OUTPUT_CHARS]


def execute_project_regression(
    plan: ProjectPlan,
    *,
    confirmed: bool,
    timeout: int = 120,
    runner_fn: RunnerFn | None = None,
) -> dict[str, Any]:
    """Execute a verified, user-confirmed regression plan in a non-frozen process."""
    if not confirmed:
        raise ValueError("Explicit confirmation is required before running project code")
    if not plan.runtime_ready:
        raise ValueError(f"Trusted runtime is not ready: {plan.reason}")
    if not verify_selection_digest(plan):
        raise ValueError("Selection digest drift detected; re-plan before execution")
    if timeout < 1 or timeout > 600:
        raise ValueError("Timeout must be between 1 and 600 seconds")
    cmd = [plan.interpreter, "-m", "pytest", "-q", "--", *plan.paths]
    runner = runner_fn or _default_runner
    rc, out, err = runner(cmd, Path(plan.project_root), timeout)
    return {
        "ok": rc == 0,
        "exit_code": rc,
        "selection_digest": plan.selection_digest,
        "paths": list(plan.paths),
        "stdout": out[:MAX_OUTPUT_CHARS],
        "stderr": err[:MAX_OUTPUT_CHARS],
        "source": "hub",
    }


def project_quality_projection(project_root: Path, *, run_id: str | None = None) -> dict[str, Any]:
    """Read-only projection from Hub `qa_view` / `qa_brief` (never launches tests)."""
    root = Path(project_root).resolve()
    view_summary: dict[str, Any] = {}
    brief_summary: dict[str, Any] = {}
    try:
        qview = qa_view.build_local_quality_view(root)
        view_summary = {"available": True, "fresh": getattr(qview, "fresh", True)}
    except Exception:
        view_summary = {"available": False, "fresh": False}
    if run_id:
        try:
            brief = qa_brief.summarize_run(root, run_id)
            brief_summary = {"available": True, "run_id": run_id, "headline": getattr(brief, "headline", "")}
        except Exception:
            brief_summary = {"available": False, "run_id": run_id}
    return {
        "source": "hub",
        "project_root": str(root),
        "runner_invoked": False,
        "quality_view": view_summary,
        "brief": brief_summary,
    }

_ALLOWED_CONNECTOR_ADAPTERS = frozenset({"jira", "github", "gitlab"})
_FORBIDDEN_CREDENTIAL_KEYS = frozenset({"token", "api_token", "password", "passwd", "secret", "pat", "authorization"})
_CONNECTOR_STATE_REL = ".synapse/runtime/connector_dispatch.json"


@dataclass(frozen=True)
class DispatchReceipt:
    """Immutable receipt for authorized connector preview, dispatch, status, or withdraw."""

    candidate_sha: str
    evidence_digest: str
    status: str
    pending: bool
    adapter: str = ""
    operation: str = ""
    destination: str = ""
    payload_digest: str = ""
    remote_id: str = ""
    reconcile_required: bool = False
    reason: str = ""


def _dispatch_connector_to_dict(rcpt: DispatchReceipt) -> dict[str, Any]:
    return {
        "candidate_sha": rcpt.candidate_sha,
        "evidence_digest": rcpt.evidence_digest,
        "status": rcpt.status,
        "pending": rcpt.pending,
        "adapter": rcpt.adapter,
        "operation": rcpt.operation,
        "destination": rcpt.destination,
        "payload_digest": rcpt.payload_digest,
        "remote_id": rcpt.remote_id,
        "reconcile_required": rcpt.reconcile_required,
        "reason": rcpt.reason,
    }


def _connector_payload_digest(adapter: str, operation: str, destination: str, account: str, body: Any) -> str:
    raw = json.dumps(
        {
            "adapter": adapter,
            "operation": operation,
            "destination": destination,
            "account": account,
            "payload": body if isinstance(body, dict) else {},
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _has_raw_credentials(obj: Any) -> bool:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).strip().lower() in _FORBIDDEN_CREDENTIAL_KEYS:
                return True
            if _has_raw_credentials(v):
                return True
    elif isinstance(obj, list):
        return any(_has_raw_credentials(x) for x in obj)
    return False


def _load_connector_state(root: Path) -> dict[str, Any]:
    path = root / _CONNECTOR_STATE_REL
    if not path.is_file():
        return {}
    loaded = json.loads(path.read_text(encoding="utf-8"))
    return dict(loaded) if isinstance(loaded, dict) else {}


def _save_connector_state(root: Path, data: dict[str, Any]) -> None:
    path = root / _CONNECTOR_STATE_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True), encoding="utf-8")


def _dispatch_connector_worker(
    payload: dict[str, Any],
    *,
    adapter_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
) -> DispatchReceipt:
    """Route allowlisted project-connector-* operations enforcing consent, digest, and credential isolation."""
    raw_root = payload.get("project_root")
    cand = str(payload.get("candidate_sha") or "")
    ev_dig = str(payload.get("evidence_digest") or "")
    if not isinstance(raw_root, str) or "hub_python" in payload:
        return DispatchReceipt(cand, ev_dig, "rejected", False, reason="invalid_project_root")
    root = Path(raw_root)
    if not root.is_absolute() or not root.is_dir() or root.is_symlink():
        return DispatchReceipt(cand, ev_dig, "rejected", False, reason="invalid_project_root")
    op = str(payload.get("op") or "")
    state = _load_connector_state(root)
    if op == "project-connector-status":
        dig = str(payload.get("payload_digest") or "")
        row = state.get(dig)
        if not isinstance(row, dict):
            return DispatchReceipt(cand, ev_dig, "not_found", False, payload_digest=dig, reason="unknown_dispatch")
        return DispatchReceipt(**row)
    if op == "project-connector-withdraw":
        dig = str(payload.get("payload_digest") or "")
        rcpt = DispatchReceipt(cand, ev_dig, "withdrawn", False, payload_digest=dig, reason="user_withdrawn")
        state[dig] = _dispatch_connector_to_dict(rcpt)
        _save_connector_state(root, state)
        return rcpt
    adapter = str(payload.get("adapter") or "").strip().lower()
    operation = str(payload.get("operation") or "").strip().lower()
    destination = str(payload.get("destination") or "").strip()
    account = str(payload.get("account") or "").strip()
    body = payload.get("payload") if isinstance(payload.get("payload"), dict) else {}
    if adapter not in _ALLOWED_CONNECTOR_ADAPTERS:
        return DispatchReceipt(cand, ev_dig, "rejected", False, adapter=adapter, reason="unsupported_adapter")
    if _has_raw_credentials(body):
        return DispatchReceipt(cand, ev_dig, "rejected", False, adapter=adapter, reason="credentials_forbidden_in_payload")
    dig = _connector_payload_digest(adapter, operation, destination, account, body)
    if op == "project-connector-preview":
        return DispatchReceipt(cand, ev_dig, "preview_only", False, adapter, operation, destination, dig, reason="offline_preview")
    if op != "project-connector-dispatch":
        return DispatchReceipt(cand, ev_dig, "rejected", False, adapter=adapter, reason="unsupported_operation")
    if payload.get("confirmed") is not True:
        return DispatchReceipt(cand, ev_dig, "denied", False, adapter, operation, destination, dig, reason="consent_required")
    if payload.get("payload_digest") != dig:
        return DispatchReceipt(cand, ev_dig, "rejected", False, adapter, operation, destination, dig, reason="payload_digest_mismatch")
    if adapter_fn is None:
        rcpt = DispatchReceipt(cand, ev_dig, "blocked_sandbox", True, adapter, operation, destination, dig, reconcile_required=False, reason="unprovisioned_adapter")
    else:
        try:
            res = adapter_fn({"adapter": adapter, "operation": operation, "destination": destination, "account": account, "payload": body})
            rcpt = DispatchReceipt(cand, ev_dig, str(res.get("status") or "dispatched"), False, adapter, operation, destination, dig, str(res.get("remote_id") or ""), False, "dispatched")
        except Exception:
            rcpt = DispatchReceipt(cand, ev_dig, "reconcile_required", True, adapter, operation, destination, dig, "", True, "cancelled_or_timeout_after_dispatch")
    state[dig] = _dispatch_connector_to_dict(rcpt)
    _save_connector_state(root, state)
    return rcpt


def _dispatch_cycle_worker(payload: dict[str, Any]) -> dict[str, Any]:
    """Handle allowlisted project-cycle-* commands returning recoverable, grant-free dicts."""
    from tools.orchestration import qa_cycle

    raw_root = payload.get("project_root")
    if not isinstance(raw_root, str) or "hub_python" in payload:
        return {"ok": False, "recoverable": True, "error": "invalid_project_root", "status": "error"}
    root = Path(raw_root)
    if not root.is_absolute() or not root.is_dir() or root.is_symlink():
        return {"ok": False, "recoverable": True, "error": "invalid_project_root", "status": "error"}
    op = str(payload.get("op") or "")
    cycle_id = str(payload.get("cycle_id") or "")
    request_id = str(payload.get("request_id") or "")
    daemon_ok = bool(payload.get("daemon_available", True))
    if op == "project-cycle-start":
        view = qa_cycle.cycle_command_start(
            root,
            cycle_id=cycle_id,
            project=str(payload.get("project") or root.name),
            candidate_sha=str(payload.get("candidate_sha") or ""),
            request_id=request_id,
            stage=str(payload.get("stage") or "plan"),
            cancelled=bool(payload.get("cancelled", False)),
            daemon_available=daemon_ok,
        )
    elif op == "project-cycle-status":
        view = qa_cycle.cycle_command_status(root, cycle_id=cycle_id, daemon_available=daemon_ok)
    elif op == "project-cycle-pause":
        view = qa_cycle.cycle_command_pause(root, cycle_id=cycle_id, request_id=request_id, daemon_available=daemon_ok)
    elif op == "project-cycle-resume":
        view = qa_cycle.cycle_command_resume(
            root,
            cycle_id=cycle_id,
            request_id=request_id,
            cancelled=bool(payload.get("cancelled", False)),
            daemon_available=daemon_ok,
        )
    else:
        return {"ok": False, "recoverable": True, "error": "unsupported_operation", "status": "error"}
    return qa_cycle.cycle_view_to_dict(view)


def _dispatch_network_worker(payload: dict[str, Any]) -> dict[str, Any]:
    """Handle allowlisted project-network-* commands with independent grants and persisted disable."""
    from dataclasses import asdict
    from tools.orchestration import network_client as ncli
    from tools.orchestration import network_policy as np_mod

    allowed_ops = frozenset({
        "project-network-status",
        "project-network-review",
        "project-network-pull",
        "project-network-contribute",
        "project-network-withdraw",
        "project-network-disable",
    })
    raw_root = payload.get("project_root")
    cand = str(payload.get("candidate_sha") or "")
    ev_dig = str(payload.get("evidence_digest") or "")
    if not isinstance(raw_root, str) or "hub_python" in payload:
        return asdict(ncli.NetworkScope(cand, ev_dig, "denied", False, reason="invalid_project_root"))
    root = Path(raw_root)
    if not root.is_absolute() or not root.is_dir() or root.is_symlink():
        return asdict(ncli.NetworkScope(cand, ev_dig, "denied", False, reason="invalid_project_root"))
    op = str(payload.get("op") or "")
    if op not in allowed_ops:
        return asdict(ncli.NetworkScope(cand, ev_dig, "denied", False, reason="unsupported_operation"))

    scope_file = root / ".synapse" / "runtime" / "network_scope.json"
    clean_meta = ncli._scrub_network_metadata(payload.get("metadata"))
    if op == "project-network-disable":
        scope_file.parent.mkdir(parents=True, exist_ok=True)
        scope_file.write_text(
            json.dumps({"disabled": True}, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        return asdict(
            ncli.NetworkScope(cand, ev_dig, "disabled", False, False, False, True, "user_disabled", clean_meta)
        )

    persisted_disabled = False
    if scope_file.is_file():
        try:
            persisted_disabled = json.loads(scope_file.read_text(encoding="utf-8")).get("disabled") is True
        except Exception:
            persisted_disabled = True
    trial_verdict = str(payload.get("trial_verdict") or "HOLD").strip().upper()
    policy = np_mod.resolve_sharing_policy(payload.get("policy"))
    if op == "project-network-status":
        return asdict(
            ncli.project_network_status(
                candidate_sha=cand,
                evidence_digest=ev_dig,
                policy=policy,
                trial_verdict=trial_verdict,
                disabled=persisted_disabled,
                metadata=clean_meta,
            )
        )
    if op == "project-network-review":
        return asdict(
            ncli.NetworkScope(cand, ev_dig, "preview_only", False, False, False, persisted_disabled, "offline_review_only", clean_meta)
        )
    if persisted_disabled and op in ("project-network-pull", "project-network-contribute"):
        return asdict(
            ncli.NetworkScope(cand, ev_dig, "disabled", False, False, False, True, "network_disabled", clean_meta)
        )
    if payload.get("grant_kind") != "network" or payload.get("confirmed") is not True:
        return asdict(
            ncli.NetworkScope(cand, ev_dig, "denied", False, False, False, persisted_disabled, "network_grant_required", clean_meta)
        )
    for flag, st in (
        ("cancelled", "cancelled"),
        ("no_route", "no_route"),
        ("cache_expired", "cache_expired"),
        ("stale_card", "stale_card"),
    ):
        if payload.get(flag) is True:
            return asdict(ncli.NetworkScope(cand, ev_dig, st, False, False, False, persisted_disabled, st, clean_meta))
    if op == "project-network-withdraw":
        return asdict(
            ncli.NetworkScope(cand, ev_dig, "withdrawn", False, False, False, persisted_disabled, "user_withdrawn", clean_meta)
        )
    if trial_verdict != "ALLOW":
        if op == "project-network-pull" and payload.get("offline_fixture") is True:
            return asdict(
                ncli.NetworkScope(cand, ev_dig, "preview_only", False, False, False, persisted_disabled, "offline_fixture_only", clean_meta)
            )
        return asdict(
            ncli.NetworkScope(cand, ev_dig, "hold_offline_only", False, False, False, persisted_disabled, "trial_hold_offline_only", clean_meta)
        )
    return asdict(
        ncli.NetworkScope(
            cand,
            ev_dig,
            "ready",
            True,
            receive_enabled=(op == "project-network-pull"),
            contribute_enabled=(op == "project-network-contribute"),
            disabled=False,
            reason="authorized",
            metadata=clean_meta,
        )
    )


def project_worker(payload: dict[str, Any]) -> dict[str, Any]:
    """Only the host selects the interpreter. The native layer owns single-use consent."""
    if not isinstance(payload, dict) or not isinstance(payload.get("project_root"), str):
        raise ValueError("Missing project")
    op = payload.get("op")
    if isinstance(op, str) and op.startswith("project-cycle-"):
        return _dispatch_cycle_worker(payload)
    if isinstance(op, str) and op.startswith("project-connector-"):
        return _dispatch_connector_to_dict(_dispatch_connector_worker(payload))
    if isinstance(op, str) and op.startswith("project-network-"):
        return _dispatch_network_worker(payload)
    root = Path(payload["project_root"])
    if not root.is_absolute() or not root.is_dir() or root.is_symlink():
        raise ValueError("Invalid project")
    if op == "project-read":
        return project_quality_projection(root, run_id=payload.get("run_id"))
    if op not in ("project-plan", "project-execute") or "hub_python" in payload:
        raise ValueError("Unsupported operation")
    paths = payload.get("paths")
    if not isinstance(paths, list) or not paths or len(paths) > 256 or not all(isinstance(p, str) and p.strip() for p in paths):
        raise ValueError("Invalid selection")
    now = int(time.time())
    if op == "project-execute":
        if payload.get("confirmed") is not True:
            return {"ok": False, "error": "consent_required"}
        expiry = payload.get("expires_at")
        if type(expiry) is not int or not now < expiry <= now + 300:
            return {"ok": False, "error": "expired"}
    interpreter = "" if getattr(sys, "frozen", False) else sys.executable
    sel_mode = str(payload.get("selection_mode") or "full")
    cand_sha = str(payload.get("candidate_sha") or "")
    base_rev = str(payload.get("base_rev") or "")
    changed = [str(x) for x in payload.get("changed") or ()] if isinstance(payload.get("changed"), list) else []
    plan = plan_project_regression(
        root,
        paths,
        changed,
        hub_python=interpreter,
        base_rev=base_rev,
        candidate_sha=cand_sha,
        selection_mode=sel_mode,
    )
    runtime_id = ""
    if plan.runtime_ready:
        runtime_id = hashlib.sha256((plan.interpreter + _file_digest(Path(plan.interpreter))).encode()).hexdigest()
    if op == "project-plan":
        return {
            "project_root": plan.project_root,
            "paths": list(plan.paths),
            "selection_digest": plan.selection_digest,
            "runtime_ready": plan.runtime_ready,
            "reason": plan.reason,
            "expires_at": now + 300,
            "runtime_id": runtime_id,
            "file_reasons": dict(plan.file_reasons or {}),
            "excluded_inventory": list(plan.excluded_inventory),
            "runtime_estimate_ms": plan.runtime_estimate_ms,
            "risk_floor": plan.risk_floor or {},
            "source_revisions": dict(plan.source_revisions or {}),
            "shadow_result": dict(plan.shadow_result or {"merged_into_approved": False}),
            "policy_digest": plan.policy_digest,
            "selection_mode": plan.selection_mode,
            "candidate_sha": plan.candidate_sha,
            "evidence_digest": plan.evidence_digest,
            "status": plan.status,
        }
    if not plan.runtime_ready:
        return {"ok": False, "error": "runtime_unavailable"}
    if runtime_id != payload.get("runtime_id") or plan.selection_digest != payload.get("selection_digest"):
        return {"ok": False, "error": "stale"}
    if "policy_digest" in payload and payload.get("policy_digest") != plan.policy_digest:
        return {"ok": False, "error": "stale"}
    if "source_revisions" in payload and payload.get("source_revisions") != (plan.source_revisions or {}):
        return {"ok": False, "error": "stale"}
    try:
        result = execute_project_regression(plan, confirmed=True)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "timeout", "timed_out": True}
    return {key: result[key] for key in ("ok", "exit_code", "selection_digest", "paths", "source")}
