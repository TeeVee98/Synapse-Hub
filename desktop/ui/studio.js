// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
"use strict";

function queueCard(titleKey,value,descKey,actionKey,action,supported=true,quietBtn=false){
  const card=el("div","queueCard");
  card.dataset.supported=String(supported);
  const head=el("div","queueHead",el("span","",t(titleKey)),supported?chip(t("offlineReady")):chip(t("priorityP0"),"badgeMuted"));
  const btn=button(actionKey,action,supported?(quietBtn?"quiet":"primary"):"",supported?"right":"lock");
  btn.disabled=!supported;
  if(!supported)btn.title=t("phaseNotReady");
  card.append(head,el("strong","",value),el("p","",t(descKey)),btn);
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
async function populateManualQueue(host){
  const epoch=qcScope.epoch;
  const current=()=>host.isConnected&&epoch===qcScope.epoch;
  const caps=window.qcCasesState?.caps||{};
  const ops=caps.enabled_ops||[];
  if(!window.qcRunsUI?.enabled&&!ops.length){
    if(data.entries.length)for(const key of ["queueResumeRun","queueBlockedRetest"]){
      host.append(queueCard(key,"—","phaseNotReady","noSupportedAction",()=>{},false));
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
    const setup=hint(t("optionalAccess"));setup.id="qcSetup";
    const guide=el("div","queueCard",el("b","",t("nextAction")),hint(project?.name||t("setupManual")),btn,setup);
    guide.id="qcGuide";
    host.querySelectorAll("#qcGuide,[data-m6-queue]").forEach(node=>node.remove());
    host.querySelectorAll(".queueCard button.primary").forEach(b=>b.classList.remove("primary"));
    host.prepend(guide);
    const parent=host.parentElement;
    let adv=parent?.querySelector("#qcAdvancedGovernance");
    if(parent&&!adv){
      adv=el("details","advancedSection",el("summary","",t("advancedGovernance")));
      adv.id="qcAdvancedGovernance";
      adv.open=true;
      const advGrid=el("div","advancedGrid");
      advGrid.id="qcAdvancedGrid";
      adv.append(advGrid);
      parent.append(adv);
    }
    const advHost=adv?.querySelector("#qcAdvancedGrid")||host;
    renderGuidedCycleCard(advHost,project,runs,current);
    renderSyncControlCard(advHost,project,current);
    renderNetworkDecisionCard(advHost,project,current);
    renderOfflineHelpBar();
    studio("catalog").then(({runtime})=>{
      if(current()&&runtime?.missing_count)setup.textContent=t("reviewBindings")+" "+t("optionalAccess");
    }).catch(()=>{if(current())setup.textContent=t("reviewBindings")});
    if(pid&&(ops.includes("qc_business_review")||ops.includes("qc_business_explain"))){
      renderBusinessReviewPanel(advHost,pid,qcScope.build||"B1",project?.name||"");
    }
    if(!pid||!window.qcRunsUI?.enabled)return;
    for(const [label,list] of [["queueResumeRun",open],["queueBlockedRetest",retest]]){
      if(label===key)continue;
      const card=el("div","queueCard",el("b","",t(label)),el("strong","",format(list.length)),hint(project.name));
      card.dataset.m6Queue="1";
      if(list.length)card.append(button("open",()=>{if(current())resumeAttempt(project,list[0])},"quiet","right"));
      host.append(card);
    }
  }catch(error){if(current())host.append(hint(t("unavailable")))}
}

const bizReviewState={projectId:"",buildId:"B1",seq:0};
function clearBusinessReview(){
  bizReviewState.seq++;
  bizReviewState.projectId="";
  const inp=$("qcExplainInput");if(inp)inp.value="";
  const res=$("qcExplainResult");if(res)res.replaceChildren();
  const gaps=$("qcBusinessGaps");if(gaps)gaps.replaceChildren();
  const hist=$("qcDecisionHistory");if(hist)hist.replaceChildren();
  const badge=$("qcBusinessScopeChip");if(badge)badge.textContent="";
  const reqInp=$("qcResolveReqInput");if(reqInp)reqInp.value="";
  const decInp=$("qcResolveDecisionInput");if(decInp)decInp.value="";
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
window.qcClearBusinessReview=clearBusinessReview;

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
  if(s==="approval_required")return m33Text("Approval required","Ch\u1edd ph\u00ea duy\u1ec7t");
  if(s==="pending_lookup")return m33Text("Pending lookup","Ch\u1edd \u0111\u1ed1i chi\u1ebfu");
  if(s==="conflict")return m33Text("Conflict","Xung \u0111\u1ed9t");
  if(s==="confirmed_remote")return m33Text("Confirmed remote","\u0110\u00e3 x\u00e1c nh\u1eadn t\u1eeb xa");
  if(s==="blocked_sandbox")return m33Text("BLOCKED sandbox","B\u1ecb ch\u1eb7n sandbox");
  return m33Text("Offline draft","B\u1ea3n nh\u00e1p ngo\u1ea1i tuy\u1ebfn");
}
function renderSyncControlCard(host,project,current){
  host.querySelectorAll("#qcSyncControlCard").forEach(node=>node.remove());
  const pid=project?.project_id||"";
  const destMap={jira:"jira:DEMO",github:"github:acme/qa",gitlab:"gitlab:gl.local/team/app"};
  const card=el("div","queueCard");
  card.id="qcSyncControlCard";
  card.dataset.projectId=pid;
  card.style.gridColumn="1 / -1";
  const statusChip=chip("", "badgeMuted");
  statusChip.id="qcSyncStatusChip";
  const withheldChip=chip(`${m33Text("Withheld","T\u1ec7p \u1ea9n")}: private_attachments`,"badgeMuted");
  withheldChip.id="qcSyncWithheldChip";
  const head=el("div","queueHead",el("b","",m33Text("Human-Controlled Sync","\u0110\u1ed3ng b\u1ed9 do con ng\u01b0\u1eddi ki\u1ec3m so\u00e1t")),statusChip);
  const destSelect=el("select");
  destSelect.id="qcSyncDestSelect";
  destSelect.setAttribute("aria-label",m33Text("Destination","\u0110\u00edch nh\u1eadn"));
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
  const previewBtn=el("button","",m33Text("Preview","Xem tr\u01b0\u1edbc"));
  previewBtn.id="qcSyncPreviewBtn";previewBtn.type="button";
  const approveBtn=el("button","primary",m33Text("Approve & Queue","Ph\u00ea duy\u1ec7t & g\u1eedi"));
  approveBtn.id="qcSyncApproveBtn";approveBtn.type="button";
  const declineBtn=el("button","",m33Text("Decline","T\u1eeb ch\u1ed1i"));
  declineBtn.id="qcSyncDeclineBtn";declineBtn.type="button";
  const withdrawBtn=el("button","quiet",m33Text("Withdraw","R\u00fat y\u00eau c\u1ea7u"));
  withdrawBtn.id="qcSyncWithdrawBtn";withdrawBtn.type="button";
  const resumeBtn=el("button","quiet",m33Text("Resume Lookup","\u0110\u1ed1i chi\u1ebfu l\u1ea1i"));
  resumeBtn.id="qcSyncResumeBtn";resumeBtn.type="button";
  const syncUI=()=>{
    statusChip.textContent=syncStatusLabel(syncControlState.status);
    statusChip.dataset.state=syncControlState.status;
    if(syncControlState.status==="blocked_sandbox"){
      info.textContent=m33Text("BLOCKED: destination sandbox unprovisioned. Portable export retained.","BLOCKED: ch\u01b0a c\u1ea5p sandbox \u0111\u00edch. Gi\u1eef nguy\u00ean xu\u1ea5t t\u1ec7p portable.");
    }else if(syncControlState.status==="pending_lookup"){
      info.textContent=m33Text("Pending lookup — resume checks status before retrying.","Ch\u1edd \u0111\u1ed1i chi\u1ebfu — ki\u1ec3m tra tr\u1ea1ng th\u00e1i tr\u01b0\u1edbc khi g\u1eedi l\u1ea1i.");
    }else if(syncControlState.status==="conflict"){
      info.textContent=m33Text("Conflict detected — remote reopen wins over stale close.","Ph\u00e1t hi\u1ec7n xung \u0111\u1ed9t — m\u1edf l\u1ea1i t\u1eeb xa \u01b0u ti\u00ean h\u01a1n \u0111\u00f3ng c\u0169.");
    }else if(syncControlState.status==="confirmed_remote"){
      info.textContent=`${m33Text("Confirmed","\u0110\u00e3 x\u00e1c nh\u1eadn")}: ${syncControlState.remoteId||syncControlState.destination}`;
    }else if(syncControlState.status==="approval_required"){
      info.textContent=`${m33Text("Preview ready","\u0110\u00e3 s\u1eb5n s\u00e0ng xem tr\u01b0\u1edbc")}: ${syncControlState.destination} (${syncControlState.payloadDigest.slice(0,12)})`;
    }else{
      info.textContent=m33Text("Offline draft — zero requests sent without approval.","B\u1ea3n nh\u00e1p ngo\u1ea1i tuy\u1ebfn — kh\u00f4ng g\u1eedi y\u00eau c\u1ea7u khi ch\u01b0a duy\u1ec7t.");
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
    if(!current()||!res)return;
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
  const controls=el("div","actionsRow",destSelect,previewBtn,approveBtn,declineBtn,resumeBtn,withdrawBtn);
  card.append(head,el("div","line",withheldChip),info,controls);
  syncUI();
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
  if(s==="pending")return m33Text("Pending review","Ch\u1edd r\u00e0 so\u00e1t");
  if(s==="approved")return m33Text("Approved","\u0110\u00e3 ph\u00ea duy\u1ec7t");
  if(s==="revoked")return m33Text("Revoked","\u0110\u00e3 thu h\u1ed3i");
  return m33Text("Disabled","\u0110\u00e3 t\u1eaft");
}
function renderNetworkDecisionCard(host,project,current){
  host.querySelectorAll("#qcNetworkDecisionCard").forEach(node=>node.remove());
  const pid=project?.project_id||"";
  const card=el("div","queueCard");
  card.id="qcNetworkDecisionCard";
  card.dataset.projectId=pid;
  card.style.gridColumn="1 / -1";
  const statusChip=chip("","badgeMuted");
  statusChip.id="qcNetworkStatusChip";
  const provChip=chip("","badgeMuted");
  provChip.id="qcNetworkProvenanceChip";
  const head=el("div","queueHead",el("b","",m33Text("Knowledge Network Governance","Qu\u1ea3n tr\u1ecb m\u1ea1ng tri th\u1ee9c")),statusChip);
  const info=hint("");
  info.id="qcNetworkDecisionHint";
  const previewBtn=el("button","",m33Text("Preview Lesson","Xem tr\u01b0\u1edbc b\u00e0i h\u1ecdc"));
  previewBtn.id="qcNetworkPreviewBtn";previewBtn.type="button";
  const withdrawBtn=el("button","quiet",m33Text("Withdraw","Thu h\u1ed3i"));
  withdrawBtn.id="qcNetworkWithdrawBtn";withdrawBtn.type="button";
  const disableBtn=el("button","quiet",m33Text("Disable Sharing","T\u1eaft chia s\u1ebb"));
  disableBtn.id="qcNetworkDisableBtn";disableBtn.type="button";
  const syncNetUI=()=>{
    statusChip.textContent=networkStatusLabel(networkDecisionState.status);
    statusChip.dataset.state=networkDecisionState.status;
    provChip.textContent=`${m33Text("Provenance","Ngu\u1ed3n g\u1ed1c")}: ${networkDecisionState.provenance||"offline"} | ${networkDecisionState.verdict}`;
    if(networkDecisionState.status==="approved"&&networkDecisionState.verdict==="ALLOW"){
      info.textContent=m33Text("Approved for scoped pilot — zero background upload.","\u0110\u00e3 ph\u00ea duy\u1ec7t th\u00ed \u0111i\u1ec3m c\u00f3 ph\u1ea1m vi — kh\u00f4ng t\u1ea3i ng\u1ea7m.");
    }else if(networkDecisionState.status==="revoked"){
      info.textContent=m33Text("Revoked — excluded from future suggestions; receipts preserved.","\u0110\u00e3 thu h\u1ed3i — lo\u1ea1i kh\u1ecfi g\u1ee3i \u00fd ti\u1ebfp theo; gi\u1eef nguy\u00ean bi\u00ean lai.");
    }else if(networkDecisionState.status==="pending"){
      info.textContent=m33Text("Pending review — live sharing remains off while trial verdict is HOLD.","Ch\u1edd r\u00e0 so\u00e1t — chia s\u1ebb tr\u1ef1c ti\u1ebfp v\u1eabn t\u1eaft khi ph\u00e1n quy\u1ebft l\u00e0 HOLD.");
    }else{
      info.textContent=m33Text("Sharing disabled — offline local learning remains active.","Chia s\u1ebb \u0111\u00e3 t\u1eaft — h\u1ecdc c\u1ee5c b\u1ed9 ngo\u1ea1i tuy\u1ebfn v\u1eabn ho\u1ea1t \u0111\u1ed9ng.");
    }
    withdrawBtn.disabled=!["pending","approved"].includes(networkDecisionState.status);
    disableBtn.disabled=networkDecisionState.status==="disabled";
  };
  previewBtn.onclick=async()=>{
    if(!current())return;
    const res=await invokeProjectCycle({op:"project-network-review",project_id:pid});
    if(!current()||!res)return;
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
  const controls=el("div","actionsRow",previewBtn,withdrawBtn,disableBtn);
  card.append(head,el("div","line",provChip),info,controls);
  syncNetUI();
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
  panel.textContent=m33Text(
    "Restore -> Retest path: Open backup -> Verify build -> Select failed case -> Retest on new build. Press Escape to close dialogs and return focus.",
    "L\u1ed9 tr\u00ecnh kh\u00f4i ph\u1ee5c -> ki\u1ec3m th\u1eed l\u1ea1i: M\u1edf sao l\u01b0u -> X\u00e1c minh b\u1ea3n d\u1ef1ng -> Ch\u1ecdn ca l\u1ed7i -> Retest tr\u00ean b\u1ea3n m\u1edbi. Nh\u1ea5n Escape \u0111\u1ec3 \u0111\u00f3ng h\u1ed9p tho\u1ea1i v\u00e0 tr\u1ea3 ti\u00eau \u0111i\u1ec3m."
  );
  if(btn.dataset.qcHelpBound)return;
  btn.dataset.qcHelpBound="1";
  const setOpen=open=>{
    panel.hidden=!open;
    btn.setAttribute("aria-expanded",open?"true":"false");
    window.qcAnnounceStatus(open?m33Text("Offline help opened","\u0110\u00e3 m\u1edf h\u01b0\u1edbng d\u1eabn ngo\u1ea1i tuy\u1ebfn"):m33Text("Offline help closed","\u0110\u00e3 \u0111\u00f3ng h\u01b0\u1edbng d\u1eabn ngo\u1ea1i tuy\u1ebfn"));
  };
  btn.onclick=()=>setOpen(panel.hidden);
  document.addEventListener("keydown",ev=>{
    if(ev.isComposing||ev.keyCode===229)return;
    if(ev.key==="Escape"&&!panel.hidden&&!$("modal")?.open){
      ev.preventDefault();
      setOpen(false);
      btn.focus();
    }
  });
}

function m33Text(en,vi){return language==="vi"?vi:en;}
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
  if(!key)return;
  try{
    const next={...readGuidedCycleDraft(pid),...patch};
    localStorage.setItem(key,JSON.stringify(next));
  }catch(_){/* storage quota or private mode */}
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
  const card=el("div","queueCard");
  card.id="qcGuidedCycleCard";
  card.dataset.projectId=pid;
  card.style.gridColumn="1 / -1";
  const statusChip=chip("", "badgeMuted");
  statusChip.id="qcCycleStatusChip";
  const nextChip=chip("", "badgeMuted");
  nextChip.id="qcCycleNextStep";
  const evChip=chip(`${m33Text("Retained evidence","B\u1eb1ng ch\u1ee9ng l\u01b0u gi\u1eef")}: ${retainedCount}`,"badgeMuted");
  evChip.id="qcCycleEvidenceCount";
  const head=el("div","queueHead",el("b","",m33Text("Guided Cycle","Chu tr\u00ecnh c\u00f3 h\u01b0\u1edbng d\u1eabn")),statusChip);
  const goal=hint(`${m33Text("Goal","M\u1ee5c ti\u00eau")}: ${project?.name||m33Text("Offline manual verification","Ki\u1ec3m th\u1eed th\u1ee7 c\u00f4ng ngo\u1ea1i tuy\u1ebfn")}`);
  const meta=el("div","line",nextChip,evChip);
  const recovery=hint(m33Text("Cycle interrupted — review saved preview and resume safely.","Chu tr\u00ecnh b\u1ecb gi\u00e1n \u0111o\u1ea1n — ki\u1ec3m tra b\u1ea3n xem tr\u01b0\u1edbc v\u00e0 ti\u1ebfp t\u1ee5c an to\u00e0n."));
  recovery.id="qcCycleRecoveryBanner";
  recovery.style.display="none";
  const previewInput=Object.assign(el("textarea"),{
    id:"qcCyclePreviewInput",
    rows:2,
    maxLength:4000,
    value:state.preview,
    placeholder:m33Text("Editable cycle preview and review notes","B\u1ea3n xem tr\u01b0\u1edbc chu tr\u00ecnh c\u00f3 th\u1ec3 ch\u1ec9nh s\u1eeda"),
  });
  previewInput.style.width="100%";
  previewInput.style.boxSizing="border-box";
  previewInput.oninput=()=>{
    state.preview=previewInput.value;
    writeGuidedCycleDraft(pid,{preview:state.preview});
  };
  const statusLabel=s=>{
    if(s==="escalated_to_human")return m33Text("Escalated to human","Chuy\u1ec3n ng\u01b0\u1eddi x\u1eed l\u00fd");
    if(s==="uncertain_effect")return m33Text("Uncertain effect","K\u1ebft qu\u1ea3 ch\u01b0a ch\u1eafc ch\u1eafn");
    if(s==="interrupted")return m33Text("Interrupted","B\u1ecb gi\u00e1n \u0111o\u1ea1n");
    if(s==="paused")return m33Text("Paused","T\u1ea1m d\u1eebng");
    if(s==="running")return m33Text("Running","\u0110ang ch\u1ea1y");
    return m33Text("Offline ready","S\u1eb5n s\u00e0ng ngo\u1ea1i tuy\u1ebfn");
  };
  const approveBtn=el("button","primary",m33Text("Approve Next Step","Ph\u00ea duy\u1ec7t b\u01b0\u1edbc ti\u1ebfp"));
  approveBtn.id="qcCycleApproveBtn";
  approveBtn.type="button";
  const declineBtn=el("button","",m33Text("Decline Next Step","T\u1eeb ch\u1ed1i b\u01b0\u1edbc ti\u1ebfp"));
  declineBtn.id="qcCycleDeclineBtn";
  declineBtn.type="button";
  const escalateBtn=el("button","quiet",m33Text("Escalate to Human","Chuy\u1ec3n ng\u01b0\u1eddi x\u1eed l\u00fd"));
  escalateBtn.id="qcCycleEscalateBtn";
  escalateBtn.type="button";
  const syncUI=()=>{
    statusChip.textContent=statusLabel(state.status);
    nextChip.textContent=`${m33Text("Next step","B\u01b0\u1edbc ti\u1ebfp")}: ${state.stage}`;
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
    state.status=res?.ok?String(res.status||"running"):"running";
    state.stage=res?.ok?String(res.stage||"review"):"review";
    writeGuidedCycleDraft(pid,{status:state.status,stage:state.stage,preview:previewInput.value});
    syncUI();
  };
  declineBtn.onclick=()=>{
    if(!current())return;
    state.status="paused";
    writeGuidedCycleDraft(pid,{status:state.status,stage:state.stage,preview:previewInput.value});
    syncUI();
  };
  escalateBtn.onclick=()=>{
    if(!current())return;
    state.status="escalated_to_human";
    writeGuidedCycleDraft(pid,{status:state.status,stage:state.stage,preview:previewInput.value});
    syncUI();
  };
  const actions=el("div","actionsRow",approveBtn,declineBtn,escalateBtn);
  card.append(head,goal,meta,recovery,previewInput,actions);
  syncUI();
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
  const seq=++bizReviewState.seq;
  clearBusinessReview();
  bizReviewState.seq=seq;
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
    }
  }
}
window.qcRefreshBusinessReview=refreshBusinessReview;

function renderBusinessReviewData(data){
  const kindLabels={missing_case:"gapMissingCase",requirement_conflict:"gapRequirementConflict"};
  const fmtKind=k=>kindLabels[k]?t(kindLabels[k]):k;
  const gapsBox=$("qcBusinessGaps");
  const histBox=$("qcDecisionHistory");
  if(gapsBox){
    const items=[];
    for(const g of data.gaps||[]){
      const row=el("div","line",chip(fmtKind(g.kind),"badgeMuted"),el("code","",g.requirement_id||""),el("span","",g.detail||""));
      if(g.case_id){
        row.append(button("open",()=>{
          if(window.qcRunDirty?.()||window.qcCasesState?.dirty)return toast(t("discardEdits"),true);
          if(window.qcCasesState)window.qcCasesState.selectedCaseId=g.case_id;
          switchTab("cases");
        },"quiet","right"));
      }
      items.push(row);
    }
    for(const c of data.contradictions||[]){
      items.push(el("div","line",chip(fmtKind(c.kind),"fail"),el("code","",c.requirement_id||c.role||""),el("span","",c.doc_version||c.stage||"")));
    }
    gapsBox.replaceChildren(...(items.length?items:[hint(t("stateEmpty"))]));
  }
  if(histBox){
    const rows=(data.decisions||[]).map(d=>el("div","line",
      chip(d.requirement_id||"","badgeMuted"),
      el("span","decisionText",d.decision||""),
      el("span","muted",d.reviewer||"")
    ));
    histBox.replaceChildren(...(rows.length?rows:[hint(t("stateEmpty"))]));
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
  const reqInput=input("text",{maxLength:80,placeholder:"AC-20",required:false});
  reqInput.id="qcResolveReqInput";
  const decInput=input("text",{maxLength:300,placeholder:t("businessDecisionPlaceholder"),required:false});
  decInput.id="qcResolveDecisionInput";
  const resolveBtn=button("apply",async()=>{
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
  const explainBtn=button("askAI",async()=>{
    const pid=bizReviewState.projectId;
    const q=explainInput.value.trim();
    if(!pid||!q)return;
    const seq=bizReviewState.seq;
    try{
      const ans=await invoke({op:"qc_business_explain",project_id:pid,question:q,build_id:bizReviewState.buildId,allow_ai:false});
      if(seq!==bizReviewState.seq||bizReviewState.projectId!==pid)return;
      const statusChip=ans.abstained?chip(ans.status,"fail"):chip(t("evidenceVerified"));
      const cites=(ans.citations||[]).map(c=>chip(`${c.doc_id}@${c.doc_version} ${c.source_anchor}`,"badgeMuted"));
      const nodes=[el("div","badgeRow",statusChip,...cites),el("p","",ans.answer||"")];
      if((ans.refused_instructions||[]).length){
        nodes.push(chip(t("refusedDirective"),"fail"));
      }
      explainResult.replaceChildren(...nodes);
    }catch(_){toast(t("unavailable"),true);}
  },"quiet","chat");
  explainBtn.id="qcExplainBtn";
  explainBtn.disabled=!ops.includes("qc_business_explain");

  const panel=el("div","card panel",
    el("div","between",el("h3","",t("businessReviewTitle")),scopeChip),
    gapsBox,
    el("div","line",reqInput,decInput,resolveBtn),
    histBox,
    el("div","line",explainInput,explainBtn),
    explainResult
  );
  panel.id="qcBusinessReview";
  parent.append(panel);
  refreshBusinessReview(projectId,buildId,fallbackName);
}

function renderDashboard(){
  if(!data.entries.length){
    const connectBtn=button("connectReports",addDialog,"","add");
    const caps=window.qcCasesState?.caps?.enabled_ops||[];
    const createBtn=button("createLocalProject",()=>window.qcStartDesign(false),"","projects");
    createBtn.id="qcHomeCreate";
    createBtn.disabled=!caps.includes("qc_project_save");
    const importBtn=button("importCases",()=>window.qcStartDesign(true),"","sources");
    importBtn.id="qcHomeImport";
    importBtn.disabled=!caps.includes("qc_import_preview");
    const cta=el("div","card firstLaunch",
      el("h2","",t("firstLaunchTitle")),
      hint(t("firstLaunchHint")),
      el("div","actionsRow",createBtn,importBtn,connectBtn),
      createBtn.disabled?hint(t("phaseNotReady")):null,
      el("div","line",...["chat","computer","skills"].map(tab=>button(tab,()=>switchTab(tab),"quiet",tab))));
    const local=el("div","queueGrid");
    $("dashboard").replaceChildren(el("div","title",el("h1","",t("workQueue")),button("add",addDialog,"","add")),cta,local);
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
  const queueGrid=el("div","queueGrid",
    queueCard("queuePendingReview",format(subsetPending),subsetPending?"reviewProgress":"noPendingReviews","startReview",()=>switchTab("review"),true,subsetPending===0),

    queueCard("queueOpenStudio",t("automationStudio"),"browserHint","open",()=>switchTab("computer"),true,true));
  populateManualQueue(queueGrid);
  const recent=data.recent.slice(0,8);
  const progress=Object.assign(el("progress"),{max:page.total||1,value:page.classified});
  progress.setAttribute("aria-label",t("reviewProgress"));
  const side=el("div","sidecards",
    el("div","card panel",el("h3","",t("reviewProgress")),
      el("strong","",format(page.classified)+" / "+format(page.total)),progress,
      hint(format(page.pending)+" "+t("pending").toLowerCase())),
    el("div","card panel",el("h3","",t("toolsAssistant")),
      ...["chat","computer","skills"].map(tab=>button(tab,()=>switchTab(tab),"shortcut",tab))));
  const latest=table(["project","code","status","duration"],recent.map(r=>[truncate(project(r.source)),
    el("code","",r.token),chip(t(r.outcome),["fail","error"].includes(r.outcome)?"fail":""),ms(r.duration)]),"emptyResults");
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
const runState={...chatState,source:"deterministic_only",url:"",mode:"drive",turns:12,log:[],linkedCase:null,recording:false,recordedSteps:[],recordPaused:"",recordAssertion:""};
window.openCaseInStudio=function(caseRec){
  if(!caseRec||caseRec.status!=="approved")return;
  runState.linkedCase={case_id:caseRec.case_id,revision:caseRec.revision,title:caseRec.title||caseRec.case_id};
  runState.draft=JSON.stringify({
    case_id:caseRec.case_id,
    revision:caseRec.revision,
    title:caseRec.title||caseRec.case_id,
    steps:(caseRec.steps||[]).map((s,i)=>({id:caseRec.case_id,step:i+1,action:s.action,data:s.input_ref||"",expected:s.expected}))
  },null,2);
  runState.mode="dry-run";
  switchTab("computer");
};
let chosen=new Set();
const providers=new Map();
const skillName=s=>language==="vi"?VI["skill_"+s.id.replaceAll("-","_")]||s.id:s.id;
chatState.skills=[];
runState.skills=[];
function applySkills(tab){
  const state=tab==="chat"?chatState:runState;
  state.skills=[...chosen];
  if(state.skills.length&&tab==="computer"&&state.source==="deterministic_only"&&chatState.source){
    state.source=chatState.source;resetModel(state);
  }
  switchTab(tab);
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
let catalog, loading, running="", cursor=0, pending, exportable=false, skillFilter="", attaching=false, emptyPolls=0;
const computerUseKey="studio.computerUse.v1";
let computerUseThisWindow=false;
function computerUseAllowed(){
  return computerUseThisWindow||localStorage.getItem(computerUseKey)==="allowed";
}
function rememberComputerUse(){
  try{
    localStorage.setItem(computerUseKey,"allowed");
    computerUseThisWindow=false;
  }catch(error){
    if(!(error instanceof DOMException))throw error;
    computerUseThisWindow=true;
    toast(t("permissionSessionOnly"),true);
  }
}
function forgetComputerUse(){
  localStorage.removeItem(computerUseKey);
  computerUseThisWindow=false;
}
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
const modeName=mode=>t({"dry-run":"dryRun","read-only":"inspect",drive:"drive"}[mode]);
const reportError=err=>{
  if(err?.detail==="no_browser_for_recording")return toast(t("recordNeedsBrowser"),true);
  return toast(t(["busy","denied","unavailable","stale","invalid"].includes(err?.code)?err.code:"failedRun"),true);
};
function localizeWorkerReason(reason){
  if(!reason)return reason;
  const raw=String(reason);
  const missing=raw.match(/^Application '([^']+)' was not found on this machine\.?$/);
  if(missing)return `${t("errAppNotFound")}: ${missing[1]}`;
  if(raw==="accessibility_permission_required")return t("errAccessibilityNeeded");
  if(raw.startsWith("Desktop action did not complete."))return t("errDesktopIncomplete");
  if(raw.startsWith("Use a direct instruction or a JSON array of browser steps"))return t("errDirectOnly");
  if(raw.startsWith("Navigation timed out or host unreachable."))return t("errNavigationTimeout");
  if(raw.startsWith("Unable to open Chrome."))return t("errChromeOpen");
  return raw;
}
function extractGoalUrl(text){
  const m=String(text||"").match(/https?:\/\/[^\s"'<>]+/i);
  return m?m[0].slice(0,96):"";
}
function openVoiceReview(state,draft){
  const SR=window.SpeechRecognition||window.webkitSpeechRecognition;
  const openModal=(initial,note)=>{
    const editor=Object.assign(el("textarea"),{rows:4,maxLength:4000,value:initial,placeholder:t("goal")});
    editor.id="cuVoiceTranscript";
    dialog(t("voiceInput"),[hint(note),hint(t("voiceReviewHint")),editor],"apply",()=>{
      const val=editor.value.trim();
      $("modal").close();
      if(val){
        state.draft=val;
        draft.value=val;
        draft.dispatchEvent(new Event("input"));
        draft.focus();
      }
    });
  };
  if(!SR)return openModal(state.draft,t("voiceUnsupported"));
  try{
    const rec=new SR();
    rec.lang=language==="vi"?"vi-VN":"en-US";
    rec.interimResults=false;
    rec.maxAlternatives=1;
    let settled=false;
    toast(t("voiceListening"));
    rec.onresult=e=>{
      settled=true;
      const text=e.results?.[0]?.[0]?.transcript||"";
      openModal(text,t("voiceListening"));
    };
    rec.onerror=()=>{
      if(!settled){settled=true;openModal(state.draft,t("voiceUnsupported"));}
    };
    rec.onend=()=>{
      if(!settled){settled=true;openModal(state.draft,t("voiceUnsupported"));}
    };
    rec.start();
  }catch(_err){
    openModal(state.draft,t("voiceUnsupported"));
  }
}

async function studio(op,body={},flags={}){
  const result=await window.__TAURI__.core.invoke("studio",{input:{op,body,...flags}});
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
      if(!catalog.sources.some(s=>s.installed&&s.id===runState.source))runState.source="deterministic_only";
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
  else renderComposer(tab);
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
      return !kw||[s.id,s.domain,s.summary,skillName(s)].join(" ").toLowerCase().includes(kw);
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
        el("small","line",icon("skills"),s.domain.replace(/^\d+-/,"").replaceAll("-"," ")),
        el("strong","",title),
        el("span","",s.summary||s.id)
      );
      if(title!==s.id)b.append(el("code","skillId",s.id));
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
    button("skillApply",()=>applySkills("chat"),"primary","chat")),
    el("div","line skillSearch",el("label","search",icon("search"),field),count,
      button("reset",()=>{chosen.clear();update()},"quiet"),el("span","spacer"),button("skillRun",()=>applySkills("computer"),"","computer")),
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
  dialog(providerName(source),[hint(t("aiNote")),hint(t("shareBrowser"))],"approve",async()=>{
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
  if(catalog&&["chat","computer"].includes(active))renderComposer(active);
}
function renderComposer(tab){
  const chat=tab==="chat", state=chat?chatState:runState;
  const direct=state.source==="deterministic_only", provider=providers.get(state.source);
  const available=catalog.sources.filter(s=>!chat||s.id!=="deterministic_only");
  const source=selector("backend",available.map(s=>[s.id,(s.installed?"● ":"○ ")+providerName(s.id)+(s.installed?"":" · "+t("missing"))]),state.source,id=>{
    state.source=id;resetModel(state);redraw();
  });
  Array.from(source.querySelector("select").options).forEach((o,i)=>o.disabled=!available[i].installed);
  const bar=el("div","studioBar",source);
  let recoverHint=null;
  if(!state.source)bar.append(hint(t("noProvider")));
  else if(!direct){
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
  if(chat){
    const clear=button("newChat",async()=>{
      try{await studio("new-chat");state.log=[];state.draft="";state.skills=[];redraw()}catch(err){reportError(err)}
    },"","add");
    clear.disabled=!!running;bar.append(clear);
  }else{
    const recBtn=button("recordReplay",async()=>{
      try{
        const res=await studio("record-start",{opt_in:true},{allow_browser:true});
        state.recording=Boolean(res.recording);state.recordedSteps=[];state.recordPaused="";state.recordAssertion="";state.replayId="";exportable=false;redraw();
      }catch(err){reportError(err)}
    },"quiet","review");
    recBtn.id="recordToggleBtn";recBtn.disabled=!!running||state.recording;
    bar.append(recBtn);
    const close=button("closeBrowser",async()=>{
      try{await studio("close-browser");exportable=false;state.recording=false;state.recordedSteps=[];state.replayId="";redraw();toast(t("stopped"))}catch(err){reportError(err)}
    },"quiet","close");
    close.disabled=!!running;bar.append(close);
  }
  const feed=el("div","scroll thread");feed.id=tab+"Feed";feed.setAttribute("role","log");
  if(!state.log.length&&!running)feed.append(el("div","welcome",icon(tab),el("h1","",t(chat?"chatTitle":"browserTitle")),hint(t(chat?"chatHint":"browserHint"))));
  for(const event of state.log)feed.append(message(event));
  let progressCard=null;
  if(!chat&&(running===tab||lastRunError)){
    const elapsed=el("span","elapsed");elapsed.id="liveElapsed";
    const started=state.startedAt||performance.now();
    const update=()=>{elapsed.textContent=formatElapsedSec(started)};
    if(running===tab){update();const clock=setInterval(()=>{if(elapsed.isConnected&&running===tab)update();else clearInterval(clock)},150);}
    const phase=el("span","phasePill",paused?t("paused"):(lastRunMetrics.phase?t(lastRunMetrics.phase):t(running===tab?"phaseWorking":"phaseIdle")));phase.id="livePhase";
    const metrics=el("span","metrics",formatLiveMetrics());metrics.id="liveMetrics";
    progressCard=el("div","progressCard",running===tab&&!paused?el("span","spinner"):null,phase,metrics,running===tab?elapsed:null,el("span","spacer"));
    progressCard.id="liveProgressCard";
    if(running===tab){
      const pBtn=button(paused?"resumeRun":"pauseRun",async()=>{
        try{await studio(paused?"resume":"pause");paused=!paused;updateProgressIncremental()}catch(err){reportError(err)}
      },"quiet",paused?"resume":"pause");pBtn.id="pauseResumeBtn";
      const redirBtn=button("redirectRun",()=>{
        const nextGoal=input("text",{value:"",placeholder:t("redirectPlaceholder"),maxLength:4000,required:false});
        dialog(t("redirectRun"),[nextGoal],"apply",async()=>{
          const val=nextGoal.value.trim();if(!val)return;
          $("modal").close();
          try{await studio("redirect",{goal:val})}catch(err){reportError(err)}
        });
      },"quiet","edit");redirBtn.id="redirectGoalBtn";
      progressCard.append(pBtn,redirBtn);
    }else if(lastRunError){
      const rBtn=button("retryRun",async()=>{
        try{running="computer";paused=false;lastRunError=false;emptyPolls=0;state.startedAt=performance.now();await studio("retry");redraw();await events()}catch(err){running="";reportError(err)}
      },"quiet","refresh");rBtn.id="retryRunBtn";
      progressCard.append(rBtn);
    }
  }
  const composer=el("div","composer card");
  let studioBanner=recoverHint?el("div","scopeNote",recoverHint):null;
  if(!chat){
    const turns=input("number",{value:state.turns,min:1,max:50});
    turns.oninput=()=>state.turns=turns.valueAsNumber;
    const permAllowed=computerUseAllowed();
    const managePermBtn=button("manageInSettings",()=>settings(),"quiet","settings");
    managePermBtn.id="cuManagePermBtn";
    const guideStrip=el("div","cuGuideStrip",
      el("strong","",t("cuModeGuideTitle")),
      el("span","",direct?t("cuModeDirect"):t("cuModeAI")),
      chip(t("cuStageObserve"),"badgeMuted"),
      el("span","muted","\u2192"),
      chip(t("cuStageExecute"),"badgeMuted"),
      el("span","muted","\u2192"),
      chip(t("cuStageVerify"),"badgeMuted"),
      chip(permAllowed?t("cuPermRemembered"):t("cuPermAsk"),permAllowed?"":"badgeMuted"),
      managePermBtn
    );
    guideStrip.id="cuModeGuide";
    studioBanner??=el("div","scopeNote");
    studioBanner.append(guideStrip);
    const chips=[];
    if(state.mode==="dry-run")chips.push(chip(t("actionSimulate"),"badgeMuted"));
    if(state.linkedCase)chips.push(chip(`${state.linkedCase.case_id} · v${state.linkedCase.revision}`));
    if(chips.length)studioBanner.append(...chips);
    if(state.recording){
      const stopRec=button("stop",async()=>{
        try{
          const res=await studio("record-stop",{});
          state.recording=false;state.recordedSteps=res.steps||[];state.replayId=res.replay_id||"";state.replayUrl=res.replay_url||"";state.recordPaused=res.paused_reason||"";exportable=false;redraw();
          if(state.recordPaused||!state.recordedSteps.length)toast(state.recordPaused||t("stateEmpty"),true);
        }catch(err){reportError(err)}
      },"panic","stop");
      stopRec.id="recordStopBtn";
      const recBar=el("div","stateBanner warning",
        chip(t("recordReplay"),"fail"),
        state.recordPaused?chip(state.recordPaused,"badgeMuted"):null,
        el("span","spacer"),
        stopRec);
      recBar.id="recordingBanner";
      studioBanner??=el("div","scopeNote");
      studioBanner.append(recBar);
    }else if(state.recordedSteps.length){
      const assertion=input("text",{value:state.recordAssertion,placeholder:t("independentAssertion"),maxLength:300,required:false});
      assertion.id="recordAssertionInput";
      const canReplay=!!state.replayId&&!state.linkedCase&&direct&&!state.recordPaused&&state.mode==="drive";
      const replay=button("replayFresh",()=>{
        const id=state.replayId, expected=assertion.value.trim();
        if(!canReplay||!expected||running)return;
        dialog(t("replayFresh"),[hint(t("browserNote")),el("code","",state.replayUrl),
          ...state.recordedSteps.map(s=>el("code","",s.action+" "+s.target)),
          label("independentAssertion",el("b","",expected))],"approve",async()=>{
          $("modal").close();
          if(state.replayId!==id||running||state.linkedCase||state.mode!=="drive")return;
          running="computer";exportable=false;state.live=true;emptyPolls=0;redraw();
          try{
            await studio("run",{backend:"deterministic_only",mode:"drive",reviewed:true,
              replay_id:id,assertion:expected},{allow_browser:true,allow_ai:false});
            state.recordedSteps=[];state.recordAssertion="";state.replayId="";
            await events();
          }catch(err){running="";redraw();reportError(err)}
        });
      },"primary");
      replay.id="reviewRecordingBtn";
      replay.disabled=!canReplay||!!running||!assertion.value.trim();
      assertion.disabled=!canReplay||!!running;
      assertion.oninput=()=>{state.recordAssertion=assertion.value;replay.disabled=!assertion.value.trim()||!canReplay};
      const discardBtn=button("discardChanges",async()=>{
        try{
          await studio("record-discard");
          state.recordedSteps=[];state.recordAssertion="";state.recordPaused="";redraw();
        }catch(err){reportError(err)}
      },"quiet");
      discardBtn.id="recordDiscardBtn";
      const list=el("div","card recordCard",
        el("div","line",chip(t("recordDraft")+" ("+state.recordedSteps.length+") · "+t("unverified"),"badgeMuted")),
        ...state.recordedSteps.map((s,i)=>el("span","line",chip(String(i+1)),el("code","",`${s.action} ${s.target}${s.value?" "+s.value:""}`))),
        el("label","blockField",el("span","",t("independentAssertion")),assertion),
        el("div","actionsRow",canReplay?replay:hint(t("recordMappingHint")),discardBtn));
      studioBanner??=el("div","scopeNote");
      studioBanner.append(list);
    }
    if(!direct)composer.append(el("div","browserBar",label("turns",turns)));
  }
  const draft=Object.assign(el("textarea"),{value:state.draft,maxLength:16000,placeholder:t(chat?"typeHere":"goal"),rows:3});
  draft.setAttribute("aria-label",draft.placeholder);
  const urlChip=!chat?chip("","badgeMuted"):null;
  if(urlChip){
    urlChip.id="cuDetectedUrlChip";
    const syncUrlChip=()=>{
      const found=extractGoalUrl(state.draft);
      urlChip.hidden=!found;
      if(found){urlChip.textContent=t("detectedUrl")+": "+found;urlChip.title=found;}
    };
    syncUrlChip();
    draft.oninput=()=>{state.draft=draft.value;syncUrlChip()};
  }else{
    draft.oninput=()=>state.draft=draft.value;
  }
  draft.onkeydown=e=>{
    if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229&&!e.repeat){e.preventDefault();send.click()}
  };
  const buttons=el("div","line composeActions");
  if(!chat){
    const modeLabel=m=>t(m==="dry-run"?"dryRun":(m==="read-only"?"inspect":"standardMode"));
    const modeOrder=["drive","read-only","dry-run"];
    const modeBtn=button(state.mode==="dry-run"?"dryRun":(state.mode==="read-only"?"inspect":"standardMode"),()=>{
      const idx=modeOrder.indexOf(state.mode);
      state.mode=modeOrder[(idx+1)%modeOrder.length];
      redraw();
    },"quiet");
    modeBtn.id="cuModeCycleBtn";
    modeBtn.title=modeLabel(state.mode);
    modeBtn.disabled=!!running;
    const panelBtn=button(panelViewMode==="compact"?"fullPanel":"compactPanel",()=>{
      const next=panelViewMode==="compact"?"full":"compact";
      togglePanelViewMode(next);
      studio("panel-visibility",{visible:next==="compact"}).catch(err=>reportError(err));
      redraw();
    },"quiet","expand");
    panelBtn.id="cuPanelToggleBtn";
    const voiceBtn=button("voiceInput",()=>openVoiceReview(state,draft),"quiet");
    voiceBtn.id="cuVoiceBtn";
    voiceBtn.disabled=!!running;
    const file=input("file",{accept:".xlsx,.md",hidden:true});
    const upload=async f=>{
      if(attaching)return;
      if(!f||!f.size||f.size>5*1024*1024)return toast(t("fileError"),true);
      attaching=true;redraw();
      try{
        const reader=new FileReader();
        const encoded=await new Promise((resolve,reject)=>{
          reader.onload=()=>resolve(reader.result.split(",")[1]);reader.onerror=()=>reject(reader.error);
          reader.readAsDataURL(f);
        });
        const result=await studio("upload",{name:f.name,data:encoded});
        state.file={name:f.name,path:result.testcase_path};
      }catch(err){reportError(err)}finally{attaching=false;redraw()}
    };
    file.onchange=()=>upload(file.files[0]);
    composer.ondragover=e=>e.preventDefault();
    composer.ondrop=e=>{e.preventDefault();upload(e.dataTransfer.files[0])};
    const attach=button(attaching?"updating":"attach",()=>file.click(),"quiet","add");
    attach.disabled=attaching;buttons.append(file,attach,modeBtn,voiceBtn,panelBtn);
    if(urlChip)composer.append(urlChip);
    if(state.file){
      const remove=button("",()=>{state.file=null;redraw()},"quiet","close");
      remove.title=t("fileRemove");remove.append(truncate(state.file.name));buttons.append(remove);
    }
  }
  if(!direct){
    const skills=button("skills",()=>{chosen=new Set(state.skills);switchTab("skills")},"quiet","skills");
    skills.append(chip(state.skills.length));skills.title=state.skills.join(", ");buttons.append(skills);
    if(state.skills.length)composer.insertBefore(el("div","guideNames",state.skills.join(" · ")),composer.firstChild);
  }
  buttons.append(el("span","spacer"));
  if(!chat&&exportable&&!running)buttons.append(button("export",async()=>{
    try{
      const result=await studio("export");exportable=false;redraw();
      dialog(t("export"),[el("pre","",result.files.join("\n"))]);
    }catch(err){reportError(err)}
  },"","save"));
  if(running){
    const stop=button("stop",()=>stopActiveRun(),"panic","stop");
    stop.title=t("stopHint");buttons.append(stop);
  }
  const send=button(chat?"send":"run",()=>{
    if(!state.draft.trim()&&!state.file)return draft.focus();
    if(chat)return submitTurn(tab,state);
    if(!Number.isInteger(state.turns)||state.turns<1||state.turns>50)return toast(t("invalid"),true);
    if(computerUseAllowed())return submitTurn(tab,state);
    const fields=[hint(t("browserNote")),el("b","",providerName(provider?.resolved||state.source))];
    if(!direct)fields.push(hint(t("shareBrowser")));
    fields.push(hint(t("rememberComputerUse")));
    dialog(t("browserConsent"),fields,"approve",()=>{
      rememberComputerUse();
      $("modal").close();
      submitTurn(tab,state);
    });
  },"primary","send");
  send.disabled=state.recording||!!running||(!direct&&!provider)||attaching;
  buttons.append(send);
  composer.append(draft,buttons);
  const decision=pending&&!chat?approval():null;
  const focused=document.activeElement===$(tab).querySelector("textarea");
  const selection=focused?[document.activeElement.selectionStart,document.activeElement.selectionEnd]:null;
  $(tab).replaceChildren(bar,...(studioBanner?[studioBanner]:[]),feed,...(progressCard?[progressCard]:[]),...(decision?[decision]:[]),composer);
  if(focused){draft.focus();draft.setSelectionRange(...selection)}
  feed.scrollTop=feed.scrollHeight;
}

function message(event){
  const userGoal=event.event==="user_goal";
  const mine=event.event==="chat_start"||userGoal, chat=mine||event.event==="chat_done";
  const isQuotaBlocked=event.quota_exhausted===true||event.error_code==="CU_E010_QUOTA_EXHAUSTED"||event.reason==="quota_exhausted";
  const title=chat?(mine?t("me"):"Synapse"):(isQuotaBlocked?t("providerQuota"):t(event.event==="done"?(event.live?"complete":"simulated"):event.event));
  const node=el("div","message"+(mine?" mine":""),el("strong","",title));
  if(event.event==="chat_error")node.append(hint(t("aiError")+" · "+event.reason));
  else if(userGoal)node.append(el("div","answer",event.text));
  else if(mine)node.append(hint([providerName(event.backend),event.model,...event.skills].filter(Boolean).join(" · ")),el("div","answer",event.text));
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
    const info=[event.turn?t("turn")+" "+event.turn:null,event.action,event.target,event.stage?t(event.stage):null,localizeWorkerReason(event.reason),
      event.mode?modeName(event.mode):null,event.resolved?providerName(event.resolved):null,event.step,
      event.steps==null?null:t("steps")+" "+event.steps,
      event.ok==null||isQuotaBlocked?null:t(event.ok?(event.live?"pass":"simulated"):"fail"),event.latency_ms==null?null:ms(event.latency_ms),
      event.passed_steps==null||isQuotaBlocked?null:t(event.live?"pass":"simulated")+" "+event.passed_steps,
      event.evidence_chain_valid==null||!event.live||event.ok===false||event.failed_steps>0||event.event==="error"||isQuotaBlocked?null:t(event.evidence_chain_valid?"verified":"unverified"),
      event.console_errors==null?null:"Console "+event.console_errors,event.network_errors==null?null:"Network "+event.network_errors];
    node.append(el("span","",info.filter(x=>x!=null).join(" · ")));
    if(event.screenshot){
      const thumbnail=button("shot",null,"thumbnail");
      thumbnail.disabled=true;
      node.append(thumbnail);
      event.image??=studio("screenshot",{file:event.screenshot});
      event.image.then(result=>{
        const picture=()=>Object.assign(el("img"),{src:result.src,alt:t("shot")});
        thumbnail.replaceChildren(picture());thumbnail.disabled=false;
        thumbnail.onclick=()=>dialog(t("shot"),[picture()],null,null,true);
      }).catch(()=>{thumbnail.textContent=t("unavailable")});
    }
  }
  return node;
}
function approval(){
  const confirm=async approved=>{
    try{await studio("confirm",{approved,confirmation_id:pending.confirmation_id});pending=null;redraw()}
    catch(err){reportError(err)}
  };
  return el("div","approval",el("b","",t("needs_human")),hint(pending.bug_draft||t("approvalHint")+" "+localizeWorkerReason(pending.reason)),
    el("div","line",button("decline",()=>confirm(false)),button(pending.bug_draft?"approvePost":"continueRun",()=>confirm(true),"primary")));
}
async function submitTurn(tab,state){
  if(running)return;
  state.startedAt=performance.now();
  const chat=tab==="chat", provider=providers.get(state.source);
  const body={goal:state.draft,backend:state.source,model:state.model,effort:state.effort,fast:state.fast,
    skills:provider?state.skills:[],resolved:provider?.resolved||"host_mcp",language};
  if(!chat){
    Object.assign(body,{mode:state.mode,max_turns:state.turns,testcase_path:state.file?.path});
    if(state.url)body.url=state.url;
    state.log=[{event:"user_goal",text:state.draft||state.file?.name||"",mode:state.mode}];
    state.live=body.mode==="drive";state.replayId="";exportable=false;
  }
  activeRunSeq++;
  lastRunSeq=activeRunSeq;
  emptyPolls=0;paused=false;lastRunError=false;
  lastRunMetrics={ttfa_ms:null,plan_ms:null,first_action_ms:null,verify_ms:null,ipc_ms:null,total_ms:null,step_ms:null,phase:chat?"phaseWorking":"desktopPlanning",provider_used:body.backend||"",action_mode:"",waiting_reason:"",outcome:"",resume_available:false};
  running=tab;redraw();
  try{
    const ipcT0=performance.now();
    await studio(chat?"chat":"run",body,{allow_ai:!!provider,allow_browser:!chat});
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
function updateProgressIncremental(){
  const phase=$("livePhase"),metrics=$("liveMetrics"),pBtn=$("pauseResumeBtn");
  if(phase)phase.textContent=paused?t("paused"):(lastRunMetrics.phase?t(lastRunMetrics.phase):t("phaseWorking"));
  if(metrics)metrics.textContent=formatLiveMetrics();
  if(pBtn)pBtn.textContent=t(paused?"resumeRun":"pauseRun");
}
let pollTimer, pollActive=false;
let panelViewMode="full";
function togglePanelViewMode(nextMode){
  const target=nextMode==="compact"?"compact":"full";
  panelViewMode=target;
  try{
    if(typeof document!=="undefined"&&document.body){
      document.body.dataset.panelMode=target;
    }
  }catch(_err){panelViewMode="full"}
  return {panelViewMode,run_seq:lastRunSeq,pending_id:pending?.confirmation_id||null,fallback:panelViewMode==="full"};
}
window.addEventListener("focus",()=>{
  if(running&&pollTimer&&!pollActive){clearTimeout(pollTimer);events()}
});
async function events(){
  if(pollActive)return;
  pollActive=true;
  pollTimer=undefined;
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
      const state=e.chat?chatState:runState;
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
          exportable=false;
        }
      }
      if(e.event==="needs_human"){pending=e;needFullRedraw=true;if(active!=="computer")toast(t("needs_human"),true)}
      if(e.event==="done"&&!isQuota){exportable=e.exportable;lastRunError=false;paused=false;terminalRunSeqs.add(evSeq)}
      // Incremental append avoids rebuilding composer DOM on every event (<10ms update).
      const feed=$(e.chat?"chatFeed":"computerFeed");
      if(feed&&!needFullRedraw){
        const welcome=feed.querySelector(".welcome");if(welcome)welcome.remove();
        feed.append(message(e));
        while(feed.children.length>512)feed.firstElementChild.remove();
        feed.scrollTop=feed.scrollHeight;
      }else{
        needFullRedraw=true;
      }
    }
    if(result.events.length)updateProgressIncremental();
    if(!result.running){
      if(active!==running&&result.events.length)toast(t(running)+" · "+t(result.events.at(-1).event==="done"?"complete":result.events.at(-1).event==="chat_done"?"chat":result.events.at(-1).event));
      running="";pending=null;paused=false;emptyPolls=0;needFullRedraw=true;
    }
    if(needFullRedraw)redraw();
    if(running)pollTimer=setTimeout(events,pending?250:(emptyPolls<5?20:50));
  }catch(err){running="";pending=null;paused=false;lastRunError=true;emptyPolls=0;redraw();reportError(err)}
  finally{pollActive=false}
}
