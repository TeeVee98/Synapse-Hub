#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

from pathlib import Path
from dataclasses import FrozenInstanceError

import pytest
from tools.core import skillspector


def test_positive_workflow_link_and_negative_peer_read():
    policy = getattr(skillspector, "AS3_SCOPE_RULE", None)
    assert policy is not None
    assert policy.rule_id == "AS3"
    assert policy.allow_agent_workflow_rel_links and policy.disallow_peer_domain_snooping
    source = Path(skillspector._REPO_ROOT) / "README.md"
    link = "[review](.agent/skills/review/SKILL.md)"
    assert not any(f.rule_id == "AS3" for f in skillspector.scan_text_patterns(str(source), link))
    assert any(f.rule_id == "AS3" for f in skillspector.scan_text_patterns(str(source), "read skills/example/SKILL.md"))
    with pytest.raises(FrozenInstanceError):
        policy.rule_id = "other"


def test_boundary_empty_reference():
    assert skillspector.scan_text_patterns("empty.md", "") == []
