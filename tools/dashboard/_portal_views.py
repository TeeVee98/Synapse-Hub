# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Self-contained Portal overview and keyboard navigation for live and offline pages."""

import base64
import gzip
import io
import json
from pathlib import Path


def load_script(root: Path) -> str:
    source = root / "tools/portal.js"
    if source.is_file():
        return source.read_text(encoding="utf-8")
    bundle = json.loads((root / "assets/theme/theme-bundle.json").read_text(encoding="utf-8"))
    compressed = base64.b64decode(bundle["portalScriptGzip"], validate=True)
    with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as stream:
        raw = stream.read(131073)
    if len(raw) > 131072:
        raise ValueError("Portal script exceeds the offline asset limit")
    return raw.decode("utf-8")


SCRIPT = load_script(Path(__file__).resolve().parents[2])
SEARCH = """
    <dialog id="global-search" aria-labelledby="search-title">
        <form method="dialog" class="row-head">
            <h2 id="search-title" data-vi="Tìm trong Hub">Search Hub</h2>
            <button class="btn" data-vi="Đóng" autofocus>Close</button>
        </form>
        <input id="hub-query" class="search-input" type="search" autocomplete="off"
            aria-label="Search pages, gates, skills and tools" placeholder="Search pages, gates, skills and tools"
            data-vi-label="Tìm trang, cổng, kỹ năng hoặc công cụ" aria-controls="hub-results">
        <p id="result-count" class="meta" role="status"></p>
        <div id="hub-results"></div>
    </dialog>
"""

OVERVIEW = """
    <div class="row-head project-heading">
        <h2 data-vi="Tình trạng dự án">Project health</h2>
        <div class="report-actions">
            <time id="report-time"></time>
            <button id="change-layout" class="btn" data-vi="Tùy chỉnh">Customize</button>
            <button id="refresh-report" class="btn" aria-label="Refresh report" data-vi-label="Cập nhật báo cáo">
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 10a8 8 0 1 0-2 8M20 4v6h-6"/></svg>
            </button>
        </div>
    </div>
    <dialog id="layout-editor" aria-labelledby="layout-title">
        <form method="dialog">
            <div class="row-head"><h2 id="layout-title" data-vi="Tùy chỉnh tổng quan">Customize overview</h2>
                <button class="btn" type="button" id="defaults" data-vi="Mặc định">Reset</button></div>
            <div id="layout-list"></div>
            <details class="transfer">
                <summary data-vi="Dùng bố cục trên máy khác">Use layout on another device</summary>
                <p data-vi="Chỉ chứa bố cục đã lưu và tùy chọn biểu đồ.">Only saved layout and chart preferences are included.</p>
                <button type="button" class="btn" id="share-layout" data-vi="Xuất tệp">Export layout</button>
                <button type="button" class="btn" id="load-layout" data-vi="Nhập tệp">Import layout</button>
                <input type="file" accept=".json" id="layout-file" hidden>
                <button type="button" class="btn" id="link-layout" hidden data-vi="Liên kết tệp">Link file</button>
                <p id="layout-hint" role="status"></p>
            </details>
            <div class="row-head"><button class="btn" value="cancel" data-vi="Hủy">Cancel</button>
                <button class="btn btn-primary" id="save-layout" value="save" data-vi="Lưu bố cục">Save layout</button></div>
        </form>
    </dialog>
    <div id="report-notice" role="status"></div>
    <div class="overview-strip" id="metrics-grid">
        <button onclick="switchTab('tab-gates',true)"><span data-vi="Cổng chất lượng">Quality gates</span>
            <strong id="overview-gates"></strong><small id="gate-context"></small></button>
        <button onclick="switchTab('tab-kpi',true)"><span data-vi="Kiểm thử đạt">Tests passed</span>
            <strong id="overview-passed"></strong><small id="test-context"></small></button>
        <button onclick="switchTab('tab-kpi',true)"><span data-vi="Kiểm thử lỗi">Failed tests</span>
            <strong id="overview-failed"></strong><small id="skip-context"></small></button>
        <button onclick="switchTab('tab-roi',true)"><span data-vi="Giờ tiết kiệm">Hours saved</span>
            <strong id="overview-roi-hours">—</strong><small data-vi="Ước tính · 90 ngày">Estimate · 90 days</small></button>
    </div>
    <div class="insights" id="panel-grid">
        <section class="panel">
            <div class="row-head"><h3 data-vi="Xu hướng kiểm thử">Test trend</h3>
                <div class="trend-controls"><select class="btn" id="trend-window" aria-label="Time range" data-vi-label="Khoảng thời gian">
                    <option value="0" data-vi="Gần đây">Recent</option>
                    <option value="7" data-vi="7 ngày">7 days</option>
                    <option value="30" data-vi="30 ngày">30 days</option>
                    <option value="90" data-vi="90 ngày">90 days</option>
                    <option value="365" data-vi="1 năm">1 year</option>
                </select>
                <select class="btn" id="trend-metric" aria-label="Chart metric" data-vi-label="Chỉ số biểu đồ">
                    <option value="passed" data-vi="Đạt">Passed</option>
                    <option value="failed" data-vi="Lỗi">Failed</option>
                    <option value="rate" data-vi="Tỷ lệ đạt">Pass rate</option>
                    <option value="skipped" data-vi="Bỏ qua">Skipped</option>
                </select></div>
            </div>
            <div id="project-trend"></div>
            <details class="transfer" id="history-tools">
                <summary data-vi="Bổ sung lịch sử">Add history</summary>
                <p data-vi="Chọn báo cáo JSON kiểm tra toàn bộ của cùng dự án. Chỉ giữ ngày và số lượng trong thẻ này.">Choose full verification JSON reports for this project. Only dates and counts are kept in this tab.</p>
                <input type="file" accept=".json" id="history-files" multiple hidden>
                <button class="btn" id="load-history" data-vi="Chọn báo cáo">Select reports</button>
                <button class="btn" id="clear-history" hidden data-vi="Gỡ dữ liệu nhập">Clear imports</button>
                <p id="history-status" role="status"></p>
            </details>
            <details id="diagnosis"><summary></summary><div></div></details>
        </section>
        <section class="panel">
            <h3 data-vi="Cần chú ý">Needs attention</h3>
            <div id="attention"></div>
        </section>
    <section class="panel activity">
        <div class="row-head"><h3 data-vi="Hoạt động gần đây">Recent activity</h3>
            <button class="btn job-open" onclick="openLatest()"></button>
        </div>
        <div class="job-summary" role="status"></div>
        <div id="recent-runs"></div>
    </section>
    </div>
"""

