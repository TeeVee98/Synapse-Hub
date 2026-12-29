#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/contrib/dashboard_html_renderer.py — Standalone HTML/CSS/i18n Renderer for QA Dashboard
---------------------------------------------------------------------------------------------
Extracted from tools/contrib/dashboard_generator.py behind a 100% backward-compatible facade.
Separates static HTML/CSS/JS rendering templates from telemetry collectors.
"""

from __future__ import annotations

from datetime import datetime

from tools.contrib.start_guide import execution_stage
from tools.report import view_locale
import html as html_lib
import json
import os
from typing import Any, Dict, List, Optional, Tuple


def _render_roi_trend_svg(trend: List[Dict[str, Any]]) -> str:
    """Renders the inline SVG bar chart for weekly remediation velocity."""
    svg_bars: List[str] = []
    if trend:
        max_val = max(max(int(item.get("defects_prevented", 0)) for item in trend), 1)
        bar_w = max(24, min(64, int(520 / max(len(trend), 1)) - 10))
        for idx, item in enumerate(trend[:12]):
            wk = html_lib.escape(str(item.get("week", "")))
            val = int(item.get("defects_prevented", 0))
            bar_h = max(8, int((val / max_val) * 110))
            x = 24 + idx * (bar_w + 12)
            y = 130 - bar_h
            svg_bars.append(
                f'<rect x="{x}" y="{y}" width="{bar_w}" height="{bar_h}" rx="5" fill="#006C6A" />'
                f'<text x="{x + bar_w // 2}" y="{y - 6}" text-anchor="middle" font-size="11" fill="currentColor">{val}</text>'
                f'<text x="{x + bar_w // 2}" y="148" text-anchor="middle" font-size="10" fill="#526479">{wk}</text>'
            )
    else:
        svg_bars.append(
            '<text x="280" y="80" text-anchor="middle" font-size="13" fill="#526479" data-vi="Chưa có số liệu sửa lỗi.">'
            'No remediated defect deltas recorded in selected commit window.</text>'
        )
    return (
        '<svg viewBox="0 0 600 165" width="100%" height="165" role="img" aria-label="Weekly Remediation Trend" data-vi-label="Xu hướng sửa lỗi theo tuần">'
        + "".join(svg_bars)
        + "</svg>"
    )


def _render_roi_table_rows(report: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    """Builds escaped HTML table rows for top improved files and commit evidence ledger."""
    top_files_rows: List[str] = []
    for item in (report.get("top_improved_files") or [])[:10]:
        fname = html_lib.escape(str(item.get("file", "")))
        cnt = int(item.get("defects_prevented", 0))
        top_files_rows.append(f"<tr><td><code>{fname}</code></td><td><strong>{cnt}</strong></td></tr>")
    if not top_files_rows:
        top_files_rows.append('<tr><td colspan="2" class="muted"><span data-vi="Không có tệp phù hợp trong khoảng đã chọn.">No files matched in selected commit window.</span></td></tr>')

    ledger_rows: List[str] = []
    for f in (report.get("findings") or [])[:40]:
        c_hash = html_lib.escape(str(f.get("commit_hash", "")))
        c_date = html_lib.escape(str(f.get("commit_date", "")))
        c_auth = html_lib.escape(str(f.get("author", "")))
        c_file = html_lib.escape(str(f.get("file_path", "")))
        c_cat = html_lib.escape(str(f.get("category", "")))
        c_rule = html_lib.escape(str(f.get("rule_id", "")))
        c_qty = int(f.get("delta_remediated", 0))
        ledger_rows.append(
            f"<tr><td><code>{c_hash}</code></td><td>{c_date}</td><td>{c_auth}</td>"
            f"<td><code>{c_file}</code></td><td><span class=\"pill\">{c_cat}</span></td>"
            f"<td><code>{c_rule}</code></td><td><strong>+{c_qty}</strong></td></tr>"
        )
    if not ledger_rows:
        ledger_rows.append('<tr><td colspan="7" class="muted"><span data-vi="Chưa có lỗi được khắc phục trong khoảng đã chọn.">Zero remediated defects in selected git history window.</span></td></tr>')
    return top_files_rows, ledger_rows


def render_executive_roi_html(
    report: Dict[str, Any],
    default_lang: str = "en",
) -> str:
    """Renders a 100% self-contained, zero-CDN, XSS-safe Executive ROI HTML Dashboard with inline SVG."""
    repo_name = html_lib.escape(str(report.get("repo_name", "Repository")))
    commits = int(report.get("analyzed_commits", 0))
    window_days = int(report.get("window_days", 90))
    fake_passes = int(report.get("fake_passes_blocked", 0))
    hard_sleeps = int(report.get("hard_sleeps_eliminated", 0))
    secret_leaks = int(report.get("secret_leaks_prevented", 0))
    total_defects = int(report.get("total_defects_prevented", 0))
    hours_saved = float(report.get("estimated_hours_saved", 0.0))
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")

    trend_svg = _render_roi_trend_svg(report.get("weekly_trend") or [])
    top_files_rows, ledger_rows = _render_roi_table_rows(report)

    lang_attr = "vi" if default_lang == "vi" else "en"
    return f"""<!DOCTYPE html>
