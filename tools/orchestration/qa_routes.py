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
    read_only = {"plan", "review", "history", "dashboard", "harness", "guide"}
    return {
        name: {"registered": True, "read_only": name in read_only, "opt_in_heal": name == "run"}
        for name in registered_routes()
    }


def _render_extended_qa_output(data: dict[str, Any]) -> str | None:
    if "network_v1" in data:
        return _render_network(data["network_v1"])
    if "guide_v1" in data:
        return _render_guide(data["guide_v1"])
    if "retests" in data and "links" in data:
        return (
            f"QA defects  project={data.get('project', 'all')}  links={data['links']}  "
            f"retests={data['retests']}  paused={data['paused']}"
        )
    if "incidents" in data and "merged_cases" in data:
        return (
            f"QA incident  project={data.get('project', 'all')}  incidents={data['incidents']}  "
            f"drafts={data.get('drafts', 0)}  merged={data['merged_cases']}  intake={data.get('intake_enabled', True)}"
        )
    if "cycles" in data and "by_state" in data:
        return f"QA cycle  project={data.get('project', 'all')}  cycles={data['cycles']}"
    if "decisions" in data and "allow_count" in data:
        return (
            f"QA gate  project={data.get('project', 'all')}  decisions={data['decisions']}  "
            f"allow={data['allow_count']}  hold={data['hold_count']}  deny={data['deny_count']}"
        )
    if "decision_id" in data and "outcome" in data and "reasons" in data:
        return f"QA gate  {data['outcome']}  {data['decision_id']}  reasons={','.join(data['reasons'])}"
    if "pilot_report" in data:
        pr = data["pilot_report"]
        return (
            f"QA harness pilot  verdict={pr['verdict']}  tasks={pr['tasks_evaluated']}  "
            f"lift_above_noise={pr['lift_above_noise']}  fake_pass={pr['fake_pass_regressions']}"
        )
    if "federation" in data:
        fb = data["federation"]
        return (
            f"QA harness federate  lessons={fb['lesson_count']}  "
            f"executables_rejected={fb['executables_rejected']}  status={fb['quarantined_status']}"
        )
    if "promotion_check" in data:
        pc = data["promotion_check"]
        return (
            f"QA harness promote  valid={data['valid']}  draft_only={pc['draft_only']}  "
            f"reasons={','.join(pc['reasons']) or 'ok'}"
        )
    if "harness_report" in data:
        rep = data["harness_report"]
        return (
            f"QA harness report  runs={rep['runs_evaluated']}  fell_back={rep['fell_back_count']}  "
            f"keep_base={rep['keep_base_count']}  unscored_none={rep['unscored_none_count']}  "
            f"k1_noise_floor_pt={rep['k1_noise_floor_pt']}  warnings={len(rep['mixed_unit_warnings'])}"
        )
    if "library_action" in data:
        act = data["library_action"]
        if act == "replay":
            rb = data["replay_bound"]
            return (
                f"QA harness library replay  prefix={rb['prefix_size']}  admitted={rb['admitted_count']}  "
                f"confounded={rb['confounded_count']}  leaked_future={rb['leaked_future']}  "
                f"deterministic={rb['deterministic']}"
            )
        lib = data["library"]
        return (
            f"QA harness library {act}  mode={lib['loop_mode']}  entries={lib['entry_count']}  "
            f"removed={lib.get('removed', 0)}  index_exists={lib['index_exists']}"
        )
    if "evolution_run" in data:
        ev, bl, sv = data["evolution_run"], data["budget_ledger"], data["selection_verdict"]
        return (
            f"QA harness evolve  dry_run={data['dry_run']}  mode={ev['mode']}  k={ev['k']}  "
            f"R={bl['rollouts']}  P={bl['sessions']}  chosen={sv['chosen_label']}"
        )
    if "harness_surface" in data:
        hs, lk = data["harness_surface"], data["leak_verdict"]
        return (
            f"QA harness {data['op']}  valid={data['valid']}  files={hs['files']}  "
            f"always_on_chars={hs['always_on_chars']}  leak_clean={lk['clean']}  "
            f"run_id={data['run_identity']['run_id'][:12]}"
        )
    if "case_count" in data and "watermark" in data:
        return (
            f"QA dashboard  project={data.get('project', 'local')}  cases={data['case_count']}  "
            f"watermark={data['watermark']}  stale={data['stale']}"
        )
    return None


