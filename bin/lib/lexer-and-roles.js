// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

/**
 * bin/lib/lexer-and-roles.js
 * Lexical comment/string stripping and file role classification (1:1 parity with infer_linter.py).
 */

'use strict';

const fs = require('fs');
const path = require('path');

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const CHECK_INTERVAL_SECONDS = 86400;
const RETRY_INTERVAL_SECONDS = 1800;
const LEASE_REFRESH_TTL_SECONDS = 180;
const LEASE_APPLY_TTL_SECONDS = 600;

const SUPPORTED_EXTS = new Set(['.ts', '.tsx', '.js', '.jsx', '.py', '.java', '.cs', '.groovy']);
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

const LEXER_JS_RE = /`(?:\\[\s\S]|[^`\\])*`|"(?:\\[\s\S]|[^"\r\n\\])*"|'(?:\\[\s\S]|[^'\r\n\\])*'|\/\*[\s\S]*?\*\/|\/\/[^\r\n]*/g;
const LEXER_HASH_RE = /"""[\s\S]*?"""|'''[\s\S]*?'''|"(?:\\[\s\S]|[^"\r\n\\])*"|'(?:\\[\s\S]|[^'\r\n\\])*'|#[^\r\n]*/g;
const LEXER_CSTYLE_RE = /"""[\s\S]*?"""|'''[\s\S]*?'''|"(?:\\[\s\S]|[^"\r\n\\])*"|'(?:\\[\s\S]|[^'\r\n\\])*'|\/\*[\s\S]*?\*\/|\/\/[^\r\n]*/g;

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

  if (/^test_.*\.py$|_test\.py$/.test(base)) return 'TEST_SCRIPT';
  if (/\.[jt]sx?$/.test(base) && /(?<![\w.])(?:it|test)(?:\.(?:only|skip|fixme))?\s*\(.+?\)/s.test(
    stripCommentsAndStrings(content, path.extname(base)))) return 'TEST_SCRIPT';
  if (base.startsWith('mock-server.') || parts.includes('mocks')) return 'HELPER';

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


// Directory-scoped project policy for the native linter.
const rules = new Set(('EXCESSIVE_HARD_DELAY HARD_DELAY_ANTI_PATTERN FAKE_PASS_NO_ASSERTION NO_ASSERTION_IN_TEST ' +
  'SWALLOWED_EXCEPTION ORPHAN_DATA_RISK TAUTOLOGICAL_ASSERTION EMPTY_TEST_SCRIPT CLEAN_POM_VIOLATION ' +
  'UNAWAITED_ASYNC_ASSERTION DANGLING_ASSERTION_NO_MATCHER').split(' '));

function check(ok, field) {
  if (!ok) throw new Error('Invalid infer_linter.' + field);
}

function object(value) {
  return value && typeof value === 'object' && !Array.isArray(value);
}

function directory(value) {
  check(typeof value === 'string' && !/^[\\/]|[:\0]/.test(value), 'directory');
  const parts = value.split(/[\\/]+/).filter(Boolean);
  check(parts.length && !parts.some(p => p === '.' || p === '..'), 'directory');
  return parts.join('/');
}

function strings(value = []) {
  check(Array.isArray(value) && value.every(v => typeof v === 'string'), 'list');
  return value;
}

function patterns(value) {
  const list = strings(value);
  check(list.length <= 128 && list.every(v => v.length <= 128 &&
    /^(?:[a-zA-Z_]\w*\.)*[a-zA-Z_]\w*\*?$/.test(v)), 'custom_assertion_patterns');
  return list;
}

function compilePolicy(cfg) {
  check(object(cfg), 'config');
  const { ignore_rules: mapping = {}, overrides = [] } = cfg;
  check(object(mapping) && Array.isArray(overrides), 'overrides');
  const scopes = new Map();
  const seen = new Set();
  const add = (dir, ignored, names) => {
    check(strings(ignored).every(r => rules.has(r)), 'ignore_rules');
    const prior = scopes.get(dir);
    scopes.set(dir, {ignored: [...(prior?.ignored || []), ...strings(ignored)], patterns: patterns(names)});
  };
  for (const [key, value] of Object.entries(mapping)) {
    const dir = directory(key);
    check(!scopes.has(dir), 'ignore_rules');
    add(dir, value);
  }
  for (const entry of overrides) {
    check(object(entry) && Object.keys(entry).every(k =>
      ['directory', 'ignore_rules', 'custom_assertion_patterns'].includes(k)), 'overrides');
    const dir = directory(entry.directory);
    check(!seen.has(dir), 'directory');
    seen.add(dir);
    add(dir, entry.ignore_rules, entry.custom_assertion_patterns);
  }
  const globalNames = patterns(cfg.custom_assertion_patterns);
  const disabled = strings(cfg.disabled_rules).map(v => v.toUpperCase());
  return relative => {
    const parts = directory(relative).split('/');
    const ignored = new Set(disabled);
    const names = new Set(globalNames);
    for (let i = 1; i < parts.length; i++) {
      const scope = scopes.get(parts.slice(0, i).join('/'));
      if (scope) {
        scope.ignored.forEach(r => ignored.add(r));
        scope.patterns.forEach(p => names.add(p));
      }
    }
    return {ignored, patterns: [...names]};
  };
}

function loadPolicy(scanDir, explicit) {
  let root = fs.existsSync(scanDir) ? fs.realpathSync(scanDir) : path.resolve(scanDir);
  let file;
  for (let dir = root; ; dir = path.dirname(dir)) {
    file = ['synapse.config.json', '.synapse.json'].map(name => path.join(dir, name)).find(p => fs.existsSync(p));
    if (file || fs.existsSync(path.join(dir, '.git')) || dir === process.cwd()) {
      root = dir;
      break;
    }
    if (dir === path.dirname(dir) || path.dirname(dir) === require('os').homedir() ||
        path.dirname(dir) === require('os').tmpdir()) break;
  }
  const pin = process.env.SYNAPSE_REQUIRED_POLICY_SHA256;
  const selected = explicit || file;
  let config = {};
  let receipt;
  if (selected && pin === undefined) {
    check(fs.statSync(selected).size <= 262144, 'configuration size');
    config = JSON.parse(fs.readFileSync(selected, 'utf8'));
  }
  if (pin !== undefined || (object(config) && Object.hasOwn(config, 'extends'))) {
    ({config, receipt} = require('./policy-pack').load(root, selected, pin));
  }
  check(object(config), 'config');
  const cfg = Object.hasOwn(config, 'infer_linter') ? config.infer_linter : {};
  if (receipt) check(strings(cfg.disabled_rules).every(name => rules.has(name.toUpperCase())), 'disabled_rules');
  const resolve = compilePolicy(cfg);
  return {root, resolve, receipt, exclude: strings(cfg.exclude_paths)};
}

module.exports = {
  compilePolicy,
  loadPolicy,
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
