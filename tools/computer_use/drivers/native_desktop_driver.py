# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Native desktop driver for macOS AX/JXA and the Windows UI Automation bridge."""

from __future__ import annotations

from dataclasses import dataclass
import os
import json
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple
import uuid

from tools.computer_use.contracts import (
    CuActionReceiptDTO,
    CuMode,
    CuSidecarCapabilitiesDTO,
    DisplayServer,
    SidecarOsName,
)
import tools.computer_use.instant_launcher as instant_launcher
from tools.computer_use.drivers._native_desktop_helpers import (  # noqa: F401
    _DRAW_MODE_ALIASES,
    _KEY_CODES,
    _MODIFIER_MAP,
    _OPEN_THEN_KEY_RE,
    _OPEN_THEN_TYPE_RE,
    _STEP_LIST_APPS_RE,
    _STEP_SCREENSHOT_RE,
    _digest,
    _parse_shortcut,
    classify_platform_capability as classify_platform_capability,
    map_window_canvas_point as map_window_canvas_point,
    satisfies_drawing_mode as satisfies_drawing_mode,
    try_compile_desktop_command as try_compile_desktop_command,
    verify_native_effect as verify_native_effect,
)
from tools.computer_use.policy_guard import evaluate_cu_policy, redact_sensitive_summary

_IGNORED_NOISE_KINDS = frozenset({
    "caret_blink",
    "animation_tick",
    "hover_pulse",
    "cursor_blink",
    "unrelated_window",
})
_READY_EVENT_KINDS = frozenset({
    "ax_update",
    "frame_presented",
    "state_change",
    "value_change",
    "focus_change",
})


@dataclass(frozen=True)
class FreshState:
    """Event-driven post-action readiness state rejecting pre-action/noise events."""

    action_id: str
    event_id: int
    present_ns: int
    ready: bool
    pending_reason: str


def await_fresh_state(
    *,
    action_id: str,
    ack_ns: int,
    ack_received: bool,
    events: Sequence[Mapping[str, object]],
    reobserve_fn: Optional[Callable[[], Mapping[str, object]]] = None,
    valid_unchanged_postcondition: bool = False,
    min_event_epoch: int = 0,
    target_window_id: str = "",
    deadline_ns: int = 0,
    now_ns: int = 0,
) -> FreshState:
    """Synchronize on ack + post-action AX/presented frame without fixed settling delays."""
    if not ack_received:
        return FreshState(action_id=action_id, event_id=0, present_ns=int(ack_ns), ready=False, pending_reason="missing_ack")
    for ev in events:
        kind = str(ev.get("kind") or "").strip().lower()
        if kind in _IGNORED_NOISE_KINDS or kind not in _READY_EVENT_KINDS:
            continue
        ev_win = str(ev.get("window_id") or "")
        if target_window_id and ev_win and ev_win != target_window_id:
            continue
        ev_epoch = ev.get("event_epoch", min_event_epoch)
        if isinstance(ev_epoch, bool) or not isinstance(ev_epoch, int) or ev_epoch < min_event_epoch:
            continue
        raw_ns = ev.get("present_ns")
        if isinstance(raw_ns, bool) or not isinstance(raw_ns, int) or raw_ns < ack_ns:
            continue
        after_id = str(ev.get("after_action_id") or "")
        if after_id and after_id != action_id:
            continue
        ev_id = int(ev.get("event_id", 0)) if not isinstance(ev.get("event_id", 0), bool) else 0
        return FreshState(action_id=action_id, event_id=ev_id, present_ns=raw_ns, ready=True, pending_reason="event_ready")

    if valid_unchanged_postcondition and reobserve_fn is not None:
        fresh = reobserve_fn()
        if fresh.get("ok") is True and fresh.get("postcondition_met") is True:
            ev_id = int(fresh.get("event_id", 0))  # type: ignore[arg-type]
            raw_p = fresh.get("present_ns", now_ns or ack_ns)
            present_ns = max(int(ack_ns), int(raw_p)) if not isinstance(raw_p, bool) else int(ack_ns)
            return FreshState(
                action_id=action_id,
                event_id=ev_id,
                present_ns=present_ns,
                ready=True,
                pending_reason="unchanged_postcondition_verified",
            )
    if deadline_ns > 0 and now_ns >= deadline_ns:
        if reobserve_fn is not None:
            fresh = reobserve_fn()
            if fresh.get("ok") is True and fresh.get("postcondition_met") is True:
                ev_id = int(fresh.get("event_id", 0))  # type: ignore[arg-type]
                raw_p = fresh.get("present_ns", now_ns)
                present_ns = max(int(ack_ns), int(raw_p)) if not isinstance(raw_p, bool) else int(now_ns)
                return FreshState(
                    action_id=action_id,
                    event_id=ev_id,
                    present_ns=present_ns,
                    ready=True,
                    pending_reason="deadline_reobserve_verified",
                )
        return FreshState(action_id=action_id, event_id=0, present_ns=int(now_ns), ready=False, pending_reason="uncertain")
    return FreshState(action_id=action_id, event_id=0, present_ns=int(now_ns), ready=False, pending_reason="awaiting_post_action_event")


