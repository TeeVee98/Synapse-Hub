# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Behavioral, source-separation, formula-injection, and export tests for desktop/qc_reports.py."""
from dataclasses import FrozenInstanceError

import pytest


def test_compose_reports_separates_sources_discloses_zero_denom_and_neutralizes_formulas(tmp_path):
    from desktop import qc_reports, qc_runs, qc_store, service

    vault = tmp_path.resolve() / "qa"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("Analytics")
        empty_summary = qc_reports.compose_report_summary(store, pid, build_id="B1")
        assert empty_summary["manual"]["pass_ratio"] == "unknown"
        assert empty_summary["manual"]["denominator"] == 0
        assert empty_summary["vault"]["attached"] is False
        assert empty_summary["hub"]["attached"] is False
        assert len(empty_summary["stale_gaps"]) == 3
        assert empty_summary["release_authorization"] is False
        assert "performance" in empty_summary and "vault" in empty_summary and "hub" in empty_summary

        c1 = store.save_case_draft(pid, "TC-R1", "Formula =SUM(A1:A2)", (qc_store.StepDraft(1, "Run", "OK"),))
        qc_store.approve_case(store, c1, expected_revision=1, request_id="r-app-1")
        run = qc_runs.start_manual(store, pid, [("TC-R1", 1)], "B1", "staging", request_id="r-run-1")
        att = run["attempts"][0]
        qc_runs.append_step(store, run["run_id"], att["attempt_id"], 1, "done password=Secret1", "passed", expected_revision=1, request_id="r-s1")
        qc_runs.finish_attempt(store, run["run_id"], att["attempt_id"], expected_revision=2, request_id="r-f1")

        # Frozen ReportSlice check
        scope = qc_store.WorkScope(pid, "B1", "staging", 1)
        rs = qc_reports.ReportSlice(scope, "manual", 1, 1, "1/1", 0, 0, 0, "all", (), "passed/(passed+failed)")
        with pytest.raises(FrozenInstanceError):
            rs.numerator = 9  # type: ignore[misc]

        summary = qc_reports.compose_report_summary(
            store,
            pid,
            build_id="B1",
            m23s_counts={"observations": 300, "pending": 5, "sample_limit": 100},
            project_projection={"source": "hub", "runner_invoked": False, "quality_view": {"available": False}},
            load_metrics=[{"framework": "k6", "requests": 50, "p95": 70, "source": "local"}],
        )
        assert summary["manual"]["passed"] == 1 and summary["manual"]["pass_ratio"] == "1/1"
        assert summary["vault"]["attached"] is True and summary["vault"]["observations"] == 300
        assert summary["hub"]["attached"] is True and summary["hub"]["runner_invoked"] is False
        assert summary["stale_gaps"] == []
        assert summary["performance"]["samples"] == 1
        assert summary["release_authorization"] is False
        # Never average P95s across separate load samples!
        assert "avg_p95" not in summary["performance"]

        # Formula injection neutralization + secret redaction in Markdown export
        assert qc_reports.neutralize_cell("=CMD|' /C calc'!A0") == "'=CMD|' /C calc'!A0"
        assert qc_reports.neutralize_cell("+1+1") == "'+1+1"
        assert qc_reports.neutralize_cell("-1+1") == "'-1+1"
        assert qc_reports.neutralize_cell("@SUM(1)") == "'@SUM(1)"
        assert qc_reports.neutralize_cell("normal") == "normal"

        md = qc_reports.export_report_markdown(summary)
        assert "Secret1" not in md
        assert "| Pass Ratio | 1/1 |" in md
        assert "never implies release authorization" in md.lower()

        # Byte bound enforced
        with pytest.raises(ValueError, match="limit|size|bytes"):
            qc_reports.export_report_markdown(summary, max_bytes=10)

        # Excel capability reports offline stdlib OpenXML support with no openpyxl needed.
        cap = qc_reports.excel_export_capability()
        assert cap["supported"] is True
        assert cap["engine"] == "stdlib_openxml"

        # Stdlib .xlsx export: valid OpenXML ZIP, neutralized formulas, redacted secrets, Hub readable.
        import base64
        import zipfile
        from tools.mcp import mcp_excel_server

        poisoned_summary = {
            **summary,
            "project_id": "=CMD|' /C calc'!A0",
            "stale_gaps": ["password=SecretLeak99", "@SUM(1,2)"],
        }
        xlsx_bytes = qc_reports.export_report_xlsx(poisoned_summary)
        xlsx_path = tmp_path.resolve() / "report.xlsx"
        xlsx_path.write_bytes(xlsx_bytes)
        with zipfile.ZipFile(xlsx_path, "r") as zf:
            names = set(zf.namelist())
            assert {"[Content_Types].xml", "xl/workbook.xml", "xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml"} <= names
            sheet1_xml = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
            assert "'=CMD" in sheet1_xml
            assert "'@SUM(1,2)" in sheet1_xml
            assert "SecretLeak99" not in sheet1_xml
            assert "never implies release authorization" in sheet1_xml.lower()
            assert "k6" in zf.read("xl/worksheets/sheet2.xml").decode("utf-8")
            assert mcp_excel_server.get_sheet_names(zf) == ["Summary", "Performance"]

        # Byte bound enforced for .xlsx too.
        with pytest.raises(ValueError, match="limit|size|bytes"):
            qc_reports.export_report_xlsx(summary, max_bytes=32)

    # API route check (Markdown default + format="xlsx")
    res_sum = service.request(vault, {"op": "qc_report_summary", "project_id": pid, "build_id": "B1"})
    assert res_sum["manual"]["pass_ratio"] == "1/1"
    res_exp = service.request(vault, {"op": "qc_report_export", "project_id": pid, "build_id": "B1"})
    assert "markdown" in res_exp and res_exp["excel_capability"]["supported"] is True
    res_xl = service.request(vault, {"op": "qc_report_export", "project_id": pid, "build_id": "B1", "format": "xlsx"})
    assert res_xl["filename"].endswith(".xlsx")
    assert base64.b64decode(res_xl["xlsx_base64"]).startswith(b"PK\x03\x04")
    with pytest.raises(Exception):
        service.request(vault, {"op": "qc_report_export", "project_id": pid, "build_id": "B1", "format": "pdf"})


