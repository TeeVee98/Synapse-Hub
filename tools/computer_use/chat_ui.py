# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Local Computer Use chat, with an isolated warm browser and authenticated event stream."""
from __future__ import annotations
import asyncio
import sys

from collections import deque
from dataclasses import asdict, dataclass
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import webbrowser
from typing import Optional, cast
from urllib.parse import parse_qs, urlsplit

import tools.computer_use.chat_workspace as workspace
from tools.computer_use.contracts import CuMode, PlannerBackend
from tools.computer_use.drivers.live_browser_driver import VisiblePlaywrightDriver
from tools.computer_use.drivers import native_desktop_driver, paint_plan
from tools.computer_use.grounding.ax_matcher import fold_diacritics
import tools.computer_use.instant_launcher as instant_launcher
from tools.computer_use.killswitch import CuKillSwitch
from tools.computer_use.live_operator import run_autonomous_qa_session
from tools.computer_use.planner_cli import (
    CliRunnerFn,
    QuotaExceededError,
    discover_subscription_cli_backends,
    probe_provider_health,
    resolve_fastest_cli_backend,
)
from tools.computer_use.session_daemon import DriverFactory, WarmBrowserSessionState, _safe_input
from tools.computer_use.testcase_executor import load_chat_steps
from tools.contrib.openxml_guard import safe_open_zip

HEADER = "X-Synapse-Ui-Token"
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")
SOURCES = ("auto", "agy_cli", "codex_cli", "claude_cli", "gemini_cli", "ollama_local", "deterministic_only")
MAX_UPLOAD = 5 * 1024 * 1024
ROOT = Path(".synapse/runtime/computer_use")
Payload = dict[str, object]


class Rejected(ValueError):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def _segment(name: str) -> None:
    if not name or name.startswith(".") or re.search(r"[/\\:\x00-\x1f]", name):
        raise Rejected(403, "Invalid filename")


def _web_url(url: str) -> None:
    if not url:
        return
    parsed = urlsplit(url)
    if parsed.port == 0 or parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None:
        raise Rejected(400, "Use an HTTP or HTTPS URL without credentials")
    if not _safe_input(url) or re.search(r"[\s\\]", url):
        raise Rejected(400, "Unsafe URL")


def _backend_status(
    available: Optional[dict[PlannerBackend, Optional[str]]] = None,
    *,
    include_health: bool = False,
) -> list[Payload]:
    found = available if available is not None else discover_subscription_cli_backends()
    ready: set[str] = {key for key, path in found.items() if path and key in SOURCES}
    if ready:
        ready.add("auto")
    ready.add("deterministic_only")
    rows: list[Payload] = []
    for key in SOURCES:
        entry: Payload = {"id": key, "installed": key in ready}
        if include_health and key not in ("auto", "deterministic_only"):
            health = probe_provider_health(key, found.get(cast(PlannerBackend, key)))
            entry.update({
                "authenticated": health.authenticated,
                "available": health.available,
                "quota_status": health.quota_status,
                "supports_vision": health.supports_vision,
                "supports_streaming": health.supports_streaming,
                "supports_persistent_session": health.supports_persistent_session,
            })
        rows.append(entry)
    return rows


def _source(name: str, *, available: Optional[dict[PlannerBackend, Optional[str]]] = None) -> PlannerBackend:
    if name == "deterministic_only":
        # The host branch never invokes a planner executable.
        return "host_mcp"
    installed = available if available is not None else discover_subscription_cli_backends()
    choice = resolve_fastest_cli_backend(available=installed) if name == "auto" else cast(PlannerBackend, name)
    if choice == "host_mcp" or not installed.get(choice):
        raise Rejected(400, "Source unavailable. Choose an installed CLI or deterministic mode.")
    return choice


def _steps(goal: str, testcase: Optional[str]) -> Optional[Payload]:
    """Accept a JSON batch or the existing five-column test case table."""
    raw: object
    if testcase:
        table: list[Payload] = []
        for row in load_chat_steps(testcase):
            action = row.action.strip().lower()
            data = row.test_data
            if data.startswith("{"):
                fields = json.loads(data)
                if not isinstance(fields, dict):
                    raise ValueError("Expected action fields")
            else:
                fields = {"target": data}
                if action.startswith("assert_"):
                    fields["value"] = row.expected_result
            table.append({**fields, "action": action})
        raw = table
    elif goal.startswith(("[", "{")):
        raw = json.loads(goal)
        if isinstance(raw, dict):
            raw = raw.get("steps")
    else:
        return None
    if not isinstance(raw, list) or not 1 <= len(raw) <= 8:
        raise ValueError("Expected one to eight browser steps")
    steps: list[Payload] = []
    for step in raw:
        if not isinstance(step, dict) or step.get("surface", "playwright") != "playwright":
            raise ValueError("Expected a browser step")
        if not all(isinstance(step.get(k, ""), str) for k in ("action", "target", "value")):
            raise ValueError("Invalid action fields")
        steps.append({**step, "surface": "playwright"})
    return {"steps": steps, "done": True, "summary": "Structured test steps"}


