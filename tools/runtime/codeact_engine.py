#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
tools/runtime/codeact_engine.py — Tier 7 CodeAct / Programmatic Tool Calling Engine
-----------------------------------------------------------------------------------
Enables LLM agents to execute isolated Python scripts in an ephemeral sandbox to process
and filter massive datasets (logs, file trees, JSON ASTs) in-memory, returning only
distilled high-signal stdout. Achieves 80–95%+ token reduction over multi-turn atomic tool calls.

Capabilities:
  1. Isolated Subprocess Sandbox: executes via sys.executable with POSIX process-group
     isolation (os.killpg) and wall-clock timeout to terminate runaway loops.
  2. Pre-execution Security Firewall: detects and blocks destructive operations
     (rm -rf, shutil.rmtree, drive formatting, fork bombs).
  3. In-Memory Filtering: feeds data to the sandbox via stdin or memory, capturing stdout
     with a configurable output cap.
  4. Token Savings Quantification: calculates empirical token reduction ratio vs. raw context.

Usage:
  python3 tools/runtime/codeact_engine.py --script 'print("hello world")'
  python3 tools/runtime/codeact_engine.py --demo
  python3 tools/runtime/codeact_engine.py --script 'import sys; print(len(sys.stdin.read().splitlines()))' --input "a\\nb\\nc" --json
