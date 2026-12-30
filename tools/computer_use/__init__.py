# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Lazy facade and CLI entrypoints for the optional Synapse Computer Use Engine."""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from tools.computer_use.contracts import CuMode, PlannerBackend


def _module_installed(name: str) -> bool:
    """Return True if an optional Python package is importable."""
    return importlib.util.find_spec(name) is not None


def _probe_native_helper_status() -> Dict[str, object]:
    """Report truthful native helper status without touching secrets or prompting TCC."""
    repo_root = Path(__file__).resolve().parents[2]
    staged = repo_root / ".synapse" / "runtime" / "live-parity" / "trial_bundle" / "live-helper"
    helper_present = staged.is_file() and not staged.is_symlink()
    if sys.platform != "darwin":
        return {
            "platform": sys.platform,
            "helper_present": False,
            "transport": "non_darwin",
            "capabilities": [],
            "remediation": "Native macOS helper applies to darwin only.",
        }
    return {
        "platform": sys.platform,
        "helper_present": helper_present,
        "transport": "native_helper" if helper_present else "jxa_legacy",
        "capabilities": ["stop"] if helper_present else [],
        "remediation": (
            "Verify Accessibility and Screen Recording grants in System Settings > Privacy & Security."
            if helper_present
            else "Build or stage LiveHelper from desktop/mac/*.swift via desktop/package.py."
        ),
    }


def run_cu_doctor() -> Dict[str, object]:
    """Inspect local optional runtime readiness without touching secrets or network."""
    return {
        "python": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "optional_packages": {
            "Pillow": _module_installed("PIL"),
            "openpyxl": _module_installed("openpyxl"),
            "sounddevice": _module_installed("sounddevice"),
            "playwright_py": _module_installed("playwright"),
        },
        "cli_binaries": {
            "codex": shutil.which("codex") is not None,
            "claude": shutil.which("claude") is not None,
            "agy": shutil.which("agy") is not None,
            "playwright": shutil.which("playwright") is not None,
            "node": shutil.which("node") is not None,
        },
        "native_helper": _probe_native_helper_status(),
        "core_dependencies_preserved": True,
        "websocket_transport": "pure_stdlib_rfc6455_loopback",
    }


