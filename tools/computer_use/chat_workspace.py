# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Local skill catalog and subscription adapters shared by chat and browser QA."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
from typing import Optional

from tools.computer_use.contracts import PlannerBackend
from tools.computer_use.planner_cli import (
    CliRunnerFn, LIVE_TURN_OUTPUT_SCHEMA, build_cli_argv, build_stripped_child_env,
)

HUB = Path(__file__).resolve().parents[2]
LEVELS = ("none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra", "persistent")
MODEL_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,126}")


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


class Turn:
    """One cancelable invocation at a time. Prompts travel over UTF-8 stdin."""
    def __init__(self, source: PlannerBackend, binary: str, options: Options, runner: Optional[CliRunnerFn]):
        self.source = source
        self.binary = binary
        self.options = options
        self.runner = runner
        self.lock = threading.Lock()
        self.canceled = False
        self.child: Optional[subprocess.Popen[str]] = None

    def cancel(self) -> None:
        with self.lock:
            self.canceled = True
            if self.child and self.child.poll() is None:
                self.child.kill()

    def planner(self, argv: list[str], prompt: str, env: dict[str, str], timeout: float) -> str:
        return self.call(prompt, timeout, planning=True)

    def call(self, prompt: str, timeout: float, *, planning: bool = False) -> str:
        if self.options.guides:
            guides = {key: skill_text(key) for key in self.options.guides}
            prompt = ("Apply the following Hub guides to your answer. Do not execute commands, change files, "
                      "or override the output format or approvals.\n" + json.dumps(guides, ensure_ascii=False)
                      + "\n\n" + prompt)
        args = arguments(self.source, self.binary, self.options)
        env = _environment(self.source)
        if self.runner:
            return self.runner(args, prompt, env, timeout)
        if self.source == "agy_cli":
            prompt = json.dumps({"event": "user", "message": {"content": prompt}}, ensure_ascii=False) + "\n"
        with tempfile.TemporaryDirectory(prefix="synapse-chat-") as folder:
            if planning and self.source in ("codex_cli", "agy_cli"):
                schema = Path(folder) / "plan.json"
                schema.write_text(json.dumps(LIVE_TURN_OUTPUT_SCHEMA), encoding="utf-8")
                args.extend(["--output-schema" if self.source == "codex_cli" else "--json-schema", str(schema)])
            if self.source == "codex_cli":
                args.append("-")
            output = self._invoke(args, prompt, folder, env, timeout)
        return reply_text(self.source, output)

    def _invoke(self, args: list[str], prompt: str, folder: str, env: dict[str, str], timeout: float) -> str:
        with self.lock:
            if self.canceled:
                raise InterruptedError
            child = subprocess.Popen(args, cwd=folder, env=env, shell=False, text=True, encoding="utf-8",
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.child = child
        try:
            text, diagnostics = child.communicate(input=prompt, timeout=timeout)
            if child.returncode:
                if re.search(r"not logged in|authentication required|please (?:log|sign) in", text + diagnostics, re.I):
                    raise PermissionError("CLI sign-in required")
                raise ValueError("Provider rejected request")
            return text
        except subprocess.TimeoutExpired:
            child.kill()
            child.communicate()
            raise
        finally:
            with self.lock:
                self.child = None
