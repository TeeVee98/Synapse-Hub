# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Private stdio worker. No vault API, network listener or arbitrary command dispatch."""
import base64
import json
import os
from pathlib import Path
import sys

from tools.computer_use import chat_workspace
from tools.computer_use.chat_ui import ChatState, MAX_UPLOAD, Rejected, _backend_status

LIMIT = 8 * 1024 * 1024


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
    if op == "catalog":
        sources = state.backend_status(force=True) if hasattr(state, "backend_status") else _backend_status()
        return {"skills": chat_workspace.directory(), "sources": sources}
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
        return state.model_list(body.get("backend", "auto"))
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
    if op == "new-chat":
        return state.new_chat()
    if op in ("export", "close-browser"):
        return state.manage(op == "export")
    if op == "record-start":
        if body.get("opt_in") is not True:
            raise ValueError("Recording requires explicit opt_in=True")
        state._recording = {"active": True, "verified": False, "steps": []}
        return {"ok": True, "recording": True, "verified": False, "exportable": False}
    if op == "record-stop":
        from tools.computer_use.drivers.live_browser_driver import sanitize_recorded_steps
        raw_steps = body.get("steps")
        steps = list(sanitize_recorded_steps(raw_steps if isinstance(raw_steps, list) else []))
        state._recording = {"active": False, "verified": False, "steps": steps}
        return {"ok": True, "recording": False, "verified": False, "exportable": False, "steps": steps}
    if op == "record-discard":
        state._recording = {"active": False, "verified": False, "steps": []}
        return {"ok": True, "discarded": True, "verified": False, "exportable": False}
    raise ValueError("Invalid operation")


def serve(state, reader, writer):
    try:
        while line := reader.readline(LIMIT + 1):
            if len(line) > LIMIT:
                return 2
            try:
                response = dispatch(state, json.loads(line))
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
