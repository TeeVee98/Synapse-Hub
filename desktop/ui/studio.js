// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
"use strict";

function queueCard(titleKey,value,descKey,actionKey,action,supported=true,quietBtn=false){
  const card=el("div","queueCard");
  card.dataset.supported=String(supported);
  const glyph=titleKey==="queuePendingReview"?"review":"runs";
  const head=el("div","queueHead",el("span","line",icon(glyph),t(titleKey)));
  const btn=button(actionKey,action,supported?(quietBtn?"quiet":"primary"):"",supported?"right":"lock");
  btn.disabled=!supported;
  if(!supported)btn.title=t("phaseNotReady");
  card.append(head);
  if(supported)card.append(el("strong","",value));
  if(supported&&descKey!=="reviewProgress")card.append(el("p","",t(descKey)));
  card.append(btn);
  return card;
}
function resumeAttempt(project,item){
  if(window.qcRunDirty?.()||!selectQCProject(project.project_id))return toast(t("discardEdits"),true);
  const {run,attempt}=item;
  Object.assign(window.qcRunsUI,{subview:"manual",projectId:project.project_id,selectedRunId:run.run_id,
    selectedAttemptId:attempt.attempt_id,selectedOrdinal:attempt.steps.find(s=>s.verdict==="pending")?.ordinal||1});
  selectQCBuild(attempt.build_id||undefined);
  switchTab("runs");
}
function startSteps(index){
  const steps=el("ol","startSteps",...["stepProject","stepCases","stepRun"].map((key,i)=>
    el("li","",el("span","",format(i+1)),t(key))));
  steps.children[index].setAttribute("aria-current","step");
  return steps;
}
function welcomeCard(ops,primary,access){
  const canCreate=ops.includes("qc_project_save");
  const canImport=canCreate&&ops.includes("qc_import_preview");
  const connect=button("connectReports",addDialog,canCreate?"quiet":"primary","add");
  const create=button("createLocalProject",()=>window.qcStartDesign(false),canCreate?"primary":"quiet","projects");
  create.id="qcHomeCreate";
  create.disabled=!canCreate;
  const upload=button("importCases",()=>window.qcStartDesign(true),"quiet","sources");
  upload.id="qcHomeImport";
  upload.disabled=!canImport;
  const card=el("div","card firstLaunch",
    el("h2","",t("firstLaunchTitle")),
    canCreate?startSteps(0):null,
    hint(t(canCreate?"firstTask":"firstReports")),
    el("div","actionsRow",primary||create,upload,connect),
    access);
  if(primary)card.id="qcGuide";
  return card;
}
async function populateManualQueue(host,pendingReview=false){
  const epoch=qcScope.epoch;
  const current=()=>host.isConnected&&epoch===qcScope.epoch;
  const caps=window.qcCasesState?.caps||{};
  const ops=caps.enabled_ops||[];
  if(!window.qcRunsUI?.enabled&&!ops.length){
    if(data.entries.length){
      const unavailable=el("details","queueUnavailable",el("summary","",t("manualTesting")+" · "+t("phaseNotReady")));
      for(const key of ["queueResumeRun","queueBlockedRetest"]){
        unavailable.append(queueCard(key,"—","phaseNotReady","noSupportedAction",()=>{},false));
      }
      host.append(unavailable);
    }
    return;
  }
  try{
    const {projects=[],welcome}=ops.includes("qc_project_list")?await invoke({op:"qc_project_list"}):{};
    if(!current())return;
    const project=projects.find(p=>p.project_id===qcScope.projectId)||projects[0];
    const pid=project?.project_id||"";
    const {runs=[]}=pid&&window.qcRunsUI?.enabled&&ops.includes("qc_run_list")?await invoke({op:"qc_run_list",project_id:pid}):{};
    if(!current())return;
    const open=[],retest=[];
    for(const run of runs){
      const superseded=new Set(run.attempts.map(a=>a.parent_id));
      for(const attempt of run.attempts){
        if(["pending","running"].includes(attempt.result))open.push({run,attempt});
        if(!superseded.has(attempt.attempt_id)&&["blocked","failed"].includes(attempt.result))retest.push({run,attempt});
      }
    }
    const {cases=[]}=pid&&ops.includes("qc_case_list")?await invoke({op:"qc_case_list",project_id:pid}):{};
    if(!current())return;
    const next=pid?(welcome?.next_action||"importCases"):(caps.welcome?.next_action||welcome?.next_action||"createLocalProject");
    const actions={
      createLocalProject:()=>window.qcStartDesign(false),
      importCases:()=>window.qcStartDesign(true),
      queueResumeRun:()=>resumeAttempt(project,open[0]),
      queueBlockedRetest:()=>resumeAttempt(project,retest[0]),
      testCases:()=>switchTab("cases"),
      startRunHint:()=>switchTab("runs"),
      showOutcome:()=>switchTab("reports")
    };
    const key=open.length?"queueResumeRun":retest.length?"queueBlockedRetest":
      runs.length&&window.qcReportSummaryEnabled?"showOutcome":
      cases.some(c=>c.status==="approved")&&window.qcRunsUI?.enabled?"startRunHint":cases.length?"testCases":next;
    const eligible=Object.hasOwn(actions,key)&&
      (key!=="createLocalProject"||ops.includes("qc_project_save"))&&
      (key!=="importCases"||ops.includes("qc_import_preview"));
    const btn=button(eligible?key:"noSupportedAction",()=>{
      if(!current()||!eligible)return;
      if(pid&&!selectQCProject(pid))return;
      actions[key]();
    },"primary","right");
    btn.id="qcNext";btn.dataset.action=key;btn.disabled=!eligible;
    const setup=hint(t("firstLaunchHint"));setup.id="qcSetup";
    const access=el("details","setupInfo",el("summary","",t("offlineHelp")),setup,hint(t("guideKeys")));
    const first=!data.entries.length&&!pid;
    const starting=pid&&!data.entries.length&&!runs.length;
    const controls=el("div","actionsRow",btn);
    const guide=el("div","queueCard",el("b","line",icon("right"),t("nextAction")),
      hint(project?.name||t("setupManual")),controls,access);
    if(starting){
      guide.classList.add("startProject");
      controls.before(startSteps(key==="startRunHint"?2:1),hint(t(key==="startRunHint"?"guideRuns":"guideCases")));
    }
    if(pid&&key==="importCases"&&ops.includes("qc_case_save")){
      controls.append(button("manualEntry",()=>{if(current()&&selectQCProject(pid))switchTab("cases")},"quiet","cases"));
    }
    guide.id="qcGuide";
    host.querySelectorAll("#qcGuide,[data-m6-queue]").forEach(node=>node.remove());
    const reviewFirst=pendingReview&&(!eligible||!pid||(!open.length&&!retest.length));
    if(reviewFirst){
      btn.classList.replace("primary","quiet");
      guide.querySelector("b").replaceChildren(icon("cases"),t("manualTesting"));
    }else{
      host.querySelectorAll(".queueCard button.primary").forEach(b=>b.classList.replace("primary","quiet"));
    }
    if(first){
      // Older desktop engines have design tools but no guided intake.
      const primary=eligible&&key==="createLocalProject"&&(caps.welcome||welcome)?btn:null;
      host.replaceChildren(welcomeCard(ops,primary,access));
    }else{
      if(!data.entries.length){
        host.replaceChildren();
        host.parentElement?.querySelector(".title")?.append(button("connectReports",addDialog,"quiet","add"));
      }
      if(reviewFirst)host.append(guide);
      else host.prepend(guide);
    }
    const parent=host.parentElement;
    let adv=parent?.querySelector("#qcAdvancedGovernance");
    if(parent&&!adv){
      adv=el("details","advancedSection",el("summary","",t("advancedGovernance")));
      adv.id="qcAdvancedGovernance";
      adv.open=!first;
      const advGrid=el("div","advancedGrid");
      advGrid.id="qcAdvancedGrid";
      adv.append(advGrid);
      parent.append(adv);
    }
    const advHost=adv?.querySelector("#qcAdvancedGrid")||host;
    // Reset the previous scope before mounting this project's approval controls.
    if(governanceProject!==pid){
      clearBusinessReview();
      governanceProject=pid;
    }
    if(pid&&(ops.includes("qc_business_review")||ops.includes("qc_business_explain"))){
      renderBusinessReviewPanel(advHost,pid,qcScope.build||"B1",project?.name||"");
    }
    renderGuidedCycleCard(advHost,project,runs,current);
    renderSyncControlCard(advHost,project,current);
    renderNetworkDecisionCard(advHost,project,current);
    if(!pid||!window.qcRunsUI?.enabled)return;
    for(const [label,list] of [["queueResumeRun",open],["queueBlockedRetest",retest]]){
      if(label===key||!list.length)continue;
      const card=el("div","queueCard",el("b","",t(label)),el("strong","",format(list.length)),hint(project.name));
      card.dataset.m6Queue="1";
      card.append(button("open",()=>{if(current())resumeAttempt(project,list[0])},"quiet","right"));
      host.append(card);
    }
  }catch(error){
    if(!current())return;
    if(!data.entries.length&&!host.querySelector("#qcGuide,.firstLaunch"))host.replaceChildren(welcomeCard(ops));
    host.append(hint(t("unavailable")));
  }
}