def render_qa_output(data: dict[str, Any]) -> str:
    """Render concise human-readable text output for qa CLI results."""
    import json

    extended = _render_extended_qa_output(data)
    if extended is not None:
        return extended
    if data.get("shadow"):
        return json.dumps(data, indent=2, ensure_ascii=False)
    if "plan" in data:
        return "\n".join(
            f"{row['priority']:>3}  {row['path']}  ({', '.join(row['reasons']) or 'baseline'})"
            for row in data["plan"]
        )
    if "runs" in data and "cases" in data:
        lines = [f"QA history  runs={len(data['runs'])}  cases={len(data['cases'])}"]
        for c in data["cases"]:
            lines.append(
                f"  {c['case_id']}  {c['state']}  n={c['support']}  fail={c['failures']}  "
                f"flips={c['flips']}  ci=[{c['wilson_low']},{c['wilson_high']}]"
            )
        return "\n".join(lines)
    if "model_card" in data:
        card = data["model_card"]
        return (
            f"QA learn  model={card['model_id']}  mode={data['mode']}  "
            f"eligible={card['eligible']}  lift={card['lift']}  brier={card['brier']}"
        )
    if "rolled_back" in data:
        return f"QA learn rollback  mode={data['mode']}  active={data.get('active_model_id')}"
    if "cursor" in data and "pending" in data:
        return (
            f"QA sync  project={data.get('project') or 'unbound'}  cursor={data['cursor']}  "
            f"watermark={data.get('watermark', 0)}  pending={data['pending']}  conflicts={data['conflicts']}"
        )
    if "lessons" in data and "withdrawn" in data:
        return (
            f"QA knowledge  scope={data['scope']}  version={data['version']}  "
            f"lessons={data['lessons']}  withdrawn={data['withdrawn']}"
        )
    lines = [f"QA {data['status']}  {data['run_id']}", "  ".join(f"{k}={v}" for k, v in data["counts"].items())]
    for row in data["results"]:
        detail = data["feedback"].get(row["path"], row.get("reason", ""))
        lines.append(f"{row['status']:>7}  {row['path']}  {row['trend']}  {detail}".rstrip())
        if row["next_action"] != "none":
            lines.append(f"         Next: {row['next_action'].replace('_', ' ')}")
        lines.extend(f"         {case['status']}  {case['name']}" for case in row["cases"] if case["status"] != "passed")
    return "\n".join(lines)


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


_SHADOW_MANIFEST_TTL_S = 3600
_SHADOW_LEASE_TTL_S = 300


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
    raw_ttl = getattr(args, "lease_ttl", None)
    if raw_ttl is None:
        lease_ttl = _SHADOW_LEASE_TTL_S
    elif type(raw_ttl) is not int or not 1 <= raw_ttl < _SHADOW_MANIFEST_TTL_S:
        raise ValueError(f"lease_ttl must be an integer in [1, {_SHADOW_MANIFEST_TTL_S})")
    else:
        lease_ttl = raw_ttl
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
    end = datetime.fromtimestamp(now + _SHADOW_MANIFEST_TTL_S, timezone.utc).isoformat()
    plan = plan_shards(work, run_id=run_id, expires_at=end, budget=args.workers, **scope)
    coordinator = Coordinator(plan, now=now, ttl=lease_ttl, **scope)
    for index in range(len(plan.lanes)):
        job = coordinator.pull(f"worker-{index + 1}", profile=(_host(), "pytest", "default"), now=now, **scope)
        if not job:
            raise ValueError("Shadow mode requires pytest files on a matching host")
    folder.mkdir(parents=True)
    _publish(folder / "state.json", json.dumps(coordinator.snapshot()).encode())
    return dict(shadow=True, manifest_id=plan.plan_id, slots=len(plan.lanes),
                lease_ttl=lease_ttl, expires_at=end), 0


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


def _optional_module(dotted: str, feature: str) -> Any:
    """Import an optional/specialist module lazily so core.zip stays lean."""
    import importlib

    try:
        return importlib.import_module(dotted)
    except ModuleNotFoundError as exc:
        if exc.name != dotted and not (exc.name and dotted.startswith(exc.name + ".")):
            raise
        raise ValueError(f"{feature} requires optional.zip over core.zip or the full Synapse Hub installation") from exc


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
    qa_service = _optional_module("tools.orchestration.qa_service", "qa sync")
    qa_sync = _optional_module("tools.orchestration.qa_sync", "qa sync")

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
            enqueued = qa_sync.enqueue_local_evidence(root)
            return {**qa_sync.flush_outbox(root, svc, key=sync_key), "enqueued_local": enqueued}, 0
        if action == "pull":
            return qa_sync.pull_updates(root, svc, key=sync_key), 0
        enqueued = qa_sync.enqueue_local_evidence(root)
        return {**asdict(qa_sync.sync_replica(root, svc, key=sync_key)), "enqueued_local": enqueued}, 0