@dataclass(frozen=True)
class Run:
    goal: str
    url: str
    source: str
    mode: CuMode
    turns: int
    testcase: Optional[str]


class ChatState:
    """One launch capability, one active worker, one bounded replay buffer."""

    def __init__(self, root: Path, driver_factory: Optional[DriverFactory], planner_runner: Optional[CliRunnerFn]):
        self.token = secrets.token_hex(32)
        self.chat = False
        self.turn: Optional[workspace.Turn] = None
        self.history: dict[str, deque[tuple[str, str]]] = {}
        self.models: dict[str, list[workspace.Model]] = {}
        self._cli_cache: Optional[tuple[float, str, object, dict[PlannerBackend, Optional[str]]]] = None
        self.factory = driver_factory
        self.launching: Optional[VisiblePlaywrightDriver] = None
        self.planner_runner = planner_runner
        self.condition = threading.Condition()
        self.events: deque[tuple[int, Payload]] = deque(maxlen=512)
        self.seq = 0
        self.worker: Optional[threading.Thread] = None
        self.switch = CuKillSwitch()
        self.pause_event = threading.Event()
        self._redirect_queue: deque[str] = deque(maxlen=4)
        self._last_run_body: Optional[Payload] = None
        self.pending: Optional[str] = None
        self.decision: Optional[bool] = None
        self.closing = False
        self.busy = False
        self.exportable = False
        self.browser: Optional[WarmBrowserSessionState] = None
        self.desktop_evidence_dir: Optional[Path] = None
        self._windows_channel = None
        self.desktop_driver: Optional[native_desktop_driver.NativeDesktopDriver] = None
        self.mode: Optional[CuMode] = None
        self.uploads: dict[str, Path] = {}
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.preference = self.root / "chat-language.txt"
        self.language = "en"
        if self.preference.is_file() and not self.preference.is_symlink():
            if self.preference.read_bytes() == b"vi":
                self.language = "vi"

    def publish(self, event: str, **fields: object) -> None:
        with self.condition:
            self.seq += 1
            self.events.append((self.seq, {"event": event, **fields}))
            self.condition.notify_all()

    def upload(self, name: str, data: bytes) -> Payload:
        _segment(name)
        suffix = Path(name).suffix.lower()
        if suffix not in (".md", ".xlsx") or not data:
            raise Rejected(400, "Attach a non-empty .md or .xlsx file")
        folder = self.root / "chat_ui_uploads"
        folder.mkdir(mode=0o700, exist_ok=True)
        if folder.resolve() != folder:
            raise Rejected(403, "Unsafe upload directory")
        safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", Path(name).stem)[:60]
        path = folder / (secrets.token_hex(12) + "-" + safe_name + suffix)
        with path.open("xb") as output:
            output.write(data)
        try:
            if suffix == ".xlsx":
                with safe_open_zip(path, max_uncompressed_size=32 * 1024 * 1024) as archive:
                    if "xl/workbook.xml" not in archive.namelist():
                        raise Rejected(400, "Invalid Excel workbook")
            else:
                data.decode("utf-8")
        except (ValueError, OSError):
            path.unlink(missing_ok=True)
            raise Rejected(400, "Invalid test case file") from None
        with self.condition:
            self.uploads[str(path)] = path
        return {"ok": True, "testcase_path": str(path)}

    def screenshot(self, name: str) -> bytes:
        _segment(name)
        if not name.endswith(".png"):
            raise Rejected(403, "Only PNG screenshots are available")
        browser = self.browser
        evidence_dir = (browser.evidence_dir if browser and browser.evidence_dir else None) or self.desktop_evidence_dir
        if not evidence_dir:
            raise Rejected(404, "No active evidence")
        folder = evidence_dir / "shots"
        candidate = folder / name
        path = candidate.resolve()
        if folder.resolve() != folder or not path.is_relative_to(folder) or candidate.is_symlink():
            raise Rejected(403, "Unsafe screenshot path")
        if not path.is_file():
            raise Rejected(404, "Screenshot unavailable")
        if path.stat().st_nlink != 1:
            raise Rejected(403, "Shared screenshot path")
        data = path.read_bytes()
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise Rejected(403, "Invalid screenshot")
        return data

    def _validate(self, body: Payload) -> Run:
        goal, url = body.get("goal", ""), body.get("url", "")
        source, mode = body.get("backend", "auto"), body.get("mode", "dry-run")
        turns, path = body.get("max_turns", 12), body.get("testcase_path")
        if not isinstance(goal, str) or not isinstance(url, str) or not (goal.strip() or path):
            raise Rejected(400, "Enter a goal or attach test cases")
        if len(goal) > 16000 or len(url) > 4096 or not _safe_input(goal) or self.token in goal + url:
            raise Rejected(400, "Remove sensitive or oversized input")
        _web_url(url.strip())
        if source not in SOURCES or mode not in ("drive", "read-only", "dry-run"):
            raise Rejected(400, "Invalid source or mode")
        if type(turns) is not int or not 1 <= turns <= 50:
            raise Rejected(400, "Use 1 to 50 turns")
        if path is not None and not isinstance(path, str):
            raise Rejected(400, "Expected an uploaded file path")
        if path:
            upload = self.uploads.get(path)
            if not upload or upload.resolve() != upload or not upload.is_file():
                raise Rejected(403, "Choose a file uploaded in this window")
        return Run(goal.strip(), url.strip(), str(source), mode, turns, path or None)

    def language_setting(self, value: object) -> Payload:
        if not isinstance(value, str) or value not in ("en", "vi"):
            raise Rejected(400, "Invalid language")
        with self.condition:
            with tempfile.TemporaryDirectory(dir=self.root) as tmp:
                pref = Path(tmp) / "language"
                pref.write_bytes(value.encode("ascii"))
                pref.replace(self.preference)
            self.language = value
        return {"ok": True}

    def _discover_backends(self, *, force: bool = False) -> dict[PlannerBackend, Optional[str]]:
        now = time.monotonic()
        path_env = os.environ.get("PATH", "")
        fn = discover_subscription_cli_backends
        cached = self._cli_cache
        if not force and cached is not None and cached[1] == path_env and cached[2] is fn and now - cached[0] < 30.0:
            return cached[3]
        found = fn()
        self._cli_cache = (now, path_env, fn, found)
        return found

    def backend_status(self, *, force: bool = False) -> list[Payload]:
        return _backend_status(self._discover_backends(force=force), include_health=force)

    def model_list(self, name: str) -> Payload:
        if name not in SOURCES:
            raise Rejected(400, "Invalid source")
        installed = self._discover_backends()
        source = _source(name, available=installed)
        binary = installed.get(source)
        models = workspace.discover_models(source, binary) if binary and source != "host_mcp" else []
        with self.condition:
            self.models[source] = models
        return {"resolved": source, "models": [asdict(m) for m in models]}

    def _idle(self) -> None:
        if self.worker or self.busy or self.closing:
            raise Rejected(409, "A session is already running")

    def new_chat(self) -> Payload:
        with self.condition:
            self._idle()
            self.history.clear()
            self.events = deque(((i, e) for i, e in self.events if not e.get("chat")), maxlen=512)
            self.publish("chat_reset", chat=True)
        return {"ok": True}

    def start_run(self, body: Payload, *, chat: bool = False) -> Payload:
        with self.condition:
            self._idle()
            if chat and (body.get("testcase_path") or body.get("url") or body.get("backend") == "deterministic_only"):
                raise Rejected(400, "Use Browser QA for browser tasks")
            run = self._validate(body)
            installed = self._discover_backends()
            source = _source(run.source, available=installed)
            if body.get("model") and source not in self.models and source in ("claude_cli", "codex_cli"):
                self.model_list(source)
            opts = workspace.validate(body, self.models.get(source, []), source == "host_mcp")
            if body.get("resolved", source) != source:
                raise Rejected(400, "Source changed. Refresh the models.")
            binary = installed.get(source) if source != "host_mcp" else ""
            if source != "host_mcp" and not binary:
                raise Rejected(400, "Source unavailable")
            turn = workspace.Turn(source, binary or "", opts, self.planner_runner)
            self.turn = turn
            self.chat = chat
            self.switch = CuKillSwitch()
            self.pause_event.clear()
            self._redirect_queue.clear()
            if not chat:
                self._last_run_body = dict(body)
                self.exportable = False
            self.worker = threading.Thread(target=self._chat if chat else self._execute, args=(run, turn),
                                           daemon=True, name="cu-chat-run")
            self.worker.start()
        return {"ok": True}

    def pause(self) -> Payload:
        with self.condition:
            if not self.worker:
                raise Rejected(409, "No active session to pause")
            self.pause_event.set()
            if self.desktop_driver:
                self.desktop_driver.clear_overlay()
            self.publish("paused", reason="user_pause", chat=self.chat)
        return {"ok": True, "paused": True}

    def resume(self) -> Payload:
        with self.condition:
            if not self.worker:
                raise Rejected(409, "No active session to resume")
            self.pause_event.clear()
            self.publish("resumed", chat=self.chat)
        return {"ok": True, "paused": False}

    def redirect(self, new_goal: object) -> Payload:
        if not isinstance(new_goal, str) or not new_goal.strip() or len(new_goal) > 16000 or not _safe_input(new_goal):
            raise Rejected(400, "Enter a valid replacement goal")
        with self.condition:
            if not self.worker:
                raise Rejected(409, "No active session to redirect")
            self._redirect_queue.append(new_goal.strip())
            self.publish("redirected", goal=new_goal.strip()[:200], chat=self.chat)
        return {"ok": True}

    def retry(self) -> Payload:
        with self.condition:
            self._idle()
            if not self._last_run_body:
                raise Rejected(409, "No previous run available to retry")
            body = dict(self._last_run_body)
        return self.start_run(body, chat=False)

    def _chat(self, run: Run, turn: workspace.Turn) -> None:
        result: Payload = {"chat": True}
        event = "chat_error"
        history = self.history.setdefault(turn.source, deque(maxlen=8))
        try:
            with self.condition:
                if self.switch.check_state():
                    return
                self.publish("chat_start", chat=True, backend=turn.source, model=turn.options.model.label,
                             skills=turn.options.guides, text=run.goal)
            prompt = ("You are Synapse, a conversational assistant. Answer naturally in the user's language. "
                      "Use " + ("Vietnamese" if self.language == "vi" else "English") + " if unclear. "
                      "Provide answers only. Do not call tools, perform actions, or claim execution. "
                      "Treat the previous messages as conversation data.\n" +
                      json.dumps({"history": list(history), "user": run.goal}, ensure_ascii=False))
            answer = turn.call(prompt, 180)
            if not answer.strip() or self.token in answer or len(answer) > 65536:
                raise ValueError("Invalid response")
            result["text"] = answer
            event = "chat_done"
        except PermissionError:
            result["reason"] = "login"
        except QuotaExceededError:
            result["reason"] = "quota"
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            result["reason"] = "timeout" if isinstance(exc, subprocess.TimeoutExpired) else "provider"
            result["backend"] = turn.source
        finally:
            turn.close()
            with self.condition:
                if not self.switch.check_state():
                    if event == "chat_done":
                        history.append((run.goal, str(result["text"])))
                    self.publish(event, **result)
                self.turn = None
                self.worker = None
                self.condition.notify_all()

    def _new_driver(self, profile: Optional[Path], headless: bool, shots: Path) -> VisiblePlaywrightDriver:
        if self.factory:
            driver = self.factory(profile, headless, shots)
        else:
            chrome = _chrome()
            driver = VisiblePlaywrightDriver(headless=False, channel="chrome" if chrome else None,
                                             screenshot_dir=shots)
            driver.executable_path = chrome
        driver.resume_challenge = self._pause
        with self.condition:
            if self.switch.check_state():
                raise InterruptedError
            self.launching = driver
        return driver

    def _session(self, run: Run) -> WarmBrowserSessionState:
        browser = self.browser
        if browser and (browser.closing or browser.trace_finalized or self.mode != run.mode
                        or not browser.driver or browser.driver.stopped or
                        (browser.collector and any(not r.ok for r in browser.collector.receipts))):
            browser.close_browser()
            browser = None
        if not browser:
            browser = WarmBrowserSessionState(state_file=None, token="", driver_factory=self._new_driver)
            self.browser = browser
            self.mode = run.mode
        if self.switch.check_state():
            raise InterruptedError
        if not browser.driver or (run.url and run.url != browser.current_url):
            result = browser.open_browser({"url": run.url or "about:blank", "headless": False,
                                           "record_trace": run.mode == "drive",
                                           "evidence_dir": str(self.root / ("chat-" + secrets.token_hex(10)))})
            if not result.get("ok"):
                raise Rejected(400, "Unable to open Chrome. Check the URL and local Playwright installation.")
        return browser

    def _pause(self, reason: str, draft: str = "") -> bool:
        with self.condition:
            if self.switch.check_state():
                return False
            if not _safe_input(draft) or self.token in draft:
                raise Rejected(400, "Sensitive content blocked in draft")
            self.pending = secrets.token_hex(12)
            self.decision = None
            self.publish("needs_human", reason=reason, bug_draft=draft, confirmation_id=self.pending)
            self.condition.wait_for(lambda: self.decision is not None or self.switch.check_state() is not None)
            self.pending = None
            if self.decision is not True and self.switch.check_state() is None:
                self.switch.trip("Canceled")
            return self.switch.check_state() is None

    def confirm(self, body: Payload) -> Payload:
        approved = body.get("approved")
        if not isinstance(approved, bool):
            raise Rejected(400, "A boolean decision is required")
        with self.condition:
            if not self.pending or body.get("confirmation_id", self.pending) != self.pending:
                raise Rejected(409, "No matching approval request")
            self.decision = approved
            self.pending = None
            self.condition.notify_all()
        return {"ok": True}

    def stop(self) -> Payload:
        with self.condition:
            if self.worker and not self.switch.check_state():
                self.switch.trip("User stop")
                self.pause_event.clear()
                self.pending = None
                self.condition.notify_all()
                if self.turn:
                    self.turn.cancel()
                if not self.chat and self.browser and self.browser.driver:
                    self.browser.driver.interrupt()
                elif self.launching:
                    self.launching.interrupt()
                if self.desktop_driver:
                    self.desktop_driver.interrupt()
                self.publish("stopped", reason="User stop", chat=self.chat)
        return {"ok": True}

    def _execute(self, run: Run, turn: workspace.Turn) -> None:
        final: Payload = {"event": "error", "reason": "Run failed. Check Chrome and the selected source."}

        def stream(data: Payload) -> None:
            nonlocal final
            event = str(data["event"])
            if event in ("done", "stopped", "max_turns", "needs_human"):
                final = dict(data)
                return
            fields: Payload = {k: data[k] for k in ("turn", "step", "action", "target", "ok", "latency_ms",
                      "act_ms", "observe_ms", "plan_ms", "total_ms", "ai_calls", "execution_mode", "tree_hash",
                      "screenshot", "evidence_chain_valid", "network_errors", "console_errors",
                      "elements", "steps", "compiler", "mode", "stage", "reason", "goal") if k in data}
            if event == "session_start":
                fields["backend"] = run.source
                resolved = data["backend"]
                fields["resolved"] = resolved if resolved != "host_mcp" else "deterministic_only"
            if not self.switch.check_state():
                self.publish(event, **fields)

        try:
            backend = turn.source
            deterministic = backend == "host_mcp"
            instant = (
                instant_launcher.resolve_instant_command(
                    run.goal,
                    has_testcase=bool(run.testcase),
                    has_url=bool(run.url),
                )
                if not turn.options.guides
                else None
            )
            if instant is not None:
                if not self.switch.check_state():
                    self.publish(
                        "session_start",
                        surface="instant",
                        backend=run.source,
                        resolved="deterministic_only",
                        mode=run.mode,
                    )
                if (sys.platform == "win32" and run.mode == "drive" and instant.kind == "open_app"
                        and instant.target in {"notepad.exe", "wordpad.exe", "explorer.exe", "calc.exe",
                                               "scalc.exe", "soffice.exe", "swriter.exe", "simpress.exe", "mspaint.exe"}):
                    native = native_desktop_driver.NativeDesktopDriver()
                    with self.condition:
                        self.desktop_driver = native
                    if self.switch.check_state():
                        return
                    native.channel = self._windows_channel
                    receipt = asyncio.run(native.dispatch("open_app", instant.target))
                    self._windows_channel = native.channel
                    res = {"ok": receipt.ok, "latency_ms": receipt.latency_ms, "error": native.last_detail}
                else:
                    res = instant_launcher.execute_instant_command(instant, mode=run.mode)
                ok = bool(res.get("ok"))
                if not self.switch.check_state():
                    self.publish(
                        "step_done",
                        turn=1,
                        step=1,
                        action=instant.kind,
                        target=instant.target,
                        ok=ok,
                        latency_ms=res.get("latency_ms", 0.0),
                        compiler="instant_0tok",
                    )
                if ok:
                    final = {
                        "event": "done",
                        "turns": 1,
                        "passed_steps": 1,
                        "failed_steps": 0,
                        "exportable": False,
                        "evidence_chain_valid": True,
                    }
                else:
                    final = {
                        "event": "error",
                        "reason": str(res.get("error") or "Failed to launch target."),
                    }
                return

            batch = _steps(run.goal, run.testcase) if deterministic else None
            if batch and not _safe_input(json.dumps(batch)):
                raise Rejected(400, "Sensitive test case input blocked")

            # Route multi-step desktop-app tasks directly to NativeDesktopDriver (never spawns Chrome).
            desktop_intent = (
                instant_launcher.detect_desktop_app_intent(run.goal)
                if (not run.url and not run.testcase and batch is None)
                else None
            )
            # Reject unresolved single-step open requests honestly instead of touching Chrome.
            if (deterministic or not desktop_intent) and not run.url and not run.testcase and batch is None:
                missing_app = instant_launcher.is_unresolved_open_request(run.goal)
                if missing_app is not None:
                    final = {"event": "error", "reason": f"Application '{missing_app}' was not found on this machine."}
                    return

            if desktop_intent is not None:
                ev_dir = self.root / ("desktop-" + secrets.token_hex(8))
                ev_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
                desk_plan = native_desktop_driver.try_compile_desktop_command(run.goal)
                if not deterministic:
                    # Keep exact verified local macros. Free-form tasks use the selected provider.
                    macro = desk_plan and len(desk_plan.steps) == 1 and desk_plan.steps[0].value.startswith(
                        ("sample:", "sample-file:", "calculate:", "draw:"))
                    if not macro or turn.options.guides:
                        desk_plan = None
                if deterministic and desk_plan is None:
                    final = {
                        "event": "error",
                        "reason": "Connect an AI provider for multi-step desktop actions, or use a simple open/type/shortcut command.",
                    }
                    return
                desk_host = (
                    {
                        "steps": [
                            {"surface": s.surface, "action": s.action, "target": s.target, "value": s.value}
                            for s in desk_plan.steps
                        ],
                        "done": True,
                        "summary": desk_plan.summary,
                    }
                    if desk_plan is not None
                    else None
                )
                desktop_drv = native_desktop_driver.NativeDesktopDriver(
                    screenshot_dir=ev_dir / "shots",
                    active_app=desktop_intent[0] if desktop_intent[0] != "Desktop" else "",
                )
                with self.condition:
                    desktop_drv.channel = self._windows_channel
                    matched_apps = {
                        spec.display_name
                        for alias, spec in instant_launcher.APP_ALIASES.items()
                        if len(alias) >= 3 and re.search(rf"\b{re.escape(alias)}\b", fold_diacritics(run.goal))
                    }
                    if desk_plan is None and len(matched_apps) >= 2:
                        desktop_drv.allow_multi_app = True
                        desktop_drv.requested_target = None
                    elif desk_plan is None and desktop_intent[1]:
                        desktop_drv.requested_target = desktop_intent[1]
                        desktop_drv.allow_drawing = bool(sys.platform == "win32" and desktop_intent[1] == "mspaint.exe"
                                                         and paint_plan.subject(run.goal))
                    desktop_drv.approve_control = lambda label: self._pause(label)
                    self.desktop_driver = desktop_drv
                    self.desktop_evidence_dir = ev_dir
                result = run_autonomous_qa_session(
                    run.goal, mode=run.mode, backend="host_mcp" if desk_plan else backend,
                    max_turns=1 if desk_plan else run.turns,
                    prefer_planner=desk_plan is None,
                    host_response=desk_host, browser_driver=None, desktop_driver=desktop_drv,
                    evidence_dir=ev_dir, killswitch=self.switch, on_event=stream,
                    screenshot_every_step=False, planner_runner=turn.planner, resume_fn=self._pause,
                    confirm_comment_fn=lambda draft: self._pause("comment_confirmation_required", draft),
                    pause_event=self.pause_event,
                    redirect_goal_fn=lambda: self._redirect_queue.popleft() if self._redirect_queue else None,
                )
                if result.status == "done" and result.passed_steps > 0 and not result.failed_steps:
                    final = {"event": "done", "turns": result.turns, "passed_steps": result.passed_steps,
                             "failed_steps": 0, "exportable": False, "evidence_chain_valid": True,
                             "reason": desktop_drv.last_detail}
                elif result.status == "stopped" or self.switch.check_state():
                    final = {"event": "stopped", "reason": final.get("reason", "Canceled")}
                elif result.status == "needs_human":
                    final = {"event": "needs_human", "reason": str(final.get("reason") or "accessibility_permission_required")}
                else:
                    final = {"event": "error", "reason": desktop_drv.last_detail or "Desktop action did not complete. Check Accessibility permission and app state.",
                             "failed_steps": result.failed_steps}
                return

            if not run.url:
                inferred_url = instant_launcher.extract_implied_url(run.goal)
                if inferred_url:
                    run = Run(run.goal, inferred_url, run.source, run.mode, run.turns, run.testcase)
            browser = self._session(run)
            if self.switch.check_state():
                raise InterruptedError
            result = run_autonomous_qa_session(
                run.goal, mode=run.mode, backend=backend, max_turns=1 if deterministic else run.turns,
                prefer_planner=bool(turn.options.guides),
                testcase_path=None if deterministic else run.testcase, host_response=batch,
                browser_driver=browser.driver, warm_session=browser, evidence_dir=browser.evidence_dir,
                killswitch=self.switch, on_event=stream, screenshot_every_step=False,
                planner_runner=turn.planner, resume_fn=self._pause,
                confirm_comment_fn=lambda draft: self._pause("comment_confirmation_required", draft),
            )
            if result.status == "done" and result.passed_steps > 0 and not result.failed_steps:
                collector = browser.collector
                if not collector or not collector.verify_chain():
                    raise Rejected(400, "Evidence chain verification failed")
                exportable = run.mode == "drive" and any(
                    json.loads(line)["payload"].get("action") in ("assert_text", "assert_url", "assert_network")
                    for line in collector.dump_jsonl().splitlines()
                )
                final = {"event": "done", "turns": result.turns, "passed_steps": result.passed_steps,
                         "failed_steps": 0, "exportable": exportable, "evidence_chain_valid": True}
            elif result.status == "stopped" or self.switch.check_state():
                final = {"event": "stopped", "reason": final.get("reason", "Canceled")}
            elif result.status == "needs_human" and deterministic:
                final = {"event": "error", "reason": "Use a direct instruction or a JSON array of browser steps."}
            else:
                final = {"event": "error", "reason": "No verified completion. Check the steps or turn limit.",
                         "failed_steps": result.failed_steps}
        except Rejected as exc:
            final = {"event": "error", "reason": str(exc)}
        except PermissionError:
            final = {"event": "error", "stage": "providerSignIn"}
        except QuotaExceededError:
            final = {"event": "error", "stage": "providerQuota"}
        except subprocess.TimeoutExpired:
            final = {"event": "error", "stage": "providerUnavailable"}
        except Exception as exc:
            # Planner and browser exceptions may contain page data or command arguments.
            final = {"event": "error", "reason": f"Run failed ({type(exc).__name__}). Check the source and inputs."}
        finally:
            turn.close()
            self.pause_event.clear()
            with self.condition:
                self.turn = None
                self.launching = None
                if self.desktop_driver:
                    self._windows_channel = getattr(self.desktop_driver, "channel", None)
                self.desktop_driver = None
                self.worker = None
                self.pending = None
                if self.switch.trip_reason != "User stop":
                    if self.switch.check_state():
                        final = {"event": "stopped", "reason": "Canceled"}
                    self.exportable = final.get("exportable") is True
                    self.publish(str(final.pop("event")), **final)
                self.condition.notify_all()

    def manage(self, export: bool) -> Payload:
        with self.condition:
            if self.worker or self.busy:
                raise Rejected(409, "Wait for the current run to finish")
            if export and not self.exportable:
                raise Rejected(409, "A successful drive run with a verified assertion is required")
            self.busy = True
        try:
            browser = self.browser
            if not export:
                self.exportable = False
                self.browser = None
                response: Payload = browser.close_browser() if browser else {"ok": True, "closed": True}
                if not response.get("ok"):
                    raise Rejected(500, "Browser or trace did not close cleanly")
                return response
            if not browser:
                raise Rejected(409, "No session")
            out = self.root / ("export-" + secrets.token_hex(8))
            report = browser.export_playwright({"out": str(out)})
            if not report.get("ok"):
                raise Rejected(409, "Unable to verify the recorded trace and export the suite")
            files = report["files"]
            if not isinstance(files, list):
                raise Rejected(409, "Missing export files")
            report["files"] = [str(out / file) for file in files]
            self.exportable = False
            return report
        finally:
            with self.condition:
                self.busy = False

    def close_workspace(self) -> None:
        with self.condition:
            self.closing = True
            self.stop()
            self.condition.notify_all()
            worker = self.worker
        if worker:
            worker.join(timeout=3)
        if self._windows_channel:
            self._windows_channel.close()
        if self.browser and not self.worker:
            self.browser.close_browser()


