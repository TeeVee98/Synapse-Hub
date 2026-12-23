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


def render_qa_output(data: dict[str, Any]) -> str:
    """Render concise human-readable text output for qa CLI results."""
    import json

    if "network_v1" in data:
        return _render_network(data["network_v1"])
    if "guide_v1" in data:
        return _render_guide(data["guide_v1"])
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
        ev = data["evolution_run"]
        bl = data["budget_ledger"]
        sv = data["selection_verdict"]
        return (
            f"QA harness evolve  dry_run={data['dry_run']}  mode={ev['mode']}  k={ev['k']}  "
            f"R={bl['rollouts']}  P={bl['sessions']}  chosen={sv['chosen_label']}"
        )
    if "harness_surface" in data:
        hs = data["harness_surface"]
        lk = data["leak_verdict"]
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
            return qa_sync.flush_outbox(root, svc, key=sync_key), 0
        if action == "pull":
            return qa_sync.pull_updates(root, svc, key=sync_key), 0
        return asdict(qa_sync.sync_replica(root, svc, key=sync_key)), 0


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


def run_defects(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    """Inspect, pause, resume, reconcile or sync Jira defect lifecycle state."""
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
        return qa_lifecycle.sync_defects(root, adapter, policy, events=[], poll_limit=poll_limit), 0
    raise ValueError(f"Action '{action}' requires programmatic or authenticated webhook payload")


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
        res = store.ingest(raw, qa_incidents.SanitizerPolicy(project=str(project)))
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
        raise ValueError("propose requires verified snapshot runner invocation via qa_regression")
    raise ValueError(f"Unsupported incident action: {action}")


def run_cycle(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    """Inspect, start or resume a persisted closed-loop QA orchestration cycle."""
    qa_cycle = _optional_module("tools.orchestration.qa_cycle", "qa cycle")

    action = str(getattr(args, "cycle_op", "status"))
    project = getattr(args, "project", None)
    cycle_id = getattr(args, "cycle_id", None)
    if action == "status":
        return qa_cycle.cycle_status(root, cycle_id=cycle_id, project=project), 0
    raise ValueError(f"Action '{action}' requires programmatic evidence_provider via qa_cycle")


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


def _collect_harness_tree(surface_dir: Path, *, max_files: int = 200, max_bytes: int = 1024 * 1024) -> dict[str, str]:
    import os

    skip = {".git", ".synapse", "node_modules", "__pycache__", ".venv", "venv"}
    tree: dict[str, str] = {}
    total_bytes = 0
    for base, dirs, files in os.walk(surface_dir):
        dirs[:] = sorted(d for d in dirs if d not in skip and not d.startswith("."))
        for fname in sorted(files):
            if len(tree) >= max_files:
                raise ValueError(f"Harness surface exceeds file limit ({max_files})")
            full = Path(base) / fname
            if full.is_symlink() or not full.is_file():
                continue
            raw = full.read_bytes()
            total_bytes += len(raw)
            if total_bytes > max_bytes:
                raise ValueError(f"Harness surface exceeds byte limit ({max_bytes})")
            rel = full.relative_to(surface_dir).as_posix()
            tree[rel] = raw.decode("utf-8", errors="replace")
    return tree


def _run_harness_evolve(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    from dataclasses import asdict
    import os
    budget_ledger = _optional_module("tools.harness.budget_ledger", "qa harness evolve")
    evidence_tree = _optional_module("tools.harness.evidence_tree", "qa harness evolve")
    loop = _optional_module("tools.harness.loop", "qa harness evolve")
    selection = _optional_module("tools.harness.selection", "qa harness evolve")
    surface = _optional_module("tools.harness.surface", "qa harness evolve")

    k = int(getattr(args, "k", 1))
    if isinstance(getattr(args, "k", 1), bool) or not (1 <= k <= 4):
        raise ValueError("k must be an integer between 1 and 4")
    loop_mode = str(getattr(args, "loop_mode", "agg") or "agg")
    if loop_mode not in ("agg", "seq"):
        raise ValueError(f"Unsupported loop mode: {loop_mode}")
    max_cost = float(getattr(args, "max_cost_usd", 1.0))
    if max_cost < 0.0:
        raise ValueError("max_cost_usd must be non-negative")
    seed = int(getattr(args, "seed", 42))
    want_live = bool(getattr(args, "live", False))
    want_dry = bool(getattr(args, "dry_run", False))
    if want_live and want_dry:
        raise ValueError("Cannot combine --live and --dry-run")
    if want_live:
        if os.environ.get("SYNAPSE_HARNESS_EVOLVE", "").strip() != "1":
            raise ValueError("Live harness evolution requires both --live and SYNAPSE_HARNESS_EVOLVE=1")
        raise ValueError("Live harness evolution requires a configured provider adapter")

    pack = evidence_tree.EvidencePack(task_id="dry-run", root_path=str(root), deliverables_mode="full", redacted=True)
    spec = surface.SurfaceSpec(
        name="dry-run-surface",
        always_on_paths=("AGENTS.md",),
        skill_roots=("skills",),
        script_roots=("tools/harness",),
        always_on_max=4096,
    )
    base_tree = {
        "AGENTS.md": "## 0. PRECEDENCE\nRules.\n\n## 2. RECOMMENDED\nUse skill alpha.\n",
        "skills/alpha/SKILL.md": "---\nname: alpha\ndescription: Smoke.\n---\nUse tools/harness/helper.py.\n",
        "tools/harness/helper.py": "def ok() -> bool:\n    return True\n",
    }
    tracker = budget_ledger.BudgetTracker(loop_mode, k=k, max_cost_usd=max_cost)
    ev = loop.propose_probe_compose(pack, tracker, spec, base_tree=base_tree, mode=loop_mode, k=k)
    scores = [
        selection.CandidateScore(
            label=lbl,
            is_base=lbl.startswith("base-"),
            verify_ok=pr.verify_ok,
            pytest_ok=pr.pytest_ok,
            mutation_score=pr.mutation_score,
        )
        for lbl, pr in sorted((ev.probes or {}).items())
    ]
    verdict = selection.select_best_candidate(scores, seed=seed, min_mutation=80.0)
    payload: dict[str, Any] = {
        "op": "evolve",
        "dry_run": True,
        "valid": True,
        "evolution_run": {
            "mode": ev.mode,
            "k": ev.k,
            "finals": list(ev.finals),
            "fell_back": list(ev.fell_back),
            "diversity_jaccard": ev.diversity_jaccard,
            "retries_preserved": ev.retries_preserved,
        },
        "budget_ledger": asdict(ev.budget) if ev.budget is not None else {},
        "selection_verdict": asdict(verdict),
    }
    return payload, 0


def _run_harness_library(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    from dataclasses import asdict
    import tempfile
    causal_reflector = _optional_module("tools.harness.causal_reflector", "qa harness library")
    experience_library = _optional_module("tools.harness.experience_library", "qa harness library")
    loop = _optional_module("tools.harness.loop", "qa harness library")
    prompt_packs = _optional_module("tools.harness.prompt_packs", "qa harness library")
    surface = _optional_module("tools.harness.surface", "qa harness library")
    from tools.orchestration.qa_execution import confined

    action = str(getattr(args, "library_action", "list") or "list")
    if action not in ("list", "prune", "replay"):
        raise ValueError(f"Unsupported library action: {action}")
    loop_mode = str(getattr(args, "loop_mode", "agg") or "agg")
    if loop_mode not in ("agg", "seq"):
        raise ValueError(f"Unsupported loop mode: {loop_mode}")
    domain = getattr(args, "domain", None)
    if domain is not None:
        prompt_packs.get_prompt_pack(str(domain))
    prefix_limit = getattr(args, "prefix_limit", None)
    if prefix_limit is not None and (isinstance(prefix_limit, bool) or not isinstance(prefix_limit, int) or prefix_limit < 1):
        raise ValueError("prefix_limit must be a positive integer")
    rel_lib = str(getattr(args, "library_root", ".synapse/runtime/harness_library") or ".synapse/runtime/harness_library")
    lib_root = confined(root, rel_lib)

    if action == "replay":
        surf = surface.SurfaceSpec(
            name="cli-replay-surface",
            always_on_paths=("AGENTS.md",),
            skill_roots=("skills",),
            script_roots=("tools/harness",),
            always_on_max=4096,
        )
        base_ts = 1_700_000_000
        sample_tasks = []
        domains = (str(domain),) if domain else prompt_packs.VALID_DOMAINS
        for idx, dom in enumerate(domains, 1):
            les = causal_reflector.CausalLesson(
                task_id=f"demo-{idx}",
                verdict="helped",
                cue=f"{dom} baseline check",
                lesson=f"Isolated {dom} adjustment stabilized verification outcome.",
                evidence="verdict=helped; components=1; tier1=pass->pass; delta_pts=+2.0; status=adopted",
                domain=dom,
                component="tools/harness/helper.py",
                candidate_label="inv-1",
                isolated=True,
                delta_mutation=2.0,
                adopted=True,
                source_hash=f"{idx:016x}",
            )
            sample_tasks.append({"task_seq": idx, "lesson": les, "now": base_ts + idx})
        conf_idx = len(sample_tasks) + 1
        sample_tasks.append({
            "task_seq": conf_idx,
            "lesson": causal_reflector.CausalLesson(
                task_id=f"demo-{conf_idx}",
                verdict="confounded",
                cue="mixed multi edit",
                lesson="Multi-component change lacks isolated proof.",
                evidence="verdict=confounded; components=2; tier1=pass->pass; delta_pts=+1.0; status=adopted",
                domain=domains[0],
                component="",
                candidate_label="compose-1",
                isolated=False,
                delta_mutation=1.0,
                adopted=True,
                source_hash=f"{conf_idx:016x}",
            ),
            "now": base_ts + conf_idx,
        })
        with tempfile.TemporaryDirectory() as tmp_dir:
            rb = loop.replay_library_stream(sample_tasks, library_root=Path(tmp_dir), surface=surf, loop_mode=loop_mode)
        return {
            "op": "library",
            "library_action": "replay",
            "valid": rb.leaked_future == 0 and rb.deterministic,
            "replay_bound": asdict(rb),
        }, 0

    entries_file = lib_root / loop_mode / "entries.json"
    if not entries_file.is_file():
        return {
            "op": "library",
            "library_action": action,
            "valid": True,
            "library": {
                "loop_mode": loop_mode,
                "library_root": rel_lib,
                "index_exists": False,
                "entry_count": 0,
                "removed": 0,
            },
            "entries": [],
        }, 0

    lib = experience_library.ExperienceLibrary(lib_root, loop_mode=loop_mode)
    removed = lib.prune() if action == "prune" else 0
    rows = lib.retain(prefix_limit) if prefix_limit is not None else lib.retain(10**12)
    if domain is not None:
        rows = tuple(r for r in rows if r.domain == domain)
    return {
        "op": "library",
        "library_action": action,
        "valid": True,
        "library": {
            "loop_mode": loop_mode,
            "library_root": rel_lib,
            "index_exists": (lib_root / loop_mode / "INDEX.md").is_file(),
            "entry_count": len(rows),
            "removed": removed,
        },
        "entries": [asdict(r) for r in rows],
    }, 0


def _run_harness_report(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    import json
    from tools.orchestration.qa_execution import confined

    runs_rel = getattr(args, "runs_file", None)
    runs: list[dict[str, Any]] = []
    if runs_rel:
        runs_path = confined(root, str(runs_rel))
        if not runs_path.is_file():
            raise ValueError(f"Missing harness runs file: {runs_rel}")
        loaded = json.loads(runs_path.read_text(encoding="utf-8"))
        if not isinstance(loaded, list):
            raise ValueError("Harness runs file must contain a JSON array")
        runs = [item for item in loaded if isinstance(item, dict)]

    total = len(runs)
    fell_back_count = sum(1 for r in runs if bool(r.get("fell_back")))
    keep_base_count = sum(1 for r in runs if bool(r.get("keep_base")))
    unscored_none_count = 0
    k1_deltas: list[float] = []
    units_seen: set[str] = set()
    ratio_seen = False
    pct_seen = False
    for r in runs:
        unit_raw = str(r.get("unit", "") or "").strip().lower()
        if unit_raw:
            units_seen.add(unit_raw)
        score = r.get("mutation_score")
        delta = r.get("delta_mutation")
        if (
            score is None
            or delta is None
            or r.get("verify_ok") is None
            or r.get("pytest_ok") is None
        ):
            unscored_none_count += 1
            continue
        if isinstance(delta, bool) or not isinstance(delta, (int, float)):
            unscored_none_count += 1
            continue
        val = float(delta)
        if 0.0 < abs(val) <= 1.0 and unit_raw in ("ratio", "proportion", ""):
            ratio_seen = True
        elif abs(val) > 1.0:
            pct_seen = True
        if r.get("k", 1) == 1:
            k1_deltas.append(val)

    warnings: list[str] = []
    if len(units_seen) > 1:
        warnings.append(f"Mixed units declared across runs: {', '.join(sorted(units_seen))}")
    if ratio_seen and pct_seen:
        warnings.append("Possible mixed proportion (0..1) and percentage-point (>1) deltas detected")

    noise_floor = round(max(k1_deltas) - min(k1_deltas), 4) if len(k1_deltas) >= 2 else None
    report = {
        "runs_evaluated": total,
        "fell_back_count": fell_back_count,
        "fell_back_rate": round(fell_back_count / total, 4) if total else 0.0,
        "keep_base_count": keep_base_count,
        "keep_base_rate": round(keep_base_count / total, 4) if total else 0.0,
        "unscored_none_count": unscored_none_count,
        "k1_scored_count": len(k1_deltas),
        "k1_noise_floor_pt": noise_floor,
        "mixed_unit_warnings": warnings,
    }
    return {"op": "report", "valid": True, "harness_report": report}, 0


def _run_harness_promote(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    import json
    import os
    promotion_bridge = _optional_module("tools.harness.promotion_bridge", "qa harness promote")
    from tools.orchestration.qa_execution import confined

    draft_rel = getattr(args, "draft_file", None)
    if not draft_rel:
        raise ValueError("qa harness promote requires --draft-file")
    draft_path = confined(root, str(draft_rel))
    if not draft_path.is_file():
        raise ValueError(f"Missing promotion draft file: {draft_rel}")
    raw = json.loads(draft_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Promotion draft file must contain a JSON object")
    draft = promotion_bridge.PromotionDraft(
        draft_id=str(raw.get("draft_id", "")),
        candidate_digest=str(raw.get("candidate_digest", "")),
        policy_hash=str(raw.get("policy_hash", "")),
        receipt_hmac=str(raw.get("receipt_hmac", "")),
        changed_files=tuple(str(p) for p in raw.get("changed_files", ())),
        contains_executable_plugin_or_hook=bool(raw.get("contains_executable_plugin_or_hook", False)),
        source_sha=str(raw.get("source_sha", "")),
        solo_receipt_digest=str(raw.get("solo_receipt_digest", "")),
        pr_title=str(raw.get("pr_title", "")),
        pr_body=str(raw.get("pr_body", "")),
        draft_only=bool(raw.get("draft_only", True)),
    )
    key = os.environ.get("SYNAPSE_PROMOTION_HMAC_KEY", "").encode("utf-8")
    exp_policy = str(getattr(args, "policy_hash", "") or "") or None
    ok, reasons = promotion_bridge.verify_promotion_draft(draft, hmac_key=key, expected_policy_hash=exp_policy)
    return {
        "op": "promote",
        "valid": ok,
        "promotion_check": {
            "draft_id": draft.draft_id,
            "draft_only": draft.draft_only,
            "auto_merged": False,
            "reasons": list(reasons),
        },
    }, (0 if ok else 2)


def _run_harness_federate(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    from dataclasses import asdict
    import json
    federation = _optional_module("tools.harness.federation", "qa harness federate")
    surface = _optional_module("tools.harness.surface", "qa harness federate")
    from tools.orchestration.qa_execution import confined

    if not bool(getattr(args, "opt_in", False)):
        raise ValueError("qa harness federate requires explicit --opt-in")
    bundle_rel = getattr(args, "bundle_file", None)
    if not bundle_rel:
        raise ValueError("qa harness federate requires --bundle-file")
    bundle_path = confined(root, str(bundle_rel))
    if not bundle_path.is_file():
        raise ValueError(f"Missing federation bundle file: {bundle_rel}")
    raw = json.loads(bundle_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Federation bundle file must contain a JSON object")
    surf = surface.SurfaceSpec("federate-cli", ("AGENTS.md",), ("skills",), ("tools/harness",), always_on_max=4096)
    target = str(getattr(args, "project", "local") or "local")
    imported = federation.import_anonymized_bundle(raw, surface=surf, target_project=target, opt_in=True)
    return {
        "op": "federate",
        "valid": True,
        "federation": asdict(imported),
    }, 0


def _run_harness_pilot(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    from dataclasses import asdict
    import json
    from tools.orchestration.qa_execution import confined
    harness_pilot = _optional_module("tools.report.harness_pilot", "qa harness pilot")

    manifest_rel = getattr(args, "manifest_file", None)
    if not manifest_rel:
        raise ValueError("qa harness pilot requires --manifest-file")
    manifest_path = confined(root, str(manifest_rel))
    if not manifest_path.is_file():
        raise ValueError(f"Missing pilot manifest file: {manifest_rel}")
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Pilot manifest file must contain a JSON object")
    rep = harness_pilot.evaluate_pilot_manifest(raw)
    return {
        "op": "pilot",
        "valid": rep.verdict == "ALLOW",
        "pilot_report": asdict(rep),
    }, (0 if rep.verdict == "ALLOW" else 2)


def run_harness(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    """Read-only inspection, validation, dry-run evolution, library, report, and governance ops."""
    from dataclasses import asdict
    from tools.orchestration.qa_execution import confined

    try:
        leak_tripwire = _optional_module("tools.harness.leak_tripwire", "qa harness")
        runmark = _optional_module("tools.harness.runmark", "qa harness")
        surface = _optional_module("tools.harness.surface", "qa harness")
    except ValueError as exc:
        raise ValueError("qa harness requires the full Synapse Hub installation with tools/harness") from exc

    op = str(getattr(args, "harness_op", "inspect") or "inspect")
    if op == "evolve":
        return _run_harness_evolve(args, root)
    if op == "library":
        return _run_harness_library(args, root)
    if op == "report":
        return _run_harness_report(args, root)
    if op == "promote":
        return _run_harness_promote(args, root)
    if op == "federate":
        return _run_harness_federate(args, root)
    if op == "pilot":
        return _run_harness_pilot(args, root)
    if op not in ("inspect", "validate"):
        raise ValueError(f"Unsupported harness operation: {op}")
    rel_root = str(getattr(args, "surface_root", ".") or ".")
    target_dir = root.resolve() if rel_root in (".", "") else confined(root, rel_root)
    if not target_dir.is_dir():
        raise ValueError(f"Missing harness surface directory: {rel_root}")
    policy_hash = str(getattr(args, "policy_hash", "v8.1.0-default") or "").strip()
    mode = str(getattr(args, "mode", "full") or "full")
    tree = _collect_harness_tree(target_dir)
    ident = runmark.compute_run_identity(tree, {"op": op, "surface_root": rel_root}, policy_hash)
    leak = leak_tripwire.scan_tree_for_leaks(tree, mode=mode)
    hs_contract = surface.HarnessSurface(name=target_dir.name or "surface", always_on_max=8192)
    surface_errors: list[str] = []
    census: dict[str, int] = {"files": len(tree), "always_on_chars": 0, "skills": 0, "scripts": 0}
    try:
        census = surface.validate_surface(hs_contract, tree)
    except surface.SurfaceViolationError as exc:
        surface_errors.append(str(exc))
    valid = not surface_errors and leak.clean
    payload: dict[str, Any] = {
        "op": op,
        "valid": valid,
        "harness_surface": {**census, "errors": surface_errors},
        "run_identity": asdict(ident),
        "leak_verdict": asdict(leak),
    }
    return payload, (0 if (valid or op == "inspect") else 2)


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
    return (
        f"QA network {net.get('operation', 'status')}  "
        f"mode={net.get('mode', 'private')}  provider={net.get('provider', 'local')}  "
        f"state={net.get('state', 'private')}  reason={net.get('reason_code', 'ok')}"
    )


def _load_network_policy(args: Any, root: Path) -> Any:
    import json
    network_policy = _optional_module("tools.orchestration.network_policy", "qa network")
    from tools.orchestration.qa_execution import confined

    pol_rel = getattr(args, "policy_file", None)
    if not pol_rel:
        return network_policy.resolve_sharing_policy(None)
    pol_path = confined(root, str(pol_rel))
    if not pol_path.is_file():
        return network_policy.resolve_sharing_policy(None)
    raw = json.loads(pol_path.read_text(encoding="utf-8"))
    return network_policy.resolve_sharing_policy(raw if isinstance(raw, dict) else None)


def _run_network_preview(args: Any, pol: Any) -> tuple[dict[str, Any], int]:
    from dataclasses import asdict
    network_bundle = _optional_module("tools.orchestration.network_bundle", "qa network preview")
    network_consent = _optional_module("tools.orchestration.network_consent", "qa network preview")

    try:
        card = network_bundle.LessonCard(
            schema=network_bundle.CATALOG_VERSION,
            domain=str(getattr(args, "domain", "web_pom") or "web_pom"),
            trigger=str(getattr(args, "trigger", "after_list_refresh") or "after_list_refresh"),
            check=str(getattr(args, "check", "repeat_permission_check") or "repeat_permission_check"),
            expected=str(getattr(args, "expected", "forbidden_action_stays_denied") or "forbidden_action_stays_denied"),
            support_band=str(getattr(args, "support_band", "single") or "single"),
        )
        audience = str(getattr(args, "audience", "community") or "community")
        vis = "private" if audience == "organization" else "public"
        preview = network_consent.build_disclosure_preview(
            card,
            pol,
            repository_full_name="TeeVee98/Synapse-Knowledge" if vis == "public" else "org/private-knowledge",
            visibility=vis,
            account="local-user",
            attribution="local-user",
            branch="contrib/card-preview",
        )
    except ValueError:
        return {
            "network_v1": {
                "operation": "preview",
                "mode": pol.mode,
                "provider": pol.provider,
                "state": "rejected",
                "reason_code": "invalid_or_unmapped_card",
            }
        }, 2
    return {
        "network_v1": {
            "operation": "preview",
            "mode": pol.mode,
            "provider": pol.provider,
            "state": "preview_only",
            "reason_code": "offline_preview",
            "card": asdict(card),
            "digest": preview.digest,
            "visibility_warning": preview.visibility_warning,
            "persistence_notice": preview.persistence_notice,
        }
    }, 0


def run_network(args: Any, root: Path) -> tuple[dict[str, Any], int]:
    """Explicit Global Knowledge Network CLI dispatcher keeping Private defaults offline."""
    network_client = _optional_module("tools.orchestration.network_client", "qa network")
    network_policy = _optional_module("tools.orchestration.network_policy", "qa network")

    op = str(getattr(args, "network_op", "status") or "status")
    pol = _load_network_policy(args, root)
    if op == "status":
        return {
            "network_v1": {
                "operation": "status",
                "mode": pol.mode,
                "provider": pol.provider,
                "receive": pol.receive,
                "contribute": pol.contribute,
                "state": pol.mode,
                "reason_code": "private_default" if pol.mode == "private" else "policy_loaded",
            }
        }, 0
    if op == "preview":
        return _run_network_preview(args, pol)
    if op == "subscribe":
        return {
            "network_v1": {
                "operation": "subscribe",
                "mode": str(getattr(args, "audience", "community") or "community"),
                "provider": pol.provider,
                "domain": str(getattr(args, "domain", "web_pom") or "web_pom"),
                "receive": True,
                "contribute": False,
                "state": "subscribed_receive_only",
                "reason_code": "receive_only_preference",
            }
        }, 0
    if op == "submit":
        return {
            "network_v1": {
                "operation": "submit",
                "mode": pol.mode,
                "provider": pol.provider,
                "state": "denied",
                "reason_code": "consent_or_policy_required",
            }
        }, 2
    if op == "pull":
        if not network_policy.can_receive(pol):
            return {
                "network_v1": {
                    "operation": "pull",
                    "mode": pol.mode,
                    "provider": pol.provider,
                    "state": "denied",
                    "reason_code": "policy_receive_disabled",
                }
            }, 2
        return {
            "network_v1": {
                "operation": "pull",
                "mode": pol.mode,
                "provider": pol.provider,
                "state": "unavailable",
                "reason_code": "transport_not_configured",
            }
        }, 2
    if op == "verify":
        return {
            "network_v1": {
                "operation": "verify",
                "mode": pol.mode,
                "provider": pol.provider,
                "state": "unverified",
                "reason_code": "not_in_quarantine",
            }
        }, 1
    if op == "withdraw":
        rcpt = network_client.request_withdrawal(
            str(getattr(args, "receipt", "") or ""),
            policy=pol,
            owner_authorized=False,
            sequence=0,
        )
        return {
            "network_v1": {
                "operation": "withdraw",
                "mode": pol.mode,
                "provider": pol.provider,
                "state": rcpt.state,
                "reason_code": rcpt.reason,
            }
        }, 0
    if op == "disable":
        return {
            "network_v1": {
                "operation": "disable",
                "mode": "private",
                "provider": "local",
                "state": "disabled",
                "reason_code": "network_disabled",
            }
        }, 0
    raise ValueError(f"Unsupported network operation: {op}")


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
