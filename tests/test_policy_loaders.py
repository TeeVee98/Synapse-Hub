# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
import json
import pytest
from test_policy_pack import company

from tools.core.gates.base import load_synapse_config
from tools.lint.lint_policy import read_config


def both(root, path=None):
    return load_synapse_config(str(root), config_path=str(path) if path else None), read_config(root, path)


def test_positive_pair(tmp_path):
    company(tmp_path)
    a, b = both(tmp_path)
    assert a == b and "extends" not in b
    assert a["quality_gates"]["mutation_min_score"] == 85


def test_negative_missing(tmp_path, monkeypatch):
    child, pin = company(tmp_path)
    monkeypatch.setenv("SYNAPSE_REQUIRED_POLICY_SHA256", pin)
    child.write_text("{}")
    for fn in (load_synapse_config, read_config):
        with pytest.raises(ValueError):
            fn(tmp_path)


def test_boundary_legacy(tmp_path):
    assert both(tmp_path) == ({}, {})
    (tmp_path / ".synapse.json").write_text('{"version":"legacy"}')
    assert both(tmp_path) == ({}, {"version": "legacy"})


def test_cli_override(tmp_path):
    child, _ = company(tmp_path)
    path = child.rename(tmp_path / "custom.json")
    a, b = both(tmp_path, path)
    assert a == b and a["infer_linter"]["enabled"]
    path.write_text(json.dumps({"extends": "missing"}))
    with pytest.raises(ValueError):
        read_config(tmp_path, path)


def test_config_snapshot_is_scoped(tmp_path):
    from tools.core.gates.base import ACTIVE_CONFIG

    other = tmp_path / "other"
    other.mkdir()
    path, _ = company(tmp_path)
    token = ACTIVE_CONFIG.set((str(tmp_path.resolve()), {"version": "snapshot"}))
    try:
        assert load_synapse_config(str(tmp_path)) == {"version": "snapshot"}
        assert load_synapse_config(str(other)) == {}
        assert load_synapse_config(str(tmp_path), str(path))["version"] == "1"
    finally:
        ACTIVE_CONFIG.reset(token)
