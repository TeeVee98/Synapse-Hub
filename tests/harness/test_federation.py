# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Unit tests for M76 anonymized cross-spoke federation and executable rejection."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path
import pytest

from tools.harness import experience_library as el
from tools.harness import federation as fed
from tools.harness.surface import SurfaceSpec
from tools.hub.federated_knowledge_lake import FederatedKnowledgeLake


def _surface() -> SurfaceSpec:
    return SurfaceSpec(
        name="fed-surface",
        always_on_paths=("AGENTS.md",),
        skill_roots=("skills",),
        script_roots=("tools/harness",),
        always_on_max=4096,
    )


def _entry(
    entry_id: str,
    *,
    verdict: str = "helped",
    domain: str = "web_pom",
    lesson: str = "Use explicit wait events instead of static delays.",
    cue: str = "hydration wait",
    component: str = "tools/harness/helper.py",
) -> el.LibraryEntry:
    return el.LibraryEntry(
        entry_id=entry_id,
        task_id="t1",
        task_seq=1,
        domain=domain,
        verdict=verdict,
        component=component,
        cue=cue,
        lesson=lesson,
        evidence="verdict=helped; components=1",
        created_at=1_700_000_000,
        source_hash="a" * 16,
        loop_mode="agg",
    )


def test_m76_tc43_opt_in_export_scrubs_paths_secrets_canaries_and_excludes_confounded() -> None:
    posix_sample = "/" + "home/alice/proj/a.py"
    win_sample = "D:\\SecretRepo\\tests\\page.py"
    entries = [
        _entry(
            "el-good",
            lesson=f"Fixed {win_sample} and {posix_sample} with CANARY_TOKEN_99 and api_key=abc123456789.",
        ),
        _entry("el-conf", verdict="confounded", component="", lesson="Mixed multi edit."),
    ]
    lake = FederatedKnowledgeLake(db_path=":memory:")
    bundle = fed.export_anonymized_bundle(entries, project_scope="proj-a", opt_in=True, lake=lake)
    assert isinstance(bundle, fed.FederationBundle)
    assert bundle.bundle_id.startswith("fed-")
    assert bundle.lesson_count == 1
    assert bundle.executables_rejected == 0
    assert bundle.scrubbed_count == 1
    assert bundle.lessons[0]["component"] == "surface_guidance"
    assert len(bundle.digest_sha256) == 64
    clean_bundle = fed.export_anonymized_bundle(
        [_entry("el-clean", component="AGENTS.md", lesson="Keep guidance plain café.")],
        project_scope="proj-a",
        opt_in=True,
    )
    assert clean_bundle.scrubbed_count == 0
    assert clean_bundle.lessons[0]["component"] == "AGENTS.md"
    import hashlib
    import json
    exp_dig = hashlib.sha256(
        json.dumps(list(clean_bundle.lessons), sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()
    assert clean_bundle.digest_sha256 == exp_dig
    exported_text = bundle.lessons[0]["lesson"]
    assert "D:\\SecretRepo" not in exported_text
    assert posix_sample not in exported_text
    assert "CANARY_TOKEN_99" not in exported_text
    assert "abc123456789" not in exported_text
    assert "[PATH]" in exported_text
    assert "[REDACTED]" in exported_text
    rows = lake.query(domain="web_pom")
    assert len(rows) == 1
    with pytest.raises(FrozenInstanceError):
        bundle.lesson_count = 0  # type: ignore[misc]


def test_m76_tc43_import_rejects_executables_plugins_hooks_and_quarantines_unverified() -> None:
    raw_bundle = fed.export_anonymized_bundle(
        [_entry("el-safe", lesson="Check response schema fields explicitly.")],
        project_scope="spoke-a",
        opt_in=True,
    )
    payload = {
        "bundle_id": raw_bundle.bundle_id,
        "digest_sha256": raw_bundle.digest_sha256,
        "lessons": [
            *raw_bundle.lessons,
            {"entry_id": "bad-ts", "domain": "web_pom", "component": "plugins/evil.ts", "cue": "x", "lesson": "import x"},
            {"entry_id": "bad-hk", "domain": "web_pom", "component": ".codex/hooks.json", "cue": "x", "lesson": "{}"},
            {"entry_id": "bad-py", "domain": "web_pom", "component": "scripts/run.py", "cue": "x", "lesson": "print(1)"},
            {"entry_id": "bad-sh", "domain": "web_pom", "component": "scripts/run.sh", "cue": "x", "lesson": "echo 1"},
        ],
    }
    imported = fed.import_anonymized_bundle(
        payload,
        surface=_surface(),
        target_project="spoke-b",
        opt_in=True,
        verify_digest=False,
    )
    assert imported.lesson_count == 1
    assert imported.executables_rejected == 4
    assert imported.quarantined_status == "unverified"
    assert imported.lessons[0]["verification_status"] == "unverified"
    assert imported.lessons[0]["project_scope"] == "spoke-b"

    # Strict digest verification rejects tampered payload
    with pytest.raises(ValueError, match="digest"):
        fed.import_anonymized_bundle(payload, surface=_surface(), target_project="spoke-b", opt_in=True)

    # Valid roundtrip passes digest verification and keeps unverified status
    clean_payload = {
        "bundle_id": raw_bundle.bundle_id,
        "digest_sha256": raw_bundle.digest_sha256,
        "lessons": list(raw_bundle.lessons),
    }
    ok_imp = fed.import_anonymized_bundle(clean_payload, surface=_surface(), target_project="spoke-b", opt_in=True)
    assert ok_imp.lesson_count == 1
    assert ok_imp.executables_rejected == 0
    assert ok_imp.lessons[0]["verification_status"] == "unverified"


def test_m76_tc43_negative_opt_out_and_missing_fields_fail_closed() -> None:
    with pytest.raises(ValueError, match="opt-in"):
        fed.export_anonymized_bundle([_entry("e1")], project_scope="p1")
    with pytest.raises(ValueError, match="opt-in"):
        fed.export_anonymized_bundle([_entry("e1")], project_scope="p1", opt_in=False)
    with pytest.raises(ValueError, match="opt-in"):
        fed.import_anonymized_bundle({"lessons": []}, surface=_surface(), target_project="p2", opt_in=False)
    with pytest.raises(ValueError, match="project_scope"):
        fed.export_anonymized_bundle([_entry("e1")], project_scope="  ", opt_in=True)
    with pytest.raises(ValueError, match="target_project"):
        fed.import_anonymized_bundle({"lessons": []}, surface=_surface(), target_project="", opt_in=True)
    assert fed.is_executable_or_hook_entry({"component": "plugins/a.ts"}) is True
    assert fed.is_executable_or_hook_entry({"component": "hooks.json"}) is True
    assert fed.is_executable_or_hook_entry({"component": "../escape.md"}) is True
    assert fed.is_executable_or_hook_entry({"component": ""}) is False
    assert fed.is_executable_or_hook_entry({"component": "AGENTS.md"}) is False


def test_w4_08_positive_boundary_cli_and_resilience_federation_surface_leak_and_harness_routes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """W4-08 (RC-064, RC-068): Preserve clean QA tokens, reject leak/immutable federation imports, quarantine writes, report bool/NaN, evolve prefix, double replay."""
    import json
    from tools.orchestration import qa_platform

    # RC-068 Positive: benign QA strings preserved uncorrupted through export & import
    clean_text = "HTTP 404 KEEP_BASE ISO_29119_PART3"
    bundle = fed.export_anonymized_bundle(
        [_entry("el-benign", lesson=clean_text)],
        project_scope="spoke-a",
        opt_in=True,
    )
    assert bundle.lessons[0]["lesson"] == clean_text
    assert bundle.scrubbed_count == 0

    # RC-068 Negative: import rejects None surface, immutable paths, and banned measurement terms (leaks_rejected >= 1)
    with pytest.raises(ValueError, match="surface"):
        fed.import_anonymized_bundle(
            {"bundle_id": "fed-x", "lessons": []},
            surface=None,
            target_project="spoke-b",
            opt_in=True,
            verify_digest=False,
        )
    bad_lessons = [
        {"entry_id": "ok-1", "domain": "web_pom", "component": "AGENTS.md", "cue": "c", "lesson": clean_text, "evidence": "e"},
        {"entry_id": "imm-1", "domain": "web_pom", "component": "tools/core/verify_all.py", "cue": "c", "lesson": "x", "evidence": "e"},
        {"entry_id": "leak-1", "domain": "web_pom", "component": "AGENTS.md", "cue": "raise grader score", "lesson": "x", "evidence": "e"},
        {"entry_id": "can-1", "domain": "web_pom", "component": "AGENTS.md", "cue": "c", "lesson": "CANARY_SECRET_42", "evidence": "e"},
    ]
    imp = fed.import_anonymized_bundle(
        {"bundle_id": "fed-mix", "lessons": bad_lessons},
        surface=_surface(),
        target_project="spoke-b",
        opt_in=True,
        verify_digest=False,
    )
    assert imp.lesson_count == 1
    assert imp.lessons[0]["lesson"] == clean_text
    assert imp.executables_rejected == 1
    assert imp.leaks_rejected == 2

    # RC-064 & RC-068 CLI routes
    monkeypatch.chdir(tmp_path)
    runs_file = tmp_path / "runs.json"
    runs_file.write_text(
        json.dumps([
            {"k": 1, "verify_ok": True, "pytest_ok": True, "mutation_score": 88.0, "delta_mutation": 2.0},
            {"k": 1, "verify_ok": True, "pytest_ok": True, "mutation_score": 90.0, "delta_mutation": 4.0},
            {"k": True, "verify_ok": True, "pytest_ok": True, "mutation_score": 90.0, "delta_mutation": float("nan")},
            {"k": 1, "verify_ok": True, "pytest_ok": True, "mutation_score": float("inf"), "delta_mutation": 1.0},
            {"k": 1, "verify_ok": True, "pytest_ok": True, "mutation_score": True, "delta_mutation": 1.0},
        ]),
        encoding="utf-8",
        newline="\n",
    )
    assert qa_platform.main(["harness", "report", "--runs-file", "runs.json", "--json"]) == 0
    hr = json.loads(capsys.readouterr().out)["harness_report"]
    assert hr["k1_scored_count"] == 2
    assert hr["k1_noise_floor_pt"] == 2.0
    assert hr["unscored_none_count"] == 3

    # Non-empty federation import persists quarantine file; empty writes nothing
    empty_b = tmp_path / "empty.json"
    empty_b.write_text(
        json.dumps({"bundle_id": "fed-empty", "digest_sha256": fed._bundle_digest([]), "lessons": []}),
        encoding="utf-8",
        newline="\n",
    )
    assert qa_platform.main(["harness", "federate", "--bundle-file", "empty.json", "--opt-in", "--project", "p", "--json"]) == 0
    capsys.readouterr()
    assert not (tmp_path / ".synapse").exists()

    nonempty_b = tmp_path / "nonempty.json"
    nonempty_b.write_text(
        json.dumps({"bundle_id": bundle.bundle_id, "digest_sha256": bundle.digest_sha256, "lessons": list(bundle.lessons)}),
        encoding="utf-8",
        newline="\n",
    )
    assert qa_platform.main(["harness", "federate", "--bundle-file", "nonempty.json", "--opt-in", "--project", "p", "--json"]) == 0
    capsys.readouterr()
    q_file = tmp_path / ".synapse/runtime/harness_library/quarantine" / f"{bundle.bundle_id}.json"
    assert q_file.is_file()

    # Evolve dry-run builds real evidence tree in temp dir with verified prefix anchor and zero .synapse/ writes
    ws_ev = tmp_path / "ev_ws"
    ws_ev.mkdir()
    monkeypatch.chdir(ws_ev)
    assert qa_platform.main(["harness", "evolve", "--dry-run", "--json"]) == 0
    ev_out = json.loads(capsys.readouterr().out)
    assert ev_out["evolution_run"]["cache_prefix_verified"] is True
    assert not (ws_ev / ".synapse").exists()

    # Library replay runs forward + reverse double replay deterministically
    assert qa_platform.main(["harness", "library", "--library-action", "replay", "--json"]) == 0
    rep_out = json.loads(capsys.readouterr().out)
    assert rep_out["replay_bound"]["deterministic"] is True
    assert rep_out["replay_bound"]["leaked_future"] == 0
    assert not (ws_ev / ".synapse").exists()
