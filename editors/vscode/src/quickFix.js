// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
'use strict';
const {maskCode} = require('./linter');
const {DIAGNOSTIC_CODES:C} = require('./constants');

const retry = /^\s*await expect\([^;]+\)\.(?:not\.)?(?:toBeVisible|toHaveTitle|toHaveURL|toHaveText|toHaveValue|toBeEnabled)\([^;]*\);?\s*$/;
const topics = new Map([
  ...[C.STATIC_SLEEP,'HARD_DELAY_ANTI_PATTERN','EXCESSIVE_HARD_DELAY'].map(k=>[k,'wait']),
  ...[C.EMPTY_TEST,'FAKE_PASS_NO_ASSERTION','EMPTY_TEST_SCRIPT','NO_ASSERTION_IN_TEST'].map(k=>[k,'check']),
  [C.CLEAN_POM_VIOLATION,'page'],['CLEAN_POM_VIOLATION','page'],
  [C.UNAWAITED_EXPECT,'await'],['UNAWAITED_ASYNC_ASSERTION','await'],
  [C.DANGLING_EXPECT,'check'],['DANGLING_ASSERTION_NO_MATCHER','check'],
  [C.SWALLOWED_EXCEPTION,'catch'],['SWALLOWED_EXCEPTION','catch']
]);
const guides = {
  wait:['Replace delay with an observable condition…','Choose the UI state or response the next step needs. Wait for that result with a bounded assertion.'],
  page:['Move selector to a Page action…','Find the Page class for this screen. Put the locator there, then call a named action from your test.'],
  check:['Choose a result to verify…','What changes after this step? Verify that outcome with an existing Page check or a meaningful assertion.'],
  await:["Prepend missing 'await' in an async test…",'Check that the containing function is async, then await the assertion.'],
  catch:['Preserve the original failure…','Rethrow the caught exception or remove the unnecessary catch.']
};