// Keep live status nodes visible even when the corresponding form is folded.
function governanceRow(card,glyph){
  const head=card.firstElementChild;
  const summary=el("summary","",icon(glyph),...head.childNodes);
  head.replaceWith(summary);
  const content=el("div","governanceBody",...Array.from(card.children).slice(1));
  card.append(content);
}

let governanceProject="";
const bizReviewState={projectId:"",buildId:"B1",seq:0};
function clearBusinessReview(resetControls=true){
  bizReviewState.seq++;
  bizReviewState.projectId="";
  const inp=$("qcExplainInput");if(inp)inp.value="";
  const res=$("qcExplainResult");if(res)res.replaceChildren();
  const count=$("qcGapCount");if(count)count.hidden=true;
  const gaps=$("qcBusinessGaps");if(gaps)gaps.replaceChildren();
  const hist=$("qcDecisionHistory");if(hist)hist.replaceChildren();
  const badge=$("qcBusinessScopeChip");if(badge)badge.textContent="";
  const reqInp=$("qcResolveReqInput");if(reqInp)reqInp.value="";
  const decInp=$("qcResolveDecisionInput");if(decInp)decInp.value="";
  if(!resetControls)return;
  const cycCard=$("qcGuidedCycleCard");if(cycCard)cycCard.remove();
  const syncCard=$("qcSyncControlCard");if(syncCard)syncCard.remove();
  syncControlState.status="offline_draft";
  syncControlState.payloadDigest="";
  syncControlState.candidateSha="";
  syncControlState.evidenceDigest="";
  syncControlState.disputed=0;
  syncControlState.remoteId="";
  syncControlState.preview=null;
  const netCard=$("qcNetworkDecisionCard");if(netCard)netCard.remove();
  networkDecisionState.status="disabled";
  networkDecisionState.verdict="HOLD";
  networkDecisionState.provenance="offline";
  networkDecisionState.candidateSha="";
  networkDecisionState.evidenceDigest="";
}
window.qcClearBusinessReview=()=>clearBusinessReview();

const syncControlState={
  status:"offline_draft",
  adapter:"jira",
  destination:"jira:DEMO",
  payloadDigest:"",
  candidateSha:"",
  evidenceDigest:"",
  disputed:0,
  remoteId:"",
  preview:null,
};
window.qcSyncReceiptView=function(){
  return {
    candidate_sha:syncControlState.candidateSha,
    evidence_digest:syncControlState.evidenceDigest,
    status:syncControlState.status,
    disputed:syncControlState.disputed,
  };
};
function syncStatusLabel(s){
  if(s==="approval_required")return t("syncApproval");
  if(s==="pending_lookup")return t("syncLookup");
  if(s==="conflict")return t("syncConflict");
  if(s==="confirmed_remote")return t("syncConfirmed");
  if(s==="blocked_sandbox")return t("syncBlocked");
  return t("syncDraft");
}
function renderSyncControlCard(host,project,current){
  host.querySelectorAll("#qcSyncControlCard").forEach(node=>node.remove());
  const pid=project?.project_id||"";
  const destMap={jira:"jira:DEMO",github:"github:acme/qa",gitlab:"gitlab:gl.local/team/app"};
  const card=el("details","governanceRow");
  card.id="qcSyncControlCard";
  card.dataset.projectId=pid;
  card.style.gridColumn="1 / -1";
  const statusChip=chip("", "badgeMuted");
  statusChip.id="qcSyncStatusChip";
  const withheldChip=chip(t("privateAttachments"),"badgeMuted");
  withheldChip.id="qcSyncWithheldChip";
  const head=el("div","queueHead",el("b","",t("syncHeading")),statusChip);
  const destSelect=el("select");
  destSelect.id="qcSyncDestSelect";
  destSelect.setAttribute("aria-label",t("syncDestination"));
  for(const [val,lbl] of [["jira","Jira"],["github","GitHub Issues"],["gitlab","GitLab Issues"]]){
    const opt=el("option","",lbl);opt.value=val;destSelect.append(opt);
  }
  destSelect.value=syncControlState.adapter;
  destSelect.onchange=()=>{
    syncControlState.adapter=destSelect.value;
    syncControlState.destination=destMap[destSelect.value]||destSelect.value;
    syncControlState.status="offline_draft";
    syncControlState.payloadDigest="";
    syncControlState.preview=null;
    syncControlState.disputed=0;
    syncUI();
  };
  const info=hint("");
  info.id="qcSyncCardHint";
  const previewBtn=el("button","",t("syncPreview"));
  previewBtn.id="qcSyncPreviewBtn";previewBtn.type="button";
  const approveBtn=el("button","primary",t("syncQueue"));
  approveBtn.id="qcSyncApproveBtn";approveBtn.type="button";
  const declineBtn=el("button","",t("syncDecline"));
  declineBtn.id="qcSyncDeclineBtn";declineBtn.type="button";
  const withdrawBtn=el("button","quiet",t("syncWithdraw"));
  withdrawBtn.id="qcSyncWithdrawBtn";withdrawBtn.type="button";
  const resumeBtn=el("button","quiet",t("syncResume"));
  resumeBtn.id="qcSyncResumeBtn";resumeBtn.type="button";
  const syncUI=()=>{
    statusChip.textContent=syncStatusLabel(syncControlState.status);
    statusChip.dataset.state=syncControlState.status;
    if(syncControlState.status==="blocked_sandbox"){
      info.textContent=t("syncBlockedHint");
    }else if(syncControlState.status==="pending_lookup"){
      info.textContent=t("syncLookupHint");
    }else if(syncControlState.status==="conflict"){
      info.textContent=t("syncConflictHint");
    }else if(syncControlState.status==="confirmed_remote"){
      info.textContent=`${t("syncReceipt")}: ${syncControlState.remoteId||syncControlState.destination}`;
    }else if(syncControlState.status==="approval_required"){
      info.textContent=`${t("syncPreviewReady")}: ${syncControlState.destination} (${syncControlState.payloadDigest.slice(0,12)})`;
    }else{
      info.textContent=t("syncDraftHint");
    }
    approveBtn.disabled=syncControlState.status!=="approval_required";
    declineBtn.disabled=syncControlState.status!=="approval_required";
    withdrawBtn.disabled=!["blocked_sandbox","pending_lookup","approval_required"].includes(syncControlState.status);
    resumeBtn.disabled=syncControlState.status!=="pending_lookup";
  };
  const bodyPayload=()=>({title:project?.name||"Local defect draft",project_id:pid});
  previewBtn.onclick=async()=>{
    if(!current())return;
    const res=await invokeProjectCycle({
      op:"project-connector-preview",
      adapter:syncControlState.adapter,
      operation:"create",
      destination:syncControlState.destination,
      account:"qa-bot",
      payload:bodyPayload(),
    });
    if(!current())return;
    if(!res||res.ok===false)return toast(t("previewUnavailable"),true);
    syncControlState.preview=bodyPayload();
    syncControlState.payloadDigest=String(res.payload_digest||"");
    syncControlState.candidateSha=String(res.candidate_sha||"");
    syncControlState.evidenceDigest=String(res.evidence_digest||"");
    syncControlState.disputed=0;
    syncControlState.status="approval_required";
    syncUI();
  };
  approveBtn.onclick=async()=>{
    if(!current()||syncControlState.status!=="approval_required")return;
    const res=await invokeProjectCycle({
      op:"project-connector-dispatch",
      adapter:syncControlState.adapter,
      operation:"create",
      destination:syncControlState.destination,
      account:"qa-bot",
      confirmed:true,
      payload_digest:syncControlState.payloadDigest,
      payload:syncControlState.preview||bodyPayload(),
    });
    if(!current()||!res)return;
    syncControlState.status=String(res.status||"blocked_sandbox");
    syncControlState.remoteId=String(res.remote_id||"");
    syncControlState.candidateSha=String(res.candidate_sha||syncControlState.candidateSha);
    syncControlState.evidenceDigest=String(res.evidence_digest||syncControlState.evidenceDigest);
    syncControlState.disputed=syncControlState.status==="conflict"?1:0;
    syncUI();
  };
  declineBtn.onclick=()=>{
    if(!current())return;
    syncControlState.status="offline_draft";
    syncControlState.payloadDigest="";
    syncControlState.preview=null;
    syncControlState.disputed=0;
    syncUI();
  };
  withdrawBtn.onclick=async()=>{
    if(!current())return;
    await invokeProjectCycle({
      op:"project-connector-withdraw",
      payload_digest:syncControlState.payloadDigest,
    });
    if(!current())return;
    syncControlState.status="offline_draft";
    syncControlState.payloadDigest="";
    syncControlState.preview=null;
    syncControlState.disputed=0;
    syncUI();
  };
  resumeBtn.onclick=async()=>{
    if(!current()||syncControlState.status!=="pending_lookup")return;
    const res=await invokeProjectCycle({
      op:"project-connector-status",
      payload_digest:syncControlState.payloadDigest,
    });
    if(!current()||!res)return;
    syncControlState.status=String(res.status||"pending_lookup");
    syncControlState.remoteId=String(res.remote_id||syncControlState.remoteId);
    syncControlState.disputed=syncControlState.status==="conflict"?1:0;
    syncUI();
  };
  const controls=el("div","line actionsRow",destSelect,previewBtn,approveBtn,declineBtn,resumeBtn,withdrawBtn);
  card.append(head,el("div","line",withheldChip),info,controls);
  syncUI();
  governanceRow(card,"link");
  host.append(card);
}

