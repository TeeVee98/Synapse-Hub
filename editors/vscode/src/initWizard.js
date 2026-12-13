// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
'use strict';
const fs = require('node:fs/promises');
const path = require('node:path');
const active = new Map();
const ciPaths = {github:'.github/workflows/synapse-qa-gates.yml',gitlab:'.gitlab-ci.synapse.yml',none:null};

async function checkTargets(root,files) {
  for (const file of files) {
    let target = root;
    for (const segment of file.split('/')) {
      target = path.join(target,segment);
      try {
        const stat = await fs.lstat(target);
        if (stat.isSymbolicLink() || !stat.isDirectory() || target===path.join(root,file)) {
          throw Error(file+' exists or has a linked parent. Choose another target.');
        }
      } catch (error) {
        if (error.code!=='ENOENT') throw error;
        break;
      }
    }
  }
}

async function setup(api,root,runner) {
  const base=['.','--non-interactive','--json'];
  const initial=await runner.json(root,'init',[...base,'--dry-run']);
  const stack=initial.detected_stack;
  if (initial.success !== true || initial.dry_run !== true || typeof stack?.framework !== 'string') throw Error('Unable to detect the test stack.');
  const profiles=['starter','standard','enterprise'];
  const profile=await api.window.showQuickPick(profiles.sort((a,b)=>
    Number(b===stack.recommended_profile)-Number(a===stack.recommended_profile)),
    {title:'1/2 · '+stack.framework+' · Recommended profile: '+stack.recommended_profile});
  if (!profile) return;
  const ci=await api.window.showQuickPick(Object.keys(ciPaths),{title:'2/2 · Choose CI provider or none'});
  if (!ci) return;
  const args=[...base,'--profile',profile,'--ci',ci];
  const preview=await runner.json(root,'init',[...args,'--dry-run']);
  const files=['.synapse.json',ciPaths[ci]].filter(Boolean);
  if (preview.dry_run !== true || preview.success !== true || preview.selected_profile!==profile) throw Error('Invalid preview.');
  await checkTargets(root,files);
  const choice=await api.window.showWarningMessage('Create QA configuration?',{modal:true,
    detail:[root,stack.framework+' / '+profile+' / '+ci,...files].join('\n')},'Apply');
  if (choice!=='Apply') return;
  await checkTargets(root,files);
  try {
    const result=await runner.json(root,'init',args);
    if (result.success !== true || result.dry_run !== false) throw Error('Setup could not be completed.');
    for (const name of files) {
      const stat=await fs.lstat(path.join(root,name));
      if (!stat.isFile() || !stat.size) throw Error('Missing output: '+name);
    }
  } catch (err) {
    const written=[];
    for (const file of files) {
      try { await fs.access(path.join(root,file)); written.push(file); }
      catch (error) { if (error.code!=='ENOENT') throw error; }
    }
    throw Error(err.message+(written.length?' Check partial output: '+written.join(', '):''));
  }
  api.window.showInformationMessage('Created '+files.join(' and '));
}

function initWizard(api,root,runner) {
  if (!active.has(root)) active.set(root,setup(api,root,runner).finally(()=>active.delete(root)));
  return active.get(root);
}
module.exports={initWizard};
