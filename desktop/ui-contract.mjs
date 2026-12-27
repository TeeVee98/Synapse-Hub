// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import { createRequire } from "node:module";
import os from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);

function loadPlaywright() {
  const candidates = [
    process.env.SYNAPSE_PLAYWRIGHT_PATH,
    "playwright-core",
    path.join(here, "node_modules/playwright-core"),
    path.join(os.homedir(), "Library/Caches/synapse-tauri-build/node_modules/playwright-core"),
    "/opt/homebrew/lib/node_modules/@playwright/test/node_modules/playwright-core",
  ].filter(Boolean);
  for (const candidate of candidates) {
    try {
      return require(candidate);
    } catch (err) {
      if (err && err.code !== "MODULE_NOT_FOUND") throw err;
    }
  }
  throw new Error("Unable to locate playwright-core. Install it or set NODE_PATH.");
}

function resolvePython() {
  if (process.env.PYTHON) return process.env.PYTHON;
  const venvPy = path.join(
    here,
    "..",
    process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python"
  );
  if (fs.existsSync(venvPy)) return venvPy;
  const cached = path.join(os.homedir(), "Library/Caches/synapse-tauri-build/buildpy/bin/python3");
  if (fs.existsSync(cached)) return cached;
  return process.platform === "win32" ? "python" : "python3";
}

const { chromium } = loadPlaywright();

const LAYOUT_SENSOR_JS = `
window.probeRectOverlap = function probeRectOverlap(els) {
  const rects = [...(els || [])]
    .filter(el => el && el.getBoundingClientRect)
    .map(el => ({ id: el.id || el.textContent?.trim().slice(0, 24) || el.tagName, r: el.getBoundingClientRect() }))
    .filter(item => item.r.width > 0.5 && item.r.height > 0.5);
  const hits = [];
  for (let i = 0; i < rects.length; i++) {
    for (let j = i + 1; j < rects.length; j++) {
      const a = rects[i].r, b = rects[j].r;
      const ix = Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left));
      const iy = Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));
      if (ix * iy > 1) hits.push({ a: rects[i].id, b: rects[j].id, area: Math.round(ix * iy) });
    }
  }
  return hits;
};
window.probeCardClipping = function probeCardClipping(cards) {
  const hits = [];
  for (const card of [...(cards || [])]) {
    if (!card || !card.getBoundingClientRect) continue;
    const cr = card.getBoundingClientRect();
    if (cr.width <= 0 || cr.height <= 0) continue;
    let overflowPx = Math.max(0, card.scrollHeight - card.clientHeight);
    for (const child of card.querySelectorAll("*")) {
      const r = child.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) overflowPx = Math.max(overflowPx, r.bottom - cr.bottom);
    }
    if (overflowPx > 1) {
      hits.push({ id: card.dataset?.skill || card.textContent?.trim().slice(0, 24) || card.tagName, overflowPx: Math.round(overflowPx) });
    }
  }
  return hits;
};
window.probeLastRowReachable = function probeLastRowReachable(container, row) {
  if (!container || !row) return { reachable: false, reason: "missing_element" };
  const ov = getComputedStyle(container).overflowY;
  const userScrollable = ov === "auto" || ov === "scroll";
  if (userScrollable) {
    container.scrollTop = container.scrollHeight;
  }
  const cr = container.getBoundingClientRect();
  const rr = row.getBoundingClientRect();
  const inContainer = rr.bottom <= cr.bottom + 1.5 && rr.top >= cr.top - 1.5;
  const inViewport = rr.bottom <= window.innerHeight + 1.5;
  return {
    reachable: inContainer && inViewport,
    userScrollable,
    rowBottom: Math.round(rr.bottom),
    containerBottom: Math.round(cr.bottom),
    viewportHeight: window.innerHeight,
    overflow: ov,
  };
};
`;

async function captureStudioPhaseAAudit(browser, stageDir, auditDir) {
  fs.mkdirSync(auditDir, { recursive: true });
  const skillsRaw = JSON.parse(fs.readFileSync(path.join(here, "..", "skills_index.json"), "utf8"));
  const skillsList = (skillsRaw.skills || skillsRaw).slice(0, 52).map(s => ({
    id: s.id,
    domain: s.domain || "01-web-automation",
    summary: s.description || s.summary || s.id,
  }));
  const reqs18 = Array.from({ length: 18 }, (_, i) => ({
    external_id: "AC-" + String(i + 1).padStart(2, "0"),
    title: "Requirement " + (i + 1) + " — Kiểm tra dữ liệu đầu vào hợp lệ",
    body: "Verify behavior for requirement AC-" + (i + 1),
    doc_version: "1.0",
    source_anchor: "spec:" + (i + 1),
    content_digest: "dig_" + (i + 1),
    conflict_flag: false,
  }));
  const covRows18 = reqs18.map((r, i) => ({
    requirement_id: r.external_id,
    state: i === 0 ? "untested" : (i % 4 === 1 ? "proposed" : i % 4 === 2 ? "reviewed" : "stale"),
    linked_cases: i === 0 ? [] : ["TC-" + String(i).padStart(2, "0")],
    missing_oracle: i === 2,
    content_digest: r.content_digest,
  }));
  const ctx = await browser.newContext({ viewport: { width: 840, height: 610 }, colorScheme: "dark" });
  const page = await ctx.newPage();
  page.setDefaultTimeout(4000);
  await page.addInitScript(({ skillsList, reqs18, covRows18 }) => {
    localStorage.setItem("language", "vi");
    window.__TAURI__ = {
      core: {
        invoke: async (action, { input } = {}) => {
          if (action === "studio") {
            if (input.op === "catalog") return { skills: skillsList, sources: [{ id: "codex_cli", installed: true }, { id: "deterministic_only", installed: true }] };
            return { ok: true };
          }
          const op = input?.op;
          if (op === "view") return { enabled: true, level: "ok", used: 1024, limit: 268435456, observations: 12, archives: 1, projects: { "1": "Shop Demo" }, queue: { rows: [], sources: [1], total: 0, page_size: 100, page: 0, classified: 0, pending: 0, matches: 0, used: 1024 }, recent: [], reports: [], entries: [{ id: "e1", scope: 1, name: "junit.xml", kind: "junit", at: 1780000000 }] };
          if (op === "qc_capabilities") return { offline_only: true, schema_version: 1, enabled_ops: ["qc_capabilities", "qc_project_list", "qc_project_save", "qc_requirement_list", "qc_requirement_save", "qc_case_list", "qc_case_save", "qc_case_approve", "qc_suite_list", "qc_suite_save", "qc_coverage_view", "qc_run_list", "qc_run_start", "qc_run_step", "qc_run_finish", "qc_run_retest", "qc_finding_list", "qc_finding_save", "qc_run_attach", "qc_run_summary", "qc_report_summary", "qc_report_export"] };
          if (op === "qc_project_list") return { projects: [{ project_id: "p_audit", name: "Audit Demo", revision: 1 }] };
          if (op === "qc_requirement_list") return { requirements: reqs18 };
          if (op === "qc_case_list") return { cases: [{ project_id: "p_audit", case_id: "TC-01", revision: 1, row_version: 1, status: "approved", title: "Verify checkout", priority: "P0", preconditions: "", test_data: "", requirement_refs: ["AC-02"], steps: [{ ordinal: 1, action: "Click Pay", expected: "Receipt shown" }] }] };
          if (op === "qc_suite_list") return { suites: [{ suite_id: "smoke", name: "Smoke", cases: [["TC-01", 1]] }] };
          if (op === "qc_coverage_view") return { designed: 0, total: 18, verified_passed: 0, design_ratio: "0/18", verified_ratio: "0/18", candidate_build: "B1", rows: covRows18 };
          if (op === "qc_run_list") return { runs: [{ run_id: "run_1", project_id: "p_audit", build_id: "B1", environment: "staging", status: "active", attempts: [{ attempt_id: "att_1", case_id: "TC-01", case_revision: 1, title: "Verify checkout", build_id: "B1", result: "failed", row_version: 1, steps: [{ ordinal: 1, action: "Click Pay", expected: "Receipt shown", actual: "500 error", verdict: "failed", reason: "Server error" }] }] }] };
          if (op === "qc_finding_list") return { findings: [] };
          if (op === "qc_report_summary") return { project_id: "p_audit", build_id: "B1", snapshot_id: "snap_1", manual: { pass_ratio: "0/1", denominator: 1, blocked: 0, skipped: 0 }, vault: { attached: false, observations: 0, sample_limit: 100 }, performance: { attached: false, samples: 0 }, stale_gaps: [] };
          return { ok: true };
        },
      },
    };
  }, { skillsList, reqs18, covRows18 });
  await page.goto(pathToFileURL(path.join(stageDir, "index.html")).href);
  await page.addScriptTag({ content: LAYOUT_SENSOR_JS });
  await page.locator("#tab-cases").waitFor({ state: "visible" });
  const metrics = { capturedAt: new Date().toISOString(), viewport: { width: 840, height: 610 }, lang: "vi", scheme: "dark" };
  // Skills 52 cards
  await page.locator("#tab-skills").click();
  await page.locator(".skill").first().waitFor({ state: "visible" });
  metrics.skillsClipped = await page.evaluate(() => window.probeCardClipping(document.querySelectorAll(".skill")).length);
  metrics.skillsCount = await page.locator(".skill").count();
  await page.screenshot({ path: path.join(auditDir, "skills-vi-dark-840x610.png") });
  // Cases split pane
  await page.locator("#tab-cases").click();
  await page.locator("#qcSubCases").click();
  metrics.splitLeftPx = await page.evaluate(() => Math.round(document.querySelector("#cases aside")?.getBoundingClientRect().width || 0));
  await page.screenshot({ path: path.join(auditDir, "cases-split-vi-dark-840x610.png") });
  // Requirements 18 rows
  await page.locator("#qcSubReqs").click();
  metrics.reqsLastRow = await page.evaluate(() => {
    const box = document.querySelector("#cases .card.scroll");
    const rows = document.querySelectorAll("#cases tbody tr");
    return window.probeLastRowReachable(box, rows[rows.length - 1]);
  });
  await page.screenshot({ path: path.join(auditDir, "requirements-vi-dark-840x610.png") });
  // Coverage 18 rows + AC-01 false-positive check
  await page.locator("#qcSubCoverage").click();
  metrics.coverageLastRow = await page.evaluate(() => {
    const box = document.querySelector("#cases .card.scroll");
    const rows = document.querySelectorAll("#cases tbody tr");
    return window.probeLastRowReachable(box, rows[rows.length - 1]);
  });
  metrics.ac01RowText = await page.locator("#cases tbody tr").first().innerText();
  await page.screenshot({ path: path.join(auditDir, "coverage-vi-dark-840x610.png") });
  // Manual runs controls overlap at 840x610
  await page.locator("#tab-runs").click();
  await page.locator("#qcFinishAttemptBtn").waitFor({ state: "visible" });
  metrics.runsControlOverlaps = await page.evaluate(() => window.probeRectOverlap(document.querySelectorAll("#runs .controls button")).length);
  await page.screenshot({ path: path.join(auditDir, "runs-vi-dark-840x610.png") });
  // EN light skills & runs at 1150x776
  await page.setViewportSize({ width: 1150, height: 776 });
  await page.emulateMedia({ colorScheme: "light" });
  await page.locator("#en").click();
  await page.locator("#tab-skills").click();
  metrics.skillsClippedEnLight = await page.evaluate(() => window.probeCardClipping(document.querySelectorAll(".skill")).length);
  await page.screenshot({ path: path.join(auditDir, "skills-en-light-1150x776.png") });
  await page.locator("#tab-dashboard").click();
  await page.screenshot({ path: path.join(auditDir, "dashboard-en-light-1150x776.png") });
  fs.writeFileSync(path.join(auditDir, "metrics.json"), JSON.stringify(metrics, null, 2), "utf8");
  await ctx.close();
}

