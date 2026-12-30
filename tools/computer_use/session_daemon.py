#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Pure-stdlib loopback HTTP warm browser session daemon for instant Host-Agent chat control."""

from __future__ import annotations

import argparse
import asyncio
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
import re
import secrets
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from typing import Any, Callable, Dict, List, Optional, Tuple

from tools.computer_use.contracts import CuMode
from tools.computer_use.drivers.live_browser_driver import VisiblePlaywrightDriver
from tools.computer_use.evidence_collector import CuEvidenceCollector
from tools.computer_use.policy_guard import evaluate_cu_policy
from tools.computer_use.testcase_executor import build_bug_comment_preview

DEFAULT_STATE_FILE = Path(".synapse/runtime/computer_use/warm_session.json")
DEFAULT_EVIDENCE_DIR = Path(".synapse/runtime/computer_use/warm_session")
TOKEN_HEADER = "X-Synapse-Session-Token"
MAX_BATCH_STEPS = 8
_LOGGER = logging.getLogger(__name__)

DriverFactory = Callable[[Optional[Path], bool, Path], VisiblePlaywrightDriver]


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: object,
        code: int,
        msg: str,
        headers: object,
        newurl: str,
    ) -> Optional[urllib.request.Request]:
        raise ValueError(f"HTTP redirect rejected for loopback session safety (code={code})")


def _as_mode(raw: object) -> CuMode:
    if raw == "read-only":
        return "read-only"
    if raw == "dry-run":
        return "dry-run"
    if raw == "background":
        return "background"
    return "drive"


def _default_driver_factory(
    profile_dir: Optional[Path],
    headless: bool,
    screenshot_dir: Path,
) -> VisiblePlaywrightDriver:
    return VisiblePlaywrightDriver(
        profile_dir=profile_dir,
        headless=headless,
        screenshot_dir=screenshot_dir,
    )


def _windows_pid_alive(pid: int, kernel: Any, *, last_error: Callable[[], int]) -> bool:
    """Check a process handle without signaling it. Access denied is inconclusive."""
    from ctypes import wintypes

    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not handle:
        return last_error() == 5
    try:
        return kernel.WaitForSingleObject(handle, 0) == 258  # WAIT_TIMEOUT
    finally:
        kernel.CloseHandle(handle)


def _pid_alive(pid: int) -> bool:
    if type(pid) is not int or not 0 < pid <= 0x7FFFFFFF:
        return False
    if sys.platform == "win32":
        import ctypes
        return _windows_pid_alive(pid, ctypes.WinDLL("kernel32", use_last_error=True),
                                  last_error=ctypes.get_last_error)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _read_state_file(state_file: Path) -> Optional[Dict[str, object]]:
    if not state_file.is_file():
        return None
    try:
        data = json.loads(state_file.read_text(encoding="utf-8"))
        return dict(data) if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _restrict_file_owner_only(path: Path, fd: Optional[int] = None) -> None:
    """Restrict a credential or session file to owner-only access without flashing a console."""
    if os.name == "nt":
        acl = Path(os.environ["SystemRoot"]) / "System32" / "icacls.exe"
        cflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        # Strip pre-existing explicit ACEs before applying owner-only DACL (prior to writing credentials).
        subprocess.run([str(acl), str(path), "/reset"], check=True, capture_output=True, timeout=10, creationflags=cflags)
        subprocess.run(
            [str(acl), str(path), "/inheritance:r", "/grant:r", "*S-1-3-4:F"],
            check=True,
            capture_output=True,
            timeout=10,
            creationflags=cflags,
        )
        return
    fchmod = getattr(os, "fchmod", None)
    if fd is not None and callable(fchmod):
        fchmod(fd, 0o600)
    else:
        os.chmod(path, 0o600)


def _write_state_file(state_file: Path, payload: Dict[str, object]) -> None:
    state_file.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=state_file.parent, prefix=".session-")
    tmp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            _restrict_file_owner_only(tmp, fd=stream.fileno())
            json.dump(payload, stream, indent=2)
        tmp.replace(state_file)
    finally:
        tmp.unlink(missing_ok=True)


def _validate_storage_state_path(raw: object) -> Tuple[Optional[Path], Optional[str]]:
    """Validate an optional Playwright storage_state JSON path without logging its contents."""
    if raw is None:
        return None, None
    if not isinstance(raw, str):
        return None, "Invalid storage_state path"
    cleaned = raw.strip()
    if not cleaned or "\x00" in raw:
        return None, "Invalid storage_state path"
    path = Path(cleaned).expanduser().resolve()
    if not path.is_file():
        return None, "storage_state file not found"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, "Invalid storage_state JSON"
    if not isinstance(data, dict):
        return None, "storage_state JSON must be an object"
    if "cookies" in data and not isinstance(data["cookies"], list):
        return None, "storage_state cookies must be a list"
    if "origins" in data and not isinstance(data["origins"], list):
        return None, "storage_state origins must be a list"
    return path, None


