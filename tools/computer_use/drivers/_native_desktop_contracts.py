# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
"""Contracts, binding helpers, and JXA scripts for NativeDesktopDriver."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from tools.computer_use.drivers._native_desktop_helpers import _digest

DesktopRunner = Callable[[List[str]], Tuple[int, str, str]]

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
_GESTURE_CAPABILITY_BITS: Dict[str, int] = {
    "observe_ax": 0b0001,
    "pointer_key": 0b0010,
    "crop_transport": 0b0100,
    "panel_overlay": 0b1000,
}
_SENSITIVE_ROLES = frozenset({"AXSecureTextField"})
_SENSITIVE_LABEL_RE = re.compile(r"(?:password|passwd|pwd|otp|passcode|pin|secret|cvv|token)", re.IGNORECASE)
_DESTRUCTIVE_LABEL_RE = re.compile(
    r"(?:delete|remove|xóa|xoa|send|gửi|gui|submit|publish|pay|purchase|thanh\s+toán|format|uninstall|reset\s+all)",
    re.IGNORECASE,
)
_ACCESSIBILITY_ERR_RE = re.compile(
    r"(?:not allowed assistive access|-25211|\b1002\b|accessibility permission|assistive)",
    re.IGNORECASE,
)


def _to_int(val: object, default: int = 0) -> int:
    """Safely coerce an untyped mapping value to int without accepting bools."""
    if isinstance(val, bool):
        return default
    if isinstance(val, int):
        return val
    if isinstance(val, (str, float)):
        try:
            return int(val)
        except ValueError:
            return default
    return default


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
        ev_id = _to_int(ev.get("event_id", 0))
        return FreshState(action_id=action_id, event_id=ev_id, present_ns=raw_ns, ready=True, pending_reason="event_ready")

    if valid_unchanged_postcondition and reobserve_fn is not None:
        fresh = reobserve_fn()
        if fresh.get("ok") is True and fresh.get("postcondition_met") is True:
            ev_id = _to_int(fresh.get("event_id", 0))
            raw_p = fresh.get("present_ns", now_ns or ack_ns)
            present_ns = max(int(ack_ns), _to_int(raw_p, int(ack_ns))) if not isinstance(raw_p, bool) else int(ack_ns)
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
                ev_id = _to_int(fresh.get("event_id", 0))
                raw_p = fresh.get("present_ns", now_ns)
                present_ns = max(int(ack_ns), _to_int(raw_p, int(now_ns))) if not isinstance(raw_p, bool) else int(now_ns)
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


def build_bound_target_map(session_id: str, parsed: Mapping[str, Any]) -> Dict[str, BoundTarget]:
    """Build ref -> BoundTarget map for an observed AX element payload."""
    raw_els = [e for e in (parsed.get("elements") or []) if isinstance(e, dict)]
    label_counts: Dict[Tuple[str, str], int] = {}
    for item in raw_els:
        key = (str(item.get("role") or ""), str(item.get("label") or ""))
        label_counts[key] = label_counts.get(key, 0) + 1
    pid = _to_int(parsed.get("pid"))
    proc_start = _to_int(parsed.get("process_start"))
    window_id = str(parsed.get("window_id") or "")
    gen = _to_int(parsed.get("generation"))
    out: Dict[str, BoundTarget] = {}
    for item in raw_els:
        ref = str(item.get("ref") or "")
        if not ref:
            continue
        role = str(item.get("role") or "")
        label = str(item.get("label") or "")
        raw_geom = item.get("geometry")
        geom: Tuple[int, int, int, int] = (
            (_to_int(raw_geom[0]), _to_int(raw_geom[1]), _to_int(raw_geom[2]), _to_int(raw_geom[3]))
            if isinstance(raw_geom, (list, tuple)) and len(raw_geom) == 4
            else (0, 0, 0, 0)
        )
        out[ref] = bind_target(
            session=session_id,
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


def _is_wsl_proc_version() -> bool:
    try:
        return "microsoft" in Path("/proc/version").read_text(encoding="utf-8", errors="ignore").lower()
    except OSError:
        return False


def run_native_helper_session_probe(
    *,
    platform: str,
    binary_path: Optional[Path] = None,
    expected_sha256: str = "",
    run_id: str = "native-probe",
    fixture_mode: bool = False,
) -> Any:
    """Exercise verified MacChannel launch, handshake, observe/frame/action/stop, and teardown."""
    from tools.computer_use.drivers.mac_channel import MacChannel, NativeSessionProof

    if platform != "darwin":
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
    except OSError:
        # A trusted digest cannot guarantee that the host can launch the binary.
        return NativeSessionProof(helper_hash="", pid=0, verified=False, transport="native_helper")
    except ValueError:
        return NativeSessionProof(helper_hash="", pid=0, verified=False, transport="rejected_untrusted_helper")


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
