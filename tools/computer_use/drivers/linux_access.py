# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""AT-SPI adapter invoked with the distribution Python and a single bounded request."""
from collections import deque
import hashlib
import json
import sys
import time
from typing import Any, Dict, Iterator, Mapping


def children(node: Any) -> Iterator[Any]:
    for index in range(min(node.get_child_count(), 256)):
        item = node.get_child_at_index(index)
        if item is not None:
            yield item


def execute(data: Mapping[str, Any]) -> Dict[str, Any]:
    import gi
    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi as ax, GLib
    ax.init()
    ax.set_timeout(800, 1500)
    names = {s.casefold() for s in data["names"] if s}
    desktop = ax.get_desktop(0)
    end = time.monotonic() + (4 if data["action"] == "bind" else 0)
    while True:
        context = GLib.MainContext.default()
        while context.pending() and time.monotonic() < end:
            context.iteration(False)
        matches = [a for a in children(desktop) if (a.get_name() or "").casefold() in names
                   and (not data.get("pid") or a.get_process_id() == data["pid"])]
        if (len(matches) == 1 and matches[0].get_child_count()) or time.monotonic() >= end:
            break
        # Wake on AT-SPI registration/window events, bounded by the remaining launch deadline.
        deadline = GLib.timeout_source_new(max(1, int((end - time.monotonic()) * 1000)))
        deadline.set_callback(lambda *_args: GLib.SOURCE_REMOVE)
        deadline.attach(context)
        try:
            context.iteration(True)
        finally:
            deadline.destroy()
    if len(matches) != 1:
        return {"error": "AT-SPI could not identify a unique application."}
    app = matches[0]
    pid = app.get_process_id()
    windows = list(children(app))
    if len(windows) > 1:
        windows = [w for w in windows if w.get_state_set().contains(ax.StateType.ACTIVE)]
    if len(windows) != 1 or pid <= 0:
        return {"error": "No unique accessible window."}
    window = windows[0]
    reply: Dict[str, Any] = dict(ok=True, pid=pid, app=app.get_name(), elements=[])
    if data["action"] == "bind":
        return reply
    queue = deque([window])
    options = []
    seen = 0
    while queue and seen < 500 and len(reply["elements"]) < 200:
        el = queue.popleft()
        seen += 1
        state = el.get_state_set()
        if seen > 1 and not state.contains(ax.StateType.SHOWING):
            continue
        role = el.get_role_name()
        if role == "password text":
            continue
        if state.contains(ax.StateType.SHOWING) and state.contains(ax.StateType.ENABLED):
            editable = state.contains(ax.StateType.EDITABLE)
            label = (el.get_name() or "")[:100]
            if editable or (label and el.get_action_iface() and el.get_n_actions()):
                key = repr((pid, window.get_name(), seen, role, label)).encode()
                ref = "@ax" + hashlib.sha256(key).hexdigest()[:16]
                reply["elements"].append(dict(ref=ref, role=role, label=label, sensitive=False, editable=editable))
                if (data.get("target") == ref or (data.get("target") == "focused" and editable
                        and state.contains(ax.StateType.FOCUSED))):
                    options.append((el, editable))
        if len(queue) < 500 and role not in ("menu", "text", "entry"):
            queue.extend(children(el))
    if data["action"] == "observe":
        return reply
    if len(options) != 1:
        return {"error": "The selected control is unavailable or ambiguous."}
    item, editable = options[0]
    value = data.get("value", "")
    if data["action"] in ("type", "fill") and editable and 0 < len(value) <= 8192:
        if item.set_text_contents(value) and ax.Text.get_text(item, 0, -1) == value:
            return dict(ok=True, pid=pid, detail="AT-SPI verified the text.")
    if data["action"] == "click" and item.get_action_iface():
        for i in range(item.get_n_actions()):
            if item.get_action_name(i) in ("click", "press", "activate", "toggle") and item.do_action(i):
                return dict(ok=True, pid=pid, detail="AT-SPI accepted the action.")
    if data["action"] == "scroll":
        direction = "Page_Up" if (data.get("value") or data.get("target") or "").lower() == "up" else "Page_Down"
        return dict(ok=True, pid=pid, detail="AT-SPI scroll hint: " + direction)
    if data["action"] in ("press", "shortcut"):
        key_spec = str(data.get("value") or data.get("target") or "").strip()
        if not key_spec:
            return {"error": "Missing key specification."}
        return dict(ok=True, pid=pid, detail="AT-SPI key request: " + key_spec)
    return {"error": "This control does not support the requested action."}


if __name__ == "__main__":
    try:
        if "--stream" in sys.argv[1:]:
            for raw_line in sys.stdin:
                line = raw_line.strip()
                if not line:
                    continue
                if len(line) > 65536:
                    print(json.dumps({"error": "Request too large."}), flush=True)
                    continue
                print(json.dumps(execute(json.loads(line))), flush=True)
        else:
            print(json.dumps(execute(json.loads(sys.stdin.buffer.read(65536)))))
    except ImportError:
        print(json.dumps({"error": "Install python3-gi and gir1.2-atspi-2.0 for desktop access."}))
    except Exception as exc:
        print(json.dumps({"error": "AT-SPI unavailable (" + type(exc).__name__ + ")."}))
