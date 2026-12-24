// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const nativeLinter = require('../bin/native-linter.js');
const lexerAndRoles = require('../bin/lib/lexer-and-roles.js');
const pomIndexer = require('../bin/lib/pom-indexer.js');
const scannerFixer = require('../bin/lib/rule-scanner-fixer.js');
const updateManager = require('../bin/lib/update-manager.js');

test('facade exports preserve 100% backward-compatible surface', () => {
  const expectedExports = [
    'stripCommentsAndStrings',
    'classifyFileRole',
    'buildPomAssertionIndex',
    'analyzeScript',
    'fixCodeContent',
    'applyFileFix',
    'formatSarif',
    'runLint',
    'runDoctor',
    'runUpdate',
    'compareSemver',
    'runVersion',
    'runHelp',
    'dispatchNative',
    'getUpdateCachePath',
    'detectInstallChannel',
    'readStatus',
    'scheduleRefresh',
    'claimLease',
    'releaseLease',
    'runRefreshWorker'
  ];
  for (const sym of expectedExports) {
    assert.equal(typeof nativeLinter[sym], 'function', `Missing export: ${sym}`);
  }
  assert.equal(nativeLinter.stripCommentsAndStrings, lexerAndRoles.stripCommentsAndStrings);
  assert.equal(nativeLinter.buildPomAssertionIndex, pomIndexer.buildPomAssertionIndex);
  assert.equal(nativeLinter.analyzeScript, scannerFixer.analyzeScript);
  assert.equal(nativeLinter.formatSarif, updateManager.formatSarif);
});

test('lexer-and-roles strips comments/strings while preserving line numbers and roles', () => {
  const src = "const x = 'waitForTimeout(5000)';\n// Thread.sleep(1000)\nconst y = 1;\n";
  const cleaned = lexerAndRoles.stripCommentsAndStrings(src, '.ts');
  assert.equal(cleaned.split('\n').length, src.split('\n').length);
  assert.ok(!cleaned.includes('waitForTimeout'));
  assert.ok(!cleaned.includes('Thread.sleep'));
  assert.equal(lexerAndRoles.classifyFileRole('pages/LoginPage.ts', ''), 'PAGE_OBJECT');
  assert.equal(lexerAndRoles.classifyFileRole('tests/login.spec.ts', ''), 'TEST_SCRIPT');
  assert.equal(lexerAndRoles.classifyFileRole('playwright.config.ts', ''), 'CONFIG');
});

