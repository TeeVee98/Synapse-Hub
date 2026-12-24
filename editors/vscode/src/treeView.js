// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
'use strict';
const {core}=require('./coreCommands');
const groups=[
  ['Quality Gates',[
    ['verify','Run 11 Quality Gates','shield'],['lint','Linter · Scan tests','search'],
    ['fix','Preview Auto-Fix','wand'],['mutate','Mutation testing','beaker'],
    ['synapse.fixCurrentFile','Fix safe issues in this file','lightbulb'],
    ['synapse.runHeal','Repair locators','tools'],['synapse.runKatalonLint','Katalon linter','coffee'],
    ['qa','QA Platform','beaker']]],
  ['Health & Diagnostics',[
    ['roi','Executive ROI','dashboard'],['doctor','Check environment','heart'],
    ['analyze','Analyze project','pulse'],['distill','Summarize a log','output'],
    ['lsp','Check language server','server'],['synapse.openScorecard','Open HTML scorecard','graph'],
    ['synapse.openDashboard','Open HTML dashboard','link-external']]],
  ['Authoring & Config',[
    ['init','Set up project and CI','gear'],['scaffold-tc','Generate tests from Markdown','file-code'],
    ['export-excel','Export cases to Excel','table'],['new','New QA project','new-folder'],
    ['synapse.queryChecklist','Manual QA checklist','checklist'],['synapse.openWelcome','Getting started','book'],
    ['synapse.syncRules','Sync rules','sync'],['mcp-serve','Configure MCP server','plug']]]
];
class SynapseTreeDataProvider {
  constructor(api) { this.api=api; }
  getTreeItem(item) { return item; }
  getChildren(parent) {
    if (!parent) return groups.map(([label])=>({label,collapsibleState:2}));
    const items=groups.find(([label])=>label===parent.label)?.[1] || [];
    return items.map(([id,label,icon])=>({label,collapsibleState:0,iconPath:this.api?new this.api.ThemeIcon(icon):icon,
      command:{command:core[id]||id,title:label},tooltip:core[id]?label+' · '+id:label}));
  }
}
module.exports={SynapseTreeDataProvider};