<html lang="{lang_attr}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Synapse-Hub Executive ROI Dashboard — {repo_name}</title>
<style>
{_HUB_CSS}
:root{{--ink:#081A30;--muted:#42566F;--line:#C3D4E6;--bg:#F6F9FD;--card:#E1EBF6;--surface:#DCE8F6;--th-bg:#D4E3F3;--code-bg:#D4E3F3;--code:#075878;--blue:#006C6A;--link:#2058BD;--green:#00633A;--amber:#874B00;--red:#AF173B}}
@media(prefers-color-scheme:dark){{:root{{--ink:var(--hub-text);--muted:var(--hub-muted);--line:var(--hub-line);--bg:var(--hub-bg);--card:var(--hub-panel);--surface:var(--hub-card);--th-bg:var(--hub-rail);--code-bg:var(--hub-rail);--code:var(--hub-code);--blue:var(--hub-brand);--link:var(--hub-active);--green:var(--hub-pass);--amber:var(--hub-warn);--red:var(--hub-fail)}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.6 var(--hub-sans);font-variant-numeric:tabular-nums}}
.wrap{{max-width:1100px;margin:auto;padding:24px}}.hero{{background:linear-gradient(125deg,#080D17,#101D30 58%,#142336);color:#F8FBFF;padding:32px 24px;border-radius:16px;border-top:3px solid #51F0CE;margin-bottom:20px}}
.hero h1 svg{{color:var(--hub-brand);margin-right:6px}}.hero h1{{margin:0 0 8px;font-size:1.9rem}}.hero p{{margin:0;color:var(--hub-muted)}}.grid{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-bottom:20px}}
.kpi,.card{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px}}.kpi strong{{display:block;font-size:2rem;line-height:1.1;margin-bottom:4px}}
.kpi span{{color:var(--muted);font-size:.85rem}}.card{{margin-bottom:18px}}.card h2{{margin:0 0 12px;font-size:1.15rem}}
table{{width:100%;border-collapse:collapse;font-size:.9rem}}th,td{{padding:9px 10px;border-bottom:1px solid var(--line);text-align:left}}
th{{font-size:.75rem;text-transform:uppercase;color:var(--muted);background:var(--th-bg)}}code{{background:var(--code-bg);color:var(--code);padding:2px 5px;border-radius:4px;font-size:.88em}}
.pill{{display:inline-block;padding:2px 8px;border-radius:999px;font-size:.75rem;font-weight:700;background:var(--surface);color:var(--blue)}}.muted{{color:var(--muted)}}
.toolbar{{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:12px;margin-top:12px}}
.btn{{white-space:nowrap;border:1px solid #81B9DB88;background:#142336;color:#51F0CE;padding:6px 12px;border-radius:8px;cursor:pointer;font-weight:600}}
.card{{overflow-x:auto}}:focus-visible{{outline:2px solid var(--link);outline-offset:3px}}
@media(max-width:780px){{.wrap{{padding:12px}}.grid{{grid-template-columns:repeat(2,1fr)}}}}
{view_locale.STYLE}
.card .report-pager{{color:var(--muted)}}
.card .report-pager :is(input,button){{background:var(--card);color:var(--ink)}}
.card .report-pager input::placeholder{{color:var(--muted)}}
.card .report-pager button:enabled:hover,.card .report-pager :focus-visible{{color:var(--blue);outline-color:var(--blue)}}
</style>
</head>
<body>
<div class="wrap">
  <header class="hero">
    <h1 id="roiTitle"><svg data-hub-icon="reports" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 3v18h18M8 16v-5M13 16V6M18 16v-3"/></svg> <span data-vi="Synapse Hub · Hiệu quả kiểm thử">Synapse-Hub Executive ROI Dashboard</span> — {repo_name}</h1>
    <p id="roiSub" data-vi="Phân tích Git trên máy · Đã ẩn dữ liệu nhạy cảm · {commits} commit trong {window_days} ngày · {generated_at}">100% Local Git-History Audit (Zero Network, Strict Secret Redaction) &middot; {commits} commits scanned ({window_days}d window) &middot; Generated {generated_at}</p>
    <div class="toolbar">
      <span><span data-vi="Lỗi đã ngăn">Total Defects Prevented</span> · <strong>{total_defects}</strong> &middot; <span data-vi="Thời gian tiết kiệm">Est. QA Time Saved</span> · <strong data-vi="{hours_saved:.1f} giờ">{hours_saved:.1f} hrs</strong></span>
      {view_locale.SWITCH}
    </div>
  </header>
  <details style="margin:0 0 16px">
    <summary style="cursor:pointer" data-vi="Cách đọc số giờ tiết kiệm">How to read the time estimate</summary>
    <p data-vi="Đối chiếu số lỗi với các thay đổi bên dưới. Số giờ là ước tính từ lịch sử Git, không phải thời gian đo trực tiếp.">Compare the defect counts with the changes below. Hours are estimated from Git history and are not measured work time.</p>
  </details>

  <section class="grid">
    <div class="kpi"><strong style="color:var(--blue)">{fake_passes}</strong><span data-vi="Ca đạt giả đã chặn">Fake Passes Blocked</span></div>
    <div class="kpi"><strong style="color:var(--amber)">{hard_sleeps}</strong><span data-vi="Lệnh chờ cố định đã bỏ">Hard Sleeps Eliminated</span></div>
    <div class="kpi"><strong style="color:var(--red)">{secret_leaks}</strong><span data-vi="Lần lộ dữ liệu đã ngăn">Secret Leaks Prevented</span></div>
    <div class="kpi"><strong style="color:var(--green)">{hours_saved:.1f}h</strong><span data-vi="Giờ kiểm thử tiết kiệm">Estimated QA Hours Saved</span></div>
  </section>

  <section class="card">
    <h2 data-vi="Số lỗi đã khắc phục theo tuần">Weekly Remediation Velocity (Inline SVG)</h2>
    {trend_svg}
  </section>

  <section class="card">
    <h2 data-vi="Tệp được cải thiện nhiều nhất">Top Improved Files</h2>
    <table><thead><tr><th data-vi="Tệp">File</th><th data-vi="Lỗi đã ngăn">Defects Prevented</th></tr></thead><tbody data-report-list="files">{"".join(top_files_rows)}</tbody></table>
  </section>

  <section class="card">
    <h2 data-vi="Bằng chứng từ lịch sử Git đã ẩn dữ liệu nhạy cảm">Redacted Commit Evidence Ledger</h2>
    <table><thead><tr><th data-vi="Mã commit">Commit</th><th data-vi="Ngày">Date</th><th data-vi="Tác giả">Author</th><th data-vi="Tệp">File</th><th data-vi="Nhóm">Category</th><th data-vi="Quy tắc">Rule</th><th data-vi="Thay đổi">Delta</th></tr></thead><tbody data-report-list="commits" data-total="{len(report.get('findings') or [])}">{"".join(ledger_rows)}</tbody></table>
  </section>
</div>
<script>
{view_locale.SCRIPT}
</script>
</body>
</html>
"""


def _timeline_stages(default_lang: str) -> str:
    stages = [
        {
            "num": "1",
            "name_vi": "1. Khảo Sát & Thiết Kế Test",
            "name_en": "1. Discovery & Design",
            "agent": "live-explorer / test-designer",
            "desc_vi": "Khảo sát DOM/AOM &lt; 200ms (Web UI) song song thiết kế ma trận AI-RBT & xuất Excel (Manual)",
            "desc_en": "Probe DOM/AOM &lt; 200ms (Web UI) & design AI-RBT risk matrices, export Excel",
            "icon": '<svg data-hub-icon="search" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M17 10a7 7 0 1 0-14 0 7 7 0 0 0 14 0M15 15l6 6"/></svg>',
            "badge": "PASS",
        },
        {
            "num": "2",
            "name_vi": "2. Sinh Mã Nguồn Test & API",
            "name_en": "2. Code Synthesis & API",
            "agent": "pom-crafter / api-engineer",
            "desc_vi": "Tạo Page Class chuẩn Clean POM (Web UI) và ma trận OpenAPI & Contract Testing (API)",
            "desc_en": "Synthesize Clean POM Page Classes (Web UI) & OpenAPI matrices with Contract Testing (API)",
            "icon": '<svg data-hub-icon="network" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M9 3h6v5H9zM3 16h6v5H3zM15 16h6v5h-6zM12 8v4m-6 4v-4h12v4"/></svg>',
            "badge": "PASS",
        },
        {
            "num": "3",
            "name_vi": "3. Thực Thi Headless, API & Tải",
            "name_en": "3. Headless Run, API & Load",
            "agent": "test-runner / perf-engineer / api-engineer",
            "desc_vi": "Thực thi test headless qua CLI (E2E Playwright, API Newman & Tải k6/JMeter), tinh lọc log",
            "desc_en": "Headless CLI (E2E, API & k6/JMeter Load), distill logs, isolate failures",
            "icon": '<svg data-hub-icon="bolt" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M14 2 4 14h7l-1 8 10-13h-7z"/></svg>',
            "badge": "PASS",
        },
        {
            "num": "4",
            "name_vi": "4. Tự Động Phục Hồi Lỗi",
            "name_en": "4. Auto-Healing",
            "agent": "failure-analyst",
            "desc_vi": "Kích hoạt khi test fail: tự sửa locator từ bộ nhớ SQLite",
            "desc_en": "Triggered on fail: heal locators via SQLite memory",
            "icon": '<svg data-hub-icon="settings" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 6h5m4 0h9M3 12h11m4 0h3M3 18h3m4 0h11M8 4v4h4V4zM14 10v4h4v-4zM6 16v4h4v-4z"/></svg>',
            "badge": "STANDBY",
        },
        {
            "num": "5",
            "name_vi": "5. Nghiệm Thu Chất Lượng DoD",
            "name_en": "5. Final Acceptance",
            "agent": "quality-gatekeeper",
            "desc_vi": "Vượt qua 10 Cổng Chất Lượng & Độ nhạy đột biến &ge; 80%",
            "desc_en": "10 Quality Gates + Mutation Score &ge; 80%",
            "icon": '<svg data-hub-icon="shield" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 11l3 3 5-5"/></svg>',
            "badge": "PASS",
        },
    ]

    stepper_cards = []
    for s in stages:
        title = s["name_vi"] if default_lang == "vi" else s["name_en"]
        desc = s["desc_vi"] if default_lang == "vi" else s["desc_en"]
        status_cls = "badge-pass" if s["badge"] == "PASS" else "badge-cat"
        stepper_cards.append(f"""
        <div class="fsm-step">
            <div class="fsm-step-header">
                <span class="fsm-step-num">{s['icon']} Stage {s['num']}</span>
                <span class="fsm-step-agent">{s['agent']}</span>
            </div>
            <div class="fsm-step-title">{title}</div>
            <div class="fsm-step-desc">{desc}</div>
            <div style="margin-top: 8px;"><span class="badge {status_cls}">{s['badge']}</span></div>
        </div>
        """)
    return "\n".join(stepper_cards)


def _timeline_steps() -> str:
    steps_data = [
        ("LLM Chat", "badge-llm", "orchestrator", "ingest_requirements &amp; task_decompose", "145ms", "1,420 tok", "SUCCESS", "badge-pass", "gen_ai.system: google | model: gemini-flash | op: chat"),
        ("Test Design", "badge-cat", "test-designer", "rbt-manual-testing &amp; template_excel_exporter.py", "190ms", "0 tok", "15 TCs EXCEL EXPORT", "badge-pass", "tool.name: template_excel_exporter.py | format: xlsx_12_col | p1_count: 4"),
        ("Tool Exec", "badge-tool", "live-explorer", "probe_compact_aom (viewport: 1920x1080)", "84ms", "380 tok", "0.084s &lt; 200ms", "badge-pass", "tool.name: browser_helpers.js#getCompactAOM | hit_rate: 100%"),
        ("Firewall", "badge-cat", "live-explorer", "safety_firewall.py --check-loop", "12ms", "0 tok", "LOOP GUARD PASS", "badge-pass", "tool.name: safety_firewall.py | sliding_window: clean (0 cycles)"),
        ("Tool Exec", "badge-tool", "pom-crafter", "synthesize_page_class (Clean POM)", "210ms", "1,850 tok", "ZERO XPATHS", "badge-pass", "gen_ai.system: google | model: gemini-flash | target: PageClass"),
        ("API Contract", "badge-ver", "api-engineer", "generate_api_matrix.py &amp; newman_analyzer.py", "280ms", "0 tok", "18/18 ENDPOINTS PASS", "badge-pass", "tool.name: api_drift_sentinel.py | drift: 0 | p95_latency: 140ms"),
        ("Test Run", "badge-ver", "test-runner", "dispatch_headless_cli &amp; distill_log", "3,200ms", "120 tok", "PASS (0 Fails)", "badge-pass", "tool.name: distill_log.py | noise_reduction: 95.2%"),
        ("Perf Benchmark", "badge-tool", "perf-engineer", "jtl_analyzer.py &amp; telemetry_correlator.py", "420ms", "0 tok", "P95 320ms (&lt; 500ms)", "badge-pass", "tool.name: jtl_analyzer.py | p95_latency: 320ms | error_rate: 0.0%"),
        ("Memory Cache", "badge-cat", "failure-analyst", "cache_resolver.py fingerprint &amp; lookup", "8ms", "0 tok", "0-TOKEN RESOLVE", "badge-pass", "tool.name: cache_resolver.py | fingerprint: fp_7f2e76cf | hits: 0"),
        ("Gatekeeper", "badge-gate", "quality-gatekeeper", "verify_all.py (10 Gates + MicroMutator)", "1,450ms", "0 tok", "10/10 GATES PASS", "badge-pass", "tool.name: verify_all.py | mutation_score: 91.4% (DoD >= 80%)"),
    ]

    step_rows = []
    for idx, (stype, sbadge, agent, op, dur, tok, status, status_badge, otel) in enumerate(steps_data, 1):
        step_rows.append(f"""
        <tr class="item-row step-row">
            <td class="font-mono text-xs text-slate-400">{idx}</td>
            <td><span class="badge {sbadge}">{stype}</span></td>
            <td class="font-mono font-bold text-indigo-400 text-xs">{agent}</td>
            <td class="font-mono text-cyan-400 text-xs">{op}</td>
            <td class="font-mono text-xs text-slate-300">{dur} &bull; {tok}</td>
            <td><span class="badge {status_badge}">{status}</span></td>
            <td><span class="step-detail-box">{otel}</span></td>
        </tr>
        """)
    return "\n".join(step_rows)


def build_swarm_timeline_html(default_lang: str = "vi") -> str:
    """Builds the 5-Stage Gatekeeper FSM stepper and interactive Step Inspector table."""
    stepper_html = _timeline_stages(default_lang)
    step_rows_html = _timeline_steps()

    th_idx = "#"
    th_span = "Loại Tác Vụ (Span)" if default_lang == "vi" else "Span Type"
    th_agent = "Agent / Vai Trò" if default_lang == "vi" else "Subagent / Role"
    th_op = "Thao Tác Thực Thi" if default_lang == "vi" else "Operation / Tool"
    th_metrics = "Thời Lượng & Token" if default_lang == "vi" else "Duration & Tokens"
    th_status = "Trạng Thái" if default_lang == "vi" else "Status"
    th_details = "Chi Tiết Kỹ Thuật (OTel & AST)" if default_lang == "vi" else "OTel & AST Details"
    placeholder = "Tìm kiếm bước thực thi theo vai trò, lệnh hoặc trạng thái..." if default_lang == "vi" else "Search execution steps by agent, tool, or status..."

    return f"""
    <div class="fsm-stepper">
        {stepper_html}
    </div>
    <div class="table-container">
        <div class="table-toolbar">
            <input type="text" id="stepSearch" class="search-input" data-i18n-placeholder="search_step_placeholder" placeholder="{placeholder}">
        </div>
        <table>
            <thead>
                <tr>
                    <th style="width: 40px;" data-i18n="th_step_idx">{th_idx}</th>
                    <th style="width: 130px;" data-i18n="th_step_span">{th_span}</th>
                    <th style="width: 160px;" data-i18n="th_step_agent">{th_agent}</th>
                    <th style="width: 300px;" data-i18n="th_step_op">{th_op}</th>
                    <th style="width: 160px;" data-i18n="th_step_metrics">{th_metrics}</th>
                    <th style="width: 170px;" data-i18n="th_step_status">{th_status}</th>
                    <th data-i18n="th_step_details">{th_details}</th>
                </tr>
            </thead>
            <tbody id="stepTableBody" data-report-list="step" data-search="stepSearch">
                {step_rows_html}
            </tbody>
        </table>
    </div>
    """



# ==============================================================================
# DECOMPOSED DASHBOARD HTML RENDERING SUBSYSTEM
# ==============================================================================

_HUB_CSS = """/* hub:start */
/* Synapse Hub by Thế Vị (@TeeVee98) | MIT */
:root {
  --hub-sans: -apple-system,BlinkMacSystemFont,"Segoe UI",system-ui,sans-serif;
  --hub-mono: ui-monospace,SFMono-Regular,Consolas,monospace;
  --hub-radius: 12px; --hub-control: 8px; --hub-gap: 12px; --hub-speed: 140ms;
  --hub-bg: #080D17; --hub-panel: #101D30; --hub-rail: #0A1220; --hub-card: #142336;
  --hub-text: #F8FBFF; --hub-muted: #A1B1C9; --hub-line: #2F435A; --hub-border: #678DB2;
  --hub-brand: #51F0CE; --hub-on-brand: #04201C; --hub-code: #9EDFFF;
  --hub-pass: #64E59A; --hub-fail: #FF91A0; --hub-warn: #FFD16B;
  --hub-active: #84C4FF; --hub-ai: #CBB5FF; --hub-sim: #A1B1C9;
  --hub-fail-bg: #351A29; --hub-warn-bg: #2E2415; --hub-pass-bg: #10352C;
}
svg[data-hub-icon] {
  width: 1.125em; height: 1.125em; display: inline-block; flex: none;
  vertical-align: -.18em; fill: none; stroke: currentColor; stroke-width: 1.75;
  stroke-linecap: round; stroke-linejoin: round; pointer-events: none;
}
/* hub:end */"""

_DASHBOARD_CSS = """
        :focus-visible { outline: 2px solid var(--hub-brand); outline-offset: 3px; }
        button, input, select { font-family: inherit; }
        body { font-variant-numeric: tabular-nums; }
        pre, code { font-family: var(--hub-mono); }
        @media (prefers-reduced-motion: reduce) {
            *, *::before, *::after { animation: none !important; transition: none !important; scroll-behavior: auto !important; }
        }


        :root {
            --bg-primary: var(--hub-bg);
            --bg-secondary: var(--hub-panel);
            --bg-card: var(--hub-card);
            --bg-hover: #1A3045;
            --border-color: var(--hub-line);
            --text-primary: var(--hub-text);
            --text-secondary: var(--hub-muted);
            --text-muted: var(--hub-muted);
            --accent-cyan: var(--hub-brand);
            --accent-indigo: var(--hub-active);
            --accent-emerald: var(--hub-pass);
            --accent-amber: var(--hub-warn);
            --accent-rose: var(--hub-fail);
            --font-sans: var(--hub-sans);
            --font-mono: var(--hub-mono);
        }
        * { margin: 0; padding: 0; box-sizing: border-box; }
        @keyframes fadeInUp {
            from { opacity: 0; transform: translateY(16px); }
            to { opacity: 1; transform: translateY(0); }
        }
        @keyframes pulseGlow {
            0%, 100% { box-shadow: 0 4px 14px rgba(99, 102, 241, 0.35); }
            50% { box-shadow: 0 4px 24px rgba(6, 182, 212, 0.55); }
        }
        body {
            background-color: var(--bg-primary);
            color: var(--text-primary);
            font-family: var(--font-sans);
            padding: 32px 24px;
            min-height: 100vh;
            line-height: 1.5;
        }
        .container { max-width: 1320px; margin: 0 auto; animation: fadeInUp 0.4s ease-out; }
        header {
            display: flex; justify-content: space-between; align-items: center;
            border-bottom: 1px solid var(--border-color); padding-bottom: 24px; margin-bottom: 24px;
            flex-wrap: wrap; gap: 16px;
        }
        .brand-box { display: flex; align-items: center; gap: 14px; }
        .brand-box img { flex-shrink: 0; }
        .brand-title h1 { font-size: 20px; font-weight: 800; color: var(--hub-text); letter-spacing: -0.02em; }
        .brand-title p { font-size: 13px; color: var(--text-secondary); margin-top: 2px; }
        .header-meta { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
        .header-meta div.meta-pill { padding: 0 5px; background: none; border: none; font-size: 12px; }
        .header-meta a.meta-pill { display: inline-flex; align-items: center; gap: 6px; }
        .report-fold { border: 1px solid var(--hub-line); background: var(--hub-panel); border-radius: var(--hub-radius); margin: 20px 0; }
        .report-fold summary { cursor: pointer; padding: 16px 18px; font-size: 15px; font-weight: 650; line-height: 1.6; }
        .report-fold summary::marker { color: var(--hub-brand); }
        .report-fold summary svg { margin-inline: 8px; color: var(--hub-active); }
        .report-fold summary .section-badge { display: inline-block; margin-left: 10px; }
        .report-fold[open] summary { border-bottom: 1px solid var(--hub-line); margin-bottom: 16px; }
        .report-fold > div { margin-inline: 16px; }
        .report-fold .table-container { width: auto; }
        .report-fold .gate-card { background: var(--hub-rail); }
        .report-fold .gates-grid { grid-template-columns: repeat(auto-fit,minmax(min(270px,100%),1fr)); }
        @media print { .report-fold::details-content { content-visibility: visible; } }

        .meta-pill {
            background: var(--bg-secondary); border: 1px solid var(--border-color);
            padding: 6px 12px; border-radius: var(--hub-control); font-size: 12px; color: var(--text-secondary);
        }
        .meta-pill strong { color: var(--text-primary); }
        .lang-switch { display: inline-flex; background: var(--bg-card); border: 1px solid var(--border-color); border-radius: var(--hub-control); padding: 2px; }
        .lang-btn {
            background: transparent; border: none; color: var(--text-secondary); font-size: 12px;
            font-weight: 700; padding: 4px 10px; border-radius: 6px; cursor: pointer; transition: all 0.2s ease;
        }
        .lang-btn.active { background: var(--hub-brand); color: var(--hub-on-brand); }

        .execution-banner {
            display: flex; justify-content: space-between; align-items: center;
            border-radius: var(--hub-radius); padding: 16px 20px; margin-bottom: 24px;
            border: 1px solid; flex-wrap: wrap; gap: 16px;
        }
        .exec-left { display: flex; align-items: center; gap: 14px; }
        .exec-badge { font-size: 12px; font-weight: 800; padding: 4px 10px; border-radius: 6px; }
        .exec-stats { display: flex; gap: 16px; }
        .exec-stat { font-size: 12px; color: var(--text-secondary); }
        .exec-stat strong { color: var(--hub-text); font-size: 14px; }

        .kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 16px; margin-bottom: 24px; }
        @media (min-width: 1000px) { .kpi-grid { grid-template-columns: repeat(5, minmax(0, 1fr)); } }
        @media (max-width: 999px) {
            .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--hub-gap); }
            .kpi-grid .kpi-card { padding: 14px; overflow-wrap: anywhere; }
            .kpi-card:last-child { grid-column: 1/-1; }
        }
        .kpi-card {
            background: var(--bg-card); border: 1px solid var(--border-color);
            border-radius: var(--hub-radius); padding: 20px; display: flex; flex-direction: column; justify-content: space-between;
        }
        .kpi-label { font-size: 12px; font-weight: 700; color: var(--text-muted); text-transform: uppercase; letter-spacing: 0.05em; }
        .kpi-value { font-size: 32px; font-weight: 800; margin: 8px 0; font-family: var(--font-mono); }
        .kpi-subtext { font-size: 12px; color: var(--text-secondary); }

        .section-header { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; justify-content: space-between; margin: 32px 0 16px 0; }
        .section-header h2 { font-size: 16px; font-weight: 800; color: var(--hub-text); display: flex; align-items: center; gap: 8px; }
        .section-badge { background: var(--bg-card); border: 1px solid var(--border-color); color: var(--text-secondary); font-size: 12px; padding: 3px 8px; border-radius: 6px; font-weight: 600; }

        .gates-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 14px; margin-bottom: 24px; }
        .gate-card {
            background: var(--bg-secondary); border: 1px solid var(--border-color);
            border-radius: 10px; padding: 16px; transition: transform 0.15s ease, border-color 0.15s ease;
        }
        .gate-card:hover { transform: translateY(-2px); border-color: var(--accent-cyan); }
        .gate-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
        .gate-id { font-family: var(--font-mono); font-size: 12px; font-weight: 800; color: var(--accent-cyan); }
        .gate-title { font-size: 14px; font-weight: 700; color: var(--hub-text); margin-bottom: 4px; }
        .gate-desc { font-size: 12px; color: var(--text-secondary); line-height: 1.4; }

        .split-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 24px; }
        @media (max-width: 900px) { .split-grid { grid-template-columns: 1fr; } }
        .panel, .sec-card { background: var(--bg-card); border: 1px solid var(--border-color); border-radius: var(--hub-radius); padding: 20px; }
        .metric-row { display: flex; justify-content: space-between; align-items: center; padding: 10px 0; border-bottom: 1px solid rgba(255, 255, 255, 0.05); font-size: 13px; }
        .metric-row:last-child { border-bottom: none; }
        .metric-label { color: var(--text-secondary); }
        .metric-val { font-weight: 700; font-family: var(--font-mono); }

        .suites-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(320px, 100%), 1fr)); gap: 14px; margin-bottom: 24px; }
        .suite-category-card { background: var(--bg-secondary); border: 1px solid var(--border-color); border-radius: 10px; padding: 16px; }
        .suite-cat-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
        .suite-cat-title { font-weight: 700; font-size: 14px; color: var(--hub-text); text-transform: capitalize; }
        .suite-pills { display: flex; flex-wrap: wrap; gap: 6px; }
        .suite-pill { background: var(--bg-card); border: 1px solid var(--border-color); font-size: 12px; font-family: var(--font-mono); color: var(--text-secondary); padding: 3px 8px; border-radius: 6px; }

        .table-container, .skills-container {
            background: var(--bg-card); border: 1px solid var(--border-color);
            border-radius: var(--hub-radius); padding: 16px; margin-bottom: 24px; overflow-x: auto;
        }
        .table-toolbar, .skills-toolbar { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; flex-wrap: wrap; gap: 12px; }
        .search-input {
            background: var(--bg-primary); border: 1px solid var(--border-color);
            color: #ffffff; padding: 8px 14px; border-radius: var(--hub-control); font-size: 13px;
            width: 280px; outline: none;
        }
        .search-input:focus { border-color: var(--accent-cyan); }
        table { width: 100%; border-collapse: collapse; font-size: 13px; text-align: left; }
        th {
            color: var(--text-muted); font-size: 12px; text-transform: uppercase;
            font-weight: 700; padding: 12px 14px; border-bottom: 2px solid var(--border-color);
        }
        td { padding: 12px 14px; border-bottom: 1px solid rgba(255, 255, 255, 0.05); vertical-align: middle; }
        tr:hover td { background: var(--bg-hover); }

        .badge { display: inline-block; padding: 3px 8px; border-radius: 6px; font-size: 12px; font-weight: 700; }
        .badge-neutral { background: var(--hub-rail); color: var(--hub-muted); border: 1px solid var(--hub-line); }
        .badge-pass { background: rgba(100, 229, 154, 0.16); color: var(--accent-emerald); border: 1px solid rgba(100, 229, 154, 0.35); }
        .badge-fail { background: rgba(255, 145, 160, 0.16); color: var(--accent-rose); border: 1px solid rgba(255, 145, 160, 0.35); }
        .badge-cat { background: rgba(93, 158, 255, 0.16); color: var(--hub-active); border: 1px solid rgba(132, 196, 255, 0.35); }
        .badge-ver { background: rgba(145, 178, 218, 0.14); color: #C4D4EC; font-family: var(--font-mono); }

        .filter-buttons { display: flex; gap: 8px; flex-wrap: wrap; }
        .filter-btn {
            background: var(--bg-primary); border: 1px solid var(--border-color);
            color: var(--text-secondary); padding: 6px 12px; border-radius: var(--hub-control);
            font-size: 12px; font-weight: 600; cursor: pointer; transition: all 0.2s ease;
        }
        .filter-btn:hover { border-color: var(--accent-cyan); color: var(--hub-text); }
        .filter-btn.active { background: var(--hub-brand); border-color: var(--hub-brand); color: var(--hub-on-brand); }

        /* FSM Swarm Stepper & Step Inspector */
        .fsm-stepper { display: flex; gap: 12px; margin-bottom: 20px; overflow-x: auto; padding-bottom: 8px; }
        .fsm-step {
            flex: 1; min-width: 170px; background: var(--bg-secondary); border: 1px solid var(--border-color);
            border-radius: 10px; padding: 12px; position: relative; transition: all 0.2s ease;
        }
        .fsm-step:hover { border-color: var(--accent-cyan); transform: translateY(-2px); }
        .fsm-step-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; }
        .fsm-step-num { font-size: 12px; font-weight: 800; color: var(--accent-cyan); font-family: var(--font-mono); }
        .fsm-step-agent { font-size: 10px; background: rgba(93, 158, 255, 0.16); color: var(--hub-active); padding: 2px 6px; border-radius: 4px; font-family: var(--font-mono); }
        .fsm-step-title { font-size: 13px; font-weight: 700; color: var(--hub-text); margin-bottom: 4px; }
        .fsm-step-desc { font-size: 12px; color: var(--text-secondary); line-height: 1.3; }

        .badge-llm { background: rgba(168, 139, 255, 0.18); color: var(--hub-ai); border: 1px solid rgba(168, 139, 255, 0.35); }
        .badge-tool { background: rgba(81, 240, 206, 0.14); color: var(--accent-cyan); border: 1px solid rgba(128, 185, 191, 0.35); }
        .badge-gate { background: rgba(100, 229, 154, 0.16); color: var(--accent-emerald); border: 1px solid rgba(100, 229, 154, 0.35); }
        .step-detail-box { font-family: var(--font-mono); font-size: 12px; color: var(--hub-code); background: var(--hub-rail); padding: 4px 8px; border-radius: 4px; display: inline-block; }

        footer { text-align: center; font-size: 12px; color: var(--text-muted); padding-top: 24px; border-top: 1px solid var(--border-color); }
        footer a { color: var(--accent-cyan); text-decoration: none; }
        footer a:hover { text-decoration: underline; }