def _remove_state_file(state_file: Path) -> None:
    try:
        state_file.unlink(missing_ok=True)
    except OSError as exc:
        _LOGGER.debug("Failed to unlink state file %s: %s", state_file, exc)


def _verify_jsonl_chain(stream_file: Path) -> bool:
    from tools.orchestration.qa_event_stream import QaEventStream

    try:
        result = QaEventStream(repo_root=str(stream_file.parent)).verify_stream(str(stream_file.resolve()))
        return result.get("verified") is True
    except (AttributeError, TypeError, OSError, ValueError):
        return False


def _safe_input(text: str) -> bool:
    return not re.search(
        r"(?i)(?:https?://[^/\s]*@|(?:authorization|cookie|password|secret|token|api[-_]?key)[\s\x22']*[:=]|bearer\s+)",
        text,
    )


class WarmBrowserSessionState:
    """Thread-safe controller owning one persistent VisiblePlaywrightDriver."""

    def __init__(
        self,
        *,
        state_file: Optional[Path],
        token: str,
        driver_factory: Optional[DriverFactory] = None,
        idle_timeout_s: float = 600.0,
    ) -> None:
        self.state_file = state_file.resolve() if state_file else None
        self.token = token
        self._driver_factory: DriverFactory = driver_factory or _default_driver_factory
        self.idle_timeout_s = max(5.0, idle_timeout_s)
        self.started_at = time.monotonic()
        self.last_activity = self.started_at
        self._lock = threading.Lock()
        self.driver: Optional[VisiblePlaywrightDriver] = None
        self.collector: Optional[CuEvidenceCollector] = None
        self.evidence_dir: Optional[Path] = None
        self.current_url: str = ""
        self.storage_state: Optional[Path] = None
        self.step_seq: int = 0
        self.closing = False
        self.closed = threading.Event()
        self.record_trace = False
        self.navigation_seq = 0
        self.trace_finalized = False
        self._provider_lease: Optional[Any] = None
        self._resume_pointer: Optional[Dict[str, object]] = None
        from tools.computer_use.runtime import ScopedLeaseRegistry
        self._scoped_leases = ScopedLeaseRegistry()

    def bind_scoped_lease(self, lease: Any, *, now: Optional[float] = None) -> bool:
        """Acquire a scoped authorization lease tied to this warm session."""
        return self._scoped_leases.acquire("active", lease, now=now)

    def can_reuse_scoped_lease(
        self,
        *,
        owner: str,
        workspace: str,
        host: str,
        window_id: str,
        grant_digest: str,
        min_epoch: int,
        now: Optional[float] = None,
    ) -> bool:
        """Verify owner, workspace, host, window, grant, epoch, and health before reuse."""
        return self._scoped_leases.validate_reuse(
            "active",
            owner=owner,
            workspace=workspace,
            host=host,
            window_id=window_id,
            grant_digest=grant_digest,
            min_epoch=min_epoch,
            now=now,
        )

    def revoke_scoped_lease(self, *, owner: str) -> bool:
        """Revoke the active scoped lease when caller ownership matches."""
        return self._scoped_leases.revoke("active", owner=owner)

    def touch(self) -> None:
        self.last_activity = time.monotonic()

    def bind_provider_lease(self, lease: Any, *, now: Optional[float] = None) -> None:
        """Bind a scoped, non-expired provider lease to this warm session."""
        ts = time.monotonic() if now is None else float(now)
        fields = (
            getattr(lease, "profile_id", ""),
            getattr(lease, "project_id", ""),
            getattr(lease, "provider_id", ""),
            getattr(lease, "model_id", ""),
            getattr(lease, "grant_digest", ""),
        )
        if not all(isinstance(v, str) and v.strip() for v in fields) or float(getattr(lease, "expires_at", 0.0)) <= ts:
            raise ValueError("Invalid or expired provider lease")
        with self._lock:
            self._provider_lease = lease
            self._resume_pointer = None

    def invalidate_provider_lease(self) -> None:
        """Drop warm provider lease and resume pointer without auto-switching."""
        with self._lock:
            self._provider_lease = None
            self._resume_pointer = None

    def mark_provider_quota_exhausted(self, *, obs_hash: str, detail: str = "") -> Dict[str, object]:
        """Record a sanitized resume pointer on quota exhaustion without leaking secrets."""
        from tools.computer_use.planner_cli import classify_provider_failure, sanitize_resume_pointer

        with self._lock:
            lease = self._provider_lease
            if lease is None:
                raise ValueError("No active provider lease to pause")
            reason = classify_provider_failure(detail or "quota_exhausted")
            if reason == "provider_error":
                reason = "quota_exhausted"
            pointer = sanitize_resume_pointer(
                profile_id=lease.profile_id,
                project_id=lease.project_id,
                provider_id=lease.provider_id,
                model_id=lease.model_id,
                last_step_seq=self.step_seq,
                obs_hash=obs_hash,
                reason=reason,
            )
            self._resume_pointer = pointer
            return dict(pointer)

    def can_resume_provider_lease(
        self,
        *,
        profile_id: str,
        project_id: str,
        provider_id: str,
        model_id: str,
        grant_digest: str,
        explicit_resume: bool,
        fresh_obs_hash: str,
        now: Optional[float] = None,
    ) -> bool:
        """Require exact lease match, explicit resume, and a fresh non-empty observation hash."""
        from tools.computer_use.planner_cli import can_reuse_provider_lease

        with self._lock:
            if not explicit_resume:
                return False
            if not can_reuse_provider_lease(
                self._provider_lease,
                profile_id=profile_id,
                project_id=project_id,
                provider_id=provider_id,
                model_id=model_id,
                grant_digest=grant_digest,
                now=now,
            ):
                self._provider_lease = None
                self._resume_pointer = None
                return False
            clean_obs = (fresh_obs_hash or "").strip()
            if not clean_obs:
                return False
            if self._resume_pointer is not None and clean_obs == str(self._resume_pointer.get("obs_hash") or ""):
                return False
            self._resume_pointer = None
            return True

    def status(self) -> Dict[str, object]:
        with self._lock:
            lease = self._provider_lease
            lease_summary = (
                {
                    "profile_id": lease.profile_id,
                    "project_id": lease.project_id,
                    "provider_id": lease.provider_id,
                    "model_id": lease.model_id,
                    "expires_at": lease.expires_at,
                }
                if lease is not None
                else None
            )
            return {
                "ok": True,
                "running": self.driver is not None,
                "pid": os.getpid(),
                "url": self.current_url,
                "storage_state_loaded": self.storage_state is not None,
                "evidence_dir": str(self.evidence_dir) if self.evidence_dir else None,
                "uptime_s": round(time.monotonic() - self.started_at, 3),
                "step_seq": self.step_seq,
                "provider_lease": lease_summary,
                "resume_pointer": dict(self._resume_pointer) if self._resume_pointer is not None else None,
            }

    def open_browser(self, body: Dict[str, object]) -> Dict[str, object]:
        url = body.get("url")
        record = body.get("record_trace", False)
        if not isinstance(record, bool):
            return {"ok": False, "error": "record_trace must be boolean"}
        if not isinstance(url, str) or not url.strip() or not _safe_input(url):
            return {"ok": False, "error": "url is required"}
        headless = bool(body.get("headless", False))
        raw_profile = body.get("profile_dir")
        profile_path = (
            Path(str(raw_profile)).resolve()
            if isinstance(raw_profile, str) and raw_profile.strip()
            else None
        )
        storage_state_path, ss_err = _validate_storage_state_path(body.get("storage_state"))
        if ss_err is not None:
            return {"ok": False, "error": ss_err}
        if profile_path is not None and storage_state_path is not None:
            return {"ok": False, "error": "Cannot combine profile_dir and storage_state"}
        ev_dir = Path(str(body.get("evidence_dir", DEFAULT_EVIDENCE_DIR))).resolve()
        shots_dir = ev_dir / "shots"

        with self._lock:
            self.touch()
            if self.trace_finalized or (self.driver and record and not self.record_trace):
                return {"ok": False, "error": "Open a new session to record a new trace"}
            policy = evaluate_cu_policy("goto", url, url, mode="drive", app_name="Google Chrome",
                                        allowed_apps=(), deny_apps=(), target_env=self.current_url)
            if not policy.allowed or policy.requires_confirmation:
                return {"ok": False, "error": "Navigation denied"}
            if self.driver is None:
                drv = self._driver_factory(profile_path, headless, shots_dir)
                start_url = "" if url == "about:blank" else url
                launch_kwargs: Dict[str, Any] = {"start_url": start_url, "record_trace": record}
                if storage_state_path is not None:
                    launch_kwargs["storage_state"] = storage_state_path
                launch_res = asyncio.run(drv.launch(**launch_kwargs))
                if not launch_res.get("ok"):
                    asyncio.run(drv.close())
                    return {"ok": False, "error": launch_res}
                self.record_trace = record
                self.driver = drv
                self.storage_state = storage_state_path
                self.evidence_dir = ev_dir
                self.collector = CuEvidenceCollector(output_dir=ev_dir, session_id="cu-session")
                self.current_url = str(launch_res.get("url", url))
                self.step_seq = 0
                if start_url:
                    self._record_navigation(url, True)
                return {
                    "ok": True,
                    "reused": False,
                    "status": launch_res.get("status", "ready"),
                    "launch": launch_res,
                    "evidence_dir": str(ev_dir),
                }
            if storage_state_path is not None and storage_state_path != self.storage_state:
                return {"ok": False, "error": "Close the active session before switching storage_state"}
            goto_res = asyncio.run(
                self.driver.dispatch("goto", url, mode="drive", capture_screenshot=False)
            )
            self._record_navigation(url, goto_res.ok)
            if goto_res.ok:
                self.current_url = url
            return {
                "ok": goto_res.ok,
                "status": self.driver.last_result.get("status", "ready" if goto_res.ok else "step_failed"),
                "reused": True,
                "evidence_dir": str(self.evidence_dir or ev_dir),
            }

    def _record_navigation(self, url: str, ok: bool) -> None:
        assert self.collector is not None
        self.navigation_seq += 1
        self.collector.record_action(action_id=f"open-{self.navigation_seq}", action="goto",
                                     selector=url, value="", mode="drive", surface="playwright",
                                     ok=ok, latency_ms=0.0, replay={"value": ""})

    def export_playwright(self, body: Dict[str, object]) -> Dict[str, object]:
        from tools.computer_use.session_export import export_session

        with self._lock:
            self.touch()
            if self.driver is None or self.collector is None:
                return {"ok": False, "error": "No warm browser open"}
            try:
                return export_session(self.collector, body, self._finish_trace if self.record_trace else None)
            except (ValueError, OSError, RuntimeError, KeyError, zipfile.BadZipFile) as exc:
                return {"ok": False, "error": str(exc)}

    def _finish_trace(self) -> str:
        assert self.driver is not None
        self.trace_finalized = True
        asyncio.run(self.driver.finish_trace())
        return self.driver.trace_digest

    def observe(self, body: Dict[str, object]) -> Dict[str, object]:
        raw_max = body.get("max_nodes", 120)
        max_nodes = int(raw_max) if isinstance(raw_max, (int, float)) else 120
        with self._lock:
            self.touch()
            if self.driver is None:
                return {"ok": False, "error": "No warm browser open. Call open first."}
            obs = asyncio.run(self.driver.observe_masked("Google Chrome", max_nodes=max_nodes))
            if isinstance(obs.get("url"), str):
                self.current_url = str(obs["url"])
            return obs

    def _parse_act_step(self, raw_step: object) -> Tuple[Optional[Tuple[str, str, str, bool]], Optional[Dict[str, object]]]:
        if not isinstance(raw_step, dict):
            return None, {"ok": False, "error": "Each step must be an object"}
        if not all(isinstance(raw_step.get(k, ""), str) for k in ("action", "target", "value")):
            return None, {"ok": False, "error": "Expected strings for action, target and value"}
        action = str(raw_step.get("action", "")).strip().lower()
        target = str(raw_step.get("target", "")).strip()
        value = str(raw_step.get("value", ""))
        if not action or (action.startswith("assert_") and not (value or target).strip()):
            return None, {"ok": False, "error": "Empty action or assertion"}
        if not _safe_input(action) or not _safe_input(target) or not _safe_input(value):
            return None, {"ok": False, "status": "needs_human", "error": "Sensitive input blocked"}
        return (action, target, value, bool(raw_step.get("requires_confirmation", False))), None

    def _dispatch_act_step(
        self,
        driver: VisiblePlaywrightDriver,
        collector: CuEvidenceCollector,
        action: str,
        target: str,
        value: str,
        effective_mode: CuMode,
        want_shot: bool,
    ) -> Tuple[bool, Dict[str, object]]:
        receipt = asyncio.run(driver.dispatch(action, target, mode=effective_mode, value=value, capture_screenshot=want_shot))
        details = driver.last_result
        if isinstance(details.get("url"), str):
            self.current_url = str(details["url"])
        replay: Dict[str, object] = {key: details[key] for key in ("locator", "destination") if key in details}
        replay["value"] = "[REDACTED]" if value and action in ("type", "fill", "dialog") else value
        self.step_seq += 1
        collector.record_action(
            action_id=f"sess-{self.step_seq}",
            action=action,
            selector=target,
            value=value,
            mode=effective_mode,
            surface="playwright",
            ok=receipt.ok,
            latency_ms=receipt.latency_ms,
            error_code=receipt.error_code,
            replay=replay,
        )
        entry: Dict[str, object] = {
            "action": action,
            "target": target,
            "ok": receipt.ok,
            "latency_ms": round(receipt.latency_ms, 2),
            "error_code": receipt.error_code,
            **{k: details[k] for k in ("tabs", "error", "detail") if k in details},
        }
        return receipt.ok, entry

    def _execute_act_batch(
        self,
        driver: VisiblePlaywrightDriver,
        collector: CuEvidenceCollector,
        raw_steps: List[object],
        mode: CuMode,
        confirm_external: bool,
        shot_every: bool,
    ) -> Dict[str, object]:
        results: List[Dict[str, object]] = []
        passed = 0
        failed = 0
        batch_len = len(raw_steps)
        for idx, raw_step in enumerate(raw_steps):
            parsed, err_resp = self._parse_act_step(raw_step)
            if err_resp is not None or parsed is None:
                return err_resp or {"ok": False, "error": "Invalid step"}
            action, target, value, req_confirm = parsed
            policy = evaluate_cu_policy(
                action, value or target, target, mode=mode, app_name="Google Chrome",
                allowed_apps=(), deny_apps=("1Password", "Keychain Access", "Terminal"),
                capabilities=driver.capabilities(), target_env=self.current_url,
            )
            if not policy.allowed:
                failed += 1
                results.append({"action": action, "target": target, "ok": False,
                                "error_code": policy.error_code, "reason": policy.reason})
                return {"ok": False, "status": "stopped", "passed_steps": passed, "failed_steps": failed,
                        "steps": results, "evidence_chain_valid": collector.verify_chain()}
            if (policy.requires_confirmation or req_confirm) and not confirm_external:
                preview = value if action not in ("type", "fill", "dialog", "mock_route") else "[REDACTED]"
                draft = build_bug_comment_preview(
                    issue_ref=target, target_url=self.current_url,
                    failed_steps=(preview or f"{action} on {target}",),
                    evidence_dir=str(collector.output_dir),
                )
                return {"ok": False, "status": "needs_human", "bug_draft": draft, "passed_steps": passed,
                        "failed_steps": failed, "steps": results, "evidence_chain_valid": collector.verify_chain()}
            want_shot = shot_every or idx == batch_len - 1 or action.lower().startswith("assert_")
            ok, entry = self._dispatch_act_step(driver, collector, action, target, value, policy.effective_mode, want_shot)
            results.append(entry)
            if ok:
                passed += 1
            else:
                failed += 1
                break
        shots_dir = collector.output_dir / "shots"
        shots = sorted(str(p) for p in shots_dir.glob("*.png")) if shots_dir.is_dir() else []
        return {"ok": failed == 0, "status": "done" if failed == 0 else driver.last_result.get("status", "step_failed"),
                "passed_steps": passed, "failed_steps": failed, "steps": results,
                "evidence_chain_valid": collector.verify_chain(), "screenshots": shots}

    def act(self, body: Dict[str, object]) -> Dict[str, object]:
        raw_steps = body.get("steps", [])
        if not isinstance(raw_steps, list) or len(raw_steps) > MAX_BATCH_STEPS:
            return {"ok": False, "error": f"steps must be a list of at most {MAX_BATCH_STEPS} items"}
        if body.get("mode", "drive") not in ("drive", "background", "read-only", "dry-run"):
            return {"ok": False, "error": "Invalid mode"}
        mode = _as_mode(body.get("mode", "drive"))
        confirm_external = body.get("confirm_external") is True
        shot_every = bool(body.get("screenshot_every_step", False))

        with self._lock:
            self.touch()
            if self.driver is None or self.collector is None:
                return {"ok": False, "error": "No warm browser open. Call open first."}
            if not self.collector.verify_chain():
                return {"ok": False, "error": "Invalid evidence chain"}
            if self.trace_finalized:
                return {"ok": False, "error": "Trace finalized. Start a new browser session."}
            return self._execute_act_batch(self.driver, self.collector, raw_steps, mode, confirm_external, shot_every)

    def save_storage_state(self, body: Dict[str, object]) -> Dict[str, object]:
        """Atomically persist browser auth state with owner-only permissions without echoing secrets."""
        raw_out = body.get("out")
        if not isinstance(raw_out, str) or not raw_out.strip() or "\x00" in raw_out:
            return {"ok": False, "error": "Invalid storage_state output path"}
        raw_dest = Path(raw_out.strip()).expanduser()
        if raw_dest.is_symlink() or raw_dest.is_dir():
            return {"ok": False, "error": "storage_state output path must be a regular file"}
        dest = raw_dest.resolve()
        if dest.is_dir():
            return {"ok": False, "error": "storage_state output path must be a regular file"}
        with self._lock:
            self.touch()
            if self.driver is None:
                return {"ok": False, "error": "No warm browser open. Call open first."}
            dest.parent.mkdir(parents=True, exist_ok=True)
            fd, name = tempfile.mkstemp(dir=dest.parent, prefix=".storage-state-")
            tmp = Path(name)
            try:
                os.close(fd)
                _restrict_file_owner_only(tmp)
                res = asyncio.run(self.driver.save_storage_state(tmp))
                if not res.get("ok"):
                    return {"ok": False, "error": res.get("error", "Failed to save storage_state")}
                tmp.replace(dest)
                cookies_count = res.get("cookies_count", 0)
                origins_count = res.get("origins_count", 0)
                return {
                    "ok": True,
                    "path": str(dest),
                    "cookies_count": cookies_count if isinstance(cookies_count, int) else 0,
                    "origins_count": origins_count if isinstance(origins_count, int) else 0,
                }
            finally:
                tmp.unlink(missing_ok=True)

    def close_browser(self) -> Dict[str, object]:
        with self._lock:
            self.closing = True
            self.closed.set()
            drv = self.driver
            self.driver = None
            self.collector = None
            self.current_url = ""
            self.storage_state = None
            response: Dict[str, object] = {"ok": True, "closed": True}
            if drv is not None:
                try:
                    asyncio.run(drv.close())
                except (OSError, ValueError, RuntimeError, KeyError, zipfile.BadZipFile, subprocess.TimeoutExpired) as exc:
                    response.update(ok=False, error=f"Browser or trace close failed ({type(exc).__name__})")
            if self.state_file:
                _remove_state_file(self.state_file)
            return response