const networkDecisionState={
  status:"disabled",
  verdict:"HOLD",
  provenance:"offline",
  candidateSha:"",
  evidenceDigest:"",
};
window.qcNetworkDecisionView=function(){
  return {
    candidate_sha:networkDecisionState.candidateSha,
    evidence_digest:networkDecisionState.evidenceDigest,
    status:networkDecisionState.status,
    verdict:networkDecisionState.verdict,
  };
};
function networkStatusLabel(s){
  if(s==="pending")return t("sharePending");
  if(s==="approved")return t("shareApproved");
  if(s==="revoked")return t("shareRevoked");
  return t("shareDisabled");
}
function renderNetworkDecisionCard(host,project,current){
  host.querySelectorAll("#qcNetworkDecisionCard").forEach(node=>node.remove());
  const pid=project?.project_id||"";
  const card=el("details","governanceRow");
  card.id="qcNetworkDecisionCard";
  card.dataset.projectId=pid;
  card.style.gridColumn="1 / -1";
  const statusChip=chip("","badgeMuted");
  statusChip.id="qcNetworkStatusChip";
  const provChip=chip("","badgeMuted");
  provChip.id="qcNetworkProvenanceChip";
  const head=el("div","queueHead",el("b","",t("shareHeading")),statusChip);
  const info=hint("");
  info.id="qcNetworkDecisionHint";
  const previewBtn=el("button","",t("sharePreview"));
  previewBtn.id="qcNetworkPreviewBtn";previewBtn.type="button";
  const withdrawBtn=el("button","quiet",t("shareWithdraw"));
  withdrawBtn.id="qcNetworkWithdrawBtn";withdrawBtn.type="button";
  const disableBtn=el("button","quiet",t("shareDisable"));
  disableBtn.id="qcNetworkDisableBtn";disableBtn.type="button";
  const syncNetUI=()=>{
    statusChip.textContent=networkStatusLabel(networkDecisionState.status);
    statusChip.dataset.state=networkDecisionState.status;
    const source=networkDecisionState.provenance||"offline";
    const originLabel=source==="offline"?t("localOffline"):source==="local_synthetic"?t("localPreview"):source;
    const verdict=networkDecisionState.verdict;
    const decision=verdict==="HOLD"?t("shareOnHold"):verdict==="ALLOW"?t("shareAllowed"):verdict;
    provChip.textContent=`${t("shareOrigin")}: ${originLabel} · ${decision}`;
    if(networkDecisionState.status==="approved"&&networkDecisionState.verdict==="ALLOW"){
      info.textContent=t("shareApprovedHint");
    }else if(networkDecisionState.status==="revoked"){
      info.textContent=t("shareRevokedHint");
    }else if(networkDecisionState.status==="pending"){
      info.textContent=t("sharePendingHint");
    }else{
      info.textContent=t("shareDisabledHint");
    }
    withdrawBtn.disabled=!["pending","approved"].includes(networkDecisionState.status);
    disableBtn.disabled=networkDecisionState.status==="disabled";
  };
  previewBtn.onclick=async()=>{
    if(!current())return;
    const res=await invokeProjectCycle({op:"project-network-review",project_id:pid});
    if(!current())return;
    if(!res||res.ok===false)return toast(t("previewUnavailable"),true);
    networkDecisionState.status=String(res.status||"pending");
    networkDecisionState.verdict=String(res.verdict||"HOLD");
    networkDecisionState.candidateSha=String(res.candidate_sha||"");
    networkDecisionState.evidenceDigest=String(res.evidence_digest||"");
    networkDecisionState.provenance=String(res.metadata?.provenance||"offline");
    syncNetUI();
  };
  withdrawBtn.onclick=async()=>{
    if(!current())return;
    const res=await invokeProjectCycle({op:"project-network-withdraw",project_id:pid,grant_kind:"network",confirmed:true});
    if(!current()||!res)return;
    networkDecisionState.status=String(res.status||"revoked");
    networkDecisionState.verdict=String(res.verdict||networkDecisionState.verdict);
    syncNetUI();
  };
  disableBtn.onclick=async()=>{
    if(!current())return;
    const res=await invokeProjectCycle({op:"project-network-disable",project_id:pid});
    if(!current()||!res)return;
    networkDecisionState.status=String(res.status||"disabled");
    networkDecisionState.verdict="HOLD";
    syncNetUI();
  };
  const controls=el("div","line actionsRow",previewBtn,withdrawBtn,disableBtn);
  card.append(head,el("div","line",provChip),info,controls);
  syncNetUI();
  governanceRow(card,"shield");
  host.append(card);
}

function ensureStatusAnnouncer(){
  let node=$("qcStatusAnnouncer");
  if(!node){
    node=el("div","");
    node.id="qcStatusAnnouncer";
    node.setAttribute("role","status");
    node.setAttribute("aria-live","polite");
    node.setAttribute("aria-atomic","true");
    node.style.cssText="position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap;";
    document.body.append(node);
  }
  const modal=$("modal");
  if(modal&&!modal.dataset.qcFocusBound){
    modal.dataset.qcFocusBound="1";
    modal.addEventListener("close",()=>{
      const trigger=window.__qcLastModalTrigger;
      window.__qcLastModalTrigger=null;
      if(trigger&&trigger.isConnected&&typeof trigger.focus==="function"){
        trigger.focus();
      }
    });
  }
  return node;
}
window.qcAnnounceStatus=function(message){
  const node=ensureStatusAnnouncer();
  node.textContent=String(message||"");
};
window.qcUsabilityTrialView=function(){
  return {
    candidate_sha:"",
    evidence_digest:"",
    status:"pending_field_observation",
    independent:0,
  };
};
function renderOfflineHelpBar(){
  ensureStatusAnnouncer();
  const btn=$("qcOfflineHelpBtn");
  const panel=$("qcOfflineHelpPanel");
  if(!btn||!panel)return;
  const topics={dashboard:"guideDashboard",projects:"guideProjects",results:"guideResults",
    cases:"guideCases",runs:"guideRuns",chat:"guideChat",
    skills:"guideSkills",reports:"guideReports",review:"guideReview"};
  const title=({cases:"testManagement",projects:"projectsAndSources",runs:"manualTesting"})[active]||active;
  panel.replaceChildren(el("strong","line",icon("help"),t(title)),hint(t(topics[active]||"guideDashboard")),
    ...(["dashboard","runs","reports"].includes(active)?[hint(t("guideRecovery"))]:[]),
    el("small","",t("guideKeys")));
  if(btn.dataset.qcHelpBound)return;
  btn.dataset.qcHelpBound="1";
  const setOpen=open=>{
    panel.hidden=!open;
    btn.setAttribute("aria-expanded",open?"true":"false");
    window.qcAnnounceStatus(open?t("helpOpened"):t("helpClosed"));
  };
  btn.onclick=()=>setOpen(panel.hidden);
  document.addEventListener("pointerdown",event=>{
    if(!panel.hidden&&!btn.contains(event.target)&&!panel.contains(event.target))setOpen(false);
  });
  document.addEventListener("keydown",ev=>{
    if(ev.isComposing||ev.keyCode===229)return;
    if(ev.key==="Escape"&&!panel.hidden&&!$("modal")?.open){
      ev.preventDefault();
      setOpen(false);
      btn.focus();
    }
  });
}

