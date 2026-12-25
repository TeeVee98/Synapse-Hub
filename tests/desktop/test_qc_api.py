# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Contract, grant-binding, and offline audit tests for desktop/qc_api.py and desktop/service.py."""
import hashlib
import io
import json
import os
from pathlib import Path
import time

import pytest


def _stage_file(vault: Path, name: str, content: bytes) -> tuple[str, str]:
    from desktop import qc_store

    with qc_store.QCStore(vault) as store:
        target = store.staging_dir / name
        target.write_bytes(content)
        os.chmod(target, 0o600)
    return name, hashlib.sha256(content).hexdigest()


def _make_grant(purpose: str, project_id: str, digest: str, nonce: str, *, ttl_ms: int = 60_000) -> dict:
    return {
        "purpose": purpose,
        "project_id": project_id,
        "digest": digest,
        "expires_at_ms": int(time.time() * 1000) + ttl_ms,
        "nonce": nonce,
    }


def test_qc_api_full_offline_lifecycle_and_capabilities(tmp_path):
    from desktop import qc_api, qc_store, service

    vault = tmp_path.resolve() / "qa"
    caps = service.request(vault, {"op": "qc_capabilities"})
    assert caps["offline_only"] is True
    assert "qc_case_save" in caps["enabled_ops"]
    assert "qc_report_summary" in caps["enabled_ops"]
    assert "qc_report_export" in caps["enabled_ops"]
    assert isinstance(caps["reserved_ops"], list)

    # Create project -> requirement -> draft case -> lint -> approve -> link -> coverage
    prj = service.request(vault, {"op": "qc_project_save", "name": "Checkout"})
    pid = prj["project_id"]
    assert service.request(vault, {"op": "qc_project_list"})["projects"][0]["project_id"] == pid

    req = service.request(
        vault,
        {
            "op": "qc_requirement_save",
            "project_id": pid,
            "external_id": "AC-01",
            "doc_id": "spec",
            "doc_version": "1.0",
            "source_anchor": "p:1",
            "title": "Coupon",
            "body": "Apply valid coupon SAVE10",
        },
    )
    case = service.request(
        vault,
        {
            "op": "qc_case_save",
            "project_id": pid,
            "case_id": "TC-01",
            "title": "Apply coupon",
            "steps": [{"ordinal": 1, "action": "Enter SAVE10", "expected": "Discount 10% applied"}],
            "requirement_refs": ["AC-01"],
            "preconditions": "Cart has 1 item",
            "test_data": "SAVE10",
            "priority": "P0",
        },
    )
    assert case["status"] == "draft"

    lint = service.request(vault, {"op": "qc_case_lint", "project_id": pid})
    assert "lint_result" in lint

    checklist = service.request(vault, {"op": "qc_checklist_query", "fields": ["email"]})
    assert isinstance(checklist["result"], dict) and checklist["result"]

    approved = service.request(
        vault,
        {
            "op": "qc_case_approve",
            "project_id": pid,
            "case_id": "TC-01",
            "revision": 1,
            "expected_revision": 1,
            "request_id": "api-app-1",
        },
    )
    assert approved["status"] == "approved"

    service.request(
        vault,
        {
            "op": "qc_link_save",
            "project_id": pid,
            "requirement_id": "AC-01",
            "doc_version": "1.0",
            "source_anchor": "p:1",
            "req_digest": req["content_digest"],
            "case_id": "TC-01",
            "case_revision": 1,
            "build_id": "B1",
        },
    )
    cov = service.request(vault, {"op": "qc_coverage_view", "project_id": pid, "candidate_build": "B1"})
    assert cov["designed"] == 1 and cov["total"] == 1 and cov["verified_passed"] == 0

    suite = service.request(
        vault,
        {"op": "qc_suite_save", "project_id": pid, "suite_id": "smoke", "name": "Smoke", "cases": [["TC-01", 1]]},
    )
    assert suite["count"] == 1
    assert len(service.request(vault, {"op": "qc_suite_list", "project_id": pid})["suites"]) == 1

    # Import preview + commit via valid grant binding
    md_bytes = (
        b"| ID | Step | Action | Data | Expected |\n"
        b"| --- | --- | --- | --- | --- |\n"
        b"| TC-02 | 1 | Enter OLD10 | OLD10 | Expired error shown |\n"
    )
    handle, digest = _stage_file(vault, "cases.md", md_bytes)
    grant = _make_grant("import", pid, digest, "nonce-imp-1")
    prev = service.request(
        vault,
        {
            "op": "qc_import_preview",
            "project_id": pid,
            "source_handle": handle,
            "kind": "cases",
            "grant": grant,
        },
    )
    assert prev["errors"] == [] and len(prev["cases"]) == 1
    committed = service.request(
        vault,
        {
            "op": "qc_import_commit",
            "project_id": pid,
            "source_handle": handle,
            "kind": "cases",
            "confirmed": True,
            "request_id": "imp-api-1",
            "grant": grant,
        },
    )
    assert committed["status"] == "committed" and committed["cases_saved"] == 1

    # Replayed grant nonce rejected
    with pytest.raises((qc_store.ValidationError, ValueError), match="nonce|replay|used"):
        service.request(
            vault,
            {
                "op": "qc_import_commit",
                "project_id": pid,
                "source_handle": handle,
                "kind": "cases",
                "confirmed": True,
                "request_id": "imp-api-2",
                "grant": grant,
            },
        )

    # Ensure M23S legacy op stays intact
    assert "queue" in service.request(vault, {"op": "view"})
    assert qc_api.QC_ENABLED_OPS