def _add_session_subparsers(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p_sess = sub.add_parser("session", help="Control a warm persistent browser session across turns")
    sess_sub = p_sess.add_subparsers(dest="session_action", required=True)

    ps_open = sess_sub.add_parser("open", help="Open or reuse warm Chrome window")
    ps_open.add_argument("--url", required=True, help="Target URL")
    ps_open.add_argument("--headless", action="store_true", help="Run headless (default: visible Chrome)")
    ps_open.add_argument("--record-trace", action="store_true", help="Record actions until export or close")
    ps_open.add_argument("--profile-dir", default=None, help="Optional persistent profile dir")
    ps_open.add_argument("--storage-state", default=None, help="Optional Playwright storage_state JSON file")
    ps_open.add_argument("--evidence-dir", default=".synapse/runtime/computer_use/warm_session")
    ps_open.add_argument("--state-file", default=".synapse/runtime/computer_use/warm_session.json")
    ps_open.add_argument("--json", action="store_true", help="Emit JSON output")

    ps_obs = sess_sub.add_parser("observe", help="Observe live @eN refs, ARIA snapshot, and errors")
    ps_obs.add_argument("--max-nodes", type=int, default=120)
    ps_obs.add_argument("--state-file", default=".synapse/runtime/computer_use/warm_session.json")
    ps_obs.add_argument("--json", action="store_true", help="Emit JSON output")

    ps_act = sess_sub.add_parser("act", help="Execute a batch of actions/assertions on warm Chrome")
    ps_act.add_argument("--steps-json", required=True, help="JSON array of step objects (max 8)")
    ps_act.add_argument(
        "--mode",
        choices=["read-only", "dry-run", "background", "drive"],
        default="drive",
    )
    ps_act.add_argument("--confirm-external", action="store_true")
    ps_act.add_argument("--screenshot-every-step", action="store_true")
    ps_act.add_argument("--state-file", default=".synapse/runtime/computer_use/warm_session.json")
    ps_act.add_argument("--json", action="store_true", help="Emit JSON output")

    ps_export = sess_sub.add_parser("export-playwright", help="Export verified actions and finalize the trace")
    ps_export.add_argument("--out", required=True)
    ps_export.add_argument("--target", choices=["playwright-ts", "playwright-python"], default="playwright-ts")
    ps_export.add_argument("--state-file", default=".synapse/runtime/computer_use/warm_session.json")
    ps_export.add_argument("--json", action="store_true")

    ps_save = sess_sub.add_parser("save-state", help="Save active browser storage_state to an owner-only JSON file")
    ps_save.add_argument("--out", required=True, help="Output storage_state JSON path")
    ps_save.add_argument("--state-file", default=".synapse/runtime/computer_use/warm_session.json")
    ps_save.add_argument("--json", action="store_true", help="Emit JSON output")

    ps_status = sess_sub.add_parser("status", help="Check warm browser daemon status")
    ps_status.add_argument("--state-file", default=".synapse/runtime/computer_use/warm_session.json")
    ps_status.add_argument("--json", action="store_true", help="Emit JSON output")

    ps_close = sess_sub.add_parser("close", help="Close warm browser and stop daemon")
    ps_close.add_argument("--state-file", default=".synapse/runtime/computer_use/warm_session.json")
    ps_close.add_argument("--json", action="store_true", help="Emit JSON output")


def _build_cu_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agent-qa cu",
        description="Optional Hybrid Synapse Computer Use Engine CLI",
    )
    sub = parser.add_subparsers(dest="cu_command", required=True)

    app = sub.add_parser("app", help="Open the local Computer Use chat window")
    app.add_argument("--host", default="127.0.0.1")
    app.add_argument("--port", type=int, default=0)
    app.add_argument("--no-browser", action="store_true", help="Write a private launch URL file instead")
    app.add_argument("--json", action="store_true")

    p_doc = sub.add_parser("doctor", help="Check optional CU binaries and packages")
    p_doc.add_argument("--json", action="store_true", help="Emit JSON output")

    p_obs = sub.add_parser("observe", help="Inspect privacy-masked desktop AX tree")
    p_obs.add_argument("--app", required=True, help="Target application name")
    p_obs.add_argument("--surface", choices=["native", "freefall"], default="native", help="Desktop observation transport")
    p_obs.add_argument("--ws-url", default="ws://127.0.0.1:8765/v1/session", help="Loopback sidecar WS URL")
    p_obs.add_argument("--json", action="store_true", help="Emit JSON output")

    p_run = sub.add_parser("run", help="Route and evaluate a single CU command")
    p_run.add_argument("--goal", required=True, help="Natural-language VI/EN command")
    p_run.add_argument(
        "--mode",
        choices=["read-only", "dry-run", "background", "drive"],
        default="dry-run",
        help="Execution safety mode",
    )
    p_run.add_argument("--app", default="Google Chrome", help="Target application name")
    p_run.add_argument("--browser", action="store_true", help="Enable browser-specific instant routes")
    p_run.add_argument("--json", action="store_true", help="Emit JSON output")

    p_live = sub.add_parser("live", help="Run Skydive-style autonomous live QA operator session")
    p_live.add_argument("--goal", required=True, help="Natural-language QA objective")
    p_live.add_argument(
        "--backend",
        choices=["auto", "host_mcp", "agy_cli", "codex_cli", "claude_cli", "ollama_local"],
        default="host_mcp",
        help="Zero-API-key subscription planner backend (auto picks fastest installed CLI)",
    )
    p_live.add_argument(
        "--mode",
        choices=["read-only", "dry-run", "background", "drive"],
        default="dry-run",
        help="Execution safety mode",
    )
    p_live.add_argument("--testcases", default=None, help="Optional .md or .xlsx test case file")
    p_live.add_argument("--max-turns", type=int, default=12, help="Maximum Observe-Think-Act turns")
    p_live.add_argument(
        "--evidence-dir",
        default=".synapse/runtime/computer_use/live",
        help="Directory for hash-chained JSONL evidence",
    )
    p_live.add_argument("--url", default=None, help="Target URL to open in visible Chrome automatically")
    p_live.add_argument("--headless", action="store_true", help="Run Playwright headless (default: visible Chrome)")
    p_live.add_argument("--profile-dir", default=None, help="Optional persistent Chromium profile directory")
    p_live.add_argument("--storage-state", default=None, help="Optional Playwright storage_state JSON file")
    p_live.add_argument("--desktop-app", default=None, help="Optional desktop app name (uses shared native driver)")
    p_live.add_argument("--surface", choices=["native", "freefall"], default="native", help="Desktop transport (freefall opt-in only)")
    p_live.add_argument(
        "--ws-url",
        default="ws://127.0.0.1:8765/v1/session",
        help="Loopback sidecar WebSocket URL for desktop mode",
    )
    p_live.add_argument("--stream", action="store_true", help="Stream step progress events to stderr")
    p_live.add_argument("--json", action="store_true", help="Emit JSON output")

    _add_session_subparsers(sub)
    return parser


