// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs'), path=require('node:path'), os=require('node:os');
function setup(t) {
  const file=path.join(__dirname,'../src/cliRunner.js');
  assert.ok(fs.existsSync(file),'Require a trusted argv transport');
  const {Runner} = require(file);
  const {initWizard} = require('../src/initWizard');
  const root=fs.mkdtempSync(path.join(os.tmpdir(),'qa $ space '));
  t.after(()=>fs.rmSync(root,{force:true,recursive:true}));
  const api={workspace:{isTrusted:true}, window:{
    showQuickPick:async values=>values[0],showWarningMessage:async()=> 'Apply',
    showInformationMessage:()=>{} }};
  const runner=new Runner(api,path.resolve(__dirname,'../../..'));
  return {root,api,runner,initWizard};
}
test('positive CLI preview and apply once',async t=>{
  const {root,api,runner,initWizard}=setup(t);
  const pending=initWizard(api,root,runner);
  await Promise.all([pending,initWizard(api,root,runner)]);
  assert.ok(fs.existsSync(path.join(root,'.synapse.json')));
  assert.ok(fs.existsSync(path.join(root,'.github/workflows/synapse-qa-gates.yml')));
});
test('negative restricted and boundary empty selection',async t=>{
  const {root,api,runner,initWizard}=setup(t);
  api.workspace.isTrusted=false;
  await assert.rejects(runner.json(root,'init',['.','--dry-run','--json']),/trust/i);
  api.workspace.isTrusted=true;
  api.window.showQuickPick=async()=>undefined;
  await initWizard(api,root,runner);
  assert.deepEqual(fs.readdirSync(root),[]);
});
test('resilience protects existing files',async t=>{
  const {root,api,runner,initWizard}=setup(t);
  fs.writeFileSync(path.join(root,'.synapse.json'),'original');
  await assert.rejects(initWizard(api,root,runner),/exists/i);
  assert.equal(fs.readFileSync(path.join(root,'.synapse.json'),'utf8'),'original');
});

test('runner confines executable arguments and rejects broken envelopes',async t=>{
  const {root,runner}=setup(t);
  assert.throws(()=>runner.check('.'),/local/);
  const value='two words $HOME';
  const echo=await runner.execute(root,process.execPath,['-p','process.argv[1]',value]);
  assert.equal(echo.stdout.trim(),value);
  await assert.rejects(runner.execute(root,path.join(root,'missing-bin'),[]),/unavailable/);
  assert.equal(runner.children.size,0);
  for (const [name,code,data,valid] of [
    ['lint',1,{critical_defects:1},true],['lint',1,{critical_defects:0},false],
    ['roi',1,{is_git_repo:false},true],['roi',2,{is_git_repo:false},false],
    ['init',1,{critical_defects:1},false],['init',0,null,false],['lint',0,[],false],['roi',0,1,false]]) {
    runner.execute=async()=>({code,stdout:JSON.stringify(data)});
    if (valid) assert.deepEqual(await runner.json(root,name,[]),data);
    else await assert.rejects(runner.json(root,name,[]),/failed|report/);
  }
  runner.dispose();
  assert.throws(()=>runner.check(root),/local/);
});
test('reject invalid wizard responses, partial writes and unexpected parents',async t=>{
  const {root,runner,api,initWizard}=setup(t);
  api.window.showWarningMessage=async(_,opts)=>{assert.equal(opts.modal,true);return 'Apply';};
  const stack={framework:'pytest',recommended_profile:'starter'};
  for (const [step,delta,reason] of [
    [1,{success:false},/detect/],[1,{dry_run:false},/detect/],[1,{detected_stack:{}},/detect/],
    [2,{dry_run:false},/preview/],[2,{success:false},/preview/],[2,{selected_profile:'unknown'},/preview/],
    [3,{success:false},/completed/],[3,{dry_run:true},/completed/],[3,{},/partial/]]) {
    let calls=0;
    runner.json=async()=>{
      calls++;
      if(calls===3 && !Object.keys(delta).length) fs.writeFileSync(path.join(root,'.synapse.json'),'');
      return {detected_stack:stack,selected_profile:'starter',success:true,dry_run:calls!==3,...(step===calls?delta:{})};
    };
    await assert.rejects(initWizard(api,root,runner),reason);
    assert.equal(calls,step);
  }
});
test('GitLab and no CI create exactly the chosen files, conflicts stay intact',async t=>{
  for (const [profile,ci] of [['enterprise','gitlab'],['starter','none'],['standard','github']]) {
    const {root,api,runner,initWizard}=setup(t);
    api.window.showQuickPick=async options=>options.includes(ci)?ci:profile;
    api.window.showWarningMessage=async(_,opts)=>{
      assert.deepEqual(fs.readdirSync(root),[]);
      assert.ok(opts.detail.includes(profile+' / '+ci));
      return 'Apply';
    };
    if(ci==='github'){
      fs.writeFileSync(path.join(root,'.github'),'original');
      await assert.rejects(initWizard(api,root,runner),/exists/);
      assert.deepEqual(fs.readdirSync(root),['.github']);
    } else {
      await initWizard(api,root,runner);
      assert.deepEqual(fs.readdirSync(root).sort(),ci==='none'?['.synapse.json']:['.gitlab-ci.synapse.yml','.synapse.json']);
    }
  }
});
