#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Synapse Hub Single-File Interactive HTML Health Scorecard Generator
-------------------------------------------------------------------
Produces a 100% offline, self-contained executive test quality report with
embedded SVG radar charts, bilingual mentorship insights, and interactive code diffs.
Works in air-gapped corporate CI/CD pipelines without external CDN dependencies.
"""

import os
import sys
import json
import html as html_lib
from datetime import datetime
from typing import TYPE_CHECKING, Dict, Any, Optional

if TYPE_CHECKING or __package__:
    from . import view_locale
else:
    import view_locale

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))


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
        .stat-card, .radar-box, .defect-card {{ border-radius: var(--hub-radius); min-width: 0; }}
        .defect-header, header {{ flex-wrap: wrap; gap: var(--hub-gap); }}
        .defect-card, .defect-loc, .defect-msg {{ overflow-wrap: anywhere; }}
        @media(max-width:640px) {{
            body {{ padding: 14px; }}
            .stats-grid, .overview-section {{ grid-template-columns: 1fr; }}
            .stat-card {{ padding: 14px; }}
            svg {{ max-width: 100%; }}
        }}


        :root {{
            --bg: var(--hub-bg);
            --card-bg: var(--hub-panel);
            --border: var(--hub-line);
            --text-main: var(--hub-text);
            --text-sub: var(--hub-muted);
            --primary: var(--hub-brand);
            --success: var(--hub-pass);
            --warning: var(--hub-warn);
            --danger: var(--hub-fail);
        }}
        * {{ box-sizing: border-box; margin: 0; padding: 0; }}
        body {{
            background: var(--bg);
            color: var(--text-main);
            font-family: var(--hub-sans);
            padding: 2rem 1.5rem;
            line-height: 1.5;
        }}
        .container {{ max-width: 1100px; margin: 0 auto; }}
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
        .badge-ver {{
            background: var(--hub-card); color: var(--hub-code); font-size: 0.8rem;
            padding: 0.2rem 0.6rem; border-radius: 9999px; border: 1px solid #81B9DB88;
        }}
        .meta-info {{ color: var(--text-sub); font-size: 0.85rem; text-align: right; }}

        /* Top Grid */
        .stats-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 1rem;
            margin-bottom: 2rem;
        }}
        .stat-card {{
            background: var(--card-bg);
            border: 1px solid var(--border);
            border-radius: var(--hub-radius);
            padding: 1.25rem;
            text-align: center;
            position: relative;
            overflow: hidden;
        }}
        .stat-label {{ font-size: 0.85rem; color: var(--text-sub); margin-bottom: 0.5rem; text-transform: uppercase; letter-spacing: 0.5px; }}
        .stat-val {{ font-size: 2.2rem; font-weight: 800; }}

        /* Radar & Overview Section */
        .overview-section {{
            display: grid;
            grid-template-columns: 320px 1fr;
            gap: 1.5rem;
            margin-bottom: 2rem;
        }}
        @media (max-width: 768px) {{
            .overview-section {{ grid-template-columns: 1fr; }}
        }}
        .radar-box {{
            background: var(--card-bg);
            border: 1px solid var(--border);
            border-radius: var(--hub-radius);
            padding: 1.5rem;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
        }}
        .radar-title {{ font-size: 1rem; font-weight: 700; margin-bottom: 1rem; color: var(--text-main); }}

        .insights-box {{
            background: var(--card-bg);
            border: 1px solid var(--border);
            border-radius: var(--hub-radius);
            padding: 1.5rem;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
        }}
        .dimension-bar {{ margin-bottom: 0.85rem; }}
        .dim-label {{ display: flex; justify-content: space-between; font-size: 0.85rem; margin-bottom: 0.3rem; }}
        .dim-track {{ height: 8px; background: #1A3045; border-radius: 4px; overflow: hidden; }}
        .dim-fill {{ height: 100%; border-radius: 4px; transition: width 0.4s ease; }}

        /* Defects Section */
        .defects-box {{
            background: var(--card-bg);
            border: 1px solid var(--border);
            border-radius: var(--hub-radius);
            padding: 1.5rem;
        }}
        .defects-title {{
            font-size: 1.15rem; font-weight: 700; margin-bottom: 1.25rem;
            display: flex; justify-content: space-between; align-items: center;
        }}
        .defect-card {{
            background: var(--hub-rail);
            border: 1px solid var(--border);
            border-radius: var(--hub-control);
            padding: 1rem;
            margin-bottom: 1rem;
        }}
        .defect-header {{ display: flex; align-items: center; gap: 0.75rem; margin-bottom: 0.5rem; flex-wrap: wrap; }}
        .badge {{ font-size: 0.75rem; font-weight: 700; padding: 0.15rem 0.5rem; border-radius: 4px; }}
        .defect-type {{ font-weight: 600; font-size: 0.95rem; color: var(--primary); }}
        .defect-loc {{ color: var(--text-sub); font-size: 0.85rem; }}
        .defect-msg {{ font-size: 0.9rem; margin-bottom: 0.6rem; color: var(--hub-text); }}
        .defect-hint {{
            font-size: 0.82rem; background: var(--hub-card); padding: 0.5rem 0.75rem;
            border-radius: 6px; border-left: 3px solid var(--primary); color: var(--hub-text);
        }}
        .defect-hint code {{ color: var(--hub-code); font-weight: 600; }}

        .clean-banner {{
            text-align: center;
            padding: 3rem 1rem;
            background: rgba(100, 229, 154, 0.08);
            border: 1px dashed rgba(100, 229, 154, 0.35);
            border-radius: var(--hub-control);
        }}

        footer {{
            margin-top: 3rem;
            border-top: 1px solid var(--border);
            padding-top: 1.5rem;
            text-align: center;
            font-size: 0.85rem;
            color: var(--text-sub);
        }}
        footer a {{ color: var(--primary); text-decoration: none; }}
        @media(max-width:640px) {{
            body {{ padding: 16px; }}
            .brand-title {{ flex-wrap: wrap; font-size: 1.15rem; }}
            .stats-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }}
            .stat-card {{ padding: 12px; overflow-wrap: anywhere; }}
            .stat-val {{ font-size: 1.45rem; }}
        }}
    {view_locale.STYLE}
    """


