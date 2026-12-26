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

const VI = {
  "Suite health": "Ch\u1ea5t l\u01b0\u1ee3ng ki\u1ec3m th\u1eed",
  "Health score": "\u0110i\u1ec3m ch\u1ea5t l\u01b0\u1ee3ng",
  "Clean scripts": "K\u1ecbch b\u1ea3n \u0111\u1ea1t chu\u1ea9n",
  "Critical findings": "L\u1ed7i nghi\u00eam tr\u1ecdng",
  "Warnings": "C\u1ea3nh b\u00e1o",
  "Executive ROI": "Hi\u1ec7u qu\u1ea3 ki\u1ec3m th\u1eed",
  "False passes fixed": "Ca \u0111\u1ea1t gi\u1ea3 \u0111\u00e3 x\u1eed l\u00fd",
  "Fixed delays removed": "L\u1ec7nh ch\u1edd c\u1ed1 \u0111\u1ecbnh \u0111\u00e3 b\u1ecf",
  "Secret leaks removed": "L\u1ea7n l\u1ed9 d\u1eef li\u1ec7u \u0111\u00e3 ng\u0103n",
  "Weekly improvements": "C\u1ea3i thi\u1ec7n theo tu\u1ea7n",
  "None recorded": "Ch\u01b0a c\u00f3 d\u1eef li\u1ec7u",
  "No Git repository": "Kh\u00f4ng c\u00f3 kho Git",
  "No tests found": "Kh\u00f4ng t\u00ecm th\u1ea5y ca ki\u1ec3m th\u1eed",
  "No recent Git history": "Kh\u00f4ng c\u00f3 thay \u0111\u1ed5i Git g\u1ea7n \u0111\u00e2y",
  "Reading local data\u2026": "\u0110ang \u0111\u1ecdc d\u1eef li\u1ec7u tr\u00ean m\u00e1y\u2026",
  "Trust this workspace to enable checks.": "C\u1ea7n x\u00e1c nh\u1eadn tin c\u1eady d\u1ef1 \u00e1n \u0111\u1ec3 ki\u1ec3m tra.",
  "Unavailable \u00b7 Check tools and refresh.": "Ki\u1ec3m tra c\u00f4ng c\u1ee5 v\u00e0 l\u00e0m m\u1edbi.",
  "No data": "Ch\u01b0a c\u00f3 d\u1eef li\u1ec7u",
  "Invalid report \u00b7 Refresh to retry.": "B\u00e1o c\u00e1o kh\u00f4ng h\u1ee3p l\u1ec7. H\u00e3y l\u00e0m m\u1edbi \u0111\u1ec3 th\u1eed l\u1ea1i.",
  "Last known \u00b7 ": "L\u1ea7n g\u1ea7n nh\u1ea5t \u00b7 ",
  "Updated ": "C\u1eadp nh\u1eadt ",
  "Open a workspace": "M\u1edf d\u1ef1 \u00e1n",
  "Refreshing\u2026": "\u0110ang l\u00e0m m\u1edbi\u2026",
  "Saved tests": "Ca ki\u1ec3m th\u1eed \u0111\u00e3 l\u01b0u",
  "Project report": "B\u00e1o c\u00e1o d\u1ef1 \u00e1n",
  "estimated saved": "\u01b0\u1edbc t\u00ednh ti\u1ebft ki\u1ec7m",
  "days": "ng\u00e0y",
  "commits": "commit",
  "Open your test folder and save the files, then refresh this view.": "M\u1edf th\u01b0 m\u1ee5c ki\u1ec3m th\u1eed, l\u01b0u c\u00e1c t\u1ec7p r\u1ed3i l\u00e0m m\u1edbi b\u1ea3ng n\u00e0y.",
  "Open a repository with local Git history to see estimates.": "M\u1edf d\u1ef1 \u00e1n c\u00f3 l\u1ecbch s\u1eed Git tr\u00ean m\u00e1y \u0111\u1ec3 xem \u01b0\u1edbc t\u00ednh.",
  "Review the folder first. Only trust projects you recognize.": "Ki\u1ec3m tra th\u01b0 m\u1ee5c tr\u01b0\u1edbc. Ch\u1ec9 c\u1ea5p quy\u1ec1n cho d\u1ef1 \u00e1n b\u1ea1n bi\u1ebft r\u00f5.",
  "Save your tests, then choose Refresh Suite Health and ROI from the Command Palette.": "L\u01b0u k\u1ecbch b\u1ea3n r\u1ed3i ch\u1ecdn Refresh Suite Health and ROI trong b\u1ea3ng l\u1ec7nh.",
  "Open a project folder to get started.": "M\u1edf th\u01b0 m\u1ee5c d\u1ef1 \u00e1n \u0111\u1ec3 b\u1eaft \u0111\u1ea7u."
};

