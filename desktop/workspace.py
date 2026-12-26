# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Private stdio worker. No vault API, network listener or arbitrary command dispatch."""
from dataclasses import dataclass
import base64
import json
import os
import secrets
from typing import Optional
from urllib.parse import urlsplit
from pathlib import Path
import sys

from tools.computer_use import chat_workspace
from tools.computer_use.chat_ui import ChatState, MAX_UPLOAD, Rejected, _backend_status

LIMIT = 8 * 1024 * 1024
ALLOWED_PANEL_INTENTS = frozenset({"stop", "pause", "resume", "show_target", "expand", "collapse"})
_PANEL_INTENT_KEYS = frozenset({"run_seq", "epoch", "intent", "approved_nonce"})


@dataclass(frozen=True)
class PanelIntent:
    """Validated scoped intent emitted from the floating panel to the single owning worker."""

    run_seq: int
    epoch: int
    intent: str
    approved_nonce: Optional[str] = None


def validate_panel_intent(body, *, current_run_seq):
    """Validate PanelIntent strictly; reject unknown fields, stale run_seq, raw scripts, or grant minting."""
    if not isinstance(body, dict) or not set(body).issubset(_PANEL_INTENT_KEYS):
        raise ValueError("Invalid or unknown panel intent fields")
    run_seq = body.get("run_seq")
    epoch = body.get("epoch")
    intent = body.get("intent")
    nonce = body.get("approved_nonce")
    if isinstance(run_seq, bool) or not isinstance(run_seq, int) or run_seq != int(current_run_seq):
        raise ValueError("Stale or invalid run_seq")
    if isinstance(epoch, bool) or not isinstance(epoch, int) or epoch < 0:
        raise ValueError("Invalid epoch")
    if not isinstance(intent, str) or intent not in ALLOWED_PANEL_INTENTS:
        raise ValueError("Denied panel intent")
    if nonce is not None and (not isinstance(nonce, str) or not nonce.strip()):
        raise ValueError("Invalid approved_nonce")
    return PanelIntent(run_seq=run_seq, epoch=epoch, intent=intent, approved_nonce=nonce)


def _reviewed_replay(state, body):
    """Dispatch only the captured steps, never renderer-supplied selectors."""
    draft = getattr(state, "_draft_replay", None)
    if not draft or set(body) != {"replay_id", "reviewed", "assertion", "backend", "mode"}:
        raise ValueError("Missing or modified recording")
    token, driver, url, steps = draft
    assertion = body["assertion"]
    if (body["replay_id"] != token or body["reviewed"] is not True
            or body["backend"] != "deterministic_only" or body["mode"] != "drive" or state.mode != "drive"
            or not isinstance(assertion, str) or not 1 <= len(assertion.strip()) <= 300
            or driver is not getattr(state.browser, "driver", None) or driver.stopped
            or url != getattr(state.browser, "current_url", None)):
        raise ValueError("Review the original recording and provide an assertion")
    commands = [*steps, {"action": "assert_text", "target": "body", "value": assertion.strip()}]
    state._draft_replay = None
    state.manage(False)
    return state.start_run({"backend": "deterministic_only", "mode": "drive", "url": url,
                            "goal": json.dumps(commands, ensure_ascii=False)})


