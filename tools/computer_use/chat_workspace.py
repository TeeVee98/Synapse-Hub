# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Local skill catalog and subscription adapters shared by chat and browser QA."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from functools import lru_cache
import json
import logging
import os
from pathlib import Path
import queue
import re
import subprocess
import tempfile
import threading
import time
from typing import Any, Callable, Deque, List, Mapping, Optional, Sequence, Tuple

from tools.computer_use.codex_session import PlannerLease
from tools.computer_use.contracts import ExecutionSurface, HubTurnBinding, PlannerBackend
from tools.computer_use.planner_cli import (
    CliRunnerFn,
    LIVE_TURN_OUTPUT_SCHEMA,
    QuotaExceededError,
    assert_no_permission_bypass,
    build_cli_argv,
    build_stripped_child_env,
    is_auth_error,
    is_quota_error,
    record_provider_quota_status,
)

MAX_STREAM_QUEUE_SIZE: int = 256
MAX_STREAM_LINE_BYTES: int = 1_048_576


@dataclass(frozen=True)
class ProviderReply:
    """Typed summary of one provider turn including image egress and first-content timing."""

    provider_id: str
    turn_id: str
    image_sent: bool
    first_content_ns: Optional[int]
    final_valid: bool
    capability_gap: str = ""


def validate_safe_provider_argv(argv: Sequence[str]) -> Tuple[bool, str]:
    """Check provider CLI flags against permission-bypass and broad-directory denylist."""
    try:
        assert_no_permission_bypass(argv)
    except ValueError as exc:
        return False, str(exc)
    return True, ""


def probe_visual_attachment_support(provider_id: str, help_text: str) -> Tuple[bool, str]:
    """Synthetically probe CLI help text for safe image attachment without broad dir grants."""
    low = (help_text or "").lower()
    if "--add-dir" in low and "--image" not in low and "--attach" not in low:
        return False, f"visual_input_unsupported:{provider_id}"
    if provider_id == "codex_cli" and ("-i " in low or "--image" in low or "\t-i" in low):
        return True, ""
    if provider_id == "agy_cli" and ("--image" in low or "--attach" in low):
        return True, ""
    return False, f"visual_input_unsupported:{provider_id}"


class BoundedLineStreamReader:
    """Non-blocking bounded stdout reader with concurrent stderr drain."""

    def __init__(self, stdout_stream: Any, stderr_stream: Any) -> None:
        self._queue: "queue.Queue[Tuple[str, str]]" = queue.Queue(maxsize=MAX_STREAM_QUEUE_SIZE)
        self._stderr_tail: Deque[str] = deque(maxlen=20)
        self._stdout_thread = threading.Thread(target=self._read_stdout, args=(stdout_stream,), daemon=True)
        self._stderr_thread = threading.Thread(target=self._read_stderr, args=(stderr_stream,), daemon=True)
        self._stdout_thread.start()
        self._stderr_thread.start()

    def _read_stdout(self, stream: Any) -> None:
        if stream is None:
            self._queue.put(("eof", ""))
            return
        try:
            for line in stream:
                if len(line.encode("utf-8", errors="replace")) > MAX_STREAM_LINE_BYTES:
                    self._queue.put(("overflow", ""))
                    return
                self._queue.put(("ok", line))
        except OSError as exc:
            _LOGGER.debug("Stream stdout read ended: %s", exc)
        finally:
            try:
                self._queue.put_nowait(("eof", ""))
            except queue.Full:
                _LOGGER.debug("Stream queue full on EOF")

    def _read_stderr(self, stream: Any) -> None:
        if stream is None:
            return
        try:
            for line in stream:
                text = line.strip()
                if text:
                    self._stderr_tail.append(text[:240])
        except OSError as exc:
            _LOGGER.debug("Stream stderr drain ended: %s", exc)

    def readline_until(
        self,
        deadline: float,
        *,
        is_cancelled: Optional[Callable[[], bool]] = None,
    ) -> Tuple[str, str]:
        """Read next line without blocking past deadline or cancellation."""
        while True:
            if is_cancelled is not None and is_cancelled():
                return "cancelled", ""
            remaining = deadline - time.monotonic()
            if remaining <= 0.0:
                return "timeout", ""
            try:
                return self._queue.get(timeout=min(remaining, 0.05))
            except queue.Empty:
                continue

    def join_stderr(self, *, timeout_s: float = 0.5) -> None:
        self._stderr_thread.join(timeout=timeout_s)

    def stderr_text(self) -> str:
        return "\n".join(self._stderr_tail)

