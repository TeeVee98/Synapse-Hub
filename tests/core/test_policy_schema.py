# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
import json
from pathlib import Path
from tools.core import sync_schemas as sync

schema = json.loads(Path(sync.SCHEMA_PATH).read_text())


class TestPolicySchema:
    def test_positive_child(self):
        assert schema["properties"].get("extends", {}).get("minLength") == 1
        assert schema["if"]["required"] == ["extends"]

    def test_negative_standalone(self):
        assert "quality_gates" in schema.get("else", {}).get("required", [])
        assert set(schema["else"]["properties"]["quality_gates"]["required"]) == {"mutation_min_score", "gates"}

    def test_boundary_pack(self):
        pack = schema.get("definitions", {}).get("policyPack", {})
        assert pack.get("additionalProperties") is False
        assert set(pack["properties"]) == {"pack_version", "extends", "infer_linter", "quality_gates"}

    def test_cli_modes(self):
        opts = schema["properties"].get("flaky_ci", {}).get("properties", {})
        assert opts.get("mode", {}).get("enum") == ["off", "observe", "enforce"]
        assert opts["tracker"]["enum"] == ["jira", "github"]


def test_positive_generated():
    assert "class PolicyChild(" in sync.generate_python_models(schema)
    assert "interface PolicyChild " in sync.generate_typescript_declarations(schema)


def test_negative_effective():
    assert sync.validate_config_conformance({"version": "1", "extends": "company.json"}, schema)
    cfg = json.loads(Path(sync.CONFIG_PATH).read_text())
    cfg["quality_gates"]["mutation_min_score"] = True
    assert sync.validate_config_conformance(cfg, schema)


def test_boundary_gate11():
    assert "gate_11_token_reduction?: boolean" in Path(sync.TS_TYPES_FILE).read_text()


def test_cli_generated_inputs():
    assert "flaky_ci: FlakyCI" in Path(sync.PY_MODEL_FILE).read_text()
    assert "extends: string" in Path(sync.TS_TYPES_FILE).read_text()


def test_optional_configuration_keys():
    from tools.core.models.config_model import EffectiveGates, FlakyCI, PolicyChild, PolicyOverrides

    assert EffectiveGates.__optional_keys__ == {"gate_11_token_reduction"}
    assert FlakyCI.__optional_keys__ == {"owner", "tracker", "mode"}
    assert PolicyOverrides.__optional_keys__ == {"gates", "mutation_min_score"}
    assert PolicyChild.__required_keys__ == {"extends", "version"}


def test_boundary_effective_mappings():
    cfg = json.loads(Path(sync.CONFIG_PATH).read_text())
    q = cfg["quality_gates"]
    q["mutation_min_score"] = 0
    assert sync.validate_config_conformance(cfg, schema) == []
    q["gates"]["gate_11_token_reduction"] = 1
    assert sync.validate_config_conformance(cfg, schema)
    q["gates"] = None
    assert "gates must be an object" in sync.validate_config_conformance(cfg, schema)
    cfg["quality_gates"] = []
    assert "quality_gates must be an object" in sync.validate_config_conformance(cfg, schema)