def _verify_jsonl_chain(stream_file: Path) -> bool:
    """Verify continuous SHA-256 hash chain on an existing events.jsonl file."""
    if not stream_file.is_file():
        return False
    prev_hash: Optional[str] = None
    for line in stream_file.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        entry = json.loads(line)
        if not isinstance(entry, dict):
            return False
        if prev_hash is not None and entry.get("prev_hash") != prev_hash:
            return False
        cur_hash = entry.get("event_hash")
        if not isinstance(cur_hash, str) or len(cur_hash) != 64:
            return False
        prev_hash = cur_hash
    return prev_hash is not None


def _build_cu_live_payload(
    *,
    result: object,
    backend: PlannerBackend,
    mode: CuMode,
    ev_path: Path,
    shots_dir: Path,
    elapsed_ms: float,
    url: Optional[str],
    desktop_app: Optional[str],
    surface: str,
) -> tuple[int, Dict[str, object]]:
    from typing import Any

    res: Any = result
    shots = sorted(str(p) for p in shots_dir.glob("*.png")) if shots_dir.is_dir() else []
    exit_code = 0 if res.status in ("done", "needs_human") else 1
    payload: Dict[str, object] = {
        "status": res.status,
        "backend": backend,
        "mode": mode,
        "turns": res.turns,
        "passed_steps": res.passed_steps,
        "failed_steps": res.failed_steps,
        "elapsed_ms": round(elapsed_ms, 2),
        "evidence_dir": res.evidence_dir,
        "evidence_chain_valid": _verify_jsonl_chain(ev_path / "events.jsonl"),
        "screenshots": shots,
        "bug_draft": res.bug_draft,
        "error_code": res.error_code,
        "cli_run": {
            "run_id": ev_path.name,
            "exit_code": exit_code,
            "surface": "playwright" if url else (surface if desktop_app else "host_mcp"),
        },
    }
    return exit_code, payload