@pytest.mark.parametrize("note", ["", "Fixed in B2", "retest:B1"])
def test_positive_resilience_export_real_ledger_and_reject_stale_snapshot(tmp_path, note):
    import base64
    import io
    import zipfile
    from xml.etree import ElementTree
    from desktop import qc_runs, qc_store, service

    vault = tmp_path / "vault"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("Test")
        case = store.save_case_draft(pid, "TC", "Tax", (qc_store.StepDraft(1, "Buy", "Tax applied"),))
        qc_store.approve_case(store, case, expected_revision=1, request_id="approve")
        run = qc_runs.start_manual(store, pid, [("TC", 1)], "B1", "qa", request_id="start")
        rid, aid = run["run_id"], run["attempts"][0]["attempt_id"]
        qc_runs.append_step(store, rid, aid, 1, "No tax", "failed", expected_revision=1, request_id="fail")
        qc_runs.finish_attempt(store, rid, aid, 2, "first")
    scope = {"project_id": pid, "build_id": "B2"}
    preview = service.request(vault, {"op": "qc_report_summary", **scope})
    assert preview["manual"]["pass_ratio"] == "unknown"
    with qc_store.QCStore(vault) as store:
        retry = qc_runs.retest_attempt(store, rid, aid, "B2", request_id="retry").attempt_id
        qc_runs.append_step(store, rid, retry, 1, "10%", "passed", expected_revision=1, request_id="pass")
        qc_runs.finish_attempt(store, rid, retry, 2, "last", reason=note)
    with pytest.raises(qc_store.ValidationError, match="stale"):
        service.request(vault, {"op": "qc_report_export", **scope, "snapshot_id": preview["snapshot_id"]})
    for build, ratio in (("B1", "0/1"), ("B2", "1/1")):
        scope["build_id"] = build
        current = service.request(vault, {"op": "qc_report_summary", **scope})
        exp = service.request(vault, {"op": "qc_report_export", **scope, "format": "xlsx",
                                      "snapshot_id": current["snapshot_id"]})
        assert current["manual"]["pass_ratio"] == ratio and ratio in exp["markdown"]
        assert exp["snapshot_id"] == current["snapshot_id"]
        assert build in exp["filename"] and exp["release_authorization"] is False
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(exp["xlsx_base64"]))) as book:
            root = ElementTree.fromstring(book.read("xl/worksheets/sheet1.xml"))
            rows = [["".join(cell.itertext()) for cell in row] for row in root.findall(".//{*}row")]
            data = {row[1]: row[2] for row in rows}
            assert data["Build"] == build and data["Pass Ratio"] == ratio
            assert data["Denominator"] == "1" and data["Unresolved builds"] == "0"


# ---------------------------------------------------------------------------
# M34: Release evidence package, build comparison, formulas & reconciliation
# ---------------------------------------------------------------------------