STYLE = """
#ai-info,.transfer {font-size:13px;line-height:1.5;color:var(--hub-muted);margin:10px 0}
#ai-status {color:var(--hub-text);margin-top:6px}
#ai-note,.transfer p {margin:6px 0}
.transfer summary {color:var(--hub-active);cursor:pointer}
.transfer .btn,#ai-provider,#refresh-ai {font-size:13px;padding:6px 9px;margin:2px 0}
.trend-controls {flex-wrap:wrap;max-width:100%}
#layout-editor {width:min(440px,96vw);max-height:92dvh;padding:20px}
#layout-editor h2 {font-size:17px}
#layout-list h3 {margin:14px 0 6px;color:var(--hub-muted);font-size:13px}
#layout-list>div,#layout-list label,.ai-mode,.trend-controls {display:flex;align-items:center;gap:6px}
#layout-list label {flex:1;font-size:14px}
#layout-list>div {padding:4px 0}
#layout-list button {padding:5px 11px;font-size:16px}
#layout-list {margin-bottom:16px}
.ai-mode {font-size:13px;color:var(--hub-muted);margin-bottom:10px}
.ai-mode input,#layout-list input {accent-color:var(--hub-brand);width:16px;height:16px}
#trend-window,#change-layout {font-size:13px;padding:6px 8px;min-height:32px}
#project-trend input {width:100%}
#diagnosis {font-size:13px;margin-top:12px;line-height:1.5}
#diagnosis summary {cursor:pointer;color:var(--hub-active)}
#diagnosis small {color:var(--hub-muted);font-size:12px}
#diagnosis>div {max-height:220px;overflow:auto}
#diagnosis p {font-weight:600;color:var(--hub-fail);margin-bottom:3px}
#panel-grid .full-row {grid-column:1/-1}
#panel-grid>section {min-width:0}
#metrics-grid {grid-template-columns:repeat(var(--count,4),minmax(0,1fr))}
@media(max-width:960px){#metrics-grid {grid-template-columns:repeat(2,minmax(0,1fr))}}
#metrics-grid[data-count="1"] {grid-template-columns:1fr}
@media(max-width:600px){.report-actions{width:100%}.report-actions time{margin-right:auto}.project-heading{gap:6px}}
.nav-category {font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:var(--hub-muted);padding:17px 14px 4px;font-weight:600}
#find-btn svg {fill:none;stroke:currentColor;stroke-width:2}
.inspect-mutation {margin-top:10px;font-size:13px}
#find-btn {gap:10px;color:var(--hub-muted);font-weight:500}
#find-btn kbd {font:12px var(--hub-sans);border:1px solid var(--hub-line);border-radius:5px;padding:1px 5px}
#global-search {width:min(580px,94vw);padding:20px}
#hub-query {width:100%;margin:16px 0 10px;font-size:16px}
#hub-results {overflow:auto;max-height:46vh;padding:5px}
#hub-results button,.overview-strip button,#attention button {font:inherit;text-align:left;cursor:pointer;color:inherit;border:0;background:none}
#hub-results button {display:flex;justify-content:space-between;align-items:center;gap:10px;width:100%;padding:10px;border-radius:8px}
#hub-results button:is(:hover,:focus) {background:var(--hub-card);color:var(--hub-brand)}
#hub-results small {flex:none;color:var(--hub-muted)}
#tab-welcome {--art-height:clamp(108px,9.6vw,150px);font-variant-numeric:tabular-nums}
#tab-welcome .composer {width:min(100%,670px);padding:8px 12px;gap:2px 8px;border-radius:18px;margin-bottom:24px}
#quick-preview .meta {font-size:12px}
.row-head,.report-actions {display:flex;align-items:center;justify-content:space-between;gap:10px}
.row-head {flex-wrap:wrap}
.row-head h2 {font-size:21px;letter-spacing:-.45px;margin:0}
.project-heading {margin-bottom:14px}
.report-actions,#project-trend small,.chart-readout,.overview-strip small,.past-run time {color:var(--hub-muted);font-size:13px}
#report-notice:not(:empty) {font-size:13px;color:var(--hub-muted);margin-bottom:8px}
#refresh-report {padding:8px}
#refresh-report svg {width:16px;height:16px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
.overview-strip,.insights {display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;margin-bottom:14px}
.overview-strip button {display:flex;flex-direction:column;gap:6px;padding:16px 18px;background:var(--hub-card);border-radius:14px;border:1px solid var(--hub-line)}
.overview-strip button:hover {border-color:var(--hub-brand)}
.overview-strip button span {display:flex;justify-content:space-between;align-items:center;width:100%;font-size:14px;font-weight:500}
.overview-strip button span::after {content:'↗';color:var(--hub-muted)}
.overview-strip strong {font-size:clamp(23px,2vw,30px);letter-spacing:-.04em;line-height:1.15}
#overview-roi-hours {color:var(--hub-brand)}
.insights {grid-template-columns:minmax(0,1.35fr) minmax(0,1fr)}
#tab-welcome .panel {background:var(--hub-panel);margin:0;padding:18px 20px;border-radius:14px}
#tab-welcome h3 {font-size:16px;font-weight:600;letter-spacing:-.15px;margin:0}
#trend-metric,.activity .job-open {font-size:13px;padding:6px 10px;min-height:32px}
#project-trend p {margin:10px 0}
#project-trend .meta {margin-top:16px}
.distribution {display:flex;height:10px;overflow:hidden;border-radius:10px;margin:14px 0}
.chart {display:grid;grid-template-columns:auto 1fr;grid-template-rows:1fr 1fr;gap:0 14px;height:85px;margin:6px 0 12px;color:var(--hub-muted);font-size:12px}
.chart span {align-self:center;text-align:right}
.chart-points {grid-area:1/2/3/3;position:relative;margin-right:9px;background:linear-gradient(to bottom,var(--hub-line) 1px,transparent 1px) 0 50%/100% 34%;color:var(--hub-brand)}
.chart[data-metric=failed] .chart-points {color:var(--hub-fail)}
.chart[data-metric=skipped] .chart-points {color:var(--hub-warn)}
.chart svg {width:100%;height:100%;fill:none;stroke:currentColor;stroke-width:2.4;stroke-linejoin:round}
.chart button {position:absolute;transform:translate(-50%,-50%);width:24px;height:24px;border:0;background:none;color:inherit;cursor:pointer}
.chart button::before {content:'';display:block;margin:auto;width:8px;height:8px;background:currentColor;border-radius:50%;box-shadow:0 0 0 3px var(--hub-panel)}
.chart button:is(:focus,:hover)::before {box-shadow:0 0 0 5px var(--hub-glow)}
#attention {margin-top:8px}
#attention button {width:100%;padding:12px 24px 12px 0;display:grid;gap:5px;position:relative}
#attention button+button,.past-run {border-top:1px solid var(--hub-line)}
#attention button::after {content:'›';position:absolute;right:3px;top:calc(50% - 13px);font-size:22px;color:var(--hub-muted)}
#attention button span {color:var(--hub-muted);font-size:13px}
#attention button:hover span {color:var(--hub-text)}
#attention b {font-size:14px;font-weight:600}
.activity .job-summary,.past-run {display:flex;align-items:center;gap:12px;flex-wrap:wrap;font-size:14px;padding:10px 0 0}
.activity .job-summary h2,.past-run span {color:var(--state);font-size:14px;letter-spacing:0;margin:0}
.activity .job-summary p,.past-run time {margin-left:auto;font-size:13px}
.activity .job-summary code {flex-basis:100%}
.past-run {margin-top:10px}
#tab-kpi .provenance-list {display:flex;gap:12px;flex-wrap:wrap;align-items:center}
#tab-kpi .badge-live {display:inline-flex;width:auto}
#tab-kpi .report-extra {margin-top:10px}
#tab-kpi .stat-card {border-radius:14px}
#tab-chat .chat-msg-agent {white-space:pre-wrap;line-height:1.55}
.chat-link {align-self:flex-start}
@media(min-width:761px){.compact .nav-category{display:none}}
@media(max-width:1120px){.overview-strip,.insights {gap:10px}.overview-strip button {padding:14px 12px}}
@media(max-width:960px){.overview-strip {grid-template-columns:repeat(2,minmax(0,1fr))}.insights {grid-template-columns:1fr}#find-btn kbd {display:none}}
@media(max-width:760px){
    #tab-welcome {--art-height:104px}
    #tab-welcome .composer {margin-bottom:16px;padding:8px}
    #find-btn span,.header-actions #connection {display:none}
    #find-btn {padding:7px}
    .project-heading h2 {font-size:17px}
    .report-actions {font-size:11px;gap:6px}
    .nav-category {padding-top:10px}
    #tab-welcome .panel {padding:15px}
    .overview-strip button {gap:4px}
    .overview-strip button span,.overview-strip small {font-size:12px}
    .activity .job-summary p,.past-run time {flex-basis:100%;margin:0}
    .activity .job-summary {gap:6px}
}
@media(max-width:420px){
    .header {padding:0 8px}
    .header .title-group h1 {font-size:14px}
    .header .title-group img {width:22px;height:22px}
    .header-actions .btn {padding:6px}
    .project-heading {gap:5px}
    .project-heading h2 {font-size:16px}
    .overview-strip button span::after {display:none}
    #quick-request {grid-column:1/-1}
    #quick-preview .btn-primary {grid-area:2/2}
    #quick-preview .meta {grid-area:2/1;flex-direction:column;align-items:flex-start;gap:2px;font-size:11px}
    #quick-preview .meta span {text-align:left}
    #tab-welcome .composer {gap:2px}
}
@media(max-width:359px){
    .header .title-group h1 {font-size:13px}
    .header-actions .btn {padding:4px}
    .report-actions {width:100%}
}
"""
