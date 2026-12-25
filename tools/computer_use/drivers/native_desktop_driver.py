# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Native desktop driver for macOS AX/JXA and the Windows UI Automation bridge."""

from __future__ import annotations

import hashlib
import os
import json
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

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
_DESTRUCTIVE_LABEL_RE = re.compile(
    r"(?:delete|remove|xóa|xoa|send|gửi|gui|submit|publish|pay|purchase|thanh\s+toán|format|uninstall|reset\s+all)",
    re.IGNORECASE,
)


def _is_wsl_proc_version() -> bool:
    try:
        return "microsoft" in Path("/proc/version").read_text(encoding="utf-8", errors="ignore").lower()
    except OSError:
        return False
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
  if (!proc.frontmost()) throw new Error("Target application changed");
  var matches = [];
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
        if (el.role() !== "AXSecureTextField" && el.enabled()) matches.push(el);
      }
      var kids = el.uiElements();
      for (var i = 0; i < kids.length; i++) { queue.push(kids[i]); }
    } catch (e) {}
  }
  if (queue.length || matches.length !== 1 || !proc.frontmost()) throw new Error("Ambiguous target");
  matches[0].click();
  return "ok";
}
"""

_JXA_TYPE = r"""
function run(argv) {
  var text = argv[0];
  var se = Application("System Events");
  var proc = se.processes.byName(argv[argv.length - 1]);
  if (!proc.frontmost()) throw new Error("Target application changed");
  var field = proc.attributes.byName("AXFocusedUIElement").value();
  if (!field || field.role() === "AXSecureTextField" || field.subrole() === "AXSecureTextField")
    throw new Error("Protected or missing focus");
  if (["AXTextField", "AXTextArea", "AXComboBox"].indexOf(field.role()) < 0 ||
      String(field.value() || "") !== "" || !proc.frontmost()) throw new Error("A blank editor is required");
  se.keystroke(text);
  if (String(field.value()) !== text) throw new Error("Text did not match");
  return "ok";
}
"""

_JXA_KEY = r"""
function run(argv) {
  var kind = argv[0];
  var keyVal = argv[1];
  var mods = argv.slice(2, -1);
  var se = Application("System Events");
  var proc = se.processes.byName(argv[argv.length - 1]);
  if (!proc.frontmost()) throw new Error("Target application changed");
  var field = proc.attributes.byName("AXFocusedUIElement").value();
  if (!field || field.role() === "AXSecureTextField" || field.subrole() === "AXSecureTextField")
    throw new Error("Protected or missing focus");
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
  var proc = se.processes.byName(argv[argv.length - 1]);
  if (!proc.frontmost()) throw new Error("Target application changed");
  var field = proc.attributes.byName("AXFocusedUIElement").value();
  if (!field || field.role() === "AXSecureTextField" || field.subrole() === "AXSecureTextField")
    throw new Error("Protected or missing focus");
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


_DRAW_MODE_ALIASES: Dict[str, str] = {
    "direct_canvas": "direct_strokes",
    "direct_strokes": "direct_strokes",
    "file_render": "rendered_file",
    "rendered_file": "rendered_file",
}


def map_window_canvas_point(
    rel_x: float,
    rel_y: float,
    *,
    window_rect: Mapping[str, int],
    dpi_scale: float = 1.0,
) -> Tuple[int, int]:
    """Map normalized canvas coordinates [0, 1] into DPI-scaled screen coordinates inside window_rect."""
    width = int(window_rect.get("width", 0))
    height = int(window_rect.get("height", 0))
    if width <= 0 or height <= 0 or dpi_scale <= 0:
        raise ValueError("Window dimensions and dpi_scale must be strictly positive.")
    origin_x = int(window_rect.get("x", 0))
    origin_y = int(window_rect.get("y", 0))
    scaled_w = max(1, int(round(width * dpi_scale)))
    scaled_h = max(1, int(round(height * dpi_scale)))
    clamped_x = max(0.0, min(1.0, float(rel_x)))
    clamped_y = max(0.0, min(1.0, float(rel_y)))
    px = min(origin_x + scaled_w - 1, max(origin_x, origin_x + int(round(clamped_x * scaled_w))))
    py = min(origin_y + scaled_h - 1, max(origin_y, origin_y + int(round(clamped_y * scaled_h))))
    return px, py


def satisfies_drawing_mode(requested_mode: str, actual_mode: str) -> bool:
    """Return True only when normalized requested and actual rendering modes match."""
    req = _DRAW_MODE_ALIASES.get(str(requested_mode or "").strip().lower(), "")
    act = _DRAW_MODE_ALIASES.get(str(actual_mode or "").strip().lower(), "")
    return bool(req and act and req == act)


def verify_native_effect(
    verb: str,
    target: str,
    reply: Mapping[str, Any],
    *,
    expected_binding: Mapping[str, int],
    expected_value: str = "",
) -> Tuple[bool, str]:
    """Verify window identity, selected tab state, no-op semantics, and expected value."""
    del verb, target
    if reply.get("ok") is not True or reply.get("verified") is not True:
        return False, str(reply.get("error") or "Native effect was not verified.")
    exp_hwnd = expected_binding.get("hwnd")
    exp_pid = expected_binding.get("pid")
    if type(exp_hwnd) is not int or exp_hwnd <= 0 or type(exp_pid) is not int or exp_pid <= 0:
        return False, "Missing or invalid expected window binding."
    raw_hwnd = reply.get("hwnd")
    raw_pid = reply.get("pid")
    if type(raw_hwnd) is not int or raw_hwnd != exp_hwnd or type(raw_pid) is not int or raw_pid != exp_pid:
        return False, "Window identity mismatch during native effect verification."
    if "selected" in reply and reply.get("selected") is False:
        return False, "Expected tab or item selection did not change."
    if expected_value and reply.get("observed_value") != expected_value:
        return False, "Observed control value did not match expected value."
    if reply.get("noop") is True and reply.get("selected") is True:
        return True, "verified_noop_selected"
    return True, "verified"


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
    if plat == "win32":
        from tools.computer_use.drivers.windows_plan import drawing, office_or_calculator
        shape = drawing(raw)
        task = ("mspaint.exe", "draw:" + shape) if shape else office_or_calculator(raw)
        if task:
            return LiveTurnPlanDTO(
                steps=(LiveActionStepDTO(surface="desktop_ax", action="open_app", target=task[0], value=task[1]),),
                done=True, summary="Run and verify Windows task",
            )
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
    if plat == "win32":
        # A comma can replace "then". Normalize only this separator, never commas in the text.
        raw = re.sub(r"^((?:mo|mở|open|launch|start|vao|vào)\s+[^,]{1,48}),\s*(?=nhập |nhap |type |gõ |go |press |nhấn |nhan )",
                     r"\1 then ", raw, count=1, flags=re.IGNORECASE)
        folded = fold_diacritics(raw)
    if "+" not in folded:
        from tools.computer_use.drivers.windows_plan import ui_request
        ui_steps = ui_request(raw, discovered)
        if ui_steps:
            return LiveTurnPlanDTO(
                steps=tuple(LiveActionStepDTO(surface="desktop_ax", action=a, target=t, value=v)
                            for a, t, v in ui_steps), done=True, summary="Observe and act on desktop controls",
            )
    m_type = _OPEN_THEN_TYPE_RE.match(folded)
    m_key = _OPEN_THEN_KEY_RE.match(folded)
    match = m_type or m_key
    if not match:
        return None
    cmd = instant_launcher.resolve_instant_command(
        f"open {match.group(1)}", platform=plat, installed_apps=discovered
    )
    if not cmd or cmd.kind != "open_app":
        return None
    steps = [LiveActionStepDTO(surface="desktop_ax", action="open_app", target=cmd.target)]
    if plat != "win32":
        steps.append(LiveActionStepDTO(surface="desktop_ax", action="wait", target="0.4"))
    key = m_key[2].lower() if m_key and not m_type else ""
    if m_type:
        prefix_words = len(folded[:m_type.start(2)].rstrip("'\"").split())
        text = raw.split(None, prefix_words)[-1].strip()
        if plat == "win32":
            tail = re.search(r"(?:,| then| and| và| va| rồi| roi)\s+(?:press|nhấn|nhan|bấm|bam)\s+(\S+)$",
                             text, re.IGNORECASE)
            if tail:
                key = tail[1].lower()
                text = text[:tail.start()].rstrip()
        if len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"":
            text = text[1:-1]
        if not text:
            return None
        steps.append(LiveActionStepDTO(surface="desktop_ax", action="type", target="focused", value=text))
    if key:
        if plat != "win32" and _parse_shortcut(key) is None:
            return None
        if plat == "win32" and key not in ("ctrl+a", "control+a", "ctrl+home", "ctrl+end"):
            return None
        steps.append(LiveActionStepDTO(surface="desktop_ax", action="shortcut", target=key))
    return LiveTurnPlanDTO(steps=tuple(steps), done=True, summary=f"Open {cmd.display_name} and execute editor commands")


class NativeDesktopDriver:
    """Route desktop actions to a native backend without shell interpolation."""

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
        self._binding: Dict[str, int] = {}
        self.last_detail = ""
        self.approve_control: Optional[Callable[[str], bool]] = None
        self.requested_target: Optional[str] = None
        self.allow_drawing: bool = False
        self.allow_multi_app: bool = False
        self._obs_timestamp: float = 0.0
        self._obs_tree_hash: str = ""
        self._last_screenshot_path: str = ""
        self.last_mode: str = ""
        self.last_render_mode: str = ""
        self.external_vision_consent: bool = False
        self.roi_count: int = 0
        self.last_human_interference: bool = False
        self._linux_pid: Optional[int] = None
        self._linux_names: List[str] = []
        self._native_runner = runner is None
        self.channel: Optional[Any] = None
        self._use_windows = self.platform == "win32" and runner is None

    def runtime_env(self) -> str:
        """Distinguish Windows, macOS, WSL, and native Ubuntu/Linux Desktop."""
        if self.platform == "win32":
            return "windows"
        if self.platform == "darwin":
            return "macos"
        if os.environ.get("WSL_DISTRO_NAME") or _is_wsl_proc_version():
            return "wsl"
        return "ubuntu_desktop"

    def clear_overlay(self) -> bool:
        """Hide the click-through AI cursor overlay cleanly (safe no-op if no active bridge)."""
        if not self._use_windows or self.channel is None:
            return True
        try:
            reply = self._windows_call({"action": "clear_overlay", "target": ""})
            return reply.get("ok") is True
        except (OSError, RuntimeError, ValueError):
            return False

    def capture_visual_roi(
        self,
        *,
        region: Mapping[str, int],
        external_vision: bool = False,
    ) -> Dict[str, Any]:
        """Bind an authorized ROI crop to the active window; require explicit consent for external vision."""
        if not self._binding or self._binding.get("hwnd", 0) <= 0 or self._binding.get("pid", 0) <= 0:
            return {"ok": False, "error": "Active window binding required for visual ROI."}
        if external_vision and not self.external_vision_consent:
            return {"ok": False, "error": "External vision disabled without explicit image consent."}
        width = int(region.get("width", 0))
        height = int(region.get("height", 0))
        if width <= 0 or height <= 0:
            return {"ok": False, "error": "ROI region width and height must be positive."}
        self.roi_count += 1
        return {
            "ok": True,
            "hwnd": self._binding["hwnd"],
            "pid": self._binding["pid"],
            "app": self.active_app,
            "region": {
                "x": int(region.get("x", 0)),
                "y": int(region.get("y", 0)),
                "width": width,
                "height": height,
            },
            "external_vision": bool(external_vision),
            "roi_count": self.roi_count,
        }

    def capabilities(self) -> CuSidecarCapabilitiesDTO:
        os_name: SidecarOsName = "macos" if self.platform == "darwin" else ("windows" if self.platform == "win32" else "linux")
        display: DisplayServer = "quartz" if os_name == "macos" else ("wgc" if os_name == "windows" else "x11")
        if os_name == "linux" and (os.getenv("XDG_SESSION_TYPE") == "wayland" or (
                os.getenv("WAYLAND_DISPLAY") and os.getenv("GDK_BACKEND") != "x11")):
            display = "wayland"
        return CuSidecarCapabilitiesDTO(
            os_name=os_name,
            display_server=display,
            supports_private_app=True,
            supports_background_ax=(os_name == "macos"),
            supports_password_mask=True,
            supports_killswitch=True,
            supports_draw=self._use_windows,
        )

    def interrupt(self) -> None:
        self.stopped = True
        if self.channel:
            self.channel.close()

    def _linux_call(self, action: str, target: str = "", value: str = "") -> Dict[str, Any]:
        path = Path(__file__).with_name("linux_access.py")
        request = dict(action=action, target=target, value=value, names=self._linux_names or [self.active_app],
                       pid=self._linux_pid)
        if self.stopped or sys.platform != "linux":
            return {"error": "Linux desktop unavailable."}
        try:
            result = subprocess.run(["/usr/bin/python3", "-I", str(path)], input=json.dumps(request).encode(),
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=8, check=True)
            reply = json.loads(result.stdout)
            if isinstance(reply, dict) and (not self._linux_pid or not reply.get("ok") or reply.get("pid") == self._linux_pid):
                return reply
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            return {"error": "AT-SPI failed (" + type(exc).__name__ + ")."}
        return {"error": "Unexpected Linux application identity."}

    def _windows_call(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        helper = Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "studio-uia.exe"
        if self.stopped or sys.platform != "win32" or not helper.is_file():
            return {"error": "Windows UI Automation bridge is unavailable."}
        if payload["action"] in ("open_app", "focus_app"):
            path = instant_launcher.windows_executable(payload["target"])
            if not path:
                return {"error": "Application was not found in a trusted installation folder."}
            payload["path"] = str(path)
        channel = self.channel
        if channel is None:
            from tools.computer_use.drivers.windows_channel import WindowsChannel
            channel = WindowsChannel(lambda: subprocess.Popen(
                [str(helper)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW))
            self.channel = channel
        reply: Dict[str, Any] = channel.request(payload)
        return reply

    def _windows_action(self, verb: str, target: str, value: str, *, _retried: bool = False) -> Dict[str, Any]:
        opening = verb in ("open_app", "focus_app")
        self.last_detail = ""
        self.last_mode = ""
        self.last_human_interference = False
        if opening:
            self._binding.clear()
            self._last_elements.clear()
            self._obs_timestamp = 0.0
            self._obs_tree_hash = ""
            target = self._resolve_open_target(target) or ""
            if not target:
                return {}
        elif not self._binding or self._is_sensitive_target(target):
            return {}
        label = ""
        if verb in ("click", "double_click", "right_click", "fill") or (verb == "type" and target != "focused"):
            cached = self._last_elements.get(target)
            if cached is not None and cached.get("enabled", True) is not False and not cached.get("sensitive"):
                # Cache-first dispatch: skip redundant pre-action observe round-trip!
                label = str(cached.get("label") or "")
            else:
                from tools.computer_use.drivers.windows_plan import match_control
                observation = self._windows_action("observe", "" if target.startswith("@win") else target, "180")
                controls = observation.get("elements", [])
                ref = match_control(controls, target)
                if not ref:
                    self.last_detail = "A unique, enabled control was not found. Inspect the window again."
                    return {}
                control = next(item for item in controls if item.get("ref") == ref)
                label = str(control.get("label", ""))
                target = ref
            if self._is_sensitive_target(label):
                return {}
            # Fail-closed confirmation for destructive/external controls even if no callback is attached.
            if _DESTRUCTIVE_LABEL_RE.search(label):
                if not self.approve_control or not self.approve_control(f"{self.active_app} · {verb} · {label}"):
                    self.last_detail = "Action not approved."
                    return {}
        elif verb in ("type", "fill") and target == "focused" and self.active_app not in ("notepad", "wordpad", "swriter", "soffice.bin"):
            if _DESTRUCTIVE_LABEL_RE.search(value):
                if not self.approve_control or not self.approve_control(f"{self.active_app} · {verb} · focused"):
                    self.last_detail = "Action not approved."
                    return {}
        payload = dict(self._binding, action=verb, target=target, value=value)
        if label:
            payload["label"] = label
        reply = self._windows_call(payload)
        if reply.get("human_interference") is True:
            self.last_human_interference = True
            self.clear_overlay()
            self.last_detail = str(reply.get("error") or "Paused: user mouse movement detected.")
            return {}
        err_lower = str(reply.get("error", "")).lower()
        should_reobserve = (
            "moved or disappeared" in err_lower
            or reply.get("stale_focus") is True
            or reply.get("ambiguous") is True
        )
        if (not _retried and not opening and verb in ("click", "double_click", "right_click", "fill")
                and target.startswith("@win") and reply.get("ok") is not True
                and should_reobserve and label):
            # Single stale-ref/focus/ambiguity self-heal retry: re-observe fresh controls and re-match by unique label.
            self._last_elements.clear()
            fresh_obs = self._windows_action("observe", "", "180")
            from tools.computer_use.drivers.windows_plan import match_control
            raw_fresh_els = fresh_obs.get("elements")
            fresh_els = raw_fresh_els if isinstance(raw_fresh_els, list) else []
            new_ref = match_control(fresh_els, label)
            if new_ref:
                return self._windows_action(verb, new_ref, value, _retried=True)
        raw_hwnd, raw_pid = reply.get("hwnd"), reply.get("pid")
        if (
            self.stopped
            or reply.get("ok") is not True
            or reply.get("verified") is not True
            or type(raw_hwnd) is not int
            or raw_hwnd <= 0
            or type(raw_pid) is not int
            or raw_pid <= 0
        ):
            self.last_detail = str(reply.get("error") or "Windows could not verify the target window.")
            return {}
        binding: Dict[str, int] = {"hwnd": raw_hwnd, "pid": raw_pid}
        if not opening and self._binding != binding:
            self.last_detail = str(reply.get("error") or "Windows could not verify the target window.")
            return {}
        if not opening:
            eff_ok, eff_reason = verify_native_effect(
                verb,
                target,
                reply,
                expected_binding=self._binding,
                expected_value=value if verb in ("fill", "type") and "observed_value" in reply else "",
            )
            if not eff_ok:
                self.last_detail = eff_reason
                return {}
        self._binding = binding
        if opening:
            self.active_app = Path(target).stem
        if reply.get("mode"):
            raw_mode = str(reply["mode"])
            self.last_mode = raw_mode
            mapped_mode = _DRAW_MODE_ALIASES.get(raw_mode.strip().lower(), "")
            if mapped_mode:
                self.last_render_mode = mapped_mode
        if reply.get("screenshot_path"):
            self._last_screenshot_path = str(reply["screenshot_path"])
        if reply.get("tree_hash"):
            self._obs_tree_hash = str(reply["tree_hash"])
        if verb == "observe":
            self._obs_timestamp = time.monotonic()
            self._last_elements.clear()
            for item in reply.get("elements") or []:
                if isinstance(item, dict) and item.get("ref"):
                    self._last_elements[str(item["ref"])] = item
        self.last_detail = str(reply.get("detail") or "")
        return reply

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
        if self._use_windows:
            installed_names = instant_launcher.windows_inventory()
            if self._binding:
                parsed = self._windows_action("observe", "", str(min(max(max_nodes, 1), 200)))
                if not parsed:
                    return {"ok": False, "surface": "desktop_ax", "error": self.last_detail, "elements": []}
                return self._format_observation(parsed, self.active_app, installed_names)
        requested = (self.active_app if app_name == "DesktopApp" else app_name or self.active_app).strip()
        if requested.endswith(".app"):
            requested = Path(requested).stem
        if self.platform == "linux" and requested and not (self.requested_target and not self._linux_pid):
            parsed = self._linux_call("observe")
            if parsed.get("ok") and parsed.get("pid"):
                self._linux_pid = parsed["pid"]
                return self._format_observation(parsed, requested, installed_names)
            if self._linux_pid:
                return dict(ok=False, error=parsed.get("error"), elements=[], surface="desktop_ax")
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
        return self._format_observation(parsed, requested, installed_names)

    def _format_observation(self, parsed: Mapping[str, Any], requested: str, installed_names: list[str]) -> Dict[str, object]:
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
            if self.platform == "linux":
                entry["editable"] = item.get("editable") is True
            if isinstance(item.get("selected"), bool):
                entry["selected"] = item["selected"]
            if item.get("enabled") is False:
                entry["enabled"] = False
            elements.append(entry)
            if ref:
                self._last_elements[ref] = entry
        app_seen = str(parsed.get("app") or requested)
        if app_seen:
            self.active_app = app_seen
        return {
            "ok": True,
            "surface": "desktop_ax",
            "runtime_env": self.runtime_env(),
            "app": app_seen,
            "title": str(parsed.get("title") or ""),
            "tree_hash": str(parsed.get("tree_hash") or self._obs_tree_hash),
            "observe_ms": parsed.get("observe_ms", 0.0),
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

    def _dispatch_open_app(self, verb: str, target: str) -> Tuple[bool, Optional[str]]:
        resolved = self._resolve_open_target(target)
        if resolved is None:
            return False, "CU_E005_POLICY_BLOCKED"
        cmd = instant_launcher.InstantCommand("open_app", resolved, Path(resolved).stem, f"Open {resolved}")

        def _wrap(argv: List[str]) -> Tuple[int, str]:
            rc, out, err = self._runner(argv)
            return rc, (err or out).strip()

        if self.platform == "linux" and verb == "focus_app":
            res: Dict[str, object] = {"ok": True}
        else:
            res = instant_launcher.execute_instant_command(
                cmd,
                mode="drive",
                platform=self.platform,
                runner=None if self.platform == "linux" and self._native_runner else _wrap,
            )
        ok = bool(res.get("ok"))
        if not ok:
            self.last_detail = str(res.get("error") or "Launch failed.")
            return False, None
        self.active_app = Path(resolved).stem
        self._last_elements.clear()
        if self.platform == "linux" and self._native_runner:
            from tools.computer_use.desktop_catalog import linux_entry
            self._linux_pid = None
            entry = linux_entry(Path(resolved))
            self._linux_names = [self.active_app, *(entry or ())]
            reply = self._linux_call("bind")
            ok = bool(reply.get("ok") and reply.get("pid"))
            self._linux_pid = reply.get("pid")
            self.active_app = reply.get("app") or self._linux_names[0]
            self.last_detail = reply.get("error", "")
        return ok, None

    async def _dispatch_linux_action(self, verb: str, target: str, value: str) -> Tuple[bool, Optional[str]]:
        from tools.computer_use.drivers.windows_plan import match_control
        observed = await self.observe_masked("DesktopApp")
        raw_obs_els = observed.get("elements")
        obs_els = raw_obs_els if isinstance(raw_obs_els, list) else []
        ref = "focused" if verb != "click" and target == "focused" else match_control(obs_els, target)
        if ref == "focused":
            editors = [str(e["ref"]) for e in obs_els if isinstance(e, dict) and e.get("editable") and not e.get("sensitive")]
            if len(editors) == 1:
                ref = editors[0]
        if ref and not self._is_sensitive_target(ref):
            label = self._last_elements.get(ref, {}).get("label") or target
            if self.approve_control and not self.approve_control(f"{self.active_app} · {verb} · {label}"):
                return False, "CU_E005_POLICY_BLOCKED"
            reply = self._linux_call(verb, ref, value)
            self.last_detail = reply.get("detail") or reply.get("error", "")
            return reply.get("ok") is True, None
        return False, None

    def _dispatch_macos_action(self, verb: str, target: str, value: str) -> Tuple[bool, Optional[str]]:
        if verb == "click":
            cached = self._last_elements.get(target)
            label = str(cached["label"]) if cached is not None else target
            if self._is_sensitive_target(label) or (self.approve_control and not self.approve_control(
                    f"{self.active_app} · click · {label}")):
                return False, "CU_E005_POLICY_BLOCKED"
            rc, _, _ = self._run_jxa(_JXA_CLICK, [self.active_app or "Finder", label])
            return rc == 0, None
        if verb in ("type", "fill"):
            if target != "focused" and self._native_runner:
                self.last_detail = "Select the empty editor first."
                return False, "CU_E005_POLICY_BLOCKED"
            rc, _, _ = self._run_jxa(_JXA_TYPE, [value or target, self.active_app])
            return rc == 0, None
        if verb in ("press", "shortcut"):
            parsed = _parse_shortcut(value or target)
            if parsed is None:
                return False, "CU_E005_POLICY_BLOCKED"
            kind, key_val, mods = parsed
            rc, _, _ = self._run_jxa(_JXA_KEY, [kind, key_val, *mods, self.active_app])
            return rc == 0, None
        if verb == "scroll":
            direction = "up" if (value or target).strip().lower() == "up" else "down"
            rc, _, _ = self._run_jxa(_JXA_SCROLL, [direction, self.active_app])
            return rc == 0, None
        return False, "CU_E005_POLICY_BLOCKED"

    def _dispatch_draw_action(self, target: str, value: str) -> Tuple[bool, Optional[str]]:
        from tools.computer_use.drivers import paint_plan
        ok = False
        if self._use_windows and self.allow_drawing and self.requested_target == "mspaint.exe" and target == "canvas":
            try:
                scene = paint_plan.validate(value)
            except ValueError as exc:
                self.last_detail = str(exc)
            else:
                ok = bool(self._windows_action("open_app", "mspaint.exe", "draw:scene:" + scene))
        return ok, (None if ok else "CU_E005_POLICY_BLOCKED")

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
        self.last_detail = ""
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
            self.last_detail = str(policy.reason)
            return self._receipt(verb, target, value, mode, False, t0, policy.error_code or "CU_E005_POLICY_BLOCKED")
        if policy.effective_mode != "drive":
            return self._receipt(verb, target, value, policy.effective_mode, True, t0)

        if not self.allow_multi_app and self.requested_target is not None and (verb == "open_url" or (
                verb in ("open_app", "focus_app") and value) or (
                verb in ("open_app", "focus_app") and self._resolve_open_target(target) != self.requested_target)):
            self.last_detail = "The planner requested a different application or URL."
            return self._receipt(verb, target, value, mode, False, t0, "CU_E005_POLICY_BLOCKED")
        if verb == "clear_overlay":
            return self._receipt(verb, target, value, mode, self.clear_overlay(), t0)
        if verb in ("type", "fill") and self._is_sensitive_target(target):
            return self._receipt(verb, target, value, mode, False, t0, "CU_E004_PASSWORD_MASK_HOLD")

        ok = False
        err_code: Optional[str] = None
        if verb == "list_apps":
            if self._use_windows:
                self.last_detail = ", ".join(instant_launcher.windows_inventory())
            else:
                self.last_detail = ", ".join(sorted({v[0] for v in instant_launcher.discover_installed_apps(self.platform).values()}))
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
            ok = bool(instant_launcher.execute_instant_command(url_cmd, mode="drive", platform=self.platform).get("ok"))
        elif verb == "draw":
            ok, err_code = self._dispatch_draw_action(target, value)
        elif self._use_windows and verb in (
            "observe", "open_app", "focus_app", "type", "fill", "click", "double_click", "right_click",
            "mouse_click", "mouse_drag", "draw_strokes", "screenshot", "scroll", "press", "shortcut",
        ):
            ok = bool(self._windows_action(verb, target, value))
            if not ok:
                err_code = "CU_E008_HUMAN_TAKEOVER" if self.last_human_interference else "CU_E001_SIDECAR_UNAVAILABLE"
        elif verb in ("open_app", "focus_app"):
            ok, err_code = self._dispatch_open_app(verb, target)
        elif verb == "observe":
            observed = await self.observe_masked("DesktopApp", max_nodes=180)
            raw_obs_els = observed.get("elements")
            obs_els = raw_obs_els if isinstance(raw_obs_els, list) else []
            ok = bool(observed.get("ok") and obs_els)
            self.last_detail = (
                ", ".join(str(e["label"]) for e in obs_els if isinstance(e, dict) and e.get("label"))[:640]
                if ok else str(observed.get("error") or "No accessible controls found.")
            )
        elif verb == "screenshot":
            ok = self._capture_shot() is not None
        elif self.platform == "linux" and self._linux_pid and verb in ("click", "type", "fill"):
            ok, err_code = await self._dispatch_linux_action(verb, target, value)
        elif self.platform != "darwin":
            err_code = "CU_E001_SIDECAR_UNAVAILABLE"
        else:
            ok, err_code = self._dispatch_macos_action(verb, target, value)

        if capture_screenshot and ok and verb != "screenshot":
            self._capture_shot()
        return self._receipt(verb, target, value, mode, ok, t0, err_code)


def classify_platform_capability(
    os_name: str,
    *,
    arch: str,
    display_server: str = "",
    is_wsl: bool = False,
    permission_denied: bool = False,
    unsupported_input: bool = False,
    runtime_ready: bool = True,
) -> Dict[str, Any]:
    """Distinguish denied permission, unsupported input, WSL, missing runtime, and qualified native hosts."""
    clean_os = str(os_name or "").strip().lower()
    clean_arch = str(arch or "").strip()
    clean_disp = str(display_server or "").strip().lower() or clean_os
    if is_wsl is True:
        status, qualified, reason = "wsl_not_native", False, "WSL cannot qualify native Linux Desktop"
    elif permission_denied is True:
        status, qualified, reason = "denied_permission", False, "OS permission denied"
    elif unsupported_input is True:
        status, qualified, reason = "unsupported_input", False, "Input mechanism unsupported on display server"
    elif runtime_ready is not True:
        status, qualified, reason = "blocked_runtime", False, "Required native runtime missing"
    else:
        status, qualified, reason = "qualified", True, "Native capability available"
    return {
        "os_name": clean_os,
        "arch": clean_arch,
        "display_server": clean_disp,
        "status": status,
        "qualified": qualified,
        "reason": reason,
    }