class SessionLoopbackServer(ThreadingHTTPServer):
    """Loopback ThreadingHTTPServer carrying WarmBrowserSessionState."""

    allow_reuse_address = True

    def __init__(
        self,
        server_address: Tuple[str, int],
        state: WarmBrowserSessionState,
    ) -> None:
        self.state = state
        super().__init__(server_address, _SessionRequestHandler)


class _SessionRequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        _LOGGER.debug(format, *args)

    def _send_json(self, status_code: int, payload: Dict[str, object]) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _authorized(self) -> bool:
        srv = self.server
        if not isinstance(srv, SessionLoopbackServer):
            return False
        provided = self.headers.get(TOKEN_HEADER, "")
        return bool(provided) and hmac.compare_digest(provided, srv.state.token)

    def _read_body_dict(self) -> Dict[str, object]:
        raw_len = self.headers.get("Content-Length", "0")
        length = int(raw_len) if raw_len.isdigit() else 0
        if length <= 0:
            return {}
        data = json.loads(self.rfile.read(length).decode("utf-8"))
        return dict(data) if isinstance(data, dict) else {}

    def do_GET(self) -> None:
        if not self._authorized():
            self._send_json(403, {"ok": False, "error": "Unauthorized"})
            return
        srv = self.server
        assert isinstance(srv, SessionLoopbackServer)
        if self.path == "/status":
            self._send_json(200, srv.state.status())
            return
        self._send_json(404, {"ok": False, "error": "Not found"})

    def do_POST(self) -> None:
        if not self._authorized():
            self._send_json(403, {"ok": False, "error": "Unauthorized"})
            return
        srv = self.server
        assert isinstance(srv, SessionLoopbackServer)
        try:
            body = self._read_body_dict()
        except ValueError as exc:
            self._send_json(400, {"ok": False, "error": f"Invalid JSON: {exc}"})
            return

        if self.path == "/open":
            res = srv.state.open_browser(body)
            self._send_json(200 if res.get("ok") else 400, res)
            return
        if self.path == "/observe":
            res = srv.state.observe(body)
            self._send_json(200 if res.get("ok") else 400, res)
            return
        if self.path == "/act":
            res = srv.state.act(body)
            self._send_json(200, res)
            return
        if self.path == "/export":
            self._send_json(200, srv.state.export_playwright(body))
            return
        if self.path == "/save_storage_state":
            res = srv.state.save_storage_state(body)
            self._send_json(200 if res.get("ok") else 400, res)
            return
        if self.path == "/close":
            res = srv.state.close_browser()
            self._send_json(200, res)
            threading.Thread(target=srv.shutdown, daemon=True).start()
            return
        self._send_json(404, {"ok": False, "error": "Not found"})


