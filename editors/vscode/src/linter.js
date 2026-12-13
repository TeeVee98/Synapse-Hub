// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

const {
  DIAGNOSTIC_CODES,
  PLAYWRIGHT_DELAY_START,
  SLEEP_PATTERNS,
  TAUTOLOGY_PATTERNS,
  SWALLOWED_EXCEPTION_PATTERNS,
  RAW_XPATH_PATTERNS,
  UNAWAITED_EXPECT_PATTERNS,
  DANGLING_EXPECT_PATTERNS
} = require('./constants');

function maskCode(text, language) {
  const literals = language === 'python'
    ? /"""[\s\S]*?(?:"""|$)|'''[\s\S]*?(?:'''|$)|"(?:\\.|[^"\\\r\n])*"|'(?:\\.|[^'\\\r\n])*'|#[^\r\n]*/g
    : /"(?:\\.|[^"\\\r\n])*"|'(?:\\.|[^'\\\r\n])*'|\x60(?:\\[\s\S]|[^\x60\\])*\x60|\/\/[^\r\n]*|\/\*[\s\S]*?(?:\*\/|$)/g;
  return text.replace(literals, literal => literal.replace(/[^\r\n]/g, ' '));
}

function delimiterEnds(code) {
  const stack = [], ends = new Map();
  const closing = new Map([[')', '('], ['}', '{'], [']', '[']]);
  for (let i = 0; i < code.length; i++) {
    const token = code[i];
    if ('({['.includes(token)) stack.push(i);
    else if (closing.has(token)) {
      const start = stack.pop();
      if (code[start] === closing.get(token)) ends.set(start, i);
      else stack.length = 0;
    }
  }
  return ends;
}

