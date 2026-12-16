#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/helpers/cli_harness.py
----------------------------
Fast, hermetic in-process CLI test harness mirroring subprocess.run semantics.
Eliminates repeated Python interpreter startup overhead for pure-Python CLI
tests while preserving stdout/stderr capture, stdin injection, cwd/env
isolation, exit codes, and direct coverage.py line attribution.
"""

from __future__ import annotations

import importlib
import inspect
import io
import logging
import os
import re
import runpy
import subprocess
import sys
import traceback
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
TOOLS_ROOT = REPO_ROOT / "tools"

_STANDARD_MAIN_RE = re.compile(
    r"""if\s+__name__\s*==\s*['"]__main__['"]\s*:\s*\n\s+(?:sys\.exit\(\s*main\(\)\s*(?:or\s+0\s*)?\)|raise\s+SystemExit\(\s*main\(\)\s*\)|main\(\))\s*$""",
    re.MULTILINE,
)

# Cache whether a tools/*.py script can safely execute via importlib + main()
_DIRECT_MAIN_CACHE: Dict[Path, Optional[str]] = {}


class _CaptureBuffer:
    """Minimal binary buffer companion for _CaptureTextIO."""

    def __init__(self, parent: "_CaptureTextIO") -> None:
        self._parent = parent

    def write(self, data: Union[bytes, bytearray, memoryview]) -> int:
        raw = bytes(data)
        self._parent.write(raw.decode(self._parent.encoding, errors="replace"))
        return len(raw)

    def flush(self) -> None:
        self._parent.flush()

    def read(self, size: int = -1) -> bytes:
        text = self._parent.read(size)
        return text.encode(self._parent.encoding, errors="replace")


class _CaptureTextIO(io.StringIO):
    """StringIO stream supporting TextIOWrapper-compatible attributes used by CLI tools."""

    def __init__(self, initial_value: str = "", encoding: str = "utf-8") -> None:
        super().__init__(initial_value)
        self._encoding = encoding
        self.buffer = _CaptureBuffer(self)

    @property
    def encoding(self) -> str:
        return self._encoding

    def reconfigure(self, *args: Any, **kwargs: Any) -> None:
        if "encoding" in kwargs and kwargs["encoding"]:
            self._encoding = str(kwargs["encoding"])

    def isatty(self) -> bool:
        return False


def _resolve_script_path(raw_script: str, cwd: Optional[Union[str, os.PathLike[str]]]) -> Path:
    candidate = Path(raw_script)
    if candidate.is_absolute():
        return candidate.resolve()
    if cwd is not None:
        cwd_candidate = Path(cwd) / candidate
        if cwd_candidate.exists():
            return cwd_candidate.resolve()
    repo_candidate = REPO_ROOT / candidate
    if repo_candidate.exists():
        return repo_candidate.resolve()
    return candidate.resolve()


def _resolve_direct_main_module(script_path: Path) -> Optional[str]:
    """Return dotted tools.* module name if script uses a standard main() entrypoint."""
    cached = _DIRECT_MAIN_CACHE.get(script_path)
    if script_path in _DIRECT_MAIN_CACHE:
        return cached
    result: Optional[str] = None
    try:
        rel = script_path.resolve().relative_to(REPO_ROOT)
    except ValueError:
        _DIRECT_MAIN_CACHE[script_path] = None
        return None
    if rel.parts and rel.parts[0] == "tools" and rel.suffix == ".py" and rel.name != "__init__.py":
        try:
            source = script_path.read_text(encoding="utf-8", errors="replace").rstrip()
        except OSError:
            source = ""
        if _STANDARD_MAIN_RE.search(source):
            dotted = ".".join(rel.with_suffix("").parts)
            result = dotted
    _DIRECT_MAIN_CACHE[script_path] = result
    return result


def _normalize_exit_code(value: Any, err_stream: io.StringIO) -> int:
    if value is None:
        return 0
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    err_stream.write(f"{value}\n")
    return 1


def _can_call_main_zero_args(fn: Any) -> bool:
    if not callable(fn):
        return False
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    for param in sig.parameters.values():
        if param.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD):
            if param.default is inspect.Parameter.empty:
                return False
    return True