def create_daemon_server(
    *,
    state_file: Path = DEFAULT_STATE_FILE,
    driver_factory: Optional[DriverFactory] = None,
    idle_timeout_s: float = 600.0,
) -> Tuple[SessionLoopbackServer, Dict[str, object]]:
    """Create loopback HTTP daemon bound to 127.0.0.1:0 and write 0600 state file."""
    token = secrets.token_hex(32)
    resolved_state = state_file.resolve()
    state = WarmBrowserSessionState(
        state_file=resolved_state,
        token=token,
        driver_factory=driver_factory,
        idle_timeout_s=idle_timeout_s,
    )
    server = SessionLoopbackServer(("127.0.0.1", 0), state)
    port = int(server.server_address[1])
    info: Dict[str, object] = {
        "host": "127.0.0.1",
        "port": port,
        "pid": os.getpid(),
        "token": token,
        "started_at": time.time(),
    }
    _write_state_file(resolved_state, info)
    return server, info


def session_request(
    method: str,
    endpoint: str,
    body: Optional[Dict[str, object]] = None,
    *,
    state_file: Path = DEFAULT_STATE_FILE,
    timeout_s: float = 20.0,
) -> Dict[str, object]:
    """Send an authenticated loopback request to the warm browser session daemon."""
    resolved = state_file.resolve()
    info = _read_state_file(resolved)
    if info is None:
        return {"ok": False, "error": "No active warm browser session"}
    raw_pid = info.get("pid")
    if isinstance(raw_pid, int) and not _pid_alive(raw_pid):
        _remove_state_file(resolved)
        return {"ok": False, "error": "Stale warm browser session cleaned up"}
    host = str(info.get("host", "127.0.0.1"))
    if host not in ("127.0.0.1", "::1", "localhost"):
        return {"ok": False, "error": "Refusing non-loopback session host"}
    port = info.get("port")
    token = str(info.get("token", ""))
    url = f"http://{host}:{port}{endpoint}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {TOKEN_HEADER: token}
    if data is not None:
        headers["Content-Type"] = "application/json"

    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        _NoRedirectHandler(),
    )
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with opener.open(req, timeout=timeout_s) as resp:  # nosec B310
            parsed = json.loads(resp.read().decode("utf-8"))
            return dict(parsed) if isinstance(parsed, dict) else {"ok": False, "error": "Bad JSON reply"}
    except urllib.error.HTTPError as exc:
        try:
            err_data = json.loads(exc.read().decode("utf-8"))
            if isinstance(err_data, dict):
                return dict(err_data)
        except ValueError as err:
            _LOGGER.debug("Invalid error response: %s", err)
        return {"ok": False, "http_status": exc.code, "error": str(exc.reason)}
    except (OSError, ValueError) as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def _windows_daemon_creationflags(*, allow_breakaway: bool = True) -> int:
    """Return Windows creation flags detaching the daemon from the parent shell and Job Object."""
    flags = getattr(subprocess, "DETACHED_PROCESS", 0x00000008) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
    if allow_breakaway:
        flags |= getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0x01000000)
    return flags


