#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Bounded, client-rooted discovery of independent offline evaluation fixtures."""

from dataclasses import dataclass
import hashlib
from itertools import chain, islice
import json
from pathlib import Path, PureWindowsPath
from typing import Any

from tools.ai.solo_rag_context import RagIntent

_NAMES = ("cases.json", "cassette.json", "policy.json", "transcript.json")
_MAX_FILE = 2 * 1024 * 1024
_MAX_TOTAL = 4 * _MAX_FILE
_MAX_FILES = 32
Bundle = dict[str, Any]


@dataclass(frozen=True)
class RagInputs:
    paths: tuple[str, ...]
    missing: tuple[str, ...]
    conflicts: tuple[str, ...]
    digest: str


def _local(root: Path, name: str) -> Path:
    path = Path(name.replace("\\", "/"))
    if ".." in path.parts or "://" in name or (PureWindowsPath(name).drive and not path.is_absolute()):
        raise ValueError("invalid:path")
    candidate = root / path
    resolved = candidate.resolve()
    if not resolved.is_relative_to(root) or resolved == root or candidate.is_symlink():
        raise ValueError("invalid:path")
    if resolved.exists() and not resolved.is_file():
        raise ValueError("invalid:path")
    return resolved


def _discover(root: Path) -> list[str]:
    found: list[str] = []
    for relative in ("tests/eval", "tests/fixtures/rag"):
        base = root / relative
        if not base.is_dir() or not base.resolve().is_relative_to(root) or base.is_symlink():
            continue
        entries = list(islice(base.iterdir(), 257))
        if len(entries) > 256:
            raise ValueError("invalid:limit")
        for folder in chain((base,), (p for p in entries if not p.is_symlink() and p.is_dir())):
            files = [(folder / name).relative_to(root).as_posix() for name in _NAMES if (folder / name).is_file()]
            if files and found:
                raise ValueError("choose_bundle")
            found.extend(files)
    return found


def _role(data: object) -> str:
    if isinstance(data, list):
        return "cases"
    if not isinstance(data, dict):
        raise ValueError("invalid:fixture")
    roles = [role for key, role in (("recorded_calls", "cassette"), ("trajectory", "policy"),
                                     ("observed_calls", "transcript")) if key in data]
    if len(roles) != 1:
        raise ValueError("invalid:fixture")
    return roles[0]


def _read(root: Path, paths: list[str], missing: set[str], digest: Any) -> dict[str, Bundle]:
    if len(paths) > _MAX_FILES:
        raise ValueError("invalid:limit")
    groups: dict[str, Bundle] = {}
    total = 0
    for name in paths:
        path = _local(root, name)
        if not path.is_file():
            missing.add(path.relative_to(root).as_posix())
            continue
        with path.open("rb") as handle:
            raw = handle.read(_MAX_FILE + 1)
        total += len(raw)
        if len(raw) > _MAX_FILE or total > _MAX_TOTAL:
            raise ValueError("invalid:limit")
        digest.update(hashlib.sha256(raw).digest())
        data = json.loads(raw.decode("utf-8"))
        role = _role(data)
        if path.name in _NAMES and path.stem != role:
            raise ValueError("invalid:fixture")
        group = groups.setdefault(path.parent.relative_to(root).as_posix(), {})
        if role in group:
            raise ValueError("choose_bundle")
        group[role] = data
    return groups


def _policy_gaps(key: str, policy: Bundle, prefix: str) -> set[str]:
    fields = {"registered_source_ids"} if key == "citation_policy" else {"index", "query"}
    if policy.keys() - fields:
        raise ValueError("invalid:" + key)
    gaps = {prefix + field for field in fields - policy.keys()}
    if key == "embedding_policy":
        for side, desc in policy.items():
            expected = {"model_id", "dimensions", "normalization"}
            if not isinstance(desc, dict) or desc.keys() - expected or None in desc.values():
                raise ValueError("invalid:embedding_policy")
            gaps.update(prefix + side + "." + f for f in expected - desc.keys())
    return gaps


