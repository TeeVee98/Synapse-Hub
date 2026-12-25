# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Evidence-backed report projection, Markdown export, and formula defense.

Keeps manual execution, M23S vault observations, Hub project projections, and
load/performance metrics strictly separate. Never averages P95 values, never
invokes a test runner, and never implies release authorization.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import io
import re
from typing import Any, Mapping, Sequence
from xml.sax.saxutils import escape as xml_escape
import zipfile

from desktop import qc_findings, qc_runs
from desktop.qc_store import QCStore, ValidationError, WorkScope

MAX_EXPORT_BYTES = 524_288
_FORMULA_PREFIXES = ("=", "+", "-", "@")
_XML_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

__all__ = [
    "MAX_EXPORT_BYTES",
    "ReportSlice",
    "neutralize_cell",
    "excel_export_capability",
    "verify_export_receipt",
    "compose_report_summary",
    "export_report_markdown",
    "export_report_xlsx",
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