def _daemon_popen_kwargs(*, platform: Optional[str] = None, allow_breakaway: bool = True) -> Dict[str, Any]:
    """Build cross-platform subprocess.Popen kwargs for a detached background daemon."""
    plat = sys.platform if platform is None else platform
    kwargs: Dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
        "shell": False,
    }
    if plat == "win32":
        kwargs["creationflags"] = _windows_daemon_creationflags(allow_breakaway=allow_breakaway)
    else:
        kwargs["start_new_session"] = True
    return kwargs


def _spawn_daemon_process(
    cmd: List[str],
    *,
    cwd: str,
    platform: Optional[str] = None,
    popen_fn: Callable[..., Any] = subprocess.Popen,
) -> Any:
    """Spawn the daemon detached; retry without CREATE_BREAKAWAY_FROM_JOB if the Job denies it."""
    plat = sys.platform if platform is None else platform
    if plat == "win32":
        try:
            return popen_fn(cmd, cwd=cwd, **_daemon_popen_kwargs(platform=plat, allow_breakaway=True))  # nosec B603
        except OSError as exc:
            if isinstance(exc, PermissionError) or getattr(exc, "winerror", None) == 5:
                return popen_fn(cmd, cwd=cwd, **_daemon_popen_kwargs(platform=plat, allow_breakaway=False))  # nosec B603
            raise
    return popen_fn(cmd, cwd=cwd, **_daemon_popen_kwargs(platform=plat, allow_breakaway=False))  # nosec B603


