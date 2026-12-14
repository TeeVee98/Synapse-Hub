# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
import json
import hashlib
from pathlib import Path
import pytest


def company(root, **fields):
    q = json.loads(Path("synapse.config.json").read_text())["quality_gates"]
    q["mutation_min_score"] = 85
    pack = root / "company.json"
    pack.write_text(
        json.dumps(
            {
                "pack_version": "v1",
                "quality_gates": q,
                "infer_linter": {"enabled": True, "custom_assertion_patterns": ["done"]},
            }
        )
    )
    child = root / "synapse.config.json"
    child.write_text(json.dumps({"extends": "./company.json", "version": "1", **fields}))
    return child, hashlib.sha256(hashlib.sha256(pack.read_bytes()).hexdigest().encode()).hexdigest()


def resolve(root, pin=None):
    from tools.core import policy_pack

    return policy_pack.resolve_policy_pack(root, root / "synapse.config.json", pin)


def test_positive_verified(tmp_path):
    child, pin = company(tmp_path, quality_gates={"mutation_min_score": 90})
    cfg, r = resolve(tmp_path, pin)
    assert r.verified and r.digest == pin and r.floor == 90
    assert cfg["quality_gates"]["gates"]["gate_1_bom_check"] is True
    assert r.sources["quality_gates.mutation_min_score"] == child.name
    assert "extends" not in cfg and not resolve(tmp_path)[1].verified


@pytest.mark.parametrize(
    "fields",
    [{"quality_gates": {"mutation_min_score": v}} for v in [84, 101, False, None, "90"]]
    + [
        {"infer_linter": {"exclude_paths": ["tests"]}},
        {"quality_gates": {"gates": {"gate_1_bom_check": False}}},
        {"quality_gates": {"allow_empty_mutations": True}},
        {"extends": None},
        {"extends": "../external"},
        {"extends": "https://invalid.example/a"},
        {"extends": "/abs"},
        {"extends": "synapse.config.json"},
        {"extends": "missing"},
        {"infer_linter": None},
    ],
)
def test_negative_weakening(tmp_path, fields):
    company(tmp_path, **fields)
    with pytest.raises(ValueError):
        resolve(tmp_path)


@pytest.mark.parametrize("depth", [1, 4, 5])
def test_boundary_chain(tmp_path, depth):
    child, _ = company(tmp_path)
    prev = "company.json"
    for i in range(1, depth):
        path = tmp_path / f"p{i}"
        path.write_text(json.dumps({"pack_version": str(i), "extends": prev}))
        prev = path.name
    child.write_text(json.dumps({"version": "1", "extends": prev}))
    if depth == 5:
        with pytest.raises(ValueError):
            resolve(tmp_path)
    else:
        assert resolve(tmp_path)[1].floor == 85


def test_resilience_size_duplicate_symlink(tmp_path, linked_path):
    root = tmp_path / "repo"
    root.mkdir()
    child, pin = company(root)
    child.write_bytes(child.read_bytes().ljust(262144))
    assert resolve(root, pin)[1].verified
    child.write_bytes(child.read_bytes() + b" ")
    with pytest.raises(ValueError):
        resolve(root)
    child.write_text('{"extends":"company.json","version":"1","version":"2"}')
    with pytest.raises(ValueError):
        resolve(root)
    child, _ = company(root)
    pack = root / "company.json"
    ext_dir = tmp_path / "outside_dir"
    ext_dir.mkdir()
    outer = pack.rename(ext_dir / "company.json")
    alias = linked_path(outer, root / "ext")
    child.write_text(json.dumps({"version": "1", "extends": alias.relative_to(root).as_posix()}))
    with pytest.raises(ValueError):
        resolve(root)


def test_cli_required_digest(tmp_path):
    company(tmp_path)
    with pytest.raises(ValueError):
        resolve(tmp_path, "0" * 64)


@pytest.mark.parametrize("field", ["test_cmd", "mode"])
def test_negative_protected_execution_settings(tmp_path, field):
    _, pin = company(tmp_path, **{field: "unexpected"})
    with pytest.raises(ValueError):
        resolve(tmp_path, pin)


