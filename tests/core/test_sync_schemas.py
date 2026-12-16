# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Unit Test Suite for Schema Synchronizer (tools.hub.sync_schemas)
------------------------------------------------------------------
Validates JSON schema validation, codegen for Python/TS, and drift detection.
"""

import os
import sys
import unittest

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from tools.core import sync_schemas


class TestSyncSchemas(unittest.TestCase):
    def test_validate_config_conformance_valid(self):
        valid_cfg = {
            "version": "4.7.3",
            "quality_gates": {
                "mutation_min_score": 90,
                "gates": {
                    "gate_1_bom_check": True,
                    "gate_2_path_portability": True,
                    "gate_3_clean_pom": True,
                    "gate_4_ai_docs_lint": True,
                    "gate_5_cleanup_blacklist": True,
                    "gate_6_credential_security": True,
                    "gate_7_infer_linter": True,
                    "gate_8_micro_mutator": True,
                    "gate_9_skill_collision": True,
                    "gate_10_performance_sla": True,
                }
            }
        }
        errors = sync_schemas.validate_config_conformance(valid_cfg, {})
        self.assertEqual(len(errors), 0)

    def test_validate_config_conformance_missing_fields(self):
        invalid_cfg = {
            "version": "4.7.3",
            "quality_gates": {}
        }
        errors = sync_schemas.validate_config_conformance(invalid_cfg, {})
        self.assertGreaterEqual(len(errors), 1)
        self.assertTrue(any("mutation_min_score" in e for e in errors))

    def test_generate_python_models_contains_expected_classes(self):
        py_code = sync_schemas.generate_python_models({})
        self.assertIn("class QualityGatesDict(TypedDict):", py_code)
        self.assertIn("class QualityGateConfig(TypedDict):", py_code)
        self.assertIn("class SynapseConfig(TypedDict, total=False):", py_code)

    def test_generate_typescript_declarations_contains_expected_interfaces(self):
        ts_code = sync_schemas.generate_typescript_declarations({})
        self.assertIn("export interface QualityGatesMap {", ts_code)
        self.assertIn("export interface QualityGateConfig {", ts_code)
        self.assertIn("export interface SynapseConfig {", ts_code)

    def test_sync_all_check_only_passes_on_repo(self):
        ret = sync_schemas.sync_all(check_only=True)
        self.assertEqual(ret, 0)


if __name__ == "__main__":
    unittest.main()

def test_positive_policy_schema():
    fields = sync_schemas.load_json(sync_schemas.SCHEMA_PATH)["properties"]["infer_linter"]["properties"]
    assert fields["custom_assertion_patterns"]["items"]["maxLength"] == 128
    assert fields["ignore_rules"]["additionalProperties"]["type"] == "array"


def test_negative_policy_override_requires_directory():
    fields = sync_schemas.load_json(sync_schemas.SCHEMA_PATH)["properties"]["infer_linter"]["properties"]
    assert fields["overrides"]["items"]["required"] == ["directory"]
    assert fields["overrides"]["items"]["additionalProperties"] is False


def test_boundary_config_has_no_active_overrides():
    config = sync_schemas.load_json(sync_schemas.CONFIG_PATH)["infer_linter"]
    assert config["overrides"] == [] and config["ignore_rules"] == {}
    assert config["custom_assertion_patterns"] == []


def test_cli_config_legacy_compatible():
    schema = sync_schemas.load_json(sync_schemas.SCHEMA_PATH)["properties"]["infer_linter"]
    assert schema["required"] == ["enabled"]
    assert schema["properties"]["overrides"]["type"] == "array"


def test_generated_policy_types_cover_each_scope():
    python_types = sync_schemas.generate_python_models({})
    ts_types = sync_schemas.generate_typescript_declarations({})
    assert "ignore_rules: dict[str, List[str]]" in python_types
    assert "overrides: List[LintOverride]" in python_types
    assert "custom_assertion_patterns?: string[]" in ts_types
    assert "ignore_rules?: Record<string, string[]>" in ts_types
    assert "overrides?: LintOverride[]" in ts_types


def test_directory_is_the_only_required_override_key():
    from tools.core.models.config_model import LintOverride
    assert LintOverride.__required_keys__ == {"directory"}
    assert LintOverride.__optional_keys__ == {"custom_assertion_patterns", "ignore_rules"}