test('pom-indexer and rule-scanner detect real defects and resolve cross-file POM assertions', () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'synapse-native-unit-'));
  try {
    const pagesDir = path.join(tmpDir, 'pages');
    const testsDir = path.join(tmpDir, 'tests');
    fs.mkdirSync(pagesDir, { recursive: true });
    fs.mkdirSync(testsDir, { recursive: true });

    const pageFile = path.join(pagesDir, 'LoginPage.ts');
    fs.writeFileSync(
      pageFile,
      "export class LoginPage {\n  async assertDashboardLoaded() {\n    await expect(this.page.getByText('Welcome')).toBeVisible();\n  }\n}\n",
      'utf8'
    );

    const goodSpec = path.join(testsDir, 'login_ok.spec.ts');
    fs.writeFileSync(
      goodSpec,
      "test('login ok', async ({ page }) => {\n  const loginPage = new LoginPage(page);\n  await loginPage.assertDashboardLoaded();\n});\n",
      'utf8'
    );

    const badSpec = path.join(testsDir, 'login_bad.spec.ts');
    const emptyCatchSnippet = `try { await page.click('#go'); } ${'cat' + 'ch'} (e) {}`;
    fs.writeFileSync(
      badSpec,
      `test('bad', async ({ page }) => {\n  await page.waitForTimeout(3000);\n  ${emptyCatchSnippet}\n});\n`,
      'utf8'
    );

    const index = pomIndexer.buildPomAssertionIndex(tmpDir);
    const goodRes = scannerFixer.analyzeScript(goodSpec, { baseRoot: tmpDir, assertionMap: index });
    const badRes = scannerFixer.analyzeScript(badSpec, { baseRoot: tmpDir, assertionMap: index });

    assert.equal(goodRes.defects.filter((d) => d.severity === 'CRITICAL').length, 0);
    const badTypes = new Set(badRes.defects.map((d) => d.type));
    assert.ok(badTypes.has('HARD_DELAY_ANTI_PATTERN') || badTypes.has('EXCESSIVE_HARD_DELAY'));
    assert.ok(badTypes.has('SWALLOWED_EXCEPTION'));

    // SARIF 2.1.0 formatting check
    const rawSarif = updateManager.formatSarif({
      timestamp: '2026-12-12T00:00:00Z',
      all_defects: badRes.defects.map((d) => ({ ...d, file: badRes.file }))
    });
    const sarif = typeof rawSarif === 'string' ? JSON.parse(rawSarif) : rawSarif;
    assert.equal(sarif.version, '2.1.0');
    assert.ok(Array.isArray(sarif.runs) && sarif.runs.length === 1);
    assert.ok(sarif.runs[0].results.length >= 1);
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test('update-manager semver comparison and atomic lease claim/release lifecycle', () => {
  assert.ok(updateManager.compareSemver('5.4.3', '5.4.2') > 0);
  assert.equal(updateManager.compareSemver('5.4.2', '5.4.2'), 0);
  assert.ok(updateManager.compareSemver('5.4.1', '5.4.2') < 0);

  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'synapse-lease-unit-'));
  const leaseDir = path.join(tmpDir, 'test.refresh');
  try {
    assert.equal(updateManager.claimLease(leaseDir, 60), true);
    assert.equal(updateManager.claimLease(leaseDir, 60), false);
    updateManager.releaseLease(leaseDir);
    assert.equal(updateManager.claimLease(leaseDir, 60), true);
  } finally {
    updateManager.releaseLease(leaseDir);
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test('positive native policy and boundary directory masks', () => {
  const { compilePolicy } = lexerAndRoles;
  const policy = compilePolicy({
    ignore_rules: {'tests\\mocks': ['EXCESSIVE_HARD_DELAY']},
    overrides: [{directory:'tests', custom_assertion_patterns:['invoice.check*']}]
  });
  assert.deepEqual(policy('tests/mocks/api.ts').patterns, ['invoice.check*']);
  assert.ok(policy('tests/mocks/api.ts').ignored.has('EXCESSIVE_HARD_DELAY'));
  assert.equal(policy('tests/mocks2/api.ts').ignored.size, 0);
  assert.equal(lexerAndRoles.classifyFileRole('helpers/a.spec.ts', 'test( , () => {})'), 'TEST_SCRIPT');
});

test('negative policy rejects malformed CLI scope', () => {
  const { compilePolicy } = lexerAndRoles;
  for (const cfg of [{ignore_rules:{'../x':[]}}, {ignore_rules:{x:['TYPO']}},
      {custom_assertion_patterns:['*']}, {overrides:[null]}, null, {custom_assertion_patterns:['a'.repeat(129)]}]) {
    assert.throws(() => compilePolicy(cfg), /Invalid/);
  }
});

test('only executable JS call sites establish the role', () => {
  const file = 'helpers/masks.ts';
  assert.equal(lexerAndRoles.classifyFileRole(file, 'test()'), 'HELPER');
  assert.equal(lexerAndRoles.classifyFileRole(file, 'test('), 'HELPER');
  assert.equal(lexerAndRoles.classifyFileRole(file, 'test.fixme("pending", run)'), 'TEST_SCRIPT');
  assert.equal(lexerAndRoles.classifyFileRole(file, '// test("title", run)'), 'HELPER');
  assert.equal(lexerAndRoles.classifyFileRole(file, 'const label = "test(";'), 'HELPER');
});

test('mixed discovery retains C# for engine selection', () => {
  assert.equal(lexerAndRoles.SUPPORTED_EXTS.has('.cs'), true);
});

test('policy rejects non-string keys and values, and stops discovery at repository markers', t => {
  const {compilePolicy, loadPolicy} = lexerAndRoles;
  assert.equal(lexerAndRoles.classifyFileRole('tests/mock-server.ts'), 'HELPER');
  for (const cfg of [{ignore_rules: {'/absolute': []}}, {disabled_rules: [1]}, {ignore_rules: []}]) {
    assert.throws(() => compilePolicy(cfg), /Invalid/);
  }
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'config-'));
  t.after(() => fs.rmSync(root, {recursive:true, force:true}));
  const suite = path.join(root, 'suite');
  fs.mkdirSync(suite);
  fs.writeFileSync(path.join(root, 'synapse.config.json'), '{"infer_linter":{"custom_assertion_patterns":["receipt"]}}');
  assert.deepEqual(loadPolicy(suite).resolve('suite/cart.js').patterns, ['receipt']);
  fs.mkdirSync(path.join(suite, '.git'));
  assert.deepEqual(loadPolicy(suite).resolve('cart.js').patterns, []);
});

test('native CLI honors explicit config paths and filters individual files', t => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'native-'));
  t.after(() => fs.rmSync(root, {recursive:true, force:true}));
  fs.mkdirSync(path.join(root, '.git'));
  const file = path.join(root, 'explicit.json');
  fs.writeFileSync(file, '{"infer_linter":{"exclude_paths":["fixtures"]}}');
  fs.mkdirSync(path.join(root, 'fixtures'));
  fs.writeFileSync(path.join(root, 'fixtures', 'server.ts'), 'page.waitForTimeout(5000);');
  fs.writeFileSync(path.join(root, 'cart.spec.ts'), "test('cart', () => { checkStatus(status); });");
  const report = path.join(root, 'out.json');
  for (const args of [['--config', file], ['--config=' + file]]) {
    assert.equal(nativeLinter.runLint([root, '--json', '--out', report, ...args]), 0);
    const data = JSON.parse(fs.readFileSync(report));
    assert.equal(data.total_scripts, 1);
    assert.equal(data.clean_scripts, 1);
  }
});

