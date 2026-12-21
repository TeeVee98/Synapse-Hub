#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Enterprise Project State Machine & Token-Capped Memory Anchor
--------------------------------------------------------------
Maintains persistent execution state across long-running AI sessions and Antigravity context compaction.
Enforces a strict Rolling Window (< 50 lines, ~200 tokens) to guarantee zero token bloat.
"""
import os
import io
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:
    pass


import os
import sys
import json
import re
import logging
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

from tools.core.state_machine import build_state_envelope
from tools.core.workspace_hygiene import resolve_runtime_artifact_path

logger = logging.getLogger(__name__)


class ProjectOverallStatus(str, Enum):
    """Canonical lifecycle statuses for the dual-anchor project execution state."""

    READY = "READY"
    IN_PROGRESS = "IN_PROGRESS"
    BLOCKED = "BLOCKED"
    COMPLETED = "COMPLETED"


PROJECT_STATE_TRANSITIONS: Dict[str, Tuple[str, ...]] = {
    ProjectOverallStatus.READY.value: (
        ProjectOverallStatus.IN_PROGRESS.value,
        ProjectOverallStatus.BLOCKED.value,
        ProjectOverallStatus.COMPLETED.value,
    ),
    ProjectOverallStatus.IN_PROGRESS.value: (
        ProjectOverallStatus.READY.value,
        ProjectOverallStatus.BLOCKED.value,
        ProjectOverallStatus.COMPLETED.value,
    ),
    ProjectOverallStatus.BLOCKED.value: (
        ProjectOverallStatus.IN_PROGRESS.value,
        ProjectOverallStatus.READY.value,
    ),
    ProjectOverallStatus.COMPLETED.value: (
        ProjectOverallStatus.READY.value,
        ProjectOverallStatus.IN_PROGRESS.value,
    ),
}

# Enforce UTF-8 stdout encoding for Windows console compatibility
if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
HUB_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))
TEMPLATES_DIR = os.path.join(HUB_ROOT, "templates")


def _is_runtime_state_contained() -> bool:
    return os.environ.get("SYNAPSE_RUNTIME_STATE", "").strip().lower() in ("1", "true", "yes")


def resolve_state_file(target_dir: Any, for_read: bool = False) -> Any:
    if _is_runtime_state_contained():
        return str(
            resolve_runtime_artifact_path(
                str(target_dir),
                "PROJECT_STATE.md",
                legacy_relpath="PROJECT_STATE.md",
                for_read=for_read,
            )
        )
    return os.path.join(target_dir, "PROJECT_STATE.md")


def resolve_state_json(target_dir: Any) -> Any:
    return os.path.join(target_dir, "project_state.json")


_EPHEMERAL_WORKTREE_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*-\d{9,11}$")


def _read_linked_gitdir(abs_dir: str) -> Optional[str]:
    """Reads the resolved gitdir path when abs_dir/.git is a linked-worktree pointer file."""
    dot_git = os.path.join(abs_dir, ".git")
    if not os.path.isfile(dot_git):
        return None
    try:
        with open(dot_git, "r", encoding="utf-8", errors="ignore") as fh:
            lines = fh.readlines()
    except OSError:
        return None
    for line in lines:
        stripped = line.strip()
        if not stripped.startswith("gitdir:"):
            continue
        raw = stripped[len("gitdir:"):].strip()
        if not raw:
            return None
        return os.path.normpath(raw if os.path.isabs(raw) else os.path.join(abs_dir, raw))
    return None


def is_ephemeral_worktree(target_dir: Any) -> bool:
    """Returns True when target_dir is inside .synapse/worktrees/ or is a linked git worktree."""
    abs_dir = os.path.abspath(str(target_dir))
    norm_dir = abs_dir.replace("\\", "/")
    if "/.synapse/worktrees/" in norm_dir:
        return True
    gitdir = _read_linked_gitdir(abs_dir)
    if gitdir and "/.git/worktrees/" in gitdir.replace("\\", "/"):
        return True
    return False


def _resolve_primary_repo_name(target_dir: str) -> Optional[str]:
    """Resolves the primary repository directory name from a linked or managed worktree."""
    abs_dir = os.path.abspath(target_dir)
    gitdir = _read_linked_gitdir(abs_dir)
    if gitdir:
        norm_gitdir = gitdir.replace("\\", "/")
        if "/.git/worktrees/" in norm_gitdir:
            primary_root = norm_gitdir.split("/.git/worktrees/", 1)[0]
            base = os.path.basename(primary_root)
            if base:
                return base
    norm_dir = abs_dir.replace("\\", "/")
    if "/.synapse/worktrees/" in norm_dir:
        primary_root = norm_dir.split("/.synapse/worktrees/", 1)[0]
        base = os.path.basename(primary_root)
        if base:
            return base
    return None


def is_ephemeral_worktree_project_name(name: Any) -> bool:
    """Returns True when name matches the auto-generated worktree slug pattern (<slug>-<timestamp>)."""
    return isinstance(name, str) and bool(_EPHEMERAL_WORKTREE_SLUG_RE.match(name.strip()))


def _resolve_project_name(target_dir: Any, existing_data: Optional[Dict[str, Any]] = None) -> str:
    """Resolves the canonical project name without leaking ephemeral worktree directory slugs."""
    abs_dir = os.path.abspath(str(target_dir))
    dir_base = os.path.basename(abs_dir)
    in_wt = is_ephemeral_worktree(abs_dir)
    existing_proj = (
        str(existing_data.get("project") or "").strip()
        if isinstance(existing_data, dict)
        else ""
    )
    if existing_proj and not (in_wt and existing_proj == dir_base) and not is_ephemeral_worktree_project_name(existing_proj):
        return existing_proj
    if in_wt:
        primary = _resolve_primary_repo_name(abs_dir)
        if primary:
            return primary
    return dir_base


def _write_text_strict(path: str, content: str) -> None:
    """Writes UTF-8 text atomically via file_lock when available; propagates OSError visibly."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    try:
        from tools.core.file_lock import locked_write
    except ImportError:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
        return
    try:
        locked_write(path, content)
    except OSError as exc:
        logger.warning("Failed to persist project state file '%s': %s", path, exc)
        raise


