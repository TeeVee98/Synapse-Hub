# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Evidence-backed report projection, Markdown export, and formula defense.

Keeps manual execution, M23S vault observations, Hub project projections, and
load/performance metrics strictly separate. Never averages P95 values, never
invokes a test runner, and never implies release authorization.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
import io
import re
from typing import Any, Mapping, Sequence
from xml.etree import ElementTree
from xml.sax.saxutils import escape as xml_escape
import zipfile

from desktop import qc_findings, qc_runs
from desktop.qc_store import QCStore, ValidationError, WorkScope
from tools.orchestration import qa_brief

MAX_EXPORT_BYTES = 524_288
_FORMULA_PREFIXES = ("=", "+", "-", "@")
_XML_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_SAFE_FORMULA_RE = re.compile(r"^=[A-Z0-9_(),.:+\-*/\s]+$")
_FORBIDDEN_FORMULA_TOKENS = ("CMD", "SHELL", "HYPERLINK", "WEBSERVICE", "IMPORT", "EXEC", "CALL", "DDE", "EVAL")

__all__ = [
    "MAX_EXPORT_BYTES",
    "ReportSlice",
    "BuildReport",
    "ReleaseEvidencePackage",
    "neutralize_cell",
    "excel_export_capability",
    "verify_export_receipt",
    "compose_report_summary",
    "export_report_markdown",
    "export_report_xlsx",
    "build_release_evidence_package",
    "summarize_journey_proof",
]


@dataclass(frozen=True)
class ReportSlice:
    scope: WorkScope
    origin: str
    numerator: int
    denominator: int
    ratio: str
    blocked: int
    skipped: int
    pending: int
    window_label: str
    stale_gaps: tuple[str, ...]
    definition: str


def neutralize_cell(value: Any) -> str:
    """Prevent spreadsheet formula injection while sanitizing sensitive text."""
    text = qc_findings.sanitize_text(str(value if value is not None else ""))
    if text and text[0] in _FORMULA_PREFIXES:
        return "'" + text
    return text


def excel_export_capability() -> dict[str, Any]:
    """Report offline Excel (.xlsx) export backed by stdlib OpenXML (no openpyxl needed)."""
    return {
        "supported": True,
        "engine": "stdlib_openxml",
        "reason": "Offline Excel (.xlsx) export ready (stdlib OpenXML, no openpyxl required).",
    }


@dataclass(frozen=True)
class StudioScope:
    project_id: str
    build_id: str | None

    def __post_init__(self):
        for key in ("project_id", "build_id"):
            value = getattr(self, key)
            if key == "build_id" and value is None:
                continue
            if not isinstance(value, str) or not value.strip():
                raise ValidationError(f"Invalid {key}")


@dataclass(frozen=True)
class ReportSnapshot:
    scope: StudioScope
    snapshot_id: str
    summary: Mapping[str, Any]


@dataclass(frozen=True)
class SaveReceipt:
    saved: bool
    size: int
    digest: str


def report_snapshot(store: QCStore, scope: StudioScope) -> ReportSnapshot:
    data = compose_report_summary(store, scope.project_id, build_id=scope.build_id)
    return ReportSnapshot(scope, data["snapshot_id"], data)


def verify_export_receipt(data: bytes, receipt: SaveReceipt | Mapping[str, Any]) -> str:
    """Validate non-empty exported bytes match the receipt size and SHA-256 digest."""
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise ValidationError("Export bytes cannot be empty")
    if isinstance(receipt, SaveReceipt):
        expected_size = receipt.size
        expected_digest = receipt.digest
    elif isinstance(receipt, Mapping):
        expected_size = receipt.get("size")
        expected_digest = receipt.get("digest")
    else:
        raise ValidationError("Invalid export receipt")
    if type(expected_size) is not int or expected_size != len(data):
        raise ValidationError("Export receipt size mismatch")
    if not isinstance(expected_digest, str) or not expected_digest:
        raise ValidationError("Export receipt digest missing")
    actual_digest = hashlib.sha256(data).hexdigest()
    if actual_digest != expected_digest:
        raise ValidationError("Export receipt digest mismatch")
    return actual_digest


