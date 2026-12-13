// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
const test = require('node:test');
const assert = require('node:assert/strict');
const {SynapseQuickFixProvider, safeEdits} = require('../src/quickFix');
const {lintDocumentText} = require('../src/linter');
const api = {CodeActionKind:{QuickFix:'quickfix'},CodeAction:class{constructor(title){this.title=title;}},
  WorkspaceEdit:class{replace(uri,range,text){this.change={uri,range,text};}}};
function document(text) {
  const lines=text.split(/\r?\n/);
  return {uri:require('node:url').pathToFileURL('/a.spec.ts').href,version:1,fileName:'a.spec.ts',languageId:'typescript',
    getText:()=>text,lineCount:lines.length,lineAt:i=>({text:lines[i]})};
}
const source="test('a',async()=>{\r\n  await page.waitForTimeout(50);\r\n  await expect(page).toHaveTitle('ok');\r\n});";
test('positive safe removal and idempotent retry',()=>{
  assert.equal(typeof safeEdits,'function');
  const edits=safeEdits(document(source));
  assert.equal(edits.length,1);
  const result=source.slice(0,edits[0].start)+edits[0].text+source.slice(edits[0].end);
  assert.equal(result,source.replace("  await page.waitForTimeout(50);\r\n",''));
  assert.deepEqual(safeEdits(document(result)),[]);
});
test('negative unknown wait, boundary empty and comment',()=>{
  const provider=new SynapseQuickFixProvider(api);
  const d=document('await page.waitForTimeout(25);');
  const actions=provider.provideCodeActions(d,null,{diagnostics:lintDocumentText(d.getText(),d.languageId,d.fileName)});
  assert.equal(actions.length,1);
  assert.equal(actions[0].edit,undefined);
  assert.equal(actions[0].command.command,'synapse.explainFinding');
  for(const value of ['', '// await page.waitForTimeout(1);', 'if (flag) await page.waitForTimeout(5);','expect(value);']) {
    assert.deepEqual(safeEdits(document(value)),[]);
  }
});
test('resilience ignores stale server edits and rejects unrelated commands', async()=>{
  const d=document(source);
  const provider=new SynapseQuickFixProvider(api,{actions:async()=>{d.version++;return [{command:'x'}];}});
  const diagnostics=[{source:'synapse-qa-lsp',code:'HARD_DELAY_ANTI_PATTERN',range:{start:{line:1}}}];
  assert.deepEqual(await provider.provideCodeActions(d,{}, {diagnostics}),[]);
});

