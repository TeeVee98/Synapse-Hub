// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

'use strict';

const assert = require('assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const {
  extractCodeLensEntries,
  scanWorkspaceRtmLocations,
  resolveLocalRtmDefinitions,
  encodeLspFrame,
  LspJsonRpcFrameParser,
  LspStdioBridgeClient,
  SynapseCodeLensProvider,
  SynapseRtmDefinitionProvider
} = require('../src/codeLens');

console.log('Starting Synapse Hub VS Code CodeLens & RTM Unit Tests...\n');

let passCount = 0;
let failCount = 0;

async function it(name, fn) {
  try {
    await fn();
    console.log(`  [PASS] ${name}`);
    passCount++;
  } catch (err) {
    console.error(`  [FAIL] ${name}`);
    console.error(`    ${err && err.stack ? err.stack : String(err)}`);
    failCount++;
  }
}

async function runAll() {
  // 1. Positive: CodeLens extraction across TS/Python/POM
  await it('Extracts CodeLens entries for TS test, Python def test_, and Page Class with REQ/AC tags', () => {
    const tsCode = [
      "import { test } from '@playwright/test';",
      '// Covers REQ-014 and AC-02',
      "test('REQ-014 checkout flow', async ({ page }) => {",
      '  await page.click("#ok");',
      '});'
    ].join('\n');
    const tsEntries = extractCodeLensEntries(tsCode, 'tests/checkout.spec.ts');
    assert.strictEqual(tsEntries.length, 1);
    assert.strictEqual(tsEntries[0].symbolName, 'REQ-014 checkout flow');
    assert.strictEqual(tsEntries[0].line, 2);
    assert.deepStrictEqual(tsEntries[0].reqIds, ['REQ-014', 'AC-02']);

    const pyCode = '# AC-02\ndef test_receipt_display():\n    assert 200 == 200\n';
    const pyEntries = extractCodeLensEntries(pyCode, 'tests/test_billing.py');
    assert.strictEqual(pyEntries.length, 1);
    assert.strictEqual(pyEntries[0].symbolName, 'test_receipt_display');
    assert.deepStrictEqual(pyEntries[0].reqIds, ['AC-02']);

    const pomCode = '// REQ-014\nexport class CheckoutPage {\n  async submit() {}\n}\n';
    const pomEntries = extractCodeLensEntries(pomCode, 'pages/CheckoutPage.ts');
    assert.strictEqual(pomEntries.length, 1);
    assert.strictEqual(pomEntries[0].symbolName, 'CheckoutPage');
    assert.deepStrictEqual(pomEntries[0].reqIds, ['REQ-014']);
  });

  // 2. Positive: Bidirectional RTM Go-to-Definition (spec <-> test)
  await it('Resolves bidirectional RTM definitions between specs and test/page scripts', async () => {
    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'synapse-rtm-'));
    try {
      const specsDir = path.join(tmpDir, 'specs');
      const testsDir = path.join(tmpDir, 'tests');
      fs.mkdirSync(specsDir, { recursive: true });
      fs.mkdirSync(testsDir, { recursive: true });
      const specFile = path.join(specsDir, 'checkout.md');
      const testFile = path.join(testsDir, 'checkout.spec.ts');
      const specText = '# Spec\n- REQ-014: Checkout works.\n- AC-02: Receipt shown.\n';
      const testText = "// Covers REQ-014\ntest('REQ-014 checkout', async () => {});\n";
      fs.writeFileSync(specFile, specText, 'utf-8');
      fs.writeFileSync(testFile, testText, 'utf-8');

      const index = scanWorkspaceRtmLocations(tmpDir, 50);
      assert.ok(Array.isArray(index['REQ-014']));

      const fromTest = resolveLocalRtmDefinitions(testFile, testText, 1, testText.split('\n')[1].indexOf('REQ-014') + 2, index);
      assert.strictEqual(fromTest.length, 1);
      assert.strictEqual(path.resolve(fromTest[0].filePath), path.resolve(specFile));
      assert.strictEqual(fromTest[0].line, 1);

      const fromSpec = resolveLocalRtmDefinitions(specFile, specText, 1, specText.split('\n')[1].indexOf('REQ-014') + 2, index);
      assert.ok(fromSpec.length >= 1);
      assert.strictEqual(path.resolve(fromSpec[0].filePath), path.resolve(testFile));

      const mockVscode = {
        Uri: { file: (p) => ({ fsPath: p }) },
        Range: function (a, b) { this.start = a; this.end = b; },
        Location: function (u, r) { this.uri = u; this.range = r; },
        workspace: {
          isTrusted: true,
          workspaceFolders: [{ uri: { fsPath: tmpDir } }],
          getConfiguration: () => ({ get: () => false })
        }
      };
      const defProvider = new SynapseRtmDefinitionProvider(mockVscode, null, 50);
      const defs = await defProvider.provideDefinition(
        { fileName: testFile, uri: { toString: () => `file://${testFile}` }, getText: () => testText },
        { line: 1, character: testText.split('\n')[1].indexOf('REQ-014') + 2 }
      );
      assert.strictEqual(defs.length, 1);
      assert.strictEqual(path.resolve(defs[0].uri.fsPath), path.resolve(specFile));
    } finally {
      fs.rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  // 3. Negative: Untrusted workspace MUST NEVER spawn Python subprocess and falls back cleanly
  await it('Blocks subprocess spawn in untrusted workspaces and degrades to pure JS CodeLens', async () => {
    let spawnCount = 0;
    const bridge = new LspStdioBridgeClient({
      spawn: () => {
        spawnCount++;
        throw new Error('Subprocess must never spawn in untrusted workspace');
      },
      serverScript: __filename,
      workspaceRoot: process.cwd()
    });
    const untrustedVscode = {
      Range: function (a, b) { this.start = a; this.end = b; },
      CodeLens: function (r, c) { this.range = r; this.command = c; },
      workspace: {
        isTrusted: false,
        getConfiguration: () => ({
          get: (key, defVal) => (key === 'enableLspBridge' ? true : defVal)
        })
      }
    };
    const provider = new SynapseCodeLensProvider(untrustedVscode, bridge);
    const lenses = await provider.provideCodeLenses({
      fileName: 'tests/login.spec.ts',
      uri: { toString: () => require('node:url').pathToFileURL('/tests/login.spec.ts').href },
      getText: () => "// REQ-014\ntest('login', async () => {});\n"
    });
    assert.strictEqual(spawnCount, 0, 'Untrusted workspace must not spawn child processes');
    assert.strictEqual(lenses.length, 2);
    assert.strictEqual(lenses[0].command.command, 'synapse.runFileImpact');
    assert.ok(lenses[0].command.title.includes('RTM: REQ-014'));
    assert.strictEqual(lenses[1].command.command, 'synapse.mutateSymbol');
    bridge.dispose();
  });

  // 4. Boundary: Empty document, multi-REQ cursor selection, out-of-bounds, and split LSP frames
  await it('Handles empty docs, multi-REQ lines, malformed offsets, and split JSON-RPC frames', () => {
    assert.deepStrictEqual(extractCodeLensEntries('', 'empty.spec.ts'), []);
    const index = {
      'REQ-001': [{ reqId: 'REQ-001', filePath: '/specs/a.md', uri: require('node:url').pathToFileURL('/specs/a.md').href, line: 0, startChar: 0, endChar: 7, role: 'spec' }],
      'AC-002': [{ reqId: 'AC-002', filePath: '/specs/a.md', uri: require('node:url').pathToFileURL('/specs/a.md').href, line: 1, startChar: 0, endChar: 6, role: 'spec' }],
      'YC-003': [{ reqId: 'YC-003', filePath: '/specs/a.md', uri: require('node:url').pathToFileURL('/specs/a.md').href, line: 2, startChar: 0, endChar: 6, role: 'spec' }]
    };
    const multiLine = '// REQ-001, AC-002, YC-003\n';
    assert.strictEqual(resolveLocalRtmDefinitions('/tests/a.ts', multiLine, 0, multiLine.indexOf('AC-002') + 2, index)[0].line, 1);
    assert.strictEqual(resolveLocalRtmDefinitions('/tests/a.ts', multiLine, 0, multiLine.indexOf('YC-003') + 2, index)[0].line, 2);
    assert.deepStrictEqual(resolveLocalRtmDefinitions('/tests/a.ts', multiLine, -1, 0, index), []);
    assert.deepStrictEqual(resolveLocalRtmDefinitions('/tests/a.ts', multiLine, 99, 0, index), []);
    assert.deepStrictEqual(resolveLocalRtmDefinitions('/tests/a.ts', multiLine, 0, 999, index), []);

    // Split-chunk Content-Length LSP framing round-trip
    const frame = encodeLspFrame({ jsonrpc: '2.0', id: 7, result: [{ ok: true }] });
    const parser = new LspJsonRpcFrameParser();
    const part1 = parser.feed(frame.slice(0, 12));
    const part2 = parser.feed(frame.slice(12));
    assert.strictEqual(part1.length, 0);
    assert.strictEqual(part2.length, 1);
    assert.strictEqual(part2[0].id, 7);
    assert.strictEqual(part2[0].result[0].ok, true);
  });

  // 5. Cross-stack manifest alignment with package.json
  await it('Verifies package.json declares CodeLens commands and config flags', () => {
    const pkgPath = path.resolve(__dirname, '..', 'package.json');
    const pkg = JSON.parse(fs.readFileSync(pkgPath, 'utf-8'));
    const cmdIds = (pkg.contributes && pkg.contributes.commands || []).map((c) => c.command);
    assert.ok(cmdIds.includes('synapse.runFileImpact'), 'Missing synapse.runFileImpact in package.json');
    assert.ok(cmdIds.includes('synapse.mutateSymbol'), 'Missing synapse.mutateSymbol in package.json');
    const props = (pkg.contributes && pkg.contributes.configuration && pkg.contributes.configuration.properties) || {};
    assert.strictEqual(props['synapse.enableCodeLens'].default, true);
    assert.strictEqual(props['synapse.enableLspBridge'].default, false);
  });

  console.log(`\nTotal: ${passCount + failCount} | Passed: ${passCount} | Failed: ${failCount}`);
  if (failCount > 0) {
    process.exit(1);
  }
}

runAll().catch((err) => {
  console.error(err);
  process.exit(1);
});


const test = require('node:test');
test('positive real stdio handshake, push diagnostics and shutdown resilience', {timeout: 8000}, async () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'synapse bridge '));
  const serverScript = path.resolve(__dirname, '../../../tools/mcp/qa_lsp_server.py');
  let publish;
  const publication = new Promise(resolve => { publish = resolve; });
  const bridge = new LspStdioBridgeClient({serverScript, workspaceRoot: root, onDiagnostics: publish});
  try {
    assert.strictEqual(typeof bridge.notify, 'function');
    const uri = require('url').pathToFileURL(path.join(root, 'a.spec.ts')).href;
    assert.ok(await bridge.notify('textDocument/didOpen', {textDocument: {uri, version: 9, text: 'await page.waitForTimeout(50);'}}, true));
    const result = await publication;
    assert.strictEqual(result.version, 9);
    assert.strictEqual(result.diagnostics[0].code, 'HARD_DELAY_ANTI_PATTERN');
    assert.deepStrictEqual(await bridge.sendRequest('textDocument/codeAction', {textDocument: {uri}}, '', true), []);
    assert.strictEqual(await bridge.sendRequest('unknown', {}, '', true), null);
  } finally {
    await bridge.dispose();
    fs.rmdirSync(root);
  }
});

