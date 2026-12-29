#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Synapse Hub Interactive Failure Autopsy HTML Report Generator
-------------------------------------------------------------
Generates a standalone, 100% offline interactive HTML report from failed test cases.
Provides human-readable Root Cause Analysis (RCA) in Vietnamese and English,
code frame inspection around failing lines, and copy-paste remediation guidance.
"""

import os
import html as html_lib
from datetime import datetime
from typing import TYPE_CHECKING, List, Dict, Any, Optional

if TYPE_CHECKING or __package__:
    from . import view_locale
else:
    import view_locale

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))


def classify_failure(reason: str) -> Dict[str, str]:
    """Classifies root cause and provides bilingual natural language RCA."""
    r_lower = reason.lower()

    if any(k in r_lower for k in ("assertionerror", "tobevisible", "tohavetext", "assertequals", "assert ", "expect(")):
        return {
            "category": "ASSERTION_MISMATCH",
            "badge_color": "#ef4444",
            "rca_vi": "Kỳ vọng kiểm thử không khớp với trạng thái thực tế của ứng dụng.",
            "rca_en": "Assertion failed: actual application state deviates from expected test outcome.",
            "action_en": "Check the test data and expected UI state.",
            "action_vi": "Kiểm tra lại dữ liệu đầu vào hoặc xác thực lại UI có hiển thị đúng theo yêu cầu không."
        }
    elif any(k in r_lower for k in ("timeouterror", "timed out", "waitfor", "waiting for locator", "timeout")):
        return {
            "category": "LOCATOR_TIMEOUT",
            "badge_color": "#f59e0b",
            "rca_vi": "Hết thời gian chờ phần tử xuất hiện trong DOM hoặc đạt trạng thái sẵn sàng tương tác.",
            "rca_en": "Locator timed out: element did not reach ready/visible state within timeout threshold.",
            "action_en": "Wait for the target state and verify the locator.",
            "action_vi": "Thay thế waitFor cứng bằng smart wait động hoặc kiểm tra xem selector có bị thay đổi sau bản cập nhật không."
        }
    elif any(k in r_lower for k in ("intercepted", "another element", "obscures", "not clickable")):
        return {
            "category": "CLICK_INTERCEPTED",
            "badge_color": "#ec4899",
            "rca_vi": "Thao tác click bị chặn bởi phần tử khác (như modal quảng cáo, backdrop hoặc toast notification).",
            "rca_en": "Click intercepted: another DOM overlay or animation obscured the target element.",
            "action_en": "Dismiss any overlay and wait for animation to finish.",
            "action_vi": "Đảm bảo đã đóng các modal hoặc chờ animation kết thúc trước khi tương tác."
        }
    elif any(k in r_lower for k in ("404", "500", "502", "503", "net::err", "connection refused", "econnrefused")):
        return {
            "category": "NETWORK_BACKEND_FAULT",
            "badge_color": "#8b5cf6",
            "rca_vi": "Máy chủ backend hoặc endpoint API phản hồi mã lỗi HTTP hoặc từ chối kết nối mạng.",
            "rca_en": "Network/Backend fault: target server returned an error status or connection was refused.",
            "action_en": "Verify that the service or mock server is available.",
            "action_vi": "Kiểm tra xem backend service / mock server đã khởi động và hoạt động bình thường chưa."
        }
    else:
        return {
            "category": "UNHANDLED_EXCEPTION",
            "badge_color": "#64748b",
            "rca_vi": "Gặp ngoại lệ không mong muốn trong quá trình thực thi kịch bản kiểm thử.",
            "rca_en": "Unhandled exception encountered during test script execution flow.",
            "action_en": "Inspect the stack trace to locate the failing function.",
            "action_vi": "Kiểm tra stack trace chi tiết bên dưới để xác định hàm bị lỗi."
        }


def read_code_frame(file_path: str, line_no_str: str, window: int = 3) -> Optional[List[Dict[str, Any]]]:
    """Reads lines from source file around failing line number."""
    if not file_path or file_path == "UnknownFile":
        return None

    abs_path = os.path.abspath(file_path) if os.path.isabs(file_path) else os.path.abspath(os.path.join(REPO_ROOT, file_path))
    if not os.path.isfile(abs_path):
        return None

    try:
        line_num = int(line_no_str)
    except (ValueError, TypeError):
        return None

    try:
        with open(abs_path, "r", encoding="utf-8", errors="replace") as f:
            all_lines = f.readlines()
    except Exception:
        return None

    start = max(0, line_num - window - 1)
    end = min(len(all_lines), line_num + window)

    frame = []
    for idx in range(start, end):
        frame.append({
            "line": idx + 1,
            "text": all_lines[idx].rstrip("\r\n"),
            "is_target": (idx + 1 == line_num)
        })
    return frame


_REPORT_STYLE = f"""
/* hub:start */
/* Synapse Hub by Thế Vị (@TeeVee98) | MIT */
:root {{
  --hub-sans: -apple-system,BlinkMacSystemFont,"Segoe UI",system-ui,sans-serif;
  --hub-mono: ui-monospace,SFMono-Regular,Consolas,monospace;
  --hub-radius: 12px; --hub-control: 8px; --hub-gap: 12px; --hub-speed: 140ms;
  --hub-bg: #080D17; --hub-panel: #101D30; --hub-rail: #0A1220; --hub-card: #142336;
  --hub-text: #F8FBFF; --hub-muted: #A1B1C9; --hub-line: #2F435A; --hub-border: #678DB2;
  --hub-brand: #51F0CE; --hub-on-brand: #04201C; --hub-code: #9EDFFF;
  --hub-pass: #64E59A; --hub-fail: #FF91A0; --hub-warn: #FFD16B;
  --hub-active: #84C4FF; --hub-ai: #CBB5FF; --hub-sim: #A1B1C9;
  --hub-fail-bg: #351A29; --hub-warn-bg: #2E2415; --hub-pass-bg: #10352C;
}}
svg[data-hub-icon] {{
  width: 1.125em; height: 1.125em; display: inline-block; flex: none;
  vertical-align: -.18em; fill: none; stroke: currentColor; stroke-width: 1.75;
  stroke-linecap: round; stroke-linejoin: round; pointer-events: none;
}}
/* hub:end */
        :focus-visible {{ outline: 2px solid var(--hub-brand); outline-offset: 3px; }}
        button, input, select {{ font-family: inherit; }}
        body {{ font-variant-numeric: tabular-nums; }}
        pre, code {{ font-family: var(--hub-mono); }}
        @media (prefers-reduced-motion: reduce) {{
            *, *::before, *::after {{ animation: none !important; transition: none !important; scroll-behavior: auto !important; }}
        }}
        .autopsy-card {{ border-radius: var(--hub-radius); min-width: 0; }}
        .autopsy-header, header {{ flex-wrap: wrap; gap: var(--hub-gap); }}
        .autopsy-card, .tc-title, .raw-cause {{ overflow-wrap: anywhere; }}
        @media(max-width:640px) {{
            body {{ padding: 14px; }}
            .autopsy-card {{ padding: 14px; }}
            svg {{ max-width: 100%; }}
        }}


        :root {{
            --bg: var(--hub-bg);
            --card-bg: var(--hub-panel);
            --border: var(--hub-line);
            --text-main: var(--hub-text);
            --text-sub: var(--hub-muted);
            --danger: var(--hub-fail);
            --warning: var(--hub-warn);
            --primary: var(--hub-brand);
        }}
        * {{ box-sizing: border-box; margin: 0; padding: 0; }}
        body {{
            background: var(--bg);
            color: var(--text-main);
            font-family: var(--hub-sans);
            padding: 2rem 1.5rem;
            line-height: 1.5;
        }}
        .container {{ max-width: 1000px; margin: 0 auto; }}
        header {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            border-bottom: 1px solid var(--border);
            padding-bottom: 1.5rem;
            margin-bottom: 2rem;
            flex-wrap: wrap;
            gap: 1rem;
        }}
        .brand-title {{ font-size: 1.5rem; font-weight: 800; display: flex; align-items: center; gap: 0.5rem; }}
        .badge-fail {{
            background: rgba(255, 145, 160, 0.16); color: var(--hub-fail); font-size: 0.85rem; font-weight: 700;
            padding: 0.25rem 0.75rem; border-radius: 9999px; border: 1px solid rgba(255, 145, 160, 0.45);
        }}
        .autopsy-card {{
            background: var(--card-bg);
            border: 1px solid var(--border);
            border-radius: var(--hub-radius);
            padding: 1.5rem;
            margin-bottom: 1.5rem;
            box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.3);
        }}
        .autopsy-header {{
            display: flex;
            align-items: center;
            gap: 0.75rem;
            margin-bottom: 1rem;
            flex-wrap: wrap;
        }}
        .tc-title {{ font-size: 1.15rem; font-weight: 700; color: var(--hub-text); }}
        .badge {{ font-size: 0.75rem; font-weight: 700; padding: 0.2rem 0.5rem; border-radius: 4px; }}
        .tc-time {{ color: var(--text-sub); font-size: 0.85rem; margin-left: auto; }}
        .rca-box {{
            background: var(--hub-card);
            border-left: 4px solid var(--primary);
            border-radius: 6px;
            padding: 1rem;
            margin-bottom: 1rem;
        }}
        .raw-cause {{
            background: var(--hub-rail);
            padding: 0.75rem 1rem;
            border-radius: 6px;
            font-size: 0.85rem;
            margin-bottom: 1rem;
            color: var(--hub-text);
        }}
        .raw-cause code {{ color: var(--hub-fail); font-family: monospace; }}
        .code-frame-box {{
            background: var(--hub-bg);
            border: 1px solid var(--border);
            border-radius: var(--hub-control);
            margin-bottom: 1rem;
            overflow-x: auto;
        }}
        .code-frame-header {{
            background: var(--hub-panel);
            padding: 0.4rem 0.8rem;
            font-size: 0.8rem;
            color: var(--text-sub);
            border-bottom: 1px solid var(--border);
        }}
        .code-table {{ width: 100%; border-collapse: collapse; font-size: 0.85rem; padding: 0.5rem; }}
        .code-table td {{ padding: 0.2rem 0.5rem; }}
        .location-bar {{ font-size: 0.85rem; color: var(--text-sub); }}
        footer {{
            margin-top: 3rem;
            border-top: 1px solid var(--border);
            padding-top: 1.5rem;
            text-align: center;
            font-size: 0.85rem;
            color: var(--text-sub);
        }}
        @media(max-width:640px) {{
            body {{ padding: 16px; }}
            .brand-title {{ flex-wrap: wrap; font-size: 1.15rem; }}
            .stats-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }}
            .stat-card {{ padding: 12px; overflow-wrap: anywhere; }}
            .stat-val {{ font-size: 1.45rem; }}
        }}
    {view_locale.STYLE}
    """


def generate_failure_autopsy_html(failures: List[Dict[str, Any]], xml_path: str = "", output_path: Optional[str] = None) -> str:
    """Generates the interactive single-file HTML Failure Autopsy report."""
    timestamp = datetime.now().isoformat()
    total_failures = len(failures)
    target_xml = xml_path or "JUnit Report"

    autopsy_cards = []
    for idx, f in enumerate(failures, 1):
        tc_name = html_lib.escape(f.get("tc", f"TestCase_{idx}"))
        tc_time = html_lib.escape(f.get("time", "0.0s"))
        reason = html_lib.escape(f.get("reason", "Unknown failure"))
        failed_locs = f.get("failed_at", [])
        loc_str = html_lib.escape(", ".join(failed_locs) if failed_locs else "Unknown")
        f_file = f.get("file", "")
        f_line = f.get("line", "")

        classification = classify_failure(f.get("reason", ""))
        badge_color = classification["badge_color"]
        category = classification["category"]

        code_frame = read_code_frame(f_file, f_line)
        code_frame_html = ""
        if code_frame:
            rows = []
            for row in code_frame:
                line_bg = "background: #FF91A022; border-left: 3px solid #FF91A0;" if row["is_target"] else ""
                num_color = "#FF91A0" if row["is_target"] else "#A1B1C9"
                escaped_text = html_lib.escape(row["text"])
                rows.append(f"""
                <tr style="{line_bg}">
                    <td style="color:{num_color}; width:40px; text-align:right; padding-right:12px; user-select:none; font-family:monospace;">{row['line']}</td>
                    <td style="font-family:monospace; white-space:pre;">{escaped_text}</td>
                </tr>
                """)
            code_frame_html = f"""
            <div class="code-frame-box">
                <div class="code-frame-header"><svg data-hub-icon="file" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M5 3h9l5 5v13H5zM14 3v6h5M9 13h6M9 17h4"/></svg> {html_lib.escape(f_file)}:{f_line}</div>
                <table class="code-table">
                    {''.join(rows)}
                </table>
            </div>
            """

        autopsy_cards.append(f"""
        <div class="autopsy-card">
            <div class="autopsy-header">
                <span class="tc-title">#{idx} {tc_name}</span>
                <span class="badge" style="background:{badge_color}22; color:{badge_color}; border:1px solid {badge_color}44;">{category}</span>
                <span class="tc-time">{tc_time}</span>
            </div>

            <div class="rca-box">
                <div style="font-weight: 700; margin-bottom: 0.25rem; color: var(--hub-text);"><svg data-hub-icon="idea" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M9 18c0-4-4-4-4-9a7 7 0 1 1 14 0c0 5-4 5-4 9zM10 21h4"/></svg> <span data-vi="Nguyên nhân">Root cause</span></div>
                <div data-only="vi" lang="vi" style="color:var(--hub-text);margin-bottom:8px">{classification['rca_vi']}</div>
                <div data-only="en" lang="en" style="color:var(--hub-text);margin-bottom:8px">{classification['rca_en']}</div>
                <div style="font-size: 0.85rem; color: var(--hub-code); background: var(--hub-rail); padding: 0.5rem 0.75rem; border-radius: 6px;">
                    <svg data-hub-icon="settings" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 6h5m4 0h9M3 12h11m4 0h3M3 18h3m4 0h11M8 4v4h4V4zM14 10v4h4v-4zM6 16v4h4v-4z"/></svg> <span data-only="vi" lang="vi"><b>Cách xử lý:</b> {classification['action_vi']}</span>
                    <span data-only="en" lang="en"><b>Suggested fix:</b> {classification['action_en']}</span>
                </div>
            </div>

            <details class="report-extra">
            <summary data-vi="Xem lỗi gốc và mã nguồn">Error and source details</summary>
            <div class="raw-cause">
                <b><span data-vi="Nguyên văn lỗi:">Original error:</span></b> <code>{reason}</code>
            </div>

            {code_frame_html}
            </details>

            <div class="location-bar">
                <svg data-hub-icon="pin" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M19 10q0 5-7 12-7-7-7-12a7 7 0 1 1 14 0M15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0"/></svg> <b><span data-vi="Vị trí lỗi:">Location:</span></b> {loc_str}
            </div>
        </div>
        """)

    cards_html = "\n".join(autopsy_cards)

    html_content = f"""<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Synapse Hub — Interactive Failure Autopsy Report</title>
    <style>{_REPORT_STYLE}</style>