test('Page suggestions require a clean, public, unambiguous method and local construction',async t=>{
  const {pageEdits}=require('../src/quickFix');
  const fs=require('node:fs'),path=require('node:path');
  const root=fs.mkdtempSync(path.join(require('node:os').tmpdir(),'page-check-'));
  t.after(()=>fs.rmSync(root,{recursive:true,force:true}));
  const file=path.join(root,'CartPage.ts');
  const body="export class CartPage {\n constructor(private page: Page) {}\n async save() { await this.page.click('#save'); }\n async checkTotal() { await expect(this.page.getByTestId('total')).toBeVisible(); }\n}";
  const lines=["import { CartPage } from './CartPage';","test('cart', async ({ page }) => {",
    "  const cart = new CartPage(page);","  await page.click('#save');","});"];
  const doc={...document(lines.join('\n')),uri:{scheme:'file'},fileName:path.join(root,'cart.spec.ts'),
    offsetAt:p=>lines.slice(0,p.line).join('\n').length+1};
  const workspace={isTrusted:true,textDocuments:[{fileName:file,isDirty:false}],getWorkspaceFolder:()=>({uri:{fsPath:root}})};
  const env={workspace,Position:class{constructor(line){this.line=line;}}};
  const edits=(topic='page',line=3)=>pageEdits(env,doc,{range:{start:{line}}},topic);
  fs.writeFileSync(file,body);
  assert.equal((await edits())[0].text,'  await cart.save();');
  assert.equal((await edits('check',1))[0].text,'  await cart.checkTotal();\n');
  assert.deepEqual(await edits('wait'),[]);
  workspace.isTrusted=false;
  assert.deepEqual(await edits(),[]);
  workspace.isTrusted=true;
  workspace.textDocuments[0].isDirty=true;
  assert.deepEqual(await edits(),[]);
  workspace.textDocuments=[];
  for (const invalid of [body.replace('CartPage','OtherPage'),body+'\nclass Other {}',
    body.replace('async save','private async save'),body+' '.repeat(131072)]) {
    fs.writeFileSync(file,invalid);
    assert.deepEqual(await edits(),[]);
  }
  fs.writeFileSync(file,body);
  fs.writeFileSync(file.replace('.ts','.js'),body);
  assert.deepEqual(await edits(),[]);
});
test('only fix unawaited retrying assertions inside async blocks and guide known issues',async()=>{
  const {registerCommands,openHtmlReport}=require('../src/commands');
  const edits=safeEdits(document("async function run() {\n  expect(page).toHaveTitle('ok');\n}"));
  assert.equal(edits[0].text,"  await expect(page).toHaveTitle('ok');");
  const messages=[],commands={};
  const env={workspace:{isTrusted:false},window:{showInformationMessage:s=>messages.push(s)},
    commands:{registerCommand:(key,handler)=>{commands[key]=handler;}}};
  registerCommands({subscriptions:[]},env,{});
  await commands['synapse.explainFinding']('page');
  assert.match(messages[0],/Page class/);
  await openHtmlReport(env,__dirname,'report.html');
  assert.equal(messages.length,1);
});

test('do not move an assertion under a conditional by deleting the only statement',()=>{
  for (const header of ['if (retry)','for (const item of list)','while (busy)','else']) {
    assert.deepEqual(safeEdits(document(header+"\n  await page.waitForTimeout(20);\nawait expect(page).toHaveTitle('Ok');")),[]);
  }
});

test('trusted Page checks use the imported class body, never its name or dirty disk data',async t=>{
  const {readPageChecks}=require('../src/quickFix');
  const fs=require('node:fs'),path=require('node:path');
  const root=fs.mkdtempSync(path.join(require('node:os').tmpdir(),'page-proof-'));
  t.after(()=>fs.rmSync(root,{recursive:true,force:true}));
  const file=path.join(root,'CartPage.ts');
  const source=["import { CartPage } from './CartPage';",
    "test('cart', async ({ page }) => { const cart = new CartPage(page); await cart.save(); });"].join('\n');
  const doc={...document(source),uri:{scheme:'file'},fileName:path.join(root,'cart.spec.ts')};
  const workspace={isTrusted:true,textDocuments:[],getWorkspaceFolder:()=>({uri:{fsPath:root}})};
  const env={workspace};
  const body=["export class CartPage {","  constructor(private page: Page) {}",
    "  async save() { await this.page.click('#save'); }",
    "  async checkTotal() { await this.page.click('#total'); }",
    "  async assertOk() { await expect(true).toBe(true); }",
    "  async readTotal() { await expect(this.total).toHaveText('12'); }",
    "  async confirm() { await expect(this.total).toBeVisible(); }","}"].join('\n');
  fs.writeFileSync(file,body);
  const checks=await readPageChecks(env,doc);
  assert.deepEqual([...checks.get('CartPage')].sort(),['confirm','readTotal']);
  workspace.isTrusted=false;
  assert.equal((await readPageChecks(env,doc)).size,0);
  workspace.isTrusted=true;
  workspace.textDocuments=[{fileName:file,isDirty:true}];
  assert.equal((await readPageChecks(env,doc)).size,0);
  workspace.textDocuments=[];
  fs.writeFileSync(file,body.replace('CartPage','OtherPage'));
  assert.equal((await readPageChecks(env,doc)).size,0);
  fs.writeFileSync(file,body);
  fs.writeFileSync(file.replace('.ts','.js'),body);
  assert.equal((await readPageChecks(env,doc)).size,0);
});
test('a nested wait argument never loses its side effects through automatic edits',()=>{
  const doc=document("test('a',async()=>{\n await page.waitForTimeout(getDelay());\n await expect(page).toHaveTitle('Paid');\n});");
  const diagnostics=lintDocumentText(doc.getText(),doc.languageId,doc.fileName);
  const actions=new SynapseQuickFixProvider(api).provideCodeActions(doc,null,{diagnostics});
  assert.equal(actions.length,1);
  assert.equal(actions[0].edit,undefined);
  assert.equal(actions[0].command.command,'synapse.explainFinding');
  assert.deepEqual(safeEdits(doc),[]);
});