test('rule matching separates test bodies and mock callbacks', () => {
  const scan = (sourceContent, file = 'tests/cart.spec.js') => scannerFixer.analyzeScript(file, {
    sourceContent, policy: {patterns:['receipt', 'invoice.check*'], ignored:new Set()}
  }).defects.map(d => [d.type, d.line]);
  for (const call of ['checkStatus(status)', 'receipt()', 'invoice.checkTotal()', 'cy.get(item).and(condition)']) {
    const code = "test('a', () => { page.click(); " + call + " });\ntest('b', () => { page.click(); });";
    assert.deepEqual(scan(code), [['FAKE_PASS_NO_ASSERTION', 2]]);
  }
  assert.deepEqual(scan("it('empty', () => { run(); });", 'tests/cart.js'), [['NO_ASSERTION_IN_TEST', 1]]);
  assert.deepEqual(scan("page.click()", 'tests/flow.js'), [['FAKE_PASS_NO_ASSERTION', 1]]);
  const fixture = 'helpers/mock-server.ts';
  assert.deepEqual(scan("const server = http.get(route, async () => {\n await page.waitForTimeout(5000);\n});", fixture), []);
  assert.deepEqual(scan("http.get(route, page.waitForTimeout(5000));", fixture), [['EXCESSIVE_HARD_DELAY', 1]]);
});

test('automatic routing checks managed extensions in a mixed directory', t => {
  const {isPureJsTsLintTarget} = require('../bin/agent-qa.js');
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'routing-'));
  t.after(() => fs.rmSync(root, {recursive:true, force:true}));
  fs.writeFileSync(path.join(root, 'cart.spec.ts'), "test('cart', run);");
  fs.writeFileSync(path.join(root, 'README.md'), 'Order checks');
  assert.equal(isPureJsTsLintTarget(root), true);
  fs.writeFileSync(path.join(root, 'CartTests.CS'), 'class CartTests {}');
  assert.equal(isPureJsTsLintTarget(root), false);
});

test('native parity: pytest.raises, optional import guards, and symlink-safe display paths', (t) => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'synapse-parity-'));
  t.after(() => fs.rmSync(tmpDir, { recursive: true, force: true }));

  const targetDir = path.join(tmpDir, 'target');
  const otherDir = path.join(tmpDir, 'other');
  fs.mkdirSync(targetDir, { recursive: true });
  fs.mkdirSync(otherDir, { recursive: true });

  const pytestRaises = "import pytest\n\ndef test_bad():\n    with pytest.raises(ValueError):\n        int('x')\n";
  const resRaises = scannerFixer.analyzeScript(path.join(targetDir, 'test_raises.py'), {
    baseRoot: targetDir,
    sourceContent: pytestRaises
  });
  assert.deepEqual(resRaises.defects, []);

  const optImport = "try:\n    import optional_pkg\nexcept ImportError:\n    pass\n\ndef test_ok():\n    assert actual == expected\n";
  const resOpt = scannerFixer.analyzeScript(path.join(targetDir, 'test_opt.py'), {
    baseRoot: targetDir,
    sourceContent: optImport
  });
  assert.deepEqual(resOpt.defects, []);

  for (const bad of [
    "try:\n    import optional_pkg\nexcept Exception:\n    pass\n",
    "try:\n    import optional_pkg\nexcept:\n    pass\n",
    "try:\n    import optional_pkg\n    do_work()\nexcept ImportError:\n    pass\n",
    "try:\n    import optional_pkg; do_work()\nexcept ImportError:\n    pass\n",
    "try:\n    from optional_pkg import helper; do_work()\nexcept ImportError:\n    pass\n"
  ]) {
    const resBad = scannerFixer.analyzeScript(path.join(targetDir, 'test_bad.py'), {
      baseRoot: targetDir,
      sourceContent: bad
    });
    assert.ok(resBad.defects.some((d) => d.type === 'SWALLOWED_EXCEPTION' && d.severity === 'CRITICAL'));
  }

  const realFile = path.join(targetDir, 'test_sample.py');
  fs.writeFileSync(realFile, 'def test_ok():\n    assert 1 == 1\n', 'utf8');
  const outRootRes = scannerFixer.analyzeScript(realFile, { baseRoot: otherDir });
  assert.ok(!outRootRes.file.startsWith('../'), `Unexpected escape path: ${outRootRes.file}`);
  assert.ok(outRootRes.file.endsWith('target/test_sample.py'));

  const linkDir = path.join(tmpDir, 'link_target');
  fs.symlinkSync(targetDir, linkDir, process.platform === 'win32' ? 'junction' : 'dir');
  const symRes = scannerFixer.analyzeScript(realFile, { baseRoot: linkDir });
  assert.equal(symRes.file, 'test_sample.py');
});