"""
DASHBOARD_COMMON_CSS = _HUB_CSS + _DASHBOARD_CSS


def _render_gates_cards(gates: List[Dict[str, str]], default_lang: str) -> str:
    """Renders Quality Gate status cards."""
    cards = []
    for i, g in enumerate(gates):
        name_initial = g["name_vi"] if default_lang == "vi" else g["name_en"]
        desc_initial = g["desc_vi"] if default_lang == "vi" else g["desc_en"]
        cards.append(f"""
        <div class="gate-card">
            <div class="gate-header">
                <span class="gate-id" data-i18n="gate_{i}_label">{g['id']}</span>
                <span class="badge badge-neutral">{g['status']}</span>
            </div>
            <div class="gate-title" data-i18n="gate_{i}_name">{name_initial}</div>
            <div class="gate-desc" data-i18n="gate_{i}_desc">{desc_initial}</div>
        </div>
        """)
    return "\n".join(cards)


def _inject_gate_translations(trans_vi: Dict[str, str], trans_en: Dict[str, str], gates: List[Dict[str, str]]) -> None:
    """Injects dynamic gate name and description entries into translation maps."""
    for i, g in enumerate(gates):
        trans_vi[f"gate_{i}_label"] = f"Cổng {i + 1}"
        trans_en[f"gate_{i}_label"] = g["id"]
        trans_vi[f"gate_{i}_name"] = g["name_vi"]
        trans_en[f"gate_{i}_name"] = g["name_en"]
        trans_vi[f"gate_{i}_desc"] = g["desc_vi"]
        trans_en[f"gate_{i}_desc"] = g["desc_en"]


def _render_html_page_wrapper(
    title: str,
    default_lang: str,
    content_html: str,
    translations_vi: Dict[str, str],
    translations_en: Dict[str, str],
    extra_js: str = "",
) -> str:
    """Renders complete HTML5 page shell with common styles and interactive bilingual script."""
    translations_json = f"const translations = {{ vi: {json.dumps(translations_vi, ensure_ascii=False)}, en: {json.dumps(translations_en, ensure_ascii=False)} }};"

    return f"""<!DOCTYPE html>
<html lang="{default_lang}">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title}</title>
    <style>
{DASHBOARD_COMMON_CSS}
{view_locale.PAGE_STYLE}
    </style>
</head>
<body>
    <div class="container">
{content_html}
    </div>

    <script>
        {translations_json}

        let currentLang = "{default_lang}";

        function setLanguage(lang, remember=true) {{
            if (lang !== "vi" && lang !== "en") return;
            currentLang = lang;
            if (remember) try {{
                localStorage.setItem("synapse_ui_lang",lang);
            }} catch(error) {{ console.debug(error.name); }}
            for(const code of ["vi","en"]){{
                document.getElementById("btn-"+code)?.setAttribute("aria-pressed",String(code===lang));
            }}
            document.querySelectorAll("[data-i18n]").forEach(el => {{
                const key = el.getAttribute("data-i18n");
                if (translations[lang] && translations[lang][key] !== undefined) {{
                    el.innerHTML = translations[lang][key];
                }}
            }});
            document.querySelectorAll("[data-i18n-placeholder]").forEach(el => {{
                const key = el.getAttribute("data-i18n-placeholder");
                if (translations[lang] && translations[lang][key] !== undefined) {{
                    el.placeholder = translations[lang][key];
                }}
            }});
            const btnVi = document.getElementById("btn-vi");
            const btnEn = document.getElementById("btn-en");
            if (btnVi && btnEn) {{
                btnVi.classList.toggle("active", lang === "vi");
                btnEn.classList.toggle("active", lang === "en");
            }}
            document.documentElement.lang = lang;
            document.dispatchEvent(new Event("hub-language"));
        }}

        {view_locale.PAGE_SCRIPT}
        {extra_js}

        window.addEventListener("DOMContentLoaded", () => {{
            let saved = new URLSearchParams(location.search).get("lang");
            if (!["vi","en"].includes(saved)) try {{
                saved = localStorage.getItem("synapse_ui_lang");
            }} catch(error) {{ console.debug(error.name); }}
            setLanguage(["vi","en"].includes(saved)?saved:document.documentElement.lang,false);
        }});
    </script>
