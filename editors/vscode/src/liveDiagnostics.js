// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
'use strict';
const {lintDocumentText} = require('./linter');
const {readPageChecks} = require('./quickFix');
const {DIAGNOSTIC_CODES} = require('./constants');
const languages = ['javascript','typescript','javascriptreact','typescriptreact','python','groovy','java'];
const MAX_BYTES = 2 * 1024 * 1024;

function validRange(document, range) {
  const valid = p => !!p && Number.isInteger(p.line) && Number.isInteger(p.character) &&
    p.line >= 0 && p.line < document.lineCount && p.character >= 0 &&
    p.character <= document.lineAt(p.line).text.length;
  return valid(range?.start) && valid(range?.end) &&
    (range.start.line < range.end.line ||
      (range.start.line === range.end.line && range.start.character <= range.end.character));
}

class LiveDiagnostics {
  constructor(api, collection, factory, changed = () => {}) {
    this.api = api;
    this.collection = collection;
    this.factory = factory;
    this.changed = changed;
    this.documents = new Map();
    this.sessions = new Map();
    this.timers = new Map();
    this.sequence = 0;
  }

  session(root) {
    if (!this.sessions.has(root)) {
      const bridge = this.factory({workspaceRoot:root,
        onDiagnostics: packet => this.publish(bridge,packet),
        onDisconnect: () => {
          for (const item of this.documents.values()) {
            if (item.bridge !== bridge) continue;
            item.open = false;
            this.local(item);
            if (bridge.failures < 2) this.schedule(item.doc);
          }
        }});
      this.sessions.set(root,bridge);
    }
    return this.sessions.get(root);
  }

  schedule(doc) {
    if (!languages.includes(doc.languageId)) return;
    const uri = String(doc.uri);
    clearTimeout(this.timers.get(uri));
    this.timers.set(uri,setTimeout(() => this.sync(doc),150));
  }

  current(item) {
    return this.documents.get(item.uri) === item && item.version === item.doc.version && !item.doc.isClosed;
  }

