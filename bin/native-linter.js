#!/usr/bin/env node
// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

/**
 * Synapse Hub Zero-Python Native Node.js Linter & Auto-Fixer Engine
 * =================================================================
 * Pure Node.js >= 18 stdlib (`fs`, `path`, `os`) static QA defect sentinel.
 * Shares rule semantics 1:1 with `tools/lint/infer_linter.py`, `tools/lint/auto_fixer.py`,
 * and `editors/vscode/src/constants.js` so Node-only environments (`node:20-alpine`,
 * Frontend laptops) execute `lint`, `fix`, `doctor`, `version`, and `help` natively
 * in < 50ms with zero Python installed.
 */

'use strict';


const fs = require('fs');
const path = require('path');

const REPO_ROOT = path.resolve(__dirname, '..');

let _lexerMod = null;
let _pomMod = null;
let _scannerMod = null;
let _updateMod = null;

function getLexerMod() {
  if (!_lexerMod) _lexerMod = require('./lib/lexer-and-roles');
  return _lexerMod;
}

function getPomMod() {
  if (!_pomMod) _pomMod = require('./lib/pom-indexer');
  return _pomMod;
}

function getScannerMod() {
  if (!_scannerMod) _scannerMod = require('./lib/rule-scanner-fixer');
  return _scannerMod;
}

function getUpdateMod() {
  if (!_updateMod) _updateMod = require('./lib/update-manager');
  return _updateMod;
}

function readFastHubMeta() {
  let manifest = {};
  let pkg = {};
  try {
    manifest = JSON.parse(fs.readFileSync(path.join(REPO_ROOT, 'skills_manifest.json'), 'utf-8')) || {};
  } catch {
    manifest = {};
  }
  try {
    pkg = JSON.parse(fs.readFileSync(path.join(REPO_ROOT, 'package.json'), 'utf-8')) || {};
  } catch {
    pkg = {};
  }
  const version = manifest.version || pkg.version || '5.5.3';
  const totalSkills = Array.isArray(manifest.skills) ? manifest.skills.length : (manifest.totalSkills || 51);
  const totalProfiles = (manifest.profiles && typeof manifest.profiles === 'object')
    ? Object.keys(manifest.profiles).length
    : 'unknown';
  return { version, totalSkills, totalProfiles };
}

// ---------------------------------------------------------------------------
// CLI Subcommands: lint, fix, version, help & unified dispatcher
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

function _loadNativeCache(cachePath, expectedCtx) {
  try {
    const parsed = JSON.parse(fs.readFileSync(cachePath, 'utf-8'));
    if (parsed && parsed.ctx === expectedCtx && parsed.entries && typeof parsed.entries === 'object') {
      return parsed.entries;
    }
  } catch {
    return {};
  }
  return {};
}

function _saveNativeCache(cachePath, ctx, entries) {
  try {
    fs.mkdirSync(path.dirname(cachePath), { recursive: true });
    const tmpPath = `${cachePath}.${process.pid}.tmp`;
    fs.writeFileSync(tmpPath, JSON.stringify({ ctx, entries }), 'utf-8');
    fs.renameSync(tmpPath, cachePath);
  } catch {
    // Non-fatal on read-only filesystems or concurrent cache writes.
    return;
  }
}

function parseLintFlags(argv, defaultFix = false) {
  const opts = {
    target: null,
    outputPath: null,
    format: 'text',
    strict: true,
    fix: defaultFix,
    dryRun: false,
    noCache: false
  };
  for (let i = 0; i < argv.length; i++) {
    const tok = argv[i];
    if (tok === '--config') {
      opts.config = argv[++i] || null;
    } else if (tok.startsWith('--config=')) {
      opts.config = tok.slice(9) || null;
    } else if (tok === '--json') {
      opts.format = 'json';
    } else if (tok === '--sarif') {
      opts.format = 'sarif';
    } else if (tok === '--format' && i + 1 < argv.length) {
      opts.format = argv[++i];
    } else if (tok.startsWith('--format=')) {
      opts.format = tok.slice('--format='.length);
    } else if ((tok === '--out' || tok === '--output') && i + 1 < argv.length) {
      opts.outputPath = argv[++i];
    } else if ((tok === '--dir' || tok === '--repo') && i + 1 < argv.length) {
      opts.target = argv[++i];
    } else if (tok === '--fix') {
      opts.fix = true;
    } else if (tok === '--dry-run') {
      opts.dryRun = true;
    } else if (tok === '--strict') {
      opts.strict = true;
    } else if (tok === '--no-strict' || tok === '--lenient') {
      opts.strict = false;
    } else if (tok === '--no-cache') {
      opts.noCache = true;
    } else if (!tok.startsWith('-') && !opts.target) {
      opts.target = tok;
    }
  }
  return opts;
}

