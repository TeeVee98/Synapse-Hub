// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
'use strict';
const {safeEdits,guides} = require('./quickFix');
const path = require('node:path');
const fs = require('node:fs');

async function fixActiveFile(api) {
  const editor = api.window.activeTextEditor;
  if (!editor) return;
  const doc = editor.document;
  const edits = safeEdits(doc);
  if (!edits.length) return api.window.showInformationMessage('No safe automatic edits. Use Quick Fix for guidance.');
  const applied = await editor.edit(builder=>{
    for (const e of edits) builder.replace(new api.Range(doc.positionAt(e.start),doc.positionAt(e.end)),e.text);
  });
  if (applied) api.window.showInformationMessage('Applied '+edits.length+' verified edits. Review remaining diagnostics.');
}

function registerCommands(context,api,commands) {
  const actions = {
    ...commands,
    'synapse.fixCurrentFile':()=>fixActiveFile(api),
    'synapse.explainFinding':topic=>guides[topic] && api.window.showInformationMessage(guides[topic][1])
  };
  for (const [name,action] of Object.entries(actions)) {
    context.subscriptions.push(api.commands.registerCommand(name,async (...args)=>{
      try { return await action(...args); }
      catch (err) { return api.window.showErrorMessage('Synapse Hub: '+err.message); }
    }));
  }
}

async function openHtmlReport(api,root,file) {
  if (!api.workspace.isTrusted || !root) return;
  const target = path.join(root,'reports',file);
  if (!fs.existsSync(target)) return api.window.showInformationMessage('Generate the report first.');
  if (!fs.realpathSync(target).startsWith(fs.realpathSync(root)+path.sep)) throw Error('Report outside workspace.');
  return api.env.openExternal(api.Uri.file(target));
}
module.exports={registerCommands,fixActiveFile,openHtmlReport};
