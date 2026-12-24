#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""Python wheel integrity, isolated entry points and client worktrees."""

import json
import os
import sys
import glob
import zipfile
import tempfile
import subprocess
import shutil
from pathlib import Path

import pytest
from tools.core.file_lock import FileLock

from packaging_support import (
    REPO_ROOT, CATALOG_SKILLS, _WHEEL_LOCK,
)


@pytest.fixture(scope="module")
def built_wheel(tmp_path_factory):
    """Build one fresh isolated wheel per module and extract it separately in each client."""
    wheel_dir = str(tmp_path_factory.mktemp("wheel_build"))
    with FileLock(_WHEEL_LOCK, timeout=120.0):
        build_dir = os.path.join(REPO_ROOT, "build")
        if os.path.exists(build_dir):
            shutil.rmtree(build_dir)
        result = subprocess.run(
            [sys.executable, "-m", "pip", "wheel", "--no-deps", "-w", wheel_dir, REPO_ROOT],
            capture_output=True, encoding="utf-8", timeout=120,
        )
    assert result.returncode == 0, f"pip wheel failed: {result.stderr}\n{result.stdout}"
    wheels = glob.glob(os.path.join(wheel_dir, "*.whl"))
    assert len(wheels) == 1, f"Expected 1 wheel, found: {wheels}"
    return result, wheels


def test_wheel_build_parity_and_entrypoints(built_wheel):
    """Verifies that the wheel builds cleanly and packages skills_manifest.json and all console scripts."""
    res, wheels = built_wheel
    assert res.returncode == 0, f"pip wheel build failed:\n{res.stderr}\n{res.stdout}"
    assert len(wheels) == 1, f"Expected 1 wheel, found: {wheels}"
    wheel_path = wheels[0]

    with zipfile.ZipFile(wheel_path, "r") as zf:
        namelist = zf.namelist()

        # Verify skills_manifest.json is packaged
        has_manifest = any("skills_manifest.json" in n for n in namelist)
        assert has_manifest, f"skills_manifest.json missing from wheel namelist: {namelist[:20]}"

        # Verify entry_points.txt declares agent-skills
        ep_entries = [n for n in namelist if n.endswith("entry_points.txt")]
        assert ep_entries, "entry_points.txt not found in wheel dist-info"
        ep_content = zf.read(ep_entries[0]).decode("utf-8")

        expected_scripts = ["agent-qa", "agent-skills", "synapse", "synapse-hub"]
        for script in expected_scripts:
            assert f"{script} = tools.core.cli:main" in ep_content, (
                f"Console script '{script}' missing from wheel entry_points.txt:\n{ep_content}"
            )


def test_wheel_smoke_in_isolated_environment(built_wheel):
    """Verifies that the built wheel executes smoke commands in an isolated directory without repository checkout."""
    res, wheels = built_wheel
    assert res.returncode == 0, f"pip wheel failed: {res.stderr}"
    wheel_path = wheels[0]
    with tempfile.TemporaryDirectory() as isolated_env:
        with zipfile.ZipFile(wheel_path, "r") as zf:
            zf.extractall(isolated_env)

        # 3. Execute `tools.cli:main version` in isolated environment (outside repo checkout)
        runner_code = (
            "import sys; "
            f"sys.path.insert(0, r'{isolated_env}'); "
            "from tools.core.cli import main; "
            "sys.argv = ['agent-qa', 'version']; "
            "main()"
        )
        run_env = os.environ.copy()
        run_env["PYTHONIOENCODING"] = "utf-8"
        # The smoke commands inspect the installed wheel. Online update workers
        # can retain its temporary working directory after the CLI exits.
        run_env["SYNAPSE_OFFLINE"] = "1"
        run_res = subprocess.run(
            [sys.executable, "-c", runner_code],
            cwd=isolated_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=run_env,
            timeout=30,
        )
        assert run_res.returncode == 0, (
            f"Isolated CLI version execution failed (exit code {run_res.returncode}):\n"
            f"stdout: {run_res.stdout}\nstderr: {run_res.stderr}"
        )
        assert "Synapse Hub CLI v" in run_res.stdout
        assert f"Catalog: {len(CATALOG_SKILLS)} Standardized Skills" in run_res.stdout
        assert "Thế Vị (@TeeVee98)" in run_res.stdout

        # 4. Execute `tools.cli:main skills --list-profiles`
        runner_skills = (
            "import sys; "
            f"sys.path.insert(0, r'{isolated_env}'); "
            "from tools.core.cli import main; "
            "sys.argv = ['agent-qa', 'skills', '--list-profiles']; "
            "main()"
        )
        skills_res = subprocess.run(
            [sys.executable, "-c", runner_skills],
            cwd=isolated_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=run_env,
            timeout=30,
        )
        assert skills_res.returncode == 0, (
            f"Isolated CLI skills execution failed (exit code {skills_res.returncode}):\n"
            f"stdout: {skills_res.stdout}\nstderr: {skills_res.stderr}"
        )
        assert "core-web-qa" in skills_res.stdout
        assert "perf-and-load" in skills_res.stdout