function resolveScanTargets(targetArg) {
  if (targetArg) {
    const resolved = path.resolve(targetArg);
    if (!fs.existsSync(resolved)) {
      return { scanDir: resolved, files: [] };
    }
    const st = fs.statSync(resolved);
    if (st.isFile()) {
      const supported = getLexerMod().SUPPORTED_EXTS.has(path.extname(resolved).toLowerCase());
      return { scanDir: path.dirname(resolved), files: supported ? [resolved] : [] };
    }
    return { scanDir: resolved, files: getPomMod().discoverFiles(resolved) };
  }

  const cwd = process.cwd();
  const isHub = fs.existsSync(path.join(cwd, 'tools', 'core', 'verify_all.py'));
  const candidates = isHub
    ? ['examples', 'tests', 'test', 'e2e', 'specs', 'cypress']
    : ['Scripts', 'tests', 'test', 'e2e', 'specs', 'cypress'];
  for (const cand of candidates) {
    const candPath = path.join(cwd, cand);
    if (fs.existsSync(candPath) && fs.statSync(candPath).isDirectory()) {
      const files = getPomMod().discoverFiles(candPath);
      if (files.length > 0) return { scanDir: candPath, files };
    }
  }
  return { scanDir: cwd, files: [] };
}

function runLint(argv, defaultFix = false) {
  const opts = parseLintFlags(argv, defaultFix);
  const { scanDir, files: discovered } = resolveScanTargets(opts.target);
  const policies = new Map();
  let root;
  let files;
  try {
    if (opts.config === null) throw new Error('Missing --config value');
    const project = getLexerMod().loadPolicy(scanDir, opts.config);
    root = project.root;
    files = discovered.filter(f => {
      const relative = path.relative(root, fs.realpathSync(f));
      const policy = project.resolve(relative);
      if (relative.split(path.sep).some(p => project.exclude.includes(p))) return false;
      policies.set(f, policy);
      return true;
    });
  } catch (error) {
    console.error('Invalid lint configuration or target: ' + error.message);
    return 2;
  }

  if (files.some(file => /\.(?:cs|java)$/i.test(file))) {
    console.error('Java and C# lint require the Python engine.');
    return 2;
  }

  // Auto-Fix phase if requested
  if (opts.fix || opts.dryRun) {
    const { applyFileFix } = getScannerMod();
    let fixedFiles = 0;
    let totalFixes = 0;
    for (const f of files) {
      const res = applyFileFix(f, opts.dryRun, policies.get(f));
      if (res.fixed) {
        fixedFiles++;
        totalFixes += res.fixes.length;
      }
    }
    if (opts.format === 'text') {
      const verb = opts.dryRun ? 'Previewed (dry-run)' : 'Applied';
      console.log(`[Synapse Native-JS] ${verb} ${totalFixes} fix(es) across ${fixedFiles} file(s).`);
    }
  }

  // Build cross-file POM assertion map only when at least one target file is a test script
  const { classifyFileRole } = getLexerMod();
  const hasTestScripts = files.some((f) => {
    try {
      const role = classifyFileRole(f, fs.readFileSync(f, 'utf-8'));
      return role === 'TEST_SCRIPT';
    } catch {
      return true;
    }
  });
  let assertionMap = null;
  if (files.length > 0 && hasTestScripts && fs.existsSync(scanDir)) {
    let indexRoot = scanDir;
    const baseLower = path.basename(scanDir).toLowerCase();
    if (['tests', 'test', 'e2e', 'specs', 'spec', 'cypress', 'scripts'].includes(baseLower)) {
      const parentDir = path.dirname(scanDir);
      if (parentDir && parentDir !== path.dirname(parentDir) && parentDir !== REPO_ROOT) {
        indexRoot = parentDir;
      }
    }
    assertionMap = getPomMod().buildPomAssertionIndex(indexRoot, 3, 2000);
  }

  const cacheEnabled = !opts.fix && !opts.dryRun && !opts.noCache && process.env.SYNAPSE_NO_CACHE !== '1' && files.length > 0;
  let cacheEntries = null;
  let cachePath = null;
  let cacheCtx = '';
  let cacheDirty = false;
  if (cacheEnabled) {
    const absScan = path.resolve(scanDir);
    const scannerSha = _fileSha256(path.join(__dirname, 'lib', 'rule-scanner-fixer.js'));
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
    cacheCtx = _sha256(`${_NATIVE_CACHE_SCHEMA}|${scannerSha}|${path.resolve(root)}|${absScan}|${amapSig}`);
    cachePath = path.join(root, '.synapse', 'runtime', 'cache', `native_lint_${_sha256(absScan).slice(0, 12)}.json`);
    cacheEntries = _loadNativeCache(cachePath, cacheCtx);
  }

  const { analyzeScript } = getScannerMod();
  const results = [];
  const allDefects = [];
  let criticalCount = 0;
  let warningCount = 0;
  let cleanCount = 0;
  let totalCrossFileResolved = 0;

  for (const f of files) {
    let res = null;
    let cacheKey = '';
    let fileSig = '';
    if (cacheEntries !== null) {
      cacheKey = path.resolve(f).replace(/\\/g, '/');
      const rawSha = _fileSha256(f);
      if (rawSha) {
        const pol = policies.get(f);
        const polSig = pol ? JSON.stringify({
          i: [...(pol.ignored || [])].sort(),
          p: [...(pol.patterns || [])].sort()
        }) : '';
        fileSig = _sha256(`${rawSha}|${polSig}`);
        const hit = cacheEntries[cacheKey];
        if (hit && hit.s === fileSig && hit.r && typeof hit.r === 'object') {
          res = hit.r;
        }
      }
    }
    if (!res) {
      res = analyzeScript(f, { baseRoot: root, assertionMap, policy: policies.get(f) });
      if (cacheEntries !== null && fileSig) {
        cacheEntries[cacheKey] = { s: fileSig, r: res };
        cacheDirty = true;
      }
    }
    results.push(res);
    totalCrossFileResolved += res.cross_file_assertions_resolved;
    let fileCrit = 0;
    let fileWarn = 0;
    for (const d of res.defects) {
      if (d.severity === 'CRITICAL') fileCrit++;
      else fileWarn++;
      allDefects.push({
        file: res.file,
        role: res.role,
        type: d.type,
        severity: d.severity,
        line: d.line,
        message: d.message
      });
    }
    criticalCount += fileCrit;
    warningCount += fileWarn;
    if (res.is_clean) cleanCount++;
  }

  if (cacheEntries !== null && cachePath && (cacheDirty || !fs.existsSync(cachePath))) {
    _saveNativeCache(cachePath, cacheCtx, cacheEntries);
  }

  const totalScripts = files.length;
  let healthScore = 0.0;
  if (totalScripts > 0) {
    const criticalPenalty = (criticalCount * 20.0) / totalScripts;
    const rawScore = (cleanCount / totalScripts) * 100.0 - criticalPenalty;
    healthScore = Math.max(0.0, Math.min(100.0, Math.round(rawScore * 10) / 10));
    if (cleanCount < totalScripts && healthScore >= 100.0) healthScore = 99.0;
    if (cleanCount === 0) healthScore = 0.0;
  }

  const reportData = {
    timestamp: new Date().toISOString(),
    engine: 'native-js',
    total_scripts: totalScripts,
    clean_scripts: cleanCount,
    critical_defects: criticalCount,
    warnings: warningCount,
    health_score_pct: healthScore,
    cross_file_assertions_resolved: totalCrossFileResolved,
    defect_details: results.filter((r) => !r.is_clean),
    all_defects: allDefects
  };

  if (!totalScripts) {
    reportData.error = 'NO_ELIGIBLE_FILES';
    console.error(`No eligible source files found in ${scanDir}. Check the target and exclusions.`);
  }
  const exitCode = totalScripts ? Number(criticalCount > 0) : 2;

  if (opts.format === 'sarif') {
    const out = getUpdateMod().formatSarif(reportData);
    if (opts.outputPath) {
      fs.mkdirSync(path.dirname(path.resolve(opts.outputPath)), { recursive: true });
      fs.writeFileSync(opts.outputPath, out, 'utf-8');
    } else {
      console.log(out);
    }
    return exitCode;
  }

  if (opts.format === 'json') {
    const out = JSON.stringify(reportData, null, 2);
    if (opts.outputPath) {
      fs.mkdirSync(path.dirname(path.resolve(opts.outputPath)), { recursive: true });
      fs.writeFileSync(opts.outputPath, out, 'utf-8');
    } else {
      console.log(out);
    }
    return exitCode;
  }

  if (!totalScripts) return exitCode;

  // Text report
  console.log(`\n[Synapse Native-JS Linter] Scanned ${totalScripts} file(s) | Clean: ${cleanCount}/${totalScripts} | Critical: ${criticalCount} | Warnings: ${warningCount} | Health: ${healthScore.toFixed(1)}%`);
  for (const d of allDefects.slice(0, 25)) {
    console.log(`  [${d.severity}] ${d.type} (${d.file}:${d.line}) - ${d.message}`);
  }
  if (allDefects.length > 25) {
    console.log(`  ... and ${allDefects.length - 25} more defect(s).`);
  }

  if (opts.strict) {
    const antiPatterns = allDefects.filter((d) => [
      'FAKE_PASS_NO_ASSERTION', 'NO_ASSERTION_IN_TEST', 'DANGLING_ASSERTION_NO_MATCHER',
      'HARD_DELAY_ANTI_PATTERN', 'EXCESSIVE_HARD_DELAY'
    ].includes(d.type)).length;
    getUpdateMod().notifyReleaseHint(REPO_ROOT, opts.format === 'text', {});
    return (criticalCount === 0 && antiPatterns === 0) ? 0 : 1;
  }
  getUpdateMod().notifyReleaseHint(REPO_ROOT, opts.format === 'text', {});
  return criticalCount === 0 ? 0 : 1;
}

