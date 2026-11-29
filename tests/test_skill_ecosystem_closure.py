#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

import json
from pathlib import Path

import pytest


def closure_api():
    from importlib.util import find_spec
    assert find_spec("tools.core.skill_ecosystem_closure") is not None
    from tools.core.skill_ecosystem_closure import verify_skill_ecosystem_closure
    return verify_skill_ecosystem_closure


def test_positive_real_catalog():
    root = Path(__file__).resolve().parents[1]
    domains = tuple(json.loads((root / "skills_manifest.json").read_text())["domains"])
    result = closure_api()(str(root), domains)
    assert (result.indexed_skill_count, result.registered_route_count) == (58, 65)
    assert result.lockfile_verified
    assert result.sk_risk_score == result.broken_links_count == 0
    assert len(result.deleted_skill_ids) == 3
    assert len(result.created_skill_ids) == 4
    assert result.catalog_deltas["graphql-and-grpc-testing"] == "created"


def test_boundary_missing_catalog(tmp_path):
    verify = closure_api()
    with pytest.raises(ValueError, match="skills_index"):
        verify(str(tmp_path), ())


def test_negative_domain_inventory():
    with pytest.raises(ValueError, match="domain"):
        closure_api()(str(Path(__file__).resolve().parents[1]), ("unknown",))
