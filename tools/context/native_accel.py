#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/context/native_accel.py — Optional Rust/PyO3 Native Accelerator Dispatch Seam
-----------------------------------------------------------------------------------
Provides a transparent dispatch boundary for hot lexical-stripping and SHA-256
digest operations. Lazily probes the optional `_synapse_native` Rust/PyO3 extension
and falls back cleanly to byte-identical pure-Python stdlib implementations on
hosts without a compiled extension (macOS/Linux/Windows zero-cargo baseline).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import importlib
import json
from pathlib import Path
import platform
import sys
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple, Union

_SUPPORTED_OPS: Tuple[str, ...] = (
    "strip_comments_and_strings_fast",
    "sha256_file_digest_fast",
)
_SHA256_CHUNK_SIZE = 65536


@dataclass(frozen=True)
class NativeAcceleratorCapabilitiesDTO:
    """Immutable report describing the active native/stdlib accelerator backend."""

    backend: Literal["rust_pyo3", "python_stdlib"]
    native_available: bool
    platform_tag: str
    supported_ops: Tuple[str, ...]

    def to_dict(self) -> Dict[str, object]:
        return {
            "backend": self.backend,
            "native_available": self.native_available,
            "platform_tag": self.platform_tag,
            "supported_ops": list(self.supported_ops),
        }


def _load_native_module() -> Optional[Any]:
    """Lazily imports optional `_synapse_native` Rust/PyO3 extension, or returns None."""
    try:
        return importlib.import_module("_synapse_native")
    except ImportError:
        return None


def get_accelerator_capabilities(*, force_python: bool = False) -> NativeAcceleratorCapabilitiesDTO:
    """Probes optional Rust/PyO3 extension availability without failing on stdlib-only hosts."""
    native_mod = _load_native_module()
    native_available = native_mod is not None
    backend: Literal["rust_pyo3", "python_stdlib"] = (
        "rust_pyo3" if (native_available and not force_python) else "python_stdlib"
    )
    platform_tag = f"{platform.system().lower()}-{platform.machine().lower()}"
    return NativeAcceleratorCapabilitiesDTO(
        backend=backend,
        native_available=native_available,
        platform_tag=platform_tag,
        supported_ops=_SUPPORTED_OPS,
    )


def _enter_token_state(
    c: str,
    nxt: str,
    is_c_like: bool,
    is_hash_comment: bool,
    supports_backtick: bool,
) -> Tuple[str, str, int]:
    """Selects the next lexical state, emitted placeholder, and cursor step from NORMAL."""
    if is_c_like and c == "/" and nxt == "/":
        return "LINE_COMMENT", "  ", 2
    if is_c_like and c == "/" and nxt == "*":
        return "BLOCK_COMMENT", "  ", 2
    if is_hash_comment and c == "#":
        return "LINE_COMMENT", " ", 1
    if c == '"':
        return "DOUBLE_QUOTE", " ", 1
    if c == "'":
        return "SINGLE_QUOTE", " ", 1
    if supports_backtick and c == "`":
        return "BACKTICK", " ", 1
    return "NORMAL", c, 1


def _consume_quoted_char(source: str, i: int, n: int, delim: str) -> Tuple[str, int, bool]:
    """Consumes one character (or escape pair) inside a quoted literal."""
    c = source[i]
    if c == "\\":
        if i + 1 < n:
            escaped = "\n" if source[i + 1] == "\n" else " "
            return f" {escaped}", i + 2, False
        return " ", i + 1, False
    if c == delim:
        return " ", i + 1, True
    return ("\n" if c == "\n" else " "), i + 1, False


_QUOTE_DELIMITERS: Dict[str, str] = {
    "DOUBLE_QUOTE": '"',
    "SINGLE_QUOTE": "'",
    "BACKTICK": "`",
}


def _strip_comments_and_strings_python(source: str, language: str) -> str:
    """Pure-Python stdlib implementation preserving exact line and character positions."""
    chars: List[str] = []
    i = 0
    n = len(source)
    state = "NORMAL"

    is_c_like = language in ("typescript", "javascript", "java", "groovy")
    is_hash_comment = language in ("python", "groovy")
    supports_backtick = language in ("typescript", "javascript")

    while i < n:
        c = source[i]
        nxt = source[i + 1] if i + 1 < n else ""

        if state == "NORMAL":
            state, emitted, step = _enter_token_state(c, nxt, is_c_like, is_hash_comment, supports_backtick)
            chars.append(emitted)
            i += step
            continue

        if state == "LINE_COMMENT":
            chars.append("\n" if c == "\n" else " ")
            if c == "\n":
                state = "NORMAL"
            i += 1
            continue

        if state == "BLOCK_COMMENT":
            if c == "*" and nxt == "/":
                chars.append("  ")
                state = "NORMAL"
                i += 2
                continue
            chars.append("\n" if c == "\n" else " ")
            i += 1
            continue

        emitted, i, closed = _consume_quoted_char(source, i, n, _QUOTE_DELIMITERS[state])
        chars.append(emitted)
        if closed:
            state = "NORMAL"

    return "".join(chars)


def strip_comments_and_strings_fast(
    source: str,
    language: str,
    *,
    force_python: bool = False,
) -> str:
    """Replaces comments and string literals with spaces while preserving line sync."""
    if not isinstance(source, str):
        raise TypeError("source must be a str.")
    if not isinstance(language, str):
        raise TypeError("language must be a str.")

    if not force_python:
        native_mod = _load_native_module()
        if native_mod is not None and hasattr(native_mod, "strip_comments_and_strings_fast"):
            return str(native_mod.strip_comments_and_strings_fast(source, language))
    return _strip_comments_and_strings_python(source, language)


def sha256_file_digest_fast(
    path: Union[Path, str],
    *,
    force_python: bool = False,
) -> str:
    """Computes the lowercase SHA-256 hex digest of a file using native PyO3 or stdlib fallback."""
    target = Path(path)
    if not target.is_file():
        raise FileNotFoundError(f"File not found: {target}")

    if not force_python:
        native_mod = _load_native_module()
        if native_mod is not None and hasattr(native_mod, "sha256_file_digest_fast"):
            return str(native_mod.sha256_file_digest_fast(str(target)))

    hasher = hashlib.sha256()
    with target.open("rb") as fh:
        while True:
            chunk = fh.read(_SHA256_CHUNK_SIZE)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Synapse Hub Native Accelerator Seam Probe")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable capability JSON")
    parser.add_argument("--force-python", action="store_true", help="Force pure-Python stdlib backend")
    args = parser.parse_args(argv)
    caps = get_accelerator_capabilities(force_python=args.force_python)
    if args.json:
        print(json.dumps(caps.to_dict(), indent=2))
    else:
        print(
            f"NativeAccel backend={caps.backend} native_available={caps.native_available} "
            f"platform={caps.platform_tag}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
