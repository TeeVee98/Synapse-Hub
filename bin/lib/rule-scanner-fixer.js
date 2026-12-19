// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

/**
 * bin/lib/rule-scanner-fixer.js
 * Static QA defect rule scanner and idempotent auto-fixer engine.
 */

'use strict';

const fs = require('fs');
const path = require('path');
const {
  REPO_ROOT,
  JS_TS_EXTS,
  PLAYWRIGHT_ASYNC_MATCHERS,
  INTERACTION_KEYWORDS,
  stripCommentsAndStrings,
  lineNumberAt,
  classifyFileRole
} = require('./lexer-and-roles');
const {
  TAUTOLOGY_RE,
  DIRECT_ASSERT_RE,
  hasChainedExpectMatcher,
  matchCrossFileAssertions
} = require('./pom-indexer');

// 4. Static Rule Scanner (1:1 parity with infer_linter.py + Clean POM XPath)
// ---------------------------------------------------------------------------

const ASSERTION_RE = new RegExp(
  '\\b(verify[A-Za-z0-9_]*|assert[A-Za-z0-9_]*|waitForToast|checkStatus|assertEquals|assertTrue|assertFalse|assertThat|expect|ensure[A-Z][A-Za-z0-9_]*Exists|check)\\b' +
  '|\\bpytest\\.(?:raises|warns|deprecated_call)\\s*\\(' +
  '|\\.should\\s*\\(' +
  '|\\.and\\s*\\(' +
  '|\\.(?:failure|success)\\s*\\(',
  'gm'
);

const EMPTY_CATCH_RE = new RegExp(
  '(?:catch\\s*(?:\\([^\\)]*\\))?\\s*\\{\\s*(?:(?:console|logger|log)\\.(?:log|warn|error|info)\\([^)]*\\);?\\s*|(?:const|let|var|def)?\\s*_\\s*=\\s*[^;]+;?\\s*)?\\}' +
  '|\\.catch\\s*\\(\\s*(?:\\([^)]*\\)|[a-zA-Z0-9_]+)?\\s*=>\\s*\\{\\s*(?:(?:console|logger|log)\\.(?:log|warn|error|info)\\([^)]*\\);?\\s*|(?:const|let|var|def)?\\s*_\\s*=\\s*[^;]+;?\\s*)?\\}\\s*\\)' +
  '|\\bexcept(?:\\s+[^:]*)?:\\s*(?:pass|\\.\\.\\.|_\\s*=\\s*[^#\\n;]+)(?:\\s*$|\\s*#))',
  'gm'
);

