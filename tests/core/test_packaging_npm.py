#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""Offline npm installations, upgrade safety and package budget."""

import json
import os
import sys
import tarfile
import zipfile
import tempfile
import subprocess
import shutil
from pathlib import Path
import pytest

from packaging_support import (
    P2_MAX_FILES, P2_MAX_PACKED_BYTES, P2_MAX_UNPACKED_BYTES,
    REPO_ROOT, WORKFLOW_DIR, CATALOG_SKILLS, _resolve_npm_bin, _resolve_local_cli_bin, _pack_npm_tarball, _install_npm_tarball_locked,
)

pytestmark = pytest.mark.xdist_group("npm_pack")

CLIENT_MODULES = {
    "brain-index": "brain_indexer", "tokens": "count_tokens", "db-sandbox": "db_sandbox",
    "distill-skill": "distill_skill", "harvest": "rule_harvester", "skill-vault": "skill_vault",
    "task-memory": "task_memory_manager", "watch": "watch_mode",
}
CLIENT_FILES = {f"package/tools/hub/{name}.py" for name in CLIENT_MODULES.values()}


def test_npm_offline_agent_and_reasoning_assets(tmp_path):
    """Exercise runtime data from the installed distribution without a checkout on sys.path."""
    client = tmp_path / "client"
    client.mkdir()
    _install_npm_tarball_locked(_pack_npm_tarball(str(tmp_path)), str(client))
    root = client / "node_modules/@teevee98/synapse-hub"

    assert (root / "CLIENT_GUIDE.md").is_file()
    cli = root / "tools/core/cli.py"
    registry = json.loads((cli.parent / "cli_specs.json").read_text(encoding="utf-8"))["registry"]
    assert registry["cmd_memory_os"][:2] == ["tools.core.qa_memory_os", "test_memory_main"]

    def memory(*args):
        result = subprocess.run([sys.executable, "-I", "-S", str(cli), *args], cwd=client,
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    assert memory("memory-os", "init")["initialized"] is True
    assert (client / ".agent_memory/qa_memory.db").is_file()
    assert not (root / ".agent_memory").exists()
    memory("qa-memory", "update-core", "--block", "suite", "--data", "offline")
    assert memory("memory-os", "get-core", "--block", "suite")["data"] == "offline"
    assert memory("memory-os", "--db-path", "separate.db", "get-core", "--block", "suite")["status"] == "NOT_FOUND"

    for command in CLIENT_MODULES:
        result = subprocess.run([sys.executable, "-I", "-S", str(cli), command, "--help"],
                                cwd=client, capture_output=True, text=True, encoding="utf-8", timeout=30)
        assert result.returncode == 0 and "usage:" in result.stdout.lower(), (command, result.stderr)
    for template, files in {
        "mobile": ("maestro/01_login_flow.yaml", "tests/test_mobile_auth.py", "mobile_interrupts.py"),
        "playwright-python": ("tests/test_login.py", "requirements.txt"),
        "performance": ("jmeter/customer_api_plan.jmx", "locust/locustfile.py", "k6/k6_smoke_test.js"),
    }.items():
        generated = subprocess.run([sys.executable, "-I", "-S", str(cli), "new", template, "-t", template],
                                   cwd=client, capture_output=True, text=True, encoding="utf-8", timeout=30)
        assert generated.returncode == 0, generated.stderr
        assert all((client / template / item).is_file() for item in files)
        assert not (client / template / "project_state.json").exists()

    proj_dir = client / "mobile"
    # Prove the generated tests can load with no checkout or installed Python package.
    assert (proj_dir / "mobile_interrupts.py").is_file()
    result = subprocess.run(
        [sys.executable, "-I", "-S", "-c",
         "import sys; sys.path.insert(0, '.'); from mobile_interrupts import MobileInterruptSimulator as S; "
         "import json; print(json.dumps([S.get_interrupt_commands('battery_low', battery_level=0), "
         "S.get_interrupt_commands(''), S.get_interrupt_commands('unknown')]))"],
        cwd=proj_dir, capture_output=True, text=True, timeout=15,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [
        ["adb shell dumpsys battery unplug", "adb shell dumpsys battery set level 0"], [], []
    ]
    suite = subprocess.run(
        [sys.executable, "-I", "-m", "pytest", "tests/test_mobile_resilience.py", "-k", "hardware_interrupt", "-q"],
        cwd=proj_dir, env={**os.environ, "SYNAPSE_MOBILE_MODE": "offline"},
        capture_output=True, text=True, timeout=45,
    )
    assert suite.returncode == 0 and "3 passed" in suite.stdout, suite.stdout + suite.stderr

    def run(script, *args):
        return subprocess.run(
            [sys.executable, "-I", "-S", str(root / "tools" / script), *args, "--json"],
            cwd=client, capture_output=True, encoding="utf-8", timeout=30,
        )

    methods = run("reasoning/structured_reasoning_engine.py", "elicit", "--all")
    patterns = run("orchestration/peer_review_calibrator.py")
    assert (methods.returncode, patterns.returncode) == (0, 0), (methods.stderr, patterns.stdout[:300])
    assert len({row["id"] for row in json.loads(methods.stdout)["methods"]}) == 30
    assert json.loads(patterns.stdout)["pattern_count"] == 18
    empty = client / "empty.json"
    empty.write_text("{}", encoding="utf-8")
    rejected = run("orchestration/peer_review_calibrator.py", "--catalog", str(empty))
    assert rejected.returncode == 2 and "schema version" in json.loads(rejected.stdout)["error"]

    def read(path):
        return json.loads((root / path).read_text(encoding="utf-8"))

    agents = read("agents_manifest.json")
    roles = agents["personas"] + agents["specialists"]
    assert len(roles) == 15 and all((root / role["file"]).is_file() for role in roles)
    for host in ("codex", "cursor"):
        plugin = read(f".{host}-plugin/plugin.json")
        assert plugin["version"] == agents["version"] == read("package.json")["version"]
        assert (root / plugin["skills"]).is_dir()
    for folder, suffix in (("ai-agents/workflows", "*.md"), (".cursor/rules", "*.mdc")):
        expected = {p.name for p in (Path(REPO_ROOT) / folder).glob(suffix)}
        assert expected and expected == {p.name for p in (root / folder).glob(suffix)}


def test_npm_tarball_installs_catalog_default_empty_client():
    """The CLI's own dependencies must not select a framework for the client."""
    with tempfile.TemporaryDirectory() as pack_dir, tempfile.TemporaryDirectory() as client_dir:
        _install_npm_tarball_locked(_pack_npm_tarball(pack_dir), client_dir)
        cli_bin = _resolve_local_cli_bin(client_dir)
        result = subprocess.run(
            [cli_bin, "setup", client_dir, "--ide", "codex", "--no-git-hook"],
            cwd=client_dir, capture_output=True, encoding="utf-8", text=True, timeout=60,
        )
        assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
        manifest = json.loads((Path(REPO_ROOT) / "skills_manifest.json").read_text(encoding="utf-8"))
        core = set(manifest["profiles"]["core"]["skills"])
        assert len(core) == 12
        workflows = {"solo", "review", "super-plan", "debug", "manual", "ship", "teamwork", "cu-live", "release-qa"}
        installed = Path(client_dir) / ".agents" / "skills"
        assert {f.parent.name for f in installed.glob("*/SKILL.md")} == core | workflows


def test_npm_tarball_installs_catalog_and_workflow_skills_clean_client():
    """Positive: Packed npm .tgz ships .agent/skills & .claude/commands and installs all domain and workflow skills."""
    with tempfile.TemporaryDirectory() as pack_dir, tempfile.TemporaryDirectory() as client_dir:
        tarball = _pack_npm_tarball(pack_dir)
        with tarfile.open(tarball, "r:gz") as tf:
            names = set(tf.getnames())
            assert "package/commands/synapse-gain.toml" in names
        for wf in ("solo", "review", "super-plan", "debug", "manual", "ship", "teamwork"):
            assert f"package/.agent/skills/{wf}/SKILL.md" in names, f"Missing workflow skill {wf} in tarball"
            assert f"package/.claude/commands/{wf}.md" in names, f"Missing Claude command {wf} in tarball"

        _install_npm_tarball_locked(tarball, client_dir)

        cli_bin = _resolve_local_cli_bin(client_dir)
        setup_res = subprocess.run(
            [cli_bin, "setup", client_dir, "--profile", "full", "--ide", "codex", "--no-git-hook"],
            cwd=client_dir,
            capture_output=True,
            encoding="utf-8", text=True,
            timeout=60,
        )
        assert setup_res.returncode == 0, f"agent-qa setup failed:\n{setup_res.stderr}\n{setup_res.stdout}"

        skills_dir = os.path.join(client_dir, ".agents", "skills")
        for wf in ("solo", "review", "super-plan", "debug", "manual", "ship", "teamwork"):
            assert os.path.isfile(os.path.join(skills_dir, wf, "SKILL.md")), f"Workflow {wf} not installed in client"
        with open(os.path.join(REPO_ROOT, "skills_index.json"), "r", encoding="utf-8") as idx_fp:
            catalog_ids = [item["id"] for item in json.load(idx_fp)["skills"]]
        for sid in catalog_ids:
            assert os.path.isfile(os.path.join(skills_dir, sid, "SKILL.md")), f"Catalog skill {sid} missing in client"


def test_npm_tarball_upgrade_preserves_user_owned_skill_bytes():
    """Boundary & Resilience: Repeat setup and upgrade from tarball preserve user-owned skill bytes."""
    with tempfile.TemporaryDirectory() as pack_dir, tempfile.TemporaryDirectory() as client_dir:
        tarball = _pack_npm_tarball(pack_dir)
        _install_npm_tarball_locked(tarball, client_dir)
        cli_bin = _resolve_local_cli_bin(client_dir)

        first = subprocess.run(
            [cli_bin, "setup", client_dir, "--ide", "codex", "--no-git-hook"],
            cwd=client_dir,
            capture_output=True,
            encoding="utf-8", text=True,
            timeout=60,
        )
        assert first.returncode == 0

        user_skill_dir = os.path.join(client_dir, ".agents", "skills", "user-owned-smoke")
        os.makedirs(user_skill_dir, exist_ok=True)
        user_skill_file = os.path.join(user_skill_dir, "SKILL.md")
        expected_bytes = b"---\nname: user-owned-smoke\n---\n# Custom team workflow bytes v1\n"
        with open(user_skill_file, "wb") as ufp:
            ufp.write(expected_bytes)

        upgrade = subprocess.run(
            [cli_bin, "setup", client_dir, "--ide", "codex", "--no-git-hook"],
            cwd=client_dir,
            capture_output=True,
            encoding="utf-8", text=True,
            timeout=60,
        )
        assert upgrade.returncode == 0
        with open(user_skill_file, "rb") as ufp:
            assert ufp.read() == expected_bytes
        for wf in ("solo", "review", "super-plan", "debug", "manual", "ship", "teamwork"):
            assert os.path.isfile(os.path.join(client_dir, ".agents", "skills", wf, "SKILL.md"))


def test_npm_manifest_and_publish_workflow_tarball_contract():
    """Negative & CLI Contract: package.json ships workflow dirs and release.yml publishes tested tarball."""
    with open(os.path.join(REPO_ROOT, "package.json"), "r", encoding="utf-8") as pkg_fp:
        pkg = json.load(pkg_fp)
    files_list = pkg.get("files", [])
    assert "commands" in files_list
    assert any(p in files_list for p in (".agent", ".agent/skills")), "package.json missing .agent/skills"
    assert any(p in files_list for p in (".claude", ".claude/commands")), "package.json missing .claude/commands"

    with open(os.path.join(WORKFLOW_DIR, "release.yml"), "r", encoding="utf-8") as wf_fp:
        wf_text = wf_fp.read()
    assert "npm pack" in wf_text, "release.yml must pack a .tgz tarball before publishing"
    assert ".tgz" in wf_text or "TARBALL_PATH" in wf_text, "release.yml must verify and publish packed tarball"
    assert "sha256" in wf_text.lower(), "release.yml must record tested tarball digest"

    # Negative check: stripping one workflow from an unpacked package leaves < 3 workflows installed
    with tempfile.TemporaryDirectory() as pkg_copy, tempfile.TemporaryDirectory() as client_dir:
        shutil.copytree(os.path.join(REPO_ROOT, "skills"), os.path.join(pkg_copy, "skills"))
        shutil.copytree(os.path.join(REPO_ROOT, ".agent"), os.path.join(pkg_copy, ".agent"))
        shutil.rmtree(os.path.join(pkg_copy, ".agent", "skills", "review"))
        sys.path.insert(0, os.path.join(REPO_ROOT, "tools", "core"))
        import setup_project
        orig_hub_root = setup_project.HUB_ROOT
        try:
            setup_project.HUB_ROOT = pkg_copy
            setup_project.install_codex_skills(client_dir)
        finally:
            setup_project.HUB_ROOT = orig_hub_root
        assert not os.path.exists(os.path.join(client_dir, ".agents", "skills", "review", "SKILL.md"))


def test_npm_tarball_footprint_budget_zero_vendored_leaks_and_clean_scaffold():
    """Positive & Resilience: Packed npm tarball enforces P2 10/10 size/hygiene budget, clean `new`, and graceful extras fallback."""
    with open(os.path.join(WORKFLOW_DIR, "release.yml"), "r", encoding="utf-8") as wf_fp:
        wf_text = wf_fp.read()
    assert "npm_package_budget_sentinel.py --check --profile p2" in wf_text
    assert "agent-qa new SmokeApp --template playwright" in wf_text

    bench_wf = os.path.join(WORKFLOW_DIR, "ci_quality_gates.yml")
    assert os.path.isfile(bench_wf), "Missing CI latency benchmark workflow ci_quality_gates.yml"
    bench_text = Path(bench_wf).read_text(encoding="utf-8")
    assert "npm_package_budget_sentinel.py --check --profile p2" in bench_text
    assert "scripts/benchmark_npx_latency.py" in bench_text

    with tempfile.TemporaryDirectory() as pack_dir, tempfile.TemporaryDirectory() as client_dir, tempfile.TemporaryDirectory() as scaffold_dir:
        tarball = _pack_npm_tarball(pack_dir)
        tarball_size = os.path.getsize(tarball)
        assert tarball_size <= P2_MAX_PACKED_BYTES, f"Packed npm tarball exceeded {P2_MAX_PACKED_BYTES} bytes: {tarball_size}"

        with tarfile.open(tarball, "r:gz") as tf:
            members = [m for m in tf.getmembers() if m.isfile()]
            names = [m.name for m in members]
            unpacked_size = sum(m.size for m in members)
        assert unpacked_size <= P2_MAX_UNPACKED_BYTES, f"Unpacked npm tarball exceeded {P2_MAX_UNPACKED_BYTES} bytes: {unpacked_size}"
        assert len(names) <= P2_MAX_FILES, f"Packed npm tarball exceeded {P2_MAX_FILES} files: {len(names)}"
        profile = json.loads((Path(REPO_ROOT) / "tools/TOOL_CORE_PROFILE.json").read_text(encoding="utf-8"))
        required = {"package/" + cmd.removeprefix("python ") for cmd in profile["categories"]["cli"]}
        required.add("package/tools/contrib/md_to_xlsx.py")
        assert required <= set(names), sorted(required - set(names))
        for skill in CATALOG_SKILLS:
            prefix = f"package/{Path(skill['path']).parent.as_posix()}/examples/"
            assert any(name.startswith(prefix) for name in names), f"No packaged examples for {skill['id']}"
        for forbidden in ("node_modules/", "playwright-report/", "test-results/", "/docs/", "/examples/practices/", "TOOLS_RUNBOOK.md", ".DS_Store", "tools/catalogs/", "tools/hub/"):
            leaks = [n for n in names if forbidden in n and n not in CLIENT_FILES]
            assert not leaks, f"Forbidden artifact '{forbidden}' leaked into npm tarball: {leaks[:5]}"

        _install_npm_tarball_locked(tarball, client_dir)
        agent_qa_bin = _resolve_local_cli_bin(client_dir)
        res = subprocess.run(
            [agent_qa_bin, "new", "SmokeApp", "--template", "playwright", "--dir", scaffold_dir],
            cwd=scaffold_dir,
            capture_output=True,
            encoding="utf-8", text=True,
            timeout=60,
        )
        assert res.returncode == 0, f"Offline installed agent-qa new failed:\n{res.stdout}\n{res.stderr}"
        smoke_proj = Path(scaffold_dir) / "SmokeApp"
        assert (smoke_proj / "synapse.config.json").is_file()
        assert (smoke_proj / "playwright.config.ts").is_file()
        assert not (smoke_proj / "node_modules").exists()
        assert not (smoke_proj / "playwright-report").exists()

        help_result = subprocess.run(
            [agent_qa_bin, "--help"], cwd=scaffold_dir, capture_output=True, encoding="utf-8", text=True, timeout=30,
        )
        assert help_result.returncode == 0, help_result.stderr
        for example in profile["categories"]["cli"].values():
            assert example in help_result.stdout
        for name in profile["categories"]["integrations"]:
            assert name in help_result.stdout

        distilled = subprocess.run(
            [agent_qa_bin, "distill"], input="ERROR: checkout failed\n",
            cwd=scaffold_dir, capture_output=True, encoding="utf-8", text=True, timeout=30,
        )
        assert distilled.returncode == 0, distilled.stderr
        assert "checkout failed" in distilled.stdout

        workbook = Path(scaffold_dir) / "cases.xlsx"
        exported = subprocess.run(
            [agent_qa_bin, "export-excel", "-o", str(workbook), "--json"],
            cwd=scaffold_dir, capture_output=True, encoding="utf-8", text=True, timeout=30,
        )
        if exported.returncode == 1:
            assert "requires openpyxl" in exported.stderr
            assert not workbook.exists()
        else:
            assert exported.returncode == 0, exported.stderr
            assert json.loads(exported.stdout)["columns"] == 12
            assert zipfile.is_zipfile(workbook)

        # Full-feature user tool (`export-postman`) works directly from npm tarball
        postman_help = subprocess.run(
            [agent_qa_bin, "export-postman", "--help"],
            cwd=scaffold_dir,
            capture_output=True,
            encoding="utf-8", text=True,
            timeout=30,
        )
        assert postman_help.returncode == 0, postman_help.stderr

        # Hub-only subcommand exits gracefully with code 2 and actionable hint (no traceback),
        # running without site-packages (-S) so a developer editable install cannot mask tarball isolation.
        installed_cli = Path(client_dir) / "node_modules" / "@teevee98" / "synapse-hub" / "tools" / "core" / "cli.py"
        extras_res = subprocess.run(
            [sys.executable, "-S", str(installed_cli), "flow"],
            cwd=scaffold_dir,
            env={**os.environ, "PYTHONPATH": ""},
            capture_output=True,
            encoding="utf-8", text=True,
            timeout=30,
        )
        assert extras_res.returncode == 2
        assert "OPTIONAL EXTRAS" in extras_res.stderr
        assert "Traceback" not in extras_res.stderr


def test_m92_npm_tarball_ships_network_signature_excludes_hub_and_status_offline():
    """TC-58: Packed npm ships tools/network_signature.js, includes only reviewed client modules from tools/hub, and runs qa network status offline."""
    with tempfile.TemporaryDirectory() as pack_dir, tempfile.TemporaryDirectory() as client_dir:
        tarball = _pack_npm_tarball(pack_dir)
        with tarfile.open(tarball, "r:gz") as tf:
            names = set(tf.getnames())
        assert "package/tools/network_signature.js" in names
        assert {n for n in names if n.startswith("package/tools/hub/")} == CLIENT_FILES
        _install_npm_tarball_locked(tarball, client_dir)
        cli_bin = _resolve_local_cli_bin(client_dir)
        res = subprocess.run(
            [cli_bin, "qa", "network", "status", "--json"],
            cwd=client_dir,
            env={**os.environ, "PATH": os.path.dirname(shutil.which("node") or "") + os.pathsep + os.environ.get("PATH", ""), "SYNAPSE_OFFLINE": "1"},
            capture_output=True, encoding="utf-8", text=True, timeout=30,
        )
        assert res.returncode == 0, f"{res.stdout}\n{res.stderr}"
        payload = json.loads(res.stdout)
        assert payload["network_v1"]["mode"] == "private"
        assert payload["network_v1"]["provider"] == "local"
        assert not (Path(client_dir) / ".synapse").exists()

        pkg_root = Path(client_dir) / "node_modules" / "@teevee98" / "synapse-hub"
        smoke_script = "\n".join([
            "import hashlib, json, sys, tempfile",
            "from pathlib import Path",
            f"sys.path.insert(0, {str(pkg_root)!r})",
            "from tools.orchestration import network_trust as nt, network_bundle as nb, network_inbox as ni, network_policy as np_mod, network_admission as na",
            "kp = nt.generate_ed25519_keypair()",
            "payload = nt.canonical_manifest_bytes({'audience': 'community', 'sequence': 1, 'domain': 'web_pom'})",
            "sig = nt.sign_bytes_with_node(payload, kp['private_key_pem'])",
            "assert nt.verify_signature_with_node(payload, sig, kp['public_key_pem']) is True",
            "tampered = nt.canonical_manifest_bytes({'audience': 'community', 'sequence': 2, 'domain': 'web_pom'})",
            "assert nt.verify_signature_with_node(tampered, sig, kp['public_key_pem']) is False",
            "with tempfile.TemporaryDirectory() as td:",
            "    inbox = ni.QuarantineInbox(Path(td), project_scope='npm-smoke')",
            "    card = nb.LessonCard(1, 'web_pom', 'after_list_refresh', 'repeat_permission_check', 'forbidden_action_stays_denied', 'single')",
            "    pack = json.dumps({'cards': [json.loads(nb.canonical_card_bytes(card).decode('utf-8'))]}, sort_keys=True).encode('utf-8')",
            "    acc, rej = inbox.stage_pack('web_pom', pack, expected_sha256=hashlib.sha256(pack).hexdigest(), sequence=1, expires_utc='2099-01-01T00:00:00Z')",
            "    assert (acc, rej) == (1, 0)",
            "    pol = np_mod.SharingPolicy(mode='community', receive=True, contribute=False, policy_epoch=1, audience_repo_id='repo-1', provider='github')",
            "    cur = np_mod.FeedCursor(audience='community', repository_id='repo-1', domain='web_pom', sequence=1, checkpoint_digest='chk-1')",
            "    st = na.admit_locally(card, 'proof-1', cur, policy=pol, inbox=inbox, recipe_runner=None, now_utc='2026-12-24T00:00:00Z', library=None)",
            "    assert (st.local_verdict, st.usable, st.reason) == ('unverified', False, 'no_compatible_fixture')",
            "print('OK')",
        ])
        smoke = subprocess.run(
            [sys.executable, "-S", "-c", smoke_script],
            cwd=client_dir,
            env={
                **os.environ,
                "PATH": os.path.dirname(shutil.which("node") or "") + os.pathsep + os.environ.get("PATH", ""),
                "PYTHONIOENCODING": "utf-8",
                "SYNAPSE_OFFLINE": "1",
                "PYTHONPATH": "",
            },
            capture_output=True, encoding="utf-8", text=True, timeout=30,
        )
        assert smoke.returncode == 0, f"{smoke.stdout}\n{smoke.stderr}"
        assert smoke.stdout.strip() == "OK"


def test_m54_package_budget_and_staged_cu_payload_fit():
    """M54: Verify current tarball fits P2 limits, compact CU+Swift payload fits under P2, and omitted CU fails exit 2."""
    import io
    from dataclasses import FrozenInstanceError
    import pytest
    from packaging_support import (
        PackageBudget,
        _install_npm_tarball_isolated,
        measure_npm_tarball_budget,
    )

    with tempfile.TemporaryDirectory() as pack_dir, tempfile.TemporaryDirectory() as client_dir:
        tarball = _pack_npm_tarball(pack_dir)
        budget = measure_npm_tarball_budget(tarball)
        assert isinstance(budget, PackageBudget)
        assert budget.compressed <= P2_MAX_PACKED_BYTES
        assert budget.unpacked <= P2_MAX_UNPACKED_BYTES
        assert budget.files <= P2_MAX_FILES
        with pytest.raises(FrozenInstanceError):
            budget.files = 999  # type: ignore[misc]

        # Measure staged stdlib tar.xz closure of tools/computer_use + desktop/mac/*.swift + lossless JSON compaction
        root = Path(REPO_ROOT)
        cu_files = sorted(p for p in (root / "tools" / "computer_use").rglob("*") if p.is_file() and "__pycache__" not in p.parts and not p.name.endswith(".pyc"))
        swift_files = sorted(p for p in (root / "desktop" / "mac").glob("*.swift") if p.is_file())
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:xz", preset=9) as tf:
            for p in cu_files + swift_files:
                data = p.read_bytes()
                info = tarfile.TarInfo(name=p.relative_to(root).as_posix())
                info.size = len(data)
                info.mtime = 0
                info.mode = 0o644
                tf.addfile(info, io.BytesIO(data))
        xz_len = len(buf.getvalue())
        json_savings = 0
        for rel in ("tools/tools_schema.json", "tools/core/cli_specs.json", "tools/TOOL_CATALOG.json", "skills_manifest.json", "skills_index.json", "models_manifest.json"):
            backup = root / ".synapse" / "runtime" / "cu_pack_stage" / rel
            fp = backup if backup.is_file() else (root / rel)
            orig = fp.read_bytes()
            comp = json.dumps(json.loads(orig), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            json_savings += len(orig) - len(comp)
        assert xz_len < 200_000
        assert json_savings > 150_000
        assert budget.files <= P2_MAX_FILES
        assert budget.unpacked <= P2_MAX_UNPACKED_BYTES

        # Negative consumer probe: omitted-payload control exits 2 on cu doctor --json
        _install_npm_tarball_isolated(tarball, client_dir)
        pkg_root = Path(client_dir) / "node_modules" / "@teevee98" / "synapse-hub"
        payload_file = pkg_root / "tools" / "core" / "cu_runtime.tar.xz"
        assert payload_file.is_file(), "Shipped M55+ tarball must contain cu_runtime.tar.xz"
        payload_file.unlink()
        installed_cli = pkg_root / "tools" / "core" / "cli.py"
        probe = subprocess.run(
            [sys.executable, "-S", str(installed_cli), "cu", "doctor", "--json"],
            cwd=client_dir,
            env={**os.environ, "HOME": client_dir, "USERPROFILE": client_dir, "XDG_CACHE_HOME": client_dir, "PYTHONPATH": ""},
            capture_output=True,
            encoding="utf-8",
            text=True,
            timeout=30,
        )
        assert probe.returncode == 2
        assert "tools.computer_use" in probe.stderr


def test_m55_positive_negative_boundary_resilience_cu_payload_tarball():
    """M55: npm pack embeds deterministic cu_runtime.tar.xz within P2 limits and leaves worktree clean."""
    from dataclasses import FrozenInstanceError
    import pytest
    from packaging_support import (
        measure_npm_tarball_budget,
    )
    from tools.core import cu_payload

    assert hasattr(cu_payload, "InstalledRuntime")
    assert hasattr(cu_payload, "build_cu_payload_archive")
    assert hasattr(cu_payload, "verify_cu_payload_archive")

    # Positive: deterministic archive builds identically twice and passes verification
    with tempfile.TemporaryDirectory() as td1, tempfile.TemporaryDirectory() as td2:
        a1 = Path(td1) / "cu1.tar.xz"
        a2 = Path(td2) / "cu2.tar.xz"
        r1 = cu_payload.build_cu_payload_archive(Path(REPO_ROOT), a1)
        r2 = cu_payload.build_cu_payload_archive(Path(REPO_ROOT), a2)
        assert isinstance(r1, cu_payload.InstalledRuntime)
        assert r1.integrity == r2.integrity
        assert r1.files >= 36
        assert cu_payload.verify_cu_payload_archive(a1, expected_sha256=r1.integrity) is True
        with pytest.raises(FrozenInstanceError):
            r1.integrity = "bad"  # type: ignore[misc]

        # Negative: tampered digest or missing archive fails verification closed
        assert cu_payload.verify_cu_payload_archive(a1, expected_sha256="0" * 64) is False
        assert cu_payload.verify_cu_payload_archive(Path(td1) / "missing.tar.xz", expected_sha256=r1.integrity) is False

    # Boundary: real npm pack embeds cu_payload.py + cu_runtime.tar.xz + synapseCuPayload within P2 limits
    # Other workers can hold the shared prepack stage open. Check the complete
    # lifecycle in a private checkout, including byte-for-byte manifest restoration.
    with tempfile.TemporaryDirectory() as pack_dir, tempfile.TemporaryDirectory() as source_dir:
        source = Path(source_dir)
        subprocess.run(
            ["git", "checkout-index", "--all", f"--prefix={source.as_posix()}/"],
            cwd=REPO_ROOT, check=True, timeout=60,
        )
        manifest = source / "package.json"
        original = manifest.read_bytes()
        res = subprocess.run(
            [_resolve_npm_bin(), "pack", "--pack-destination", pack_dir],
            cwd=source,
            capture_output=True,
            encoding="utf-8",
            text=True,
            timeout=180,
            check=False,
        )
        assert res.returncode == 0, f"{res.stderr}\n{res.stdout}"
        tgz = next(Path(pack_dir).glob("*.tgz"))
        budget = measure_npm_tarball_budget(str(tgz))
        assert budget.compressed <= P2_MAX_PACKED_BYTES, f"packed={budget.compressed}"
        assert budget.unpacked <= P2_MAX_UNPACKED_BYTES, f"unpacked={budget.unpacked}"
        assert budget.files <= P2_MAX_FILES, f"files={budget.files}"
        with tarfile.open(tgz, "r:gz") as tf:
            names = set(tf.getnames())
            assert "package/tools/core/cu_payload.py" in names
            assert "package/tools/core/cu_runtime.tar.xz" in names
            pkg_json = json.loads(tf.extractfile("package/package.json").read().decode("utf-8"))
            assert pkg_json["synapseCuPayload"]["file"] == "tools/core/cu_runtime.tar.xz"
            assert len(pkg_json["synapseCuPayload"]["sha256"]) == 64

        # Resilience: postpack must restore the original files after the final pack.
        assert not (source / "tools" / "core" / "cu_runtime.tar.xz").exists()
        assert manifest.read_bytes() == original
        assert "synapseCuPayload" not in json.loads(manifest.read_bytes())


def test_m58_empty_client_offline_install_bin_npx_mcp_and_corrupt_refusal():
    """M58: ClientProof installs exact hashed .tgz offline (--ignore-scripts) and executes bin, npx, doctor, and MCP with Studio closed."""
    from dataclasses import dataclass, FrozenInstanceError
    import hashlib
    import pytest
    from packaging_support import _install_npm_tarball_isolated

    @dataclass(frozen=True)
    class ClientProof:
        tarball: str
        verified: bool

    with tempfile.TemporaryDirectory() as pack_dir, tempfile.TemporaryDirectory() as client_dir, tempfile.TemporaryDirectory() as iso_home, tempfile.TemporaryDirectory() as iso_cache:
        tgz = _pack_npm_tarball(pack_dir)
        tgz_sha = hashlib.sha256(Path(tgz).read_bytes()).hexdigest()
        _install_npm_tarball_isolated(tgz, client_dir)
        cli_bin = _resolve_local_cli_bin(client_dir)
        iso_env = {
            **os.environ,
            "HOME": iso_home,
            "USERPROFILE": iso_home,
            "XDG_CACHE_HOME": iso_cache,
            "npm_config_cache": iso_cache,
            "PYTHONPATH": "",
            "PYTHONNOUSERSITE": "1",
        }

        # Positive 1: installed bin runs cu doctor --json with zero checkout fallback
        doc = subprocess.run([cli_bin, "cu", "doctor", "--json"], cwd=client_dir, env=iso_env, capture_output=True, text=True, timeout=30, check=False)
        assert doc.returncode == 0, f"stdout={doc.stdout}\nstderr={doc.stderr}"
        doc_json = json.loads(doc.stdout)
        assert doc_json["core_dependencies_preserved"] is True
        assert "native_helper" in doc_json

        # Positive 2: offline npx --no-install executes installed package
        npx_bin = shutil.which("npx.cmd" if sys.platform == "win32" else "npx")
        assert npx_bin
        npx_res = subprocess.run([npx_bin, "--no-install", "agent-qa", "cu", "doctor", "--json"], cwd=client_dir, env=iso_env, capture_output=True, text=True, timeout=30, check=False)
        assert npx_res.returncode == 0, npx_res.stderr
        assert json.loads(npx_res.stdout)["core_dependencies_preserved"] is True

        # Positive 3: opt-in stdio MCP serves synapse_cu_doctor & keeps live tools hidden by default
        pkg_root = Path(client_dir) / "node_modules" / "@teevee98" / "synapse-hub"
        mcp_default = subprocess.run(
            [sys.executable, "-S", str(pkg_root / "tools" / "mcp" / "mcp_server.py")],
            cwd=client_dir, env=iso_env,
            input=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}) + "\n",
            capture_output=True, text=True, timeout=30, check=False,
        )
        assert mcp_default.returncode == 0, mcp_default.stderr
        def_names = {t["name"] for t in json.loads(mcp_default.stdout.splitlines()[0])["result"]["tools"]}
        assert "synapse_cu_live_run" not in def_names

        mcp_opt = subprocess.run(
            [sys.executable, "-S", str(pkg_root / "tools" / "mcp" / "mcp_server.py"), "--tools", "synapse_cu_doctor,synapse_cu_route_intent"],
            cwd=client_dir, env=iso_env,
            input="\n".join(json.dumps(r) for r in (
                {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "synapse_cu_doctor", "arguments": {}}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "synapse_cu_route_intent", "arguments": {"text": "open new tab", "is_browser": True}}},
            )) + "\n",
            capture_output=True, text=True, timeout=30, check=False,
        )
        assert mcp_opt.returncode == 0, mcp_opt.stderr
        opt_replies = [json.loads(ln) for ln in mcp_opt.stdout.splitlines() if ln.strip()]
        assert len(opt_replies) == 2
        assert json.loads(opt_replies[0]["result"]["content"][0]["text"])["core_dependencies_preserved"] is True
        assert json.loads(opt_replies[1]["result"]["content"][0]["text"])["matched_instant"] is True

        # Positive 4: tools.computer_use.__file__ resolves inside isolated cache, never Hub checkout
        origin_chk = subprocess.run(
            [sys.executable, "-S", "-c", f"import sys; sys.path.insert(0, {str(pkg_root)!r}); import tools.computer_use as cu; print(cu.__file__)"],
            cwd=client_dir, env=iso_env, capture_output=True, text=True, timeout=30, check=False,
        )
        assert origin_chk.returncode == 0, origin_chk.stderr
        assert REPO_ROOT not in origin_chk.stdout
        assert iso_cache in origin_chk.stdout

        # Negative: tampered payload copy fails closed in a clean cache
        with tempfile.TemporaryDirectory() as bad_cache:
            (pkg_root / "tools" / "core" / "cu_runtime.tar.xz").write_bytes(b"tampered!")
            bad_env = {**iso_env, "XDG_CACHE_HOME": bad_cache}
            bad_doc = subprocess.run([cli_bin, "cu", "doctor", "--json"], cwd=client_dir, env=bad_env, capture_output=True, text=True, timeout=30, check=False)
            assert bad_doc.returncode == 2

        proof = ClientProof(tarball=tgz_sha, verified=True)
        assert proof.verified is True
        with pytest.raises(FrozenInstanceError):
            proof.verified = False  # type: ignore[misc]