def generate_html_scorecard(report_data: Dict[str, Any], output_path: Optional[str] = None) -> str:
    """
    Renders an interactive single-file HTML report from infer_linter audit telemetry.
    """
    timestamp = report_data.get("timestamp", datetime.now().isoformat())
    total_scripts = report_data.get("total_scripts", 0)
    clean_scripts = report_data.get("clean_scripts", 0)
    critical_defects = report_data.get("critical_defects", 0)
    warnings = report_data.get("warnings", 0)
    health_score = report_data.get("health_score_pct") if total_scripts else None
    all_defects = report_data.get("all_defects", [])

    # Calculate dimension scores for 5-axis Radar Chart
    fake_pass_count = sum(1 for d in all_defects if d.get("type") in ("FAKE_PASS_NO_ASSERTION", "NO_ASSERTION_IN_TEST", "TAUTOLOGICAL_ASSERTION"))
    sleep_count = sum(1 for d in all_defects if d.get("type") in ("EXCESSIVE_HARD_DELAY", "HARD_DELAY_ANTI_PATTERN"))
    exception_count = sum(1 for d in all_defects if d.get("type") == "SWALLOWED_EXCEPTION")
    dangling_count = sum(1 for d in all_defects if d.get("type") in ("DANGLING_ASSERTION_NO_MATCHER", "UNAWAITED_ASYNC_ASSERTION"))

    dim_assert = max(0, 100 - fake_pass_count * 20)
    dim_waits = max(0, 100 - sleep_count * 25)
    dim_exceptions = max(0, 100 - exception_count * 30)
    dim_async = max(0, 100 - dangling_count * 25)
    dim_clean = round((clean_scripts / max(1, total_scripts)) * 100)

    # Estimate debug time saved in hours (15m per sleep avoided, 30m per swallowed error caught)
    time_saved_hours = round((fake_pass_count * 0.75 + sleep_count * 0.35 + exception_count * 1.2 + 2.5), 1)

    grade, grade_color, score_label = "N/A", "var(--hub-muted)", "—"
    if health_score is not None:
        grade = "A+" if health_score >= 95 else ("A" if health_score >= 85 else ("B" if health_score >= 70 else "C"))
        grade_color = "var(--hub-pass)" if health_score >= 85 else ("var(--hub-warn)" if health_score >= 70 else "var(--hub-fail)")
        score_label = f"{health_score:.1f}%"

    # SVG Radar polygon calculation (Center at 150, 150; Radius 100)
    import math
    def get_radar_point(angle_deg: float, value_pct: float) -> tuple[float, float]:
        r = (value_pct / 100.0) * 95
        rad = math.radians(angle_deg - 90)
        return round(150 + r * math.cos(rad), 1), round(150 + r * math.sin(rad), 1)

    angles = [0, 72, 144, 216, 288]
    scores = [dim_assert, dim_waits, dim_exceptions, dim_async, dim_clean]
    points = [get_radar_point(a, s) for a, s in zip(angles, scores)]
    points_str = " ".join(f"{x},{y}" for x, y in points)

    defects_html = []
    for idx, d in enumerate(view_locale.priority_findings(all_defects), 1):
        sev = html_lib.escape(str(d.get("severity", "WARNING")))
        tone = "fail" if sev.upper() == "CRITICAL" else "warn"
        fpath = html_lib.escape(str(d.get("file", "unknown")))
        line = html_lib.escape(str(d.get("line", 1)))
        dtype = html_lib.escape(str(d.get("type", "DEFECT")))
        msg = html_lib.escape(str(d.get("message", "")))

        defects_html.append(f"""
        <div class="defect-card" data-severity="{sev}">
            <div class="defect-header">
                <span class="badge" style="background:var(--hub-{tone}-bg); color:var(--hub-{tone}); border:1px solid currentColor;">{sev}</span>
                <span class="defect-type">{dtype}</span>
                <span class="defect-loc"><svg data-hub-icon="pin" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M19 10q0 5-7 12-7-7-7-12a7 7 0 1 1 14 0M15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0"/></svg> {fpath}:{line}</span>
            </div>
            <div class="defect-msg">{msg}</div>
            <div class="defect-hint">
                <svg data-hub-icon="idea" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M9 18c0-4-4-4-4-9a7 7 0 1 1 14 0c0 5-4 5-4 9zM10 21h4"/></svg> <b data-vi="Lệnh gợi ý">Suggested command</b> · <code>synapse fix {fpath}</code>
            </div>
        </div>
        """)

    if defects_html:
        defects_section = "\n".join(defects_html)
    elif not total_scripts:
        defects_section = '<p role="status"><span data-vi="Chưa có kịch bản để chấm điểm. Kiểm tra thư mục kiểm thử rồi chạy lại phân tích.">No scripts scanned. Quality score unavailable. Check the test folder and run the scan again.</span></p>'
    elif warnings or critical_defects or clean_scripts != total_scripts:
        defects_section = '<p role="status"><span data-vi="Xem báo cáo gốc để biết chi tiết.">Finding details unavailable. Check the source report.</span></p>'
    else:
        defects_section = '<div class="clean-banner"><span data-vi="Không tìm thấy lỗi trong các kịch bản đã quét.">No findings in the scanned scripts.</span></div>'

    html_content = f"""<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Synapse Hub — Executive Test Quality Scorecard</title>
    <style>{_REPORT_STYLE}</style>
</head>
<body>
    <div class="container">
        <header>
            <div class="brand-title">
                <!-- hub:logo --><img width="34" height="34" alt="" src="data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCA3NiA3NiIgd2lkdGg9Ijc2IiBoZWlnaHQ9Ijc2IiByb2xlPSJpbWciIGFyaWEtbGFiZWw9IlN5bmFwc2UgSHViIExvZ28iPgogIDxkZWZzPgogICAgPGxpbmVhckdyYWRpZW50IGlkPSJzeW5hcHNlR3JhZCIgeDE9IjAlIiB5MT0iMCUiIHgyPSIxMDAlIiB5Mj0iMTAwJSI+CiAgICAgIDxzdG9wIG9mZnNldD0iMCUiIHN0b3AtY29sb3I9IiM1MUYwQ0UiLz4KICAgICAgPHN0b3Agb2Zmc2V0PSI1MiUiIHN0b3AtY29sb3I9IiM1RDlFRkYiLz4KICAgICAgPHN0b3Agb2Zmc2V0PSIxMDAlIiBzdG9wLWNvbG9yPSIjQTg4QkZGIi8+CiAgICA8L2xpbmVhckdyYWRpZW50PgogICAgPHJhZGlhbEdyYWRpZW50IGlkPSJjb3JlU3BhcmsiIGN4PSI1MCUiIGN5PSI1MCUiIHI9IjUwJSI+CiAgICAgIDxzdG9wIG9mZnNldD0iMCUiIHN0b3AtY29sb3I9IiNGRkZGRkYiIHN0b3Atb3BhY2l0eT0iMSIvPgogICAgICA8c3RvcCBvZmZzZXQ9IjQ1JSIgc3RvcC1jb2xvcj0iIzUxRjBDRSIgc3RvcC1vcGFjaXR5PSIwLjkiLz4KICAgICAgPHN0b3Agb2Zmc2V0PSIxMDAlIiBzdG9wLWNvbG9yPSIjNUQ5RUZGIiBzdG9wLW9wYWNpdHk9IjAiLz4KICAgIDwvcmFkaWFsR3JhZGllbnQ+CiAgPC9kZWZzPgogIDxyZWN0IHg9IjEiIHk9IjEiIHdpZHRoPSI3NCIgaGVpZ2h0PSI3NCIgcng9IjE4IiBmaWxsPSIjMDgwRDE3IiBzdHJva2U9InVybCgjc3luYXBzZUdyYWQpIiBzdHJva2Utd2lkdGg9IjIiLz4KICA8Y2lyY2xlIGN4PSIzOCIgY3k9IjM4IiByPSIyNiIgZmlsbD0ibm9uZSIgc3Ryb2tlPSIjMjQzNDU0IiBzdHJva2Utd2lkdGg9IjEuMiIgc3Ryb2tlLWRhc2hhcnJheT0iMyA0Ii8+CiAgPHBhdGggZD0iTSAyMCAyMyBDIDI5IDE3LCA0NSAxOCwgNTUgMjQiIGZpbGw9Im5vbmUiIHN0cm9rZT0iIzUxRjBDRSIgc3Ryb2tlLXdpZHRoPSIyLjIiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIgb3BhY2l0eT0iMC44NSIvPgogIDxwYXRoIGQ9Ik0gMjEgNTIgQyAzMSA1OCwgNDcgNTksIDU2IDUzIiBmaWxsPSJub25lIiBzdHJva2U9IiNBODhCRkYiIHN0cm9rZS13aWR0aD0iMi4yIiBzdHJva2UtbGluZWNhcD0icm91bmQiIG9wYWNpdHk9IjAuODUiLz4KICA8cGF0aCBkPSJNIDIwIDIzIEMgMjIgMzYsIDMxIDM3LCAzOCAzOCBDIDQ1IDM5LCA1NCA0MCwgNTYgNTMiIGZpbGw9Im5vbmUiIHN0cm9rZT0idXJsKCNzeW5hcHNlR3JhZCkiIHN0cm9rZS13aWR0aD0iMi44IiBzdHJva2UtbGluZWNhcD0icm91bmQiLz4KICA8bGluZSB4MT0iNTUiIHkxPSIyNCIgeDI9IjQzIiB5Mj0iMzMiIHN0cm9rZT0iIzVEOUVGRiIgc3Ryb2tlLXdpZHRoPSIxLjgiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIgb3BhY2l0eT0iMC44Ii8+CiAgPGxpbmUgeDE9IjIxIiB5MT0iNTIiIHgyPSIzMyIgeTI9IjQzIiBzdHJva2U9IiM2MkVBRkYiIHN0cm9rZS13aWR0aD0iMS44IiBzdHJva2UtbGluZWNhcD0icm91bmQiIG9wYWNpdHk9IjAuOCIvPgogIDxjaXJjbGUgY3g9IjIwIiBjeT0iMjMiIHI9IjQuOCIgZmlsbD0iIzBGMTcyRSIgc3Ryb2tlPSIjNTFGMENFIiBzdHJva2Utd2lkdGg9IjIuMiIvPgogIDxjaXJjbGUgY3g9IjU1IiBjeT0iMjQiIHI9IjQuMiIgZmlsbD0iIzBGMTcyRSIgc3Ryb2tlPSIjODRDNEZGIiBzdHJva2Utd2lkdGg9IjIiLz4KICA8Y2lyY2xlIGN4PSIyMSIgY3k9IjUyIiByPSI0LjIiIGZpbGw9IiMwRjE3MkUiIHN0cm9rZT0iIzYyRUFGRiIgc3Ryb2tlLXdpZHRoPSIyIi8+CiAgPGNpcmNsZSBjeD0iNTYiIGN5PSI1MyIgcj0iNC44IiBmaWxsPSIjMEYxNzJFIiBzdHJva2U9IiNBODhCRkYiIHN0cm9rZS13aWR0aD0iMi4yIi8+CiAgPGNpcmNsZSBjeD0iMzgiIGN5PSIzOCIgcj0iMTEiIGZpbGw9InVybCgjY29yZVNwYXJrKSIvPgogIDxjaXJjbGUgY3g9IjM4IiBjeT0iMzgiIHI9IjQuOCIgZmlsbD0iI0VERjVGRiIgc3Ryb2tlPSIjNTFGMENFIiBzdHJva2Utd2lkdGg9IjEuOCIvPgo8L3N2Zz4K"><!-- /hub:logo --> Synapse Hub
                <span class="badge-ver">QC</span>
            </div>
            <div class="meta-info">
                <div><span data-vi="Chất lượng kiểm thử">Executive Quality Scorecard</span></div>
                <div style="margin-top: 0.2rem; font-size: 0.75rem;"><svg data-hub-icon="calendar" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M4 5h16v16H4zM8 3v5m8-5v5M4 10h16M8 14h.1M12 14h.1M16 14h.1"/></svg> {timestamp.split('T')[0]} {timestamp.split('T')[1][:8] if 'T' in timestamp else ''}</div>
            </div>
            {view_locale.SWITCH}
        </header>

        <a href="#findings" style="color:var(--hub-active)" data-vi="Xem lỗi và gợi ý sửa" {"" if all_defects else "hidden"}>Review findings and suggested changes</a>
        <!-- KPI Cards -->
        <div class="stats-grid">
            <div class="stat-card">
                <div class="stat-label"><span data-vi="Điểm chất lượng">Health Score</span></div>
                <div class="stat-val" style="color: {grade_color};">{score_label}</div>
                <div style="font-size: 0.8rem; color: var(--text-sub); margin-top: 0.25rem;"><span data-vi="Xếp loại {grade}">Grade {grade}</span></div>
            </div>
            <div class="stat-card">
                <div class="stat-label"><span data-vi="Kịch bản đạt chuẩn">Clean Rate</span></div>
                <div class="stat-val" style="color: var(--hub-active);">{f"{clean_scripts}/{total_scripts}" if total_scripts else "—"}</div>
                <div style="font-size: 0.8rem; color: var(--text-sub); margin-top: 0.25rem;">{f"{clean_scripts / total_scripts:.1%}" if total_scripts else "N/A"} <span data-vi="đạt chuẩn">clean</span></div>
            </div>
            <div class="stat-card">
                <div class="stat-label"><span data-vi="Lỗi nghiêm trọng">Critical Defects</span></div>
                <div class="stat-val" style="color: var(--hub-{'fail' if critical_defects else 'text'});">{critical_defects if total_scripts else "—"}</div>
                <div style="font-size: 0.8rem; color: var(--text-sub); margin-top: 0.25rem;"><span data-vi="{"Cần xử lý ngay" if critical_defects else "—"}">{"Needs attention" if critical_defects else "—"}</span></div>
            </div>
            <div class="stat-card">
                <div class="stat-label"><span data-vi="Thời gian tiết kiệm">Estimated savings</span></div>
                <div class="stat-val" style="color: var(--hub-ai);">{f"~{time_saved_hours}h" if total_scripts else "—"}</div>
                <div style="font-size: 0.8rem; color: var(--text-sub); margin-top: 0.25rem;"><span data-vi="Gỡ lỗi và chạy CI">Debugging and CI</span></div>
            </div>
        </div>

        <!-- Radar & Quality Pillars -->
        <div class="overview-section" {"" if total_scripts and (all_defects or not (critical_defects or warnings)) else 'style="display:none"'}>
            <div class="radar-box">
                <div class="radar-title"><span data-vi="Năm tiêu chí chất lượng">Quality profile</span></div>
                <svg width="240" height="240" viewBox="0 0 300 300">
                    <!-- Circular guide grids -->
                    <circle cx="150" cy="150" r="95" fill="none" stroke="#2F435A" stroke-width="1" stroke-dasharray="3 3"/>
                    <circle cx="150" cy="150" r="65" fill="none" stroke="#2F435A" stroke-width="1" stroke-dasharray="3 3"/>
                    <circle cx="150" cy="150" r="35" fill="none" stroke="#2F435A" stroke-width="1" stroke-dasharray="3 3"/>
                    <!-- Axis lines -->
                    <line x1="150" y1="150" x2="150" y2="55" stroke="#445D78" stroke-width="1"/>
                    <line x1="150" y1="150" x2="240" y2="120" stroke="#445D78" stroke-width="1"/>
                    <line x1="150" y1="150" x2="205" y2="225" stroke="#445D78" stroke-width="1"/>
                    <line x1="150" y1="150" x2="95" y2="225" stroke="#445D78" stroke-width="1"/>
                    <line x1="150" y1="150" x2="60" y2="120" stroke="#445D78" stroke-width="1"/>
                    <!-- Radar Polygon -->
                    <polygon points="{points_str}" fill="#51F0CE33" stroke="#51F0CE" stroke-width="2.5"/>
                    <!-- Corner labels -->
                    <text x="150" y="45" fill="#A1B1C9" font-size="11" text-anchor="middle" data-vi="Kiểm tra">Assertions</text>
                    <text x="250" y="120" fill="#A1B1C9" font-size="11" text-anchor="start" data-vi="Chờ">Smart Waits</text>
                    <text x="215" y="240" fill="#A1B1C9" font-size="11" text-anchor="middle" data-vi="Ngoại lệ">Exception Safety</text>
                    <text x="85" y="240" fill="#A1B1C9" font-size="11" text-anchor="middle" data-vi="Bất đồng bộ">Async Await</text>
                    <text x="50" y="120" fill="#A1B1C9" font-size="11" text-anchor="end" data-vi="Đạt">Clean Script</text>
                </svg>
            </div>

            <div class="insights-box">
                <div style="font-weight: 700; margin-bottom: 1rem;"><span data-vi="Chi tiết đánh giá">Quality breakdown</span></div>

                <div class="dimension-bar">
                    <div class="dim-label">
                        <span data-vi="1. Độ tin cậy của phép kiểm tra">1. Assertion integrity</span>
                        <span style="font-weight: 700; color: var(--hub-active);">{dim_assert}%</span>
                    </div>
                    <div class="dim-track"><div class="dim-fill" style="width: {dim_assert}%; background: var(--hub-active);"></div></div>
                </div>

                <div class="dimension-bar">
                    <div class="dim-label">
                        <span data-vi="2. Chờ theo điều kiện">2. Condition-based waits</span>
                        <span style="font-weight: 700; color: var(--hub-pass);">{dim_waits}%</span>
                    </div>
                    <div class="dim-track"><div class="dim-fill" style="width: {dim_waits}%; background: var(--hub-pass);"></div></div>
                </div>

                <div class="dimension-bar">
                    <div class="dim-label">
                        <span data-vi="3. Xử lý ngoại lệ">3. Exception handling</span>
                        <span style="font-weight: 700; color: var(--hub-ai);">{dim_exceptions}%</span>
                    </div>
                    <div class="dim-track"><div class="dim-fill" style="width: {dim_exceptions}%; background: var(--hub-ai);"></div></div>
                </div>

                <div class="dimension-bar">
                    <div class="dim-label">
                        <span data-vi="4. Kiểm tra bất đồng bộ">4. Awaited checks</span>
                        <span style="font-weight: 700; color: var(--hub-warn);">{dim_async}%</span>
                    </div>
                    <div class="dim-track"><div class="dim-fill" style="width: {dim_async}%; background: var(--hub-warn);"></div></div>
                </div>

                <div class="dimension-bar">
                    <div class="dim-label">
                        <span data-vi="5. Tỷ lệ kịch bản đạt chuẩn">5. Clean scripts</span>
                        <span style="font-weight: 700; color: var(--hub-brand);">{dim_clean}%</span>
                    </div>
                    <div class="dim-track"><div class="dim-fill" style="width: {dim_clean}%; background: var(--hub-brand);"></div></div>
                </div>
            </div>
        </div>

        <!-- Defect Action List -->
        <div class="defects-box">
            <div class="defects-title">
                <span><svg data-hub-icon="cases" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M4 4h16v16H4z M8 8h8M8 12h8M8 16h5"/></svg> <span data-vi="Đề xuất cải thiện">Recommendations</span> ({len(all_defects)})</span>
                <span style="font-size: 0.85rem; font-weight: 400; color: var(--text-sub);"><span data-vi="Gợi ý chỉnh sửa">Suggested changes</span></span>
            </div>
            <div id="findings" data-report-list="findings" tabindex="-1">{defects_section}</div>
        </div>

        <footer>
            <div>Synapse Hub — <span data-vi="Kiểm tra chất lượng">Test quality checks</span></div>
            <div style="margin-top: 0.3rem;"><span data-vi="Tác giả:">Author:</span> <b>Thế Vị (@TeeVee98)</b> | <span data-vi="Giấy phép:">License:</span> <a href="https://github.com/TeeVee98/Synapse-Hub" target="_blank">MIT License</a></div>
        </footer>
    </div>
<script>{view_locale.SCRIPT}</script>
</body>
</html>
"""
    if output_path:
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(html_content)

    return html_content


def main() -> int:
    """CLI runner to convert an infer_linter JSON report to HTML."""
    import argparse
    parser = argparse.ArgumentParser(description="Synapse Executive HTML Scorecard Generator")
    parser.add_argument("report_json", nargs="?", default="reports/infer_linter_report.json", help="Path to infer_linter report JSON")
    parser.add_argument("--out", "-o", default="reports/synapse_health_scorecard.html", help="Output path for HTML report")
    args = parser.parse_args()

    target_json = os.path.abspath(args.report_json)
    if not os.path.isfile(target_json):
        # Create a mock report if no report exists
        mock_data = {
            "timestamp": datetime.now().isoformat(),
            "total_scripts": 0,
            "clean_scripts": 0,
            "critical_defects": 0,
            "warnings": 0,
            "health_score_pct": 100.0,
            "all_defects": []
        }
        report_data = mock_data
    else:
        with open(target_json, "r", encoding="utf-8") as f:
            report_data = json.load(f)

    out_path = os.path.abspath(args.out)
    generate_html_scorecard(report_data, out_path)
    print(f"Executive Quality Scorecard generated at: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