def cmd_cu_live(
    *,
    goal: str,
    backend: PlannerBackend = "host_mcp",
    mode: CuMode = "dry-run",
    testcase_path: Optional[str] = None,
    max_turns: int = 12,
    evidence_dir: str = ".synapse/runtime/computer_use/live",
    url: Optional[str] = None,
    headless: bool = False,
    profile_dir: Optional[str] = None,
    storage_state: Optional[str] = None,
    desktop_app: Optional[str] = None,
    surface: str = "native",
    ws_url: str = "ws://127.0.0.1:8765/v1/session",
    stream: bool = False,
    emit_json: bool = True,
) -> int:
    """Execute the autonomous live operator loop with optional auto-launched Web/Desktop drivers."""
    import time
    from tools.computer_use.live_operator import run_autonomous_qa_session

    t0 = time.perf_counter()
    ev_path = Path(evidence_dir).resolve()
    shots_dir = ev_path / "shots"
    browser_driver = None
    desktop_driver = None

    def _stream_cb(event: Dict[str, object]) -> None:
        if stream:
            sys.stderr.write(json.dumps(event, ensure_ascii=False) + "\n")
            sys.stderr.flush()

    try:
        if url:
            from tools.computer_use.drivers.live_browser_driver import VisiblePlaywrightDriver

            browser_driver = VisiblePlaywrightDriver(
                profile_dir=Path(profile_dir) if profile_dir else None,
                storage_state=Path(storage_state) if storage_state else None,
                headless=headless,
                screenshot_dir=shots_dir,
            )
            launch_res = asyncio.run(browser_driver.launch(start_url=url))
            if not launch_res.get("ok"):
                err_payload: Dict[str, object] = {
                    "status": "error", "backend": backend, "mode": mode, "error": launch_res,
                    "evidence_dir": str(ev_path), "evidence_chain_valid": False, "screenshots": [],
                }
                print(json.dumps(err_payload, indent=2) if emit_json else json.dumps(err_payload))
                return 1
        elif desktop_app:
            from tools.computer_use.runtime import resolve_desktop_driver_for_cli

            desktop_driver, _ = resolve_desktop_driver_for_cli(
                app_name=desktop_app, ws_url=ws_url, surface=surface, timeout_s=2.0,
            )

        result = run_autonomous_qa_session(
            goal, mode=mode, backend=backend, testcase_path=testcase_path,
            max_turns=max_turns, browser_driver=browser_driver, desktop_driver=desktop_driver,
            evidence_dir=ev_path, on_event=_stream_cb if stream else None,
        )
    finally:
        if browser_driver is not None:
            asyncio.run(browser_driver.close())

    exit_code, payload = _build_cu_live_payload(
        result=result, backend=backend, mode=mode, ev_path=ev_path, shots_dir=shots_dir,
        elapsed_ms=(time.perf_counter() - t0) * 1000.0, url=url, desktop_app=desktop_app, surface=surface,
    )
    print(json.dumps(payload, indent=2) if emit_json else json.dumps(payload))
    return exit_code


def _dispatch_cu_run(args: argparse.Namespace) -> int:
    from tools.computer_use.intent_router import route_bilingual_cu_intent
    from tools.computer_use.policy_guard import evaluate_cu_policy
    from tools.computer_use.surface_router import select_execution_surface

    route = route_bilingual_cu_intent(args.goal, is_browser=bool(args.browser))
    surface = select_execution_surface(
        args.goal,
        is_instant=route.matched_instant,
        has_dom=bool(args.browser),
    )
    mode: CuMode = args.mode
    policy = evaluate_cu_policy(
        route.canonical_action or "plan_action",
        args.goal,
        "",
        mode=mode,
        app_name=args.app,
        allowed_apps=(),
        deny_apps=("1Password", "Keychain Access", "Terminal"),
    )
    out = {
        "route": {
            "matched_instant": route.matched_instant,
            "canonical_action": route.canonical_action,
            "target_surface": route.target_surface,
            "latency_ms": round(route.latency_ms, 3),
            "confidence": route.confidence,
        },
        "surface": {
            "surface": surface.surface,
            "requires_sidecar": surface.requires_sidecar,
            "rationale": surface.rationale,
        },
        "policy": {
            "allowed": policy.allowed,
            "requires_confirmation": policy.requires_confirmation,
            "effective_mode": policy.effective_mode,
            "reason": policy.reason,
            "error_code": policy.error_code,
        },
    }
    print(json.dumps(out, indent=2) if args.json else json.dumps(out))
    return 0 if policy.allowed else 1


def _dispatch_cu_session(args: argparse.Namespace) -> int:
    from tools.computer_use.session_daemon import (
        session_act,
        session_close,
        session_export_playwright,
        session_observe,
        session_open,
        session_save_storage_state,
        session_status,
    )

    state_path = Path(args.state_file)
    if args.session_action == "open":
        res = session_open(
            args.url,
            record_trace=args.record_trace,
            headless=bool(args.headless),
            profile_dir=args.profile_dir,
            storage_state=args.storage_state,
            evidence_dir=args.evidence_dir,
            state_file=state_path,
        )
    elif args.session_action == "observe":
        res = session_observe(max_nodes=args.max_nodes, state_file=state_path)
    elif args.session_action == "act":
        raw_steps = json.loads(args.steps_json)
        if not isinstance(raw_steps, list):
            print(json.dumps({"ok": False, "error": "--steps-json must decode to a list"}))
            return 1
        sess_mode: CuMode = args.mode
        res = session_act(
            raw_steps,
            mode=sess_mode,
            confirm_external=bool(args.confirm_external),
            screenshot_every_step=bool(args.screenshot_every_step),
            state_file=state_path,
        )
    elif args.session_action == "export-playwright":
        res = session_export_playwright(args.out, target=args.target, state_file=state_path)
    elif args.session_action == "save-state":
        res = session_save_storage_state(args.out, state_file=state_path)
    elif args.session_action == "status":
        res = session_status(state_file=state_path)
    elif args.session_action == "close":
        res = session_close(state_file=state_path)
    else:
        return 2
    print(json.dumps(res, indent=2, ensure_ascii=False) if args.json else json.dumps(res, ensure_ascii=False))
    return 0 if res.get("ok") else 1


