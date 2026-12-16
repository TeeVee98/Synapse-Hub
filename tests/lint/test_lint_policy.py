# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
import pytest

from tools.lint import lint_policy


def test_positive_scope(tmp_path):
    policy = lint_policy.compile_policy(tmp_path, {
        "custom_assertion_patterns": ["invoice.check*"],
        "ignore_rules": {"tests\\mock": ["HARD_DELAY_ANTI_PATTERN"]},
        "overrides": [{"directory": "tests", "custom_assertion_patterns": ["receiptOk"]}],
    })
    scoped = policy.for_file(tmp_path / "tests/mock/order.py")
    assert scoped.patterns == ("invoice.check*", "receiptOk")
    assert scoped.ignored == {"HARD_DELAY_ANTI_PATTERN"}
    assert not policy.for_file(tmp_path / "tests/mocked/order.py").ignored
    assert policy.for_file(tmp_path / "other.py").patterns == ("invoice.check*",)


@pytest.mark.parametrize("cfg", [
    None, {"custom_assertion_patterns": None}, {"custom_assertion_patterns": ["*"]},
    {"custom_assertion_patterns": ["(a+)+"]}, {"custom_assertion_patterns": ["a" * 129]},
    {"custom_assertion_patterns": ["ok"] * 129}, {"ignore_rules": {"tests": ["UNKNOWN"]}},
    {"overrides": [None]}, {"overrides": [{"directory": "/tmp"}]},
    {"ignore_rules": {"tests//mock": [], "tests/mock": []}},
    {"ignore_rules": {"../helpers": []}}, {"ignore_rules": {"C:\\tests": []}},
    {"overrides": [{"directory": "tests", "typo": []}]},
])
def test_negative_invalid_config(tmp_path, cfg):
    with pytest.raises(ValueError):
        lint_policy.compile_policy(tmp_path, cfg)


def test_boundary_links(tmp_path, linked_path):
    root = tmp_path / "repo"
    root.mkdir()
    linked_path(tmp_path, root / "outside")
    policy = lint_policy.compile_policy(root, {"custom_assertion_patterns": ["a"*128]})
    assert len(policy.for_file(root / "x.py").patterns[0]) == 128
    with pytest.raises(ValueError):
        policy.for_file(root / "outside/x.py")


def test_cli_explicit_config(tmp_path):
    config = tmp_path / "synapse.config.json"
    config.write_text('{"infer_linter":{"custom_assertion_patterns":["done"]}}')
    assert lint_policy.read_config(tmp_path)["infer_linter"]["custom_assertion_patterns"] == ["done"]
    with pytest.raises(ValueError):
        lint_policy.read_config(tmp_path, tmp_path / "missing")
    config.write_text("null")
    with pytest.raises(ValueError):
        lint_policy.read_config(tmp_path)

def test_resolve_immutable_and_boundary(tmp_path):
    from dataclasses import FrozenInstanceError
    scoped = lint_policy.resolve_policy(tmp_path, tmp_path / "sub/a.ts",
                                        {"infer_linter": {"ignore_rules": {"sub": ["SWALLOWED_EXCEPTION"]}}})
    assert scoped.ignored == {"SWALLOWED_EXCEPTION"}
    with pytest.raises(FrozenInstanceError):
        scoped.patterns = ()
    with pytest.raises(FrozenInstanceError):
        lint_policy.compile_policy(tmp_path, {}).root = tmp_path
    with pytest.raises(ValueError):
        lint_policy.compile_policy(tmp_path, {"overrides": None})
    with pytest.raises(ValueError):
        lint_policy.compile_policy(tmp_path, {"ignore_rules": None})


def test_python_accepts_native_rule_in_shared_project(tmp_path):
    cfg = {"ignore_rules": {"tests": ["CLEAN_POM_VIOLATION"]}}
    assert lint_policy.compile_policy(tmp_path, cfg).for_file(tmp_path / "tests/a.ts").ignored == {"CLEAN_POM_VIOLATION"}