</body>
</html>
"""


def _get_target_gates() -> List[Dict[str, str]]:
    """Returns the 10 Quality Gates for a Target Project."""
    return [
        {
            "id": "Gate 1",
            "name_vi": "Mã Hóa 100% UTF-8 No BOM",
            "name_en": "UTF-8 No BOM",
            "desc_vi": "100% UTF-8 No BOM trên toàn bộ kịch bản test và cấu hình dự án",
            "desc_en": "100% UTF-8 No BOM across all project test scripts and configs",
            "status": "UNVERIFIED",
        },
        {
            "id": "Gate 2",
            "name_vi": "Đường Dẫn Linh Hoạt (Path Portability)",
            "name_en": "Path Portability",
            "desc_vi": "Không gắn cứng đường dẫn máy tính cá nhân tuyệt đối, chạy mượt trên mọi môi trường",
            "desc_en": "Zero machine-specific absolute paths in project test sources",
            "status": "UNVERIFIED",
        },
        {
            "id": "Gate 3",
            "name_vi": "Kiến Trúc Clean POM (Flat Architecture)",
            "name_en": "Clean POM & Flat Architecture",
            "desc_vi": "Không chứa XPath/CSS thô hay findTestObject trong test script (đóng gói trong Page)",
            "desc_en": "Zero raw XPaths or findTestObject in test scripts (Encapsulated in Pages)",
            "status": "UNVERIFIED",
        },
        {
            "id": "Gate 4",
            "name_vi": "Chống Lệch Tài Liệu AI (Anti-Drift)",
            "name_en": "AI Docs Anti-Drift",
            "desc_vi": "Đảm bảo không phát sinh PageClass hoặc Test Suite sai lệch trong tài liệu hướng dẫn PROJECT_AI_GUIDE.md",
            "desc_en": "Zero hallucinated PageClasses or test suites in PROJECT_AI_GUIDE.md",
            "status": "UNVERIFIED",
        },
        {
            "id": "Gate 5",
            "name_vi": "Chặn File Rác & File Tạm (Temp Blacklist)",
            "name_en": "Temporary File Blacklist",
            "desc_vi": "Không để rò rỉ file build tạm (*.tmp, memory dump, cache thừa) làm bẩn workspace",
            "desc_en": "Zero temporary batch dump or debug files on disk",
            "status": "UNVERIFIED",
        },
        {
            "id": "Gate 6",
            "name_vi": "Bảo Vệ Bí Mật & Mật Khẩu (Security)",
            "name_en": "Credential Security",
            "desc_vi": "Tuyệt đối không lưu mật khẩu hay token bảo mật dạng văn bản thô trong mã kiểm thử",
            "desc_en": "Zero hardcoded plaintext passwords in profiles or scripts",
            "status": "UNVERIFIED",
        },
        {
            "id": "Gate 7",
            "name_vi": "Quét Lỗi Tĩnh & Bắt Test Pass Ảo",
            "name_en": "Static Defect Sentinel",
            "desc_vi": "Tự động phát hiện test thiếu assertion, sleep cố định và try-catch bỏ qua ngoại lệ ngầm",
            "desc_en": "Meta Infer-style heuristic & AST scan: zero empty catches, static sleeps, or fake passes",
            "status": "UNVERIFIED",
        },
        {
            "id": "Gate 8",
            "name_vi": "Đo Độ Nhạy Assert (Micro-Mutation)",
            "name_en": "Syntactic Micro-Mutation",
            "desc_vi": "Đảm bảo các câu lệnh assert bắt được lỗi thật khi code bị biến đổi (Yêu cầu điểm >= 80%)",
            "desc_en": "Active AST mutant injection: mutation score >= 80%",
            "status": "UNVERIFIED",
        },
        {
            "id": "Gate 9",
            "name_vi": "Điều Phối Kỹ Năng & Ngăn Xung Đột",
            "name_en": "Skill Routing & Collision Guard",
            "desc_vi": "Kiểm tra độ tương đồng ngữ nghĩa và trigger activation giữa các skill, chặn xung đột trùng lặp",
            "desc_en": "Audits semantic descriptions and activation triggers; zero ambiguous dispatch collisions",
            "status": "UNVERIFIED",
        },
        {
            "id": "Gate 10",
            "name_vi": "Kiểm Soát Hiệu Năng & SLA (Performance)",
            "name_en": "Performance & SLA Sentinel",
            "desc_vi": "Kiểm tra độ trễ P95 <= 500ms, P99 <= 1000ms và tỷ lệ lỗi <= 1.0% từ k6, JMeter hoặc Playwright CWV",
            "desc_en": "Validates P95 <= 500ms, P99 <= 1000ms, and error rate <= 1.0% across k6, JMeter, Playwright CWV",
            "status": "UNVERIFIED",
        },
    ]


def _execution_labels(execution: Optional[Dict[str, Any]], stack: Dict[str, str], vi: bool) -> Dict[str, str]:
    """Build the same labels for initial rendering and in-place language changes."""
    stage = execution_stage(execution)
    next_step = {
        "first": ("After your first run, refresh the dashboard and check the suite name and time.",
                  "Sau lượt chạy đầu, cập nhật bảng điều khiển rồi kiểm tra tên bộ kiểm thử và thời gian."),
        "failed": ("Open the report, inspect the first error and rerun that case after fixing it.",
                   "Mở báo cáo, xem lỗi đầu tiên rồi chạy lại ca đó sau khi sửa."),
        "partial": ("Check skipped cases and missing results before closing this run.",
                    "Kiểm tra các ca bị bỏ qua và kết quả còn thiếu trước khi kết thúc lượt chạy."),
        "complete": ("Archive this report with the tested build for comparison next time.",
                     "Lưu báo cáo cùng bản dựng đã kiểm thử để đối chiếu ở lượt sau."),
    }[stage][int(vi)]
    if execution is None or stage == "first":
        command = stack.get("run_cmd")
        if not command or command in ("Unknown", "—"):
            return {
                "exec_next": next_step,
                "exec_ready_badge": "CHƯA CHẠY" if vi else "NOT RUN",
                "exec_ready_title": "Chưa có kết quả kiểm thử" if vi else "No test results yet",
                "exec_ready_desc": "Thiết lập lệnh chạy cho dự án." if vi else "Configure a test command for this project.",
            }
        return {
            "exec_next": next_step,
            "exec_ready_badge": "SẴN SÀNG" if vi else "READY",
            "exec_ready_title": "Chạy bộ kiểm thử" if vi else "Run the test suite",
            "exec_ready_desc": ("Lệnh chạy" if vi else "Command") + f" · <code>{command}</code>",
        }
    failed = execution.get("failures", 0) + execution.get("errors", 0)
    passed = stage == "complete"
    status = "CHƯA ĐỦ DỮ LIỆU" if vi else "INCOMPLETE"
    if passed:
        status = "100% ĐẠT" if vi else "100% PASSED"
    elif failed:
        status = f"{failed} LỖI" if vi else f"{failed} FAILED"
    suite = html_lib.escape(str(execution.get("suite_name") or "—"))
    path = html_lib.escape(str(execution.get("report_path") or "—"))
    timestamp = html_lib.escape(str(execution.get("timestamp") or "—"))
    return {
        "exec_next": next_step,
        "exec_status_label": status,
        "exec_title": ("Bộ kiểm thử gần nhất" if vi else "Latest suite") + f" · {suite}",
        "exec_meta": ("Báo cáo" if vi else "Report") + f" · <code>{path}</code> · {timestamp}",
        "exec_lbl_total": "Tổng số" if vi else "Total",
        "exec_lbl_passed": "Đạt" if vi else "Passed",
        "exec_lbl_failed": "Lỗi" if vi else "Failed",
        "exec_lbl_skipped": "Bỏ qua" if vi else "Skipped",
        "exec_lbl_time": "Thời gian" if vi else "Duration",
    }


def _build_target_exec_banner(execution: Optional[Dict[str, Any]], stack_info: Dict[str, str], default_lang: str) -> str:
    """Builds the execution status banner for Target Project."""
    labels = _execution_labels(execution, stack_info, default_lang == "vi")
    stage = execution_stage(execution)
    if stage != "first" and execution:
        failed = execution.get("failures", 0) + execution.get("errors", 0)
        is_pass = stage == "complete"
        status_badge_class = "badge-pass" if is_pass else ("badge-fail" if failed else "badge-neutral")
        bg_color = "var(--hub-pass-bg)" if is_pass else ("var(--hub-fail-bg)" if failed else "var(--hub-card)")
        border_color = "var(--hub-pass)" if is_pass else ("var(--hub-fail)" if failed else "var(--hub-line)")

        return f"""
        <div class="execution-banner" style="background: {bg_color}; border-color: {border_color};">
            <div class="exec-left">
                <div class="exec-badge {status_badge_class}" data-i18n="exec_status_label">{labels['exec_status_label']}</div>
                <div>
                    <h3 style="font-size: 15px; font-weight: 700; color: #ffffff;" data-i18n="exec_title">{labels['exec_title']}</h3>
                    <p style="font-size: 12px; color: var(--text-secondary); margin-top: 2px;" data-i18n="exec_meta">{labels['exec_meta']}</p>
                    <p style="font-size:13px;margin-top:6px" data-i18n="exec_next">{labels['exec_next']}</p>
                </div>
            </div>
            <div class="exec-stats">
                <div class="exec-stat"><span data-i18n="exec_lbl_total">{labels['exec_lbl_total']}</span> <strong>{execution.get('total', 0)}</strong></div>
                <div class="exec-stat"><span data-i18n="exec_lbl_passed" style="color: var(--accent-emerald);">{labels['exec_lbl_passed']}</span> <strong>{execution.get('passed', 0)}</strong></div>
                <div class="exec-stat"><span data-i18n="exec_lbl_failed" style="color: var(--accent-rose);">{labels['exec_lbl_failed']}</span> <strong>{execution.get('failures', 0) + execution.get('errors', 0)}</strong></div>
                <div class="exec-stat"><span data-i18n="exec_lbl_skipped" style="color: var(--accent-amber);">{labels['exec_lbl_skipped']}</span> <strong>{execution.get('skipped', 0)}</strong></div>
                <div class="exec-stat"><span data-i18n="exec_lbl_time">{labels['exec_lbl_time']}</span> <strong>{execution.get('time_sec', 0.0):.2f}s</strong></div>
            </div>
        </div>
        """
    else:
        return f"""
        <div class="execution-banner" style="background: rgba(99, 102, 241, 0.08); border-color: rgba(99, 102, 241, 0.25);">
            <div class="exec-left">
                <div class="exec-badge badge-cat" data-i18n="exec_ready_badge">{labels['exec_ready_badge']}</div>
                <div>
                    <h3 style="font-size: 15px; font-weight: 700; color: #ffffff;" data-i18n="exec_ready_title">{labels['exec_ready_title']}</h3>
                    <p style="font-size: 12px; color: var(--text-secondary); margin-top: 2px;" data-i18n="exec_ready_desc">{labels['exec_ready_desc']}</p>
                    <p style="font-size:13px;margin-top:6px" data-i18n="exec_next">{labels['exec_next']}</p>
                </div>
            </div>
        </div>
        """


def _build_target_suites_cards(assets: Dict[str, Any], default_lang: str) -> str:
    """Builds test suite category cards."""
    suites_by_cat: Dict[str, List[str]] = {}
    for s in assets.get("suites", []):
        cat = s.get("category", "General") if isinstance(s, dict) else "General"
        sname = s.get("name", str(s)) if isinstance(s, dict) else str(s)
        if cat not in suites_by_cat:
            suites_by_cat[cat] = []
        suites_by_cat[cat].append(sname)

    suites_cards_html = []
    if suites_by_cat:
        for cat_name, s_names in suites_by_cat.items():
            pills = "".join([f'<span class="suite-pill">{sn}</span>' for sn in s_names])
            suites_cards_html.append(f"""
            <div class="suite-category-card">
                <div class="suite-cat-header">
                    <span class="suite-cat-title">{cat_name.replace('_', ' ')}</span>
                    <span class="badge badge-ver">{len(s_names)} suites</span>
                </div>
                <div class="suite-pills">
                    {pills}
                </div>
            </div>
            """)
    else:
        empty_suites_vi = "ℹCác bộ test theo module sẽ được tự động khám phá trong thư mục Test Suites."
        empty_suites_en = "ℹModular Test Suites will be discovered in Test Suites/ directory."
        suites_cards_html.append(f"""
        <div class="suite-category-card" style="grid-column: 1 / -1; text-align: center; color: var(--text-muted); padding: 20px;" data-i18n="empty_suites_text">
            {empty_suites_vi if default_lang == 'vi' else empty_suites_en}
        </div>
        """)
    return "\n".join(suites_cards_html)


def _build_target_tables(assets: Dict[str, Any], stack_info: Dict[str, str], default_lang: str) -> Tuple[str, str]:
    """Builds HTML table rows for Page Classes and Test Scripts."""
    # Page Classes Table Rows
    classes_rows_html = []
    if assets.get("classes"):
        for c in assets["classes"][:100]:
            methods = c.get("methods", [])
            methods_str = ", ".join(methods[:5])
            if len(methods) > 5:
                methods_str += f" ... (+{len(methods) - 5} more)"
            classes_rows_html.append(f"""
            <tr class="item-row pom-row">
                <td class="font-mono font-bold text-indigo-400">{c['name']}</td>
                <td class="text-slate-300 font-mono text-xs">{c['file'] or stack_info['page_dir']}</td>
                <td><span class="badge badge-cat">{c.get('extends', 'BasePage')}</span></td>
                <td><span class="badge badge-ver">{len(methods)} methods</span></td>
                <td class="text-slate-400 text-xs font-mono">{methods_str}</td>
            </tr>
            """)
    else:
        empty_pom_vi = "ℹChưa có Page Class nào được lập chỉ mục. Chạy <code>npx @teevee98/synapse-hub analyze</code> trong dự án để tạo bản đồ AST repo."
        empty_pom_en = "ℹNo Page Classes indexed yet. Run <code>npx @teevee98/synapse-hub analyze</code> inside project to generate AST repo map."
        classes_rows_html.append(f"""
        <tr>
            <td colspan="5" style="text-align:center; padding: 24px; color: var(--text-muted);" data-i18n="empty_pom_table">
                {empty_pom_vi if default_lang == 'vi' else empty_pom_en}
            </td>
        </tr>
        """)
    classes_table_body = "\n".join(classes_rows_html)

    # Test Scripts Table Rows
    test_rows_html = []
    test_files = assets.get("test_files", [])
    badge_compliant_vi = "Indexed"
    badge_compliant_en = "Indexed"
    initial_badge_compliant = badge_compliant_vi if default_lang == "vi" else badge_compliant_en

    if test_files:
        for t in test_files[:200]:
            t_cat = t.get("category", "Core")
            test_rows_html.append(f"""
            <tr class="item-row test-row">
                <td class="font-mono font-bold text-cyan-400">{t['name']}</td>
                <td class="text-slate-300 text-xs">{t_cat}</td>
                <td class="text-slate-400 font-mono text-xs">{t['rel_path']}</td>
                <td><span class="badge badge-ver">{t['type']}</span></td>
                <td><span class="badge badge-neutral" data-i18n="badge_compliant">{initial_badge_compliant}</span></td>
            </tr>
            """)
    else:
        empty_tc_vi = "ℹChưa tìm thấy kịch bản kiểm thử tự động trong các thư mục ứng viên."
        empty_tc_en = "ℹNo automated test scripts discovered in candidate directories."
        test_rows_html.append(f"""
        <tr>
            <td colspan="5" style="text-align:center; padding: 24px; color: var(--text-muted);" data-i18n="empty_tc_table">
                {empty_tc_vi if default_lang == 'vi' else empty_tc_en}
            </td>
        </tr>
        """)
    test_table_body = "\n".join(test_rows_html)

    return classes_table_body, test_table_body


def _target_labels_vi(
    project_name: str,
    stack_info: Dict[str, str],
    assets: Dict[str, Any],
    execution: Optional[Dict[str, Any]],
    now_str: str,
) -> Dict[str, str]:
    """Builds comprehensive bilingual dictionaries for Target Project Dashboard."""
    return {
        "header_title": f"{project_name} &bull; Tổng quan chất lượng",
        "header_subtitle": f"Kiểm thử tự động &bull; {stack_info['framework']}",
        "nav_welcome": "Giới thiệu",
        "meta_mode": "Chế độ: <strong>DỰ ÁN MỤC TIÊU</strong>",
        "meta_tech": f"Công nghệ: <strong>{stack_info['language']}</strong>",
        "meta_gen": f"Khởi tạo: <strong>{now_str}</strong>",
        "meta_status": "Danh mục kiểm tra",

        "kpi_dod_lbl": "10 cổng kiểm tra",
        "kpi_dod_sub": "Cổng đã cấu hình",
        "kpi_pom_lbl": "Lớp trang và POM",
        "kpi_pom_sub": f"{assets['methods_count']} phương thức",
        "kpi_tc_lbl": "Ca kiểm thử tự động",
        "kpi_tc_sub": f"{assets['suites_count']} bộ kiểm thử",
        "kpi_passrate_lbl": "Tỷ lệ đạt gần nhất",
        "kpi_passrate_sub": f"{execution.get('passed', 0)}/{execution.get('total', 0)} ca đạt" if (execution and execution.get('available')) else "Chưa có lần chạy",
        "kpi_clean_lbl": "Tuân thủ POM",
        "kpi_clean_sub": "Chưa có kết quả",

        "sec_gates_title": "Danh mục kiểm tra",
        "sec_gates_badge": "10 quy tắc",
        "badge_pass": "PASS",

        "sec_arch_title": "Cấu trúc kiểm thử",
        "arch_framework_lbl": "Công cụ",
        "arch_lang_lbl": "Ngôn ngữ",
        "arch_page_lbl": "Thư mục POM",
        "arch_test_lbl": "Thư mục kiểm thử",
        "arch_cmd_lbl": "Lệnh chạy",

        "sec_intel_title": "Tài liệu dự án",
        "sec_intel_badge": "Trên máy",
        "intel_health_lbl": "Chất lượng mã",
        "intel_repo_lbl": "Bản đồ mã nguồn",
        "intel_guide_lbl": "Hướng dẫn dự án",
        "intel_swarm_lbl": "Cấu hình AI",
        "intel_skills_lbl": "Kỹ năng AI",

        "sec_suites_title": f"Danh Mục Bộ Kiểm Thử ({assets['suites_count']} Bộ)",
        "sec_suites_badge": "Thực Thi Theo Module",
        "empty_suites_text": "ℹCác bộ test theo module sẽ được tự động khám phá trong thư mục Test Suites.",

        "sec_pom_title": f"Danh Mục Page Object Model (POM) ({assets['classes_count']} Page Classes)",
        "sec_pom_badge": "Kiến Trúc Phẳng",
        "search_pom_placeholder": "Tìm kiếm Page Class hoặc phương thức...",
        "th_pom_class": "Page Class",
        "th_pom_file": "Tệp Nguồn",
        "th_pom_extends": "Kế Thừa",
        "th_pom_methods": "Phương Thức",
        "th_pom_api": "Tóm Tắt Chữ Ký API & Hành Động",
        "empty_pom_table": "ℹChưa có Page Class nào được lập chỉ mục. Chạy <code>npx @teevee98/synapse-hub analyze</code> trong dự án để tạo bản đồ AST repo.",

        "sec_tests_title": f"Danh Mục Kịch Bản Kiểm Thử Tự Động ({assets['test_count']} Test Cases)",
        "sec_tests_badge": "100% Nghiệp Vụ",
        "search_tc_placeholder": "Tìm kiếm test case hoặc danh mục...",
        "th_tc_name": "Tên Kịch Bản",
        "th_tc_cat": "Danh Mục / Phân Hệ",
        "th_tc_path": "Đường Dẫn Kịch Bản",
        "th_tc_type": "Loại",
        "th_tc_clean": "Chuẩn POM",
        "badge_compliant": "Indexed",
        "empty_tc_table": "ℹChưa tìm thấy kịch bản kiểm thử tự động trong các thư mục ứng viên.",

        "sec_timeline_title": "Quy trình kiểm thử AI",
        "sec_timeline_badge": "Mô phỏng",
        "search_step_placeholder": "Tìm kiếm bước thực thi theo vai trò, lệnh hoặc trạng thái...",
        "th_step_idx": "#",
        "th_step_span": "Loại Tác Vụ (Span)",
        "th_step_agent": "Agent / Vai Trò",
        "th_step_op": "Thao Tác Thực Thi",
        "th_step_metrics": "Thời Lượng & Token",
        "th_step_status": "Trạng Thái",
        "th_step_details": "Chi Tiết Kỹ Thuật (OTel & AST)",

        "footer_text": "Báo cáo được khởi tạo tự động bởi Synapse Hub &bull; Bản quyền &copy; Thế Vị (@TeeVee98) &bull; Chuẩn Clean POM & Kiểm Thử Tự Chủ",
    }


def _target_labels_en(
    project_name: str,
    stack_info: Dict[str, str],
    assets: Dict[str, Any],
    execution: Optional[Dict[str, Any]],
    now_str: str,
) -> Dict[str, str]:
    return {
        "header_title": f"{project_name} &bull; Executive QA Quality Dashboard",
        "header_subtitle": f"Automated Test Suite &bull; {stack_info['framework']}",
        "nav_welcome": "Welcome",
        "meta_mode": "Mode: <strong>TARGET PROJECT</strong>",
        "meta_tech": f"Tech Stack: <strong>{stack_info['language']}</strong>",
        "meta_gen": f"Generated: <strong>{now_str}</strong>",
        "meta_status": "Check catalog",

        "kpi_dod_lbl": "10 DoD Quality Gates",
        "kpi_dod_sub": "Configured gates",
        "kpi_pom_lbl": "Page Classes & POM",
        "kpi_pom_sub": f"{assets['methods_count']} Encapsulated Methods",
        "kpi_tc_lbl": "Automated Tests",
        "kpi_tc_sub": f"{assets['suites_count']} Executable Test Suites",
        "kpi_passrate_lbl": "Latest Pass Rate",
        "kpi_passrate_sub": f"{execution.get('passed', 0)}/{execution.get('total', 0)} Tests Passed" if (execution and execution.get('available')) else "No execution data",
        "kpi_clean_lbl": "Clean POM Discipline",
        "kpi_clean_sub": "No scan result",

        "sec_gates_title": "Quality gate catalog",
        "sec_gates_badge": "10 rules",
        "badge_pass": "PASS",

        "sec_arch_title": "Project Automation Architecture",
        "arch_framework_lbl": "Test Automation Framework",
        "arch_lang_lbl": "Language & Runtime",
        "arch_page_lbl": "Page Object Model Directory",
        "arch_test_lbl": "Test Scripts Directory",
        "arch_cmd_lbl": "Headless CLI Command",

        "sec_intel_title": "Synchronized Project Intelligence",
        "sec_intel_badge": "0-Token Local Memory",
        "intel_health_lbl": "Health Diagnostic & AST",
        "intel_repo_lbl": "AST Page Class Signatures",
        "intel_guide_lbl": "Project AI Guide & Rules",
        "intel_swarm_lbl": "Active AI Swarm Profile",
        "intel_skills_lbl": "Assigned Tech-Stack Skills:",

        "sec_suites_title": f"Test Suites Catalog ({assets['suites_count']} Suites)",
        "sec_suites_badge": "Modular Execution",
        "empty_suites_text": "ℹModular Test Suites will be discovered in Test Suites/ directory.",

        "sec_pom_title": f"Page Object Model (POM) Inventory ({assets['classes_count']} Page Classes)",
        "sec_pom_badge": "Kiến trúc phẳng",
        "search_pom_placeholder": "Search Page Class or method...",
        "th_pom_class": "Page Class",
        "th_pom_file": "Source File",
        "th_pom_extends": "Extends",
        "th_pom_methods": "Methods",
        "th_pom_api": "Action Summary & Signatures",
        "empty_pom_table": "ℹNo Page Classes indexed yet. Run <code>npx @teevee98/synapse-hub analyze</code> inside project to generate AST repo map.",

        "sec_tests_title": f"Automated Test Scripts ({assets['test_count']} Test Cases)",
        "sec_tests_badge": "100% Business Logic",
        "search_tc_placeholder": "Search test case or category...",
        "th_tc_name": "Test Name",
        "th_tc_cat": "Category",
        "th_tc_path": "Script Path",
        "th_tc_type": "Type",
        "th_tc_clean": "Clean POM",
        "badge_compliant": "Indexed",
        "empty_tc_table": "ℹNo automated test scripts discovered in candidate directories.",

        "sec_timeline_title": "AI workflow",
        "sec_timeline_badge": "Simulation",
        "search_step_placeholder": "Search steps by agent role, command or status...",
        "th_step_idx": "#",
        "th_step_span": "Span Type",
        "th_step_agent": "Agent / Role",
        "th_step_op": "Operation",
        "th_step_metrics": "Duration & Tokens",
        "th_step_status": "Status",
        "th_step_details": "Technical Details (OTel & AST)",

        "footer_text": "Generated automatically by Synapse Hub &bull; Copyright &copy; Thế Vị (@TeeVee98) &bull; Clean POM & Autonomous Testing",
    }


def _build_target_translations(
    project_name: str,
    stack_info: Dict[str, str],
    assets: Dict[str, Any],
    execution: Optional[Dict[str, Any]],
    now_str: str,
    profile_name: str,
    gates: List[Dict[str, str]],
) -> Tuple[Dict[str, str], Dict[str, str]]:
    translations_vi = _target_labels_vi(project_name, stack_info, assets, execution, now_str)
    translations_en = _target_labels_en(project_name, stack_info, assets, execution, now_str)
    translations_vi.update(_execution_labels(execution, stack_info, True))
    translations_en.update(_execution_labels(execution, stack_info, False))
    _inject_gate_translations(translations_vi, translations_en, gates)
    return translations_vi, translations_en


def _target_overview(
    t: Dict[str, str], default_lang: str, execution_banner_html: str, gates_grid_body: str,
    assets: Dict[str, Any], execution: Optional[Dict[str, Any]],
) -> str:
    exec_pass_color = 'var(--accent-emerald)' if (execution and execution.get('failures', 0) == 0 and execution.get('errors', 0) == 0) else 'var(--accent-rose)'
    rate = execution.get("pass_rate") if execution and execution.get("available") and execution.get("total") else None
    if isinstance(rate, (int, float)) and not isinstance(rate, bool) and 0 <= rate <= 100:
        exec_rate = f"{rate}%"
        if rate < 100 and exec_pass_color == "var(--accent-emerald)":
            exec_pass_color = "var(--hub-warn)"
    else:
        exec_rate = "—"
        exec_pass_color = "var(--hub-muted)"

    return f"""
        <!-- Header -->
        <header>
            <div class="brand-box">
                <!-- hub:logo --><img width="34" height="34" alt="" src="data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCA3NiA3NiIgd2lkdGg9Ijc2IiBoZWlnaHQ9Ijc2IiByb2xlPSJpbWciIGFyaWEtbGFiZWw9IlN5bmFwc2UgSHViIExvZ28iPgogIDxkZWZzPgogICAgPGxpbmVhckdyYWRpZW50IGlkPSJzeW5hcHNlR3JhZCIgeDE9IjAlIiB5MT0iMCUiIHgyPSIxMDAlIiB5Mj0iMTAwJSI+CiAgICAgIDxzdG9wIG9mZnNldD0iMCUiIHN0b3AtY29sb3I9IiM1MUYwQ0UiLz4KICAgICAgPHN0b3Agb2Zmc2V0PSI1MiUiIHN0b3AtY29sb3I9IiM1RDlFRkYiLz4KICAgICAgPHN0b3Agb2Zmc2V0PSIxMDAlIiBzdG9wLWNvbG9yPSIjQTg4QkZGIi8+CiAgICA8L2xpbmVhckdyYWRpZW50PgogICAgPHJhZGlhbEdyYWRpZW50IGlkPSJjb3JlU3BhcmsiIGN4PSI1MCUiIGN5PSI1MCUiIHI9IjUwJSI+CiAgICAgIDxzdG9wIG9mZnNldD0iMCUiIHN0b3AtY29sb3I9IiNGRkZGRkYiIHN0b3Atb3BhY2l0eT0iMSIvPgogICAgICA8c3RvcCBvZmZzZXQ9IjQ1JSIgc3RvcC1jb2xvcj0iIzUxRjBDRSIgc3RvcC1vcGFjaXR5PSIwLjkiLz4KICAgICAgPHN0b3Agb2Zmc2V0PSIxMDAlIiBzdG9wLWNvbG9yPSIjNUQ5RUZGIiBzdG9wLW9wYWNpdHk9IjAiLz4KICAgIDwvcmFkaWFsR3JhZGllbnQ+CiAgPC9kZWZzPgogIDxyZWN0IHg9IjEiIHk9IjEiIHdpZHRoPSI3NCIgaGVpZ2h0PSI3NCIgcng9IjE4IiBmaWxsPSIjMDgwRDE3IiBzdHJva2U9InVybCgjc3luYXBzZUdyYWQpIiBzdHJva2Utd2lkdGg9IjIiLz4KICA8Y2lyY2xlIGN4PSIzOCIgY3k9IjM4IiByPSIyNiIgZmlsbD0ibm9uZSIgc3Ryb2tlPSIjMjQzNDU0IiBzdHJva2Utd2lkdGg9IjEuMiIgc3Ryb2tlLWRhc2hhcnJheT0iMyA0Ii8+CiAgPHBhdGggZD0iTSAyMCAyMyBDIDI5IDE3LCA0NSAxOCwgNTUgMjQiIGZpbGw9Im5vbmUiIHN0cm9rZT0iIzUxRjBDRSIgc3Ryb2tlLXdpZHRoPSIyLjIiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIgb3BhY2l0eT0iMC44NSIvPgogIDxwYXRoIGQ9Ik0gMjEgNTIgQyAzMSA1OCwgNDcgNTksIDU2IDUzIiBmaWxsPSJub25lIiBzdHJva2U9IiNBODhCRkYiIHN0cm9rZS13aWR0aD0iMi4yIiBzdHJva2UtbGluZWNhcD0icm91bmQiIG9wYWNpdHk9IjAuODUiLz4KICA8cGF0aCBkPSJNIDIwIDIzIEMgMjIgMzYsIDMxIDM3LCAzOCAzOCBDIDQ1IDM5LCA1NCA0MCwgNTYgNTMiIGZpbGw9Im5vbmUiIHN0cm9rZT0idXJsKCNzeW5hcHNlR3JhZCkiIHN0cm9rZS13aWR0aD0iMi44IiBzdHJva2UtbGluZWNhcD0icm91bmQiLz4KICA8bGluZSB4MT0iNTUiIHkxPSIyNCIgeDI9IjQzIiB5Mj0iMzMiIHN0cm9rZT0iIzVEOUVGRiIgc3Ryb2tlLXdpZHRoPSIxLjgiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIgb3BhY2l0eT0iMC44Ii8+CiAgPGxpbmUgeDE9IjIxIiB5MT0iNTIiIHgyPSIzMyIgeTI9IjQzIiBzdHJva2U9IiM2MkVBRkYiIHN0cm9rZS13aWR0aD0iMS44IiBzdHJva2UtbGluZWNhcD0icm91bmQiIG9wYWNpdHk9IjAuOCIvPgogIDxjaXJjbGUgY3g9IjIwIiBjeT0iMjMiIHI9IjQuOCIgZmlsbD0iIzBGMTcyRSIgc3Ryb2tlPSIjNTFGMENFIiBzdHJva2Utd2lkdGg9IjIuMiIvPgogIDxjaXJjbGUgY3g9IjU1IiBjeT0iMjQiIHI9IjQuMiIgZmlsbD0iIzBGMTcyRSIgc3Ryb2tlPSIjODRDNEZGIiBzdHJva2Utd2lkdGg9IjIiLz4KICA8Y2lyY2xlIGN4PSIyMSIgY3k9IjUyIiByPSI0LjIiIGZpbGw9IiMwRjE3MkUiIHN0cm9rZT0iIzYyRUFGRiIgc3Ryb2tlLXdpZHRoPSIyIi8+CiAgPGNpcmNsZSBjeD0iNTYiIGN5PSI1MyIgcj0iNC44IiBmaWxsPSIjMEYxNzJFIiBzdHJva2U9IiNBODhCRkYiIHN0cm9rZS13aWR0aD0iMi4yIi8+CiAgPGNpcmNsZSBjeD0iMzgiIGN5PSIzOCIgcj0iMTEiIGZpbGw9InVybCgjY29yZVNwYXJrKSIvPgogIDxjaXJjbGUgY3g9IjM4IiBjeT0iMzgiIHI9IjQuOCIgZmlsbD0iI0VERjVGRiIgc3Ryb2tlPSIjNTFGMENFIiBzdHJva2Utd2lkdGg9IjEuOCIvPgo8L3N2Zz4K"><!-- /hub:logo -->
                <div class="brand-title">
                    <h1 data-i18n="header_title">{t['header_title']}</h1>
                    <p data-i18n="header_subtitle">{t['header_subtitle']}</p>
                </div>
            </div>
            <div class="header-meta">
                <div class="lang-switch">
                    <button id="btn-vi" class="lang-btn {'active' if default_lang == 'vi' else ''}" onclick="setLanguage('vi')">VI</button>
                    <button id="btn-en" class="lang-btn {'active' if default_lang == 'en' else ''}" onclick="setLanguage('en')">EN</button>
                </div>
                <a href="WELCOME.html" class="meta-pill" style="text-decoration:none;" ><svg data-hub-icon="home" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 11l9-8 9 8M5 10v11h5v-7h4v7h5V10"/></svg> <span data-i18n="nav_welcome">{t['nav_welcome']}</span></a>
                <div class="meta-pill" data-i18n="meta_mode">{t['meta_mode']}</div>
                <div class="meta-pill" data-i18n="meta_tech">{t['meta_tech']}</div>
                <div class="meta-pill" data-i18n="meta_gen">{t['meta_gen']}</div>
            </div>
        </header>

        <!-- Latest Test Execution Banner -->
        {execution_banner_html}

        <!-- KPI Grid -->
        <div class="kpi-grid">
            <div class="kpi-card">
                <div class="kpi-label" data-i18n="kpi_dod_lbl">{t['kpi_dod_lbl']}</div>
                <div class="kpi-value" style="color: var(--hub-active);">10</div>
                <div class="kpi-subtext" data-i18n="kpi_dod_sub">{t['kpi_dod_sub']}</div>
            </div>
            <div class="kpi-card">
                <div class="kpi-label" data-i18n="kpi_pom_lbl">{t['kpi_pom_lbl']}</div>
                <div class="kpi-value" style="color: var(--accent-cyan);">{assets['classes_count']}</div>
                <div class="kpi-subtext" data-i18n="kpi_pom_sub">{t['kpi_pom_sub']}</div>
            </div>
            <div class="kpi-card">
                <div class="kpi-label" data-i18n="kpi_tc_lbl">{t['kpi_tc_lbl']}</div>
                <div class="kpi-value" style="color: var(--accent-indigo);">{assets['test_count']}</div>
                <div class="kpi-subtext" data-i18n="kpi_tc_sub">{t['kpi_tc_sub']}</div>
            </div>
            <div class="kpi-card">
                <div class="kpi-label" data-i18n="kpi_passrate_lbl">{t['kpi_passrate_lbl']}</div>
                <div class="kpi-value" style="color: {exec_pass_color};">{exec_rate}</div>
                <div class="kpi-subtext" data-i18n="kpi_passrate_sub">{t['kpi_passrate_sub']}</div>
            </div>
            <div class="kpi-card">
                <div class="kpi-label" data-i18n="kpi_clean_lbl">{t['kpi_clean_lbl']}</div>
                <div class="kpi-value" style="color: var(--hub-muted);">—</div>
                <div class="kpi-subtext" data-i18n="kpi_clean_sub">{t['kpi_clean_sub']}</div>
            </div>
        </div>

        <!-- 10 Quality Gates DoD Sentinel Grid -->
        <details class="report-fold">
            <summary><svg data-hub-icon="shield" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 11l3 3 5-5"/></svg><span data-i18n="sec_gates_title">{t['sec_gates_title']}</span>
                <span class="section-badge" data-i18n="sec_gates_badge">{t['sec_gates_badge']}</span></summary>
        <div class="gates-grid">
            {gates_grid_body}
        </div>
        </details>

