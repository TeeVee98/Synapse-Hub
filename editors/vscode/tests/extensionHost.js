// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
'use strict';
const api = require('vscode');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');

function untilDiagnostics(uri,predicate,source='synapse-qa-lsp') {
  return new Promise((resolve,reject)=>{
    function finish(error, list) {
      deadline.removeEventListener('abort',timedOut);
      subscription.dispose();
      if (error) reject(error);
      else resolve(list);
    }
    const check=()=>{
      const list=api.languages.getDiagnostics(uri).filter(d=>d.source===source);
      if (predicate(list)) finish(null,list);
    };
    const subscription=api.languages.onDidChangeDiagnostics(check);
    const deadline=AbortSignal.timeout(10000);
    const timedOut=()=>finish(Error('Diagnostics timeout: '+api.languages.getDiagnostics(uri)
      .map(d=>d.source+':'+d.code).join(',')));
    deadline.addEventListener('abort',timedOut,{once:true});
    check();
  });
}

async function quickFixes(doc, range) {
  const version = doc.version;
  const request = () => api.commands.executeCommand('vscode.executeCodeActionProvider',doc.uri,range,'quickfix',10);
  try {
    return await request();
  } catch (error) {
    // A provider registration can cancel an in-progress native query during startup.
    if (error.name !== 'Canceled' || doc.isClosed || doc.version !== version) throw error;
    console.info('Re-querying Quick Fix once for the unchanged document after host cancellation.');
    return request();
  }
}

async function verifyRegressionPair(doc, replace, mode) {
  const remote = mode === 'trusted';
  const source = remote ? 'synapse-qa-lsp' : 'Synapse Hub';
  const missing = remote ? 'FAKE_PASS_NO_ASSERTION' : 'synapse-empty-test';
  const delay = remote ? 'HARD_DELAY_ANTI_PATTERN' : 'synapse-static-sleep';
  const cart = ["import { CartPage } from '../pages/CartPage';", "test('cart', async ({ page }) => {",
    "  const cartPage = new CartPage(page);", "  await cartPage.save();", "});"].join('\n');
  await replace(cart);
  const [warning] = await untilDiagnostics(doc.uri,ds=>ds.length===1 && ds[0].code===missing,source);
  assert.equal(doc.getText(warning.range),'test');
  const nested = cart.replace('\n});','\n  await page.waitForTimeout(getDelay());\n});');
  await replace(nested);
  const both = await untilDiagnostics(doc.uri,ds=>ds.length===2 && ds.some(d=>d.code===delay),source);
  assert.deepEqual(both.map(d=>d.code).sort(),[missing,delay].sort());
  const issue = both.find(d=>d.code===delay);
  assert.equal(doc.getText(issue.range),'page.waitForTimeout(getDelay())');
  const options = await quickFixes(doc,issue.range);
  assert.ok(options.some(a=>a.command?.command==='synapse.explainFinding' && !a.edit));
  assert.ok(!options.some(a=>a.edit && a.title.includes('Remove delay')));
  const proof = mode==='restricted' ? "await expect(page).toHaveTitle('Paid');" : 'await cartPage.checkTotal();';
  await replace(nested.replace('await page.waitForTimeout(getDelay());',proof));
  await untilDiagnostics(doc.uri,ds=>ds.length===0,source);
  assert.equal(doc.isDirty,true);
  return {missing,delay,proof,sideEffectsPreserved:true};
}

