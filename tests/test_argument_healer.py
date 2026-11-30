# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

import json
from importlib.util import find_spec

import pytest

from tools.runtime.meta_tool_engine import MetaToolEngine


@pytest.fixture
def healer():
    assert find_spec("tools.runtime.argument_healer"), "Schema-driven argument healing is required"
    from tools.runtime import argument_healer
    return argument_healer


def test_positive_schema_coercion_and_idempotence(healer):
    schema = {
        "mode": {"choices": ["fast", "full"]}, "count": {"type": "integer"},
        "items": {"type": "array"}, "active": {"type": "boolean"},
        "literal": {"const": False}, "nullable": {"anyOf": [{"type": "null"}, {"const": 5}]},
        "payload": {"type": "object"}, "fraction": {"type": "number"},
        "alias": {"anyOf": [{"const": "red"}, {"const": "blue"}]},
    }
    raw = dict(mode=" :`fast`: ", count="23", items="[1]", active="false",
               literal="true", nullable="null", payload='{"n":1}', fraction="2.5", alias='"red"')
    result = healer.heal_encoded_arguments(raw, schema)
    assert result.arguments == dict(mode="fast", count=23, items=[1], active=False,
                                    literal="true", nullable=None, payload={"n": 1}, fraction=2.5, alias="red")
    assert result.healed and set(result.healed_fields) == set(raw) - {"literal"}
    assert "mode" in result.debris_stripped_fields
    assert raw["count"] == "23"
    again = healer.heal_encoded_arguments(result.arguments, schema)
    assert again.arguments == result.arguments
    assert (again.healed, again.healed_fields, again.debris_stripped_fields) == (False, (), ())


@pytest.mark.parametrize(("spec", "value"), [
    ({"type": "integer"}, "true"), ({"const": 1}, "true"), ({"type": "number"}, "NaN"),
    ({"type": "array"}, "["), ({"enum": ["valid"]}, "`other`"),
    ({"type": "string"}, ' "free text": '), ({}, "null"),
    ({"anyOf": [{"type": "string"}, {"type": "number"}]}, "10"),
])
def test_negative_preserves_unmatched_or_already_valid_arguments(healer, spec, value):
    result = healer.heal_encoded_arguments({"x": value, "unknown": " true "}, {"x": spec})
    assert not result.healed
    assert result.arguments == {"x": value, "unknown": " true "}


@pytest.mark.parametrize("raw", [None, [], {}, 0])
def test_boundary_empty_arguments(healer, raw):
    result = healer.heal_encoded_arguments(raw, {})
    assert result.arguments == {} and not result.healed


def test_meta_tool_cli_serialization(tmp_path):
    script = tmp_path / "echo.py"
    script.write_text("import json, sys\nprint(json.dumps(sys.argv[1:]))\n", encoding="utf-8")
    engine = MetaToolEngine(str(tmp_path))
    engine._tools_catalog["echo"] = {"path": str(script), "args": {
        "--verbose": {"type": "boolean"}, "--mode": {"choices": ["fast"]}}}
    response = engine.execute_tool("echo", {"--verbose": "false", "--mode": "`fast`"}, False)
    assert response["status"] == "SUCCESS"
    assert json.loads(response["stdout"]) == ["--mode", "fast"]
