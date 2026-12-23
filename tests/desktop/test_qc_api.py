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


def test_qc_api_rejects_unknown_ops_fields_expired_and_mismatched_grants(tmp_path):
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
        sym.symlink_to(outside)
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
