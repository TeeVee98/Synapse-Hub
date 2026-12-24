# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Pure-stdlib multi-app native desktop driver (macOS AX/JXA, zero shell interpolation)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Callable, Dict, List, Optional, Tuple

from tools.computer_use.contracts import (
    CuActionReceiptDTO,
    CuMode,
    CuSidecarCapabilitiesDTO,
    DisplayServer,
    LiveActionStepDTO,
    LiveTurnPlanDTO,
    SidecarOsName,
)
from tools.computer_use.grounding.ax_matcher import fold_diacritics
import tools.computer_use.instant_launcher as instant_launcher
from tools.computer_use.policy_guard import evaluate_cu_policy, redact_sensitive_summary

DesktopRunner = Callable[[List[str]], Tuple[int, str, str]]

_SENSITIVE_ROLES = frozenset({"AXSecureTextField"})
_SENSITIVE_LABEL_RE = re.compile(r"(?:password|passwd|pwd|otp|passcode|pin|secret|cvv|token)", re.IGNORECASE)
_ACCESSIBILITY_ERR_RE = re.compile(
    r"(?:not allowed assistive access|-25211|\b1002\b|accessibility permission|assistive)",
    re.IGNORECASE,
)
_KEY_CODES: Dict[str, int] = {
    "return": 36,
    "enter": 36,
    "tab": 48,
    "space": 49,
    "delete": 51,
    "backspace": 51,
    "escape": 53,
    "esc": 53,
    "left": 123,
    "right": 124,
    "down": 125,
    "up": 126,
}
_MODIFIER_MAP: Dict[str, str] = {
    "cmd": "command down",
    "command": "command down",
    "ctrl": "control down",
    "control": "control down",
    "opt": "option down",
    "option": "option down",
    "alt": "option down",
    "shift": "shift down",
}

_JXA_OBSERVE = r"""
function run(argv) {
  var requested = argv.length > 0 ? argv[0] : "";
  var limit = argv.length > 1 ? Math.max(1, Math.min(200, parseInt(argv[1], 10) || 60)) : 60;
  var se = Application("System Events");
  var procs = se.processes.whose({backgroundOnly: false});
  var running = [];
  var frontApp = "";
  for (var i = 0; i < procs.length; i++) {
    try {
      var p = procs[i];
      var nm = String(p.name());
      running.push(nm);
      if (p.frontmost()) { frontApp = nm; }
    } catch (e) {}
  }
  var targetName = requested || frontApp;
  var title = "";
  var elements = [];
  var errMsg = "";
  if (targetName) {
    try {
      var proc = se.processes.byName(targetName);
      var wins = proc.windows();
      if (wins.length > 0) {
        var win = wins[0];
        try { title = String(win.name() || ""); } catch (e) {}
        var seen = 0;
        var queue = [];
        try {
          var kids = win.uiElements();
          for (var k = 0; k < kids.length; k++) { queue.push(kids[k]); }
        } catch (e) { errMsg = String(e); }
        while (queue.length > 0 && seen < limit) {
          var el = queue.shift();
          try {
            var role = String(el.role() || "");
            var label = "";
            try { label = String(el.name() || el.title() || el.description() || ""); } catch (e) {}
            if (role === "AXSecureTextField") {
              label = "[REDACTED_PASSWORD_FIELD]";
            }
            if (label && (role === "AXButton" || role === "AXTextField" || role === "AXTextArea" || role === "AXSecureTextField" || role === "AXCheckBox" || role === "AXRadioButton" || role === "AXMenuItem" || role === "AXPopUpButton" || role === "AXStaticText")) {
              seen += 1;
              elements.push({ref: "@ax" + seen, role: role, label: label.slice(0, 100), sensitive: role === "AXSecureTextField"});
            }
            var ch = el.uiElements();
            for (var c = 0; c < ch.length && queue.length < limit * 3; c++) { queue.push(ch[c]); }
          } catch (e) {}
        }
      }
    } catch (e) {
      errMsg = String(e);
    }
  }
  return JSON.stringify({app: targetName, frontmost: frontApp, title: title, running_apps: running.slice(0, 40), elements: elements, error: errMsg});
}
"""