test('simple JavaScript and JSX Pages prove checks without granting unsafe automatic edits',async t=>{
  const {readPageChecks,pageEdits}=require('../src/quickFix');
  const fs=require('node:fs'),path=require('node:path');
  const root=fs.mkdtempSync(path.join(require('node:os').tmpdir(),'page-js-'));
  t.after(()=>fs.rmSync(root,{force:true,recursive:true}));
  const env={workspace:{isTrusted:true,textDocuments:[],getWorkspaceFolder:()=>({uri:{fsPath:root}})},
    Position:class{constructor(line){this.line=line;}}};
  const lines=["import { CartPage } from './CartPage';","test('cart', async ({ page }) => {",
    "  const cart = new CartPage(page);","  await cart.checkTotal();","});"];
  const doc={...document(lines.join('\n')),uri:{scheme:'file'},fileName:path.join(root,'cart.spec.jsx'),
    languageId:'javascriptreact',offsetAt:p=>lines.slice(0,p.line).join('\n').length+1};
  const file=path.join(root,'CartPage.jsx');
  fs.writeFileSync(file,["export class CartPage {","  constructor(page) { this.page = page; }",
    "  async save() { await this.page.click('#ok'); }",
    "  async checkTotal() { await expect(this.page.getByTestId('total')).toBeVisible(); }","}"].join('\n'));
  const checks=await readPageChecks(env,doc);
  assert.deepEqual([...checks.get('CartPage')],['checkTotal']);
  assert.deepEqual(lintDocumentText(doc.getText(),doc.languageId,doc.fileName,null,{pageChecks:checks}),[]);
  assert.deepEqual(await pageEdits(env,doc,{range:{start:{line:1}}},'check'),[]);
  fs.writeFileSync(file, "export class CartPage {\n  async checkTotal() { await this.save(); }\n}");
  assert.equal((await readPageChecks(env,doc)).size,0);
});

test('soft checks must include a non-tautological matcher in the same statement',async t=>{
  const {readPageChecks}=require('../src/quickFix');
  const fs=require('node:fs'), path=require('node:path');
  const root=fs.mkdtempSync(path.join(require('node:os').tmpdir(),'soft-check-'));
  t.after(()=>fs.rmSync(root,{recursive:true,force:true}));
  const api={workspace:{isTrusted:true,textDocuments:[],getWorkspaceFolder:()=>({uri:{fsPath:root}})}};
  const doc={...document("import { CartPage } from './CartPage';\nconst cart=new CartPage(page);"),
    uri:{scheme:'file'},fileName:path.join(root,'cart.spec.ts')};
  fs.writeFileSync(path.join(root,'CartPage.ts'),["export class CartPage {",
    " async fake() { await expect.soft(false).toBe(false); }",
    " async incomplete() { await expect(this.total); this.other().toBe(2); }",
    " async real() { await expect.soft(this.total).toHaveValue('2'); }","}"].join('\n'));
  const checked=await readPageChecks(api,doc);
  assert.deepEqual([...checked.get('CartPage')],['real']);
});