function guidedCycleStorageKey(pid){return pid?`synapse.guidedCycle.${pid}`:"";}
function readGuidedCycleDraft(pid){
  const key=guidedCycleStorageKey(pid);
  if(!key)return {};
  try{
    const raw=localStorage.getItem(key);
    const parsed=raw?JSON.parse(raw):{};
    return parsed&&typeof parsed==="object"?parsed:{};
  }catch(_){return {};}
}
function writeGuidedCycleDraft(pid,patch){
  const key=guidedCycleStorageKey(pid);
  if(!key)return false;
  try{
    const next={...readGuidedCycleDraft(pid),...patch};
    localStorage.setItem(key,JSON.stringify(next));
    return true;
  }catch(error){
    if(error.name!=="QuotaExceededError"&&error.name!=="SecurityError")throw error;
    return false;
  }
}
async function invokeProjectCycle(payload){
  const fn=window.__TAURI__?.core?.invoke;
  if(typeof fn!=="function")return null;
  try{return await fn("project_run",{input:payload});}
  catch(_){return null;}
}
function renderGuidedCycleCard(host,project,runs,current){
  host.querySelectorAll("#qcGuidedCycleCard").forEach(node=>node.remove());
  const pid=project?.project_id||"";
  const retainedCount=(runs||[]).reduce((sum,r)=>sum+(r.attempts||[]).reduce((a,t)=>a+(t.evidence?.length||0),0),0);
  const saved=readGuidedCycleDraft(pid);
  const state={
    status:saved.status||"manual_ready",
    stage:saved.stage||"plan",
    cycleId:saved.cycleId||("cyc_"+(pid||"local")),
    preview:typeof saved.preview==="string"?saved.preview:"",
  };
  const card=el("details","governanceRow");
  card.id="qcGuidedCycleCard";
  card.dataset.projectId=pid;
  card.style.gridColumn="1 / -1";
  const statusChip=chip("", "badgeMuted");
  statusChip.id="qcCycleStatusChip";
  const nextChip=chip("", "badgeMuted");
  nextChip.id="qcCycleNextStep";
  const evChip=chip(`${t("retainedEvidence")}: ${retainedCount}`,"badgeMuted");
  evChip.id="qcCycleEvidenceCount";
  const head=el("div","queueHead",el("b","",t("cycleHeading")),statusChip);
  const goal=hint(`${t("cycleGoal")}: ${project?.name||t("cycleManual")}`);
  const meta=el("div","line",nextChip,evChip);
  const recovery=hint(t("cycleRecovery"));
  recovery.id="qcCycleRecoveryBanner";
  recovery.style.display="none";
  const previewInput=Object.assign(el("textarea"),{
    id:"qcCyclePreviewInput",
    rows:2,
    maxLength:4000,
    value:state.preview,
    placeholder:t("cyclePreview"),
  });
  previewInput.style.width="100%";
  previewInput.style.boxSizing="border-box";
  const saveError=hint(t("cycleSaveError"));
  saveError.id="qcCycleSaveError";
  saveError.setAttribute("role","status");
  saveError.hidden=true;
  const persist=patch=>{saveError.hidden=writeGuidedCycleDraft(pid,patch)};
  previewInput.oninput=()=>{
    state.preview=previewInput.value;
    persist({preview:state.preview});
  };
  const statusLabel=s=>{
    if(s==="escalated_to_human")return t("cycleStatusEscalated");
    if(s==="blocked")return t("markBlocked");
    if(s==="uncertain_effect")return t("cycleStatusUncertain");
    if(s==="interrupted")return t("cycleStatusInterrupted");
    if(s==="paused")return t("cycleStatusPaused");
    if(s==="running")return t("cycleStatusRunning");
    return t("cycleStatusOfflineReady");
  };
  const approveBtn=el("button","primary",t("cycleApprove"));
  approveBtn.id="qcCycleApproveBtn";
  approveBtn.type="button";
  const declineBtn=el("button","",t("cycleDecline"));
  declineBtn.id="qcCycleDeclineBtn";
  declineBtn.type="button";
  const escalateBtn=el("button","quiet",t("cycleEscalate"));
  escalateBtn.id="qcCycleEscalateBtn";
  escalateBtn.type="button";
  const syncUI=()=>{
    if(["uncertain_effect","blocked"].includes(state.status))card.open=true;
    statusChip.dataset.state=state.status;
    statusChip.textContent=statusLabel(state.status);
    const stages={plan:"cycleStagePlan",execute:"cycleStageExecute",review:"cycleStageReview",evaluate_gate:"cycleStageGate"};
    const stage=Object.hasOwn(stages,state.stage)?t(stages[state.stage]):state.stage;
    nextChip.textContent=`${t("cycleNext")}: ${stage}`;
    const showRecovery=["interrupted","paused","uncertain_effect"].includes(state.status);
    recovery.style.display=showRecovery?"":"none";
    escalateBtn.style.display=["uncertain_effect","blocked","interrupted"].includes(state.status)?"":"none";
  };
  approveBtn.onclick=async()=>{
    if(!current())return;
    const res=await invokeProjectCycle({
      op:"project-cycle-resume",
      cycle_id:state.cycleId,
      request_id:`ui-${pid}-${Date.now()}`,
    });
    if(!current())return;
    if(!res?.ok)return toast(t("cycleUnavailable"),true);
    state.status=String(res.status||state.status);
    state.stage=String(res.stage||state.stage);
    persist({status:state.status,stage:state.stage,preview:previewInput.value});
    syncUI();
  };
  declineBtn.onclick=()=>{
    if(!current())return;
    state.status="paused";
    persist({status:state.status,stage:state.stage,preview:previewInput.value});
    syncUI();
  };
  escalateBtn.onclick=()=>{
    if(!current())return;
    state.status="escalated_to_human";
    persist({status:state.status,stage:state.stage,preview:previewInput.value});
    syncUI();
  };
  const actions=el("div","line actionsRow",approveBtn,declineBtn,escalateBtn);
  card.append(head,goal,meta,recovery,previewInput,saveError,actions);
  syncUI();
  governanceRow(card,"runs");
  host.append(card);
  if(pid){
    invokeProjectCycle({op:"project-cycle-status",cycle_id:state.cycleId}).then(remote=>{
      if(!current()||!remote||!remote.ok)return;
      state.status=String(remote.status||state.status);
      state.stage=String(remote.stage||state.stage);
      state.cycleId=String(remote.cycle_id||state.cycleId);
      syncUI();
    });
  }
}

async function refreshBusinessReview(projectId,buildId="B1",fallbackName=""){
  const panel=$("qcBusinessReview");
  if(!panel)return;
  clearBusinessReview(governanceProject!==projectId);
  const seq=bizReviewState.seq;
  bizReviewState.projectId=projectId||"";
  bizReviewState.buildId=buildId||"B1";
  const bizScopeLabel=pid=>{
    const list=window.qcCasesState?.projects||[];
    const hit=list.find(p=>p.project_id===pid);
    if(!hit)return fallbackName||pid.slice(-6);
    const dup=list.filter(p=>p.name===hit.name).length>1;
    return dup?`${hit.name} #${pid.slice(-5)}`:hit.name;
  };
  const badge=$("qcBusinessScopeChip");
  if(badge)badge.textContent=projectId?`${bizScopeLabel(projectId)} · ${bizReviewState.buildId}`:"";
  if(!projectId)return;
  const ops=window.qcCasesState?.caps?.enabled_ops||[];
  if(!ops.includes("qc_business_review"))return;
  try{
    const data=await invoke({op:"qc_business_review",project_id:projectId,build_id:bizReviewState.buildId,action:"list"});
    if(seq!==bizReviewState.seq||bizReviewState.projectId!==projectId||!panel.isConnected)return;
    renderBusinessReviewData(data);
  }catch(_){
    if(seq===bizReviewState.seq&&panel.isConnected){
      $("qcBusinessGaps")?.replaceChildren(hint(t("unavailable")));
      const count=$("qcGapCount");
      if(count){count.hidden=false;count.textContent=t("unavailable");}
    }
  }
}
window.qcRefreshBusinessReview=refreshBusinessReview;