def _m34_seed_two_builds(store, qc_runs, qc_store, qc_findings):
    pid = store.create_project("ReleaseProj")
    for cid, title in (("TC-1", "Coupon"), ("TC-2", "Checkout"), ("TC-3", "Refund")):
        c = store.save_case_draft(pid, cid, title, (qc_store.StepDraft(1, "Step", "OK"),))
        qc_store.approve_case(store, c, expected_revision=1, request_id=f"m34-app-{cid}")
    # Build B1: TC-1 fails (with finding draft), TC-2 passes
    r1 = qc_runs.start_manual(store, pid, [("TC-1", 1), ("TC-2", 1)], "B1", "staging", request_id="m34-r1")
    a1_1 = next(a for a in r1["attempts"] if a["case_id"] == "TC-1")
    a1_2 = next(a for a in r1["attempts"] if a["case_id"] == "TC-2")
    qc_runs.append_step(store, r1["run_id"], a1_1["attempt_id"], 1, "500 err", "failed", expected_revision=1, request_id="m34-s11", reason="boom")
    qc_runs.finish_attempt(store, r1["run_id"], a1_1["attempt_id"], expected_revision=2, request_id="m34-f11")
    qc_runs.append_step(store, r1["run_id"], a1_2["attempt_id"], 1, "ok", "passed", expected_revision=1, request_id="m34-s12")
    qc_runs.finish_attempt(store, r1["run_id"], a1_2["attempt_id"], expected_revision=2, request_id="m34-f12")
    draft = qc_findings.create_finding_draft(store, pid, r1["run_id"], a1_1["attempt_id"], request_id="m34-d1")
    # Build B2: TC-1 retest passes, TC-2 new run fails, TC-3 remains unexecuted approved
    rt1 = qc_runs.retest_attempt(store, r1["run_id"], a1_1["attempt_id"], "B2", request_id="m34-rt1")
    qc_runs.append_step(store, r1["run_id"], rt1.attempt_id, 1, "fixed", "passed", expected_revision=1, request_id="m34-rt1-s1")
    qc_runs.finish_attempt(store, r1["run_id"], rt1.attempt_id, expected_revision=2, request_id="m34-rt1-f1")
    r2 = qc_runs.start_manual(store, pid, [("TC-2", 1)], "B2", "staging", request_id="m34-r2")
    a2_2 = r2["attempts"][0]
    qc_runs.append_step(store, r2["run_id"], a2_2["attempt_id"], 1, "regressed", "failed", expected_revision=1, request_id="m34-s22", reason="reg")
    qc_runs.finish_attempt(store, r2["run_id"], a2_2["attempt_id"], expected_revision=2, request_id="m34-f22")
    return pid, r1, r2, draft, a1_1, rt1


