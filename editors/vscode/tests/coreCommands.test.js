// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
const test = require('node:test');
const assert = require('node:assert/strict');
const {SynapseTreeDataProvider}=require('../src/treeView');
const spec=require('../../../tools/core/cli_specs.json');
const tree=new SynapseTreeDataProvider(null);
test('positive CLI parity preserves all routes',()=>{
  const ids=tree.getChildren().flatMap(g=>tree.getChildren(g).map(child=>child.command.command));
  assert.ok(ids.includes('synapse.roi'),'Expected Executive ROI action');
  const {core,handlers}=require('../src/coreCommands');
  assert.deepEqual(Object.keys(core).sort(),spec.core_commands.map(e=>e[0]).sort());
  assert.equal(new Set(Object.values(core)).size,15);
  const actions=handlers({workspace:{}},{},{});
  for (const id of Object.values(core)) {
    assert.equal(typeof actions[id],'function');
    assert.equal(ids.filter(candidate=>candidate===id).length,1);
  }
});
test('negative untrusted, boundary no root and fallback',async()=>{
  assert.ok(tree.getChildren(tree.getChildren()[0])[0].label.includes('11'));
  const {handlers}=require('../src/coreCommands');
  const warnings=[];
  const api={workspace:{isTrusted:false},window:{showWarningMessage:t=>warnings.push(t)}};
  const actions=handlers(api,{},{});
  await actions['synapse.runVerify']();
  api.workspace.isTrusted=true;
  await actions['synapse.runLint']();
  assert.equal(warnings.length,2);
  assert.deepEqual(tree.getChildren({label:'unknown'}),[]);
});

test('dispatch core adapters in the selected folder with explicit confirmation',async t=>{
  const fs=require('node:fs'),path=require('node:path');
  const {handlers,core}=require('../src/coreCommands');
  const root=fs.realpathSync(fs.mkdtempSync(path.join(require('node:os').tmpdir(),'routes ')));
  t.after(()=>fs.rmSync(root,{recursive:true,force:true}));
  const file=path.join(root,'case.md');
  fs.writeFileSync(file,'# Case');
  const calls=[],signals=[];
  const uri=fsPath=>({scheme:'file',fsPath});
  const api={workspace:{isTrusted:true,workspaceFolders:[{uri:uri(root)}]},Uri:{file:uri},
    env:{clipboard:{writeText:s=>signals.push(JSON.parse(s).args[0])}},
    commands:{executeCommand:id=>signals.push(id)},
    window:{
      showWarningMessage:async(_,opts)=>{assert.equal(opts.modal,true);return 'Apply';},
      showInformationMessage:async(msg,action)=>{signals.push(msg);return action;},
      showInputBox:async()=> 'sample',
      showQuickPick:async items=>items.includes('playwright')?'playwright':undefined,
      showOpenDialog:async opts=>{assert.equal(opts.canSelectMany,false);assert.equal(opts.canSelectFiles,true);return [uri(file)];},
      showSaveDialog:async opts=>opts.defaultUri
    }};
  const runner={command:async(cwd,args)=>{assert.equal(cwd,root);calls.push(args);},
    json:async(cwd,name)=>{signals.push(name);return {status:'ready',server_version:'5.6.0',success:true,dry_run:true,
      detected_stack:{framework:'playwright',recommended_profile:'starter'}};}};
  const actions=handlers(api,runner,{root,refresh:()=>signals.push('roi')});
  for (const id of Object.values(core)) await actions[id]();
  assert.deepEqual(calls.map(a=>a[0]),['lint','fix','fix','verify','mutate','distill','analyze','export-excel',
    'scaffold-tc','scaffold-tc','doctor','new','qa']);
  assert.deepEqual(calls[1],['fix',file,'--dry-run']);
  assert.equal(calls[8].at(-1),'--print');
  for (const s of ['mcp-serve','lsp','init','roi','synapse-qa-overview.focus']) assert.ok(signals.includes(s));
  api.window.showWarningMessage=async()=>undefined;
  for (const id of ['synapse.syncRules','synapse.runAnalyze','synapse.runHeal']) await actions[id]();
  assert.equal(calls.length,13);
  api.window.showOpenDialog=async()=>[uri(__filename)];
  await assert.rejects(actions[core.distill](),/inside/);
  api.window.showOpenDialog=async()=>[uri(root)];
  await actions[core.mutate]();
  api.window.showInputBox=async()=>'../escape';
  await assert.rejects(actions[core.new](),/folder/);
  await actions['synapse.runFileImpact']();
  assert.equal(calls.length,13);
});

test('symbol commands use the file owner and keep confirmation for mutations',async()=>{
  const {handlers}=require('../src/coreCommands');
  const fs=require('node:fs'),path=require('node:path');
  const uri=fsPath=>({fsPath,scheme:'file'});
  const other=path.resolve(__dirname,'../src');
  const api={workspace:{isTrusted:true,workspaceFolders:[other,__dirname].map(f=>({uri:uri(f)})),
    getWorkspaceFolder:()=>({uri:uri(__dirname)})},Uri:{parse:uri},window:{showWarningMessage:async()=> 'Apply'}};
  const calls=[];
  const actions=handlers(api,{command:(root,args)=>calls.push([root,args])},{root:other});
  await actions['synapse.runFileImpact'](__filename);
  await actions['synapse.mutateSymbol'](__filename);
  await actions['synapse.syncRules']();
  assert.deepEqual(calls,[[__dirname,['impact','--file',fs.realpathSync(__filename)]],
    [__dirname,['mutate',fs.realpathSync(__filename),'--min-score','80']],[other,['sync-rules']]]);
});

test('new project choices follow the public CLI templates and avoid launch on cancel',async()=>{
  const {handlers,core}=require('../src/coreCommands');
  const api={workspace:{isTrusted:true,workspaceFolders:[{uri:{scheme:'file',fsPath:__dirname}}]},
    window:{showInputBox:async()=> 'project-sample', showQuickPick:async items=>{
      assert.deepEqual(items,['playwright','pytest','cypress','katalon','selenium']);
      return undefined;
    }}};
  const actions=handlers(api,{command:()=>assert.fail('No project confirmed')},{});
  await actions[core.new]();
});
