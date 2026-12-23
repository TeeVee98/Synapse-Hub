# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Declarative subcommand route registry and dispatcher for the qa CLI."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

RouteHandler = Callable[[Any, Path], tuple[dict[str, Any], int]]
ROUTES: dict[str, RouteHandler] = {}


def exit_for_status(data: dict[str, Any]) -> int:
    """Map normalized QA verdict status to deterministic CLI exit code."""
    return {"passed": 0, "failed": 1, "blocked": 2}[data["status"]]


def register_route(name: str, handler: RouteHandler) -> None:
    """Register or replace a named qa CLI subcommand route handler."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Route name must be a non-empty string")
    ROUTES[name.strip()] = handler


def dispatch(action: str, args: Any, root: Path) -> tuple[dict[str, Any], int]:
    """Dispatch a parsed qa CLI action to its registered route handler."""
    handler = ROUTES.get(action)
    if handler is None:
        raise ValueError(f"Unknown QA action: {action}")
    return handler(args, root)


def registered_routes() -> tuple[str, ...]:
    """Return sorted names of currently registered qa CLI routes."""
    return tuple(sorted(ROUTES.keys()))


def route_contract() -> dict[str, dict[str, bool]]:
    """Return read-only metadata describing registered qa CLI route contracts."""
    read_only = {"plan", "review", "history", "dashboard"}
    return {
        name: {"registered": True, "read_only": name in read_only, "opt_in_heal": name == "run"}
        for name in registered_routes()
    }


def _shadow_scope(root: Path, project: str) -> dict[str, Any]:
    import os
    from tools.orchestration.qa_workers import checkout
    from tools.orchestration.qa_shards import label

    label(project)
    key = bytes.fromhex(os.environ.get("SYNAPSE_QA_KEY", ""))
    if len(key) < 32:
        raise ValueError("Set SYNAPSE_QA_KEY to at least 32 random bytes in hex")
    revision, tree = checkout(root)
    return dict(project=project, revision=revision, source_digest=tree, key=key)


def _publish(path: Path, data: bytes) -> None:
    """Publish once. Never replace a prior delivery with different bytes."""
    import os
    import tempfile

    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        pending = Path(tmp) / "pending"
        pending.write_bytes(data)
        try:
            os.link(pending, path)
        except FileExistsError:
            if path.is_symlink() or path.read_bytes() != data:
                raise ValueError("Delivery conflict") from None


def _host() -> str:
    import platform
    return {"Linux": "linux", "Windows": "windows", "Darwin": "macos"}[platform.system()]


def start_shadow(args: Any, root: Path, items: list[dict[str, Any]],
                 review: Callable[..., dict[str, Any]]) -> tuple[dict[str, Any], int]:
    import json
    import time
    from datetime import datetime, timezone
    from tools.orchestration.qa_execution import confined
    from tools.orchestration.qa_shards import Work, label, plan_shards
    from tools.orchestration.qa_workers import Coordinator

    if args.heal != "off" or args.heal_authority != "none":
        raise ValueError("Shadow execution cannot heal")
    scope = _shadow_scope(root, args.project)
    run_id = label(args.distributed)
    folder = confined(root, f".synapse/runtime/distributed/{run_id}")
    durations: dict[str, dict[str, int]] = {}
    work = []
    for item in items:
        previous = item["previous_run"]
        if previous and previous not in durations:
            durations[previous] = {r["path"]: r.get("duration_ms", 0) for r in review(root, previous)["results"]}
        duration = durations.get(previous, {}).get(item["path"], 1)
        work.append(Work(item["path"], item["sha256"], duration, item["priority"], _host(), item["engine"]))
    now = time.time()
    end = datetime.fromtimestamp(now + 3600, timezone.utc).isoformat()
    plan = plan_shards(work, run_id=run_id, expires_at=end, budget=args.workers, **scope)
    coordinator = Coordinator(plan, now=now, ttl=3600, **scope)
    for index in range(len(plan.lanes)):
        job = coordinator.pull(f"worker-{index + 1}", profile=(_host(), "pytest", "default"), now=now, **scope)
        if not job:
            raise ValueError("Shadow mode requires pytest files on a matching host")
    folder.mkdir(parents=True)
    _publish(folder / "state.json", json.dumps(coordinator.snapshot()).encode())
    return dict(shadow=True, manifest_id=plan.plan_id, slots=len(plan.lanes), expires_at=end), 0


def resume_shadow(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    import json
    import time
    from dataclasses import asdict
    from tools.orchestration.qa_execution import confined
    from tools.orchestration.qa_merge import delivery, merge
    from tools.orchestration.qa_shards import label
    from tools.orchestration.qa_workers import Coordinator, run_lease

    scope = _shadow_scope(root, args.project)
    run_id = label(args.distributed)
    base = f".synapse/runtime/distributed/{run_id}"
    state = confined(root, base + "/state.json")
    now = time.time()
    coordinator = Coordinator.restore(json.loads(state.read_bytes()), now=now, **scope)
    plan = coordinator.plan
    if plan.run_id != run_id or coordinator.cancelled:
        raise ValueError("Unexpected run")
    if args.action == "worker":
        if not 1 <= args.slot <= len(plan.lanes):
            raise ValueError("Invalid slot")
        name = f"worker-{args.slot}"
        job = coordinator.pull(name, profile=(_host(), "pytest", "default"), now=now, **scope)
        if not job or job != coordinator.active[plan.lanes[args.slot - 1][0]]:
            raise ValueError("No compatible assignment")
        rows = run_lease(root, plan, job, now=now, project=args.project, key=scope["key"], timeout=args.timeout)
        raw = delivery(plan, job, rows, scope["key"])
        coordinator.complete(job, raw, key=scope["key"], now=time.time())
        _publish(confined(root, f"{base}/{name}.json"), raw)
        return dict(shadow=True, worker=name, manifest_id=plan.plan_id, delivered=len(rows)), 0
    paths = [confined(root, f"{base}/{job.worker}.json") for job in coordinator.active.values()]
    bundle = merge(coordinator, (p.read_bytes() for p in paths if p.exists()), now=now, **scope)
    result = dict(asdict(bundle), shadow=True, status=bundle.verdict, revision=plan.revision,
                  source_digest=plan.source_digest)
    return result, exit_for_status(result)


def _load_hex_key(env_name: str, fallback_env: str | None = None) -> bytes:
    import os

    raw = os.environ.get(env_name, "")
    if not raw and fallback_env:
        raw = os.environ.get(fallback_env, "")
    key = bytes.fromhex(raw) if raw else b""
    if len(key) < 32:
        raise ValueError(f"Set {env_name} to at least 32 random bytes in hex")
    return key


def run_sync(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    """Dispatch `qa sync` operations with read-only unbound status."""
    from dataclasses import asdict
    from tools.orchestration import qa_service, qa_sync

    action = getattr(args, "sync_op", "status")
    if action == "status":
        return asdict(qa_sync.replica_status(root)), 0
    if action == "bind":
        if not all((args.project, args.service_dir, args.principal, args.key_id)):
            raise ValueError("bind requires --project, --service-dir, --principal and --key-id")
        return qa_sync.bind_project(
            root,
            args.project,
            Path(args.service_dir),
            args.principal,
            args.key_id,
            max_staleness_s=args.max_staleness,
        ), 0
    if action == "rebuild":
        return qa_sync.rebuild_projection(root), 0
    if action == "knowledge":
        lake = Path(args.lake_db) if getattr(args, "lake_db", None) else None
        return qa_sync.materialize_replica_knowledge(root, lake_path=lake), 0
    binding = qa_sync.load_binding(root)
    if binding is None:
        raise ValueError("Project sync is not bound; run qa sync --action bind first")
    sync_key = _load_hex_key("SYNAPSE_QA_SYNC_KEY", "SYNAPSE_QA_KEY")
    svc_key = _load_hex_key("SYNAPSE_QA_SERVICE_KEY", "SYNAPSE_QA_SYNC_KEY")
    with qa_service.SharedEvidenceService(Path(binding["service_dir"]), service_key=svc_key) as svc:
        if action == "push":
            return qa_sync.flush_outbox(root, svc, key=sync_key), 0
        if action == "pull":
            return qa_sync.pull_updates(root, svc, key=sync_key), 0
        return asdict(qa_sync.sync_replica(root, svc, key=sync_key)), 0


def run_dashboard(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    """Render or inspect a read-only Quality Command Center view."""
    from dataclasses import asdict
    import os
    from tools.dashboard.serve_dashboard import DashboardResult, render_quality_command_center_html
    from tools.orchestration import qa_service, qa_sync, qa_view

    page = int(getattr(args, "page", 1))
    page_size = int(getattr(args, "page_size", 50))
    max_staleness = int(getattr(args, "max_staleness", 300))
    if max_staleness < 1:
        raise ValueError("max_staleness must be >= 1")
    project_arg = getattr(args, "project", None)
    binding = qa_sync.load_binding(root)
    use_service = (
        binding is not None
        and (project_arg is None or project_arg == binding.get("project"))
        and bool(os.environ.get("SYNAPSE_QA_SYNC_KEY") or os.environ.get("SYNAPSE_QA_KEY"))
    )
    target_project = str(binding["project"]) if use_service and binding is not None else (project_arg or "local")
    query = qa_view.QualityQuery(
        project=target_project,
        build=getattr(args, "build", None),
        branch=getattr(args, "branch", None),
        engine=getattr(args, "engine", None),
        status=getattr(args, "status", None),
        page=page,
        page_size=page_size,
    )
    if use_service and binding is not None:
        sync_key = _load_hex_key("SYNAPSE_QA_SYNC_KEY", "SYNAPSE_QA_KEY")
        svc_key = _load_hex_key("SYNAPSE_QA_SERVICE_KEY", "SYNAPSE_QA_SYNC_KEY")
        with qa_service.SharedEvidenceService(Path(binding["service_dir"]), service_key=svc_key) as svc:
            view = qa_view.build_service_quality_view(
                svc, project=target_project, principal=str(binding["principal"]),
                key_id=str(binding["key_id"]), key=sync_key, query=query, max_staleness_s=max_staleness,
            )
        mode = "service"
    else:
        view = qa_view.build_local_quality_view(root, project=project_arg, query=query, max_staleness_s=max_staleness)
        mode = "local"
    export_arg = getattr(args, "export", None)
    html_path = ""
    if export_arg:
        target = Path(export_arg).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(render_quality_command_center_html(view), encoding="utf-8")
        html_path = str(target)
    receipt = DashboardResult(
        watermark=view.watermark, authorized=True, case_count=view.total_cases,
        project=view.project, stale=view.stale, incomplete=view.incomplete, mode=mode, html_path=html_path,
    )
    return {**asdict(receipt), "view": asdict(view)}, 0
