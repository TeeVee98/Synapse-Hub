# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Bounded local policy inheritance for protected CI and standalone clients."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
from typing import Any

PIN = "SYNAPSE_REQUIRED_POLICY_SHA256"
MAX_BYTES = 256 * 1024
GATES = """gate_1_bom_check gate_2_path_portability gate_3_clean_pom gate_4_ai_docs_lint
gate_5_cleanup_blacklist gate_6_credential_security gate_7_infer_linter gate_8_micro_mutator
gate_9_skill_collision gate_10_performance_sla gate_11_token_reduction""".split()


@dataclass(frozen=True)
class PolicyReceipt:
    digest: str
    version: str
    verified: bool
    floor: float
    sources: dict[str, str]


def _object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return data


def _number(value: str) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Non-finite number")
    return result


def _read(path: Path, root: Path) -> tuple[dict[str, Any], str]:
    try:
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError("Missing or external policy file")
        with path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Policy exceeds 256 KiB")
        data = json.loads(raw.decode("utf8"), object_pairs_hook=_object, parse_float=_number, parse_constant=_number)
    except (OSError, RecursionError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Unreadable policy file") from exc
    if not isinstance(data, dict):
        raise ValueError("Expected configuration object")
    return data, hashlib.sha256(raw).hexdigest()


def _chain(root: Path, child: Path) -> list[tuple[str, dict[str, Any], str]]:
    layers = []
    seen: set[Path] = set()
    path = child
    while True:
        try:
            path = path.resolve()
        except (RuntimeError, OSError) as exc:
            raise ValueError("Invalid policy path") from exc
        if path in seen:
            raise ValueError("Policy cycle")
        if len(seen) > 4:
            raise ValueError("Policy depth exceeded")
        seen.add(path)
        data, digest = _read(path, root)
        layers.append((path.relative_to(root).as_posix(), data, digest))
        if "extends" not in data:
            return layers[::-1]
        ref = data["extends"]
        if (
            not isinstance(ref, str)
            or not ref.strip()
            or any(c in ref for c in (":", "\\", "\x00"))
            or ref.startswith("/")
            or ".." in ref.split("/")
        ):
            raise ValueError("Invalid extends path")
        path = path.parent / ref


def _lint_rules(rules: dict[str, Any]) -> None:
    from tools.lint.lint_rules import RULES, compile_policy

    if not isinstance(rules, dict) or set(rules) - {
        "enabled",
        "strict",
        "format",
        "exclude_paths",
        "disabled_rules",
        "custom_assertion_patterns",
        "ignore_rules",
        "overrides",
    }:
        raise ValueError("Invalid infer_linter")
    if (
        type(rules.get("enabled")) is not bool
        or type(rules.get("strict", False)) is not bool
        or rules.get("format", "text") not in ("text", "json", "junit")
    ):
        raise ValueError("Invalid lint options")
    compile_policy(Path.cwd(), rules)
    if any(rule.upper() not in RULES for rule in rules.get("disabled_rules", [])):
        raise ValueError("Unknown disabled rule")


def resolve_policy_pack(root: Path, child: Path, pin: str | None = None) -> tuple[dict[str, Any], PolicyReceipt]:
    layers = _chain(root.resolve(), child)
    if len(layers) < 2:
        raise ValueError("Missing required extends")
    digest = hashlib.sha256("\n".join(row[2] for row in layers[:-1]).encode()).hexdigest()
    if pin is not None and pin != digest:
        raise ValueError("Policy digest mismatch")
    gates: dict[str, bool] = {}
    sources: dict[str, str] = {}
    floor = 80.0
    lint: dict[str, Any] = {}
    for index, (name, data, _) in enumerate(layers):
        parent = index < len(layers) - 1
        version = data.get("pack_version" if parent else "version")
        if not isinstance(version, str) or not version.strip():
            raise ValueError(f"Missing version in {name}")
        if parent and set(data) - {"pack_version", "extends", "quality_gates", "infer_linter"}:
            raise ValueError(f"Forbidden pack setting in {name}")
        q = data.get("quality_gates", {})
        if (
            not isinstance(q, dict)
            or set(q) - {"gates", "mutation_min_score"}
            or not isinstance(q.get("gates", {}), dict)
        ):
            raise ValueError(f"Invalid quality_gates in {name}")
        if "mutation_min_score" in q:
            score = q["mutation_min_score"]
            if type(score) not in (int, float) or not floor <= score <= 100:
                raise ValueError(f"Invalid quality_gates.mutation_min_score in {name}")
            floor = float(score)
            sources["quality_gates.mutation_min_score"] = name
        for key, value in q.get("gates", {}).items():
            if key not in GATES or type(value) is not bool or (not value and gates.get(key, True)):
                raise ValueError(f"Invalid gate override in {name}")
            gates[key] = value
            sources["quality_gates.gates." + key] = name
        if "infer_linter" in data:
            rules = data["infer_linter"]
            _lint_rules(rules)
            if (lint or not parent) and lint != rules:
                raise ValueError(f"Locked infer_linter in {name}")
            lint = rules
            sources.setdefault("infer_linter", name)
    if not set(GATES[:-1]).issubset(gates) or "quality_gates.mutation_min_score" not in sources:
        raise ValueError("Incomplete effective policy")
    result = dict(layers[-1][1])
    if pin is not None and {"mode", "test_cmd"} & result.keys():
        raise ValueError("Protected configuration cannot select execution settings")
    result.pop("extends")
    result["quality_gates"] = {"mutation_min_score": floor, "gates": gates}
    if lint:
        result["infer_linter"] = lint
    return result, PolicyReceipt(digest, layers[-2][1]["pack_version"], pin is not None, floor, sources)


def selected_policy(root: Path, path: Path) -> tuple[dict[str, Any], PolicyReceipt] | None:
    pin = os.environ.get(PIN)
    if pin is None:
        try:
            with path.open("rb") as stream:
                raw = stream.read(MAX_BYTES + 1)
        except OSError:
            return None
        if len(raw) > MAX_BYTES:
            raise ValueError("Configuration exceeds 256 KiB")
        try:
            data = json.loads(raw.decode("utf8"))
        except (ValueError, RecursionError) as exc:
            if b"extends" in raw:
                raise ValueError("Malformed policy configuration") from exc
            return None
        if not isinstance(data, dict) or "extends" not in data:
            return None
    return resolve_policy_pack(root, path, pin)