const BENIGN_TRY_CALL_RE = /^[\w.]*\.(?:reconfigure|chmod|flush|set_blocking)\s*\(/;
const OPTIONAL_IMPORT_STMT_RE = /^(?:import\s+[^;\n]+|from\s+[^;\s]+\s+import\s+[^;\n]+)$/;
const IMPORT_ERROR_EXCEPT_RE = /^except\s+(?:ImportError|ModuleNotFoundError|\(\s*(?:ImportError|ModuleNotFoundError)(?:\s*,\s*(?:ImportError|ModuleNotFoundError))*\s*\))(?:\s+as\s+[A-Za-z_]\w*)?\s*:/;

const UNAWAITED_EXPECT_RE = new RegExp(
  '\\bexpect(?:\\.soft|\\.poll)?\\s*\\([^;]{1,300}?\\)\\s*(?:\\.\\s*not)?\\s*\\.\\s*' + PLAYWRIGHT_ASYNC_MATCHERS + '\\s*\\(',
  'gm'
);

const MS_DELAY_RE = /\b(?:Thread\.sleep|(?:page\.)?waitForTimeout|(?:page\.)?wait_for_timeout|cy\.wait)\s*\(\s*([^)]+)\s*\)/;
const SEC_DELAY_RE = /\b(?:WebUI\.delay|time\.sleep|asyncio\.sleep)\s*\(\s*([^)]+)\s*\)/;
const RAW_XPATH_RE = /(?:page\.locator\s*\(\s*(?:'(?:\/\/|\/\*|xpath=)[^']*'|"\/\/[^"]*"|"xpath=[^"]*")\s*\)|findTestObject\s*\(\s*['"][^'"]+['"]\s*\))/;

function isBenignEmptyCatch(cleanCode, matchStart, matchText = '') {
  const exceptHeader = (matchText || cleanCode.slice(matchStart)).trimStart();
  const isImportErrorExcept = IMPORT_ERROR_EXCEPT_RE.test(exceptHeader);
  const beforeLines = cleanCode.slice(0, matchStart).split(/\r?\n/).reverse();
  const bodyLines = [];
  for (const line of beforeLines) {
    const stripped = line.trim();
    if (!stripped) continue;
    if (/^try\s*(?:[:{]|$)/.test(stripped)) {
      if (bodyLines.length === 0) return false;
      if (bodyLines.every((bl) => BENIGN_TRY_CALL_RE.test(bl))) return true;
      return isImportErrorExcept && bodyLines.every((bl) => OPTIONAL_IMPORT_STMT_RE.test(bl));
    }
    bodyLines.push(stripped);
  }
  return false;
}

function formatDisplayRelPath(filePath, baseRoot) {
  let realFile;
  let realRoot;
  try {
    realFile = fs.realpathSync(filePath);
  } catch {
    realFile = path.resolve(filePath);
  }
  try {
    realRoot = fs.realpathSync(baseRoot);
  } catch {
    realRoot = path.resolve(baseRoot);
  }
  const rel = path.relative(realRoot, realFile) || path.basename(realFile);
  if (rel === '..' || rel.startsWith('..' + path.sep) || path.isAbsolute(rel)) {
    return path.resolve(filePath).replace(/\\/g, '/');
  }
  return rel.replace(/\\/g, '/');
}

function findDanglingExpects(cleanCode, rawLines) {
  const dangling = [];
  const re = /(?:await\s+)?\bexpect(?:\.soft|\.poll)?\s*\(/g;
  let m;
  while ((m = re.exec(cleanCode)) !== null) {
    let pos = re.lastIndex;
    let depth = 1;
    const maxScan = Math.min(cleanCode.length, pos + 1200);
    while (pos < maxScan && depth > 0) {
      const ch = cleanCode[pos];
      if (ch === '(') depth++;
      else if (ch === ')') depth--;
      else if (ch === ';' && depth > 0) break;
      pos++;
    }
    if (depth === 0) {
      const rest = cleanCode.slice(pos).trimStart();
      if (!rest.startsWith('.')) {
        const lineNo = lineNumberAt(cleanCode, m.index);
        const rawLine = (rawLines[lineNo - 1] || '').trim();
        dangling.push({ line: lineNo, raw: rawLine });
      }
    }
  }
  return dangling;
}

function hasRealAssertInText(text, patterns = []) {
  const code = text.replace(TAUTOLOGY_RE, ' ');
  if (/\bassert\b(?!\s*[.=;])\s+\S|\.(should|and|success|failure)\s*\(/.test(code)) return true;
  for (const m of code.matchAll(/(?<![\w.])([A-Za-z_]\w*(?:\s*\.\s*[A-Za-z_]\w*)*)\s*\(/g)) {
    if (/\b(function|def|void|class|Task|public|private|static|new)\s+$/.test(code.slice(Math.max(0, m.index-50), m.index))) continue;
    const name = m[1].replace(/\s/g, '');
    ASSERTION_RE.lastIndex = 0;
    if (ASSERTION_RE.test(name + '(') || patterns.some(p => p.endsWith('*') ?
        name.startsWith(p.slice(0,-1)) : name === p)) return true;
  }
  return false;
}

function callEnd(code, start) {
  let depth = 1;
  for (let i = start; i < code.length; i++) {
    if (code[i] === '(') depth++;
    if (code[i] === ')' && --depth === 0) return i;
  }
  return -1;
}

function analyzeScript(filePath, opts = {}) {
  const baseRoot = opts.baseRoot || REPO_ROOT;
  const relPath = formatDisplayRelPath(filePath, baseRoot);
  const content = opts.sourceContent !== undefined
    ? opts.sourceContent
    : fs.readFileSync(filePath, 'utf-8');

  const role = classifyFileRole(filePath, content);
  if (role === 'CONFIG') {
    return {
      file: relPath,
      role,
      defects: [],
      is_clean: true,
      ast_backend: 'native_js_lexer',
      cross_file_assertions_resolved: 0
    };
  }

  const fileExt = path.extname(filePath).toLowerCase() || '.ts';
  const cleanCode = stripCommentsAndStrings(content, fileExt);
  const cleanLines = cleanCode.split(/\r?\n/);
  const rawLines = content.split(/\r?\n/);
  const defects = [];
  let crossFileResolved = 0;

  // Rule: Swallowed Exceptions
  EMPTY_CATCH_RE.lastIndex = 0;
  let ecMatch;
  while ((ecMatch = EMPTY_CATCH_RE.exec(cleanCode)) !== null) {
    if (isBenignEmptyCatch(cleanCode, ecMatch.index, ecMatch[0])) continue;
    defects.push({
      type: 'SWALLOWED_EXCEPTION',
      severity: 'CRITICAL',
      line: lineNumberAt(cleanCode, ecMatch.index),
      message: 'Empty catch block or dummy suppression (_ = err) detected. Swallowed exceptions cause false-pass test runs.'
    });
  }

  const simulated = new Set();
  if (role === 'HELPER') {
    for (const m of cleanCode.matchAll(/\b(?:http|rest)\.(?:get|post|put|delete|patch)\s*\(/g)) {
      const end = callEnd(cleanCode, m.index + m[0].length);
      const body = cleanCode.slice(m.index, end);
      if (end < 0 || !body.includes('=>')) continue;
      for (const d of body.matchAll(/\bwaitForTimeout\s*\(/g)) simulated.add(lineNumberAt(cleanCode, m.index + d.index));
    }
  }
  // Rule: Hard Delays
  for (let i = 0; i < cleanLines.length; i++) {
    const idx = i + 1;
    const line = cleanLines[i];
    const rawLine = (rawLines[i] || line).trim();

    if (simulated.has(idx)) continue;
    const mMs = MS_DELAY_RE.exec(line);
    if (mMs) {
      const arg = mMs[1].trim();
      if (!arg.startsWith('@') && !arg.startsWith("'@") && !arg.startsWith('"@')) {
        if (/^\d+$/.test(arg)) {
          const delayVal = parseInt(arg, 10);
          if (delayVal > 0) {
            const isExcessive = delayVal >= 3000;
            defects.push({
              type: isExcessive ? 'EXCESSIVE_HARD_DELAY' : 'HARD_DELAY_ANTI_PATTERN',
              severity: (isExcessive && role === 'TEST_SCRIPT') ? 'CRITICAL' : 'WARNING',
              line: idx,
              message: `Static sleep of ${delayVal}ms found ('${rawLine}'). Replace with dynamic Smart Wait.`
            });
            continue;
          }
        } else if (/^[a-zA-Z_][a-zA-Z0-9_]*$/.test(arg) && !line.trim().startsWith('cy.wait')) {
          defects.push({
            type: 'HARD_DELAY_ANTI_PATTERN',
            severity: 'WARNING',
            line: idx,
            message: `Static sleep with variable/expression '${arg}' found ('${rawLine}'). Replace with dynamic Smart Wait.`
          });
          continue;
        }
      }
    }

    const mSec = SEC_DELAY_RE.exec(line);
    if (mSec) {
      const arg = mSec[1].trim();
      const numVal = Number(arg);
      if (arg !== '' && !Number.isNaN(numVal)) {
        if (numVal > 0) {
          const delayMs = Math.floor(numVal * 1000);
          const isExcessive = delayMs >= 3000;
          defects.push({
            type: isExcessive ? 'EXCESSIVE_HARD_DELAY' : 'HARD_DELAY_ANTI_PATTERN',
            severity: (isExcessive && role === 'TEST_SCRIPT') ? 'CRITICAL' : 'WARNING',
            line: idx,
            message: `Static sleep of ${numVal}s (${delayMs}ms) found ('${rawLine}'). Replace with dynamic Smart Wait.`
          });
        }
      } else if (/^[a-zA-Z_][a-zA-Z0-9_]*$/.test(arg)) {
        defects.push({
          type: 'HARD_DELAY_ANTI_PATTERN',
          severity: 'WARNING',
          line: idx,
          message: `Static sleep with variable/expression '${arg}' found ('${rawLine}'). Replace with dynamic Smart Wait.`
        });
      }
    }
  }

  // Test Script Specific Invariants
  if (role === 'TEST_SCRIPT') {
    const executableLines = cleanLines
      .map((l) => l.trim())
      .filter((l) => l && !l.startsWith('import ') && !l.startsWith('package ') && !l.startsWith('from '));

    if (executableLines.length === 0) {
      defects.push({
        type: 'EMPTY_TEST_SCRIPT',
        severity: 'CRITICAL',
        line: 1,
        message: 'Test script is empty or contains only comments/imports.'
      });
    }

    // Tautological Assertions
    for (let i = 0; i < cleanLines.length; i++) {
      TAUTOLOGY_RE.lastIndex = 0;
      if (TAUTOLOGY_RE.test(cleanLines[i])) {
        const rawLine = (rawLines[i] || cleanLines[i]).trim();
        defects.push({
          type: 'TAUTOLOGICAL_ASSERTION',
          severity: 'CRITICAL',
          line: i + 1,
          message: `Tautological assertion detected ('${rawLine}'). This check has no independent expectation. Compare the actual result with an expected value from the test case.`
        });
      }
    }

    // Dangling expect(...) without matcher
    for (const d of findDanglingExpects(cleanCode, rawLines)) {
      defects.push({
        type: 'DANGLING_ASSERTION_NO_MATCHER',
        severity: 'CRITICAL',
        line: d.line,
        message: `Dangling expect() call without matcher detected ('${d.raw}').`
      });
    }

    // Clean POM Raw XPath Selector Detection (raw lines since strings are preserved there)
    for (let i = 0; i < rawLines.length; i++) {
      const trimmedClean = (cleanLines[i] || '').trim();
      if (!trimmedClean) continue;
      if (RAW_XPATH_RE.test(rawLines[i])) {
        defects.push({
          type: 'CLEAN_POM_VIOLATION',
          severity: 'WARNING',
          line: i + 1,
          message: `Clean POM violation: raw XPath selector in test script ('${rawLines[i].trim()}'). Encapsulate locators inside a Page Class.`
        });
      }
    }

    // Unawaited Playwright Async Assertions (JS/TS)
    if (JS_TS_EXTS.has(fileExt)) {
      UNAWAITED_EXPECT_RE.lastIndex = 0;
      let um;
      while ((um = UNAWAITED_EXPECT_RE.exec(cleanCode)) !== null) {
        const prefix = cleanCode.slice(Math.max(0, um.index - 40), um.index);
        if (/\b(?:await|return)\s+$/.test(prefix)) continue;
        const surrounding = cleanCode.slice(Math.max(0, um.index - 150), um.index);
        if (surrounding.includes('Promise.all') || surrounding.includes('Promise.allSettled') || surrounding.includes('return ')) {
          continue;
        }
        const lineNo = lineNumberAt(cleanCode, um.index);
        const lineText = (rawLines[lineNo - 1] || '').trim();
        defects.push({
          type: 'UNAWAITED_ASYNC_ASSERTION',
          severity: 'CRITICAL',
          line: lineNo,
          message: `Unawaited async Playwright assertion detected: '${lineText}'.`
        });
      }
    }

    // Missing Assertions / Fake-Pass (with Cross-File POM Indexer)
    const spans = [];
    for (const m of cleanCode.matchAll(/(?<![\w.])(?:test|it)(?:\.(?:only|skip|fixme))?\s*\(/g)) {
      const start = m.index + m[0].length;
      const end = callEnd(cleanCode, start);
      if (end > 0) spans.push([lineNumberAt(cleanCode, m.index), cleanCode.slice(start, end)]);
    }
    const explicit = /test|spec|tc[-_]/i.test(path.basename(filePath));
    const actions = new Set();
    for (const m of cleanCode.matchAll(/\bfunction\s+(\w+)\s*\([^)]*\)\s*\{([^{}]*)\}/g)) {
      if (!hasRealAssertInText(m[2])) actions.add(m[1]);
    }
    for (const [line, body] of spans.length ? spans : [[1, cleanCode]]) {
      const block = body.replace(/(?<![\w.])\w+(?=\s*\()/g, name => actions.has(name) ? 'action' : name);
      const hits = opts.assertionMap ? matchCrossFileAssertions(block, opts.assertionMap, cleanCode) : 0;
      crossFileResolved += hits;
      if (hits || hasRealAssertInText(block, opts.policy?.patterns)) continue;
      const interaction = INTERACTION_KEYWORDS.some(kw => block.includes(kw));
      if (interaction || (executableLines.length && (explicit || spans.length))) {
        defects.push({type: interaction ? 'FAKE_PASS_NO_ASSERTION' : 'NO_ASSERTION_IN_TEST',
          severity: 'WARNING', line, message: 'Test contains no verification or assertion statements.'});
      }
    }
  }

  // Deduplicate by (type, line) & apply synapse-ignore comments
  const seen = new Set();
  const activeDefects = [];
  for (const d of defects) {
    const key = `${d.type}:${d.line}`;
    if (seen.has(key) || opts.policy?.ignored.has(d.type)) continue;
    seen.add(key);

    const lineIdx = d.line || 1;
    const candidates = [];
    if (lineIdx >= 1 && lineIdx <= rawLines.length) candidates.push(rawLines[lineIdx - 1]);
    if (lineIdx > 1 && lineIdx - 1 <= rawLines.length) candidates.push(rawLines[lineIdx - 2]);
    let suppressed = false;
    for (const c of candidates) {
      if (c.toLowerCase().includes('synapse-ignore')) {
        const sm = /synapse-ignore:\s*([A-Za-z0-9_,\s*-]+)/i.exec(c);
        if (sm) {
          const rules = sm[1].split(',').map((r) => r.trim().toUpperCase()).filter(Boolean);
          if (rules.includes('*') || rules.includes('ALL') || rules.includes(d.type.toUpperCase())) {
            suppressed = true;
            break;
          }
        }
      }
    }
    if (!suppressed) activeDefects.push(d);
  }

  return {
    file: relPath,
    role,
    defects: activeDefects,
    is_clean: activeDefects.length === 0,
    ast_backend: 'native_js_lexer',
    cross_file_assertions_resolved: crossFileResolved
  };
}

// ---------------------------------------------------------------------------
// 5. Idempotent Auto-Fixer Engine (1:1 parity with tools/lint/auto_fixer.py)
// ---------------------------------------------------------------------------

function fixCodeContent(content, filePath, rules) {
  const ext = path.extname(filePath).toLowerCase();
  const fixes = [];
  let updated = content;

  // 1. Dangling expect(...) without matcher (JS/TS) — run before unawaited check so single pass is idempotent
  if (!rules || rules.has('DANGLING_ASSERTION_NO_MATCHER')) {
  if (JS_TS_EXTS.has(ext)) {
    const expRe = /(?:await\s+)?\bexpect(?:\.soft|\.poll)?\s*\(/g;
    let pos = 0;
    const parts = [];
    while (pos < updated.length) {
      expRe.lastIndex = pos;
      const m = expRe.exec(updated);
      if (!m) {
        parts.push(updated.slice(pos));
        break;
      }
      parts.push(updated.slice(pos, m.index));
      let curr = expRe.lastIndex;
      let depth = 1;
      while (curr < updated.length && depth > 0) {
        const ch = updated[curr];
        if (ch === '(') depth++;
        else if (ch === ')') depth--;
        else if ((ch === ';' || ch === '\n') && depth > 0) break;
        curr++;
      }
      if (depth === 0) {
        const matchedExpect = updated.slice(m.index, curr);
        const rest = updated.slice(curr);
        const restTrim = rest.trimStart();
        if (!restTrim.startsWith('.')) {
          if (restTrim.startsWith(';')) {
            const semiIdx = rest.indexOf(';');
            const ws = rest.slice(0, semiIdx);
            parts.push(`${matchedExpect}${ws}.toBeVisible();`);
            pos = curr + semiIdx + 1;
            fixes.push("Appended missing '.toBeVisible()' matcher to dangling expect() call");
            continue;
          } else {
            parts.push(`${matchedExpect}.toBeVisible()`);
            pos = curr;
            fixes.push("Appended missing '.toBeVisible()' matcher to dangling expect() call");
            continue;
          }
        }
      }
      parts.push(updated.slice(m.index, curr));
      pos = curr;
    }
    updated = parts.join('');
  }
  }

  // 2. Unawaited async Playwright assertions (JS/TS)
  if (!rules || rules.has('UNAWAITED_ASYNC_ASSERTION') || rules.has('DANGLING_ASSERTION_NO_MATCHER')) {
  if (JS_TS_EXTS.has(ext)) {
    const asyncMatcherRe = new RegExp(`\\.${PLAYWRIGHT_ASYNC_MATCHERS}\\s*\\(`);
    const lines = updated.split(/(\r?\n)/);
    for (let i = 0; i < lines.length; i += 2) {
      const line = lines[i];
      const stripped = line.trimStart();
      if (stripped.startsWith('expect(') && !stripped.startsWith('await ') && !stripped.startsWith('return ')) {
        if (asyncMatcherRe.test(stripped)) {
          const indent = line.slice(0, line.length - stripped.length);
          lines[i] = `${indent}await ${stripped}`;
          fixes.push("Prepended missing 'await' to async Playwright assertion");
        }
      }
    }
    updated = lines.join('');
  }
  }

  // 3. Hard delays
  if (!rules || rules.has('HARD_DELAY_ANTI_PATTERN') || rules.has('EXCESSIVE_HARD_DELAY')) {
  if (JS_TS_EXTS.has(ext)) {
    updated = updated.replace(
      /^([ \t]*)(await\s+)?(?:page\.)?waitForTimeout\s*\(\s*\d+\s*\)\s*;?/gm,
      (_, indent, hasAwait) => {
        fixes.push("Replaced static waitForTimeout with dynamic waitForLoadState('domcontentloaded')");
        return `${indent || ''}${hasAwait ? 'await ' : ''}page.waitForLoadState('domcontentloaded');`;
      }
    );
    updated = updated.replace(
      /^([ \t]*)cy\.wait\s*\(\s*\d+\s*\)\s*;?/gm,
      (_, indent) => {
        fixes.push('Replaced cy.wait() static delay with smart assertion reminder');
        return `${indent || ''}// Synapse: Replaced cy.wait with dynamic assertion\n${indent || ''}cy.get('body').should('be.visible');`;
      }
    );
  } else if (ext === '.py') {
    updated = updated.replace(
      /^([ \t]*)page\.wait_for_timeout\s*\(\s*\d+\s*\)/gm,
      (_, indent) => {
        fixes.push("Replaced page.wait_for_timeout() with page.wait_for_load_state('domcontentloaded')");
        return `${indent || ''}page.wait_for_load_state('domcontentloaded')`;
      }
    );
    updated = updated.replace(
      /^([ \t]*)time\.sleep\s*\(\s*[\d.]+\s*\)/gm,
      (_, indent) => {
        fixes.push('Replaced time.sleep() with smart wait reminder');
        if (updated.includes('page')) {
          return `${indent || ''}page.wait_for_load_state('domcontentloaded')  # Replaced static sleep`;
        }
        return `${indent || ''}# Synapse: Replaced static sleep with dynamic smart wait`;
      }
    );
  } else if (ext === '.groovy' || ext === '.java') {
    updated = updated.replace(
      /^([ \t]*)Thread\.sleep\s*\(\s*\d+\s*\)\s*;?/gm,
      (_, indent) => {
        fixes.push('Replaced Thread.sleep() with dynamic smart wait');
        return `${indent || ''}// Synapse: Replaced static Thread.sleep with dynamic smart wait`;
      }
    );
    updated = updated.replace(
      /^([ \t]*)WebUI\.delay\s*\(\s*\d+\s*\)/gm,
      (_, indent) => {
        fixes.push('Replaced WebUI.delay() with WebUI.waitForPageLoad(10)');
        return `${indent || ''}WebUI.waitForPageLoad(10)`;
      }
    );
  }
  }

  // 4. Swallowed exceptions
  if (!rules || rules.has('SWALLOWED_EXCEPTION')) {
  if (JS_TS_EXTS.has(ext) || ext === '.groovy' || ext === '.java') {
    updated = updated.replace(
      /catch\s*\(\s*([a-zA-Z0-9_]+)\s*\)\s*\{\s*(?:(?:console|logger|log)\.[a-zA-Z]+\([^)]*\);?\s*|(?:const|let|var)?\s*_\s*=[^;]+;?\s*)?\}/g,
      (_, errVar) => {
        const v = errVar || 'err';
        fixes.push(`Fixed swallowed exception in catch (${v}) by re-throwing error`);
        return `catch (${v}) {\n    throw ${v};\n  }`;
      }
    );
    updated = updated.replace(
      /\.catch\s*\(\s*(?:\([^)]*\)|[a-zA-Z0-9_]+)?\s*=>\s*\{\s*\}\s*\)/g,
      () => {
        fixes.push('Fixed swallowed Promise .catch() callback by re-throwing error');
        return '.catch((err) => { throw err; })';
      }
    );
  } else if (ext === '.py') {
    updated = updated.replace(
      /^([ \t]*)except(?:\s+[A-Za-z0-9_.]+(?:\s+as\s+[A-Za-z0-9_]+)?)?\s*:\s*(?:pass|\.\.\.|_\s*=\s*[^#\n;]+)(?:\s*$|\s*#.*$)/gm,
      (_, indent) => {
        fixes.push('Fixed swallowed exception in except block by raising error');
        const ind = indent || '';
        return `${ind}except Exception as err:\n${ind}    raise err`;
      }
    );
  }

  }
  return { content: updated, fixes };
}

function applyFileFix(filePath, dryRun = false, policy) {
  if (!fs.existsSync(filePath) || !fs.statSync(filePath).isFile()) {
    return { file: filePath, fixed: false, fixes: [], error: 'File not found' };
  }
  const original = fs.readFileSync(filePath, 'utf-8');
  let updated = original;
  const fixes = [];
  if (policy) {
    const eligible = new Map();
    for (const d of analyzeScript(filePath, {policy, sourceContent: original}).defects) {
      if (!eligible.has(d.line)) eligible.set(d.line, new Set());
      eligible.get(d.line).add(d.type);
    }
    updated = original.split(/(?<=\n)/).map((line, i) => {
      const rules = eligible.get(i+1);
      if (!rules) return line;
      const fixed = fixCodeContent(line, filePath, rules);
      fixes.push(...fixed.fixes);
      return fixed.content;
    }).join('');
  } else {
    const fixed = fixCodeContent(original, filePath);
    updated = fixed.content;
    fixes.push(...fixed.fixes);
  }
  if (fixes.length === 0 || updated === original) {
    return { file: filePath, fixed: false, fixes: [], error: null };
  }
  if (!dryRun) {
    const tmpPath = `${filePath}.synapse.tmp.${process.pid}`;
    fs.writeFileSync(tmpPath, updated, 'utf-8');
    fs.renameSync(tmpPath, filePath);
  }
  return { file: filePath, fixed: true, dry_run: dryRun, fixes, error: null };
}


// ---------------------------------------------------------------------------
// 6. Content-Hashed Disk Cache (ADR-0071 runtime cache for native Node linter)
// ---------------------------------------------------------------------------

const _NATIVE_CACHE_SCHEMA = 'native-lint-v1';

function _sha256(buf) {
  return require('crypto').createHash('sha256').update(buf).digest('hex');
}

function _fileSha256(filePath) {
  try {
    return _sha256(fs.readFileSync(filePath));
  } catch {
    return '';
  }
}

function createNativeLintCache(root, scanDir, assertionMap, enabled) {
  if (!enabled) {
    return { lookup: () => null, store: () => {}, flush: () => {} };
  }
  const absScan = path.resolve(scanDir);
  const scannerSha = _fileSha256(__filename);
  const amapSig = assertionMap
    ? _sha256(JSON.stringify({
      a: [...(assertionMap.assertion_methods || [])].sort(),
      q: Object.fromEntries(
        Object.entries(assertionMap.qualified_class_methods || {}).sort().map(([k, v]) => [k, [...v].sort()])
      ),
      f: assertionMap.fixture_class_bindings || {},
      p: assertionMap.class_parents || {}
    }))
    : 'none';
  const ctx = _sha256(`${_NATIVE_CACHE_SCHEMA}|${scannerSha}|${path.resolve(root)}|${absScan}|${amapSig}`);
  const cachePath = path.join(root, '.synapse', 'runtime', 'cache', `native_lint_${_sha256(absScan).slice(0, 12)}.json`);
  let entries = {};
  try {
    const parsed = JSON.parse(fs.readFileSync(cachePath, 'utf-8'));
    if (parsed && parsed.ctx === ctx && parsed.entries && typeof parsed.entries === 'object') {
      entries = parsed.entries;
    }
  } catch {
    entries = {};
  }
  let dirty = false;
  const sigs = new Map();

  return {
    lookup(filePath, pol) {
      const key = path.resolve(filePath).replace(/\\/g, '/');
      const rawSha = _fileSha256(filePath);
      if (!rawSha) return null;
      const polSig = pol ? JSON.stringify({
        i: [...(pol.ignored || [])].sort(),
        p: [...(pol.patterns || [])].sort()
      }) : '';
      const sig = _sha256(`${rawSha}|${polSig}`);
      sigs.set(key, sig);
      const hit = entries[key];
      return (hit && hit.s === sig && hit.r && typeof hit.r === 'object') ? hit.r : null;
    },
    store(filePath, result) {
      const key = path.resolve(filePath).replace(/\\/g, '/');
      const sig = sigs.get(key);
      if (sig) {
        entries[key] = { s: sig, r: result };
        dirty = true;
      }
    },
    flush() {
      if (!dirty && fs.existsSync(cachePath)) return;
      try {
        fs.mkdirSync(path.dirname(cachePath), { recursive: true });
        const tmpPath = `${cachePath}.${process.pid}.tmp`;
        fs.writeFileSync(tmpPath, JSON.stringify({ ctx, entries }), 'utf-8');
        fs.renameSync(tmpPath, cachePath);
      } catch {
        // Non-fatal on read-only filesystems or concurrent cache writes.
      }
    }
  };
}


module.exports = {
  isBenignEmptyCatch,
  findDanglingExpects,
  hasRealAssertInText,
  analyzeScript,
  fixCodeContent,
  applyFileFix,
  createNativeLintCache
};
