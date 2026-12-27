# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Synapse Hub by Thế Vị (@TeeVee98) | MIT
"""Offline language controls for standalone Hub views.

Only annotated labels belong to the UI. Never translate evidence, commands,
identifiers, filenames, user input or log messages.
"""
from collections.abc import Iterable, Mapping

SWITCH = '<button type="button" id="lang-btn" class="hub-lang">VI / EN</button>'
STYLE = """
.hub-lang{background:transparent;border:1px solid var(--hub-border);color:var(--hub-brand);
 padding:5px 10px;min-height:30px;border-radius:8px;font:600 12px var(--hub-sans);cursor:pointer;white-space:nowrap}
.hub-lang:focus-visible{outline:2px solid currentColor;outline-offset:3px}
header:has(.hub-lang){flex-wrap:wrap;gap:10px}
html[lang=en] [data-only=vi],html[lang=vi] [data-only=en]{display:none}
@media print{#lang-btn{display:none}}
"""
SCRIPT = """
function applyViewLanguage(lang, remember=false){
  if(lang!=='vi' && lang!=='en')return;
  const vi=lang==='vi';
  document.documentElement.lang=lang;
  if(remember)try{localStorage.setItem('synapse_ui_lang',lang)}catch(error){console.debug(error.name)}
  for(const node of document.querySelectorAll('[data-vi]')){
    node.dataset.en ??= node.textContent;
    node.textContent=vi?node.dataset.vi:node.dataset.en;
  }
  for(const node of document.querySelectorAll('[data-vi-label]')){
    node.dataset.enLabel ??= node.getAttribute('aria-label')||node.placeholder;
    const label=vi?node.dataset.viLabel:node.dataset.enLabel;
    node.setAttribute('aria-label',label);
    if(node.hasAttribute('placeholder')){
      node.dataset.enHint ??= node.placeholder;
      node.placeholder=vi?node.dataset.viLabel:node.dataset.enHint;
    }
  }
  const button=document.getElementById('lang-btn');
  button.textContent=vi?'EN':'VI';
  button.setAttribute('aria-label',vi?'Chuyển sang tiếng Anh':'Switch to Vietnamese');
  document.dispatchEvent(new Event('hub-language'));
}
function toggleLanguage(){
  applyViewLanguage(document.documentElement.lang==='vi'?'en':'vi',true);
}
{
  document.getElementById('lang-btn').onclick=toggleLanguage;
  let lang=new URLSearchParams(location.search).get('lang');
  if(!['vi','en'].includes(lang))try{lang=localStorage.getItem('synapse_ui_lang')}catch(error){console.debug(error.name)}
  applyViewLanguage(['vi','en'].includes(lang)?lang:document.documentElement.lang);
}
"""


def priority_findings(items: Iterable[Mapping[str, object]] | None) -> list[Mapping[str, object]]:
    """Preserve input order within severity groups and never mutate source data."""
    return sorted(items or (), key=lambda row: str(row.get("severity")).upper() != "CRITICAL")