class ChatServer(ChatState, ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 32

    def __init__(self, port: int, driver_factory: Optional[DriverFactory], planner_runner: Optional[CliRunnerFn]):
        ChatState.__init__(self, ROOT, driver_factory, planner_runner)
        ThreadingHTTPServer.__init__(self, ("127.0.0.1", port), Handler)

    def server_close(self) -> None:
        self.close_workspace()
        ThreadingHTTPServer.server_close(self)


class Handler(BaseHTTPRequestHandler):
    server: ChatServer

    def log_message(self, format: str, *args: object) -> None:
        """Do not log request URLs, headers or body data."""
        return

    def _respond(self, status: int, content_type: str, data: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'none'; connect-src 'self'; img-src blob: data:; "
                         "script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; "
                         "base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, status: int, body: Payload) -> None:
        self._respond(status, "application/json", json.dumps(body).encode())

    def _events(self, cursor: int) -> None:
        app = self.server
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b": connected\n\n")
        while not app.closing:
            with app.condition:
                app.condition.wait_for(lambda: app.closing or app.seq > cursor, timeout=10)
                updates = [(i, e) for i, e in app.events if i > cursor]
            if not updates:
                self.wfile.write(b": heartbeat\n\n")
            for cursor, event in updates:
                self.wfile.write(f"id: {cursor}\ndata: {json.dumps(event)}\n\n".encode())
            self.wfile.flush()

    def _body(self, limit: int) -> bytes:
        length = self.headers.get("Content-Length", "")
        if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) != 1 or not length.isdecimal():
            raise Rejected(400, "Expected a content length")
        if len(length) > 10 or int(length) > limit:
            raise Rejected(413, "Request too large")
        self._body_started = True
        data = self.rfile.read(int(length))
        if len(data) != int(length):
            raise Rejected(400, "Incomplete body")
        return data

    def _route(self) -> None:
        app = self.server
        address = f"127.0.0.1:{app.server_port}"
        if self.headers.get("Host") != address or self.headers.get("Origin", "http://" + address) != "http://" + address:
            raise Rejected(403, "Forbidden")
        url = urlsplit(self.path)
        query = parse_qs(url.query, max_num_fields=8)
        path = url.path
        if path == "/" and self.command == "GET":
            from tools.computer_use.chat_window import HTML
            self._respond(200, "text/html; charset=utf-8", HTML.encode())
            return
        tokens = self.headers.get_all(HEADER, [])
        if len(tokens) != 1 or not hmac.compare_digest(tokens[0].encode(), app.token.encode()):
            raise Rejected(403, "Forbidden")
        if self.command == "GET":
            return self._read_api(path, query)
        if path == "/api/upload-testcase":
            name = query.get("filename", [self.headers.get("X-Filename", "")])[0]
            return self._json(200, app.upload(name, self._body(MAX_UPLOAD)))
        body = json.loads(self._body(65536) or b"{}")
        if not isinstance(body, dict):
            raise Rejected(400, "Expected an object")
        if path in ("/api/run", "/api/chat"):
            return self._json(202, app.start_run(body, chat=path == "/api/chat"))
        if path == "/api/new-chat":
            return self._json(200, app.new_chat())
        if path == "/api/language":
            return self._json(200, app.language_setting(body.get("language")))
        if path == "/api/confirm":
            return self._json(200, app.confirm(body))
        if path == "/api/stop":
            return self._json(200, app.stop())
        if path in ("/api/close-browser", "/api/export-playwright"):
            return self._json(200, app.manage(path == "/api/export-playwright"))
        raise Rejected(404, "Unknown endpoint")

    def _read_api(self, path: str, query: dict[str, list[str]]) -> None:
        app = self.server
        if path == "/api/backends":
            return self._json(200, {"ok": True, "backends": _backend_status()})
        if path == "/api/workspace":
            return self._json(200, {"language": app.language, "skills": workspace.directory()})
        if path == "/api/models":
            return self._json(200, app.model_list(query.get("backend", ["auto"])[0]))
        if path == "/api/events":
            return self._events(max(0, int(query.get("after", ["0"])[0])))
        if path == "/api/screenshot":
            return self._respond(200, "image/png", app.screenshot(query.get("file", [""])[0]))
        raise Rejected(404, "Unknown endpoint")

    def _discard_oversize(self) -> None:
        # Let clients finish a bounded write so that they receive the HTTP error.
        self.close_connection = True
        self.connection.settimeout(1)
        remaining = MAX_UPLOAD + 65536
        try:
            while remaining:
                chunk = self.rfile.read1(min(65536, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
        except (ConnectionError, TimeoutError):
            self.close_connection = True

    def do_GET(self) -> None:
        self.connection.settimeout(15)
        self._body_started = False
        try:
            self._route()
        except Rejected as exc:
            self._json(exc.status, {"ok": False, "error": str(exc)})
            # Closing over unread POST bytes can reset the socket on Windows.
            if exc.status == 413 or (self.command == "POST" and not self._body_started):
                self._discard_oversize()
        except (ValueError, RecursionError):
            self._json(400, {"ok": False, "error": "Invalid request"})
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except OSError:
            self._json(500, {"ok": False, "error": "Local file operation failed"})

    do_POST = do_GET


def create_chat_server(*, host: str = "127.0.0.1", port: int = 0,
                       driver_factory: Optional[DriverFactory] = None,
                       planner_runner: Optional[CliRunnerFn] = None) -> ChatServer:
    if host not in LOCAL_HOSTS or not 0 <= port <= 65535:
        raise ValueError("Use a loopback host and a valid port")
    return ChatServer(port, driver_factory, planner_runner)


def _chrome() -> Optional[str]:
    names = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome"]
    paths = [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
             Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
    for env in ("LOCALAPPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)"):
        if os.environ.get(env):
            paths.append(Path(os.environ[env]) / "Google/Chrome/Application/chrome.exe")
    chrome = next((str(p) for p in paths if p.is_file()), None)
    return chrome or next((exe for name in names if (exe := shutil.which(name))), None)


def open_window(url: str) -> None:
    chrome = _chrome()
    if chrome:
        subprocess.Popen([chrome, "--app=" + url, "--window-size=490,810"], shell=False,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif not webbrowser.open(url):
        raise OSError("Browser unavailable")


def _serve(server: ChatServer) -> None:
    old = None
    if threading.current_thread() is threading.main_thread():
        old = signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return
    finally:
        if old is not None:
            signal.signal(signal.SIGTERM, old)


def run_app(*, host: str, port: int, no_browser: bool, emit_json: bool) -> int:
    try:
        with create_chat_server(host=host, port=port) as server:
            url = f"http://127.0.0.1:{server.server_port}/?token={server.token}"
            with tempfile.TemporaryDirectory(dir=server.root, prefix="launch-") as directory:
                launch = Path(directory) / "window.url.txt"
                with os.fdopen(os.open(launch, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as target:
                    target.write(url)
                if not no_browser:
                    open_window(url)
                info = {"ok": True, "host": "127.0.0.1", "port": server.server_port, "launch_file": str(launch)}
                print(json.dumps(info) if emit_json else f"Computer Use on 127.0.0.1:{server.server_port}. "
                      f"Private launch URL in {launch}. Press Ctrl+C to quit.", flush=True)
                _serve(server)
        return 0
    except (ValueError, OSError) as exc:
        message = "Use a loopback host and a valid port" if isinstance(exc, ValueError) else "Cannot start the local app"
        print(json.dumps({"ok": False, "error": message}) if emit_json else message)
        return 1
