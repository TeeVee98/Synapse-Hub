// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

'use strict';

const childProcess = require('child_process');
const fs = require('fs');
const path = require('path');
const { pathToFileURL, fileURLToPath } = require('url');

const REQ_ID_REGEX = /\b((?:AC|REQ|BR|FR|NFR|US|YC)[-_]\d+[A-Za-z0-9_-]*)\b/gi;
const JS_TEST_DECL_RE = /^\s*(?:test|it|describe)\s*(?:\.[a-zA-Z]+)?\s*\(\s*['"`]([^'"`]+)['"`]/;
const PY_TEST_DECL_RE = /^\s*(?:async\s+)?def\s+(test_[A-Za-z0-9_]+)\s*\(/;
const PAGE_CLASS_RE = /^\s*(?:export\s+(?:default\s+)?)?(?:public\s+)?class\s+([A-Za-z0-9_]*Page[A-Za-z0-9_]*)\b/;

const SKIP_DIRS = new Set(['.git', 'node_modules', '__pycache__', '.venv', 'dist', 'build', 'reports']);
const SCAN_EXTS = new Set(['.md', '.feature', '.ts', '.tsx', '.js', '.jsx', '.py', '.java', '.groovy']);
const SPEC_EXTS = new Set(['.md', '.feature', '.txt']);

function classifyRtmRole(filePath) {
  const ext = path.extname(filePath).toLowerCase();
  if (SPEC_EXTS.has(ext)) {
    return 'spec';
  }
  const normalized = filePath.replace(/\\/g, '/').toLowerCase();
  if (normalized.includes('/pages/') || path.basename(normalized).includes('page')) {
    return 'page_object';
  }
  return 'test';
}

function normalizePathKey(filePath) {
  const resolved = path.resolve(filePath);
  return process.platform === 'win32' ? resolved.toLowerCase() : resolved;
}

function matchSymbolDeclaration(lineText) {
  const patterns = [JS_TEST_DECL_RE, PY_TEST_DECL_RE, PAGE_CLASS_RE];
  for (const regex of patterns) {
    const match = lineText.match(regex);
    if (match) {
      return match[1];
    }
  }
  return null;
}

function collectAdjacentReqs(lines, lineIdx) {
  const startIdx = Math.max(0, lineIdx - 2);
  const seen = [];
  for (let i = startIdx; i <= lineIdx; i++) {
    const regex = new RegExp(REQ_ID_REGEX.source, 'gi');
    let match = regex.exec(lines[i]);
    while (match !== null) {
      const reqId = match[1].toUpperCase();
      if (!seen.includes(reqId)) {
        seen.push(reqId);
      }
      match = regex.exec(lines[i]);
    }
  }
  return seen;
}

function extractCodeLensEntries(sourceText, filePath) {
  if (!sourceText || typeof sourceText !== 'string') {
    return [];
  }
  const lines = sourceText.split(/\r?\n/);
  const entries = [];
  for (let i = 0; i < lines.length; i++) {
    const symbolName = matchSymbolDeclaration(lines[i]);
    if (!symbolName) {
      continue;
    }
    const reqIds = collectAdjacentReqs(lines, i);
    entries.push({
      symbolName,
      line: i,
      reqIds,
      filePath: filePath || ''
    });
  }
  return entries;
}

function collectCandidateFiles(workspaceRoot, maxFiles) {
  if (!workspaceRoot || maxFiles <= 0 || !fs.existsSync(workspaceRoot)) {
    return [];
  }
  const collected = [];
  const stack = [path.resolve(workspaceRoot)];
  while (stack.length > 0 && collected.length < maxFiles) {
    const current = stack.pop();
    let dirEntries = [];
    try {
      dirEntries = fs.readdirSync(current, { withFileTypes: true });
    } catch (err) {
      continue;
    }
    dirEntries.sort((a, b) => a.name.localeCompare(b.name));
    const subdirs = [];
    for (const entry of dirEntries) {
      if (entry.isDirectory()) {
        if (!SKIP_DIRS.has(entry.name) && !entry.name.startsWith('.')) {
          subdirs.push(path.join(current, entry.name));
        }
        continue;
      }
      if (!entry.isFile()) continue;
      if (!SCAN_EXTS.has(path.extname(entry.name).toLowerCase())) continue;
      collected.push(path.join(current, entry.name));
      if (collected.length >= maxFiles) break;
    }
    for (let i = subdirs.length - 1; i >= 0; i--) {
      stack.push(subdirs[i]);
    }
  }
  return collected;
}

function scanWorkspaceRtmLocations(workspaceRoot, maxFiles = 300) {
  const files = collectCandidateFiles(workspaceRoot, maxFiles);
  const locationsByReq = {};
  for (const filePath of files) {
    let text = '';
    try {
      text = fs.readFileSync(filePath, 'utf-8');
    } catch (err) {
      continue;
    }
    const role = classifyRtmRole(filePath);
    const lines = text.split(/\r?\n/);
    for (let lineIdx = 0; lineIdx < lines.length; lineIdx++) {
      const regex = new RegExp(REQ_ID_REGEX.source, 'gi');
      let match = regex.exec(lines[lineIdx]);
      while (match !== null) {
        const reqId = match[1].toUpperCase();
        if (!locationsByReq[reqId]) {
          locationsByReq[reqId] = [];
        }
        locationsByReq[reqId].push({
          reqId,
          filePath,
          uri: pathToFileURL(filePath).href,
          line: lineIdx,
          startChar: match.index,
          endChar: match.index + match[1].length,
          role
        });
        match = regex.exec(lines[lineIdx]);
      }
    }
  }
  return locationsByReq;
}

function extractReqAtPosition(lineText, character) {
  const regex = new RegExp(REQ_ID_REGEX.source, 'gi');
  let match = regex.exec(lineText);
  while (match !== null) {
    const start = match.index;
    const end = start + match[1].length;
    if (character >= start && character <= end) {
      return match[1].toUpperCase();
    }
    match = regex.exec(lineText);
  }
  return null;
}

function resolveLocalRtmDefinitions(filePath, sourceText, line, character, locationsByReq) {
  if (!sourceText || !locationsByReq || typeof line !== 'number' || typeof character !== 'number') {
    return [];
  }
  const lines = sourceText.split(/\r?\n/);
  if (line < 0 || line >= lines.length) {
    return [];
  }
  const lineText = lines[line];
  if (character < 0 || character > lineText.length) {
    return [];
  }
  const reqId = extractReqAtPosition(lineText, character);
  if (!reqId || !Array.isArray(locationsByReq[reqId])) {
    return [];
  }
  const currentKey = filePath ? normalizePathKey(filePath) : '';
  const currentRole = filePath ? classifyRtmRole(filePath) : 'test';
  const otherLocs = locationsByReq[reqId].filter(
    (loc) => !(normalizePathKey(loc.filePath) === currentKey && loc.line === line)
  );
  const preferred = currentRole === 'spec'
    ? otherLocs.filter((loc) => loc.role !== 'spec')
    : otherLocs.filter((loc) => loc.role === 'spec');
  return preferred.length > 0 ? preferred : otherLocs;
}

function encodeLspFrame(payload) {
  const body = Buffer.from(JSON.stringify(payload), 'utf-8');
  const header = Buffer.from(`Content-Length: ${body.length}\r\n\r\n`, 'ascii');
  return Buffer.concat([header, body]);
}

class LspJsonRpcFrameParser {
  constructor() {
    this._buffer = Buffer.alloc(0);
  }

  feed(chunk) {
    this._buffer = Buffer.concat([this._buffer, Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk)]);
    const messages = [];
    while (true) {
      const sepIdx = this._buffer.indexOf('\r\n\r\n');
      if (sepIdx === -1) break;
      const headerStr = this._buffer.slice(0, sepIdx).toString('ascii');
      const lenMatch = headerStr.match(/Content-Length:\s*(\d+)/i);
      if (!lenMatch) {
        this._buffer = this._buffer.slice(sepIdx + 4);
        continue;
      }
      const contentLen = parseInt(lenMatch[1], 10);
      const totalLen = sepIdx + 4 + contentLen;
      if (this._buffer.length < totalLen) break;
      const bodyStr = this._buffer.slice(sepIdx + 4, totalLen).toString('utf-8');
      this._buffer = this._buffer.slice(totalLen);
      try {
        messages.push(JSON.parse(bodyStr));
      } catch (err) {
        // Ignore malformed frame body without crashing editor bridge
        continue;
      }
    }
    return messages;
  }
}

class LspStdioBridgeClient {
  constructor(options = {}) {
    this._spawn = options.spawn || childProcess.spawn;
    this._pythonBin = options.pythonBin || (process.platform === 'win32' ? 'python' : 'python3');
    this._serverScript = options.serverScript || null;
    this._workspaceRoot = options.workspaceRoot || '.';
    this._outputChannel = options.outputChannel || null;
    this._proc = null;
    this._nextId = 1;
    this._pending = new Map();
    this._inFlightKeys = new Map();
    this._parser = new LspJsonRpcFrameParser();
  }

  _log(message) {
    if (this._outputChannel && typeof this._outputChannel.appendLine === 'function') {
      this._outputChannel.appendLine(`[Synapse LSP Bridge] ${message}`);
    }
  }

  ensureStarted(isWorkspaceTrusted) {
    if (isWorkspaceTrusted === false) {
      this._log('Untrusted workspace: LSP subprocess launch blocked.');
      return false;
    }
    if (this._proc && !this._proc.killed) {
      return true;
    }
    if (!this._serverScript || !fs.existsSync(this._serverScript)) {
      return false;
    }
    const proc = this._spawn(this._pythonBin, [this._serverScript, '--root', this._workspaceRoot], {
      stdio: ['pipe', 'pipe', 'pipe']
    });
    this._proc = proc;
    proc.stdout.on('data', (chunk) => {
      const msgs = this._parser.feed(chunk);
      for (const msg of msgs) {
        if (msg && msg.id !== undefined && this._pending.has(msg.id)) {
          const resolver = this._pending.get(msg.id);
          this._pending.delete(msg.id);
          resolver.resolve(msg.result);
        }
      }
    });
    proc.on('exit', () => {
      for (const resolver of this._pending.values()) {
        resolver.resolve(null);
      }
      this._pending.clear();
      this._inFlightKeys.clear();
      this._proc = null;
    });
    this._sendNotification('initialize', { rootUri: pathToFileURL(path.resolve(this._workspaceRoot)).href }, 0);
    return true;
  }

  _sendNotification(method, params, explicitId) {
    if (!this._proc || !this._proc.stdin || this._proc.killed) return;
    const msg = explicitId !== undefined
      ? { jsonrpc: '2.0', id: explicitId, method, params }
      : { jsonrpc: '2.0', method, params };
    this._proc.stdin.write(encodeLspFrame(msg));
  }

  sendRequest(method, params, dedupeKey, isWorkspaceTrusted, timeoutMs = 1500) {
    if (!this.ensureStarted(isWorkspaceTrusted)) {
      return Promise.resolve(null);
    }
    if (dedupeKey && this._inFlightKeys.has(dedupeKey)) {
      return this._inFlightKeys.get(dedupeKey);
    }
    const reqId = this._nextId++;
    const promise = new Promise((resolve) => {
      const timer = setTimeout(() => {
        this._pending.delete(reqId);
        if (dedupeKey) this._inFlightKeys.delete(dedupeKey);
        resolve(null);
      }, timeoutMs);
      this._pending.set(reqId, {
        resolve: (value) => {
          clearTimeout(timer);
          if (dedupeKey) this._inFlightKeys.delete(dedupeKey);
          resolve(value);
        }
      });
      this._proc.stdin.write(encodeLspFrame({ jsonrpc: '2.0', id: reqId, method, params }));
    });
    if (dedupeKey) {
      this._inFlightKeys.set(dedupeKey, promise);
    }
    return promise;
  }

  dispose() {
    if (this._proc && !this._proc.killed) {
      this._proc.kill();
    }
    this._proc = null;
    this._pending.clear();
    this._inFlightKeys.clear();
  }
}

function isCodeLensEnabled(vscodeApi) {
  const cfg = vscodeApi && vscodeApi.workspace && typeof vscodeApi.workspace.getConfiguration === 'function'
    ? vscodeApi.workspace.getConfiguration('synapse')
    : null;
  if (!cfg || typeof cfg.get !== 'function') return true;
  const val = cfg.get('enableCodeLens', true);
  return val !== false;
}

function isLspBridgeEnabled(vscodeApi) {
  const isTrusted = !(vscodeApi && vscodeApi.workspace && vscodeApi.workspace.isTrusted === false);
  if (!isTrusted) return false;
  const cfg = vscodeApi && vscodeApi.workspace && typeof vscodeApi.workspace.getConfiguration === 'function'
    ? vscodeApi.workspace.getConfiguration('synapse')
    : null;
  if (!cfg || typeof cfg.get !== 'function') return false;
  return cfg.get('enableLspBridge', false) === true;
}

function makeRange(vscodeApi, line, startChar, endChar) {
  if (vscodeApi && typeof vscodeApi.Range === 'function') {
    if (typeof vscodeApi.Position === 'function') {
      return new vscodeApi.Range(new vscodeApi.Position(line, startChar), new vscodeApi.Position(line, endChar));
    }
    return new vscodeApi.Range({ line, character: startChar }, { line, character: endChar });
  }
  return { start: { line, character: startChar }, end: { line, character: endChar } };
}

function makeCodeLens(vscodeApi, range, command) {
  if (vscodeApi && typeof vscodeApi.CodeLens === 'function') {
    return new vscodeApi.CodeLens(range, command);
  }
  return { range, command };
}

class SynapseCodeLensProvider {
  constructor(vscodeApi, lspBridge = null) {
    this._vscode = vscodeApi;
    this._lspBridge = lspBridge;
  }

  async provideCodeLenses(document) {
    if (!document || !isCodeLensEnabled(this._vscode)) {
      return [];
    }
    const uriStr = document.uri && typeof document.uri.toString === 'function'
      ? document.uri.toString()
      : String(document.fileName || '');

    if (this._lspBridge && isLspBridgeEnabled(this._vscode)) {
      const isTrusted = !(this._vscode && this._vscode.workspace && this._vscode.workspace.isTrusted === false);
      const remote = await this._lspBridge.sendRequest(
        'textDocument/codeLens',
        { textDocument: { uri: uriStr } },
        `codeLens:${uriStr}`,
        isTrusted
      );
      if (Array.isArray(remote)) {
        return remote.map((item) => {
          const startLine = item && item.range && item.range.start ? item.range.start.line : 0;
          return makeCodeLens(this._vscode, makeRange(this._vscode, startLine, 0, 0), item.command);
        });
      }
    }

    const entries = extractCodeLensEntries(document.getText(), document.fileName);
    const lenses = [];
    for (const entry of entries) {
      const range = makeRange(this._vscode, entry.line, 0, 0);
      const rtmSuffix = entry.reqIds.length > 0 ? ` | RTM: ${entry.reqIds.join(', ')}` : '';
      lenses.push(
        makeCodeLens(this._vscode, range, {
          title: `$(shield) Run Impact${rtmSuffix}`,
          command: 'synapse.runFileImpact',
          arguments: [uriStr, entry.symbolName]
        })
      );
      lenses.push(
        makeCodeLens(this._vscode, range, {
          title: '$(flame) Mutate',
          command: 'synapse.mutateSymbol',
          arguments: [uriStr, entry.symbolName]
        })
      );
    }
    return lenses;
  }
}

class SynapseRtmDefinitionProvider {
  constructor(vscodeApi, lspBridge = null, maxFiles = 300) {
    this._vscode = vscodeApi;
    this._lspBridge = lspBridge;
    this._maxFiles = maxFiles;
  }

  _getWorkspaceRoot() {
    const folders = this._vscode && this._vscode.workspace && Array.isArray(this._vscode.workspace.workspaceFolders)
      ? this._vscode.workspace.workspaceFolders
      : [];
    const first = folders[0];
    return first && first.uri && first.uri.fsPath ? first.uri.fsPath : null;
  }

  async provideDefinition(document, position) {
    if (!document || !position) {
      return [];
    }
    const uriStr = document.uri && typeof document.uri.toString === 'function'
      ? document.uri.toString()
      : String(document.fileName || '');

    if (this._lspBridge && isLspBridgeEnabled(this._vscode)) {
      const isTrusted = !(this._vscode && this._vscode.workspace && this._vscode.workspace.isTrusted === false);
      const remote = await this._lspBridge.sendRequest(
        'textDocument/definition',
        {
          textDocument: { uri: uriStr },
          position: { line: position.line, character: position.character }
        },
        `definition:${uriStr}:${position.line}:${position.character}`,
        isTrusted
      );
      if (Array.isArray(remote)) {
        return remote.map((loc) => this._toVscodeLocation(loc));
      }
    }

    const wsRoot = this._getWorkspaceRoot();
    if (!wsRoot) {
      return [];
    }
    const locationsByReq = scanWorkspaceRtmLocations(wsRoot, this._maxFiles);
    const targets = resolveLocalRtmDefinitions(
      document.fileName,
      document.getText(),
      position.line,
      position.character,
      locationsByReq
    );
    return targets.map((loc) => this._toVscodeLocation({
      uri: loc.uri,
      range: {
        start: { line: loc.line, character: loc.startChar },
        end: { line: loc.line, character: loc.endChar }
      }
    }));
  }

  _toVscodeLocation(lspLoc) {
    const start = lspLoc.range.start;
    const end = lspLoc.range.end;
    const range = makeRange(this._vscode, start.line, start.character, end.character);
    const fsPath = lspLoc.uri.startsWith('file://') ? fileURLToPath(lspLoc.uri) : lspLoc.uri;
    const uriObj = this._vscode && this._vscode.Uri && typeof this._vscode.Uri.file === 'function'
      ? this._vscode.Uri.file(fsPath)
      : { fsPath, toString: () => lspLoc.uri };
    if (this._vscode && typeof this._vscode.Location === 'function') {
      return new this._vscode.Location(uriObj, range);
    }
    return { uri: uriObj, range };
  }
}

module.exports = {
  REQ_ID_REGEX,
  classifyRtmRole,
  extractCodeLensEntries,
  scanWorkspaceRtmLocations,
  resolveLocalRtmDefinitions,
  encodeLspFrame,
  LspJsonRpcFrameParser,
  LspStdioBridgeClient,
  SynapseCodeLensProvider,
  SynapseRtmDefinitionProvider
};