HUB = Path(__file__).resolve().parents[2]
_LOGGER = logging.getLogger(__name__)
LEVELS = ("none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra", "persistent")
MODEL_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,126}")


def summarize_warm_stage_tails(
    samples: Sequence[Mapping[str, float]],
) -> List[Tuple[str, float]]:
    """Rank warm-session stage timings descending by worst observed latency ms."""
    peaks: dict[str, float] = {}
    for row in samples:
        if not isinstance(row, Mapping):
            continue
        for key, val in row.items():
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                continue
            sk = str(key)
            fv = float(val)
            if sk not in peaks or fv > peaks[sk]:
                peaks[sk] = fv
    return sorted(((k, round(v, 3)) for k, v in peaks.items()), key=lambda item: (-item[1], item[0]))


def skill_text(name: str) -> str:
    if not re.fullmatch(r"[a-z][a-z0-9-]*", name):
        raise ValueError("Invalid skill")
    path = skills().get(name)
    if path is None:
        raise ValueError("Unknown skill")
    source = HUB / path["path"]
    if source.resolve() != source or not source.is_file() or source.stat().st_size > 65536:
        raise ValueError("Invalid skill source")
    return source.read_text(encoding="utf-8")


@lru_cache(maxsize=1)
def skills() -> dict[str, dict[str, str]]:
    """Index only the installed Hub, never instructions from the current project."""
    index = json.loads((HUB / "skills_index.json").read_text(encoding="utf-8"))
    entries = list(index["skills"])
    for file in sorted((HUB / ".agent/skills").glob("*/SKILL.md")):
        entries.append({"id": file.parent.name, "path": file.relative_to(HUB).as_posix(),
                        "summary": "/" + file.parent.name, "domain": "workflow"})
    result: dict[str, dict[str, str]] = {}
    for item in entries:
        path = Path(item["path"])
        if path.is_absolute() or ".." in path.parts or path.name != "SKILL.md":
            raise ValueError("Invalid skill manifest")
        if not path.is_relative_to("skills") and not path.is_relative_to(".agent/skills"):
            raise ValueError("Skill outside the Hub catalog")
        if (HUB / path).is_file():
            result[item["id"]] = item
    return result


def directory() -> list[dict[str, str]]:
    return [{k: row[k] for k in ("id", "domain", "summary")} for row in skills().values()]


@dataclass(frozen=True)
class Model:
    id: str
    label: str
    efforts: tuple[str, ...] = ()
    fast: bool = False
    grouped: bool = False

    def variant(self, effort: str) -> str:
        if self.grouped:
            return self.id + "-" + (effort or self.efforts[0])
        return self.id


def _valid(value: object) -> bool:
    return isinstance(value, str) and bool(MODEL_ID.fullmatch(value)) and ".." not in value


def agy_models(output: str) -> list[Model]:
    groups: dict[str, Model] = {}
    for line in output.splitlines():
        key, sep, label = line.partition("\t")
        if not sep or not _valid(key) or not label.strip():
            continue
        base, _, level = key.rpartition("-")
        if level not in LEVELS or not _valid(base):
            groups[key] = Model(key, label[:80])
            continue
        name = re.sub(r"\s*\([^()]+\)$", "", label)[:80]
        previous = groups.get(base, Model(base, name))
        groups[base] = Model(base, name, (*previous.efforts, level), grouped=True)
    return list(groups.values())


def ollama_models(output: str) -> list[Model]:
    ids = [line.split()[0] for line in output.splitlines()[1:] if line.strip()]
    return [Model(key, key) for key in ids if _valid(key) and not key.endswith((":cloud", "-cloud"))]


def _codex_model(item: object) -> Optional[Model]:
    if not isinstance(item, dict) or item.get("visibility") != "list":
        return None
    key = item.get("slug")
    if not isinstance(key, str) or not _valid(key):
        return None
    levels = item.get("supported_reasoning_levels", [])
    tiers = item.get("additional_speed_tiers", [])
    if not isinstance(levels, list) or not isinstance(tiers, list):
        return None
    efforts = tuple(str(x["effort"]) for x in levels if isinstance(x, dict) and x.get("effort") in LEVELS)
    return Model(key, str(item.get("display_name") or key)[:80], efforts, "fast" in tiers)