def _benchmark_gaps(rows: list[Any], intent: RagIntent, missing: set[str], conflicts: set[str]) -> None:
    from tools.lint.ai_eval_sentinel import _validate_benchmark

    if not rows:
        conflicts.add("invalid:empty")
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError("invalid:fixture")
        # Solo must never grade an empty triplet as a successful replay.
        text = {}
        for field in ("query", "context", "answer"):
            if field not in row:
                missing.add(f"row[{i}].{field}")
            elif not isinstance(row[field], str) or not row[field].strip():
                conflicts.add(f"invalid:row[{i}].{field}")
            else:
                text[field] = row[field]
        for check, key in (("citations", "citation_policy"), ("embedding", "embedding_policy")):
            if key not in row and check not in intent.required:
                continue
            if "exclude:" + check in intent.signals:
                conflicts.add("excluded:" + check)
            policy = row.get(key, {})
            if not isinstance(policy, dict):
                conflicts.add("invalid:" + key)
                continue
            gaps = _policy_gaps(key, policy, f"row[{i}].{key}.")
            if gaps:
                missing.update(gaps)
                continue
            if len(text) != 3:
                continue
            try:
                _validate_benchmark([{**text, key: policy}])
            except ValueError:
                conflicts.add("invalid:" + key)


def _scope_gaps(group: Bundle, intent: RagIntent, missing: set[str], conflicts: set[str]) -> None:
    from tools.ai.agent_aut_harness import _parse_retrieval_scope

    trajectory = group.get("policy", {}).get("trajectory", {})
    if not isinstance(trajectory, dict):
        raise ValueError("invalid:retrieval_scope")
    required = "retrieval_scope" in intent.required or "retrieval_scope" in trajectory
    if not required:
        return
    if "exclude:retrieval_scope" in intent.signals:
        conflicts.add("excluded:retrieval_scope")
    missing.update(name + ".json" for name in ("cassette", "transcript", "policy") if name not in group)
    if "policy" not in group:
        return
    scope = trajectory.get("retrieval_scope", {})
    if not isinstance(scope, dict):
        conflicts.add("invalid:retrieval_scope")
        return
    fields = {"tool_name", "required_turns", "metadata_filter", "file_search_store_names"}
    if scope.keys() - fields or None in scope.values():
        conflicts.add("invalid:retrieval_scope")
    elif fields - scope.keys():
        missing.update("trajectory.retrieval_scope." + key for key in fields - scope.keys())
    else:
        try:
            _parse_retrieval_scope(scope)
        except ValueError:
            conflicts.add("invalid:retrieval_scope")


def inspect_inputs(root: str, intent: RagIntent, references: tuple[str, ...]) -> tuple[RagInputs, dict[str, Bundle]]:
    """Hash exactly the bytes being evaluated and never combine unrelated directories."""
    base = Path(root).resolve()
    digest = hashlib.sha256(repr(("solo-rag-v1", intent, 0.85, _MAX_FILE, _MAX_TOTAL, _MAX_FILES)).encode())
    missing: set[str] = set()
    conflicts: set[str] = set()
    paths: list[str] = []
    groups: dict[str, Bundle] = {}
    if not intent.checks and not references:
        return RagInputs((), (), (), digest.hexdigest()), {}
    try:
        candidates = list(references) or _discover(base)
        if len(candidates) > _MAX_FILES:
            raise ValueError("invalid:limit")
        paths = sorted({_local(base, name).relative_to(base).as_posix() for name in candidates})
        digest.update(json.dumps(paths).encode())
        groups = _read(base, paths, missing, digest)
        for folder, group in (groups or {".": {}}).items():
            gaps: set[str] = set()
            if "cases" in group:
                _benchmark_gaps(group["cases"], intent, gaps, conflicts)
            elif set(intent.required) - {"retrieval_scope"} and not missing:
                gaps.add("cases.json")
            _scope_gaps(group, intent, gaps, conflicts)
            prefix = folder + "/" if len(groups) > 1 else ""
            missing.update(prefix + key for key in gaps)
    except (ValueError, OSError, RuntimeError) as exc:
        code = str(exc)
        conflicts.add(code if code.startswith("invalid:") or code == "choose_bundle" else "invalid:fixture")
    digest.update(repr((sorted(missing), sorted(conflicts))).encode())
    return RagInputs(tuple(paths), tuple(sorted(missing)), tuple(sorted(conflicts)), digest.hexdigest()), groups


def resolve_solo_rag_inputs(root: str, intent: RagIntent, references: tuple[str, ...]) -> RagInputs:
    return inspect_inputs(root, intent, references)[0]