test('negative frames, boundary header and missing interpreter fallback', async () => {
  for (const input of ['Content-Length: 5242881\r\n\r\n', 'Z'.repeat(8193), 'Content-Length: 1\r\n\r\n{']) {
    assert.throws(() => new LspJsonRpcFrameParser().feed(Buffer.from(input)));
  }
  const bridge = new LspStdioBridgeClient({serverScript: __filename, pythonBin: 'no-such-synapse-python'});
  assert.strictEqual(await bridge.sendRequest('x', {}, '', true), null);
  await bridge.dispose();
  assert.strictEqual(bridge._pending.size, 0);
});

test('orphaned exit cannot stop the replacement or signal a child without a PID',()=>{
  const client=new LspStdioBridgeClient();
  const proc={stdin:{destroyed:true},kill:()=>assert.fail('No OS process was started')};
  assert.equal(client._write({}),false);
  client._proc=proc;
  client._end({pid:77});
  assert.equal(client._proc,proc);
  assert.equal(client._write({}),false);
  client._inFlightKeys.set('stale',Promise.resolve());
  client._end(proc);
  assert.equal(client._inFlightKeys.size,0);
});
test('partial body, empty body and excessive queued output',()=>{
  const parser=new LspJsonRpcFrameParser();
  const frame=encodeLspFrame({id:17,result:'ok'});
  assert.deepEqual(parser.feed(frame.subarray(0,-1)),[]);
  assert.equal(parser.feed(frame.subarray(-1))[0].id,17);
  assert.throws(()=>parser.feed(Buffer.from('Content-Length: 0\r\n\r\n')));
  const client=new LspStdioBridgeClient();
  const proc={exitCode:0,stdin:{writableLength:10485760,write:()=>assert.fail('Backpressure limit')}};
  client._proc=proc;
  assert.equal(client._write({id:7}),false);
  assert.equal(client._proc,null);
});