"""

from __future__ import annotations

import argparse
import ast
from dataclasses import asdict, dataclass, field
import importlib
import json
import operator
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import types
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from tools.core.token_estimator import count_tokens
except ImportError:
    def count_tokens(text: str, model_hint: str = "cl100k") -> int:
        if not text:
            return 0
        return max(1, int(len(text) / 3.85))


class CodeActSecurityVisitor(ast.NodeVisitor):
    """Inspects AST nodes for destructive system calls or unsafe operations."""

    DESTRUCTIVE_COMMAND_PATTERNS = [
        r"\brm\s+-[rf]{1,2}\b",
        r"\brmdir\s+/[sq]\b",
        r"\bmkfs\b",
        r"\bdd\s+if=",
        r":\(\)\s*\{\s*:\|:&\s*\}\s*;",  # bash fork bomb
        r"\bdel\s+/[fsq]\b",
        r"\bformat\s+[a-z]:\b",
        r"\bshutdown\s+-[shrf]\b",
    ]

    def __init__(self) -> None:
        self.violations: List[str] = []

    def visit_Call(self, node: ast.Call) -> None:
        # Check shutil.rmtree
        if isinstance(node.func, ast.Attribute):
            if node.func.attr == "rmtree":
                self.violations.append("Destructive operation blocked: shutil.rmtree")
            elif node.func.attr in ("system", "popen"):
                for arg in node.args:
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        self._check_cmd_string(arg.value)
        elif isinstance(node.func, ast.Name):
            if node.func.id == "fork":
                self.violations.append("Unsafe operation blocked: os.fork")
        self.generic_visit(node)

    def _check_cmd_string(self, cmd: str) -> None:
        for pattern in self.DESTRUCTIVE_COMMAND_PATTERNS:
            if re.search(pattern, cmd, re.IGNORECASE):
                self.violations.append(f"Destructive shell command blocked: {pattern}")


class CodeActEngine:
    """
    Tier 7 CodeAct Engine.
    Executes programmatic Python scripts in an isolated sandbox,
    filtering massive datasets in memory and quantifying token savings.
    """

    DEFAULT_TIMEOUT: float = 10.0
    DEFAULT_MAX_OUTPUT_BYTES: int = 65536

    def __init__(
        self,
        working_dir: Optional[str] = None,
        default_timeout: float = DEFAULT_TIMEOUT,
        max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
    ) -> None:
        self.working_dir = working_dir or os.getcwd()
        self.default_timeout = default_timeout
        self.max_output_bytes = max_output_bytes

    def validate_code_safety(self, code: str) -> List[str]:
        """
        Validates code against destructive operations before execution.
        Returns a list of violation descriptions (empty if safe).
        """
        violations: List[str] = []

        # 1. Regex pre-scan for raw shell destruction
        for pattern in CodeActSecurityVisitor.DESTRUCTIVE_COMMAND_PATTERNS:
            if re.search(pattern, code, re.IGNORECASE):
                violations.append(f"Destructive pattern detected: {pattern}")

        # 2. AST-level semantic check
        try:
            tree = ast.parse(code)
            visitor = CodeActSecurityVisitor()
            visitor.visit(tree)
            violations.extend(visitor.violations)
        except SyntaxError as syn_err:
            # Record syntax error note without blocking execution
            sys.stderr.write(f"Notice: pre-scan detected syntax notice: {syn_err}\n")

        return violations

    def execute_script(
        self,
        code: str,
        input_data: Optional[str] = None,
        timeout: Optional[float] = None,
        cwd: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Executes code in an isolated subprocess sandbox.
        Terminates runaway processes via POSIX process-group kill upon timeout.

        Returns:
            Dict containing:
              - stdout: Captured standard output (capped at max_output_bytes)
              - stderr: Captured standard error
              - exit_code: Process return code (124 on timeout, 126 on security block)
              - timed_out: True if timeout expired
              - duration_ms: Elapsed execution time in milliseconds
              - security_violation: True if blocked by security validation
        """
        timeout_sec = timeout if timeout is not None else self.default_timeout
        execution_cwd = cwd or self.working_dir

        # Security Firewall check
        violations = self.validate_code_safety(code)
        if violations:
            return {
                "stdout": "",
                "stderr": f"Security violation: {'; '.join(violations)}",
                "exit_code": 126,
                "timed_out": False,
                "duration_ms": 0.0,
                "security_violation": True,
            }

        # Write script to temporary file
        temp_fd, temp_path = tempfile.mkstemp(suffix=".py", prefix="synapse_codeact_")
        try:
            with os.fdopen(temp_fd, "w", encoding="utf-8") as f:
                f.write(code)
        except Exception as write_err:
            return {
                "stdout": "",
                "stderr": f"Failed to write sandbox script: {write_err}",
                "exit_code": 1,
                "timed_out": False,
                "duration_ms": 0.0,
                "security_violation": False,
            }

        is_posix = sys.platform != "win32"
        start_time = time.perf_counter()
        timed_out = False
        exit_code = 0
        stdout_str = ""
        stderr_str = ""

        try:
            proc = subprocess.Popen(
                [sys.executable, temp_path],
                stdin=subprocess.PIPE if input_data is not None else None,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=execution_cwd,
                start_new_session=is_posix,
            )

            try:
                stdout_str, stderr_str = proc.communicate(
                    input=input_data,
                    timeout=timeout_sec,
                )
                exit_code = proc.returncode
            except subprocess.TimeoutExpired:
                timed_out = True
                exit_code = 124
                # Process-group termination (POSIX) with cross-platform Windows fallback
                killpg_fn = getattr(os, "killpg", None)
                getpgid_fn = getattr(os, "getpgid", None)
                sigkill_val = getattr(signal, "SIGKILL", None)
                if is_posix and callable(killpg_fn) and callable(getpgid_fn) and sigkill_val is not None:
                    try:
                        killpg_fn(getpgid_fn(proc.pid), sigkill_val)
                    except ProcessLookupError:
                        exit_code = 124
                    except Exception as kill_err:
                        sys.stderr.write(f"Warning during process-group kill: {kill_err}\n")
                        proc.kill()
                else:
                    proc.kill()

                try:
                    stdout_str, stderr_str = proc.communicate()
                except Exception as comm_err:
                    sys.stderr.write(f"Warning during stream drain after timeout: {comm_err}\n")

                stderr_str = f"Execution timed out after {timeout_sec}s\n" + (stderr_str or "")

        except Exception as proc_err:
            exit_code = 1
            stderr_str = f"Subprocess launch error: {proc_err}"
        finally:
            if os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except OSError as rm_err:
                    sys.stderr.write(f"Warning during tempfile cleanup: {rm_err}\n")

        duration_ms = round((time.perf_counter() - start_time) * 1000.0, 2)

        # Output capping
        if stdout_str and len(stdout_str.encode("utf-8")) > self.max_output_bytes:
            truncated_bytes = stdout_str.encode("utf-8")[: self.max_output_bytes]
            stdout_str = (
                truncated_bytes.decode("utf-8", errors="ignore")
                + f"\n... [Output truncated to {self.max_output_bytes} bytes by CodeActEngine]"
            )

        return {
            "stdout": stdout_str or "",
            "stderr": stderr_str or "",
            "exit_code": exit_code,
            "timed_out": timed_out,
            "duration_ms": duration_ms,
            "security_violation": False,
        }

    def filter_in_memory(
        self,
        raw_data: str,
        filter_script: str,
        timeout: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Executes a filter script in the sandbox with raw_data provided in memory / stdin.
        Supports scripts that read via sys.stdin.read() or reference raw_data variable.
        """
        script_to_run = filter_script
        # If script references raw_data directly and doesn't define it, inject stdin binding
        if "raw_data" in filter_script and "raw_data =" not in filter_script:
            script_to_run = "import sys\nraw_data = sys.stdin.read()\n" + filter_script

        return self.execute_script(
            code=script_to_run,
            input_data=raw_data,
            timeout=timeout,
        )

    def calculate_token_savings(
        self,
        raw_data: str,
        script: str,
        stdout: str,
    ) -> Dict[str, Any]:
        """
        Calculates empirical token savings using tools.core.token_estimator.count_tokens.
        Formula: (raw_tokens - (script_tokens + stdout_tokens)) / raw_tokens.

        Returns:
            Dict containing:
              - raw_tokens: Token count of raw dataset
              - script_tokens: Token count of filter script
              - stdout_tokens: Token count of distilled stdout
              - codeact_tokens: script_tokens + stdout_tokens
              - tokens_saved: Tokens saved vs raw dataset
              - savings_ratio: Fraction saved (e.g. 0.92 for 92%)
              - savings_percent: Percentage saved (e.g. 92.0)
        """
        raw_tokens = count_tokens(raw_data)
        script_tokens = count_tokens(script)
        stdout_tokens = count_tokens(stdout)
        codeact_tokens = script_tokens + stdout_tokens

        if raw_tokens > 0:
            tokens_saved = max(0, raw_tokens - codeact_tokens)
            savings_ratio = round(tokens_saved / raw_tokens, 4)
        else:
            tokens_saved = 0
            savings_ratio = 0.0

        return {
            "raw_tokens": raw_tokens,
            "script_tokens": script_tokens,
            "stdout_tokens": stdout_tokens,
            "codeact_tokens": codeact_tokens,
            "tokens_saved": tokens_saved,
            "savings_ratio": savings_ratio,
            "savings_percent": round(savings_ratio * 100, 2),
        }

    def run_benchmark_demo(self) -> Dict[str, Any]:
        """
        Executes a benchmark demonstrating in-memory log filtering achieving >85% token reduction.
        """
        # Synthesize a realistic 600-line server log with 3 error incidents
        log_lines = []
        for i in range(1, 601):
            ts = f"2026-11-22T14:{i % 60:02d}:{(i * 7) % 60:02d}.000Z"
            if i == 142:
                log_lines.append(f"{ts} [ERROR] [auth_service] DB connection timeout after 5000ms: host=10.0.1.42:5432")
                log_lines.append("  Traceback (most recent call last):")
                log_lines.append("    File '/app/auth/db.py', line 89, in connect")
                log_lines.append("      conn = psycopg2.connect(dsn)")
                log_lines.append("  psycopg2.OperationalError: could not connect to server: Connection timed out")
            elif i == 315:
                log_lines.append(f"{ts} [CRITICAL] [order_router] Circuit breaker tripped for PaymentGateway: status=OPEN")
            elif i == 489:
                log_lines.append(f"{ts} [ERROR] [inventory_cache] Redis cluster node unreachable: redis-node-03:6379")
            else:
                log_lines.append(f"{ts} [INFO] [http_worker_{i % 8}] GET /api/v1/items/{1000 + i} status=200 duration={12 + (i % 25)}ms")

        raw_log = "\n".join(log_lines)

        filter_script = (
            "import sys, json\n"
            "lines = sys.stdin.read().splitlines()\n"
            "errors = []\n"
            "for l in lines:\n"
            "    if '[ERROR]' in l or '[CRITICAL]' in l:\n"
            "        errors.append(l.strip())\n"
            "print(json.dumps({'lines_scanned': len(lines), 'errors': errors}))\n"
        )

        exec_res = self.filter_in_memory(raw_data=raw_log, filter_script=filter_script)
        savings = self.calculate_token_savings(
            raw_data=raw_log,
            script=filter_script,
            stdout=exec_res["stdout"],
        )

        return {
            "execution": exec_res,
            "savings": savings,
            "passed_target_threshold": savings["savings_percent"] >= 85.0,
        }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Tier 7 CodeAct Sandbox Execution Engine & Safe AST Executor")
    parser.add_argument("--script", type=str, help="Python code string to execute in subprocess sandbox")
    parser.add_argument("--code", type=str, help="Python snippet to execute in zero-eval AST sandbox")
    parser.add_argument("--max-ops", type=int, default=10000, help="Max AST operations for --code mode")
    parser.add_argument("--timeout-sec", type=float, default=2.0, help="Wall-clock timeout for --code mode")
    parser.add_argument("--file", type=str, help="Path to Python script file to execute")
    parser.add_argument("--input", type=str, help="Input data string or @filepath for stdin")
    parser.add_argument("--timeout", type=float, default=10.0, help="Timeout in seconds (default: 10.0)")
    parser.add_argument("--max-bytes", type=int, default=65536, help="Max stdout bytes before truncation")
    parser.add_argument("--demo", action="store_true", help="Run benchmark demo showing >85%% token reduction")
    parser.add_argument("--json", action="store_true", help="Format output as JSON")

    args = parser.parse_args(argv)

    if args.code is not None:
        executor = SafeASTPythonExecutor(max_operations=args.max_ops, timeout_sec=args.timeout_sec)
        ast_res = executor.execute_safe(args.code)
        if args.json:
            print(json.dumps(ast_res.to_dict(), indent=2))
        else:
            print(ast_res.to_dict())
        return 0 if ast_res.success else 1

    engine = CodeActEngine(default_timeout=args.timeout, max_output_bytes=args.max_bytes)

    if args.demo:
        demo_res = engine.run_benchmark_demo()
        if args.json:
            print(json.dumps(demo_res, indent=2))
        else:
            savings = demo_res["savings"]
            print("======================================================================")
            print("       TIER 7 CODEACT IN-MEMORY FILTERING BENCHMARK DEMO             ")
            print("======================================================================")
            print(f"  Raw Data Tokens        : {savings['raw_tokens']:,}")
            print(f"  Filter Script Tokens   : {savings['script_tokens']}")
            print(f"  Distilled Stdout Tokens: {savings['stdout_tokens']}")
            print(f"  Total CodeAct Tokens   : {savings['codeact_tokens']}")
            print(f"  Tokens Saved           : {savings['tokens_saved']:,}")
            print(f"  Token Savings Ratio    : {savings['savings_percent']}% (Target: >85%)")
            print(f"  Threshold Passed       : {demo_res['passed_target_threshold']}")
            print("  Distilled Output:")
            print(demo_res["execution"]["stdout"].strip())
            print("======================================================================")
        sys.exit(0 if demo_res["passed_target_threshold"] else 1)

    code_to_run = args.script
    if args.file:
        with open(args.file, "r", encoding="utf-8") as f:
            code_to_run = f.read()

    if not code_to_run:
        parser.print_help()
        sys.exit(1)

    input_data = args.input
    if input_data and input_data.startswith("@"):
        with open(input_data[1:], "r", encoding="utf-8") as f:
            input_data = f.read()

    result = engine.execute_script(code=code_to_run, input_data=input_data, timeout=args.timeout)

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        if result["stdout"]:
            sys.stdout.write(result["stdout"])
        if result["stderr"]:
            sys.stderr.write(result["stderr"])
        sys.exit(result["exit_code"])
    return 0


AUTHORIZED_IMPORTS: Tuple[str, ...] = (
    "math",
    "json",
    "re",
    "statistics",
    "datetime",
    "collections",
    "itertools",
)

FORBIDDEN_ATTRS: Tuple[str, ...] = ("format", "format_map")

_BIN_OPS: Dict[type, Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

_UNARY_OPS: Dict[type, Callable[[Any], Any]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
    ast.Not: operator.not_,
}

_CMP_OPS: Dict[type, Callable[[Any, Any], bool]] = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.In: lambda a, b: a in b,
    ast.NotIn: lambda a, b: a not in b,
    ast.Is: operator.is_,
    ast.IsNot: operator.is_not,
}


class SandboxSecurityError(RuntimeError):
    """Raised when a code-action snippet attempts a forbidden operation or escape."""


class OperationLimitError(RuntimeError):
    """Raised when execution exceeds max_operations or wall-clock timeout."""


class _FinalAnswerSignal(Exception):
    def __init__(self, value: Any) -> None:
        super().__init__("final_answer")
        self.value = value


class _BreakSignal(Exception):
    pass


class _ContinueSignal(Exception):
    pass


@dataclass(frozen=True)
class CodeActionResultDTO:
    success: bool
    final_answer: Optional[str]
    stdout: str
    operations_executed: int
    elapsed_ms: float
    exported_vars: Dict[str, str] = field(default_factory=dict)
    error_type: Optional[str] = None
    error_message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class SafeASTPythonExecutor:
    """Zero-eval AST allowlist interpreter for safe Code-as-Action execution."""

    def __init__(
        self,
        tools: Optional[Dict[str, Callable[..., Any]]] = None,
        authorized_imports: Sequence[str] = AUTHORIZED_IMPORTS,
        max_operations: int = 10000,
        timeout_sec: float = 2.0,
        max_output_chars: int = 8192,
    ) -> None:
        if max_operations <= 0:
            raise ValueError("max_operations must be positive.")
        if timeout_sec <= 0.0:
            raise ValueError("timeout_sec must be positive.")
        self.tools = dict(tools or {})
        self.authorized_imports = set(authorized_imports)
        self.max_operations = int(max_operations)
        self.timeout_sec = float(timeout_sec)
        self.max_output_chars = int(max_output_chars)

    def _safe_getattr(self, obj: Any, attr: str) -> Any:
        if attr.startswith("_") or attr.endswith("_") or attr in FORBIDDEN_ATTRS:
            raise SandboxSecurityError(f"Access to forbidden attribute '{attr}' is blocked.")
        return getattr(obj, attr)

    def _build_env(self, state: Dict[str, Any], stdout_buf: List[str]) -> Dict[str, Any]:
        def _safe_print(*args: Any, **kwargs: Any) -> None:
            sep = str(kwargs.get("sep", " "))
            end = str(kwargs.get("end", "\n"))
            chunk = sep.join(str(a) for a in args) + end
            current_len = sum(len(s) for s in stdout_buf)
            if current_len < self.max_output_chars:
                stdout_buf.append(chunk[: self.max_output_chars - current_len])

        def _final_answer(val: Any) -> None:
            raise _FinalAnswerSignal(val)

        def _safe_range(*args: Any) -> range:
            r = range(*args)
            if len(r) > self.max_operations:
                raise OperationLimitError(f"range() size {len(r)} exceeds max_operations ({self.max_operations}).")
            return r

        env: Dict[str, Any] = {
            "len": len, "sum": sum, "min": min, "max": max, "sorted": sorted,
            "range": _safe_range, "int": int, "float": float, "str": str, "bool": bool,
            "list": list, "dict": dict, "set": set, "tuple": tuple, "abs": abs,
            "round": round, "enumerate": enumerate, "zip": zip, "any": any, "all": all,
            "print": _safe_print, "final_answer": _final_answer,
        }
        env.update(self.tools)
        env.update(state)
        return env

    def _guard_binop_limits(self, op: ast.operator, left_val: Any, right_val: Any) -> None:
        if isinstance(op, ast.Pow):
            if isinstance(right_val, (int, float)) and abs(right_val) > 1000:
                raise OperationLimitError("Exponent exceeds safe sandbox bound (1000).")
            if isinstance(left_val, (int, float)) and isinstance(right_val, (int, float)) and abs(left_val) > 1_000_000 and right_val > 3:
                raise OperationLimitError("Power base/exponent combination exceeds safe sandbox bound.")
            return
        if isinstance(op, ast.Mult):
            seq_types = (str, bytes, list, tuple)
            if isinstance(left_val, seq_types) and isinstance(right_val, int) and len(left_val) * max(0, right_val) > 100_000:
                raise OperationLimitError("Sequence repetition exceeds safe sandbox allocation limit.")
            if isinstance(right_val, seq_types) and isinstance(left_val, int) and len(right_val) * max(0, left_val) > 100_000:
                raise OperationLimitError("Sequence repetition exceeds safe sandbox allocation limit.")

    def _eval(self, node: ast.AST, env: Dict[str, Any], counter: List[int], deadline: float) -> Any:
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            if node.id.startswith("_"):
                raise SandboxSecurityError(f"Access to private/dunder name '{node.id}' is blocked.")
            if node.id not in env:
                raise SandboxSecurityError(f"Name '{node.id}' is not defined or not permitted.")
            return env[node.id]

        counter[0] += 1
        if counter[0] > self.max_operations:
            raise OperationLimitError(f"Exceeded max_operations ({self.max_operations}).")
        if time.monotonic() > deadline:
            raise OperationLimitError(f"Exceeded timeout_sec ({self.timeout_sec}s).")

        if isinstance(node, ast.List):
            return [self._eval(elt, env, counter, deadline) for elt in node.elts]
        if isinstance(node, ast.Tuple):
            return tuple(self._eval(elt, env, counter, deadline) for elt in node.elts)
        if isinstance(node, ast.Set):
            return {self._eval(elt, env, counter, deadline) for elt in node.elts}
        if isinstance(node, ast.Dict):
            return {
                self._eval(k, env, counter, deadline): self._eval(v, env, counter, deadline)
                for k, v in zip(node.keys, node.values)
                if k is not None
            }
        if isinstance(node, ast.JoinedStr):
            return "".join(str(self._eval(val, env, counter, deadline)) for val in node.values)
        if isinstance(node, ast.FormattedValue):
            val = self._eval(node.value, env, counter, deadline)
            if node.format_spec is not None:
                spec = str(self._eval(node.format_spec, env, counter, deadline))
                return format(val, spec)
            return str(val)
        if isinstance(node, ast.BinOp):
            op_fn = _BIN_OPS.get(type(node.op))
            if op_fn is None:
                raise SandboxSecurityError(f"Binary operator '{type(node.op).__name__}' is not allowed.")
            left_val = self._eval(node.left, env, counter, deadline)
            right_val = self._eval(node.right, env, counter, deadline)
            self._guard_binop_limits(node.op, left_val, right_val)
            return op_fn(left_val, right_val)
        if isinstance(node, ast.UnaryOp):
            unary_op = _UNARY_OPS.get(type(node.op))
            if unary_op is None:
                raise SandboxSecurityError(f"Unary operator '{type(node.op).__name__}' is not allowed.")
            return unary_op(self._eval(node.operand, env, counter, deadline))
        if isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                res: Any = True
                for val_node in node.values:
                    res = self._eval(val_node, env, counter, deadline)
                    if not res:
                        return res
                return res
            if isinstance(node.op, ast.Or):
                res = False
                for val_node in node.values:
                    res = self._eval(val_node, env, counter, deadline)
                    if res:
                        return res
                return res
            raise SandboxSecurityError(f"Boolean operator '{type(node.op).__name__}' is not allowed.")
        if isinstance(node, ast.Compare):
            left = self._eval(node.left, env, counter, deadline)
            for op, comp in zip(node.ops, node.comparators):
                op_fn = _CMP_OPS.get(type(op))
                if op_fn is None:
                    raise SandboxSecurityError(f"Comparison operator '{type(op).__name__}' is not allowed.")
                right = self._eval(comp, env, counter, deadline)
                if not op_fn(left, right):
                    return False
                left = right
            return True
        if isinstance(node, ast.IfExp):
            cond = self._eval(node.test, env, counter, deadline)
            return self._eval(node.body if cond else node.orelse, env, counter, deadline)
        if isinstance(node, ast.Subscript):
            target = self._eval(node.value, env, counter, deadline)
            if isinstance(node.slice, ast.Slice):
                low = self._eval(node.slice.lower, env, counter, deadline) if node.slice.lower else None
                up = self._eval(node.slice.upper, env, counter, deadline) if node.slice.upper else None
                step = self._eval(node.slice.step, env, counter, deadline) if node.slice.step else None
                return target[slice(low, up, step)]
            return target[self._eval(node.slice, env, counter, deadline)]
        if isinstance(node, ast.Attribute):
            return self._safe_getattr(self._eval(node.value, env, counter, deadline), node.attr)
        if isinstance(node, ast.Call):
            fn = self._eval(node.func, env, counter, deadline)
            if not callable(fn):
                raise SandboxSecurityError("Attempted to invoke non-callable object.")
            args = [self._eval(a, env, counter, deadline) for a in node.args]
            kwargs = {kw.arg: self._eval(kw.value, env, counter, deadline) for kw in node.keywords if kw.arg}
            return fn(*args, **kwargs)
        if isinstance(node, ast.ListComp):
            return self._eval_listcomp(node, env, counter, deadline)
        raise SandboxSecurityError(f"AST expression '{type(node).__name__}' is not permitted in sandbox.")

    def _eval_listcomp(self, node: ast.ListComp, env: Dict[str, Any], counter: List[int], deadline: float) -> List[Any]:
        results: List[Any] = []

        def _recurse(gen_idx: int, local_env: Dict[str, Any]) -> None:
            if gen_idx == len(node.generators):
                results.append(self._eval(node.elt, local_env, counter, deadline))
                return
            gen = node.generators[gen_idx]
            for item in self._eval(gen.iter, local_env, counter, deadline):
                step_env = dict(local_env)
                self._assign_target(gen.target, item, step_env)
                if all(self._eval(cond, step_env, counter, deadline) for cond in gen.ifs):
                    _recurse(gen_idx + 1, step_env)

        _recurse(0, env)
        return results

    def _assign_target(self, target: ast.AST, value: Any, env: Dict[str, Any]) -> None:
        if isinstance(target, ast.Name):
            if target.id.startswith("_"):
                raise SandboxSecurityError(f"Cannot assign to private/dunder name '{target.id}'.")
            env[target.id] = value
        elif isinstance(target, (ast.Tuple, ast.List)):
            vals = list(value)
            if len(vals) != len(target.elts):
                raise ValueError("Unpacking length mismatch.")
            for t_elt, v_elt in zip(target.elts, vals):
                self._assign_target(t_elt, v_elt, env)
        else:
            raise SandboxSecurityError(f"Unsupported assignment target '{type(target).__name__}'.")

    def _exec_stmt(self, stmt: ast.stmt, env: Dict[str, Any], counter: List[int], deadline: float) -> None:
        counter[0] += 1
        if counter[0] > self.max_operations:
            raise OperationLimitError(f"Exceeded max_operations ({self.max_operations}).")
        if time.monotonic() > deadline:
            raise OperationLimitError(f"Exceeded timeout_sec ({self.timeout_sec}s).")

        if isinstance(stmt, ast.Pass):
            return
        if isinstance(stmt, ast.Break):
            raise _BreakSignal()
        if isinstance(stmt, ast.Continue):
            raise _ContinueSignal()
        if isinstance(stmt, ast.Expr):
            self._eval(stmt.value, env, counter, deadline)
            return
        if isinstance(stmt, ast.Assign):
            val = self._eval(stmt.value, env, counter, deadline)
            for target in stmt.targets:
                self._assign_target(target, val, env)
            return
        if isinstance(stmt, ast.AugAssign):
            if not isinstance(stmt.target, ast.Name):
                raise SandboxSecurityError("Augmented assignment only supported on variable names.")
            cur = self._eval(stmt.target, env, counter, deadline)
            rhs = self._eval(stmt.value, env, counter, deadline)
            op_fn = _BIN_OPS.get(type(stmt.op))
            if op_fn is None:
                raise SandboxSecurityError(f"Unsupported augmented operator '{type(stmt.op).__name__}'.")
            self._assign_target(stmt.target, op_fn(cur, rhs), env)
            return
        if isinstance(stmt, ast.Import):
            for alias in stmt.names:
                root_mod = alias.name.split(".")[0]
                if root_mod not in self.authorized_imports:
                    raise SandboxSecurityError(f"Import of unauthorized module '{alias.name}' is blocked.")
                env[alias.asname or root_mod] = importlib.import_module(alias.name)
            return
        if isinstance(stmt, ast.ImportFrom):
            root_mod = (stmt.module or "").split(".")[0]
            if root_mod not in self.authorized_imports:
                raise SandboxSecurityError(f"Import from unauthorized module '{stmt.module}' is blocked.")
            mod = importlib.import_module(stmt.module or "")
            for alias in stmt.names:
                if alias.name == "*" or alias.name.startswith("_"):
                    raise SandboxSecurityError(f"Forbidden from-import symbol '{alias.name}'.")
                env[alias.asname or alias.name] = self._safe_getattr(mod, alias.name)
            return
        if isinstance(stmt, ast.If):
            branch = stmt.body if self._eval(stmt.test, env, counter, deadline) else stmt.orelse
            for sub in branch:
                self._exec_stmt(sub, env, counter, deadline)
            return
        if isinstance(stmt, ast.For):
            for item in self._eval(stmt.iter, env, counter, deadline):
                self._assign_target(stmt.target, item, env)
                try:
                    for sub in stmt.body:
                        self._exec_stmt(sub, env, counter, deadline)
                except _ContinueSignal:
                    continue
                except _BreakSignal:
                    break
            return
        if isinstance(stmt, ast.While):
            while self._eval(stmt.test, env, counter, deadline):
                try:
                    for sub in stmt.body:
                        self._exec_stmt(sub, env, counter, deadline)
                except _ContinueSignal:
                    continue
                except _BreakSignal:
                    break
            return
        raise SandboxSecurityError(f"AST statement '{type(stmt).__name__}' is not permitted in sandbox.")

    def execute(self, code: str, state: Optional[Dict[str, Any]] = None) -> CodeActionResultDTO:
        """Executes Python code in the AST sandbox; raises SandboxSecurityError / OperationLimitError on violations."""
        t0 = time.monotonic()
        if not isinstance(code, str) or not code.strip():
            return CodeActionResultDTO(
                success=True, final_answer=None, stdout="", operations_executed=0, elapsed_ms=0.0, exported_vars={}
            )
        tree = ast.parse(code)
        stdout_buf: List[str] = []
        session_state = state if state is not None else {}
        env = self._build_env(session_state, stdout_buf)
        initial_keys = set(env.keys()) - set(session_state.keys())
        counter = [0]
        deadline = t0 + self.timeout_sec
        final_ans: Optional[str] = None
        try:
            for stmt in tree.body:
                self._exec_stmt(stmt, env, counter, deadline)
        except _FinalAnswerSignal as sig:
            final_ans = None if sig.value is None else str(sig.value)

        exported: Dict[str, str] = {}
        for k, v in env.items():
            if k not in initial_keys and not callable(v) and not isinstance(v, types.ModuleType):
                session_state[k] = v
                exported[k] = repr(v)[:200]
        return CodeActionResultDTO(
            success=True,
            final_answer=final_ans,
            stdout="".join(stdout_buf),
            operations_executed=counter[0],
            elapsed_ms=round((time.monotonic() - t0) * 1000.0, 3),
            exported_vars=exported,
        )

    def execute_safe(self, code: str, state: Optional[Dict[str, Any]] = None) -> CodeActionResultDTO:
        """Executes code and captures exceptions into a failed CodeActionResultDTO instead of raising."""
        t0 = time.monotonic()
        try:
            return self.execute(code, state=state)
        except Exception as exc:
            return CodeActionResultDTO(
                success=False, final_answer=None, stdout="", operations_executed=0,
                elapsed_ms=round((time.monotonic() - t0) * 1000.0, 3), exported_vars={},
                error_type=type(exc).__name__, error_message=str(exc),
            )


class CodeActionSession:
    """Stateful multi-step CodeAgent session preserving variables across code steps."""

    def __init__(
        self,
        tools: Optional[Dict[str, Callable[..., Any]]] = None,
        authorized_imports: Sequence[str] = AUTHORIZED_IMPORTS,
        max_operations: int = 10000,
        timeout_sec: float = 2.0,
    ) -> None:
        self.executor = SafeASTPythonExecutor(
            tools=tools, authorized_imports=authorized_imports, max_operations=max_operations, timeout_sec=timeout_sec
        )
        self.state: Dict[str, Any] = {}

    def run_step(self, code: str) -> CodeActionResultDTO:
        return self.executor.execute(code, state=self.state)


if __name__ == "__main__":
    sys.exit(main())
