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
