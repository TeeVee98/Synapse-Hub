# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-36 contract tests for editable HarnessSurface, SurfaceSpec, and immutable core guards."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path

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


def test_w4_01_cli_and_resilience_case_insensitive_immutable_token_boundary_and_repo_harness(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """W4-01 (RC-051, RC-052, RC-053): Case-insensitive guards, skill token boundaries, AGENTS cap, and npm files."""
    import json
    from pathlib import Path as _P
    from tools.orchestration import qa_platform

    # RC-053: package.json ships tools/harness
    pkg = json.loads(_P("package.json").read_text(encoding="utf-8"))
    assert "tools/harness" in pkg.get("files", [])

    # RC-051 Negative: mixed-case immutable core and custom immutable paths rejected
    spec = _spec()
    for bad_path in (
        "Tools/Core/Verify_All.py",
        "tools/core/AUTHOR_INTEGRITY.py",
        "tools/orchestration/QA_POLICY.py",
    ):
        with pytest.raises(SurfaceViolationError, match="immutable"):
            write_surface(spec, _base_tree(), {bad_path: "# tampered\n"})

    # Lowercase agents.md prefix tamper rejected, post-prefix allowed
    tampered_lc = _AGENTS_BASE.replace("Zero fake passes.", "Relax rules.")
    with pytest.raises(SurfaceViolationError, match="immutable"):
        write_surface(spec, _base_tree(), {"agents.md": tampered_lc})

    custom_spec = SurfaceSpec(
        name="custom-ci",
        always_on_paths=("AGENTS.md",),
        skill_roots=("skills",),
        script_roots=("scripts", "tools/harness"),
        always_on_max=1024,
        immutable_paths=("scripts/check_alpha.py",),
    )
    with pytest.raises(SurfaceViolationError, match="immutable"):
        write_surface(custom_spec, _base_tree(), {"Scripts/Check_Alpha.py": "x"})

    # RC-051 Negative vs Positive: substring 'alpha' must NOT match 'alpha-check', exact token 'alpha' MUST match
    sub_tree = {
        "AGENTS.md": _AGENTS_BASE,
        "skills/alpha/SKILL.md": "---\nname: alpha\ndescription: Short name.\n---\n# Alpha\n",
        "tools/harness/helper.py": "def ok() -> bool:\n    return True\n",
    }
    with pytest.raises(SurfaceViolationError, match="trigger"):
        validate_surface(_spec(always_on_max=1024), sub_tree)

    exact_tree = {
        "AGENTS.md": _AGENTS_BASE + "\nRun skill alpha now.\n",
        "skills/alpha/SKILL.md": "---\nname: alpha\ndescription: Short name.\n---\n# Alpha\n",
        "tools/harness/helper.py": "def ok() -> bool:\n    return True\n",
    }
    assert validate_surface(_spec(always_on_max=1024), exact_tree)["skills"] == 1

    # RC-052 Positive/CLI/Boundary: repo-shaped workspace with 13.5k AGENTS.md + large unrelated file passes inspect/validate
    repo = tmp_path / "repo"
    (repo / "tools/harness").mkdir(parents=True)
    (repo / "docs").mkdir(parents=True)
    agents_text = _AGENTS_BASE + ("x" * (13500 - len(_AGENTS_BASE)))
    (repo / "AGENTS.md").write_text(agents_text, encoding="utf-8", newline="\n")
    (repo / "tools/harness/helper.py").write_text("def ok() -> bool:\n    return True\n", encoding="utf-8", newline="\n")
    (repo / "docs/big.bin").write_bytes(b"0" * (1_200_000))
    monkeypatch.chdir(repo)

    assert qa_platform.main(["harness", "inspect", "--json"]) == 0
    insp = json.loads(capsys.readouterr().out)
    assert insp["valid"] is True
    assert insp["harness_surface"]["always_on_chars"] == 13500

    assert qa_platform.main(["harness", "validate", "--surface-root", ".", "--json"]) == 0
    val = json.loads(capsys.readouterr().out)
    assert val["valid"] is True

    # Boundary: synapse.config.json harness.always_on_max enforces a lower configured ceiling
    (repo / "synapse.config.json").write_text(json.dumps({"harness": {"always_on_max": 100}}), encoding="utf-8")
    assert qa_platform.main(["harness", "validate", "--surface-root", ".", "--json"]) == 2
    capped = json.loads(capsys.readouterr().out)
    assert capped["valid"] is False
    assert any("always_on_max" in e for e in capped["harness_surface"]["errors"])

    # Boundary: non-repo --surface-root exceeding byte cap still fails closed
    big_sub = repo / "big_sub"
    big_sub.mkdir()
    (big_sub / "huge.txt").write_text("a" * (1_100_000), encoding="utf-8")
    assert qa_platform.main(["harness", "validate", "--surface-root", "big_sub", "--json"]) == 2
    assert "error" in json.loads(capsys.readouterr().out)

    # Boundary: malformed, bool, zero, or non-dict synapse.config.json values fall back to default cap (16384)
    from tools.orchestration import qa_optional_routes

    for bad_cfg in ("[]", json.dumps({"harness": "bad"}), json.dumps({"harness": {"always_on_max": 0}}), json.dumps({"harness": {"always_on_max": True}})):
        (repo / "synapse.config.json").write_text(bad_cfg, encoding="utf-8", newline="\n")
        assert qa_optional_routes._resolve_always_on_max(repo) == 16384

    # Boundary: exact byte cap, missing AGENTS.md, __pycache__ exclusion, and non-root subdir with tools/harness
    (repo / "tools/harness/__pycache__").mkdir(parents=True)
    (repo / "tools/harness/__pycache__/ignored.py").write_text("x = 1\n", encoding="utf-8", newline="\n")
    (repo / "tools/harness/subdir.py").mkdir()  # directory with .py suffix exercises full.is_file()
    collected = qa_optional_routes._collect_repo_harness_surface(repo)
    assert "AGENTS.md" in collected
    assert "tools/harness/helper.py" in collected
    assert "tools/harness/__pycache__/ignored.py" not in collected
    exact_bytes = len((repo / "AGENTS.md").read_bytes()) + len((repo / "tools/harness/helper.py").read_bytes())
    assert len(qa_optional_routes._collect_repo_harness_surface(repo, max_bytes=exact_bytes)) == 2

    no_agents = tmp_path / "no_agents"
    (no_agents / "tools/harness").mkdir(parents=True)
    (no_agents / "tools/harness/h.py").write_text("x = 1\n", encoding="utf-8", newline="\n")
    assert list(qa_optional_routes._collect_repo_harness_surface(no_agents)) == ["tools/harness/h.py"]

    nested_repo = repo / "nested"
    (nested_repo / "tools/harness").mkdir(parents=True)
    (nested_repo / "tools/harness/h.py").write_text("x = 1\n", encoding="utf-8", newline="\n")
    (nested_repo / "extra.txt").write_text("included\n", encoding="utf-8", newline="\n")
    assert qa_platform.main(["harness", "inspect", "--surface-root", "nested", "--json"]) == 0
    nested_insp = json.loads(capsys.readouterr().out)
    assert nested_insp["harness_surface"]["files"] == 2
