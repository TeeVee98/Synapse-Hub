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