def _build_project_envelope(overall_status: str) -> Dict[str, object]:
    status_val = overall_status if overall_status in PROJECT_STATE_TRANSITIONS else ProjectOverallStatus.READY.value
    return build_state_envelope(
        machine="project_state",
        current_state=status_val,
        transitions=PROJECT_STATE_TRANSITIONS,
        terminal_states=(),
    ).to_dict()


def _cap_structured_tasks(tasks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Enforces the rolling window cap of 8 tasks (up to 4 most recent completed + pending)."""
    normalized: List[Dict[str, Any]] = []
    for item in tasks:
        if isinstance(item, str):
            is_done = item.strip().startswith("- [x]")
            title = item.replace("- [x]", "").replace("- [ ]", "").strip()
        else:
            is_done = bool(item.get("completed"))
            title = str(item.get("title", "")).strip()
        if not title:
            continue
        normalized.append({
            "id": "",
            "title": title,
            "completed": is_done,
            "status": "COMPLETED" if is_done else "PENDING",
        })
    if len(normalized) > 8:
        pending = [t for t in normalized if not t["completed"]]
        completed = [t for t in normalized if t["completed"]][-4:]
        normalized = (completed + pending)[-8:]
    for idx, task in enumerate(normalized, start=1):
        task["id"] = f"task-{idx}"
    return normalized


def _normalize_watchpoints(watchpoints: List[str]) -> List[str]:
    cleaned: List[str] = []
    for w in watchpoints:
        item = str(w).lstrip("- ").strip()
        if item and not item.startswith("Target Suite / Script: `[None]`") and not item.startswith("Failing Locator / Line: `[None]`"):
            cleaned.append(item)
    return cleaned[:3]


_LEGACY_SECTION_HEADERS: Tuple[Tuple[str, str], ...] = (
    ("## 1. Active Goal", "goal"),
    ("## 2. Task Checklist", "tasks"),
    ("## 3. Active Watchpoints", "watch"),
    ("## 4. Quality Verification", "quality"),
)


def _match_legacy_section(stripped: str) -> Optional[str]:
    for prefix, name in _LEGACY_SECTION_HEADERS:
        if stripped.startswith(prefix):
            return name
    return None


def _parse_legacy_markdown(state_md: str) -> Dict[str, Any]:
    """One-time legacy migration helper when PROJECT_STATE.md exists without project_state.json."""
    with open(state_md, "r", encoding="utf-8") as fh:
        lines = [line.rstrip() for line in fh.readlines()]
    goal = "Continue autonomous QA workflow"
    overall_status = ProjectOverallStatus.READY.value
    gate_status = "READY"
    tasks: List[Any] = []
    watchpoints: List[str] = []
    section = ""
    for line in lines:
        stripped = line.strip()
        matched_section = _match_legacy_section(stripped)
        if matched_section is not None:
            section = matched_section
            continue
        if stripped.startswith("- **Overall Status:**"):
            overall_status = stripped.split(":**", 1)[1].strip().strip("`") or overall_status
            continue
        if section == "goal" and stripped.startswith("- "):
            goal = stripped[2:].strip()
        if section == "tasks" and stripped.startswith("- ["):
            tasks.append(stripped)
        if section == "watch" and stripped.startswith("- "):
            watchpoints.append(stripped)
        if section == "quality" and "Quality Gates:" in stripped:
            gate_status = stripped.split(":", 1)[1].strip().strip("`") or gate_status
    return {
        "overall_status": overall_status,
        "active_goal": goal,
        "tasks": _cap_structured_tasks(tasks),
        "watchpoints": _normalize_watchpoints(watchpoints),
        "gate_status": gate_status,
    }


def render_project_state_markdown(payload: Dict[str, Any]) -> str:
    """Deterministically renders PROJECT_STATE.md (< 50 lines) from structured project_state.json."""
    project_name = str(payload.get("project", "Synapse-Hub"))
    timestamp = str(payload.get("last_sync", ""))
    overall_status = str(payload.get("overall_status", ProjectOverallStatus.READY.value))
    goal = str(payload.get("active_goal", "Continue autonomous QA workflow"))
    tasks = _cap_structured_tasks(list(payload.get("tasks", [])))
    watchpoints = _normalize_watchpoints(list(payload.get("watchpoints", [])))
    raw_qv = payload.get("quality_verification")
    qv: Dict[str, Any] = raw_qv if isinstance(raw_qv, dict) else {}
    gate_status = str(qv.get("ten_quality_gates", "READY"))
    pom_status = str(qv.get("clean_pom_integrity", "UNVERIFIED"))

    if tasks:
        tasks_block = "\n".join(
            f"- [{'x' if t['completed'] else ' '}] {t['title']}" for t in tasks
        )
    else:
        tasks_block = "- [ ] Standby for instructions"

    if watchpoints:
        watch_block = "\n".join(f"- {w}" for w in watchpoints[:3])
    else:
        watch_block = "- Target Suite / Script: `[None]`\n- Failing Locator / Line: `[None]`"

    return (
        "# Project Execution State (`PROJECT_STATE.md`)\n\n"
        f"- **Project:** `{project_name}`\n"
        f"- **Last Sync:** `{timestamp}`\n"
        f"- **Overall Status:** `{overall_status}`\n\n"
        "## 1. Active Goal\n"
        f"- {goal}\n\n"
        "## 2. Task Checklist (Rolling Window - Max 8 active items)\n"
        f"{tasks_block}\n\n"
        "## 3. Active Watchpoints & Healing (Max 3 items)\n"
        f"{watch_block}\n\n"
        "## 4. Quality Verification\n"
        f"- 11 Quality Gates: `{gate_status}`\n"
        f"- Clean POM Integrity: `{pom_status}`\n"
    )


def _load_existing_json_extras(json_file: str) -> Dict[str, Any]:
    try:
        with open(json_file, "r", encoding="utf-8") as fh:
            loaded = json.load(fh)
    except FileNotFoundError:
        return {}
    except OSError as exc:
        logger.warning("Failed to persist project state file '%s': cannot read existing state: %s", json_file, exc)
        raise
    if not isinstance(loaded, dict):
        raise ValueError("Expected a JSON object for project state")
    return loaded


def _full_gate_run(status: str) -> bool:
    return isinstance(status, str) and bool(re.fullmatch(
        r"(?:11/11 PASS(?: \(100% DoD(?: COMPLIANT)?\))?|11 PASS / 0 HEURISTIC / 0 SKIPPED|ALL 11 GATES PASSED)",
        status,
    ))


def _sync_state_json(target_dir: Any, project_name: Any, timestamp: Any, overall_status: Any, goal: Any, tasks: Any, watchpoints: Any, gate_status: Any, decisions: Any=None) -> Any:
    """Persists canonical project_state.json SOT preserving unknown top-level keys (e.g. coupling_memory)."""
    json_file = resolve_state_json(target_dir)
    existing = _load_existing_json_extras(json_file)
    structured_tasks = _cap_structured_tasks(list(tasks))
    structured_watchpoints = _normalize_watchpoints(list(watchpoints))

    canonical = {
        "schema_version": "1.1.0",
        "harness_architecture": "Anthropic-Compliant Dual-State Anchor",
        "project": project_name,
        "last_sync": timestamp,
        "overall_status": overall_status,
        "active_goal": goal,
        "tasks": structured_tasks,
        "watchpoints": structured_watchpoints,
        "decisions": decisions if decisions is not None else existing.get("decisions", []),
        "quality_verification": {
            "ten_quality_gates": gate_status,
            "clean_pom_integrity": "VERIFIED" if _full_gate_run(gate_status) else "UNVERIFIED",
        },
        "shift_change_metadata": {
            "state_anchor_version": "1.1.0",
            "rolling_window_limit": 8,
            "machine_legible": True,
            "source_of_truth": "project_state.json",
        },
        "state_envelope": _build_project_envelope(overall_status),
    }
    merged = dict(existing)
    merged.update(canonical)
    _write_text_strict(json_file, json.dumps(merged, indent=2, ensure_ascii=False) + "\n")
    return merged


def _write_sot_and_render(
    target_dir: str,
    project_name: str,
    timestamp: str,
    overall_status: str,
    goal: str,
    tasks: List[Any],
    watchpoints: List[str],
    gate_status: str,
    decisions: Optional[List[Dict[str, Any]]] = None,
) -> str:
    payload = _sync_state_json(
        target_dir=target_dir,
        project_name=project_name,
        timestamp=timestamp,
        overall_status=overall_status,
        goal=goal,
        tasks=tasks,
        watchpoints=watchpoints,
        gate_status=gate_status,
        decisions=decisions,
    )
    state_file = resolve_state_file(target_dir)
    _write_text_strict(state_file, render_project_state_markdown(payload))
    return state_file


def verify_state_consistency(target_dir: str) -> Dict[str, Any]:
    """Verifies parity between project_state.json (SOT) and rendered PROJECT_STATE.md."""
    json_file = resolve_state_json(target_dir)
    md_file = resolve_state_file(target_dir)
    drift_reasons: List[str] = []

    if not os.path.isfile(json_file):
        drift_reasons.append("Missing canonical project_state.json source of truth.")
        return {
            "consistent": False,
            "drift_reasons": drift_reasons,
            "json_path": json_file,
            "md_path": md_file,
            "state_envelope": _build_project_envelope(ProjectOverallStatus.BLOCKED.value),
        }

    try:
        with open(json_file, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            raise ValueError("Root JSON payload must be an object.")
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        drift_reasons.append(f"Corrupted project_state.json: {exc}")
        return {
            "consistent": False,
            "drift_reasons": drift_reasons,
            "json_path": json_file,
            "md_path": md_file,
            "state_envelope": _build_project_envelope(ProjectOverallStatus.BLOCKED.value),
        }

    expected_md = render_project_state_markdown(data)
    if not os.path.isfile(md_file):
        drift_reasons.append("Missing rendered PROJECT_STATE.md view.")
    else:
        with open(md_file, "r", encoding="utf-8") as fh:
            actual_md = fh.read()
        if actual_md != expected_md:
            drift_reasons.append("PROJECT_STATE.md drift mismatch vs canonical project_state.json.")

    envelope = data.get("state_envelope") or _build_project_envelope(
        str(data.get("overall_status", ProjectOverallStatus.READY.value))
    )
    return {
        "consistent": len(drift_reasons) == 0,
        "drift_reasons": drift_reasons,
        "json_path": json_file,
        "md_path": md_file,
        "state_envelope": envelope,
    }


def init_state(target_dir: Any, goal: str="Initial Autonomous Setup") -> Any:
    """Initializes project_state.json (SOT) and deterministic PROJECT_STATE.md (< 50 lines)."""
    state_file = resolve_state_file(target_dir)
    json_file = resolve_state_json(target_dir)
    if os.path.isfile(json_file):
        existing = _load_existing_json_extras(json_file)
        if not os.path.isfile(state_file):
            _write_text_strict(state_file, render_project_state_markdown(existing))
        return state_file

    project_name = _resolve_project_name(target_dir, None)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    initial_tasks = [
        {"id": "task-1", "title": "Initialized project state anchor", "completed": True, "status": "COMPLETED"},
        {"id": "task-2", "title": "Ready for feature or test automation", "completed": False, "status": "PENDING"},
    ]
    return _write_sot_and_render(
        target_dir=target_dir,
        project_name=project_name,
        timestamp=timestamp,
        overall_status=ProjectOverallStatus.READY.value,
        goal=goal,
        tasks=initial_tasks,
        watchpoints=[],
        gate_status="READY",
    )


def _sync_memory_os_state(
    target_dir: Any,
    project_name: Any,
    timestamp: Any,
    goal: Any,
    tasks: Any,
    watchpoints: Any,
    gate_status: Any,
) -> Any:
    """Mirrors project state & active watchpoints to QAMemoryOS core block with secret scrubbing."""
    db_path = os.path.join(os.path.abspath(target_dir), ".agent_memory", "qa_memory.db")
    mem = None
    try:
        from tools.core.qa_memory_os import QAMemoryOS, scrub_data_dict

        clean_watchpoints = [
            w.lstrip("- ").strip()
            for w in watchpoints
            if w.lstrip("- ").strip() and "`[None]`" not in w
        ]
        payload = scrub_data_dict({
            "project": project_name,
            "last_sync": timestamp,
            "active_goal": goal,
            "tasks_count": len(tasks),
            "watchpoints": clean_watchpoints,
            "gate_status": gate_status,
        })
        mem = QAMemoryOS(db_path=db_path)
        mem.set_core("project_state", payload)
        if clean_watchpoints:
            mem.log_recall(
                event_type="state_watchpoint",
                details={
                    "project": project_name,
                    "active_goal": payload["active_goal"],
                    "watchpoints": payload["watchpoints"],
                    "gate_status": gate_status,
                },
            )
        return True
    except Exception as exc:
        logging.getLogger(__name__).debug("QAMemoryOS state sync skipped (non-fatal): %s", exc)
        return False
    finally:
        if mem is not None:
            mem.close()


def _load_or_migrate_state(target_dir: str, default_goal: str = "Active Task") -> Dict[str, Any]:
    json_file = resolve_state_json(target_dir)
    state_md = resolve_state_file(target_dir, for_read=True)
    if os.path.isfile(json_file):
        return _load_existing_json_extras(json_file)
    if os.path.isfile(state_md):
        migrated = _parse_legacy_markdown(state_md)
        project_name = _resolve_project_name(target_dir, None)
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        _write_sot_and_render(
            target_dir=target_dir,
            project_name=project_name,
            timestamp=timestamp,
            overall_status=migrated["overall_status"],
            goal=migrated["active_goal"],
            tasks=migrated["tasks"],
            watchpoints=migrated["watchpoints"],
            gate_status=migrated["gate_status"],
        )
        with open(json_file, "r", encoding="utf-8") as fh:
            return json.load(fh)
    init_state(target_dir, default_goal)
    with open(json_file, "r", encoding="utf-8") as fh:
        return json.load(fh)


def update_state(
    target_dir: Any,
    goal: Any=None,
    completed_task: Any=None,
    pending_task: Any=None,
    watchpoint: Any=None,
    gate_status: Any=None,
    decisions: Any=None,
    sync_memory_os: bool=True,
) -> Any:
    """Updates canonical project_state.json SOT and renders deterministic PROJECT_STATE.md (< 50 lines)."""
    current_data = _load_or_migrate_state(target_dir, goal or "Active Task")
    project_name = _resolve_project_name(target_dir, current_data)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    existing_tasks = _cap_structured_tasks(list(current_data.get("tasks", [])))
    current_goal = goal or str(current_data.get("active_goal") or "Continue autonomous QA workflow")
    current_watchpoints = list(current_data.get("watchpoints", []))
    raw_qv = current_data.get("quality_verification")
    qv: Dict[str, Any] = raw_qv if isinstance(raw_qv, dict) else {}
    current_gate = gate_status or str(qv.get("ten_quality_gates") or "READY")

    if completed_task:
        existing_tasks.append({"title": completed_task, "completed": True, "status": "COMPLETED"})
    if pending_task:
        existing_tasks.append({"title": pending_task, "completed": False, "status": "PENDING"})
    if watchpoint:
        current_watchpoints = [f"Focus: {watchpoint}"]

    existing_tasks = _cap_structured_tasks(existing_tasks)
    active_decisions = decisions if decisions is not None else current_data.get("decisions", [])

    state_file = _write_sot_and_render(
        target_dir=target_dir,
        project_name=project_name,
        timestamp=timestamp,
        overall_status=ProjectOverallStatus.IN_PROGRESS.value,
        goal=current_goal,
        tasks=existing_tasks,
        watchpoints=current_watchpoints,
        gate_status=current_gate,
        decisions=active_decisions,
    )
    if sync_memory_os:
        _sync_memory_os_state(
            target_dir=target_dir,
            project_name=project_name,
            timestamp=timestamp,
            goal=current_goal,
            tasks=[f"- [{'x' if t['completed'] else ' '}] {t['title']}" for t in existing_tasks],
            watchpoints=current_watchpoints,
            gate_status=current_gate,
        )
    return state_file


def record_decision(target_dir: Any, decision: Any, why: str="", cost_if_wrong: str="", scope: str="general", author: str="agent", evidence: str="", tags: Any=None) -> Any:
    """Records an architectural ruling (Jesse Vincent Ruling: <decision> — <why> — <cost if wrong>)."""
    state_file = resolve_state_file(target_dir)
    if not os.path.exists(state_file):
        init_state(target_dir)

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    current_data = read_state_json(target_dir) or {}
    existing_decisions = current_data.get("decisions", [])

    new_entry = {
        "id": f"dec-{len(existing_decisions) + 1}",
        "timestamp": timestamp,
        "decision": decision,
        "why": why or "Architecture requirement",
        "cost_if_wrong": cost_if_wrong or "Technical debt",
        "scope": scope,
        "author": author,
        "evidence": evidence,
        "tags": tags or [],
        "ruling": f"Ruling: {decision} — {why or 'Architecture requirement'} — {cost_if_wrong or 'Technical debt'}"
    }
    existing_decisions.append(new_entry)
    existing_decisions = existing_decisions[-3:]

    update_state(target_dir, decisions=existing_decisions)

    # Append-only persistent ledger synchronization (Zero Token Bloat / High Provenance)
    try:
        from tools.core.decision_ledger import append_decision
        append_decision(target_dir, new_entry)
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass

    return new_entry


def read_state(target_dir: Any) -> Any:
    """Reads state file if exists, returning condensed text."""
    state_file = resolve_state_file(target_dir, for_read=True)
    if not os.path.exists(state_file):
        return None
    with open(state_file, "r", encoding="utf-8") as f:
        return f.read()


def read_state_json(target_dir: Any) -> Any:
    """Reads structured state JSON SOT, migrating legacy PROJECT_STATE.md once if needed."""
    json_file = resolve_state_json(target_dir)
    state_md = resolve_state_file(target_dir, for_read=True)
    if not os.path.isfile(json_file) and os.path.isfile(state_md):
        return _load_or_migrate_state(target_dir)
    if not os.path.isfile(json_file):
        return None
    return _load_existing_json_extras(json_file)


def get_next_task(target_dir: Any) -> Any:
    """Returns the single next pending task for the Coding Agent (Anthropic shift-change pattern)."""
    state_data = read_state_json(target_dir)
    if not state_data or "tasks" not in state_data:
        return None
    for task in state_data["tasks"]:
        if not task.get("completed"):
            return {
                "project": state_data.get("project"),
                "active_goal": state_data.get("active_goal"),
                "task": task
            }
    return None


def complete_task_by_id_or_title(target_dir: Any, identifier: Any) -> Any:
    """Marks a specific task as completed directly in project_state.json SOT and re-renders MD."""
    current_data = _load_or_migrate_state(target_dir)
    ident_lower = str(identifier).lower().strip()
    tasks = _cap_structured_tasks(list(current_data.get("tasks", [])))
    updated = False
    for task in tasks:
        if not task["completed"] and (ident_lower == task["id"].lower() or ident_lower in task["title"].lower()):
            task["completed"] = True
            task["status"] = "COMPLETED"
            updated = True
            break

    if not updated:
        return False

    project_name = _resolve_project_name(target_dir, current_data)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    raw_qv = current_data.get("quality_verification")
    qv: Dict[str, Any] = raw_qv if isinstance(raw_qv, dict) else {}
    _write_sot_and_render(
        target_dir=target_dir,
        project_name=project_name,
        timestamp=timestamp,
        overall_status=ProjectOverallStatus.IN_PROGRESS.value,
        goal=str(current_data.get("active_goal") or "Continue autonomous QA workflow"),
        tasks=tasks,
        watchpoints=list(current_data.get("watchpoints", [])),
        gate_status=str(qv.get("ten_quality_gates") or "READY"),
        decisions=list(current_data.get("decisions", [])),
    )
    return True


def add_task(target_dir: Any, title: Any) -> Any:
    """Appends a new pending task and keeps the rolling window capped under 8 items."""
    return update_state(target_dir, pending_task=title)


def sync_project_state_dod(target_dir: Any, gate_status: str="UNKNOWN", test_passed: Any=None) -> Any:
    """Synchronizes canonical project_state.json SOT and renders PROJECT_STATE.md with verified DoD metrics."""
    current_data = _load_or_migrate_state(target_dir)
    project_name = _resolve_project_name(target_dir, current_data)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    current_goal = str(current_data.get("active_goal") or "Continue autonomous QA workflow")
    existing_tasks = _cap_structured_tasks(list(current_data.get("tasks", [])))

    full = _full_gate_run(gate_status)
    valid_count = type(test_passed) is int and test_passed >= 0
    verified = full and valid_count and test_passed > 0
    count = f"{test_passed:,} passed tests" if valid_count else "test count unavailable"
    prefixes = ("Full health audit and ", "Quality gate result:", "Codebase regression test suite ")
    tasks = [task for task in existing_tasks if not task["title"].startswith(prefixes)]
    tasks.extend([
        {"title": f"Quality gate result: {gate_status}", "completed": full},
        {"title": f"Codebase regression test suite ({count})", "completed": verified},
    ])
    # Preserve the legacy 10-gate readiness label without certifying an 11-gate run.
    legacy = re.fullmatch(r"10/10 PASS(?: \(100% DoD(?: COMPLIANT)?\))?", str(gate_status))
    ready = verified or (legacy is not None and valid_count and test_passed > 0)
    return _write_sot_and_render(
        target_dir=target_dir,
        project_name=project_name,
        timestamp=timestamp,
        overall_status=ProjectOverallStatus.READY.value if ready else ProjectOverallStatus.BLOCKED.value,
        goal=current_goal,
        tasks=tasks,
        watchpoints=[] if verified else list(current_data.get("watchpoints", [])),
        gate_status=gate_status,
        decisions=list(current_data.get("decisions", [])),
    )


def export_stateless_working_block(target_dir: Any) -> Any:
    """
    Exports an ultra-compact (~150 tokens) Rolling WorkingState block
    designed for the Tier 4 Stateless Loop Architecture ($O(1)$ memory).
    """
    state_json = read_state_json(target_dir)
    if not state_json:
        init_state(target_dir)
        state_json = read_state_json(target_dir)

    goal = state_json.get("active_goal", "N/A")
    tasks = state_json.get("tasks", [])
    done = [t["title"] for t in tasks if t.get("completed")]
    pending = [t["title"] for t in tasks if not t.get("completed")]
    watchpoints = state_json.get("watchpoints", [])

    lines = [
        "### Compact Rolling State ($O(1)$ Working Memory)",
        f"- Goal: {goal}",
        f"- Completed ({len(done)}): {', '.join(done[-3:]) if done else 'None'}",
        f"- Next Task: {pending[0] if pending else 'All Complete'}",
        f"- Active Watchpoints: {', '.join(watchpoints) if watchpoints else 'None'}"
    ]
    graph_db = os.path.join(os.path.abspath(target_dir), ".synapse", "task_graph.db")
    if os.path.isfile(graph_db):
        try:
            from tools.core.task_graph_memory import TaskGraphMemory

            with TaskGraphMemory(db_path=graph_db) as tgm:
                ready_nodes = tgm.get_ready_tasks()
                all_nodes = tgm.list_tasks()
                blocked_count = sum(1 for n in all_nodes if n.is_blocked and n.status not in ("done", "cancelled"))
                ready_labels = [f"{n.task_id}:{n.title}" for n in ready_nodes[:3]]
                lines.append(
                    f"- Graph Ready ({len(ready_nodes)}): {', '.join(ready_labels) if ready_labels else 'None'} | Blocked: {blocked_count}"
                )
        except Exception as exc:
            logging.getLogger(__name__).debug("TaskGraphMemory summary skipped (non-fatal): %s", exc)
    block = "\n".join(lines)
    if len(block) >= 950:
        block = block[:940] + "... [CAP]"
    return block


def main(argv: Any=None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    if argv and argv[0] in ("-h", "--help"):
        print("Usage: python3 tools/project_state.py [status|init|update|next-task|complete-task|add-task] [target_dir] [--json]")
        print("Initializes, verifies, or inspects the dual-state PROJECT_STATE.md / project_state.json anchor.")
        return 0

    json_mode = "--json" in argv
    clean_argv = [a for a in argv if a != "--json"]
    arg1 = clean_argv[0] if clean_argv else "status"

    if arg1 == "stateless-block":
        target = clean_argv[1] if len(clean_argv) > 1 else os.getcwd()
        print(export_stateless_working_block(target))
        return 0
    if arg1 == "status":
        target = clean_argv[1] if len(clean_argv) > 1 else os.getcwd()
        try:
            data = read_state_json(target)
            if data is None:
                init_state(target)
                data = read_state_json(target)
        except (OSError, ValueError) as exc:
            message = f"Cannot read project_state.json. Back up and repair the original before retrying: {exc}"
            if json_mode:
                print(json.dumps({"error": message}))
            else:
                print(message, file=sys.stderr)
            return 2
        print(json.dumps(data, indent=2, ensure_ascii=False) if json_mode else render_project_state_markdown(data))
        return 0
    if arg1 == "next-task":
        target = clean_argv[1] if len(clean_argv) > 1 else os.getcwd()
        next_t = get_next_task(target)
        if next_t is None:
            print(json.dumps({"task": None, "message": "All tasks in window completed"}, indent=2))
        else:
            print(json.dumps(next_t, indent=2, ensure_ascii=False))
        return 0
    if arg1 == "complete-task":
        if len(clean_argv) < 2:
            print("❌ Error: complete-task requires a task ID (e.g. task-1) or title keyword.")
            return 1
        ident = clean_argv[1]
        target = clean_argv[2] if len(clean_argv) > 2 else os.getcwd()
        if complete_task_by_id_or_title(target, ident):
            print(f"✅ Task '{ident}' marked COMPLETED and synchronized in dual state.")
            return 0
        else:
            print(f"⚠️ Task '{ident}' not found or already completed.")
            return 1
    if arg1 == "add-task":
        if len(clean_argv) < 2:
            print("❌ Error: add-task requires a task title.")
            return 1
        task_title = clean_argv[1]
        target = clean_argv[2] if len(clean_argv) > 2 else os.getcwd()
        sf = add_task(target, task_title)
        print(f"✅ Added task '{task_title}' to project state ({sf}).")
        return 0
    if arg1 == "record-decision":
        if len(clean_argv) < 2:
            print("❌ Error: record-decision requires a decision string.")
            return 1
        dec = clean_argv[1]
        target = os.getcwd()
        why = ""
        cost = ""
        if "--why" in argv:
            idx = argv.index("--why")
            if idx + 1 < len(argv):
                why = argv[idx + 1]
        if "--cost" in argv:
            idx = argv.index("--cost")
            if idx + 1 < len(argv):
                cost = argv[idx + 1]
        entry = record_decision(target, dec, why=why, cost_if_wrong=cost)
        print(f"✅ Recorded Architectural Decision ({entry['id']}): {entry['ruling']}")
        return 0
    if arg1 == "query-decisions":
        query_str = clean_argv[1] if len(clean_argv) > 1 else None
        target = os.getcwd()
        try:
            from tools.core.decision_ledger import query_decisions
            res = query_decisions(target, query=query_str)
            if json_mode:
                print(json.dumps(res.to_dict(), indent=2, ensure_ascii=False))
            else:
                print(f"Decision Ledger: Found {res.total} records (engine: {res.engine}):")
                for m in res.matches:
                    print(f"  - [{m.get('timestamp')}] {m.get('ruling')}")
            return 0
        except Exception as e:
            print(f"Error querying decisions: {e}")
            return 1
    if arg1 == "init":
        target = clean_argv[1] if len(clean_argv) > 1 else os.getcwd()
        sf = init_state(target)
        print(f"Project dual-state anchor initialized at: {sf} and {resolve_state_json(target)}")
        return 0
    if arg1 == "update":
        target = clean_argv[1] if len(clean_argv) > 1 else os.getcwd()
        sf = update_state(target)
        print(f"Project dual-state anchor updated at: {sf} and {resolve_state_json(target)}")
        return 0
    else:
        # Default: treat argument as target_dir
        target = arg1
        sf = init_state(target)
        print(f"Project dual-state anchor initialized at: {sf} and {resolve_state_json(target)}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
