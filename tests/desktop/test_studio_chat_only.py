# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Synapse Hub by Thế Vị (@TeeVee98) | MIT
"""The packaged Studio accepts chat operations alone on its separate workspace pipe."""
import io
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from desktop import workspace


def request(payload, monkeypatch):
    dispatch = Mock(return_value={"ok": True})
    monkeypatch.setattr(workspace, "dispatch", dispatch)
    output = io.BytesIO()
    state = SimpleNamespace(close_workspace=Mock())
    assert workspace.serve(state, io.BytesIO(json.dumps(payload).encode() + b"\n"), output) == 0
    state.close_workspace.assert_called_once_with()
    return json.loads(output.getvalue()), dispatch


@pytest.mark.parametrize("op", ["chat", "models", "new-chat", "events", "stop", "catalog"])
def test_positive_chat_commands(op, monkeypatch):
    response, dispatch = request({"op": op, "allow_ai": True, "body": {}}, monkeypatch)
    assert response == {"ok": True}
    dispatch.assert_called_once()


@pytest.mark.parametrize("op", ["run", "upload", "screenshot", "confirm", "pause", "resume", "retry",
                                "redirect", "export", "close-browser", "record-start", "record-stop",
                                "record-discard", "panel-state", "panel-visibility", "panel-intent", "unknown"])
def test_negative_legacy_approval_never_enables_execution(op, monkeypatch):
    response, dispatch = request({"op": op, "allow_browser": True, "allow_ai": True}, monkeypatch)
    assert response == {"error": "denied"}
    dispatch.assert_not_called()


@pytest.mark.parametrize("payload", [None, [], {"op": []}, {}, {"op": None}])
def test_boundary_invalid_input(payload, monkeypatch):
    response, dispatch = request(payload, monkeypatch)
    assert response == {"error": "invalid"}
    dispatch.assert_not_called()


def test_resilience_chat_rejects_browser_grant(monkeypatch):
    response, dispatch = request({"op": "chat", "allow_browser": True}, monkeypatch)
    assert response == {"error": "denied"}
    dispatch.assert_not_called()