def runtime_capabilities(env=None):
    """Read-only runtime inventory for catalog diagnostics. Never executes discovered binaries."""
    import hashlib
    import platform
    import shutil

    environ = os.environ if env is None else env

    def binding(name, path):
        if not path.is_absolute() or not path.is_file():
            return "missing"
        try:
            if path.stat().st_size <= 256 * 1024 * 1024:
                expected = environ.get(f"SYNAPSE_HUB_{name}_SHA256")
                if expected and expected == hashlib.sha256(path.read_bytes()).hexdigest():
                    return "matched"
        except OSError:
            return "unavailable"
        return "unverified"

    hub_raw = str(environ.get("SYNAPSE_HUB_ROOT") or "")
    py_raw = str(environ.get("SYNAPSE_HUB_PYTHON") or "")
    pw_raw = str(environ.get("SYNAPSE_PLAYWRIGHT_PATH") or "")
    hub_service = Path(hub_raw) / "desktop/service.py" if hub_raw else Path("")
    py_bin = Path(py_raw) if py_raw else Path("")
    modules = (
        [Path(pw_raw)]
        if pw_raw
        else [
            Path(__file__).parent / "node_modules/playwright-core",
            *(
                Path(p) / "lib/node_modules/@playwright/test/node_modules/playwright"
                for p in ("/opt/homebrew", "/usr/local")
            ),
        ]
    )
    pw_found = any(p.is_absolute() and (p / "package.json").is_file() for p in modules)
    chrome = bool(
        shutil.which("google-chrome")
        or shutil.which("chromium")
        or (
            sys.platform == "darwin"
            and Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome").is_file()
        )
    )
    if sys.platform == "win32":
        chrome = any(
            (Path(environ[key]) / "Google/Chrome/Application/chrome.exe").is_file()
            for key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
            if key in environ
        )
    helper = {"darwin": "/usr/bin/osascript", "win32": "studio-uia.exe"}.get(sys.platform, "linux_access.py")
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    if sys.platform == "darwin":
        native = (base / "live-helper").is_file() or Path(helper).is_file()
    else:
        native = (
            Path(helper).is_file()
            if Path(helper).is_absolute()
            else (base / helper).is_file() or (base / "tools/computer_use/drivers" / helper).is_file()
        )
    frozen = bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))
    result = {
        "hub": "bundled" if (frozen and not hub_raw) else binding("SERVICE", hub_service),
        "python": "bundled" if (frozen and not py_raw) else binding("PYTHON", py_bin),
        "playwright": "detected" if pw_found else "missing",
        "node": "detected" if shutil.which("node") else "missing",
        "browser": "detected" if chrome else "missing",
        "helper": "detected" if native else "missing",
    }
    missing = sum(v in {"missing", "unavailable", "unverified"} for v in result.values())
    return {
        **result,
        "platform": sys.platform,
        "arch": platform.machine(),
        "manual": "offline",
        "missing_count": missing,
        "hint": "reviewBindings" if missing else "permissionRequired",
    }