function runVersion() {
  const { version, totalSkills, totalProfiles } = readFastHubMeta();
  console.log(`Synapse Hub CLI v${version} (Native Node.js Engine)`);
  console.log(`Catalog: ${totalSkills} Standardized Skills | ${totalProfiles} Profiles | Zero-Python Native Active`);
  console.log('Created by: Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>');
  console.log('License   : MIT (Attribution Required)');
  return 0;
}

function runHelp() {
  const { version } = readFastHubMeta();
  console.log(`Synapse Hub CLI v${version} (Native Node.js Engine) — Enterprise AI Quality Engineering Hub`);
  console.log('');
  console.log('Usage:');
  console.log('  synapse-hub <command> [options] [--engine auto|python|native-js]');
  console.log('  Package: @teevee98/synapse-hub (aliases: synapse, agent-qa)');
  console.log('');
  console.log('Zero-Python Native JS/TS commands:');
  console.log('  lint [target] [--json|--sarif] [--fix] [--dry-run]   Static QA defect & Clean POM linter');
  console.log('  fix [target] [--dry-run]                             Auto-fix hard sleeps, unawaited expects & empty catches');
  console.log('  doctor [--json]                                      Environment & runtime diagnostics');
  console.log('  update [--check] [--json]                            Check or upgrade @teevee98/synapse-hub via npm');
  console.log('  version                                              Display hub version & MIT attribution');
  console.log('  help                                                 Show this help summary');
  console.log('');
  console.log('Command namespaces (Python 3.10+):');
  console.log('  hub <cmd>      Hub governance, rules sync & releases');
  console.log('  admin <cmd>    Workspace setup, git hooks, caches & security ops');
  console.log('  eval <cmd>     Benchmarks, FPR, LLM/RAG evaluation & AUT harness');
  console.log('  lab <cmd>      Domain-grouped QA specialist tools');
  console.log('');
  console.log('Discovery:');
  console.log('  synapse-hub help --search <term> | --group <group> | --all | --legacy');
  return 0;
}

