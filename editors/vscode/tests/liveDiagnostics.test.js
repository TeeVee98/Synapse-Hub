// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
function fixture() {
  const file = path.join(__dirname, '../src/liveDiagnostics.js');
  assert.ok(fs.existsSync(file), 'Expected per-document lifecycle controller');
  const {LiveDiagnostics} = require(file);
  const events = [], state = new Map(), prefs = {};
  const root = {uri:{fsPath: '/r'}};
  const api = {workspace: {isTrusted:true, getWorkspaceFolder: () => root,
    getConfiguration: () => ({get:(k,d)=> prefs[k] ?? d})}};
  let push;
  const live = new LiveDiagnostics(api, state, options => {
    push = options.onDiagnostics;
    return {notify:async (method,params)=>{events.push([method, params]);return true;},dispose(){}};
  });
  const doc = n => ({uri:{scheme:'file',toString:()=>n},fileName:n,version:1,languageId:'typescript',getText:()=>'page.waitForTimeout(4)'});
  return {live, events, state, prefs, api, doc, publish:x=>push(x)};
}
test('positive open, negative stale and boundary empty after reopen', async () => {
  const {live,events,state,doc,publish}=fixture();
  const a=doc('a.spec.ts'), b=doc('b.spec.ts');
  await live.sync(a); await live.sync(b);
  const version=events[0][1].textDocument.version;
  assert.deepEqual(events.map(e=>e[0]),['textDocument/didOpen','textDocument/didOpen']);
  a.version++;
  await live.sync(a);
  assert.equal(events[2][0],'textDocument/didChange');
  publish({uri:String(a.uri),version,diagnostics:[]});
  assert.equal(state.has(a.uri),false);
  publish({uri:String(a.uri),version:events[2][1].textDocument.version,diagnostics:[]});
  assert.deepEqual(state.get(a.uri),[]);
  live.close(a);
  await live.sync(a);
  publish({uri:String(a.uri),version,diagnostics:[]});
  assert.equal(state.has(a.uri),false);
  live.dispose();
});
test('fallback in restricted mode, settings, timeout and cleanup', async () => {
  const {live,events,state,doc,prefs,api}=fixture();
  api.workspace.isTrusted=false;
  const a=doc('a.spec.ts');
  await live.sync(a);
  assert.equal(events.length,0);
  assert.equal(state.get(a.uri)[0].code,'synapse-static-sleep');
  prefs.enableRealtimeLinter=false;
  await live.sync(a);
  assert.equal(state.size,0);
  live.dispose();
});

test('range bounds include EOL and reject null, fractional, negative and reversed positions',()=>{
  const {validRange}=require('../src/liveDiagnostics');
  const doc={lineCount:2,lineAt:i=>({text:['😀',''][i]})};
  const p=(line,character)=>({line,character});
  for (const [start,end] of [[null,p(0,1)],[p(0,0),undefined],[p(-1,0),p(0,1)],
    [p(0,-1),p(0,0)],[p(.5,0),p(1,0)],[p(0,0),p(0,.5)],[p(0,0),p(2,0)],
    [p(0,0),p(1,1)],[p(0,1),p(0,0)],[p(1,0),p(0,0)]]) {
    assert.equal(validRange(doc,{start,end}),false);
  }
  for (const [start,end] of [[p(0,2),p(1,0)],[p(0,1),p(0,1)],[p(0,0),p(0,2)]])
    assert.equal(validRange(doc,{start,end}),true);
});
test('closed or stale buffers, malformed packets and disconnected roots stay isolated',async t=>{
  const {live,state,doc,api}=fixture();
  t.after(()=>live.dispose());
  const a=doc('a.spec.ts'), b=doc('b.spec.ts');
  const callbacks=[];
  live.factory=opts=>{callbacks.push(opts);return {failures:2,notify:async()=>true,dispose(){}};};
  api.workspace.getWorkspaceFolder=u=>({uri:{fsPath:'/'+u}});
  await live.sync(a,true); await live.sync(b);
  const item=live.documents.get(String(a.uri));
  const packet={uri:item.uri,version:item.wire,diagnostics:[]};
  callbacks[1].onDiagnostics(packet);
  assert.equal(state.size,0);
  callbacks[0].onDiagnostics({...packet,diagnostics:[null]});
  assert.equal(state.get(a.uri)[0].code,'synapse-static-sleep');
  callbacks[0].onDiagnostics(packet);
  assert.deepEqual(state.get(a.uri),[]);
  callbacks[0].onDisconnect();
  assert.equal(state.get(a.uri).length,1);
  assert.equal(state.has(b.uri),false);
  assert.equal(live.timers.size,0);
  a.isClosed=true;
  assert.equal(live.current(item),false);
  a.isClosed=false; a.version++;
  assert.equal(live.current(item),false);
  await live.sync(a);
  a.version--;
  assert.equal(live.current(item),false);
});

test('fallback verifies direct Page calls in trusted files and never uses stale results',async t=>{
  const {live,state,doc,prefs,api,events}=fixture();
  const root=fs.mkdtempSync(path.join(require('node:os').tmpdir(),'local proof '));
  t.after(()=>{live.dispose();fs.rmSync(root,{force:true,recursive:true});});
  const file=path.join(root,'CartPage.ts');
  fs.writeFileSync(file,["export class CartPage {","  constructor(private page: Page) {}",
    "  async save() { await this.page.click('#save'); }",
    "  async checkTotal() { await expect(this.total).toHaveText('15'); }","}"].join('\n'));
  api.workspace.getWorkspaceFolder=()=>({uri:{fsPath:root}});
  api.workspace.textDocuments=[];
  prefs.enableLspMode=false;
  const a=doc(path.join(root,'cart.spec.ts'));
  let method='save';
  a.getText=()=>"import { CartPage } from './CartPage';\ntest('x',async({page})=>{const cartPage = new CartPage(page); await cartPage."+method+"();});";
  const inspect=()=>state.get(a.uri).map(d=>d.code);
  await live.sync(a);
  assert.deepEqual(inspect(),['synapse-empty-test']);
  method='checkTotal'; a.version++;
  await live.sync(a);
  assert.deepEqual(inspect(),[]);
  api.workspace.isTrusted=false;
  await live.sync(a);
  assert.deepEqual(inspect(),['synapse-empty-test']);
  api.workspace.isTrusted=true;
  const stale=live.sync(a);
  method='save'; a.version++;
  await live.sync(a);
  await stale;
  assert.deepEqual(inspect(),['synapse-empty-test']);
  assert.equal(events.length,0);
});

test('an unreadable Page keeps the check diagnostic with actionable fallback guidance',async t=>{
  const {live,state,doc,prefs,api}=fixture();
  t.after(()=>live.dispose());
  prefs.enableLspMode=false;
  const a=doc('cart.spec.ts');
  api.workspace.getWorkspaceFolder=()=>({uri:{fsPath:path.join(__dirname,'missing-workspace')}});
  a.getText=()=>"import { CartPage } from './CartPage';\ntest('x',async()=>{const cartPage=new CartPage(page); await cartPage.save();});";
  await live.sync(a);
  const issues=state.get(a.uri);
  assert.equal(issues.length,1);
  assert.equal(issues[0].code,'synapse-empty-test');
  assert.match(issues[0].message,/could not read.*Page/i);
  assert.doesNotMatch(issues[0].message,/missing-workspace/);
});
