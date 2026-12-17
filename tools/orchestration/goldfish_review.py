#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/goldfish_review.py — Zero-Context Test Specification Reviewer
-------------------------------------------------------------------
Inspired by Google's Elephant-Goldfish Model (EGM).
Acts as a stateless, zero-context 'Goldfish' reviewer to stress-test test specifications,
BDD Gherkin feature files, and Acceptance Criteria BEFORE code synthesis begins.

5 Verification Vectors:
  1. Comprehension & System Boundaries (20%): Actor, Preconditions, Clear Target Scope.
  2. Dynamic Data & Idempotent Teardown (20%): Dynamic IDs (uniqueCode), No hardcoded collisions, Teardown hook.
  3. Assertion Rigor (25%): Unambiguous expected results, Anti-Fake Pass, explicit state checks.
  4. Boundary & Negative Scenarios (20%): Negative flows, invalid inputs, edge cases covered.
  5. Implementation Target (15%): Concrete Page Class mapping, API endpoints, or UI targets specified.

Usage:
  python tools/goldfish_review.py <path_to_spec.md_or_.feature>
  python tools/goldfish_review.py --json <path_to_spec>
"""
import os
import io
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:  # synapse-ignore: SWALLOWED_EXCEPTION
    pass


import os
import sys
import re
import json
import argparse
import zlib
from typing import Any, Optional

if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass


VAGUE_ASSERTION_PATTERNS = [
    re.compile(r'\b(works? fine|works? properly|works? as expected)\b', re.IGNORECASE),
    re.compile(r'\b(system works|page opens|everything is ok|no errors?)\b', re.IGNORECASE),
    re.compile(r'\b(hệ thống hoạt động bình thường|thành công mà không có lỗi|hiển thị đúng)\b', re.IGNORECASE),
    re.compile(r'\b(should succeed|should pass)\b(?!\s+(with|and assert|expecting))', re.IGNORECASE),
]

PRECISE_ASSERTION_PATTERNS = [
    re.compile(r'\b(assert|expect|verify|check)\b', re.IGNORECASE),
    re.compile(r'\b(status code|http \d{3}|returns? \d{3})\b', re.IGNORECASE),
    re.compile(r'\b(contains?|equals?|matches?|visible|hidden|disabled|enabled)\b', re.IGNORECASE),
    re.compile(r'\b(then\s+the\s+.*\s+(should|must|will))\b', re.IGNORECASE),
    re.compile(r'\b(thông báo|thành công|thất bại|mã lỗi|kết quả mong đợi)\b', re.IGNORECASE),
]

DYNAMIC_DATA_PATTERNS = [
    re.compile(r'\b(uniquecode|timestamp|random|uuid|generator|autogen|dyn_)\b', re.IGNORECASE),
    re.compile(r'\b(auto_\w+|test_\$\w+|faker)\b', re.IGNORECASE),
    re.compile(r'\b(dữ liệu động|ngẫu nhiên|mã tự sinh)\b', re.IGNORECASE),
]

HARDCODED_DATA_PATTERNS = [
    re.compile(r'["\'](user\d+|admin\d+|testuser|demo\d+|pass\d+)["\']', re.IGNORECASE),
    re.compile(r'id\s*[:=]\s*["\']\d+["\']', re.IGNORECASE),
]

TEARDOWN_PATTERNS = [
    re.compile(r'\b(teardown|cleanup|delete after|roll back|xóa dữ liệu|dọn dẹp|aftereach|afterall)\b', re.IGNORECASE),
]

BOUNDARY_NEGATIVE_PATTERNS = [
    re.compile(r'\b(negative|invalid|boundary|error|fail|reject|unauthorized|forbidden|400|401|403|404|500)\b', re.IGNORECASE),
    re.compile(r'\b(trường hợp lỗi|không hợp lệ|quá độ dài|để trống|bỏ trống|sai định dạng)\b', re.IGNORECASE),
    re.compile(r'\b(double submit|race condition|timeout|network lag)\b', re.IGNORECASE),
]

IMPLEMENTATION_TARGET_PATTERNS = [
    re.compile(r'\b([A-Z][a-zA-Z0-9]+(Page|Screen|View|Modal|Dialog|Api|Client|Service))\b'),
    re.compile(r'\b(page class|endpoint|url|route|table|input|button|form)\b', re.IGNORECASE),
    re.compile(r'(/api/v\d+/[\w/]+)', re.IGNORECASE),
]

BUSINESS_RULES_PATTERNS = [
    re.compile(r'\b(business rules?|quy tắc nghiệp vụ|acceptance criteria|tiêu chí chấp nhận|ac\s*[:\d]|br\s*[:\d]|yêu cầu nghiệp vụ|điều kiện tiên quyết)\b', re.IGNORECASE),
    re.compile(r'\b(nếu|khi|thì|bắt buộc|không được phép|chỉ cho phép|hạn mức|quy định)\b', re.IGNORECASE),
    re.compile(r'\b(rule\s*[:\d]|policy|workflow|validation rule)\b', re.IGNORECASE),
]


def evaluate_spec_content(content: str, filename: str = "", mode: str = "automation-ready") -> dict[str, Any]:
    """
    Evaluates a test specification content through the Goldfish vectors.
    Supports two modes:
      - 'automation-ready' (default): 5 vectors including Dynamic Data/Teardown & Implementation Targets.
      - 'brd': Tailored for BRD/PRD business documents; exempts teardown and DOM selectors,
               re-weighting to Comprehension (25%), Business Rules (25%), Assertion Rigor (25%),
               and Boundary/Exception Flows (25%).
    Returns a structured dictionary with scores, findings, and overall readiness.
    """
    mode = mode.lower().strip() if mode else "automation-ready"
    if mode not in ("automation-ready", "brd"):
        mode = "automation-ready"

    if not content or not content.strip():
        empty_vectors = {
            "Comprehension": 0,
            "Business Rules": 0,
            "Assertion Rigor": 0,
            "Boundary Coverage": 0,
        } if mode == "brd" else {
            "Comprehension": 0,
            "Data Independence": 0,
            "Assertion Rigor": 0,
            "Boundary Coverage": 0,
            "Implementation Target": 0
        }
        return {
            "file": filename,
            "mode": mode,
            "score": 0,
            "passed": False,
            "status": "REJECTED",
            "vector_scores": empty_vectors,
            "findings_count": 1,
            "findings": [{
                "vector": "Comprehension",
                "severity": "CRITICAL",
                "message": "Specification content is completely empty or whitespace only."
            }]
        }

    findings = []
    vector_scores = {}

    [line.strip() for line in content.splitlines() if line.strip()]
    content.lower()

    # -------------------------------------------------------------
    # Vector 1: Comprehension & System Boundaries (Weight: 20 or 25 in BRD)
    # -------------------------------------------------------------
    v1_score = 0
    has_title = bool(re.search(r'^(#|feature:|title:|user story:)', content, re.MULTILINE | re.IGNORECASE))
    has_preconditions = bool(re.search(r'\b(precondition|given|context|tiền điều kiện|bối cảnh|trước khi)\b', content, re.IGNORECASE))
    has_actor = bool(re.search(r'\b(as a|actor|user|admin|role|người dùng|vai trò)\b', content, re.IGNORECASE))

    if has_title:
        v1_score += 8
    else:
        findings.append({
            "vector": "Comprehension",
            "severity": "MEDIUM",
            "message": "Missing explicit Title or Feature declaration (# Title / Feature: ...)."
        })

    if has_preconditions:
        v1_score += (9 if mode == "brd" else 7)
    else:
        findings.append({
            "vector": "Comprehension",
            "severity": "HIGH",
            "message": "Missing Preconditions / Given setup context. Zero-context agents cannot deduce start state."
        })

    if has_actor:
        v1_score += (8 if mode == "brd" else 5)
    else:
        findings.append({
            "vector": "Comprehension",
            "severity": "HIGH" if mode == "brd" else "LOW",
            "message": "Missing explicit Actor/Role definition ('As a ...' / 'Actor: ...')."
        })
    vector_scores["Comprehension"] = v1_score

    # -------------------------------------------------------------
    # Vector 2: Dynamic Data & Teardown (Automation) OR Business Rules (BRD)
    # -------------------------------------------------------------
    if mode == "brd":
        v2_brd_score = 0
        has_business_rules = any(p.search(content) for p in BUSINESS_RULES_PATTERNS)
        rule_matches = sum(len(p.findall(content)) for p in BUSINESS_RULES_PATTERNS)
        if rule_matches >= 3 or (has_business_rules and len(content.splitlines()) >= 5):
            v2_brd_score = 25
        elif has_business_rules:
            v2_brd_score = 15
            findings.append({
                "vector": "Business Rules",
                "severity": "LOW",
                "message": "Sparse business rules or acceptance criteria detected. Add more explicit policy/logic rules."
            })
        else:
            v2_brd_score = 5
            findings.append({
                "vector": "Business Rules",
                "severity": "HIGH",
                "message": "Missing explicit Business Rules or Acceptance Criteria in BRD/PRD specification."
            })
        vector_scores["Business Rules"] = v2_brd_score
    else:
        v2_score = 0
        has_dynamic_data = any(p.search(content) for p in DYNAMIC_DATA_PATTERNS)
        has_hardcoded_data = any(p.search(content) for p in HARDCODED_DATA_PATTERNS)
        has_teardown = any(p.search(content) for p in TEARDOWN_PATTERNS)

        is_creation_test = bool(re.search(r'\b(create|add|insert|register|post|tạo mới|thêm mới|đăng ký)\b', content, re.IGNORECASE))

        if has_dynamic_data:
            v2_score += 10
        elif not is_creation_test:
            v2_score += 7  # Read-only or navigation spec
        else:
            findings.append({
                "vector": "Data Independence",
                "severity": "HIGH",
                "message": "Creation spec lacks dynamic test data generation (uniqueCode, timestamp). High risk of DB collisions."
            })

        if has_teardown:
            v2_score += 10
        elif not is_creation_test:
            v2_score += 10
        else:
            findings.append({
                "vector": "Data Independence",
                "severity": "HIGH",
                "message": "Creation spec lacks explicit automated Teardown / Cleanup step. Violates DB hygiene discipline."
            })

        if has_hardcoded_data:
            v2_score = max(0, v2_score - 5)
            findings.append({
                "vector": "Data Independence",
                "severity": "MEDIUM",
                "message": "Detected static/hardcoded credentials or entity IDs. Must parameterize via environment or dynamic generator."
            })
        vector_scores["Data Independence"] = v2_score

    # -------------------------------------------------------------
    # Vector 3: Assertion Rigor & Truth Anchor (Weight: 25)
    # -------------------------------------------------------------
    v3_score = 0
    precise_matches = sum(len(p.findall(content)) for p in PRECISE_ASSERTION_PATTERNS)
    vague_matches = sum(len(p.findall(content)) for p in VAGUE_ASSERTION_PATTERNS)

    if precise_matches >= 3:
        v3_score += 25
    elif precise_matches >= 1:
        v3_score += 15
        findings.append({
            "vector": "Assertion Rigor",
            "severity": "MEDIUM",
            "message": f"Low assertion density (found {precise_matches} precise check(s)). Spec needs more concrete expected values."
        })
    else:
        findings.append({
            "vector": "Assertion Rigor",
            "severity": "CRITICAL",
            "message": "Zero concrete assertions or expected outcomes detected in spec. Violates Truth Anchor."
        })

    if vague_matches > 0:
        v3_score = max(0, v3_score - (vague_matches * 5))
        findings.append({
            "vector": "Assertion Rigor",
            "severity": "HIGH",
            "message": f"Found {vague_matches} vague assertion phrase(s) ('works fine', 'hoạt động bình thường'). Replace with concrete verification criteria."
        })
    vector_scores["Assertion Rigor"] = v3_score

    # -------------------------------------------------------------
    # Vector 4: Boundary & Negative Scenarios (Weight: 20 or 25 in BRD)
    # -------------------------------------------------------------
    v4_score = 0
    has_boundary = any(p.search(content) for p in BOUNDARY_NEGATIVE_PATTERNS)

    if has_boundary:
        v4_score = 25 if mode == "brd" else 20
    else:
        findings.append({
            "vector": "Boundary Coverage",
            "severity": "MEDIUM",
            "message": "No negative, boundary, or invalid input scenarios specified. Spec only tests the happy path."
        })
        v4_score = 5
    vector_scores["Boundary Coverage"] = v4_score

    # -------------------------------------------------------------
    # Vector 5: Implementation Target & Technical Mapping (Weight: 15)
    # Exempt in BRD mode
    # -------------------------------------------------------------
    if mode != "brd":
        v5_score = 0
        has_target = any(p.search(content) for p in IMPLEMENTATION_TARGET_PATTERNS)

        if has_target:
            v5_score = 15
        else:
            findings.append({
                "vector": "Implementation Target",
                "severity": "LOW",
                "message": "No target PageClass, API endpoint, or concrete UI selector category referenced. Engineers must guess technical anchors."
            })
            v5_score = 5
        vector_scores["Implementation Target"] = v5_score

    # Total score calculation
    total_score = sum(vector_scores.values())
    total_score = max(0, min(100, total_score))

    passed = total_score >= 80 and not any(f["severity"] == "CRITICAL" for f in findings)

    return {
        "file": filename,
        "mode": mode,
        "score": total_score,
        "passed": passed,
        "status": "APPROVED" if passed else "REJECTED",
        "vector_scores": vector_scores,
        "findings_count": len(findings),
        "findings": findings
    }


def _extract_xlsx_lines(wb: Any, max_bytes: int) -> tuple[str, list[tuple[str, str]]]:
    """Extracts bounded text lines and sheet/row source tags from an open openpyxl workbook."""
    lines: list[str] = []
    sources: list[tuple[str, str]] = []
    total_chars = 0
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        for row_idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
            cells = [str(c).strip() for c in row if c is not None and str(c).strip()]
            if not cells:
                continue
            line_txt = " | ".join(cells)
            if total_chars + len(line_txt) + 1 > max_bytes:
                remaining = max(0, max_bytes - total_chars)
                if remaining > 0:
                    clipped = line_txt[:remaining]
                    lines.append(clipped)
                    sources.append((f"{sheet_name}!R{row_idx}", clipped))
                return "\n".join(lines), sources
            lines.append(line_txt)
            sources.append((f"{sheet_name}!R{row_idx}", line_txt))
            total_chars += len(line_txt) + 1
    return "\n".join(lines), sources


def _read_xlsx_spec_document(
    filepath: str,
    max_bytes: int,
) -> tuple[Optional[str], Optional[str], list[tuple[str, str]]]:
    """Reads an .xlsx workbook specification within max_bytes."""
    try:
        import openpyxl
    except ImportError:
        return None, "Optional Excel reader 'openpyxl' is required to parse .xlsx specifications.", []
    wb = None
    try:
        wb = openpyxl.load_workbook(filepath, read_only=True, data_only=True)
        text, sources = _extract_xlsx_lines(wb, max_bytes)
        return text, None, sources
    except Exception as exc:
        return None, f"Could not read .xlsx workbook: {exc}", []
    finally:
        if wb is not None:
            try:
                wb.close()
            except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                pass


def _decode_pdf_escape(raw: bytes, idx: int) -> tuple[Optional[int], int]:
    """Decodes one backslash escape starting at raw[idx] == 92; returns (byte_or_None, next_idx)."""
    n = len(raw)
    nxt = raw[idx + 1]
    esc_map = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12}
    if nxt in esc_map:
        return esc_map[nxt], idx + 2
    if nxt in (10, 13):
        step = 3 if (nxt == 13 and idx + 2 < n and raw[idx + 2] == 10) else 2
        return None, idx + step
    if 48 <= nxt <= 55:
        oct_digits = bytes([nxt])
        j = idx + 2
        while j < n and len(oct_digits) < 3 and 48 <= raw[j] <= 55:
            oct_digits += bytes([raw[j]])
            j += 1
        return int(oct_digits, 8) & 0xFF, j
    return nxt, idx + 2


def _unescape_pdf_literal(raw: bytes) -> str:
    """Decodes a PDF literal string inside (...) handling backslash escapes and octal sequences."""
    out = bytearray()
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == 92 and i + 1 < n:
            val, i = _decode_pdf_escape(raw, i)
            if val is not None:
                out.append(val)
        else:
            out.append(ch)
            i += 1
    try:
        return out.decode("utf-8")
    except UnicodeDecodeError:
        return out.decode("latin-1", errors="replace")


def _decode_pdf_hex_string(hex_bytes: bytes) -> str:
    """Decodes a PDF hex string <...> supporting UTF-16BE BOM and Latin-1/UTF-8 fallback."""
    cleaned = re.sub(rb"\s+", b"", hex_bytes)
    if len(cleaned) % 2 == 1:
        cleaned += b"0"
    try:
        raw = bytes.fromhex(cleaned.decode("ascii"))
    except ValueError:
        return ""
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", errors="replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1", errors="replace")


def _scan_pdf_literal_end(block: bytes, open_idx: int) -> int:
    """Scans from '(' at open_idx to the index immediately after its matching ')'."""
    depth = 1
    i = open_idx + 1
    n = len(block)
    while i < n and depth > 0:
        if block[i] == 92 and i + 1 < n:
            i += 2
            continue
        depth += 1 if block[i] == 40 else (-1 if block[i] == 41 else 0)
        i += 1
    return i


def _extract_pdf_bt_block_lines(block: bytes) -> list[str]:
    """Extracts text lines from a single PDF BT...ET block."""
    lines: list[str] = []
    tokens: list[str] = []
    i = 0
    n = len(block)
    while i < n:
        ch = block[i]
        if ch == 40:
            end = _scan_pdf_literal_end(block, i)
            lit = _unescape_pdf_literal(block[i + 1 : end - 1]).strip()
            if lit:
                tokens.append(lit)
            i = end
        elif ch == 60 and i + 1 < n and block[i + 1] != 60:
            end = block.find(b">", i + 1)
            if end == -1:
                break
            hex_txt = _decode_pdf_hex_string(block[i + 1 : end]).strip()
            if hex_txt:
                tokens.append(hex_txt)
            i = end + 1
        elif block[i : i + 2] in (b"T*", b"Td", b"TD") and tokens:
            lines.append(" ".join(tokens))
            tokens = []
            i += 2
        else:
            i += 1
    if tokens:
        lines.append(" ".join(tokens))
    return lines


def _extract_pdf_text_from_stream(stream_bytes: bytes) -> list[str]:
    """Extracts text lines from decoded PDF content stream BT...ET operators."""
    lines: list[str] = []
    for bt_match in re.finditer(rb"BT\b(.*?)\bET\b", stream_bytes, flags=re.DOTALL):
        lines.extend(_extract_pdf_bt_block_lines(bt_match.group(1)))
    return [ln.strip() for ln in lines if ln.strip()]


def _read_pdf_spec_document(
    filepath: str,
    max_bytes: int,
) -> tuple[Optional[str], Optional[str], list[tuple[str, str]]]:
    """Reads a .pdf specification within max_bytes using optional pypdf/PyPDF2 or bounded stdlib stream parser."""
    max_raw_pdf = max(8 * 1024 * 1024, max_bytes * 16)
    try:
        with open(filepath, "rb") as fh:
            raw = fh.read(max_raw_pdf)
    except OSError as exc:
        return None, f"Could not read .pdf document: {exc}", []

    if not raw.startswith(b"%PDF-"):
        return None, f"Invalid or corrupted .pdf document (missing %PDF- header): {filepath}", []

    page_lines: list[tuple[int, list[str]]] = []
    # Tier 1: Optional pypdf / PyPDF2 for complex font/CID-encoded enterprise PDFs
    pdf_reader_cls: Any = None
    try:
        import pypdf
        pdf_reader_cls = getattr(pypdf, "PdfReader", None)
    except ImportError:
        try:
            import PyPDF2
            pdf_reader_cls = getattr(PyPDF2, "PdfReader", None)
        except ImportError:
            pdf_reader_cls = None

    if pdf_reader_cls is not None:
        try:
            reader = pdf_reader_cls(io.BytesIO(raw))
            for p_idx, page in enumerate(reader.pages, start=1):
                txt = (page.extract_text() or "").strip()
                if txt:
                    page_lines.append((p_idx, [ln.strip() for ln in txt.splitlines() if ln.strip()]))
        except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
            page_lines = []

    # Tier 2: Pure-stdlib bounded FlateDecode/plain PDF content stream extractor
    if not page_lines:
        page_idx = 0
        max_inflated = max_bytes * 2
        for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, flags=re.DOTALL):
            chunk = m.group(1)
            header_slice = raw[max(0, m.start() - 256) : m.start()]
            if b"/FlateDecode" in header_slice:
                try:
                    decomp = zlib.decompressobj()
                    decoded = decomp.decompress(chunk, max_inflated)
                except zlib.error:
                    continue
            else:
                decoded = chunk[:max_inflated]
            extracted = _extract_pdf_text_from_stream(decoded)
            if extracted:
                page_idx += 1
                page_lines.append((page_idx, extracted))

    if not page_lines:
        return (
            None,
            "PDF contains no extractable text layer (scanned image PDF requires OCR before /manual auditing).",
            [],
        )

    lines: list[str] = []
    sources: list[tuple[str, str]] = []
    total_chars = 0
    for p_idx, p_lines in page_lines:
        for ln_idx, ln in enumerate(p_lines, start=1):
            if total_chars + len(ln) + 1 > max_bytes:
                remaining = max(0, max_bytes - total_chars)
                if remaining > 0:
                    clipped = ln[:remaining]
                    lines.append(clipped)
                    sources.append((f"page:{p_idx}:l:{ln_idx}", clipped))
                return "\n".join(lines), None, sources
            lines.append(ln)
            sources.append((f"page:{p_idx}:l:{ln_idx}", ln))
            total_chars += len(ln) + 1
    return "\n".join(lines), None, sources


def read_bounded_spec_document(
    filepath: str,
    max_bytes: int = 512 * 1024,
) -> tuple[Optional[str], Optional[str], list[tuple[str, str]]]:
    """Reads .md, .feature, .docx, .xlsx, or .pdf specification text within max_bytes with source tags."""
    if not filepath or not os.path.isfile(filepath):
        return None, f"File not found: {filepath}", []

    low = filepath.lower()
    if low.endswith(".pdf"):
        return _read_pdf_spec_document(filepath, max_bytes)
    if low.endswith(".xlsx"):
        return _read_xlsx_spec_document(filepath, max_bytes)

    if low.endswith(".docx") and os.path.getsize(filepath) > 0:
        try:
            from tools.manual.requirement_trace import read_docx_text_blocks

            blocks = read_docx_text_blocks(filepath)
            lines = []
            sources = []
            total_chars = 0
            for loc, txt in blocks:
                if total_chars + len(txt) + 1 > max_bytes:
                    break
                lines.append(txt)
                sources.append((str(loc), txt))
                total_chars += len(txt) + 1
            return "\n".join(lines), None, sources
        except Exception as exc:
            return None, f"Could not read .docx document: {exc}", []

    try:
        with open(filepath, "rb") as f:
            raw = f.read(max_bytes)
        try:
            content = raw.decode("utf-8")
        except UnicodeDecodeError:
            content = raw.decode("latin-1")
    except OSError as exc:
        return None, f"Could not read file: {exc}", []

    sources = [(f"line:{idx}", ln) for idx, ln in enumerate(content.splitlines(), start=1) if ln.strip()]
    return content, None, sources


def review_file(filepath: str, mode: str = "automation-ready") -> dict[str, Any]:
    content, err, _ = read_bounded_spec_document(filepath)
    if content is None:
        status = "ERROR"
        vec = "File System" if (err and err.startswith("File not found")) else "Encoding"
        return {
            "file": filepath,
            "mode": mode,
            "score": 0,
            "passed": False,
            "status": status,
            "vector_scores": {},
            "findings_count": 1,
            "findings": [{"vector": vec, "severity": "CRITICAL", "message": err or f"Unreadable file: {filepath}"}],
        }

    return evaluate_spec_content(content, filename=filepath, mode=mode)


def print_cli_report(result: dict[str, Any]) -> None:
    print("=" * 70)
    print("  GOLDFISH SPECIFICATION AUDITOR — ZERO-CONTEXT VERIFICATION")
    print("  Inspired by Google Elephant-Goldfish Model (EGM)")
    print("=" * 70)
    mode = result.get("mode", "automation-ready")
    print(f"Target Specification : {result['file'] or 'Direct Input'}")
    print(f"Audit Mode           : {mode.upper()}")
    print(f"Readiness Score      : {result['score']}/100")
    status_icon = "✅" if result['passed'] else "❌"
    print(f"Audit Verdict        : {status_icon} [{result['status']}] (Threshold: >= 80%)")
    print("-" * 70)
    print("Vector Breakdown:")
    for vec, score in result.get("vector_scores", {}).items():
        if mode == "brd":
            max_v = 25
        else:
            max_v = 25 if vec == "Assertion Rigor" else (15 if vec == "Implementation Target" else 20)
        filled = int(score / max_v * 10) if max_v > 0 else 0
        filled = max(0, min(10, filled))
        bar = "#" * filled + "-" * (10 - filled)
        print(f"  • {vec:<24}: {score:>2}/{max_v:>2} [{bar}]")

    print("-" * 70)
    if result["findings"]:
        print(f"Discovered Unstated Assumptions & Gaps ({len(result['findings'])}):")
        for i, item in enumerate(result["findings"], 1):
            sev = item["severity"]
            sev_badge = f"[{sev}]"
            print(f"  {i}. {sev_badge:<10} ({item['vector']}) {item['message']}")
    else:
        print("✅ Zero unstated assumptions detected. Specification is 100% implementation-ready.")
    print("=" * 70)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Goldfish Spec Reviewer — Zero-context stress-test for specifications and user stories."
    )
    parser.add_argument("spec_file", nargs="?", default="", help="Path to specification Markdown or Gherkin .feature file (use '-' for stdin)")
    parser.add_argument("--mode", choices=["automation-ready", "brd"], default="automation-ready", help="Review mode: 'automation-ready' (default) or 'brd' (exempts teardown and DOM selectors)")
    parser.add_argument("--stdin", action="store_true", help="Read specification from standard input (stdin)")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON format")
    parser.add_argument("--min-score", type=int, default=80, help="Minimum readiness score threshold (default: 80)")

    args = parser.parse_args()

    if args.spec_file == "-" or getattr(args, "stdin", False):
        content = sys.stdin.read()
        result = evaluate_spec_content(content, filename="<stdin>", mode=args.mode)
    elif not args.spec_file:
        parser.print_help()
        sys.exit(1)
    else:
        result = review_file(args.spec_file, mode=args.mode)

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print_cli_report(result)

    sys.exit(0 if result["passed"] else 1)


if __name__ == "__main__":
    main()
