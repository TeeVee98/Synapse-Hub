// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
"use strict";

function queueCard(titleKey,value,descKey,actionKey,action,supported=true){
  const card=el("div","queueCard");
  card.dataset.supported=String(supported);
  const head=el("div","queueHead",el("span","",t(titleKey)),supported?chip(t("offlineReady")):chip(t("priorityP0"),"badgeMuted"));
  const btn=button(actionKey,action,supported?"primary":"",supported?"right":"lock");
  btn.disabled=!supported;
  if(!supported)btn.title=t("phaseNotReady");
  card.append(head,el("strong","",value),el("p","",t(descKey)),btn);
  return card;
}
function renderDashboard(){
  if(!data.entries.length){
    const connectBtn=button("connectReports",addDialog,"primary","add");
    const createBtn=button("createLocalProject",()=>{},"","projects");
    createBtn.disabled=true;createBtn.title=t("phaseNotReady");
    const importBtn=button("importCases",()=>{},"","sources");
    importBtn.disabled=true;importBtn.title=t("phaseNotReady");
    const cta=el("div","card firstLaunch",
      el("h2","",t("firstLaunchTitle")),
      hint(t("firstLaunchHint")),
      el("div","actionsRow",connectBtn,createBtn,importBtn),
      hint(t("phaseNotReady")),
      el("div","line",...["chat","computer","skills"].map(tab=>button(tab,()=>switchTab(tab),"quiet",tab))));
    $("dashboard").replaceChildren(el("div","title",el("h1","",t("workQueue")),button("add",addDialog,"","add")),cta);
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
  const buildSelect=el("select");buildSelect.id="globalBuildSelect";
  buildSelect.setAttribute("aria-label",t("activeBuild"));
  options(buildSelect,[["",t("allBuilds")]],activeBuild);
  buildSelect.onchange=()=>activeBuild=buildSelect.value;
  const scopeBar=el("div","",scopeSelect,buildSelect);scopeBar.id="globalScope";
  const subsetPending=resultScope?(filter==="pending"&&scope===resultScope?page.matches:data.recent.filter(r=>r.source===resultScope&&r.label==="pending").length):page.pending;
  const scopeNote=el("div","scopeNote",
    resultScope?chip(t("selectedSubset")+": "+project(resultScope)+" · "+format(subsetPending)+" "+t("pending").toLowerCase()):null,
    chip(t("globalTotal")+": "+format(data.observations)+" · "+format(page.pending)+" "+t("pending").toLowerCase(),"badgeMuted"));
  const queueGrid=el("div","queueGrid",
    queueCard("queuePendingReview",format(subsetPending),"reviewProgress","startReview",()=>switchTab("review"),true),
    queueCard("queueResumeRun","—","phaseNotReady","noSupportedAction",()=>{},false),
    queueCard("queueBlockedRetest","—","phaseNotReady","noSupportedAction",()=>{},false),
    queueCard("queueOpenStudio",t("automationStudio"),"browserHint","open",()=>switchTab("computer"),true));
  const recent=data.recent.slice(0,8);
  const progress=Object.assign(el("progress"),{max:page.total||1,value:page.classified});
  progress.setAttribute("aria-label",t("reviewProgress"));
  const side=el("div","sidecards",
    el("div","card panel",el("h3","",t("reviewProgress")),
      el("strong","",format(page.classified)+" / "+format(page.total)),progress,
      hint(format(page.pending)+" "+t("pending").toLowerCase()),
      button("startReview",()=>switchTab("review"),"primary","review")),
    el("div","card panel",el("h3","",t("toolsAssistant")),
      ...["chat","computer","skills"].map(tab=>button(tab,()=>switchTab(tab),"shortcut",tab))));
  const latest=table(["project","code","status","duration"],recent.map(r=>[truncate(project(r.source)),
    el("code","",r.token),chip(t(r.outcome),["fail","error"].includes(r.outcome)?"fail":""),ms(r.duration)]),"emptyResults");
  const titleBar=el("div","between",el("h3","",t("latestTests")),button("view",()=>switchTab("results"),"quiet","right"));
  $("dashboard").replaceChildren(
    el("div","title",el("h1","",t("workQueue")),el("div","line",scopeBar,button("add",addDialog,"","add"))),
    scopeNote,
    queueGrid,
    el("div","overview",el("div","feed",titleBar,latest),side));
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
  providers.clear();catalog=null;loading=null;
  for(const state of [chatState,runState])resetModel(state);
  showStudio(active);
}
let escapeTime=-1000;
document.addEventListener("keydown",event=>{
  if(!running||event.key!=="Escape"||event.repeat)return;
  const now=performance.now();
  if(now-escapeTime<600){studio("stop").catch(reportError);escapeTime=-1000}
  else{escapeTime=now;toast(t("stopHint"))}
},true);
let catalog, loading, running="", cursor=0, pending, exportable=false, skillFilter="", attaching=false, browserApproved=false, emptyPolls=0;
const names={agy_cli:"Antigravity",codex_cli:"Codex",claude_cli:"Claude Code",ollama_local:"Ollama"};
const providerName=id=>names[id]||t(id==="auto"?"automatic":"direct");
const modeName=mode=>t({"dry-run":"dryRun","read-only":"inspect",drive:"drive"}[mode]);
const reportError=err=>toast(err?.message||t("failedRun"),true);

async function studio(op,body={},flags={}){
  const result=await window.__TAURI__.core.invoke("studio",{input:{op,body,...flags}});
  if(result.error)throw Error(result.message||t(result.error==="invalid"?"failedRun":result.error));
  return result;
}

async function showStudio(tab){
  if(!catalog){
    $(tab).replaceChildren(el("div","empty",el("span","spinner"),t("updating")));
    try{
      loading??=studio("catalog");
      catalog=await loading;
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
function renderSkills(){
  const field=input("search",{value:skillFilter,placeholder:t("findSkill"),required:false});
  field.setAttribute("aria-label",t("findSkill"));
  const grid=el("div","skillList scroll"), count=chip("");
  const update=()=>{
    count.textContent=t("selected")+" "+chosen.size+"/4";
    for(const b of grid.children){
      b.setAttribute("aria-pressed",String(chosen.has(b.dataset.skill)));
      b.disabled=chosen.size>=4&&!chosen.has(b.dataset.skill);
    }
  };
  const populate=()=>{
    skillFilter=field.value;
    const matches=catalog.skills.filter(s=>[s.id,s.domain,s.summary,skillName(s)].join(" ").toLowerCase().includes(skillFilter.trim().toLowerCase()));
    grid.replaceChildren(...matches.map(s=>{
      const b=button("",()=>{
        if(chosen.has(s.id))chosen.delete(s.id);
        else if(chosen.size<4)chosen.add(s.id);
        update();
      },"skill");
      b.dataset.skill=s.id;
      b.append(el("small","line",icon("skills"),s.domain.replace(/^\d+-/,"").replaceAll("-"," ")),el("strong","",skillName(s)),el("span","",language==="vi"?s.id:s.summary));
      return b;
    }));
    update();
    if(!matches.length)grid.append(hint(t("emptySkills")));
  };
  field.oninput=populate;populate();
  $("skills").replaceChildren(el("div","title",el("div","",el("h1","",t("skills")+" · "+catalog.skills.length),hint(t("skillHint"))),
    button("skillApply",()=>applySkills("chat"),"primary","chat")),
    el("div","line skillSearch",el("label","search",icon("search"),field),count,
      button("reset",()=>{chosen.clear();update()},"quiet"),el("span","spacer"),button("skillRun",()=>applySkills("computer"),"","computer")),grid);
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
  dialog(providerName(source),[hint(t("aiNote"))],"approve",async()=>{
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
  if(!state.source)bar.append(hint(t("noProvider")));
  else if(!direct&&!provider){
    const b=button("allowAI",()=>connect(state),"primary","lock");b.id="connect";bar.append(b);
  }else if(provider){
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
        state.recording=Boolean(res.recording);state.recordedSteps=[];state.recordPaused="";exportable=false;redraw();
      }catch(err){reportError(err)}
    },"quiet","review");
    recBtn.id="recordToggleBtn";recBtn.disabled=!!running||state.recording;
    bar.append(recBtn);
    const close=button("closeBrowser",async()=>{
      try{await studio("close-browser");exportable=false;state.recording=false;redraw();toast(t("stopped"))}catch(err){reportError(err)}
    },"quiet","close");
    close.disabled=!!running;bar.append(close);
  }
  const feed=el("div","scroll thread");feed.setAttribute("role","log");
  if(!state.log.length&&!running)feed.append(el("div","welcome",icon(tab),el("h1","",t(chat?"chatTitle":"browserTitle")),hint(t(chat?"chatHint":"browserHint"))));
  for(const event of state.log)feed.append(message(event));
  if(running===tab&&!pending)feed.append(el("div","line waiting",el("span","spinner"),t("working")));
  const composer=el("div","composer card");
  let studioBanner=null;
  if(!chat){
    const turns=input("number",{value:state.turns,min:1,max:50});
    turns.oninput=()=>state.turns=turns.valueAsNumber;
    const modeNote=state.mode==="dry-run"?t("actionSimulate"):state.mode==="read-only"?t("readOnlyMode"):t("liveControlBadge");
    studioBanner=el("div","scopeNote",
      chip(modeNote,state.mode==="drive"?"fail":"badgeMuted"),
      state.linkedCase?chip(`${state.linkedCase.case_id} · v${state.linkedCase.revision}`):null);
    if(state.recording){
      const stopRec=button("stop",async()=>{
        try{
          const res=await studio("record-stop",{steps:state.recordedSteps});
          state.recording=false;state.recordedSteps=res.steps||[];state.recordPaused=res.paused_reason||"";exportable=false;redraw();
        }catch(err){reportError(err)}
      },"panic","stop");
      stopRec.id="recordStopBtn";
      const recBar=el("div","stateBanner warning",
        chip(t("recordReplay"),"fail"),
        state.recordPaused?chip(state.recordPaused,"badgeMuted"):null,
        el("span","spacer"),
        stopRec);
      recBar.id="recordingBanner";
      studioBanner.append(recBar);
    }else if(state.recordedSteps.length){
      const assertion=input("text",{value:state.recordAssertion,placeholder:t("independentAssertion"),maxLength:300,required:false});
      assertion.id="recordAssertionInput";
      assertion.oninput=()=>state.recordAssertion=assertion.value;
      const discardBtn=button("discardChanges",async()=>{
        try{
          await studio("record-discard");
          state.recordedSteps=[];state.recordAssertion="";state.recordPaused="";redraw();
        }catch(err){reportError(err)}
      },"quiet");
      discardBtn.id="recordDiscardBtn";
      const list=el("div","info",
        chip(t("recordDraft")+" · "+t("unverified"),"badgeMuted"),
        ...state.recordedSteps.map((s,i)=>el("span","line",chip(String(i+1)),el("code","",`${s.action} ${s.target}${s.value?" "+s.value:""}`))),
        label("independentAssertion",assertion),
        discardBtn);
      studioBanner.append(list);
    }
    composer.append(el("div","browserBar",
      selector("mode",["drive","read-only","dry-run"].map(m=>[m,modeName(m)]),state.mode,m=>{state.mode=m;redraw()}),direct?null:label("turns",turns)));
  }
  const draft=Object.assign(el("textarea"),{value:state.draft,maxLength:16000,placeholder:t(chat?"typeHere":"goal"),rows:3});
  draft.setAttribute("aria-label",draft.placeholder);
  draft.oninput=()=>state.draft=draft.value;
  draft.onkeydown=e=>{
    if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing&&!e.repeat){e.preventDefault();send.click()}
  };
  const buttons=el("div","line composeActions");
  if(!chat){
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
    attach.disabled=attaching;buttons.append(file,attach);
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
    const stop=button("stop",()=>studio("stop").catch(reportError),"panic","stop");
    stop.title=t("stopHint");buttons.append(stop);
  }
  const send=button(chat?"send":"run",()=>{
    if(!state.draft.trim()&&!state.file)return draft.focus();
    if(chat)return submitTurn(tab,state);
    if(!Number.isInteger(state.turns)||state.turns<1||state.turns>50)return toast(t("invalid"),true);
    if(browserApproved)return submitTurn(tab,state);
    dialog(t("browserConsent"),[hint(t("browserNote")),el("b","",modeName(state.mode)+" · "+providerName(provider?.resolved||state.source)),
      direct?null:hint(t("shareBrowser"))],"approve",()=>{browserApproved=true;$("modal").close();submitTurn(tab,state)});
  },"primary","send");
  send.disabled=!!running||(!direct&&!provider)||attaching;
  buttons.append(send);
  composer.append(draft,buttons);
  const decision=pending&&!chat?approval():null;
  const focused=document.activeElement===$(tab).querySelector("textarea");
  const selection=focused?[document.activeElement.selectionStart,document.activeElement.selectionEnd]:null;
  $(tab).replaceChildren(bar,...(studioBanner?[studioBanner]:[]),feed,...(decision?[decision]:[]),composer);
  if(focused){draft.focus();draft.setSelectionRange(...selection)}
  feed.scrollTop=feed.scrollHeight;
}

function message(event){
  const userGoal=event.event==="user_goal";
  const mine=event.event==="chat_start"||userGoal, chat=mine||event.event==="chat_done";
  const title=chat?(mine?t("me"):"Synapse"):t(event.event==="done"?(event.live?"complete":"simulated"):event.event);
  const node=el("div","message"+(mine?" mine":""),el("strong","",title));
  if(event.event==="chat_error")node.append(hint(t("aiError")+" · "+event.reason));
  else if(userGoal)node.append(hint(modeName(event.mode)),el("div","answer",event.text));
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
    const info=[event.turn?t("turn")+" "+event.turn:null,event.action,event.target,event.reason,
      event.mode?modeName(event.mode):null,event.resolved?providerName(event.resolved):null,event.step,
      event.steps==null?null:t("steps")+" "+event.steps,
      event.ok==null?null:t(event.ok?(event.live?"pass":"simulated"):"fail"),event.latency_ms==null?null:ms(event.latency_ms),
      event.passed_steps==null?null:t(event.live?"pass":"simulated")+" "+event.passed_steps,
      event.evidence_chain_valid==null?null:t(event.evidence_chain_valid?"verified":"unverified"),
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
  return el("div","approval",el("b","",t("needs_human")),hint(pending.bug_draft||t("approvalHint")+" "+pending.reason),
    el("div","line",button("decline",()=>confirm(false)),button(pending.bug_draft?"approvePost":"continueRun",()=>confirm(true),"primary")));
}
async function submitTurn(tab,state){
  if(running)return;
  const chat=tab==="chat", provider=providers.get(state.source);
  const body={goal:state.draft,backend:state.source,model:state.model,effort:state.effort,fast:state.fast,
    skills:provider?state.skills:[],resolved:provider?.resolved||"host_mcp",language};
  if(!chat){
    Object.assign(body,{mode:state.mode,max_turns:state.turns,testcase_path:state.file?.path});
    if(state.url)body.url=state.url;
    state.log=[{event:"user_goal",text:state.draft||state.file?.name||"",mode:state.mode}];
    state.live=body.mode==="drive";exportable=false;
  }
  emptyPolls=0;
  running=tab;redraw();
  try{
    await studio(chat?"chat":"run",body,{allow_ai:!!provider,allow_browser:!chat});
    if(state.draft===body.goal)state.draft="";
    await events();
  }catch(err){running="";redraw();reportError(err)}
}
async function events(){
  try{
    const result=await studio("events",{},{after:cursor});
    cursor=result.cursor;
    emptyPolls=result.events.length?0:emptyPolls+1;
    for(const e of result.events){
      if(e.event==="chat_reset")continue;
      const state=e.chat?chatState:runState;
      e.live=state.live;state.log.push(e);
      if(state.log.length>512)state.log.shift();
      if(e.event==="needs_human"){pending=e;if(active!=="computer")toast(t("needs_human"),true)}
      if(e.event==="done")exportable=e.exportable;
    }
    if(!result.running){
      if(active!==running&&result.events.length)toast(t(running)+" · "+t(result.events.at(-1).event==="done"?"complete":result.events.at(-1).event==="chat_done"?"chat":result.events.at(-1).event));
      running="";pending=null;emptyPolls=0;
    }
    if(result.events.length||!running)redraw();
    if(running)setTimeout(events,pending?350:(emptyPolls<5?40:100));
  }catch(err){running="";pending=null;emptyPolls=0;redraw();reportError(err)}
}