def run_dashboard(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    """Render or inspect a read-only Quality Command Center view."""
    from dataclasses import asdict
    import os
    from tools.dashboard.serve_dashboard import DashboardResult, render_quality_command_center_html
    qa_service = _optional_module("tools.orchestration.qa_service", "qa dashboard")
    qa_sync = _optional_module("tools.orchestration.qa_sync", "qa dashboard")
    qa_view = _optional_module("tools.orchestration.qa_view", "qa dashboard")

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


def _read_cli_json_payload(env_name: str, *, required: bool) -> dict[str, Any] | None:
    import json
    import os
    import sys

    raw_text = os.environ.get(env_name, "").strip()
    if not raw_text and not sys.stdin.isatty():
        raw_text = sys.stdin.read().strip()
    if not raw_text:
        if required:
            raise ValueError(f"Set {env_name} or provide JSON payload on stdin")
        return None
    parsed = json.loads(raw_text)
    if not isinstance(parsed, dict):
        raise ValueError(f"{env_name} JSON payload must be an object")
    return parsed


def _load_webhook_secret(env_name: str) -> bytes:
    import os

    raw = os.environ.get(env_name, "").strip()
    if not raw:
        raise PermissionError(f"Set {env_name} (at least 16 bytes) for authenticated webhook processing")
    if len(raw) >= 32 and len(raw) % 2 == 0 and all(ch in "0123456789abcdefABCDEF" for ch in raw):
        return bytes.fromhex(raw)
    secret = raw.encode("utf-8")
    if len(secret) < 16:
        raise PermissionError(f"{env_name} must be at least 16 bytes")
    return secret


def run_defects(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    """Inspect, pause, resume, reconcile, sync, hook or retest Jira defect lifecycle state."""
    from dataclasses import asdict
    from tools.contrib.jira_sync import JiraClient, JiraConfig
    qa_issues = _optional_module("tools.orchestration.qa_issues", "qa defects")
    qa_lifecycle = _optional_module("tools.orchestration.qa_lifecycle", "qa defects")

    poll_limit = int(getattr(args, "poll_limit", 50))
    if poll_limit < 1:
        raise ValueError("poll_limit must be >= 1")
    action = str(getattr(args, "defects_op", "status"))
    project = getattr(args, "project", None)
    store = qa_issues.DefectIssueStore(root)

    if action == "status":
        return qa_lifecycle.defects_status(root, project=project), 0
    if action in ("pause", "resume"):
        return store.pause_outbox(action == "pause"), 0
    if action == "reconcile":
        fp = getattr(args, "fingerprint", None)
        key = getattr(args, "issue_key", None)
        if not fp or not key:
            raise ValueError("reconcile requires --fingerprint and --issue-key")
        link = store.reconcile_manual(str(fp), str(key), project=str(project or ""))
        return asdict(link), 0

    if not project:
        raise ValueError(f"defects --action {action} requires --project")
    jira_project = str(getattr(args, "jira_project", None) or project.upper())
    cfg = JiraConfig(project_key=jira_project)
    adapter = qa_issues.JiraDefectAdapter(JiraClient(cfg))
    policy = qa_lifecycle.LifecyclePolicy(project=str(project), jira_project_key=jira_project, poll_limit=poll_limit)
    if action == "sync":
        try:
            return qa_lifecycle.sync_defects(root, adapter, policy, events=None, poll_limit=poll_limit), 0
        except RuntimeError as exc:
            return {"error": str(exc)}, 2
    if action == "hook":
        secret = _load_webhook_secret("SYNAPSE_JIRA_WEBHOOK_SECRET")
        payload = _read_cli_json_payload("SYNAPSE_DEFECT_HOOK_PAYLOAD", required=True)
        assert payload is not None
        event = qa_lifecycle.parse_hook_event(payload, str(project))
        return qa_lifecycle.process_lifecycle_event(root, adapter, policy, event, webhook_secret=secret), 0
    if action == "retest":
        payload = _read_cli_json_payload("SYNAPSE_DEFECT_RETEST_PAYLOAD", required=False)
        issue_key = str(getattr(args, "issue_key", None) or (payload or {}).get("issue_key") or "").strip()
        if not issue_key:
            raise ValueError("retest requires --issue-key")
        fp = str(getattr(args, "fingerprint", None) or "")
        try:
            receipt = qa_lifecycle.run_cli_retest(root, adapter, policy, issue_key=issue_key, fingerprint=fp, raw_payload=payload)
            return asdict(receipt), 0
        except RuntimeError as exc:
            return {"error": str(exc)}, 2
    raise ValueError(f"Unsupported defects action: {action}")


def _load_oracle_catalog(args: Any, root: Path) -> dict[str, str] | None:
    import json

    cat_arg = getattr(args, "oracle_catalog", None)
    if cat_arg:
        cat_path = Path(str(cat_arg))
    else:
        default_path = root / ".synapse/runtime/qa/incidents/oracle_catalog.json"
        if not default_path.is_file():
            return None
        cat_path = default_path
    loaded = json.loads(cat_path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in loaded.items()):
        raise ValueError("oracle_catalog JSON must map contract ID strings to oracle strings")
    return dict(loaded)


def _run_incident_propose(args: Any, root: Path, store: Any, qa_proposal: Any) -> tuple[dict[str, Any], int]:
    from dataclasses import asdict
    import json
    import os
    qa_regression = _optional_module("tools.orchestration.qa_regression", "qa incident")

    inc_id = str(getattr(args, "incident_id", "") or "").strip()
    red_sha = str(getattr(args, "red_sha", "") or "").strip()
    green_sha = str(getattr(args, "green_sha", "") or "").strip()
    if not all((inc_id, red_sha, green_sha)):
        raise ValueError("propose requires --incident-id, --red-sha, and --green-sha")
    incident = store.get_incident(inc_id)
    if incident is None:
        raise KeyError(f"Unknown incident: {inc_id}")
    project = getattr(args, "project", None)
    if project and incident.project != str(project):
        raise ValueError(f"Incident '{inc_id}' belongs to '{incident.project}', not '{project}'")
    red_raw = getattr(args, "red_dir", None) or os.environ.get("SYNAPSE_RED_SNAPSHOT_DIR", "")
    green_raw = getattr(args, "green_dir", None) or os.environ.get("SYNAPSE_GREEN_SNAPSHOT_DIR", "")
    red_dir = Path(str(red_raw)) if red_raw else None
    green_dir = Path(str(green_raw)) if green_raw else None
    if red_dir is None or green_dir is None or not red_dir.is_dir() or not green_dir.is_dir():
        raise ValueError("propose requires existing --red-dir and --green-dir snapshot directories")
    mut_raw = os.environ.get("SYNAPSE_MUTATION_SNAPSHOT_DIR", "")
    mut_dir = Path(mut_raw) if mut_raw and Path(mut_raw).is_dir() else red_dir
    oracle_raw = str(getattr(args, "oracle", None) or "").strip()
    if oracle_raw.startswith("{"):
        parsed_o = json.loads(oracle_raw)
        if not isinstance(parsed_o, dict):
            raise ValueError("--oracle JSON must be an object")
        oracle = qa_regression.OracleContract(
            expected_behavior=str(parsed_o.get("expected_behavior") or incident.expected_behavior),
            expected_status=int(parsed_o["expected_status"]) if parsed_o.get("expected_status") is not None else None,
            expected_field=str(parsed_o.get("expected_field") or ""),
            expected_value=str(parsed_o.get("expected_value") or ""),
            page_method=str(parsed_o.get("page_method") or ""),
            fixture_budget_rows=int(parsed_o.get("fixture_budget_rows", 3)),
        )
    else:
        oracle = qa_regression.OracleContract(expected_behavior=oracle_raw or incident.expected_behavior)

    def _runner(phase: str, code: str, case_id: str, work_dir: Path) -> Any:
        snap = green_dir if phase == "green" else (mut_dir if phase == "mutation" else red_dir)
        return qa_regression.run_pytest_snapshot_phase(phase, snap, code, case_id, work_dir)

    proof = qa_regression.validate_regression_candidate(incident, oracle, red_sha=red_sha, green_sha=green_sha, runner=_runner)
    link = qa_proposal.propose_regression(root, incident=incident, proof=proof, policy="local")
    return {"proof": asdict(proof), "link": asdict(link), "verified": proof.verified}, (0 if proof.verified else 2)


def run_incident(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    """Manage sanitized production incident intake, regression drafts, merges and kill switches."""
    from dataclasses import asdict
    import json
    qa_incidents = _optional_module("tools.orchestration.qa_incidents", "qa incident")
    qa_proposal = _optional_module("tools.orchestration.qa_proposal", "qa incident")

    action = str(getattr(args, "incident_op", "status"))
    project = getattr(args, "project", None)
    store = qa_incidents.IncidentStore(root)

    if action == "status":
        return qa_proposal.incident_coverage_status(root, project=project), 0
    if action in ("disable", "enable"):
        return store.set_intake_enabled(action == "enable"), 0
    if action in ("quarantine", "revoke"):
        inc_id = getattr(args, "incident_id", None)
        if action == "revoke" and (not inc_id or not str(inc_id).strip()):
            raise ValueError("revoke requires --incident-id")
        return qa_proposal.quarantine_regression_proposals(
            root, incident_id=str(inc_id) if inc_id else None, revoke_derived=(action == "revoke"),
        ), 0
    if action == "ingest":
        input_arg = getattr(args, "input", None)
        if not input_arg or not project:
            raise ValueError("ingest requires --project and --input")
        raw = json.loads(Path(str(input_arg)).read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("Incident input JSON must be an object")
        qa_issues = _optional_module("tools.orchestration.qa_issues", "qa incident")
        issue_links = qa_issues.DefectIssueStore(root).list_links(project=str(project))
        oracle_catalog = _load_oracle_catalog(args, root)
        res = store.ingest(
            raw, qa_incidents.SanitizerPolicy(project=str(project)),
            issue_links=issue_links, oracle_catalog=oracle_catalog,
        )
        payload = {
            "accepted": res.accepted,
            "reason": res.reason,
            "needs_oracle": res.needs_oracle,
            "rejected_fields": list(res.rejected_fields),
            "incident": asdict(res.incident) if res.incident is not None else None,
        }
        return payload, (0 if res.accepted else 2)
    if action == "merge":
        inc_id = str(getattr(args, "incident_id", "") or "")
        merged_case = str(getattr(args, "merged_case", "") or "")
        reviewer = str(getattr(args, "reviewer", "") or "")
        merge_sha = str(getattr(args, "merge_sha", "") or "")
        if not all((inc_id, merged_case, reviewer, merge_sha)):
            raise ValueError("merge requires --incident-id, --merged-case, --reviewer and --merge-sha")
        link = qa_proposal.record_reviewed_merge(
            root, incident_id=inc_id, merged_case=merged_case, reviewer=reviewer, merge_sha=merge_sha,
        )
        return asdict(link), 0
    if action == "propose":
        return _run_incident_propose(args, root, store, qa_proposal)
    raise ValueError(f"Unsupported incident action: {action}")


def _bind_gate_cli_flags(args: Any, ev_raw: dict[str, Any]) -> None:
    bindings = (
        ("project", "--project", "project"),
        ("build_sha", "--build-sha", "build_sha"),
        ("artifact_digest", "--artifact-digest", "artifact_digest"),
        ("source_ref", "--source-ref", "source_ref"),
        ("target", "--target", "target"),
        ("attempt", "--attempt", "attempt"),
    )
    for attr, flag, key in bindings:
        cli_val = getattr(args, attr, None)
        if cli_val is None or not str(cli_val).strip():
            continue
        norm = str(cli_val).strip()
        existing = ev_raw.get(key)
        if existing is not None and str(existing).strip() and str(existing).strip() != norm:
            raise ValueError(f"CLI {flag} conflicts with evidence {key}")
        ev_raw[key] = norm


def run_cycle(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    """Inspect, start or resume a persisted closed-loop QA orchestration cycle."""
    from dataclasses import asdict
    import os
    qa_cycle = _optional_module("tools.orchestration.qa_cycle", "qa cycle")

    action = str(getattr(args, "cycle_op", "status"))
    project = getattr(args, "project", None)
    cycle_id = getattr(args, "cycle_id", None)
    if action == "status":
        return qa_cycle.cycle_status(root, cycle_id=cycle_id, project=project), 0
    pol_path = os.environ.get("SYNAPSE_QA_POLICY_PATH", "").strip() or None
    ev_path = os.environ.get("SYNAPSE_QA_EVIDENCE_PATH", "").strip() or None
    shadow = bool(getattr(args, "shadow", False))
    max_attempts = int(getattr(args, "max_attempts", 2))
    if action == "start":
        build_sha = str(getattr(args, "build_sha", "") or "").strip()
        target = str(getattr(args, "target", "") or "").strip()
        if not all((project, cycle_id, build_sha, target)):
            raise ValueError("start requires --project, --cycle-id, --build-sha, and --target")
        policy, provider = qa_cycle.build_cli_cycle_context(
            root, project=str(project), target=target, policy_path=pol_path, evidence_path=ev_path,
        )
        budget = qa_cycle.CycleBudget(max_attempts=max_attempts)
        cyc = qa_cycle.run_cycle(
            root, cycle_id=str(cycle_id), project=str(project), build_sha=build_sha,
            target=target, policy=policy, evidence_provider=provider, budget=budget, shadow=shadow,
        )
    elif action == "resume":
        if not cycle_id:
            raise ValueError("resume requires --cycle-id")
        existing = qa_cycle._load_cycle(root, str(cycle_id))
        eff_proj = str(project or existing.project)
        eff_tgt = str(getattr(args, "target", None) or existing.target)
        policy, provider = qa_cycle.build_cli_cycle_context(
            root, project=eff_proj, target=eff_tgt, policy_path=pol_path, evidence_path=ev_path,
        )
        cyc = qa_cycle.resume_cycle(root, cycle_id=str(cycle_id), policy=policy, evidence_provider=provider, shadow=shadow)
    else:
        raise ValueError(f"Unsupported cycle action: {action}")
    code = 0 if (cyc.decision == "ALLOW" or shadow) else (1 if cyc.decision == "DENY" else 2)
    return asdict(cyc), code


def run_gate(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    """Inspect, evaluate or verify release-policy decisions deterministically."""
    from dataclasses import asdict
    import json
    qa_policy = _optional_module("tools.orchestration.qa_policy", "qa gate")

    action = str(getattr(args, "gate_op", "status"))
    project = getattr(args, "project", None)
    if action == "status":
        return qa_policy.gate_status(root, project=project), 0
    if action == "evaluate":
        pol_path = getattr(args, "policy", None)
        ev_path = getattr(args, "evidence", None)
        if not pol_path or not ev_path:
            raise ValueError("evaluate requires --policy and --evidence")
        pol_raw = json.loads(Path(str(pol_path)).read_text(encoding="utf-8"))
        ev_raw = json.loads(Path(str(ev_path)).read_text(encoding="utf-8"))
        if not isinstance(pol_raw, dict) or not isinstance(ev_raw, dict):
            raise ValueError("policy and evidence JSON files must be objects")
        _bind_gate_cli_flags(args, ev_raw)
        pol = qa_policy.policy_from_dict(pol_raw)
        ev = qa_policy.evidence_from_dict(ev_raw)
        dec = qa_policy.evaluate_release_policy(pol, ev, shadow=bool(getattr(args, "shadow", False)))
        qa_policy.persist_decision(root, dec)
        code = 0 if (dec.outcome == "ALLOW" or dec.shadow) else (1 if dec.outcome == "DENY" else 2)
        return asdict(dec), code
    if action == "verify-decision":
        dec_id = str(getattr(args, "decision_id", "") or "")
        if not dec_id:
            raise ValueError("verify-decision requires --decision-id")
        loaded = qa_policy.load_decision(root, dec_id)
        if loaded is None:
            raise ValueError(f"Unknown decision: {dec_id}")
        exp_sha = str(getattr(args, "build_sha", None) or loaded.build_sha)
        exp_dig = str(getattr(args, "artifact_digest", None) or loaded.artifact_digest)
        exp_tgt = str(getattr(args, "target", None) or loaded.target)
        dest = str(getattr(args, "destination", None) or exp_tgt)
        rec = qa_policy.verify_decision_for_destination(
            loaded, expected_build_sha=exp_sha, expected_artifact_digest=exp_dig,
            expected_target=exp_tgt, expected_policy_hash=loaded.policy_hash, destination=dest,
        )
        return asdict(rec), (0 if rec.allowed else 2)
    raise ValueError(f"Unsupported gate action: {action}")


def run_harness(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    """Delegate optional qa harness operations to qa_optional_routes."""
    mod = _optional_module("tools.orchestration.qa_optional_routes", "qa harness")
    return mod.run_harness(args, root)


def _render_guide(guide: dict[str, Any]) -> str:
    if "lines" in guide:
        return "\n".join(guide["lines"])
    if "windows_utc" in guide:
        lines = [
            f"QA weekly  env={guide['env']}  windows={guide['windows_utc'][0]} vs {guide['windows_utc'][1]}",
            f"Support    prev={guide['support'][0]}  curr={guide['support'][1]}  incomplete={guide['incomplete']}  truncated={guide['truncated']}",
        ]
        lines.extend(f"Proposal   {p}" for p in guide.get("proposals") or ())
        return "\n".join(lines)
    if guide.get("state") == "needs_input":
        return "\n".join(guide.get("questions") or ())
    parts = list(guide.get("rationale") or ())
    if guide.get("graph"):
        parts.append(guide["graph"])
    parts.append(f"Next: {guide.get('next_action', '')}")
    return "\n".join(parts)


def _validate_guide_args(args: Any) -> str:
    goals = list(getattr(args, "goal", None) or [])
    run_id = getattr(args, "run_id", None)
    weekly = bool(getattr(args, "weekly", False))
    env = getattr(args, "env", None)
    active = sum((bool(goals), run_id is not None, weekly))
    if active > 1:
        raise ValueError("Choose at most one guide mode: --goal, --run-id, or --weekly")
    intake_opts = (
        getattr(args, "role", None) is not None
        or getattr(args, "scope", None) is not None
        or getattr(args, "desired_result", None) is not None
        or bool(getattr(args, "monthly_runs", None))
        or bool(getattr(args, "minutes", None))
    )
    if (run_id is not None or weekly) and intake_opts:
        raise ValueError("Intake flags (--role, --scope, --desired-result, --monthly-runs, --minutes) cannot be combined with --run-id or --weekly")
    if weekly:
        if not env:
            raise ValueError("--weekly requires --env")
        return "weekly"
    if env is not None:
        raise ValueError("--env is valid only with --weekly")
    if run_id is not None:
        return "run_id"
    runs = list(getattr(args, "monthly_runs", None) or [])
    mins = list(getattr(args, "minutes", None) or [])
    if bool(runs) != bool(mins) or len(runs) != len(mins):
        raise ValueError("--monthly-runs and --minutes must be provided in matching pairs")
    if runs and (not goals or len(runs) > len(goals)):
        raise ValueError("--monthly-runs/--minutes pairs must correspond to --goal entries")
    return "intake"


def _render_network(net: dict[str, Any]) -> str:
    mod = _optional_module("tools.orchestration.qa_optional_routes", "qa network")
    return mod._render_network(net)


def run_network(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    """Delegate optional qa network operations to qa_optional_routes."""
    mod = _optional_module("tools.orchestration.qa_optional_routes", "qa network")
    return mod.run_network(args, root)


def run_guide(
    args: Any,
    root: Path,
    *,
    review_fn: Callable[[Path, str], dict[str, Any]],
) -> tuple[dict[str, Any], int]:
    """Read-only Guided QA dispatcher returning a tagged guide_v1 envelope."""
    from dataclasses import asdict
    import time

    mode = _validate_guide_args(args)
    locale = str(getattr(args, "locale", "en") or "en")
    if mode == "run_id":
        from tools.orchestration import qa_brief

        brief = qa_brief.summarize_run(root, str(args.run_id), locale=locale, review_fn=review_fn)
        return {"guide_v1": asdict(brief)}, {"passed": 0, "failed": 1, "blocked": 2}[brief.verdict]
    if mode == "weekly":
        from tools.orchestration import qa_brief

        weekly_brief = qa_brief.compare_weeks(root, str(args.env), time.time_ns(), review_fn=review_fn, locale=locale)
        return {"guide_v1": asdict(weekly_brief)}, 0
    from tools.core import qa_guide

    raw_goals = list(getattr(args, "goal", None) or [])
    runs = list(getattr(args, "monthly_runs", None) or [])
    mins = list(getattr(args, "minutes", None) or [])
    goals = tuple(
        qa_guide.Goal(
            task=text,
            monthly_runs=runs[i] if i < len(runs) else None,
            minutes=mins[i] if i < len(mins) else None,
        )
        for i, text in enumerate(raw_goals)
    )
    req = qa_guide.GuideRequest(
        goals=goals,
        role=getattr(args, "role", None),
        locale=locale,  # type: ignore[arg-type]
        scope=getattr(args, "scope", None),
        desired_result=getattr(args, "desired_result", None),
    )
    res = qa_guide.preview(req)
    return {"guide_v1": asdict(res)}, 0


def register_platform_routes(
    *,
    plan_fn: Callable[..., list[dict[str, Any]]],
    execute_fn: Callable[..., dict[str, Any]],
    review_fn: Callable[..., dict[str, Any]],
    feedback_fn: Callable[..., dict[str, Any]],
    history_fn: Callable[..., dict[str, Any]],
    learn_fn: Callable[..., dict[str, Any]],
    min_samples: int,
    min_positives: int,
) -> None:
    """Register all default qa CLI subcommand routes."""
    def _route_plan(args: Any, root: Path) -> tuple[dict[str, Any], int]:
        return {"plan": plan_fn(root, args.paths, args.changed, env=getattr(args, "env", None))}, 0

    def _route_run(args: Any, root: Path) -> tuple[dict[str, Any], int]:
        env = getattr(args, "env", None)
        heal = getattr(args, "heal", "off")
        authority = getattr(args, "heal_authority", "none")
        if getattr(args, "distributed", None) is not None:
            if args.merge:
                if heal != "off" or authority != "none" or args.workers is not None or args.changed:
                    raise ValueError("Merge accepts no scheduling or healing options")
                return resume_shadow(args, root)
            if args.workers is None:
                args.workers = 2
            return start_shadow(args, root, plan_fn(root, args.paths, args.changed, env=env), review_fn)
        if any(getattr(args, k, None) is not None for k in ("project", "workers")) or getattr(args, "merge", False):
            raise ValueError("Shadow options require --distributed")
        evaluator = None
        if heal != "off":
            from tools import orchestration
            try:
                evaluator = orchestration.qa_proposal.evaluate_run_healing
            except ModuleNotFoundError as exc:
                if exc.name != "tools.orchestration.qa_proposal":
                    raise
                raise ValueError("--heal requires optional.zip over core.zip or the full Synapse Hub installation") from exc
        data = execute_fn(root, plan_fn(root, args.paths, args.changed, env=env), args.timeout, env=env)
        if evaluator is not None:
            data = {**data, "healing": evaluator(root, data, policy=heal, authority_mode=authority)}
        return data, exit_for_status(data)

    def _route_review(args: Any, root: Path) -> tuple[dict[str, Any], int]:
        data = review_fn(root, args.run_id)
        return data, exit_for_status(data)

    def _route_feedback(args: Any, root: Path) -> tuple[dict[str, Any], int]:
        return feedback_fn(root, args.run_id, getattr(args, "test", None), args.label, case_id=getattr(args, "case", None), cluster_id=getattr(args, "cluster", None), reviewer=getattr(args, "reviewer", "local"), supersedes=getattr(args, "supersedes", None)), 0

    def _route_history(args: Any, root: Path) -> tuple[dict[str, Any], int]:
        return history_fn(root, getattr(args, "paths", None), case_id=getattr(args, "case", None), env=getattr(args, "env", None), limit=getattr(args, "limit", 30), rebuild=bool(getattr(args, "rebuild", False))), 0

    def _route_learn(args: Any, root: Path) -> tuple[dict[str, Any], int]:
        return learn_fn(root, env=getattr(args, "env", None), mode=getattr(args, "mode", "shadow"), min_samples=getattr(args, "min_samples", min_samples), min_positives=getattr(args, "min_positives", min_positives), promote=bool(getattr(args, "promote", False)), rollback=bool(getattr(args, "rollback", False))), 0

    def _route_guide(args: Any, root: Path) -> tuple[dict[str, Any], int]:
        return run_guide(args, root, review_fn=review_fn)

    for name, fn in (
        ("plan", _route_plan), ("run", _route_run), ("worker", resume_shadow),
        ("review", _route_review), ("feedback", _route_feedback), ("history", _route_history),
        ("learn", _route_learn), ("sync", run_sync), ("dashboard", run_dashboard),
        ("defects", run_defects), ("incident", run_incident),
        ("cycle", run_cycle), ("gate", run_gate),
        ("harness", run_harness), ("guide", _route_guide), ("network", run_network),
    ):
        register_route(name, fn)
