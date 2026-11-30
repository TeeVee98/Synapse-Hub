# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

import subprocess
from contextlib import nullcontext

import pytest
from pathlib import Path

import test_release_engineering_and_packaging as packaging


def test_boundary_cleanup_preserves_parallel_and_preexisting_build_data(tmp_path, monkeypatch):
    module = packaging
    monkeypatch.setattr(module, "REPO_ROOT", str(tmp_path))
    active_metadata = tmp_path / "synapse_hub.egg-info"
    unrelated = tmp_path / "synapse-hub-local"
    for path in (active_metadata, unrelated):
        path.mkdir()
        (path / "marker").write_text("active", encoding="utf-8")

    packaging.TestReleaseEngineeringAndPackaging.tearDownClass()

    assert (active_metadata / "marker").read_text(encoding="utf-8") == "active"
    assert (unrelated / "marker").read_text(encoding="utf-8") == "active"


@pytest.mark.parametrize("exit_code", [0, 1])
def test_cli_positive_success_and_negative_build_failure(tmp_path, monkeypatch, exit_code):
    class Build(packaging.TestReleaseEngineeringAndPackaging):
        pass

    monkeypatch.setattr(packaging, "REPO_ROOT", str(tmp_path))
    metadata = tmp_path / "synapse_hub.egg-info"

    def build(args, **kwargs):
        metadata.mkdir()
        output = Path(args[args.index("--outdir") + 1])
        if exit_code == 0:
            (output / f"synapse_hub-{packaging.CURRENT_VERSION}-py3-none-any.whl").touch()
            (output / f"synapse_hub-{packaging.CURRENT_VERSION}.tar.gz").touch()
        return subprocess.CompletedProcess(args, exit_code, "", "build error")

    monkeypatch.setattr(subprocess, "run", build)
    expected = pytest.raises(RuntimeError, match="build error") if exit_code else nullcontext()
    try:
        with expected:
            Build.setUpClass()
            assert Build.wheel_path.is_file() and Build.sdist_path.is_file()
        assert not metadata.exists()
    finally:
        Build.doClassCleanups()