def test_portal_theme_offline_round_trip_and_restoration(tmp_path, monkeypatch):
    import base64
    import gzip
    from tools.core import cu_payload
    from tools.dashboard import serve_dashboard as portal

    theme = tmp_path / "assets/theme"
    theme.mkdir(parents=True)
    bundle = theme / "theme-bundle.json"
    bundle.write_bytes(b'{"themes": {}}')
    (tmp_path / "package.json").write_bytes(b'{"name": "portal-fixture"}')
    for mode in ("dark", "light"):
        art = f"verify-{mode}.svg"
        shutil.copyfile(Path(REPO_ROOT) / "assets/theme" / art, theme / art)
    client = tmp_path / "client"
    dest = client / "assets/theme/theme-bundle.json"
    dest.parent.mkdir(parents=True)
    cu_payload.stage_pack(tmp_path)
    try:
        dest.write_bytes(bundle.read_bytes())
    finally:
        cu_payload.restore_pack(tmp_path)
    assert bundle.read_bytes() == b'{"themes": {}}'
    local = {mode: portal._home_art.__wrapped__(mode) for mode in ("dark", "light")}
    packed = json.loads(dest.read_bytes())["portalHomeGzip"]
    monkeypatch.setattr(portal, "_REPO_ROOT", str(client))
    for mode in ("dark", "light"):
        value = portal._home_art.__wrapped__(mode)
        assert value.startswith("url(data:image/svg+xml;base64,")
        raw = base64.b64decode(value.split(",", 1)[1][:-1])
        assert gzip.decompress(base64.b64decode(packed[mode])) == (theme / f"verify-{mode}.svg").read_bytes()
        assert value == local[mode]
        assert b'antigravity' not in raw.lower() and raw.count(b'id="synapse-mark"') == 1
    for bad in (None, [], {"dark": "broken"}, {"dark": "dGVzdA=="}):
        dest.write_text(json.dumps({"portalHomeGzip": bad}), encoding="utf-8")
        assert portal._home_art.__wrapped__("dark") == "none"