def test_m34_positive_release_evidence_package_and_build_comparison(tmp_path):
    import hashlib
    import io
    import json
    import zipfile
    from xml.etree import ElementTree
    from desktop import qc_findings, qc_reports, qc_runs, qc_store
    from tools.orchestration import qa_brief

    assert qc_reports.ReleaseEvidencePackage is qc_reports.BuildReport
    vault = tmp_path.resolve() / "qa-m34-pos"
    with qc_store.QCStore(vault) as store:
        pid, _r1, _r2, draft, a1_1, rt1 = _m34_seed_two_builds(store, qc_runs, qc_store, qc_findings)
        brief = qa_brief.compare_build_snapshots(
            [{"case_id": "TC-1", "result": "failed"}, {"case_id": "TC-2", "result": "passed"}],
            [{"case_id": "TC-1", "result": "passed"}, {"case_id": "TC-2", "result": "failed"}],
            prior_build_id="B1",
            current_build_id="B2",
        )
        assert isinstance(brief, qa_brief.BuildComparisonBrief)
        assert (brief.prior_passed, brief.prior_failed, brief.prior_blocked) == (1, 1, 0)
        assert (brief.current_passed, brief.current_failed, brief.current_blocked) == (1, 1, 0)
        assert brief.newly_failing == ("TC-2",)
        assert brief.newly_passing == ("TC-1",)
        assert brief.persistent_failures == ()
        assert "B1" in brief.headline and "B2" in brief.headline
        with pytest.raises(FrozenInstanceError):
            brief.prior_passed = 9  # type: ignore[misc]

        pkg = qc_reports.build_release_evidence_package(
            store,
            pid,
            build_id="B2",
            candidate_sha="caf\u00e9",
            prior_build_id="B1",
            trusted_formulas={"FormulaTotal": "=SUM(C7:C8)"},
        )
        assert isinstance(pkg, qc_reports.BuildReport)
        assert pkg.reconciled is True
        assert pkg.discrepancies == ()
        assert pkg.r96_decision == "HOLD"
        assert pkg.status == "hold"
        assert pkg.unexecuted_approved == ("TC-3",)
        assert draft.draft_id in pkg.unresolved_findings
        assert len(pkg.retest_links) == 1
        assert pkg.retest_links[0]["parent_id"] == a1_1["attempt_id"]
        assert pkg.retest_links[0]["attempt_id"] == rt1.attempt_id
        assert pkg.build_comparison is not None
        assert pkg.build_comparison["newly_failing"] == ["TC-2"]
        assert pkg.build_comparison["newly_passing"] == ["TC-1"]
        assert "manual" in pkg.failure_groups and len(pkg.failure_groups["manual"]) >= 1
        with pytest.raises(FrozenInstanceError):
            pkg.reconciled = False  # type: ignore[misc]

        # Canonical digest check (sorted keys + ensure_ascii for Unicode)
        expected_digest = hashlib.sha256(
            json.dumps(
                {
                    "candidate_sha": "caf\u00e9",
                    "project_id": pid,
                    "build_id": "B2",
                    "snapshot_id": pkg.snapshot_id,
                    "r96_decision": "HOLD",
                    "counts": dict(pkg.counts),
                    "reconciled": True,
                    "discrepancies": [],
                    "md_sha256": hashlib.sha256(pkg.markdown.encode("utf-8")).hexdigest(),
                    "xlsx_sha256": hashlib.sha256(pkg.xlsx_bytes).hexdigest(),
                },
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=True,
            ).encode("utf-8")
        ).hexdigest()
        assert pkg.evidence_digest == expected_digest

        # Markdown & XLSX generated from same snapshot, safe formula preserved, untrusted neutralized
        assert "HOLD" in pkg.markdown and "TC-3" in pkg.markdown and "| Pass Ratio | 1/2 |" in pkg.markdown
        with zipfile.ZipFile(io.BytesIO(pkg.xlsx_bytes)) as zf:
            xml = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
            assert "<f>SUM(C7:C8)</f>" in xml
            root = ElementTree.fromstring(xml)
            rows = [["".join(c.itertext()) for c in r] for r in root.findall(".//{*}row")]
            vals = {r[1]: r[2] for r in rows if len(r) >= 3}
            assert vals["Build"] == "B2" and vals["Pass Ratio"] == "1/2"
            assert vals["Passed"] == "1" and vals["Failed"] == "1" and vals["Denominator"] == "2"


def test_m34_negative_stale_snapshot_unsafe_formula_and_allow_gate(tmp_path):
    from desktop import qc_findings, qc_reports, qc_runs, qc_store

    vault = tmp_path.resolve() / "qa-m34-neg"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("GateProj")
        c = store.save_case_draft(pid, "TC-G1", "Only case", (qc_store.StepDraft(1, "Run", "OK"),))
        qc_store.approve_case(store, c, expected_revision=1, request_id="g-app")
        r = qc_runs.start_manual(store, pid, [("TC-G1", 1)], "B1", "prod-like", request_id="g-r1")
        att = r["attempts"][0]
        snap_before = qc_reports.report_snapshot(store, qc_reports.StudioScope(pid, "B1")).snapshot_id

        # Late edit invalidates expected_snapshot_id
        qc_runs.append_step(store, r["run_id"], att["attempt_id"], 1, "done", "passed", expected_revision=1, request_id="g-s1")
        qc_runs.finish_attempt(store, r["run_id"], att["attempt_id"], expected_revision=2, request_id="g-f1")
        with pytest.raises(qc_store.ValidationError, match="stale"):
            qc_reports.build_release_evidence_package(
                store, pid, build_id="B1", candidate_sha="b" * 40, expected_snapshot_id=snap_before,
            )

        # Non-string formula input rejected directly
        assert qc_reports._is_safe_trusted_formula(123) is False  # type: ignore[arg-type]
        # Unsafe DDE/command formulas rejected from trusted_formulas
        for bad in ("=CMD|' /C calc'!A0", "=HYPERLINK(\"http://evil\")", "=WEBSERVICE(\"x\")", "plain", "=SUM(A1);EXEC()"):
            with pytest.raises(ValueError, match="formula"):
                qc_reports.build_release_evidence_package(
                    store, pid, build_id="B1", candidate_sha="b" * 40, trusted_formulas={"Bad": bad},
                )

        # Clean build with zero gaps + r96_decision="ALLOW" yields status="ready"
        ready_pkg = qc_reports.build_release_evidence_package(
            store, pid, build_id="B1", candidate_sha="b" * 40, r96_decision="ALLOW",
        )
        assert ready_pkg.status == "ready" and ready_pkg.reconciled is True
        assert ready_pkg.unexecuted_approved == () and ready_pkg.unresolved_findings == ()

        # Adding an unexecuted approved case forces status="hold" even if caller passes ALLOW
        c2 = store.save_case_draft(pid, "TC-G2", "Unrun", (qc_store.StepDraft(1, "Run", "OK"),))
        qc_store.approve_case(store, c2, expected_revision=1, request_id="g-app2")
        held_pkg = qc_reports.build_release_evidence_package(
            store, pid, build_id="B1", candidate_sha="b" * 40, r96_decision="ALLOW",
        )
        assert held_pkg.status == "hold" and held_pkg.unexecuted_approved == ("TC-G2",)
        assert qc_findings.list_findings(store, pid) == []