def test_qc_api_rejects_unknown_ops_fields_expired_and_mismatched_grants(tmp_path, filesystem_alias):
    from desktop import qc_store, service

    vault = tmp_path.resolve() / "qa"
    pid = service.request(vault, {"op": "qc_project_save", "name": "Sec"})["project_id"]
    other_pid = service.request(vault, {"op": "qc_project_save", "name": "Other"})["project_id"]

    # Unknown qc op & disallowed provider/runner verbs
    for bad in (
        {"op": "qc_shell_exec"},
        {"op": "qc_provider_call"},
        {"op": "qc_project_list", "unexpected": "boom"},
        {"op": "qc_case_list", "project_id": pid, "extra_sql": "DROP TABLE"},
    ):
        with pytest.raises((qc_store.ValidationError, ValueError)):
            service.request(vault, bad)

    handle, digest = _stage_file(vault, "g.md", b"| ID | Step | Action | Data | Expected |\n| --- | --- | --- | --- | --- |\n| T1 | 1 | A | d | E |\n")

    # Expired grant
    with pytest.raises((qc_store.ValidationError, ValueError), match="expired"):
        service.request(
            vault,
            {
                "op": "qc_import_preview",
                "project_id": pid,
                "source_handle": handle,
                "kind": "cases",
                "grant": _make_grant("import", pid, digest, "n-exp", ttl_ms=-1000),
            },
        )

    # Wrong project grant
    with pytest.raises((qc_store.ValidationError, ValueError), match="project"):
        service.request(
            vault,
            {
                "op": "qc_import_preview",
                "project_id": pid,
                "source_handle": handle,
                "kind": "cases",
                "grant": _make_grant("import", other_pid, digest, "n-proj"),
            },
        )

    # Digest mismatch
    with pytest.raises((qc_store.ValidationError, ValueError), match="digest"):
        service.request(
            vault,
            {
                "op": "qc_import_preview",
                "project_id": pid,
                "source_handle": handle,
                "kind": "cases",
                "grant": _make_grant("import", pid, "0" * 64, "n-dig"),
            },
        )

    # Traversal source handle rejected
    for bad_name in ("../outside.md", "   ", "..", 123):
        with pytest.raises((qc_store.ValidationError, ValueError)):
            service.request(
                vault,
                {
                    "op": "qc_import_preview",
                    "project_id": pid,
                    "source_handle": bad_name,
                    "kind": "cases",
                    "grant": _make_grant("import", pid, digest, "n-trav"),
                },
            )

    # Malformed grant types/fields rejected
    bad_grants = [
        None,
        {**_make_grant("import", pid, digest, "n-ext"), "extra": 1},
        {**_make_grant("import", pid, digest, "   ")},
        {**_make_grant("import", pid, digest, "n-bool"), "expires_at_ms": True},
        {**_make_grant("import", pid, digest, "n-str"), "expires_at_ms": "9999999999999"},
    ]
    for bg in bad_grants:
        with pytest.raises((qc_store.ValidationError, ValueError)):
            service.request(
                vault,
                {
                    "op": "qc_import_preview",
                    "project_id": pid,
                    "source_handle": handle,
                    "kind": "cases",
                    "grant": bg,
                },
            )

    # Symlink target rejected at grant check
    with qc_store.QCStore(vault) as store:
        outside = tmp_path / "ext.md"
        outside.write_text("secret", encoding="utf-8")
        sym = store.staging_dir / "sym.md"
        filesystem_alias(sym, outside)
    with pytest.raises((qc_store.ValidationError, ValueError), match="symlink"):
        service.request(
            vault,
            {
                "op": "qc_import_preview",
                "project_id": pid,
                "source_handle": "sym.md",
                "kind": "cases",
                "grant": _make_grant("import", pid, digest, "n-sym"),
            },
        )