function safeEdits(doc) {
  if (!/^(java|type)script(react)?$/.test(doc.languageId)) return [];
  const text = doc.getText();
  const masked = maskCode(text,doc.languageId).split(/\r?\n/);
  const lines = text.split(/\r?\n/);
  let offset = 0;
  const edits = [];
  for (const [i,line] of lines.entries()) {
    const next = offset + line.length + (text[offset + line.length] === '\r' ? 2 : 1);
    if ((i===0 || /[{};]$/.test(masked[i-1].trimEnd())) && masked[i].trim() && /^\s*await page\.waitForTimeout\(\s*\d+\s*\);?\s*$/.test(line) &&
        retry.test(lines[i+1]) && masked[i+1].trim().startsWith('await expect')) {
      edits.push({line:i,start:offset,end:next,text:'',topic:'wait',title:'Remove delay before the retrying assertion'});
    }
    if (/^\s*expect\([^;]+\)\.(?:not\.)?to(?:BeVisible|HaveText|HaveTitle|HaveURL|BeEnabled|HaveValue)\([^;]*\);?\s*$/.test(line) &&
        masked[i].trim().startsWith('expect') && /\basync\b[^{};]*(?:\{[^{}]*\}[^{};]*)?\{[^{}]*$/.test(masked.slice(0,i).join('\n'))) {
      edits.push({line:i,start:offset,end:offset+line.length,text:line.replace('expect','await expect'),
        topic:'await',title:"Prepend missing 'await' to the assertion"});
    }
    offset = next;
  }
  return edits;
}

// A Page used for diagnostics must satisfy the same trust, identity and size checks as edits.
async function resolvePage(api, doc, folder, text, code, cls) {
  const imports = [...text.matchAll(/^import\s*\{\s*(\w+Page)\s*\}\s*from\s*['"](\.[^'"]+)['"]/gm)]
    .filter(m => m[1] === cls && code.startsWith('import',m.index));
  if (imports.length !== 1) return null;
  const path = require('node:path'), fs = require('node:fs/promises');
  const base = path.resolve(path.dirname(doc.fileName),imports[0][2]);
  const root = await fs.realpath(folder.uri.fsPath);
  const extensions = ['.ts','.js','.tsx','.jsx','.mjs','.cjs'];
  const candidates = [];
  const files = extensions.includes(path.extname(base)) ? [base] : extensions.map(ext=>base+ext);
  for (const file of files) {
    try {
      const real = await fs.realpath(file);
      if (!real.startsWith(root+path.sep) || !extensions.includes(path.extname(real))) return null;
      const stat = await fs.stat(real);
      if (!stat.isFile() || stat.size > 131072) return null;
      candidates.push(real);
    } catch (e) { if (e.code !== 'ENOENT') return null; }
  }
  if (candidates.length !== 1) return null;
  for (const open of api.workspace.textDocuments || []) {
    if (!open.isDirty || !open.fileName) continue;
    try {
      if (await fs.realpath(open.fileName) === candidates[0]) return null;
    } catch (error) {
      if (error.code !== 'ENOENT') return null;
    }
  }
  const page = await fs.readFile(candidates[0],'utf8');
  const clean = maskCode(page,doc.languageId);
  if (!clean.includes('export class '+cls+' {') || (clean.match(/\bclass\b/g)||[]).length !== 1) return null;
  return {page, clean};
}

async function readPageChecks(api, doc) {
  const checks = new Map();
  if (!api.workspace.isTrusted || doc.uri.scheme !== 'file') return checks;
  const folder = api.workspace.getWorkspaceFolder(doc.uri);
  if (!folder) return checks;
  const text = doc.getText();
  const code = maskCode(text,doc.languageId);
  const classes = new Set();
  for (const match of code.matchAll(/\bnew\s+(\w+Page)\s*\(/g)) {
    classes.add(match[1]);
    if (classes.size === 16) break;
  }
  await Promise.all([...classes].map(async cls => {
    const resolved = await resolvePage(api,doc,folder,text,code,cls);
    if (!resolved) return;
    const methods = new Set();
    const pattern = /^\s*(?:public\s+)?async\s+(\w+)\s*\([^(){}]*\)\s*\{([^{}]*)\}/gm;
    for (const method of resolved.clean.matchAll(pattern)) {
      const body = method[2];
      if (/\bexpect\b(?:\.soft|\.poll)?\s*\(\s*(?:true|false|1|0)\s*\)/.test(body)) continue;
      if (/\b(?:await|return)\s+expect\b(?:\.soft|\.poll)?\s*\([^;]*?\)\s*\.(?:not\.)?to\w+\s*\(/.test(body)) {
        methods.add(method[1]);
      }
    }
    if (methods.size) checks.set(cls, methods);
  }));
  return checks;
}

// Only suggest imported, locally constructed Pages with a single, verifiable method body.
async function pageEdits(api,doc,issue,topic) {
  if (!api.workspace?.isTrusted || doc.uri.scheme !== 'file' || !['page','check'].includes(topic)) return [];
  const folder = api.workspace.getWorkspaceFolder(doc.uri);
  if (!folder) return [];
  const text = doc.getText(), code = maskCode(text,doc.languageId);
  const line = issue.range.start.line;
  const source = doc.lineAt(line).text;
  const offset = doc.offsetAt(new api.Position(line,0));
  const header = /^\s*(?:test|it)\(.*async\s*\(\s*\{\s*page\s*\}\s*\)\s*=>\s*\{\s*$/;
  const start = topic === 'check' ? offset : code.lastIndexOf('\n',code.lastIndexOf('=>',offset)) + 1;
  if (!header.test(text.slice(start).split(/\r?\n/)[0])) return [];
  const block = code.slice(start).match(/^[^\n]*\n([^{}]*)^\s*\}\);?/m);
  if (!block || offset >= start + block[0].length) return [];
  const bindings = [...block[1].matchAll(/^\s*const (\w+) = new (\w+Page)\(page\);/gm)];
  if (bindings.length !== 1) return [];
  const [,receiver,cls] = bindings[0];
  const resolved = await resolvePage(api, doc, folder, text, code, cls);
  if (!resolved) return [];
  const {page, clean} = resolved;
  if (!/constructor\(\s*(?:(?:private|readonly)\s+)+page:\s*Page\s*\)\s*\{\s*\}/.test(clean)) return [];
  const edits = [];
  for (const m of page.matchAll(/\basync (\w+)\(\)\s*\{\s*(await [^{};\n]+;)\s*\}/g)) {
    if (!clean.startsWith('async',m.index)) continue;
    const prefix = clean.slice(clean.lastIndexOf('\n',m.index)+1,m.index).trim();
    if (prefix && prefix !== 'public') continue;
    const call = 'await '+receiver+'.'+m[1]+'();';
    if (topic === 'page' && /^\s*await page\.(?:locator\(.+\)\.click\(\)|click\(.+\));\s*$/.test(source)
        && m[2] === source.trim().replace('await page.', 'await this.page.')
        && code.indexOf(bindings[0][0],start) < offset) {
      edits.push({start:offset,end:offset+source.length,text:source.replace(source.trim(),call),title:'Use '+call});
    }
    if (topic === 'check' && /^await expect\(this\.page\.(?:locator|getByTestId)\(.+\)\)\.toBeVisible\(\);$/.test(m[2])) {
      const end = start+block[0].lastIndexOf('\n')+1;
      edits.push({start:end,end,text:(source.match(/^\s*/)[0])+'  '+call+(text.includes('\r\n')?'\r\n':'\n'),title:'Verify with '+call});
    }
  }
  return topic === 'page' && edits.length !== 1 ? [] : edits;
}

class SynapseQuickFixProvider {
  constructor(vscode,live) { this.api=vscode; this.live=live; }
  provideCodeActions(doc,range,context,token) {
    const version = doc.version;
    const own = context.diagnostics.filter(d=>['Synapse Hub','synapse-qa-lsp'].includes(d.source) && topics.has(d.code));
    const build = (remote,extra) => {
      if (doc.version !== version || doc.isClosed || token?.isCancellationRequested) return [];
      const edits = safeEdits(doc);
      const result = [];
      for (const d of own) {
        const topic = topics.get(d.code);
        const choices = edits.filter(e=>e.line===d.range.start.line && e.topic===topic);
        if (d.source==='synapse-qa-lsp') {
          for (const e of choices.slice()) {
            const allowed = remote.some(a=>{
              const changes = a?.edit?.changes, uri=String(doc.uri);
              const x=changes?.[uri]?.[0];
              if (!x || a.command || Object.keys(changes).length!==1 || changes[uri].length!==1 || x.newText!==e.text) return false;
              const matches=(p,o)=>p?.line===doc.positionAt(o).line && p.character===doc.positionAt(o).character;
              return matches(x.range?.start,e.start) && matches(x.range?.end,e.end);
            });
            if (!allowed) choices.splice(choices.indexOf(e),1);
          }
        }
        choices.push(...(extra.get(d)||[]));
        for (const edit of choices.length ? choices : [null]) {
          const action = new this.api.CodeAction(edit?.title || guides[topic][0],this.api.CodeActionKind.QuickFix);
          action.diagnostics=[d];
          if (edit) {
            action.edit=new this.api.WorkspaceEdit();
            action.edit.replace(doc.uri,new this.api.Range(doc.positionAt(edit.start),doc.positionAt(edit.end)),edit.text);
            action.isPreferred=choices.length===1 && !extra.has(d);
          } else action.command={command:'synapse.explainFinding',title:action.title,arguments:[topic]};
          result.push(action);
        }
      }
      return result;
    };
    if (!this.live || !own.length) return build([],new Map());
    return (async()=>{
      const remote = own.some(d=>d.source==='synapse-qa-lsp') ? await this.live.actions(doc,range) : [];
      const extra = new Map();
      for (const issue of own) {
        const options=await pageEdits(this.api,doc,issue,topics.get(issue.code));
        if (options.length) extra.set(issue,options);
      }
      return build(remote,extra);
    })();
  }
}
module.exports={SynapseQuickFixProvider,safeEdits,guides,pageEdits,readPageChecks};