def test_wheel_packages_workflow_skills_parity(built_wheel):
    """Positive & Boundary: Built Python wheel contains all 7 workflow SKILL.md files."""
    res, wheels = built_wheel
    assert res.returncode == 0, f"pip wheel failed:\n{res.stderr}\n{res.stdout}"
    assert len(wheels) == 1
    with zipfile.ZipFile(wheels[0], "r") as zf:
        namelist = zf.namelist()
    for wf in ("solo", "review", "super-plan", "debug", "manual", "ship", "teamwork"):
        assert any(n.endswith(f".agent/skills/{wf}/SKILL.md") for n in namelist), (
            f"Wheel missing .agent/skills/{wf}/SKILL.md"
        )
        assert any(n.endswith(f".claude/commands/{wf}.md") for n in namelist), (
            f"Wheel missing .claude/commands/{wf}.md"
        )


def test_wheel_from_plan_resolves_client_git_root_from_subdir_worktree_and_rejects_outside_repo(tmp_path, built_wheel):
    """M2 Red/Green: Installed wheel resolves client git root (root, subdir, linked worktree) without mutating wheel dir."""
    import hashlib

    def _tree_checksums(root_dir: str) -> dict:
        sums = {}
        for dirpath, _, filenames in os.walk(root_dir):
            if "__pycache__" in dirpath:
                continue
            for fn in sorted(filenames):
                if fn.endswith((".pyc", ".pyo")):
                    continue
                fp = os.path.join(dirpath, fn)
                h = hashlib.sha256()
                with open(fp, "rb") as fh:
                    h.update(fh.read())
                sums[os.path.relpath(fp, root_dir)] = h.hexdigest()
        return sums
    res, wheels = built_wheel
    site_dir = str(tmp_path / "site_packages")
    os.makedirs(site_dir, exist_ok=True)
    assert res.returncode == 0, f"pip wheel failed:\n{res.stderr}\n{res.stdout}"
    wheel_path = wheels[0]
    with zipfile.ZipFile(wheel_path, "r") as zf:
        zf.extractall(site_dir)

    before_pkg_sums = _tree_checksums(site_dir)

    # Create external client git repo with subdirectory and linked worktree
    client_repo = str(tmp_path / "external_client")
    os.makedirs(os.path.join(client_repo, "src"), exist_ok=True)
    os.makedirs(os.path.join(client_repo, "tests"), exist_ok=True)
    subprocess.run(["git", "init"], cwd=client_repo, capture_output=True, check=True)
    subprocess.run(["git", "config", "user.name", "ClientDev"], cwd=client_repo, capture_output=True, check=True)
    subprocess.run(["git", "config", "user.email", "dev@client.local"], cwd=client_repo, capture_output=True, check=True)
    with open(os.path.join(client_repo, "src", "calc.py"), "w", encoding="utf-8") as fh:
        fh.write("def inc(v: int) -> int:\n    return v + 1\n")
    with open(os.path.join(client_repo, "tests", "test_calc.py"), "w", encoding="utf-8") as fh:
        fh.write(
            "from src.calc import inc\n"
            "def test_pos(): assert inc(1) == 2\n"
            "def test_neg(): assert inc(-2) == -1\n"
            "def test_bnd(): assert inc(0) == 1\n"
            "def test_res(): assert inc(10) == 11\n"
        )
    plan_rel = ".synapse/plans/client-m2.md"
    os.makedirs(os.path.join(client_repo, ".synapse", "plans"), exist_ok=True)
    with open(os.path.join(client_repo, plan_rel), "w", encoding="utf-8") as fh:
        fh.write(
            "# Fast-Track Micro-Plan: Client Inc\n\n"
            "## 1. Affected Files & Blast Radius\n"
            "| Action | File | Scope |\n|---|---|---|\n"
            "| `[MODIFY]` | `src/calc.py` (AST: inc) | Increment |\n\n"
            "## 2. Data Flow & Interface Signatures\n"
            "```python\ndef inc(v: int) -> int:\n    ...\n```\n\n"
            "## 3. Atomic Milestones\n"
            "### Milestone 1: Inc\n"
            "- **Node ID:** `M1` | **depends_on:** `[]`\n"
            "- **Compute Tier:** `[Model: Reasoning | Thinking: High]`\n"
            "- **Write Set:** `['src/calc.py', 'tests/test_calc.py']`\n"
            "- **Rollback Hook:** `git diff -- src/calc.py tests/test_calc.py`\n"
            f"- **Pass Gate:** `{sys.executable} -m pytest tests/test_calc.py -q`\n\n"
            "## 4. Verification Matrix\n"
            f"`{sys.executable} -m pytest tests/test_calc.py -q`\n"
        )
    subprocess.run(["git", "add", "."], cwd=client_repo, capture_output=True, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=client_repo, capture_output=True, check=True)

    run_env = os.environ.copy()
    run_env["PYTHONIOENCODING"] = "utf-8"
    run_env.pop("PYTHONPATH", None)

    def _invoke_wheel_cli(cli_args: list, cwd_dir: str) -> subprocess.CompletedProcess:
        runner = (
            "import sys; "
            f"sys.path.insert(0, {site_dir!r}); "
            "from tools.core.cli import main; "
            f"sys.argv = ['agent-qa'] + {cli_args!r}; "
            "sys.exit(main())"
        )
        return subprocess.run(
            [sys.executable, "-c", runner],
            cwd=cwd_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=run_env,
            timeout=60,
        )

    # 1. Invoke from client subdirectory using client-root-relative plan path
    subdir = os.path.join(client_repo, "src")
    proc_sub = _invoke_wheel_cli(
        ["solo", "--from-plan", plan_rel, "--allow-replay", "--no-sandbox", "--json"],
        cwd_dir=subdir,
    )
    assert proc_sub.returncode == 0, f"Wheel --from-plan from subdir failed:\n{proc_sub.stdout}\n{proc_sub.stderr}"
    sub_payload = json.loads(proc_sub.stdout)
    assert sub_payload["plan_execution"]["passed"] is True
    assert os.path.realpath(sub_payload["plan_execution"]["decision_log_path"]).startswith(os.path.realpath(client_repo))
    assert os.path.isfile(os.path.join(client_repo, "decisions.tsv"))
    assert os.path.isfile(os.path.join(client_repo, "reports", "code_review_receipt.json"))

    # 2. Invoke from a linked git worktree of client_repo
    wt_dir = str(tmp_path / "client_linked_wt")
    subprocess.run(["git", "worktree", "add", "-b", "wt-m2", wt_dir], cwd=client_repo, capture_output=True, check=True)
    proc_wt = _invoke_wheel_cli(
        ["solo", "--from-plan", plan_rel, "--allow-replay", "--no-sandbox", "--json"],
        cwd_dir=os.path.join(wt_dir, "src"),
    )
    assert proc_wt.returncode == 0, f"Wheel --from-plan from linked worktree failed:\n{proc_wt.stdout}\n{proc_wt.stderr}"
    wt_payload = json.loads(proc_wt.stdout)
    assert os.path.realpath(wt_payload["plan_execution"]["decision_log_path"]).startswith(os.path.realpath(wt_dir))

    # 3. Invoke outside any git repo with ambiguous relative plan -> structured error, exit 1
    outside_dir = str(tmp_path / "outside_non_repo")
    os.makedirs(outside_dir, exist_ok=True)
    proc_out = _invoke_wheel_cli(
        ["solo", "--from-plan", "ambiguous.md", "--json"],
        cwd_dir=outside_dir,
    )
    assert proc_out.returncode != 0
    out_payload = json.loads(proc_out.stdout)
    assert out_payload["plan_execution"]["passed"] is False
    assert out_payload["plan_execution"].get("error")

    # 4. Wheel package directory checksums must remain completely untouched
    assert _tree_checksums(site_dir) == before_pkg_sums