def dispatch(state, request):
    if not isinstance(request, dict):
        raise ValueError("Expected object")
    op = request.get("op")
    body = request.get("body", {})
    if not isinstance(op, str) or not isinstance(body, dict):
        raise ValueError("Invalid request")
    if op in ("run", "record-start") and request.get("allow_browser") is not True:
        raise PermissionError("browser")
    if op == "chat" or (op in ("models", "run") and body.get("backend") != "deterministic_only"):
        if request.get("allow_ai") is not True:
            raise PermissionError("ai")
    recording = getattr(state, "_recording", None)
    if recording and op in ("run", "export", "new-chat"):
        raise ValueError("Stop recording before starting another action")
    if op == "catalog":
        force = bool(body.get("force"))
        sources = state.backend_status(force=force) if hasattr(state, "backend_status") else _backend_status()
        return {"skills": chat_workspace.directory(), "sources": sources, "runtime": runtime_capabilities()}
    if op == "events":
        after = request.get("after", 0)
        if type(after) is not int or after < 0:
            raise ValueError("Invalid cursor")
        with state.condition:
            batch = [(i, e) for i, e in state.events if i > after][:64]
            cursor = batch[-1][0] if batch else after
            return {"events": [e for _, e in batch], "cursor": cursor,
                    "running": bool(state.worker) or cursor < state.seq}
    if op == "models":
        force = bool(body.get("force"))
        return state.model_list(body.get("backend", "auto"), force=force) if force else state.model_list(body.get("backend", "auto"))
    if op in ("run", "chat"):
        language = body.get("language", "en")
        if language not in ("en", "vi"):
            raise ValueError("Invalid language")
        state.language = language
        if op == "chat" and "qc_context" in body:
            from desktop import qc_assistant
            ctx = body.get("qc_context")
            if not isinstance(ctx, dict):
                raise ValueError("Invalid qc_context")
            validated = qc_assistant.validate_context_request(
                ctx,
                expected_digest=str(body.get("expected_digest") or ""),
                expected_project=str(ctx.get("project_id") or ""),
                expected_provider=str(body.get("backend") or ""),
                expected_revision=ctx.get("revision", -1),
            )
            clean_body = {k: v for k, v in body.items() if k not in ("qc_context", "expected_digest")}
            clean_body["goal"] = validated["prompt"]
            saved_history = state.history
            orig_chat = state._chat

            def _isolated_chat(run_obj, turn_obj):
                try:
                    state.history = {}
                    return orig_chat(run_obj, turn_obj)
                finally:
                    state.history = saved_history
                    state._chat = orig_chat

            state._chat = _isolated_chat
            try:
                return state.start_run(clean_body, chat=True)
            except Exception:
                state._chat = orig_chat
                raise
        if op == "run" and "replay_id" in body:
            return _reviewed_replay(state, body)
        if op == "run":
            state._draft_replay = None
        if op == "run" and "qc_case_plan" in body:
            from desktop import qc_browser
            qc_browser.validate_case_plan_payload(body["qc_case_plan"])
            body = {k: v for k, v in body.items() if k != "qc_case_plan"}
        return state.start_run(body, chat=op == "chat")
    if op == "upload":
        data = base64.b64decode(body.get("data", ""), validate=True)
        if len(data) > MAX_UPLOAD:
            raise ValueError("File too large")
        return state.upload(body.get("name", ""), data)
    if op == "screenshot":
        png = state.screenshot(body.get("file", ""))
        return {"src": "data:image/png;base64," + base64.b64encode(png).decode("ascii")}
    if op == "confirm" and body.get("confirmation_id"):
        return state.confirm(body)
    if op == "stop":
        return state.stop()
    if op == "pause":
        return state.pause()
    if op == "resume":
        return state.resume()
    if op == "redirect":
        return state.redirect(body.get("goal", ""))
    if op == "retry":
        return state.retry()
    if op == "new-chat":
        return state.new_chat()
    if op in ("export", "close-browser"):
        if op == "close-browser":
            state._draft_replay = None
        if recording and op == "close-browser":
            recording.discard_recording()
            state._recording = None
        return state.manage(op == "export")
    if op == "record-start":
        if body.get("opt_in") is not True:
            raise ValueError("Recording requires explicit opt_in=True")
        if recording or state.worker or state.busy:
            raise ValueError("An operation is already active")
        driver = getattr(state.browser, "driver", None)
        if not driver:
            raise Rejected(400, "no_browser_for_recording")
        reply = driver.start_recording(opt_in=True)
        if reply.get("recording") is not True:
            raise ValueError("The browser did not start recording")
        state._draft_replay = None
        state._record_url = getattr(state.browser, "current_url", "")
        state._recording = driver
        state.exportable = False
        return {"ok": True, "recording": True, "verified": False, "exportable": False}
    if op == "record-stop":
        if not recording or recording is not getattr(state.browser, "driver", None):
            raise ValueError("No active recording in this browser")
        draft = recording.stop_recording()
        state._recording = None
        url = state._record_url
        parts = urlsplit(url or "")
        # A direct batch supports eight actions including the final assertion.
        # Placeholder values require manual mapping and must never be submitted.
        preview = {}
        if (not draft.paused_reason and 1 <= len(draft.steps) <= 7
                and parts.scheme in ("http", "https") and parts.hostname
                and not (parts.username or parts.password or parts.query or parts.fragment)
                and url == getattr(state.browser, "current_url", None)
                and all(row.get("action") == "click" and row.get("target") for row in draft.steps)):
            token = secrets.token_hex(16)
            steps = tuple({"action": "click", "target": row["target"]} for row in draft.steps)
            state._draft_replay = (token, recording, url, steps)
            preview = {"replay_id": token, "replay_url": url}
        return {"ok": True, "recording": False, "verified": False, "exportable": False, **preview,
                "steps": list(draft.steps), "paused_reason": draft.paused_reason}
    if op == "record-discard":
        state._draft_replay = None
        driver = recording or getattr(state.browser, "driver", None)
        if driver and not state.worker:
            driver.discard_recording()
        state._recording = None
        return {"ok": True, "discarded": True, "verified": False, "exportable": False}
    if op == "panel-visibility":
        if set(body) != {"visible"} or not isinstance(body.get("visible"), bool):
            raise ValueError("panel-visibility requires boolean visible field")
        state._panel_visible = body["visible"]
        return {"ok": True, "visible": body["visible"], "run_seq": int(getattr(state, "run_seq", 0))}
    if op == "panel-state":
        if body:
            raise ValueError("panel-state accepts no extra fields")
        return {
            "ok": True,
            "run_seq": int(getattr(state, "run_seq", 0)),
            "visible": bool(getattr(state, "_panel_visible", False)),
            "busy": bool(getattr(state, "busy", False)),
            "paused": bool(state.pause_event.is_set()),
        }
    if op == "panel-intent":
        parsed = validate_panel_intent(body, current_run_seq=int(getattr(state, "run_seq", 0)))
        if parsed.intent == "stop":
            barrier = state.forward_native_stop(reason="panel_stop")
            return {"ok": True, "intent": "stop", "run_seq": parsed.run_seq, "epoch": barrier.epoch, "stopped": barrier.stopped}
        if parsed.intent == "pause":
            state.pause_event.set()
            return {"ok": True, "intent": "pause", "run_seq": parsed.run_seq, "paused": True}
        if parsed.intent == "resume":
            state.pause_event.clear()
            return {"ok": True, "intent": "resume", "run_seq": parsed.run_seq, "paused": False}
        if parsed.intent in ("expand", "collapse"):
            state._panel_visible = parsed.intent == "collapse"
        return {"ok": True, "intent": parsed.intent, "run_seq": parsed.run_seq, "epoch": parsed.epoch}
    raise ValueError("Invalid operation")