@dataclass(frozen=True)
class NativeSession:
    """Single active persistent Mac helper session bound to workspace and grant digest."""

    session_id: str
    capabilities: int
    epoch: int
    fallback_reason: str = ""


_GESTURE_CAPABILITY_BITS: Dict[str, int] = {
    "observe_ax": 0b0001,
    "pointer_key": 0b0010,
    "crop_transport": 0b0100,
    "panel_overlay": 0b1000,
}


@dataclass(frozen=True)
class WindowBinding:
    """Verified frontmost window identity shared between instant launch and multi-step execution."""

    bundle_id: str
    pid: int
    process_start: int
    window_id: str
    generation: int


@dataclass(frozen=True)
class BoundTarget:
    """Immutable AX control identity preventing ref reuse across changed UI or PID reuse."""

    session: str
    generation: int
    pid: int
    process_start: int
    window_id: str
    node_id: str
    label_hash: str
    role: str
    ancestor_hash: str = ""
    geometry_hash: str = ""
    enabled: bool = True
    visible: bool = True
    duplicate_count: int = 1


def bind_target(
    *,
    session: str,
    generation: int,
    pid: int,
    process_start: int,
    window_id: str,
    node_id: str,
    role: str,
    label: str,
    parent: str = "",
    geometry: Tuple[int, int, int, int] = (0, 0, 0, 0),
    enabled: bool = True,
    visible: bool = True,
    duplicate_count: int = 1,
) -> BoundTarget:
    """Construct a hashed BoundTarget snapshot for a single observed control."""
    geom_str = ",".join(str(int(v)) for v in geometry)
    return BoundTarget(
        session=str(session),
        generation=int(generation),
        pid=int(pid),
        process_start=int(process_start),
        window_id=str(window_id),
        node_id=str(node_id),
        label_hash=_digest(str(label)),
        role=str(role),
        ancestor_hash=_digest(str(parent)),
        geometry_hash=_digest(geom_str),
        enabled=bool(enabled),
        visible=bool(visible),
        duplicate_count=int(duplicate_count),
    )


def revalidate_bound_target(expected: BoundTarget, current: BoundTarget) -> bool:
    """Return True iff every identity, state, geometry, and uniqueness field matches."""
    if not current.enabled or not current.visible or current.duplicate_count != 1:
        return False
    return (
        expected.session == current.session
        and expected.generation == current.generation
        and expected.pid == current.pid
        and expected.process_start == current.process_start
        and expected.window_id == current.window_id
        and expected.node_id == current.node_id
        and expected.label_hash == current.label_hash
        and expected.role == current.role
        and expected.ancestor_hash == current.ancestor_hash
        and expected.geometry_hash == current.geometry_hash
    )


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


