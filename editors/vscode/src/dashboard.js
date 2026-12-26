// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
'use strict';
const path = require('node:path');
const fs = require('node:fs/promises');
const {randomBytes} = require('node:crypto');
const validCount = n => Number.isSafeInteger(n) && n >= 0;
const escape = value => String(value).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')
  .replace(/"/g,'&quot;').replace(/'/g,'&#39;');
const AGE = 300000;
const both = state => ({health:{state},roi:{state}});

function project(name,report) {
  if (!report || typeof report !== 'object') throw Error('Invalid report');
  const health = name==='health';
  if (!health && report.is_git_repo===false) return {state:'unavailable',reason:'No Git repository'};
  const keys = health ? ['total_scripts','clean_scripts','warnings','critical_defects'] :
    ['analyzed_commits','window_days','fake_passes_blocked','hard_sleeps_eliminated','secret_leaks_prevented'];
  if (!keys.every(k=>validCount(report[k]))) throw Error('Invalid count');
  const value = Object.fromEntries(keys.map(k=>[k,report[k]]));
  let measuredAt = Date.now();
  if (health) {
    const score = report.health_score_pct;
    measuredAt = Date.parse(report.timestamp);
    if (typeof report.timestamp!=='string' || !Number.isFinite(measuredAt) || measuredAt > Date.now() + AGE ||
        !Number.isFinite(score) || score<0 || score>100 || value.clean_scripts>value.total_scripts) throw Error('Invalid health');
    if (!value.total_scripts) return {state:'empty',reason:'No tests found'};
    value.health_score_pct=score;
  } else {
    const hours=report.estimated_hours_saved;
    if (report.is_git_repo!==true || !Number.isFinite(hours) || hours<0 || !Array.isArray(report.weekly_trend)) throw Error('Invalid ROI');
    if (!value.analyzed_commits) return {state:'empty',reason:'No recent Git history'};
    value.estimated_hours_saved=hours;
    value.weekly_trend=report.weekly_trend.slice(-6).map(({week,defects_prevented})=>{
      if (!/^\d{4}-W(?:0[1-9]|[1-4]\d|5[0-3])$/.test(week) || !validCount(defects_prevented)) throw Error('Invalid trend');
      return {week,defects_prevented};
    });
  }
  return {value,measuredAt,state:Date.now()-measuredAt>AGE?'stale':'ready'};
}

function render(root,data,busy=false) {
  const nonce=randomBytes(18).toString('hex');
  const row=(label,n)=>`<div class="row"><span>${escape(label)}</span><strong>${escape(n)}</strong></div>`;
  function tile(title,t,content) {
    const hints={loading:'Reading local data…',untrusted:'Trust this workspace to enable checks.',
      unavailable:'Unavailable · Check tools and refresh.',empty:'No data',invalid:'Invalid report · Refresh to retry.'};
    const stale=t.state==='stale' || Date.now()-t.measuredAt>AGE;
    return `<section><h2>${title}</h2>${t.value ? content(t.value)+
      '<small>'+(stale?'Last known · ':'Updated ')+escape(new Date(t.measuredAt).toLocaleString())+'</small>' :
      '<p>'+escape(t.reason || hints[t.state])+'</p>'}</section>`;
  }
  return `<!doctype html><html lang="en"><head><meta charset="utf-8">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'nonce-${nonce}'">
  <style nonce="${nonce}">
  body{padding:0 14px 14px;font:var(--vscode-font-size) var(--vscode-font-family);color:var(--vscode-foreground);overflow-wrap:anywhere}
  header,.row{display:flex;align-items:baseline;justify-content:space-between;gap:8px}
  header,small{display:block;color:var(--vscode-descriptionForeground);font-size:11px}
  header{padding-top:10px}section{padding:14px 0;border-bottom:1px solid var(--vscode-panel-border,rgba(139,172,245,0.28))}
  h2{margin:0 0 8px;font-size:12px;font-weight:600}b{font-size:29px;letter-spacing:-1px;font-weight:500}
  strong,b{font-variant-numeric:tabular-nums}strong{white-space:nowrap}
  .accent{color:var(--vscode-charts-blue,#51F0CE)}.alert{color:var(--vscode-errorForeground,#FB7185)}
  .row{margin:6px 0}small{margin-top:10px}progress{width:100%;height:7px;accent-color:var(--vscode-charts-blue,#51F0CE)}
  summary{cursor:pointer;margin-top:10px}summary:focus-visible{outline:1px solid var(--vscode-focusBorder)}
  </style></head><body>
  <header title="${escape(root)}">${escape(path.basename(root)||'Open a workspace')} ${busy?' · Refreshing…':''}</header>
  ${tile('Suite health',data.health,h=>`<b class="accent">${h.health_score_pct}</b> / 100
  <progress aria-label="Health score" max="100" value="${h.health_score_pct}"></progress>
  ${row('Clean scripts',h.clean_scripts+' / '+h.total_scripts)}
  <div class="${h.critical_defects?'alert':''}">${row('Critical findings',h.critical_defects)}</div>
  ${row('Warnings',h.warnings)}<small>Saved tests · ${escape(data.scope||'Project report')}</small>`)}
  ${tile('Executive ROI',data.roi,r=>`<b class="accent">${r.estimated_hours_saved} h</b> estimated saved
  <p>${r.analyzed_commits} commits · ${r.window_days} days</p>
  ${row('False passes fixed',r.fake_passes_blocked)}${row('Fixed delays removed',r.hard_sleeps_eliminated)}
  ${row('Secret leaks removed',r.secret_leaks_prevented)}
  <details><summary>Weekly improvements</summary>${r.weekly_trend.map(w=>row(w.week,w.defects_prevented)).join('')||'None recorded'}</details>`)}
  </body></html>`;
}

class Dashboard {
  constructor(api,runner,storage) {
    this.api=api;
    this.runner=runner;
    this.storage=storage;
    this.data=both('loading');
  }
  draw() {
    if (this.view) this.view.webview.html=render(this.root||'',this.data,!!this.job);
  }
  select(root) {
    this.cancel();
    this.root=root;
    this.key='overview.v1.'+root;
    this.data=this.api.workspace.isTrusted && root ? this.storage?.get(this.key) || both('loading') : both('untrusted');
    this.draw();
    if (this.view?.visible) return this.refresh();
  }
  resolveWebviewView(view) {
    this.view=view;
    view.webview.options={enableScripts:false,localResourceRoots:[]};
    view.onDidChangeVisibility(()=>view.visible ? this.refresh() : this.cancel());
    view.onDidDispose(()=>{this.cancel();this.view=null;});
    this.draw();
    return this.refresh();
  }
  async load(name,root,signal) {
    if (name==='roi') return this.runner.json(root,'roi',['.','--since','90','--max-commits','100','--json'],signal);
    const file=path.join(root,'reports','infer_linter_report.json');
    try {
      const stat=await fs.stat(file);
      if (stat.isFile() && stat.size<=8*1024*1024 && Date.now()-stat.mtimeMs<AGE &&
          (await fs.realpath(file)).startsWith(await fs.realpath(root)+path.sep)) {
        const report=JSON.parse(await fs.readFile(file,'utf8'));
        if (project(name,report).state==='ready') {
          if (!signal.aborted) this.data.scope='Project report';
          return report;
        }
      }
    } catch (error) {
      if (error.code!=='ENOENT') this.runner.output?.appendLine('Ignoring unreadable suite report.');
    }
    const targets=['tests','e2e','cypress/e2e','cypress','Scripts','test'];
    let scope='.';
    for (const candidate of targets) {
      try { if ((await fs.lstat(path.join(root,candidate))).isDirectory()) { scope=candidate; break; } }
      catch (error) { if (error.code!=='ENOENT') throw error; }
    }
    const report=await this.runner.json(root,'lint',[scope,'--repo','.', '--format','json'],signal);
    if (!signal.aborted) this.data.scope=scope;
    return report;
  }
  refresh() {
    if (!this.api.workspace.isTrusted || !this.root) {
      this.cancel();
      this.data=both(this.root?'untrusted':'empty');
      this.draw();
      return;
    }
    if (this.job) return this.job;
    const controller=new AbortController();
    this.controller=controller;
    const {signal}=controller;
    this.job=Promise.all(['health','roi'].map(async name=>{
      let tile;
      try { tile=project(name,await this.load(name,this.root,signal)); }
      catch (error) {
        const previous=this.data[name];
        tile=previous.value ? {...previous,state:'stale'} : {state:'unavailable'};
        if (!signal.aborted) this.runner.output?.appendLine(name+' refresh failed. Check Python and the workspace.');
      }
      if (!signal.aborted) { this.data[name]=tile;this.draw(); }
    })).then(async()=>{
      if (signal.aborted) return;
      this.job=null;
      this.draw();
      await this.storage?.update(this.key,this.data);
    });
    this.draw();
    return this.job;
  }
  cancel() { this.controller?.abort();this.job=null; }
  dispose() { this.cancel(); this.view=null; }
}
module.exports={Dashboard,render,project};
