// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
'use strict';
const fs=require('node:fs');
const path=require('node:path');
const {openHtmlReport}=require('./commands');
const {initWizard}=require('./initWizard');

const core={
  lint:'synapse.runLint',fix:'synapse.runFix',verify:'synapse.runVerify',mutate:'synapse.runMutate',
  distill:'synapse.distill',analyze:'synapse.runAnalyze','export-excel':'synapse.exportExcel',
  'scaffold-tc':'synapse.scaffoldCases','mcp-serve':'synapse.mcpSetup',lsp:'synapse.lspHealth',
  doctor:'synapse.runDoctor',new:'synapse.newProject',init:'synapse.initConfig',roi:'synapse.roi',
  qa:'synapse.runQa'
};

function handlers(api,runner,panel,retry) {
  const actions={};
  const ui=api.window;
  const folders=()=>api.workspace.workspaceFolders?.filter(f=>f.uri.scheme==='file') || [];
  const pickRoot=async()=>{
    const all=folders();
    if (!all.length) return ui.showWarningMessage('Open a local workspace folder.');
    const choice=all.length===1 ? all[0] : await ui.showWorkspaceFolderPick({placeHolder:'Choose a QA project'});
    if (choice) return choice.uri.fsPath;
  };
  const bind=(id,fn)=>{
    actions[id]=async(...args)=>{
      if (!api.workspace.isTrusted) return ui.showWarningMessage('Trust the workspace to run QA tools.');
      const root=panel.root || await pickRoot();
      if (root && folders().some(f=>f.uri.fsPath===root)) return fn(root,...args);
    };
  };
  const confirm=async(root,args)=>await ui.showWarningMessage('Run this operation?',{
    modal:true,detail:root+'\n'+args.join(' ')},'Apply')==='Apply';
  async function chooseFile(root,folder=false) {
    const files=await ui.showOpenDialog({defaultUri:api.Uri.file(root),canSelectFiles:true,canSelectFolders:folder,canSelectMany:false});
    if (!files?.length) return;
    return contained(root,files[0].fsPath);
  }
  function contained(root,file) {
    const resolved=fs.realpathSync(file);
    if (resolved!==fs.realpathSync(root) && !resolved.startsWith(fs.realpathSync(root)+path.sep)) throw Error('Select a file inside the chosen project.');
    return resolved;
  }
  for (const [name,id] of Object.entries(core)) bind(id,async root=>{
    let args=[name];
    if (name==='init') return initWizard(api,root,runner);
    if (name==='roi') {
      await api.commands.executeCommand('synapse-qa-overview.focus');
      return panel.refresh();
    }
    if (name==='lsp') {
      const info=await runner.json(root,'lsp',['--check-health','--json']);
      return ui.showInformationMessage('QA server '+info.server_version+' · '+info.status);
    }
    if (name==='mcp-serve') {
      const choice=await ui.showInformationMessage('Configure a local stdio client to start the Hub.','Copy server configuration');
      if (choice) await api.env.clipboard.writeText(JSON.stringify({command:'agent-qa',args:['mcp-serve']},null,2));
      return;
    }
    if (name==='new') {
      const project=await ui.showInputBox({prompt:'New project folder',validateInput:s=>/^[\w][\w.-]*$/.test(s)?null:'Use a single folder name'});
      if (!project) return;
      if (!/^[\w][\w.-]*$/.test(project)) throw Error('Use a single folder name.');
      if (fs.existsSync(path.join(root,project))) throw Error('Project exists.');
      const stack=await ui.showQuickPick(['playwright','pytest','cypress','katalon','selenium']);
      if (!stack) return;
      args.push(project,'--template',stack,'--profile','starter');
    }
    if (['scaffold-tc','export-excel','distill','fix','mutate'].includes(name)) {
      const file=await chooseFile(root,['mutate','fix'].includes(name));
      if (!file) return;
      if (name==='distill') args.push('--file');
      args.push(file);
      if (name==='mutate') args.push('--min-score','80');
      if (name==='fix') await runner.command(root,[...args,'--dry-run']);
      if (name==='scaffold-tc' || name==='export-excel') {
        const out=await ui.showSaveDialog({defaultUri:api.Uri.file(path.join(root,name==='export-excel'?'cases.xlsx':'generated-tests'))});
        if (!out) return;
        contained(root,path.dirname(out.fsPath));
        if (fs.existsSync(out.fsPath)) throw Error('Choose a new output path.');
        args.push(name==='export-excel'?'--output':'--out',out.fsPath);
        if (name==='scaffold-tc') await runner.command(root,[...args,'--print']);
      }
    }
    if (['new','fix','mutate','analyze','scaffold-tc','export-excel'].includes(name) && !await confirm(root,args)) return;
    return runner.command(root,args);
  });
  for (const [id,file] of Object.entries({openDashboard:'PROJECT_DASHBOARD.html',
    openScorecard:'synapse_health_scorecard.html',openWelcome:'WELCOME.html'})) {
    bind('synapse.'+id,root=>openHtmlReport(api,root,file));
  }
  for (const [id,name] of Object.entries({runHeal:'heal',syncRules:'sync-rules',runKatalonLint:'katalon-lint',queryChecklist:'checklist'})) {
    bind('synapse.'+id,async root=>{
      if (['heal','sync-rules'].includes(name) && !await confirm(root,[name])) return;
      return runner.command(root,[name]);
    });
  }
  for (const id of ['runFileImpact','mutateSymbol']) bind('synapse.'+id,async(root,uri)=>{
    const target=uri ? api.Uri.parse(uri) : ui.activeTextEditor?.document.uri;
    if (target?.scheme!=='file') return;
    const owner=api.workspace.getWorkspaceFolder(target);
    if (!owner || !folders().some(f=>f.uri.fsPath===owner.uri.fsPath)) return;
    root=owner.uri.fsPath;
    const file=contained(root,target.fsPath);
    const args=id==='runFileImpact'?['impact','--file',file]:['mutate',file,'--min-score','80'];
    if (id==='runFileImpact' || await confirm(root,args)) return runner.command(root,args);
  });
  actions['synapse.chooseFolder']=async()=>{const root=await pickRoot();if(root) return panel.select(root);};
  actions['synapse.refreshOverview']=()=>panel.refresh();
  actions['synapse.retryLsp']=()=>retry();
  return actions;
}
module.exports={core,handlers};
