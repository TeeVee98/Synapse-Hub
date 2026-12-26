// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
const test = require('node:test');
const assert = require('node:assert/strict');
const fs=require('node:fs'), path=require('node:path');
function dashboard() {
  const file=path.join(__dirname,'../src/dashboard.js');
  assert.ok(fs.existsSync(file),'Expected script-free overview');
  return require(file);
}
const report={timestamp:'2026-10-02T09:00:00',total_scripts:20,clean_scripts:18,critical_defects:3,warnings:2,
  health_score_pct:87,all_defects:['private-code']};
const history={is_git_repo:true,window_days:90,analyzed_commits:24,estimated_hours_saved:6.5,
  fake_passes_blocked:2,hard_sleeps_eliminated:7,secret_leaks_prevented:0,weekly_trend:[],findings:['secret-author']};
test('positive aggregates and negative HTML escaping',()=>{
  const {project,render}=dashboard();
  const data={health:project('health',report),roi:project('roi',history)};
  const html=render('/qa/<img onerror=x>',data);
  assert.match(html,/87/);
  assert.match(html,/6\.5/);
  assert.match(html,/default-src 'none'/);
  assert.doesNotMatch(html+JSON.stringify(data),/private-code|secret-author|<img|<script/);
});
test('boundary zero absent or invalid',()=>{
  const {project}=dashboard();
  assert.equal(project('health',{...report,total_scripts:0,clean_scripts:0,critical_defects:0,warnings:0}).state,'empty');
  assert.equal(project('health',{...report,health_score_pct:0}).value.health_score_pct,0);
  for(const bad of [null,{}, {...report,health_score_pct:101},{...report,clean_scripts:-1}]) assert.throws(()=>project('health',bad));
  assert.equal(project('roi',{is_git_repo:false}).state,'unavailable');
});
test('resilience duplicate refresh, untrusted and partial failure',async()=>{
  const {Dashboard}=dashboard();
  let calls=0;
  const api={workspace:{isTrusted:true}};
  const panel=new Dashboard(api,{json:async(_,name)=>{calls++;if(name==='roi')throw Error('sensitive');return report;}});
  panel.root='/project';
  await Promise.all([panel.refresh(),panel.refresh()]);
  assert.equal(calls,2);
  assert.equal(panel.data.health.value.health_score_pct,87);
  assert.equal(panel.data.roi.state,'unavailable');
  api.workspace.isTrusted=false;
  await panel.refresh();
  assert.equal(calls,2);
  assert.equal(panel.data.health.state,'untrusted');
  panel.dispose();
});

test('reject malformed dates, counts, time estimates and week labels',()=>{
  const {project}=dashboard();
  for (const delta of [{timestamp:null},{timestamp:'invalid'},{health_score_pct:-1},
    {health_score_pct:null},{clean_scripts:21},{warnings:1.5},{timestamp:new Date(Date.now()+3600000).toISOString()}])
    assert.throws(()=>project('health',{...report,...delta}));
  for (const delta of [{estimated_hours_saved:null},{estimated_hours_saved:-1},{is_git_repo:1},
    {weekly_trend:null},{weekly_trend:[{week:'not a week',defects_prevented:1}]},
    {weekly_trend:[{week:'2026-W01',defects_prevented:-1}]},{weekly_trend:[{week:'2026-W99',defects_prevented:1}]}])
    assert.throws(()=>project('roi',{...history,...delta}));
  assert.equal(project('roi',{...history,analyzed_commits:0}).state,'empty');
  assert.equal(project('health',{...report,timestamp:new Date(0).toISOString()}).state,'stale');
});
test('cached totals are scoped by folder and hidden until trusted',async()=>{
  const {Dashboard,project,render}=dashboard();
  const old={health:project('health',report),roi:project('roi',history)};
  const api={workspace:{isTrusted:true}};
  const panel=new Dashboard(api,{}, {get:k=>k==='overview.v1./first'?old:undefined});
  panel.select('/first');
  assert.match(render(panel.root,panel.data),/Last known/);
  assert.equal(panel.data.health.value.clean_scripts,18);
  panel.select('/second');
  assert.equal(panel.data.roi.state,'loading');
  api.workspace.isTrusted=false;
  panel.select('/first');
  assert.equal(panel.data.health.state,'untrusted');
  assert.doesNotMatch(render(panel.root,panel.data),/6\.5/);
  panel.dispose();
});

test('overview follows editor locale while retaining raw workspace names and evidence',()=>{
  const {project,render}=dashboard();
  const values={health:project('health',report),roi:project('roi',history)};
  const vi=render('/qa/Warnings',values,false,'vi-VN');
  assert.match(vi,/<html lang="vi">/);
  assert.match(vi,/>Warnings /);
  assert.doesNotMatch(vi,/>Warnings<|<script/);
  assert.ok(vi.includes('24 commit')&&vi.includes('90 ng\u00e0y'));
  const fallback=render('/qa/Demo',values,false,'unknown');
  assert.match(fallback,/<html lang="en">/);
  assert.ok(fallback.includes('24 commits')&&fallback.includes('90 days'));
  const empty=render('',{roi:{state:'unavailable'},health:{state:'empty'}},true,'vi');
  assert.ok(!empty.includes('Unavailable')&&!empty.includes('No data'));
});