def _rebind_logging_streams(
    old_out: Any,
    old_err: Any,
    new_out: Any,
    new_err: Any,
) -> List[Tuple[logging.StreamHandler[Any], Any]]:
    """Temporarily point logging StreamHandlers bound to old stdout/stderr to capture streams."""
    rebound: List[Tuple[logging.StreamHandler[Any], Any]] = []
    loggers: List[logging.Logger] = [logging.getLogger()]
    for obj in list(logging.Logger.manager.loggerDict.values()):
        if isinstance(obj, logging.Logger):
            loggers.append(obj)
    seen_handlers: set[int] = set()
    for logger in loggers:
        for handler in list(logger.handlers):
            hid = id(handler)
            if hid in seen_handlers or not isinstance(handler, logging.StreamHandler):
                continue
            seen_handlers.add(hid)
            if handler.stream is old_err:
                rebound.append((handler, old_err))
                handler.stream = new_err
            elif handler.stream is old_out:
                rebound.append((handler, old_out))
                handler.stream = new_out
    return rebound


def run_cli_inprocess(
    cmd: Sequence[Union[str, os.PathLike[str]]],
    *,
    cwd: Optional[Union[str, os.PathLike[str]]] = None,
    env: Optional[Mapping[str, str]] = None,
    input: Optional[Union[str, bytes]] = None,
    capture_output: bool = True,
    text: Optional[bool] = None,
    encoding: Optional[str] = None,
    errors: Optional[str] = None,
    check: bool = False,
    timeout: Optional[float] = None,
    stdout: Any = None,
    stderr: Any = None,
    universal_newlines: Optional[bool] = None,
    force_runpy: bool = False,
) -> subprocess.CompletedProcess[Any]:
    """
    Execute a Python CLI command in-process with subprocess.run-compatible return value.

    Supports commands of the form:
      - [sys.executable, "tools/path/to/tool.py", *args]
      - [sys.executable, "-m", "tools.path.to.tool", *args]
      - ["tools/path/to/tool.py", *args]
    """
    del timeout  # In-process execution is deterministic and bounded by pytest
    cmd_list = [os.fspath(item) for item in cmd]
    if not cmd_list:
        raise ValueError("cmd must be a non-empty sequence")

    use_text = bool(text or encoding or errors or universal_newlines)
    stream_encoding = encoding or "utf-8"

    # Strip leading Python interpreter executable and benign interpreter flags (-I, -u, -B, -E)
    idx = 0
    first_name = Path(cmd_list[0]).name.lower()
    if cmd_list[0] == sys.executable or first_name.startswith("python"):
        idx = 1
        while idx < len(cmd_list) and cmd_list[idx] in ("-I", "-u", "-B", "-E", "-s"):
            idx += 1

    if idx >= len(cmd_list):
        raise ValueError(f"Missing script, -m, or -c target in cmd: {cmd_list!r}")

    module_mode = False
    code_mode = False
    target_module: Optional[str] = None
    inline_code: Optional[str] = None
    script_path: Optional[Path] = None

    if cmd_list[idx] == "-m":
        if idx + 1 >= len(cmd_list):
            raise ValueError(f"Missing module name after -m in cmd: {cmd_list!r}")
        module_mode = True
        target_module = cmd_list[idx + 1]
        cli_args = cmd_list[idx + 2 :]
        argv0 = target_module
    elif cmd_list[idx] == "-c":
        if idx + 1 >= len(cmd_list):
            raise ValueError(f"Missing code string after -c in cmd: {cmd_list!r}")
        code_mode = True
        inline_code = cmd_list[idx + 1]
        cli_args = cmd_list[idx + 2 :]
        argv0 = "-c"
    else:
        script_path = _resolve_script_path(cmd_list[idx], cwd)
        cli_args = cmd_list[idx + 1 :]
        argv0 = str(script_path)

    if isinstance(input, bytes):
        stdin_text = input.decode(stream_encoding, errors=errors or "replace")
    elif input is not None:
        stdin_text = str(input)
    else:
        stdin_text = ""

    cap_out = _CaptureTextIO("", encoding=stream_encoding)
    cap_err = _CaptureTextIO("", encoding=stream_encoding)
    cap_in = _CaptureTextIO(stdin_text, encoding=stream_encoding)

    orig_argv = sys.argv[:]
    orig_stdout = sys.stdout
    orig_stderr = sys.stderr
    orig_stdin = sys.stdin
    orig_cwd = os.getcwd()
    orig_env: Optional[Dict[str, str]] = None
    rebound_handlers: List[Tuple[logging.StreamHandler[Any], Any]] = []

    rc = 0
    try:
        if env is not None:
            orig_env = dict(os.environ)
            os.environ.clear()
            os.environ.update(env)
        if cwd is not None:
            os.chdir(os.fspath(cwd))

        sys.argv = [argv0, *cli_args]
        should_capture_out = capture_output or stdout == subprocess.PIPE
        should_capture_err = capture_output or stderr == subprocess.PIPE
        target_out = cap_out if should_capture_out else orig_stdout
        target_err = cap_err if should_capture_err else (cap_out if stderr == subprocess.STDOUT else orig_stderr)

        sys.stdout = target_out  # type: ignore[assignment]
        sys.stderr = target_err  # type: ignore[assignment]
        # Always isolate sys.stdin (empty EOF when input is None) so xdist worker pipes never block
        sys.stdin = cap_in  # type: ignore[assignment]
        rebound_handlers = _rebind_logging_streams(orig_stdout, orig_stderr, target_out, target_err)

        try:
            if code_mode and inline_code is not None:
                exec_globals: Dict[str, Any] = {"__name__": "__main__", "__file__": "<string>"}
                exec(compile(inline_code, "<cli_harness>", "exec"), exec_globals)
            elif module_mode and target_module is not None:
                if not force_runpy and env is None:
                    mod = importlib.import_module(target_module)
                    main_fn = getattr(mod, "main", None)
                    if _can_call_main_zero_args(main_fn):
                        rc = _normalize_exit_code(main_fn(), cap_err)
                    else:
                        runpy.run_module(target_module, run_name="__main__", alter_sys=True)
                else:
                    runpy.run_module(target_module, run_name="__main__", alter_sys=True)
            elif script_path is not None:
                if not script_path.exists():
                    cap_err.write(f"No such file or directory: {script_path}\n")
                    rc = 2
                else:
                    direct_mod = None if (force_runpy or env is not None) else _resolve_direct_main_module(script_path)
                    if direct_mod is not None:
                        mod = importlib.import_module(direct_mod)
                        main_fn = getattr(mod, "main", None)
                        if _can_call_main_zero_args(main_fn):
                            rc = _normalize_exit_code(main_fn(), cap_err)
                        else:
                            runpy.run_path(str(script_path), run_name="__main__")
                    else:
                        runpy.run_path(str(script_path), run_name="__main__")
        except SystemExit as exc:
            rc = _normalize_exit_code(exc.code, cap_err)
        except Exception:
            traceback.print_exc(file=target_err)
            rc = 1
    finally:
        for handler, orig_stream in rebound_handlers:
            handler.stream = orig_stream
        sys.argv = orig_argv
        sys.stdout = orig_stdout
        sys.stderr = orig_stderr
        sys.stdin = orig_stdin
        os.chdir(orig_cwd)
        if orig_env is not None:
            os.environ.clear()
            os.environ.update(orig_env)

    out_str = cap_out.getvalue()
    err_str = cap_err.getvalue()
    out_val: Any = out_str if use_text else out_str.encode(stream_encoding, errors=errors or "replace")
    err_val: Any = err_str if use_text else err_str.encode(stream_encoding, errors=errors or "replace")

    if not capture_output and stdout is None:
        out_val = None
    if not capture_output and stderr is None:
        err_val = None

    completed: subprocess.CompletedProcess[Any] = subprocess.CompletedProcess(
        args=cmd_list,
        returncode=rc,
        stdout=out_val,
        stderr=err_val,
    )
    if check and rc != 0:
        raise subprocess.CalledProcessError(rc, cmd_list, output=out_val, stderr=err_val)
    return completed
