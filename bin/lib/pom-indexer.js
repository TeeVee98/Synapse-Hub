// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

/**
 * bin/lib/pom-indexer.js
 * Cross-file POM assertion, inheritance, and fixture indexer.
 */

'use strict';

const fs = require('fs');
const path = require('path');
const {
  SUPPORTED_EXTS,
  JS_TS_EXTS,
  IGNORED_DIRS,
  EXCLUDED_METHOD_NAMES,
  GENERIC_COLLISION_METHOD_NAMES,
  stripCommentsAndStrings,
  classifyFileRole
} = require('./lexer-and-roles');

// 3. Cross-File POM Assertion & Inheritance/Fixture Indexer
// ---------------------------------------------------------------------------

const TAUTOLOGY_RE = new RegExp(
  '(?:expect(?:\\.soft|\\.poll)?\\s*\\(\\s*(?:true|1|null|undefined)\\s*\\)\\s*\\.\\s*(?:toBe|toEqual|toBeTruthy|toBeNull|toBeUndefined)\\s*\\(\\s*(?:true|1|null|undefined)?\\s*\\)' +
  '|expect(?:\\.soft|\\.poll)?\\s*\\(\\s*([a-zA-Z0-9_]+)\\s*\\)\\s*\\.\\s*(?:toBe|toEqual)\\s*\\(\\s*\\1\\s*\\)' +
  '|\\bassert\\s+(?:True|true|1\\s*==\\s*1)\\b' +
  '|\\bassert\\s+([a-zA-Z0-9_\\.]+(?:\\([^)]*\\))?)\\s*==\\s*\\2\\b' +
  '|\\bassert\\s+(?:len\\s*\\([^)]*\\)|[a-zA-Z0-9_\\.]+\\.(?:length|size\\(\\)))\\s*(?:>=\\s*0|>\\s*-(?:1|0))\\b' +
  '|assertEquals\\s*\\(\\s*(?:true|1|null)\\s*,\\s*(?:true|1|null)\\s*\\)' +
  '|assertTrue\\s*\\(\\s*(?:true|1)\\s*\\))',
  'gi'
);

const DIRECT_ASSERT_RE = new RegExp(
  '(?:\\bassert(?:Equals|NotEquals|True|False|Null|NotNull|That|Throws|Same|NotSame|ArrayEquals|IterableEquals|All)\\s*\\(' +
  '|\\b(?:Assert|Assertions)\\.[A-Za-z_][A-Za-z0-9_]*\\s*\\(' +
  '|\\b(?:WebUI|WS|Mobile)\\.verify[A-Za-z0-9_]*\\s*\\(' +
  '|\\bKeywordUtil\\.markFailed(?:AndStop)?\\s*\\(' +
  '|\\bassert\\.(?:equal|strictEqual|deepEqual|deepStrictEqual|ok|isTrue|isFalse|throws|rejects|match|include)\\s*\\(' +
  '|\\bpytest\\.raises\\s*\\(' +
  '|\\bself\\.assert[A-Za-z0-9_]*\\s*\\(' +
  '|\\bassert\\s+[^\\s;]' +
  '|\\.(?:should|and)\\s*\\()',
  'm'
);

