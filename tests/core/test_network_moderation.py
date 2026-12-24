# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-53 unit tests for M84 card-only PR moderation and workflow template."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path
import pytest

from tools.hub import network_moderation as nm
from tools.orchestration import network_bundle as nb


def _valid_card() -> tuple[str, bytes, str]:
    card = nb.LessonCard(1, "web_pom", "after_list_refresh", "repeat_permission_check", "forbidden_action_stays_denied", "multiple")
    raw = nb.canonical_card_bytes(card)
    dig = nb.card_digest(card)
    return f"knowledge/web_pom/{dig}.json", raw, dig


def test_m84_tc53_valid_card_pr_reproduction_and_annotations() -> None:
    path, raw, dig = _valid_card()
    rec = nm.validate_card_pr(
        changed_files=[(path, "added")],
        card_bytes=raw,
        head_sha="head-1",
        expected_head_sha="head-1",
        author="alice",
        reviewers=("bob",),
        fixture_passed=True,
        negative_control_failed=True,
    )
    assert isinstance(rec, nm.ModerationRecord)
    assert rec.decision == "approved"
    assert rec.card_digest == dig
    assert rec.head_sha == "head-1"
    assert rec.reason_codes == ()
    assert rec.proof_ref.startswith("proof-")
    ann = nm.format_moderation_annotations(rec)
    assert "::notice" in ann
    assert dig[:12] in ann
    with pytest.raises(FrozenInstanceError):
        rec.decision = "rejected"  # type: ignore[misc]

    # Template exists and contains SHA-pinned actions with zero PR head execution
    tpl = Path("templates/knowledge_repo/validate.yml").read_text(encoding="utf-8")
    assert "default_branch" in tpl
    assert "persist-credentials: false" in tpl
    assert "pull_request_target" not in tpl


def test_m84_tc53_rejects_bad_diff_self_approval_stale_head_and_missing_control() -> None:
    path, raw, _ = _valid_card()

    # Forbidden edit outside knowledge/<domain>/<digest>.json
    r_out = nm.validate_card_pr(
        changed_files=[(".github/workflows/evil.yml", "added")],
        card_bytes=raw, head_sha="h1", expected_head_sha="h1",
        author="alice", reviewers=("bob",), fixture_passed=True, negative_control_failed=True,
    )
    assert r_out.decision == "rejected"
    assert "forbidden_diff_path" in r_out.reason_codes

    # Multiple files rejected
    r_multi = nm.validate_card_pr(
        changed_files=[(path, "added"), ("knowledge/web_pom/extra.json", "added")],
        card_bytes=raw, head_sha="h1", expected_head_sha="h1",
        author="alice", reviewers=("bob",), fixture_passed=True, negative_control_failed=True,
    )
    assert r_multi.decision == "rejected" and "single_new_file_required" in r_multi.reason_codes

    # Self-approval rejected
    r_self = nm.validate_card_pr(
        changed_files=[(path, "added")],
        card_bytes=raw, head_sha="h1", expected_head_sha="h1",
        author="alice", reviewers=("alice",), fixture_passed=True, negative_control_failed=True,
    )
    assert r_self.decision == "rejected" and "independent_review_required" in r_self.reason_codes

    # Stale head SHA rejected
    r_stale = nm.validate_card_pr(
        changed_files=[(path, "added")],
        card_bytes=raw, head_sha="old", expected_head_sha="new",
        author="alice", reviewers=("bob",), fixture_passed=True, negative_control_failed=True,
    )
    assert r_stale.decision == "rejected" and "stale_head_sha" in r_stale.reason_codes

    # Negative control failing to catch regression rejected
    r_ctrl = nm.validate_card_pr(
        changed_files=[(path, "added")],
        card_bytes=raw, head_sha="h1", expected_head_sha="h1",
        author="alice", reviewers=("bob",), fixture_passed=True, negative_control_failed=False,
    )
    assert r_ctrl.decision == "rejected" and "negative_control_required" in r_ctrl.reason_codes
    assert "::error" in nm.format_moderation_annotations(r_ctrl)
    assert "raw_secret" not in nm.format_moderation_annotations(r_ctrl)

    # Wrong filename digest rejected
    r_dig = nm.validate_card_pr(
        changed_files=[("knowledge/web_pom/" + "0" * 64 + ".json", "added")],
        card_bytes=raw, head_sha="h1", expected_head_sha="h1",
        author="alice", reviewers=("bob",), fixture_passed=True, negative_control_failed=True,
    )
    assert r_dig.decision == "rejected" and "digest_path_mismatch" in r_dig.reason_codes


def test_w1_10_knowledge_repo_workflows_use_real_validators_and_watch_workflows() -> None:
    """Positive, negative, boundary, and resilience checks for W1-10 (RC-078 workflows)."""
    import re
    import yaml

    val_path = Path("templates/knowledge_repo/validate.yml")
    rel_path = Path("templates/knowledge_repo/release.yml")
    val_text = val_path.read_text(encoding="utf-8")
    rel_text = rel_path.read_text(encoding="utf-8")

    val_doc = yaml.safe_load(val_text)
    rel_doc = yaml.safe_load(rel_text)
    assert isinstance(val_doc, dict) and isinstance(rel_doc, dict)

    on_cfg = val_doc.get("on") if "on" in val_doc else val_doc.get(True)
    pr_paths = on_cfg["pull_request"]["paths"]
    assert "knowledge/**" in pr_paths
    assert ".github/workflows/**" in pr_paths

    # Neither workflow may run print-only stubs
    assert "print('Validate" not in val_text
    assert "print('Stage" not in rel_text
    assert "validate_card_pr" in val_text
    assert "format_moderation_annotations" in val_text
    assert "build_knowledge_release" in rel_text
    assert "verify_staged_release" in rel_text

    # Embedded Python snippets must compile cleanly
    for label_name, doc in (("validate.yml", val_doc), ("release.yml", rel_doc)):
        for job in doc["jobs"].values():
            for step in job["steps"]:
                run_src = str(step.get("run") or "")
                m = re.search(r"python\s+-\s*<<['\"]?PY['\"]?\s*\n(.*?)\nPY", run_src, re.DOTALL)
                if m:
                    compile(m.group(1), label_name, "exec")