def test_m92_wheel_ships_network_signature_and_runs_qa_network_status_offline(built_wheel):
    """TC-58: Built wheel ships tools/network_signature.js and runs qa network status offline."""
    _res, wheels = built_wheel
    wheel_path = wheels[0]
    with zipfile.ZipFile(wheel_path, "r") as zf:
        names = set(zf.namelist())
        assert "tools/network_signature.js" in names
        assert not any(n.startswith("tools/hub/") for n in names)
    with tempfile.TemporaryDirectory() as isolated_env:
        with zipfile.ZipFile(wheel_path, "r") as zf:
            zf.extractall(isolated_env)
        runner = (
            "import sys; "
            f"sys.path.insert(0, r'{isolated_env}'); "
            "from tools.core.cli import main; "
            "sys.argv = ['agent-qa', 'qa', 'network', 'status', '--json']; "
            "raise SystemExit(main())"
        )
        iso_env = {**os.environ, "PYTHONIOENCODING": "utf-8", "SYNAPSE_OFFLINE": "1", "PYTHONPATH": ""}
        proc = subprocess.run(
            [sys.executable, "-S", "-c", runner],
            cwd=isolated_env,
            env=iso_env,
            capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
        assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"
        assert json.loads(proc.stdout)["network_v1"]["mode"] == "private"
        assert not (Path(isolated_env) / ".synapse").exists()

        smoke_script = "\n".join([
            "import hashlib, json, sys, tempfile",
            "from pathlib import Path",
            f"sys.path.insert(0, {str(isolated_env)!r})",
            "from tools.orchestration import network_trust as nt, network_bundle as nb, network_inbox as ni, network_policy as np_mod, network_admission as na",
            "kp = nt.generate_ed25519_keypair()",
            "payload = nt.canonical_manifest_bytes({'audience': 'community', 'sequence': 1, 'domain': 'web_pom'})",
            "sig = nt.sign_bytes_with_node(payload, kp['private_key_pem'])",
            "assert nt.verify_signature_with_node(payload, sig, kp['public_key_pem']) is True",
            "tampered = nt.canonical_manifest_bytes({'audience': 'community', 'sequence': 2, 'domain': 'web_pom'})",
            "assert nt.verify_signature_with_node(tampered, sig, kp['public_key_pem']) is False",
            "with tempfile.TemporaryDirectory() as td:",
            "    inbox = ni.QuarantineInbox(Path(td), project_scope='wheel-smoke')",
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
            cwd=isolated_env,
            env=iso_env,
            capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
        assert smoke.returncode == 0, f"{smoke.stdout}\n{smoke.stderr}"
        assert smoke.stdout.strip() == "OK"