def start_daemon_background(
    *,
    state_file: Path = DEFAULT_STATE_FILE,
    idle_timeout_s: float = 600.0,
    ready_timeout_s: float = 5.0,
) -> Dict[str, object]:
    """Ensure a warm loopback session daemon is running in the background (shell=False)."""
    resolved = state_file.resolve()
    existing = _read_state_file(resolved)
    if existing is not None:
        raw_pid = existing.get("pid")
        if isinstance(raw_pid, int) and _pid_alive(raw_pid):
            st = session_request("GET", "/status", state_file=resolved, timeout_s=1.0)
            if st.get("ok"):
                return st
        _remove_state_file(resolved)

    repo_root = str(Path(__file__).resolve().parents[2])
    child = _spawn_daemon_process(
        [
            sys.executable,
            "-m",
            "tools.computer_use.session_daemon",
            "--state-file",
            str(resolved),
            "--idle-timeout",
            str(idle_timeout_s),
        ],
        cwd=repo_root,
    )
    deadline = time.monotonic() + max(0.5, ready_timeout_s)
    while time.monotonic() < deadline:
        st = session_request("GET", "/status", state_file=resolved, timeout_s=0.5)
        if st.get("ok"):
            return st
        try:
            code = child.wait(timeout=min(0.05, max(0.0, deadline - time.monotonic())))
        except subprocess.TimeoutExpired:
            continue
        return {"ok": False, "error": f"Browser daemon exited before readiness ({code})"}
    return {"ok": False, "error": "Timed out waiting for warm browser session daemon"}


