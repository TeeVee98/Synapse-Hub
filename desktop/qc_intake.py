# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Safe offline intake adapter reusing authoritative Hub readers.

Reuses OpenXML guard, MCP Excel/DOCX readers, Goldfish bounded spec reader,
and manual test case Markdown parser directly in-process (zero MCP subprocess).
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any, Iterator, Mapping, Sequence
import zipfile

from desktop.qc_store import QCStore, StepDraft, ValidationError, WorkScope
from tools.contrib.openxml_guard import safe_open_zip, safe_parse_xml, validate_openxml_path
from tools.lint.manual_tc_linter import parse_markdown_tables
from tools.manual.requirement_trace import (
    _REQ_ID_RE,
    extract_docx_requirements,
    read_docx_text_blocks,
)
from tools.mcp.mcp_excel_server import NS_MAIN, NS_REL, get_shared_strings, get_sheet_names, read_sheet_rows
from tools.orchestration.goldfish_review import evaluate_spec_content, read_bounded_spec_document

MAX_IMPORT_BYTES = 5 * 1024 * 1024
MAX_IMPORT_ROWS = 500
_CELL_REF_RE = re.compile(r"^([A-Za-z]+)(\d+)$")
_FIVE_COL_HEADERS = ("id", "step", "action", "data", "expected")
_FORMULA_HARD_PREFIXES = ("=", "@")

__all__ = [
    "MAX_IMPORT_BYTES",
    "MAX_IMPORT_ROWS",
    "ImportPreview",
    "preview_import",
    "commit_import",
]


@dataclass(frozen=True)
class ImportPreview:
    source_handle: str
    filename: str
    sheet: str | None
    kind: str
    row_count: int
    column_mapping: dict[str, str]
    cases: tuple[dict[str, Any], ...]
    requirements: tuple[dict[str, Any], ...]
    conflicts: tuple[str, ...]
    errors: tuple[str, ...]
    digest: str
    truncated: bool
    doc_version: str = "1.0"
    canonical_digest: str = ""