function renderBusinessReviewData(data){
  const kindLabels={
    missing_case:"gapMissingCase",missing_role:"gapRole",unknown_requirement:"gapUnknown",
    requirement_conflict:"gapRequirementConflict",evidence_outcome_conflict:"gapEvidence",
    revoked_role_effect:"gapRevoked",visibility_effect_mismatch:"gapVisibility",
  };
  const fmtKind=k=>Object.hasOwn(kindLabels,k)?t(kindLabels[k]):k||t("pendingReview");
  const stageLabels={before_revoke:"roleBeforeRevoke",after_revoke:"roleAfterRevoke"};
  const gapsBox=$("qcBusinessGaps");
  const histBox=$("qcDecisionHistory");
  if(gapsBox){
    const items=[];
    const gaps=Array.isArray(data.gaps)?data.gaps:[];
    const contradictions=Array.isArray(data.contradictions)?data.contradictions:[];
    const unlinked=[];
    for(const g of gaps){
      if(g.kind==="missing_case"&&g.requirement_id&&!g.case_id&&(!g.detail||g.detail==="No linked case")){
        unlinked.push(g.requirement_id);
        continue;
      }
      const detail=g.detail;
      const roles=Array.isArray(g.missing_roles)?g.missing_roles.join(", "):"";
      const row=el("div","line",chip(fmtKind(g.kind),"badgeMuted"),el("code","",g.requirement_id||""),el("span","",detail||roles||g.case_id||""));
      if(g.case_id){
        row.append(button("open",()=>{
          if(window.qcRunDirty?.()||window.qcCasesState?.dirty)return toast(t("discardEdits"),true);
          if(window.qcCasesState)window.qcCasesState.selectedCaseId=g.case_id;
          switchTab("cases");
        },"quiet","right"));
      }
      items.push(row);
    }
    if(unlinked.length){
      const ids=unlinked.sort((a,b)=>String(a).localeCompare(String(b),locale(),{numeric:true}));
      items.unshift(el("div","line",chip(t("gapMissingCase"),"badgeMuted"),...ids.map(id=>el("code","",id))));
    }
    for(const c of contradictions){
      const stage=Object.hasOwn(stageLabels,c.stage)?t(stageLabels[c.stage]):c.stage;
      const detail=c.doc_version?t("version")+" "+c.doc_version:c.build_id?t("buildLabel")+" "+c.build_id:stage;
      items.push(el("div","line",chip(fmtKind(c.kind),"fail"),el("code","",c.requirement_id||c.role||""),el("span","",detail||"")));
    }
    const count=$("qcGapCount");
    if(count){
      count.hidden=!items.length;
      count.textContent=t("pendingReview")+" · "+format(gaps.length+contradictions.length);
    }
    gapsBox.replaceChildren(...(items.length?items:[hint(t("noReviewGaps"))]));
  }
  if(histBox){
    const rows=(data.decisions||[]).map(d=>el("div","line",
      chip(d.requirement_id||"","badgeMuted"),
      el("span","decisionText",d.decision||""),
      el("span","muted",d.reviewer==="local-reviewer"?t("reviewerLocal"):d.reviewer||"")
    ));
    histBox.replaceChildren(...(rows.length?rows:[hint(t("noDecisions"))]));
  }
}

function renderBusinessReviewPanel(parent,projectId,buildId,fallbackName=""){
  if(!parent)return;
  parent.querySelectorAll("#qcBusinessReview").forEach(n=>n.remove());
  const ops=window.qcCasesState?.caps?.enabled_ops||[];
  const list=window.qcCasesState?.projects||[];
  const hit=list.find(p=>p.project_id===projectId);
  const dup=hit&&list.filter(p=>p.name===hit.name).length>1;
  const projLabel=hit?(dup?`${hit.name} #${projectId.slice(-5)}`:hit.name):(fallbackName||projectId.slice(-6));
  const scopeChip=chip(`${projLabel} · ${buildId}`,"badgeMuted");
  scopeChip.id="qcBusinessScopeChip";
  const gapsBox=el("div","info");gapsBox.id="qcBusinessGaps";
  const histBox=el("div","info");histBox.id="qcDecisionHistory";
  const reqInput=input("text",{maxLength:80,placeholder:t("requirementId"),required:false});
  reqInput.id="qcResolveReqInput";
  const decInput=input("text",{maxLength:300,placeholder:t("businessDecisionPlaceholder"),required:false});
  decInput.id="qcResolveDecisionInput";
  const resolveBtn=button("saveDecision",async()=>{
    const pid=bizReviewState.projectId;
    const reqId=reqInput.value.trim();
    const dec=decInput.value.trim();
    if(!pid||!reqId||!dec)return;
    const seq=bizReviewState.seq;
    try{
      const updated=await invoke({
        op:"qc_business_review",project_id:pid,build_id:bizReviewState.buildId,
        action:"resolve",requirement_id:reqId,decision:dec,reviewer:"local-reviewer",note:"",
      });
      if(seq!==bizReviewState.seq||bizReviewState.projectId!==pid)return;
      decInput.value="";
      renderBusinessReviewData(updated);
      toast(t("saved"));
    }catch(_){toast(t("unavailable"),true);}
  },"","save");
  resolveBtn.id="qcResolveBtn";
  resolveBtn.disabled=!ops.includes("qc_business_review");

  const explainInput=input("text",{maxLength:400,placeholder:t("businessQuestionPlaceholder"),required:false});
  explainInput.id="qcExplainInput";
  const explainResult=el("div","info");explainResult.id="qcExplainResult";
  const explainBtn=button("lookupRequirement",async()=>{
    const pid=bizReviewState.projectId;
    const q=explainInput.value.trim();
    if(!pid||!q)return;
    const seq=bizReviewState.seq;
    try{
      const ans=await invoke({op:"qc_business_explain",project_id:pid,question:q,build_id:bizReviewState.buildId,allow_ai:false});
      if(seq!==bizReviewState.seq||bizReviewState.projectId!==pid)return;
      const conflict=ans.status==="needs_clarification";
      const statusChip=ans.abstained?chip(t(conflict?"lookupConflict":"lookupMissing"),"fail"):chip(t("lookupFound"));
      const answer=ans.abstained?t(conflict?"lookupConflictHint":"lookupMissingHint"):ans.answer;
      const cites=(ans.citations||[]).map(c=>chip(`${c.doc_id}@${c.doc_version} ${c.source_anchor}`,"badgeMuted"));
      const nodes=[el("div","badgeRow",statusChip,...cites),el("p","",answer||"")];
      if((ans.refused_instructions||[]).length){
        nodes.push(chip(t("refusedDirective"),"fail"));
      }
      explainResult.replaceChildren(...nodes);
    }catch(_){toast(t("unavailable"),true);}
  },"quiet","search");
  explainBtn.id="qcExplainBtn";
  explainBtn.disabled=!ops.includes("qc_business_explain");

  const count=el("span","chip fail");
  count.id="qcGapCount";count.hidden=true;
  const panel=el("details","governanceRow",
    el("div","between",el("b","",t("businessReviewTitle")),count,scopeChip),
    gapsBox,
    el("div","line",reqInput,decInput,resolveBtn),
    histBox,
    el("div","line",explainInput,explainBtn),
    explainResult
  );
  panel.id="qcBusinessReview";
  governanceRow(panel,"review");
  parent.append(panel);
  refreshBusinessReview(projectId,buildId,fallbackName);
}

function renderDashboard(){
  if(!data.entries.length){
    const ops=window.qcCasesState?.caps?.enabled_ops||[];
    const local=el("div","queueGrid");
    const title=el("div","title",el("h1","",t("workQueue")));
    if(!ops.length&&!window.qcRunsUI?.enabled)local.append(welcomeCard(ops));
    else local.append(hint(t("loading")));
    $("dashboard").replaceChildren(title,local);
    populateManualQueue(local);
    return;
  }
  const ids=[...new Set(data.entries.map(e=>e.scope))];
  const scopeSelect=el("select");scopeSelect.id="globalScopeSelect";
  scopeSelect.setAttribute("aria-label",t("activeProject"));
  options(scopeSelect,[[0,t("allProjects")],...ids.map(id=>[id,project(id)])],resultScope);
  scopeSelect.onchange=()=>{
    const next=Number(scopeSelect.value);
    scopeSelect.value=resultScope;
    selectScope(next,"dashboard");
  };
  const scopeBar=el("div","",scopeSelect);scopeBar.id="globalScope";
  const subsetPending=resultScope?(filter==="pending"&&scope===resultScope?page.matches:data.recent.filter(r=>r.source===resultScope&&r.label==="pending").length):page.pending;
  const scopeNote=el("div","scopeNote",
    resultScope?chip(t("selectedSubset")+": "+project(resultScope)+" · "+format(subsetPending)+" "+t("pending").toLowerCase()):null,
    chip(t("globalTotal")+": "+format(data.observations)+" · "+format(page.pending)+" "+t("pending").toLowerCase(),"badgeMuted"));
  const openReview=()=>{
    switchTab("review");
    // Preserve unfinished classifications. Otherwise show the pending items for this scope.
    if(!subsetPending||draft||busy)return;
    if(filter!=="pending"||scope!==resultScope){
      $("scope").value=String(resultScope);
      $("filter").value="pending";
      changePage();
    }else if($("query").value){
      $("query").value="";
      renderQueue();
    }
  };
  const queueGrid=el("div","queueGrid",
    queueCard("queuePendingReview",format(subsetPending),subsetPending?"reviewProgress":"noPendingReviews","startReview",openReview,true,subsetPending===0));
  populateManualQueue(queueGrid,subsetPending>0);
  const recent=data.recent.slice(0,5);
  const progress=Object.assign(el("progress"),{max:page.total||1,value:page.classified});
  progress.setAttribute("aria-label",t("reviewProgress"));
  const side=el("div","sidecards",
    el("div","card panel",el("h3","",t("reviewProgress")),
      el("strong","",format(page.classified)+" / "+format(page.total)),progress,
      hint(format(page.pending)+" "+t("pending").toLowerCase())),
    el("details","card quickLinks",el("summary","",t("toolsAssistant")),
      ...["chat","skills"].map(tab=>button(tab,()=>switchTab(tab),"shortcut",tab))));
  const latest=table(["project","code","status","duration"],recent.map(r=>[truncate(project(r.source)),
    el("code","",r.token),chip(t(r.outcome),["fail","error"].includes(r.outcome)?"fail":r.outcome==="pass"?"pass":"badgeMuted"),ms(r.duration)]),"emptyResults");
  const titleBar=el("div","between",el("h3","",t("latestTests")),button("view",()=>switchTab("results"),"quiet","right"));
  $("dashboard").replaceChildren(
    el("div","title",el("h1","",t("workQueue")),el("div","line",scopeBar,button("add",addDialog,"","add"))),
    scopeNote,
    queueGrid,
    el("div",recent.length?"overview":"overview compactOverview",el("div",recent.length?"feed":"feed compactFeed",titleBar,latest),side));
}