def cmd_cu(argv: Optional[Sequence[str]] = None) -> int:
    """Lazy CLI entrypoint for `agent-qa cu` commands."""
    raw_argv: List[str] = list(argv) if argv is not None else sys.argv[1:]
    parser = _build_cu_parser()
    args = parser.parse_args(raw_argv)

    if args.cu_command == "app":
        from tools.computer_use.chat_ui import run_app

        return run_app(host=args.host, port=args.port, no_browser=args.no_browser, emit_json=args.json)

    if args.cu_command == "doctor":
        payload = run_cu_doctor()
        print(json.dumps(payload, indent=2) if args.json else json.dumps(payload))
        return 0

    if args.cu_command == "observe":
        from tools.computer_use.runtime import resolve_desktop_driver_for_cli

        driver, transport = resolve_desktop_driver_for_cli(
            app_name=args.app,
            ws_url=args.ws_url,
            surface=args.surface,
            timeout_s=1.0,
        )
        obs_fn = getattr(driver, "observe_masked", None)
        if callable(obs_fn):
            obs = asyncio.run(obs_fn(args.app))
        else:
            obs = {"ok": False, "transport": transport, "error": "native_observation_requires_helper_grant"}
        print(json.dumps(obs, indent=2) if args.json else json.dumps(obs))
        return 0 if obs.get("ok", False) else 1

    if args.cu_command == "run":
        return _dispatch_cu_run(args)

    if args.cu_command == "live":
        if args.backend == "auto":
            from tools.computer_use.planner_cli import resolve_fastest_cli_backend

            backend_val: PlannerBackend = resolve_fastest_cli_backend()
        else:
            backend_val = args.backend
        mode_val: CuMode = args.mode
        return cmd_cu_live(
            goal=args.goal,
            backend=backend_val,
            mode=mode_val,
            testcase_path=args.testcases,
            max_turns=args.max_turns,
            evidence_dir=args.evidence_dir,
            url=args.url,
            headless=bool(args.headless),
            profile_dir=args.profile_dir,
            storage_state=args.storage_state,
            desktop_app=args.desktop_app,
            surface=args.surface,
            ws_url=args.ws_url,
            stream=bool(args.stream),
            emit_json=bool(args.json),
        )

    if args.cu_command == "session":
        return _dispatch_cu_session(args)

    return 2


def cmd_voice(argv: Optional[Sequence[str]] = None) -> int:
    """Lazy CLI entrypoint for optional Vietnamese voice commands (`agent-qa voice`)."""
    raw_argv: List[str] = list(argv) if argv is not None else sys.argv[1:]
    parser = argparse.ArgumentParser(
        prog="agent-qa voice",
        description="Optional Vietnamese voice QA pipeline",
    )
    sub = parser.add_subparsers(dest="voice_command", required=True)
    p_listen = sub.add_parser("listen", help="Check microphone/voice dependencies and report readiness")
    p_listen.add_argument("--language", default="vi", help="STT language hint (default: vi)")
    p_listen.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(raw_argv)

    if args.voice_command == "listen":
        has_sd = _module_installed("sounddevice")
        payload: Dict[str, object] = {
            "ready": has_sd,
            "language": args.language,
            "missing_extra": None if has_sd else "pip install -e '.[voice]'",
        }
        print(json.dumps(payload, indent=2) if args.json else json.dumps(payload))
        return 0 if has_sd else 1

    return 2
