# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-57 tests for M90 `qa network` CLI operations, offline defaults, and zero leakage."""
from __future__ import annotations

import json
from pathlib import Path
import pytest

from tools.orchestration import qa_platform


def test_m90_tc57_qa_network_offline_status_preview_subscribe_withdraw_disable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)

    # Default status is Private, local provider, zero .synapse/ writes
    rc = qa_platform.main(["network", "status", "--json"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["network_v1"]["operation"] == "status"
    assert out["network_v1"]["mode"] == "private"
    assert out["network_v1"]["provider"] == "local"
    assert out["network_v1"]["reason_code"] == "private_default"
    assert not (tmp_path / ".synapse").exists()

    # Text rendering works
    rc_txt = qa_platform.main(["network", "status"])
    assert rc_txt == 0
    txt = capsys.readouterr().out
    assert "QA network status" in txt
    assert "private" in txt

    # Offline preview renders bounded LessonCard JSON without remote calls
    rc_prev = qa_platform.main([
        "network", "preview",
        "--domain", "web_pom",
        "--trigger", "after_list_refresh",
        "--check", "repeat_permission_check",
        "--expected", "forbidden_action_stays_denied",
        "--json",
    ])
    assert rc_prev == 0
    prev = json.loads(capsys.readouterr().out)["network_v1"]
    assert prev["operation"] == "preview"
    assert prev["state"] == "preview_only"
    assert prev["card"]["domain"] == "web_pom"
    assert "public fork" in prev["visibility_warning"].lower()

    # Subscribe stays receive-only locally
    rc_sub = qa_platform.main(["network", "subscribe", "--audience", "community", "--domain", "web_pom", "--json"])
    assert rc_sub == 0
    sub = json.loads(capsys.readouterr().out)["network_v1"]
    assert sub["state"] == "subscribed_receive_only"
    assert sub["contribute"] is False

    # Private withdrawal gives offline instructions only
    rc_wd = qa_platform.main(["network", "withdraw", "--receipt", "a" * 64, "--json"])
    assert rc_wd == 0
    wd = json.loads(capsys.readouterr().out)["network_v1"]
    assert wd["state"] == "offline_instructions"

    # Disable succeeds cleanly
    rc_dis = qa_platform.main(["network", "disable", "--json"])
    assert rc_dis == 0
    assert json.loads(capsys.readouterr().out)["network_v1"]["state"] == "disabled"


def test_m90_tc57_qa_network_denies_implicit_submit_pull_verify_and_invalid_args(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)

    # Submit refuses without explicit interactive grant / contribute mode
    assert qa_platform.main(["network", "submit", "--preview", "p1", "--json"]) == 2
    sub_err = json.loads(capsys.readouterr().out)
    assert "network_v1" in sub_err
    assert sub_err["network_v1"]["reason_code"] == "consent_or_policy_required"

    # Pull refuses in Private mode without gh/network
    assert qa_platform.main(["network", "pull", "--domain", "web_pom", "--json"]) == 2
    pull_err = json.loads(capsys.readouterr().out)
    assert pull_err["network_v1"]["reason_code"] == "policy_receive_disabled"

    # Verify with unknown item returns exit 1 (rejected check)
    assert qa_platform.main(["network", "verify", "--item", "missing-id", "--json"]) == 1
    ver_err = json.loads(capsys.readouterr().out)
    assert ver_err["network_v1"]["state"] == "unverified"

    # Invalid operation returns exit 2
    with pytest.raises(SystemExit) as exc:
        qa_platform.main(["network", "bogus_op"])
    assert exc.value.code == 2

    # Preview rejects out-of-catalog enum with exit 2
    assert qa_platform.main([
        "network", "preview", "--domain", "web_pom", "--trigger", "CANARY_SECRET_99", "--json",
    ]) == 2
    bad_prev = capsys.readouterr().out
    assert "CANARY_SECRET_99" not in bad_prev
    assert not (tmp_path / ".synapse").exists()