function sanitizeClientPreview(text){
  return String(text||"")
    .replace(/\b(?:ghp_[A-Za-z0-9]{10,}|sk-[A-Za-z0-9_-]{10,}|eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)\b/g,"[REDACTED]")
    .replace(/(?:password|passwd|api[_-]?key|token|secret)\s*[:=]\s*[^\s,;]+/gi,"[REDACTED_SECRET]")
    .replace(/\/(?:Users|home)\/[^\s,;]+/g,"[REDACTED_PATH]");
}
window.openContextualProposal=function(taskKind,record){
  const dest=chatState.source?providerName(chatState.source):t("noProvider");
  const safe=sanitizeClientPreview(JSON.stringify(record||{},null,2)).slice(0,4000);
  const editor=Object.assign(el("textarea"),{
    rows:7,
    maxLength:8000,
    value:`Task: ${taskKind}\n<untrusted_data>\n${safe}\n</untrusted_data>`,
  });
  editor.setAttribute("aria-label",t("shareTitle"));
  dialog(
    t("assistantTitle"),
    [
      el("div","badgeRow",chip(t("assistantGuidanceOnly"),"badgeMuted"),chip(`${t("backend")}: ${dest}`)),
      hint(t("assistantPrivacyNote")),
      hint(t("assistantDraftReview")),
      editor,
    ],
    "addDraft",
    ()=>{
      chatState.draft=[chatState.draft,editor.value].filter(Boolean).join("\n\n");
      $("modal").close();
      switchTab("chat");
    },
    true
  );
};

function previewDraft(row){
  const summary=[t("diagnose"),t("duration")+" · "+ms(Number.isFinite(row.duration)?row.duration:null),
    t("occurrences")+" · "+format(Number(row.occurrences)||0),
    ["pass","fail","error"].includes(row.retry)?t("retry")+" · "+t(row.retry):t("noRetry")].join("\n");
  dialog(t("shareTitle"),[hint(t("shareHint")),el("pre","",summary)],"addDraft",()=>{
    if(chatState.draft.length+summary.length+2>16000){$("formError").textContent=t("invalid");return}
    chatState.draft=[chatState.draft,summary].filter(Boolean).join("\n\n");
    $("modal").close();switchTab("chat");
  });
}

const chatState={draft:"",log:[],source:"",model:"",effort:"",fast:false};
let chosen=new Set();
const providers=new Map();
const skillName=s=>skillTitle(s.id);
const skillSummary=s=>(language==="vi"&&VI["skillBenefit_"+s.id.replaceAll("-","_")])||s.summary||s.id;
function skillDomain(s){
  const key="domain_"+(s.domain||"").replace(/^\d+-/,"").replaceAll("-","_");
  return EN[key]?t(key):t("skillExtra");
}
chatState.skills=[];
function applySkills(){
  chatState.skills=[...chosen];
  switchTab("chat");
}
function refreshProviders(){
  if(running)return;
  showStudio(active,true);
}
let escapeTime=-1000;
document.addEventListener("keydown",event=>{
  if(event.isComposing||event.keyCode===229)return;
  if(!running||event.key!=="Escape"||event.repeat)return;
  const now=performance.now();
  if(now-escapeTime<600){stopActiveRun();escapeTime=-1000}
  else{escapeTime=now;toast(t("stopHint"))}
},true);
let catalogReadAt=0;
let catalog, loading, running="", cursor=0, skillFilter="", emptyPolls=0;
const names={agy_cli:"Antigravity",codex_cli:"Codex",claude_cli:"Claude Code",gemini_cli:"Gemini CLI",ollama_local:"Ollama"};
let paused=false,lastRunError=false,activeRunSeq=0,stopInFlight=false;
let lastRunMetrics={ttfa_ms:null,plan_ms:null,first_action_ms:null,verify_ms:null,ipc_ms:null,total_ms:null,step_ms:null,phase:"",provider_used:"",action_mode:"",waiting_reason:"",outcome:"",resume_available:false};
const terminalRunSeqs=new Set();
let lastRunSeq=0;
function formatElapsedSec(started){
  return (Math.max(0,performance.now()-started)/1000).toFixed(1)+" s";
}
async function stopActiveRun(){
  if(stopInFlight)return;
  stopInFlight=true;
  try{await studio("stop")}
  catch(err){reportError(err)}
  finally{stopInFlight=false}
}
const providerName=id=>names[id]||t(id==="auto"?"automatic":"direct");
const reportError=err=>{
  return toast(t(["busy","denied","unavailable","stale","invalid"].includes(err?.code)?err.code:"failedRun"),true);
};
async function studio(op,body={},flags={}){
  if(!["catalog","models","events","chat","stop","new-chat"].includes(op)){
    throw Object.assign(Error(t("denied")),{code:"denied"});
  }
  const result=await window.__TAURI__.core.invoke("studio",{input:{...flags,op,body}});
  if(result.error)throw Object.assign(Error(t("failedRun")),{code:result.error,detail:result.message||""});
  return result;
}

