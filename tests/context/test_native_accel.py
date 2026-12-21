#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-scenario verification battery for tools/context/native_accel.py."""

from __future__ import annotations

import hashlib
import json
import sys
import types
from pathlib import Path
from typing import Dict

import pytest
from tests.helpers.cli_harness import run_cli_inprocess

from tools.context import native_accel
from tools.context.native_accel import (
    NativeAcceleratorCapabilitiesDTO,
    get_accelerator_capabilities,
    sha256_file_digest_fast,
    strip_comments_and_strings_fast,
)


def test_native_accel_positive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Positive: fallback probe, lexical stripping, and SHA-256 digest work cleanly."""
    # Simulate a missing optional extension even on a native build runner.
    with monkeypatch.context() as fallback:
        fallback.setitem(sys.modules, "_synapse_native", None)
        caps = get_accelerator_capabilities()
    assert isinstance(caps, NativeAcceleratorCapabilitiesDTO)
    assert caps.backend == "python_stdlib"
    assert caps.native_available is False
    assert caps.platform_tag != ""
    assert "strip_comments_and_strings_fast" in caps.supported_ops
    assert "sha256_file_digest_fast" in caps.supported_ops
    assert caps.to_dict()["backend"] == "python_stdlib"
    from dataclasses import FrozenInstanceError
    with pytest.raises(FrozenInstanceError):
        caps.backend = "rust_pyo3"  # type: ignore[misc]

    # Single slash / star arithmetic operators must stay intact in C-like languages
    expr = "const ratio = a / b; const prod = c * d;\n"
    assert strip_comments_and_strings_fast(expr, "javascript") == expr

    py_src = 'x = "hello"  # comment\ny = \'world\'\n'
    py_out = strip_comments_and_strings_fast(py_src, "python")
    assert py_out.count("\n") == py_src.count("\n")
    assert "hello" not in py_out
    assert "comment" not in py_out
    assert "world" not in py_out
    assert "x =" in py_out and "y =" in py_out

    js_src = "const a = 1; // line\n/* block\ncomment */\nconst s = `tpl`;\n"
    js_out = strip_comments_and_strings_fast(js_src, "javascript")
    assert js_out.count("\n") == js_src.count("\n")
    assert "line" not in js_out
    assert "block" not in js_out
    assert "tpl" not in js_out
    assert "const a = 1;" in js_out

    target = tmp_path / "sample.bin"
    raw = b"synapse-hub-native-accel"
    target.write_bytes(raw)
    assert sha256_file_digest_fast(target) == hashlib.sha256(raw).hexdigest()


def test_native_accel_negative(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Negative: mock native dispatch obeys force_python toggle; invalid inputs raise."""
    called = {"strip": 0, "sha": 0}
    fake_mod = types.ModuleType("_synapse_native")

    def _fake_strip(source: str, language: str) -> str:
        called["strip"] += 1
        return f"NATIVE:{language}:{len(source)}"

    def _fake_sha(path_str: str) -> str:
        called["sha"] += 1
        return "deadbeef" * 8

    fake_mod.strip_comments_and_strings_fast = _fake_strip  # type: ignore[attr-defined]
    fake_mod.sha256_file_digest_fast = _fake_sha  # type: ignore[attr-defined]
    monkeypatch.setattr(native_accel, "_load_native_module", lambda: fake_mod)

    native_caps = get_accelerator_capabilities()
    assert native_caps.backend == "rust_pyo3"
    assert native_caps.native_available is True
    assert strip_comments_and_strings_fast("abc", "python") == "NATIVE:python:3"
    assert called["strip"] == 1

    forced_caps = get_accelerator_capabilities(force_python=True)
    assert forced_caps.backend == "python_stdlib"
    assert forced_caps.native_available is True
    assert strip_comments_and_strings_fast("x = 1 # c", "python", force_python=True).startswith("x = 1")
    assert called["strip"] == 1

    sample = tmp_path / "f.txt"
    sample.write_text("hi", encoding="utf-8")
    assert sha256_file_digest_fast(sample) == "deadbeef" * 8
    assert called["sha"] == 1
    assert sha256_file_digest_fast(sample, force_python=True) == hashlib.sha256(b"hi").hexdigest()

    with pytest.raises(FileNotFoundError):
        sha256_file_digest_fast(tmp_path / "does_not_exist.bin", force_python=True)

    with pytest.raises(TypeError):
        strip_comments_and_strings_fast(123, "python")  # type: ignore[arg-type]


def test_native_accel_boundary(tmp_path: Path) -> None:
    """Boundary: empty strings, unclosed comments, escaped quotes, empty file, unknown lang."""
    assert strip_comments_and_strings_fast("", "python") == ""
    assert strip_comments_and_strings_fast("/* unclosed\ncomment", "typescript").count("\n") == 1
    assert "comment" not in strip_comments_and_strings_fast("/* unclosed\ncomment", "typescript")

    escaped = 'a = "q\\"inner\\"end"\nb = 2'
    escaped_out = strip_comments_and_strings_fast(escaped, "python")
    assert "inner" not in escaped_out
    assert "b = 2" in escaped_out
    assert len(escaped_out) == len(escaped)

    single_esc = "s = 'it\\'s ok'\nz = 9"
    single_out = strip_comments_and_strings_fast(single_esc, "python")
    assert "ok" not in single_out
    assert "z = 9" in single_out

    backtick_esc = "t = `a\\`b`\nw = 1"
    bt_out = strip_comments_and_strings_fast(backtick_esc, "javascript")
    assert "w = 1" in bt_out
    assert len(bt_out) == len(backtick_esc)

    # Trailing backslash inside quotes must not crash or over-advance
    assert len(strip_comments_and_strings_fast('"\\', "python")) == 2
    assert len(strip_comments_and_strings_fast("'\\", "python")) == 2
    assert len(strip_comments_and_strings_fast("`\\", "javascript")) == 2

    # Unknown language leaves plain identifiers intact
    assert strip_comments_and_strings_fast("alpha # keep", "unknown") == "alpha # keep"

    empty_file = tmp_path / "empty.bin"
    empty_file.write_bytes(b"")
    assert sha256_file_digest_fast(empty_file) == hashlib.sha256(b"").hexdigest()


def test_native_accel_cli_and_resilience() -> None:
    """CLI/Resilience: --json and --force-python return deterministic capability JSON."""
    repo_root = Path(__file__).resolve().parents[2]
    proc = run_cli_inprocess(
        [sys.executable, "tools/context/native_accel.py", "--json", "--force-python"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr: {proc.stderr}"
    payload: Dict[str, object] = json.loads(proc.stdout)
    assert payload["backend"] == "python_stdlib"
    assert isinstance(payload["supported_ops"], list)
    assert "strip_comments_and_strings_fast" in payload["supported_ops"]
