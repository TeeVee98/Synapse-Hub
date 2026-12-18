# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98).
# SPDX-License-Identifier: MIT
"""Exercise the release inventory contract independently of the generated lock."""
import json
from pathlib import Path

from tools.hub.check_version_sync import check_docs_as_code
from tools.hub.skill_canonical_digest import compute_skill_folder_hash, validate_lockfile_integrity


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
    root = Path(__file__).resolve().parents[2]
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
    root = Path(__file__).resolve().parents[2]
    for name, log in [("README.md", "path/to/ci.log"), ("README.en.md", "path/to/ci.log"),
                      ("docs/CLI_REFERENCE.md", "build.log")]:
        body = (root / name).read_text(encoding="utf-8")
        assert f"synapse-hub distill --file {log}" in body, name
        assert f"synapse-hub distill {log}" not in body, name


def test_negative_release_claims_reject_stale_alias_and_distill_examples(tmp_path):
    import json
    import shutil
    root = Path(__file__).resolve().parents[2]
    specs = json.loads((root / "tools/core/cli_specs.json").read_text(encoding="utf-8"))
    commands = specs.get("commands", [])
    canonical = len(commands)
    total_names = sum(1 + len(c.get("aliases", [])) for c in commands)
    for name in ("README.md", "README.en.md", "docs/CLI_REFERENCE.md", "docs/CLI_REFERENCE.en.md"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / name, path)
    english = tmp_path / "README.en.md"
    english.write_text(english.read_text(encoding="utf-8").replace(f"{total_names} names", f"{total_names - 1} names"), encoding="utf-8")
    vietnamese = tmp_path / "README.md"
    vietnamese.write_text(vietnamese.read_text(encoding="utf-8").replace(f"{canonical} Lệnh CLI", f"{canonical - 1} Lệnh CLI"), encoding="utf-8")
    reference = tmp_path / "docs/CLI_REFERENCE.en.md"
    reference.write_text(reference.read_text(encoding="utf-8").replace("distill --file", "distill"), encoding="utf-8")
    passed, errors = check_docs_as_code(str(tmp_path))
    assert not passed
    assert any("README.en.md" in issue and str(total_names) in issue for issue in errors)
    assert any("README.md" in issue and str(canonical) in issue for issue in errors)
    assert any("CLI_REFERENCE.en.md" in issue and "--file" in issue for issue in errors)


def test_cli_reference_examples_keep_failure_and_reject_missing_input(tmp_path):
    import re
    import shlex
    import subprocess

    root = Path(__file__).resolve().parents[2]

    def command(doc, name):
        text = (root / doc).read_text(encoding="utf-8")
        line = re.search(rf"synapse-hub {name}\b[^`\n]*", text)
        assert line is not None, doc
        return shlex.split(line.group())[1:]

    def run(*args):
        return subprocess.run(["node", str(root / "bin/agent-qa.js"), *args], cwd=tmp_path,
                              capture_output=True, encoding="utf-8", text=True, timeout=25)

    for doc in ("README.md", "README.en.md", "docs/CLI_REFERENCE.md", "docs/CLI_REFERENCE.en.md"):
        args = command(doc, "distill")
        log = tmp_path / args[-1]
        log.parent.mkdir(parents=True, exist_ok=True)
        raw = "INFO polling payment status\n" * 600
        raw += "AssertionError: Receipt was absent\n"
        log.write_text(raw, encoding="utf-8")
        result = run(*args, "--exit-code", "1")
        assert result.returncode == 0, result.stderr
        assert "Receipt was absent" in result.stdout and "Exit Code: 1" in result.stdout
        assert len(result.stdout.encode()) < len(raw.encode())
        assert run(*args[:-1], "absent.log").returncode != 0

    output = tmp_path / "export.xlsx"
    args = command("docs/CLI_REFERENCE.en.md", "export-excel")
    output.write_bytes(b"")
    assert run(*args, "-o", output.name).returncode != 0 and output.stat().st_size == 0
    output.unlink()
    assert run(*args, "-o", output.name).returncode == 0
    from zipfile import ZipFile
    with ZipFile(output) as workbook:
        assert workbook.testzip() is None and "xl/workbook.xml" in workbook.namelist()


def test_cli_quickstart_consumer_rejects_invalid_inputs(tmp_path):
    import subprocess

    root = Path(__file__).resolve().parents[2]

    def run(*args):
        return subprocess.run(["node", str(root / "bin/agent-qa.js"), *args], cwd=tmp_path,
                              capture_output=True, encoding="utf-8", text=True, timeout=30)

    created = run("new", "my-tests", "--template", "playwright", "--profile", "starter")
    assert created.returncode == 0 and (tmp_path / "my-tests/tests").is_dir(), created.stderr
    assert run("new", "my-tests", "--template", "playwright", "--profile", "starter").returncode != 0
    tests = tmp_path / "my-tests/tests"
    (tests / "test_local_example.py").write_text("def test_payment():\n    assert True\n", encoding="utf-8")
    assert run("lint", str(tests), "--format", "json").returncode != 0
    assert run("fix", str(tests), "--dry-run").returncode != 0
    workflow = tmp_path / "case.md"
    workflow.write_text('# Payment\n## Steps\n1. Click "Pay"\n', encoding="utf-8")
    assert run("scaffold-tc", workflow.name, "--out", "generated").returncode != 0
    assert not (tmp_path / "generated").exists()
    assert run("verify", "absent").returncode != 0
    (tmp_path / "README.md").write_text("[Guide](absent.md)", encoding="utf-8")
    assert run("lint-docs", ".").returncode != 0


def test_release_check_rejects_bad_catalog_total_and_launcher_allowlist(tmp_path):
    root = Path(__file__).resolve().parents[2]
    catalog = tmp_path / "tools/TOOL_CATALOG.json"
    catalog.parent.mkdir()
    catalog.write_text(json.dumps({"total_tools": 1, "tools": []}))
    launcher = tmp_path / "bin/agent-qa.js"
    launcher.parent.mkdir()
    launcher.write_text("const ALLOWLIST_SUBCOMMANDS = new Set(['lint']);")
    ok, errors = check_docs_as_code(str(tmp_path))
    assert not ok
    assert "Tool catalog declares 1 tools but contains 0" in errors
    assert "Node command allowlist differs from the CLI parser" in errors
    launcher.write_text("const no_command_names = [];")
    assert "Node command allowlist differs from the CLI parser" in check_docs_as_code(str(tmp_path))[1]

    catalog.write_bytes((root / "tools/TOOL_CATALOG.json").read_bytes())
    launcher.write_bytes((root / "bin/agent-qa.js").read_bytes())
    reference = tmp_path / "README.en.md"
    reference.write_text("No release inventory or log example")
    ok, errors = check_docs_as_code(str(tmp_path))
    assert not ok
    assert all("README.en.md" in issue for issue in errors)
    assert any("--file" in issue for issue in errors)


def test_malformed_release_inventories_return_diagnostics(tmp_path):
    (tmp_path / "skills_index.json").write_text("null")
    (tmp_path / "skills_manifest.json").write_text('{"skills": null}')
    (tmp_path / "agents_manifest.json").write_text('{"personas": null, "specialists": []}')
    issues = []
    try:
        passed, issues = check_docs_as_code(str(tmp_path))
    except (TypeError, AttributeError) as error:
        raise AssertionError("Invalid registries should yield a diagnostic") from error
    assert not passed
    assert any("skills_index.json" in issue and "object" in issue for issue in issues)
    assert any("skills_manifest.json" in issue and "array" in issue for issue in issues)
    assert any("agents_manifest.json" in issue and "personas" in issue for issue in issues)
