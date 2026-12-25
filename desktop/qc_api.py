# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Narrow offline request router for desktop-owned manual QA operations.

Strictly allowlists `qc_*` verbs and exact parameter sets. Validates single-use
staging grants before any file-backed operation. Never invokes AI providers,
network sockets, or project code runners.
"""
from __future__ import annotations

import base64
from dataclasses import asdict
import hashlib
from pathlib import Path
import re
import time
from typing import Any, Mapping

from desktop import qc_design, qc_findings, qc_intake, qc_reports, qc_runs, qc_store
from tools.core.qa_guide import studio_welcome
from tools.orchestration import qa_knowledge
from desktop.qc_store import (
    QCStore,
    StepDraft,
    ValidationError,
    WorkScope,
    approve_case,
    backup_store,
    restore_store,
)

__all__ = ["QC_ENABLED_OPS", "QC_RESERVED_OPS", "handle"]

QC_ENABLED_OPS: dict[str, frozenset[str]] = {
    "qc_capabilities": frozenset(),
    "qc_project_list": frozenset(),
    "qc_project_save": frozenset({"name", "m23s_scope", "hub_project_id"}),
    "qc_requirement_list": frozenset({"project_id"}),
    "qc_requirement_save": frozenset({
        "project_id", "external_id", "doc_id", "doc_version", "source_anchor", "title", "body", "conflict_flag",
    }),
    "qc_case_list": frozenset({"project_id", "include_archived"}),
    "qc_case_save": frozenset({
        "project_id", "case_id", "title", "steps", "requirement_refs",
        "preconditions", "test_data", "priority", "author", "source_anchor", "source_digest", "external_id",
    }),
    "qc_case_approve": frozenset({"project_id", "case_id", "revision", "expected_revision", "request_id"}),
    "qc_case_archive": frozenset({"project_id", "case_id", "revision", "expected_row_version", "request_id"}),
    "qc_suite_list": frozenset({"project_id"}),
    "qc_suite_save": frozenset({"project_id", "suite_id", "name", "cases", "description"}),
    "qc_link_save": frozenset({
        "project_id", "requirement_id", "doc_version", "source_anchor",
        "req_digest", "case_id", "case_revision", "build_id",
    }),
    "qc_coverage_view": frozenset({"project_id", "candidate_build", "expected_roles", "role_observations"}),
    "qc_case_lint": frozenset({"project_id", "profile"}),
    "qc_checklist_query": frozenset({"fields", "invariants"}),
    "qc_import_preview": frozenset({
        "project_id", "source_handle", "kind", "sheet_name", "column_mapping", "max_rows", "doc_version", "grant",
    }),
    "qc_import_commit": frozenset({
        "project_id", "source_handle", "kind", "sheet_name", "column_mapping",
        "max_rows", "doc_version", "confirmed", "request_id", "grant",
    }),
    "qc_backup": frozenset({"backup_name", "grant"}),
    "qc_restore": frozenset({"backup_name", "grant"}),
    "qc_run_start": frozenset({"project_id", "suite_id", "cases", "build_id", "environment", "request_id"}),
    "qc_run_list": frozenset({"project_id"}),
    "qc_run_get": frozenset({"run_id"}),
    "qc_run_step": frozenset({"run_id", "attempt_id", "ordinal", "actual", "verdict", "expected_revision", "request_id", "reason"}),
    "qc_run_pause": frozenset({"run_id"}),
    "qc_run_resume": frozenset({"run_id"}),
    "qc_run_finish": frozenset({"run_id", "attempt_id", "expected_revision", "request_id", "reason"}),
    "qc_run_retest": frozenset({"run_id", "failed_attempt_id", "build_id", "request_id"}),
    "qc_run_attach": frozenset({"project_id", "attempt_id", "source_handle", "expected_digest", "grant"}),
    "qc_run_summary": frozenset({"project_id", "build_id", "run_id"}),
    "qc_finding_list": frozenset({"project_id"}),
    "qc_finding_save": frozenset({"project_id", "run_id", "attempt_id", "request_id", "include_private_title"}),
    "qc_finding_preview": frozenset({"project_id", "draft_id"}),
    "qc_finding_send_preview": frozenset({
        "project_id", "draft_id", "destination", "account", "candidate_sha", "evidence_allowlist", "ttl_ms",
    }),
    "qc_finding_send_queue": frozenset({"project_id", "draft_id", "preview", "grant"}),
    "qc_report_summary": frozenset({"project_id", "build_id"}),
    "qc_report_export": frozenset({"project_id", "build_id", "format", "snapshot_id"}),
    "qc_business_explain": frozenset({"project_id", "question", "build_id", "allow_ai"}),
    "qc_business_review": frozenset({"project_id", "build_id", "action", "requirement_id", "decision", "reviewer", "note"}),
}

QC_RESERVED_OPS: frozenset[str] = frozenset()

_GRANT_KEYS = frozenset({"purpose", "project_id", "digest", "expires_at_ms", "nonce"})


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _validate_single_name(name: Any, label: str) -> str:
    if not isinstance(name, str) or not name.strip() or Path(name).name != name or ".." in name:
        raise ValidationError(f"Invalid {label}")
    return name


def _verify_grant(
    store: QCStore,
    grant: Any,
    *,
    expected_purpose: str,
    expected_project_id: str,
    target_path: Path | None,
    consume: bool,
) -> dict[str, Any]:
    if not isinstance(grant, dict) or set(grant.keys()) != _GRANT_KEYS:
        raise ValidationError("Invalid grant structure")
    if grant.get("purpose") != expected_purpose:
        raise ValidationError(f"Grant purpose mismatch: {grant.get('purpose')}")
    if grant.get("project_id") != expected_project_id:
        raise ValidationError("Grant project mismatch")
    nonce = grant.get("nonce")
    if not isinstance(nonce, str) or not nonce.strip():
        raise ValidationError("Grant nonce is required")
    expires = grant.get("expires_at_ms")
    now_ms = int(time.time() * 1000)
    if not isinstance(expires, int) or isinstance(expires, bool) or expires <= now_ms:
        raise ValidationError("Grant expired")
    if store.check_idempotency(f"grant:{nonce}") is not None:
        raise ValidationError("Grant nonce already used (replay rejected)")
    if target_path is not None:
        if target_path.is_symlink() or not target_path.is_file() or target_path.stat().st_nlink != 1:
            raise ValidationError("Grant target file missing, symlink or shared link")
        actual = _sha256_file(target_path)
        if actual != grant.get("digest"):
            raise ValidationError("Grant digest mismatch")
    if consume:
        store.record_idempotency(
            f"grant:{nonce}", "grant", {"purpose": expected_purpose, "project_id": expected_project_id}
        )
    return grant


def _validate_keys(cmd: Mapping[str, Any], op: str) -> None:
    allowed = QC_ENABLED_OPS[op] | {"op"}
    extra = set(cmd.keys()) - allowed
    if extra:
        raise ValidationError(f"Unexpected parameters for {op}: {sorted(extra)}")


def _case_to_dict(case_rev: qc_store.CaseRevision) -> dict[str, Any]:
    return {
        "project_id": case_rev.scope.project_id,
        "case_id": case_rev.case_id,
        "revision": case_rev.revision,
        "row_version": case_rev.scope.revision,
        "status": case_rev.status,
        "requirement_refs": list(case_rev.requirement_refs),
        "steps": [
            {"ordinal": s.ordinal, "action": s.action, "expected": s.expected, "input_ref": s.input_ref}
            for s in case_rev.steps
        ],
    }


def _preview_to_dict(prev: qc_intake.ImportPreview) -> dict[str, Any]:
    return {
        "source_handle": prev.source_handle,
        "filename": prev.filename,
        "sheet": prev.sheet,
        "kind": prev.kind,
        "row_count": prev.row_count,
        "column_mapping": dict(prev.column_mapping),
        "cases": list(prev.cases),
        "requirements": list(prev.requirements),
        "conflicts": list(prev.conflicts),
        "errors": list(prev.errors),
        "digest": prev.digest,
        "truncated": prev.truncated,
        "doc_version": prev.doc_version,
    }


def handle(vault_root: Path, cmd: Mapping[str, Any]) -> dict[str, Any]:
    """Dispatch an allowlisted offline `qc_*` command against `<vault>-qc`."""
    if not isinstance(cmd, dict):
        raise ValidationError("Command must be an object")
    op = cmd.get("op")
    if not isinstance(op, str):
        raise ValidationError("Missing string op")
    if op in QC_RESERVED_OPS:
        return {"error": "unavailable", "op": op, "message": "Capability not enabled yet"}
    if op not in QC_ENABLED_OPS:
        raise ValidationError(f"Unknown QC operation: {op}")
    _validate_keys(cmd, op)
    if op in ("qc_run_step", "qc_run_finish", "qc_run_retest", "qc_run_start"):
        for key in ("actual", "reason", "build_id", "environment", "verdict"):
            if key in cmd and not isinstance(cmd[key], str):
                raise ValidationError(f"{key} must be text")

    if op == "qc_capabilities":
        return {
            "offline_only": True,
            "welcome": studio_welcome("manual", tuple(QC_ENABLED_OPS)),
            "schema_version": qc_store.SCHEMA_VERSION,
            "enabled_ops": sorted(QC_ENABLED_OPS.keys()),
            "reserved_ops": sorted(QC_RESERVED_OPS),
        }
    if op == "qc_checklist_query":
        fields = cmd.get("fields")
        invariants = cmd.get("invariants")
        if fields is not None and (not isinstance(fields, list) or not all(isinstance(f, str) for f in fields)):
            raise ValidationError("fields must be a list of strings")
        if invariants is not None and (not isinstance(invariants, list) or not all(isinstance(i, str) for i in invariants)):
            raise ValidationError("invariants must be a list of strings")
        return {"result": qc_design.lookup_field_checklist(fields=fields, invariants=invariants)}
    if op == "qc_backup":
        backup_name = _validate_single_name(cmd.get("backup_name"), "backup_name")
        with QCStore(vault_root) as store:
            _verify_grant(
                store, cmd.get("grant"),
                expected_purpose="export", expected_project_id="*", target_path=None, consume=True,
            )
            dest = store.root / "backups" / backup_name
        return backup_store(vault_root, dest)
    if op == "qc_restore":
        backup_name = _validate_single_name(cmd.get("backup_name"), "backup_name")
        with QCStore(vault_root) as store:
            _verify_grant(
                store, cmd.get("grant"),
                expected_purpose="import", expected_project_id="*", target_path=None, consume=True,
            )
            src = store.root / "backups" / backup_name
        return restore_store(src, vault_root)

    with QCStore(vault_root) as store:
        if op == "qc_project_list":
            projects = store.list_projects()
            return {
                "projects": projects,
                "welcome": studio_welcome("manual", tuple(QC_ENABLED_OPS), bool(projects)),
            }
        if op == "qc_project_save":
            pid = store.create_project(
                str(cmd.get("name", "")),
                m23s_scope=cmd.get("m23s_scope"),
                hub_project_id=cmd.get("hub_project_id"),
            )
            return store.get_project(pid)
        if op == "qc_requirement_list":
            return {"requirements": store.list_requirements(str(cmd.get("project_id", "")))}
        if op == "qc_requirement_save":
            return store.save_requirement_version(
                project_id=str(cmd.get("project_id", "")),
                external_id=str(cmd.get("external_id", "")),
                doc_id=str(cmd.get("doc_id", "")),
                doc_version=str(cmd.get("doc_version", "1.0")),
                source_anchor=str(cmd.get("source_anchor", "")),
                title=str(cmd.get("title", "")),
                body=str(cmd.get("body", "")),
                conflict_flag=bool(cmd.get("conflict_flag", False)),
            )
        if op == "qc_case_list":
            return {
                "cases": store.list_cases(
                    str(cmd.get("project_id", "")),
                    include_archived=bool(cmd.get("include_archived", False)),
                )
            }
        if op == "qc_case_save":
            raw_steps = cmd.get("steps") or []
            if not isinstance(raw_steps, list):
                raise ValidationError("steps must be a list")
            steps = tuple(
                StepDraft(
                    ordinal=idx + 1,
                    action=str(s.get("action", "")),
                    expected=str(s.get("expected", "")),
                    input_ref=s.get("input_ref"),
                )
                for idx, s in enumerate(raw_steps)
                if isinstance(s, dict)
            )
            saved = store.save_case_draft(
                project_id=str(cmd.get("project_id", "")),
                case_id=cmd.get("case_id"),
                title=str(cmd.get("title", "")),
                steps=steps,
                requirement_refs=tuple(cmd.get("requirement_refs") or ()),
                preconditions=str(cmd.get("preconditions") or ""),
                test_data=str(cmd.get("test_data") or ""),
                priority=str(cmd.get("priority") or "P1"),
                author=str(cmd.get("author") or ""),
                source_anchor=str(cmd.get("source_anchor") or ""),
                source_digest=str(cmd.get("source_digest") or ""),
                external_id=cmd.get("external_id"),
            )
            return _case_to_dict(saved)
        if op == "qc_case_approve":
            pid = str(cmd.get("project_id", ""))
            cid = str(cmd.get("case_id", ""))
            rev = int(cmd.get("revision", 0))
            draft = store.get_case_revision(pid, cid, rev)
            approved = approve_case(
                store,
                draft,
                expected_revision=int(cmd.get("expected_revision", -1)),
                request_id=str(cmd.get("request_id", "")),
            )
            return _case_to_dict(approved)
        if op == "qc_case_archive":
            archived = store.archive_case(
                project_id=str(cmd.get("project_id", "")),
                case_id=str(cmd.get("case_id", "")),
                revision=int(cmd.get("revision", 0)),
                expected_row_version=int(cmd.get("expected_row_version", -1)),
                request_id=str(cmd.get("request_id", "")),
            )
            return _case_to_dict(archived)
        if op == "qc_suite_list":
            return {"suites": store.list_suites(str(cmd.get("project_id", "")))}
        if op == "qc_suite_save":
            raw_cases = cmd.get("cases") or []
            pairs = [(str(c[0]), int(c[1])) for c in raw_cases]
            return store.save_suite(
                project_id=str(cmd.get("project_id", "")),
                suite_id=str(cmd.get("suite_id", "")),
                name=str(cmd.get("name", "")),
                cases=pairs,
                description=str(cmd.get("description") or ""),
            )
        if op == "qc_link_save":
            return store.save_requirement_link(
                project_id=str(cmd.get("project_id", "")),
                requirement_id=str(cmd.get("requirement_id", "")),
                doc_version=str(cmd.get("doc_version", "1.0")),
                source_anchor=str(cmd.get("source_anchor", "")),
                req_digest=str(cmd.get("req_digest", "")),
                case_id=str(cmd.get("case_id", "")),
                case_revision=int(cmd.get("case_revision", 0)),
                build_id=cmd.get("build_id"),
            )
        if op == "qc_coverage_view":
            cov = qc_design.compute_coverage(
                store,
                str(cmd.get("project_id", "")),
                candidate_build=str(cmd.get("candidate_build") or "default"),
                expected_roles=tuple(cmd.get("expected_roles") or ()),
                role_observations=tuple(cmd.get("role_observations") or ()),
            )
            return {
                "designed": cov.designed,
                "total": cov.total,
                "verified_passed": cov.verified_passed,
                "design_ratio": cov.design_ratio,
                "verified_ratio": cov.verified_ratio,
                "candidate_build": cov.candidate_build,
                "rows": list(cov.rows),
                "gaps": list(cov.gaps),
                "contradictions": list(cov.contradictions),
                "unresolved_count": cov.unresolved_count,
                "role_matrix": list(cov.role_matrix),
            }
        if op == "qc_case_lint":
            cases = store.list_cases(str(cmd.get("project_id", "")))
            return qc_design.lint_cases(cases, profile=cmd.get("profile"))
        if op in ("qc_import_preview", "qc_import_commit"):
            pid = str(cmd.get("project_id", ""))
            handle_name = _validate_single_name(cmd.get("source_handle"), "source_handle")
            staged_path = store.staging_dir / handle_name
            _verify_grant(
                store,
                cmd.get("grant"),
                expected_purpose="import",
                expected_project_id=pid,
                target_path=staged_path,
                consume=(op == "qc_import_commit"),
            )
            scope = WorkScope(project_id=pid, build_id=None, environment="local", revision=1)
            prev = qc_intake.preview_import(
                scope,
                handle_name,
                staging_root=store.staging_dir,
                sheet_name=cmd.get("sheet_name"),
                column_mapping=cmd.get("column_mapping"),
                kind=str(cmd.get("kind") or "cases"),
                max_rows=int(cmd.get("max_rows") or qc_intake.MAX_IMPORT_ROWS),
                doc_version=str(cmd.get("doc_version") or "1.0"),
            )
            if op == "qc_import_preview":
                return _preview_to_dict(prev)
            return qc_intake.commit_import(
                store,
                scope,
                prev,
                confirmed=bool(cmd.get("confirmed", False)),
                request_id=str(cmd.get("request_id", "")),
            )
        if op == "qc_run_start":
            target = cmd.get("suite_id") if cmd.get("suite_id") else [(str(c[0]), int(c[1])) for c in (cmd.get("cases") or [])]
            return qc_runs.start_manual(
                store,
                str(cmd.get("project_id", "")),
                target,
                str(cmd.get("build_id") or ""),
                str(cmd.get("environment", "")),
                request_id=str(cmd.get("request_id", "")),
            )
        if op == "qc_run_list":
            return {"runs": qc_runs.list_runs(store, str(cmd.get("project_id", "")))}
        if op == "qc_run_get":
            return qc_runs.get_run(store, str(cmd.get("run_id", "")))
        if op == "qc_run_step":
            att = qc_runs.append_step(
                store,
                str(cmd.get("run_id", "")),
                cmd.get("attempt_id", ""),
                cmd.get("ordinal", 0),
                str(cmd.get("actual") or ""),
                str(cmd.get("verdict", "")),
                cmd.get("expected_revision", -1),
                cmd.get("request_id", ""),
                reason=str(cmd.get("reason") or ""),
            )
            return {"attempt_id": att.attempt_id, "result": att.result, "run_id": att.run_id}
        if op == "qc_run_pause":
            return qc_runs.pause_run(store, str(cmd.get("run_id", "")))
        if op == "qc_run_resume":
            return qc_runs.resume_run(store, str(cmd.get("run_id", "")))
        if op == "qc_run_finish":
            att = qc_runs.finish_attempt(
                store,
                str(cmd.get("run_id", "")),
                str(cmd.get("attempt_id", "")),
                int(cmd.get("expected_revision", -1)),
                str(cmd.get("request_id", "")),
                reason=str(cmd.get("reason") or ""),
            )
            return {"attempt_id": att.attempt_id, "result": att.result, "run_id": att.run_id}
        if op == "qc_run_retest":
            att = qc_runs.retest_attempt(
                store,
                str(cmd.get("run_id", "")),
                str(cmd.get("failed_attempt_id", "")),
                str(cmd.get("build_id") or ""),
                request_id=str(cmd.get("request_id", "")),
            )
            return {"attempt_id": att.attempt_id, "parent_id": att.parent_id, "result": att.result, "run_id": att.run_id}
        if op == "qc_run_attach":
            handle_name = _validate_single_name(cmd.get("source_handle"), "source_handle")
            project = str(cmd.get("project_id") or "")
            attempt = str(cmd.get("attempt_id") or "")
            grant = _verify_grant(
                store, cmd.get("grant"), expected_purpose="attachment:" + attempt,
                expected_project_id=project, target_path=store.staging_dir / handle_name, consume=False,
            )
            if grant["digest"] != cmd.get("expected_digest"):
                raise ValidationError("Grant digest mismatch")
            store.record_idempotency("grant:" + grant["nonce"], "grant", {"project_id": project})
            ref = qc_runs.attach_evidence(
                store,
                str(cmd.get("project_id", "")),
                str(cmd.get("attempt_id", "")),
                str(cmd.get("source_handle", "")),
                str(cmd.get("expected_digest", "")),
            )
            return {"origin": ref.origin, "digest": ref.digest, "access_ref": ref.access_ref}
        if op == "qc_run_summary":
            summary = qc_runs.manual_progress_summary(
                store, str(cmd.get("project_id", "")), build_id=cmd.get("build_id")
            )
            if cmd.get("run_id"):
                summary["markdown"] = qc_runs.render_manual_markdown(store, str(cmd["run_id"]))
            return summary
        if op == "qc_finding_list":
            return {"findings": qc_findings.list_findings(store, str(cmd.get("project_id", "")))}
        if op == "qc_finding_save":
            d = qc_findings.create_finding_draft(
                store,
                str(cmd.get("project_id", "")),
                str(cmd.get("run_id", "")),
                str(cmd.get("attempt_id", "")),
                request_id=str(cmd.get("request_id", "")),
                include_private_title=bool(cmd.get("include_private_title", False)),
            )
            return {
                "draft_id": d.draft_id, "project_id": d.project_id, "case_id": d.case_id,
                "case_revision": d.case_revision, "attempt_id": d.attempt_id, "origin": d.origin,
                "status": d.status, "title": d.title, "preview_markdown": d.preview_markdown,
            }
        if op == "qc_finding_preview":
            d = qc_findings.preview_finding(
                store, str(cmd.get("project_id", "")), str(cmd.get("draft_id", ""))
            )
            return {
                "draft_id": d.draft_id, "project_id": d.project_id, "case_id": d.case_id,
                "case_revision": d.case_revision, "attempt_id": d.attempt_id, "origin": d.origin,
                "status": d.status, "title": d.title, "preview_markdown": d.preview_markdown,
            }
        if op == "qc_finding_send_preview":
            prev = qc_findings.build_send_preview(
                store,
                str(cmd.get("project_id", "")),
                str(cmd.get("draft_id", "")),
                destination=str(cmd.get("destination", "")),
                account=str(cmd.get("account", "")),
                candidate_sha=str(cmd.get("candidate_sha", "")),
                evidence_allowlist=tuple(cmd.get("evidence_allowlist") or ()),
                ttl_ms=int(cmd.get("ttl_ms", 300_000)),
            )
            return {
                **asdict(prev),
                "redacted_fields": list(prev.redacted_fields),
                "withheld_fields": list(prev.withheld_fields),
                "allowed_evidence": list(prev.allowed_evidence),
            }
        if op == "qc_finding_send_queue":
            return qc_findings.queue_approved_send(
                store,
                str(cmd.get("project_id", "")),
                str(cmd.get("draft_id", "")),
                cmd.get("preview"),
                cmd.get("grant"),
            )
        if op in ("qc_report_summary", "qc_report_export"):
            scope = qc_reports.StudioScope(cmd.get("project_id", ""), cmd.get("build_id"))
            snapshot = qc_reports.report_snapshot(store, scope)
            summary = snapshot.summary
            if op == "qc_report_summary":
                return dict(summary)
            fmt = str(cmd.get("format", "markdown")).lower()
            if fmt not in ("markdown", "xlsx"):
                raise ValidationError(f"Unsupported report format: {fmt}")
            project_id = scope.project_id
            if "snapshot_id" in cmd and cmd["snapshot_id"] != summary["snapshot_id"]:
                raise ValidationError("Report snapshot is stale")
            raw, receipt = qc_reports.save_selected_report(snapshot, fmt)
            payload: dict[str, Any] = {
                "snapshot_id": snapshot.snapshot_id,
                "receipt": asdict(receipt),
                "markdown": raw.decode() if fmt == "markdown" else qc_reports.export_report_markdown(summary),
                "excel_capability": qc_reports.excel_export_capability(),
                "release_authorization": False,
            }
            if fmt == "xlsx":
                safe_pid = re.sub(r"[^A-Za-z0-9_-]", "_", project_id)[:40] or "report"
                safe_build = re.sub(r"[^A-Za-z0-9_-]", "_", summary["build_id"] or "all")[:40]
                payload["filename"] = f"synapse-qa-{safe_pid}-{safe_build}.xlsx"
                payload["xlsx_base64"] = base64.b64encode(raw).decode("ascii")
            return payload
        if op == "qc_business_explain":
            pid = str(cmd.get("project_id") or "").strip()
            store.get_project(pid)
            reqs = store.list_requirements(pid)
            ev_rows = store._require_conn().execute(
                "SELECT digest FROM evidence_refs WHERE project_id = ?", (pid,)
            ).fetchall()
            active_digests = frozenset(str(r["digest"]) for r in ev_rows)
            items = [
                {
                    "project_id": pid,
                    "requirement_id": r["external_id"],
                    "doc_id": r["doc_id"],
                    "doc_version": r["doc_version"],
                    "source_anchor": r["source_anchor"],
                    "title": r["title"],
                    "body": r["body"],
                    "content_digest": r["content_digest"],
                    "conflict_flag": r["conflict_flag"],
                }
                for r in reqs
            ]
            res = qa_knowledge.explain_with_citations(
                project=pid,
                question=str(cmd.get("question") or ""),
                evidence_items=items,
                build_id=cmd.get("build_id"),
                active_attachment_digests=active_digests,
                allow_ai=bool(cmd.get("allow_ai", False)),
            )
            return {
                **asdict(res),
                "citations": list(res.citations),
                "refused_instructions": list(res.refused_instructions),
            }
        if op == "qc_business_review":
            import json as _json
            pid = str(cmd.get("project_id") or "").strip()
            store.get_project(pid)
            build_id = str(cmd.get("build_id") or "B1")
            action = str(cmd.get("action") or "list").strip()
            if action == "resolve":
                req_id = str(cmd.get("requirement_id") or "").strip()
                decision = str(cmd.get("decision") or "").strip()
                reviewer = str(cmd.get("reviewer") or "").strip()
                if not req_id or not decision or not reviewer:
                    raise ValidationError("requirement_id, decision, and reviewer are required")
                rec_id = f"biz_decision:{pid}:{req_id}:{time.time_ns()}"
                store.record_idempotency(rec_id, "business_decision", {
                    "project_id": pid,
                    "build_id": build_id,
                    "requirement_id": req_id,
                    "decision": decision,
                    "reviewer": reviewer,
                    "note": str(cmd.get("note") or ""),
                    "recorded_at_ms": int(time.time() * 1000),
                })
            elif action != "list":
                raise ValidationError(f"Unsupported review action: {action}")
            rows = store._require_conn().execute(
                "SELECT result_json FROM idempotency_keys WHERE op = 'business_decision' ORDER BY rowid ASC"
            ).fetchall()
            decisions = [
                d for d in (_json.loads(r["result_json"]) for r in rows)
                if d.get("project_id") == pid
            ]
            cov = qc_design.compute_coverage(store, pid, candidate_build=build_id)
            return {
                "project_id": pid,
                "build_id": build_id,
                "gaps": list(cov.gaps),
                "contradictions": list(cov.contradictions),
                "unresolved_count": cov.unresolved_count,
                "decisions": decisions,
            }
    raise ValidationError(f"Unhandled QC operation: {op}")