function dispatchNative(subcommand, args = [], context = {}) {
  switch (subcommand) {
    case 'lint':
      return runLint(args, false);
    case 'fix':
      return runLint(args, true);
    case 'doctor':
      return getUpdateMod().runDoctor(args, context);
    case 'update':
      return getUpdateMod().runUpdate(args, context);
    case 'version':
    case '-v':
    case '--version':
    case '-V':
      return runVersion();
    case 'help':
    case '-h':
    case '--help':
    case undefined:
    case '':
      return runHelp();
    default:
      return 1;
  }
}

if (require.main === module) {
  const [subcmd, ...rest] = process.argv.slice(2);
  if (subcmd === '--refresh-worker') {
    const ownerIdx = rest.indexOf('--owner');
    const ownerArg = ownerIdx !== -1 && rest[ownerIdx + 1] ? rest[ownerIdx + 1] : REPO_ROOT;
    process.exit(getUpdateMod().runRefreshWorker(ownerArg));
  }
  const code = dispatchNative(subcmd || 'help', rest, { pythonInfo: null });
  process.exit(code);
} else {
  const lazyExports = {
    runLint,
    runVersion,
    runHelp,
    dispatchNative
  };
  const forwardMap = [
    ['stripCommentsAndStrings', getLexerMod],
    ['classifyFileRole', getLexerMod],
    ['buildPomAssertionIndex', getPomMod],
    ['analyzeScript', getScannerMod],
    ['fixCodeContent', getScannerMod],
    ['applyFileFix', getScannerMod],
    ['formatSarif', getUpdateMod],
    ['runDoctor', getUpdateMod],
    ['runUpdate', getUpdateMod],
    ['compareSemver', getUpdateMod],
    ['getUpdateCachePath', getUpdateMod],
    ['detectInstallChannel', getUpdateMod],
    ['readStatus', getUpdateMod],
    ['scheduleRefresh', getUpdateMod],
    ['claimLease', getUpdateMod],
    ['releaseLease', getUpdateMod],
    ['runRefreshWorker', getUpdateMod]
  ];
  for (const [prop, loader] of forwardMap) {
    Object.defineProperty(lazyExports, prop, {
      enumerable: true,
      get: () => loader()[prop]
    });
  }
  module.exports = lazyExports;
}