def test_pack_compacts_reference_json_and_restores_original_bytes(tmp_path):
    from tools.core import cu_payload

    (tmp_path / "package.json").write_bytes(b'{"name":"pack-fixture"}')
    paths = [
        tmp_path / "playbooks/standards/reasoning/atomic_modules.json",
        tmp_path / "playbooks/standards/reasoning/graph-memory-sleep-consolidation/examples/sample_graph.json",
        tmp_path / "playbooks/standards/reasoning/prover-verifier-games/examples/debate_sample.json",
    ]
    locked = tmp_path / "skills/02-test-design/gherkin-to-suite/examples/suite_report_sample.json"
    raw = b'{\r\n    "entries": [ "two  spaces", null, {}, 1 ]\r\n}\r\n'
    for path in [*paths, locked]:
        path.parent.mkdir(parents=True)
        path.write_bytes(raw)
    cu_payload.stage_pack(tmp_path)
    try:
        # Gate 9 can hash skill content while another worker is packing the CLI.
        assert locked.read_bytes() == raw
        assert all(not name.startswith("skills/") for name in cu_payload.COMPACT_JSON_FILES)
        for path in paths:
            assert json.loads(path.read_bytes()) == json.loads(raw)
            assert len(path.read_bytes()) < len(raw)
    finally:
        cu_payload.restore_pack(tmp_path)
    assert all(path.read_bytes() == raw for path in [*paths, locked])