  async local(item) {
    if (!this.current(item)) return;
    clearTimeout(item.deadline);
    item.owner = 'local';
    const {doc} = item;
    const text = doc.getText();
    let pageChecks, pageUnavailable = false;
    if (this.api.workspace.isTrusted && text.includes('import') && /\bnew\s+\w+Page\s*\(/.test(text)) {
      try {
        pageChecks = await readPageChecks(this.api, doc);
      } catch (error) {
        // A disappearing or unreadable Page cannot prove a check. Keep the warning visible.
        pageUnavailable = true;
        console.warn('Synapse Hub: Page verification unavailable', error.code || error.name);
      }
      if (!this.current(item) || item.owner !== 'local') return;
    }
    const findings = lintDocumentText(text, doc.languageId, doc.fileName,
      this.api.Diagnostic ? this.api : null, {strictCleanPom:item.strict,pageChecks});
    if (pageUnavailable) {
      for (const issue of findings) {
        if (issue.code === DIAGNOSTIC_CODES.EMPTY_TEST) {
          issue.message = 'Could not read the imported Page. Check the file and verify the expected outcome.';
        }
      }
    }
    this.collection.set(doc.uri,findings);
    this.changed();
  }

  publish(bridge, packet) {
    const item = this.documents.get(packet?.uri);
    if (!item || !this.current(item) || item.bridge !== bridge) return;
    if (packet.version == null) return this.local(item);
    if (packet.version !== item.wire) return;
    const list = packet.diagnostics;
    if (!Array.isArray(list) || list.some(d => !validRange(item.doc,d?.range) ||
        typeof d.message !== 'string' || typeof d.code !== 'string' || ![1,2,3,4].includes(d.severity))) {
      return this.local(item);
    }
    clearTimeout(item.deadline);
    const {Range, Diagnostic} = this.api;
    const diagnostics = list.filter(d => item.strict || d.code !== 'CLEAN_POM_VIOLATION').map(d => {
      const {start:a,end:b} = d.range;
      const result = new Diagnostic(new Range(a.line,a.character,b.line,b.character), d.message, d.severity-1);
      result.code = d.code;
      result.source = 'synapse-qa-lsp';
      return result;
    });
    item.owner = 'lsp';
    this.collection.set(item.doc.uri,diagnostics);
    this.changed();
  }

  async sync(doc, save = false) {
    const uri = String(doc.uri);
    clearTimeout(this.timers.get(uri));
    this.timers.delete(uri);
    const {workspace} = this.api;
    const config = workspace.getConfiguration('synapse',doc.uri);
    if (this.closed || doc.isClosed || !languages.includes(doc.languageId) ||
        !config.get('enableRealtimeLinter',true)) return this.close(doc);
    const root = doc.uri.scheme === 'file' && workspace.getWorkspaceFolder(doc.uri)?.uri.fsPath;
    const text = doc.getText();
    if (Buffer.byteLength(text) > MAX_BYTES) {
      this.close(doc);
      this.documents.set(uri,{doc,uri,version:doc.version,owner:'oversized'});
      this.changed();
      return;
    }
    const bridge = root && workspace.isTrusted && config.get('enableLspMode',true) ? this.session(root) : null;
    const previous = this.documents.get(uri);
    if (previous?.bridge && previous.bridge !== bridge) this.close(doc);
    clearTimeout(previous?.deadline);
    const item = {doc,uri,bridge,version:doc.version,wire:++this.sequence,owner:'checking',
      open:!!bridge && previous?.bridge === bridge && previous.open, strict:config.get('strictCleanPom',true)};
    this.documents.set(uri,item);
    if (!bridge) return this.local(item);
    this.changed();
    item.deadline = setTimeout(()=>this.local(item),1500);
    if (bridge.ensureStarted && !await bridge.ensureStarted(true)) return this.local(item);
    if (!this.current(item)) return;
    const textDocument = {uri,version:item.wire};
    const sent = item.open
      ? await bridge.notify('textDocument/didChange',{textDocument,contentChanges:[{text}]},true)
      : await bridge.notify('textDocument/didOpen',{textDocument:{...textDocument,languageId:doc.languageId,text}},true);
    if (!sent) return this.local(item);
    item.open = true;
    if (save && this.current(item)) await bridge.notify('textDocument/didSave',{textDocument},true);
  }

  async actions(doc,range) {
    const item = this.documents.get(String(doc.uri));
    if (!item || !this.current(item) || item.owner !== 'lsp') {
      await this.sync(doc);
      return [];
    }
    const wireRange = {start:{line:range.start.line,character:range.start.character},
      end:{line:range.end.line,character:range.end.character}};
    const result = await item.bridge.sendRequest('textDocument/codeAction',
      {textDocument:{uri:item.uri,version:item.wire},range:wireRange,context:{diagnostics:[]}},
      null,this.api.workspace.isTrusted);
    return this.current(item) && Array.isArray(result) ? result : [];
  }

  invalidate() {
    for (const bridge of this.sessions.values()) bridge.notify('workspace/didChangeWatchedFiles',{changes:[]},true);
    for (const {doc} of this.documents.values()) this.schedule(doc);
  }

  close(doc) {
    const uri = String(doc.uri);
    const item = this.documents.get(uri);
    clearTimeout(this.timers.get(uri));
    this.timers.delete(uri);
    clearTimeout(item?.deadline);
    this.documents.delete(uri);
    this.collection.delete(doc.uri);
    if (item?.open) item.bridge.notify('textDocument/didClose',{textDocument:{uri}},true);
  }

  dispose() {
    this.closed = true;
    for (const timer of this.timers.values()) clearTimeout(timer);
    this.timers.clear();
    for (const item of this.documents.values()) clearTimeout(item.deadline);
    this.documents.clear();
    const stopping = Array.from(this.sessions.values(), s => s.dispose());
    this.sessions.clear();
    return Promise.all(stopping);
  }
}
module.exports = {LiveDiagnostics,languages,validRange};