def codex_models() -> list[Model]:
    root = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    try:
        raw = json.loads((root / "models_cache.json").read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return []
    entries = raw.get("models") if isinstance(raw, dict) else None
    if not isinstance(entries, list):
        return []
    return [model for item in entries if (model := _codex_model(item))]


def _environment(source: str) -> dict[str, str]:
    env = build_stripped_child_env()
    if source == "codex_cli":
        # A standalone invocation must not attach to the parent desktop thread or tool pipe.
        env = {k: v for k, v in env.items() if not k.upper().startswith("CODEX_") or k.upper() == "CODEX_HOME"}
    if source == "ollama_local":
        env["OLLAMA_HOST"] = "127.0.0.1:11434"
    return env


def discover_models(source: str, binary: str) -> list[Model]:
    if source == "codex_cli":
        return codex_models()
    if source == "claude_cli":
        return [Model("sonnet", "Sonnet", ("low", "medium", "high")),
                Model("opus", "Opus", ("low", "medium", "high", "max")), Model("haiku", "Haiku")]
    if source == "gemini_cli":
        return [Model("gemini-2.5-flash", "Gemini 2.5 Flash"), Model("gemini-2.5-pro", "Gemini 2.5 Pro")]
    if source not in ("agy_cli", "ollama_local"):
        return []
    agy = source == "agy_cli"
    try:
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run([binary, "models" if agy else "list"], shell=False, cwd=tmp,
                                    env=_environment(source), stdin=subprocess.DEVNULL, capture_output=True,
                                    timeout=10, encoding="utf-8", errors="replace", check=True)
    except (OSError, subprocess.SubprocessError):
        return []
    return agy_models(result.stdout) if agy else ollama_models(result.stdout)


@dataclass(frozen=True)
class Options:
    model: Model
    effort: str
    fast: bool
    guides: tuple[str, ...]


def validate(body: dict[str, object], models: list[Model], deterministic: bool) -> Options:
    key, effort, fast = body.get("model", ""), body.get("effort", ""), body.get("fast", False)
    selected = body.get("skills", [])
    if not isinstance(selected, list) or len(selected) > 4 or (deterministic and selected):
        raise ValueError("Invalid skill selection")
    if not all(isinstance(s, str) and s in skills() for s in selected) or len(set(selected)) != len(selected):
        raise ValueError("Unknown or duplicate skill")
    model = next((m for m in models if m.id == key), None) if key != "" else Model("", "")
    if not model or not isinstance(effort, str) or (effort and effort not in model.efforts):
        raise ValueError("Invalid model or reasoning level")
    if not isinstance(fast, bool) or (fast and not model.fast):
        raise ValueError("Fast mode unavailable")
    return Options(model, effort, fast, tuple(selected))


def is_meaningful_content_event(event: object) -> bool:
    """Return True only for actual assistant content deltas/messages, never process or thread metadata."""
    if not isinstance(event, dict):
        return False
    etype = str(event.get("type") or "")
    ev = str(event.get("event") or "")
    if etype == "item.agentMessage.delta":
        return isinstance(event.get("delta"), str) and bool(event["delta"])
    if etype == "item.completed" and isinstance(event.get("item"), dict):
        item = event["item"]
        return item.get("type") == "agent_message" and isinstance(item.get("text"), str) and bool(item["text"].strip())
    if ev == "step_update" and isinstance(event.get("step_update"), dict):
        su = event["step_update"]
        return su.get("step_type") == "agent_response" and isinstance(su.get("text_delta"), str) and bool(su["text_delta"])
    if ev == "result" and isinstance(event.get("result"), dict):
        res = event["result"]
        return res.get("status") == "SUCCESS" and isinstance(res.get("response"), str) and bool(res["response"].strip())
    return False


def reply_text(source: str, raw: str) -> str:
    if source not in ("codex_cli", "agy_cli") and raw.strip():
        return raw.strip()
    for line in reversed(raw.splitlines()):
        if not line.startswith("{"):
            continue
        event = json.loads(line)
        if not isinstance(event, dict):
            continue
        if event.get("type") in ("turn.failed", "error") or event.get("event") == "error":
            raise ValueError("Provider did not complete this turn")
        item, result = event.get("item"), event.get("result")
        text: object = None
        if source == "codex_cli" and event.get("type") == "item.completed" and isinstance(item, dict):
            if item.get("type") == "agent_message":
                text = item.get("text")
        if source == "agy_cli" and event.get("event") == "result" and isinstance(result, dict):
            if result.get("status") == "SUCCESS":
                text = result.get("response")
        if isinstance(text, str) and text.strip():
            return text.strip()
    raise ValueError("No assistant reply")


def arguments(source: PlannerBackend, binary: str, options: Options) -> list[str]:
    args = build_cli_argv(source, binary_path=binary, use_fast_tier=options.fast)
    if source == "ollama_local":
        return [*args[:-1], options.model.id or args[-1]]
    if options.effort or options.model.grouped:
        if "--effort" in args:
            i = args.index("--effort")
            del args[i:i + 2]
    elif source == "codex_cli" and options.model.id and options.model.efforts and "low" not in options.model.efforts:
        if "--effort" in args:
            args[args.index("--effort") + 1] = options.model.efforts[0]
    if source == "agy_cli":
        args[args.index("--output-format") + 1] = "stream-json"
        args.extend(["--input-format", "stream-json"])
    elif source == "codex_cli":
        args.remove("--ignore-rules")
        args.append("--ignore-user-config")
    elif source == "claude_cli":
        args.append("--strict-mcp-config")
    if options.model.id:
        args.extend(["--model", options.model.variant(options.effort)])
    if options.effort and not options.model.grouped:
        args.extend(["--effort", options.effort])
    return args


def codex_resume_arguments(
    binary: str,
    thread_id: str,
    options: Options,
    schema_path: Optional[str] = None,
    image_path: Optional[str] = None,
) -> list[str]:
    """Build codex exec resume argv with flags strictly BEFORE thread_id (omits exec-only flags)."""
    effort = options.effort or (options.model.efforts[0] if options.model.id and options.model.efforts else "low")
    args = [
        binary, "exec", "resume",
        "--skip-git-repo-check",
        "--ignore-user-config",
        "--effort", effort,
        "--reasoning-summary", "none",
        "--verbosity", "low",
        "--json",
    ]
    if options.model.id:
        args.extend(["--model", options.model.variant(options.effort)])
    if schema_path:
        args.extend(["--output-schema", schema_path])
    if image_path:
        args.extend(["-i", image_path])
    args.extend([thread_id, "-"])
    return args


class Turn:
    """Cancelable invocation supporting warm persistent agy NDJSON & codex exec resume sessions."""

    def __init__(self, source: PlannerBackend, binary: str, options: Options, runner: Optional[CliRunnerFn]):
        self.source = source
        self.binary = binary
        self.options = options
        self.runner = runner
        self.lock = threading.Lock()
        self.canceled = False
        self.child: Optional[subprocess.Popen[str]] = None
        self._warm_agy: Optional[subprocess.Popen[str]] = None
        self._warm_dir: Optional[tempfile.TemporaryDirectory[str]] = None
        self._codex_thread_id: Optional[str] = None
        self._codex_dir: Optional[tempfile.TemporaryDirectory[str]] = None
        self.active_planner_lease: Optional[PlannerLease] = None
        self.runtime_entry: str = "studio"
        self.last_telemetry: dict[str, object] = {}
        self._last_ttfa_ms: float = 0.0
        self._last_tokens_in: int = 0
        self._last_tokens_out: int = 0
        self.on_delta: Optional[Callable[[str], None]] = None

    def attach_planner_lease(self, lease: Optional[PlannerLease]) -> None:
        """Bind one validated scoped PlannerLease to this turn lifecycle."""
        with self.lock:
            self.active_planner_lease = lease

    def build_turn_binding(
        self,
        *,
        run_id: str,
        owner_id: str,
        project_id: str,
        surface: ExecutionSurface,
        epoch: int,
        observation_id: str,
        grant_id: str,
    ) -> HubTurnBinding:
        """Project this Studio Turn onto the shared HubTurnBinding contract."""
        if not run_id.strip() or not owner_id.strip():
            raise ValueError("Turn run_id and owner_id are required")
        return HubTurnBinding(
            run_id=run_id.strip(),
            entry=self.runtime_entry,
            owner_id=owner_id.strip(),
            project_id=project_id.strip(),
            surface=surface,
            epoch=int(epoch),
            observation_id=observation_id.strip(),
            grant_id=grant_id.strip(),
        )

    def cancel(self) -> None:
        with self.lock:
            self.canceled = True
            for proc in (self.child, self._warm_agy):
                if proc and proc.poll() is None:
                    proc.kill()
        self.close()

    def close(self) -> None:
        """Tear down any persistent subprocess and isolated temp directory cleanly."""
        with self.lock:
            agy_proc, self._warm_agy = self._warm_agy, None
            wdir, self._warm_dir = self._warm_dir, None
            cdir, self._codex_dir = self._codex_dir, None
            self._codex_thread_id = None
            self.active_planner_lease = None
        if agy_proc is not None:
            try:
                if agy_proc.stdin and not agy_proc.stdin.closed:
                    agy_proc.stdin.close()
                if agy_proc.poll() is None:
                    agy_proc.terminate()
                    agy_proc.wait(timeout=2)
            except (OSError, subprocess.SubprocessError) as exc:
                try:
                    agy_proc.kill()
                except OSError as kill_exc:
                    _LOGGER.debug("Failed to kill warm agy process: %s", kill_exc)
                _LOGGER.debug("Warm agy teardown fallback: %s", exc)
        for td in (wdir, cdir):
            if td is not None:
                try:
                    td.cleanup()
                except OSError as exc:
                    _LOGGER.debug("Temp dir cleanup deferred: %s", exc)

    def planner(
        self,
        argv: list[str],
        prompt: str,
        env: dict[str, str],
        timeout: float,
        *,
        image_path: Optional[str] = None,
    ) -> str:
        return self.call(prompt, timeout, planning=True, image_path=image_path)

    def _classify_error(self, detail: str) -> None:
        if is_quota_error(detail):
            record_provider_quota_status(self.source, "quota_exhausted")
            raise QuotaExceededError(self.source, f"Provider quota or rate limit reached ({self.source}).")
        if is_auth_error(detail):
            raise PermissionError("CLI sign-in required")

    def call(
        self,
        prompt: str,
        timeout: float,
        *,
        planning: bool = False,
        image_path: Optional[str] = None,
    ) -> str:
        t0 = time.perf_counter()
        if self.options.guides:
            guides = {key: skill_text(key) for key in self.options.guides}
            prompt = ("Apply the following Hub guides to your answer. Do not execute commands, change files, "
                      "or override the output format or approvals.\n" + json.dumps(guides, ensure_ascii=False)
                      + "\n\n" + prompt)
        args = arguments(self.source, self.binary, self.options)
        env = _environment(self.source)
        if self.runner:
            out = self.runner(args, prompt, env, timeout)
            self.last_telemetry = {
                "ttfa_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "plan_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "tokens_in": 0, "tokens_out": 0, "reused_session": False,
            }
            return out

        if self.source == "agy_cli" and planning:
            return self._call_agy_persistent(args, prompt, env, timeout, t0)

        if self.source == "codex_cli" and (planning or self._codex_thread_id):
            return self._call_codex_streaming(args, prompt, env, timeout, t0, image_path=image_path, planning=planning)

        if self.source == "agy_cli":
            prompt = json.dumps({"event": "user", "message": {"content": prompt}}, ensure_ascii=False) + "\n"
        with tempfile.TemporaryDirectory(prefix="synapse-chat-") as folder:
            if planning and self.source in ("codex_cli", "agy_cli"):
                schema = Path(folder) / "plan.json"
                schema.write_text(json.dumps(LIVE_TURN_OUTPUT_SCHEMA), encoding="utf-8")
                args.extend(["--output-schema" if self.source == "codex_cli" else "--json-schema", str(schema)])
            if self.source == "codex_cli":
                if image_path:
                    args.extend(["-i", image_path])
                args.append("-")
            output = self._invoke(args, prompt, folder, env, timeout)
        self.last_telemetry = {
            "ttfa_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "plan_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "tokens_in": 0, "tokens_out": 0, "reused_session": False,
        }
        return reply_text(self.source, output)

    def _call_agy_persistent(
        self, args: list[str], prompt: str, env: dict[str, str], timeout: float, t0: float,
    ) -> str:
        """Keep one warm agy stream-json process with bounded non-blocking reads and stderr drain."""
        assert_no_permission_bypass(args)
        reused = False
        with self.lock:
            if self.canceled:
                raise InterruptedError
            if self._warm_agy is None or self._warm_agy.poll() is not None:
                if self._warm_dir is None:
                    self._warm_dir = tempfile.TemporaryDirectory(prefix="synapse-agy-")
                schema = Path(self._warm_dir.name) / "plan.json"
                if not schema.is_file():
                    schema.write_text(json.dumps(LIVE_TURN_OUTPUT_SCHEMA), encoding="utf-8")
                spawn_args = [*args, "--json-schema", str(schema)]
                assert_no_permission_bypass(spawn_args)
                self._warm_agy = subprocess.Popen(
                    spawn_args, cwd=self._warm_dir.name, env=env, shell=False,
                    text=True, encoding="utf-8", errors="replace",
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                )
            else:
                reused = True
            proc = self._warm_agy
            self.child = proc

        ttfa_ms = 0.0
        first_content_ns: Optional[int] = None
        tokens_in = 0
        tokens_out = 0
        deadline = time.monotonic() + timeout
        reader = BoundedLineStreamReader(proc.stdout, proc.stderr)
        try:
            assert proc.stdin is not None
            payload = json.dumps({"event": "user", "message": {"content": prompt}}, ensure_ascii=False) + "\n"
            proc.stdin.write(payload)
            proc.stdin.flush()
            while True:
                status, line = reader.readline_until(deadline, is_cancelled=lambda: self.canceled)
                if status == "cancelled":
                    raise InterruptedError
                if status == "timeout":
                    raise subprocess.TimeoutExpired(args, timeout)
                if status == "overflow":
                    raise ValueError("Provider stream line exceeded bound")
                if status == "eof":
                    reader.join_stderr(timeout_s=0.3)
                    self._classify_error(reader.stderr_text())
                    raise ValueError("Provider stream ended unexpectedly")
                stripped = line.strip()
                if not stripped.startswith("{"):
                    continue
                if self.on_delta is not None:
                    self.on_delta(stripped[:160])
                try:
                    ev = json.loads(stripped)
                except ValueError:
                    continue
                if not isinstance(ev, dict):
                    continue
                if ttfa_ms == 0.0 and is_meaningful_content_event(ev):
                    ttfa_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    first_content_ns = time.monotonic_ns()
                if ev.get("event") == "error" or ev.get("type") == "error":
                    self._classify_error(json.dumps(ev))
                    raise ValueError("Provider returned error event")
                if ev.get("event") == "result" and isinstance(ev.get("result"), dict):
                    res = ev["result"]
                    usage = res.get("usage")
                    if isinstance(usage, dict):
                        tokens_in = int(usage.get("input_tokens") or 0)
                        tokens_out = int(usage.get("output_tokens") or 0)
                    if res.get("status") != "SUCCESS":
                        self._classify_error(json.dumps(res))
                        raise ValueError("Provider did not complete this turn")
                    text = res.get("response")
                    if not isinstance(text, str) or not text.strip():
                        raise ValueError("Empty assistant reply")
                    self.last_provider_reply = ProviderReply(
                        provider_id="agy_cli",
                        turn_id=str(res.get("turn_id") or ""),
                        image_sent=False,
                        first_content_ns=first_content_ns,
                        final_valid=True,
                    )
                    self.last_telemetry = {
                        "ttfa_ms": ttfa_ms,
                        "plan_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                        "tokens_in": tokens_in, "tokens_out": tokens_out, "reused_session": reused,
                    }
                    return text.strip()
        except Exception:
            self.close()
            raise
        finally:
            with self.lock:
                self.child = None

    def _call_codex_streaming(
        self,
        exec_args: list[str],
        prompt: str,
        env: dict[str, str],
        timeout: float,
        t0: float,
        *,
        image_path: Optional[str] = None,
        planning: bool = True,
    ) -> str:
        """Stream codex exec JSONL line-by-line, reusing thread via codex exec resume."""
        if self._codex_dir is None:
            self._codex_dir = tempfile.TemporaryDirectory(prefix="synapse-codex-")
        folder = self._codex_dir.name
        schema_arg: Optional[str] = None
        if planning:
            schema = Path(folder) / "plan.json"
            if not schema.is_file():
                schema.write_text(json.dumps(LIVE_TURN_OUTPUT_SCHEMA), encoding="utf-8")
            schema_arg = str(schema)

        attempts = []
        if self._codex_thread_id:
            attempts.append((True, codex_resume_arguments(self.binary, self._codex_thread_id, self.options, schema_arg, image_path)))
        fresh = [*exec_args]
        if schema_arg:
            fresh.extend(["--output-schema", schema_arg])
        if image_path:
            fresh.extend(["-i", image_path])
        fresh.append("-")
        attempts.append((False, fresh))

        last_err: Optional[Exception] = None
        for is_resume, run_args in attempts:
            self._last_ttfa_ms = 0.0
            self._last_tokens_in = 0
            self._last_tokens_out = 0
            try:
                output = self._invoke(run_args, prompt, folder, env, timeout)
                answer = reply_text("codex_cli", output)
                self.last_telemetry = {
                    "ttfa_ms": self._last_ttfa_ms or round((time.perf_counter() - t0) * 1000.0, 2),
                    "plan_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                    "tokens_in": self._last_tokens_in,
                    "tokens_out": self._last_tokens_out,
                    "reused_session": is_resume,
                }
                return answer
            except (PermissionError, QuotaExceededError, InterruptedError, subprocess.TimeoutExpired):
                raise
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                last_err = exc
                if is_resume:
                    self._codex_thread_id = None
                    self.active_planner_lease = None
                    continue
                raise
        if last_err:
            raise last_err
        raise ValueError("Codex returned no response")

    def _invoke(self, args: list[str], prompt: str, folder: str, env: dict[str, str], timeout: float) -> str:
        t0 = time.perf_counter()
        with self.lock:
            if self.canceled:
                raise InterruptedError
            child = subprocess.Popen(
                args, cwd=folder, env=env, shell=False, text=True, encoding="utf-8", errors="replace",
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
            self.child = child
        raw_lines: list[str] = []
        try:
            stdin_pipe = getattr(child, "stdin", None)
            stdout_pipe = getattr(child, "stdout", None)
            if stdin_pipe is None or stdout_pipe is None:
                text, diagnostics = child.communicate(input=prompt, timeout=timeout)
                if child.returncode:
                    self._classify_error(text + diagnostics)
                    raise ValueError("Provider rejected request")
                return text
            stdin_pipe.write(prompt)
            stdin_pipe.close()
            deadline = time.monotonic() + timeout
            for line in stdout_pipe:
                if self.canceled:
                    child.kill()
                    raise InterruptedError
                if time.monotonic() > deadline:
                    child.kill()
                    child.wait(timeout=2)
                    raise subprocess.TimeoutExpired(args, timeout)
                raw_lines.append(line)
                stripped = line.strip()
                if not stripped.startswith("{"):
                    continue
                if self.on_delta is not None:
                    self.on_delta(stripped[:160])
                try:
                    ev = json.loads(stripped)
                except ValueError:
                    continue
                if not isinstance(ev, dict):
                    continue
                if self._last_ttfa_ms == 0.0 and is_meaningful_content_event(ev):
                    self._last_ttfa_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                etype = ev.get("type")
                if etype == "thread.started" and isinstance(ev.get("thread_id"), str):
                    self._codex_thread_id = ev["thread_id"]
                elif etype == "turn.completed" and isinstance(ev.get("usage"), dict):
                    u = ev["usage"]
                    self._last_tokens_in = int(u.get("input_tokens") or 0)
                    self._last_tokens_out = int(u.get("output_tokens") or 0)
            child.wait(timeout=5)
            text = "".join(raw_lines)
            diagnostics = child.stderr.read() if child.stderr else ""
            if child.returncode:
                self._classify_error(text + diagnostics)
                raise ValueError("Provider rejected request")
            return text
        except subprocess.TimeoutExpired:
            child.kill()
            try:
                child.communicate(timeout=2)
            except (OSError, subprocess.SubprocessError) as exc:
                _LOGGER.debug("Child process drain after timeout failed: %s", exc)
            raise
        finally:
            with self.lock:
                self.child = None
