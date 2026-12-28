# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98).
# SPDX-License-Identifier: MIT
"""Validate shipping artifacts separately from the source checkout."""
import json
import os
import shutil
import subprocess
import sys
import tarfile
import venv
from pathlib import Path
from zipfile import ZipFile

import pytest

from test_packaged_mcp import exercise_stdio
from tools.lint.npm_package_budget_sentinel import BUDGET_PROFILES

ROOT = Path(__file__).resolve().parents[2]
MEDIA = ("synapse/media/synapse-demo.webp", "synapse/media/synapse-demo.vi.webp")


@pytest.fixture(scope="module")
def package(tmp_path_factory):
    folder = tmp_path_factory.mktemp("npm_package")
    result = subprocess.run([shutil.which("npm.cmd" if os.name == "nt" else "npm"), "pack",
                             "--json", "--ignore-scripts", "--pack-destination", str(folder)],
                            cwd=ROOT, capture_output=True, encoding="utf-8", timeout=90, check=True)
    record = json.loads(result.stdout)[0]
    budget = BUDGET_PROFILES["p2"]
    assert record["entryCount"] <= budget.max_file_count
    assert record["size"] <= budget.max_tarball_bytes
    assert record["unpackedSize"] <= budget.max_unpacked_bytes
    with tarfile.open(folder / record["filename"]) as archive:
        for member in archive.getmembers():
            assert member.isfile() and (folder / member.name).resolve().is_relative_to(folder)
            dest = folder / member.name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(archive.extractfile(member).read())
    return folder / "package"


def test_positive_npm_stdio(package, tmp_path, monkeypatch):
    assert (package / "tools/mcp/mcp_server.py").is_file()
    venv.create(tmp_path / "env", with_pip=False)
    scripts = tmp_path / "env" / ("Scripts" if os.name == "nt" else "bin")
    monkeypatch.setenv("PATH", str(scripts) + os.pathsep + os.environ["PATH"])
    command = ["node", str(package / "bin/agent-qa.js")]
    help_result = subprocess.run([*command, "mcp-serve", "--help"], cwd=tmp_path, timeout=30,
                                 capture_output=True, text=True, encoding="utf-8")
    assert help_result.returncode == 0 and "--transport" in help_result.stdout
    exercise_stdio([*command, "mcp"], tmp_path, expect_optional_present=True)


def test_media_in_npm(package):
    for name in MEDIA:
        assert (package / name).is_file(), name
        assert (package / name).read_bytes() == (ROOT / name).read_bytes()


def test_media_in_wheel(tmp_path):
    # Keep wheel build state private when pytest workers run concurrently.
    source = tmp_path / "source"
    source.mkdir()
    for name in ("pyproject.toml", "README.md", "README.en.md", "LICENSE", "NOTICE"):
        shutil.copy2(ROOT / name, source)
    shutil.copytree(ROOT / "synapse", source / "synapse")
    subprocess.run([sys.executable, "-m", "build", "--wheel", "--no-isolation"],
                   cwd=source, capture_output=True, timeout=90, check=True)
    with ZipFile(next((source / "dist").glob("*.whl"))) as archive:
        for name in MEDIA:
            assert name in archive.namelist()
            assert archive.read(name) == (ROOT / name).read_bytes()


def test_media_boundary_valid_distinct_webp():
    blobs = [(ROOT / name).read_bytes() for name in MEDIA]
    assert blobs[0] != blobs[1]
    for data in blobs:
        assert data[:4] == b"RIFF" and data[8:12] == b"WEBP"
        assert int.from_bytes(data[4:8], "little") + 8 == len(data)
        assert len(data) > 1024
