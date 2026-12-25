# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Pure helpers for native desktop driver command compilation, geometry, and verification."""

from __future__ import annotations

import hashlib
import re
import sys
from typing import Any, Dict, List, Mapping, Optional, Tuple

from tools.computer_use.contracts import LiveActionStepDTO, LiveTurnPlanDTO
from tools.computer_use.grounding.ax_matcher import fold_diacritics
import tools.computer_use.instant_launcher as instant_launcher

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

_DRAW_MODE_ALIASES: Dict[str, str] = {
    "direct_canvas": "direct_strokes",
    "direct_strokes": "direct_strokes",
    "file_render": "rendered_file",
    "rendered_file": "rendered_file",
}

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