"""


def _target_architecture(
    t: Dict[str, str], stack_info: Dict[str, str], profile_name: str, profile_chips_html: str,
) -> str:
    return f"""        <!-- Split Grid: Architecture & Synchronized Intelligence -->
        <div class="split-grid">
            <!-- Architecture Panel -->
            <div class="panel">
                <div class="section-header">
                    <h2 data-i18n="sec_arch_title">{t['sec_arch_title']}</h2>
                    <span class="section-badge">{stack_info['framework']}</span>
                </div>
                <div class="metric-row">
                    <span class="metric-label" data-i18n="arch_framework_lbl">{t['arch_framework_lbl']}</span>
                    <span class="metric-val">{stack_info['framework']}</span>
                </div>
                <div class="metric-row">
                    <span class="metric-label" data-i18n="arch_lang_lbl">{t['arch_lang_lbl']}</span>
                    <span class="metric-val">{stack_info['language']}</span>
                </div>
                <div class="metric-row">
                    <span class="metric-label" data-i18n="arch_page_lbl">{t['arch_page_lbl']}</span>
                    <span class="metric-val">{stack_info['page_dir']}</span>
                </div>
                <div class="metric-row">
                    <span class="metric-label" data-i18n="arch_test_lbl">{t['arch_test_lbl']}</span>
                    <span class="metric-val">{stack_info['test_dir']}</span>
                </div>
                <div class="metric-row">
                    <span class="metric-label" data-i18n="arch_cmd_lbl">{t['arch_cmd_lbl']}</span>
                    <span class="metric-val" style="font-size:12px; color: var(--accent-cyan);">{stack_info['run_cmd']}</span>
                </div>
            </div>

            <!-- In-Project Synchronized Intelligence -->
            <div class="panel">
                <div class="section-header">
                    <h2 data-i18n="sec_intel_title">{t['sec_intel_title']}</h2>
                    <span class="section-badge" data-i18n="sec_intel_badge">{t['sec_intel_badge']}</span>
                </div>
                <div class="metric-row">
                    <span class="metric-label" data-i18n="intel_health_lbl">{t['intel_health_lbl']}</span>
                    <span class="metric-val" style="color: var(--accent-emerald);">PROJECT_HEALTH_REPORT.md</span>
                </div>
                <div class="metric-row">
                    <span class="metric-label" data-i18n="intel_repo_lbl">{t['intel_repo_lbl']}</span>
                    <span class="metric-val" style="color: var(--accent-emerald);">repo_map.txt</span>
                </div>
                <div class="metric-row">
                    <span class="metric-label" data-i18n="intel_guide_lbl">{t['intel_guide_lbl']}</span>
                    <span class="metric-val" style="color: var(--accent-emerald);">PROJECT_AI_GUIDE.md</span>
                </div>
                <div class="metric-row">
                    <span class="metric-label" data-i18n="intel_swarm_lbl">{t['intel_swarm_lbl']}</span>
                    <span class="metric-val" style="color: var(--accent-cyan);">{profile_name}</span>
                </div>
                <div class="metric-row" style="flex-direction: column; align-items: flex-start; gap: 6px;">
                    <span class="metric-label" data-i18n="intel_skills_lbl">{t['intel_skills_lbl']}</span>
                    <div>{profile_chips_html}</div>
                </div>
            </div>
        </div>