_JXA_CLICK = r"""
function run(argv) {
  var appName = argv[0];
  var label = argv[1];
  var se = Application("System Events");
  var proc = se.processes.byName(appName);
  proc.frontmost = true;
  var wins = proc.windows();
  if (wins.length === 0) { throw new Error("No active window"); }
  var queue = [wins[0]];
  var steps = 0;
  while (queue.length > 0 && steps < 400) {
    var el = queue.shift();
    steps += 1;
    try {
      var name = String(el.name() || el.title() || el.description() || "");
      if (name && name.toLowerCase() === label.toLowerCase()) {
        el.click();
        return "ok";
      }
      var kids = el.uiElements();
      for (var i = 0; i < kids.length; i++) { queue.push(kids[i]); }
    } catch (e) {}
  }
  throw new Error("Element not found");
}
"""

_JXA_TYPE = r"""
function run(argv) {
  var text = argv[0];
  var se = Application("System Events");
  se.keystroke(text);
  return "ok";
}
"""

_JXA_KEY = r"""
function run(argv) {
  var kind = argv[0];
  var keyVal = argv[1];
  var mods = argv.slice(2);
  var se = Application("System Events");
  if (kind === "code") {
    var code = parseInt(keyVal, 10);
    if (mods.length > 0) { se.keyCode(code, {using: mods}); }
    else { se.keyCode(code); }
  } else {
    if (mods.length > 0) { se.keystroke(keyVal, {using: mods}); }
    else { se.keystroke(keyVal); }
  }
  return "ok";
}
"""

_JXA_SCROLL = r"""
function run(argv) {
  var direction = argv[0];
  var se = Application("System Events");
  var code = direction === "up" ? 116 : 121;
  se.keyCode(code);
  return "ok";
}
"""


def _default_runner(argv: List[str]) -> Tuple[int, str, str]:
    proc = subprocess.run(
        argv,
        shell=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=8,
        check=False,
        encoding="utf-8",
        errors="replace",
    )
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def _parse_shortcut(raw: str) -> Optional[Tuple[str, str, List[str]]]:
    cleaned = (raw or "").strip().lower()
    if not cleaned:
        return None
    parts = [p.strip() for p in cleaned.split("+") if p.strip()]
    if not parts:
        return None
    mods: List[str] = []
    for mod in parts[:-1]:
        mapped = _MODIFIER_MAP.get(mod)
        if mapped is None:
            return None
        if mapped not in mods:
            mods.append(mapped)
    key = parts[-1]
    if key in _KEY_CODES:
        return ("code", str(_KEY_CODES[key]), mods)
    if len(key) == 1 and key.isascii() and key.isalnum():
        return ("char", key, mods)
    return None


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


_STEP_SCREENSHOT_RE = re.compile(
    r"^(?:chup\s+man\s+hinh|screenshot|capture\s+screen)$",
    re.IGNORECASE,
)
_STEP_LIST_APPS_RE = re.compile(
    r"^(?:danh\s+sach\s+ung\s+dung|list\s+apps|running\s+apps|cac\s+ung\s+dung)$",
    re.IGNORECASE,
)
_OPEN_THEN_TYPE_RE = re.compile(
    r"^(?:mo|vao|open|launch|start)\s+(.+?)\s+(?:roi|va|and|then|,)\s*(?:go|nhap|dien|type|write)\s+['\"]?(.+?)['\"]?\s*$",
    re.IGNORECASE,
)
_OPEN_THEN_KEY_RE = re.compile(
    r"^(?:mo|vao|open|launch|start)\s+(.+?)\s+(?:roi|va|and|then|,)\s*(?:bam|nhan|press|hotkey|shortcut)\s+([a-z0-9+]+)\s*$",
    re.IGNORECASE,
)


