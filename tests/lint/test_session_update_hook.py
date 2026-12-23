# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Session startup through the installed script in an unrelated project."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch

from tools.lint import update_sentinel as sentinel

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / "ai-agents/hooks/session_start.py"
_NEXT_MAJOR_VERSION = f"{sentinel.parse_semver(sentinel.get_local_version())[0] + 1}.0.0"


def invoke(tmp_path, host, newer=False):
    client = tmp_path / "client"
    client.mkdir(exist_ok=True)
    env = dict(os.environ, HOME=str(tmp_path), USERPROFILE=str(tmp_path), SYNAPSE_AUTO_UPDATE="0")
    for key in ("CI", "GITHUB_ACTIONS", "AGENT_QA_OFFLINE", "SYNAPSE_OFFLINE"):
        env.pop(key, None)
    if newer:
        with patch.object(sentinel, "CACHE_FILE", str(tmp_path / ".agent_memory/update_cache.json")):
            sentinel.write_update_cache({"latest_remote_version": _NEXT_MAJOR_VERSION, "last_check_timestamp": time.time()})
    else:
        env["SYNAPSE_OFFLINE"] = "1"
    res = subprocess.run([sys.executable, "-I", str(HOOK), "--host", host], cwd=client, env=env,
                         input=json.dumps({"cwd": str(client)}), capture_output=True, text=True, timeout=8)
    assert res.returncode == 0
    return json.loads(res.stdout)


def test_hook_positive(tmp_path):
    notice = invoke(tmp_path, "claude", newer=True)["hookSpecificOutput"]
    assert notice["hookEventName"] == "SessionStart"
    assert _NEXT_MAJOR_VERSION in notice["additionalContext"]


def test_hook_boundary(tmp_path):
    assert invoke(tmp_path, "claude") == {}
    assert invoke(tmp_path, "antigravity") == {"injectSteps": []}


def test_hook_negative(tmp_path):
    client_hook = tmp_path / "ai-agents/hooks/session_start.py"
    client_hook.parent.mkdir(parents=True)
    client_hook.write_text("raise RuntimeError('unexpected workspace script')")
    config = json.loads((HOOK.parent / "hooks.json").read_text())
    command = config["synapse-auto-updater"]["SessionStart"][0]["command"]
    from shlex import split
    env = dict(os.environ)
    env.pop("PLUGIN_ROOT", None)
    result = subprocess.run([sys.executable, *split(command)[1:]], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert result.returncode == 0
    assert json.loads(result.stdout) == {"injectSteps": []}


def test_hook_cli_resilience(tmp_path):
    step = invoke(tmp_path, "antigravity", newer=True)["injectSteps"][0]["systemMessage"]
    assert "agent-qa update" in step["systemMessage"]
    assert _NEXT_MAJOR_VERSION in step["metadata"]["user_markdown"]


def test_hook_reports_worker_start_failure(tmp_path):
    import runpy
    from dataclasses import replace
    code = runpy.run_path(str(HOOK), run_name="session_fixture")
    with patch.dict(os.environ, {"SYNAPSE_AUTO_UPDATE": "1"}, clear=True), patch.object(sentinel, "schedule_refresh"), patch.object(sentinel, "read_status", return_value=replace(sentinel.ReleaseStatus(str(ROOT), "5.1.1", "9.0.0", "available", time.time(), False, None), stale=False)), patch("subprocess.Popen", side_effect=OSError("worker unavailable")):
        message = code["session_notice"](tmp_path)
    assert "9.0.0" in message
    assert "agent-qa update" in message
    assert "auto-updated" not in message


def test_installed_hook_dispatch_and_consent(tmp_path, monkeypatch, capsys):
    import io
    import runpy
    from unittest.mock import Mock

    client = tmp_path / "client"
    client.mkdir()
    worker = Mock()
    refresh = Mock()
    monkeypatch.setattr(subprocess, "Popen", worker)
    monkeypatch.setattr(sentinel, "schedule_refresh", refresh)
    for host, consent, stale, state, relation, cwd, starts in (
        ("antigravity", "1", False, "available", "behind", str(client), True),
        ("claude", "1", False, "available", None, "relative", True),
        ("claude", "1", True, "available", None, None, False),
        ("antigravity", "0", False, "available", None, str(client), False),
        ("claude", "1", False, "current", None, str(client), False),
    ):
        status = sentinel.ReleaseStatus(str(ROOT), "5.1.1", "8.8.8", state, time.time(), stale, relation)
        monkeypatch.setattr(sentinel, "read_status", lambda owner: status)
        monkeypatch.setenv("SYNAPSE_AUTO_UPDATE", consent)
        monkeypatch.setattr(sys, "argv", [str(HOOK), "--host", host])
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"cwd": cwd})))
        worker.reset_mock()
        refresh.reset_mock()
        with patch.object(sys, "path", list(sys.path)):
            runpy.run_module("ai-agents.hooks.session_start", run_name="__main__")
        result = json.loads(capsys.readouterr().out)
        refresh.assert_called_once_with(str(ROOT))
        if starts:
            worker.assert_called_once_with(
                [sys.executable, "-I", str(ROOT / "tools/lint/update_sentinel.py"), "--update"],
                cwd=client if cwd == str(client) else ROOT, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
                start_new_session=os.name != "nt",
            )
        else:
            worker.assert_not_called()
        if state == "current":
            assert result == {}
        else:
            message = (result["hookSpecificOutput"]["additionalContext"] if host == "claude"
                       else result["injectSteps"][0]["systemMessage"]["systemMessage"])
            assert ("upstream main" if relation == "behind" else "8.8.8") in message
            assert "5.1.1" in message