def test_lint_compiler_is_independent():
    from tools.lint import lint_policy

    assert lint_policy.compile_policy.__module__ == "tools.lint.lint_rules"


@pytest.mark.parametrize(
    "rules",
    [
        {"strict": True},
        {"enabled": 1},
        {"enabled": True, "strict": None},
        {"enabled": True, "ignore_rules": {"../tests": []}},
        {"enabled": True, "overrides": [{"directory": "/tmp"}]},
        {"enabled": True, "overrides": [{"directory": "foo:bar"}]},
        {"enabled": True, "custom_assertion_patterns": ["x" * 129]},
        {"enabled": True, "custom_assertion_patterns": ["*"]},
        {"enabled": True, "custom_assertion_patterns": ["done"] * 129},
        {"enabled": True, "format": "csv"},
        {"enabled": True, "unknown": []},
        {"enabled": True, "ignore_rules": {"a": ["UNKNOWN"]}},
        {"enabled": True, "overrides": None},
        {"enabled": True, "disabled_rules": [None]},
    ],
)
def test_invalid_parent_lint(tmp_path, rules):
    company(tmp_path)
    pack = tmp_path / "company.json"
    pack.write_text(json.dumps({**json.loads(pack.read_text()), "infer_linter": rules}))
    with pytest.raises(ValueError):
        resolve(tmp_path)


def test_scoped_pack_rule(tmp_path):
    from tools.lint.lint_policy import compile_policy
    from dataclasses import FrozenInstanceError

    company(tmp_path)
    pack = tmp_path / "company.json"
    rules = {"enabled": True, "overrides": [{"directory": "tests", "ignore_rules": ["SWALLOWED_EXCEPTION"]}]}
    pack.write_text(json.dumps({**json.loads(pack.read_text()), "infer_linter": rules}))
    cfg, receipt = resolve(tmp_path)
    policy = compile_policy(tmp_path, cfg["infer_linter"])
    rule = policy.for_file(tmp_path / "tests/a.py")
    assert rule.ignored == {"SWALLOWED_EXCEPTION"}
    for obj, field in [(receipt, "floor"), (rule, "patterns"), (policy, "root")]:
        with pytest.raises(FrozenInstanceError):
            setattr(obj, field, None)


def test_reject_unknown_disabled_rule(tmp_path):
    company(tmp_path)
    pack = tmp_path / "company.json"
    cfg = json.loads(pack.read_text())
    cfg["infer_linter"]["disabled_rules"] = ["UNRECOGNIZED_RULE"]
    pack.write_text(json.dumps(cfg))
    with pytest.raises(ValueError):
        resolve(tmp_path)


def test_cycle_is_rejected_on_first_revisit(tmp_path, monkeypatch):
    from tools.core import policy_pack as policy

    company(tmp_path, extends="synapse.config.json")
    read = policy._read
    seen = set()

    def once(path, root):
        assert path not in seen
        seen.add(path)
        return read(path, root)

    monkeypatch.setattr(policy, "_read", once)
    with pytest.raises(ValueError, match="cycle"):
        resolve(tmp_path)


def test_external_pack_rejected_before_read(tmp_path, linked_path):
    root = tmp_path / "child"
    root.mkdir()
    child, _ = company(root)
    ext_dir = tmp_path / "outside_dir"
    ext_dir.mkdir()
    external = (root / "company.json").rename(ext_dir / "outside.json")
    alias = linked_path(external, root / "ext")
    child.write_text(json.dumps({"version": "1", "extends": alias.relative_to(root).as_posix()}))
    with pytest.raises(ValueError, match="external"):
        resolve(root)
    for ref in [str(external), "sub/../outside.json", "company:pack"]:
        child.write_text(json.dumps({"version": "1", "extends": ref}))
        with pytest.raises(ValueError, match="Invalid extends path"):
            resolve(root)


def test_oversized_config_is_bounded_before_selection(tmp_path):
    from tools.core.policy_pack import MAX_BYTES, selected_policy

    child, _ = company(tmp_path)
    child.write_bytes(b" " * MAX_BYTES + child.read_bytes() + b"!")
    with pytest.raises(ValueError, match="256 KiB"):
        selected_policy(tmp_path, child)