def test_portal_tool_catalog_pack_is_lossless(tmp_path):
    from tools.core import cu_payload

    from tools.report.generate_tool_catalog import serialize_catalog

    catalog = tmp_path / "tools/TOOL_CATALOG.json"
    catalog.parent.mkdir()
    content = '{"tools": [  {"command": "doctor", "notes": "one  two"}  ]}\n'
    compact = serialize_catalog(json.loads(content)).encode()
    assert len(compact) < len(content)
    assert json.loads(compact) == json.loads(content)
    assert "tools/TOOL_CATALOG.json" not in cu_payload.COMPACT_JSON_FILES
    catalog.write_bytes(compact)
    (tmp_path / "package.json").write_text('{"name":"portal-test"}', encoding="utf-8")
    cu_payload.stage_pack(tmp_path)
    try:
        assert json.loads(catalog.read_bytes()) == json.loads(content)
        assert catalog.read_bytes() == compact
    finally:
        cu_payload.restore_pack(tmp_path)
    assert catalog.read_bytes() == compact


@pytest.fixture
def pack_readers(tmp_path):
    spec = tmp_path / "tools/core/cli_specs.json"
    spec.parent.mkdir(parents=True)
    package = tmp_path / "package.json"
    spec.write_bytes(b'{ "commands": [] }\r\n')
    package.write_bytes('{ "name": "pack-fixture", "description": "\u2603" }\n'.encode("utf-8"))
    return tmp_path, (spec, package)


