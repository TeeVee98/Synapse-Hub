#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Unit tests for Gate 2: Path Portability Sentinel."""

import os
import shutil
import tempfile
import unittest

from tools.core.gates.gate_02_portability import Gate02Portability, gate_2_path_portability


class TestGate02Portability(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="synapse_test_gate2_")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_relative_paths_pass(self):
        file_path = os.path.join(self.temp_dir, "portable.ts")
        with open(file_path, "w", encoding="utf-8") as f:
            f.write("import { foo } from '../utils/helper';\nconst relPath = './data/fixture.json';\n")

        self.assertTrue(gate_2_path_portability(self.temp_dir, mode="TARGET"))
        gate = Gate02Portability()
        res = gate.execute(self.temp_dir, mode="TARGET")
        self.assertTrue(res.passed)

    def test_absolute_windows_user_path_fails(self):
        file_path = os.path.join(self.temp_dir, "non_portable.ts")
        win_path = "C:\\" + "Users" + "\\JohnDoe\\project\\data.json"
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(f"const localFile = '{win_path}';\n")

        self.assertFalse(gate_2_path_portability(self.temp_dir, mode="TARGET"))
        gate = Gate02Portability()
        res = gate.execute(self.temp_dir, mode="TARGET")
        self.assertFalse(res.passed)

    def test_absolute_unix_user_path_fails(self):
        file_path = os.path.join(self.temp_dir, "unix_abs.py")
        unix_path = "/" + "home" + "/johndoe/workspace/target"
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(f"ABS_DIR = '{unix_path}'\n")

        self.assertFalse(gate_2_path_portability(self.temp_dir, mode="TARGET"))


    def test_review_receipt_metadata_and_source_paths(self):
        local = "/" + "home" + "/developer/repo"
        header = "ts\tphase\tdecision\twhy\tevidence\tresult\n"
        row = f"now\tREVIEW\tverified\tpost-code audit\t{local}/reports/code_review_receipt.json\tPASS\n"
        log = os.path.join(self.temp_dir, "decisions.tsv")
        with open(log, "w", encoding="utf-8") as stream:
            stream.write(header + row)
        self.assertTrue(gate_2_path_portability(self.temp_dir))
        with open(log, "a", encoding="utf-8") as stream:
            stream.write(row.replace("post-code audit", local))
        self.assertFalse(gate_2_path_portability(self.temp_dir))

    def test_invalid_git_pointer_is_still_scanned(self):
        with open(os.path.join(self.temp_dir, ".git"), "w", encoding="utf-8") as stream:
            stream.write("gitdir: /" + "home/developer/stale")
        self.assertFalse(gate_2_path_portability(self.temp_dir))

    def test_url_routes_and_binary_files_do_not_false_positive_while_dotted_user_fails(self):
        route_sample = "/us" + "ers/settings/home"
        url_sample = "https://example.com/us" + "ers/admin/profile"
        with open(os.path.join(self.temp_dir, "routes.ts"), "w", encoding="utf-8") as stream:
            stream.write(f'const api = "{url_sample}";\nconst r = "{route_sample}";\n')
        with open(os.path.join(self.temp_dir, "blob.bin"), "wb") as stream:
            stream.write(b"\x00\x01\x02/" + b"Users/binary/fake\x00")
        self.assertTrue(gate_2_path_portability(self.temp_dir, mode="TARGET"))

        dotted = "/" + "Users/john.doe/project"
        with open(os.path.join(self.temp_dir, "bad_dotted.py"), "w", encoding="utf-8") as stream:
            stream.write(f'P = "{dotted}"\n')
        self.assertFalse(gate_2_path_portability(self.temp_dir, mode="TARGET"))


if __name__ == "__main__":
    unittest.main()


def test_m12_positive_negative_boundary_and_cli_linked_checkout_git_pointer_is_metadata_only(tmp_path, monkeypatch):
    import re
    import subprocess

    from tools.core.gates import gate_02_portability as portability

    root = tmp_path / "source repo"
    root.mkdir()

    def git(*args):
        subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=True)

    git("init", "-q")
    git("-c", "user.email=qa@example.test", "-c", "user.name=QA",
        "commit", "--allow-empty", "-qm", "base")
    checkout = tmp_path / "linked checkout"
    git("worktree", "add", "-q", "--detach", str(checkout), "HEAD")
    monkeypatch.setattr(portability, "FORBIDDEN_PATH_PATTERNS", [(re.compile(r"^gitdir: "), "fixture path")])
    assert (checkout / ".git").is_file()
    assert portability.gate_2_path_portability(str(checkout), mode="HUB")
    (checkout / "config.txt").write_text("gitdir: machine-specific fixture\n", encoding="utf-8")
    assert not portability.gate_2_path_portability(str(checkout), mode="HUB")


def test_m12_invalid_pointer_and_git_failure_are_not_exempt(tmp_path, monkeypatch):
    import re
    from types import SimpleNamespace

    from tools.core.gates import gate_02_portability as portability

    (tmp_path / ".git").write_text("gitdir: invalid fixture\n", encoding="utf-8")
    monkeypatch.setattr(portability, "FORBIDDEN_PATH_PATTERNS", [(re.compile(r"^gitdir: "), "fixture path")])
    monkeypatch.setattr(portability.subprocess, "run", lambda *a, **kw: SimpleNamespace(returncode=0, stdout="false"))
    assert not portability.gate_2_path_portability(str(tmp_path), mode="HUB")

    def missing_git(*args, **kwargs):
        raise FileNotFoundError("git is missing")

    monkeypatch.setattr(portability.subprocess, "run", missing_git)
    assert not portability.gate_2_path_portability(str(tmp_path), mode="HUB")