def _compute_canonical_digest(
    kind: str,
    cases: Sequence[Mapping[str, Any]],
    requirements: Sequence[Mapping[str, Any]],
) -> str:
    """Order-independent canonical content digest for idempotent re-imports."""
    if kind == "requirements":
        items = sorted(
            [
                str(r.get("external_id") or "").upper(),
                str(r.get("doc_version") or ""),
                str(r.get("module") or ""),
                str(r.get("role") or ""),
                str(r.get("body") or "").strip(),
            ]
            for r in requirements
        )
    else:
        items = sorted(
            [
                str(c.get("case_id") or ""),
                str(c.get("title") or ""),
                str(c.get("module") or ""),
                str(c.get("role") or ""),
                str(c.get("doc_version") or ""),
                sorted(str(x) for x in (c.get("requirement_refs") or ())),
                [
                    [str(s.get("action") or ""), str(s.get("expected") or ""), str(s.get("input_ref") or "")]
                    for s in (c.get("steps") or ())
                ],
            ]
            for c in cases
        )
    raw = json.dumps([kind, items], sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


@contextmanager
def _scoped_workspace(staging_root: Path) -> Iterator[None]:
    prev = os.environ.get("SYNAPSE_WORKSPACE")
    os.environ["SYNAPSE_WORKSPACE"] = str(staging_root.resolve())
    try:
        yield
    finally:
        if prev is None:
            os.environ.pop("SYNAPSE_WORKSPACE", None)
        else:
            os.environ["SYNAPSE_WORKSPACE"] = prev


def _col_index(ref: str) -> int:
    match = _CELL_REF_RE.match(ref)
    if not match:
        return -1
    letters = match.group(1).upper()
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def _row_index(ref: str) -> int:
    match = _CELL_REF_RE.match(ref)
    return int(match.group(2)) if match else 0


def _is_formula_like(value: str) -> bool:
    stripped = value.lstrip()
    if not stripped:
        return False
    if stripped.startswith(_FORMULA_HARD_PREFIXES):
        return True
    if len(stripped) > 1 and stripped[0] in ("+", "-"):
        return True
    return False


def _resolve_staged_file(source_handle: str, staging_root: Path, allowed_ext: tuple[str, ...]) -> Path:
    handle = (source_handle or "").strip()
    if not handle or Path(handle).name != handle or ".." in handle:
        raise ValidationError(f"Invalid source handle: {source_handle}")
    root = Path(staging_root).resolve()
    candidate = root / handle
    if candidate.is_symlink():
        raise ValidationError(f"Forbidden symlink input: {handle}")
    if not candidate.exists():
        raise ValidationError(f"Staged file not found: {handle}")
    if not candidate.is_file() or candidate.stat().st_nlink != 1:
        raise ValidationError("Forbidden symlink or shared input")
    if candidate.suffix.lower() not in allowed_ext:
        raise ValidationError(f"Unsupported file extension: {candidate.suffix}")
    if candidate.stat().st_size == 0 and candidate.suffix.lower() in (".md", ".txt"):
        if candidate.resolve().parent != root:
            raise ValidationError("Staged file escapes staging directory")
        return candidate.resolve()
    try:
        validated = validate_openxml_path(
            str(candidate),
            workspace_root=root,
            allowed_extensions=allowed_ext,
            max_file_size=MAX_IMPORT_BYTES,
        )
    except (ValueError, PermissionError, OSError) as exc:
        raise ValidationError(f"Invalid staged file: {exc}") from exc
    if validated.is_symlink() or validated.resolve().parent != root:
        raise ValidationError("Staged file escapes staging directory")
    return validated


def _resolve_sheet_entry(zf: zipfile.ZipFile, sheet_name: str | None) -> tuple[str, str]:
    names = get_sheet_names(zf)
    if sheet_name is not None:
        if sheet_name not in names:
            raise ValidationError(f"Unknown sheet name: {sheet_name}")
        target_name = sheet_name
    else:
        target_name = names[0]

    target_rid = None
    if "xl/workbook.xml" in zf.namelist():
        with zf.open("xl/workbook.xml") as fp:
            wb_root = safe_parse_xml(fp)
        for sh in wb_root.iter(f"{NS_MAIN}sheet"):
            if sh.attrib.get("name") == target_name:
                target_rid = sh.attrib.get(f"{NS_REL}id")
                break
    if target_rid and "xl/_rels/workbook.xml.rels" in zf.namelist():
        with zf.open("xl/_rels/workbook.xml.rels") as fp:
            rels_root = safe_parse_xml(fp)
        for rel in rels_root:
            if rel.attrib.get("Id") == target_rid:
                raw_target = rel.attrib.get("Target", "").lstrip("/")
                if not raw_target.startswith("xl/"):
                    raw_target = f"xl/{raw_target}"
                if raw_target not in zf.namelist():
                    raise ValidationError(f"Worksheet target missing: {raw_target}")
                return target_name, raw_target
    fallback_idx = names.index(target_name) + 1
    entry = f"xl/worksheets/sheet{fallback_idx}.xml"
    if entry not in zf.namelist():
        raise ValidationError(f"Worksheet XML missing for sheet: {target_name}")
    return target_name, entry


def _decode_cell_value(c_el: Any, shared_strings: Sequence[str]) -> str:
    c_type = c_el.attrib.get("t")
    v_el = c_el.find(f"{NS_MAIN}v")
    raw = (v_el.text or "") if v_el is not None else ""
    if c_type == "inlineStr":
        return "".join(t.text or "" for t in c_el.iter(f"{NS_MAIN}t"))
    if c_type == "s" and raw.isdigit():
        idx = int(raw)
        return shared_strings[idx] if idx < len(shared_strings) else raw
    if c_type == "b":
        return "TRUE" if raw == "1" else "FALSE"
    return raw


def _parse_worksheet_grid(ws_root: Any, shared_strings: Sequence[str]) -> tuple[dict[tuple[int, int], str], int, int, list[str]]:
    grid: dict[tuple[int, int], str] = {}
    errors: list[str] = []
    max_col = 0
    max_row_seen = 0
    for row_el in ws_root.iter(f"{NS_MAIN}row"):
        r_attr = int(row_el.attrib.get("r", "0") or 0)
        for c_el in row_el.iter(f"{NS_MAIN}c"):
            ref = c_el.attrib.get("r", "")
            r_num = _row_index(ref) or r_attr
            c_num = _col_index(ref)
            if r_num <= 0 or c_num < 0:
                continue
            label = ref or f"R{r_num}C{c_num + 1}"
            if c_el.find(f"{NS_MAIN}f") is not None:
                errors.append(f"Formula cell rejected at {label}")
            val = _decode_cell_value(c_el, shared_strings)
            if _is_formula_like(val):
                errors.append(f"Formula-like value rejected at {label}")
            grid[(r_num, c_num)] = val
            max_col = max(max_col, c_num)
            max_row_seen = max(max_row_seen, r_num)
    return grid, max_col, max_row_seen, errors


def _fill_merged_cells(ws_root: Any, grid: dict[tuple[int, int], str]) -> None:
    for mc in ws_root.iter(f"{NS_MAIN}mergeCell"):
        span = mc.attrib.get("ref", "")
        if ":" not in span:
            continue
        start_ref, end_ref = span.split(":", 1)
        r1, c1 = _row_index(start_ref), _col_index(start_ref)
        r2, c2 = _row_index(end_ref), _col_index(end_ref)
        top_val = grid.get((r1, c1), "")
        if not top_val:
            continue
        for rr in range(r1, r2 + 1):
            for cc in range(c1, c2 + 1):
                if not grid.get((rr, cc)):
                    grid[(rr, cc)] = top_val


def _read_xlsx_strict(
    path: Path,
    *,
    sheet_name: str | None,
    max_rows: int,
    staging_root: Path,
) -> tuple[str, list[list[str]], list[str], bool]:
    try:
        zf_ctx = safe_open_zip(path, max_uncompressed_size=50 * 1024 * 1024, max_ratio=50.0)
    except (ValueError, zipfile.BadZipFile, OSError) as exc:
        raise ValidationError(f"Invalid .xlsx archive: {exc}") from exc

    with zf_ctx as zf:
        if any("vbaproject.bin" in n.lower() or "macrosheets/" in n.lower() for n in zf.namelist()):
            raise ValidationError("Workbook contains forbidden macro content")
        resolved_name, entry = _resolve_sheet_entry(zf, sheet_name)
        shared_strings = get_shared_strings(zf)
        with zf.open(entry) as fp:
            ws_root = safe_parse_xml(fp)
        grid, max_col, max_row_seen, errors = _parse_worksheet_grid(ws_root, shared_strings)
        _fill_merged_cells(ws_root, grid)

    # Reuse Hub reader inside scoped workspace to verify OpenXML compatibility.
    with _scoped_workspace(staging_root):
        _ = read_sheet_rows(str(path), sheet_name=resolved_name, max_rows=min(max_rows + 1, 5))

    rows: list[list[str]] = []
    for r_num in range(1, max_row_seen + 1):
        row = [grid.get((r_num, c_num), "") for c_num in range(max_col + 1)]
        if any(cell.strip() for cell in row):
            rows.append(row)
    truncated = len(rows) > max_rows
    if truncated:
        rows = rows[:max_rows]
        errors.append(f"Input truncated: exceeded max_rows={max_rows}")
    return resolved_name, rows, errors, truncated


def _infer_mapping(headers: Sequence[str], explicit: Mapping[str, str] | None) -> tuple[dict[str, str], list[str]]:
    norm = {h.strip().lower(): h for h in headers if h.strip()}
    if len(norm) != sum(bool(h.strip()) for h in headers):
        return {}, ["Duplicate columns must be renamed before import"]
    if explicit:
        if not isinstance(explicit, Mapping) or not all(isinstance(v, str) for v in explicit.values()):
            return {}, ["Column mapping must contain header names"]
        if len(set(explicit.values())) != len(explicit):
            return {}, ["Each source column can be mapped only once"]
        missing = [f"{k}->{v}" for k, v in explicit.items() if v not in headers]
        if missing:
            return {}, [f"Mapped column not found: {', '.join(missing)}"]
        needed = ("case_id", "action", "expected")
        absent = [k for k in needed if k not in explicit]
        if absent:
            return {}, [f"Explicit mapping missing required fields: {', '.join(absent)}"]
        return dict(explicit), []
    if all(col in norm for col in _FIVE_COL_HEADERS):
        return {
            "case_id": norm["id"],
            "step": norm["step"],
            "action": norm["action"],
            "test_data": norm["data"],
            "expected": norm["expected"],
        }, []
    iso_pairs = {
        "case_id": ("tc id", "case id", "id"),
        "title": ("test title", "title", "summary"),
        "preconditions": ("pre-condition", "preconditions"),
        "action": ("test steps", "steps", "action"),
        "expected": ("expected result", "expected"),
        "test_data": ("test data", "data"),
        "priority": ("priority",),
        "requirement_refs": ("req id", "requirement", "requirements"),
        "module": ("module", "domain", "feature"),
        "role": ("role", "actor", "persona"),
        "doc_version": ("doc version", "doc_version", "spec version", "version"),
    }
    inferred: dict[str, str] = {}
    for target, candidates in iso_pairs.items():
        for cand in candidates:
            if cand in norm:
                inferred[target] = norm[cand]
                break
    if all(k in inferred for k in ("case_id", "action", "expected")):
        return inferred, []
    return {}, ["Ambiguous columns; explicit column mapping is required"]


def _group_case_rows(
    headers: Sequence[str],
    data_rows: Sequence[Sequence[str]],
    mapping: Mapping[str, str],
    *,
    source_label: str = "",
    default_doc_version: str = "1.0",
) -> tuple[list[dict[str, Any]], list[str]]:
    index = {h: i for i, h in enumerate(headers)}
    errors: list[str] = []
    cases_map: dict[str, dict[str, Any]] = {}

    def get(row: Sequence[str], field: str) -> str:
        col = mapping.get(field)
        if not col:
            return ""
        pos = index.get(col, -1)
        return row[pos] if 0 <= pos < len(row) else ""

    for r_idx, row in enumerate(data_rows, start=2):
        cid = get(row, "case_id").strip()
        action = get(row, "action")
        expected = get(row, "expected")
        if not cid:
            errors.append(f"Row {r_idx}: missing case ID")
            continue
        if _is_formula_like(action) or _is_formula_like(expected):
            errors.append(f"Row {r_idx}: formula-like value rejected")
            continue
        if not action.strip():
            errors.append(f"Row {r_idx} ({cid}): missing step action")
            continue
        if not expected.strip():
            errors.append(f"Row {r_idx} ({cid}): missing expected result")
            continue
        title = get(row, "title").strip() or cid
        prio = get(row, "priority").strip().upper() or "P1"
        if prio not in ("P0", "P1", "P2"):
            prio = "P1"
        refs_raw = get(row, "requirement_refs")
        refs = [r.strip() for r in re.split(r"[,;\s]+", refs_raw) if r.strip()]
        module = get(row, "module").strip()
        role = get(row, "role").strip()
        doc_ver = get(row, "doc_version").strip() or default_doc_version
        source_ref = f"{source_label}!R{r_idx}" if source_label else f"R{r_idx}"
        entry = cases_map.setdefault(
            cid,
            {
                "case_id": cid,
                "title": title,
                "preconditions": get(row, "preconditions"),
                "test_data": get(row, "test_data"),
                "priority": prio,
                "module": module,
                "role": role,
                "doc_version": doc_ver,
                "source_ref": source_ref,
                "requirement_refs": [],
                "steps": [],
            },
        )
        for ref in refs:
            if ref not in entry["requirement_refs"]:
                entry["requirement_refs"].append(ref)
        entry["steps"].append(
            {
                "ordinal": len(entry["steps"]) + 1,
                "action": action,
                "expected": expected,
                "input_ref": get(row, "test_data").strip() or None,
            }
        )
    return list(cases_map.values()), errors


def _preview_requirements(
    path: Path,
    *,
    staging_root: Path,
    doc_version: str,
) -> tuple[list[dict[str, Any]], list[str], list[str], bool]:
    ext = path.suffix.lower()
    errors: list[str] = []
    conflicts: list[str] = []
    reqs: list[dict[str, Any]] = []
    truncated = False

    if ext == ".docx":
        try:
            with _scoped_workspace(staging_root):
                blocks = read_docx_text_blocks(str(path))
                extracted = extract_docx_requirements(str(path), path.stem, doc_version)
        except (ValueError, zipfile.BadZipFile, OSError) as exc:
            raise ValidationError(f"Invalid .docx file: {exc}") from exc

        seen_bodies: dict[str, list[tuple[str, str]]] = {}
        for anchor, text in blocks:
            for match in _REQ_ID_RE.finditer(text):
                rid = match.group(1).upper().replace("_", "-")
                seen_bodies.setdefault(rid, []).append((anchor, text))
        for rid, occurrences in seen_bodies.items():
            unique_texts = {txt for _, txt in occurrences}
            if len(unique_texts) > 1:
                anchors = ", ".join(anc for anc, _ in occurrences)
                conflicts.append(f"Conflicting duplicate requirement {rid} across anchors: {anchors}")
        for rec in extracted:
            body_text = next(
                (txt for anc, txt in seen_bodies.get(rec.requirement_id, []) if anc == rec.source_anchor),
                rec.requirement_id,
            )
            reqs.append(
                {
                    "external_id": rec.requirement_id,
                    "doc_id": rec.document_id,
                    "doc_version": rec.document_version,
                    "source_anchor": rec.source_anchor,
                    "content_digest": rec.content_digest,
                    "title": rec.requirement_id,
                    "body": body_text,
                    "conflict_flag": any(rec.requirement_id in c for c in conflicts),
                }
            )
        if not reqs:
            errors.append("No requirement IDs found in DOCX document")
        return reqs, conflicts, errors, truncated

    # Markdown / plain-text spec via Goldfish bounded reader
    content, err, warnings = read_bounded_spec_document(str(path), max_bytes=MAX_IMPORT_BYTES)
    if err or content is None:
        errors.append(err or "Unable to read requirement specification")
        return reqs, conflicts, errors, True
    if any("truncat" in w[1].lower() for w in warnings):
        truncated = True
        errors.append("Specification truncated at byte limit")
    _ = evaluate_spec_content(content, filename=path.name)
    seen_md: dict[str, list[tuple[str, str]]] = {}
    for line_no, line in enumerate(content.splitlines(), start=1):
        for match in _REQ_ID_RE.finditer(line):
            rid = match.group(1).upper().replace("_", "-")
            anchor = f"line:{line_no}"
            seen_md.setdefault(rid, []).append((anchor, line.strip()))
    for rid, occurrences in seen_md.items():
        if len({txt for _, txt in occurrences}) > 1:
            conflicts.append(f"Conflicting duplicate requirement {rid} across lines")
        anchor, body = occurrences[0]
        reqs.append(
            {
                "external_id": rid,
                "doc_id": path.stem,
                "doc_version": doc_version,
                "source_anchor": anchor,
                "content_digest": hashlib.sha256(body.encode("utf-8")).hexdigest(),
                "title": rid,
                "body": body,
                "conflict_flag": any(rid in c for c in conflicts),
            }
        )
    if not reqs:
        errors.append("No requirement IDs found in specification")
    return reqs, conflicts, errors, truncated


def _detect_store_requirement_conflicts(
    store: QCStore,
    project_id: str,
    reqs: list[dict[str, Any]],
) -> list[str]:
    """Check extracted requirements against existing revisions stored in QCStore."""
    existing = store.list_requirements(project_id)
    by_ext: dict[str, list[dict[str, Any]]] = {}
    for old in existing:
        by_ext.setdefault(str(old["external_id"]).upper(), []).append(old)
    conflicts: list[str] = []
    for item in reqs:
        ext_u = str(item["external_id"]).upper()
        item_dig = hashlib.sha256(str(item.get("body") or "").encode("utf-8")).hexdigest()
        mismatch = next((old for old in by_ext.get(ext_u, ()) if str(old["content_digest"]) != item_dig), None)
        if mismatch is not None:
            conflicts.append(
                f"Conflicting revision for {ext_u} against stored v{mismatch['doc_version']} ({mismatch['source_anchor']})"
            )
            item["conflict_flag"] = True
    return conflicts


def preview_import(
    scope: WorkScope,
    source_handle: str,
    *,
    staging_root: Path,
    sheet_name: str | None = None,
    column_mapping: Mapping[str, str] | None = None,
    kind: str = "cases",
    max_rows: int = MAX_IMPORT_ROWS,
    doc_version: str = "1.0",
    store: QCStore | None = None,
) -> ImportPreview:
    """Inspect a privately staged file and return a non-mutating ImportPreview."""
    if kind not in ("cases", "requirements"):
        raise ValidationError(f"Unsupported import kind: {kind}")
    allowed = (".docx", ".md", ".txt") if kind == "requirements" else (".xlsx", ".md")
    path = _resolve_staged_file(source_handle, staging_root, allowed)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()

    if kind == "requirements":
        reqs, conflicts, errors, truncated = _preview_requirements(
            path, staging_root=staging_root, doc_version=doc_version
        )
        if store is not None:
            conflicts.extend(_detect_store_requirement_conflicts(store, scope.project_id, reqs))
        return ImportPreview(
            source_handle=source_handle,
            filename=path.name,
            sheet=None,
            kind="requirements",
            row_count=len(reqs),
            column_mapping={},
            cases=(),
            requirements=tuple(reqs),
            conflicts=tuple(conflicts),
            errors=tuple(errors),
            digest=digest,
            truncated=truncated,
            doc_version=doc_version,
            canonical_digest=_compute_canonical_digest("requirements", (), reqs),
        )

    if path.suffix.lower() == ".xlsx":
        resolved_sheet, rows, xlsx_errors, truncated = _read_xlsx_strict(
            path, sheet_name=sheet_name, max_rows=max_rows, staging_root=staging_root
        )
        if not rows:
            return ImportPreview(
                source_handle=source_handle, filename=path.name, sheet=resolved_sheet, kind="cases",
                row_count=0, column_mapping={}, cases=(), requirements=(), conflicts=(),
                errors=tuple(xlsx_errors + ["Workbook sheet is empty"]), digest=digest,
                truncated=truncated, doc_version=doc_version,
            )
        headers = rows[0]
        data_rows = rows[1:]
        mapping, map_errors = _infer_mapping(headers, column_mapping)
        if map_errors:
            return ImportPreview(
                source_handle=source_handle, filename=path.name, sheet=resolved_sheet, kind="cases",
                row_count=len(data_rows), column_mapping={}, cases=(), requirements=(), conflicts=(),
                errors=tuple(xlsx_errors + map_errors), digest=digest, truncated=truncated,
                doc_version=doc_version,
            )
        cases, row_errors = _group_case_rows(
            headers, data_rows, mapping,
            source_label=f"{path.name}:{resolved_sheet}",
            default_doc_version=doc_version,
        )
        return ImportPreview(
            source_handle=source_handle, filename=path.name, sheet=resolved_sheet, kind="cases",
            row_count=len(data_rows), column_mapping=mapping, cases=tuple(cases), requirements=(),
            conflicts=(), errors=tuple(xlsx_errors + row_errors), digest=digest, truncated=truncated,
            doc_version=doc_version,
            canonical_digest=_compute_canonical_digest("cases", cases, ()),
        )

    # Markdown case table via manual_tc_linter.parse_markdown_tables
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        return ImportPreview(
            source_handle=source_handle, filename=path.name, sheet=None, kind="cases",
            row_count=0, column_mapping={}, cases=(), requirements=(), conflicts=(),
            errors=("Markdown file is empty",), digest=digest, truncated=False, doc_version=doc_version,
        )
    parsed_tables = parse_markdown_tables(text)
    if not parsed_tables:
        return ImportPreview(
            source_handle=source_handle, filename=path.name, sheet=None, kind="cases",
            row_count=0, column_mapping={}, cases=(), requirements=(), conflicts=(),
            errors=("No Markdown table found",), digest=digest, truncated=False, doc_version=doc_version,
        )
    table = parsed_tables[0]
    headers = list(table["headers"])
    table_rows = list(table["rows"])
    mapping, map_errors = _infer_mapping(headers, column_mapping)
    if map_errors:
        return ImportPreview(
            source_handle=source_handle, filename=path.name, sheet=None, kind="cases",
            row_count=len(table_rows), column_mapping={}, cases=(), requirements=(), conflicts=(),
            errors=tuple(map_errors), digest=digest, truncated=False, doc_version=doc_version,
        )
    truncated = len(table_rows) > max_rows
    limited = table_rows[:max_rows]
    data_rows = [[str(item.get(h, "")) for h in headers] for item in limited]
    cases, row_errors = _group_case_rows(
        headers, data_rows, mapping,
        source_label=f"{path.name}:md",
        default_doc_version=doc_version,
    )
    if truncated:
        row_errors.append(f"Input truncated: exceeded max_rows={max_rows}")
    return ImportPreview(
        source_handle=source_handle, filename=path.name, sheet=None, kind="cases",
        row_count=len(limited), column_mapping=mapping, cases=tuple(cases), requirements=(),
        conflicts=(), errors=tuple(row_errors), digest=digest, truncated=truncated, doc_version=doc_version,
        canonical_digest=_compute_canonical_digest("cases", cases, ()),
    )


def commit_import(
    store: QCStore,
    scope: WorkScope,
    preview: ImportPreview,
    *,
    confirmed: bool,
    request_id: str,
) -> dict[str, Any]:
    """Commit a validated ImportPreview into QCStore as drafts only (idempotent)."""
    if not confirmed:
        raise ValidationError("Explicit user confirmation is required before import commit")
    if preview.truncated:
        raise ValidationError("Cannot commit a truncated import preview")
    if preview.conflicts:
        raise ValidationError(f"Unresolved import conflicts: {'; '.join(preview.conflicts)}")
    if preview.errors:
        raise ValidationError(f"Cannot commit preview with errors: {'; '.join(preview.errors)}")

    cached = store.check_idempotency(request_id)
    if cached is not None:
        return cached

    digest_key = f"import_digest:{scope.project_id}:{preview.kind}:{preview.digest}"
    canonical_key = (
        f"import_canonical:{scope.project_id}:{preview.kind}:{preview.canonical_digest}"
        if preview.canonical_digest
        else ""
    )
    existing_digest = store.check_idempotency(digest_key) or (
        store.check_idempotency(canonical_key) if canonical_key else None
    )
    if existing_digest is not None:
        result = {
            "status": "noop",
            "digest": preview.digest,
            "cases_saved": 0,
            "requirements_saved": 0,
            "approved_preserved": 0,
        }
        store.record_idempotency(request_id, "commit_import", result)
        return result

    cases_saved = 0
    reqs_saved = 0
    approved_preserved = 0
    if preview.kind == "requirements":
        for req in preview.requirements:
            store.save_requirement_version(
                project_id=scope.project_id,
                external_id=req["external_id"],
                doc_id=req["doc_id"],
                doc_version=req["doc_version"],
                source_anchor=req["source_anchor"],
                title=req["title"],
                body=req["body"],
                conflict_flag=bool(req.get("conflict_flag")),
                module=str(req.get("module") or ""),
                role=str(req.get("role") or ""),
            )
            reqs_saved += 1
    else:
        approved_case_ids = {
            str(c["case_id"])
            for c in store.list_cases(scope.project_id, include_archived=True)
            if c.get("status") == "approved"
        }
        for item in preview.cases:
            if item["case_id"] in approved_case_ids:
                approved_preserved += 1
            steps = tuple(
                StepDraft(
                    ordinal=idx + 1,
                    action=s["action"],
                    expected=s["expected"],
                    input_ref=s.get("input_ref"),
                )
                for idx, s in enumerate(item["steps"])
            )
            store.save_case_draft(
                project_id=scope.project_id,
                case_id=item["case_id"],
                title=item["title"],
                steps=steps,
                requirement_refs=item.get("requirement_refs", ()),
                preconditions=item.get("preconditions", ""),
                test_data=item.get("test_data", ""),
                priority=item.get("priority", "P1"),
                source_anchor=str(item.get("source_ref") or f"{preview.filename}:{preview.sheet or 'md'}"),
                source_digest=preview.digest,
                module=str(item.get("module") or ""),
                role=str(item.get("role") or ""),
            )
            cases_saved += 1

    result = {
        "status": "committed",
        "digest": preview.digest,
        "cases_saved": cases_saved,
        "requirements_saved": reqs_saved,
        "approved_preserved": approved_preserved,
    }
    store.record_idempotency(digest_key, "import_digest", result)
    if canonical_key:
        store.record_idempotency(canonical_key, "import_canonical", result)
    store.record_idempotency(request_id, "commit_import", result)
    return result


def export_portable_junit_xml(
    cases_with_results: Sequence[Mapping[str, Any]],
    *,
    suite_name: str = "synapse-portable",
) -> str:
    """Export execution results to a portable UTF-8 JUnit XML string."""
    import xml.etree.ElementTree as ET

    failures = sum(1 for c in cases_with_results if str(c.get("status", "")).upper() in ("FAILED", "ERROR"))
    skipped = sum(1 for c in cases_with_results if str(c.get("status", "")).upper() == "SKIPPED")
    total_time = round(sum(float(c.get("time") or 0.0) for c in cases_with_results), 3)
    suite = ET.Element(
        "testsuite",
        attrib={
            "name": str(suite_name),
            "tests": str(len(cases_with_results)),
            "failures": str(failures),
            "errors": "0",
            "skipped": str(skipped),
            "time": str(total_time),
        },
    )
    for row in cases_with_results:
        tc = ET.SubElement(
            suite,
            "testcase",
            attrib={
                "classname": str(row.get("classname") or "manual"),
                "name": str(row.get("name") or ""),
                "time": str(row.get("time") or 0.0),
            },
        )
        status = str(row.get("status") or "PASSED").upper()
        msg = str(row.get("message") or "")
        if status in ("FAILED", "ERROR"):
            el = ET.SubElement(tc, "failure", attrib={"message": msg})
            el.text = str(row.get("trace") or msg)
        elif status == "SKIPPED":
            ET.SubElement(tc, "skipped", attrib={"message": msg})
    return '<?xml version="1.0" encoding="utf-8"?>' + ET.tostring(suite, encoding="unicode")


def import_portable_execution(
    xml_text_or_path: str | Path,
    reviewed_cases: Sequence[Mapping[str, Any]],
    *,
    candidate_sha: str = "",
    evidence_digest: str = "",
) -> Any:
    """Safely parse a portable JUnit XML file or string and map onto reviewed cases."""
    from tools.contrib.jira_sync import map_execution_exchange

    raw_bytes = (
        Path(xml_text_or_path).read_bytes()
        if isinstance(xml_text_or_path, Path)
        else str(xml_text_or_path).encode("utf-8")
    )
    root = safe_parse_xml(raw_bytes)
    suites = root.findall(".//testsuite") if root.tag != "testsuite" else [root]
    cases: list[dict[str, Any]] = []
    skipped = 0
    for suite in suites:
        for tc in suite.findall("testcase"):
            fail_el = tc.find("failure") if tc.find("failure") is not None else tc.find("error")
            skip_el = tc.find("skipped") if fail_el is None else None
            if fail_el is not None:
                status = "FAILED"
            elif skip_el is not None:
                status = "SKIPPED"
                skipped += 1
            else:
                status = "PASSED"
            cases.append({
                "name": tc.attrib.get("name", ""),
                "classname": tc.attrib.get("classname", ""),
                "time": float(tc.attrib.get("time", 0.0)),
                "status": status,
            })
    return map_execution_exchange(
        reviewed_cases,
        {"cases": cases, "skipped": skipped},
        candidate_sha=candidate_sha,
        evidence_digest=evidence_digest,
        provider="portable_junit",
        capability_verified=False,
    )
