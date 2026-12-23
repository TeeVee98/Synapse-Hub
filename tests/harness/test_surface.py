# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-36 contract tests for editable HarnessSurface, SurfaceSpec, and immutable core guards."""
from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from tools.harness.surface import (
    IMMUTABLE_CORE_PATHS,
    HarnessSurface,
    SurfaceSpec,
    SurfaceViolationError,
    diversity,
    read_surface,
    validate_surface,
    write_surface,
)

_AGENTS_BASE = (
    "## 0. PRECEDENCE\nKeep rules.\n\n"
    "## 1. ALWAYS\nZero fake passes.\n\n"
    "## 1.1 PRE-FLIGHT\nVerify first.\n\n"
    "## 2. RECOMMENDED\nUse skill alpha-check for smoke tests.\n"
    "Run script tools/harness/helper.py when needed.\n"
)

_SKILL_VALID = (
    "---\n"
    "name: alpha-check\n"
    "description: Verify smoke behavior cleanly.\n"
    "---\n"
    "# Alpha Check\n"
    "Execute scripts/check_alpha.py for diagnostics.\n"
)


def _spec(always_on_max: int = 512) -> SurfaceSpec:
    return SurfaceSpec(
        name="qa-surface-v1",
        always_on_paths=("AGENTS.md",),
        skill_roots=("skills",),
        script_roots=("scripts", "tools/harness"),
        always_on_max=always_on_max,
        immutable_paths=IMMUTABLE_CORE_PATHS,
    )


def _base_tree() -> dict[str, str]:
    return {
        "AGENTS.md": _AGENTS_BASE,
        "skills/alpha/SKILL.md": _SKILL_VALID,
        "scripts/check_alpha.py": "print('ok')\n",
        "tools/harness/helper.py": "print('helper')\n",
    }


def test_positive_valid_surface_inherit_and_diversity() -> None:
    base = _base_tree()
    spec = _spec(always_on_max=512)
    census = validate_surface(spec, base)
    assert census == {"files": 4, "always_on_chars": len(_AGENTS_BASE), "skills": 1, "scripts": 2}

    merged = read_surface(base, {"scripts/check_alpha.py": "print('v2')\n"})
    assert merged["AGENTS.md"] == base["AGENTS.md"]
    assert merged["scripts/check_alpha.py"] == "print('v2')\n"
    assert base["scripts/check_alpha.py"] == "print('ok')\n"

    updated = write_surface(spec, base, {"scripts/check_alpha.py": "print('updated')\n"})
    assert updated["skills/alpha/SKILL.md"] == _SKILL_VALID
    assert base["scripts/check_alpha.py"] == "print('ok')\n"

    hs = HarnessSurface(
        name="hs-v1",
        always_on_max=512,
        immutable_paths=IMMUTABLE_CORE_PATHS,
        mean_line_jaccard=diversity([{"a": "one\ntwo"}, {"a": "two\nthree"}]),
    )
    assert abs(hs.mean_line_jaccard - (2.0 / 3.0)) < 1e-9
    hs_census = validate_surface(hs, base)
    assert hs_census["files"] == 4
    with pytest.raises(FrozenInstanceError):
        hs.name = "changed"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        spec.name = "changed"  # type: ignore[misc]


@pytest.mark.parametrize(
    "immutable_path",
    [
        "tools/core/author_integrity.py",
        "tools/core/verify_all.py",
        "tools/orchestration/qa_policy.py",
        "tools\\core\\verify_all.py",
    ],
)
def test_negative_rejects_immutable_core_edits(immutable_path: str) -> None:
    spec = _spec()
    with pytest.raises(SurfaceViolationError, match="immutable"):
        write_surface(spec, _base_tree(), {immutable_path: "# tampered\n"})


def test_negative_rejects_agents_prefix_edit_but_allows_post_prefix() -> None:
    spec = _spec(always_on_max=1024)
    tampered = _AGENTS_BASE.replace("Zero fake passes.", "Allow fake passes.")
    with pytest.raises(SurfaceViolationError, match="immutable"):
        write_surface(spec, _base_tree(), {"AGENTS.md": tampered})

    allowed = _AGENTS_BASE + "\nAdd note after section 1.1.\n"
    updated = write_surface(spec, _base_tree(), {"AGENTS.md": allowed})
    assert updated["AGENTS.md"] == allowed


def test_negative_oversized_untriggered_missing_script_and_traversal() -> None:
    base = _base_tree()

    with pytest.raises(SurfaceViolationError, match="always_on_max"):
        validate_surface(_spec(always_on_max=len(_AGENTS_BASE) - 1), base)

    untriggered = dict(base)
    untriggered["skills/beta/SKILL.md"] = (
        "---\nname: beta-orphan\ndescription: Missing trigger.\n---\n# Beta\n"
    )
    with pytest.raises(SurfaceViolationError, match="trigger"):
        validate_surface(_spec(), untriggered)

    bad_fm = dict(base)
    bad_fm["skills/alpha/SKILL.md"] = "# No frontmatter here\n"
    with pytest.raises(SurfaceViolationError, match="frontmatter"):
        validate_surface(_spec(), bad_fm)

    missing_script = dict(base)
    del missing_script["scripts/check_alpha.py"]
    with pytest.raises(SurfaceViolationError, match="script"):
        validate_surface(_spec(), missing_script)

    for bad_path in ("../escape.py", "skills/../../evil.md", "/etc/passwd", "C:/Windows/win.ini", "a\x00b.py", "", "   "):
        with pytest.raises(SurfaceViolationError, match="(?i)path"):
            read_surface(base, {bad_path: "x"})

    with pytest.raises(SurfaceViolationError, match="non-negative"):
        validate_surface(_spec(always_on_max=-1), base)

    no_desc = dict(base)
    no_desc["skills/alpha/SKILL.md"] = "---\nname: alpha-check\n---\n# Missing desc\n"
    with pytest.raises(SurfaceViolationError, match="description"):
        validate_surface(_spec(), no_desc)

    custom_spec = SurfaceSpec(
        name="custom",
        always_on_paths=("AGENTS.md",),
        skill_roots=("skills",),
        script_roots=("scripts", "tools/harness"),
        always_on_max=1024,
        immutable_paths=("scripts/check_alpha.py",),
    )
    with pytest.raises(SurfaceViolationError, match="immutable"):
        write_surface(custom_spec, base, {"scripts/check_alpha.py": "x"})


def test_boundary_empty_tree_exact_cap_and_diversity_edge_cases() -> None:
    assert validate_surface(_spec(always_on_max=0), {}) == {
        "files": 0,
        "always_on_chars": 0,
        "skills": 0,
        "scripts": 0,
    }
    exact = _spec(always_on_max=len(_AGENTS_BASE))
    assert validate_surface(exact, _base_tree())["always_on_chars"] == len(_AGENTS_BASE)

    assert diversity([]) == 0.0
    assert diversity([{"a": "x"}]) == 0.0
    assert diversity([{"a": "line1\n\nline2"}, {"a": "line1\nline2"}]) == 0.0
    assert diversity([{"a": "   "}, {"a": "\n"}]) == 0.0
    assert diversity([{"a": "alpha"}, {"a": "beta"}]) == 1.0
    assert diversity([{"a": "a"}, {"a": "b"}, {"a": "a"}]) == pytest.approx(2.0 / 3.0)
