// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

/**
 * bin/lib/lexer-and-roles.js
 * Lexical comment/string stripping and file role classification (1:1 parity with infer_linter.py).
 */

'use strict';

const path = require('path');

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const CHECK_INTERVAL_SECONDS = 86400;
const RETRY_INTERVAL_SECONDS = 1800;
const LEASE_REFRESH_TTL_SECONDS = 180;
const LEASE_APPLY_TTL_SECONDS = 600;

const SUPPORTED_EXTS = new Set(['.ts', '.tsx', '.js', '.jsx', '.py', '.java', '.groovy']);
const JS_TS_EXTS = new Set(['.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs']);
const HASH_COMMENT_EXTS = new Set(['.py', '.sh', '.bash', '.zsh', '.yaml', '.yml', '.rb', '.r', '.toml']);

const IGNORED_DIRS = new Set([
  'tools', 'bin', 'node_modules', '.git', '.hg', '.svn', '__pycache__',
  'venv', '.venv', 'env', 'claude-ecosystem-repos', 'dist', 'build',
  '.idea', '.vscode', 'editors', '.mypy_cache', '.pytest_cache', '.ruff_cache',
  '.sandbox_snapshots', 'graphify-out', 'test-results', 'playwright-report',
  'allure-results', 'reports', 'htmlcov'
]);

const EXCLUDED_METHOD_NAMES = new Set([
  'if', 'for', 'while', 'switch', 'catch', 'else', 'try', 'finally', 'return',
  'new', 'throw', 'constructor', '__init__', '__new__', '__repr__', '__str__',
  'setUp', 'tearDown', 'beforeEach', 'afterEach', 'beforeAll', 'afterAll',
  'describe', 'context', 'suite', 'test', 'it', 'class', 'function', 'async', 'await'
]);

const GENERIC_COLLISION_METHOD_NAMES = new Set([
  'validate', 'check', 'verify', 'ensure', 'run', 'execute', 'process', 'handle', 'test', 'init', 'setup'
]);

const PLAYWRIGHT_ASYNC_MATCHERS =
  '(?:toBeVisible|toBeHidden|toHaveText|toHaveValue|toHaveCount|toBeEnabled|toBeDisabled|' +
  'toBeChecked|toHaveURL|toContainText|toHaveTitle|toHaveAttribute|toHaveClass|toHaveId|' +
  'toBeFocused|toBeEmpty|toBeAttached|toBeInViewport|toBeOK)';

const INTERACTION_KEYWORDS = [
  'click', 'select', 'save', 'delete', 'create', 'search',
  'navigate', 'open', 'fill', 'goto', 'post', 'get'
];

// ---------------------------------------------------------------------------
// 1. Lexical Comment & String Stripping (preserves line numbering)
// ---------------------------------------------------------------------------

const LEXER_JS_RE = /`(?:\\[\s\S]|[^`\\])*`|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\/\*[\s\S]*?\*\/|\/\/[^\r\n]*/g;
const LEXER_HASH_RE = /"""[\s\S]*?"""|'''[\s\S]*?'''|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|#[^\r\n]*/g;
const LEXER_CSTYLE_RE = /"""[\s\S]*?"""|'''[\s\S]*?'''|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\/\*[\s\S]*?\*\/|\/\/[^\r\n]*/g;

function stripCommentsAndStrings(sourceCode, fileExt = '.ts') {
  const ext = (fileExt || '.ts').toLowerCase();
  let pattern = LEXER_CSTYLE_RE;
  if (JS_TS_EXTS.has(ext)) {
    pattern = LEXER_JS_RE;
  } else if (HASH_COMMENT_EXTS.has(ext)) {
    pattern = LEXER_HASH_RE;
  }
  return sourceCode.replace(pattern, (match) => match.replace(/[^\r\n]/g, ' '));
}

function lineNumberAt(text, index) {
  let count = 1;
  for (let i = 0; i < index && i < text.length; i++) {
    if (text.charCodeAt(i) === 10) count++;
  }
  return count;
}

// ---------------------------------------------------------------------------
// 2. File Role Classification (1:1 parity with infer_linter.py)
// ---------------------------------------------------------------------------

function classifyFileRole(filePath, content = '') {
  const norm = filePath.replace(/\\/g, '/').toLowerCase();
  const base = path.posix.basename(norm);
  const parts = norm.split('/').slice(0, -1);

  const cfgMarkers = [
    'playwright.config', 'cypress.config', 'wdio.conf',
    'jest.config', 'karma.conf', 'conftest.py', 'tsconfig'
  ];
  if (cfgMarkers.some((cfg) => base.includes(cfg))) return 'CONFIG';
  if (parts.some((p) => p === 'config' || p === '.config')) return 'CONFIG';

  if (
    parts.some((p) => p === 'pages' || p === 'page_objects' || p === 'page-objects' || p === 'po') ||
    (parts.includes('keywords') && norm.includes('pages'))
  ) {
    return 'PAGE_OBJECT';
  }
  if (/(^|_)basepage\b/.test(base) || /[a-z0-9_]page\.(ts|js|py|groovy|java)$/.test(base)) {
    return 'PAGE_OBJECT';
  }
  if (content && (/\bclass\s+[A-Za-z0-9_]*Page\b/.test(content) || /\bextends\s+BasePage\b/.test(content))) {
    return 'PAGE_OBJECT';
  }

  const helperDirs = new Set(['fixtures', 'helpers', 'utils', 'support', 'tools', 'bin', 'benchmarks', 'benchmark']);
  if (parts.some((p) => helperDirs.has(p))) return 'HELPER';
  const helperSuffixes = [
    'helper.ts', 'helper.js', 'helper.py', 'helper.groovy',
    'utils.ts', 'utils.js', 'utils.py', 'fixture.ts', 'fixture.js'
  ];
  if (helperSuffixes.some((sfx) => base.endsWith(sfx))) return 'HELPER';

  const testSuffixes = [
    '_test.py', '.spec.ts', '.spec.js', '.test.ts', '.test.js',
    '.cy.js', '.cy.ts', '.spec.jsx', '.test.jsx', '.tc',
    'test.java', 'tests.java', 'spec.groovy'
  ];
  if (base.startsWith('test_') || testSuffixes.some((sfx) => base.endsWith(sfx))) {
    return 'TEST_SCRIPT';
  }
  if (parts.some((p) => ['tests', 'test', 'e2e', 'specs', 'cypress'].includes(p))) {
    return 'TEST_SCRIPT';
  }
  if (parts.includes('scripts')) {
    if (filePath.endsWith('.groovy') || filePath.endsWith('.tc')) return 'TEST_SCRIPT';
    return 'HELPER';
  }

  return 'TEST_SCRIPT';
}


module.exports = {
  REPO_ROOT,
  CHECK_INTERVAL_SECONDS,
  RETRY_INTERVAL_SECONDS,
  LEASE_REFRESH_TTL_SECONDS,
  LEASE_APPLY_TTL_SECONDS,
  SUPPORTED_EXTS,
  JS_TS_EXTS,
  HASH_COMMENT_EXTS,
  IGNORED_DIRS,
  EXCLUDED_METHOD_NAMES,
  GENERIC_COLLISION_METHOD_NAMES,
  PLAYWRIGHT_ASYNC_MATCHERS,
  INTERACTION_KEYWORDS,
  stripCommentsAndStrings,
  lineNumberAt,
  classifyFileRole
};