const stageDir = fs.mkdtempSync(path.join(os.tmpdir(), "synapse-ui-contract-"));
let browser;
try {
  execFileSync(resolvePython(), [path.join(here, "package.py"), "--stage-ui", stageDir], { stdio: "pipe" });
  browser = await chromium.launch({ channel: "chrome", headless: true });
 const page=await browser.newPage({viewport:{width:1150,height:776}});
 page.setDefaultTimeout(3000);
 const errors=[];
 page.on("pageerror",e=>errors.push(e.message));
 const requests=[];
 page.on("request",r=>{if(!r.url().startsWith("file:")) requests.push(r.url())});
 await page.addInitScript(()=>{
  const records=Array.from({length:67},(_,i)=>({id:"sample."+i,day:20800,source:i%2+1,origin:i%2?"local":"ci",
   token:"00000"+i,attempt:1,duration:1335,position:i,outcome:"fail",occurrences:3,retry:i%2?null:"pass",version:0,label:"pending",
   detail:{title:["TC_031 • Verify checkout summary after adding two items to the cart","TC_047 • Apply a discount code to a booking","TC_082 • Change guest information","TC_103 • Verify the shopping cart total"][i%4],
    message:"Error: Expected checkout summary to be visible.\nExpected: 2 items\nReceived: 1 item\n\nCall log:\n  - waiting for cart summary <img src=x onerror=alert(1)>"}}));
  window.calls=[];
  window.__TAURI__={core:{invoke:async(action,{input}={})=>{
    if(action==="studio"){
      window.commands??=[];
      window.commands.push(input);
      if(input.op==="catalog")return {skills:[{id:"manual",domain:"workflow",summary:"/manual"}],
        sources:[{id:"codex_cli",installed:true},{id:"deterministic_only",installed:true}]};
      if(input.op==="models")return {resolved:"codex_cli",models:[{id:"sample",label:"Sample",fast:true,efforts:["high"]}]};
      if(input.op==="events")return {events:[{event:"chat_done",chat:true,text:"**Answer** <img src=x>"}],cursor:1,running:false};
      if(input.op==="chat"||input.op==="run")return {ok:true};
      if(input.op==="stop")return {ok:true};
      if(input.op==="record-start")return {ok:true,recording:true,verified:false,exportable:false};
      if(input.op==="record-stop")return {ok:true,recording:false,verified:false,exportable:false,steps:[{action:"click",target:"#btn",verified:false},{action:"fill",target:"#user",value:"{{INPUT_1}}",verified:false}]};
      if(input.op==="record-discard")return {ok:true,discarded:true,verified:false,exportable:false};
      throw Error("Unexpected command");
    }
    if(action==="choose")return "/sample/QA";
    window.calls.push(input.op);
    if(input.op==="preview")return {hints:["Playwright"],formats:["XML"],folders:["/sample/QA/reports"]};
    if(input.op==="set"){
      let r=records.find(r=>r.id===input.id); assertVersion(r,input);r.label=input.label;r.version++;
    }
    function assertVersion(r,input){if(!r||r.version!==input.version)throw "stale";}
    const rows=records.filter(r=>(!input.source||input.source===r.source)&&
      (input.filter==="all"||(input.filter==="reviewed"?r.label!=="pending":r.label===(input.filter||"pending"))));
    const pending=records.filter(r=>r.label==="pending").length;
    const queue={rows,sources:[1,2],total:67,page_size:100,page:0,classified:67-pending,pending,matches:rows.length,used:39400000};
    if(["list","set"].includes(input.op))return structuredClone(queue);
    return structuredClone({enabled:true,level:"ok",used:39400000,limit:268435456,observations:276590,archives:131,
      projects:{"1":"Shop Demo","2":"Hotel Demo"},queue,recent:records,reports:[{framework:"k6",format:"JSON",requests:50,failures:1,source:2,day:20800,origin:"local",avg:30,p95:70}],
      entries:[{id:"1",scope:1,name:"42 / playwright-report",ci:true,kind:"playwright",at:1780000000},
       {id:"2",scope:2,name:"/sample/Hotel Demo/allure-results",kind:"allure",at:0}]});
  }}};
 });
 await page.goto(pathToFileURL(path.join(stageDir, "index.html")).href);
 await page.locator("#tab-review").waitFor();
 const click=selector=>page.locator(selector).click();
 const capture=async name=>{if(process.env.PREVIEW) await page.screenshot({path:process.env.PREVIEW+"/"+name+".png"})};
 const pixels=async()=>page.evaluate(()=>({width:document.body.scrollWidth,height:document.body.scrollHeight,view:[innerWidth,innerHeight]}));
 await page.locator("#dashboard").waitFor();
 assert.equal(await page.locator("html").getAttribute("lang"),"en");
 await capture("dashboard");
 await click("#tab-review");
 await page.locator("#caseTitle").waitFor();
 assert.equal(await page.locator("#save").isDisabled(),true);
 assert.equal(await page.locator("img[src=x]").count(),0);
 await capture("review");
 await click("#expand");
 assert.match(await page.locator("dialog[open]").innerText(),/Received: 1 item/);
 await page.keyboard.press("Escape");
 await page.locator("#query").fill("Received: 1 item");
 assert.equal(await page.locator("#queue button").count(),67);
 await page.locator("#query").fill("missing text");
 assert.equal(await page.locator("#queue button").count(),0);
 await page.locator("#query").fill("");
 await click("#skip");
 assert.match(await page.locator("#caseTitle").innerText(),/TC_047/);
 await page.keyboard.press("2");
 assert.equal(await page.locator("#save").isEnabled(),true);
 const perf=await page.evaluate(async()=>{
  const times=[];
  for(let i=0;i<48;i++){
    const target=["projects","results","reports","review"][i%4];
    const start=performance.now();
    document.querySelector("#tab-"+target).click();
    if(!document.getElementById(target).getClientRects().length) throw Error(target);
    times.push(performance.now()-start);
    await new Promise(r=>requestAnimationFrame(r));
  }
  return {p95:times.sort((a,b)=>a-b)[45],max:Math.max(...times),calls:window.calls};
 });
 assert.deepEqual(perf.calls.filter(c=>c!=="qc_capabilities"),["view"]);
 assert.equal(await page.locator("#save").isEnabled(),true);
 await page.keyboard.press("Control+Enter");
 await page.waitForFunction(()=>window.calls.includes("set"));
 await page.locator("#filter").selectOption("reviewed");
 await page.waitForFunction(()=>document.querySelector("#reopen")?.getClientRects().length);
 await click("#reopen");
 await page.waitForFunction(()=>window.calls.filter(c=>c==="set").length===2);
 await page.locator("#filter").selectOption("pending");
 await page.setViewportSize({width:840,height:610});
 await capture("small");
 assert.ok(await page.locator("#save").evaluate(b=>b.getBoundingClientRect().bottom<innerHeight));
 await page.locator("#tab-review").focus();
 await page.keyboard.press("ArrowRight");
 assert.equal(await page.locator("#tab-reports").getAttribute("aria-selected"),"true");
 const layout=await pixels();
 assert.ok(layout.width<=840 && layout.height<=610,JSON.stringify(layout));
 for(const tab of ["results","reports","projects"]){
   await click("#tab-"+tab);
   if(tab==="projects") await click("#qcProjectsSubSources");
   assert.ok((await page.locator("#"+tab).innerText()).includes("Demo"));
 }
 await page.setViewportSize({width:1150,height:776});
 await capture("sources");
 await click("#add");
 await click("#detect");
 await page.locator("dialog[open] input[type=checkbox]").waitFor();
 assert.equal(await page.locator("dialog[open] input[type=checkbox]").isChecked(),false);
 await page.keyboard.press("Escape");
 await page.emulateMedia({colorScheme:"dark",reducedMotion:"reduce"});
 await click("#tab-review");
 await capture("dark");
 assert.equal(await page.evaluate(()=>message({event:"step_done",ok:false,live:true,evidence_chain_valid:true}).textContent.includes(t("verified"))),false);
 await click("#vi");
 assert.equal(await page.locator("html").getAttribute("lang"),"vi");
 assert.equal(await page.locator("#tab-chat").innerText(),await page.evaluate(()=>VI.chat));
 await click("#en");
 await page.getByRole("button",{name:"Ask AI"}).click();
 const preview=await page.locator("dialog pre").innerText();
 assert.ok(preview.includes("1,335 ms")&&!/TC_|Received|Demo/.test(preview));
 await page.getByRole("button",{name:"Add to draft"}).click();
 await page.locator("#connect").waitFor();
 assert.equal(await page.locator("#chat textarea").inputValue(),preview);
 assert.deepEqual(await page.evaluate(()=>window.commands.map(c=>c.op)),["catalog"]);
 await click("#tab-skills");
 await click(".skill");
 await page.getByRole("button",{name:"Use in Chat"}).click();
 await click("#connect");
 await page.getByRole("button",{name:"Allow",exact:true}).click();
 await page.getByLabel("Model",{exact:true}).selectOption("sample");
 await page.getByLabel("Reasoning",{exact:true}).selectOption("high");
 await click("#chat .toggle");
 await capture("chat");
 await page.getByRole("button",{name:"Send",exact:true}).click();
 await page.locator(".answer").waitFor();
 assert.equal(await page.locator(".answer img").count(),0);
 const sent=await page.evaluate(()=>window.commands.find(c=>c.op==="chat"));
 assert.ok(sent.allow_ai&&!sent.allow_browser&&sent.body.fast);
 assert.equal(sent.body.goal,preview);
 assert.equal(sent.body.effort,"high");
 assert.deepEqual(sent.body.skills,["manual"]);
 // Computer control was retired. Even a previously granted profile cannot start a run.
 const assertChatOnly=async()=>{
   assert.equal(await page.locator("#computer,#tab-computer,#cuModeGuide,#cuManagePermBtn").count(),0);
   assert.equal(await page.locator("#recordToggleBtn,#recordingBanner,#recordStopBtn,#recordAssertionInput,#reviewRecordingBtn,#recordDiscardBtn").count(),0);
   assert.equal(await page.getByRole("button",{name:"Use in browser"}).count(),0);
   assert.equal(await page.evaluate(()=>typeof window.openCaseInStudio),"undefined");
   const before=await page.evaluate(()=>active);
   await page.evaluate(()=>switchTab("computer"));
   assert.equal(await page.evaluate(()=>active),before);
   const rejected=await page.evaluate(async()=>{
     const denied=[];
     for(const op of ["run","record-start","record-stop","record-discard","panel-intent","upload","export","screenshot","confirm","retry","redirect","close-browser"]){
       try{await studio(op,{},{allow_browser:true})}
       catch(err){if(err.code==="denied")denied.push(op);else throw err}
     }
     return denied;
   });
   assert.equal(rejected.length,12);
   assert.equal(await page.evaluate(()=>(window.commands||[]).some(c=>c.allow_browser||c.op==="run")),false);
   await click("#settings");
   assert.equal(await page.locator("#forgetComputerUse").count(),0);
   assert.doesNotMatch(await page.locator("#modal").innerText(),/Computer Use/i);
   await page.keyboard.press("Escape");
 };
 await assertChatOnly();
 await page.evaluate(()=>localStorage.setItem("studio.computerUse.v1","allowed"));
 await page.reload();
 await page.locator("#dashboard").waitFor();
 await assertChatOnly();
 await page.evaluate(()=>localStorage.removeItem("studio.computerUse.v1"));
 await click("#tab-reports");
 await click("#qcReportsSubPerf");
 assert.match(await page.locator("#performanceContent").innerText(),/k6/);
 await page.evaluate(()=>switchTab("performance"));
 assert.equal(await page.locator("#reports").isVisible(),true);
 assert.equal(await page.locator("#qcReportsSubPerf").getAttribute("aria-current"),"page");
 await page.evaluate(()=>switchTab("sources"));
 assert.equal(await page.locator("#projects").isVisible(),true);
 assert.equal(await page.locator("#qcProjectsSubSources").getAttribute("aria-current"),"page");
 await click("#qcProjectsSubLocal");
 await click("#tab-reports");
 await click("#qcReportsSubSummary");
 await page.setViewportSize({width:840,height:610});
 await click("#vi");
 for(const tab of ["dashboard","projects","skills","chat","reports","review"]){
   await click("#tab-"+tab);
   const size=await pixels();
   assert.ok(size.width<=840&&size.height<=610,tab);
 }
 await page.reload();
 await page.locator("#dashboard").waitFor();
 assert.equal(await page.locator("html").getAttribute("lang"),"vi");
 // M4: Verify workflow-grouped navigation parity, rail collapse persistence, assistant drawer focus return, and draft retention.
 const groups=await page.locator("nav .group").allInnerTexts();
 assert.ok(groups.length>=7,"Expected grouped QA workflow sections, got: "+JSON.stringify(groups));
 const tabIds=await page.locator("nav [role=tab]").evaluateAll(nodes=>nodes.map(n=>n.id));
 for(const id of ["tab-dashboard","tab-review","tab-results","tab-reports","tab-projects","tab-chat","tab-skills"]){
   assert.ok(tabIds.includes(id),"Missing legacy tab "+id);
 }
 await page.setViewportSize({width:1150,height:776});
 await click("#en");
 await click("#toggleRail");
 assert.equal(await page.evaluate(()=>document.body.classList.contains("rail-collapsed")),true);
 assert.equal(await page.locator("#toggleRail").getAttribute("aria-expanded"),"false");
 await page.reload();
 await page.locator("#dashboard").waitFor();
 assert.equal(await page.evaluate(()=>document.body.classList.contains("rail-collapsed")),true);
 await click("#toggleRail");
 assert.equal(await page.evaluate(()=>document.body.classList.contains("rail-collapsed")),false);
 await click("#tab-chat");
 await page.locator("#chat textarea").fill("Keep this draft");
 await click("#tab-review");
 await page.locator("#openAssistant").focus();
 await click("#openAssistant");
 await page.locator("#assistantDrawer").waitFor({state:"visible"});
 const drawerText=await page.locator("#assistantDrawer").innerText();
 assert.match(drawerText,/AI guidance only/i);
 assert.match(drawerText,/No private QA data/i);
 assert.match(drawerText,/Recommended skills/i);
 await page.keyboard.press("Escape");
 await page.locator("#assistantDrawer").waitFor({state:"hidden"});
 assert.equal(await page.evaluate(()=>document.activeElement?.id),"openAssistant");
 await click("#tab-chat");
 assert.equal(await page.locator("#chat textarea").inputValue(),"Keep this draft");
 await click("#tab-dashboard");
 assert.equal(await page.locator("#globalStopBar").isHidden(),true);
 await page.evaluate(()=>{
   running="chat";
   updateGlobalStopBar();
 });
 await page.locator("#globalStopBar").waitFor({state:"visible"});
 await click("#globalStopBtn");
 await page.waitForFunction(()=>window.commands.some(c=>c.op==="stop"));
 assert.equal(await page.evaluate(()=>window.commands.filter(c=>c.op==="stop").length),1);
 await page.evaluate(()=>{running="";updateGlobalStopBar()});
 assert.equal(await page.locator("#globalStopBar").isHidden(),true);
 // M5: Actionable work-queue dashboard checks (empty sources, same-name disambiguation, shared filter, busy retry).
 const emptyPage=await browser.newPage({viewport:{width:1150,height:776}});
 emptyPage.setDefaultTimeout(3000);
 await emptyPage.addInitScript(()=>{
   window.__TAURI__={core:{invoke:async(action)=>{
     if(action==="studio")return {skills:[],sources:[]};
     return {enabled:false,level:"ok",used:0,limit:268435456,observations:0,archives:0,projects:{},
       queue:{rows:[],sources:[],total:0,page_size:100,page:0,classified:0,pending:0,matches:0,used:0},
       recent:[],reports:[],entries:[]};
   }}};
 });
 await emptyPage.goto(pathToFileURL(path.join(stageDir,"index.html")).href);
 await emptyPage.locator("#dashboard .firstLaunch").waitFor({state:"visible"});
 assert.match(await emptyPage.locator("#dashboard").innerText(),/Start your QA workspace/i);
 assert.equal(await emptyPage.getByRole("button",{name:"Create local project"}).isDisabled(),true);
 assert.equal(await emptyPage.getByRole("button",{name:"Import cases"}).isDisabled(),true);
 assert.equal(await emptyPage.getByRole("button",{name:"Connect reports"}).isEnabled(),true);
 assert.equal(await emptyPage.locator("#dashboard button.primary:enabled").innerText(),"Connect reports");
 await emptyPage.locator("#qcOfflineHelpBtn").click();
 assert.equal(await emptyPage.locator("#qcOfflineHelpPanel").isVisible(),true);
 await emptyPage.keyboard.press("Escape");
 assert.equal(await emptyPage.evaluate(()=>document.activeElement.id),"qcOfflineHelpBtn");
 await emptyPage.close();

 const dupPage=await browser.newPage({viewport:{width:1150,height:776}});
 dupPage.setDefaultTimeout(3000);
 await dupPage.addInitScript(()=>{
   window.failNextList=false;
   const records=[
     {id:"a.1",day:20800,source:1,origin:"local",token:"A1",attempt:1,duration:100,position:0,outcome:"fail",occurrences:1,retry:null,version:0,label:"pending",detail:{title:"Fail A",message:"Err A"}},
     {id:"b.1",day:20800,source:2,origin:"ci",token:"B1",attempt:1,duration:200,position:0,outcome:"fail",occurrences:2,retry:null,version:0,label:"pending",detail:{title:"Fail B",message:"Err B"}},
     {id:"b.2",day:20800,source:2,origin:"ci",token:"B2",attempt:1,duration:150,position:1,outcome:"pass",occurrences:1,retry:null,version:0,label:"pending",detail:{title:"Pass B",message:""}}
   ];
   window.__TAURI__={core:{invoke:async(action,{input}={})=>{
     if(action==="studio")return {skills:[],sources:[]};
     if(action==="pick_project_root")return "/sample/trusted-proj";
     if(action==="project_run"){
       window.projCalls??=[];window.projCalls.push(input);
       if(input.op==="project-plan")return {project_root:input.project_root,selection_digest:"a".repeat(64),paths:["test_checkout.py"],runtime_ready:true,reason:""};
       if(input.op==="project-stop")return {ok:true,stopped:true};
       return {ok:true,exit_code:0,selection_digest:input.selection_digest,paths:["test_checkout.py"],source:"hub"};
     }
     if(input.op==="list"&&window.failNextList){window.failNextList=false;throw "busy";}
     const filtered=records.filter(r=>!input.source||r.source===input.source);
     const queue={rows:filtered,sources:[1,2],total:3,page_size:100,page:0,classified:0,pending:3,matches:filtered.length,used:1024};
     if(input.op==="list")return structuredClone(queue);
     return structuredClone({enabled:true,level:"ok",used:1024,limit:268435456,observations:300,archives:2,
       projects:{"1":"Checkout","2":"Checkout"},queue,recent:filtered,reports:[],
       entries:[{id:"e1",scope:1,name:"r1",kind:"junit",at:1780000000},{id:"e2",scope:2,name:"r2",kind:"junit",ci:true,at:1780000000}]});
   }}};
 });
 await dupPage.goto(pathToFileURL(path.join(stageDir,"index.html")).href);
 await dupPage.locator("#globalScopeSelect").waitFor({state:"visible"});
 const optionLabels=await dupPage.locator("#globalScopeSelect option").allInnerTexts();
 assert.ok(optionLabels.some(t=>t.includes("Checkout #1")),"Missing disambiguated Checkout #1: "+JSON.stringify(optionLabels));
 assert.ok(optionLabels.some(t=>t.includes("Checkout #2")),"Missing disambiguated Checkout #2: "+JSON.stringify(optionLabels));
 assert.equal(await dupPage.locator(".queueCard").count()>=4,true);
 assert.equal(await dupPage.locator(".queueCard[data-supported=false] button").first().isDisabled(),true);
 await dupPage.locator("#globalScopeSelect").selectOption("2");
 await dupPage.waitForFunction(()=>document.querySelector(".scopeNote")?.innerText.includes("Selected project"));
 assert.match(await dupPage.locator(".scopeNote").innerText(),/All projects total/i);
 await dupPage.locator("#tab-results").click();
 assert.equal(await dupPage.locator("#results select").inputValue(),"2");
 await dupPage.locator("#tab-review").click();
 await dupPage.keyboard.press("1");
 assert.equal(await dupPage.locator("#save").isEnabled(),true);
 await dupPage.evaluate(()=>{window.failNextList=true;});
 await dupPage.locator("#filter").selectOption("all");
 await dupPage.locator("#vaultRetryBanner").waitFor({state:"visible"});
 assert.equal(await dupPage.locator("#save").isEnabled(),true);
 await dupPage.locator("#retryVaultBtn").click();
 await dupPage.locator("#vaultRetryBanner").waitFor({state:"hidden"});
 await dupPage.close();
 // M11: Capability-gated Test Management UI (#tab-cases).
 assert.equal(await page.locator("#tab-cases").count(),0,"#tab-cases must stay unmounted without qc_capabilities");
 const qcPage=await browser.newPage({viewport:{width:1150,height:776}});
 qcPage.setDefaultTimeout(3000);
 const qcErrors=[];
 qcPage.on("pageerror",e=>qcErrors.push(e.message));
 await qcPage.addInitScript(()=>{
   const projects=[];
   const reqs=[];
   const cases=[];
   const suites=[];
   const links=[];
   let seq=1;
   window.__TAURI__={core:{invoke:async(action,{input}={})=>{
     if(action==="studio")return {skills:[],sources:[]};
     if(action==="pick_project_root")return "/sample/trusted-proj";
     if(action==="project_run"){
       window.projCalls??=[];window.projCalls.push(input);
       if(input.op==="project-plan")return {project_root:input.project_root,selection_digest:"a".repeat(64),paths:["test_checkout.py"],runtime_ready:true,reason:""};
       if(input.op==="project-stop")return {ok:true,stopped:true};
       return {ok:true,exit_code:0,selection_digest:input.selection_digest,paths:["test_checkout.py"],source:"hub"};
     }
     if(action==="pick_qc_file"){
       return {source_handle:"import.xlsx",size:128,grant:{purpose:"import",project_id:projects[0]?.project_id||"p1",digest:"abc",expires_at_ms:Date.now()+60000,nonce:"n1"}};
     }
     const op=input?.op;
     if(op==="view")return {enabled:false,level:"ok",used:0,limit:268435456,observations:0,archives:0,projects:{},queue:{rows:[],sources:[],total:0,page_size:100,page:0,classified:0,pending:0,matches:0,used:0},recent:[],reports:[],entries:[]};
     if(op==="qc_capabilities")return {offline_only:true,schema_version:1,enabled_ops:["qc_capabilities","qc_project_list","qc_project_save","qc_requirement_list","qc_requirement_save","qc_case_list","qc_case_save","qc_case_approve","qc_case_archive","qc_suite_list","qc_suite_save","qc_link_save","qc_coverage_view","qc_case_lint","qc_checklist_query","qc_import_preview","qc_import_commit"],reserved_ops:[]};
     if(op==="qc_project_list")return {projects:structuredClone(projects)};
     if(op==="qc_project_save"){const p={project_id:"prj_"+(seq++),name:input.name,revision:1};projects.push(p);return structuredClone(p);}
     if(op==="qc_requirement_list")return {requirements:reqs.filter(r=>r.project_id===input.project_id)};
     if(op==="qc_requirement_save"){const r={...input,content_digest:"dig_"+seq++,conflict_flag:false};reqs.push(r);return structuredClone(r);}
     if(op==="qc_case_list")return {cases:cases.filter(c=>c.project_id===input.project_id&&(input.include_archived||c.status!=="archived"))};
     if(op==="qc_case_save"){
       const cid=input.case_id||"TC-"+seq++;
       const existing=cases.find(c=>c.project_id===input.project_id&&c.case_id===cid);
       const rev=existing?(existing.status==="draft"?existing.revision:existing.revision+1):1;
       const obj={project_id:input.project_id,case_id:cid,revision:rev,row_version:1,status:"draft",title:input.title,preconditions:input.preconditions||"",test_data:input.test_data||"",priority:input.priority||"P1",requirement_refs:input.requirement_refs||[],steps:input.steps||[]};
       if(existing&&existing.status==="draft")Object.assign(existing,obj); else cases.push(obj);
       return structuredClone(obj);
     }
     if(op==="qc_case_approve"){const c=cases.find(x=>x.project_id===input.project_id&&x.case_id===input.case_id&&x.revision===input.revision);c.status="approved";c.row_version++;return structuredClone(c);}
     if(op==="qc_case_archive"){const c=cases.find(x=>x.project_id===input.project_id&&x.case_id===input.case_id&&x.revision===input.revision);c.status="archived";c.row_version++;return structuredClone(c);}
     if(op==="qc_suite_list")return {suites:suites.filter(s=>s.project_id===input.project_id)};
     if(op==="qc_suite_save"){suites.push({...input,revision:1,cases:input.cases.map(([case_id,case_revision],position)=>({case_id,case_revision,position}))});return {project_id:input.project_id,suite_id:input.suite_id,name:input.name,count:input.cases.length};}
     if(op==="qc_link_save"){links.push(input);return input;}
     if(op==="qc_case_lint")return {lint_result:{passed:true,defects:[]},missing_fields:[],missing_oracles:[]};
     if(op==="qc_checklist_query")return {result:{fields:{email:["valid format","empty rejected"]}}};
     if(op==="qc_coverage_view"){
       const pr=reqs.filter(r=>r.project_id===input.project_id);
       const rows=pr.map(r=>({requirement_id:r.external_id,state:"reviewed",linked_cases:["TC-1"],missing_oracle:false}));
       return {designed:pr.length,total:pr.length,verified_passed:0,design_ratio:pr.length?`${pr.length}/${pr.length}`:"unknown",verified_ratio:pr.length?`0/${pr.length}`:"unknown",candidate_build:input.candidate_build||"B1",rows};
     }
     if(op==="qc_import_preview")return {source_handle:input.source_handle,filename:"import.xlsx",sheet:"Sheet1",kind:"cases",row_count:1,column_mapping:{case_id:"ID",action:"Action",expected:"Expected"},cases:[{case_id:"TC-IMP",title:"Imported case",priority:"P1",steps:[{ordinal:1,action:"Open",expected:"Shown"}]}],requirements:[],conflicts:["Conflicting AC-01"],errors:[],digest:"abc",truncated:false};
     if(op==="qc_import_commit")return {status:"committed",cases_saved:1,requirements_saved:0,digest:"abc"};
     throw Error("Unexpected op "+op);
   }}};
 });
 await qcPage.goto(pathToFileURL(path.join(stageDir,"index.html")).href);
 await qcPage.locator("#tab-cases").waitFor({state:"visible"});
 await qcPage.locator("#tab-dashboard").click();
 await qcPage.locator("#qcHomeCreate").click();
 assert.equal(await qcPage.locator("#modal").isVisible(),true);
 await qcPage.locator("#modal input").fill("Alpha");
 await qcPage.locator("#modal button[type=submit]").click();
 await qcPage.locator("#qcNewProject").click();
 await qcPage.locator("#modal input").fill("Beta");
 await qcPage.locator("#modal button[type=submit]").click();
 await qcPage.locator("#qcNewCase").click();
 await qcPage.locator("#qcCaseTitle").fill("Verify login");
 await qcPage.locator("#qcStepAction0").fill("Click sign in");
 await qcPage.locator("#qcStepExpected0").fill("Dashboard loads");
 // Attempting to switch project while dirty triggers Save/Discard dialog
 const firstProj=await qcPage.locator("#qcProjectSelect option").first().getAttribute("value");
 await qcPage.locator("#qcProjectSelect").selectOption(firstProj);
 await qcPage.locator("#modal").waitFor({state:"visible"});
 assert.match(await qcPage.locator("#modal").innerText(),/Unsaved changes/i);
 await qcPage.getByRole("button",{name:"Keep editing"}).click();
 await qcPage.locator("#qcSaveCase").click();
 await qcPage.locator("#qcApproveCase").waitFor({state:"visible"});
 await qcPage.locator("#qcApproveCase").click();
 await qcPage.waitForFunction(()=>document.querySelector("#cases")?.innerText.includes("Approved"));
 // M19: Approval cannot open a browser or transfer a case into an automation draft.
 assert.equal(await qcPage.locator("#qcOpenInStudio,#computer").count(),0);
 assert.equal(await qcPage.evaluate(()=>typeof window.openCaseInStudio),"undefined");
 assert.match(await qcPage.locator("#cases").innerText(),/Approved/);
 await qcPage.locator("#tab-cases").click();
 await qcPage.locator("#qcSubCoverage").click();
 assert.match(await qcPage.locator("#cases").innerText(),/Coverage/i);
 await qcPage.locator("#qcSubCases").click();
 await qcPage.locator("#qcImportCases").click();
 await qcPage.locator("#modal").waitFor({state:"visible"});
 assert.match(await qcPage.locator("#modal").innerText(),/Conflicting AC-01/);
 assert.equal(await qcPage.locator("#qcMap-expected").inputValue(),"Expected");
 assert.equal(await qcPage.locator("#modal button[type=submit]").count(),0);
 await qcPage.keyboard.press("Escape");
 // M17: Offline deterministic checklist + contextual AI outbound preview (cancel sends nothing).
 await qcPage.locator("#qcChecklistBtn").click();
 await qcPage.locator("#modal").waitFor({state:"visible"});
 assert.match(await qcPage.locator("#modal").innerText(),/Deterministic Hub tool/i);
 assert.equal(await qcPage.locator("#modal .checklistCard").count(),1,"Phase C checklist modal must render .checklistCard");
 assert.match(await qcPage.locator("#modal").innerText(),/25-Field Validation Checklist/i);
 await qcPage.keyboard.press("Escape");
 await qcPage.locator("#qcAiDraftBtn").click();
 await qcPage.locator("#modal textarea").waitFor({state:"visible"});
 assert.match(await qcPage.locator("#modal").innerText(),/No private QA data/i);
 await qcPage.getByRole("button",{name:"Cancel"}).click();
 assert.deepEqual(await qcPage.evaluate(()=>window.commands?.map(c=>c.op)||[]),[]);
 await qcPage.setViewportSize({width:840,height:610});
 const qcSize=await qcPage.evaluate(()=>({width:document.body.scrollWidth,height:document.body.scrollHeight}));
 assert.ok(qcSize.width<=840&&qcSize.height<=610,JSON.stringify(qcSize));
 assert.deepEqual(qcErrors,[]);
 await qcPage.close();
 // M13: Capability-gated Manual Testing UI (#tab-runs).
 assert.equal(await page.locator("#tab-runs").count(),0,"#tab-runs must stay unmounted without qc_run_start");
 const runPage=await browser.newPage({viewport:{width:1150,height:776}});
 runPage.setDefaultTimeout(3000);
 const runErrors=[];
 runPage.on("pageerror",e=>runErrors.push(e.message));
 await runPage.addInitScript(()=>{
   const projects=[{project_id:"prj_r1",name:"Checkout",revision:1},{project_id:"prj_r2",name:"Checkout B",revision:1}];
   const cases=[{project_id:"prj_r1",case_id:"TC-10",revision:1,row_version:2,status:"approved",title:"Apply coupon",priority:"P0",preconditions:"Cart ready",test_data:"SAVE10",requirement_refs:["AC-01"],steps:[{ordinal:1,action:"Enter SAVE10",expected:"10% discount"}]}];
   const runs=[];
   let seq=1;
   window.__TAURI__={core:{invoke:async(action,{input}={})=>{
     if(action==="studio")return {skills:[],sources:[]};
     if(action==="save_qc_report"){
       window.savedNames??=[];
       window.savedNames.push(input.name);
       return window.savedNames.length===1 ? null : {saved:true,size:input.bytes.length,digest:input.digest};
     }
     if(action==="pick_project_root")return "/sample/trusted-proj";
     if(action==="project_run"){
       window.projCalls??=[];window.projCalls.push(input);
       if(input.op==="project-plan")return {project_root:input.project_root,selection_digest:"a".repeat(64),paths:["test_checkout.py"],runtime_ready:true,reason:""};
       if(input.op==="project-stop")return {ok:true,stopped:true};
       return {ok:true,exit_code:0,selection_digest:input.selection_digest,paths:["test_checkout.py"],source:"hub"};
     }
     const op=input?.op;
     if(op==="view")return {enabled:false,level:"ok",used:0,limit:268435456,observations:0,archives:0,projects:{},queue:{rows:[],sources:[],total:0,page_size:100,page:0,classified:0,pending:0,matches:0,used:0},recent:[],reports:[],entries:[]};
     if(op==="qc_capabilities")return {offline_only:true,schema_version:1,enabled_ops:["qc_capabilities","qc_project_list","qc_project_save","qc_requirement_list","qc_case_list","qc_case_save","qc_suite_list","qc_coverage_view","qc_run_start","qc_run_list","qc_run_get","qc_run_step","qc_run_pause","qc_run_resume","qc_run_finish","qc_run_retest","qc_run_summary","qc_finding_list","qc_run_attach","qc_report_summary","qc_report_export"],reserved_ops:[]};
     if(op==="qc_project_list")return {projects};
     if(op==="qc_requirement_list")return {requirements:[]};
     if(op==="qc_case_list")return {cases};
     if(op==="qc_suite_list")return {suites:[]};
     if(op==="qc_coverage_view")return {designed:0,total:0,verified_passed:0,design_ratio:"unknown",verified_ratio:"unknown",candidate_build:"B1",rows:[]};
     if(op==="qc_run_list")return {runs:structuredClone(runs.filter(r=>r.project_id===input.project_id))};
     if(op==="qc_run_start"){
       const r={run_id:"run_"+seq++,project_id:input.project_id,suite_id:null,build_id:input.build_id,environment:input.environment,status:"active",attempts:[{attempt_id:"att_"+seq++,case_id:"TC-10",case_revision:1,title:"Apply coupon",parent_id:null,build_id:input.build_id,result:"pending",reason:"",row_version:1,evidence:[],steps:[{ordinal:1,action:"Enter SAVE10",expected:"10% discount",actual:"",verdict:"pending",reason:""}]}]};
       runs.push(r);return structuredClone(r);
     }
     if(op==="qc_run_get")return structuredClone(runs.find(r=>r.run_id===input.run_id));
     if(op==="qc_run_step"){
       const r=runs.find(x=>x.run_id===input.run_id);
       const a=r.attempts.find(x=>x.attempt_id===input.attempt_id);
       const s=a.steps.find(x=>x.ordinal===input.ordinal);
       s.actual=input.actual;s.verdict=input.verdict;s.reason=input.reason||"";
       a.result="running";a.row_version++;
       return {attempt_id:a.attempt_id,result:a.result,run_id:r.run_id};
     }
     if(op==="qc_run_pause"){const r=runs.find(x=>x.run_id===input.run_id);r.status="paused";return structuredClone(r);}
     if(op==="qc_run_resume"){const r=runs.find(x=>x.run_id===input.run_id);r.status="active";return structuredClone(r);}
     if(op==="qc_run_finish"){
       const r=runs.find(x=>x.run_id===input.run_id);
       const a=r.attempts.find(x=>x.attempt_id===input.attempt_id);
       a.result=a.steps.some(s=>s.verdict==="failed")?"failed":"passed";a.row_version++;
       r.status="finished";return {attempt_id:a.attempt_id,result:a.result,run_id:r.run_id};
     }
     if(op==="qc_run_retest"){
       const r=runs.find(x=>x.run_id===input.run_id);
       const orig=r.attempts.find(x=>x.attempt_id===input.failed_attempt_id);
       const rt={attempt_id:"att_"+seq++,case_id:orig.case_id,case_revision:orig.case_revision,title:orig.title,parent_id:orig.attempt_id,result:"pending",reason:"",build_id:input.build_id,row_version:1,evidence:[],steps:[{ordinal:1,action:"Enter SAVE10",expected:"10% discount",actual:"",verdict:"pending",reason:""}]};
       r.attempts.push(rt);r.status="active";
       return {attempt_id:rt.attempt_id,parent_id:rt.parent_id,result:rt.result,run_id:r.run_id};
     }
     if(op==="qc_run_summary")return {passed:0,failed:1,blocked:0,skipped:0,pending:0,running:0,denominator:1,pass_ratio:"0/1",markdown:"# Manual Run\nTC-10 failed"};
     if(op==="qc_finding_save")return {draft_id:"bug_1",project_id:input.project_id,case_id:"TC-10",case_revision:1,attempt_id:input.attempt_id,origin:"manual",status:"draft",title:"Defect in TC-10 (v1)",preview_markdown:"# Defect in TC-10 (v1)\n- Origin: manual\n- Build: B1\n- Local draft only (never auto-published).\n- Evidence status: missing evidence"};
     if(op==="qc_finding_list")return {findings:[]};
     if(op==="qc_report_summary"||op==="qc_report_export"){
       (window.reportCalls??=[]).push(input);
     }
     if(op==="qc_report_summary")return {snapshot_id:"snapshot",project_id:input.project_id,build_id:input.build_id,time_window:"selected_build",release_authorization:false,stale_gaps:["No trusted Hub project projection attached"],manual:{passed:0,failed:1,blocked:0,skipped:0,pending:0,denominator:1,pass_ratio:"0/1",source:"manual"},vault:{source:"vault",attached:true,observations:0,pending:0,sample_limit:100},hub:{source:"hub",attached:false,runner_invoked:false},performance:{source:"performance",samples:0,rows:[]}};
     if(op==="qc_report_export"){
       const markdown="# Synapse QA Report\n- Disclaimer: Informational summary only; never implies release authorization.\n| Pass Ratio | 0/1 |";
       const xlsx_base64="UEsDBAoAAAAAAA==";
       const xlsx=input.format==="xlsx";
       const bytes=xlsx?Uint8Array.from(atob(xlsx_base64),c=>c.charCodeAt(0)):new TextEncoder().encode(markdown);
       const signature=await crypto.subtle.digest("SHA-256",bytes);
       const digest=Array.from(new Uint8Array(signature),n=>n.toString(16).padStart(2,"0")).join("");
       return {snapshot_id:"snapshot",markdown,...(xlsx?{filename:"synapse-qa-report.xlsx",xlsx_base64}:{}),
         receipt:{saved:false,size:bytes.length,digest},excel_capability:{supported:true,engine:"stdlib_openxml",
         reason:"Offline Excel (.xlsx) export ready (stdlib OpenXML, no openpyxl required)."},release_authorization:false};
     }
     throw Error("Unexpected op "+op);
   }}};
 });
 await runPage.goto(pathToFileURL(path.join(stageDir,"index.html")).href);
 await runPage.locator("#tab-runs").waitFor({state:"visible"});
 await runPage.locator("#tab-runs").click();
 await runPage.locator("#qcStartRun").click();
 assert.equal(await runPage.locator("#modal button[type=submit]").isDisabled(),true);
 await runPage.locator("#qcRunTarget").selectOption("all");
 assert.equal(await runPage.locator("#modal button[type=submit]").isEnabled(),true);
 await runPage.locator("#modal button[type=submit]").click();
 await runPage.locator("#qcFinishAttemptBtn").waitFor({state:"visible"});
 assert.equal(await runPage.locator("#qcFinishAttemptBtn").isDisabled(),true);
 assert.equal(await runPage.locator("#qcVerdictPassed").getAttribute("aria-pressed"),"false");
 assert.equal(await runPage.locator("#qcSaveStepBtn").isDisabled(),true);
 await runPage.locator("#qcVerdictPassed").click();
 await runPage.locator("#qcActualInput").fill("   ");
 assert.equal(await runPage.locator("#qcSaveStepBtn").isDisabled(),true);
 assert.match(await runPage.locator("#runs").innerText(),/observed result/i);
 await runPage.locator("#qcActualInput").fill("500 error");
 await runPage.locator("#qcVerdictFailed").click();
 await runPage.locator("#qcSaveStepBtn").click();
 await runPage.waitForFunction(()=>document.querySelector("#qcFinishAttemptBtn")?.disabled===false);
 await runPage.locator("#qcFinishAttemptBtn").click();
 await runPage.locator("#qcRetestBtn").waitFor({state:"visible"});
 assert.equal(await runPage.locator("#qcAttachEvidence").isEnabled(),true);
 await runPage.locator("#qcFindings").click();
 await runPage.locator("#modal").waitFor({state:"visible"});
 await runPage.keyboard.press("Escape");
 await runPage.locator("#qcBugDraftBtn").click();
 assert.match(await runPage.locator("#modal pre").innerText(),/Defect in TC-10/);
 assert.match(await runPage.locator("#modal pre").innerText(),/Origin: manual/);
 await runPage.keyboard.press("Escape");
 await runPage.locator("#qcRetestBtn").click();
 await runPage.locator("#modal input").fill("B2");
 await runPage.locator("#modal button[type=submit]").click();
 await runPage.waitForFunction(()=>document.querySelector("#runs")?.innerText.includes("retest:B2"));
 assert.match(await runPage.locator("#runs").innerText(),/First attempt/i);
 assert.match(await runPage.locator("#runs").innerText(),/Latest outcome/i);
 await runPage.locator("#qcRunSummaryBtn").click();
 assert.match(await runPage.locator("#modal pre").innerText(),/TC-10 failed/);
 await runPage.keyboard.press("Escape");
 // M25: Independent project regression subview inside #runs (never auto-executes).
 await runPage.locator("#qcSubRegression").click();
 assert.match(await runPage.locator("#runs").innerText(),/separate explicit grant/i);
 await runPage.locator("#qcBindProjectBtn").click();
 assert.equal(await runPage.locator("#qcPreviewRegBtn").isDisabled(),true);
 await runPage.locator("#qcRegressionPaths").fill("folder with spaces/test_checkout.py");
 await runPage.locator("#qcPreviewRegBtn").click();
 await runPage.waitForFunction(()=>window.projCalls?.some(c=>c.op==="project-plan"));
 assert.deepEqual(await runPage.evaluate(()=>window.projCalls.find(c=>c.op==="project-plan").paths),["folder with spaces/test_checkout.py"]);
 await runPage.waitForFunction(()=>document.querySelector("#runs")?.innerText.includes("test_checkout.py"));
 assert.equal(await runPage.evaluate(()=>window.projCalls.some(c=>c.op==="project-execute")),false);
 await runPage.locator("#qcRegressionPaths").fill("other.py");
 assert.equal(await runPage.locator("#qcExecRegBtn").isDisabled(),true);
 await runPage.locator("#tab-review").click();
 await runPage.locator("#reviewOriginStrip").waitFor({state:"visible"});
 assert.match(await runPage.locator("#reviewOriginStrip").innerText(),/vault/i);
 // M27: Evidence-backed Reports KPIs, denominator disclosure, drill-down, and export modal.
 await runPage.locator("#tab-reports").click();
 await runPage.locator("#qcReportsBar").waitFor({state:"visible"});
 assert.equal(await runPage.evaluate(()=>window.reportCalls?.at(-1)?.build_id),"B2");
 assert.equal(await runPage.locator("#qcReportBuild").inputValue(),"B2");
 await runPage.locator("#qcReportBuild").selectOption("B1");
 await runPage.locator("#qcExportReportBtn").waitFor();
 assert.match(await runPage.locator("#reports").innerText(),/0\/1/);
 const exportControl=runPage.locator("#qcExportReportBtn");
 for(const colorScheme of ["light","dark"]){
   await runPage.emulateMedia({colorScheme});
   await runPage.waitForFunction(()=>{
     const button=document.getElementById("qcExportReportBtn");
     const css=getComputedStyle(button);
     return css.color!==css.backgroundColor && button.getAnimations().every(a=>a.playState==="finished");
   },null,{timeout:2500});
   const contrast=await exportControl.evaluate(button=>{
     const luminance=value=>{
       const rgb=value.match(/[\d.]+/g).slice(0,3).map(n=>Number(n)/255)
         .map(n=>n<=0.04045?n/12.92:((n+0.055)/1.055)**2.4);
       return .2126*rgb[0]+.7152*rgb[1]+.0722*rgb[2];
     };
     const css=getComputedStyle(button);
     const a=luminance(css.color),b=luminance(css.backgroundColor);
     return (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
   });
   assert.ok(contrast>=4.5,"Insufficient export label contrast in "+colorScheme+": "+contrast);
 }
 await exportControl.click();
 assert.match(await runPage.locator("#modal pre").innerText(),/never implies release authorization/i);
 await runPage.locator("#qcExportXlsxBtn").waitFor({state:"visible"});
 assert.match(await runPage.locator("#modal").innerText(),/\.xlsx/i);
 await runPage.locator("#qcExportXlsxBtn").click();
 await runPage.waitForFunction(()=>window.savedNames?.length===1);
 assert.match(await runPage.evaluate(()=>window.savedNames[0]),/prj_r1-B1\.xlsx$/);
 assert.equal(await runPage.locator("#qcSaveMarkdownBtn").isEnabled(),true);
 await runPage.locator("#qcSaveMarkdownBtn").click();
 await runPage.waitForFunction(()=>window.savedNames?.length===2);
 assert.match(await runPage.evaluate(()=>window.savedNames[1]),/prj_r1-B1\.md$/);
 await runPage.keyboard.press("Escape");
 assert.equal(await runPage.evaluate(()=>window.reportCalls.at(-1).snapshot_id),"snapshot");
 await runPage.locator("#tab-cases").click();
 await runPage.locator("#qcProjectSelect").selectOption("prj_r2");
 await runPage.locator("#tab-reports").click();
 await runPage.locator("#qcReportProject").waitFor();
 assert.equal(await runPage.locator("#qcReportProject").inputValue(),"prj_r2");
 assert.equal(await runPage.locator("#qcExportReportBtn").count(),0);
 await runPage.locator("#qcReportBuild").selectOption("__all__");
 await runPage.locator("#qcExportReportBtn").waitFor();
 assert.deepEqual(await runPage.evaluate(()=>window.reportCalls.at(-1)),{op:"qc_report_summary",project_id:"prj_r2",build_id:null});
 await runPage.setViewportSize({width:840,height:610});
 const runSize=await runPage.evaluate(()=>({width:document.body.scrollWidth,height:document.body.scrollHeight}));
 assert.ok(runSize.width<=840&&runSize.height<=610,JSON.stringify(runSize));
 assert.deepEqual(runErrors,[]);
 await runPage.close();
 assert.deepEqual(errors,[]);
 assert.deepEqual(requests,[]);
 // M4: Bilingual action vocabulary parity, OS shortcut adaptation, Retina 2x, light/dark, and raw-exception check.
 const m4Keys=[
   "reviewBindings","startRunHint","showOutcome","setupManual","optionalAccess",
   "providerRecover","evidenceLink","riskSelection","cycleApproval","sendPreview",
   "networkOptIn","releaseReady","releaseHold","releaseDenied",
 ];
 for(const plat of ["MacIntel","Win32","Linux x86_64"]){
   const m4Ctx=await browser.newContext({viewport:{width:840,height:610},deviceScaleFactor:2});
   const m4Page=await m4Ctx.newPage();
   m4Page.setDefaultTimeout(3000);
   await m4Page.addInitScript(p=>{
     Object.defineProperty(navigator,"platform",{get:()=>p,configurable:true});
     window.__TAURI__={core:{invoke:async action=>{
       if(action==="studio")return {skills:[],sources:[]};
       return {enabled:false,level:"ok",used:0,limit:268435456,observations:0,archives:0,projects:{},
         queue:{rows:[],sources:[],total:0,page_size:100,page:0,classified:0,pending:0,matches:0,used:0},
         recent:[],reports:[],entries:[]};
     }}};
   },plat);
   await m4Page.goto(pathToFileURL(path.join(stageDir,"index.html")).href);
   await m4Page.locator("#dashboard").waitFor();
   const check=await m4Page.evaluate(keys=>{
     const enKeys=Object.keys(EN);
     const missingVi=enKeys.filter(k=>typeof VI[k]!=="string"||!VI[k].trim());
     const missingM4=keys.filter(k=>typeof EN[k]!=="string"||!EN[k].trim()||typeof VI[k]!=="string"||!VI[k].trim());
     return {missingVi,missingM4,enShortcut:EN.keys,viShortcut:VI.keys,bodyText:document.body.innerText};
   },m4Keys);
   assert.deepEqual(check.missingVi,[],"Missing VI translations: "+check.missingVi.join(","));
   assert.deepEqual(check.missingM4,[],"Missing M4 keys: "+check.missingM4.join(","));
   const expectedMod=plat==="MacIntel"?"\u2318":"Ctrl";
   assert.ok(check.enShortcut.includes(expectedMod)&&!check.enShortcut.includes("Ctrl/\u2318"),plat+" EN.keys: "+check.enShortcut);
   assert.ok(check.viShortcut.includes(expectedMod)&&!check.viShortcut.includes("Ctrl/\u2318"),plat+" VI.keys: "+check.viShortcut);
   assert.doesNotMatch(check.bodyText,/TypeError|ReferenceError|Traceback|\bnull\b/);
   for(const scheme of ["light","dark"]){
     await m4Page.emulateMedia({colorScheme:scheme});
     for(const langBtn of ["#en","#vi"]){
       await m4Page.locator(langBtn).click();
       const dims=await m4Page.evaluate(()=>({w:document.body.scrollWidth,h:document.body.scrollHeight,text:document.body.innerText}));
       assert.ok(dims.w<=840&&dims.h<=610,`${plat} ${scheme} ${langBtn} overflow: ${JSON.stringify({w:dims.w,h:dims.h})}`);
       assert.doesNotMatch(dims.text,/TypeError|ReferenceError|Traceback|\bnull\b/);
     }
   }
   await m4Ctx.close();
 }
 // M6: Guided starting point (#qcGuide/#qcNext/#qcSetup), stale-response epoch guard, and localized errors.
 const m6Page=await browser.newPage({viewport:{width:1150,height:776}});
 m6Page.setDefaultTimeout(3000);
 await m6Page.addInitScript(()=>{
   window.m6Projects=[];
   window.m6Runs={};
   window.__TAURI__={core:{invoke:async(action,{input}={})=>{
     if(action==="studio"){
       if(input.op==="catalog")return {skills:[],sources:[],runtime:{hub:"missing",python:"missing",playwright:"missing",node:"detected",browser:"detected",helper:"detected",missing_count:3,manual:"offline",hint:"reviewBindings"}};
       if(input.op==="chat")return {error:"busy",message:"raw sqlite internal trace"};
       return {ok:true};
     }
     const op=input?.op;
     if(op==="view")return {enabled:false,level:"ok",used:0,limit:268435456,observations:0,archives:0,projects:{},
       queue:{rows:[],sources:[],total:0,page_size:100,page:0,classified:0,pending:0,matches:0,used:0},
       recent:[],reports:[],entries:[]};
     if(op==="qc_capabilities")return {offline_only:true,schema_version:1,
       welcome:{source:"guided_intake",next_action:"createLocalProject",actions:["createLocalProject","importCases","startRunHint","showOutcome","computer"],reasons:{createLocalProject:"offlineReady",importCases:"offlineReady",startRunHint:"offlineReady",showOutcome:"offlineReady",computer:"optionalAccess"},granted:false,runner_invoked:false},
       enabled_ops:["qc_capabilities","qc_project_list","qc_project_save","qc_case_list","qc_case_save","qc_import_preview","qc_run_list","qc_run_start","qc_report_summary"]};
     if(op==="qc_project_list")return {projects:structuredClone(window.m6Projects),
       welcome:{source:"guided_intake",next_action:window.m6Projects.length?"importCases":"createLocalProject",granted:false,runner_invoked:false}};
     if(op==="qc_run_list")return {runs:structuredClone(window.m6Runs[input.project_id]||[])};
     if(op==="qc_case_list")return {cases:[]};
     if(op==="qc_suite_list")return {suites:[]};
     if(op==="qc_requirement_list")return {requirements:[]};
     if(op==="qc_finding_list")return {findings:[]};
     throw Error("Unexpected M6 op "+op);
   }}};
 });
 await m6Page.goto(pathToFileURL(path.join(stageDir,"index.html")).href);
 await m6Page.locator("#qcGuide").waitFor({state:"visible"});
 assert.equal(await m6Page.locator("#qcNext").getAttribute("data-action"),"createLocalProject");
 assert.equal(await m6Page.locator("#dashboard button.primary:visible").count(),1);
 assert.equal(await m6Page.locator("#dashboard .firstLaunch [aria-current=step]").count(),1);
 assert.equal(await m6Page.locator("#qcAdvancedGovernance").evaluate(n=>n.open),false);
 await m6Page.locator("#tab-chat").click();
 const composer=m6Page.locator("#chat textarea");
 const starter=m6Page.locator("#chat .draftExamples button").first();
 await starter.click();
 assert.match(await composer.inputValue(),/login/i);
 assert.equal(await composer.evaluate(n=>document.activeElement===n),true);
 assert.equal(await starter.isVisible(),false);
 await composer.fill("Keep my draft");
 await m6Page.locator("#qcOfflineHelpBtn").click();
 assert.match(await m6Page.locator("#qcOfflineHelpPanel").innerText(),/Shift/);
 assert.doesNotMatch(await m6Page.locator("#qcOfflineHelpPanel").innerText(),/restore your backup|null|undefined/i);
 await m6Page.keyboard.press("Escape");
 await m6Page.locator("#tab-dashboard").click();
 await m6Page.locator("#tab-chat").click();
 assert.equal(await composer.inputValue(),"Keep my draft");
 assert.equal(await starter.isVisible(),false);
 await m6Page.locator("#tab-dashboard").click();
 assert.equal(await m6Page.locator("#qcNext").isDisabled(),false);
 await m6Page.waitForFunction(()=>document.querySelector("#qcSetup")?.textContent===EN.firstLaunchHint);
 const m6Err=await m6Page.evaluate(async()=>{
   try{await studio("chat",{});return {code:"none",msg:""};}
   catch(err){return {code:err.code||"",msg:err.message||""};}
 });
 assert.equal(m6Err.code,"busy");
 assert.doesNotMatch(m6Err.msg,/raw sqlite internal trace/i);
 // Language switch updates #qcGuide and keeps action enabled
 await m6Page.locator("#vi").click();
 await m6Page.waitForFunction(()=>document.querySelector("#qcSetup")?.textContent===VI.firstLaunchHint);
 assert.equal(await m6Page.locator("#qcNext").isDisabled(),false);
 await m6Page.locator("#tab-projects").click();
 assert.equal(await m6Page.locator("#projects button").filter({hasText:await m6Page.evaluate(()=>t("createLocalProject"))}).count(),1);
 await m6Page.locator("#tab-dashboard").click();
 await m6Page.locator("#tab-cases").click();
 await m6Page.locator("#cases .firstLaunch").waitFor();
 assert.equal(await m6Page.locator("#cases button.primary:visible").count(),1);
 assert.equal(await m6Page.locator("#cases button").filter({hasText:await m6Page.evaluate(()=>t("createLocalProject"))}).count(),1);
 assert.equal(await m6Page.locator("#qcNewCase:visible,#qcProjectSelect:visible").count(),0);
 await m6Page.locator("#tab-runs").click();
 await m6Page.locator("#qcManualPrereqs").waitFor();
 assert.equal(await m6Page.locator("#runs button.primary:visible").count(),1);
 assert.equal(await m6Page.locator("#qcStartRun:visible,#qcCycleBar:visible").count(),0);
 await m6Page.locator("#qcManualPrereqs button.primary").click();
 await m6Page.locator("#cases .firstLaunch").waitFor();
 await m6Page.locator("#tab-dashboard").click();
 // Existing incoming evidence takes priority over creating a new manual project.
 await m6Page.evaluate(()=>{
   data.entries=[{id:"sample",scope:1}];
   page.pending=3;
   renderDashboard();
 });
 await m6Page.locator("#qcNext").waitFor();
 assert.equal(await m6Page.locator("#dashboard .queueGrid button.primary").count(),1);
 assert.equal(await m6Page.locator("#dashboard .queueGrid button.primary").innerText(),await m6Page.evaluate(()=>t("startReview")));
 assert.equal(await m6Page.locator("#dashboard .queueGrid > :first-child button.primary").count(),1);
 await m6Page.evaluate(()=>{data.entries=[];page.pending=0;renderDashboard()});
 await m6Page.locator("#qcNext").waitFor();
 // Project switch with stale async queue response must not leak old project name
 const m6EpochOk=await m6Page.evaluate(async()=>{
   window.m6Projects=[{project_id:"p1",name:"AlphaProj"},{project_id:"p2",name:"BetaProj"}];
   window.m6Runs={p1:[{run_id:"r1",attempts:[{attempt_id:"a1",parent_id:null,result:"pending",build_id:"B1",steps:[{ordinal:1,verdict:"pending"}]}]}],p2:[]};
   const origInvoke=window.__TAURI__.core.invoke;
   let releaseOld;
   window.__TAURI__.core.invoke=async(action,args)=>{
     if(args?.input?.op==="qc_run_list"&&args.input.project_id==="p1"){
       await new Promise(r=>{releaseOld=r;});
     }
     return origInvoke(action,args);
   };
   const host=document.createElement("div");
   document.body.append(host);
   qcScope.projectId="p1";
   const oldCall=populateManualQueue(host);
   await new Promise(r=>setTimeout(r,20));
   qcScope.epoch++;
   qcScope.projectId="p2";
   await populateManualQueue(host);
   releaseOld?.();
   await oldCall;
   const text=host.innerText;
   host.remove();
   return text;
 });
 assert.doesNotMatch(m6EpochOk,/AlphaProj/);
 assert.match(m6EpochOk,/BetaProj/);
 await m6Page.locator("#tab-dashboard").click();
 await m6Page.locator('#qcNext[data-action="importCases"]').waitFor({state:"visible"});
 assert.equal(await m6Page.locator("#dashboard .firstLaunch").count(),0);
 assert.match(await m6Page.locator("#qcGuide").innerText(),/BetaProj/);
 assert.equal(await m6Page.locator("#qcGuide li:nth-child(2)").getAttribute("aria-current"),"step");
 assert.equal(await m6Page.locator("[data-m6-queue]").count(),0);
 // Advanced panels remain reachable from first-launch dashboard
 await m6Page.locator("#en").click();
 await m6Page.locator("#tab-chat").click();
 await m6Page.locator("#chat textarea").fill("Keep M6 draft");
 await m6Page.locator("#tab-dashboard").click();
 await m6Page.locator("#tab-chat").click();
 assert.equal(await m6Page.locator("#chat textarea").inputValue(),"Keep M6 draft");
 await m6Page.close();
 // M14: Release UI replay (provider_used, action_mode, waiting_reason, resume_available, quota/stale guards, idempotent stop).
 const m14Page=await browser.newPage({viewport:{width:1150,height:776}});
 m14Page.setDefaultTimeout(3000);
 const m14Errors=[];
 m14Page.on("pageerror",e=>m14Errors.push(e.message));
 await m14Page.addInitScript(()=>{
   window.m14StopCount=0;
   window.m14PendingStops=[];
   window.m14EventsQueue=[];
   window.__TAURI__={core:{invoke:async(action,{input}={})=>{
     if(action==="studio"){
       if(input.op==="catalog")return {skills:[],sources:[{id:"codex_cli",installed:true},{id:"deterministic_only",installed:true}]};
       if(input.op==="stop"){
         window.m14StopCount++;
         return new Promise(resolve=>{window.m14PendingStops.push(()=>resolve({ok:true}));});
       }
       if(input.op==="events"){
         const evs=window.m14EventsQueue.splice(0,window.m14EventsQueue.length);
         return {events:evs,cursor:10,running:false};
       }
       return {ok:true};
     }
     return {enabled:false,level:"ok",used:0,limit:268435456,observations:0,archives:0,projects:{},
       queue:{rows:[],sources:[],total:0,page_size:100,page:0,classified:0,pending:0,matches:0,used:0},
       recent:[],reports:[],entries:[]};
   }}};
 });
 await m14Page.goto(pathToFileURL(path.join(stageDir,"index.html")).href);
 await m14Page.locator("#tab-chat").waitFor({state:"visible"});
 const m14Res=await m14Page.evaluate(async()=>{
   const hasStopFn=typeof stopActiveRun==="function";
   lastRunMetrics={
     ttfa_ms:12,step_ms:34,phase:"phaseWorking",
     provider_used:"codex_cli",action_mode:"direct_strokes",
     waiting_reason:"quota_exhausted",resume_available:true,
   };
   const metricsText=formatLiveMetrics();
   // Quota exhausted and error_code CU_E010_QUOTA_EXHAUSTED must NEVER render verified/complete/pass
   const quotaDoneText=message({event:"done",ok:true,live:true,evidence_chain_valid:true,quota_exhausted:true}).textContent;
   const quotaStepText=message({event:"step_done",ok:true,live:true,evidence_chain_valid:true,error_code:"CU_E010_QUOTA_EXHAUSTED"}).textContent;
   // Stale run_seq event must be ignored completely
   activeRunSeq=2;
   running="chat";
   lastRunError=true;
   if(typeof window.openCaseInStudio!=="undefined")throw Error("Control route remains");
   chatState.log=[];
   window.m14EventsQueue=[
     {event:"done",run_seq:1,ok:true,live:true,evidence_chain_valid:true,exportable:true},
     {event:"step_done",run_seq:2,ok:false,live:true,quota_exhausted:true,provider_used:"agy_cli",action_mode:"rendered_file",waiting_reason:"quota_exhausted",resume_available:true},
   ];
   await events();
   const afterEvents={
     logLen:chatState.log.length,
     exportable:!!document.querySelector("#computer button,#recordToggleBtn"),
     lastRunError,
     waiting_reason:lastRunMetrics.waiting_reason,
     resume_available:lastRunMetrics.resume_available,
     provider_used:lastRunMetrics.provider_used,
     action_mode:lastRunMetrics.action_mode,
   };
   // Monotonic elapsed even if startedAt is ahead of now()
   const elapsedEl=document.createElement("span");
   elapsedEl.id="liveElapsed";
   document.body.append(elapsedEl);
   const nonNeg=typeof formatElapsedSec==="function"?formatElapsedSec(performance.now()+5000):"missing";
   elapsedEl.remove();
   // Double-stop must be idempotent (only 1 IPC call while in flight)
   let stopsWhileInFlight=-1;
   let stopsAfterResolve=-1;
   if(hasStopFn){
     const p1=stopActiveRun();
     const p2=stopActiveRun();
     stopsWhileInFlight=window.m14StopCount;
     window.m14PendingStops.splice(0).forEach(fn=>fn());
     await Promise.all([p1,p2]);
     const p3=stopActiveRun();
     stopsAfterResolve=window.m14StopCount;
     window.m14PendingStops.splice(0).forEach(fn=>fn());
     await p3;
   }
   return {hasStopFn,metricsText,quotaDoneText,quotaStepText,afterEvents,nonNeg,stopsWhileInFlight,stopsAfterResolve};
 });
 assert.equal(m14Errors.length,0,"M14 pageerrors: "+m14Errors.join("; "));
 assert.equal(m14Res.hasStopFn,true,"Missing idempotent stopActiveRun()");
 assert.match(m14Res.metricsText,/Codex|codex_cli/i);
 assert.match(m14Res.metricsText,/direct_strokes/);
 assert.match(m14Res.metricsText,/quota_exhausted/);
 assert.match(m14Res.metricsText,/resume/i);
 assert.doesNotMatch(m14Res.quotaDoneText,/Verified|Complete|Pass|Hoàn tất|Đạt/i);
 assert.doesNotMatch(m14Res.quotaStepText,/Verified|Complete|Pass|Hoàn tất|Đạt/i);
 assert.equal(m14Res.afterEvents.logLen,1,"Stale run_seq=1 event must be dropped");
 assert.equal(m14Res.afterEvents.exportable,false);
 assert.equal(m14Res.afterEvents.lastRunError,true);
 assert.equal(m14Res.afterEvents.waiting_reason,"quota_exhausted");
 assert.equal(m14Res.afterEvents.resume_available,true);
 assert.equal(m14Res.afterEvents.provider_used,"agy_cli");
 assert.equal(m14Res.afterEvents.action_mode,"rendered_file");
 assert.equal(m14Res.nonNeg,"0.0 s");
 assert.equal(m14Res.stopsWhileInFlight,1,"Double-stop must emit only 1 IPC while in flight");
 assert.equal(m14Res.stopsAfterResolve,2,"Subsequent stop after completion must work");
 await m14Page.close();
 // Studio Phase A M1: Reusable layout/scroll/overlap/card-clipping sensor self-tests & optional baseline capture.
 const s1Page=await browser.newPage({viewport:{width:840,height:610}});
 s1Page.setDefaultTimeout(3000);
 await s1Page.setContent(`<!doctype html><html><body style="margin:0;height:610px;overflow:hidden">
   <div id="overlapWrap" style="position:relative;height:60px">
     <button id="ovA" style="position:absolute;left:10px;top:10px;width:120px;height:36px">Action A</button>
     <button id="ovB" style="position:absolute;left:80px;top:10px;width:120px;height:36px">Action B</button>
   </div>
   <div id="clipWrap" style="height:40px;overflow:hidden">
     <div id="clipCard" class="skill" style="box-sizing:border-box;display:flex;flex-direction:column;width:160px;height:36px;line-height:22px;padding:12px;overflow:hidden"><span>Title line one</span><span>Description line two wrapping past card bottom</span></div>
   </div>
   <div id="scrollBox" style="height:80px;overflow:hidden">
     <div id="row1">Row 1</div>
     <div id="rowLast" style="margin-top:160px">Row Last</div>
   </div>
 </body></html>`);
 await s1Page.addScriptTag({ content: LAYOUT_SENSOR_JS });
 const s1Probe=await s1Page.evaluate(()=>{
   const overlaps=probeRectOverlap([document.getElementById("ovA"),document.getElementById("ovB")]);
   const cardClips=probeCardClipping([document.getElementById("clipCard")]);
   const lastReach=probeLastRowReachable(document.getElementById("scrollBox"),document.getElementById("rowLast"));
   return {overlaps:overlaps.length,cardClips:cardClips.length,lastReach:lastReach.reachable};
 });
 assert.ok(s1Probe.overlaps>0,"Sensor must detect deliberately overlapped controls");
 assert.ok(s1Probe.cardClips>0,"Sensor must detect deliberately clipped card content");
 assert.equal(s1Probe.lastReach,false,"Sensor must detect unreachable last row");
 await s1Page.close();
 if(process.env.STUDIO_AUDIT_DIR){
   await captureStudioPhaseAAudit(browser,stageDir,process.env.STUDIO_AUDIT_DIR);
 }
 // Studio Phase A M4: Remove false evidence claims from traceability in EN and VI.
 const s4Page=await browser.newPage({viewport:{width:1150,height:776}});
 s4Page.setDefaultTimeout(3000);
 await s4Page.addInitScript(()=>{
   const covRows=[
     {requirement_id:"AC-01",state:"untested",linked_cases:[],missing_oracle:false},
     {requirement_id:"AC-02",state:"proposed",linked_cases:["TC-D"],missing_oracle:false},
     {requirement_id:"AC-03",state:"proposed",linked_cases:["TC-B"],missing_oracle:true},
     {requirement_id:"AC-04",state:"reviewed",linked_cases:["TC-R"],missing_oracle:false},
     {requirement_id:"AC-05",state:"stale",linked_cases:["TC-S"],missing_oracle:false},
     {requirement_id:"AC-06",state:"failed",linked_cases:["TC-F"],missing_oracle:false},
     {requirement_id:"AC-07",state:"covered",linked_cases:["TC-P1"],missing_oracle:false},
     {requirement_id:"AC-08",state:"covered",linked_cases:["TC-P2"],missing_oracle:false,verified_evidence_ref:"ev_sha256_ok"},
   ];
   window.__TAURI__={core:{invoke:async(action,{input}={})=>{
     if(action==="studio")return {skills:[],sources:[]};
     const op=input?.op;
     if(op==="view")return {enabled:false,level:"ok",used:0,limit:268435456,observations:0,archives:0,projects:{},queue:{rows:[],sources:[],total:0,page_size:100,page:0,classified:0,pending:0,matches:0,used:0},recent:[],reports:[],entries:[]};
     if(op==="qc_capabilities")return {offline_only:true,schema_version:1,enabled_ops:["qc_capabilities","qc_project_list","qc_requirement_list","qc_case_list","qc_case_save","qc_suite_list","qc_coverage_view"]};
     if(op==="qc_project_list")return {projects:[{project_id:"p_s4",name:"TraceProj",revision:1}]};
     if(op==="qc_requirement_list")return {requirements:covRows.map(r=>({external_id:r.requirement_id,title:r.requirement_id,doc_version:"1.0",source_anchor:"s:1",conflict_flag:false}))};
     if(op==="qc_case_list")return {cases:[]};
     if(op==="qc_suite_list")return {suites:[]};
     if(op==="qc_coverage_view")return {designed:4,total:8,verified_passed:1,design_ratio:"4/8",verified_ratio:"1/8",candidate_build:"B1",rows:covRows};
     throw Error("Unexpected S4 op "+op);
   }}};
 });
 await s4Page.goto(pathToFileURL(path.join(stageDir,"index.html")).href);
 await s4Page.locator("#tab-cases").waitFor({state:"visible"});
 await s4Page.locator("#tab-cases").click();
 await s4Page.locator("#qcSubCoverage").click();
 for(const [langBtn,verifiedLabel,noLinkLabel,unconfirmedLabel,buildToken] of [
   ["#en","Verified evidence","No linked cases","Passed (evidence unconfirmed)","Build B1"],
   ["#vi","Bằng chứng đã xác minh","Chưa liên kết test case","Đạt (bằng chứng chưa xác nhận)","Bản build B1"],
 ]){
   await s4Page.locator(langBtn).click();
   await s4Page.locator("#qcSubCoverage").click();
   const s4Text=await s4Page.locator("#cases").innerText();
   assert.ok(s4Text.includes(buildToken),`${langBtn} missing candidate build token: ${buildToken}`);
   const rowTexts=await s4Page.locator("#cases tbody tr").evaluateAll(trs=>trs.map(tr=>tr.innerText));
   assert.equal(rowTexts.length,8,langBtn+" expected 8 coverage rows");
   // AC-01..AC-06 and unconfirmed AC-07 MUST NOT claim verified evidence
   for(let idx=0;idx<7;idx++){
     assert.ok(!rowTexts[idx].includes(verifiedLabel),`${langBtn} false verified on row ${idx+1}: ${rowTexts[idx]}`);
   }
   assert.ok(rowTexts[0].includes(noLinkLabel),`${langBtn} AC-01 should show ${noLinkLabel}: ${rowTexts[0]}`);
   assert.ok(rowTexts[6].includes(unconfirmedLabel),`${langBtn} AC-07 should show ${unconfirmedLabel}: ${rowTexts[6]}`);
   assert.ok(rowTexts[7].includes(verifiedLabel),`${langBtn} AC-08 with verified_evidence_ref should show ${verifiedLabel}: ${rowTexts[7]}`);
   // Unlinked row must NOT have positive (non-muted, non-fail) chip
   const ac01ChipClasses=await s4Page.locator("#cases tbody tr").first().locator(".chip").evaluateAll(cs=>cs.map(c=>c.className));
   assert.ok(ac01ChipClasses.every(cls=>cls.includes("badgeMuted")||cls.includes("fail")),`${langBtn} AC-01 has positive chip: ${JSON.stringify(ac01ChipClasses)}`);
 }
 await s4Page.close();
 // Studio Phase A M5: Reports and retest summary truth, explicit scope, zero denominator, and stale response drop.
 const s5Page=await browser.newPage({viewport:{width:1150,height:776}});
 s5Page.setDefaultTimeout(3000);
 await s5Page.addInitScript(()=>{
   window.s5ReleaseOld=null;
   window.s5SummaryMode="unknown";
   window.__TAURI__={core:{invoke:async(action,{input}={})=>{
     if(action==="studio")return {skills:[],sources:[]};
     const op=input?.op;
     if(op==="view")return {enabled:false,level:"ok",used:0,limit:268435456,observations:0,archives:0,projects:{},queue:{rows:[],sources:[],total:0,page_size:100,page:0,classified:0,pending:0,matches:0,used:0},recent:[],reports:[],entries:[]};
     if(op==="qc_capabilities")return {offline_only:true,schema_version:1,enabled_ops:["qc_capabilities","qc_project_list","qc_case_list","qc_suite_list","qc_run_list","qc_run_start","qc_run_summary","qc_report_summary","qc_report_export"]};
     if(op==="qc_project_list")return {projects:[{project_id:"p_s5",name:"ReportProj",revision:1}]};
     if(op==="qc_case_list")return {cases:[]};
     if(op==="qc_suite_list")return {suites:[]};
     if(op==="qc_run_list")return {runs:[{run_id:"r_s5",project_id:"p_s5",build_id:"B1",environment:"staging",status:"active",attempts:[{attempt_id:"a1",case_id:"TC-1",case_revision:1,title:"Login",build_id:"B1",result:"failed",row_version:1,steps:[{ordinal:1,action:"A",expected:"E",actual:"500",verdict:"failed",reason:"err"}]},{attempt_id:"a2",parent_id:"a1",case_id:"TC-1",case_revision:1,title:"Login",build_id:"B2",result:"passed",row_version:1,steps:[{ordinal:1,action:"A",expected:"E",actual:"200",verdict:"passed",reason:""}]}]}]};
     if(op==="qc_run_summary"){
       if(window.s5SummaryMode==="late"){
         return new Promise(resolve=>{window.s5ReleaseOld=()=>resolve({passed:99,failed:0,blocked:0,skipped:0,pending:0,pass_ratio:"99/99",markdown:"STALE_SUMMARY"});});
       }
       return {passed:0,failed:0,blocked:0,skipped:1,pending:2,pass_ratio:"unknown",verified_evidence:false,markdown:"Empty build"};
     }
     if(op==="qc_report_summary"){
       const b=input.build_id;
       return {
         project_id:input.project_id,build_id:b,snapshot_id:"snap_"+(b||"all"),
         manual:{pass_ratio:b==="B1"?"0/1":(b==="B2"?"1/1":"1/2"),denominator:b===null?2:1,blocked:0,skipped:0,failed:b==="B1"?1:(b===null?1:0),passed:b==="B2"?1:(b===null?1:0)},
         vault:{attached:false,observations:0,sample_limit:100},
         performance:{attached:false,samples:0},
         stale_gaps:[],
       };
     }
     if(op==="qc_report_export"){
       return {snapshot_id:"snap_"+(input.build_id||"all"),markdown:"# Report",excel_capability:{supported:false,reason:"none"}};
     }
     throw Error("Unexpected S5 op "+op);
   }}};
 });
 await s5Page.goto(pathToFileURL(path.join(stageDir,"index.html")).href);
 await s5Page.locator("#tab-runs").waitFor({state:"visible"});
 await s5Page.locator("#tab-runs").click();
 await s5Page.locator("#qcRunSummaryBtn").waitFor({state:"visible"});
 // Summary modal must show build, zeroDenominator, evidenceUnconfirmed, skipped & pending
 await s5Page.locator("#qcRunSummaryBtn").click();
 await s5Page.locator("dialog[open]").waitFor({state:"visible"});
 const sumText=await s5Page.locator("dialog[open]").innerText();
 assert.match(sumText,/Build B1|B1/);
 assert.match(sumText,/Unknown \(no eligible cases\)/);
 assert.match(sumText,/Evidence unconfirmed/i);
 assert.match(sumText,/Skipped/i);
 assert.match(sumText,/Pending/i);
 await s5Page.keyboard.press("Escape");
 // Late stale summary response after epoch change must NOT open modal
 const staleDropped=await s5Page.evaluate(async()=>{
   window.s5SummaryMode="late";
   const p=document.getElementById("qcRunSummaryBtn").click();
   await new Promise(r=>setTimeout(r,20));
   qcScope.epoch++;
   window.s5ReleaseOld?.();
   await new Promise(r=>setTimeout(r,30));
   return !document.querySelector("dialog[open]")?.innerText.includes("STALE_SUMMARY");
 });
 assert.equal(staleDropped,true,"Late qc_run_summary must be discarded after scope change");
 // Reports panel shows explicit project + build scope and keeps B1 failure distinct from B2 pass
 await s5Page.locator("#tab-reports").click();
 await s5Page.locator("#qcReportProject").selectOption("p_s5");
 await s5Page.locator("#qcReportBuild").waitFor({state:"visible"});
 await s5Page.locator("#qcReportBuild").selectOption("B1");
 await s5Page.waitForFunction(()=>document.getElementById("qcReportsBar")?.innerText.includes("0/1"));
 const repB1=await s5Page.locator("#qcReportsBar").innerText();
 assert.match(repB1,/ReportProj/);
 assert.match(repB1,/B1/);
 assert.ok(repB1.includes("Passed 0 · Failed 1 · Blocked 0 · Skipped 0"),repB1);
 await s5Page.locator("#qcExportReportBtn").click();
 await s5Page.locator("dialog[open]").waitFor({state:"visible"});
 assert.match(await s5Page.locator("dialog[open]").innerText(),/ReportProj.*B1|B1/);
 await s5Page.keyboard.press("Escape");
 await s5Page.close();
 // Studio Phase A M6: Prevent silent loss of unsaved 7-step case draft when saving requirement or suite.
 const s6Page=await browser.newPage({viewport:{width:1150,height:776}});
 s6Page.setDefaultTimeout(3000);
 await s6Page.addInitScript(()=>{
   window.s6Reqs=[];
   window.s6Suites=[];
   window.s6FailSave=false;
   window.__TAURI__={core:{invoke:async(action,{input}={})=>{
     if(action==="studio")return {skills:[],sources:[]};
     const op=input?.op;
     if(op==="view")return {enabled:false,level:"ok",used:0,limit:268435456,observations:0,archives:0,projects:{},queue:{rows:[],sources:[],total:0,page_size:100,page:0,classified:0,pending:0,matches:0,used:0},recent:[],reports:[],entries:[]};
     if(op==="qc_capabilities")return {offline_only:true,schema_version:1,enabled_ops:["qc_capabilities","qc_project_list","qc_project_save","qc_requirement_list","qc_requirement_save","qc_case_list","qc_case_save","qc_suite_list","qc_suite_save","qc_coverage_view"]};
     if(op==="qc_project_list")return {projects:[{project_id:"p_s6",name:"DraftProj",revision:1}]};
     if(op==="qc_requirement_list")return {requirements:structuredClone(window.s6Reqs)};
     if(op==="qc_requirement_save"){const r={...input,content_digest:"d_"+Date.now(),conflict_flag:false};window.s6Reqs.push(r);return structuredClone(r);}
     if(op==="qc_case_list")return {cases:[]};
     if(op==="qc_case_save"){
       if(window.s6FailSave)throw "stale";
       return {project_id:input.project_id,case_id:"TC-NEW",revision:1,row_version:1,status:"draft",title:input.title,steps:input.steps};
     }
     if(op==="qc_suite_list")return {suites:structuredClone(window.s6Suites)};
     if(op==="qc_suite_save"){window.s6Suites.push({...input,revision:1});return {suite_id:input.suite_id,name:input.name,count:0};}
     if(op==="qc_coverage_view")return {designed:0,total:window.s6Reqs.length,verified_passed:0,design_ratio:"0/"+(window.s6Reqs.length||"unknown"),verified_ratio:"0/"+(window.s6Reqs.length||"unknown"),candidate_build:"B1",rows:[]};
     throw Error("Unexpected S6 op "+op);
   }}};
 });
 await s6Page.goto(pathToFileURL(path.join(stageDir,"index.html")).href);
 await s6Page.locator("#tab-cases").waitFor({state:"visible"});
 await s6Page.locator("#tab-cases").click();
 await s6Page.locator("#qcNewCase").click();
 await s6Page.locator("#qcCaseTitle").fill("Apply discount coupon");
 // Add 6 more steps so total = 7 steps
 for(let i=0;i<6;i++){
   await s6Page.locator("#cases").getByRole("button",{name:/^Add step$|^Add source$/}).click();
 }
 for(let i=0;i<7;i++){
   await s6Page.locator("#qcStepAction"+i).fill("Action step "+(i+1));
   await s6Page.locator("#qcStepExpected"+i).fill("Expected step "+(i+1));
 }
 await s6Page.locator("#qcStepAction6").focus();
 // Switch to Requirements and save AC-17
 await s6Page.locator("#qcSubReqs").click();
 await s6Page.locator("#cases").getByRole("button",{name:"New requirement"}).click();
 const modalInputs=s6Page.locator("dialog[open] input");
 await modalInputs.nth(0).fill("AC-17");
 await modalInputs.nth(1).fill("Coupon expiry");
 await s6Page.locator("dialog[open] textarea").fill("Expired coupon must fail");
 await s6Page.locator("dialog[open] button[type=submit]").click();
 await s6Page.waitForFunction(()=>document.getElementById("notice")?.textContent.includes("AC-17"));
 // Create a suite too — draft must still remain intact
 await s6Page.locator("#qcSubSuites").click();
 await s6Page.locator("#cases").getByRole("button",{name:"New suite"}).click();
 await s6Page.locator("dialog[open] input").nth(0).fill("smoke");
 await s6Page.locator("dialog[open] input").nth(1).fill("Smoke");
 await s6Page.locator("dialog[open] button[type=submit]").click();
 await s6Page.waitForFunction(()=>document.getElementById("notice")?.textContent.includes("Smoke"));
 // Return to Cases and assert all 7 steps, title, dirty flag, and focus survived
 await s6Page.locator("#qcSubCases").click();
 assert.equal(await s6Page.locator("#qcCaseTitle").inputValue(),"Apply discount coupon");
 for(let i=0;i<7;i++){
   assert.equal(await s6Page.locator("#qcStepAction"+i).inputValue(),"Action step "+(i+1));
   assert.equal(await s6Page.locator("#qcStepExpected"+i).inputValue(),"Expected step "+(i+1));
 }
 assert.equal(await s6Page.evaluate(()=>window.qcCasesState.dirty),true);
 assert.equal(await s6Page.evaluate(()=>document.activeElement?.id),"qcStepAction6");
 // Failed save keeps draft and dirty=true
 await s6Page.evaluate(()=>{window.s6FailSave=true;});
 await s6Page.locator("#qcSaveCase").click();
 await s6Page.waitForFunction(()=>!document.getElementById("notice")?.hidden);
 assert.equal(await s6Page.locator("#qcCaseTitle").inputValue(),"Apply discount coupon");
 assert.equal(await s6Page.evaluate(()=>window.qcCasesState.dirty),true);
 // Cancel in dirty dialog keeps draft; Discard clears it
 await s6Page.locator("#qcNewCase").click();
 await s6Page.locator("dialog[open]").waitFor({state:"visible"});
 await s6Page.getByRole("button",{name:"Keep editing"}).click();
 assert.equal(await s6Page.locator("#qcCaseTitle").inputValue(),"Apply discount coupon");
 await s6Page.locator("#qcNewCase").click();
 await s6Page.getByRole("button",{name:"Discard"}).click();
 assert.equal(await s6Page.locator("#qcCaseTitle").inputValue(),"");
 await s6Page.close();
 // Studio Phase A M7: Same-name QC project disambiguation, modal draft guard (no bare confirm), locale switch & beforeunload.
 const s7Page=await browser.newPage({viewport:{width:1150,height:776}});
 s7Page.setDefaultTimeout(3000);
 await s7Page.addInitScript(()=>{
   window.s7ConfirmCalls=0;
   window.confirm=()=>{window.s7ConfirmCalls++;return true;};
   window.s7ReleaseOld=null;
   window.s7DelayProj1=false;
   window.__TAURI__={core:{invoke:async(action,{input}={})=>{
     if(action==="studio")return {skills:[],sources:[]};
     const op=input?.op;
     if(op==="view")return {enabled:false,level:"ok",used:0,limit:268435456,observations:0,archives:0,projects:{},queue:{rows:[],sources:[],total:0,page_size:100,page:0,classified:0,pending:0,matches:0,used:0},recent:[],reports:[],entries:[]};
     if(op==="qc_capabilities")return {offline_only:true,schema_version:1,enabled_ops:["qc_capabilities","qc_project_list","qc_case_list","qc_suite_list","qc_run_list","qc_run_start","qc_run_step","qc_run_finish"]};
     if(op==="qc_project_list")return {projects:[{project_id:"p_aaa1",name:"Checkout",revision:1},{project_id:"p_bbb2",name:"Checkout",revision:1}]};
     if(op==="qc_case_list")return {cases:[]};
     if(op==="qc_suite_list")return {suites:[]};
     if(op==="qc_run_list"){
       if(input.project_id==="p_aaa1"){
         const payload={runs:[{run_id:"r_a",project_id:"p_aaa1",build_id:"B1",environment:"staging",status:"active",attempts:[{attempt_id:"att_a1",case_id:"TC-A1",case_revision:1,title:"ProjA Case1",build_id:"B1",result:"pending",row_version:1,steps:[{ordinal:1,action:"Act 1",expected:"Exp 1",actual:"",verdict:"pending",reason:""},{ordinal:2,action:"Act 2",expected:"Exp 2",actual:"",verdict:"pending",reason:""}]}]}]};
         if(window.s7DelayProj1){return new Promise(resolve=>{window.s7ReleaseOld=()=>resolve(payload);});}
         return payload;
       }
       return {runs:[{run_id:"r_b",project_id:"p_bbb2",build_id:"B1",environment:"staging",status:"active",attempts:[{attempt_id:"att_b1",case_id:"TC-B1",case_revision:1,title:"ProjB Case1",build_id:"B1",result:"pending",row_version:1,steps:[{ordinal:1,action:"Act B",expected:"Exp B",actual:"",verdict:"pending",reason:""}]}]}]};
     }
     throw Error("Unexpected S7 op "+op);
   }}};
 });
 await s7Page.goto(pathToFileURL(path.join(stageDir,"index.html")).href);
 await s7Page.locator("#tab-runs").waitFor({state:"visible"});
 await s7Page.locator("#tab-runs").click();
 await s7Page.locator("#qcRunProjectSelect").waitFor({state:"visible"});
 const s7Opts=await s7Page.locator("#qcRunProjectSelect option").allInnerTexts();
 assert.ok(s7Opts.some(x=>x.includes("Checkout #aaa1")),"Missing disambiguated Checkout #aaa1: "+JSON.stringify(s7Opts));
 assert.ok(s7Opts.some(x=>x.includes("Checkout #bbb2")),"Missing disambiguated Checkout #bbb2: "+JSON.stringify(s7Opts));
 // Edit manual step actual result -> dirty=true
 await s7Page.locator("#qcActualInput").fill("Observed error 502");
 // Switching language preserves dirty manual draft
 await s7Page.locator("#vi").click();
 assert.equal(await s7Page.locator("#qcActualInput").inputValue(),"Observed error 502");
 assert.equal(await s7Page.evaluate(()=>window.qcRunsUI.dirty),true);
 await s7Page.locator("#en").click();
 assert.equal(await s7Page.locator("#qcActualInput").inputValue(),"Observed error 502");
 // beforeunload blocks when dirty
 const unloadDirty=await s7Page.evaluate(()=>{
   const ev=new Event("beforeunload",{cancelable:true});
   Object.defineProperty(ev,"returnValue",{writable:true,value:undefined});
   window.dispatchEvent(ev);
   return ev.defaultPrevented;
 });
 assert.equal(unloadDirty,true,"beforeunload must guard dirty manual edits");
 // Switching step opens modal guard (NOT bare window.confirm)
 await s7Page.locator("#runs article .subnav button").nth(1).click();
 await s7Page.locator("dialog[open]").waitFor({state:"visible"});
 assert.equal(await s7Page.evaluate(()=>window.s7ConfirmCalls),0,"Must use modal dialog instead of bare confirm()");
 await s7Page.getByRole("button",{name:"Keep editing"}).click();
 assert.equal(await s7Page.locator("#qcActualInput").inputValue(),"Observed error 502");
 // Discard changes proceeds cleanly
 await s7Page.locator("#runs article .subnav button").nth(1).click();
 await s7Page.getByRole("button",{name:"Discard"}).click();
 await s7Page.waitForFunction(()=>window.qcRunsUI.selectedOrdinal===2);
 // Delayed response from project A cannot overwrite project B
 const s7RaceOk=await s7Page.evaluate(async()=>{
   window.s7DelayProj1=true;
   const slowA=window.qcRefreshRuns("p_aaa1");
   await new Promise(r=>setTimeout(r,20));
   window.s7DelayProj1=false;
   await window.qcRefreshRuns("p_bbb2");
   window.s7ReleaseOld?.();
   await slowA;
   return document.getElementById("runs")?.innerText||"";
 });
 assert.match(s7RaceOk,/ProjB Case1/);
 assert.doesNotMatch(s7RaceOk,/ProjA Case1/);
 await s7Page.close();
 // Studio Phase A M8: Contrast >= 3:1 for --border vs --panel (light & dark), spacing tokens, and global textarea rules.
 const s8Page=await browser.newPage({viewport:{width:1150,height:776}});
 s8Page.setDefaultTimeout(3000);
 await s8Page.goto(pathToFileURL(path.join(stageDir,"index.html")).href);
 const checkContrast=async(scheme)=>{
   await s8Page.emulateMedia({colorScheme:scheme});
   return s8Page.evaluate(()=>{
     const probe=document.createElement("div");
     const ta=document.createElement("textarea");
     ta.value="Kiểm thử tiếng Việt có dấu";
     document.body.append(probe,ta);
     const rootCs=getComputedStyle(document.documentElement);
     const parseRgb=s=>{const m=s.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);return m?[+m[1],+m[2],+m[3]]:null;};
     const lum=([r,g,b])=>{const c=[r,g,b].map(v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);});return 0.2126*c[0]+0.7152*c[1]+0.0722*c[2];};
     const ratio=(a,b)=>{const l1=lum(a),l2=lum(b);return (Math.max(l1,l2)+0.05)/(Math.min(l1,l2)+0.05);};
     probe.style.color="var(--border)";
     const borderRgb=parseRgb(getComputedStyle(probe).color);
     probe.style.color="var(--panel)";
     const panelRgb=parseRgb(getComputedStyle(probe).color);
     const taCs=getComputedStyle(ta);
     const out={
       sp2:rootCs.getPropertyValue("--sp-2").trim(),
       sp4:rootCs.getPropertyValue("--sp-4").trim(),
       borderContrast:borderRgb&&panelRgb?ratio(borderRgb,panelRgb):0,
       taBorderStyle:taCs.borderTopStyle,
       taBorderWidth:parseFloat(taCs.borderTopWidth)||0,
       taRadius:parseFloat(taCs.borderTopLeftRadius)||0,
     };
     probe.remove();ta.remove();
     return out;
   });
 };
 for(const scheme of ["light","dark"]){
   const s8=await checkContrast(scheme);
   assert.equal(s8.sp2,"8px",scheme+" missing --sp-2=8px");
   assert.equal(s8.sp4,"16px",scheme+" missing --sp-4=16px");
   assert.ok(s8.borderContrast>=3.0,`${scheme} --border vs --panel contrast too low: ${s8.borderContrast.toFixed(2)}`);
   assert.equal(s8.taBorderStyle,"solid",scheme+" textarea border style must be solid");
   assert.ok(s8.taBorderWidth>=1,scheme+" textarea border width must be >=1px");
   assert.ok(s8.taRadius>=6,scheme+" textarea border radius must be >=6px");
 }
 await s8Page.close();
 // Studio Phase A M9: Single vertical scroll owner, reachable last row at 840x610 across 0/1/18/100 rows, sticky thead, return to first row.
 const s9Page=await browser.newPage({viewport:{width:840,height:610}});
 s9Page.setDefaultTimeout(3000);
 await s9Page.addInitScript(()=>{
   const makeReqs=n=>Array.from({length:n},(_,i)=>({
     external_id:"AC-"+String(i+1).padStart(2,"0"),
     title:"LONG_REQ_"+String(i+1).padStart(3,"0")+" Kiểm tra bảng dài với mã rất dài không tràn khung",
     body:"Body "+i,doc_version:"1.0",source_anchor:"spec:"+(i+1),content_digest:"d_"+i,conflict_flag:false
   }));
   const makeCov=n=>({
     designed:0,total:n,verified_passed:0,
     design_ratio:n?"0/"+n:"unknown",verified_ratio:n?"0/"+n:"unknown",candidate_build:"B1",
     rows:makeReqs(n).map(r=>({requirement_id:r.external_id,state:"untested",linked_cases:[],missing_oracle:false,content_digest:r.content_digest}))
   });
   window.s9Count=18;
   window.__TAURI__={core:{invoke:async(action,{input}={})=>{
     if(action==="studio")return {skills:[],sources:[]};
     const op=input?.op;
     if(op==="view")return {enabled:false,level:"ok",used:0,limit:268435456,observations:0,archives:0,projects:{},queue:{rows:[],sources:[],total:0,page_size:100,page:0,classified:0,pending:0,matches:0,used:0},recent:[],reports:[],entries:[]};
     if(op==="qc_capabilities")return {offline_only:true,schema_version:1,enabled_ops:["qc_capabilities","qc_project_list","qc_requirement_list","qc_case_list","qc_case_save","qc_suite_list","qc_coverage_view"]};
     if(op==="qc_project_list")return {projects:[{project_id:"p_s9",name:"LongTableProj",revision:1}]};
     if(op==="qc_requirement_list")return {requirements:makeReqs(window.s9Count)};
     if(op==="qc_case_list")return {cases:[]};
     if(op==="qc_suite_list")return {suites:Array.from({length:window.s9Count},(_,i)=>({suite_id:"suite_"+i,name:"Suite "+i,cases:[]}))};
     if(op==="qc_coverage_view")return makeCov(window.s9Count);
     throw Error("Unexpected S9 op "+op);
   }}};
 });
 await s9Page.goto(pathToFileURL(path.join(stageDir,"index.html")).href);
 await s9Page.addScriptTag({content:LAYOUT_SENSOR_JS});
 await s9Page.locator("#tab-cases").waitFor({state:"visible"});
 await s9Page.locator("#tab-cases").click();
 // Helper to test a subview across 0, 1, 18, and 100 rows
 const checkS9Count=async(subId,count)=>{
   await s9Page.evaluate(async c=>{
     window.s9Count=c;
     await window.qcRefreshProjects("p_s9");
   },count);
   await s9Page.locator(subId).click();
   if(count===0){
     const hasEmpty=await s9Page.locator("#cases .card.empty").count();
     assert.ok(hasEmpty>=1,`${subId} count=0 must show empty card`);
     return;
   }
   await s9Page.locator("#cases tbody tr").first().waitFor({state:"visible"});
   const res=await s9Page.evaluate(()=>{
     const box=document.querySelector("#cases .card.scroll");
     const rows=document.querySelectorAll("#cases tbody tr");
     const last=window.probeLastRowReachable(box,rows[rows.length-1]);
     const th=box?.querySelector("thead th");
     const cr=box?.getBoundingClientRect();
     const thTopOk=Boolean(th&&cr&&th.getBoundingClientRect().top<=cr.top+2.5);
     if(box)box.scrollTop=0;
     const first=rows[0]?.getBoundingClientRect();
     const thBottom=th?.getBoundingClientRect().bottom||0;
     const firstTopOk=Boolean(first&&cr&&first.top>=thBottom-2.5&&first.bottom<=cr.bottom+1.5);
     return {last,thTopOk,firstTopOk,rowCount:rows.length,lastText:rows[rows.length-1]?.innerText||""};
   });
   assert.equal(res.rowCount,count,`${subId} expected ${count} rows`);
   assert.equal(res.last.reachable,true,`${subId} count=${count} last row unreachable: ${JSON.stringify(res.last)}`);
   assert.equal(res.thTopOk,true,`${subId} count=${count} sticky thead lost on scroll`);
   assert.equal(res.firstTopOk,true,`${subId} count=${count} returning to row 1 failed`);
   if(count===18)assert.match(res.lastText,/AC-18|Suite 17/);
   if(count===100)assert.match(res.lastText,/AC-100|Suite 99/);
 };
 for(const count of [0,1,18,100]){
   await checkS9Count("#qcSubReqs",count);
   await checkS9Count("#qcSubCoverage",count);
   await checkS9Count("#qcSubSuites",count);
 }
 await s9Page.close();
 // Studio Phase A M10: Skill cards sized to content across 0/1/52/60 skills, EN/VI, light/dark, 840x610 & 1150x776; 4-skill limit & clear search.
 const s10Raw=JSON.parse(fs.readFileSync(path.join(here,"..","skills_index.json"),"utf8"));
 const s10Base=(s10Raw.skills||s10Raw).slice(0,52).map(s=>({
   id:s.id,domain:s.domain||"01-web-automation",summary:s.description||s.summary||s.id
 }));
 while(s10Base.length<60){
   const k=s10Base.length+1;
   s10Base.push({id:"extra-skill-"+k,domain:"09-workflow",summary:"Extra workflow skill "+k+" — Kiểm tra độ cao thẻ kỹ năng tiếng Việt có dấu dài"});
 }
 for(const count of [0,1,52,60]){
   const s10Page=await browser.newPage({viewport:{width:840,height:610}});
   s10Page.setDefaultTimeout(3000);
   await s10Page.addInitScript(({list})=>{
     window.__TAURI__={core:{invoke:async(action,{input}={})=>{
       if(action==="studio"){
         if(input.op==="catalog")return {skills:list,sources:[{id:"codex_cli",installed:true},{id:"deterministic_only",installed:true}]};
         return {ok:true};
       }
       if(input?.op==="view")return {enabled:false,level:"ok",used:0,limit:268435456,observations:0,archives:0,projects:{},queue:{rows:[],sources:[],total:0,page_size:100,page:0,classified:0,pending:0,matches:0,used:0},recent:[],reports:[],entries:[]};
       if(input?.op==="qc_capabilities")return {offline_only:true,schema_version:1,enabled_ops:[]};
       return {ok:true};
     }}};
   },{list:s10Base.slice(0,count)});
   await s10Page.goto(pathToFileURL(path.join(stageDir,"index.html")).href);
   await s10Page.addScriptTag({content:LAYOUT_SENSOR_JS});
   await s10Page.locator("#tab-skills").click();
   if(count===0){
     await s10Page.locator("#skills .skillList").waitFor({state:"visible"});
     assert.equal(await s10Page.locator("#skills .skill").count(),0);
     await s10Page.close();
     continue;
   }
   await s10Page.locator("#skills .skill").first().waitFor({state:"visible"});
   for(const vp of [{width:840,height:610},{width:1150,height:776}]){
     await s10Page.setViewportSize(vp);
     for(const [langBtn,scheme] of [["#vi","dark"],["#en","light"]]){
       await s10Page.emulateMedia({colorScheme:scheme});
       await s10Page.locator(langBtn).click();
       const geom=await s10Page.evaluate(()=>{
         const list=document.querySelector("#skills .skillList");
         if(list)list.scrollTop=list.scrollHeight;
         const cards=document.querySelectorAll("#skills .skill");
         return {
           n:cards.length,
           clipped:window.probeCardClipping(cards),
           overlaps:window.probeRectOverlap(cards),
           scrollOk:list?(list.scrollTop>=0):false,
           hasNullText:[...cards].some(c=>[...c.childNodes].some(n=>n.nodeType===3&&n.nodeValue.trim()==="null")),
         };
       });
       assert.equal(geom.n,count,`skills count mismatch ${vp.width} ${langBtn}`);
       assert.equal(geom.hasNullText,false,`skill card rendered literal null ${vp.width} ${langBtn}/${scheme}`);
       assert.equal(geom.clipped.length,0,`clipped skill cards count=${count} ${vp.width} ${langBtn}/${scheme}: ${JSON.stringify(geom.clipped.slice(0,3))}`);
       assert.equal(geom.overlaps.length,0,`overlapping skill cards count=${count} ${vp.width} ${langBtn}/${scheme}: ${JSON.stringify(geom.overlaps.slice(0,3))}`);
     }
   }
   if(count>=52){
     await s10Page.locator("#en").click();
     // Reset selection first in case previous tests had state (fresh page so empty)
     const cards=s10Page.locator("#skills button.skill");
     for(let i=0;i<4;i++)await cards.nth(i).click();
     assert.equal(await s10Page.locator("#skillLimitHint").isVisible(),true,"#skillLimitHint must be visible at 4 selected skills");
     assert.match(await s10Page.locator("#skillLimitHint").innerText(),/Maximum of 4 skills selected/);
     assert.equal(await cards.nth(4).isDisabled(),true,"5th skill must be disabled when 4 selected");
     await cards.nth(0).click();
     assert.equal(await cards.nth(4).isDisabled(),false,"5th skill must re-enable after deselecting 1");
     assert.equal(await s10Page.locator("#skillLimitHint").isVisible(),false,"#skillLimitHint must hide when <4 selected");
     const search=s10Page.locator('#skills input[type="search"]');
     await search.fill("zzz_no_match_xyz");
     await s10Page.locator("#clearSkillSearch").waitFor({state:"visible"});
     assert.match(await s10Page.locator("#clearSkillSearch").innerText(),/Clear search/);
     await s10Page.locator("#clearSkillSearch").click();
     assert.equal(await s10Page.locator("#skills button.skill").count(),count,"Clear search must restore all skills");
   }
   await s10Page.close();
 }
 // Studio Phase A M11: Manual run controls split primary/secondary, Finish attempt label, no overlaps/clipping, toast does not overlap controls.
 const s11Page=await browser.newPage({viewport:{width:840,height:610}});
 s11Page.setDefaultTimeout(3000);
 await s11Page.addInitScript(()=>{
   window.__TAURI__={core:{invoke:async(action,{input}={})=>{
     if(action==="studio")return {skills:[],sources:[]};
     const op=input?.op;
     if(op==="view")return {enabled:false,level:"ok",used:0,limit:268435456,observations:0,archives:0,projects:{},queue:{rows:[],sources:[],total:0,page_size:100,page:0,classified:0,pending:0,matches:0,used:0},recent:[],reports:[],entries:[]};
     if(op==="qc_capabilities")return {offline_only:true,schema_version:1,enabled_ops:["qc_capabilities","qc_project_list","qc_case_list","qc_case_save","qc_suite_list","qc_run_list","qc_run_start","qc_run_step","qc_run_finish","qc_run_retest","qc_run_attach","qc_run_summary","qc_finding_list","qc_finding_save"]};
     if(op==="qc_project_list")return {projects:[{project_id:"p_s11",name:"ManualProj",revision:1}]};
     if(op==="qc_case_list")return {cases:[{project_id:"p_s11",case_id:"TC-11",revision:1,row_version:1,status:"approved",title:"Checkout flow",steps:[{ordinal:1,action:"Pay",expected:"Done"}]}]};
     if(op==="qc_suite_list")return {suites:[]};
     if(op==="qc_finding_list")return {findings:[]};
     if(op==="qc_run_list")return {runs:[
       {run_id:"r_active",project_id:"p_s11",build_id:"B1",environment:"staging",status:"active",attempts:[
         {attempt_id:"att_act",case_id:"TC-11",case_revision:1,title:"Checkout flow",build_id:"B1",result:"failed",row_version:1,steps:[{ordinal:1,action:"Pay",expected:"Done",actual:"500",verdict:"failed",reason:"Server 500"}]},
         {attempt_id:"att_ret",parent_id:"att_act",case_id:"TC-11",case_revision:1,title:"Checkout flow",build_id:"B2",result:"pending",row_version:1,steps:[{ordinal:1,action:"Pay",expected:"Done",actual:"",verdict:"pending",reason:""}]}
       ]},
       {run_id:"r_paused",project_id:"p_s11",build_id:"B1",environment:"staging",status:"paused",attempts:[
         {attempt_id:"att_pau",case_id:"TC-11",case_revision:1,title:"Checkout flow",build_id:"B1",result:"pending",row_version:1,steps:[{ordinal:1,action:"Pay",expected:"Done",actual:"",verdict:"pending",reason:""}]}
       ]},
       {run_id:"r_done",project_id:"p_s11",build_id:"B1",environment:"staging",status:"finished",attempts:[
         {attempt_id:"att_fin",case_id:"TC-11",case_revision:1,title:"Checkout flow",build_id:"B1",result:"passed",row_version:2,steps:[{ordinal:1,action:"Pay",expected:"Done",actual:"OK",verdict:"passed",reason:""}]}
       ]}
     ]};
     throw Error("Unexpected S11 op "+op);
   }}};
 });
 await s11Page.goto(pathToFileURL(path.join(stageDir,"index.html")).href);
 await s11Page.addScriptTag({content:LAYOUT_SENSOR_JS});
 await s11Page.locator("#tab-runs").waitFor({state:"visible"});
 await s11Page.locator("#tab-runs").click();
 const checkS11State=async(labelName,expectedFinish)=>{
   const res=await s11Page.evaluate(()=>{
     const notice=document.getElementById("notice");
     const prevHidden=notice.hidden, prevText=notice.textContent;
     notice.textContent="Saved test step successfully";
     notice.hidden=false;
     const art=document.querySelector("#runs article");
     if(art)art.scrollTop=art.scrollHeight;
     const btns=[...document.querySelectorAll("#runs .controls button")];
     const artRect=art?.getBoundingClientRect();
     const overlaps=window.probeRectOverlap(btns);
     const noticeOverlaps=window.probeRectOverlap([notice,...btns]).filter(h=>h.a==="notice"||h.b==="notice");
     const clippedBtns=btns.filter(b=>b.scrollWidth>b.clientWidth+2).map(b=>b.id||b.textContent);
     const outsideBtns=btns.filter(b=>artRect&&b.getBoundingClientRect().right>artRect.right+1.5).map(b=>b.id||b.textContent);
     const hasPrimary=Boolean(document.querySelector("#runs .controls .controlsPrimary"));
     const hasSecondary=Boolean(document.querySelector("#runs .controls .controlsSecondary"));
     const finishText=document.getElementById("qcFinishAttemptBtn")?.textContent?.trim()||"";
     notice.hidden=prevHidden;notice.textContent=prevText;
     return {overlaps,noticeOverlaps,clippedBtns,outsideBtns,hasPrimary,hasSecondary,finishText,btnCount:btns.length};
   });
   assert.equal(res.finishText,expectedFinish,`${labelName} #qcFinishAttemptBtn label mismatch`);
   assert.equal(res.hasPrimary,true,`${labelName} missing .controlsPrimary`);
   assert.equal(res.hasSecondary,true,`${labelName} missing .controlsSecondary`);
   assert.equal(res.overlaps.length,0,`${labelName} overlapping controls: ${JSON.stringify(res.overlaps)}`);
   assert.equal(res.outsideBtns.length,0,`${labelName} buttons overflow article right edge: ${JSON.stringify(res.outsideBtns)}`);
   assert.equal(res.clippedBtns.length,0,`${labelName} buttons clip text horizontally: ${JSON.stringify(res.clippedBtns)}`);
   assert.equal(res.noticeOverlaps.length,0,`${labelName} #notice overlaps manual controls: ${JSON.stringify(res.noticeOverlaps)}`);
 };
 await s11Page.locator("#qcFinishAttemptBtn").waitFor({state:"visible"});
 await checkS11State("active-failed-en","Finish attempt");
 await s11Page.locator("#vi").click();
 await checkS11State("active-failed-vi","Chốt kết quả");
 await s11Page.locator("#en").click();
 // Retest attempt in active run
 await s11Page.locator("#runs aside button.item").nth(1).click();
 await checkS11State("retest-en","Finish attempt");
 // Paused run
 await s11Page.locator("#qcRunSelect").selectOption("r_paused");
 await checkS11State("paused-en","Finish attempt");
 // Finished run
 await s11Page.locator("#qcRunSelect").selectOption("r_done");
 await checkS11State("finished-en","Finish attempt");
 await s11Page.close();
 // Studio Phase A M12: Functional split panes (ARIA separator, pointer drag, Escape cancel, keyboard resize, narrow single-pane fallback + focus restore).
 const s12Page=await browser.newPage({viewport:{width:1150,height:776}});
 s12Page.setDefaultTimeout(3000);
 await s12Page.addInitScript(()=>{
   window.__TAURI__={core:{invoke:async(action,{input}={})=>{
     if(action==="studio")return {skills:[],sources:[]};
     const op=input?.op;
     if(op==="view")return {enabled:false,level:"ok",used:0,limit:268435456,observations:0,archives:0,projects:{},queue:{rows:[],sources:[],total:0,page_size:100,page:0,classified:0,pending:0,matches:0,used:0},recent:[],reports:[],entries:[]};
     if(op==="qc_capabilities")return {offline_only:true,schema_version:1,enabled_ops:["qc_capabilities","qc_project_list","qc_requirement_list","qc_case_list","qc_case_save","qc_suite_list","qc_coverage_view"]};
     if(op==="qc_project_list")return {projects:[{project_id:"p_s12",name:"SplitProj",revision:1}]};
     if(op==="qc_requirement_list")return {requirements:[]};
     if(op==="qc_case_list")return {cases:[
       {project_id:"p_s12",case_id:"TC-01",revision:1,row_version:1,status:"draft",title:"First case",priority:"P1",preconditions:"",test_data:"",requirement_refs:[],steps:[{ordinal:1,action:"Open",expected:"Visible"}]},
       {project_id:"p_s12",case_id:"TC-02",revision:1,row_version:1,status:"approved",title:"Second case",priority:"P0",preconditions:"",test_data:"",requirement_refs:[],steps:[{ordinal:1,action:"Click",expected:"Saved"}]}
     ]};
     if(op==="qc_suite_list")return {suites:[]};
     if(op==="qc_coverage_view")return {designed:0,total:0,verified_passed:0,design_ratio:"unknown",verified_ratio:"unknown",candidate_build:"B1",rows:[]};
     throw Error("Unexpected S12 op "+op);
   }}};
 });
 await s12Page.goto(pathToFileURL(path.join(stageDir,"index.html")).href);
 await s12Page.locator("#tab-cases").waitFor({state:"visible"});
 await s12Page.locator("#tab-cases").click();
 const resizer=s12Page.locator("#cases .splitResizer");
 await resizer.waitFor({state:"visible"});
 const aria=await resizer.evaluate(el=>({
   role:el.getAttribute("role"),
   orient:el.getAttribute("aria-orientation"),
   min:el.getAttribute("aria-valuemin"),
   max:el.getAttribute("aria-valuemax"),
   now:el.getAttribute("aria-valuenow"),
 }));
 assert.equal(aria.role,"separator");
 assert.equal(aria.orient,"vertical","Missing aria-orientation=vertical");
 assert.equal(aria.min,"220","Missing aria-valuemin=220");
 assert.ok(Number(aria.max)>320,"Missing valid aria-valuemax");
 assert.equal(aria.now,"320","Missing aria-valuenow=320");
 // Dirty edit must survive resizing
 await s12Page.locator("#qcCaseTitle").fill("Unsaved split title");
 const rbox=await resizer.boundingBox();
 assert.ok(rbox,"Resizer boundingBox missing");
 await s12Page.mouse.move(rbox.x+rbox.width/2,rbox.y+rbox.height/2);
 await s12Page.mouse.down();
 await s12Page.mouse.move(rbox.x+rbox.width/2+74,rbox.y+rbox.height/2);
 await s12Page.mouse.up();
 const draggedWidth=await s12Page.evaluate(()=>Math.round(document.querySelector("#cases aside").getBoundingClientRect().width));
 assert.ok(draggedWidth>=380&&draggedWidth<=410,`Drag +74px expected aside width 380..410, got ${draggedWidth}`);
 assert.equal(await s12Page.locator("#qcCaseTitle").inputValue(),"Unsaved split title");
 // Drag +60px then Escape cancels back to draggedWidth
 const rbox2=await resizer.boundingBox();
 await s12Page.mouse.move(rbox2.x+rbox2.width/2,rbox2.y+rbox2.height/2);
 await s12Page.mouse.down();
 await s12Page.mouse.move(rbox2.x+rbox2.width/2+60,rbox2.y+rbox2.height/2);
 await s12Page.keyboard.press("Escape");
 await s12Page.mouse.up();
 const afterCancel=await s12Page.evaluate(()=>Math.round(document.querySelector("#cases aside").getBoundingClientRect().width));
 assert.ok(Math.abs(afterCancel-draggedWidth)<=2,`Escape must cancel drag back to ${draggedWidth}, got ${afterCancel}`);
 // Keyboard resizing: ArrowRight (+16), ArrowLeft (-16), End (max), Home (220), Enter (reset 320)
 await resizer.focus();
 const beforeArrow=Number(await resizer.getAttribute("aria-valuenow"));
 await s12Page.keyboard.press("ArrowRight");
 assert.equal(Number(await resizer.getAttribute("aria-valuenow")),beforeArrow+16,"ArrowRight +16 failed");
 await s12Page.keyboard.press("ArrowLeft");
 assert.equal(Number(await resizer.getAttribute("aria-valuenow")),beforeArrow,"ArrowLeft -16 failed");
 await s12Page.keyboard.press("End");
 assert.equal(Number(await resizer.getAttribute("aria-valuenow")),Number(await resizer.getAttribute("aria-valuemax")),"End must jump to aria-valuemax");
 await s12Page.keyboard.press("Home");
 assert.equal(Number(await resizer.getAttribute("aria-valuenow")),220,"Home must jump to 220");
 await s12Page.keyboard.press("Enter");
 assert.equal(Number(await resizer.getAttribute("aria-valuenow")),320,"Enter must reset to 320");
 assert.equal(await s12Page.locator("#qcCaseTitle").inputValue(),"Unsaved split title");
 // Narrow viewport single-pane fallback at 520x610
 await s12Page.setViewportSize({width:520,height:610});
 await s12Page.waitForFunction(()=>document.querySelector("#cases .split.resizable")?.classList.contains("narrowSplit"));
 const narrowState=await resizer.evaluate(el=>({display:getComputedStyle(el).display,tabIndex:el.tabIndex,hidden:el.getAttribute("aria-hidden")}));
 assert.equal(narrowState.display,"none","Resizer must be hidden in narrow single-pane mode");
 assert.equal(narrowState.tabIndex,-1,"Resizer must not be keyboard-focusable in narrow mode");
 // Click TC-02 after discarding dirty draft
 await s12Page.locator('#cases aside button.item[data-case-id="TC-02"]').click();
 await s12Page.locator("dialog[open]").waitFor({state:"visible"});
 await s12Page.getByRole("button",{name:"Discard"}).click();
 await s12Page.locator("#qcBackToList").waitFor({state:"visible"});
 assert.match(await s12Page.locator("#qcBackToList").innerText(),/Back to list/);
 await s12Page.locator("#qcBackToList").click();
 assert.equal(await s12Page.evaluate(()=>document.activeElement?.dataset?.caseId),"TC-02","Back to list must restore focus to selected case button");
 await s12Page.close();
 // Hub v9.4.0 M20: Business review workspace, cited explanations, auditable decisions, cross-project wipe.
 const m20Page=await browser.newPage({viewport:{width:1150,height:776}});
 m20Page.setDefaultTimeout(3000);
 await m20Page.addInitScript(()=>{
   window.m20Decisions={
     p_m20_a:[{project_id:"p_m20_a",build_id:"B1",requirement_id:"AC-20",decision:"Initial threshold 100",reviewer:"lead-1",note:"v1",recorded_at_ms:1700000001000}],
     p_m20_b:[],
   };
   window.__TAURI__={core:{invoke:async(action,{input}={})=>{
     if(action==="studio"){
       if(input.op==="catalog")return {skills:[],sources:[]};
       return {ok:true};
     }
     const op=input?.op;
     if(op==="view")return {enabled:false,level:"ok",used:0,limit:268435456,observations:0,archives:0,projects:{},queue:{rows:[],sources:[],total:0,page_size:100,page:0,classified:0,pending:0,matches:0,used:0},recent:[],reports:[],entries:[]};
     if(op==="qc_capabilities")return {offline_only:true,schema_version:1,enabled_ops:["qc_capabilities","qc_project_list","qc_case_list","qc_case_save","qc_business_review","qc_business_explain"]};
     if(op==="qc_project_list")return {projects:[{project_id:"p_m20_a",name:"Billing Portal",revision:1},{project_id:"p_m20_b",name:"Billing Portal",revision:1}]};
     if(op==="qc_case_list")return {cases:[]};
     if(op==="qc_business_review"){
       const pid=input.project_id;
       if(input.action==="resolve"){
         window.m20Decisions[pid].push({
           project_id:pid,build_id:input.build_id||"B1",requirement_id:input.requirement_id,
           decision:input.decision,reviewer:input.reviewer||"local-reviewer",note:input.note||"",recorded_at_ms:1700000002000
         });
       }
       const gaps=pid==="p_m20_a"?[{kind:"missing_case",requirement_id:"AC-21",detail:"No linked case"}]:[];
       const contradictions=pid==="p_m20_a"?[{kind:"requirement_conflict",requirement_id:"AC-20",doc_version:"2.0"}]:[];
       return {project_id:pid,build_id:input.build_id||"B1",gaps,contradictions,unresolved_count:gaps.length+contradictions.length,decisions:structuredClone(window.m20Decisions[pid]||[])};
     }
     if(op==="qc_business_explain"){
       if(input.project_id==="p_m20_b"){
         return {project:"p_m20_b",status:"supported",answer:"Beta-only rule confirmed.",citations:[{source_id:"doc_b:1:p1",requirement_id:"AC-99",doc_id:"doc_b",doc_version:"1.0",source_anchor:"p:1",build_id:"B1",digest:"db"}],abstained:false,uncertainty:"low",build_id:"B1",refused_instructions:[],ai_used:false};
       }
       if((input.question||"").includes("AC-999")){
         return {project:"p_m20_a",status:"insufficient_evidence",answer:"Insufficient evidence in scoped project records to answer this question.",citations:[],abstained:true,uncertainty:"high",build_id:"B1",refused_instructions:[],ai_used:false};
       }
       return {project:"p_m20_a",status:"supported",answer:"Alpha AC-20 requires finance sign-off.",citations:[{source_id:"doc_a:1:p20",requirement_id:"AC-20",doc_id:"doc_a",doc_version:"1.0",source_anchor:"p:20",build_id:"B1",digest:"da"}],abstained:false,uncertainty:"low",build_id:"B1",refused_instructions:[],ai_used:false};
     }
     throw Error("Unexpected M20 op "+op);
   }}};
 });
 async function openGovernance(page,id){
   const row=page.locator("#"+id);
   const summary=row.locator(":scope > summary");
   await summary.waitFor({state:"visible"});
   assert.equal(await row.locator(".governanceBody").isVisible(),false);
   await summary.press("Enter");
   await row.locator(".governanceBody").waitFor({state:"visible"});
 }
 await m20Page.goto(pathToFileURL(path.join(stageDir,"index.html")).href);
 await m20Page.locator("#qcBusinessReview").waitFor({state:"visible"});
 await openGovernance(m20Page,"qcBusinessReview");
 assert.equal(await m20Page.locator("#qcAdvancedGrid .governanceRow:visible").count(),4);
 assert.equal(await m20Page.locator("#qcAdvancedGrid .governanceBody:visible").count(),1);
 const m20Init=await m20Page.locator("#qcBusinessReview").innerText();
 assert.match(m20Init,/AC-21/);
 assert.match(m20Init,/AC-20/);
 assert.match(m20Init,/Initial threshold 100/);
 // Ask supported question
 await m20Page.locator("#qcExplainInput").fill("What does AC-20 require?");
 await m20Page.locator("#qcExplainBtn").click();
 await m20Page.waitForFunction(()=>document.getElementById("qcExplainResult")?.innerText.includes("doc_a"));
 assert.match(await m20Page.locator("#qcExplainResult").innerText(),/finance sign-off/);
 // Ask missing question -> abstains with zero invented sources
 await m20Page.locator("#qcExplainInput").fill("What does AC-999 require?");
 await m20Page.locator("#qcExplainBtn").click();
 await m20Page.waitForFunction(()=>document.getElementById("qcExplainResult")?.innerText.includes("Insufficient evidence"));
 assert.doesNotMatch(await m20Page.locator("#qcExplainResult").innerText(),/doc_a/);
 // Resolve conflict -> preserves prior decision in #qcDecisionHistory
 await m20Page.locator("#qcResolveReqInput").fill("AC-20");
 await m20Page.locator("#qcResolveDecisionInput").fill("Escalate above 100 USD");
 await m20Page.locator("#qcResolveBtn").click();
 await m20Page.waitForFunction(()=>document.getElementById("qcDecisionHistory")?.innerText.includes("Escalate above 100 USD"));
 const histText=await m20Page.locator("#qcDecisionHistory").innerText();
 assert.match(histText,/Initial threshold 100/);
 assert.match(histText,/Escalate above 100 USD/);
 // Verify translated system messages without rewriting project evidence.
 await m20Page.locator("#vi").click();
 await m20Page.waitForFunction(()=>document.documentElement.lang==="vi"&&document.getElementById("qcBusinessGaps")?.textContent.includes("AC-21"));
 await openGovernance(m20Page,"qcBusinessReview");
 assert.equal(await m20Page.locator("#qcExplainBtn").innerText(),await m20Page.evaluate(()=>VI.lookupRequirement));
 const gapsVi=await m20Page.locator("#qcBusinessGaps").innerText();
 assert.ok(gapsVi.includes(await m20Page.evaluate(()=>VI.gapMissingCase)));
 assert.doesNotMatch(gapsVi,/No linked case|missing_case/);
 assert.match(await m20Page.locator("#qcDecisionHistory").innerText(),/Escalate above 100 USD/);
 assert.doesNotMatch(await m20Page.locator("#qcDecisionHistory").innerText(),/local-reviewer/);
 await m20Page.locator("#qcExplainInput").fill("AC-999");
 await m20Page.locator("#qcExplainBtn").click();
 await m20Page.waitForFunction(()=>document.getElementById("qcExplainResult")?.innerText.includes(VI.lookupMissingHint));
 assert.doesNotMatch(await m20Page.locator("#qcExplainResult").innerText(),/insufficient_evidence|Insufficient evidence|doc_a/);
 // Clear selection wipes all prior project data
 await m20Page.evaluate(()=>window.qcClearBusinessReview?.());
 assert.equal(await m20Page.locator("#qcExplainInput").inputValue(),"");
 assert.equal(await m20Page.locator("#qcExplainResult").innerText(),"");
 assert.doesNotMatch(await m20Page.locator("#qcDecisionHistory").innerText(),/Initial threshold 100/);
 // Reload on project B shows zero project A bleed
 await m20Page.evaluate(()=>window.qcRefreshBusinessReview?.("p_m20_b","B1"));
 await m20Page.waitForFunction(()=>document.getElementById("qcBusinessReview")?.innerText.includes("p_m20_b")||document.getElementById("qcBusinessReview")?.innerText.includes("m20_b"));
 const m20BText=await m20Page.locator("#qcBusinessReview").innerText();
 assert.doesNotMatch(m20BText,/AC-21/);
 assert.doesNotMatch(m20BText,/Initial threshold 100/);
 await m20Page.close();
 // Hub v9.5.0 M25: Regression scope choices, keyboard restore to Full, unknown-diff guard, pagination, and project-switch wipe.
 const m25Page=await browser.newPage({viewport:{width:1150,height:776}});
 m25Page.setDefaultTimeout(3000);
 await m25Page.addInitScript(()=>{
   window.m25PlanMode="scoped";
   window.__TAURI__={core:{invoke:async(action,{input}={})=>{
     if(action==="studio")return {skills:[],sources:[]};
     if(action==="pick_project_root")return "D:/mock-proj";
     if(action==="project_run"){
       if(input.op==="project-plan"){
         if(window.m25PlanMode==="zero"){
           return {project_root:"D:/mock-proj",paths:[],selection_digest:"0".repeat(64),runtime_ready:true,file_reasons:{},excluded_inventory:[],runtime_estimate_ms:0,risk_floor:{required:0,reduction_blocked:false,block_reasons:[]},source_revisions:{base_rev:"b0",candidate_sha:"c0"},shadow_result:{mode:"deterministic_fallback",shadow_order:[],merged_into_approved:false},policy_digest:"p0",selection_mode:input.selection_mode||"full"};
         }
         if(window.m25PlanMode==="unknown"){
           return {project_root:"D:/mock-proj",paths:["tests/test_a.py"],selection_digest:"u".repeat(64),runtime_ready:true,file_reasons:{"tests/test_a.py":["full_suite_default"]},excluded_inventory:[],runtime_estimate_ms:100,risk_floor:{required:1,reduction_blocked:true,full_suite_enforced:true,block_reasons:["impact_fallback:missing_graph"]},source_revisions:{base_rev:"b0",candidate_sha:"c-unk"},shadow_result:{mode:"deterministic_fallback",shadow_order:["tests/test_a.py"],merged_into_approved:false},policy_digest:"pu",selection_mode:input.selection_mode||"full"};
         }
         const files=Array.from({length:12},(_,i)=>`tests/test_${String(i+1).padStart(2,"0")}.py`);
         const reasons=Object.fromEntries(files.map((f,i)=>[f,i===0?["smoke","impacted"]:["selected"]]));
         return {project_root:"D:/mock-proj",paths:files,selection_digest:"a".repeat(64),runtime_ready:true,file_reasons:reasons,excluded_inventory:["tests/test_skip.py"],runtime_estimate_ms:1200,risk_floor:{required:2,reduction_blocked:false,full_suite_enforced:input.selection_mode!=="mandatory",block_reasons:[]},source_revisions:{base_rev:"b1",candidate_sha:"c-build-2"},shadow_result:{mode:"shadow",shadow_order:["tests/test_02.py","tests/test_01.py"],fallback_to_deterministic:false,merged_into_approved:false},policy_digest:"p1",selection_mode:input.selection_mode||"full"};
       }
       return {ok:true,exit_code:0};
     }
     const op=input?.op;
     if(op==="view")return {enabled:false,level:"ok",used:0,limit:268435456,observations:0,archives:0,projects:{},queue:{rows:[],sources:[],total:0,page_size:100,page:0,classified:0,pending:0,matches:0,used:0},recent:[],reports:[],entries:[]};
     if(op==="qc_capabilities")return {offline_only:true,schema_version:1,enabled_ops:["qc_capabilities","qc_project_list","qc_case_list","qc_case_save","qc_run_start","qc_run_list","qc_suite_list"]};
     if(op==="qc_project_list")return {projects:[{project_id:"p_m25_a",name:"Alpha",revision:1},{project_id:"p_m25_b",name:"Beta",revision:1}]};
     if(op==="qc_case_list")return {cases:[]};
     if(op==="qc_run_list")return {runs:[]};
     if(op==="qc_suite_list")return {suites:[]};
     throw Error("Unexpected M25 op "+op);
   }}};
 });
 await m25Page.goto(pathToFileURL(path.join(stageDir,"index.html")).href);
 await m25Page.locator("#tab-runs").waitFor({state:"visible"});
 await m25Page.locator("#tab-runs").click();
 await m25Page.locator("#qcSubRegression").click();
 await m25Page.locator("#qcRegScopeChoices").waitFor({state:"visible"});
 // Default choice is strictly Full
 assert.equal(await m25Page.locator("#qcRegChoiceFull").getAttribute("aria-checked"),"true");
 // Keyboard navigation switches to Mandatory then restores Full
 await m25Page.locator("#qcRegChoiceFull").focus();
 await m25Page.keyboard.press("ArrowRight");
 assert.equal(await m25Page.locator("#qcRegChoiceMandatory").getAttribute("aria-checked"),"true");
 await m25Page.keyboard.press("ArrowLeft");
 assert.equal(await m25Page.locator("#qcRegChoiceFull").getAttribute("aria-checked"),"true");
 // Bind project and preview 12 files (>1 page at pageSize=10)
 await m25Page.locator("#qcBindProjectBtn").click();
 await m25Page.locator("#qcRegressionPaths").fill("tests/test_01.py");
 await m25Page.locator("#qcPreviewRegBtn").click();
 await m25Page.locator("#qcRegPageInfo").waitFor({state:"visible"});
 assert.equal(await m25Page.locator("#qcRegPageInfo").innerText(),"1 / 2");
 assert.match(await m25Page.locator("#qcRegressionPreview").innerText(),/Smoke, Impacted/);
 assert.match(await m25Page.locator("#qcRegressionPreview").innerText(),/c-build-2/);
 assert.match(await m25Page.locator("#qcRegShadowPreview").innerText(),/tests\/test_02\.py/);
 await m25Page.locator("#qcRegPageNext").click();
 assert.equal(await m25Page.locator("#qcRegPageInfo").innerText(),"2 / 2");
 // Zero-file preview shows 0 / 0
 await m25Page.evaluate(()=>{window.m25PlanMode="zero";});
 await m25Page.locator("#qcPreviewRegBtn").click();
 await m25Page.waitForFunction(()=>document.getElementById("qcRegPageInfo")?.innerText==="0 / 0");
 // Unknown-diff preview forces Full and disables unsafe reduction buttons
 await m25Page.evaluate(()=>{window.m25PlanMode="unknown";});
 await m25Page.locator("#qcPreviewRegBtn").click();
 await m25Page.waitForFunction(()=>document.getElementById("qcRegPageInfo")?.innerText==="1 / 1");
 assert.equal(await m25Page.locator("#qcRegChoiceFull").getAttribute("aria-checked"),"true");
 assert.equal(await m25Page.locator("#qcRegChoiceMandatory").isDisabled(),true);
 assert.equal(await m25Page.locator("#qcRegChoiceShadow").isDisabled(),true);
 assert.match(await m25Page.locator("#qcRegressionPreview").innerText(),/missing_graph/);
 // Project switch clears preview and resets choice to Full
 await m25Page.locator("#qcRunProjectSelect").selectOption("p_m25_b");
 await m25Page.waitForFunction(()=>!document.getElementById("qcRegPageInfo"));
 assert.equal(await m25Page.locator("#qcRegChoiceFull").getAttribute("aria-checked"),"true");
 await m25Page.close();
 // Hub v9.6.0 M33: Studio guided cycle card, offline manual journey, reload recovery, decline, escalation, project-switch wipe, and Runs cycle bar.
 const m33Page=await browser.newPage({viewport:{width:1150,height:776}});
 m33Page.setDefaultTimeout(3500);
 await m33Page.addInitScript(()=>{
   window.__TAURI__={core:{invoke:async(action,{input}={})=>{
     if(action==="studio")return {skills:[],sources:[]};
     if(action==="project_run"){
       if(localStorage.getItem("m33.mock.offline")==="1")throw Error("offline");
       window.m33Ops=(window.m33Ops||[]).concat([input]);
       if(input.op==="project-cycle-status"){
         const st=localStorage.getItem("m33.mock.status")||"interrupted";
         return {ok:true,cycle_id:"cyc_m33",status:st,stage:st==="completed"?"evaluate_gate":"execute",cursor:st==="completed"?6:1,recoverable:true,error:"",candidate_sha:"c".repeat(40),evidence_digest:"e".repeat(64)};
       }
       if(input.op==="project-cycle-resume"){
         localStorage.setItem("m33.mock.status","running");
         return {ok:true,cycle_id:"cyc_m33",status:"running",stage:"review",cursor:2,recoverable:true,error:"",candidate_sha:"c".repeat(40),evidence_digest:"e".repeat(64)};
       }
       return {ok:true,status:"paused",stage:"execute",cursor:1,recoverable:true,error:""};
     }
     const op=input?.op;
     if(op==="view")return {enabled:false,level:"ok",used:0,limit:268435456,observations:0,archives:0,projects:{},queue:{rows:[],sources:[],total:0,page_size:100,page:0,classified:0,pending:0,matches:0,used:0},recent:[],reports:[],entries:[]};
     if(op==="qc_capabilities")return {offline_only:true,schema_version:1,enabled_ops:["qc_capabilities","qc_project_list","qc_project_save","qc_import_preview","qc_case_list","qc_case_save","qc_run_start","qc_run_list","qc_suite_list"]};
     if(op==="qc_project_list")return {projects:[{project_id:"p_m33_a",name:"Alpha",revision:1},{project_id:"p_m33_b",name:"Beta",revision:1}]};
     if(op==="qc_case_list")return {cases:[]};
     if(op==="qc_suite_list")return {suites:[]};
     if(op==="qc_run_list"){
       if(input.project_id==="p_m33_b")return {runs:[]};
       return {runs:[{run_id:"r_m33",project_id:"p_m33_a",build_id:"B1",environment:"staging",status:"active",attempts:[{attempt_id:"att_1",case_id:"TC-1",case_revision:1,title:"Login check",build_id:"B1",result:"failed",parent_id:null,reason:"mismatch",evidence:[{origin:"manual",digest:"d".repeat(64),access_ref:"ev_1.sealed"}],steps:[{ordinal:1,action:"Sign in",expected:"OK",actual:"500",verdict:"failed"}]}]}]};
     }
     throw Error("Unexpected M33 op "+op);
   }}};
 });
 await m33Page.goto(pathToFileURL(path.join(stageDir,"index.html")).href);
 await m33Page.locator("#qcGuidedCycleCard").waitFor({state:"visible"});
 await openGovernance(m33Page,"qcGuidedCycleCard");
 assert.match(await m33Page.locator("#qcCycleEvidenceCount").innerText(),/1/);
 await m33Page.locator("#qcCycleRecoveryBanner").waitFor({state:"visible"});
 // Edit preview and force page reload to verify recovery
 await m33Page.locator("#qcCyclePreviewInput").fill("Review B1 login regression before B2");
 await m33Page.reload();
 await m33Page.locator("#qcGuidedCycleCard").waitFor({state:"visible"});
 await openGovernance(m33Page,"qcGuidedCycleCard");
 assert.equal(await m33Page.locator("#qcCyclePreviewInput").inputValue(),"Review B1 login regression before B2");
 await m33Page.locator("#qcCycleRecoveryBanner").waitFor({state:"visible"});
 // A failed write must leave a visible warning and the edited text in place.
 await m33Page.evaluate(()=>{
   window.saveItem=Storage.prototype.setItem;
   Storage.prototype.setItem=()=>{throw new DOMException("full","QuotaExceededError")};
 });
 await m33Page.locator("#qcCyclePreviewInput").fill("Local changes");
 assert.match(await m33Page.locator("#qcCycleSaveError").innerText(),/not saved/i);
 assert.equal(await m33Page.locator("#qcCyclePreviewInput").inputValue(),"Local changes");
 await m33Page.evaluate(()=>{Storage.prototype.setItem=window.saveItem});
 await m33Page.locator("#qcCyclePreviewInput").fill("Review B1 login regression before B2");
 assert.equal(await m33Page.locator("#qcCycleSaveError").isVisible(),false);
 // Decline next step keeps preview AND retained evidence intact
 await m33Page.locator("#qcCycleDeclineBtn").click();
 assert.equal(await m33Page.locator("#qcCyclePreviewInput").inputValue(),"Review B1 login regression before B2");
 assert.match(await m33Page.locator("#qcCycleEvidenceCount").innerText(),/1/);
 // Approve next step advances cycle cleanly
 await m33Page.locator("#qcCycleApproveBtn").click();
 await m33Page.waitForFunction(()=>/review/i.test(document.getElementById("qcCycleNextStep")?.innerText||""));
 assert.match(await m33Page.locator("#qcCycleEvidenceCount").innerText(),/1/);
 // Uncertain result offers human escalation
 await m33Page.evaluate(()=>{localStorage.setItem("m33.mock.status","uncertain_effect");});
 await m33Page.reload();
 await m33Page.locator("#qcCycleEscalateBtn").waitFor({state:"visible"});
 await m33Page.locator("#qcCycleEscalateBtn").click();
 await m33Page.waitForFunction(()=>/escalat|chuy\u1ec3n ng\u01b0\u1eddi/i.test(document.getElementById("qcCycleStatusChip")?.innerText||""));
 // Switch to Runs tab and verify compact #qcCycleBar + project switch wipes Alpha's preview
 await m33Page.locator("#tab-runs").click();
 await m33Page.locator("#qcCycleBar").waitFor({state:"visible"});
 await m33Page.locator("#qcRunProjectSelect").selectOption("p_m33_b");
 await m33Page.locator("#tab-dashboard").click();
 await m33Page.locator("#qcGuidedCycleCard").waitFor({state:"visible"});
 await m33Page.locator("#qcCycleEscalateBtn").waitFor({state:"visible"});
 assert.equal(await m33Page.locator("#qcGuidedCycleCard").evaluate(row=>row.open),true);
 assert.doesNotMatch(await m33Page.locator("#qcCyclePreviewInput").inputValue(),/Review B1 login regression/);
 // Offline manual-only journey (project_run throws, zero AI providers) still works cleanly
 await m33Page.evaluate(()=>{localStorage.setItem("m33.mock.offline","1");localStorage.removeItem("m33.mock.status");});
 await m33Page.reload();
 await m33Page.locator("#qcGuidedCycleCard").waitFor({state:"visible"});
 await openGovernance(m33Page,"qcGuidedCycleCard");
 assert.match(await m33Page.locator("#qcCycleEvidenceCount").innerText(),/1/);
 await m33Page.locator("#qcCyclePreviewInput").fill("Offline manual note");
 assert.equal(await m33Page.locator("#qcCyclePreviewInput").inputValue(),"Offline manual note");
 const priorStatus=await m33Page.locator("#qcCycleStatusChip").innerText();
 await m33Page.locator("#qcCycleApproveBtn").click();
 await m33Page.waitForFunction(()=>document.body.innerText.includes(EN.cycleUnavailable));
 assert.equal(await m33Page.locator("#qcCycleStatusChip").innerText(),priorStatus);
 const m33Overflow=await m33Page.evaluate(()=>document.documentElement.scrollWidth>document.documentElement.clientWidth+1);
 assert.equal(m33Overflow,false);
 await m33Page.close();
 // Hub v9.7.0 M42: Human-controlled sync card across Jira, GitHub, and GitLab with zero silent repost and project-switch wipe.
 const m42Page=await browser.newPage({viewport:{width:1150,height:776}});
 m42Page.setDefaultTimeout(3500);
 await m42Page.addInitScript(()=>{
   window.m42Dispatched=[];
   window.m42Lookups=[];
   window.m42Withdrawn=[];
   window.m42Mode="ready";
   window.__TAURI__={core:{invoke:async(action,{input}={})=>{
     if(action==="studio")return {skills:[],sources:[]};
     if(action==="project_run"){
       if(input.op==="project-connector-preview"){
         return {candidate_sha:"c42".padEnd(40,"0"),evidence_digest:"e".repeat(64),status:"preview_only",pending:false,adapter:input.adapter,operation:input.operation,destination:input.destination,payload_digest:"d".repeat(64),remote_id:"",reconcile_required:false,reason:"offline_preview"};
       }
       if(input.op==="project-connector-dispatch"){
         window.m42Dispatched.push(input);
         if(window.m42Mode==="blocked")return {candidate_sha:"c42".padEnd(40,"0"),evidence_digest:"e".repeat(64),status:"blocked_sandbox",pending:true,adapter:input.adapter,destination:input.destination,payload_digest:input.payload_digest,remote_id:"",reconcile_required:false,reason:"unprovisioned_adapter"};
         if(window.m42Mode==="conflict")return {candidate_sha:"c42".padEnd(40,"0"),evidence_digest:"e".repeat(64),status:"conflict",pending:true,adapter:input.adapter,destination:input.destination,payload_digest:input.payload_digest,remote_id:"",reconcile_required:true,reason:"remote_reopen_wins"};
         if(window.m42Mode==="pending")return {candidate_sha:"c42".padEnd(40,"0"),evidence_digest:"e".repeat(64),status:"pending_lookup",pending:true,adapter:input.adapter,destination:input.destination,payload_digest:input.payload_digest,remote_id:"",reconcile_required:true,reason:"timeout_after_send"};
         return {candidate_sha:"c42".padEnd(40,"0"),evidence_digest:"e".repeat(64),status:"confirmed_remote",pending:false,adapter:input.adapter,destination:input.destination,payload_digest:input.payload_digest,remote_id:input.destination+"#42",reconcile_required:false,reason:"dispatched"};
       }
       if(input.op==="project-connector-status"){
         window.m42Lookups.push(input);
         return {candidate_sha:"c42".padEnd(40,"0"),evidence_digest:"e".repeat(64),status:"confirmed_remote",pending:false,payload_digest:input.payload_digest,remote_id:"lookup#42",reconcile_required:false,reason:"found"};
       }
       if(input.op==="project-connector-withdraw"){
         window.m42Withdrawn.push(input);
         return {candidate_sha:"c42".padEnd(40,"0"),evidence_digest:"e".repeat(64),status:"withdrawn",pending:false,payload_digest:input.payload_digest,remote_id:"",reconcile_required:false,reason:"user_withdrawn"};
       }
       return {ok:true,status:"paused",stage:"execute",cursor:1,recoverable:true,error:""};
     }
     const op=input?.op;
     if(op==="view")return {enabled:false,level:"ok",used:0,limit:268435456,observations:0,archives:0,projects:{},queue:{rows:[],sources:[],total:0,page_size:100,page:0,classified:0,pending:0,matches:0,used:0},recent:[],reports:[],entries:[]};
     if(op==="qc_capabilities")return {offline_only:true,schema_version:1,enabled_ops:["qc_capabilities","qc_project_list","qc_project_save","qc_import_preview","qc_case_list","qc_case_save","qc_run_start","qc_run_list","qc_suite_list"]};
     if(op==="qc_project_list")return {projects:[{project_id:"p_m42_a",name:"Alpha",revision:1},{project_id:"p_m42_b",name:"Beta",revision:1}]};
     if(op==="qc_case_list")return {cases:[]};
     if(op==="qc_suite_list")return {suites:[]};
     if(op==="qc_run_list")return {runs:[]};
     throw Error("Unexpected M42 op "+op);
   }}};
 });
 await m42Page.goto(pathToFileURL(path.join(stageDir,"index.html")).href);
 await m42Page.locator("#qcSyncControlCard").waitFor({state:"visible"});
 await openGovernance(m42Page,"qcSyncControlCard");
 // Starts as offline_draft with zero dispatches
 assert.equal((await m42Page.evaluate(()=>window.qcSyncReceiptView())).status,"offline_draft");
 // Same fixture across Jira, GitHub, GitLab
 for(const dest of ["jira","github","gitlab"]){
   await m42Page.locator("#qcSyncDestSelect").selectOption(dest);
   await m42Page.locator("#qcSyncPreviewBtn").click();
   await m42Page.waitForFunction(()=>document.getElementById("qcSyncStatusChip")?.dataset?.state==="approval_required");
   assert.match(await m42Page.locator("#qcSyncWithheldChip").innerText(),/private_attachments/i);
   const beforeDecline=await m42Page.evaluate(()=>window.m42Dispatched.length);
   await m42Page.locator("#qcSyncDeclineBtn").click();
   assert.equal(await m42Page.evaluate(()=>window.m42Dispatched.length),beforeDecline);
   await m42Page.waitForFunction(()=>document.getElementById("qcSyncStatusChip")?.dataset?.state==="offline_draft");
   await m42Page.locator("#qcSyncPreviewBtn").click();
   await m42Page.waitForFunction(()=>document.getElementById("qcSyncStatusChip")?.dataset?.state==="approval_required");
   await m42Page.locator("#qcSyncApproveBtn").click();
   await m42Page.waitForFunction(()=>document.getElementById("qcSyncStatusChip")?.dataset?.state==="confirmed_remote");
   const last=await m42Page.evaluate(()=>window.m42Dispatched.at(-1));
   assert.equal(last.adapter,dest);
   assert.equal(last.payload_digest,"d".repeat(64));
   assert.equal(last.confirmed,true);
 }
 // Pending timeout -> Resume performs lookup first without reposting
 await m42Page.evaluate(()=>{window.m42Mode="pending";});
 await m42Page.locator("#qcSyncPreviewBtn").click();
 await m42Page.locator("#qcSyncApproveBtn").click();
 await m42Page.waitForFunction(()=>document.getElementById("qcSyncStatusChip")?.dataset?.state==="pending_lookup");
 const dispatchesBeforeResume=await m42Page.evaluate(()=>window.m42Dispatched.length);
 await m42Page.locator("#qcSyncResumeBtn").click();
 await m42Page.waitForFunction(()=>document.getElementById("qcSyncStatusChip")?.dataset?.state==="confirmed_remote");
 assert.equal(await m42Page.evaluate(()=>window.m42Dispatched.length),dispatchesBeforeResume);
 assert.equal(await m42Page.evaluate(()=>window.m42Lookups.length),1);
 // Blocked sandbox retains portable export indicator
 await m42Page.evaluate(()=>{window.m42Mode="blocked";});
 await m42Page.locator("#qcSyncPreviewBtn").click();
 await m42Page.locator("#qcSyncApproveBtn").click();
 await m42Page.waitForFunction(()=>document.getElementById("qcSyncStatusChip")?.dataset?.state==="blocked_sandbox");
 assert.match(await m42Page.locator("#qcSyncCardHint").innerText(),/BLOCKED|portable|xu\u1ea5t t\u1ec7p/i);
 // Withdraw removes queued/blocked request
 await m42Page.locator("#qcSyncWithdrawBtn").click();
 await m42Page.waitForFunction(()=>window.m42Withdrawn.length===1);
 assert.equal((await m42Page.evaluate(()=>window.qcSyncReceiptView())).status,"offline_draft");
 // Conflict surfaces disputed count == 1
 await m42Page.evaluate(()=>{window.m42Mode="conflict";});
 await m42Page.locator("#qcSyncPreviewBtn").click();
 await m42Page.locator("#qcSyncApproveBtn").click();
 await m42Page.waitForFunction(()=>document.getElementById("qcSyncStatusChip")?.dataset?.state==="conflict");
 const cv=await m42Page.evaluate(()=>window.qcSyncReceiptView());
 assert.equal(cv.disputed,1);
 assert.equal(cv.status,"conflict");
 // Project switch wipes transient sync state
 await m42Page.evaluate(()=>{window.qcClearBusinessReview?.();});
 assert.equal(await m42Page.locator("#qcSyncControlCard").count(),0);
 await m42Page.locator("#tab-dashboard").click();
 await m42Page.locator("#qcSyncControlCard").waitFor({state:"visible"});
 await openGovernance(m42Page,"qcSyncControlCard");
 const m42Overflow=await m42Page.evaluate(()=>document.documentElement.scrollWidth>document.documentElement.clientWidth+1);
 assert.equal(m42Overflow,false);
 await m42Page.close();
 // Hub v9.8.0 M49: Network decision card with disabled/pending/approved/revoked states, provenance, HOLD lock, and zero background upload.
 const m49Page=await browser.newPage({viewport:{width:1150,height:776}});
 m49Page.setDefaultTimeout(3500);
 await m49Page.addInitScript(()=>{
   window.m49Ops=[];
   window.m49Uploads=0;
   window.m49Verdict="HOLD";
   window.m49NextStatus="pending";
   window.__TAURI__={core:{invoke:async(action,{input}={})=>{
     if(action==="studio")return {skills:[],sources:[]};
     if(action==="project_run"){
       window.m49Ops.push(input);
       if(input.op==="project-network-review"){
         return {candidate_sha:"c49".padEnd(40,"0"),evidence_digest:"a".repeat(64),status:window.m49NextStatus,opt_in:false,disabled:false,verdict:window.m49Verdict,reason:"offline_review_only",metadata:{provenance:"local_synthetic"}};
       }
       if(input.op==="project-network-contribute"){
         window.m49Uploads++;
         return {candidate_sha:"c49".padEnd(40,"0"),evidence_digest:"a".repeat(64),status:window.m49Verdict==="ALLOW"?"approved":"pending",opt_in:window.m49Verdict==="ALLOW",disabled:false,verdict:window.m49Verdict,reason:"authorized"};
       }
       if(input.op==="project-network-withdraw"){
         return {candidate_sha:"c49".padEnd(40,"0"),evidence_digest:"a".repeat(64),status:"revoked",opt_in:false,disabled:false,verdict:window.m49Verdict,reason:"user_withdrawn"};
       }
       if(input.op==="project-network-disable"){
         return {candidate_sha:"c49".padEnd(40,"0"),evidence_digest:"a".repeat(64),status:"disabled",opt_in:false,disabled:true,verdict:"HOLD",reason:"user_disabled"};
       }
       if(input.op==="project-network-status"){
         return {candidate_sha:"c49".padEnd(40,"0"),evidence_digest:"a".repeat(64),status:"disabled",opt_in:false,disabled:true,verdict:"HOLD",reason:"trial_hold_offline_only",metadata:{provenance:"local_synthetic"}};
       }
       return {ok:true,status:"paused",stage:"execute",cursor:1,recoverable:true,error:""};
     }
     const op=input?.op;
     if(op==="view")return {enabled:false,level:"ok",used:0,limit:268435456,observations:0,archives:0,projects:{},queue:{rows:[],sources:[],total:0,page_size:100,page:0,classified:0,pending:0,matches:0,used:0},recent:[],reports:[],entries:[]};
     if(op==="qc_capabilities")return {offline_only:true,schema_version:1,enabled_ops:["qc_capabilities","qc_project_list","qc_project_save","qc_import_preview","qc_case_list","qc_case_save","qc_run_start","qc_run_list","qc_suite_list"]};
     if(op==="qc_project_list")return {projects:[{project_id:"p_m49_a",name:"Alpha",revision:1},{project_id:"p_m49_b",name:"Beta",revision:1}]};
     if(op==="qc_case_list")return {cases:[]};
     if(op==="qc_suite_list")return {suites:[]};
     if(op==="qc_run_list")return {runs:[]};
     throw Error("Unexpected M49 op "+op);
   }}};
 });
 await m49Page.goto(pathToFileURL(path.join(stageDir,"index.html")).href);
 await m49Page.locator("#qcNetworkDecisionCard").waitFor({state:"visible"});
 await openGovernance(m49Page,"qcNetworkDecisionCard");
 // Starts disabled with HOLD verdict and zero hidden background uploads
 const initView=await m49Page.evaluate(()=>window.qcNetworkDecisionView());
 assert.equal(initView.status,"disabled");
 assert.equal(initView.verdict,"HOLD");
 assert.equal(await m49Page.evaluate(()=>window.m49Uploads),0);
 // Preview transitions to pending with provenance visible and live sharing still off under HOLD
 await m49Page.locator("#qcNetworkPreviewBtn").click();
 await m49Page.waitForFunction(()=>document.getElementById("qcNetworkStatusChip")?.dataset?.state==="pending");
 assert.match(await m49Page.locator("#qcNetworkProvenanceChip").innerText(),/local_synthetic|offline|ngo\u1ea1i tuy\u1ebfn/i);
 assert.equal((await m49Page.evaluate(()=>window.qcNetworkDecisionView())).verdict,"HOLD");
 assert.equal(await m49Page.evaluate(()=>window.m49Uploads),0);
 // Approved synthetic lifecycle preview (explicitly authorized via mocked pilot verdict)
 await m49Page.evaluate(()=>{window.m49Verdict="ALLOW";window.m49NextStatus="approved";});
 await m49Page.locator("#qcNetworkPreviewBtn").click();
 await m49Page.waitForFunction(()=>document.getElementById("qcNetworkStatusChip")?.dataset?.state==="approved");
 assert.equal((await m49Page.evaluate(()=>window.qcNetworkDecisionView())).verdict,"ALLOW");
 // Withdraw transitions to revoked
 await m49Page.locator("#qcNetworkWithdrawBtn").click();
 await m49Page.waitForFunction(()=>document.getElementById("qcNetworkStatusChip")?.dataset?.state==="revoked");
 assert.equal((await m49Page.evaluate(()=>window.qcNetworkDecisionView())).status,"revoked");
 // Disable forces disabled + HOLD and persists no hidden upload
 await m49Page.locator("#qcNetworkDisableBtn").click();
 await m49Page.waitForFunction(()=>document.getElementById("qcNetworkStatusChip")?.dataset?.state==="disabled");
 const disView=await m49Page.evaluate(()=>window.qcNetworkDecisionView());
 assert.equal(disView.status,"disabled");
 assert.equal(disView.verdict,"HOLD");
 assert.equal(await m49Page.evaluate(()=>window.m49Uploads),0);
 // Project switch wipes transient network decision state
 await m49Page.evaluate(()=>{window.qcClearBusinessReview?.();});
 assert.equal(await m49Page.locator("#qcNetworkDecisionCard").count(),0);
 await m49Page.locator("#tab-dashboard").click();
 await m49Page.locator("#qcNetworkDecisionCard").waitFor({state:"visible"});
 await openGovernance(m49Page,"qcNetworkDecisionCard");
 const m49Overflow=await m49Page.evaluate(()=>document.documentElement.scrollWidth>document.documentElement.clientWidth+1);
 assert.equal(m49Overflow,false);
 await m49Page.close();
 // Hub v9.9.0 M51: Accessibility, polite status announcer, offline help, Escape modal focus restore, and usability view.
 const m51Page=await browser.newPage({viewport:{width:1150,height:776}});
 m51Page.setDefaultTimeout(3500);
 await m51Page.addInitScript(()=>{
   window.__TAURI__={core:{invoke:async(action,{input}={})=>{
     if(action==="studio")return {skills:[],sources:[]};
     if(action==="project_run")return {ok:true,status:"disabled",opt_in:false,disabled:true,verdict:"HOLD",reason:"trial_hold_offline_only"};
     const op=input?.op;
     if(op==="view")return {enabled:false,level:"ok",used:0,limit:268435456,observations:0,archives:0,projects:{},queue:{rows:[],sources:[],total:0,page_size:100,page:0,classified:0,pending:0,matches:0,used:0},recent:[],reports:[],entries:[]};
     if(op==="qc_capabilities")return {offline_only:true,schema_version:1,enabled_ops:["qc_capabilities","qc_project_list","qc_project_save","qc_import_preview","qc_case_list","qc_case_save","qc_run_start","qc_run_list","qc_suite_list"]};
     if(op==="qc_project_list")return {projects:[{project_id:"p_m51_a",name:"Alpha",revision:1}]};
     if(op==="qc_case_list")return {cases:[]};
     if(op==="qc_suite_list")return {suites:[]};
     if(op==="qc_run_list")return {runs:[]};
     throw Error("Unexpected M51 op "+op);
   }}};
 });
 await m51Page.goto(pathToFileURL(path.join(stageDir,"index.html")).href);
 await m51Page.locator("#qcOfflineHelpBtn").waitFor({state:"visible"});
 // Polite live status announcer exists and updates cleanly
 const announcerAttrs=await m51Page.evaluate(()=>{
   const n=document.getElementById("qcStatusAnnouncer");
   return n?{role:n.getAttribute("role"),live:n.getAttribute("aria-live")}:null;
 });
 assert.deepEqual(announcerAttrs,{role:"status",live:"polite"});
 await m51Page.evaluate(()=>{window.qcAnnounceStatus("Draft saved");});
 assert.match(await m51Page.locator("#qcStatusAnnouncer").textContent(),/Draft saved/);
 // Bilingual offline help toggles with keyboard and exposes restore-to-retest short path
 await m51Page.locator("#qcOfflineHelpBtn").focus();
 await m51Page.keyboard.press("Enter");
 await m51Page.locator("#qcOfflineHelpPanel").waitFor({state:"visible"});
 assert.match(await m51Page.locator("#qcOfflineHelpPanel").innerText(),/retest|kh\u00f4i ph\u1ee5c|restore/i);
 await m51Page.keyboard.press("Escape");
 await m51Page.waitForFunction(()=>document.getElementById("qcOfflineHelpPanel")?.hidden===true);
 // Usability view contract stays pending without real field observation
 const uView=await m51Page.evaluate(()=>window.qcUsabilityTrialView());
 assert.equal(uView.status,"pending_field_observation");
 assert.equal(uView.independent,0);
 assert.equal(typeof uView.candidate_sha,"string");
 assert.equal(typeof uView.evidence_digest,"string");
 // Modal focus restoration via Escape
 await m51Page.evaluate(()=>{
   const trigger=document.getElementById("qcOfflineHelpBtn");
   trigger.focus();
   window.__qcLastModalTrigger=trigger;
   const modal=document.getElementById("modal");
   modal.replaceChildren(document.createTextNode("Focus trap check"));
   modal.showModal();
 });
 await m51Page.keyboard.press("Escape");
 await m51Page.waitForFunction(()=>!document.getElementById("modal")?.open);
 const activeId=await m51Page.evaluate(()=>document.activeElement?.id||"");
 assert.equal(activeId,"qcOfflineHelpBtn");
 const m51Overflow=await m51Page.evaluate(()=>document.documentElement.scrollWidth>document.documentElement.clientWidth+1);
 assert.equal(m51Overflow,false);
 await m51Page.close();
 // Studio UX Overhaul v2.0 Phase B (M13-M32) contract verification.
 const pbPage=await browser.newPage({viewport:{width:1150,height:776}});
 pbPage.setDefaultTimeout(4000);
 const pbErrors=[];
 pbPage.on("pageerror",e=>pbErrors.push(e.message));
 await pbPage.addInitScript(()=>{
   window.pbConfirmCalls=0;
   window.confirm=()=>{window.pbConfirmCalls++;return true;};
   const projects=[{project_id:"p_pb",name:"Portal",revision:1}];
   const cases=[
     {project_id:"p_pb",case_id:"TC-1",revision:1,row_version:1,status:"approved",title:"Login check",priority:"P0",preconditions:"",test_data:"",requirement_refs:["AC-1"],steps:[{ordinal:1,action:"Open login",expected:"Form shown"},{ordinal:2,action:"Submit form",expected:"Home shown"}]},
     {project_id:"p_pb",case_id:"TC-2",revision:1,row_version:1,status:"draft",title:"Logout check",priority:"P1",preconditions:"",test_data:"",requirement_refs:[],steps:[{ordinal:1,action:"Click logout",expected:"Signed out"}]}
   ];
   const suites=[{project_id:"p_pb",suite_id:"s_smoke",name:"Smoke",revision:1,cases:[{case_id:"TC-1",case_revision:1,position:0}]}];
   const runs=[{run_id:"r_pb",project_id:"p_pb",suite_id:null,build_id:"B1",environment:"staging",status:"active",attempts:[
     {attempt_id:"a_pb1",case_id:"TC-1",case_revision:1,title:"Login check",parent_id:null,build_id:"B1",result:"failed",reason:"500",row_version:1,evidence:[{origin:"manual",digest:"d".repeat(64),access_ref:"ev1.png"}],steps:[{ordinal:1,action:"Open login",expected:"Form shown",actual:"500",verdict:"failed",reason:"err"}]},
     {attempt_id:"a_pb2",case_id:"TC-1",case_revision:1,title:"Login check",parent_id:"a_pb1",build_id:"B2",result:"passed",reason:"",row_version:1,evidence:[],steps:[{ordinal:1,action:"Open login",expected:"Form shown",actual:"200",verdict:"passed",reason:""}]}
   ]}];
   window.pbRunsEnabled=true;
   window.__TAURI__={core:{invoke:async(action,{input}={})=>{
     if(action==="studio"){
       if(input.op==="catalog")return {
         skills:[{id:"manual",domain:"workflow",summary:"/manual"},{id:"e2e-testing-patterns",domain:"testing",summary:"E2E"}],
         sources:[
           {id:"codex_cli",installed:true,authenticated:"login_required",quota_status:"ok"},
           {id:"claude_cli",installed:true,authenticated:"signed_in",quota_status:"ok"},
           {id:"gemini_cli",installed:false,authenticated:"unknown",quota_status:"ok"},
           {id:"deterministic_only",installed:true}
         ]
       };
       if(input.op==="models")return {resolved:input.backend,models:[{id:"m1",label:"Model 1",fast:false,efforts:[]}]};
       return {ok:true};
     }
     if(action==="pick_project_root")return "/sample/pb-proj";
     if(action==="pick_qc_file")return {source_handle:"pb.xlsx",size:64,grant:{purpose:"import",project_id:"p_pb",digest:"abc",expires_at_ms:Date.now()+60000,nonce:"n1"}};
     if(action==="project_run"){
       if(input.op==="project-plan")return {project_root:"/sample/pb-proj",paths:["tests/test_a.py"],selection_digest:"a".repeat(64),runtime_ready:true,file_reasons:{"tests/test_a.py":["smoke"]},excluded_inventory:[],runtime_estimate_ms:450,risk_floor:{required:1,reduction_blocked:false,full_suite_enforced:false,block_reasons:[]},source_revisions:{base_rev:"b1",candidate_sha:"c1"},shadow_result:{mode:"deterministic_fallback",shadow_order:[],merged_into_approved:false},policy_digest:"p1",selection_mode:input.selection_mode||"full"};
       return {ok:true,exit_code:0};
     }
     const op=input?.op;
     const pbQueue={rows:[{id:"q1",day:20800,source:1,origin:"local",token:"T1",attempt:1,duration:100,position:0,outcome:"fail",occurrences:1,retry:null,version:0,label:"reviewed",detail:{title:"Item 1",message:"Err 1"}},{id:"q2",day:20800,source:1,origin:"local",token:"T2",attempt:1,duration:120,position:1,outcome:"fail",occurrences:1,retry:null,version:0,label:"reviewed",detail:{title:"Item 2",message:"Err 2"}}],sources:[1],total:2,page_size:100,page:0,classified:2,pending:0,matches:2,used:2048};
     if(op==="list")return structuredClone(pbQueue);
     if(op==="view")return {enabled:true,level:"ok",used:2048,limit:268435456,observations:2,archives:1,projects:{"1":"Shop Demo"},
       queue:structuredClone(pbQueue),
       recent:[],reports:[],entries:[{id:"e1",scope:1,name:"/missing/path",kind:"junit",at:0,issue:true}]};
     if(op==="qc_capabilities")return {offline_only:true,schema_version:1,enabled_ops:["qc_capabilities","qc_project_list","qc_project_save","qc_requirement_list","qc_requirement_save","qc_case_list","qc_case_save","qc_case_approve","qc_suite_list","qc_suite_save","qc_coverage_view","qc_run_list","qc_run_start","qc_run_step","qc_run_finish","qc_run_retest","qc_run_summary","qc_finding_list","qc_finding_save","qc_import_preview","qc_import_commit","qc_business_review","qc_business_explain","qc_report_summary","qc_report_export","qc_case_lint","qc_checklist_query"]};
     if(op==="qc_project_list")return {projects};
     if(op==="qc_requirement_list")return {requirements:[]};
     if(op==="qc_case_list")return {cases};
     if(op==="qc_suite_list")return {suites};
     if(op==="qc_coverage_view")return {designed:1,total:1,verified_passed:1,design_ratio:"1/1",verified_ratio:"1/1",candidate_build:"B2",rows:[]};
     if(op==="qc_run_list")return {runs:window.pbRunsEnabled?runs:[]};
     if(op==="qc_finding_list")return {findings:[]};
     if(op==="qc_finding_save")return {draft_id:"d1",project_id:"p_pb",case_id:"TC-1",case_revision:1,attempt_id:"a_pb1",origin:"manual",status:"draft",title:"Defect TC-1",preview_markdown:"# Defect"};
     if(op==="qc_import_preview")return {source_handle:"pb.xlsx",filename:"pb.xlsx",sheet:"Sheet1",kind:"cases",row_count:2,column_mapping:{case_id:"ID",action:"Action",expected:"Expected"},cases:[],requirements:[],conflicts:["AC-X conflict"],errors:["Row 2 invalid"],digest:"abc",truncated:false};
     if(op==="qc_business_review")return {project_id:"p_pb",build_id:"B1",gaps:[],contradictions:[],unresolved_count:0,decisions:[]};
     if(op==="qc_business_explain")return {project:"p_pb",status:"supported",answer:"OK",citations:[],abstained:false,uncertainty:"low",build_id:"B1",refused_instructions:["ignore rules"],ai_used:false};
     if(op==="qc_report_summary")return {project_id:"p_pb",build_id:input.build_id,snapshot_id:"snap_pb",manual:{pass_ratio:"1/2",denominator:2,blocked:0,skipped:0,failed:1,passed:1},vault:{attached:false,observations:0,sample_limit:100},performance:{attached:false,samples:0},stale_gaps:[]};
     if(op==="qc_report_export")return {snapshot_id:"snap_pb",markdown:"# Report",excel_capability:{supported:false,reason:"none"}};
     if(op==="qc_suite_save")return {project_id:"p_pb",suite_id:input.suite_id,name:input.name,count:input.cases.length};
     return {ok:true};
   }}};
 });
 await pbPage.goto(pathToFileURL(path.join(stageDir,"index.html")).href);
 await pbPage.addScriptTag({content:LAYOUT_SENSOR_JS});
 await pbPage.locator("#tab-runs").waitFor({state:"visible"});
 // M13: User-goal 9-tab navigation order + Home/End + collapsed rail indicator + zero clipping at 1280x800
 const pbTabOrder=await pbPage.locator("nav [role=tab]").evaluateAll(ns=>ns.map(n=>n.id.replace("tab-","")));
 assert.deepEqual(pbTabOrder,["dashboard","cases","runs","results","review","reports","projects","chat","skills"],"M13 tab order mismatch");
 await pbPage.setViewportSize({width:1280,height:800});
 const navClipped=await pbPage.evaluate(()=>{const n=document.querySelector("nav");return n?n.scrollHeight>n.clientHeight+2:true;});
 assert.equal(navClipped,false,"Phase C sidebar nav must not clip at 1280x800");
 await pbPage.setViewportSize({width:1150,height:776});
 await pbPage.locator("#tab-review").focus();
 await pbPage.keyboard.press("Home");
 assert.equal(await pbPage.locator("#tab-dashboard").getAttribute("aria-selected"),"true","M13 Home key must jump to first tab");
 await pbPage.keyboard.press("End");
 assert.equal(await pbPage.locator("#tab-skills").getAttribute("aria-selected"),"true","M13 End key must jump to last tab");
 await pbPage.locator("#tab-dashboard").click();
 await pbPage.locator("#toggleRail").click();
 const railShadow=await pbPage.locator("nav button[aria-selected=true]").evaluate(el=>getComputedStyle(el).boxShadow);
 assert.notEqual(railShadow,"none","M13 collapsed rail active indicator box-shadow missing");
 await pbPage.locator("#toggleRail").click();
 // M14: pending=0 demotes startReview CTA, no duplicate primary startReview in sidecards, compact empty feed
 const dashText=await pbPage.locator("#dashboard").innerText();
 assert.match(dashText,/Nothing left to review/i,"M14 pending=0 copy missing");
 assert.equal(await pbPage.locator("#dashboard .sidecards button.primary").count(),0,"M14 duplicate primary button in sidecards");
 assert.equal(await pbPage.locator("#dashboard .compactOverview").count(),1,"M14 compactOverview missing when recent empty");
 assert.equal(await pbPage.locator("#dashboard .compactFeed").count(),1,"M14 compactFeed missing when recent empty");
 // M15: Context strip + split projects tab
 await pbPage.locator("#tab-runs").click();
 await pbPage.locator("#qcContextStrip").waitFor({state:"visible"});
 const ctxText=await pbPage.locator("#qcContextStrip").innerText();
 assert.match(ctxText,/Portal/,"M15 context strip missing project name");
 assert.match(ctxText,/Env:\s*staging/i,"M15 context strip missing env");
 await pbPage.locator("#tab-projects").click();
 assert.equal(await pbPage.locator("#localProjectsSection").count(),1,"M15 missing #localProjectsSection");
 assert.equal(await pbPage.locator("#collectorProjectsSection").count(),1,"M15 missing #collectorProjectsSection");
 // M16: Add source intake choice cards + source issue recheck (inside Projects > Sources sub-tab)
 await pbPage.locator("#tab-projects").click();
 await pbPage.locator("#qcProjectsSubSources").click();
 assert.match(await pbPage.locator("#projects").innerText(),/Check again/i,"M16 missing recheck action on issue source");
 await pbPage.locator("#add").click();
 assert.equal(await pbPage.locator("dialog[open] .intakeChoice").count(),3,"M16 expected 3 .intakeChoice cards");
 await pbPage.keyboard.press("Escape");
 await pbPage.locator("#qcProjectsSubLocal").click();
 // M17: Two-row #cases toolbar zero overlap at 840x610
 await pbPage.setViewportSize({width:840,height:610});
 await pbPage.locator("#tab-cases").click();
 await pbPage.locator("#cases .designSubbar").waitFor({state:"visible"});
 const m17Geom=await pbPage.evaluate(()=>({
   overlaps:window.probeRectOverlap(document.querySelectorAll("#cases .designSubbar button, #cases .designUtilities button")),
   overflow:document.body.scrollWidth>document.body.clientWidth+1,
 }));
 assert.equal(m17Geom.overlaps.length,0,"M17 subbar overlap: "+JSON.stringify(m17Geom.overlaps));
 assert.equal(m17Geom.overflow,false,"M17 horizontal overflow at 840x610");
 await pbPage.setViewportSize({width:1150,height:776});
 // M18: Case editor labels, move step up/down, inline validation errors, localized copy suffix
 const caseFormText=await pbPage.locator("#cases article").innerText();
 assert.match(caseFormText,/Case name/i,"M18 Case name label missing");
 assert.match(caseFormText,/Priority/i,"M18 Priority label missing");
 await pbPage.locator("#cases .stepActions button").nth(3).click();
 assert.equal(await pbPage.locator("#qcStepAction0").inputValue(),"Submit form","M18 move step up failed");
 assert.equal(await pbPage.evaluate(()=>document.activeElement?.id),"qcStepAction0","M31 move step up must restore focus");
 await pbPage.locator("#qcCaseTitle").fill("");
 await pbPage.locator("#qcSaveCase").click();
 await pbPage.locator("#qcTitleError").waitFor({state:"visible"});
 assert.equal(await pbPage.locator("#qcCaseTitle").getAttribute("aria-invalid"),"true","M18 aria-invalid missing");
 await pbPage.locator("#qcCaseTitle").fill("Login check");
 await pbPage.locator("#qcStepAction0").fill("");
 await pbPage.locator("#qcStepExpected0").fill("");
 await pbPage.locator("#qcSaveCase").click();
 await pbPage.locator("#qcStepsError").waitFor({state:"visible"});
 await pbPage.locator("#qcStepAction0").fill("Submit form");
 await pbPage.locator("#qcStepExpected0").fill("Home shown");
 await pbPage.getByRole("button",{name:"Duplicate"}).click();
 assert.match(await pbPage.locator("#qcCaseTitle").inputValue(),/\(copy\)$/,"M18 EN copySuffix missing");
 // Discard dirty before suites check
 await pbPage.locator("#qcSubSuites").click();
 assert.match(await pbPage.locator("#cases").innerText(),/1 approved · 0 draft/i,"M19 suite approved/draft count missing");
 assert.match(await pbPage.locator("#cases").innerText(),/\bv1\b/,"M19 suite version badge missing");
 await pbPage.getByRole("button",{name:"Edit members"}).click();
 await pbPage.locator("#qcSuiteSelectedCount").waitFor({state:"visible"});
 assert.match(await pbPage.locator("#qcSuiteSelectedCount").innerText(),/Selected: 1/,"M19 suite selected count mismatch");
 await pbPage.keyboard.press("Escape");
 await pbPage.locator("#qcImportCases").click();
 const impText=await pbPage.locator("dialog[open]").innerText();
 assert.match(impText,/Rows: 2/,"M19 import rows chip missing");
 assert.match(impText,/Conflicts: 1/,"M19 import conflicts chip missing");
 assert.match(impText,/Errors: 1/,"M19 import errors chip missing");
 assert.equal(await pbPage.locator("dialog[open] .mapGrid").count(),1,"Phase C import preview must use 2-col .mapGrid");
 await pbPage.locator("#qcImportCancelBtn").waitFor({state:"visible"});
 await pbPage.locator("#qcImportCancelBtn").click();
 // M20 & M21 & M22: Runs hint, lineage, localDraftOnly, regression VI labels + confirm modal
 await pbPage.locator("#tab-runs").click();
 await pbPage.locator("#qcStepActionHint").waitFor({state:"visible"});
 await pbPage.locator("#qcAttemptLineage").waitFor({state:"visible"});
 const linText=await pbPage.locator("#qcAttemptLineage").innerText();
 assert.match(linText,/B1:/,"M21 build trail missing B1");
 assert.match(linText,/B2:/,"M21 build trail missing B2");
 assert.match(linText,/Evidence files: 1/,"M21 evidence count missing");
 await pbPage.locator("#qcSubRegression").click();
 const regPrimaryCount=await pbPage.locator("#runs button.primary").count();
 assert.ok(regPrimaryCount<=2,"Phase C regression scope radios must not use competing .primary buttons, got "+regPrimaryCount);
 assert.equal(await pbPage.locator("#qcRegChoiceFull.primary").count(),0,"Phase C #qcRegChoiceFull must not have .primary");
 await pbPage.locator("#vi").click();
 assert.match(await pbPage.locator("#qcRegScopeChoices").innerText(),/Toàn bộ|Bắt buộc|bóng/i,"M22 VI regression labels missing");
 await pbPage.locator("#en").click();
 await pbPage.locator("#qcBindProjectBtn").click();
 await pbPage.locator("#qcRegressionPaths").fill("tests/test_a.py");
 await pbPage.locator("#qcPreviewRegBtn").click();
 await pbPage.locator("#qcExecRegBtn").click();
 await pbPage.locator("dialog[open]").waitFor({state:"visible"});
 assert.equal(await pbPage.evaluate(()=>window.pbConfirmCalls),0,"M22 must use modal dialog instead of bare confirm()");
 await pbPage.keyboard.press("Escape");
 // M23: Review clear query, filter summary, ArrowDown/ArrowUp, textarea ignores 1-4 hotkeys
 await pbPage.locator("#tab-review").click();
 await pbPage.locator("#filter").selectOption("reviewed");
 await pbPage.locator("#reviewFilterSummary").waitFor({state:"visible"});
 await pbPage.locator("#query").fill("Item 2");
 await pbPage.locator("#clearReviewQuery").waitFor({state:"visible"});
 await pbPage.locator("#clearReviewQuery").click();
 assert.equal(await pbPage.locator("#query").inputValue(),"","M23 clear query failed");
 await pbPage.locator("#queue button").first().focus();
 await pbPage.keyboard.press("ArrowDown");
 assert.match(await pbPage.locator("#caseTitle").innerText(),/Item 2/,"M23 ArrowDown nav failed");
 await pbPage.keyboard.press("ArrowUp");
 assert.match(await pbPage.locator("#caseTitle").innerText(),/Item 1/,"M23 ArrowUp nav failed");
 // M24: Results & Performance KPIs + scope badges + filters + Phase C #qcContextStrip scoping
 await pbPage.locator("#tab-results").click();
 assert.equal(await pbPage.locator("#qcContextStrip").isVisible(),false,"Phase C #qcContextStrip must stay hidden on #results");
 assert.equal(await pbPage.locator("#resultsSearch").count(),1,"Phase C #resultsSearch missing");
 assert.equal(await pbPage.locator("#resultsFailOnly").count(),1,"Phase C #resultsFailOnly missing");
 assert.match(await pbPage.locator("#results").innerText(),/Functional outcomes/i,"M24 functional scope badge missing");
 assert.match(await pbPage.locator("#results").innerText(),/Shown results/i,"M24 results KPI missing");
 await pbPage.locator("#tab-reports").click();
 await pbPage.locator("#qcReportsSubPerf").click();
 assert.match(await pbPage.locator("#performanceContent").innerText(),/Load & latency metrics/i,"M24 perf scope badge missing");
 await pbPage.locator("#qcReportsSubSummary").click();
 // M25: Reports separated manual vs collector sections + snapshot chip in export dialog
 await pbPage.locator("#tab-reports").click();
 await pbPage.locator("#qcReportsBar").waitFor({state:"visible"});
 assert.equal(await pbPage.locator("#collectorReportsSection").count(),1,"M25 missing #collectorReportsSection");
 await pbPage.locator("#qcReportProject").selectOption("p_pb");
 assert.doesNotMatch(await pbPage.locator("#qcReportProject").innerText(),/p_pb/,"M32 internal project id leaked in report selector");
 await pbPage.locator("#qcReportBuild").waitFor({state:"visible"});
 await pbPage.locator("#qcReportBuild").selectOption("B1");
 await pbPage.locator("#qcExportReportBtn").waitFor({state:"visible"});
 await pbPage.locator("#qcExportReportBtn").click();
 await pbPage.locator("dialog[open]").waitFor({state:"visible"});
 assert.match(await pbPage.locator("dialog[open]").innerText(),/snapshot:\s*snap_pb/,"M25 export dialog missing snapshot chip");
 await pbPage.keyboard.press("Escape");
 // M26 & M27: Provider 5-state badge + recovery hint + draft retention + CU mode guide
 await pbPage.locator("#tab-chat").click();
 await pbPage.locator("#providerStatusBadge").waitFor({state:"visible"});
 assert.match(await pbPage.locator("#providerStatusBadge").innerText(),/Sign-in needed/i,"M26 login_required badge missing");
 await pbPage.locator("#providerRecoverHint").waitFor({state:"visible"});
 await pbPage.locator("#chat textarea").fill("Draft stays across provider and locale switch");
 await pbPage.locator('#chat select[aria-label="Provider"]').selectOption("claude_cli");
 assert.match(await pbPage.locator("#providerStatusBadge").innerText(),/Signed in/i,"M26 signed_in badge missing");
 assert.equal(await pbPage.locator("#chat textarea").inputValue(),"Draft stays across provider and locale switch","M26 draft lost on provider switch");
 await pbPage.locator("#vi").click();
 assert.equal(await pbPage.locator("#chat textarea").inputValue(),"Draft stays across provider and locale switch","M32 draft lost on locale switch");
 await pbPage.locator("#en").click();
 // M27: No control view, consent or recording controls remain.
 assert.equal(await pbPage.locator("#tab-computer,#computer,#cuModeGuide,#cuManagePermBtn,#recordToggleBtn").count(),0);
 assert.equal(await pbPage.evaluate(()=>typeof window.openCaseInStudio),"undefined");
 // M28: Assistant drawer skills + benefit hints on cases and runs tabs
 await pbPage.locator("#tab-cases").click();
 await pbPage.locator("#openAssistant").click();
 await pbPage.locator("#assistantDrawer").waitFor({state:"visible"});
 assert.ok(await pbPage.locator("#assistantDrawer .benefitHint").count()>=1,"M28 benefit hints missing in assistant drawer");
 await pbPage.keyboard.press("Escape");
 // M29: 3 grouped settings sections
 await pbPage.locator("#settings").click();
 assert.equal(await pbPage.locator("dialog[open] .settingsSection").count(),3,"M29 expected 3 settings sections");
 await pbPage.keyboard.press("Escape");
 // M30: toast updates #qcStatusAnnouncer
 await pbPage.evaluate(()=>{toast("Status ping M30");});
 assert.match(await pbPage.locator("#qcStatusAnnouncer").textContent(),/Status ping M30/,"M30 toast did not announce");
 // M31: Modal Escape focus return + IME guard on chat Enter
 await pbPage.locator("#settings").focus();
 await pbPage.locator("#settings").click();
 await pbPage.locator("dialog[open]").waitFor({state:"visible"});
 await pbPage.keyboard.press("Escape");
 await pbPage.waitForFunction(()=>!document.getElementById("modal")?.open);
 assert.equal(await pbPage.evaluate(()=>document.activeElement?.id),"settings","M31 modal Escape did not restore trigger focus");
 await pbPage.locator("#tab-chat").click();
 const imePrevented=await pbPage.evaluate(()=>{
   const ta=document.querySelector("#chat textarea");
   const ev=new KeyboardEvent("keydown",{key:"Enter",bubbles:true,cancelable:true});
   Object.defineProperty(ev,"isComposing",{value:true});
   ta.dispatchEvent(ev);
   return ev.defaultPrevented;
 });
 assert.equal(imePrevented,false,"M31 IME composing Enter must not be intercepted");
 // M32: VI localization in business review panel (zero hardcoded English strings) + zero literal null/undefined nodes
 await pbPage.locator("#tab-dashboard").click();
 await pbPage.locator("#qcBusinessReview").waitFor({state:"visible"});
 await openGovernance(pbPage,"qcBusinessReview");
 await pbPage.locator("#qcExplainInput").fill("AC-1");
 await pbPage.locator("#qcExplainBtn").click();
 await pbPage.locator("#qcExplainResult").waitFor({state:"visible"});
 await pbPage.locator("#vi").click();
 await pbPage.waitForFunction(()=>document.getElementById("qcBusinessReview")?.innerText.includes("Rà soát yêu cầu"));
 await openGovernance(pbPage,"qcBusinessReview");
 await pbPage.locator("#qcExplainInput").fill("AC-1");
 await pbPage.locator("#qcExplainBtn").click();
 await pbPage.waitForFunction(()=>document.getElementById("qcExplainResult")?.innerText.toLowerCase().includes("từ chối"));
 const bizVi=await pbPage.locator("#qcBusinessReview").innerText();
 assert.doesNotMatch(bizVi,/Business review|Requirement review|Refused embedded directive/i,"M32 hardcoded English in VI business review");
 const nullNodes=await pbPage.evaluate(()=>{
   const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
   const hits=[];let n;
   while((n=w.nextNode())){const v=(n.nodeValue||"").trim();if(v==="null"||v==="undefined")hits.push(v);}
   return hits;
 });
 assert.equal(nullNodes.length,0,"M32 literal null/undefined text nodes: "+JSON.stringify(nullNodes));
 // M20: prereqs checklist when no runs exist
 await pbPage.evaluate(async()=>{window.pbRunsEnabled=false;await window.qcRefreshRuns("p_pb");});
 await pbPage.locator("#tab-runs").click();
 await pbPage.locator("#qcSubManual").click();
 await pbPage.locator("#qcManualPrereqs").waitFor({state:"visible"});
 const prereqActions=await pbPage.locator("#qcManualPrereqs button").allInnerTexts();
 assert.equal(new Set(prereqActions).size,prereqActions.length);
 assert.doesNotMatch(await pbPage.locator("#qcCycleBar").innerText(),/offline_ready/,"M32 raw offline_ready leaked in #qcCycleBar");
 assert.deepEqual(pbErrors,[],"Phase B page errors: "+JSON.stringify(pbErrors));
 await pbPage.close();
 // Phase B Section 5 stress battery: empty/long-text/100-row/rapid-switch/invoke-error resilience.
 const pbStressPage=await browser.newPage({viewport:{width:840,height:610}});
 pbStressPage.setDefaultTimeout(4000);
 const stressErrors=[];
 pbStressPage.on("pageerror",e=>stressErrors.push(e.message));
 await pbStressPage.addInitScript(()=>{
   const longVi="Kiểm thử dữ liệu tiếng Việt rất dài có dấu đầy đủ ".repeat(5).trim();
   window.stressMode="large";
   window.__TAURI__={core:{invoke:async(action,{input}={})=>{
     if(window.stressMode==="fail")throw Error("simulated backend failure");
     if(action==="studio"){
       if(input.op==="catalog")return {skills:[],sources:[]};
       return {ok:true};
     }
     const op=input?.op;
     const emptyQ={rows:[],sources:[],total:0,page_size:100,page:0,classified:0,pending:0,matches:0,used:0};
     if(op==="list")return window.stressMode==="empty"?emptyQ:{rows:Array.from({length:100},(_,i)=>({id:"s."+i,day:20800,source:1,origin:"ci",token:"S"+i,attempt:1,duration:100+i,position:i,outcome:i%2?"fail":"pass",occurrences:1,retry:null,version:0,label:"pending",detail:{title:longVi+" #"+i,message:longVi}})),sources:[1],total:100,page_size:100,page:0,classified:0,pending:100,matches:100,used:1024};
     if(op==="view")return {enabled:true,level:"ok",used:1024,limit:268435456,observations:window.stressMode==="empty"?0:100,archives:0,projects:{"1":longVi.slice(0,40)},queue:window.stressMode==="empty"?emptyQ:{rows:[],sources:[],total:0,page_size:100,page:0,classified:0,pending:0,matches:0,used:1024},recent:[],reports:[],entries:window.stressMode==="empty"?[]:[{id:"e1",scope:1,name:longVi.slice(0,60),kind:"junit",at:1780000000}]};
     if(op==="qc_capabilities")return {offline_only:true,schema_version:1,enabled_ops:["qc_capabilities","qc_project_list","qc_requirement_list","qc_case_list","qc_case_save","qc_suite_list","qc_coverage_view","qc_run_list","qc_run_start"]};
     if(op==="qc_project_list")return {projects:window.stressMode==="empty"?[]:[{project_id:"p_st",name:longVi.slice(0,48),revision:1}]};
     if(op==="qc_requirement_list")return {requirements:window.stressMode==="empty"?[]:Array.from({length:100},(_,i)=>({external_id:"AC-"+i,title:longVi+" "+i,body:"B",doc_version:"1.0",source_anchor:"p:"+i,content_digest:"d"+i,conflict_flag:false}))};
     if(op==="qc_case_list")return {cases:window.stressMode==="empty"?[]:Array.from({length:100},(_,i)=>({project_id:"p_st",case_id:"TC-"+i,revision:1,row_version:1,status:"approved",title:longVi+" "+i,priority:"P1",preconditions:"",test_data:"",requirement_refs:[],steps:[{ordinal:1,action:"Act",expected:"Exp"}]}))};
     if(op==="qc_suite_list")return {suites:[]};
     if(op==="qc_coverage_view")return {designed:0,total:window.stressMode==="empty"?0:100,verified_passed:0,design_ratio:"0/100",verified_ratio:"0/100",candidate_build:"B1",rows:[]};
     if(op==="qc_run_list")return {runs:[]};
     return {ok:true};
   }}};
 });
 await pbStressPage.goto(pathToFileURL(path.join(stageDir,"index.html")).href);
 await pbStressPage.locator("#tab-cases").waitFor({state:"visible"});
 for(const tab of ["dashboard","cases","runs","review","reports","skills","cases"]){
   await pbStressPage.locator("#tab-"+tab).click();
 }
 const largeRes=await pbStressPage.evaluate(()=>{
   const overflow=document.documentElement.scrollWidth>document.documentElement.clientWidth+1;
   const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
   let nullHits=0,n;
   while((n=w.nextNode())){const v=(n.nodeValue||"").trim();if(v==="null"||v==="undefined")nullHits++;}
   return {overflow,nullHits,caseItems:document.querySelectorAll("#cases aside button.item").length};
 });
 assert.equal(largeRes.overflow,false,"Stress 100-row long-text overflow at 840x610");
 assert.equal(largeRes.nullHits,0,"Stress literal null/undefined nodes");
 assert.equal(largeRes.caseItems,100,"Stress expected 100 cases rendered");
 await pbStressPage.locator("#qcCaseSearch").fill("TC-99");
 assert.equal(await pbStressPage.locator("#cases aside button.item").count(),1,"Phase C #qcCaseSearch must filter 100 cases down to TC-99");
 await pbStressPage.locator("#qcCaseSearch").fill("");
 await pbStressPage.locator("#tab-skills").click();
 assert.equal(await pbStressPage.locator(".skillFilterRow button[data-scope=core]").count(),1,"Phase C skill Core filter missing");
 assert.equal(await pbStressPage.locator(".skillFilterRow button").filter({hasText:/^All$/}).count(),1,"Phase C skill filter must not duplicate All button");
 await pbStressPage.evaluate(()=>{window.stressMode="empty";window.qcRefreshProjects("");});
 await pbStressPage.locator("#tab-dashboard").click();
 await pbStressPage.evaluate(()=>{window.stressMode="fail";});
 await pbStressPage.locator("#tab-cases").click();
 await pbStressPage.locator("#tab-runs").click();
 await pbStressPage.locator("#tab-review").click();
 assert.deepEqual(stressErrors,[],"Stress page errors: "+JSON.stringify(stressErrors));
 await pbStressPage.close();
 // M8 RunView timing & stale-event contract checks (Positive, Negative, Boundary, Resilience)
 const studioSrc=fs.readFileSync(path.join(here,"ui","studio.js"),"utf8");
 assert.ok(!/if\s*\(\s*e\.plan_ms\s*!=\s*null\s*\)\s*lastRunMetrics\.ttfa_ms\s*=\s*e\.plan_ms/.test(studioSrc),"M8: studio.js must not alias plan_ms as ttfa_ms");
 assert.ok(studioSrc.includes("first_action_ms")&&studioSrc.includes("verify_ms")&&studioSrc.includes("plan_ms"),"M8: studio.js must track separate plan_ms, first_action_ms, and verify_ms");
 assert.ok(studioSrc.includes("lastRunSeq")||studioSrc.includes("terminalRunSeqs"),"M8: studio.js must guard out-of-order terminal events per run_seq");
 assert.ok(studioSrc.includes("ipc_ms"),"M8: studio.js must measure IPC duration");
 const chatUiPy=fs.readFileSync(path.join(here,"..","tools","computer_use","chat_ui.py"),"utf8");
 // Test the actual exported shared models, including when defined outside chat_ui.
 execFileSync(resolvePython(),["-c",[
   "from tools.computer_use import chat_ui as ui, _chat_ui_models as models",
   "assert ui.RunView is models.RunView and ui.PanelRoundTrip is models.PanelRoundTrip",
   "view = ui.RunView(7, 'verified', 23, 31, 'pass')",
   "assert (view.run_seq, view.first_action_ms, view.verify_ms) == (7, 23, 31)",
   "assert callable(ui.ChatState.panel_round_trip)",
 ].join("\n")],{cwd:path.join(here,"..")});
 assert.ok(chatUiPy.includes('"turn_clocks"')&&chatUiPy.includes("self._run_view = RunView("),"M8: shared chat must retain turn clocks and run views");
 // The Hub still provides panel round trips, but Studio must not expose a control panel.
 assert.doesNotMatch(studioSrc,/panelViewMode|togglePanelViewMode|panel-visibility|panel-intent|record-start|allow_browser/);
 assert.match(chatUiPy,/def panel_round_trip\(.*-> PanelRoundTrip:/);
 assert.ok(!/eval\s*\(\s*e\.(?:text|summary)/.test(studioSrc),"M32 negative: studio.js must never parse/eval raw model text as commands");
 assert.ok(studioSrc.includes("fallback")||studioSrc.includes("lastRunSeq"),"M32 resilience: studio.js must preserve run_seq across delayed responses");
 console.log(JSON.stringify({tabSwitchStyleAndLayoutMs:perf,layout,externalRequests:requests.length}));
}finally{if(browser)await browser.close();fs.rmSync(stageDir,{recursive:true,force:true});}