function render(root,data,busy=false,locale='en') {
  const lang=/^vi(?:-|$)/i.test(locale)?'vi':'en';
  const t=label=>lang==='vi'&&Object.hasOwn(VI,label)?VI[label]:label;
  const nonce=randomBytes(18).toString('hex');
  const row=(label,n)=>`<div class="row"><span>${escape(t(label))}</span><strong>${escape(n)}</strong></div>`;
  function tile(title,report,content) {
    const hints={loading:'Reading local data…',untrusted:'Trust this workspace to enable checks.',
      unavailable:'Unavailable · Check tools and refresh.',empty:'No data',invalid:'Invalid report · Refresh to retry.'};
    const stale=report.state==='stale' || Date.now()-report.measuredAt>AGE;
    const mark=title==='Suite health'?'<svg data-hub-icon="shield" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 11l3 3 5-5"/></svg>':'<svg data-hub-icon="reports" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 3v18h18M8 16v-5M13 16V6M18 16v-3"/></svg>';
    return `<section><h2>${mark} ${t(title)}</h2>${report.value ? content(report.value)+
      '<small class="'+(stale?'warning':'')+'">'+t(stale?'Last known · ':'Updated ')+escape(new Date(report.measuredAt).toLocaleString(lang==='vi'?'vi-VN':'en-US'))+'</small>' :
      '<p>'+escape(t(report.reason || hints[report.state]))+'</p>'}</section>`;
  }
  const next=!root?'Open a project folder to get started.':
    data.health.state==='untrusted'?'Review the folder first. Only trust projects you recognize.':
    data.health.state==='empty'?'Open your test folder and save the files, then refresh this view.':
    data.roi.reason==='No Git repository'?'Open a repository with local Git history to see estimates.':
    ['invalid','unavailable','stale'].some(state=>data.health.state===state||data.roi.state===state)?
      'Save your tests, then choose Refresh Suite Health and ROI from the Command Palette.':'';
  return `<!doctype html><html lang="${lang}"><head><meta charset="utf-8">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'nonce-${nonce}'">
  <style nonce="${nonce}">
/* hub:start */
/* Synapse Hub by Thế Vị (@TeeVee98) | MIT */
:root {
  --hub-sans: -apple-system,BlinkMacSystemFont,"Segoe UI",system-ui,sans-serif;
  --hub-mono: ui-monospace,SFMono-Regular,Consolas,monospace;
  --hub-radius: 12px; --hub-control: 8px; --hub-gap: 12px; --hub-speed: 140ms;
  --hub-bg: #080D17; --hub-panel: #0F172E; --hub-rail: #0A1125; --hub-card: #14212E;
  --hub-text: #EDF5FF; --hub-muted: #A1B1C9; --hub-line: #30435F; --hub-border: #627B99;
  --hub-brand: #51F0CE; --hub-on-brand: #04201C; --hub-code: #9EDFFF;
  --hub-pass: #64E59A; --hub-fail: #FF91A0; --hub-warn: #FFD16B;
  --hub-active: #84C4FF; --hub-ai: #CBB5FF; --hub-sim: #A1B1C9;
  --hub-fail-bg: #351A29; --hub-warn-bg: #2E2415; --hub-pass-bg: #10352C;
}
svg[data-hub-icon] {
  width: 1.125em; height: 1.125em; display: inline-block; flex: none;
  vertical-align: -.18em; fill: none; stroke: currentColor; stroke-width: 1.75;
  stroke-linecap: round; stroke-linejoin: round; pointer-events: none;
}
body.vscode-light {
    --hub-bg: #F6F9FD; --hub-panel: #FFFFFF; --hub-rail: #E4EBF9; --hub-card: #E3EBF1;
    --hub-text: #0E2139; --hub-muted: #465D75; --hub-line: #CEDAEA; --hub-border: #667C94;
    --hub-brand: #006C6A; --hub-on-brand: #FFFFFF; --hub-code: #075878;
    --hub-pass: #00633A; --hub-fail: #AF173B; --hub-warn: #874B00;
    --hub-active: #2058BD; --hub-ai: #6035A2; --hub-sim: #465D75;
    --hub-fail-bg: #FFF0F3; --hub-warn-bg: #FFF4D8; --hub-pass-bg: #E0F6EA;
  }
/* hub:end */

  body{padding:0 14px 14px;font:var(--vscode-font-size,13px) var(--vscode-font-family,var(--hub-sans));color:var(--vscode-foreground,var(--hub-text));background:var(--vscode-sideBar-background,var(--hub-rail));overflow-wrap:anywhere}
  header,.row{display:flex;align-items:baseline;justify-content:space-between;gap:8px}
  header,small{display:block;color:var(--vscode-descriptionForeground,var(--hub-muted));font-size:12px}
  header{padding-top:10px}section{padding:var(--hub-gap) 0;border-bottom:1px solid var(--vscode-panel-border,var(--hub-line))}
  h2 svg{margin-right:4px;color:var(--vscode-charts-blue,var(--hub-active))}h2{margin:0 0 12px;font-size:12px;font-weight:600}b{font-size:29px;letter-spacing:-1px;font-weight:500}
  strong,b{font-variant-numeric:tabular-nums}strong{white-space:nowrap}
  .accent{color:var(--vscode-charts-blue,var(--hub-brand))}.alert{color:var(--vscode-errorForeground,var(--hub-fail))}
  .warning{color:var(--vscode-editorWarning-foreground,var(--hub-warn))}
  .row{margin:6px 0}small{margin-top:10px}progress{width:100%;height:7px;accent-color:var(--vscode-charts-blue,var(--hub-brand))}
  summary{cursor:pointer;margin-top:10px}summary:focus-visible{outline:2px solid var(--vscode-focusBorder,var(--hub-brand));outline-offset:2px}
  </style></head><body>
  <header title="${escape(root)}">${escape(path.basename(root)||t('Open a workspace'))} ${busy?' · '+t('Refreshing…'):''}</header>
  ${next?'<p role="status">'+escape(t(next))+'</p>':''}
  ${tile('Suite health',data.health,h=>`<b class="accent">${h.health_score_pct}</b> / 100
  <progress aria-label="${t('Health score')}" max="100" value="${h.health_score_pct}"></progress>
  ${row('Clean scripts',h.clean_scripts+' / '+h.total_scripts)}
  <div class="${h.critical_defects?'alert':''}">${row('Critical findings',h.critical_defects)}</div>
  <div class="${h.warnings?'warning':''}">${row('Warnings',h.warnings)}</div><small>${t('Saved tests')} · ${escape(data.scope&&data.scope!=='Project report'?data.scope:t('Project report'))}</small>`)}
  ${tile('Executive ROI',data.roi,r=>`<b class="accent">${r.estimated_hours_saved} h</b> ${t('estimated saved')}
  <p>${r.analyzed_commits} ${t('commits')} · ${r.window_days} ${t('days')}</p>
  ${row('False passes fixed',r.fake_passes_blocked)}${row('Fixed delays removed',r.hard_sleeps_eliminated)}
  ${row('Secret leaks removed',r.secret_leaks_prevented)}
  <details><summary>${t('Weekly improvements')}</summary>${r.weekly_trend.map(w=>row(w.week,w.defects_prevented)).join('')||t('None recorded')}</details>`)}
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
    if (this.view) this.view.webview.html=render(this.root||'',this.data,!!this.job,this.api.env?.language);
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