def _studio_request(state, request):
    """Keep the native Studio pipe chat-only, including for previously approved profiles."""
    if not isinstance(request, dict) or not isinstance(request.get("op"), str):
        raise ValueError("Invalid request")
    if request["op"] not in {"catalog", "models", "chat", "new-chat", "events", "stop"} or request.get("allow_browser") is True:
        raise PermissionError("Unsupported Studio operation")
    return dispatch(state, request)


def serve(state, reader, writer):
    try:
        while line := reader.readline(LIMIT + 1):
            if len(line) > LIMIT:
                return 2
            try:
                response = _studio_request(state, json.loads(line))
            except PermissionError:
                response = {"error": "denied"}
            except Rejected as exc:
                response = {"error": "busy" if exc.status == 409 else "invalid", "message": str(exc)}
            except (ValueError, TypeError, KeyError, RecursionError):
                response = {"error": "invalid"}
            except (OSError, RuntimeError):
                response = {"error": "unavailable"}
            writer.write(json.dumps(response).encode("ascii") + b"\n")
            writer.flush()
        return 0
    finally:
        state.close_workspace()


def main():
    os.umask(0o077)
    if os.name == "nt":
        root = Path(os.environ["LOCALAPPDATA"]) / "SynapseQA-workspace"
    else:
        root = Path.home() / ".local/share/synapse-qa-workspace"
        paths = ["/opt/homebrew/bin", "/usr/local/bin", str(Path.home() / ".local/bin")]
        os.environ["PATH"] = os.pathsep.join([os.environ.get("PATH", os.defpath), *paths])
    if root.is_symlink():
        raise ValueError("Invalid workspace")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chdir(root)
    return serve(ChatState(root, None, None), sys.stdin.buffer, sys.stdout.buffer)