"""


def _target_inventory(
    t: Dict[str, str], suites_grid_body: str, classes_table_body: str, test_table_body: str,
    timeline_section_html: str, assets: Dict[str, Any],
) -> str:
    return f"""        <!-- Test Suites Catalog -->
        <div class="section-header">
            <h2 data-i18n="sec_suites_title">{t['sec_suites_title']}</h2>
            <span class="section-badge" data-i18n="sec_suites_badge">{t['sec_suites_badge']}</span>
        </div>
        <div class="suites-grid">
            {suites_grid_body}
        </div>

        <!-- Page Objects (POM) Inventory Table -->
        <div class="section-header">
            <h2 data-i18n="sec_pom_title">{t['sec_pom_title']}</h2>
            <span class="section-badge" data-i18n="sec_pom_badge">{t['sec_pom_badge']}</span>
        </div>
        <div class="table-container">
            <div class="table-toolbar">
                <input type="text" id="pomSearch" class="search-input" data-i18n-placeholder="search_pom_placeholder" placeholder="{t['search_pom_placeholder']}">
            </div>
            <table>
                <thead>
                    <tr>
                        <th style="width: 240px;" data-i18n="th_pom_class">{t['th_pom_class']}</th>
                        <th style="width: 280px;" data-i18n="th_pom_file">{t['th_pom_file']}</th>
                        <th style="width: 140px;" data-i18n="th_pom_extends">{t['th_pom_extends']}</th>
                        <th style="width: 120px;" data-i18n="th_pom_methods">{t['th_pom_methods']}</th>
                        <th data-i18n="th_pom_api">{t['th_pom_api']}</th>
                    </tr>
                </thead>
                <tbody id="pomTableBody" data-report-list="pom" data-search="pomSearch" data-total="{len(assets['classes'])}">
                    {classes_table_body}
                </tbody>
            </table>
        </div>

        <!-- Agent Swarm Execution Timeline & Step Inspector -->
        <details class="report-fold">
            <summary><svg data-hub-icon="performance" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M2 13h5l3-9 4 16 3-10 2 3h3"/></svg><span data-i18n="sec_timeline_title">{t['sec_timeline_title']}</span>
                <span class="section-badge" data-i18n="sec_timeline_badge">{t['sec_timeline_badge']}</span></summary>
        {timeline_section_html}
        </details>

        <!-- Automated Test Scripts Table -->
        <div class="section-header">
            <h2 data-i18n="sec_tests_title">{t['sec_tests_title']}</h2>
            <span class="section-badge" data-i18n="sec_tests_badge">{t['sec_tests_badge']}</span>
        </div>
        <div class="table-container">
            <div class="table-toolbar">
                <input type="text" id="testSearch" class="search-input" data-i18n-placeholder="search_tc_placeholder" placeholder="{t['search_tc_placeholder']}">
            </div>
            <table>
                <thead>
                    <tr>
                        <th style="width: 320px;" data-i18n="th_tc_name">{t['th_tc_name']}</th>
                        <th style="width: 220px;" data-i18n="th_tc_cat">{t['th_tc_cat']}</th>
                        <th data-i18n="th_tc_path">{t['th_tc_path']}</th>
                        <th style="width: 100px;" data-i18n="th_tc_type">{t['th_tc_type']}</th>
                        <th style="width: 120px;" data-i18n="th_tc_clean">{t['th_tc_clean']}</th>
                    </tr>
                </thead>
                <tbody id="testTableBody" data-report-list="test" data-search="testSearch" data-total="{len(assets['test_files'])}">
                    {test_table_body}
                </tbody>
            </table>
        </div>

        <!-- Footer -->
        <footer>
            <p data-i18n="footer_text">
                {t['footer_text']}
            </p>
        </footer>
    """


def _render_target_content(
    t: Dict[str, str],
    default_lang: str,
    execution_banner_html: str,
    gates_grid_body: str,
    stack_info: Dict[str, str],
    assets: Dict[str, Any],
    execution: Optional[Dict[str, Any]],
    profile_name: str,
    profile_chips_html: str,
    suites_grid_body: str,
    classes_table_body: str,
    test_table_body: str,
    timeline_section_html: str,
) -> str:
    """Assembles body HTML for Target Project Dashboard."""
    return "".join((
        _target_overview(t, default_lang, execution_banner_html, gates_grid_body, assets, execution),
        _target_architecture(t, stack_info, profile_name, profile_chips_html),
        _target_inventory(t, suites_grid_body, classes_table_body, test_table_body, timeline_section_html, assets),
    ))


def _escape_asset(value: Any) -> Any:
    """Escape display fields without changing the caller's inventory."""
    if isinstance(value, str):
        return html_lib.escape(value)
    if isinstance(value, dict):
        return {key: _escape_asset(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_escape_asset(item) for item in value]
    return value


def _normalize_target_rows(name: str, value: Any) -> list[Any]:
    """Fill defaults on the escaped inventory while preserving suite labels."""
    if not isinstance(value, list):
        return []
    if name == "suites":
        return value
    rows = [row for row in value if isinstance(row, dict)]
    for row in rows:
        row.setdefault("name", "Unknown")
        if name == "classes":
            row.setdefault("file", "")
            if not isinstance(row.get("methods"), list):
                row["methods"] = []
        else:
            row.setdefault("type", "Unknown")
            row.setdefault("rel_path", "")
    return rows


def _target_assets(source: Dict[str, Any]) -> Dict[str, Any]:
    assets = _escape_asset(source)
    for name, count in (("classes", "classes_count"), ("suites", "suites_count"), ("test_files", "test_count")):
        assets[name] = _normalize_target_rows(name, assets.get(name))
        assets.setdefault(count, len(assets[name]))
    assets.setdefault("methods_count", sum(len(row.get("methods", [])) for row in assets["classes"]))
    return assets


def generate_target_project_html(
    target_dir: str,
    stack_info: Dict[str, str],
    health: Dict[str, Any],
    assets: Dict[str, Any],
    manifest: Dict[str, Any],
    execution: Optional[Dict[str, Any]] = None,
    default_lang: str = "vi",
    load_latest_execution_results_fn: Optional[Any] = None,
) -> str:
    """Renders executive HTML dashboard tailored specifically to a Target Test Suite with bilingual support."""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    raw_proj_name = stack_info.get("name") or os.path.basename(os.path.abspath(target_dir))
    project_name = html_lib.escape(str(raw_proj_name))

    if execution is None:
        execution = load_latest_execution_results_fn(target_dir) if load_latest_execution_results_fn else {}

    default_lang = "vi" if default_lang == "vi" else "en"
    stack_info = dict(stack_info)
    for key in ("framework", "language", "page_dir", "test_dir", "run_cmd"):
        stack_info[key] = html_lib.escape(str(stack_info.get(key) or "—"))
    assets = _target_assets(assets)
    gates = _get_target_gates()
    gates_grid_body = _render_gates_cards(gates, default_lang)
    execution_banner_html = _build_target_exec_banner(execution, stack_info, default_lang)
    suites_grid_body = _build_target_suites_cards(assets, default_lang)
    classes_table_body, test_table_body = _build_target_tables(assets, stack_info, default_lang)

    profile_key = stack_info.get("profile", "core")
    profile_data = manifest.get("profiles", {}).get(profile_key, {})
    profile_name = html_lib.escape(str(profile_data["name"])) if profile_data.get("name") else f"{stack_info['framework']} Profile"
    profile_skills = profile_data.get("skills", [])
    if profile_skills == "all":
        profile_skills = [s["id"] for s in manifest.get("skills", [])]
    profile_chips_html = "".join([f'<span class="badge badge-cat" style="margin: 3px;">{html_lib.escape(str(sk))}</span>' for sk in profile_skills])

    translations_vi, translations_en = _build_target_translations(
        project_name, stack_info, assets, execution, now_str, profile_name, gates
    )
    t = translations_vi if default_lang == "vi" else translations_en
    timeline_section_html = build_swarm_timeline_html(default_lang)

    content_html = _render_target_content(
        t, default_lang, execution_banner_html, gates_grid_body, stack_info, assets,
        execution, profile_name, profile_chips_html, suites_grid_body,
        classes_table_body, test_table_body, timeline_section_html
    )

    doc_title = f"{project_name} &bull; {'Tổng quan chất lượng' if default_lang == 'vi' else 'Executive QA Report'}"
    return _render_html_page_wrapper(doc_title, default_lang, content_html, translations_vi, translations_en)


def _get_hub_gates() -> List[Dict[str, str]]:
    """Returns the 10 Definition-of-Done Quality Gates for Synapse-Hub."""
    return [
        {
            "id": "Gate 1",
            "name_vi": "Mã Hóa 100% UTF-8 No BOM",
            "name_en": "UTF-8 No BOM",
            "desc_vi": "Tuyệt đối không chứa byte-order mark (BOM) trong mã nguồn và cấu hình",
            "desc_en": "Zero byte-order mark in code & configs",
            "status": "UNVERIFIED",
        },
        {
            "id": "Gate 2",
            "name_vi": "Đường Dẫn Linh Hoạt (Path Portability)",
            "name_en": "Path Portability",
            "desc_vi": "Không gắn cứng đường dẫn máy tính cá nhân tuyệt đối, chạy mượt trên mọi môi trường",
            "desc_en": "Zero absolute machine paths across repository",
            "status": "UNVERIFIED",
        },
        {
            "id": "Gate 3",
            "name_vi": "Kiến Trúc Clean POM (Flat Architecture)",
            "name_en": "Clean POM & Flat Architecture",
            "desc_vi": "Tuyệt đối không chứa XPath/CSS thô hay findTestObject trong kịch bản test",
            "desc_en": "Zero raw XPaths or findTestObject in test scripts",
            "status": "UNVERIFIED",
        },
        {
            "id": "Gate 4",
            "name_vi": "Chống Lệch Tài Liệu AI (Anti-Drift)",
            "name_en": "AI Docs Anti-Drift",
            "desc_vi": "Đảm bảo không phát sinh PageClass, Bộ Suite, hoặc Công Cụ sai lệch trong tài liệu",
            "desc_en": "Zero hallucinated PageClasses, Suites, or Tools",
            "status": "UNVERIFIED",
        },
        {
            "id": "Gate 5",
            "name_vi": "Chặn File Rác & File Tạm (Temp Blacklist)",
            "name_en": "Temporary File Blacklist",
            "desc_vi": "Ổ đĩa sạch sẽ: không tồn đọng file build tạm, dump batch hay cache rác",
            "desc_en": "Clean disk: zero temporary dump or debug files",
            "status": "UNVERIFIED",
        },
        {
            "id": "Gate 6",
            "name_vi": "Bảo Vệ Bí Mật & Mật Khẩu (Security)",
            "name_en": "Credential Security",
            "desc_vi": "Tuyệt đối không lưu mật khẩu thô hoặc khóa bí mật trong mã nguồn",
            "desc_en": "Zero hardcoded plaintext passwords or secret tokens",
            "status": "UNVERIFIED",
        },
        {
            "id": "Gate 7",
            "name_vi": "Quét Lỗi Tĩnh & Bắt Test Pass Ảo",
            "name_en": "Static Defect Sentinel",
            "desc_vi": "Tự động quét phát hiện test thiếu assertion, sleep cố định và try-catch bỏ qua ngoại lệ ngầm",
            "desc_en": "Meta Infer-style heuristic & AST scan: zero fake-passes, static sleeps, or swallowed errors",
            "status": "UNVERIFIED",
        },
        {
            "id": "Gate 8",
            "name_vi": "Đo Độ Nhạy Assert (Micro-Mutation)",
            "name_en": "Syntactic Micro-Mutation",
            "desc_vi": "Đảm bảo các câu lệnh assert bắt được lỗi thật khi code bị biến đổi (Yêu cầu điểm >= 80%)",
            "desc_en": "Active AST mutant injection: mutation score >= 80%",
            "status": "UNVERIFIED",
        },
        {
            "id": "Gate 9",
            "name_vi": "Điều Phối Kỹ Năng & Ngăn Xung Đột",
            "name_en": "Skill Routing & Collision Guard",
            "desc_vi": "Kiểm tra độ tương đồng ngữ nghĩa và trigger activation giữa các skill, chặn xung đột trùng lặp",
            "desc_en": "Audits semantic descriptions and activation triggers; zero ambiguous dispatch collisions",
            "status": "UNVERIFIED",
        },
        {
            "id": "Gate 10",
            "name_vi": "Kiểm Soát Hiệu Năng & SLA (Performance)",
            "name_en": "Performance & SLA Sentinel",
            "desc_vi": "Kiểm định độ trễ P95 <= 500ms, P99 <= 1000ms và tỷ lệ lỗi <= 1.0% từ k6, JMeter, Playwright CWV",
            "desc_en": "Validates P95 <= 500ms, P99 <= 1000ms, and error rate <= 1.0% across k6, JMeter, Playwright CWV",
            "status": "UNVERIFIED",
        },
    ]


CATEGORY_TRANSLATIONS = {
    "vi": {
        "context_and_optimization": "Tối Ưu Ngữ Cảnh & Token",
        "test_automation_and_execution": "Tự Động Hóa Kiểm Thử",
        "verification_and_resilience": "Kiểm Định & Tự Phục Hồi",
        "architecture_and_analysis": "Kiến Trúc & Phân Tích",
        "general": "Chung",
    },
    "en": {
        "context_and_optimization": "Context & Optimization",
        "test_automation_and_execution": "Test Automation & Execution",
        "verification_and_resilience": "Verification & Resilience",
        "architecture_and_analysis": "Architecture & Analysis",
        "general": "General",
    },
}

SKILL_DESCRIPTIONS_VI: Dict[str, str] = {
  "auth-session-and-cookie-manager": "Quản lý phiên đăng nhập, cookie và quyền của từng vai trò.",
  "clean-pom-crafter": "Tách locator và thao tác trên trang khỏi kịch bản kiểm thử.",
  "e2e-testing-patterns": "Kiểm tra cùng một luồng trên nhiều trình duyệt.",
  "katalon-cli-runner": "Chạy bộ kiểm thử bằng Katalon CLI và đóng phiên sau khi chạy.",
  "mobile-appium-som": "Tổ chức thao tác theo màn hình trên iOS và Android.",
  "mobile-maestro-detox-patterns": "Kiểm tra luồng trên thiết bị di động với Maestro hoặc Detox.",
  "playwright-live-interaction": "Kiểm tra thao tác và locator ngay trên trình duyệt.",
  "web-agent-gym-benchmarking": "Đo độ chính xác và độ trễ khi AI thao tác trên web.",
  "architecture-decision-records": "Ghi lại lựa chọn kỹ thuật, lý do và tác động.",
  "gherkin-to-suite": "Tạo test case từ Gherkin và tìm các tình huống còn thiếu.",
  "manual-qa-and-rtm-bridge": "Đối chiếu yêu cầu với test case, lỗi và điều kiện phát hành.",
  "rbt-manual-testing": "Ưu tiên kịch bản theo mức ảnh hưởng và khả năng xảy ra lỗi.",
  "review-spec": "Làm rõ yêu cầu còn mơ hồ trước khi viết test case.",
  "tot-exploratory-testing": "Khám phá luồng chính, tình huống biên và cách hệ thống phục hồi.",
  "api-network-mocking-interception": "Mô phỏng phản hồi HTTP, độ trễ và lỗi mạng.",
  "api-spec-to-e2e-matrix": "Tạo test case cho dữ liệu hợp lệ, không hợp lệ và giá trị biên từ đặc tả OpenAPI.",
  "concurrency-and-payment-interop-qa": "Kiểm tra giao dịch đồng thời, gửi lại yêu cầu và thanh toán trùng.",
  "consumer-driven-contract-testing": "Đối chiếu dữ liệu giữa dịch vụ cung cấp và dịch vụ sử dụng.",
  "graphql-and-grpc-testing": "Kiểm tra lỗi GraphQL, thời hạn gRPC và khả năng tương thích.",
  "backend-load-and-stress-patterns": "Đo khả năng chịu tải với k6, Locust hoặc JMeter.",
  "observability-and-chaos-qa": "Đối chiếu cảnh báo và thời gian phục hồi khi dịch vụ gián đoạn.",
  "web-vitals-and-performance-profiler": "Đo tốc độ hiển thị, phản hồi và độ ổn định bố cục.",
  "security-dast-sentinel": "Rà soát quyền truy cập và nguy cơ lộ thông tin nhạy cảm.",
  "skillspector-security-guard": "Kiểm tra cấu hình MCP và quyền của các kỹ năng AI.",
  "wcag-audit-patterns": "Kiểm tra bàn phím, độ tương phản và nhãn trợ năng.",
  "failure-autopsy-and-healing": "Phân tích báo cáo JUnit và đề xuất cách khắc phục.",
  "flaky-test-sentinel-and-quarantine": "Tìm test case có kết quả không ổn định và theo dõi các test case đã tách riêng.",
  "systematic-debugging": "Tái hiện lỗi và khoanh vùng nguyên nhân trước khi sửa.",
  "test-driven-development": "Viết kiểm thử trước, sau đó bổ sung mã đến khi kiểm thử đạt.",
  "verification-before-completion": "Đối chiếu bằng chứng mới với từng tiêu chí nghiệm thu.",
  "visual-regression-sentinel": "So sánh ảnh chụp để tìm thay đổi ngoài dự kiến.",
  "db-state-verifier-and-seeder": "Chuẩn bị dữ liệu riêng và kiểm tra thay đổi sau mỗi thao tác.",
  "file-and-report-validator": "Đối chiếu cấu trúc và nội dung tệp Excel, CSV hoặc PDF.",
  "localization-and-i18n-qa": "Kiểm tra định dạng ngày, tiền tệ và bố cục khi đổi ngôn ngữ.",
  "synthetic-test-data-generator": "Tạo dữ liệu hợp lệ, không hợp lệ và dữ liệu biên cho từng test case.",
  "formal-contract-verification": "Kiểm tra hệ thống có đáp ứng các điều kiện và ràng buộc trong đặc tả hay không.",
  "graphify-impact-analyzer": "Xác định phần bị ảnh hưởng và test case cần chạy lại.",
  "lean-code-ladder": "Tìm phần có thể dùng lại trước khi viết thêm mã.",
  "repo-quality-audit": "Rà soát lỗi, rủi ro bảo mật và mã dư thừa trong dự án.",
  "senior-code-review": "Đánh giá thay đổi về logic, hiệu năng và độ phủ kiểm thử.",
  "ci-cd-pipeline-templates": "Thiết lập kiểm thử tự động trên GitHub, GitLab hoặc Jenkins.",
  "actor-qa-swarm": "Chia nhóm test case để chạy độc lập.",
  "agent-orchestration-multi-agent-optimize": "Phân bổ công việc và đo hiệu quả của từng tác nhân AI.",
  "event-stream-qa-orchestrator": "Theo dõi thứ tự sự kiện và truy vết từng thao tác.",
  "mcp-server-and-bridge-qa": "Xác minh giao tiếp, dữ liệu trả về và quyền truy cập MCP.",
  "persistent-planning-files": "Lưu kế hoạch để lần sau tiếp tục từ bước đang làm.",
  "qa-memory-os": "Tra cứu kết quả và bằng chứng của các lần kiểm thử trước.",
  "ai-rag-and-llm-eval": "Kiểm tra AI có tìm đúng tài liệu và trả lời sát nội dung nguồn hay không.",
  "meta-prompt-crafter": "Chuyển yêu cầu thành chỉ dẫn rõ ràng cho mô hình AI.",
  "mipro-prompt-compiler": "Thử và so sánh chỉ dẫn theo kết quả kiểm thử.",
  "qa-aci-interface": "Xem mã và kiểm tra tác động của từng thay đổi nhỏ.",
  "token-and-context-optimizer": "Rút gọn log, giữ lại thông tin cần cho việc phân tích.",
  "cu-live": "Điều khiển trình duyệt hoặc ứng dụng theo từng bước.",
  "debug": "Tái hiện sự cố, xác định nguyên nhân và kiểm tra bản sửa.",
  "manual": "Viết test case thủ công dựa trên yêu cầu.",
  "review": "Rà soát thay đổi và chỉ ra rủi ro trước khi bàn giao.",
  "ship": "Kiểm tra điều kiện và chuẩn bị bản phát hành.",
  "solo": "Kiểm tra tuần tự từ tái hiện lỗi đến xác minh kết quả.",
  "super-plan": "Chia công việc thành các mốc có tiêu chí nghiệm thu.",
  "teamwork": "Chia công việc để các nhóm có thể thực hiện độc lập."
}


def _skill_descriptions(skill: Dict[str, Any]) -> tuple[str, str]:
    english = skill.get("summary") or skill.get("description", "Enterprise QA skill")
    return english, SKILL_DESCRIPTIONS_VI.get(skill.get("id", ""), english)


def _build_hub_skills_table(skills: List[Dict[str, Any]], default_lang: str = "vi") -> str:
    """Builds table rows for Hub skills with full bilingual support."""
    skills_rows_html = []
    for i, s in enumerate(skills):
        sid = s.get("id", "")
        sname = s.get("name", sid)
        raw_cat = s.get("category", "general")
        cat_vi = CATEGORY_TRANSLATIONS["vi"].get(raw_cat, raw_cat.replace("_", " ").title())
        cat_en = CATEGORY_TRANSLATIONS["en"].get(raw_cat, raw_cat.replace("_", " ").title())
        cat_initial = cat_vi if default_lang == "vi" else cat_en

        sver = s.get("version", "1.0.0")
        desc_en, desc_vi = _skill_descriptions(s)
        desc_initial = desc_vi if default_lang == "vi" else desc_en

        skills_rows_html.append(f"""
        <tr class="skill-row" data-category="{raw_cat}">
            <td class="font-mono font-bold text-indigo-400">{sid}</td>
            <td class="font-semibold text-slate-100">{sname}</td>
            <td><span class="badge badge-cat" data-i18n="sk_{i}_cat">{cat_initial}</span></td>
            <td><span class="badge badge-ver">v{sver}</span></td>
            <td class="text-slate-300 text-sm" data-i18n="sk_{i}_desc">{desc_initial}</td>
        </tr>
        """)
    return "\n".join(skills_rows_html)


def _build_hub_translations(
    now_str: str,
    bench: Dict[str, Any],
    gates: List[Dict[str, str]],
    total_skills: int = 57,
    skills: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[Dict[str, str], Dict[str, str]]:
    """Builds bilingual dictionaries for Hub Dashboard."""
    translations_vi = {
        "header_title": "Tổng quan chất lượng",
        "header_subtitle": "Mở cổng chất lượng để xem trạng thái hoặc tìm kỹ năng theo công việc.",
        "nav_welcome": "Giới thiệu",
        "meta_mode": "Chế độ: <strong>HỆ SINH THÁI QA HUB</strong>",
        "meta_gen": f"Khởi tạo: <strong>{now_str}</strong>",
        "meta_status": "Danh mục kiểm tra",

        "kpi_dod_lbl": "10 cổng kiểm tra",
        "kpi_dod_sub": "Cổng đã cấu hình",
        "kpi_skills_lbl": "Kỹ năng AI",
        "kpi_skills_sub": "Phân theo 4 nhóm",
        "kpi_bench_lbl": "Tỷ lệ tự phục hồi",
        "kpi_bench_sub": f"MTTR: {bench['mttr']} | TB: {bench['avg_tokens']}",
        "kpi_mut_lbl": "Điểm kiểm thử đột biến",
        "kpi_mut_sub": "Mục tiêu ≥ 80%",
        "kpi_sec_lbl": "Bảo mật AI",
        "kpi_sec_sub": "Chưa có kết quả",

        "sec_gates_title": "Danh mục kiểm tra",
        "sec_gates_badge": "10 quy tắc",
        "badge_pass": "PASS",

        "sec_bench_title": "Đánh giá QA (25 thử thách)",
        "sec_bench_badge": "Tham khảo",
        "bench_res_lbl": "Tỷ lệ tự xử lý lỗi",
        "bench_res_val": f"{bench['resolution_rate']} (Mục tiêu &ge; 90%)",
        "bench_mttr_lbl": "Thời gian phục hồi trung bình",
        "bench_mttr_val": bench["mttr"],
        "bench_tok_lbl": "Token trung bình",
        "bench_tok_val": f"{bench['avg_tokens']} / bản vá",
        "bench_firewall_lbl": "Chặn thao tác nguy hiểm",
        "bench_firewall_val": bench.get("firewall", "—"),
        "bench_fakepass_lbl": "Phát hiện ca đạt giả",
        "bench_fakepass_val": "100.0% Precision | 95.7% Recall",

        "sec_gov_title": "Kiến trúc và quản trị",
        "sec_gov_badge": "Flat Architecture",
        "gov_design_lbl": "Thiết kế",
        "gov_design_val": "POM tách biệt với Hub",
        "gov_enc_lbl": "Mã hóa tệp",
        "gov_enc_val": "UTF-8 không BOM",
        "gov_sec_lbl": "Bảo mật",
        "gov_sec_val": "Phân tích AST ngoại tuyến",
        "gov_airgap_lbl": "Cơ Chế Cách Ly Độc Lập",
        "gov_airgap_val": "Zero-Leakage Git Hooks & Decoupled Index",

        "sec_timeline_title": "Quy trình kiểm thử AI",
        "sec_timeline_badge": "Mô phỏng",
        "search_step_placeholder": "Tìm kiếm bước thực thi theo vai trò, lệnh hoặc trạng thái...",
        "th_step_idx": "#",
        "th_step_span": "Loại Tác Vụ (Span)",
        "th_step_agent": "Agent / Vai Trò",
        "th_step_op": "Thao Tác Thực Thi",
        "th_step_metrics": "Thời Lượng & Token",
        "th_step_status": "Trạng Thái",
        "th_step_details": "Chi Tiết Kỹ Thuật (OTel & AST)",

        "sec_skills_title": f"Danh mục kỹ năng AI ({total_skills})",
        "sec_skills_badge": "Danh mục",
        "search_skill_placeholder": "Tìm kiếm kỹ năng (tên, chức năng, danh mục)...",
        "filter_all": "Tất Cả",
        "filter_opt": "Tối Ưu Token",
        "filter_auto": "Tự Động Hóa",
        "filter_veri": "Kiểm Định & Phục Hồi",
        "filter_arch": "Kiến Trúc & Đánh Giá",
        "th_sk_id": "Mã Kỹ Năng",
        "th_sk_name": "Tên Kỹ Năng",
        "th_sk_cat": "Danh Mục",
        "th_sk_ver": "Phiên Bản",
        "th_sk_cap": "Khả Năng Nghiệp Vụ Cốt Lõi",

        "footer_text": "Tổng quan chất lượng &bull; Synapse Hub &bull; Bản quyền &copy; Thế Vị (@TeeVee98) &bull; Hệ Thống Kiểm Thử AI Agent Tự Chủ",
    }

    translations_en = {
        "header_title": "Enterprise QA Executive Dashboard",
        "header_subtitle": "Open quality gates to check status or search for a skill by task.",
        "nav_welcome": "Welcome",
        "meta_mode": "Mode: <strong>QA HUB ECOSYSTEM</strong>",
        "meta_gen": f"Generated: <strong>{now_str}</strong>",
        "meta_status": "Check catalog",

        "kpi_dod_lbl": "10 Quality Gates",
        "kpi_dod_sub": "Configured gates",
        "kpi_skills_lbl": "Specialized AI Skills",
        "kpi_skills_sub": "Spanned across 4 Enterprise Categories",
        "kpi_bench_lbl": "Autonomous Healing Benchmark",
        "kpi_bench_sub": f"MTTR: {bench['mttr']} | Avg: {bench['avg_tokens']}",
        "kpi_mut_lbl": "AST Mutation Score",
        "kpi_mut_sub": "Target ≥ 80%",
        "kpi_sec_lbl": "AI Security Verification",
        "kpi_sec_sub": "No scan result",

        "sec_gates_title": "Quality gate catalog",
        "sec_gates_badge": "10 rules",
        "badge_pass": "PASS",

        "sec_bench_title": "QA Eval Benchmark (25 Challenges)",
        "sec_bench_badge": "Reference",
        "bench_res_lbl": "Autonomous Resolution Rate",
        "bench_res_val": f"{bench['resolution_rate']} (Target &ge; 90%)",
        "bench_mttr_lbl": "Mean Time-to-Heal (MTTR)",
        "bench_mttr_val": bench["mttr"],
        "bench_tok_lbl": "Average Token Consumption",
        "bench_tok_val": f"{bench['avg_tokens']} / patch",
        "bench_firewall_lbl": "Safety Action Firewall",
        "bench_firewall_val": bench.get("firewall", "—"),
        "bench_fakepass_lbl": "Fake-Pass Detection Precision",
        "bench_fakepass_val": "100.0% Precision | 95.7% Recall",

        "sec_gov_title": "Architecture & Governance",
        "sec_gov_badge": "Flat Architecture",
        "gov_design_lbl": "Core Architectural Pattern",
        "gov_design_val": "POM tách biệt với Hub",
        "gov_enc_lbl": "Encoding & File Integrity",
        "gov_enc_val": "UTF-8 không BOM",
        "gov_sec_lbl": "Security & Supply Chain",
        "gov_sec_val": "Phân tích AST ngoại tuyến",
        "gov_airgap_lbl": "Repository Isolation Air-Gap",
        "gov_airgap_val": "Zero-Leakage Git Hooks & Decoupled Index",

        "sec_timeline_title": "AI workflow",
        "sec_timeline_badge": "Simulation",
        "search_step_placeholder": "Search steps by agent role, command or status...",
        "th_step_idx": "#",
        "th_step_span": "Span Type",
        "th_step_agent": "Agent / Role",
        "th_step_op": "Operation",
        "th_step_metrics": "Duration & Tokens",
        "th_step_status": "Status",
        "th_step_details": "Technical Details (OTel & AST)",

        "sec_skills_title": f"Specialized AI Agent Skills Catalog ({total_skills} Specialized Skills)",
        "sec_skills_badge": "Catalog",
        "search_skill_placeholder": "Search skills by name, keyword, or category...",
        "filter_all": "All",
        "filter_opt": "Token Optimization",
        "filter_auto": "Test Automation",
        "filter_veri": "Verification & Healing",
        "filter_arch": "Architecture & Review",
        "th_sk_id": "Skill ID",
        "th_sk_name": "Skill Name",
        "th_sk_cat": "Category",
        "th_sk_ver": "Version",
        "th_sk_cap": "Core Capabilities",

        "footer_text": "Enterprise QA Executive Dashboard &bull; Synapse Hub &bull; Copyright &copy; Thế Vị (@TeeVee98) &bull; Autonomous AI Agent Testing Ecosystem",
    }

    _inject_gate_translations(translations_vi, translations_en, gates)
    if skills:
        for i, s in enumerate(skills):
            raw_cat = s.get("category", "general")
            translations_vi[f"sk_{i}_cat"] = CATEGORY_TRANSLATIONS["vi"].get(raw_cat, raw_cat.replace("_", " ").title())
            translations_en[f"sk_{i}_cat"] = CATEGORY_TRANSLATIONS["en"].get(raw_cat, raw_cat.replace("_", " ").title())
            desc_en, desc_vi = _skill_descriptions(s)
            translations_vi[f"sk_{i}_desc"] = desc_vi
            translations_en[f"sk_{i}_desc"] = desc_en
    return translations_vi, translations_en


def _render_hub_content(
    t: Dict[str, str],
    default_lang: str,
    gates_grid_body: str,
    bench: Dict[str, Any],
    skills_table_body: str,
    timeline_section_html: str,
    total_skills: int,
) -> str:
    """Assembles body HTML for Hub Ecosystem Dashboard."""
    return f"""
        <!-- Header -->
        <header>
            <div class="brand-box">
                <!-- hub:logo --><img width="34" height="34" alt="" src="data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCA3NiA3NiIgd2lkdGg9Ijc2IiBoZWlnaHQ9Ijc2IiByb2xlPSJpbWciIGFyaWEtbGFiZWw9IlN5bmFwc2UgSHViIExvZ28iPgogIDxkZWZzPgogICAgPGxpbmVhckdyYWRpZW50IGlkPSJzeW5hcHNlR3JhZCIgeDE9IjAlIiB5MT0iMCUiIHgyPSIxMDAlIiB5Mj0iMTAwJSI+CiAgICAgIDxzdG9wIG9mZnNldD0iMCUiIHN0b3AtY29sb3I9IiM1MUYwQ0UiLz4KICAgICAgPHN0b3Agb2Zmc2V0PSI1MiUiIHN0b3AtY29sb3I9IiM1RDlFRkYiLz4KICAgICAgPHN0b3Agb2Zmc2V0PSIxMDAlIiBzdG9wLWNvbG9yPSIjQTg4QkZGIi8+CiAgICA8L2xpbmVhckdyYWRpZW50PgogICAgPHJhZGlhbEdyYWRpZW50IGlkPSJjb3JlU3BhcmsiIGN4PSI1MCUiIGN5PSI1MCUiIHI9IjUwJSI+CiAgICAgIDxzdG9wIG9mZnNldD0iMCUiIHN0b3AtY29sb3I9IiNGRkZGRkYiIHN0b3Atb3BhY2l0eT0iMSIvPgogICAgICA8c3RvcCBvZmZzZXQ9IjQ1JSIgc3RvcC1jb2xvcj0iIzUxRjBDRSIgc3RvcC1vcGFjaXR5PSIwLjkiLz4KICAgICAgPHN0b3Agb2Zmc2V0PSIxMDAlIiBzdG9wLWNvbG9yPSIjNUQ5RUZGIiBzdG9wLW9wYWNpdHk9IjAiLz4KICAgIDwvcmFkaWFsR3JhZGllbnQ+CiAgPC9kZWZzPgogIDxyZWN0IHg9IjEiIHk9IjEiIHdpZHRoPSI3NCIgaGVpZ2h0PSI3NCIgcng9IjE4IiBmaWxsPSIjMDgwRDE3IiBzdHJva2U9InVybCgjc3luYXBzZUdyYWQpIiBzdHJva2Utd2lkdGg9IjIiLz4KICA8Y2lyY2xlIGN4PSIzOCIgY3k9IjM4IiByPSIyNiIgZmlsbD0ibm9uZSIgc3Ryb2tlPSIjMjQzNDU0IiBzdHJva2Utd2lkdGg9IjEuMiIgc3Ryb2tlLWRhc2hhcnJheT0iMyA0Ii8+CiAgPHBhdGggZD0iTSAyMCAyMyBDIDI5IDE3LCA0NSAxOCwgNTUgMjQiIGZpbGw9Im5vbmUiIHN0cm9rZT0iIzUxRjBDRSIgc3Ryb2tlLXdpZHRoPSIyLjIiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIgb3BhY2l0eT0iMC44NSIvPgogIDxwYXRoIGQ9Ik0gMjEgNTIgQyAzMSA1OCwgNDcgNTksIDU2IDUzIiBmaWxsPSJub25lIiBzdHJva2U9IiNBODhCRkYiIHN0cm9rZS13aWR0aD0iMi4yIiBzdHJva2UtbGluZWNhcD0icm91bmQiIG9wYWNpdHk9IjAuODUiLz4KICA8cGF0aCBkPSJNIDIwIDIzIEMgMjIgMzYsIDMxIDM3LCAzOCAzOCBDIDQ1IDM5LCA1NCA0MCwgNTYgNTMiIGZpbGw9Im5vbmUiIHN0cm9rZT0idXJsKCNzeW5hcHNlR3JhZCkiIHN0cm9rZS13aWR0aD0iMi44IiBzdHJva2UtbGluZWNhcD0icm91bmQiLz4KICA8bGluZSB4MT0iNTUiIHkxPSIyNCIgeDI9IjQzIiB5Mj0iMzMiIHN0cm9rZT0iIzVEOUVGRiIgc3Ryb2tlLXdpZHRoPSIxLjgiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIgb3BhY2l0eT0iMC44Ii8+CiAgPGxpbmUgeDE9IjIxIiB5MT0iNTIiIHgyPSIzMyIgeTI9IjQzIiBzdHJva2U9IiM2MkVBRkYiIHN0cm9rZS13aWR0aD0iMS44IiBzdHJva2UtbGluZWNhcD0icm91bmQiIG9wYWNpdHk9IjAuOCIvPgogIDxjaXJjbGUgY3g9IjIwIiBjeT0iMjMiIHI9IjQuOCIgZmlsbD0iIzBGMTcyRSIgc3Ryb2tlPSIjNTFGMENFIiBzdHJva2Utd2lkdGg9IjIuMiIvPgogIDxjaXJjbGUgY3g9IjU1IiBjeT0iMjQiIHI9IjQuMiIgZmlsbD0iIzBGMTcyRSIgc3Ryb2tlPSIjODRDNEZGIiBzdHJva2Utd2lkdGg9IjIiLz4KICA8Y2lyY2xlIGN4PSIyMSIgY3k9IjUyIiByPSI0LjIiIGZpbGw9IiMwRjE3MkUiIHN0cm9rZT0iIzYyRUFGRiIgc3Ryb2tlLXdpZHRoPSIyIi8+CiAgPGNpcmNsZSBjeD0iNTYiIGN5PSI1MyIgcj0iNC44IiBmaWxsPSIjMEYxNzJFIiBzdHJva2U9IiNBODhCRkYiIHN0cm9rZS13aWR0aD0iMi4yIi8+CiAgPGNpcmNsZSBjeD0iMzgiIGN5PSIzOCIgcj0iMTEiIGZpbGw9InVybCgjY29yZVNwYXJrKSIvPgogIDxjaXJjbGUgY3g9IjM4IiBjeT0iMzgiIHI9IjQuOCIgZmlsbD0iI0VERjVGRiIgc3Ryb2tlPSIjNTFGMENFIiBzdHJva2Utd2lkdGg9IjEuOCIvPgo8L3N2Zz4K"><!-- /hub:logo -->
                <div class="brand-title">
                    <h1 data-i18n="header_title">{t['header_title']}</h1>
                    <p data-i18n="header_subtitle">{t['header_subtitle']}</p>
                </div>
            </div>
            <div class="header-meta">
                <div class="lang-switch">
                    <button id="btn-vi" class="lang-btn {'active' if default_lang == 'vi' else ''}" onclick="setLanguage('vi')">VI</button>
                    <button id="btn-en" class="lang-btn {'active' if default_lang == 'en' else ''}" onclick="setLanguage('en')">EN</button>
                </div>
                <a href="WELCOME.html" class="meta-pill" style="text-decoration:none;" ><svg data-hub-icon="home" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 11l9-8 9 8M5 10v11h5v-7h4v7h5V10"/></svg> <span data-i18n="nav_welcome">{t['nav_welcome']}</span></a>
                <div class="meta-pill" data-i18n="meta_mode">{t['meta_mode']}</div>
                <div class="meta-pill" data-i18n="meta_gen">{t['meta_gen']}</div>
            </div>
        </header>

        <!-- KPI Grid -->
        <div class="kpi-grid">
            <div class="kpi-card">
                <div class="kpi-label" data-i18n="kpi_dod_lbl">{t['kpi_dod_lbl']}</div>
                <div class="kpi-value" style="color: var(--hub-active);">10</div>
                <div class="kpi-subtext" data-i18n="kpi_dod_sub">{t['kpi_dod_sub']}</div>
            </div>
            <div class="kpi-card">
                <div class="kpi-label" data-i18n="kpi_skills_lbl">{t['kpi_skills_lbl']}</div>
                <div class="kpi-value" style="color: var(--accent-indigo);">{total_skills}</div>
                <div class="kpi-subtext" data-i18n="kpi_skills_sub">{t['kpi_skills_sub']}</div>
            </div>
            <div class="kpi-card">
                <div class="kpi-label" data-i18n="kpi_bench_lbl">{t['kpi_bench_lbl']}</div>
                <div class="kpi-value" style="color: var(--accent-cyan);">{bench['resolution_rate']}</div>
                <div class="kpi-subtext" data-i18n="kpi_bench_sub">{t['kpi_bench_sub']}</div>
            </div>
            <div class="kpi-card">
                <div class="kpi-label" data-i18n="kpi_mut_lbl">{t['kpi_mut_lbl']}</div>
                <div class="kpi-value" style="color: var(--hub-text);">{bench['mutation_score']}</div>
                <div class="kpi-subtext" data-i18n="kpi_mut_sub">{t['kpi_mut_sub']}</div>
            </div>
            <div class="kpi-card">
                <div class="kpi-label" data-i18n="kpi_sec_lbl">{t['kpi_sec_lbl']}</div>
                <div class="kpi-value" style="color: var(--hub-muted);">—</div>
                <div class="kpi-subtext" data-i18n="kpi_sec_sub">{t['kpi_sec_sub']}</div>
            </div>
        </div>

        <!-- 10 Quality Gates DoD Sentinel Grid -->
        <details class="report-fold">
            <summary><svg data-hub-icon="shield" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 11l3 3 5-5"/></svg><span data-i18n="sec_gates_title">{t['sec_gates_title']}</span>
                <span class="section-badge" data-i18n="sec_gates_badge">{t['sec_gates_badge']}</span></summary>
        <div class="gates-grid">
            {gates_grid_body}
        </div>
        </details>

        <!-- Split Grid: Benchmark & Telemetry -->
        <div class="split-grid">
            <div class="sec-card">
                <div class="section-header" style="margin-top:0;">
                    <h2 data-i18n="sec_bench_title">{t['sec_bench_title']}</h2>
                    <span class="section-badge" data-i18n="sec_bench_badge">{t['sec_bench_badge']}</span>
                </div>
                <div class="metric-row">
                    <span class="metric-label" data-i18n="bench_res_lbl">{t['bench_res_lbl']}</span>
                    <span class="metric-val" style="color: var(--accent-emerald);" data-i18n="bench_res_val">{t['bench_res_val']}</span>
                </div>
                <div class="metric-row">
                    <span class="metric-label" data-i18n="bench_mttr_lbl">{t['bench_mttr_lbl']}</span>
                    <span class="metric-val" style="color: var(--accent-cyan);" data-i18n="bench_mttr_val">{t['bench_mttr_val']}</span>
                </div>
                <div class="metric-row">
                    <span class="metric-label" data-i18n="bench_tok_lbl">{t['bench_tok_lbl']}</span>
                    <span class="metric-val" style="color: var(--accent-indigo);" data-i18n="bench_tok_val">{t['bench_tok_val']}</span>
                </div>
                <div class="metric-row">
                    <span class="metric-label" data-i18n="bench_firewall_lbl">{t['bench_firewall_lbl']}</span>
                    <span class="metric-val" style="color: var(--hub-muted);" data-i18n="bench_firewall_val">{t['bench_firewall_val']}</span>
                </div>
                <div class="metric-row">
                    <span class="metric-label" data-i18n="bench_fakepass_lbl">{t['bench_fakepass_lbl']}</span>
                    <span class="metric-val" style="color: var(--accent-emerald);" data-i18n="bench_fakepass_val">{t['bench_fakepass_val']}</span>
                </div>
            </div>

            <div class="sec-card">
                <div class="section-header" style="margin-top:0;">
                    <h2 data-i18n="sec_gov_title">{t['sec_gov_title']}</h2>
                    <span class="section-badge" data-i18n="sec_gov_badge">{t['sec_gov_badge']}</span>
                </div>
                <div class="metric-row">
                    <span class="metric-label" data-i18n="gov_design_lbl">{t['gov_design_lbl']}</span>
                    <span class="metric-val" style="color: var(--accent-cyan);" data-i18n="gov_design_val">{t['gov_design_val']}</span>
                </div>
                <div class="metric-row">
                    <span class="metric-label" data-i18n="gov_enc_lbl">{t['gov_enc_lbl']}</span>
                    <span class="metric-val" style="color: var(--accent-emerald);" data-i18n="gov_enc_val">{t['gov_enc_val']}</span>
                </div>
                <div class="metric-row">
                    <span class="metric-label" data-i18n="gov_sec_lbl">{t['gov_sec_lbl']}</span>
                    <span class="metric-val" style="color: var(--accent-emerald);" data-i18n="gov_sec_val">{t['gov_sec_val']}</span>
                </div>
                <div class="metric-row">
                    <span class="metric-label" data-i18n="gov_airgap_lbl">{t['gov_airgap_lbl']}</span>
                    <span class="metric-val" style="color: var(--accent-indigo);" data-i18n="gov_airgap_val">{t['gov_airgap_val']}</span>
                </div>
            </div>
        </div>

        <!-- Agent Swarm Execution Timeline & Step Inspector -->
        <details class="report-fold">
            <summary><svg data-hub-icon="performance" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M2 13h5l3-9 4 16 3-10 2 3h3"/></svg><span data-i18n="sec_timeline_title">{t['sec_timeline_title']}</span>
                <span class="section-badge" data-i18n="sec_timeline_badge">{t['sec_timeline_badge']}</span></summary>
        {timeline_section_html}
        </details>

        <!-- 51 Specialized Skills Catalog -->
        <div class="section-header">
            <h2><svg data-hub-icon="skills" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M10 3l2.5 6.5L19 12l-6.5 2.5L10 21l-2.5-6.5L1 12l6.5-2.5z M19 2v6m-3-3h6"/></svg><span data-i18n="sec_skills_title">{t['sec_skills_title']}</span></h2>
            <span class="section-badge" data-i18n="sec_skills_badge">{t['sec_skills_badge']}</span>
        </div>
        <div class="skills-container">
            <div class="skills-toolbar">
                <input type="text" id="skillSearch" class="search-input" data-i18n-placeholder="search_skill_placeholder" placeholder="{t['search_skill_placeholder']}">
                <div class="filter-buttons">
                    <button class="filter-btn active" aria-pressed="true" onclick="setCategoryFilter(this,'all')" data-i18n="filter_all">{t['filter_all']}</button>
                    <button class="filter-btn" aria-pressed="false" onclick="setCategoryFilter(this,'context_and_optimization')" data-i18n="filter_opt">{t['filter_opt']}</button>
                    <button class="filter-btn" aria-pressed="false" onclick="setCategoryFilter(this,'test_automation_and_execution')" data-i18n="filter_auto">{t['filter_auto']}</button>
                    <button class="filter-btn" aria-pressed="false" onclick="setCategoryFilter(this,'verification_and_resilience')" data-i18n="filter_veri">{t['filter_veri']}</button>
                    <button class="filter-btn" aria-pressed="false" onclick="setCategoryFilter(this,'architecture_and_analysis')" data-i18n="filter_arch">{t['filter_arch']}</button>
                </div>
            </div>
            <table>
                <thead>
                    <tr>
                        <th style="width: 250px;" data-i18n="th_sk_id">{t['th_sk_id']}</th>
                        <th style="width: 220px;" data-i18n="th_sk_name">{t['th_sk_name']}</th>
                        <th style="width: 160px;" data-i18n="th_sk_cat">{t['th_sk_cat']}</th>
                        <th style="width: 90px;" data-i18n="th_sk_ver">{t['th_sk_ver']}</th>
                        <th data-i18n="th_sk_cap">{t['th_sk_cap']}</th>
                    </tr>
                </thead>
                <tbody id="skillsTableBody" data-report-list="skills" data-search="skillSearch">
                    {skills_table_body}
                </tbody>
            </table>
        </div>

        <footer>
            <p data-i18n="footer_text">
                {t['footer_text']}
            </p>
        </footer>
    """


def generate_hub_html(
    manifest: Dict[str, Any],
    bench: Dict[str, Any],
    health: Dict[str, Any],
    default_lang: str = "vi",
) -> str:
    """Renders executive HTML dashboard for the central Synapse-Hub repository with bilingual support."""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    total_skills = manifest.get("totalSkills", len(manifest.get("skills", [])))
    skills = manifest.get("skills", [])

    gates = _get_hub_gates()
    gates_grid_body = _render_gates_cards(gates, default_lang)
    skills_table_body = _build_hub_skills_table(skills, default_lang)
    timeline_section_html = build_swarm_timeline_html(default_lang)

    translations_vi, translations_en = _build_hub_translations(now_str, bench, gates, total_skills=total_skills, skills=skills)
    t = translations_vi if default_lang == "vi" else translations_en

    content_html = _render_hub_content(
        t, default_lang, gates_grid_body, bench, skills_table_body, timeline_section_html, total_skills
    )

    extra_js = """
        function setCategoryFilter(active,cat) {
            for(const btn of document.querySelectorAll('.filter-btn')){
                btn.classList.toggle('active',btn===active);
                btn.setAttribute('aria-pressed',String(btn===active));
            }
            const list=document.getElementById('skillsTableBody');
            list.dataset.category=cat;
            list.dispatchEvent(new Event('report-filter'));
        }
    """

    doc_title = 'Bảng Điều Hành Hệ Sinh Thái Synapse-Hub QA' if default_lang == 'vi' else 'Enterprise QA Hub Ecosystem Dashboard'
    return _render_html_page_wrapper(doc_title, default_lang, content_html, translations_vi, translations_en, extra_js)