PAGE_STYLE = """
.report-pager{display:flex;align-items:center;flex-wrap:wrap;gap:6px;margin:10px 0 14px;
 font:500 13px/1.4 var(--hub-sans);color:var(--hub-muted);font-variant-numeric:tabular-nums}
.report-pager input,.report-pager button{box-sizing:border-box;min-height:34px;max-width:100%;
 font:inherit;color:var(--hub-text);background:var(--hub-rail);border:1px solid var(--hub-border);
 border-radius:8px;padding:6px 10px;margin:0;letter-spacing:normal;text-transform:none}
.report-pager input{flex:1 1 155px;min-width:0;max-width:min(100%,300px)}
.report-pager input::placeholder{color:var(--hub-muted)}
.report-pager button{cursor:pointer}
.report-pager button:disabled{opacity:.55;cursor:default}
.report-pager button:enabled:hover{color:var(--hub-brand);border-color:currentColor}
.report-pager :focus-visible,.report-extra summary:focus-visible{outline:2px solid var(--hub-brand);outline-offset:2px}
.report-pager output{margin-inline-end:auto;padding-inline:4px}
.report-extra summary{cursor:pointer;font-weight:600;color:var(--hub-code);padding:8px 0;overflow-wrap:anywhere}
.report-extra summary::marker{color:var(--hub-brand)}
div[data-report-list]>*,.defect-header>*,.autopsy-header>*{min-width:0;overflow-wrap:anywhere}
@media(max-width:540px){
 .report-pager input{flex-basis:100%;max-width:100%}
 .report-pager output{flex:1 1 90px}
 .metric-row{align-items:flex-start;flex-direction:column;gap:6px;overflow-wrap:anywhere}
}
@media screen and (max-width:720px){
 .report-stack,.report-stack tbody{display:block;width:100%;min-width:0}
 .report-stack thead{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
 .report-stack tbody>tr{display:block;padding:10px 0;border-top:1px solid var(--line,var(--hub-line))}
 .report-stack tbody>tr>td{display:grid;grid-template-columns:32% minmax(0,1fr);gap:10px;
    border:0;padding:4px 0;overflow-wrap:anywhere;text-align:left;align-items:baseline}
 .report-stack td::before{content:attr(data-column);color:var(--muted,var(--hub-muted));font:500 12px/1.5 var(--hub-sans)}
 .report-stack td>*{justify-self:start;max-width:100%;min-width:0;white-space:normal}
}
@media screen{.report-omitted{display:none!important}}
@media print{
 .report-pager,.skills-toolbar,.table-toolbar{display:none!important}
 .table-wrap,.table-container,.skills-container{overflow:visible!important;max-height:none!important}
}
"""

# Enhance complete static evidence only after JS loads. No timers, storage or network.
PAGE_SCRIPT = """
function reportPages(list, size=12) {
  const table=list.closest('table');
  const anchor=table?.closest('.table-wrap') || table || list;
  const rows=Array.from(list.children);
  const external=list.dataset.search && document.getElementById(list.dataset.search);
  const catalog=list.matches('.items-grid');
  const old=anchor.previousElementSibling;
  if(old?.classList.contains('report-pager'))old.remove();
  const headings=table?.tHead?.rows[0]?.cells;
  function labelColumns(){
    if(!headings || headings.length<5 || !rows.length || rows[0].cells.length!==headings.length)return;
    table.classList.add('report-stack');
    const labels=Array.from(headings,h=>h.textContent.trim());
    for(const row of rows){
      for(const cell of row.cells)cell.dataset.column=labels[cell.cellIndex];
    }
  }
  if(rows.length<=size && !external){
    if(table){
      labelColumns();
      list.addEventListener('report-language',labelColumns);
    }
    return;
  }
  if(external && (!rows.length || rows[0].querySelector('td[colspan]'))){
    external.hidden=true;
    return;
  }
  const bar=document.createElement('div');
  bar.className='report-pager';
  const search=external || (!catalog && document.createElement('input'));
  if(search && !external){search.type='search';bar.append(search)}
  const range=document.createElement('output');
  range.setAttribute('aria-live','polite');
  const back=document.createElement('button'), next=document.createElement('button');
  back.type=next.type='button';
  bar.append(range,back,next);
  anchor.before(bar);
  let offset=0, matches=rows;
  function draw(){
    const end=Math.min(offset+size,matches.length);
    range.textContent=matches.length?(offset+1)+'–'+end+' / '+matches.length:
      (document.documentElement.lang==='vi'?'Không có kết quả':'No matches');
    if(Number(list.dataset.total)>rows.length){
      const label=document.documentElement.lang==='vi'?'dòng đầu trong':'shown of';
      range.textContent+=' · '+rows.length+' '+label+' '+list.dataset.total;
    }
    back.disabled=offset===0;
    next.disabled=end>=matches.length;
    back.hidden=next.hidden=matches.length<=size;
    for(let i=offset;i<end;i++)matches[i].classList.remove('report-omitted');
  }
  function move(delta){
    for(const row of matches.slice(offset,offset+size))row.classList.add('report-omitted');
    offset+=delta;
    draw();
    if(back.disabled)next.focus();
    if(next.disabled)back.focus();
  }
  back.onclick=()=>move(-size);
  next.onclick=()=>move(size);
  function filter(reset){
    const query=search?search.value.trim().toLowerCase():'';
    const category=list.dataset.category;
    matches=rows.filter(row=>{
      row.classList.add('report-omitted');
      return (!category || category==='all' || category===row.dataset.category) &&
             (!query || row.textContent.toLowerCase().includes(query));
    });
    if(reset || offset>=matches.length)offset=0;
    draw();
  }
  function translate(){
    labelColumns();
    const vi=document.documentElement.lang==='vi';
    back.textContent=vi?'Trước':'Previous';
    next.textContent=vi?'Sau':'Next';
    if(search){
      if(!external)search.placeholder=vi?'Tìm trong danh sách':'Search this list';
      search.setAttribute('aria-label',search.placeholder);
    }
    filter(false);
  }
  if(search)search.addEventListener('input',()=>filter(true));
  list.addEventListener('report-filter',()=>filter(true));
  list.addEventListener('report-language',translate);
  translate();
}
for(const list of document.querySelectorAll('[data-report-list]')){
  reportPages(list,list.matches('div')?6:12);
}
document.addEventListener('hub-language',()=>{
  for(const list of document.querySelectorAll('[data-report-list]')){
    list.dispatchEvent(new Event('report-language'));
  }
});
{
  let folded=[];
  window.addEventListener('beforeprint',()=>{
    for(const section of document.querySelectorAll('details.report-fold:not([open]),details.report-extra:not([open])')){
      folded.push(section);
      section.open=true;
    }
  });
  window.addEventListener('afterprint',()=>{
    for(const section of folded)section.open=false;
    folded=[];
  });
}
"""
STYLE += PAGE_STYLE
SCRIPT += PAGE_SCRIPT

