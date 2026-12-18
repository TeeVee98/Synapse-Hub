# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

from pathlib import Path

import pytest


@pytest.mark.parametrize("terms", [
    ("MACOS_ARM_XLARGE", "MACOS_CAPACITY_RECOVERY", "default off", "one retry"),
    ("cancelled", "process_timeout", "assertion", "superseded"),
    ("unknown", "zero steps", "unassigned"),
    ("gh api", "attempts/", "annotations", "head_sha"),
])
def test_mac_runbook(terms):
    files = list((Path(__file__).resolve().parents[2] / "docs/adr").glob("ADR-0073-*.md"))
    assert len(files) == 1
    body = files[0].read_text(encoding="utf-8")
    for term in terms:
        assert term in body