function callsVerifiedCheck(body, pageChecks) {
  if (!pageChecks?.size) return false;
  const bindings = new Map();
  for (const m of body.matchAll(/\bconst\s+(\w+)\s*=\s*new\s+(\w+Page)\s*\(/g)) {
    bindings.set(m[1], bindings.has(m[1]) ? null : pageChecks.get(m[2]));
  }
  for (const m of body.matchAll(/(?<![\w.])(\w+)\s*\.\s*(\w+)\s*\(/g)) {
    if (bindings.get(m[1])?.has(m[2])) return true;
  }
  return false;
}

function missingChecks(code, ends, pageChecks, report) {
  for (const m of code.matchAll(/(?<![\w.])(?:test|it)(?:\.(?:only|skip|fixme))?\s*\(/g)) {
    const paren = m.index + m[0].length - 1;
    const end = ends.get(paren);
    if (end == null) continue;
    const callback = /(?:=>|function\s*\([^)]*\))\s*\{/.exec(code.slice(paren, end));
    if (!callback) continue;
    const brace = paren + callback.index + callback[0].length - 1;
    if (!ends.has(brace)) continue;
    const body = code.slice(brace + 1, ends.get(brace))
      .replace(/expect\s*\(\s*(true|false|1|0)\s*\)\.to(?:Be|Equal)\(\s*\1\s*\)/g, '');
    if (/\bexpect(?:\.soft|\.poll)?\s*\([^;]*?\)\s*\.(?:not\.)?to\w+\s*\(|\bassert(?:\.\w+)?\s*\(|\.should\s*\(/.test(body)) continue;
    if (callsVerifiedCheck(body, pageChecks)) continue;
    report(m.index, paren, 'This test never verifies the result. Check the expected outcome.', 'Warning', DIAGNOSTIC_CODES.EMPTY_TEST);
  }
}

function lintDocumentText(text, languageId, fileName, vscodeModule, options = {}) {
  const diagnostics = [];
  function addDiagnostic(issue) {
    if (issue) diagnostics.push(issue);
  }
  const vscode = vscodeModule || (function() {
    try {
      return require('vscode');
    } catch {
      return null;
    }
  })();

  const codeText = maskCode(text, languageId);
  const js = ['javascript', 'typescript', 'javascriptreact', 'typescriptreact'].includes(languageId);
  const ends = js ? delimiterEnds(codeText) : null;
  const isTestScript = /(?:^|[\\/])(?:tests?|Scripts|specs|e2e|cypress|__tests__)[\\/]|\.(?:spec|test|cy)\.\w+$/i.test(fileName)
    && !/(?:^|[\\/])(?:pages|page_objects|page-objects|helpers|fixtures|utils|support)[\\/]|Page\.\w+$/i.test(fileName);
  const offsets = [0];
  for (const m of text.matchAll(/\n/g)) offsets.push(m.index + 1);
  function indexToPosition(str, index) {
    let lo = 0, hi = offsets.length;
    for (let bit = Math.ceil(Math.log2(hi)); bit > 0; bit--) {
      if (hi - lo === 1) break;
      const mid = (hi + lo) >> 1;
      if (offsets[mid] <= index) lo = mid;
      else hi = mid;
    }
    return {line: lo, character: index - offsets[lo]};
  }

  function createDiagnostic(startIdx, endIdx, message, severityLevel, code) {
    if (!codeText[startIdx]?.trim() || diagnostics.length >= 500) return;
    const start = indexToPosition(text, startIdx);
    const end = indexToPosition(text, endIdx);

    if (vscode) {
      const range = new vscode.Range(
        new vscode.Position(start.line, start.character),
        new vscode.Position(end.line, end.character)
      );
      const severity = severityLevel === 'Error'
        ? vscode.DiagnosticSeverity.Error
        : vscode.DiagnosticSeverity.Warning;
      const diag = new vscode.Diagnostic(range, message, severity);
      diag.code = code;
      diag.source = 'Synapse Hub';
      return diag;
    }

    return {
      range: {
        start: { line: start.line, character: start.character },
        end: { line: end.line, character: end.character }
      },
      message,
      severity: severityLevel,
      code,
      source: 'Synapse Hub'
    };
  }

  // 1. Scan Prohibited Static Sleeps
  if (js) {
    for (const call of codeText.matchAll(PLAYWRIGHT_DELAY_START)) {
      const open = call.index + call[0].length - 1;
      const close = ends.get(open);
      if (close == null) continue;
      const argument = codeText.slice(open + 1, close).trim();
      if (!argument) continue;
      const lineEnd = offsets[indexToPosition(text, call.index).line + 1];
      const end = lineEnd == null ? close + 1 : Math.min(close + 1, lineEnd - (text[lineEnd-2] === '\r' ? 2 : 1));
      const high = /^\d+$/.test(argument) && Number(argument) >= 3000;
      addDiagnostic(createDiagnostic(call.index, end,
        'A fixed delay can expire too early. Wait for the expected result.',
        high ? 'Error' : 'Warning', DIAGNOSTIC_CODES.STATIC_SLEEP));
    }
  }
  for (const pattern of SLEEP_PATTERNS) {
    if (!pattern.lang.includes(languageId)) continue;
    let match;
    const regex = new RegExp(pattern.regex.source, pattern.regex.flags);
    while ((match = regex.exec(text)) !== null) {
      addDiagnostic(createDiagnostic(
        match.index,
        match.index + match[0].length,
        'A fixed delay can expire too early. Wait for the expected result.',
        'Warning',
        DIAGNOSTIC_CODES.STATIC_SLEEP
      ));
    }
  }

  // 2. Scan Tautological Assertions
  for (const pattern of TAUTOLOGY_PATTERNS) {
    if (!pattern.lang.includes(languageId)) continue;
    let match;
    const regex = new RegExp(pattern.regex.source, pattern.regex.flags);
    while ((match = regex.exec(text)) !== null) {
      addDiagnostic(createDiagnostic(
        match.index,
        match.index + match[0].length,
        `[Synapse Hub] Fake-Pass tautology: '${match[0]}'. This assertion always passes without verifying application behavior.`,
        'Error',
        DIAGNOSTIC_CODES.TAUTOLOGY
      ));
    }
  }

  // 3. Scan Swallowed Exceptions
  for (const pattern of SWALLOWED_EXCEPTION_PATTERNS) {
    if (!pattern.lang.includes(languageId)) continue;
    let match;
    const regex = new RegExp(pattern.regex.source, pattern.regex.flags);
    while ((match = regex.exec(text)) !== null) {
      addDiagnostic(createDiagnostic(
        match.index,
        match.index + match[0].length,
        `[Synapse Hub] Swallowed exception detected. Catching exceptions without logging or rethrowing conceals system defects.`,
        'Error',
        DIAGNOSTIC_CODES.SWALLOWED_EXCEPTION
      ));
    }
  }

  // 4. Scan Raw XPath & DOM Selectors in Test Scripts (Clean POM Violation)
  if (isTestScript && options.strictCleanPom !== false) {
    for (const pattern of RAW_XPATH_PATTERNS) {
      if (!pattern.lang.includes(languageId)) continue;
      let match;
      const regex = new RegExp(pattern.regex.source, pattern.regex.flags);
      while ((match = regex.exec(text)) !== null) {
        if (match[1] === '\x60' && match[0].includes('${')) continue;
        addDiagnostic(createDiagnostic(
          match.index,
          match.index + match[0].length,
          `[Synapse Hub] Clean POM Violation: Raw locator in test script '${match[0]}'. Encapsulate all locators inside Page Classes.`,
          'Warning',
          DIAGNOSTIC_CODES.CLEAN_POM_VIOLATION
        ));
      }
    }
  }

  // 5. Scan Unawaited Async Assertions (JS/TS)
  if (js) {
    if (isTestScript) missingChecks(codeText, ends, options.pageChecks, (...args) => addDiagnostic(createDiagnostic(...args)));
    const unawaitedRegex = /\bexpect\s*\([^;\n]+\)\s*(?:\.\s*not)?\s*\.\s*(?:toBeVisible|toBeHidden|toHaveText|toHaveValue|toHaveCount|toBeEnabled|toBeDisabled|toBeChecked|toHaveURL|toContainText|toHaveTitle|toHaveAttribute|toHaveClass|toHaveId|toBeFocused|toBeEmpty|toBeAttached|toBeInViewport|toBeOK)\s*\(/g;
    let match;
    while ((match = unawaitedRegex.exec(text)) !== null) {
      const prefix = text.substring(Math.max(0, match.index - 40), match.index);
      if (/\b(?:await|return)\s+$/.test(prefix)) {
        continue;
      }
      addDiagnostic(createDiagnostic(
        match.index,
        match.index + match[0].length,
        `[Synapse Hub] Unawaited async Playwright assertion detected. Without 'await', assertion returns a Pending Promise that never validates.`,
        'Error',
        DIAGNOSTIC_CODES.UNAWAITED_EXPECT
      ));
    }

    // 6. Scan Dangling Assertions without matcher: expect(...)
    const expectStartRegex = /(?:await\s+)?\bexpect(?:\.soft|\.poll)?\s*\(/g;
    let expMatch;
    while ((expMatch = expectStartRegex.exec(codeText)) !== null) {
      const startIdx = expMatch.index;
      let depth = 1;
      let curr = expectStartRegex.lastIndex;
      while (curr < text.length && depth > 0) {
        const ch = codeText[curr];
        if (ch === '(') depth++;
        else if (ch === ')') depth--;
        else if ((ch === ';' || ch === '\n') && depth > 0) break;
        curr++;
      }
      if (depth === 0) {
        const rest = text.substring(curr).trimStart();
        if (!rest.startsWith('.')) {
          const endIdx = rest.startsWith(';') ? curr + text.substring(curr).indexOf(';') + 1 : curr;
          addDiagnostic(createDiagnostic(
            startIdx,
            endIdx,
            `[Synapse Hub] Dangling expect() without matcher. Add .toBeVisible() or .toHaveText() to validate application state.`,
            'Error',
            DIAGNOSTIC_CODES.DANGLING_EXPECT
          ));
        }
      }
    }
  }

  return diagnostics.filter(Boolean);
}

module.exports = {
  maskCode, lintDocumentText
};