def session_open(
    url: str,
    *,
    headless: bool = False,
    record_trace: bool = False,
    profile_dir: Optional[str] = None,
    storage_state: Optional[str] = None,
    evidence_dir: str = str(DEFAULT_EVIDENCE_DIR),
    state_file: Path = DEFAULT_STATE_FILE,
) -> Dict[str, object]:
    """Start daemon if needed and open/reuse a warm browser session."""
    started = start_daemon_background(state_file=state_file)
    if not started.get("ok"):
        return started
    body: Dict[str, object] = {
        "url": url,
        "headless": headless,
        "record_trace": record_trace,
        "evidence_dir": evidence_dir,
    }
    if profile_dir:
        body["profile_dir"] = profile_dir
    if storage_state:
        body["storage_state"] = storage_state
    return session_request("POST", "/open", body, state_file=state_file, timeout_s=30.0)


def session_save_storage_state(
    out: str,
    *,
    state_file: Path = DEFAULT_STATE_FILE,
) -> Dict[str, object]:
    """Save the active warm browser session storage_state atomically with owner-only access."""
    return session_request("POST", "/save_storage_state", {"out": out}, state_file=state_file, timeout_s=15.0)


def session_observe(
    *,
    max_nodes: int = 120,
    state_file: Path = DEFAULT_STATE_FILE,
) -> Dict[str, object]:
    """Observe live @eN elements and errors from the active warm browser."""
    return session_request(
        "POST",
        "/observe",
        {"max_nodes": max_nodes},
        state_file=state_file,
        timeout_s=15.0,
    )


