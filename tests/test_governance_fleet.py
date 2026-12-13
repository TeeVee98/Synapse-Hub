# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
from pathlib import Path
import json
import pytest
from tools.core.policy_pack import resolve_policy_pack
from tools.core.gates.base import load_synapse_config
from tools.lint.lint_policy import read_config
from tools.core.sync_schemas import validate_config_conformance
import hashlib


def provision(root, index):
    template = Path("examples/governance")
    assert (template / "company.json").is_file()
    root.mkdir()
    raw = (template / "company.json").read_bytes()
    (root / "company.json").write_bytes(raw)
    child = json.loads((template / "synapse.config.json").read_text())
    child["flaky_ci"]["owner"] = f"team-{index % 5}"
    child["quality_gates"]["mutation_min_score"] = 85 + index % 16
    path = root / "synapse.config.json"
    path.write_text(json.dumps(child))
    return path, hashlib.sha256(hashlib.sha256(raw).hexdigest().encode()).hexdigest()


def test_positive_fleet(tmp_path):
    scopes = set()
    pins = set()
    for i in range(20):
        path, pin = provision(tmp_path / str(i), i)
        cfg, receipt = resolve_policy_pack(path.parent, path, pin)
        pins.add(receipt.digest)
        scopes.add(cfg["flaky_ci"]["owner"])
        assert receipt.floor == 85 + i % 16
        assert not validate_config_conformance(cfg, {})
        assert cfg == read_config(path.parent) == load_synapse_config(str(path.parent))
    assert len(scopes) == 5 and len(pins) == 1


def test_negative_drift(tmp_path):
    path, pin = provision(tmp_path / "bad", 0)
    path.write_text(path.read_text().replace("85", "84"))
    with pytest.raises(ValueError):
        resolve_policy_pack(path.parent, path, pin)


def test_boundary_example():
    root = Path("examples/governance")
    assert (root / "synapse.config.json").is_file()
    cfg, receipt = resolve_policy_pack(root, root / "synapse.config.json")
    assert receipt.floor == 90 and cfg["flaky_ci"]["mode"] == "observe"


def test_resilience_rollback(tmp_path):
    path, pin = provision(tmp_path / "pilot", 15)
    pack = path.parent / "company.json"
    old = pack.read_bytes()
    payload = json.loads(old)
    payload["pack_version"] = "v2"
    pack.write_text(json.dumps(payload))
    with pytest.raises(ValueError):
        resolve_policy_pack(path.parent, path, pin)
    new = resolve_policy_pack(path.parent, path)[1].digest
    assert resolve_policy_pack(path.parent, path, new)[1].verified
    pack.write_bytes(old)
    assert resolve_policy_pack(path.parent, path, pin)[1].verified
