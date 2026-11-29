#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

from dataclasses import FrozenInstanceError

import pytest
from tools.core import skill_router


def test_positive_action_and_negative_inquiry():
    spec = getattr(skill_router, "ROUTER_AUDIT_SPEC", None)
    assert spec is not None
    assert "benchmark" in spec.added_en_action_verbs
    assert {"review", "senior-code-review"} <= set(spec.disambiguated_skill_ids)
    for verb in spec.added_en_action_verbs:
        assert skill_router.classify_intent_stateless(f"Please {verb} the fixture") == "ACTION"
        assert skill_router.classify_intent_stateless(f"What does {verb} mean?") == "INQUIRY"


def test_boundary_and_interleaved_calls():
    classify = getattr(skill_router, "classify_intent_stateless", None)
    assert callable(classify)
    assert classify("") == "INQUIRY"
    assert classify("/review the diff") == "DIAGNOSTIC"
    assert classify("") == skill_router.classify_intent("") == "INQUIRY"
    with pytest.raises(FrozenInstanceError):
        skill_router.ROUTER_AUDIT_SPEC.stateless_cache_reset = False
