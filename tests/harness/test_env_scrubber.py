# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-38 part 1 contract tests for credential scrubbing and short-path worker sandboxes."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
import os
from pathlib import Path
import sys

import pytest
from tests.helpers.cli_harness import run_cli_inprocess

from tools.harness.env_scrubber import (
    FORBIDDEN_SECRET_ENV_VARS,
    ScrubbedEnv,
    provider_keys,
    provision_worker_sandbox,
    scrub_env,
    validate_no_dangerous_flags,
)


def test_positive_25_var_secret_matrix_zero_subprocess_leak(tmp_path: Path) -> None:
    assert len(FORBIDDEN_SECRET_ENV_VARS) >= 25
    secret_env = {k: f"canary-val-{i}" for i, k in enumerate(FORBIDDEN_SECRET_ENV_VARS)}
    source = {
        **dict(os.environ),
        **secret_env,
        "CUSTOM_APP_TOKEN": "canary-custom-tok",
        "BILLING_API_KEY": "canary-billing-key",
        "MY_PASSWORD": "canary-password",
    }
    sandbox = provision_worker_sandbox(rollout_id="r1")
    try:
        clean, meta = scrub_env(source, sandbox_paths=sandbox)
        assert isinstance(meta, ScrubbedEnv)
        assert meta.removed_count >= 28
        assert meta.sandbox_tmpdir == str(sandbox["tmp"])
        with pytest.raises(FrozenInstanceError):
            meta.removed_count = 0  # type: ignore[misc]

        for key in (*FORBIDDEN_SECRET_ENV_VARS, "CUSTOM_APP_TOKEN", "BILLING_API_KEY", "MY_PASSWORD"):
            assert key not in clean
            assert key not in meta.kept_keys

        probe = run_cli_inprocess(
            [sys.executable, "-c", "import json,os; print(json.dumps(dict(os.environ)))"],
            env=clean,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
            timeout=15,
        )
        child_env = json.loads(probe.stdout)
        for key in (*FORBIDDEN_SECRET_ENV_VARS, "CUSTOM_APP_TOKEN", "BILLING_API_KEY", "MY_PASSWORD"):
            assert key not in child_env
        child_upper = {k.upper(): v for k, v in child_env.items()}
        assert child_upper["TMPDIR"] == str(sandbox["tmp"])
        assert child_upper["NPM_CONFIG_PREFIX"] == str(sandbox["npm_prefix"])
        assert child_upper["PYTHONUSERBASE"] == str(sandbox["py_userbase"])
    finally:
        import shutil

        shutil.rmtree(sandbox["root"], ignore_errors=True)

    with pytest.raises(ValueError, match="AF_UNIX"):
        provision_worker_sandbox(tmp_path / ("x" * 90), rollout_id="r1")


def test_provider_keys_and_explicit_allowlist() -> None:
    assert provider_keys("none") == ()
    assert "OPENAI_API_KEY" in provider_keys("openai")
    assert "ANTHROPIC_API_KEY" in provider_keys("anthropic")
    assert "GEMINI_API_KEY" in provider_keys("gemini")
    with pytest.raises(ValueError, match="provider"):
        provider_keys("unknown-llm")

    src = {
        "PATH": "/usr/bin",
        "OPENAI_API_KEY": "sk-allowed",
        "ANTHROPIC_API_KEY": "ant-blocked",
        "GITHUB_TOKEN": "ghp-blocked",
    }
    clean, meta = scrub_env(src, allowlist=provider_keys("openai"))
    assert clean["OPENAI_API_KEY"] == "sk-allowed"
    assert "ANTHROPIC_API_KEY" not in clean
    assert "GITHUB_TOKEN" not in clean
    assert meta.removed_count == 2


def test_sandbox_isolation_and_af_unix_length_bound() -> None:
    sb_a = provision_worker_sandbox(rollout_id="worker-a")
    sb_b = provision_worker_sandbox(rollout_id="worker-b")
    try:
        assert sb_a["tmp"] != sb_b["tmp"]
        assert len(str(sb_a["tmp"])) <= 85
        assert len(str(sb_b["tmp"])) <= 85
        secret_file = sb_a["tmp"] / "private.tmp"
        secret_file.write_text("worker-a-only", encoding="utf-8")
        assert not (sb_b["tmp"] / "private.tmp").exists()
        assert sb_a["tmp"] not in sb_b["tmp"].parents
        assert sb_b["tmp"] not in sb_a["tmp"].parents

        src = {"HOME": "/home/alice", "USERPROFILE": "C:\\Users\\alice", "AWS_SECRET_ACCESS_KEY": "x"}
        clean, _ = scrub_env(src, sandbox_paths=sb_a)
        assert clean["HOME"] == "/home/alice"
        assert clean["USERPROFILE"] == "C:\\Users\\alice"
    finally:
        import shutil

        shutil.rmtree(sb_a["root"], ignore_errors=True)
        shutil.rmtree(sb_b["root"], ignore_errors=True)


def test_negative_dangerous_flags_and_invalid_rollout_id() -> None:
    for bad_arg in (
        "--dangerously-skip-permissions",
        "--dangerously-bypass-approvals-and-sandbox",
        "--no-sandbox",
        "--disable-sandbox",
        "--allow-unrestricted",
    ):
        with pytest.raises(ValueError, match="flag"):
            validate_no_dangerous_flags(["runner", bad_arg])

    validate_no_dangerous_flags(["pytest", "-q", "--maxfail=1"])

    with pytest.raises(ValueError, match="rollout_id"):
        provision_worker_sandbox(rollout_id="../escape")
    with pytest.raises(ValueError, match="rollout_id"):
        provision_worker_sandbox(rollout_id="")