class NativeDesktopDriver:
    """Route desktop actions to a native backend without shell interpolation."""

    def __init__(
        self,
        *,
        screenshot_dir: Optional[Path] = None,
        platform: Optional[str] = None,
        runner: Optional[DesktopRunner] = None,
        active_app: str = "",
        external_vision_consent: bool = False,
    ) -> None:
        self.screenshot_dir = screenshot_dir
        self.platform = platform or sys.platform
        self._runner = runner or _default_runner
        self.active_app = active_app
        self.stopped = False
        self._last_elements: Dict[str, Dict[str, object]] = {}
        self._bound_targets: Dict[str, BoundTarget] = {}
        self._window_binding: Optional[WindowBinding] = None
        self.active_native_session: Optional[NativeSession] = None
        self._session_scope_key: Optional[Tuple[str, str]] = None
        self._session_epoch = 0
        self._session_id: str = uuid.uuid4().hex[:10]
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
        self.external_vision_consent: bool = bool(external_vision_consent)
        self._active_ephemeral_crops: List[Any] = []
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

    def revoke_visual_crops(self) -> int:
        """Expire and remove every short-lived redacted crop file created by this driver."""
        from tools.computer_use.grounding.visual_healer_bridge import expire_safe_crop

        removed = 0
        for crop in list(self._active_ephemeral_crops):
            if expire_safe_crop(crop):
                removed += 1
        self._active_ephemeral_crops.clear()
        return removed

    def capture_visual_roi(
        self,
        *,
        region: Mapping[str, int],
        external_vision: bool = False,
        frame_id: int = 0,
        raw_rgba: Optional[bytes] = None,
        mask_boxes: Tuple[Tuple[int, int, int, int], ...] = (),
        mask_verified: bool = False,
        consent_id: str = "",
        geometry_hash: str = "",
        scope_id: str = "",
        now_ns: int = 0,
        ttl_ns: int = 15_000_000_000,
        ephemeral_dir: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """Bind an authorized masked ROI crop to the active window; require explicit consent for external vision."""
        if not self._binding or self._binding.get("hwnd", 0) <= 0 or self._binding.get("pid", 0) <= 0:
            return {"ok": False, "error": "Active window binding required for visual ROI."}
        if external_vision and not self.external_vision_consent:
            return {"ok": False, "error": "External vision disabled without explicit image consent."}
        width = int(region.get("width", 0))
        height = int(region.get("height", 0))
        if width <= 0 or height <= 0:
            return {"ok": False, "error": "ROI region width and height must be positive."}
        safe_crop_info: Optional[Dict[str, Any]] = None
        if raw_rgba is not None:
            if not mask_verified:
                return {"ok": False, "error": "Unverified mask rejected before crop egress."}
            from tools.computer_use.grounding.visual_healer_bridge import (
                build_safe_crop,
                redact_masked_crop_regions,
            )

            try:
                redacted, _ = redact_masked_crop_regions(
                    raw_rgba, width=width, height=height, mask_boxes=mask_boxes
                )
                crop = build_safe_crop(
                    frame_id=frame_id,
                    masked_pixels=redacted,
                    mask_verified=True,
                    consent_id=consent_id or ("local" if not external_vision else ""),
                    region=region,
                    geometry_hash=geometry_hash or f"hwnd:{self._binding['hwnd']}",
                    scope_id=scope_id or self._session_id,
                    now_ns=now_ns,
                    ttl_ns=ttl_ns,
                    ephemeral_dir=ephemeral_dir,
                )
            except ValueError as exc:
                return {"ok": False, "error": str(exc)}
            self._active_ephemeral_crops.append(crop)
            safe_crop_info = {
                "frame_id": crop.frame_id,
                "masked_digest": crop.masked_digest,
                "consent_id": crop.consent_id,
                "bounds_hash": crop.bounds_hash,
                "expires_ns": crop.expires_ns,
                "ephemeral_path": crop.ephemeral_path,
                "mask_verified": crop.mask_verified,
            }
        self.roi_count += 1
        result: Dict[str, Any] = {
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
        if safe_crop_info is not None:
            result["safe_crop"] = safe_crop_info
        return result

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

    def ensure_native_session(
        self,
        *,
        workspace_id: str,
        grant_digest: str,
        capabilities_mask: int = 0,
    ) -> NativeSession:
        """Reuse one helper session per workspace+grant; rotate epoch on scope or grant change."""
        if self.platform != "darwin":
            self._session_epoch += 1
            sess = NativeSession(
                session_id=f"fallback-{uuid.uuid4().hex[:8]}",
                capabilities=0,
                epoch=self._session_epoch,
                fallback_reason="non_darwin_platform",
            )
            self.active_native_session = sess
            return sess
        key = (str(workspace_id or ""), str(grant_digest or ""))
        if self.active_native_session is not None and self._session_scope_key == key and not self.stopped:
            return self.active_native_session
        self._session_epoch += 1
        self._session_scope_key = key
        sess = NativeSession(
            session_id=f"mac-{uuid.uuid4().hex[:8]}",
            capabilities=int(capabilities_mask),
            epoch=self._session_epoch,
            fallback_reason="",
        )
        self.active_native_session = sess
        return sess

    def supports_negotiated_gesture(self, gesture: str) -> bool:
        """Check whether a typed gesture/crop capability bit is negotiated on the active session."""
        if self.active_native_session is None:
            return False
        bit = _GESTURE_CAPABILITY_BITS.get(gesture, 0)
        return bit != 0 and bool(self.active_native_session.capabilities & bit)

    def allow_retry_after_failure(self, *, operation: str, write_dispatched: bool) -> bool:
        """Forbid automatic replay after any uncertain dispatched write; reads may retry safely."""
        if write_dispatched:
            return False
        return (operation or "").strip().lower() in ("observe", "list_apps", "ping", "handshake")

    def select_transport_label(
        self,
        *,
        has_native_helper: bool,
        use_freefall_sidecar: bool = False,
    ) -> str:
        """Report exact active desktop transport without silent substitution."""
        if self.platform != "darwin":
            return "non_darwin"
        if has_native_helper:
            return "native_helper"
        return "freefall_sidecar" if use_freefall_sidecar else "jxa_legacy"

    def allow_post_dispatch_switch(self, *, dispatched: bool) -> bool:
        """Forbid switching desktop drivers silently after a command was dispatched."""
        return not bool(dispatched)

    def verify_native_helper_session(
        self,
        *,
        binary_path: Optional[Path] = None,
        expected_sha256: str = "",
        run_id: str = "native-probe",
        fixture_mode: bool = False,
    ) -> Any:
        """Exercise verified MacChannel launch, handshake, observe/frame/action/stop, and teardown."""
        from tools.computer_use.drivers.mac_channel import MacChannel, NativeSessionProof

        if self.platform != "darwin":
            return NativeSessionProof(helper_hash="", pid=0, verified=False, transport="non_darwin")
        if binary_path is None:
            return NativeSessionProof(helper_hash="", pid=0, verified=False, transport="jxa_legacy")
        try:
            with MacChannel(binary_path=binary_path, expected_sha256=expected_sha256, run_id=run_id) as ch:
                hs = ch.handshake()
                pid = ch.pid
                if hs.get("ok") is not True or pid <= 0:
                    return NativeSessionProof(helper_hash=ch.expected_sha256, pid=pid, verified=False, transport="native_helper")
                caps = tuple(sorted(str(k) for k, v in (hs.get("capabilities") or {}).items() if v is True))
                obs_ok = True
                if fixture_mode:
                    obs = ch.request("observe_ax", {
                        "grant_active": True, "fixture_mode": True, "production": False,
                        "pid": pid, "process_start": 1, "window_id": "probe-win",
                        "controls": [{"role": "AXButton", "label": "OK", "parent": "Root", "value": "", "enabled": True}],
                    })
                    frm = ch.request("latest_frame", {
                        "grant_active": True, "fixture_mode": True, "window_id": 101,
                        "captured_ns": 1000, "now_ns": 1000, "mask_ok": True, "occluded": False, "pixel_seed": 32,
                    })
                    act = ch.request("action", {
                        "action_grant_active": True, "fixture_mode": True, "action_id": f"{run_id}-act",
                        "verb": "click", "target_hash": "th-ok", "x": 10.0, "y": 10.0,
                        "focus_ok": True, "binding_ok": True, "geometry_ok": True,
                        "visible": True, "hit_test_ok": True, "in_scope": True,
                    })
                    obs_ok = (obs.get("ok") is True) and (frm.get("ok") is True) and (act.get("ok") is True and act.get("verified") is False)
                stop_reply = ch.send_priority_stop(reason="probe_teardown")
                verified = obs_ok and (stop_reply.get("ok") is True) and (stop_reply.get("stopped") is True)
                return NativeSessionProof(
                    helper_hash=ch.expected_sha256,
                    pid=pid,
                    verified=verified,
                    transport="native_helper",
                    capabilities=caps,
                )
        except ValueError:
            return NativeSessionProof(helper_hash="", pid=0, verified=False, transport="rejected_untrusted_helper")

    def wait_for_fresh_state(
        self,
        *,
        action_id: str,
        ack_ns: int,
        ack_received: bool,
        events: List[Mapping[str, Any]],
        reobserve_fn: Optional[Callable[[], Mapping[str, Any]]] = None,
        valid_unchanged_postcondition: bool = False,
        min_event_epoch: int = 0,
        target_window_id: str = "",
        deadline_ns: int = 0,
        now_ns: int = 0,
    ) -> Any:
        """Delegate event-driven post-action readiness synchronization."""
        return await_fresh_state(
            action_id=action_id,
            ack_ns=ack_ns,
            ack_received=ack_received,
            events=events,
            reobserve_fn=reobserve_fn,
            valid_unchanged_postcondition=valid_unchanged_postcondition,
            min_event_epoch=min_event_epoch,
            target_window_id=target_window_id,
            deadline_ns=deadline_ns,
            now_ns=now_ns,
        )

    def interrupt(self) -> None:
        self.stopped = True
        self.active_native_session = None
        self._session_scope_key = None
        self.revoke_visual_crops()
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

    def _resolve_windows_control(self, verb: str, target: str, value: str) -> Optional[Tuple[str, str]]:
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
                    return None
                control = next(item for item in controls if item.get("ref") == ref)
                label = str(control.get("label", ""))
                target = ref
            if self._is_sensitive_target(label):
                return None
            # Fail-closed confirmation for destructive/external controls even if no callback is attached.
            if _DESTRUCTIVE_LABEL_RE.search(label):
                if not self.approve_control or not self.approve_control(f"{self.active_app} · {verb} · {label}"):
                    self.last_detail = "Action not approved."
                    return None
        elif verb in ("type", "fill") and target == "focused" and self.active_app not in ("notepad", "wordpad", "swriter", "soffice.bin"):
            if _DESTRUCTIVE_LABEL_RE.search(value):
                if not self.approve_control or not self.approve_control(f"{self.active_app} · {verb} · focused"):
                    self.last_detail = "Action not approved."
                    return None
        return target, label

    def _record_windows_reply_state(
        self, verb: str, target: str, opening: bool, binding: Dict[str, int], reply: Dict[str, Any]
    ) -> None:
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
        resolved = self._resolve_windows_control(verb, target, value)
        if resolved is None:
            return {}
        target, label = resolved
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
            self.stopped or reply.get("ok") is not True or reply.get("verified") is not True
            or type(raw_hwnd) is not int or raw_hwnd <= 0 or type(raw_pid) is not int or raw_pid <= 0
        ):
            self.last_detail = str(reply.get("error") or "Windows could not verify the target window.")
            return {}
        binding: Dict[str, int] = {"hwnd": raw_hwnd, "pid": raw_pid}
        if not opening and self._binding != binding:
            self.last_detail = str(reply.get("error") or "Windows could not verify the target window.")
            return {}
        if not opening:
            eff_ok, eff_reason = verify_native_effect(
                verb, target, reply, expected_binding=self._binding,
                expected_value=value if verb in ("fill", "type") and "observed_value" in reply else "",
            )
            if not eff_ok:
                self.last_detail = eff_reason
                return {}
        self._record_windows_reply_state(verb, target, opening, binding, reply)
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
        win_id = int(self._binding.get("window_id") or self._binding.get("hwnd") or 0) if self._binding else 0
        if self._binding and self._binding.get("require_window_only") and win_id <= 0:
            return None
        self.screenshot_dir.mkdir(parents=True, exist_ok=True)
        self._shot_counter += 1
        dest = self.screenshot_dir / f"desktop-{self._shot_counter}.png"
        cmd = ["/usr/sbin/screencapture", "-x", "-o", "-l", str(win_id), str(dest)] if win_id > 0 else ["/usr/sbin/screencapture", "-x", str(dest)]
        rc, _, _ = self._runner(cmd)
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

    def bind_front_window(
        self,
        expected: WindowBinding,
        *,
        observed: Mapping[str, Any],
    ) -> bool:
        """Verify front window matches expected identity and invalidate prior refs on authorized switch."""
        if not observed or observed.get("permission_dialog") is True:
            return False
        matched = (
            str(observed.get("bundle_id") or "") == expected.bundle_id
            and observed.get("pid") == expected.pid
            and observed.get("process_start") == expected.process_start
            and str(observed.get("window_id") or "") == expected.window_id
            and observed.get("generation") == expected.generation
        )
        if not matched:
            return False
        if self._window_binding is not None and self._window_binding != expected:
            self._last_elements.clear()
            self._bound_targets.clear()
        self._window_binding = expected
        return True

    def validate_search_selection(
        self,
        *,
        expected_results_digest: str,
        current_results_digest: str,
        granted_scope: str,
        item_scope: str,
    ) -> bool:
        """Allow controlled Finder/Spotlight selection only when result digest matches inside granted scope."""
        clean_scope = (granted_scope or "").strip().strip("/")
        clean_item = (item_scope or "").strip().strip("/")
        if not expected_results_digest or expected_results_digest != current_results_digest:
            return False
        if not clean_scope or not clean_item:
            return False
        item_parts = Path(clean_item).parts
        scope_parts = Path(clean_scope).parts
        if ".." in item_parts or ".." in scope_parts:
            return False
        return item_parts[: len(scope_parts)] == scope_parts

    def _build_bound_map(self, parsed: Mapping[str, Any]) -> Dict[str, BoundTarget]:
        raw_els = [e for e in (parsed.get("elements") or []) if isinstance(e, dict)]
        label_counts: Dict[Tuple[str, str], int] = {}
        for item in raw_els:
            key = (str(item.get("role") or ""), str(item.get("label") or ""))
            label_counts[key] = label_counts.get(key, 0) + 1
        pid = int(parsed.get("pid") or 0) if not isinstance(parsed.get("pid"), bool) else 0
        proc_start = int(parsed.get("process_start") or 0) if not isinstance(parsed.get("process_start"), bool) else 0
        window_id = str(parsed.get("window_id") or "")
        gen = int(parsed.get("generation") or 0) if not isinstance(parsed.get("generation"), bool) else 0
        out: Dict[str, BoundTarget] = {}
        for item in raw_els:
            ref = str(item.get("ref") or "")
            if not ref:
                continue
            role = str(item.get("role") or "")
            label = str(item.get("label") or "")
            raw_geom = item.get("geometry")
            geom: Tuple[int, int, int, int] = (
                (int(raw_geom[0]), int(raw_geom[1]), int(raw_geom[2]), int(raw_geom[3]))
                if isinstance(raw_geom, (list, tuple)) and len(raw_geom) == 4
                else (0, 0, 0, 0)
            )
            out[ref] = bind_target(
                session=self._session_id,
                generation=gen,
                pid=pid,
                process_start=proc_start,
                window_id=window_id,
                node_id=ref,
                role=role,
                label=label,
                parent=str(item.get("parent") or ""),
                geometry=geom,
                enabled=(item.get("enabled") is not False),
                visible=(item.get("visible") is not False),
                duplicate_count=label_counts.get((role, label), 1),
            )
        return out

    def _format_observation(
        self,
        parsed: Mapping[str, Any],
        requested: str,
        installed_names: list[str],
        *,
        preserve_existing: bool = False,
    ) -> Dict[str, object]:
        elements: List[Dict[str, object]] = []
        if not preserve_existing:
            self._last_elements.clear()
            self._bound_targets.clear()
        fresh_bounds = self._build_bound_map(parsed)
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
            if item.get("visible") is False:
                entry["visible"] = False
            elements.append(entry)
            if ref:
                self._last_elements[ref] = entry
                if ref in fresh_bounds:
                    self._bound_targets[ref] = fresh_bounds[ref]
        app_seen = str(parsed.get("app") or requested)
        if app_seen:
            self.active_app = app_seen
        out: Dict[str, object] = {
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
        for meta_key in ("pid", "process_start", "window_id", "generation"):
            if meta_key in parsed:
                out[meta_key] = parsed[meta_key]
        return out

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
            expected_bound = self._bound_targets.get(target)
            label = str(cached["label"]) if cached is not None else target
            if self._is_sensitive_target(label) or (self.approve_control and not self.approve_control(
                    f"{self.active_app} · click · {label}")):
                return False, "CU_E005_POLICY_BLOCKED"
            if expected_bound is not None and target.startswith("@ax") and (
                expected_bound.pid > 0 or expected_bound.process_start > 0 or bool(expected_bound.window_id)
            ):
                rc_chk, out_chk, _ = self._run_jxa(_JXA_OBSERVE, [self.active_app or "", "200"])
                if rc_chk != 0:
                    return False, "CU_E009_STALE_TARGET"
                try:
                    fresh_parsed = json.loads(out_chk)
                except json.JSONDecodeError:
                    return False, "CU_E009_STALE_TARGET"
                fresh_map = self._build_bound_map(fresh_parsed)
                curr_bound = fresh_map.get(target)
                if curr_bound is None or not revalidate_bound_target(expected_bound, curr_bound):
                    self.last_detail = f"Control {target} changed before dispatch."
                    return False, "CU_E009_STALE_TARGET"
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