def session_act(
    steps: List[Dict[str, object]],
    *,
    mode: CuMode = "drive",
    confirm_external: bool = False,
    screenshot_every_step: bool = False,
    state_file: Path = DEFAULT_STATE_FILE,
) -> Dict[str, object]:
    """Execute a batched action/assert request on the active warm browser."""
    return session_request(
        "POST",
        "/act",
        {
            "steps": steps,
            "mode": mode,
            "confirm_external": confirm_external,
            "screenshot_every_step": screenshot_every_step,
        },
        state_file=state_file,
        timeout_s=45.0,
    )


def session_export_playwright(
    out: str, *, target: str = "playwright-ts", state_file: Path = DEFAULT_STATE_FILE,
) -> Dict[str, object]:
    return session_request("POST", "/export", {"out": out, "target": target}, state_file=state_file)


def session_status(*, state_file: Path = DEFAULT_STATE_FILE) -> Dict[str, object]:
    """Inspect active warm browser daemon status."""
    return session_request("GET", "/status", state_file=state_file, timeout_s=2.0)


def session_close(*, state_file: Path = DEFAULT_STATE_FILE) -> Dict[str, object]:
    """Close warm browser and shut down the loopback daemon."""
    res = session_request("POST", "/close", {}, state_file=state_file, timeout_s=10.0)
    _remove_state_file(state_file.resolve())
    return res


def _serve_forever(state_file: Path, idle_timeout_s: float) -> int:
    server, _info = create_daemon_server(state_file=state_file, idle_timeout_s=idle_timeout_s)

    def _stop_handler(_signum: int, _frame: object) -> None:
        server.state.close_browser()
        threading.Thread(target=server.shutdown, daemon=True).start()

    for sig_name in ("SIGTERM", "SIGINT"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            signal.signal(sig, _stop_handler)

    def _idle_watchdog() -> None:
        while not server.state.closing:
            if (time.monotonic() - server.state.last_activity) >= idle_timeout_s:
                server.state.close_browser()
                threading.Thread(target=server.shutdown, daemon=True).start()
                return
            server.state.closed.wait(max(0.0, idle_timeout_s - (time.monotonic() - server.state.last_activity)))

    threading.Thread(target=_idle_watchdog, daemon=True).start()
    try:
        server.serve_forever()
    finally:
        server.state.close_browser()
        server.server_close()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Synapse warm loopback browser session daemon")
    parser.add_argument("--state-file", default=str(DEFAULT_STATE_FILE))
    parser.add_argument("--idle-timeout", type=float, default=600.0)
    args = parser.parse_args()
    return _serve_forever(Path(args.state_file), float(args.idle_timeout))


if __name__ == "__main__":
    raise SystemExit(main())