async function run() {
  const dir=path.dirname(__dirname);
  const ext=api.extensions.getExtension('teevee98.synapse-hub-vscode');
  assert.ok(ext);
  assert.equal(fs.realpathSync(ext.extensionPath),path.join(dir,'extensions','teevee98.synapse-hub-vscode'));
  const pages = path.join(dir,'project/pages');
  const mode=fs.readFileSync(path.join(dir,'mode'),'utf8');
  fs.mkdirSync(pages,{recursive:true});
  fs.writeFileSync(path.join(pages,'CartPage.ts'),[
    'export class CartPage {','  constructor(private page: Page) {}',
    "  async save() { await this.page.click('#save'); }",
    "  async checkTotal() { await expect(this.page.getByTestId('total')).toBeVisible(); }",'}'
  ].join('\n'));
  for (let i=1;i<199;i++) {
    fs.writeFileSync(path.join(pages,'Case'+i+'Page.ts'),'export class Case'+i+'Page {}');
  }
  await ext.activate();
  assert.equal(api.workspace.workspaceFolders.length,2);
  assert.equal(api.workspace.isTrusted,mode!=='restricted');
  const doc=await api.workspace.openTextDocument(path.join(dir,'project/tests/payment.spec.ts'));
  const editor=await api.window.showTextDocument(doc);
  const replace=async text=>{
    const changed=await editor.edit(b=>b.replace(new api.Range(doc.positionAt(0),doc.positionAt(doc.getText().length)),text));
    assert.ok(changed);
  };
  const problem="// REQ-014\ntest('payment', async ({page}) => {\n  await page.click('#ok');\n  await page.waitForTimeout(250);\n});\n";
  const started=performance.now();
  await replace(problem);
  const expectedSource=mode==='trusted'?'synapse-qa-lsp':'Synapse Hub';
  const list=await untilDiagnostics(doc.uri,ds=>ds.length===3,expectedSource);
  const coldMs=performance.now()-started;
  const regression=await verifyRegressionPair(doc,replace,mode);
  if (mode!=='trusted') {
    assert.deepEqual(list.map(d=>d.code).sort(),['synapse-clean-pom-violation','synapse-empty-test','synapse-static-sleep']);
    assert.equal(fs.readFileSync(doc.fileName,'utf8'),'');
    fs.writeFileSync(path.join(dir,mode+'.json'),JSON.stringify({source:list[0].source,
      trusted:api.workspace.isTrusted,count:list.length,regression}));
    return;
  }
  assert.deepEqual(list.map(d=>d.code).sort(),['CLEAN_POM_VIOLATION','FAKE_PASS_NO_ASSERTION','HARD_DELAY_ANTI_PATTERN']);
  assert.equal(doc.isDirty,true);
  const text=problem.replace("  await page.click('#ok');\n",'').replace('});\n',"  await expect(page).toHaveTitle('Paid');\n});\n");
  await replace(text);
  const [delay]=await untilDiagnostics(doc.uri,ds=>ds.length===1 && ds[0].code==='HARD_DELAY_ANTI_PATTERN');
  const actions = await quickFixes(doc,delay.range);
  const edit=actions.find(a=>a.title.includes('Remove delay'));
  assert.ok(edit?.edit,JSON.stringify(actions.map(a=>a.title)));
  assert.ok(await api.workspace.applyEdit(edit.edit));
  assert.equal(doc.getText(),text.replace('  await page.waitForTimeout(250);\n',''));
  await untilDiagnostics(doc.uri,ds=>ds.length===0);
  await api.commands.executeCommand('undo');
  assert.equal(doc.getText(),text);
  await untilDiagnostics(doc.uri,ds=>ds.length===1);
  const defs=await api.commands.executeCommand('vscode.executeDefinitionProvider',doc.uri,new api.Position(0,6));
  assert.ok(defs.some(d=>d.uri?.fsPath.endsWith('requirements.md')));
  const cart=["import { CartPage } from '../pages/CartPage';","test('cart', async ({ page }) => {",
    '  const cartPage = new CartPage(page);',"  await page.click('#save');",'});'].join('\n');
  await replace(cart);
  for (const [code,call,count] of [['CLEAN_POM_VIOLATION','cartPage.save();',2],
      ['FAKE_PASS_NO_ASSERTION','cartPage.checkTotal();',1]]) {
    const issues=await untilDiagnostics(doc.uri,ds=>ds.length===count && ds.some(d=>d.code===code));
    const issue=issues.find(d=>d.code===code);
    const fixes = await quickFixes(doc,issue.range);
    const fix=fixes.find(a=>a.title.includes(call));
    assert.ok(fix?.edit,'Missing Page action '+call);
    assert.ok(await api.workspace.applyEdit(fix.edit));
    assert.ok(doc.getText().includes('await '+call));
  }
  await untilDiagnostics(doc.uri,ds=>ds.length===0);
  const pad = Array.from({length:495},(_,i)=>'// QA fixture '+i+'\n').join('');
  const timings=[];
  for (let i=0;i<110;i++) {
    const t=performance.now();
    await replace((i%2 ? text : problem)+pad);
    await untilDiagnostics(doc.uri,ds=>ds.length===(i%2?1:3));
    if (i>=10) timings.push(performance.now()-t);
  }
  await api.commands.executeCommand('synapse-qa-overview.focus');
  await api.commands.executeCommand('synapse.refreshOverview');
  assert.equal(fs.readFileSync(doc.fileName,'utf8'),'');
  const p95=timings.sort((a,b)=>a-b)[94];
  const receipt={editor:api.env.appName,version:api.version,p95,edits:timings.length,coldMs,regression,sourceFiles:200,lines:500,
    codes:list.map(d=>d.code),undo:true,pageEdits:2,rtm:true,overview:true};
  fs.writeFileSync(path.join(dir,mode+'.json'),JSON.stringify(receipt));
  assert.ok(p95<=350,'P95 exceeded 350 ms: '+p95);
}
module.exports={run};