function hasChainedExpectMatcher(cleanBody) {
  const re = /\bexpect(?:\.soft|\.poll)?\s*\(/g;
  let m;
  while ((m = re.exec(cleanBody)) !== null) {
    let idx = re.lastIndex;
    let depth = 1;
    while (idx < cleanBody.length && depth > 0) {
      const ch = cleanBody[idx];
      if (ch === '(') depth++;
      else if (ch === ')') depth--;
      idx++;
    }
    if (depth !== 0) continue;
    while (idx < cleanBody.length && /\s/.test(cleanBody[idx])) idx++;
    if (idx < cleanBody.length && cleanBody[idx] === '.') {
      const rem = cleanBody.slice(idx + 1, idx + 64);
      if (/^(?:not|resolves|rejects|to[A-Z_][A-Za-z0-9_]*|[a-z][A-Za-z0-9_]*)\b/.test(rem)) {
        return true;
      }
    }
  }
  return false;
}

function bodyHasRealAssertion(cleanBody) {
  if (!cleanBody || !cleanBody.trim()) return false;
  const withoutTaut = cleanBody.replace(TAUTOLOGY_RE, ' ');
  if (hasChainedExpectMatcher(withoutTaut)) return true;
  if (DIRECT_ASSERT_RE.test(withoutTaut)) return true;
  return false;
}

function findMatchingBrace(text, openIdx) {
  let depth = 0;
  for (let i = openIdx; i < text.length; i++) {
    const ch = text[i];
    if (ch === '{') depth++;
    else if (ch === '}') {
      depth--;
      if (depth === 0) return i;
    }
  }
  return -1;
}

function extractCallsFromBody(cleanBody, selfName) {
  const calls = [];
  const seen = new Set();
  const re = /(?:\b(?:this|self|super|[A-Za-z_][A-Za-z0-9_]*)\s*\.\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*\(/g;
  let m;
  while ((m = re.exec(cleanBody)) !== null) {
    const callee = m[1];
    if (EXCLUDED_METHOD_NAMES.has(callee) || callee === selfName) continue;
    if (!seen.has(callee)) {
      seen.add(callee);
      calls.push(callee);
    }
  }
  return calls;
}

function discoverFiles(rootDir, maxFiles = 2000, extraIgnored = new Set()) {
  const found = [];
  if (!rootDir || !fs.existsSync(rootDir)) return found;
  const stat = fs.statSync(rootDir);
  if (stat.isFile()) {
    return [rootDir];
  }

  function walk(dir) {
    if (found.length >= maxFiles) return;
    let entries;
    try {
      entries = fs.readdirSync(dir, { withFileTypes: true });
    } catch {
      return;
    }
    entries.sort((a, b) => a.name.localeCompare(b.name));
    for (const entry of entries) {
      if (found.length >= maxFiles) return;
      const name = entry.name;
      if (entry.isDirectory()) {
        const lower = name.toLowerCase();
        if (IGNORED_DIRS.has(lower) || extraIgnored.has(lower) || name.startsWith('.')) {
          continue;
        }
        walk(path.join(dir, name));
      } else if (entry.isFile()) {
        if (name === '__init__.py' || name === 'setup.py') continue;
        const ext = path.extname(name).toLowerCase();
        if (SUPPORTED_EXTS.has(ext)) {
          found.push(path.join(dir, name));
        }
      }
    }
  }

  walk(rootDir);
  return found;
}

function buildPomAssertionIndex(rootDir, maxDepth = 3, maxFiles = 2000) {
  const files = discoverFiles(rootDir, maxFiles);
  const nodes = [];
  const classParents = {};
  const fixtureClassBindings = {};

  const classDeclRe = /\b(?:export\s+)?(?:default\s+)?(?:abstract\s+)?(?:public\s+|private\s+|protected\s+)?class\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s*<[^>]*>)?(?:\s+extends\s+([A-Za-z_][A-Za-z0-9_]*))?/g;
  const methodRe = /^[ \t]*(?:(?:export|public|private|protected|static|async|override|final|synchronized|abstract|default)[ \t]+)*(?:(?:function|def|void|[A-Za-z_][A-Za-z0-9_<>\[\], \t\?]{0,80}?)[ \t]+)?([A-Za-z_][A-Za-z0-9_]*)[ \t]*(?:<[^>{};\r\n]*>)?[ \t]*\([^)]*\)[ \t]*(?::[ \t]*[^{;=\r\n]+?)?[ \t]*\{/gm;
  const arrowRe = /^[ \t]*(?:export[ \t]+)?(?:const|let|var)[ \t]+([A-Za-z_][A-Za-z0-9_]*)[ \t]*=[ \t]*(?:async[ \t]*)?\([^)]*\)[ \t]*(?::[ \t]*[^=\r\n]+?)?[ \t]*=>[ \t]*\{/gm;

  for (const fpath of files) {
    let content;
    try {
      content = fs.readFileSync(fpath, 'utf-8');
    } catch {
      continue;
    }
    if (!content.trim()) continue;
    const ext = path.extname(fpath).toLowerCase();
    const clean = stripCommentsAndStrings(content, ext);

    // Extract Playwright test.extend<{ fixture: PageClass }>({ fixture: async ({ page }, use) => use(new PageClass(page)) })
    if (JS_TS_EXTS.has(ext) && /extend\s*(?:<|\()/.test(clean)) {
      const genericExtendRe = /\.extend\s*<\s*\{([\s\S]*?)\}\s*>/g;
      let gm;
      while ((gm = genericExtendRe.exec(clean)) !== null) {
        const body = gm[1];
        const propRe = /\b([A-Za-z_][A-Za-z0-9_]*)\s*:\s*([A-Z][A-Za-z0-9_]*)\b/g;
        let pm;
        while ((pm = propRe.exec(body)) !== null) {
          fixtureClassBindings[pm[1]] = pm[2];
        }
      }
      const implExtendRe = /\b([A-Za-z_][A-Za-z0-9_]*)\s*:\s*async\s*\([^)]*\)\s*=>\s*\{[\s\S]{0,240}?new\s+([A-Z][A-Za-z0-9_]*)\s*\(/g;
      let im;
      while ((im = implExtendRe.exec(clean)) !== null) {
        if (!fixtureClassBindings[im[1]]) {
          fixtureClassBindings[im[1]] = im[2];
        }
      }
    }

    if (ext === '.py') {
      // Lightweight Python class inheritance and def scanner
      const pyClassRe = /^class\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:\(([^)]*)\))?\s*:/gm;
      let cm;
      while ((cm = pyClassRe.exec(clean)) !== null) {
        const cls = cm[1];
        const bases = (cm[2] || '').split(',').map((s) => s.trim().split('.').pop()).filter((s) => /^[A-Z][A-Za-z0-9_]*$/.test(s));
        if (bases.length > 0) classParents[cls] = bases;
      }
      continue;
    }

    // Class spans & extends edges
    const classSpans = [];
    classDeclRe.lastIndex = 0;
    let cm;
    while ((cm = classDeclRe.exec(clean)) !== null) {
      const clsName = cm[1];
      const parentName = cm[2];
      if (parentName) {
        if (!classParents[clsName]) classParents[clsName] = [];
        if (!classParents[clsName].includes(parentName)) {
          classParents[clsName].push(parentName);
        }
      }
      const braceIdx = clean.indexOf('{', classDeclRe.lastIndex - 1);
      if (braceIdx === -1) continue;
      const endIdx = findMatchingBrace(clean, braceIdx);
      if (endIdx !== -1) {
        classSpans.push({ clsName, start: braceIdx, end: endIdx });
      }
    }

    function enclosingClass(pos) {
      let best = null;
      for (const sp of classSpans) {
        if (sp.start < pos && pos < sp.end) {
          const len = sp.end - sp.start;
          if (!best || len < best.len) best = { clsName: sp.clsName, len };
        }
      }
      return best ? best.clsName : null;
    }

    const seenKeys = new Set();
    for (const rx of [methodRe, arrowRe]) {
      rx.lastIndex = 0;
      let mm;
      while ((mm = rx.exec(clean)) !== null) {
        const name = mm[1];
        if (EXCLUDED_METHOD_NAMES.has(name) || name.startsWith('test_')) continue;
        const openBrace = clean.lastIndexOf('{', mm.index + mm[0].length);
        if (openBrace === -1) continue;
        const endBrace = findMatchingBrace(clean, openBrace);
        if (endBrace === -1) continue;
        const clsName = enclosingClass(mm.index);
        const key = clsName ? `${clsName}.${name}` : name;
        if (seenKeys.has(key)) continue;
        seenKeys.add(key);
        const body = clean.slice(openBrace + 1, endBrace);
        nodes.push({
          key,
          name,
          className: clsName,
          directAssert: bodyHasRealAssertion(body),
          calls: extractCallsFromBody(body, name)
        });
      }
    }
  }

  // Reverse BFS transitive assertion resolution
  const byKey = new Map();
  const keysByName = new Map();
  for (const n of nodes) {
    if (byKey.has(n.key)) {
      const existing = byKey.get(n.key);
      existing.directAssert = existing.directAssert || n.directAssert;
      existing.calls = Array.from(new Set([...existing.calls, ...n.calls]));
    } else {
      byKey.set(n.key, { ...n });
      if (!keysByName.has(n.name)) keysByName.set(n.name, []);
      keysByName.get(n.name).push(n.key);
    }
  }

  const reverseEdges = new Map();
  for (const k of byKey.keys()) reverseEdges.set(k, new Set());
  for (const [callerKey, callerNode] of byKey.entries()) {
    for (const calleeName of callerNode.calls) {
      const candidates = [];
      if (callerNode.className) {
        const sameKey = `${callerNode.className}.${calleeName}`;
        if (byKey.has(sameKey)) candidates.push(sameKey);
      }
      for (const ck of keysByName.get(calleeName) || []) {
        if (!candidates.includes(ck)) candidates.push(ck);
      }
      for (const calleeKey of candidates) {
        if (calleeKey !== callerKey) {
          reverseEdges.get(calleeKey).add(callerKey);
        }
      }
    }
  }

  const minDepth = new Map();
  const queue = [];
  for (const [key, node] of byKey.entries()) {
    if (node.directAssert) {
      minDepth.set(key, 0);
      queue.push([key, 0]);
    }
  }
  while (queue.length > 0) {
    const [curKey, depth] = queue.shift();
    if (depth >= maxDepth) continue;
    const nextDepth = depth + 1;
    for (const callerKey of reverseEdges.get(curKey) || []) {
      if (!minDepth.has(callerKey) || nextDepth < minDepth.get(callerKey)) {
        minDepth.set(callerKey, nextDepth);
        queue.push([callerKey, nextDepth]);
      }
    }
  }

  const assertionMethods = new Set();
  const qualifiedClassMethods = {};
  for (const key of minDepth.keys()) {
    const node = byKey.get(key);
    assertionMethods.add(node.name);
    if (node.className) {
      if (!qualifiedClassMethods[node.className]) qualifiedClassMethods[node.className] = new Set();
      qualifiedClassMethods[node.className].add(node.name);
    }
  }

  // Propagate asserted methods down inheritance chains (cycle-safe, max depth 5)
  for (let iter = 0; iter < 5; iter++) {
    let changed = false;
    for (const [child, parents] of Object.entries(classParents)) {
      for (const parent of parents) {
        const pMethods = qualifiedClassMethods[parent];
        if (!pMethods || pMethods.size === 0) continue;
        if (!qualifiedClassMethods[child]) qualifiedClassMethods[child] = new Set();
        for (const mName of pMethods) {
          if (!qualifiedClassMethods[child].has(mName)) {
            qualifiedClassMethods[child].add(mName);
            assertionMethods.add(mName);
            changed = true;
          }
        }
      }
    }
    if (!changed) break;
  }

  const classOwnedNames = new Set();
  for (const mSet of Object.values(qualifiedClassMethods)) {
    for (const m of mSet) classOwnedNames.add(m);
  }
  const topLevelNames = new Set(nodes.filter((n) => !n.className).map((n) => n.name));
  const unqualifiedAssertionMethods = new Set();
  for (const m of assertionMethods) {
    if (topLevelNames.has(m) || !classOwnedNames.has(m)) {
      unqualifiedAssertionMethods.add(m);
    }
  }

  return {
    assertionMethods,
    qualifiedClassMethods,
    unqualifiedAssertionMethods,
    fixtureClassBindings,
    classParents
  };
}

function extractReceiverClassBindings(cleanCode, fixtureBindings = {}) {
  const bindings = { ...fixtureBindings };
  if (!cleanCode) return bindings;

  // Track aliased imports: import { CheckoutPage as CP } from ...
  const importAliases = {};
  const aliasRe = /\b([A-Z][A-Za-z0-9_]*)\s+as\s+([A-Z][A-Za-z0-9_]*)\b/g;
  let am;
  while ((am = aliasRe.exec(cleanCode)) !== null) {
    importAliases[am[2]] = am[1];
  }
  const resolveAlias = (cls) => importAliases[cls] || cls;

  const patterns = [
    /\b([A-Za-z_][A-Za-z0-9_]*)\s*:\s*([A-Z][A-Za-z0-9_]*)\b/g,
    /\b(?:const|let|var|final)\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?::\s*[A-Za-z_][A-Za-z0-9_<>]*\s*)?=\s*new\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(/g,
    /\b([A-Za-z_][A-Za-z0-9_]*)\s*=\s*([A-Z][A-Za-z0-9_]*)\s*\(/g
  ];
  for (const re of patterns) {
    let m;
    while ((m = re.exec(cleanCode)) !== null) {
      bindings[m[1]] = resolveAlias(m[2]);
    }
  }
  const javaRe = /\b([A-Z][A-Za-z0-9_]*)\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*new\s+[A-Za-z_][A-Za-z0-9_]*\s*\(/g;
  let jm;
  while ((jm = javaRe.exec(cleanCode)) !== null) {
    bindings[jm[2]] = resolveAlias(jm[1]);
  }
  return bindings;
}

function receiverMatchesClassStem(receiver, className) {
  const rNorm = receiver.replace(/_/g, '').toLowerCase();
  const cNorm = className.replace(/_/g, '').toLowerCase();
  return Boolean(cNorm) && rNorm.endsWith(cNorm);
}

function matchCrossFileAssertions(cleanCode, assertionMap, fileCleanCode = null) {
  if (!assertionMap || !assertionMap.assertionMethods || assertionMap.assertionMethods.size === 0) {
    return 0;
  }
  const methods = assertionMap.assertionMethods;
  const qualifiedMap = assertionMap.qualifiedClassMethods || {};
  const unqualifiedSet = assertionMap.unqualifiedAssertionMethods || new Set();
  const bindings = extractReceiverClassBindings(
    fileCleanCode !== null ? fileCleanCode : cleanCode,
    assertionMap.fixtureClassBindings || {}
  );

  let hits = 0;
  const callRe = /(?:(\b[A-Za-z_][A-Za-z0-9_]*)\s*\.\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*\(/g;
  let m;
  while ((m = callRe.exec(cleanCode)) !== null) {
    const receiver = m[1];
    const callee = m[2];
    if (!methods.has(callee)) continue;

    if (Object.keys(qualifiedMap).length === 0) {
      hits++;
      continue;
    }

    const owningClasses = Object.entries(qualifiedMap)
      .filter(([, clsMethods]) => clsMethods.has(callee))
      .map(([clsName]) => clsName);

    if (!receiver) {
      if (unqualifiedSet.has(callee) || (owningClasses.length === 0 && !GENERIC_COLLISION_METHOD_NAMES.has(callee))) {
        hits++;
      }
      continue;
    }

    if (receiver === 'this' || receiver === 'self' || receiver === 'super') {
      hits++;
      continue;
    }

    const boundCls = bindings[receiver];
    if (boundCls) {
      if (qualifiedMap[boundCls] && qualifiedMap[boundCls].has(callee)) {
        hits++;
      }
      continue;
    }

    if (owningClasses.some((clsName) => receiverMatchesClassStem(receiver, clsName))) {
      hits++;
      continue;
    }

    if (!GENERIC_COLLISION_METHOD_NAMES.has(callee) && owningClasses.length > 0) {
      hits++;
    }
  }
  return hits;
}


module.exports = {
  TAUTOLOGY_RE,
  DIRECT_ASSERT_RE,
  hasChainedExpectMatcher,
  bodyHasRealAssertion,
  findMatchingBrace,
  extractCallsFromBody,
  discoverFiles,
  buildPomAssertionIndex,
  extractReceiverClassBindings,
  receiverMatchesClassStem,
  matchCrossFileAssertions
};
