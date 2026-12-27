// Synapse Hub by Thế Vị (@TeeVee98) | MIT
"use strict";
const $ = id => document.getElementById(id);
function preference(key,value){
  try{
    if(value===undefined)return localStorage.getItem(key);
    localStorage.setItem(key,value);
  }catch(error){
    console.debug("Preference is session-only",key,error.name);
  }
}
let language=preference("language")==="vi"?"vi":"en";
const t=key=>(language==="vi"?VI:EN)[key] || EN[key] || key;
const locale=()=>language==="vi"?"vi-VN":"en-US";
const icons = {
  "dashboard": "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  "chat": "M3 5q0-2 2-2h14q2 0 2 2v11q0 2-2 2H9l-6 4z M8 9h8M8 13h5",
  "computer": "M10 17H3V4h18v9M6 21h4M13 11l8 5-4 1-2 5z",
  "skills": "M10 3l2.5 6.5L19 12l-6.5 2.5L10 21l-2.5-6.5L1 12l6.5-2.5z M19 2v6m-3-3h6",
  "projects": "M3 6h18v14H3z M8 6V3h8v3M3 11h18M10 11v3h4v-3",
  "performance": "M2 13h5l3-9 4 16 3-10 2 3h3",
  "send": "M12 20V4M5 11l7-7 7 7",
  "stop": "M5 5h14v14H5z",
  "logo": "M12 2 3 5v6q0 7 9 11 9-4 9-11V5z M7.8 11.6l3 3 5.8-6",
  "review": "M8 4H5a2 2 0 0 0-2 2v14h16v-7M8 10l4 4L22 3",
  "sources": "M3 5h7l2 3h9v12H3z M3 11h18",
  "results": "M8 5h13M8 12h13M8 19h13M3 5h.1M3 12h.1M3 19h.1",
  "reports": "M3 3v18h18M8 16v-5M13 16V6M18 16v-3",
  "shield": "M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 11l3 3 5-5",
  "refresh": "M20 11a8 8 0 1 0-2 7M20 4v7h-7",
  "settings": "M3 6h5m4 0h9M3 12h11m4 0h3M3 18h3m4 0h11M8 4v4h4V4zM14 10v4h4v-4zM6 16v4h4v-4z",
  "search": "M17 10a7 7 0 1 0-14 0 7 7 0 0 0 14 0M15 15l6 6",
  "product": "M12 2 3 7v10l9 5 9-5V7z M3 7l9 5 9-5M12 12v10M8 4l9 5",
  "automation": "M7 7l-5 5 5 5M17 7l5 5-5 5M14 4 10 20",
  "environment": "M3 3h18v13H3z M8 21h8M12 16v5M6 10h3l2-4 3 7 2-3h2",
  "data": "M3 6c0-5 18-5 18 0S3 11 3 6v12c0 5 18 5 18 0V6M3 12c0 5 18 5 18 0",
  "right": "M9 5l7 7-7 7",
  "left": "M15 5l-7 7 7 7",
  "up": "M12 19V5M5 12l7-7 7 7",
  "down": "M12 5v14M19 12l-7 7-7-7",
  "lock": "M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3",
  "expand": "M4 10V4h6M14 4h6v6M20 14v6h-6M10 20H4v-6",
  "close": "M6 6l12 12M18 6 6 18",
  "add": "M12 4v16M4 12h16",
  "error": "M12 3a9 9 0 1 0 .01 0M12 8v5M12 16v.1",
  "save": "M4 12l5 5L20 6",
  "skip": "M5 5l10 7-10 7zM19 5v14",
  "github": "M6 17a5 5 0 0 1 0-10 7 7 0 0 1 13 3 4 4 0 0 1-1 8H6z",
  "help": "M12 17h.01M9.1 9a3 3 0 0 1 5.8 1c0 2-3 2.5-3 4M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20",
  "cases": "M4 4h16v16H4z M8 8h8M8 12h8M8 16h5",
  "runs": "M6 4l14 8-14 8z",
  "book": "M12 6Q8 3 2 5v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14",
  "home": "M3 11l9-8 9 8M5 10v11h5v-7h4v7h5V10",
  "activity": "M4 18V8m6 10V3m6 15v-5M2 21h20",
  "bolt": "M14 2 4 14h7l-1 8 10-13h-7z",
  "globe": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M3 12h18M12 3c-5 5-5 13 0 18 5-5 5-13 0-18",
  "download": "M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4",
  "terminal": "M3 5h18v14H3zM7 9l3 3-3 3m6 0h4",
  "agent": "M12 3v4M6 7h12q2 0 2 2v9q0 2-2 2H6q-2 0-2-2V9q0-2 2-2M2 12v3m20-3v3M9 12v1m6-1v1m-5 4h4",
  "network": "M9 3h6v5H9zM3 16h6v5H3zM15 16h6v5h-6zM12 8v4m-6 4v-4h12v4",
  "flask": "M8 3h8M10 3v6L4 19q-1 2 2 2h12q3 0 2-2L14 9V3M8 14h8",
  "file": "M5 3h9l5 5v13H5zM14 3v6h5M9 13h6M9 17h4",
  "plug": "M9 3v5m6-5v5M5 8h14M7 8v4a5 5 0 0 0 10 0V8m-5 9v4",
  "pin": "M19 10q0 5-7 12-7-7-7-12a7 7 0 1 1 14 0M15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
  "calendar": "M4 5h16v16H4zM8 3v5m8-5v5M4 10h16M8 14h.1M12 14h.1M16 14h.1",
  "idea": "M9 18c0-4-4-4-4-9a7 7 0 1 1 14 0c0 5-4 5-4 9zM10 21h4",
  "clear": "M3 6h18M6 6l1 15h10l1-15M10 3h4M10 10v7m4-7v7",
  "target": "M21 12a9 9 0 1 1-9-9M17 12a5 5 0 1 1-5-5M12 12l9-9m-1 1-3 0v3h3z",
  "team": "M13 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M2 21v-2q0-4 7-4t7 4v2M17 5q5 3 0 6M18 15q4 1 4 5",
  "chev": "M6 9l6 6 6-6",
  "go": "M5 19 19 5M7 5h12v12",
  "clip": "M20 11l-8 8a6 6 0 0 1-8.5-8.5l8-8a4 4 0 1 1 5.7 5.7l-8 8a2 2 0 1 1-2.8-2.8l7-7",
  "link": "M10 14l4-4m-7 1-2 2a4.3 4.3 0 0 0 6 6l3-3m-4-8 3-3a4.3 4.3 0 0 1 6 6l-2 2"
};
function el(tag, cls="", ...children){
  const e=document.createElement(tag);
  if(cls)e.className=cls;
  e.append(...children.filter(v=>v!==null && v!==undefined));
  return e;
}
function icon(name){
  const ns="http://www.w3.org/2000/svg";
  const svg=document.createElementNS(ns,"svg"),path=document.createElementNS(ns,"path");
  svg.setAttribute("viewBox","0 0 24 24");
  svg.setAttribute("aria-hidden","true");
  path.setAttribute("d",icons[name]||icons.review);
  svg.append(path);return svg;
}
function button(key,action,cls="",glyph=""){
  const b=el("button",cls,glyph?icon(glyph):null,t(key));
  b.type="button";b.onclick=action;return b;
}
function options(select,pairs,value){
  select.replaceChildren(...pairs.map(([v,n])=>new Option(n,v)));
  select.value=String(value);
}
function label(key,field){return el("label","",t(key),field)}
function input(type,attrs={}){return Object.assign(el("input"),{type,autocomplete:"off",required:true,...attrs})}
function truncate(text,cls=""){return Object.assign(el("span","ellipsis "+cls,text),{title:text})}
function chip(text,cls=""){return el("span","chip "+cls,text)}
function hint(text){return el("p","hint",text)}
const format=n=>Number(n).toLocaleString(locale());
const date=n=>n?new Date(n*86400000).toLocaleDateString(locale(),{timeZone:"UTC"}):"—";
const ms=n=>n==null?"—":format(n)+" ms";
const origin=row=>row.origin==="ci"?"CI":t("local");
const invoke=(cmd)=>window.__TAURI__.core.invoke("request",{input:cmd});
const kinds=["product","automation","environment","data"];
const tabs=["dashboard","results","review","reports","projects","chat","skills"];
const navSections={dashboard:"navTesting",reports:"navOperations",chat:"navAssistance"};
const skillTitle=id=>(language==="vi"?VI:EN)["skill_"+id.replaceAll("-","_")]||id;
const navGroups={dashboard:"navOverview",results:"navExecution",review:"navAnalysis",reports:"navReports",projects:"navProjects",chat:"navTools",skills:"settingsSkills"};
let reportsSubview="summary", projectsSubview="local", resultsQuery="", resultsFailOnly=false;
const assistantSkillsByTab={
  dashboard:["manual-qa-and-rtm-bridge","rbt-manual-testing"],
  cases:["rbt-manual-testing","review-spec","manual-qa-and-rtm-bridge"],
  runs:["manual-qa-and-rtm-bridge","verification-before-completion"],
  review:["failure-autopsy-and-healing","systematic-debugging"],
  results:["file-and-report-validator","verification-before-completion"],
  reports:["file-and-report-validator","manual-qa-and-rtm-bridge"],
  performance:["web-vitals-and-performance-profiler","backend-load-and-stress-patterns"],
  projects:["manual-qa-and-rtm-bridge","graphify-impact-analyzer"],
  sources:["file-and-report-validator","review-spec"],
  chat:["manual","rbt-manual-testing","e2e-testing-patterns"],
  skills:["manual-qa-and-rtm-bridge","solo","e2e-testing-patterns"]
};
let railCollapsed=preference("railCollapsed")==="1";
let lastAssistantTrigger=null;
let data, page, active, selected, draft, busy=false, toastTimer, resultScope=0, scope=0, filter="pending";
function projectIds(){
  if(!data)return [];
  const fromEntries=(data.entries||[]).map(e=>e.scope);
  const fromProjects=Object.keys(data.projects||{}).map(Number).filter(Number.isFinite);
  return [...new Set([...fromEntries,...fromProjects])].sort((a,b)=>a-b);
}
function rawProjectName(n){
  return data?.projects?.[n]||t("source")+" #"+n;
}
function project(n){
  const raw=rawProjectName(n);
  const same=projectIds().filter(id=>rawProjectName(id)===raw);
  return same.length>1?raw+" #"+n:raw;
}
function toast(text,problem=false){
  clearTimeout(toastTimer);
  const note=$("notice");
  note.textContent=text;note.hidden=false;note.classList.toggle("problem",problem);
  note.onclick=()=>{note.hidden=true};
  window.qcAnnounceStatus?.(text);
  toastTimer=setTimeout(()=>note.hidden=true,problem?7500:1900);
}
// Collector scope IDs are numeric. They never identify a local QC project.
const qcScope = {projectId:"",build:undefined,env:"",epoch:0};
function updateContextStrip(){
  const strip=$("qcContextStrip");
  if(!strip)return;
  if(!["cases","runs","reports"].includes(active)){strip.hidden=true;strip.replaceChildren();return;}
  const projects=window.qcCasesState?.projects?.length?window.qcCasesState.projects:(window.qcRunsUI?.projects||[]);
  const proj=projects.find(p=>p.project_id===qcScope.projectId);
  if(!proj){strip.hidden=true;strip.replaceChildren();return;}
  const dup=projects.filter(p=>p.name===proj.name).length>1;
  const labelText=dup?`${proj.name} #${proj.project_id.slice(-4)}`:proj.name;
  const parts=[chip(labelText,"badgeMuted")];
  if(qcScope.build)parts.push(chip(`${t("contextBuild")}: ${qcScope.build}`,"badgeMuted"));
  if(qcScope.env)parts.push(chip(`${t("contextEnv")}: ${qcScope.env}`,"badgeMuted"));
  strip.replaceChildren(...parts);
  strip.hidden=false;
}
window.qcUpdateContextStrip=updateContextStrip;
function selectQCProject(projectId){
  if(projectId===qcScope.projectId){updateContextStrip();return true;}
  if((window.qcCasesState?.dirty || window.qcRunDirty?.()) && !confirm(t("discardEdits")))return false;
  Object.assign(qcScope,{projectId,build:undefined,env:"",epoch:qcScope.epoch+1});
  if(window.qcCasesState)window.qcCasesState.dirty=false;
  if(window.qcRunsUI)window.qcRunsUI.dirty=false;
  clearVaultRetryBanner();
  updateContextStrip();
  return true;
}
function selectQCBuild(build){
  if(build!==qcScope.build){qcScope.build=build;qcScope.epoch++;updateContextStrip();}
}
window.addEventListener("beforeunload",e=>{
  if(window.qcCasesState?.dirty||window.qcRunDirty?.()){
    e.preventDefault();
    e.returnValue="";
  }
});
let reportSequence=0;
function renderReportsEvidencePanel(){
  const host=$("reports");
  if(!host||!window.qcReportSummaryEnabled)return;
  let bar=$("qcReportsBar");
  if(!bar){
    bar=el("div","card panel sectionBlock");
    bar.id="qcReportsBar";
    const subnav=host.querySelector(".subnav");
    if(subnav)subnav.after(bar);else host.prepend(bar);
  }
  const sequence=++reportSequence;
  const epoch=qcScope.epoch;
  const current=()=>sequence===reportSequence && epoch===qcScope.epoch && active==="reports";
  const head=el("div","between",el("h2","",t("manualReportSection")),chip(t("manualScopeBadge"),"badgeMuted"));
  bar.replaceChildren(head,hint(t("chooseReportScope")));
  (async()=>{
  try{
    const {projects}=await invoke({op:"qc_project_list"});
    if(!current())return;
    const pid=qcScope.projectId;
    const projectSelect=el("select");
    projectSelect.id="qcReportProject";
    const projectOpts=projects.map(p=>{
      const dup=projects.filter(x=>x.name===p.name).length>1;
      return [p.project_id,dup?`${p.name} #${p.project_id.slice(-4)}`:p.name];
    });
    options(projectSelect,[["",t("activeProject")],...projectOpts],pid);
    projectSelect.onchange=()=>{
      if(selectQCProject(projectSelect.value))renderReportsEvidencePanel();
      else projectSelect.value=pid;
    };
    const controls=el("div","line",label("activeProject",projectSelect));
    bar.replaceChildren(head,controls,hint(t("chooseReportScope")));
    if(!pid||!projects.some(p=>p.project_id===pid))return;
    const {runs}=await invoke({op:"qc_run_list",project_id:pid});
    if(!current())return;
    const builds=[...new Set(runs.flatMap(r=>[r.build_id,...r.attempts.map(a=>a.build_id)]).filter(Boolean))];
    const build=qcScope.build;
    const select=el("select");
    select.id="qcReportBuild";
    let all="__all__";
    while(builds.includes(all))all+="_";
    options(select,[["",t("previewBuild")],[all,t("allBuilds")],...builds.map(b=>[b,b])],build===null?all:build||"");
    select.onchange=()=>{
      selectQCBuild(select.value===all?null:select.value||undefined);
      renderReportsEvidencePanel();
    };
    controls.append(label("activeBuild",select));
    if(build===undefined || (build!==null&&!builds.includes(build)))return;
    const scopeInput={project_id:pid,build_id:build};
    const sum=await invoke({op:"qc_report_summary",...scopeInput});
    if(!current())return;
    if(sum.project_id!==pid||sum.build_id!==build||!sum.snapshot_id)throw Error("scope");
    const projName=(projects.find(p=>p.project_id===pid)?.name||pid);
    const buildLabel=build===null?t("allBuilds"):`${t("buildLabel")} ${build}`;
    const scopeText=`${projName} · ${buildLabel}`;
    async function exportSnapshot(format){
      if(!current())throw Error("stale");
      const result=await invoke({op:"qc_report_export",...scopeInput,format,snapshot_id:sum.snapshot_id});
      if(!current()||result.snapshot_id!==sum.snapshot_id)throw Error("stale");
      return result;
    }
    const exportBtn=button("exportSummary",async()=>{
      try{
        if(!current())return toast(t("staleReport"),true);
        const exp=await exportSnapshot("markdown");
        const copyBtn=button("copy",async()=>{
          try{
            const latest=await exportSnapshot("markdown");
            await navigator.clipboard.writeText(latest.markdown);
            copyBtn.textContent=t("copied");
          }
          catch(_){toast(t("unavailable"),true)}
        },"quiet");
        async function saveReport(ext){
          if(!current())return toast(t("staleReport"),true);
          const result=await exportSnapshot(ext==="xlsx"?"xlsx":"markdown");
          const bytes=ext==="xlsx"
            ? Uint8Array.from(atob(result.xlsx_base64),c=>c.charCodeAt(0))
            : new TextEncoder().encode(result.markdown);
          const hash=await crypto.subtle.digest("SHA-256",bytes);
          const digest=Array.from(new Uint8Array(hash),x=>x.toString(16).padStart(2,"0")).join("");
          const prepared=result.receipt;
          if(prepared?.saved!==false||prepared.size!==bytes.length||prepared.digest!==digest)throw Error("incomplete");
          const safe=value=>String(value).replace(/[^A-Za-z0-9_-]/g,"_").slice(0,40);
          const name="synapse-qa-"+safe(pid)+"-"+safe(build??"all")+"."+ext;
          if(!current())throw Error("stale");
          const receipt=await window.__TAURI__.core.invoke("save_qc_report",{input:{name,digest,bytes:Array.from(bytes)}});
          if(receipt===null)return;
          if(!receipt?.saved||receipt.size!==bytes.length||receipt.digest!==digest)throw Error("incomplete");
          toast(t("stateSuccess"));
        }
        function saveButton(ext,id){
          const control=button("actionExport",async()=>{
            control.disabled=true;
            try{await saveReport(ext)}
            catch(error){toast(t(String(error).includes("stale")?"staleReport":"unavailable"),true)}
            finally{control.disabled=false}
          },"primary","save");
          control.id=id;
          control.append(document.createTextNode(" ."+ext));
          return control;
        }
        const xlsxBtn=saveButton("xlsx","qcExportXlsxBtn");
        const mdBtn=saveButton("md","qcSaveMarkdownBtn");
        dialog(t("reportsAnalytics"),[
          el("div","scopeNote",chip(scopeText,"badgeMuted"),chip(`${t("snapshotLabel")}: ${String(sum.snapshot_id).slice(0,12)}`,"badgeMuted"),chip(exp.excel_capability?.supported?t("offlineReady")+" (.xlsx)":(exp.excel_capability?.reason||t("unavailable")),"badgeMuted")),
          el("pre","",exp.markdown),
          el("div","line",copyBtn,mdBtn,exp.excel_capability?.supported?xlsxBtn:null)
        ],null,null,true);
      }catch(_){toast(t("unavailable"),true)}
    },"primary","save");
    exportBtn.id="qcExportReportBtn";
    const scopeStrip=el("div","scopeNote",chip(scopeText,"badgeMuted"),chip(sum.manual.verified_evidence===true?t("evidenceVerified"):t("evidenceUnconfirmed"),"badgeMuted"));
    const kpis=el("div","queueGrid",
      el("div","queueCard",el("div","queueHead",el("span","",t("manualRate")),chip(t("sourceManual"),"badgeMuted")),
        el("strong","",sum.manual.pass_ratio==="unknown"?t("zeroDenominator"):sum.manual.pass_ratio),
        el("p","",[
          ["markPassed",sum.manual.passed],["markFailed",sum.manual.failed],
          ["markBlocked",sum.manual.blocked],["markSkipped",sum.manual.skipped],
        ].map(([label,value])=>t(label)+" "+format(value??0)).join(" · "))),
      el("div","queueCard",el("div","queueHead",el("span","",t("autoResultCount")),chip(t("sourceVault"),"badgeMuted")),
        el("strong","",sum.vault.attached?format(sum.vault.observations):"—"),
        el("p","",t("recentLimit").replace("{count}",format(sum.vault.sample_limit)))),
      el("div","queueCard",el("div","queueHead",el("span","",t("loadSamples")),chip(t("sourcePerf"),"badgeMuted")),
        el("strong","",sum.performance.attached?format(sum.performance.samples):"—"),
        el("p","",t(sum.performance.attached?"loadAttached":"loadAbsent"))));
    const gapLabels=new Map([
      ["No M23S vault snapshot attached","vaultGap"],
      ["No trusted Hub project projection attached","projectGap"],
      ["No finalized manual pass/fail outcomes in scope","outcomeGap"],
    ]);
    const gapText=g=>gapLabels.has(g)?t(gapLabels.get(g)):
      String(g).replace(/^Legacy attempts without verified builds:/,t("legacyGap")+":");
    const gaps=(sum.stale_gaps||[]).length?el("div","scopeNote",...sum.stale_gaps.map(g=>chip(gapText(g),"badgeMuted"))):null;
    const actionBar=el("div","between",scopeStrip,exportBtn);
    bar.replaceChildren(head,controls,actionBar,kpis,...(gaps?[gaps]:[]));
  }catch(_){
    if(current())bar.replaceChildren(head,el("div","scopeNote",chip(t("unavailable"),"badgeMuted")));
  }
  })();
}
function switchTab(tab){
  if(tab==="performance"){reportsSubview="performance";tab="reports";}
  if(tab==="sources"){projectsSubview="sources";tab="projects";}
  if(!tabs.includes(tab))return;
  if(!data){
    if(!["skills","chat"].includes(tab))return refresh();
    $("boot").hidden=true;document.querySelector("main").hidden=false;
  }
  if(active!==tab){$("notice").hidden=true;clearVaultRetryBanner();}
  for(const name of tabs){
    $(name).hidden=name!==tab;
    $("tab-"+name).setAttribute("aria-selected",String(name===tab));
    $("tab-"+name).tabIndex=name===tab?0:-1;
  }
  active=tab;
  renderOfflineHelpBar();
  updateContextStrip();
  $("heading").textContent=t(tab==="projects"?"projectsAndSources":tab);
  const ai=["skills","chat"].includes(tab);
  $("refresh").title=t(ai?"refreshAI":"refresh");
  $("refresh").setAttribute("aria-label",$("refresh").title);
  $("refresh").onclick=ai?refreshProviders:refresh;
  if(tab==="dashboard")renderDashboard();
  if(tab==="projects")renderSources();
  if(tab==="review")renderReviewOriginStrip();
  if(tab==="reports"){renderTables();if(reportsSubview==="summary")renderReportsEvidencePanel();}
  if(["skills","chat"].includes(tab))showStudio(tab);
  if(!$("assistantDrawer").hidden)renderAssistantDrawer();
  updateGlobalStopBar();
}
function lock(value){
  busy=value;
  $("refresh").classList.toggle("working",value);
  document.querySelectorAll("#refresh,#settings,#filter,#scope,#query,#prev,#next,#queue,#detail,#sources,dialog form").forEach(e=>e.inert=value);
}
function showVaultRetryBanner(retryAction){
  const main=document.querySelector("main");
  if(!main)return;
  let banner=$("vaultRetryBanner");
  if(!banner){
    banner=el("div","stateBanner warning");
    banner.id="vaultRetryBanner";
    banner.setAttribute("role","alert");
    main.prepend(banner);
  }
  const btn=button("retryNow",retryAction,"primary","refresh");
  btn.id="retryVaultBtn";
  banner.replaceChildren(icon("error"),el("span","",t("vaultBusyRetry")),el("span","spacer"),btn);
  banner.hidden=false;
}
function clearVaultRetryBanner(){
  const banner=$("vaultRetryBanner");
  if(banner){banner.hidden=true;banner.replaceChildren()}
}
async function perform(fn){
  if(busy)return;
  lock(true);
  try{
    await fn();
    clearVaultRetryBanner();
  }
  catch(err){
    const text=t(typeof VI!=="undefined"&&VI[err]?err:"unavailable");
    if($("modal").open){
      const errBox=$("formError");if(errBox)errBox.textContent=text;
    }else if(!data){
      if(active)toast(text,true);
      else $("boot").replaceChildren(icon("error"),text,button("refresh",refresh,"primary"));
    }else{
      if(err==="busy"){
        showVaultRetryBanner(()=>{
          const priorDraft=draft;
          perform(fn).then(()=>{
            if(priorDraft&&draft!==priorDraft){
              document.querySelector('.options [data-key="'+priorDraft+'"]')?.click();
            }
          });
        });
      }
      toast(text,true);
    }
  }finally{lock(false)}
}
function refresh(){
  return perform(async()=>{
    const snapshot=await invoke({op:"view",source:resultScope});
    const next=(filter==="pending"&&!scope&&!page?.page)?snapshot.queue:await invoke(query());
    apply(snapshot,next);
  });
}
function apply(snapshot,next=snapshot.queue){
  data=snapshot;
  $("boot").hidden=true;document.querySelector("main").hidden=false;
  $("activity").textContent=t(data.enabled?"running":"paused");
  $("activity").classList.toggle("paused",!data.enabled);
  renderTables();renderSources();
  loadQueue(next,selected);
  switchTab(active||"dashboard");
  if(data.level!=="ok")toast(t(data.level),true);
}
function updateStorage(){
  $("storage").textContent=(data.used/1048576).toFixed(1)+" / "+data.limit/1048576+" MiB";
  $("storage").className=data.level==="ok"?"":"fail";
}
function query(pageNumber=page?.page||0){
  return {op:"list",source:scope,page:pageNumber,filter};
}
async function changePage(number=0){
  const nextScope=Number($("scope").value), nextFilter=$("filter").value;
  await perform(async()=>{
    const result=await invoke({...query(number),filter:nextFilter,source:nextScope});
    scope=nextScope;filter=nextFilter;
    $("query").value="";loadQueue(result);
  });
  $("scope").value=scope;$("filter").value=filter;
}
function renderReviewOriginStrip(){
  const host=$("review");
  if(!host)return;
  let strip=$("reviewOriginStrip");
  if(!window.qcRunsUI?.enabled){if(strip)strip.hidden=true;return}
  if(!strip){
    strip=el("div","scopeNote");
    strip.id="reviewOriginStrip";
    host.prepend(strip);
  }
  strip.hidden=false;
  const vaultBadge=chip(t("reviewSource"));
  const manualBtn=button("manualTesting",()=>switchTab("runs"),"quiet","runs");
  manualBtn.id="reviewOpenManual";
  strip.replaceChildren(vaultBadge,manualBtn,hint(t("noAutoPublish")));
}
function loadQueue(result,preferred){
  page=result;
  renderReviewOriginStrip();
  data.used=page.used;updateStorage();
  $("pendingCount").textContent=format(page.pending);
  $("counter").textContent=format(page.classified)+" / "+format(page.total);
  $("progress").max=page.total||1;$("progress").value=page.classified;
  $("listTitle").textContent=t(filter);
  $("matches").textContent=format(page.matches);
  options($("scope"),[[0,t("allProjects")],...page.sources.map(n=>[n,project(n)])],scope);
  $("filter").value=filter;
  const start=page.page*page.page_size;
  $("range").textContent=page.matches?(start+1)+"–"+(start+page.rows.length)+" / "+format(page.matches):"0";
  $("prev").disabled=!page.page;$("next").disabled=start+page.rows.length>=page.matches;
  renderQueue(preferred);
}
let visible=[];
const title=row=>row.detail?.title||t("untitled");
function renderQueue(preferred=selected){
  const keyword=$("query").value.trim().toLocaleLowerCase();
  const clearQueryBtn=$("clearReviewQuery");
  if(clearQueryBtn)clearQueryBtn.hidden=!keyword;
  const filterSum=$("reviewFilterSummary");
  if(filterSum){
    const scopeTxt=scope?project(scope):t("allProjects");
    filterSum.textContent=`${t("activeFilterLabel")}: ${t(filter)} · ${scopeTxt}${keyword?" · \""+keyword+"\"":""}`;
  }
  visible=page.rows.filter(row=>[title(row),project(row.source),row.token,row.detail?.message].join(" ").toLocaleLowerCase().includes(keyword));
  const buttons=visible.map(row=>{
    const b=button("",()=>choose(row),"item");
    b.replaceChildren(el("b","",title(row)),el("span","line",truncate(project(row.source)), "· "+origin(row),el("time","",date(row.day))));
    b.title=title(row);b.dataset.id=row.id;
    return b;
  });
  $("queue").replaceChildren(...buttons);
  $("matches").textContent=format(keyword?visible.length:page.matches);
  if(!buttons.length){
    selected=null;draft=null;
    const clear=button("clear",()=>{$("scope").value="0";$("filter").value=page.pending?"pending":"all";changePage()});
    $("detail").replaceChildren(el("div","empty",icon("review"),el("h3","",t(!page.pending&&!keyword&&filter==="pending"?"done":"empty")),page.total?clear:null));
    return;
  }
  choose(visible.find(r=>r.id===preferred)||visible[0]);
}
function choose(row){
  if(!row)return;
  selected=row.id;draft=null;
  for(const b of $("queue").children){
    const chosen=b.dataset.id===selected;
    b.setAttribute("aria-current",String(chosen));
    if(chosen)b.scrollIntoView({block:"nearest"});
  }
  const meta=el("div","meta",chip(language==="vi"?t(row.outcome):row.outcome.toUpperCase(),"fail"),truncate(project(row.source)), [origin(row),date(row.day),ms(row.duration)].join(" · "),
    el("span","spacer"),row.label==="pending"?null:el("b","positive",t(row.label)));
  const headline=el("h1","",title(row));headline.id="caseTitle";headline.title=title(row);
  const retry=row.retry?t("retry")+" · "+t(row.retry):t("noRetry");
  const sub=el("div","meta",el("span",row.retry==="pass"?"positive":"",retry),"· "+t("failureCount").replace("{count}",format(Number(row.occurrences)||0)),
    el("span","spacer"),el("span","muted","#"+row.token));
  const error=row.detail?.message||t("noMessage");
  const expand=button("details",()=>dialog(t("failure"),[el("h3","",title(row)),hint([project(row.source),origin(row),date(row.day),row.id.slice(0,5)+"/"+(row.position+1),row.token].join(" · ")),el("pre","",error),hint(t("errorHint"))],null,null,true),"quiet","expand");
  expand.id="expand";
  const box=el("div","errorbox",el("div","between",el("div","line",icon("error"),t("failure")),el("div","line",button("askAI",()=>previewDraft(row),"quiet","chat"),expand)),el("pre","",error));
  const choices=el("div","options");
  const save=button("save",()=>saveRow(row,draft),"primary","save");save.id="save";save.disabled=true;
  for(const [index,key] of kinds.entries()){
    const b=button("",()=>{
      draft=draft===key?null:key;
      for(const option of choices.children)option.setAttribute("aria-pressed",String(option.dataset.key===draft));
      save.disabled=!draft||row.label===draft;
    },"choice");
    b.dataset.key=key;b.setAttribute("aria-pressed","false");
    b.replaceChildren(icon(key),el("span","",el("strong","",t(key)),el("small","",t(key+"Hint"))),el("kbd","",String(index+1)));
    choices.append(b);
  }
  const controls=el("div","controls");
  if(row.label!=="pending"){
    const reopen=button("reopen",()=>saveRow(row,"pending"),"quiet");reopen.id="reopen";controls.append(reopen);
  }else controls.append(el("span","hint keys",t("keys")));
  const skip=button("skip",()=>{
    const index=visible.indexOf(row);
    if(index===visible.length-1 && !$("next").disabled)return changePage(page.page+1);
    if(index===visible.length-1 && page.page>0)return changePage(0);
    choose(visible[(index+1)%visible.length]);
  },"","skip");
  skip.id="skip";skip.disabled=visible.length<2 && $("next").disabled && !page.page;
  controls.append(el("span","spacer"),skip,save);
  $("detail").replaceChildren(el("div","info",meta,headline,sub),box,el("div","",el("h3","",t("question")),choices),controls);
  const kbdHint=controls.querySelector(".hint.keys");
  if(kbdHint)kbdHint.textContent=t("queueNavHint");
}
function saveRow(row,value){
  if(!value||busy||selected!==row.id)return;
  const next=visible[(visible.indexOf(row)+1)%visible.length]?.id;
  return perform(async()=>{
    const result=await invoke({...query(),op:"set",id:row.id,version:row.version,label:value});
    loadQueue(result,next);
    toast(t(value==="pending"?"returned":"saved"));
  });
}
function table(headers,rows,emptyKey,size=rows.length){
  const head=el("tr","",...headers.map(key=>el("th","",t(key))));
  if(!rows.length)return el("div","card empty",icon("reports"),t(emptyKey));
  const body=el("tbody");
  const grid=el("div","card scroll",el("table","",el("thead","",head),body));
  const draw=start=>body.replaceChildren(...rows.slice(start,start+size).map(cells=>
    el("tr","",...cells.map(cell=>el("td","",cell)))));
  draw(0);
  if(rows.length<=size)return grid;
  let start=0;
  const range=el("span");
  range.setAttribute("role","status");
  const prev=button("prev",()=>move(-size),"quiet");
  const next=button("next",()=>move(size),"quiet");
  function update(){
    range.textContent=format(start+1)+"–"+format(Math.min(start+size,rows.length))+" / "+format(rows.length);
    prev.disabled=!start;
    next.disabled=start+size>=rows.length;
  }
  function move(delta){
    start+=delta;
    draw(start);
    grid.scrollTop=0;
    update();
    if(prev.disabled)next.focus();
    if(next.disabled)prev.focus();
  }
  update();
  return el("div","pagedGrid",el("div","line tablePager",range,prev,next),grid);
}
function selectScope(source,tab){
  if(busy)return;
  perform(async()=>{
    const snap=await invoke({op:"view",source});
    const nextQueue=await invoke({op:"list",source,page:0,filter});
    resultScope=source;
    scope=source;
    data.recent=snap.recent;data.reports=snap.reports;
    renderTables();
    loadQueue(nextQueue,selected);
    if(tab==="dashboard"||active==="dashboard")renderDashboard();
    if(["sources","projects"].includes(active)&&tab&&tab!==active)switchTab(tab);
  });
}
function renderTables(){
  const makeScopeSelect=(tab)=>{
    const select=el("select");select.setAttribute("aria-label",t("project"));
    const ids=[...new Set(data.entries.map(e=>e.scope))];
    options(select,[[0,t("allProjects")],...ids.map(id=>[id,project(id)])],resultScope);
    select.onchange=()=>{const id=Number(select.value);select.value=resultScope;selectScope(id,tab)};
    return select;
  };
  const emptyActions=el("div","line",
    button("add",addDialog,"primary","add"),
    window.qcRunsUI?.enabled?button("manualTesting",()=>switchTab("runs"),"quiet","runs"):null);

  // Results with live search & failed-only filter
  const resSearch=input("search",{value:resultsQuery,placeholder:t("searchResultsPlaceholder"),required:false});
  resSearch.id="resultsSearch";
  resSearch.setAttribute("aria-label",t("searchResultsPlaceholder"));
  const failToggle=button("filterFailedOnly",()=>{resultsFailOnly=!resultsFailOnly;renderTables()},"toggle");
  failToggle.id="resultsFailOnly";
  failToggle.setAttribute("aria-pressed",String(resultsFailOnly));
  const resRows=data.recent.filter(r=>{
    if(resultsFailOnly&&!["fail","error"].includes(r.outcome))return false;
    if(!resultsQuery.trim())return true;
    const kw=resultsQuery.trim().toLowerCase();
    return [r.token,project(r.source),r.outcome].join(" ").toLowerCase().includes(kw);
  });
  resSearch.oninput=()=>{resultsQuery=resSearch.value;renderTables();const next=$("resultsSearch");next?.focus();next?.setSelectionRange(resultsQuery.length,resultsQuery.length);};
  const failedCount=resRows.filter(r=>["fail","error"].includes(r.outcome)).length;
  const resTitle=el("div","title",el("div","",el("div","line",el("h1","",t("recent")),chip(t("functionalScopeBadge"),"badgeMuted"))),el("div","line",resSearch,failToggle,makeScopeSelect("results")));
  const resKpis=el("div","queueGrid",
    el("div","queueCard",el("div","queueHead",el("span","",t("resultsSummaryTotal"))),el("strong","",format(resRows.length))),
    el("div","queueCard",el("div","queueHead",el("span","",t("resultsSummaryFailed"))),el("strong","",format(failedCount))));
  const resContent=resRows.length
    ? table(["project","code","status","origin","duration","attempt","date"],
      resRows.map(row=>[truncate(project(row.source)),el("code","",row.token),
        chip(t(row.outcome),["fail","error"].includes(row.outcome)?"fail":""),origin(row),ms(row.duration),row.attempt||"—",date(row.day)]),"emptyResults",12)
    : el("div","card empty",icon("results"),el("h3","",t("emptyResults")),hint(t("emptyHintAddSource")),emptyActions);
  $("results").replaceChildren(resTitle,resKpis,resContent);

  // Reports consolidated sub-tabs: Summary & Performance
  const repSubSum=button("reportsSummaryTab",()=>{reportsSubview="summary";renderTables();renderReportsEvidencePanel();});
  repSubSum.id="qcReportsSubSummary";
  if(reportsSubview==="summary")repSubSum.setAttribute("aria-current","page");
  const repSubPerf=button("reportsPerfTab",()=>{reportsSubview="performance";renderTables();});
  repSubPerf.id="qcReportsSubPerf";
  if(reportsSubview==="performance")repSubPerf.setAttribute("aria-current","page");
  const repSubnav=el("div","subnav",repSubSum,repSubPerf);

  if(reportsSubview==="performance"){
    const perfRows=data.reports.filter(row=>row.requests!=null);
    const titleBar=el("div","title",el("div","",el("div","line",el("h1","",t("performance")),chip(t("perfScopeBadge"),"badgeMuted")),el("small","",t("reportHint"))),makeScopeSelect("reports"));
    const kpis=el("div","queueGrid",
      el("div","queueCard",el("div","queueHead",el("span","",t("perfSummaryReports"))),el("strong","",format(perfRows.length))));
    const content=perfRows.length
      ? table(["project","format","origin","requests","failed","average","P95","date"],
        perfRows.map(row=>[truncate(project(row.source)),el("div","",row.framework,el("small","",row.format)),origin(row),
          row.requests==null?"—":format(row.requests),row.failures??"—",ms(row.avg),ms(row.p95),date(row.day)]),"noPerf",12)
      : el("div","card empty",icon("performance"),el("h3","",t("noPerf")),hint(t("loadReportHint")),button("add",addDialog,"primary","add"));
    const perfWrap=el("div","sectionBlock",titleBar,kpis,content);
    perfWrap.id="performanceContent";
    $("reports").replaceChildren(repSubnav,perfWrap);
  }else{
    const collector=el("div","card panel sectionBlock");
    collector.id="collectorReportsSection";
    const titleBar=el("div","title",el("div","",el("div","line",el("h2","",t("collectorReportSection")),chip(t("autoScopeBadge"),"badgeMuted")),el("small","",t("reportHint"))),makeScopeSelect("reports"));
    const content=data.reports.length
      ? table(["project","format","origin","requests","failed","average","P95","date"],
        data.reports.map(row=>[truncate(project(row.source)),el("div","",row.framework,el("small","",row.format)),origin(row),
          row.requests==null?"—":format(row.requests),row.failures??"—",ms(row.avg),ms(row.p95),date(row.day)]),"emptyReports",12)
      : el("div","card empty",icon("reports"),el("h3","",t("emptyReports")),hint(t("autoReportHint")),button("add",addDialog,"primary","add"));
    collector.replaceChildren(titleBar,content);
    const existingBar=$("qcReportsBar");
    if(existingBar)$("reports").replaceChildren(repSubnav,existingBar,collector);
    else $("reports").replaceChildren(repSubnav,collector);
  }
}
function renderSources(){
  const ids=[...new Set(data.entries.map(e=>e.scope))];
  const qcProjects=window.qcCasesState?.projects||[];
  const projSubLocal=button("projectsLocalTab",()=>{projectsSubview="local";renderSources();});
  projSubLocal.id="qcProjectsSubLocal";
  if(projectsSubview==="local")projSubLocal.setAttribute("aria-current","page");
  const projSubSources=button("projectsSourcesTab",()=>{projectsSubview="sources";renderSources();});
  projSubSources.id="qcProjectsSubSources";
  if(projectsSubview==="sources")projSubSources.setAttribute("aria-current","page");
  const projSubnav=el("div","subnav",projSubLocal,projSubSources);

  if(projectsSubview==="sources"){
    const stats=el("div","stats");
    for(const [key,value,glyph] of [["collected",format(data.observations),"results"],["archives",format(data.archives),"github"],
      ["used",(data.used/1048576).toFixed(1)+" / "+data.limit/1048576+" MiB","data"]]){
      stats.append(el("div","card stat",icon(glyph),el("div","",el("small","",t(key)),el("b","",value))));
    }
    const add=button("add",addDialog,"primary","add");add.id="add";
    const pause=button(data.enabled?"pause":"resume",()=>edit({op:data.enabled?"pause":"resume"}));
    const rows=data.entries.map(entry=>{
      const info=el("div","",el("b","",truncate(project(entry.scope))),truncate(entry.name,"muted"));
      const last=entry.at?new Date(entry.at*1000).toLocaleString(locale(),{dateStyle:"short",timeStyle:"short"}):t("never");
      const statusNode=entry.issue
        ? el("div","info",chip(t("issue"),"fail"),hint(t("sourceIssueHint")))
        : el("div","line",chip(t(entry.ci?"sourceConnected":"sourceLocalWatch"),"badgeMuted"),el("span","muted",last));
      const recheckBtn=entry.issue?button("recheckSource",refresh,"quiet","refresh"):null;
      const remove=button("remove",()=>dialog(t("confirm"),[el("h3","",project(entry.scope)),hint(entry.name),hint(t("preserve"))],
        "remove",()=>edit({op:"remove",id:entry.id})),"quiet");
      return [info,el("div","line",icon(entry.ci?"github":"sources"),entry.ci?"GitHub":t("local")),
        chip(entry.kind==="auto"?t("auto"):entry.kind.toUpperCase()),statusNode,
        el("div","line",recheckBtn,button("view",()=>selectScope(entry.scope,"results")),remove)];
    });
    $("projects").replaceChildren(
      el("div","title",el("h1","",t("sourceList")),el("div","line",pause,add)),
      projSubnav,
      stats,
      table(["project","source","format","lastCheck",""],rows,"emptySources"));
    return;
  }

  const localBlock=el("div","sectionBlock");
  localBlock.id="localProjectsSection";
  const localHead=el("div","between",el("h2","",t("localTestProjects")),chip(format(qcProjects.length),"badgeMuted"));
  const localBody=qcProjects.length
    ? table(["project",""],qcProjects.map(p=>{
        const dup=qcProjects.filter(x=>x.name===p.name).length>1;
        const name=dup?`${p.name} #${p.project_id.slice(-4)}`:p.name;
        return [truncate(name),el("div","line",
          button("openCases",()=>{if(selectQCProject(p.project_id))switchTab("cases")},"quiet"),
          window.qcRunsUI?.enabled?button("openRuns",()=>{if(selectQCProject(p.project_id))switchTab("runs")},"quiet"):null,
          window.qcReportSummaryEnabled?button("openReports",()=>{if(selectQCProject(p.project_id))switchTab("reports")},"quiet"):null)];
      }),"stateEmpty")
    : el("div","card empty",icon("projects"),hint(t("setupManual")));
  localBlock.append(localHead,localBody);
  const collectorBlock=el("div","sectionBlock");
  collectorBlock.id="collectorProjectsSection";
  collectorBlock.append(
    el("div","between",el("h2","",t("reportSourcesTitle")),chip(format(ids.length),"badgeMuted")),
    table(["project","sources",""],ids.map(id=>[truncate(project(id)),format(data.entries.filter(e=>e.scope===id).length),
      el("div","line",...["results","reports","performance"].map(key=>button(key,()=>selectScope(id,key))))]),"emptySources"));
  const addProjBtn=button("add",addDialog,"primary","add");addProjBtn.id="add";
  $("projects").replaceChildren(
    el("div","title",el("h1","",t("projectsAndSources")),el("div","line",
      window.qcCasesState?.caps?.enabled_ops?.includes("qc_project_save")?button("createLocalProject",()=>window.qcStartDesign(false),"","projects"):null,
      addProjBtn)),
    projSubnav,
    ...(window.qcCasesState?.enabled?[localBlock]:[]),
    collectorBlock);
}
function dialog(title,fields,ok,submit,wide=false){
  const modal=$("modal");
  if(!modal.open)window.__qcLastModalTrigger=document.activeElement;
  const form=el("form");
  const heading=el("h2","",title);heading.id="modalTitle";
  const close=button("",()=>modal.close(),"icon","close");close.setAttribute("aria-label",t("close"));
  const error=el("div","fail");error.id="formError";error.setAttribute("role","alert");
  form.append(el("div","between",heading,close),...fields,error);
  let confirm;
  if(ok){
    confirm=button(ok,null,"primary");confirm.type="submit";
    form.append(el("div","controls",button("cancel",()=>modal.close(),"quiet"),confirm));
  }
  form.onsubmit=e=>{e.preventDefault();if(submit&&!busy&&!confirm.disabled)submit()};
  modal.replaceChildren(form);modal.classList.toggle("wide",wide);
  modal.oncancel=e=>{if(busy)e.preventDefault()};
  if(!modal.open)modal.showModal();
  return confirm;
}
function edit(cmd){
  return perform(async()=>{
    const snap=await invoke(cmd);
    $("modal").close();
    resultScope=0;filter="pending";scope=0;$("query").value="";
    apply(snap);if(data.level==="ok")toast(t("saved"));
  });
}
function settings(){
  const field=input("number",{min:64,max:4096,value:data.limit/1048576});
  const storageSec=el("div","settingsSection",
    el("h3","",t("settingsStorageSection")),
    hint(t("schedule")),
    label(t("limit")+" (MiB)",field),
    hint(t("retention")));
  const collectSec=el("div","settingsSection",
    el("h3","",t("settingsCollectionSection")),
    el("div","line",chip(t(data.enabled?"running":"paused"),data.enabled?"":"badgeMuted"),button(data.enabled?"pause":"resume",()=>edit({op:data.enabled?"pause":"resume"}))));
  const privacySec=el("div","settingsSection",el("h3","",t("navAssistance")),hint(t("assistantPrivacyNote")));
  const fields=[storageSec,collectSec,privacySec];
  dialog(t("settings"),fields,"saveStorageLimit",()=>edit({op:"limit",mib:field.valueAsNumber}));
}
function addDialog(){
  const mkChoice=(id,glyph,titleKey,hintKey,action)=>{
    const b=el("button","intakeChoice",el("span","line",icon(glyph),el("strong","",titleKey.includes(" ")?titleKey:t(titleKey))),el("small","",t(hintKey)));
    b.type="button";b.id=id;b.onclick=action;return b;
  };
  dialog(t("add"),[
    hint(t("access")),
    mkChoice("detect","search","detect","detectHint",()=>pick(true)),
    mkChoice("addFolderChoice","sources","folder","folderHint",()=>pick(false)),
    mkChoice("addGithubChoice","github","GitHub Actions","githubOptionHint",githubDialog)
  ]);
}
function githubDialog(){
  const repo=input("number",{min:1,max:Number.MAX_SAFE_INTEGER});
  const artifact=input("text",{maxLength:100});
  const token=input("password",{required:false,maxLength:512,autocomplete:"new-password"});
  const kind=el("select");options(kind,[["auto",t("auto")],["junit","JUnit XML"],["playwright","Playwright HTML"]],"auto");
  dialog("GitHub Actions",[hint(t("githubHint")),label(t("repo"),repo),label(t("artifact"),artifact),label(t("format"),kind),label(t("token"),token)],
    "approve",()=>{const value=token.value;token.value="";edit({op:"github",allow:true,repo:repo.valueAsNumber,artifact:artifact.value.trim(),kind:kind.value,token:value})});
}
async function pick(auto){
  let path,preview;
  await perform(async()=>{
    path=await window.__TAURI__.core.invoke("choose");
    if(path&&auto)preview=await invoke({op:"preview",folder:path});
  });
  if(!path||!$("modal").open)return;
  if(!auto){
    const kind=el("select");
    options(kind,[["junit","JUnit XML"],["playwright","Playwright HTML"],["allure","Allure"]],"junit");
    dialog(t("folder"),[hint(path),hint(t("access")),label(t("format"),kind)],"approve",()=>edit({op:"add",folder:path,kind:kind.value}));return;
  }
  if(!preview)return;
  const fields=[hint(path),hint([...preview.hints,...preview.formats].join(" · "))];
  if(preview.decision==="allowed"||!preview.folders.length){
    dialog(t("detect"),[...fields,hint(t(preview.decision==="allowed"?"duplicate":"noFolders"))]);return;
  }
  if(preview.decision==="denied")fields.push(hint(t("previous")));
  const checks=preview.folders.map(value=>input("checkbox",{required:false,value}));
  fields.push(hint(t("access")),...checks.map(field=>el("label","switch",field,field.value)));
  const send=allow=>edit({op:"project",folder:path,folders:allow?checks.filter(x=>x.checked).map(x=>x.value):[],allow});
  fields.push(button("decline",()=>send(false),"quiet"));
  const ok=dialog(t("detect"),fields,"approve",()=>send(true));
  ok.disabled=true;checks.forEach(item=>item.onchange=()=>ok.disabled=!checks.some(x=>x.checked));
}
function applyRailState(){
  document.body.classList.toggle("rail-collapsed",railCollapsed);
  const toggle=$("toggleRail");
  if(!toggle)return;
  toggle.setAttribute("aria-expanded",String(!railCollapsed));
  toggle.title=t(railCollapsed?"expandRail":"collapseRail");
  toggle.setAttribute("aria-label",toggle.title);
  toggle.replaceChildren(icon(railCollapsed?"right":"left"));
}
function updateGlobalStopBar(){
  const bar=$("globalStopBar");
  if(!bar)return;
  bar.hidden=running!=="chat"||active==="chat";
  if(bar.hidden){bar.replaceChildren();return}
  const stopBtn=button("stop",stopActiveRun,"panic","stop");
  stopBtn.id="globalStopBtn";
  bar.replaceChildren(icon("chat"),el("span","",t("chat")),el("span","hint",t("stopHint")),stopBtn);
}
function renderAssistantDrawer(){
  const drawer=$("assistantDrawer");
  if(!drawer)return;
  const head=el("div","drawerHead",el("h2","",t("assistantTitle")));
  head.querySelector("h2").id="assistantDrawerTitle";
  const closeBtn=button("",closeAssistantDrawer,"icon","close");
  closeBtn.id="closeAssistant";
  closeBtn.setAttribute("aria-label",t("closeAssistant"));
  head.append(closeBtn);
  const currentTab=active||"dashboard";
  const selectedRow=currentTab==="review"&&page?page.rows.find(r=>r.id===selected):null;
  const ctxSummary=selectedRow?title(selectedRow):t("assistantNoContext");
  const modeBadges=el("div","badgeRow",
    chip(t("assistantGuidanceOnly"),"badgeMuted"),
    chip(t("assistantDeterministic"),"badgeMuted"),
    chip(t("assistantAuthorized"),"badgeMuted"));
  const ctxSection=el("div","drawerSection",
    el("h3","",t(currentTab)),
    el("p","",ctxSummary),
    hint(t("assistantHint")),
    modeBadges);
  const privacySection=el("div","drawerSection",
    hint(t("assistantPrivacyNote")),
    hint(t("assistantDraftReview")));
  const skillIds=assistantSkillsByTab[currentTab]||["manual-qa-and-rtm-bridge"];
  const recSection=el("div","drawerSection",el("h3","",t("assistantRecommended")));
  for(const sid of skillIds){
    const labelText=skillTitle(sid);
    const benefitKey="skillBenefit_"+sid.replaceAll("-","_");
    const benefitText=(typeof EN!=="undefined"&&EN[benefitKey])?t(benefitKey):"";
    const item=el("button","quiet skillSuggestBtn",el("span","line",icon("skills"),labelText),benefitText?el("small","benefitHint",benefitText):null);
    item.type="button";
    item.onclick=()=>{
      if(typeof chosen!=="undefined"&&chosen.size<4)chosen.add(sid);
      closeAssistantDrawer();
      switchTab("skills");
    };
    recSection.append(item);
  }
  const actions=el("div","actionsRow",
    button("sendToChat",()=>{closeAssistantDrawer();switchTab("chat")},"primary","chat"),
    button("skills",()=>{closeAssistantDrawer();switchTab("skills")},"","skills"));
  drawer.replaceChildren(head,ctxSection,recSection,privacySection,actions);
}
function openAssistantDrawer(trigger){
  lastAssistantTrigger=trigger||document.activeElement;
  const drawer=$("assistantDrawer");
  drawer.hidden=false;
  $("openAssistant")?.setAttribute("aria-expanded","true");
  renderAssistantDrawer();
  $("closeAssistant")?.focus();
}
function closeAssistantDrawer(){
  const drawer=$("assistantDrawer");
  if(drawer.hidden)return;
  drawer.hidden=true;
  $("openAssistant")?.setAttribute("aria-expanded","false");
  if(lastAssistantTrigger&&typeof lastAssistantTrigger.focus==="function"){
    lastAssistantTrigger.focus();
  }
  lastAssistantTrigger=null;
}
function translate(){
  document.documentElement.lang=language;
  for(const code of ["en","vi"])$(code).setAttribute("aria-pressed",String(code===language));
  document.querySelector("nav").replaceChildren();
  document.querySelectorAll("[data-t]").forEach(e=>e.textContent=t(e.dataset.t));
  document.querySelectorAll("[data-tip]").forEach(e=>{e.title=t(e.dataset.tip);e.setAttribute("aria-label",e.title)});
  tabs.forEach(tab=>{
    const group=navGroups[tab];
    const b=button("",()=>switchTab(tab),"",tab);
    if(group){
      const section=navSections[tab];
      const heading=el("span",section?"group section":"group workflow",t(section||group));
      heading.id="workflow-"+tab;
      document.querySelector("nav").append(heading);
      b.setAttribute("aria-describedby",heading.id);
    }
    b.append(el("span","",t(tab==="projects"?"projectsAndSources":tab)));b.title=t(tab==="projects"?"projectsAndSources":tab);b.setAttribute("aria-label",b.title);
    b.id="tab-"+tab;b.setAttribute("role","tab");b.setAttribute("aria-controls",tab);
    $(tab).setAttribute("role","tabpanel");$(tab).setAttribute("aria-labelledby",b.id);
    if(tab==="review"){const count=el("small","",page?format(page.pending):"");count.id="pendingCount";b.append(count)}
    document.querySelector("nav").append(b);
  });
  options($("filter"),["pending","reviewed","all",...kinds].map(key=>[key,t(key)]),filter);
  $("query").placeholder=t("search");$("query").setAttribute("aria-label",t("search"));
  applyRailState();
  updateGlobalStopBar();
  if(!$("assistantDrawer").hidden)renderAssistantDrawer();
}
function init(){
  document.querySelectorAll("[data-icon]").forEach(e=>e.append(icon(e.dataset.icon)));
  translate();
  $("toggleRail").onclick=()=>{
    railCollapsed=!railCollapsed;
    preference("railCollapsed",railCollapsed?"1":"0");
    applyRailState();
  };
  $("openAssistant").setAttribute("aria-expanded","false");
  $("openAssistant").onclick=()=>{
    if($("assistantDrawer").hidden)openAssistantDrawer($("openAssistant"));
    else closeAssistantDrawer();
  };
  for(const code of ["en","vi"])$(code).onclick=()=>{
    if(language===code || busy)return;
    const choice=draft;
    language=code;preference("language",code);translate();
    if(data)apply(data,page);
    else if(active)switchTab(active);
    if(choice && draft!==choice)document.querySelector('.options [data-key="'+choice+'"]')?.click();
  };
  $("query").oninput=()=>{if(!busy)renderQueue()};
  const searchBox=document.querySelector("#review .search");
  if(searchBox&&!$("clearReviewQuery")){
    const clearBtn=button("",()=>{$("query").value="";renderQueue();$("query").focus();},"icon","close");
    clearBtn.id="clearReviewQuery";clearBtn.hidden=true;
    clearBtn.title=t("clearQuery");clearBtn.setAttribute("aria-label",t("clearQuery"));
    searchBox.append(clearBtn);
  }
  const reviewHost=$("review");
  if(reviewHost&&!$("reviewFilterSummary")){
    const sumChip=el("div","filterSummary");sumChip.id="reviewFilterSummary";
    reviewHost.querySelector(".toolbar")?.after(sumChip);
  }
  $("scope").onchange=$("filter").onchange=()=>changePage();
  $("prev").onclick=()=>changePage(page.page-1);$("next").onclick=()=>changePage(page.page+1);
  $("modal").onclose=()=>{
    if(!$("modal").open)$("modal").replaceChildren();
    const trig=window.__qcLastModalTrigger;
    window.__qcLastModalTrigger=null;
    if(trig&&trig.isConnected&&typeof trig.focus==="function")trig.focus();
  };
  $("refresh").onclick=refresh;$("settings").onclick=()=>{if(data)settings()};
  document.addEventListener("keydown",event=>{
    if(event.isComposing||event.keyCode===229)return;
    if(event.key==="Escape"&&!$("modal").open&&!$("assistantDrawer").hidden&&!event.repeat){
      event.preventDefault();closeAssistantDrawer();return;
    }
    if(active==="review" && !$("modal").open && !busy && !event.repeat &&
       (event.ctrlKey||event.metaKey) && event.key==="Enter"){
      event.preventDefault();$("save")?.click();return;
    }
    if($("modal").open||event.ctrlKey||event.altKey||event.metaKey)return;
    if(event.target.closest("nav")&&["ArrowRight","ArrowLeft","ArrowDown","ArrowUp","Home","End"].includes(event.key)){
      event.preventDefault();
      let i=tabs.indexOf(active);
      if(event.key==="Home")i=0;
      else if(event.key==="End")i=tabs.length-1;
      else i=(i+(["ArrowRight","ArrowDown"].includes(event.key)?1:tabs.length-1))%tabs.length;
      switchTab(tabs[i]);$("tab-"+active).focus();return;
    }
    if(active==="review"&&!busy&&event.target.closest("#queue")&&["ArrowDown","ArrowUp"].includes(event.key)&&visible.length){
      event.preventDefault();
      const fBtn=event.target.closest("#queue button[data-id]");
      const idx=fBtn?visible.findIndex(r=>r.id===fBtn.dataset.id):visible.findIndex(r=>r.id===selected);
      const nextIdx=event.key==="ArrowDown"?(idx+1)%visible.length:(idx-1+visible.length)%visible.length;
      choose(visible[nextIdx]);
      $("queue").querySelector(`[data-id="${visible[nextIdx].id}"]`)?.focus();
      return;
    }
    if(active!=="review"||busy||event.target.closest("input,select,textarea")||event.repeat)return;
    if(/^[1-4]$/.test(event.key))document.querySelectorAll(".options button")[Number(event.key)-1]?.click();
  });
  refresh();
}
init();
