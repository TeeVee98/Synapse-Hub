#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/ui_server.py — Synapse Hub Interactive QA Mission Control Web Server
-------------------------------------------------------------------------
Lightweight local web server (pure Python standard library, zero external deps).
Provides real-time interactive QA dashboard:
1. 1-Click execution for 10 Quality Gates DoD, Infer Linter, and Micro-Mutation.
2. Real-time streaming console logs directly in the browser via polling/SSE.
3. Interactive repository health, diagnostics, and Excel export.
"""
import os
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tools

import json
from functools import lru_cache
from pathlib import Path

from tools.dashboard import _portal_history
import logging
import time
import socket
import argparse
import threading
import subprocess
import webbrowser
import urllib.parse
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn
from typing import Dict, Any, List, Optional, Tuple

from tools.core.state_machine import JobStatus, StateMachine, build_state_envelope

PORTAL_JOB_TRANSITIONS: Dict[JobStatus, Tuple[JobStatus, ...]] = {
    JobStatus.IDLE: (JobStatus.RUNNING,),
    JobStatus.RUNNING: (JobStatus.CANCELLING, JobStatus.PASSED, JobStatus.FAILED),
    JobStatus.CANCELLING: (JobStatus.CANCELLED, JobStatus.FAILED),
    JobStatus.PASSED: (),
    JobStatus.FAILED: (),
    JobStatus.CANCELLED: (),
}
PORTAL_JOB_TERMINAL: Tuple[JobStatus, ...] = (
    JobStatus.PASSED,
    JobStatus.FAILED,
    JobStatus.CANCELLED,
)
PORTAL_JOB_TRANSITIONS_STR: Dict[str, Tuple[str, ...]] = {
    src.value: tuple(dst.value for dst in dsts)
    for src, dsts in PORTAL_JOB_TRANSITIONS.items()
}


def _new_running_job_fsm() -> StateMachine[JobStatus]:
    fsm: StateMachine[JobStatus] = StateMachine(
        machine="portal_job",
        initial_state=JobStatus.IDLE,
        transitions=PORTAL_JOB_TRANSITIONS,
        terminal_states=PORTAL_JOB_TERMINAL,
    )
    fsm.transition(JobStatus.RUNNING)
    return fsm

tools._configure_utf8()

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

COMMAND_MAP = {
    "verify": [sys.executable, tools.resolve_tool_path("verify_all.py"), "--mode", "hub"],
    "lint": [sys.executable, tools.resolve_tool_path("infer_linter.py")],
    "mutate": [sys.executable, tools.resolve_tool_path("micro_mutator.py"), "--min-score", "80"],
    "doctor": [sys.executable, tools.resolve_tool_path("check_env.py")],
    "analyze": [sys.executable, tools.resolve_tool_path("analyze_project.py")],
    "export-excel": [sys.executable, tools.resolve_tool_path("template_excel_exporter.py")],
    "init-config": [sys.executable, tools.resolve_tool_path("init_config.py"), "--force"],
    "dashboard": [sys.executable, tools.resolve_tool_path("dashboard_generator.py")],
    "trend": [sys.executable, tools.resolve_tool_path("trend_analytics.py")],
    "version": [sys.executable, tools.resolve_tool_path("cli.py"), "version"],
}


def get_command_for_target(command_name: str, target_dir: Optional[str] = None) -> List[Any]:
    """Resolves command execution arguments scoped to target project or Hub mode."""
    target = os.path.abspath(target_dir) if target_dir else None
    is_target_mode = target is not None and target != REPO_ROOT

    if not is_target_mode:
        return list(COMMAND_MAP[command_name])

    # Target Project Scoped Commands
    if command_name == "verify":
        return [sys.executable, tools.resolve_tool_path("verify_all.py"), target, "--mode", "target"]
    elif command_name == "lint":
        return [sys.executable, tools.resolve_tool_path("infer_linter.py"), target]
    elif command_name == "mutate":
        return [sys.executable, tools.resolve_tool_path("micro_mutator.py"), target, "--min-score", "80"]
    elif command_name == "doctor":
        return [sys.executable, tools.resolve_tool_path("check_env.py"), target]
    elif command_name == "analyze":
        return [sys.executable, tools.resolve_tool_path("analyze_project.py"), target]
    elif command_name == "dashboard":
        return [sys.executable, tools.resolve_tool_path("dashboard_generator.py"), target]
    elif command_name == "init-config":
        return [sys.executable, tools.resolve_tool_path("init_config.py"), "--force", target]
    elif command_name in COMMAND_MAP:
        return list(COMMAND_MAP[command_name])
    raise ValueError(f"Unknown or disallowed command: '{command_name}'")


class JobManager:
    """Thread-safe manager for tracking asynchronous background tool execution."""

    def __init__(self, target_dir: Optional[str] = None):
        self.jobs: Dict[str, Dict[str, Any]] = {}
        self.lock = threading.Lock()
        self.target_dir = os.path.abspath(target_dir) if target_dir else None

    def start_job(self, command_name: str, cwd: Optional[str] = None) -> str:
        if command_name not in COMMAND_MAP:
            raise ValueError(f"Unknown or disallowed command: '{command_name}'")

        exec_cwd = os.path.abspath(cwd) if cwd else (self.target_dir or REPO_ROOT)
        cmd_list = get_command_for_target(command_name, exec_cwd)
        job_id = f"job_{int(time.time() * 1000)}"

        fsm = _new_running_job_fsm()
        job: Dict[str, Any] = {
            "id": job_id,
            "command": command_name,
            "cmd_list": cmd_list,
            "status": fsm.current_state.value,
            "fsm": fsm,
            "logs": [],
            "exit_code": None,
            "start_time": time.time(),
            "end_time": None
        }

        with self.lock:
            self.jobs[job_id] = job

        def worker() -> None:
            try:
                env = os.environ.copy()
                env["PYTHONUNBUFFERED"] = "1"
                env["PYTHONIOENCODING"] = "utf-8"
                proc = subprocess.Popen(
                    cmd_list,
                    cwd=exec_cwd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    env=env
                )
                if proc.stdout:
                    for line in iter(proc.stdout.readline, ''):
                        if not line:
                            break
                        with self.lock:
                            job["logs"].append(line)
                    proc.stdout.close()
                proc.wait()
                with self.lock:
                    target_state = JobStatus.PASSED if proc.returncode == 0 else JobStatus.FAILED
                    if job["fsm"].can_transition(target_state):
                        job["fsm"].transition(target_state)
                    job["status"] = job["fsm"].current_state.value
                    job["exit_code"] = proc.returncode
                    job["end_time"] = time.time()
            except Exception as e:
                with self.lock:
                    job["logs"].append(f"[ERROR] Process execution failure: {str(e)}\n")
                    if job["fsm"].can_transition(JobStatus.FAILED):
                        job["fsm"].transition(JobStatus.FAILED)
                    job["status"] = job["fsm"].current_state.value
                    job["exit_code"] = -1
                    job["end_time"] = time.time()

        t = threading.Thread(target=worker, daemon=True)
        t.start()
        return job_id

    def get_job(self, job_id: str, offset: int = 0) -> Optional[Dict[str, Any]]:
        with self.lock:
            if job_id not in self.jobs:
                return None
            j = self.jobs[job_id]
            logs = j["logs"][offset:]
            return {
                "id": j["id"],
                "command": j["command"],
                "status": j["status"],
                "logs": logs,
                "next_offset": len(j["logs"]),
                "exit_code": j["exit_code"],
                "duration": round((j["end_time"] or time.time()) - j["start_time"], 2),
                "state_envelope": j["fsm"].envelope().to_dict(),
            }


JOB_MANAGER = JobManager()


class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True


def _is_allowed_origin(origin: str) -> bool:
    """Validates that CORS origin is strictly localhost or 127.0.0.1 to block origin spoofing."""
    if not origin:
        return False
    try:
        parsed = urllib.parse.urlparse(origin)
        return parsed.scheme in ("http", "https") and parsed.hostname in ("localhost", "127.0.0.1")
    except Exception:
        return False


@lru_cache(maxsize=1)
def _catalog_size() -> Optional[int]:
    """Only advertise the local catalog when it is available."""
    try:
        with open(os.path.join(REPO_ROOT, "skills_index.json"), encoding="utf-8") as stream:
            catalog = json.load(stream)
    except (OSError, ValueError):
        return None
    skills = catalog.get("skills") if isinstance(catalog, dict) else None
    return len(skills) if isinstance(skills, list) else None


class SynapseUiHandler(BaseHTTPRequestHandler):
    """HTTP Request Handler serving SPA interface and REST APIs."""

    def log_message(self, format: str, *args: Any) -> None:
        # Suppress routine GET log spam to keep console clean
        pass

    def send_json(self, status_code: int, data: Any) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        origin = self.headers.get("Origin", "")
        if _is_allowed_origin(origin):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def do_OPTIONS(self) -> None:
        self.send_response(200)
        origin = self.headers.get("Origin", "")
        if _is_allowed_origin(origin):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _delegate_portal(self, method: str) -> None:
        """Reuse canonical DashboardHTTPHandler routes without duplicating portal logic."""
        proxy = DashboardHTTPHandler.__new__(DashboardHTTPHandler)
        proxy.command = method
        proxy.path = self.path
        proxy.headers = self.headers
        proxy.rfile = self.rfile
        proxy.wfile = self.wfile
        proxy.requestline = getattr(self, "requestline", "")
        proxy.request_version = getattr(self, "request_version", "HTTP/1.1")
        proxy.client_address = getattr(self, "client_address", ("127.0.0.1", 0))
        if hasattr(self, "server"):
            proxy.server = self.server
        proxy.send_response = self.send_response  # type: ignore[method-assign]
        proxy.send_header = self.send_header  # type: ignore[method-assign]
        proxy.end_headers = self.end_headers  # type: ignore[method-assign]
        if method == "GET":
            proxy.do_GET()
        else:
            proxy.do_POST()

    def _serve_index(self) -> None:
        from tools.dashboard.serve_dashboard import collect_hub_telemetry, generate_dashboard_html

        active_target = JOB_MANAGER.target_dir or REPO_ROOT
        telemetry = collect_hub_telemetry(active_target, include_roi=False)
        telemetry["deferred_roi"] = True
        content = generate_dashboard_html(telemetry).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path in ("/", "/index.html"):
            self._serve_index()
            return

        if path == "/api/roi":
            from tools.dashboard.serve_dashboard import portal_roi_payload

            self.send_json(200, portal_roi_payload(JOB_MANAGER.target_dir or REPO_ROOT))
            return

        if path in ("/api/gates", "/api/skills", "/api/tools", "/api/jobs/latest", "/api/chat/stream") or path.startswith("/api/jobs/"):
            self._delegate_portal("GET")
            return

        if path == "/api/status":
            active_target = JOB_MANAGER.target_dir or REPO_ROOT
            self.send_json(200, {
                "version": "10.4.0",
                "skills_count": _catalog_size(),
                "status": "ONLINE",
                "os": sys.platform,
                "workspace": active_target,
                "hub_root": REPO_ROOT,
                "target_mode": os.path.abspath(active_target) != REPO_ROOT,
                "author": "Thế Vị (@TeeVee98)",
                "license": "MIT"
            })
            return

        if path == "/api/trends":
            try:
                import trend_analytics
                active_target = JOB_MANAGER.target_dir or REPO_ROOT
                target_ledger = os.path.join(active_target, "reports", "history_ledger.json") if os.path.abspath(active_target) != REPO_ROOT else None
                ledger_arg = target_ledger if (target_ledger and os.path.isfile(target_ledger)) else None
                self.send_json(200, {
                    "svg_trend": trend_analytics.generate_trend_svg(ledger_path=ledger_arg),
                    "svg_duration": trend_analytics.generate_duration_svg(ledger_path=ledger_arg),
                    "ledger": trend_analytics.load_history_ledger(ledger_path=ledger_arg)[-10:]
                })
            except Exception as err:
                self.send_json(500, {"error": str(err)})
            return

        if path.startswith("/api/run/"):
            job_id = path[len("/api/run/"):]
            query = urllib.parse.parse_qs(parsed.query)
            offset = int(query.get("offset", [0])[0])
            job_info = JOB_MANAGER.get_job(job_id, offset)
            if job_info is None:
                self.send_json(404, {"error": "Job not found"})
            else:
                self.send_json(200, job_info)
            return

        # Serve static reports safely with path traversal protection
        unquoted_path = urllib.parse.unquote(path)
        if unquoted_path.startswith("/reports/"):
            rel_file = unquoted_path.lstrip("/")
            safe_target = None

            # 1. Check target project reports directory first if scoped to a Spoke project
            if JOB_MANAGER.target_dir and os.path.abspath(JOB_MANAGER.target_dir) != REPO_ROOT:
                target_reports_dir = os.path.realpath(os.path.join(JOB_MANAGER.target_dir, "reports"))
                candidate = os.path.realpath(os.path.join(JOB_MANAGER.target_dir, rel_file))
                if candidate.startswith(target_reports_dir + os.sep) and os.path.isfile(candidate):
                    safe_target = candidate

            # 2. Fallback to Hub reports directory
            if not safe_target:
                reports_dir = os.path.realpath(os.path.join(REPO_ROOT, "reports"))
                candidate = os.path.realpath(os.path.join(REPO_ROOT, rel_file))
                if candidate.startswith(reports_dir + os.sep) and os.path.isfile(candidate):
                    safe_target = candidate

            if not safe_target:
                self.send_error(404, "Report file not found.")
                return

            with open(safe_target, "rb") as f:
                body = f.read()
            mime = "text/html; charset=utf-8" if safe_target.endswith(".html") else "application/octet-stream"
            if safe_target.endswith(".json"):
                mime = "application/json; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            origin = self.headers.get("Origin", "")
            if _is_allowed_origin(origin):
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
            self.end_headers()
            self.wfile.write(body)
            return

        self.send_error(404, "Endpoint not found.")

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/run":
            length = int(self.headers.get("Content-Length", 0))
            body_raw = self.rfile.read(length).decode("utf-8", errors="ignore")
            try:
                payload = json.loads(body_raw) if body_raw else {}
                cmd = payload.get("command", "")
                job_id = JOB_MANAGER.start_job(cmd)
                self.send_json(200, {"job_id": job_id, "command": cmd, "status": "STARTED"})
            except ValueError as err:
                self.send_json(400, {"error": str(err)})
            except Exception as err:
                self.send_json(500, {"error": f"Internal execution error: {err}"})
            return

        if (
            parsed.path in ("/api/chat", "/api/portal")
            or parsed.path.startswith("/api/run/")
            or (parsed.path.startswith("/api/jobs/") and parsed.path.endswith("/cancel"))
        ):
            self._delegate_portal("POST")
            return

        self.send_error(404, "Endpoint not found.")


def find_free_port(start_port: int = 8080, max_attempts: int = 20) -> int:
    """Finds an available local TCP port."""
    for port in range(start_port, start_port + max_attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return start_port


def run_server(host: str = "127.0.0.1", port: int = 8080, open_browser: bool = True, target_dir: Optional[str] = None) -> None:
    """Starts the Synapse Hub Mission Control HTTP server."""
    if target_dir:
        JOB_MANAGER.target_dir = os.path.abspath(target_dir)
    elif os.path.abspath(os.getcwd()) != REPO_ROOT:
        JOB_MANAGER.target_dir = os.path.abspath(os.getcwd())
    else:
        JOB_MANAGER.target_dir = REPO_ROOT

    DASHBOARD_JOB_MANAGER.use_workspace(JOB_MANAGER.target_dir or REPO_ROOT)
    actual_port = find_free_port(port)
    server_address = (host, actual_port)
    httpd = ThreadingHTTPServer(server_address, SynapseUiHandler)

    url = f"http://{host}:{actual_port}"
    print("\n" + "=" * 70)
    print("  ⚡ SYNAPSE HUB — INTERACTIVE QA MISSION CONTROL")
    print("=" * 70)
    print(f"  Server URL   : {url}")
    print(f"  Workspace    : {JOB_MANAGER.target_dir}")
    print(f"  Hub Root     : {REPO_ROOT}")
    print(f"  Scope Mode   : {'TARGET PROJECT' if JOB_MANAGER.target_dir != REPO_ROOT else 'HUB'}")
    print("  Created by   : Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>")
    print("  License      : MIT")
    print("=" * 70)
    print("  [INFO] Press Ctrl+C in terminal to stop server.\n")

    if open_browser:
        def opener() -> None:
            time.sleep(0.5)  # synapse-ignore: HARD_DELAY_ANTI_PATTERN
            webbrowser.open(url)
        threading.Thread(target=opener, daemon=True).start()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[INFO] Stopping Synapse Hub Mission Control server...")
    finally:
        httpd.server_close()
        print("[INFO] Server stopped gracefully.")


def run_portal_server(host: str = "127.0.0.1", port: int = 8088, open_browser: bool = False) -> None:
    """Starts the Synapse Hub Unified All-in-One Observability Portal server."""
    DASHBOARD_JOB_MANAGER.use_workspace(REPO_ROOT)
    actual_port = find_free_port(port)
    url = f"http://{host}:{actual_port}"
    try:
        with ThreadingHTTPServer((host, actual_port), DashboardHTTPHandler) as httpd:
            print(f"[PORTAL] Synapse Hub Unified All-in-One Portal active at: {url}")
            print("   Non-blocking streaming engine active.")
            print("   Press Ctrl+C to stop server.")
            if open_browser:
                webbrowser.open(url)
            httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[PORTAL] Server stopped.")
    except Exception as e:
        print(f"[ERROR] Failed to start server: {e}", file=sys.stderr)
        sys.exit(1)


class DashboardJobManager:
    """Thread-safe asynchronous background process runner with spam protection for the Observability Portal."""

    def __init__(self, history_path: Optional[Path] = None) -> None:
        self.history_path = history_path
        self.history_error = False
        self.history = _portal_history.load(history_path) if history_path else []
        self.jobs: Dict[str, Dict[str, Any]] = {}
        self.active_job_id: Optional[str] = None
        self.latest_job_id: Optional[str] = None
        self.lock = threading.Lock()

    def use_workspace(self, root: str) -> None:
        """Initialize once before accepting requests, scoped to the served workspace."""
        self.history_path = Path(root) / ".synapse" / "runtime" / "portal" / "runs.json"
        self.history = _portal_history.load(self.history_path)

    def record_completion(self, job: Dict[str, Any]) -> None:
        """Called under the manager lock at the terminal transition only."""
        entry = _portal_history.summary(job)
        if not entry:
            return
        self.history = (self.history + [entry])[-_portal_history.LIMIT:]
        if self.history_path:
            try:
                self.history = _portal_history.append(self.history_path, entry)
                self.history_error = False
            except OSError as error:
                self.history_error = True
                logging.getLogger(__name__).warning("Run history not saved (%s)", type(error).__name__)

    def history_snapshot(self) -> Dict[str, Any]:
        return {"history": self.history, "history_error": self.history_error}

    def get_command_spec(self, cmd_type: str) -> Optional[List[str]]:
        cmd_map = {
            "verify": [sys.executable, tools.resolve_tool_path("verify_all.py"), "--mode", "hub"],
            "hub-verify": [sys.executable, tools.resolve_tool_path("verify_all.py"), "--mode", "hub"],
            "fast-gate": [sys.executable, tools.resolve_tool_path("verify_all.py"), "--mode", "hub", "--tier", "fast"],
            "lint": [sys.executable, tools.resolve_tool_path("infer_linter.py")],
            "infer-lint": [sys.executable, tools.resolve_tool_path("infer_linter.py")],
            "mutate": [sys.executable, tools.resolve_tool_path("micro_mutator.py"), "tests", "--baseline", os.path.join(REPO_ROOT, "reports", "mutant_baseline.json"), "--min-score", "80"],
            "clean-pom": [sys.executable, os.path.join(REPO_ROOT, "tools", "core", "gates", "gate_03_clean_pom.py"), "--mode", "hub"],
            "doctor": [sys.executable, tools.resolve_tool_path("check_env.py")],
            "analyze": [sys.executable, tools.resolve_tool_path("analyze_project.py")],
            "flaky": [sys.executable, tools.resolve_tool_path("flaky_detector.py"), "--history"],
            "test-impact": [sys.executable, tools.resolve_tool_path("test_impact.py"), "--git-diff"],
            "security": [sys.executable, tools.resolve_tool_path("security_scanner.py")],
            "sync-rules": [sys.executable, tools.resolve_tool_path("sync_agent_rules.py")],
            "alm-status": [sys.executable, tools.resolve_tool_path("alm_bridge.py"), "status"],
            "alm-dryrun": [sys.executable, tools.resolve_tool_path("alm_bridge.py"), "push-bug", "--summary", "Sample Timeout", "--trace", "AssertionError: Element not visible", "--dry-run"],
        }
        return cmd_map.get(cmd_type)

    def start_job(self, cmd_type: str) -> Tuple[bool, str, Dict[str, Any]]:
        cmd_list = self.get_command_spec(cmd_type)
        if not cmd_list:
            return False, "INVALID_COMMAND", {"message": f"Command '{cmd_type}' is not recognized."}

        with self.lock:
            if self.active_job_id and self.active_job_id in self.jobs:
                active_job = self.jobs[self.active_job_id]
                if active_job.get("status") in ("RUNNING", "CANCELLING"):
                    return False, "BUSY", {
                        "message": f"⚠️ Tiến trình [{active_job.get('command')}] đang chạy (Job {self.active_job_id}). Vui lòng đợi hoàn tất trước khi bấm tiếp!",
                        "active_command": active_job.get("command"),
                        "job_id": self.active_job_id,
                    }

            job_id = f"job_{int(time.time() * 1000)}"
            fsm = _new_running_job_fsm()
            job_record: Dict[str, Any] = {
                "id": job_id,
                "command": cmd_type,
                "cmd_list": cmd_list,
                "status": fsm.current_state.value,
                "fsm": fsm,
                "proc": None,
                "logs": [f"🚀 Starting background execution of [{cmd_type}]...\n$ {' '.join(cmd_list)}\n\n"],
                "exit_code": None,
                "start_time": time.time(),
                "end_time": None,
            }
            self.jobs[job_id] = job_record
            self.active_job_id = job_id
            self.latest_job_id = job_id
            start_envelope = fsm.envelope().to_dict()

        def worker(jid: str, clist: List[str]) -> None:
            try:
                env = os.environ.copy()
                env["PYTHONUNBUFFERED"] = "1"
                env["PYTHONIOENCODING"] = "utf-8"
                proc = subprocess.Popen(
                    clist,
                    cwd=REPO_ROOT,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    env=env,
                )
                with self.lock:
                    self.jobs[jid]["proc"] = proc
                    already_cancelled = self.jobs[jid]["fsm"].current_state in (
                        JobStatus.CANCELLING,
                        JobStatus.CANCELLED,
                    )
                if already_cancelled:
                    try:
                        proc.terminate()
                    except OSError as term_err:
                        logging.getLogger(__name__).debug("Subprocess already exited before terminate: %s", term_err)
                if proc.stdout:
                    for line in iter(proc.stdout.readline, ""):
                        if not line:
                            break
                        with self.lock:
                            self.jobs[jid]["logs"].append(line)
                    proc.stdout.close()
                proc.wait()
                with self.lock:
                    job_fsm = self.jobs[jid]["fsm"]
                    target_state = JobStatus.PASSED if proc.returncode == 0 else JobStatus.FAILED
                    # The cancellation handler owns the terminal state after a stop request.
                    if job_fsm.current_state == JobStatus.RUNNING:
                        job_fsm.transition(target_state)
                        self.jobs[jid]["status"] = job_fsm.current_state.value
                        self.jobs[jid]["exit_code"] = proc.returncode
                        self.jobs[jid]["end_time"] = time.time()
                        self.jobs[jid]["logs"].append(f"\n🏁 Finished with exit code: {proc.returncode}\n")
                        self.record_completion(self.jobs[jid])
            except Exception as exc:
                with self.lock:
                    job_fsm = self.jobs[jid]["fsm"]
                    if job_fsm.current_state == JobStatus.RUNNING and job_fsm.can_transition(JobStatus.FAILED):
                        job_fsm.transition(JobStatus.FAILED)
                        self.jobs[jid]["status"] = job_fsm.current_state.value
                        self.jobs[jid]["exit_code"] = -1
                        self.jobs[jid]["end_time"] = time.time()
                        self.jobs[jid]["logs"].append(f"\n❌ Execution failure: {str(exc)}\n")
                        self.record_completion(self.jobs[jid])
            finally:
                with self.lock:
                    if self.active_job_id == jid and self.jobs[jid]["status"] != "CANCELLING":
                        self.active_job_id = None

        threading.Thread(target=worker, args=(job_id, cmd_list), daemon=True).start()
        return True, "STARTED", {"job_id": job_id, "command": cmd_type, "state_envelope": start_envelope}

    def cancel_job(self, job_id: str) -> Tuple[bool, str, Dict[str, Any]]:
        """Transitions a running job through CANCELLING -> CANCELLED and terminates its subprocess."""
        proc_to_stop = None
        with self.lock:
            job = self.jobs.get(job_id)
            if not job:
                return False, "NOT_FOUND", {"message": f"Job '{job_id}' not found."}
            job_fsm = job["fsm"]
            if not job_fsm.can_transition(JobStatus.CANCELLING):
                return False, "NOT_CANCELLABLE", {
                    "job_id": job_id,
                    "status": job_fsm.current_state.value,
                    "state_envelope": job_fsm.envelope().to_dict(),
                }
            job_fsm.transition(JobStatus.CANCELLING)
            job["status"] = job_fsm.current_state.value
            proc_to_stop = job.get("proc")

        if proc_to_stop is not None:
            try:
                proc_to_stop.terminate()
                try:
                    proc_to_stop.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    proc_to_stop.kill()
            except OSError as stop_err:
                logging.getLogger(__name__).debug("Subprocess already exited during cancel: %s", stop_err)

        with self.lock:
            job = self.jobs[job_id]
            job_fsm = job["fsm"]
            if job_fsm.can_transition(JobStatus.CANCELLED):
                job_fsm.transition(JobStatus.CANCELLED)
            job["status"] = job_fsm.current_state.value
            job["end_time"] = time.time()
            job["logs"].append("\n[CANCELLED] Job cancelled by user request.\n")
            self.record_completion(job)
            if self.active_job_id == job_id:
                self.active_job_id = None
            env_dict = job_fsm.envelope().to_dict()
        return True, JobStatus.CANCELLED.value, {
            "job_id": job_id,
            "status": JobStatus.CANCELLED.value,
            "state_envelope": env_dict,
        }

    def get_job_update(self, job_id: str, offset: int = 0) -> Optional[Dict[str, Any]]:
        with self.lock:
            job = self.jobs.get(job_id)
            if not job:
                return None
            logs = job.get("logs", [])
            return {
                "id": job["id"],
                "status": job["status"],
                "command": job["command"],
                "exit_code": job["exit_code"],
                "start_time": job.get("start_time"),
                "end_time": job.get("end_time"),
                **self.history_snapshot(),
                "lines": logs[offset:],
                "next_offset": len(logs),
                "state_envelope": job["fsm"].envelope().to_dict(),
            }

    def get_latest_job_update(self, offset: int = 0) -> Optional[Dict[str, Any]]:
        with self.lock:
            if not self.latest_job_id:
                return None
            target_id = self.latest_job_id
        return self.get_job_update(target_id, offset=offset)


DASHBOARD_JOB_MANAGER = DashboardJobManager()


class DashboardHTTPHandler(BaseHTTPRequestHandler):
    """Canonical threaded HTTP handler for Observability Portal, Telemetry API, and QA Chat SSE."""

    def _send_cors(self) -> None:
        origin = self.headers.get("Origin", "")
        if _is_allowed_origin(origin):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS, HEAD")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")

    def _send_portal_json(self, status_code: int, payload: Any) -> None:
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self._send_cors()
        self.end_headers()
        self.wfile.write(json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    def _generate_chat_reply(
        self,
        msg: str,
        decision: Dict[str, Any],
        action: Optional[str] = None,
        job_data: Optional[Dict[str, Any]] = None,
        ok: bool = False,
        lang: str = "vi",
    ) -> str:
        """Generates a bilingual context-aware response for the QA Dashboard WebChat."""
        rec_model = decision.get("recommended_model", "gemini-2.5-flash")
        tier = decision.get("tier", "flash")
        is_en = lang == "en"
        if action:
            if ok:
                job_id = (job_data or {}).get("job_id", "N/A")
                if is_en:
                    return (
                        f"[Synapse QA Agent] Recognized request: '{action}'. Started job in Mission Control "
                        f"(Job ID: {job_id}). Model route: {rec_model} ({tier}). "
                        f"Open the Mission Control tab to follow live logs."
                    )
                return (
                    f"[Synapse QA Agent] Đã nhận diện yêu cầu: '{action}'. Đã kích hoạt tiến trình trên Mission Control "
                    f"(Job ID: {job_id}). Định tuyến model: {rec_model} ({tier}). "
                    f"Chuyển sang tab Điều hành để xem nhật ký trực tiếp."
                )
            reason = (job_data or {}).get("message", "Runner busy" if is_en else "Tiến trình bận")
            if is_en:
                return (
                    f"[Synapse QA Agent] Action '{action}' is busy or cannot start ({reason}). "
                    f"Model route: {rec_model}."
                )
            return (
                f"[Synapse QA Agent] Tác vụ '{action}' đang bận hoặc không thể khởi chạy ({reason}). "
                f"Định tuyến model: {rec_model}."
            )
        msg_preview = f" '{msg}'" if msg else ""
        if is_en:
            return (
                f"[Synapse QA Agent] Ready to assist with Synapse Hub QA workflows.\n"
                f"• Model route: {rec_model} (Tier: {tier}).\n"
                f"• Request:{msg_preview}\n\n"
                f"This console routes supported keyword commands to Mission Control:\n"
                f"  - 'run fast gate' or 'verify all' (11 DoD Quality Gates)\n"
                f"  - 'check fake pass' or 'check clean pom'\n"
                f"  - 'doctor' (environment diagnostics)\n"
                f"Or click any action button in the Mission Control tab."
            )
        return (
            f"[Synapse QA Agent] Chào bạn! Mình là trợ lý kiểm định chất lượng Synapse Hub.\n"
            f"• Định tuyến tính toán: model {rec_model} (mức: {tier}).\n"
            f"• Yêu cầu nhận được:{msg_preview}\n\n"
            f"Khung chat này nối trực tiếp với bộ chạy lệnh của QA Hub. "
            f"Bạn có thể gõ các lệnh nhanh:\n"
            f"  - 'chạy fast gate' hoặc 'chạy verify all' (11 DoD Quality Gates)\n"
            f"  - 'quét pass ảo' hoặc 'kiểm tra clean pom'\n"
            f"  - 'chẩn đoán doctor' (kiểm tra môi trường)\n"
            f"Hoặc bấm thẳng các nút bên tab Điều hành."
        )

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._send_cors()
        self.end_headers()

    def do_HEAD(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self._send_cors()
        self.end_headers()

    def _send_sse_chat(self, query: Dict[str, List[str]]) -> None:
        msg = query.get("q", [""])[0]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self._send_cors()
        self.end_headers()
        c1 = json.dumps({"type": "thought", "content": "Routing task..."}, ensure_ascii=False)
        c2 = json.dumps({"type": "answer", "content": f"Ready to execute: {msg}"}, ensure_ascii=False)
        self.wfile.write(f"data: {c1}\n\n".encode("utf-8"))
        self.wfile.write(f"data: {c2}\n\n".encode("utf-8"))

    def do_GET(self) -> None:
        from tools.dashboard.serve_dashboard import collect_hub_telemetry, generate_dashboard_html

        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        if path == "/api/jobs/latest":
            offset_val = int(query["offset"][0]) if query.get("offset") and query["offset"][0].isdigit() else 0
            idle_env = build_state_envelope(
                machine="portal_job",
                current_state=JobStatus.IDLE.value,
                transitions=PORTAL_JOB_TRANSITIONS_STR,
                terminal_states=tuple(s.value for s in PORTAL_JOB_TERMINAL),
            ).to_dict()
            self._send_portal_json(
                200,
                DASHBOARD_JOB_MANAGER.get_latest_job_update(offset=offset_val)
                or {"status": JobStatus.IDLE.value, "lines": [], "state_envelope": idle_env,
                    **DASHBOARD_JOB_MANAGER.history_snapshot()},
            )
            return
        if path.startswith("/api/jobs/"):
            job_id = path.replace("/api/jobs/", "").strip()
            offset_val = int(query["offset"][0]) if query.get("offset") and query["offset"][0].isdigit() else 0
            update = DASHBOARD_JOB_MANAGER.get_job_update(job_id, offset=offset_val)
            self._send_portal_json(200 if update else 404, update or {"error": "Job not found"})
            return
        if path == "/api/chat/stream":
            self._send_sse_chat(query)
            return

        if path in ("/", "/index.html", "/api/status"):
            telemetry = collect_hub_telemetry()
            if path in ("/", "/index.html"):
                html_body = generate_dashboard_html(telemetry)
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self._send_cors()
                self.end_headers()
                self.wfile.write(html_body.encode("utf-8"))
                return
            self._send_portal_json(200, telemetry)
            return

        if path in ("/api/gates", "/api/skills", "/api/tools"):
            telemetry = collect_hub_telemetry(include_roi=False)
            static_routes = {
                "/api/gates": telemetry.get("quality_gates", []),
                "/api/skills": telemetry.get("skills_summary", {}),
                "/api/tools": telemetry.get("tools_summary", {}),
            }
            self._send_portal_json(200, static_routes[path])
            return

        self.send_response(404)
        self._send_cors()
        self.end_headers()
        self.wfile.write(b"Not Found")

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/portal":
            from tools.dashboard._portal_providers import handle
            return handle(self, JOB_MANAGER.target_dir or REPO_ROOT)
        if path == "/api/chat":
            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length).decode("utf-8") if content_length > 0 else "{}"
            try:
                data = json.loads(body)
            except Exception:
                data = {}
            if not isinstance(data, dict) or not isinstance(data.get("message"), str):
                self._send_portal_json(400, {"error": "Expected a message string"})
                return
            msg = data["message"].strip()
            lang = "en" if data.get("lang") == "en" else "vi"
            if data.get("local_ai") is True:
                from tools.dashboard._portal_answers import analyze
                origin = self.headers.get("Origin", "")
                if data.get("preview") is not True or (origin and not _is_allowed_origin(origin)):
                    self._send_portal_json(403, {"error": "Local preview only"})
                    return
                self._send_portal_json(200, analyze(msg, data.get("context"), JOB_MANAGER.target_dir or REPO_ROOT, lang))
                return
            action = None
            try:
                from tools.reasoning.qa_model_router import QAModelRouter

                router = QAModelRouter()
                decision = router.route_task(msg).to_dict()
                action = router.extract_intended_qa_action(msg)
            except (ImportError, Exception) as e:
                decision = {"recommended_model": "gemini-2.5-flash", "tier": "flash", "error": str(e)}

            if data.get("preview") is True:
                from tools.dashboard._portal_answers import preview

                payload = preview(msg, data.get("topic"), JOB_MANAGER.target_dir or REPO_ROOT, lang, action, decision)
                self._send_portal_json(200, payload)
                return
            job_payload: Dict[str, Any] = {}
            ok = False
            j_data: Dict[str, Any] = {}
            if action:
                ok, j_status, j_data = DASHBOARD_JOB_MANAGER.start_job(action)
                job_payload = {"action": action, "job_status": j_status, **j_data}

            reply_vi = self._generate_chat_reply(msg=msg, decision=decision, action=action, job_data=j_data, ok=ok, lang="vi")
            reply_en = self._generate_chat_reply(msg=msg, decision=decision, action=action, job_data=j_data, ok=ok, lang="en")
            self._send_portal_json(200, {
                "status": "SUCCESS", "received_message": msg, "action": action,
                "job": job_payload, "route_decision": decision,
                "reply": reply_en if lang == "en" else reply_vi,
                "reply_vi": reply_vi, "reply_en": reply_en,
            })
        elif path.startswith("/api/jobs/") and path.endswith("/cancel"):
            job_id = path[len("/api/jobs/"):-len("/cancel")].strip("/")
            ok, status, payload = DASHBOARD_JOB_MANAGER.cancel_job(job_id)
            http_code = 200 if ok else (404 if status == "NOT_FOUND" else 409)
            self._send_portal_json(http_code, {"status": status, **payload})
        elif path.startswith("/api/run/"):
            cmd_type = path.replace("/api/run/", "").strip()
            ok, status, payload = DASHBOARD_JOB_MANAGER.start_job(cmd_type)
            self._send_portal_json(200 if ok else (409 if status == "BUSY" else 400), {"status": status, **payload})
        else:
            self.send_response(404)
            self._send_cors()
            self.end_headers()
            self.wfile.write(b"Not Found")

    def log_message(self, format: str, *args: Any) -> None:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description="Launch Synapse Hub Interactive QA Mission Control Web UI")
    parser.add_argument("target", nargs="?", default=None, help="Target project directory (defaults to CWD or Hub root)")
    parser.add_argument("--target", dest="target_opt", default=None, help="Target project directory")
    parser.add_argument("--host", default="127.0.0.1", help="Host interface to bind (default: 127.0.0.1)")
    parser.add_argument("--port", "-p", type=int, default=8080, help="Initial port to bind (default: 8080)")
    parser.add_argument("--portal", action="store_true", help="Deprecated no-op alias (Unified Portal is now served by default)")
    parser.add_argument("--no-browser", action="store_true", help="Do not automatically open browser on startup")
    args = parser.parse_args()

    if args.portal:
        print(
            "[DEPRECATED] --portal is now a no-op alias; Unified Observability Portal is served by default.",
            file=sys.stderr,
        )

    target_path = args.target_opt or args.target
    run_server(host=args.host, port=args.port, open_browser=not args.no_browser, target_dir=target_path)


if __name__ == "__main__":
    main()
