// Synapse Hub by Thế Vị (@TeeVee98) | MIT
"use strict";
const $ = id => document.getElementById(id);
const t = key => VI[key] || key;
const icons = {
  logo:"M12 2 3 5v6q0 7 9 11 9-4 9-11V5z M7.8 11.6l3 3 5.8-6",
  review:"M8 4H5a2 2 0 0 0-2 2v14h16v-7M8 10l4 4L22 3",
  sources:"M3 5h7l2 3h9v12H3z M3 11h18",
  results:"M8 5h13M8 12h13M8 19h13M3 5h.1M3 12h.1M3 19h.1",
  reports:"M3 3v18h18M8 16v-5M13 16V6M18 16v-3",
  shield:"M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 11l3 3 5-5",
  refresh:"M20 11a8 8 0 1 0-2 7M20 4v7h-7",
  settings:"M3 6h5m4 0h9M3 12h11m4 0h3M3 18h3m4 0h11M8 4v4h4V4zM14 10v4h4v-4zM6 16v4h4v-4z",
  search:"M17 10a7 7 0 1 0-14 0 7 7 0 0 0 14 0M15 15l6 6",
  product:"M12 2 3 7v10l9 5 9-5V7z M3 7l9 5 9-5M12 12v10M8 4l9 5",
  automation:"M7 7l-5 5 5 5M17 7l5 5-5 5M14 4 10 20",
  environment:"M3 3h18v13H3z M8 21h8M12 16v5M6 10h3l2-4 3 7 2-3h2",
  data:"M3 6c0-5 18-5 18 0S3 11 3 6v12c0 5 18 5 18 0V6M3 12c0 5 18 5 18 0",
  right:"M9 5l7 7-7 7",left:"M15 5l-7 7 7 7", lock:"M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3",
  expand:"M4 10V4h6M14 4h6v6M20 14v6h-6M10 20H4v-6",
  close:"M6 6l12 12M18 6 6 18",add:"M12 4v16M4 12h16",
  error:"M12 3a9 9 0 1 0 .01 0M12 8v5M12 16v.1",save:"M4 12l5 5L20 6",
  skip:"M5 5l10 7-10 7zM19 5v14",github:"M6 17a5 5 0 0 1 0-10 7 7 0 0 1 13 3 4 4 0 0 1-1 8H6z"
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
const format=n=>Number(n).toLocaleString("vi-VN");
const date=n=>n?new Date(n*86400000).toLocaleDateString("vi-VN",{timeZone:"UTC"}):"—";
const ms=n=>n==null?"—":format(n)+" ms";
const origin=row=>row.origin==="ci"?"CI":t("local");
const invoke=(cmd)=>window.__TAURI__.core.invoke("request",{input:cmd});
const kinds=["product","automation","environment","data"];
const tabs=["review","results","reports","sources"];
let data, page, active, selected, draft, busy=false, toastTimer, resultScope=0, scope=0, filter="pending";
const project=n=>data.projects[n]||t("source")+" #"+n;
function toast(text,problem=false){
  clearTimeout(toastTimer);
  const note=$("notice");
  note.textContent=text;note.hidden=false;note.classList.toggle("problem",problem);
  note.onclick=()=>{note.hidden=true};
  toastTimer=setTimeout(()=>note.hidden=true,problem?7500:1900);
}
function switchTab(tab){
  if(!data || !tabs.includes(tab))return;
  for(const name of tabs){
    $(name).hidden=name!==tab;
    $("tab-"+name).setAttribute("aria-selected",String(name===tab));
    $("tab-"+name).tabIndex=name===tab?0:-1;
  }
  active=tab;
}
function lock(value){
  busy=value;
  $("refresh").classList.toggle("working",value);
  document.querySelectorAll("#refresh,#settings,#filter,#scope,#query,#prev,#next,#queue,#detail,#sources,dialog form").forEach(e=>e.inert=value);
}
async function perform(fn){
  if(busy)return;
  lock(true);
  try{await fn()}
  catch(err){
    const text=t(VI[err]?err:"unavailable");
    if($("modal").open){
      const errBox=$("formError");if(errBox)errBox.textContent=text;
    }else if(!data){
      $("boot").replaceChildren(icon("error"),text,button("refresh",refresh,"primary"));
    }else toast(text,true);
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
  switchTab(active||(page.total?"review":"sources"));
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
function loadQueue(result,preferred){
  page=result;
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
  const meta=el("div","meta",chip(row.outcome.toUpperCase(),"fail"),truncate(project(row.source)), [origin(row),date(row.day),ms(row.duration)].join(" · "),
    el("span","spacer"),row.label==="pending"?null:el("b","positive",t(row.label)));
  const headline=el("h1","",title(row));headline.id="caseTitle";headline.title=title(row);
  const retry=row.retry?t("retry")+" · "+t(row.retry):t("noRetry");
  const sub=el("div","meta",el("span",row.retry==="pass"?"positive":"",retry),"· "+t("occurrences")+" "+row.occurrences,
    el("span","spacer"),el("span","muted","#"+row.token));
  const error=row.detail?.message||t("noMessage");
  const expand=button("details",()=>dialog(t("failure"),[el("h3","",title(row)),hint([project(row.source),origin(row),date(row.day),row.id.slice(0,5)+"/"+(row.position+1),row.token].join(" · ")),el("pre","",error),hint(t("errorHint"))],null,null,true),"quiet","expand");
  expand.id="expand";
  const box=el("div","errorbox",el("div","between",el("div","line",icon("error"),t("failure")),expand),el("pre","",error));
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
function table(headers,rows,emptyKey){
  const head=el("tr","",...headers.map(key=>el("th","",t(key))));
  const body=el("tbody","",...rows.map(cells=>el("tr","",...cells.map(cell=>el("td","",cell)))));
  return rows.length?el("div","card scroll",el("table","",el("thead","",head),body)):
    el("div","card empty",icon("reports"),t(emptyKey));
}
function selectScope(source,tab){
  if(busy)return;
  perform(async()=>{
    const snap=await invoke({op:"view",source});
    resultScope=source;
    data.recent=snap.recent;data.reports=snap.reports;
    renderTables();if(active==="sources")switchTab(tab);
  });
}
function renderTables(){
  for(const tab of ["results","reports"]){
    const select=el("select");select.setAttribute("aria-label",t("project"));
    const ids=[...new Set(data.entries.map(e=>e.scope))];
    options(select,[[0,t("allProjects")],...ids.map(id=>[id,project(id)])],resultScope);
    select.onchange=()=>{const id=Number(select.value);select.value=resultScope;selectScope(id,tab)};
    const results=tab==="results";
    const titleBar=el("div","title",el("div","",el("h1","",t(results?"recent":"latest")),results?null:el("small","",t("reportHint"))),select);
    const content=results?table(["project","code","status","origin","duration","attempt","date"],
      data.recent.map(row=>[truncate(project(row.source)),el("code","",row.token),
        chip(t(row.outcome),["fail","error"].includes(row.outcome)?"fail":""),origin(row),ms(row.duration),row.attempt||"—",date(row.day)]),"emptyResults"):
      table(["project","format","origin","requests","failed","average","P95","date"],
        data.reports.map(row=>[truncate(project(row.source)),el("div","",row.framework,el("small","",row.format)),origin(row),
          row.requests==null?"—":format(row.requests),row.failures??"—",ms(row.avg),ms(row.p95),date(row.day)]),"emptyReports");
    $(tab).replaceChildren(titleBar,content);
  }
}
function renderSources(){
  const stats=el("div","stats");
  for(const [key,value,glyph] of [["collected",format(data.observations),"results"],["archives",format(data.archives),"github"],
    ["used",(data.used/1048576).toFixed(1)+" / "+data.limit/1048576+" MiB","data"]]){
    stats.append(el("div","card stat",icon(glyph),el("div","",el("small","",t(key)),el("b","",value))));
  }
  const add=button("add",addDialog,"primary","add");add.id="add";
  const pause=button(data.enabled?"pause":"resume",()=>edit({op:data.enabled?"pause":"resume"}));
  const rows=data.entries.map(entry=>{
    const info=el("div","",el("b","",truncate(project(entry.scope))),truncate(entry.name,"muted"));
    const last=entry.at?new Date(entry.at*1000).toLocaleString("vi-VN",{dateStyle:"short",timeStyle:"short"}):t("never");
    const remove=button("remove",()=>dialog(t("confirm"),[el("h3","",project(entry.scope)),hint(entry.name),hint(t("preserve"))],
      "remove",()=>edit({op:"remove",id:entry.id})),"quiet");
    return [info,el("div","line",icon(entry.ci?"github":"sources"),entry.ci?"GitHub":t("local")),
      chip(entry.kind==="auto"?t("auto"):entry.kind.toUpperCase()),entry.issue?chip(t("issue"),"fail"):last,
      el("div","line",button("view",()=>selectScope(entry.scope,"results")),remove)];
  });
  $("sources").replaceChildren(el("div","title",el("h1","",t("sourceList")),el("div","line",pause,add)),stats,
    table(["project","source","format","lastCheck",""],rows,"emptySources"));
}
function dialog(title,fields,ok,submit,wide=false){
  const modal=$("modal");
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
  dialog(t("configure"),[hint(t("schedule")),label(t("limit")+" (MiB)",field),hint(t("retention")),
    button(data.enabled?"pause":"resume",()=>edit({op:data.enabled?"pause":"resume"}))],
    "apply",()=>edit({op:"limit",mib:field.valueAsNumber}));
}
function addDialog(){
  const detect=button("detect",()=>pick(true),"choice","search");detect.id="detect";
  dialog(t("add"),[hint(t("access")),detect,button("folder",()=>pick(false),"choice","sources"),
    button("GitHub Actions",githubDialog,"choice","github")]);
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
function init(){
  document.querySelectorAll("[data-icon]").forEach(e=>e.append(icon(e.dataset.icon)));
  document.querySelectorAll("[data-t]").forEach(e=>e.textContent=t(e.dataset.t));
  document.querySelectorAll("[data-tip]").forEach(e=>{e.title=t(e.dataset.tip);e.setAttribute("aria-label",e.title)});
  tabs.forEach(tab=>{
    const b=button(tab,()=>switchTab(tab),"",tab);
    b.id="tab-"+tab;b.setAttribute("role","tab");b.setAttribute("aria-controls",tab);
    $(tab).setAttribute("role","tabpanel");$(tab).setAttribute("aria-labelledby",b.id);
    if(tab==="review"){const count=el("small");count.id="pendingCount";b.append(count)}
    document.querySelector("nav").append(b);
  });
  options($("filter"),["pending","reviewed","all",...kinds].map(key=>[key,t(key)]),filter);
  $("query").placeholder=t("search");$("query").setAttribute("aria-label",t("search"));
  $("query").oninput=()=>{if(!busy)renderQueue()};
  $("scope").onchange=$("filter").onchange=()=>changePage();
  $("prev").onclick=()=>changePage(page.page-1);$("next").onclick=()=>changePage(page.page+1);
  $("modal").onclose=()=>{if(!$("modal").open)$("modal").replaceChildren()};
  $("refresh").onclick=refresh;$("settings").onclick=()=>{if(data)settings()};
  document.addEventListener("keydown",event=>{
    if(active==="review" && !$("modal").open && !busy && !event.repeat &&
       (event.ctrlKey||event.metaKey) && event.key==="Enter"){
      event.preventDefault();$("save")?.click();return;
    }
    if(!data||$("modal").open||event.ctrlKey||event.altKey||event.metaKey)return;
    if(event.target.closest("nav")&&["ArrowRight","ArrowLeft"].includes(event.key)){
      event.preventDefault();const i=(tabs.indexOf(active)+(event.key==="ArrowRight"?1:3))%4;
      switchTab(tabs[i]);$("tab-"+active).focus();return;
    }
    if(active!=="review"||busy||event.target.closest("input,select")||event.repeat)return;
    if(/^[1-4]$/.test(event.key))document.querySelectorAll(".options button")[Number(event.key)-1]?.click();
  });
  refresh();
}
init();
