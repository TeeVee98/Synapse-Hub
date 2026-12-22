# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Guard the exact native backport inputs, outputs and probe failures."""

import importlib.metadata
import importlib.util
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from tools.security import pillow_backport as bp


def test_both_guards_apply_once_and_preserve_unrelated_code() -> None:
    source = (
        "#include <Python.h>\n"
        "#define DIV_I(type, v1, v2) ((v2) != 0) ? (v1) / (v2) : 0\n"
        "#define MOD_I(type, v1, v2) ((v2) != 0) ? (v1) % (v2) : 0\n"
        "/* original footer */\n"
    )
    updated = bp.patch_source(source)
    assert "(v1) == INT32_MIN) ? INT32_MIN : (v1) / (v2)" in updated
    assert "((v2) == 0 || (v2) == -1) ? 0 : (v1) % (v2)" in updated
    assert updated.endswith("/* original footer */\n")
    for bad in (source + source, updated, source.split("#define MOD_I")[0]):
        with pytest.raises(ValueError):
            bp.patch_source(bad)


def test_binary_must_match_interpreter_and_version(tmp_path: Path) -> None:
    binary = tmp_path / "native.so"
    with patch.object(importlib.metadata, "version", return_value="13.0.0"):
        with patch.object(importlib.util, "find_spec", return_value=SimpleNamespace(origin=str(binary))):
            assert bp.installed_library("13.0.0") == binary.resolve()
            with pytest.raises(ValueError):
                bp.installed_library("10.4.0")
        for bad in (None, SimpleNamespace(origin=None)):
            with patch.object(importlib.util, "find_spec", return_value=bad), pytest.raises(ValueError):
                bp.installed_library("13.0.0")


@pytest.mark.parametrize("code", [0, 1, -8])
def test_probe_checks_full_subprocess_result(tmp_path: Path, code: int) -> None:
    with patch.object(subprocess, "run", return_value=SimpleNamespace(returncode=code)) as run:
        assert bp.probe(tmp_path / "native.so") is (code == 0)
        assert run.call_args.kwargs["check"] is False
        assert run.call_args.args[0][1] == "-I"
        assert run.call_args.kwargs["timeout"] > 0