</head>
<body>
    <div class="container">
        <header>
            <div class="brand-title">
                <!-- hub:logo --><img width="34" height="34" alt="" src="data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCA3NiA3NiIgd2lkdGg9Ijc2IiBoZWlnaHQ9Ijc2IiByb2xlPSJpbWciIGFyaWEtbGFiZWw9IlN5bmFwc2UgSHViIExvZ28iPgogIDxkZWZzPgogICAgPGxpbmVhckdyYWRpZW50IGlkPSJzeW5hcHNlR3JhZCIgeDE9IjAlIiB5MT0iMCUiIHgyPSIxMDAlIiB5Mj0iMTAwJSI+CiAgICAgIDxzdG9wIG9mZnNldD0iMCUiIHN0b3AtY29sb3I9IiM1MUYwQ0UiLz4KICAgICAgPHN0b3Agb2Zmc2V0PSI1MiUiIHN0b3AtY29sb3I9IiM1RDlFRkYiLz4KICAgICAgPHN0b3Agb2Zmc2V0PSIxMDAlIiBzdG9wLWNvbG9yPSIjQTg4QkZGIi8+CiAgICA8L2xpbmVhckdyYWRpZW50PgogICAgPHJhZGlhbEdyYWRpZW50IGlkPSJjb3JlU3BhcmsiIGN4PSI1MCUiIGN5PSI1MCUiIHI9IjUwJSI+CiAgICAgIDxzdG9wIG9mZnNldD0iMCUiIHN0b3AtY29sb3I9IiNGRkZGRkYiIHN0b3Atb3BhY2l0eT0iMSIvPgogICAgICA8c3RvcCBvZmZzZXQ9IjQ1JSIgc3RvcC1jb2xvcj0iIzUxRjBDRSIgc3RvcC1vcGFjaXR5PSIwLjkiLz4KICAgICAgPHN0b3Agb2Zmc2V0PSIxMDAlIiBzdG9wLWNvbG9yPSIjNUQ5RUZGIiBzdG9wLW9wYWNpdHk9IjAiLz4KICAgIDwvcmFkaWFsR3JhZGllbnQ+CiAgPC9kZWZzPgogIDxyZWN0IHg9IjEiIHk9IjEiIHdpZHRoPSI3NCIgaGVpZ2h0PSI3NCIgcng9IjE4IiBmaWxsPSIjMDgwRDE3IiBzdHJva2U9InVybCgjc3luYXBzZUdyYWQpIiBzdHJva2Utd2lkdGg9IjIiLz4KICA8Y2lyY2xlIGN4PSIzOCIgY3k9IjM4IiByPSIyNiIgZmlsbD0ibm9uZSIgc3Ryb2tlPSIjMjQzNDU0IiBzdHJva2Utd2lkdGg9IjEuMiIgc3Ryb2tlLWRhc2hhcnJheT0iMyA0Ii8+CiAgPHBhdGggZD0iTSAyMCAyMyBDIDI5IDE3LCA0NSAxOCwgNTUgMjQiIGZpbGw9Im5vbmUiIHN0cm9rZT0iIzUxRjBDRSIgc3Ryb2tlLXdpZHRoPSIyLjIiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIgb3BhY2l0eT0iMC44NSIvPgogIDxwYXRoIGQ9Ik0gMjEgNTIgQyAzMSA1OCwgNDcgNTksIDU2IDUzIiBmaWxsPSJub25lIiBzdHJva2U9IiNBODhCRkYiIHN0cm9rZS13aWR0aD0iMi4yIiBzdHJva2UtbGluZWNhcD0icm91bmQiIG9wYWNpdHk9IjAuODUiLz4KICA8cGF0aCBkPSJNIDIwIDIzIEMgMjIgMzYsIDMxIDM3LCAzOCAzOCBDIDQ1IDM5LCA1NCA0MCwgNTYgNTMiIGZpbGw9Im5vbmUiIHN0cm9rZT0idXJsKCNzeW5hcHNlR3JhZCkiIHN0cm9rZS13aWR0aD0iMi44IiBzdHJva2UtbGluZWNhcD0icm91bmQiLz4KICA8bGluZSB4MT0iNTUiIHkxPSIyNCIgeDI9IjQzIiB5Mj0iMzMiIHN0cm9rZT0iIzVEOUVGRiIgc3Ryb2tlLXdpZHRoPSIxLjgiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIgb3BhY2l0eT0iMC44Ii8+CiAgPGxpbmUgeDE9IjIxIiB5MT0iNTIiIHgyPSIzMyIgeTI9IjQzIiBzdHJva2U9IiM2MkVBRkYiIHN0cm9rZS13aWR0aD0iMS44IiBzdHJva2UtbGluZWNhcD0icm91bmQiIG9wYWNpdHk9IjAuOCIvPgogIDxjaXJjbGUgY3g9IjIwIiBjeT0iMjMiIHI9IjQuOCIgZmlsbD0iIzBGMTcyRSIgc3Ryb2tlPSIjNTFGMENFIiBzdHJva2Utd2lkdGg9IjIuMiIvPgogIDxjaXJjbGUgY3g9IjU1IiBjeT0iMjQiIHI9IjQuMiIgZmlsbD0iIzBGMTcyRSIgc3Ryb2tlPSIjODRDNEZGIiBzdHJva2Utd2lkdGg9IjIiLz4KICA8Y2lyY2xlIGN4PSIyMSIgY3k9IjUyIiByPSI0LjIiIGZpbGw9IiMwRjE3MkUiIHN0cm9rZT0iIzYyRUFGRiIgc3Ryb2tlLXdpZHRoPSIyIi8+CiAgPGNpcmNsZSBjeD0iNTYiIGN5PSI1MyIgcj0iNC44IiBmaWxsPSIjMEYxNzJFIiBzdHJva2U9IiNBODhCRkYiIHN0cm9rZS13aWR0aD0iMi4yIi8+CiAgPGNpcmNsZSBjeD0iMzgiIGN5PSIzOCIgcj0iMTEiIGZpbGw9InVybCgjY29yZVNwYXJrKSIvPgogIDxjaXJjbGUgY3g9IjM4IiBjeT0iMzgiIHI9IjQuOCIgZmlsbD0iI0VERjVGRiIgc3Ryb2tlPSIjNTFGMENFIiBzdHJva2Utd2lkdGg9IjEuOCIvPgo8L3N2Zz4K"><!-- /hub:logo --> <span data-vi="Phân tích lỗi">Failure Autopsy & RCA</span>
                <span class="badge-fail" style="color:var(--hub-{'fail' if total_failures else 'muted'});" data-vi="{f'{total_failures} lỗi' if total_failures else 'Chưa có dữ liệu lỗi'}">{f"{total_failures} FAILED" if total_failures else "No failures supplied"}</span>
            </div>
            <div style="font-size: 0.85rem; color: var(--text-sub); text-align: right;">
                <div><span data-vi="Nguồn: ">Source: </span>{html_lib.escape(os.path.basename(target_xml))}</div>
                <div>{timestamp.split('T')[0]} {timestamp.split('T')[1][:8] if 'T' in timestamp else ''}</div>
            </div>
            {view_locale.SWITCH}
        </header>

        <p style="color:var(--text-sub);line-height:1.6" data-vi="{'Đọc lỗi gốc, đối chiếu vị trí trong mã rồi chạy lại ca sau khi sửa.' if total_failures else 'Kiểm tra tệp kết quả và chọn lượt chạy có ca lỗi để phân tích.'}">{'Read the original error, check the source location and rerun the case after fixing it.' if total_failures else 'Check the report file and select a run with failures to analyze.'}</p>
        <div data-report-list="failures">{cards_html}</div>

        <footer>
            <div>Synapse Hub — <span data-vi="Phân tích lỗi">Failure analysis</span></div>
            <div style="margin-top: 0.25rem;"><span data-vi="Tác giả:">Author:</span> <b>Thế Vị (@TeeVee98)</b> | <span data-vi="Giấy phép:">License:</span> MIT License</div>
        </footer>
    </div>
<script>{view_locale.SCRIPT}</script>
</body>
</html>
"""
    if output_path:
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as out_fh:
            out_fh.write(html_content)

    return html_content