def test_m34_boundary_empty_build_persistent_failures_and_byte_limit(tmp_path):
    from desktop import qc_reports, qc_store
    from tools.orchestration import qa_brief

    # Empty build snapshots + outcome alias + blocked + persistent failures
    empty_b = qa_brief.compare_build_snapshots([], [], prior_build_id="B0", current_build_id="B1")
    assert (empty_b.prior_passed, empty_b.current_passed, empty_b.newly_failing, empty_b.newly_passing, empty_b.persistent_failures) == (0, 0, (), (), ())

    pers = qa_brief.compare_build_snapshots(
        [{"case_id": "TC-P", "outcome": "failed"}, {"case_id": "TC-BLK", "outcome": "blocked"}],
        [{"case_id": "TC-P", "outcome": "failed"}, {"case_id": "TC-BLK2", "outcome": "blocked"}],
        prior_build_id="B1",
        current_build_id="B2",
    )
    assert pers.persistent_failures == ("TC-P",)
    assert pers.prior_blocked == 1 and pers.current_blocked == 1
    assert pers.prior_failed == 1 and pers.current_failed == 1

    # Empty build in store still reconciles cleanly with zero denominator and lists unexecuted approved cases
    vault = tmp_path.resolve() / "qa-m34-bnd"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("EmptyBuild")
        c = store.save_case_draft(pid, "TC-B", "Case B", (qc_store.StepDraft(1, "Step", "OK"),))
        qc_store.approve_case(store, c, expected_revision=1, request_id="b-app")
        pkg = qc_reports.build_release_evidence_package(store, pid, build_id="B-empty", candidate_sha="c" * 40)
        assert pkg.reconciled is True and pkg.status == "hold"
        assert qc_reports._reconcile_exports({}, pkg.markdown, pkg.xlsx_bytes) == ()
        assert pkg.unexecuted_approved == ("TC-B",)
        assert pkg.build_comparison is None
        with pytest.raises(ValueError, match="limit|size|bytes"):
            qc_reports.build_release_evidence_package(store, pid, build_id="B-empty", candidate_sha="c" * 40, max_bytes=64)


def test_m34_resilience_reconcile_exports_detects_md_and_xlsx_tamper(tmp_path):
    from desktop import qc_findings, qc_reports, qc_runs, qc_store

    vault = tmp_path.resolve() / "qa-m34-res"
    with qc_store.QCStore(vault) as store:
        pid, _r1, _r2, _draft, _a1, _rt1 = _m34_seed_two_builds(store, qc_runs, qc_store, qc_findings)
        pkg = qc_reports.build_release_evidence_package(store, pid, build_id="B2", candidate_sha="d" * 40)
        assert pkg.reconciled is True

        # Tampered Markdown count detected
        bad_md = pkg.markdown.replace("| Passed | 1 |", "| Passed | 99 |")
        disc_md = qc_reports._reconcile_exports(pkg.counts, bad_md, pkg.xlsx_bytes)
        assert any("markdown" in d.lower() and "passed" in d.lower() for d in disc_md)

        # Tampered XLSX ZIP detected
        import io
        import zipfile
        buf = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(pkg.xlsx_bytes), "r") as zin, zipfile.ZipFile(buf, "w") as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename == "xl/worksheets/sheet1.xml":
                    data = data.decode("utf-8").replace("<v>1</v>", "<v>88</v>", 1).encode("utf-8")
                zout.writestr(item, data)
        disc_xl = qc_reports._reconcile_exports(pkg.counts, pkg.markdown, buf.getvalue())
        assert any("xlsx" in d.lower() for d in disc_xl)

        # Corrupt XLSX returns discrepancy rather than crashing silently
        disc_corrupt = qc_reports._reconcile_exports(pkg.counts, pkg.markdown, b"not-a-zip")
        assert any("xlsx" in d.lower() for d in disc_corrupt)
