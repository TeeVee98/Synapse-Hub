# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Path handling for the reversible npm metadata staging area."""

import os
from pathlib import Path

from tools.core import cu_payload


def test_stage_directory_preserves_drive_and_share_roots(tmp_path):
    stage = Path(".synapse/runtime/cu_pack_stage")
    if os.name != "nt":
        assert cu_payload._pack_stage_dir(tmp_path) == tmp_path / stage
        return
    for local, extended in (
        (r"C:\client", r"\\?\C:\client"),
        (r"\\server\share\client", r"\\?\UNC\server\share\client"),
    ):
        expected = Path(extended) / stage
        assert cu_payload._pack_stage_dir(Path(local)) == expected
        assert cu_payload._pack_stage_dir(Path(extended)) == expected