def try_compile_desktop_command(
    goal: str,
    *,
    platform: Optional[str] = None,
    installed_apps: Optional[Dict[str, Tuple[str, str]]] = None,
) -> Optional[LiveTurnPlanDTO]:
    """Compile simple desktop commands (screenshot, list_apps, open+type, open+shortcut) in <1ms."""
    raw = (goal or "").strip()
    if not raw or raw.startswith(("[", "{")):
        return None
    plat = platform or sys.platform
    folded = fold_diacritics(raw).strip()
    if _STEP_SCREENSHOT_RE.fullmatch(folded):
        return LiveTurnPlanDTO(
            steps=(LiveActionStepDTO(surface="desktop_ax", action="screenshot", target="screen"),),
            done=True,
            summary="Capture desktop screenshot",
        )
    if _STEP_LIST_APPS_RE.fullmatch(folded):
        return LiveTurnPlanDTO(
            steps=(LiveActionStepDTO(surface="desktop_ax", action="list_apps", target="system"),),
            done=True,
            summary="List installed desktop apps",
        )
    discovered = installed_apps if installed_apps is not None else instant_launcher.discover_installed_apps(plat)
    m_type = _OPEN_THEN_TYPE_RE.match(folded)
    if m_type is not None:
        app_cmd = instant_launcher.resolve_instant_command(
            f"open {m_type.group(1)}", platform=plat, installed_apps=discovered
        )
        if app_cmd is not None and app_cmd.kind == "open_app":
            raw_match = _OPEN_THEN_TYPE_RE.match(raw)
            folded_text = m_type.group(2).strip()
            text_val = (
                raw_match.group(2).strip()
                if raw_match is not None
                else instant_launcher._extract_raw_query(raw.strip(), _OPEN_THEN_TYPE_RE, folded_text)
            )
            if text_val:
                return LiveTurnPlanDTO(
                    steps=(
                        LiveActionStepDTO(surface="desktop_ax", action="open_app", target=app_cmd.target),
                        LiveActionStepDTO(surface="desktop_ax", action="wait", target="0.4"),
                        LiveActionStepDTO(surface="desktop_ax", action="type", target="focused", value=text_val),
                    ),
                    done=True,
                    summary=f"Open {app_cmd.display_name} and type text",
                )
    m_key = _OPEN_THEN_KEY_RE.match(folded)
    if m_key is not None:
        app_cmd = instant_launcher.resolve_instant_command(
            f"open {m_key.group(1)}", platform=plat, installed_apps=discovered
        )
        if app_cmd is not None and app_cmd.kind == "open_app" and _parse_shortcut(m_key.group(2)) is not None:
            return LiveTurnPlanDTO(
                steps=(
                    LiveActionStepDTO(surface="desktop_ax", action="open_app", target=app_cmd.target),
                    LiveActionStepDTO(surface="desktop_ax", action="wait", target="0.4"),
                    LiveActionStepDTO(surface="desktop_ax", action="shortcut", target=m_key.group(2).lower()),
                ),
                done=True,
                summary=f"Open {app_cmd.display_name} and press {m_key.group(2).lower()}",
            )
    return None