test('only signal a live child once and never reuse an exited pid',()=>{
  for (const [pid,exitCode,signalCode,killed,expected] of [
    [0,null,null,false,0], [15,null,null,false,1], [15,null,null,true,0],
    [15,1,null,false,0], [15,null,'SIGTERM',false,0]]) {
    const client=new LspStdioBridgeClient();
    let attempts=0;
    const proc={pid,exitCode,signalCode,killed,kill(){attempts++;}};
    client._proc=proc;
    client._end(proc);
    client._end(proc);
    assert.equal(attempts,expected);
  }
});

test('reject non-object JSON-RPC payloads and accept exactly 5 MiB',()=>{
  for (const value of [null,false,1,[], 'bad']) {
    assert.throws(()=>new LspJsonRpcFrameParser().feed(encodeLspFrame(value)));
  }
  const payload={id:1,result:''};
  payload.result='a'.repeat(5*1024*1024-JSON.stringify(payload).length);
  assert.equal(new LspJsonRpcFrameParser().feed(encodeLspFrame(payload))[0].result.length,payload.result.length);
});

test('the bridge never writes initialization bytes to a failed spawn',async()=>{
  const {EventEmitter}=require('node:events');
  const child=new EventEmitter();
  let writes=0;
  child.stdin=Object.assign(new EventEmitter(),{writableLength:0,write(){writes++;}});
  child.stdout=new EventEmitter();
  child.stderr=Object.assign(new EventEmitter(),{resume(){}});
  const bridge=new LspStdioBridgeClient({serverScript:__filename,spawn:()=>{
    queueMicrotask(()=>child.emit('error',Object.assign(Error('missing interpreter'),{code:'ENOENT'})));
    return child;
  }});
  assert.equal(await bridge.ensureStarted(true),false);
  assert.equal(writes,0);
  assert.equal(bridge._pending.size,0);
  assert.equal(bridge.failures,1);
  assert.equal(bridge._proc,null);
  await bridge.dispose();
});
