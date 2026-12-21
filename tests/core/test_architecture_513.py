# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Contracts for per-skill context budgets and aggregate priority pruning."""
import json
import sys

import pytest

from tools.core import rules_router as router
from tools.core import token_estimator as estimator


@pytest.fixture
def profile(tmp_path, monkeypatch):
    sizes = {}
    for name, count in (("required", 10), ("extra", 120), ("small", 5)):
        skill = tmp_path / ".agents" / "skills" / name / "SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("test skill workflow " * count, encoding="utf-8")
        sizes[name] = estimator.count_file_tokens(str(skill))
    monkeypatch.setattr(router, "_find_repo_root", lambda: str(tmp_path))
    monkeypatch.setitem(router.TASK_TYPE_CONFIGS, "locator", {
        "primary_skills": ["required"], "secondary_skills": ["extra", "small"],
        "default_token_cap": 100000,
    })
    return sizes


def test_positive_budget_and_aggregate_pruning(tmp_path, profile):
    result = router.route_rules(str(tmp_path), task_type="locator", skill_token_cap=profile["required"])
    assert result["recommended_skills"] == ["required", "small"]
    assert result["pruned_skills"] == ["extra"]
    assert result["skill_token_cap"] == profile["required"]
    assert result["skill_context"] == {
        name: {"body_tokens": size, "source": "file", "decision": "skill_cap" if name == "extra" else "selected"}
        for name, size in profile.items()
    }
    floor = result["token_metrics"]["hard_floor_tokens"]
    assert result["token_metrics"]["estimated_hydration_tokens"] == floor + profile["small"]
    tight = router.route_rules(str(tmp_path), task_type="locator", skill_token_cap=profile["required"], token_cap=floor)
    assert tight["recommended_skills"] == ["required"]
    assert tight["pruned_skills"] == ["extra", "small"]
    assert tight["skill_context"]["small"]["decision"] == "total_cap"
    assert tight["token_metrics"]["pruned_items_count"] == 2


@pytest.mark.parametrize("cap", [True, False, 0, -1, 1.5, "6"])
def test_negative_invalid_skill_cap(tmp_path, cap):
    with pytest.raises(router.TokenCapExceededError, match="positive integer") as error:
        router.route_rules(str(tmp_path), skill_token_cap=cap)
    assert error.value.item_type == "skill_cap_validation"


@pytest.mark.parametrize("partial", [True, False])
def test_negative_mandatory_skill_never_silently_dropped(tmp_path, profile, partial):
    limit = profile["required"] - 1
    with pytest.raises(router.TokenCapExceededError, match="required") as error:
        router.route_rules(str(tmp_path), task_type="locator", skill_token_cap=limit, allow_partial=partial)
    assert error.value.required_tokens == profile["required"]
    assert error.value.token_cap == limit
    assert error.value.item_type == "mandatory_skill"


def test_boundary_empty_and_uncapped(tmp_path, profile):
    empty = router.route_rules(str(tmp_path), skill_token_cap=1)
    assert empty["skill_context"] == {} and empty["pruned_skills"] == []
    assert empty["token_metrics"]["tokens_saved"] == 0
    result = router.route_rules(str(tmp_path), task_type="locator")
    assert result["skill_token_cap"] is None
    assert result["recommended_skills"] == list(profile)
    assert all(item["decision"] == "selected" for item in result["skill_context"].values())
    assert result["token_metrics"]["estimated_hydration_tokens"] == (
        result["token_metrics"]["core_rule_tokens"] + sum(profile.values())
    )


def test_boundary_virtual_body(tmp_path, profile, monkeypatch):
    monkeypatch.setitem(router.TASK_TYPE_CONFIGS["locator"], "secondary_skills", ["missing"])
    result = router.route_rules(str(tmp_path), task_type="locator", skill_token_cap=1199)
    assert result["skill_context"]["missing"] == {
        "body_tokens": 1200, "source": "estimate", "decision": "skill_cap",
    }


def test_cli_budget_json(tmp_path, profile, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", [
        "rules_router.py", str(tmp_path), "--task-type", "locator", "--json",
        "--skill-token-cap", str(profile["required"]),
    ])
    router.main()
    report = json.loads(capsys.readouterr().out)
    assert report["recommended_skills"] == ["required", "small"]
    assert report["skill_context"]["extra"]["decision"] == "skill_cap"