async function showStudio(tab,force=false){
  if(force||(catalog&&!running&&Date.now()-catalogReadAt>30000)){
    providers.clear();catalog=null;loading=null;
  }
  if(!catalog){
    $(tab).replaceChildren(el("div","empty",el("span","spinner"),t("updating")));
    try{
      loading??=studio("catalog",force?{force:true}:{});
      catalog=await loading;
      catalogReadAt=Date.now();
      catalog.skills=catalog.skills.filter(skill=>skill.id!=="cu-live");
      if(!catalog.sources.some(s=>s.installed&&s.id===chatState.source))chatState.source=catalog.sources.find(s=>s.installed&&s.id==="codex_cli")?.id||
        catalog.sources.find(s=>s.installed&&s.id!=="deterministic_only")?.id||"";
    }catch(err){
      loading=null;
      $(tab).replaceChildren(el("div","empty",t("failedRun"),button("refresh",()=>showStudio(tab))));
      return;
    }
  }
  if(active!==tab)return;
  if(tab==="skills")renderSkills();
  else if(tab==="chat")renderComposer();
}
const CORE_SKILL_IDS=new Set(["manual","manual-qa-and-rtm-bridge","rbt-manual-testing","review-spec","e2e-testing-patterns","playwright-live-interaction","clean-pom-crafter","api-spec-to-e2e-matrix","failure-autopsy-and-healing","systematic-debugging","backend-load-and-stress-patterns","security-dast-sentinel"]);
let skillCategory="all", skillScope="all";
function renderSkills(){
  const field=input("search",{value:skillFilter,placeholder:t("findSkill"),required:false});
  field.setAttribute("aria-label",t("findSkill"));
  const grid=el("div","skillList scroll"), count=chip("");
  const limitHint=hint(t("skillLimitReached"));
  limitHint.id="skillLimitHint";
  limitHint.hidden=true;
  const cats=[["manual","skillsCatManual"],["web","skillsCatWeb"],["api","skillsCatApi"],["perfsec","skillsCatPerfSec"]];
  const matchesCat=(s,cat)=>{
    if(cat==="all")return true;
    const d=(s.domain+" "+s.id).toLowerCase();
    if(cat==="manual")return d.includes("manual")||d.includes("test-design")||d.includes("spec")||d.includes("gherkin");
    if(cat==="web")return d.includes("web")||d.includes("playwright")||d.includes("pom")||d.includes("e2e")||d.includes("browser");
    if(cat==="api")return d.includes("api")||d.includes("contract")||d.includes("graphql")||d.includes("grpc");
    return d.includes("perf")||d.includes("load")||d.includes("security")||d.includes("dast")||d.includes("chaos");
  };
  const filterRow=el("div","skillFilterRow");
  const update=()=>{
    count.textContent=t("selected")+" "+chosen.size+"/4";
    limitHint.hidden=chosen.size<4;
    for(const b of grid.querySelectorAll("button.skill")){
      b.setAttribute("aria-pressed",String(chosen.has(b.dataset.skill)));
      b.disabled=chosen.size>=4&&!chosen.has(b.dataset.skill);
    }
    for(const b of filterRow.querySelectorAll("button[data-cat]")){
      b.setAttribute("aria-pressed",String(b.dataset.cat===skillCategory));
    }
    for(const b of filterRow.querySelectorAll("button[data-scope]")){
      b.setAttribute("aria-pressed",String(b.dataset.scope===skillScope));
    }
  };
  const populate=()=>{
    skillFilter=field.value;
    const kw=skillFilter.trim().toLowerCase();
    const matches=catalog.skills.filter(s=>{
      if(skillScope==="core"&&!kw&&!CORE_SKILL_IDS.has(s.id))return false;
      if(!matchesCat(s,skillCategory))return false;
      return !kw||[s.id,s.domain,s.summary,skillName(s),skillDomain(s),skillSummary(s)].join(" ").toLowerCase().includes(kw);
    });
    grid.replaceChildren(...matches.map(s=>{
      const title=skillName(s);
      const b=button("",()=>{
        if(chosen.has(s.id))chosen.delete(s.id);
        else if(chosen.size<4)chosen.add(s.id);
        update();
      },"skill");
      b.dataset.skill=s.id;
      b.append(
        el("small","line",icon("skills"),skillDomain(s)),
        el("strong","",title),
        el("span","",skillSummary(s))
      );
      if(title!==s.id&&s.summary){
        b.title=s.id;
        if(kw&&s.id.toLowerCase().includes(kw))b.append(el("code","skillId",s.id));
      }
      return b;
    }));
    update();
    if(!matches.length){
      const clearBtn=button("clearSearch",()=>{field.value="";skillCategory="all";skillScope="all";populate();field.focus();},"quiet");
      clearBtn.id="clearSkillSearch";
      grid.append(el("div","empty",hint(t("emptySkills")),clearBtn));
    }
  };
  const scopeCore=button("skillsCoreTab",()=>{skillScope="core";populate();},"quiet");scopeCore.dataset.scope="core";
  const scopeAll=button("skillsAllTab",()=>{skillScope="all";populate();},"quiet");scopeAll.dataset.scope="all";
  filterRow.append(scopeCore,scopeAll,el("span","skillFilterSep"));
  for(const [cid,lbl] of cats){
    const cb=button(lbl,()=>{skillCategory=skillCategory===cid?"all":cid;populate();},"quiet");cb.dataset.cat=cid;
    filterRow.append(cb);
  }
  field.oninput=populate;populate();
  $("skills").replaceChildren(el("div","title",el("div","",el("h1","",t("skills")+" · "+catalog.skills.length),hint(t("skillHint"))),
    button("skillApply",applySkills,"primary","chat")),
    el("div","line skillSearch",el("label","search",icon("search"),field),count,
      button("reset",()=>{chosen.clear();update()},"quiet")),
    filterRow,limitHint,grid);
}
function selector(key,pairs,value,change){
  const field=el("select");
  field.setAttribute("aria-label",t(key));options(field,pairs,value);
  field.onchange=()=>change(field.value);
  return label(key,field);
}
function resetModel(state){
  state.model="";state.fast=false;state.effort="";
}
function connect(state){
  const source=state.source;
  dialog(providerName(source),[hint(t("aiNote")),hint(t("assistantPrivacyNote"))],"approve",async()=>{
    $("modal").close();
    const connection=$("connect");
    connection.disabled=true;connection.textContent=t("updating");
    try{
      const result=await studio("models",{backend:source},{allow_ai:true});
      providers.set(source,result);
    }catch(err){reportError(err)}
    redraw();
  });
}
function redraw(){
  updateGlobalStopBar();
  if(catalog&&active==="chat")renderComposer();
}
function renderComposer(){
  const tab="chat",state=chatState,provider=providers.get(state.source);
  const available=catalog.sources.filter(s=>s.id!=="deterministic_only");
  const source=selector("backend",available.map(s=>[s.id,(s.installed?"● ":"○ ")+providerName(s.id)+(s.installed?"":" · "+t("missing"))]),state.source,id=>{
    state.source=id;resetModel(state);redraw();
  });
  Array.from(source.querySelector("select").options).forEach((o,i)=>o.disabled=!available[i].installed);
  const bar=el("div","studioBar",source);
  let recoverHint=null;
  if(!state.source)bar.append(hint(t("noProvider")));
  else{
    const meta=catalog.sources.find(s=>s.id===state.source);
    let stLabel=t("providerInstalled"), stWarn=false;
    if(!meta?.installed){stLabel=t("providerNotReady");stWarn=true;}
    else if(provider){stLabel=t("providerConnected");}
    else if(meta?.authenticated==="login_required"){stLabel=t("providerLoginNeeded");stWarn=true;}
    else if(meta?.authenticated==="signed_in"){stLabel=t("providerSignedIn");}
    const stBadge=el("span","providerBadge"+(stWarn?" warn":""),stLabel);
    stBadge.id="providerStatusBadge";
    bar.append(stBadge);
    if(meta?.quota_status==="quota_exhausted")bar.append(el("span","providerBadge warn",t("providerQuota")));
    if(!provider){
      if(meta?.supports_vision)bar.append(el("span","providerBadge",t("providerVision")));
      const b=button("allowAI",()=>connect(state),"primary","lock");b.id="connect";bar.append(b);
      if(meta?.authenticated==="login_required"||meta?.quota_status==="quota_exhausted"){
        recoverHint=hint(t("providerRecover"));
        recoverHint.id="providerRecoverHint";
      }
    }else{
      const pairs=provider.models.map(m=>[m.id,m.label]);
      bar.append(selector("model",[["",t("defaultModel")],...pairs],state.model,id=>{
        resetModel(state);state.model=id;redraw();
      }));
      const model=provider.models.find(m=>m.id===state.model);
      if(model?.efforts.length)bar.append(selector("effort",[["",t("automatic")],...model.efforts.map(e=>[e,e])],state.effort,e=>state.effort=e));
      if(model?.fast){
        const fast=button("fast",()=>{state.fast=!state.fast;redraw()},"toggle","performance");
        fast.setAttribute("aria-pressed",String(state.fast));bar.append(fast);
      }
      if(state.source==="auto")bar.append(chip(providerName(provider.resolved)));
    }
  }
  bar.append(el("span","spacer"));
  {
    const clear=button("newChat",async()=>{
      try{await studio("new-chat");state.log=[];state.draft="";state.skills=[];redraw()}catch(err){reportError(err)}
    },"","add");
    clear.disabled=!!running;bar.append(clear);
  }
  const feed=el("div","scroll thread");feed.id=tab+"Feed";feed.setAttribute("role","log");
  if(!state.log.length&&!running)feed.append(el("div","welcome",icon(tab),el("h1","",t("chatTitle")),hint(t("chatHint"))));
  for(const event of state.log)feed.append(message(event));
  const composer=el("div","composer card");
  const studioBanner=recoverHint?el("div","scopeNote",recoverHint):null;
  const draft=Object.assign(el("textarea"),{value:state.draft,maxLength:16000,placeholder:t("typeHere"),rows:3});
  draft.setAttribute("aria-label",draft.placeholder);
  draft.oninput=()=>state.draft=draft.value;
  const welcome=feed.querySelector(".welcome");
  if(welcome){
    const examples=el("div","draftExamples",hint(t("draftLabel")));
    for(const key of ["draftLogin","draftBug"]){
      examples.append(button(key,()=>{
        if(!draft.value&&!state.draft){
          draft.value=t(key+"Text");
          draft.dispatchEvent(new Event("input",{bubbles:true}));
        }
        draft.focus();
      },"quiet"));
    }
    examples.hidden=!!draft.value;
    draft.addEventListener("input",()=>{examples.hidden=!!draft.value});
    welcome.append(examples);
  }
  draft.onkeydown=e=>{
    if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229&&!e.repeat){e.preventDefault();send.click()}
  };
  const buttons=el("div","line composeActions");
  {
    const skills=button("skills",()=>{chosen=new Set(state.skills);switchTab("skills")},"quiet","skills");
    skills.append(chip(state.skills.length));skills.title=state.skills.join(", ");buttons.append(skills);
    if(state.skills.length)composer.insertBefore(el("div","guideNames",state.skills.map(skillTitle).join(" · ")),composer.firstChild);
  }
  buttons.append(el("span","spacer"));
  if(running){
    const stop=button("stop",()=>stopActiveRun(),"panic","stop");
    stop.title=t("stopHint");buttons.append(stop);
  }
  const send=button("send",()=>{
    if(!state.draft.trim())return draft.focus();
    return submitTurn();
  },"primary","send");
  send.disabled=!!running||!provider;
  buttons.append(send);
  composer.append(draft,buttons);
  const focused=document.activeElement===$(tab).querySelector("textarea");
  const selection=focused?[document.activeElement.selectionStart,document.activeElement.selectionEnd]:null;
  $(tab).replaceChildren(bar,...(studioBanner?[studioBanner]:[]),feed,composer);
  if(focused){draft.focus();draft.setSelectionRange(...selection)}
  feed.scrollTop=feed.scrollHeight;
}