def test_service_main_offline_audit_and_conflict_exit_codes(tmp_path, monkeypatch, capsys):
    from desktop import service

    vault = tmp_path.resolve() / "qa"
    monkeypatch.setattr(service, "home", lambda: vault)
    monkeypatch.setattr("sys.argv", ["service.py"])
    monkeypatch.setattr("sys.addaudithook", lambda fn: None)

    def _run_main(payload: dict) -> int:
        raw = json.dumps(payload).encode("utf-8")
        monkeypatch.setattr("sys.stdin", type("S", (), {"buffer": io.BytesIO(raw)})())
        return service.main()

    assert _run_main({"op": "qc_capabilities"}) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["offline_only"] is True

    assert _run_main({"op": "qc_project_save", "name": "MainProj"}) == 0
    pid = json.loads(capsys.readouterr().out)["project_id"]
    assert _run_main({
        "op": "qc_case_save",
        "project_id": pid,
        "case_id": "TC-C",
        "title": "Conflict test",
        "steps": [{"ordinal": 1, "action": "A", "expected": "E"}],
    }) == 0
    capsys.readouterr()

    # Stale approve returns exit code 4
    assert _run_main({
        "op": "qc_case_approve",
        "project_id": pid,
        "case_id": "TC-C",
        "revision": 1,
        "expected_revision": 99,
        "request_id": "c-stale",
    }) == 4

    # Offline audit hook blocks socket.connect
    with pytest.raises(PermissionError):
        service.offline("socket.connect", ())


def test_positive_attachment_grant_is_attempt_bound_and_one_use(tmp_path):
    from desktop import qc_runs, qc_store, service
    vault = tmp_path / "vault"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("Evidence")
        case = store.save_case_draft(pid, "T", "Sale", (qc_store.StepDraft(1, "Buy", "Saved"),))
        qc_store.approve_case(store, case, expected_revision=1, request_id="approve")
        run = qc_runs.start_manual(store, pid, [("T", 1)], "B1", "qa", request_id="start")
        aid = run["attempts"][0]["attempt_id"]
    name, digest = _stage_file(vault, "sample.png", b"synthetic")
    cmd = dict(op="qc_run_attach", project_id=pid, attempt_id=aid, source_handle=name, expected_digest=digest)
    with pytest.raises(qc_store.ValidationError, match="grant"):
        service.request(vault, cmd)
    for purpose in ("import", "attachment:wrong"):
        with pytest.raises(qc_store.ValidationError, match="purpose"):
            service.request(vault, {**cmd, "grant": _make_grant(purpose, pid, digest, "e1")})
    cmd["grant"] = _make_grant("attachment:" + aid, pid, digest, "e1")
    result = service.request(vault, cmd)
    assert result["digest"] == digest
    with pytest.raises(qc_store.ValidationError, match="replay"):
        service.request(vault, cmd)


@pytest.mark.parametrize("field,value", [("ordinal", True), ("expected_revision", 1.5),
                                          ("request_id", None), ("attempt_id", [])])
def test_step_identity_is_not_coerced(tmp_path, field, value):
    from desktop import qc_api, qc_store
    command = dict(op="qc_run_step", run_id="run", attempt_id="attempt", ordinal=1,
                   verdict="passed", actual="visible", expected_revision=1, request_id="request")
    command[field] = value
    with pytest.raises(qc_store.ValidationError, match=field):
        qc_api.handle(tmp_path / "qa", command)


def test_snapshot_and_export_match_the_selected_bytes(tmp_path):
    import base64
    import hashlib
    from desktop import qc_api, qc_store
    vault = tmp_path / "qa"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("Selected report")
    scope = dict(project_id=pid, build_id="B1")
    summary = qc_api.handle(vault, dict(op="qc_report_summary", **scope))
    for fmt in ("markdown", "xlsx"):
        reply = qc_api.handle(vault, dict(op="qc_report_export", format=fmt,
                                         snapshot_id=summary["snapshot_id"], **scope))
        raw = base64.b64decode(reply["xlsx_base64"]) if fmt == "xlsx" else reply["markdown"].encode()
        assert reply["receipt"] == {"saved": False, "digest": hashlib.sha256(raw).hexdigest(), "size": len(raw)}
    with pytest.raises(qc_store.ValidationError, match="build_id"):
        qc_api.handle(vault, dict(op="qc_report_summary", project_id=pid, build_id=[]))