class NativeDesktopDriver:
    """Controls any installed macOS desktop app safely via AX/JXA without shell injection."""

    def __init__(
        self,
        *,
        screenshot_dir: Optional[Path] = None,
        platform: Optional[str] = None,
        runner: Optional[DesktopRunner] = None,
        active_app: str = "",
    ) -> None:
        self.screenshot_dir = screenshot_dir
        self.platform = platform or sys.platform
        self._runner = runner or _default_runner
        self.active_app = active_app
        self.stopped = False
        self._last_elements: Dict[str, Dict[str, object]] = {}
        self._shot_counter = 0

    def capabilities(self) -> CuSidecarCapabilitiesDTO:
        os_name: SidecarOsName = "macos" if self.platform == "darwin" else ("windows" if self.platform == "win32" else "linux")
        display: DisplayServer = "quartz" if os_name == "macos" else ("wgc" if os_name == "windows" else "x11")
        return CuSidecarCapabilitiesDTO(
            os_name=os_name,
            display_server=display,
            supports_private_app=True,
            supports_background_ax=(os_name == "macos"),
            supports_password_mask=True,
            supports_killswitch=True,
            supports_draw=False,
        )

    def interrupt(self) -> None:
        self.stopped = True

    def _run_jxa(self, script: str, args: List[str]) -> Tuple[int, str, str]:
        return self._runner(["/usr/bin/osascript", "-l", "JavaScript", "-e", script, "--", *args])

    def _receipt(
        self,
        action: str,
        target: str,
        value: str,
        mode: CuMode,
        ok: bool,
        t0: float,
        error_code: Optional[str] = None,
    ) -> CuActionReceiptDTO:
        summary = redact_sensitive_summary(action, value, target)
        return CuActionReceiptDTO(
            action_id=f"desk-{int(time.time() * 1000)}",
            ok=ok,
            mode=mode,
            surface="desktop_ax",
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            evidence_sha256=_digest(f"{action}|{target}|{ok}|{summary}"),
            redacted_summary=summary,
            error_code=error_code,  # type: ignore[arg-type]
        )

    def _capture_shot(self) -> Optional[str]:
        if self.platform != "darwin" or self.screenshot_dir is None:
            return None
        self.screenshot_dir.mkdir(parents=True, exist_ok=True)
        self._shot_counter += 1
        dest = self.screenshot_dir / f"desktop-{self._shot_counter}.png"
        rc, _, _ = self._runner(["/usr/sbin/screencapture", "-x", str(dest)])
        if rc == 0 and dest.is_file():
            return dest.name
        return None

    async def observe_masked(self, app_name: str = "", *, max_nodes: int = 80) -> Dict[str, object]:
        installed = instant_launcher.discover_installed_apps(self.platform)
        installed_names = sorted({display for display, _ in installed.values()})[:80]
        requested = (app_name or self.active_app).strip()
        if requested.endswith(".app"):
            requested = Path(requested).stem
        if self.platform != "darwin":
            return {
                "ok": True,
                "surface": "desktop_ax",
                "app": requested,
                "title": "",
                "elements": [],
                "running_apps": [],
                "installed_apps": installed_names,
            }
        rc, out, err = self._run_jxa(_JXA_OBSERVE, [requested, str(max(1, min(200, max_nodes)))])
        if rc != 0:
            if _ACCESSIBILITY_ERR_RE.search(err + out):
                return {
                    "ok": True,
                    "surface": "desktop_ax",
                    "status": "needs_human",
                    "needs_permission": "accessibility",
                    "app": requested,
                    "elements": [],
                    "running_apps": [],
                    "installed_apps": installed_names,
                }
            return {
                "ok": False,
                "surface": "desktop_ax",
                "app": requested,
                "elements": [],
                "installed_apps": installed_names,
                "error": err.strip() or "Desktop observe failed",
            }
        try:
            parsed = json.loads(out)
        except json.JSONDecodeError:
            return {
                "ok": False,
                "surface": "desktop_ax",
                "app": requested,
                "elements": [],
                "installed_apps": installed_names,
                "error": "Invalid AX observation payload",
            }
        raw_err = str(parsed.get("error") or "")
        if _ACCESSIBILITY_ERR_RE.search(raw_err):
            return {
                "ok": True,
                "surface": "desktop_ax",
                "status": "needs_human",
                "needs_permission": "accessibility",
                "app": str(parsed.get("app") or requested),
                "elements": [],
                "running_apps": list(parsed.get("running_apps") or []),
                "installed_apps": installed_names,
            }
        elements: List[Dict[str, object]] = []
        self._last_elements.clear()
        for item in parsed.get("elements") or []:
            if not isinstance(item, dict):
                continue
            role = str(item.get("role") or "")
            label = str(item.get("label") or "")
            sensitive = bool(item.get("sensitive")) or role in _SENSITIVE_ROLES or bool(_SENSITIVE_LABEL_RE.search(label))
            if sensitive:
                label = "[REDACTED_PASSWORD_FIELD]"
            ref = str(item.get("ref") or "")
            entry: Dict[str, object] = {"ref": ref, "role": role, "label": label, "sensitive": sensitive}
            elements.append(entry)
            if ref:
                self._last_elements[ref] = entry
        app_seen = str(parsed.get("app") or requested)
        if app_seen:
            self.active_app = app_seen
        return {
            "ok": True,
            "surface": "desktop_ax",
            "app": app_seen,
            "title": str(parsed.get("title") or ""),
            "running_apps": list(parsed.get("running_apps") or []),
            "installed_apps": installed_names,
            "elements": elements,
        }

    def _is_sensitive_target(self, target: str) -> bool:
        cached = self._last_elements.get(target)
        if cached is not None and cached.get("sensitive"):
            return True
        return bool(_SENSITIVE_LABEL_RE.search(target or ""))

    def _resolve_open_target(self, target: str) -> Optional[str]:
        if instant_launcher.is_allowed_app_target(target, platform=self.platform):
            return target
        cmd = instant_launcher.resolve_instant_command(f"open {target}", platform=self.platform)
        if cmd is not None and cmd.kind == "open_app":
            return cmd.target
        return None

    async def dispatch(
        self,
        action: str,
        target: str = "",
        *,
        mode: CuMode = "drive",
        value: str = "",
        capture_screenshot: bool = False,
    ) -> CuActionReceiptDTO:
        t0 = time.perf_counter()
        verb = (action or "").strip().lower()
        if self.stopped:
            return self._receipt(verb, target, value, mode, False, t0, "CU_E007_KILLSWITCH_TRIPPED")
        policy = evaluate_cu_policy(
            verb,
            value or target,
            target,
            mode=mode,
            app_name=self.active_app or target or "Desktop",
            allowed_apps=(),
            deny_apps=(),
            capabilities=self.capabilities(),
        )
        if not policy.allowed:
            return self._receipt(verb, target, value, mode, False, t0, policy.error_code or "CU_E005_POLICY_BLOCKED")
        if policy.effective_mode != "drive":
            return self._receipt(verb, target, value, policy.effective_mode, True, t0)

        if verb in ("type", "fill") and self._is_sensitive_target(target):
            return self._receipt(verb, target, value, mode, False, t0, "CU_E004_PASSWORD_MASK_HOLD")

        ok = False
        err_code: Optional[str] = None
        if verb == "list_apps":
            ok = True
        elif verb == "wait":
            try:
                delay = float(value or target or "0.4")
            except ValueError:
                delay = 0.4
            time.sleep(min(max(delay, 0.05), 3.0))
            ok = True
        elif verb == "open_url":
            url_cmd = instant_launcher.InstantCommand("open_url_system", target, target, f"Open {target}")
            res = instant_launcher.execute_instant_command(url_cmd, mode="drive", platform=self.platform)
            ok = bool(res.get("ok"))
        elif verb in ("open_app", "focus_app"):
            resolved = self._resolve_open_target(target)
            if resolved is None:
                err_code = "CU_E005_POLICY_BLOCKED"
            else:
                cmd = instant_launcher.InstantCommand("open_app", resolved, Path(resolved).stem, f"Open {resolved}")
                def _wrap(argv: List[str]) -> Tuple[int, str]:
                    rc, out, err = self._runner(argv)
                    return rc, (err or out).strip()
                res = instant_launcher.execute_instant_command(cmd, mode="drive", platform=self.platform, runner=_wrap)
                ok = bool(res.get("ok"))
                if ok:
                    self.active_app = Path(resolved).stem
        elif verb == "screenshot":
            ok = self._capture_shot() is not None
        elif self.platform != "darwin":
            err_code = "CU_E001_SIDECAR_UNAVAILABLE"
        elif verb == "click":
            cached = self._last_elements.get(target)
            label = str(cached["label"]) if cached is not None else target
            app_name = self.active_app or "Finder"
            rc, _, _ = self._run_jxa(_JXA_CLICK, [app_name, label])
            ok = (rc == 0)
        elif verb in ("type", "fill"):
            rc, _, _ = self._run_jxa(_JXA_TYPE, [value or target])
            ok = (rc == 0)
        elif verb in ("press", "shortcut"):
            parsed = _parse_shortcut(value or target)
            if parsed is None:
                err_code = "CU_E005_POLICY_BLOCKED"
            else:
                kind, key_val, mods = parsed
                rc, _, _ = self._run_jxa(_JXA_KEY, [kind, key_val, *mods])
                ok = (rc == 0)
        elif verb == "scroll":
            direction = "up" if (value or target).strip().lower() == "up" else "down"
            rc, _, _ = self._run_jxa(_JXA_SCROLL, [direction])
            ok = (rc == 0)
        else:
            err_code = "CU_E005_POLICY_BLOCKED"

        if capture_screenshot and ok and verb != "screenshot":
            self._capture_shot()
        return self._receipt(verb, target, value, mode, ok, t0, err_code)