def save_selected_report(snapshot: ReportSnapshot, format_name: str) -> tuple[bytes, SaveReceipt]:
    """Prepare exact output bytes. Only the native writer may acknowledge persistence."""
    if format_name == "xlsx":
        data = export_report_xlsx(snapshot.summary)
    elif format_name == "markdown":
        data = export_report_markdown(snapshot.summary).encode("utf-8")
    else:
        raise ValidationError("Invalid report format")
    return data, SaveReceipt(False, len(data), hashlib.sha256(data).hexdigest())


def compose_report_summary(
    store: QCStore,
    project_id: str,
    *,
    build_id: str | None = None,
    m23s_counts: Mapping[str, Any] | None = None,
    project_projection: Mapping[str, Any] | None = None,
    load_metrics: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compose distinct source-labelled summary buckets without merging verdicts."""
    manual = qc_runs.manual_progress_summary(store, project_id, build_id=build_id)
    stale_gaps: list[str] = []
    if manual["unresolved"]:
        stale_gaps.append("Legacy attempts without verified builds: " + str(manual["unresolved"]))
    if manual["denominator"] == 0:
        stale_gaps.append("No finalized manual pass/fail outcomes in scope")
    if m23s_counts is None:
        stale_gaps.append("No M23S vault snapshot attached")
    if project_projection is None:
        stale_gaps.append("No trusted Hub project projection attached")

    perf_rows = list(load_metrics or ())
    summary = {
        "project_id": project_id,
        "build_id": build_id,
        "time_window": "selected_build" if build_id else "all_local_history",
        "release_authorization": False,
        "stale_gaps": stale_gaps,
        "manual": {
            **manual,
            "definition": "passed / (passed + failed); blocked, skipped, and pending reported separately",
        },
        "vault": {
            "source": "vault",
            "attached": m23s_counts is not None,
            "observations": int((m23s_counts or {}).get("observations", 0)),
            "pending": int((m23s_counts or {}).get("pending", 0)),
            "sample_limit": int((m23s_counts or {}).get("sample_limit", 100)),
        },
        "hub": {
            "source": "hub",
            "attached": project_projection is not None,
            "runner_invoked": False,
            "quality_view": dict((project_projection or {}).get("quality_view") or {}),
        },
        "performance": {
            "source": "performance",
            "attached": load_metrics is not None,
            "samples": len(perf_rows),
            "rows": [
                {
                    "framework": neutralize_cell(r.get("framework", "unknown")),
                    "requests": r.get("requests"),
                    "p95": r.get("p95"),
                    "origin": neutralize_cell(r.get("source", "local")),
                }
                for r in perf_rows
            ],
            "note": "Individual load sample P95 values are preserved; P95 values are never averaged across runs.",
        },
    }


    canonical = json.dumps(summary, sort_keys=True, separators=(",", ":"), allow_nan=False)
    summary["snapshot_id"] = hashlib.sha256(canonical.encode()).hexdigest()
    return summary


def export_report_markdown(summary: Mapping[str, Any], *, max_bytes: int = MAX_EXPORT_BYTES) -> str:
    """Render a sanitized, formula-safe, byte-bounded Markdown summary report."""
    manual = summary.get("manual") or {}
    vault = summary.get("vault") or {}
    perf = summary.get("performance") or {}
    lines = [
        f"# Synapse QA Report — {neutralize_cell(summary.get('project_id', 'unknown'))}",
        f"- Build: {neutralize_cell(summary.get('build_id') or 'all')}",
        f"- Window: {neutralize_cell(summary.get('time_window', 'all_local_history'))}",
        "- Disclaimer: Informational summary only; never implies release authorization.",
        "",
        "## Manual Execution (source: manual)",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Pass Ratio | {neutralize_cell(manual.get('pass_ratio', 'unknown'))} |",
        f"| Denominator (passed + failed) | {manual.get('denominator', 0)} |",
        f"| Passed | {manual.get('passed', 0)} |",
        f"| Failed | {manual.get('failed', 0)} |",
        f"| Blocked | {manual.get('blocked', 0)} |",
        f"| Skipped | {manual.get('skipped', 0)} |",
        f"| Unresolved builds | {manual.get('unresolved', 0)} |",
        f"| Running | {manual.get('running', 0)} |",
        f"| Pending | {manual.get('pending', 0)} |",
        "",
        "## Vault Observations (source: vault)",
        f"- Attached: {bool(vault.get('attached'))}",
        f"- Observations: {vault.get('observations', 0)} (latest {vault.get('sample_limit', 100)} window)",
        "",
        "## Performance / Load (source: performance — separate from functional pass rate)",
        f"- Samples: {perf.get('samples', 0)}",
    ]
    gaps = summary.get("stale_gaps") or []
    if gaps:
        lines.extend(["", "## Data Gaps", *[f"- {neutralize_cell(g)}" for g in gaps]])
    text = "\n".join(lines) + "\n"
    encoded = text.encode("utf-8")
    if len(encoded) > max_bytes:
        raise ValueError(f"Export exceeds byte limit ({len(encoded)} > {max_bytes})")
    return text


def _col_letters(index: int) -> str:
    letters = ""
    n = index + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        letters = chr(ord("A") + rem) + letters
    return letters


def _build_sheet_xml(rows: Sequence[Sequence[Any]]) -> str:
    row_chunks: list[str] = []
    for r_idx, row in enumerate(rows, start=1):
        cells: list[str] = []
        for c_idx, raw in enumerate(row):
            ref = f"{_col_letters(c_idx)}{r_idx}"
            if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                cells.append(f'<c r="{ref}"><v>{raw}</v></c>')
            else:
                safe = _XML_CTRL_RE.sub("", neutralize_cell(raw))
                cells.append(
                    f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{xml_escape(safe)}</t></is></c>'
                )
        row_chunks.append(f'<row r="{r_idx}">{"".join(cells)}</row>')
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(row_chunks)}</sheetData>'
        "</worksheet>"
    )


def export_report_xlsx(summary: Mapping[str, Any], *, max_bytes: int = MAX_EXPORT_BYTES) -> bytes:
    """Render a sanitized, formula-safe OpenXML .xlsx report using Python stdlib only."""
    manual = summary.get("manual") or {}
    vault = summary.get("vault") or {}
    hub = summary.get("hub") or {}
    perf = summary.get("performance") or {}
    gaps = summary.get("stale_gaps") or []

    summary_rows: list[list[Any]] = [
        ["Section", "Metric", "Value", "Source / Notes"],
        ["Metadata", "Project", summary.get("project_id", "unknown"), "local"],
        ["Metadata", "Build", summary.get("build_id") or "all", "local"],
        ["Metadata", "Time Window", summary.get("time_window", "all_local_history"), "local"],
        ["Metadata", "Release Authorization", "false", "Informational summary only; never implies release authorization."],
        ["Manual", "Pass Ratio", manual.get("pass_ratio", "unknown"), "passed / (passed + failed)"],
        ["Manual", "Denominator", int(manual.get("denominator", 0)), "manual"],
        ["Manual", "Passed", int(manual.get("passed", 0)), "manual"],
        ["Manual", "Failed", int(manual.get("failed", 0)), "manual"],
        ["Manual", "Blocked", int(manual.get("blocked", 0)), "manual"],
        ["Manual", "Skipped", int(manual.get("skipped", 0)), "manual"],
        ["Manual", "Unresolved builds", int(manual.get("unresolved", 0)), "manual"],
        ["Manual", "Running", int(manual.get("running", 0)), "manual"],
        ["Manual", "Pending", int(manual.get("pending", 0)), "manual"],
        ["Vault", "Attached", str(bool(vault.get("attached"))), "vault"],
        ["Vault", "Observations", int(vault.get("observations", 0)), f"latest {vault.get('sample_limit', 100)} window"],
        ["Hub", "Attached", str(bool(hub.get("attached"))), "hub (runner_invoked=false)"],
    ]
    for gap in gaps:
        summary_rows.append(["Data Gap", "Notice", gap, "disclosure"])

    perf_rows: list[list[Any]] = [
        ["Framework", "Requests", "P95", "Origin", "Note"],
    ]
    for item in perf.get("rows") or ():
        perf_rows.append([
            item.get("framework", "unknown"),
            item.get("requests") if item.get("requests") is not None else "",
            item.get("p95") if item.get("p95") is not None else "",
            item.get("origin", "local"),
            "Individual run P95 (never averaged)",
        ])

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            "</Types>",
        )
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>",
        )
        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            "<sheets>"
            '<sheet name="Summary" sheetId="1" r:id="rId1"/>'
            '<sheet name="Performance" sheetId="2" r:id="rId2"/>'
            "</sheets>"
            "</workbook>",
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>'
            "</Relationships>",
        )
        zf.writestr("xl/worksheets/sheet1.xml", _build_sheet_xml(summary_rows))
        zf.writestr("xl/worksheets/sheet2.xml", _build_sheet_xml(perf_rows))

    data = buf.getvalue()
    if len(data) > max_bytes:
        raise ValueError(f"XLSX export exceeds byte limit ({len(data)} > {max_bytes})")
    return data


@dataclass(frozen=True)
class BuildReport:
    """Immutable reconciled release evidence package bound to one snapshot."""

    candidate_sha: str
    evidence_digest: str
    status: str
    reconciled: bool
    snapshot_id: str
    project_id: str
    build_id: str
    r96_decision: str
    counts: Mapping[str, int]
    unexecuted_approved: tuple[str, ...]
    unresolved_findings: tuple[str, ...]
    retest_links: tuple[dict[str, Any], ...]
    failure_groups: Mapping[str, list[dict[str, Any]]]
    build_comparison: dict[str, Any] | None
    markdown: str
    xlsx_bytes: bytes
    discrepancies: tuple[str, ...]


ReleaseEvidencePackage = BuildReport


def _is_safe_trusted_formula(formula: str) -> bool:
    if not isinstance(formula, str):
        return False
    stripped = formula.strip()
    upper = stripped.upper()
    if not _SAFE_FORMULA_RE.fullmatch(upper):
        return False
    return not any(tok in upper for tok in _FORBIDDEN_FORMULA_TOKENS)


def _reconcile_exports(counts: Mapping[str, int], md_text: str, xlsx_bytes: bytes) -> tuple[str, ...]:
    """Independently parse Markdown and XLSX exports and compare every disposition count."""
    discrepancies: list[str] = []
    expected_denom = int(counts.get("passed", 0)) + int(counts.get("failed", 0))
    expected_ratio = f"{int(counts.get('passed', 0))}/{expected_denom}" if expected_denom > 0 else "unknown"
    field_map = (
        ("Passed", str(int(counts.get("passed", 0)))),
        ("Failed", str(int(counts.get("failed", 0)))),
        ("Blocked", str(int(counts.get("blocked", 0)))),
        ("Skipped", str(int(counts.get("skipped", 0)))),
        ("Running", str(int(counts.get("running", 0)))),
        ("Pending", str(int(counts.get("pending", 0)))),
        ("Denominator", str(expected_denom)),
        ("Pass Ratio", expected_ratio),
    )
    for label, exp_val in field_map:
        md_label = "Denominator (passed + failed)" if label == "Denominator" else label
        match = re.search(rf"^\|\s*{re.escape(md_label)}\s*\|\s*([^|]+?)\s*\|$", md_text, re.M)
        if not match or match.group(1).strip() != exp_val:
            actual = match.group(1).strip() if match else "missing"
            discrepancies.append(f"markdown:{label}:{actual}!={exp_val}")
    try:
        with zipfile.ZipFile(io.BytesIO(xlsx_bytes), "r") as zf:
            root = ElementTree.fromstring(zf.read("xl/worksheets/sheet1.xml"))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, ValueError, OSError):
        discrepancies.append("xlsx:unreadable_archive")
        return tuple(discrepancies)
    xl_vals: dict[str, str] = {}
    for row in root.findall(".//{*}row"):
        cells = ["".join(c.itertext()) for c in row]
        if len(cells) >= 3:
            xl_vals[cells[1]] = cells[2]
    for label, exp_val in field_map:
        if xl_vals.get(label) != exp_val:
            discrepancies.append(f"xlsx:{label}:{xl_vals.get(label, 'missing')}!={exp_val}")
    return tuple(discrepancies)


def _inject_trusted_formulas(
    base_xlsx: bytes,
    trusted_formulas: Mapping[str, str],
    *,
    max_bytes: int,
) -> bytes:
    """Append explicit allowlisted formula cells to sheet1.xml without relaxing untrusted neutralization."""
    for label, formula in trusted_formulas.items():
        if not _is_safe_trusted_formula(formula):
            raise ValueError(f"Unsafe trusted formula for {label}")
    with zipfile.ZipFile(io.BytesIO(base_xlsx), "r") as zin:
        root_xml = zin.read("xl/worksheets/sheet1.xml").decode("utf-8")
        row_nums = [int(m) for m in re.findall(r'<row r="(\d+)">', root_xml)]
        next_row = (max(row_nums) if row_nums else 1) + 1
        extra_rows: list[str] = []
        for idx, (label, formula) in enumerate(trusted_formulas.items()):
            r_num = next_row + idx
            safe_label = _XML_CTRL_RE.sub("", neutralize_cell(label))
            body = xml_escape(formula.strip()[1:])
            extra_rows.append(
                f'<row r="{r_num}">'
                f'<c r="A{r_num}" t="inlineStr"><is><t xml:space="preserve">TrustedFormula</t></is></c>'
                f'<c r="B{r_num}" t="inlineStr"><is><t xml:space="preserve">{xml_escape(safe_label)}</t></is></c>'
                f'<c r="C{r_num}"><f>{body}</f></c>'
                f'<c r="D{r_num}" t="inlineStr"><is><t xml:space="preserve">trusted_formula</t></is></c>'
                "</row>"
            )
        patched_xml = root_xml.replace("</sheetData>", "".join(extra_rows) + "</sheetData>", 1)
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                payload = patched_xml.encode("utf-8") if item.filename == "xl/worksheets/sheet1.xml" else zin.read(item.filename)
                zout.writestr(item, payload)
    result = out.getvalue()
    if len(result) > max_bytes:
        raise ValueError(f"XLSX export exceeds byte limit ({len(result)} > {max_bytes})")
    return result


def build_release_evidence_package(
    store: QCStore,
    project_id: str,
    *,
    build_id: str,
    candidate_sha: str,
    prior_build_id: str | None = None,
    expected_snapshot_id: str | None = None,
    r96_decision: str = "HOLD",
    trusted_formulas: Mapping[str, str] | None = None,
    max_bytes: int = MAX_EXPORT_BYTES,
) -> BuildReport:
    """Join immutable snapshot, failures, risks, retests, unexecuted cases, and reconciled exports."""
    snap = report_snapshot(store, StudioScope(project_id, build_id))
    if expected_snapshot_id is not None and snap.snapshot_id != expected_snapshot_id:
        raise ValidationError("stale snapshot: report data changed after preview")
    conn = store._require_conn()
    att_rows = [
        dict(r)
        for r in conn.execute(
            "SELECT attempt_id, run_id, case_id, case_revision, parent_id, result, reason, build_id "
            "FROM attempts WHERE project_id=? AND build_id=? ORDER BY created_at ASC, rowid ASC",
            (project_id, build_id),
        ).fetchall()
    ]
    counts = dict.fromkeys(("passed", "failed", "blocked", "skipped", "pending", "running"), 0)
    retest_links: list[dict[str, Any]] = []
    fail_entries: list[dict[str, Any]] = []
    executed_cases: set[str] = set()
    for row in att_rows:
        res = str(row["result"])
        counts[res] = counts.get(res, 0) + 1
        executed_cases.add(str(row["case_id"]))
        if row["parent_id"]:
            retest_links.append({
                "attempt_id": row["attempt_id"],
                "parent_id": row["parent_id"],
                "case_id": row["case_id"],
                "build_id": row["build_id"],
                "result": res,
            })
        if res in ("failed", "blocked"):
            fail_entries.append({
                "case_id": row["case_id"],
                "error": row["reason"] or res,
                "origin": "manual",
                "build_id": build_id,
            })
    approved_rows = conn.execute(
        "SELECT DISTINCT case_id FROM case_revisions WHERE project_id=? AND status='approved' ORDER BY case_id ASC",
        (project_id,),
    ).fetchall()
    unexecuted_approved = tuple(sorted(str(r["case_id"]) for r in approved_rows if str(r["case_id"]) not in executed_cases))
    draft_rows = conn.execute(
        "SELECT draft_id FROM defect_drafts WHERE project_id=? AND status!='resolved' ORDER BY draft_id ASC",
        (project_id,),
    ).fetchall()
    unresolved_findings = tuple(str(r["draft_id"]) for r in draft_rows)
    failure_groups = qc_findings.group_compatible_failures(fail_entries) if fail_entries else {}
    comparison: dict[str, Any] | None = None
    if prior_build_id:
        prior_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT case_id, result FROM attempts WHERE project_id=? AND build_id=?",
                (project_id, prior_build_id),
            ).fetchall()
        ]
        brief = qa_brief.compare_build_snapshots(
            prior_rows, att_rows, prior_build_id=prior_build_id, current_build_id=build_id
        )
        comparison = {
            **asdict(brief),
            "newly_failing": list(brief.newly_failing),
            "newly_passing": list(brief.newly_passing),
            "persistent_failures": list(brief.persistent_failures),
        }
    base_md = export_report_markdown(snap.summary, max_bytes=max_bytes)
    extra_lines = [
        "",
        "## Release Evidence Package",
        f"- Snapshot ID: {snap.snapshot_id}",
        f"- R96 Decision: {neutralize_cell(r96_decision)}",
        f"- Unexecuted Approved Cases: {', '.join(unexecuted_approved) if unexecuted_approved else 'none'}",
        f"- Unresolved Findings: {', '.join(unresolved_findings) if unresolved_findings else 'none'}",
        f"- Retest Links: {len(retest_links)}",
    ]
    if comparison is not None:
        extra_lines.append(f"- Build Comparison: {neutralize_cell(comparison['headline'])}")
    md_text = base_md + "\n".join(extra_lines) + "\n"
    if len(md_text.encode("utf-8")) > max_bytes:
        raise ValueError(f"Export exceeds byte limit ({len(md_text.encode('utf-8'))} > {max_bytes})")
    xlsx_bytes = export_report_xlsx(snap.summary, max_bytes=max_bytes)
    if trusted_formulas:
        xlsx_bytes = _inject_trusted_formulas(xlsx_bytes, trusted_formulas, max_bytes=max_bytes)
    discrepancies = _reconcile_exports(counts, md_text, xlsx_bytes)
    reconciled = len(discrepancies) == 0
    decision_clean = str(r96_decision or "HOLD").strip().upper() or "HOLD"
    status = (
        "ready"
        if decision_clean == "ALLOW" and reconciled and not unresolved_findings and not unexecuted_approved
        else "hold"
    )
    ev_raw = json.dumps(
        {
            "candidate_sha": str(candidate_sha),
            "project_id": project_id,
            "build_id": build_id,
            "snapshot_id": snap.snapshot_id,
            "r96_decision": decision_clean,
            "counts": counts,
            "reconciled": reconciled,
            "discrepancies": list(discrepancies),
            "md_sha256": hashlib.sha256(md_text.encode("utf-8")).hexdigest(),
            "xlsx_sha256": hashlib.sha256(xlsx_bytes).hexdigest(),
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return BuildReport(
        candidate_sha=str(candidate_sha),
        evidence_digest=hashlib.sha256(ev_raw).hexdigest(),
        status=status,
        reconciled=reconciled,
        snapshot_id=snap.snapshot_id,
        project_id=project_id,
        build_id=build_id,
        r96_decision=decision_clean,
        counts=counts,
        unexecuted_approved=unexecuted_approved,
        unresolved_findings=unresolved_findings,
        retest_links=tuple(retest_links),
        failure_groups=failure_groups,
        build_comparison=comparison,
        markdown=md_text,
        xlsx_bytes=xlsx_bytes,
        discrepancies=discrepancies,
    )


def export_pilot_ledger_markdown(ledger: Any, *, max_bytes: int = MAX_EXPORT_BYTES) -> str:
    """Export an aggregate formula-safe PilotLedger summary without individual study IDs."""
    savings = f"{ledger.median_savings_pct}%" if ledger.median_savings_pct is not None else "n/a"
    lines = [
        "# Synapse Studio Field Study Ledger",
        f"- Candidate: {neutralize_cell(ledger.candidate_sha)}",
        f"- Evidence Digest: {neutralize_cell(ledger.evidence_digest)}",
        f"- Status: {neutralize_cell(ledger.status)}",
        f"- Paired Runs: {int(ledger.paired_runs)}",
        f"- Median Savings: {neutralize_cell(savings)}",
        f"- Independent Completion: {ledger.independent_completion_pct}%",
        f"- Abandoned: {int(ledger.abandoned)}",
        f"- Incomplete Pairs: {int(ledger.incomplete_pairs)}",
        "",
        "## By Role",
        "| Role | Pairs | Completed | Abandoned |",
        "| --- | --- | --- | --- |",
    ]
    for role in sorted((ledger.by_role or {}).keys()):
        row = ledger.by_role[role]
        lines.append(
            f"| {neutralize_cell(role)} | {int(row.get('pairs', 0))} | "
            f"{int(row.get('completed', 0))} | {int(row.get('abandoned', 0))} |"
        )
    if ledger.hold_reasons:
        lines.extend(["", "## Hold Reasons", *[f"- {neutralize_cell(r)}" for r in ledger.hold_reasons]])
    text = "\n".join(lines) + "\n"
    encoded = text.encode("utf-8")
    if len(encoded) > max_bytes:
        raise ValueError(f"Export exceeds byte limit ({len(encoded)} > {max_bytes})")
    return text


def summarize_journey_proof(proof: Mapping[str, Any]) -> dict[str, Any]:
    """Project an R100 JourneyProof mapping into a safe read-only summary payload."""
    rows = proof.get("journeys") or ()
    return {
        "candidate_sha": str(proof.get("candidate_sha") or ""),
        "evidence_digest": str(proof.get("evidence_digest") or ""),
        "status": str(proof.get("status") or "hold"),
        "completed": int(proof.get("completed") or 0),
        "total_required": 3,
        "hold_reasons": [str(r) for r in (proof.get("hold_reasons") or ())],
        "journey_count": len(rows),
    }