function message(event){
  const userGoal=event.event==="user_goal";
  const mine=event.event==="chat_start"||userGoal, chat=mine||event.event==="chat_done";
  const isQuotaBlocked=event.quota_exhausted===true||event.error_code==="CU_E010_QUOTA_EXHAUSTED"||event.reason==="quota_exhausted";
  const title=chat?(mine?t("me"):"Synapse"):(isQuotaBlocked?t("providerQuota"):t(event.event==="done"?(event.live?"complete":"simulated"):event.event));
  const node=el("div","message"+(mine?" mine":""),el("strong","",title));
  if(isQuotaBlocked)node.classList.add("blocked");
  else if(event.ok===false||event.failed_steps>0||["error","chat_error"].includes(event.event))node.classList.add("failed");
  else if(event.event==="chat_done")node.classList.add("ai");
  else if(!mine&&event.live===false)node.classList.add("simulated");
  else if(event.live&&event.ok&&event.evidence_chain_valid)node.classList.add("verified");
  if(event.event==="chat_error")node.append(hint(t("aiError")+" · "+event.reason));
  else if(userGoal)node.append(el("div","answer",event.text));
  else if(mine)node.append(hint([providerName(event.backend),event.model,...event.skills.map(skillTitle)].filter(Boolean).join(" · ")),el("div","answer",event.text));
  else if(chat){
    const content=el("div","answer");
    for(const [i,part] of event.text.split(String.fromCharCode(96).repeat(3)).entries()){
      if(i%2)content.append(el("pre","",part.replace(/^\w*\n/,"")));
      else for(const [n,chunk] of part.split("**").entries())content.append(el(n%2?"strong":"span","",chunk));
    }
    const copy=button("copy",async()=>{
      try{await navigator.clipboard.writeText(event.text);copy.textContent=t("copied")}catch(err){reportError(err)}
    },"quiet");
    node.append(content,copy);
  }
  else{
    node.append(el("span","",event.reason||event.stage||""));
  }
  return node;
}
async function submitTurn(){
  if(running)return;
  const state=chatState,provider=providers.get(state.source);
  if(!provider)return;
  state.startedAt=performance.now();
  const body={goal:state.draft,backend:state.source,model:state.model,effort:state.effort,fast:state.fast,
    skills:provider?state.skills:[],resolved:provider?.resolved||"host_mcp",language};
  activeRunSeq++;
  lastRunSeq=activeRunSeq;
  emptyPolls=0;paused=false;lastRunError=false;
  lastRunMetrics={ttfa_ms:null,plan_ms:null,first_action_ms:null,verify_ms:null,ipc_ms:null,total_ms:null,step_ms:null,phase:"phaseWorking",provider_used:body.backend||"",action_mode:"",waiting_reason:"",outcome:"",resume_available:false};
  running="chat";redraw();
  try{
    const ipcT0=performance.now();
    await studio("chat",body,{allow_ai:true});
    lastRunMetrics.ipc_ms=Math.max(0,performance.now()-ipcT0);
    if(state.draft===body.goal)state.draft="";
    await events();
  }catch(err){running="";redraw();reportError(err)}
}
function formatLiveMetrics(){
  const parts=[];
  const validMs=v=>typeof v==="number"&&Number.isFinite(v)&&v>=0;
  if(lastRunMetrics.provider_used)parts.push(providerName(lastRunMetrics.provider_used));
  if(lastRunMetrics.action_mode)parts.push(String(lastRunMetrics.action_mode));
  if(lastRunMetrics.waiting_reason)parts.push(String(lastRunMetrics.waiting_reason));
  if(lastRunMetrics.resume_available)parts.push("resume");
  if(validMs(lastRunMetrics.ipc_ms))parts.push("IPC "+ms(lastRunMetrics.ipc_ms));
  if(validMs(lastRunMetrics.ttfa_ms))parts.push("TTFA "+ms(lastRunMetrics.ttfa_ms));
  if(validMs(lastRunMetrics.plan_ms))parts.push("Plan "+ms(lastRunMetrics.plan_ms));
  if(validMs(lastRunMetrics.first_action_ms))parts.push("1st "+ms(lastRunMetrics.first_action_ms));
  if(validMs(lastRunMetrics.step_ms))parts.push(t("step_done")+" "+ms(lastRunMetrics.step_ms));
  if(validMs(lastRunMetrics.verify_ms))parts.push(t("verified")+" "+ms(lastRunMetrics.verify_ms));
  if(validMs(lastRunMetrics.total_ms))parts.push("Total "+ms(lastRunMetrics.total_ms));
  return parts.join(" · ");
}
let pollActive=false;
async function events(){
  if(pollActive)return;
  pollActive=true;
  try{
    const result=await studio("events",{},{after:cursor});
    cursor=result.cursor;
    emptyPolls=result.events.length?0:emptyPolls+1;
    let needFullRedraw=false;
    for(const e of result.events){
      if(e.event==="chat_reset")continue;
      if(e.run_seq!=null&&e.run_seq!==activeRunSeq)continue;
      const evSeq=e.run_seq??activeRunSeq;
      if(evSeq<lastRunSeq||terminalRunSeqs.has(evSeq))continue;
      const isQuota=e.quota_exhausted===true||e.error_code==="CU_E010_QUOTA_EXHAUSTED"||e.reason==="quota_exhausted";
      const state=chatState;
      e.live=state.live;state.log.push(e);
      if(state.log.length>512)state.log.shift();
      if(e.stage)lastRunMetrics.phase=e.stage;
      if(e.provider_used)lastRunMetrics.provider_used=String(e.provider_used);
      else if(e.resolved)lastRunMetrics.provider_used=String(e.resolved);
      if(e.action_mode)lastRunMetrics.action_mode=String(e.action_mode);
      else if(e.execution_mode)lastRunMetrics.action_mode=String(e.execution_mode);
      if(e.waiting_reason!=null)lastRunMetrics.waiting_reason=String(e.waiting_reason);
      if(typeof e.resume_available==="boolean")lastRunMetrics.resume_available=e.resume_available;
      if(e.ttfa_ms!=null)lastRunMetrics.ttfa_ms=e.ttfa_ms;
      if(e.plan_ms!=null)lastRunMetrics.plan_ms=e.plan_ms;
      if(e.first_action_ms!=null)lastRunMetrics.first_action_ms=e.first_action_ms;
      if(e.verify_ms!=null)lastRunMetrics.verify_ms=e.verify_ms;
      if(e.ipc_ms!=null)lastRunMetrics.ipc_ms=e.ipc_ms;
      if(e.total_ms!=null)lastRunMetrics.total_ms=e.total_ms;
      if(e.outcome)lastRunMetrics.outcome=String(e.outcome);
      if(e.act_ms!=null||e.latency_ms!=null){
        const stepVal=e.act_ms??e.latency_ms;
        lastRunMetrics.step_ms=stepVal;
        if(lastRunMetrics.first_action_ms==null)lastRunMetrics.first_action_ms=stepVal;
      }
      if(e.event==="paused"){paused=true;lastRunMetrics.phase="paused"}
      if(e.event==="resumed"){paused=false;lastRunMetrics.phase="phaseWorking"}
      if(e.event==="error"||e.event==="stopped"||isQuota){
        lastRunError=true;
        if(e.event==="error"||e.event==="stopped")terminalRunSeqs.add(evSeq);
        if(isQuota){
          lastRunMetrics.waiting_reason=e.waiting_reason||"quota_exhausted";
          if(typeof e.resume_available!=="boolean")lastRunMetrics.resume_available=true;
        }
      }
      if(e.event==="done"&&!isQuota){lastRunError=false;paused=false;terminalRunSeqs.add(evSeq)}
      // Incremental append avoids rebuilding composer DOM on every event (<10ms update).
      const feed=$("chatFeed");
      if(feed&&!needFullRedraw){
        const welcome=feed.querySelector(".welcome");if(welcome)welcome.remove();
        feed.append(message(e));
        while(feed.children.length>512)feed.firstElementChild.remove();
        feed.scrollTop=feed.scrollHeight;
      }else{
        needFullRedraw=true;
      }
    }
    if(!result.running){
      if(active!==running&&result.events.length)toast(t(running)+" · "+t(result.events.at(-1).event==="done"?"complete":result.events.at(-1).event==="chat_done"?"chat":result.events.at(-1).event));
      running="";paused=false;emptyPolls=0;needFullRedraw=true;
    }
    if(needFullRedraw)redraw();
    if(running)setTimeout(events,emptyPolls<5?20:50);
  }catch(err){running="";paused=false;lastRunError=true;emptyPolls=0;redraw();reportError(err)}
  finally{pollActive=false}
}
