# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98).
# SPDX-License-Identifier: MIT
"""Exercise the release inventory contract independently of the generated lock."""
import json
from pathlib import Path

from tools.core.check_version_sync import check_docs_as_code
from tools.core.skill_canonical_digest import compute_skill_folder_hash, validate_lockfile_integrity


def test_positive_negative_and_boundary_lock_inventory(tmp_path):
    entries = {}
    for i in range(51):
        sid = f"skill-{i}"
        skill = tmp_path / "skills" / "domain" / sid / "SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text(sid, encoding="utf-8")
        entries[sid] = {"skillPath": str(skill.relative_to(tmp_path)),
                        "skillFolderHash": compute_skill_folder_hash(str(skill))}
    lock = tmp_path / "skills-lock.json"
    def write():
        lock.write_text(json.dumps({"version": 3, "skills": entries}), encoding="utf-8")
    write()
    ok, msg = validate_lockfile_integrity(str(tmp_path))
    assert ok and "51/51" in msg
    entries["other"] = entries.pop("skill-0")
    write()
    assert not validate_lockfile_integrity(str(tmp_path))[0]
    entries["skill-0"] = entries.pop("other")
    entries["skill-0"], entries["skill-1"] = entries["skill-1"], entries["skill-0"]
    write()
    assert not validate_lockfile_integrity(str(tmp_path))[0]
    entries["skill-0"], entries["skill-1"] = entries["skill-1"], entries["skill-0"]
    extra = tmp_path / "skills/domain/extra/SKILL.md"
    extra.parent.mkdir()
    extra.write_text("additional on-disk package", encoding="utf-8")
    write()
    assert not validate_lockfile_integrity(str(tmp_path))[0]
    extra.unlink()
    entries["skill-0"]["skillFolderHash"] = "0" * 64
    write()
    assert "hash mismatch" in validate_lockfile_integrity(str(tmp_path))[1]
    entries.pop("skill-0")
    write()
    assert not validate_lockfile_integrity(str(tmp_path))[0]
    entries.clear()
    write()
    assert not validate_lockfile_integrity(str(tmp_path))[0]


def test_cli_release_docs_inventory_resilience(tmp_path):
    root = Path(__file__).resolve().parents[1]
    ok, errors = check_docs_as_code(str(root))
    assert ok, errors
    for edition in ("README.md", "README.en.md"):
        (tmp_path / edition).write_text("57 Standardized QA Skills, 166 Tools", encoding="utf-8")
    ok, errors = check_docs_as_code(str(tmp_path))
    assert not ok
    assert all(any(name in error for error in errors) for name in ("README.md", "README.en.md"))


def test_negative_index_and_manifest_counts_report_each_mismatch(tmp_path):
    for filename in ("skills_index.json", "skills_manifest.json"):
        (tmp_path / filename).write_text('{"skills":[]}', encoding="utf-8")
    ok, errors = check_docs_as_code(str(tmp_path))
    assert not ok
    assert set(errors) == {
        "skills_index.json declared 0 skills (expected 51)",
        "skills_manifest.json declared 0 skills (expected 51)",
    }


def test_quickstarts_use_distill_file_flag():
    root = Path(__file__).resolve().parents[1]
    for name, log in [("README.md", "path/to/ci.log"), ("README.en.md", "path/to/ci.log"),
                      ("docs/CLI_REFERENCE.md", "build.log")]:
        body = (root / name).read_text(encoding="utf-8")
        assert f"synapse-hub distill --file {log}" in body, name
        assert f"synapse-hub distill {log}" not in body, name