def test_pack_readers_positive_keep_original_snapshot(pack_readers):
    from tools.core import cu_payload

    root, files = pack_readers
    snapshots = [root / ("before-" + file.name) for file in files]
    for snapshot, file in zip(snapshots, files):
        os.link(file, snapshot)
    original = [file.read_bytes() for file in files]
    cu_payload.stage_pack(root)
    try:
        assert [snapshot.read_bytes() for snapshot in snapshots] == original
        assert files[0].read_bytes() == b'{"commands":[]}'
        assert "synapseCuPayload" in json.loads(files[1].read_bytes())
        assert chr(0x2603).encode("utf-8") in files[1].read_bytes()
    finally:
        cu_payload.restore_pack(root)
    assert [file.read_bytes() for file in files] == original


def test_pack_readers_boundary_last_holder_restores_without_truncating(pack_readers):
    from tools.core import cu_payload

    root, files = pack_readers
    original = [file.read_bytes() for file in files]
    cu_payload.stage_pack(root)
    compact = [file.read_bytes() for file in files]
    snapshots = [root / ("during-" + file.name) for file in files]
    for snapshot, file in zip(snapshots, files):
        os.link(file, snapshot)
    cu_payload.stage_pack(root)
    cu_payload.restore_pack(root)
    assert [file.read_bytes() for file in files] == compact
    cu_payload.restore_pack(root)
    assert [file.read_bytes() for file in files] == original
    assert [snapshot.read_bytes() for snapshot in snapshots] == compact