def test_m5_positive_guided_welcome_offline_empty_profile_and_with_project(tmp_path):
    from desktop import qc_api, service
    from tools.core import qa_guide

    vault = tmp_path.resolve() / "m5-empty"
    caps = service.request(vault, {"op": "qc_capabilities"})
    welcome = caps["welcome"]
    assert welcome["source"] == "guided_intake"
    assert welcome["next_action"] == "createLocalProject"
    assert welcome["granted"] is False
    assert welcome["runner_invoked"] is False
    assert welcome["questions"] == []
    assert welcome["steps"] == ["Lead", "Analyst", "Checker"]
    assert welcome["actions"] == [
        "createLocalProject", "importCases", "startRunHint", "showOutcome", "computer"
    ]
    assert welcome["reasons"]["createLocalProject"] == "offlineReady"
    assert welcome["reasons"]["importCases"] == "offlineReady"
    assert welcome["reasons"]["startRunHint"] == "offlineReady"
    assert welcome["reasons"]["showOutcome"] == "offlineReady"
    assert welcome["reasons"]["computer"] == "optionalAccess"

    # Empty project list guides to createLocalProject
    empty_list = service.request(vault, {"op": "qc_project_list"})
    assert empty_list["projects"] == []
    assert empty_list["welcome"]["next_action"] == "createLocalProject"
    assert empty_list["welcome"]["granted"] is False

    # After creating a project, next action advances to importCases
    service.request(vault, {"op": "qc_project_save", "name": "FirstProj"})
    populated = service.request(vault, {"op": "qc_project_list"})
    assert len(populated["projects"]) == 1
    assert populated["welcome"]["next_action"] == "importCases"
    assert populated["welcome"]["runner_invoked"] is False

    # Direct helper check matches exact contract
    direct = qa_guide.studio_welcome("manual", tuple(qc_api.QC_ENABLED_OPS), has_project=True)
    assert direct["next_action"] == "importCases"
    assert direct["steps"] == ["Lead", "Analyst", "Checker"]


def test_m5_negative_unknown_role_requests_clarification_and_missing_ops_blocked():
    from desktop import qc_api
    from tools.core import qa_guide

    unknown = qa_guide.studio_welcome("unknown_role", tuple(qc_api.QC_ENABLED_OPS))
    assert unknown["next_action"] == "answer_questions"
    assert unknown["steps"] == []
    assert len(unknown["questions"]) >= 1
    assert all("tie" not in q.lower() for q in unknown["questions"])
    assert unknown["granted"] is False
    assert unknown["runner_invoked"] is False

    disabled = qa_guide.studio_welcome("manual", ("qc_capabilities",), has_project=False)
    assert disabled["next_action"] == "noSupportedAction"
    assert disabled["reasons"]["createLocalProject"] == "phaseNotReady"
    assert disabled["reasons"]["importCases"] == "phaseNotReady"
    assert disabled["reasons"]["startRunHint"] == "phaseNotReady"
    assert disabled["reasons"]["showOutcome"] == "phaseNotReady"
    assert disabled["reasons"]["computer"] == "optionalAccess"

    disabled_with_proj = qa_guide.studio_welcome("manual", ("qc_project_save",), has_project=True)
    assert disabled_with_proj["next_action"] == "noSupportedAction"
    assert disabled_with_proj["reasons"]["createLocalProject"] == "offlineReady"
    assert disabled_with_proj["reasons"]["importCases"] == "phaseNotReady"


def test_m5_boundary_none_role_and_empty_enabled_ops():
    from tools.core import qa_guide

    res = qa_guide.studio_welcome(None, ())
    assert res["source"] == "guided_intake"
    assert res["next_action"] == "answer_questions"
    assert res["steps"] == []
    assert len(res["questions"]) >= 1
    assert res["reasons"]["createLocalProject"] == "phaseNotReady"
    assert res["reasons"]["computer"] == "optionalAccess"
    assert res["granted"] is False
    assert res["runner_invoked"] is False


def test_m5_resilience_welcome_preview_starts_zero_runners_or_sockets(tmp_path, monkeypatch):
    import subprocess
    from desktop import service

    called = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: called.append(a))
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: called.append(a))

    vault = tmp_path.resolve() / "m5-no-side-effects"
    caps = service.request(vault, {"op": "qc_capabilities"})
    plist = service.request(vault, {"op": "qc_project_list"})
    assert caps["welcome"]["runner_invoked"] is False
    assert plist["welcome"]["runner_invoked"] is False
    assert called == []
    with pytest.raises(PermissionError):
        service.offline("socket.connect", ())