TOOL_DESCRIPTIONS_VI = {
    "python tools/api/_openapi_parser.py": "Đọc và tách cấu trúc đặc tả OpenAPI / Swagger dùng chung",
    "python tools/core/adapters.py": "Kết nối giữa các kho nhớ và module trong Hub",
    "python tools/lint/agent_canary.py": "Chạy bộ test thử (canary) và đột biến để đo độ ổn định của AI agent",
    "python tools/heal/agentless_patcher.py": "Tự đề xuất bản vá lỗi theo 3 bước cố định, không cần gọi AI",
    "python tools/lint/ai_eval_sentinel.py": "Đánh giá chất lượng câu trả lời RAG và LLM theo NIST AI RMF, ISO 42001",
    "python tools/core/analyze_project.py": "Quét tổng thể môi trường, cấu trúc POM và 11 cổng chất lượng",
    "python tools/api/api_drift_sentinel.py": "So sánh API thực tế với file OpenAPI để phát hiện thay đổi schema làm hỏng client",
    "python tools/api/api_fuzzer.py": "Bắn payload biên và bất thường vào API để tìm lỗi xử lý đầu vào",
    "python tools/heal/assertion_optimizer.py": "Gợi ý tối ưu các lệnh assert yếu hoặc thừa",
    "python tools/heal/ast_assertion_optimizer.py": "Tối ưu assert dựa trên AST và kết quả test đột biến",
    "python tools/context/ast_cache.py": "Lưu cache kết quả kiểm tra AST để các lần quét sau chạy nhanh hơn",
    "python tools/security/asvs_auditor.py": "Rà soát bảo mật ứng dụng theo checklist OWASP ASVS 4.0.3",
    "python tools/core/author_integrity.py": "Kiểm tra thông tin tác giả và bản quyền MIT còn nguyên vẹn",
    "python tools/heal/auto_heal.py": "Tự tìm lại locator bị hỏng dựa trên DOM/AOM",
    "python tools/heal/auto_heal_reflexion.py": "Thử sửa locator nhiều vòng kèm rút kinh nghiệm từ lần fail trước",
    "python tools/orchestration/autogen_qa_broker.py": "Điều phối message giữa nhiều tác nhân test chạy song song",
    "python tools/perf/benchmark_perf_runner.py": "Chạy thử nghiệm hiệu năng cục bộ để đo thông lượng và độ trễ",
    "python tools/context/benchmark_swarm_context.py": "Đo mức tiết kiệm token ngữ cảnh thực tế (mục tiêu >= 40%)",
    "python tools/core/bm25_retriever.py": "Tìm nhanh tài liệu và tri thức nội bộ bằng BM25, không cần thư viện ngoài",
    "python tools/design/break_ui_generator.py": "Sinh dữ liệu biên khó (chuỗi dài, ký tự đặc biệt, số âm) để test UI",
    "python tools/orchestration/browsergym_eval.py": "Chạy benchmark đánh giá web agent trên bộ tác vụ chuẩn",
    "python tools/report/bug_reporter.py": "Tạo báo cáo bug tự động kèm phân tích nguyên nhân gốc (RCA)",
    "python tools/hub/bump_version.py": "Tăng số phiên bản đồng loạt cho toàn bộ file trong Hub",
    "python tools/core/cache_resolver.py": "Tra cứu cache lỗi cũ để gợi ý cách sửa nhanh không tốn token",
    "python tools/perf/chaos_resilience_probe.py": "Giả lập sự cố (chậm, lỗi mạng, đứt kết nối) để test khả năng chịu lỗi",
    "python tools/core/check_env.py": "Kiểm tra máy đã cài đủ Python, Node, Git, Java và trình duyệt chưa",
    "python tools/hub/check_version_sync.py": "Kiểm tra số phiên bản khớp nhau trên mọi file cấu hình và tài liệu",
    "python tools/heal/ci_healing_hook.py": "Tự gắn bước gợi ý sửa locator hỏng vào pipeline CI/CD",
    "python tools/report/ci_summary_generator.py": "Gom kết quả test bắt buộc và bằng chứng release thành bản tóm tắt CI",
    "python tools/core/circuit_breaker.py": "Ngắt sớm khi tốn quá ngưỡng token và chuyển sang model phù hợp hơn",
    "python tools/contrib/cldr_l10n_verifier.py": "Kiểm tra định dạng ngày, tiền tệ, số và fallback ngôn ngữ theo chuẩn CLDR",
    "python tools/core/cli.py": "Lệnh CLI chính (agent-qa) điều phối toàn bộ công cụ của Hub",
    "python tools/core/cli_runtime.py": "Hàm tiện ích dùng chung khi chạy các script CLI",
    "python tools/hub/config_decoupler.py": "Tách riêng cấu hình môi trường và mật khẩu/token ra khỏi code",
    "python tools/context/content_store.py": "Lưu và tìm kiếm nội dung nhanh bằng SQLite FTS5",
    "python tools/context/context_slicer.py": "Cắt gọn phần code liên quan theo AST để gửi ít token hơn",
    "python tools/api/contract_validator.py": "Kiểm tra dữ liệu trao đổi giữa các bước/agent đúng schema hợp đồng",
    "python tools/hub/count_tokens.py": "Đếm lượng token tiêu thụ và ước tính chi phí trên các nền tảng AI",
    "python tools/report/coverage_reporter.py": "Tổng hợp độ phủ test case và yêu cầu theo từng giai đoạn",
    "python tools/security/cvss_calculator.py": "Tính điểm mức độ nghiêm trọng của lỗ hổng bảo mật theo chuẩn CVSS",
    "python tools/contrib/dashboard_generator.py": "Xuất báo cáo HTML tổng quan dự án (bản cũ, đang chuyển sang Portal)",
    "python tools/hub/db_sandbox.py": "Tạo bản snapshot dữ liệu test riêng và dọn sạch khi có xác nhận",
    "python tools/core/debt_harvester.py": "Quét và liệt kê các chỗ TODO, workaround hoặc nợ kỹ thuật trong repo",
    "python tools/contrib/diagram_architect.py": "Vẽ sơ đồ SVG và HTML độc lập không cần kết nối mạng",
    "python tools/core/distill_log.py": "Rút gọn log lỗi đa framework, giữ lại stacktrace chính để giảm token",
    "python tools/hub/distill_skill.py": "Tách và chuẩn hóa quy trình từ tài liệu dài thành skill gọn nhẹ",
    "python tools/api/e2e_flow_prober.py": "Quét luồng E2E và thu thập XPath trên ứng dụng web",
    "python tools/contrib/etl_data_reconciler.py": "Đối chiếu số dòng, schema và giá trị dữ liệu giữa nguồn và đích ETL",
    "python tools/contrib/export_postman_collection.py": "Xuất danh sách test API sang Postman Collection kèm pre-request script",
    "python tools/core/file_lock.py": "Khóa file an toàn đa nền tảng để tránh ghi đè khi chạy song song",
    "python tools/lint/flaky_detector.py": "Phát hiện test hay fail ngẫu nhiên (flaky) và gắn cờ theo dõi/cách ly",
    "python -m tools.core.fsm_middleware": "Kiểm tra đúng thứ tự bước quy trình trước khi cho phép gọi tool",
    "python tools/core/fsm_enforcer.py": "Kiểm soát luồng 5 giai đoạn QA kèm mã xác nhận từng bước",
    "python tools/api/fuzz_payloads.py": "Bộ payload mẫu (XSS, SQLi, ký tự biên) để test kiểm tra đầu vào",
    "python tools/report/generate_allure_report.py": "Tạo báo cáo HTML Allure từ kết quả chạy test",
    "python tools/api/generate_api_matrix.py": "Sinh ma trận test tích cực, biên và tiêu cực từ file OpenAPI/Swagger",
    "python tools/contrib/generate_jmx_plan.py": "Tạo kịch bản load test JMeter 5.x và Locust từ OpenAPI, Postman hoặc HAR",
    "python tools/report/generate_sbom.py": "Xuất danh mục thư viện phụ thuộc (SBOM) chuẩn SPDX 2.3 JSON",
    "python tools/contrib/generate_tc_from_story.py": "Sinh khung kịch bản kiểm thử từ user story",
    "python tools/report/generate_test_reports.py": "Gộp nhiều kết quả test thành báo cáo tổng hợp và bản tóm tắt",
    "python tools/report/generate_tool_catalog.py": "Quét và cập nhật lại file danh mục công cụ TOOL_CATALOG.json",
    "python tools/transpiler/gherkin_suite.py": "Đọc file .feature Gherkin để mở rộng ma trận test và chỉ ra chỗ thiếu phủ",
    "python tools/lint/git_pre_commit_guard.py": "Kiểm tra chuẩn code, UTF-8 và bảo mật ngay trước khi commit",
    "python tools/report/github_pr_annotator.py": "Gắn nhận xét trực tiếp lên dòng code thay đổi trong GitHub PR",
    "python tools/orchestration/goldfish_review.py": "Review đặc tả và BRD với góc nhìn độc lập để soi ra chỗ mập mờ",
    "python tools/heal/heal_pr_automator.py": "Chấm điểm độ tin cậy của bản sửa locator và hỗ trợ mở PR tự động",
    "python tools/perf/heap_leak_analyzer.py": "Phân tích heap snapshot để phát hiện rò rỉ bộ nhớ phía trình duyệt",
    "python tools/heal/heuristic_locator_matcher.py": "So khớp locator thay thế theo 3 tầng quy tắc, không tốn token AI",
    "python tools/hub/hub_publisher.py": "Chạy trọn gói 5 bước đóng gói và phát hành Synapse Hub",
    "python tools/lint/humanize_linter.py": "Kiểm tra tài liệu, phát hiện câu chữ máy móc hoặc sáo rỗng",
    "python tools/core/i18n.py": "Hỗ trợ đa ngôn ngữ Việt/Anh cho các lệnh và thông báo của Hub",
    "python tools/lint/infer_linter.py": "Quét code test phát hiện pass ảo, nuốt lỗi và hard sleep",
    "python tools/core/init_config.py": "Tạo nhanh file cấu hình chuẩn cho dự án kiểm thử mới",
    "python tools/contrib/interview_story.py": "Đặt câu hỏi rà soát user story để lộ giả định ẩn và AC chưa rõ",
    "python tools/contrib/jira_sync.py": "Đồng bộ test case và kết quả 2 chiều với Jira, Xray và Zephyr",
    "python tools/perf/jtl_analyzer.py": "Phân tích file JTL của JMeter (<0.1s) và chấm pass/fail theo SLA",
    "python tools/lint/lint_ai_docs.py": "Kiểm tra link, đường dẫn và tên hàm trong tài liệu không bị lệch với code",
    "python tools/context/lookup_tc.py": "Tra nhanh thông tin test case theo mã hoặc từ khóa",
    "python tools/heal/lookup_xpath.py": "Tra nhanh XPath và selector đã lưu trong kho Page Class",
    "python tools/orchestration/matrix_sharder.py": "Chia bộ test thành nhiều phần chạy song song có thời lượng cân nhau",
    "python tools/mcp/mcp_docx_server.py": "MCP server đọc và kiểm tra file Word (.docx), không cần thư viện ngoài",
    "python tools/mcp/mcp_excel_server.py": "MCP server đọc và kiểm tra file Excel (.xlsx), không cần thư viện ngoài",
    "python tools/mcp/mcp_server.py": "MCP server chính kết nối các công cụ của Hub với IDE/AI chat",
    "python tools/contrib/md_to_xlsx.py": "Chuyển bảng test case Markdown sang file Excel (.xlsx)",
    "python tools/design/mechanical_ui_gate.py": "Mở Chrome headless kiểm tra tràn bố cục và độ tương phản màu UI",
    "python tools/hub/memory_bus.py": "Kênh lưu và đồng bộ bộ nhớ chung cho các tác vụ QA",
    "python tools/lint/micro_mutator.py": "Chèn lỗi giả vào code để kiểm tra bộ test có bắt được lỗi thật không",
    "python tools/lint/mipro_assertion_tuner.py": "Tinh chỉnh prompt sinh assert dựa trên tỷ lệ bắt lỗi thực tế",
    "python tools/perf/mobile_resilience_sentinel.py": "Kiểm tra độ ổn định mobile, OWASP MASVS v2.1 và chỉ số Vitals/MetricKit",
    "python tools/api/network_mock_shield.py": "Chặn và mock API khi test, hỗ trợ giả lập lỗi mạng hoặc timeout",
    "python tools/perf/newman_analyzer.py": "Đọc báo cáo Postman/Newman JSON (<0.1s) để kiểm tra gate trên CI/CD",
    "python tools/perf/observability_tester.py": "Kiểm tra trace OpenTelemetry và tính đầy đủ, sạch sẽ của log",
    "python tools/transpiler/omni_emitter.py": "Sinh script automation theo chuẩn Clean POM phẳng cho nhiều framework",
    "python tools/transpiler/omni_parser.py": "Đọc AST đa ngôn ngữ (0 token) để trích Page Class và luồng test",
    "python tools/transpiler/omni_transpiler.py": "Chuyển đổi code test qua lại giữa Playwright, Selenium và Katalon",
    "python tools/contrib/openxml_guard.py": "Kiểm tra an toàn khi giải nén file OpenXML (.docx/.xlsx), chặn lỗi zip bomb",
    "python tools/context/output_offloader.py": "Lưu riêng log quá dài ra file và chỉ trả về phần tóm tắt cần đọc",
    "python tools/hub/package_release.py": "Đóng gói bản phát hành kèm mã kiểm tra SHA-256",
    "python tools/api/pairwise_generator.py": "Sinh bộ tổ hợp dữ liệu test theo cặp (Pairwise) để giảm số lượng case",
    "python tools/contrib/payment_interop_simulator.py": "Kiểm thử tương thích bản tin thanh toán ISO 8583 và cổng thanh toán",
    "python tools/security/pentest_scope_guard.py": "Khóa phạm vi URL/IP được phép khi chạy quét bảo mật động (DAST)",
    "python tools/report/pinpoint_failure.py": "Đọc JUnit XML (<0.1s) chỉ ra đúng ca test fail và nguyên nhân chính",
    "python tools/lint/pre_bash_guard.py": "Kiểm tra lệnh shell trước khi chạy để chặn thao tác nguy hiểm",
    "python tools/lint/pre_push_guard.py": "Kiểm tra chất lượng và bằng chứng test trước khi cho phép git push",
    "python tools/hub/process_supervisor.py": "Quản lý tiến trình con và dọn tiến trình treo sau khi test xong",
    "python tools/core/project_state.py": "Theo dõi trạng thái dự án và lưu bộ nhớ gọn theo giới hạn token",
    "python tools/core/provider_usage_adapter.py": "Đọc chuẩn hóa số liệu token thực tế từ nhà cung cấp LLM",
    "python tools/orchestration/qa_event_stream.py": "Ghi lại toàn bộ chuỗi thao tác kiểm thử có mã băm để phát lại khi cần",
    "python tools/security/regulatory_compliance.py": "Kiểm tra mức độ tuân thủ các tiêu chuẩn quy định bảo mật",
    "python tools/core/repo_map.py": "Tạo bản đồ cấu trúc repo rút gọn để AI hiểu nhanh codebase",
    "python tools/heal/reversible_sandbox.py": "Chạy thử bản vá trong sandbox có WAL để rollback sạch nếu fail",
    "python tools/hub/rule_harvester.py": "Gom các lỗi lặp lại và bài học mới thành quy tắc phòng ngừa",
    "python tools/core/rules_router.py": "Chỉ nạp đúng bộ quy tắc cần cho task hiện tại để tiết kiệm context",
    "python tools/security/safety_firewall.py": "Chặn cứng các lệnh phá dữ liệu như xóa DB, force push hoặc rm -rf",
    "python tools/report/sarif_exporter.py": "Xuất kết quả quét sang chuẩn SARIF để hiện trực tiếp trên GitHub Security",
    "python tools/security/security_coverage_ledger.py": "Theo dõi danh sách hạng mục bảo mật đã test và còn thiếu",
    "python tools/security/security_scanner.py": "Quét lỗ hổng phụ thuộc Python/NPM và các lỗi bảo mật phổ biến",
    "python tools/orchestration/senior_code_review.py": "Rà soát diff code theo góc nhìn reviewer senior (logic, gọn, an toàn)",
    "python tools/core/setup_project.py": "Tự cài đặt bộ rule phù hợp theo ngôn ngữ và framework của dự án",
    "python tools/hub/skill_canonical_digest.py": "Tính mã SHA-256 chuẩn cho từng skill để kiểm tra lockfile",
    "python tools/lint/skill_collision_guard.py": "Kiểm tra mô tả các skill không bị trùng ý gây định tuyến nhầm",
    "python tools/core/skill_profiles.py": "Quản lý nhóm skill nên bật theo từng loại dự án",
    "python tools/hub/skill_vault.py": "Lưu lại các Page Class và thao tác dùng ổn định để tái sử dụng",
    "python tools/hub/skillspector.py": "Quét skill và config MCP để phát hiện prompt injection hay mã độc",
    "python tools/contrib/slide_deck_exporter.py": "Xuất bộ slide 16:9 dạng HTML/CSS sạch, mở offline",
    "python tools/perf/slow_test_profiler.py": "Đọc JUnit XML để liệt kê các ca test chạy chậm nhất",
    "python tools/design/smart_visual_masker.py": "Che vùng thay đổi động (giờ, banner) khi so ảnh để bớt fail giả",
    "python tools/api/spec_drift_sentinel.py": "Đối chiếu code với đặc tả để phát hiện chức năng bị làm lệch",
    "python tools/orchestration/swe_qa_aci.py": "Hỗ trợ xem và sửa code theo từng đoạn nhỏ, tự check cú pháp trước khi lưu",
    "python tools/orchestration/synapse_observer.py": "Ghi nhận quyết định kỹ thuật và cảnh báo rủi ro trong phiên làm việc",
    "python tools/orchestration/synapse_qa_bench.py": "Bộ đo độ chính xác khi AI chọn và gọi công cụ trong Hub",
    "python tools/core/sync_agent_rules.py": "Đồng bộ quy tắc từ AGENTS.md sang Cursor, Claude, Windsurf và các bridge",
    "python tools/hub/sync_skills_manifest.py": "Cập nhật chính sách và metadata từ các SKILL.md vào manifest",
    "python tools/hub/task_memory_manager.py": "Giữ ghi chú tiến độ task không bị mất khi phiên chat nén ngữ cảnh",
    "python tools/core/telemetry.py": "Ghi log có cấu trúc kèm trace ID chuẩn W3C OpenTelemetry",
    "python tools/report/telemetry_correlator.py": "Ghép độ trễ phía client với chỉ số CPU/RAM server để tìm điểm nghẽn",
    "python tools/contrib/template_excel_exporter.py": "Xuất test case ra Excel theo mẫu sẵn có dropdown Data Validation",
    "python tools/core/test_impact.py": "Tìm đúng các test bị ảnh hưởng bởi diff code nhờ đồ thị AST",
    "python tools/hub/test_memory_os.py": "Quản lý bộ nhớ kiểm thử 3 tầng (ngắn hạn, theo phiên và lưu trữ lâu dài)",
    "python -m tools.design.auto_sanity_engine": "Đối chiếu các bước test tay với HTML hoặc trang Playwright đang chạy",
    "python tools/contrib/tmmi_auditor.py": "Đánh giá mức trưởng thành quy trình kiểm thử theo mô hình TMMi",
    "python tools/contrib/tms_export_core.py": "Xuất test case Markdown sang TestRail (CSV/XML) và Jira Xray (CSV/JSON)",
    "python tools/contrib/tms_sync_bridge.py": "Đồng bộ kết quả test giữa Hub với Jira, Xray, Zephyr và TestRail",
    "python tools/core/token_estimator.py": "Ước tính số token cho nhiều ngôn ngữ (kể cả tiếng Việt)",
    "python tools/context/token_telemetry.py": "Theo dõi lượng token dùng thực tế và thời gian xử lý lỗi (MTTR)",
    "python tools/orchestration/tot_exploratory_tester.py": "Sinh kịch bản test khám phá nhiều nhánh (happy, biên, lỗi) kèm điểm rủi ro",
    "python tools/context/trace_data_flow.py": "Lần theo dữ liệu test tạo ra để đảm bảo có bước dọn dẹp (teardown)",
    "python -m tools.core.session_vault": "Lưu và kiểm tra hạn dùng phiên đăng nhập Playwright cục bộ",
    "python tools/transpiler/traffic_session_converter.py": "Chuyển log mạng HAR đã ghi thành script test API chạy được ngay",
    "python tools/report/trend_analytics.py": "Phân tích xu hướng pass/fail và mức độ flaky qua nhiều lần chạy",
    "python tools/orchestration/typed_prompt_signatures.py": "Khai báo input/output có kiểu rõ ràng để tối ưu prompt kiểm thử",
    "python tools/contrib/ui_server.py": "Chạy web server cục bộ cho Unified Portal và Mission Control",
    "python tools/transpiler/universal_ir.py": "Mô hình dữ liệu test trung gian dùng chung cho nhiều framework",
    "python tools/lint/update_sentinel.py": "Kiểm tra có bản cập nhật mới hoặc lệch phiên bản Synapse Hub hay không",
    "python tools/lint/validate_groovy_scripts.py": "Kiểm tra nhanh cú pháp Groovy và từ khóa POM trước khi chạy Katalon",
    "python tools/hub/validate_host_interop.py": "Kiểm tra cấu hình Hub chạy đúng trên các IDE/host AI khác nhau",
    "python tools/lint/validate_skills_schema.py": "Kiểm tra cấu trúc frontmatter và policy của các file SKILL.md",
    "python tools/api/vcr_cassette_guard.py": "Ghi/phát lại response mạng (VCR) và kiểm tra file cassette không dính secret",
    "python tools/core/verify_all.py": "Chạy toàn bộ 11 cổng chất lượng DoD trước khi merge code",
    "python tools/design/visual_diff_canvas.py": "So sánh ảnh chụp màn hình để bắt lỗi lệch giao diện",
    "python tools/heal/visual_som_helper.py": "Đánh số vùng UI trên ảnh chụp (Set-of-Marks) khi không đọc được DOM/AX",
    "python tools/contrib/vpat_exporter.py": "Tạo báo cáo tuân thủ khả năng tiếp cận VPAT (Section 508, EN 301 549)",
    "python tools/hub/watch_mode.py": "Theo dõi file thay đổi và tự chạy kiểm tra nhanh theo thời gian thực",
    "python tools/contrib/wcag_audit.py": "Kiểm tra khả năng tiếp cận giao diện (accessibility) theo chuẩn WCAG 2.2",
    "python tools/contrib/welcome_page.py": "Adapter tương thích ngược chuyển trang Welcome cũ sang Unified Portal",
    "python tools/orchestration/worktree_manager.py": "Tạo và dọn git worktree riêng cho từng tác vụ để tránh đụng file",
}