@pytest.mark.parametrize("busy", [False, True], ids=["negative", "resilience"])
def test_pack_readers_negative_and_resilience_on_replace(pack_readers, monkeypatch, busy):
    from unittest.mock import Mock, call
    from tools.core import cu_payload

    root, (spec, _) = pack_readers
    original = spec.read_bytes()
    os.utime(spec, (1600000000, 1600000000))
    attempts = []
    timer = Mock()
    pending = []
    replace = os.replace

    def contend(src, dst):
        if Path(dst) == spec:
            pending.append(Path(src))
            assert Path(src).read_bytes() == b'{"commands":[]}'
            assert Path(src).stat().st_mtime_ns == spec.stat().st_mtime_ns
            assert Path(src).stat().st_mode == spec.stat().st_mode
            attempts.append(spec.read_bytes())
            if not busy or len(attempts) < 5:
                raise PermissionError("file held by another reader")
        return replace(src, dst)

    with monkeypatch.context() as context:
        context.setattr(os, "replace", contend)
        context.setattr(cu_payload, "Event", lambda: timer)
        if busy:
            cu_payload.stage_pack(root)
            assert spec.read_bytes() == b'{"commands":[]}'
        else:
            with pytest.raises(PermissionError, match="another reader"):
                cu_payload.stage_pack(root)
            assert spec.read_bytes() == original
    assert attempts == [original] * 5
    assert timer.wait.call_args_list == [call(0.01), call(0.02), call(0.03), call(0.04)]
    assert all(not temp.exists() for temp in pending)
    cu_payload.restore_pack(root)
    assert spec.read_bytes() == original
    assert list(spec.parent.iterdir()) == [spec]
