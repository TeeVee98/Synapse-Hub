#!/usr/bin/env node
// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

/**
 * Enterprise Synapse-Hub NPM Launcher
 * ====================================
 * Dispatches CLI subcommands to the underlying Python Standard Library engine (tools/core/cli.py).
 * Provides cross-platform zero-install execution via `npx @teevee98/synapse-hub <command>`.
 */

const { spawn, execFileSync } = require('child_process');
const path = require('path');
const fs = require('fs');

const REPO_ROOT = path.resolve(__dirname, '..');
const CLI_PATH = fs.existsSync(path.join(REPO_ROOT, 'tools', 'core', 'cli.py'))
  ? path.join(REPO_ROOT, 'tools', 'core', 'cli.py')
  : path.join(REPO_ROOT, 'tools', 'cli.py');

// ANSI Color Helpers
const hasNoColor = 'NO_COLOR' in process.env;
const isDumbTerm = process.env.TERM === 'dumb';
const forceColor = ['1', 'true', 'TRUE'].includes(process.env.FORCE_COLOR);
const useColor = (Boolean(process.stdout.isTTY) || forceColor) && !hasNoColor && !isDumbTerm;
const RED = useColor ? '\x1b[91m' : '';
const GREEN = useColor ? '\x1b[92m' : '';
const YELLOW = useColor ? '\x1b[93m' : '';
const CYAN = useColor ? '\x1b[96m' : '';
const BOLD = useColor ? '\x1b[1m' : '';
const RESET = useColor ? '\x1b[0m' : '';

/**
 * Resolves the available Python 3 executable across Windows, macOS, and Linux.
 */
function resolvePython() {
  const candidates = process.platform === 'win32'
    ? ['python', 'py', 'python3']
    : ['python3', 'python'];

  for (const cmd of candidates) {
    try {
      const output = execFileSync(cmd, ['--version'], { encoding: 'utf-8', stdio: ['ignore', 'pipe', 'ignore'] }).trim();
      const match = output.match(/Python\s+(\d+)\.(\d+)/i);
      if (match) {
        const major = parseInt(match[1], 10);
        const minor = parseInt(match[2], 10);
        if (major > 3 || (major === 3 && minor >= 10)) {
          return { command: cmd, version: output };
        }
      }
    } catch {
      // Continue checking next candidate in path
      continue;
    }
  }
  return null;
}

const CLI_SPECS_PATH = path.join(REPO_ROOT, 'tools', 'core', 'cli_specs.json');

/**
 * Loads the canonical CLI subcommand allowlist from tools/core/cli_specs.json (fail-closed).
 */
function loadAllowlistSubcommands(specsPath = CLI_SPECS_PATH) {
  let parsed;
  try {
    parsed = JSON.parse(fs.readFileSync(specsPath, 'utf-8'));
  } catch (err) {
    throw new Error(`SYNAPSE_CLI_MANIFEST_ERROR: Failed to read CLI manifest '${specsPath}': ${err.message}`);
  }
  if (!parsed || !Array.isArray(parsed.allowed_subcommands) || parsed.allowed_subcommands.length === 0) {
    throw new Error(`SYNAPSE_CLI_MANIFEST_ERROR: Invalid or missing 'allowed_subcommands' in '${specsPath}'.`);
  }
  return new Set(parsed.allowed_subcommands.filter((cmd) => typeof cmd === 'string' && cmd.length > 0));
}

let _cachedAllowlistSubcommands = null;
function getAllowlistSubcommands() {
  if (!_cachedAllowlistSubcommands) {
    _cachedAllowlistSubcommands = loadAllowlistSubcommands();
  }
  return _cachedAllowlistSubcommands;
}

const FAST_JS_TS_EXTS = new Set(['.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs']);
const ALL_LINT_SUPPORTED_EXTS = new Set([
  '.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs', '.py', '.java', '.cs', '.groovy', '.tc'
]);
const FAST_IGNORED_DIRS = new Set([
  'tools', 'bin', 'node_modules', '.git', '.hg', '.svn', '__pycache__',
  'venv', '.venv', 'env', 'claude-ecosystem-repos', 'dist', 'build',
  '.idea', '.vscode', 'editors', '.mypy_cache', '.pytest_cache', '.ruff_cache',
  '.sandbox_snapshots', 'graphify-out', 'test-results', 'playwright-report',
  'allure-results', 'reports', 'htmlcov'
]);

const NATIVE_LINT_SAFE_FLAGS = new Set([
  '--json', '--sarif', '--format', '--out', '--output',
  '--dir', '--repo', '--fix', '--dry-run', '--strict', '--no-strict', '--lenient'
]);
const NATIVE_LINT_VALUE_FLAGS = new Set(['--format', '--out', '--output', '--dir', '--repo']);

/**
 * Validates that every lint flag is supported identically by bin/native-linter.js
 * and extracts the optional target path.
 */
function parseNativeSafeLintArgs(restArgs) {
  let targetArg = null;
  for (let i = 0; i < restArgs.length; i++) {
    const tok = restArgs[i];
    if (tok.startsWith('-')) {
      if (tok.startsWith('--format=')) {
        const fmt = tok.slice('--format='.length).toLowerCase();
        if (!['text', 'json', 'sarif'].includes(fmt)) return { safe: false, targetArg: null };
        continue;
      }
      if (!NATIVE_LINT_SAFE_FLAGS.has(tok)) {
        return { safe: false, targetArg: null };
      }
      if (NATIVE_LINT_VALUE_FLAGS.has(tok)) {
        if (i + 1 >= restArgs.length) return { safe: false, targetArg: null };
        const val = restArgs[++i];
        if (tok === '--format' && !['text', 'json', 'sarif'].includes(val.toLowerCase())) {
          return { safe: false, targetArg: null };
        }
        if (tok === '--dir' || tok === '--repo') {
          targetArg = val;
        }
      }
    } else if (!targetArg) {
      targetArg = tok;
    } else {
      return { safe: false, targetArg: null };
    }
  }
  return { safe: true, targetArg };
}

/**
 * Returns true iff the resolved lint target contains >= 1 JS/TS files and ZERO non-JS/TS
 * supported test files (.py, .java, .groovy, .tc) within a bounded directory scan.
 */
function isPureJsTsLintTarget(targetArg, cwd = process.cwd()) {
  let resolved;
  if (targetArg) {
    resolved = path.resolve(cwd, targetArg);
    if (!fs.existsSync(resolved)) return false;
  } else {
    const isHub = fs.existsSync(path.join(cwd, 'tools', 'core', 'verify_all.py'));
    const candidates = isHub
      ? ['examples', 'tests', 'test', 'e2e', 'specs', 'cypress']
      : ['Scripts', 'tests', 'test', 'e2e', 'specs', 'cypress'];
    resolved = null;
    for (const cand of candidates) {
      const candPath = path.join(cwd, cand);
      if (fs.existsSync(candPath) && fs.statSync(candPath).isDirectory()) {
        resolved = candPath;
        break;
      }
    }
    if (!resolved) return false;
  }

  let st;
  try {
    st = fs.statSync(resolved);
  } catch {
    return false;
  }
  if (st.isFile()) {
    return FAST_JS_TS_EXTS.has(path.extname(resolved).toLowerCase());
  }
  if (!st.isDirectory()) return false;

  let jsTsCount = 0;
  let visited = 0;
  const maxEntries = 2000;
  const stack = [resolved];
  while (stack.length > 0) {
    const dir = stack.pop();
    let entries;
    try {
      entries = fs.readdirSync(dir, { withFileTypes: true });
    } catch {
      continue;
    }
    for (const entry of entries) {
      visited++;
      if (visited > maxEntries) return false;
      if (entry.isDirectory()) {
        if (!FAST_IGNORED_DIRS.has(entry.name) && !entry.name.startsWith('.')) {
          stack.push(path.join(dir, entry.name));
        }
      } else if (entry.isFile()) {
        const ext = path.extname(entry.name).toLowerCase();
        if (ALL_LINT_SUPPORTED_EXTS.has(ext)) {
          if (!FAST_JS_TS_EXTS.has(ext)) return false;
          jsTsCount++;
        }
      }
    }
  }
  return jsTsCount > 0;
}

function readJsonSafe(filePath) {
  try {
    const parsed = JSON.parse(fs.readFileSync(filePath, 'utf-8'));
    return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {};
  } catch {
    return {};
  }
}

function readHubMetadataFast() {
  const manifest = readJsonSafe(path.join(REPO_ROOT, 'skills_manifest.json'));
  const pkg = readJsonSafe(path.join(REPO_ROOT, 'package.json'));
  const version = manifest.version || pkg.version || '5.5.3';
  let totalSkills = manifest.totalSkills;
  if (Array.isArray(manifest.skills)) {
    totalSkills = manifest.skills.length;
  } else if (totalSkills === undefined) {
    const idx = readJsonSafe(path.join(REPO_ROOT, 'skills_index.json'));
    totalSkills = Array.isArray(idx.skills) ? idx.skills.length : 'unknown';
  }
  const totalProfiles = (manifest.profiles && typeof manifest.profiles === 'object')
    ? Object.keys(manifest.profiles).length
    : 'unknown';
  return { version, totalSkills, totalProfiles };
}

function printFastVersion(shortFlag) {
  const { version, totalSkills, totalProfiles } = readHubMetadataFast();
  if (shortFlag) {
    console.log(`Agent-QA Hub CLI v${version}`);
    return;
  }
  console.log(`Agent-QA Hub CLI v${version}`);
  console.log(`Catalog: ${totalSkills} Standardized Skills | ${totalProfiles} Profiles`);
  console.log('Created by: Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>');
  console.log('License   : MIT (Attribution Required)');
}

function printFastHelp() {
  const { version } = readHubMetadataFast();
  console.log(`Agent-QA / Synapse Hub CLI v${version} (Zero-Python Native Fast-Path)`);
  console.log('');
  console.log('Usage: synapse-hub <command> [options]  |  agent-qa <command> [options] [--engine auto|python|native-js]');
  console.log('Package: @teevee98/synapse-hub (always use scoped @teevee98/synapse-hub; unscoped synapse-hub@3.0.1 is a legacy package)');
  console.log('');
  console.log('Core CLI — Zero-Python Native Fast-Path (<= 100ms, no Python required):');
  console.log('  lint [target] [--json|--sarif] [--fix] [--dry-run]   Static QA defect & Clean POM linter');
  console.log('  fix [target] [--dry-run]                             Auto-fix hard sleeps, unawaited expects & empty catches');
  console.log('  doctor [--json]                                      Environment & runtime diagnostics');
  console.log('  update [--check] [--json]                            Check or upgrade @teevee98/synapse-hub via npm');
  console.log('  version                                              Display hub version & MIT attribution');
  console.log('  help [--search <term>|--group <grp>|--all|--legacy]  Discover commands, search by task, or list legacy aliases');
  console.log('');
  console.log('Core CLI — Daily QA & Executive Workflows (Python 3.10+):');
  console.log('  init [--ci github|gitlab|none] [--non-interactive]   Interactive setup wizard (auto-detects stack + CI workflow)');
  console.log('  roi [repo] [--out ROI.html] [--json]                 100% local Executive ROI Dashboard from git commit history');
  console.log('  verify, mutate, distill, analyze, export-excel, scaffold-tc, mcp-serve, lsp, new');
  console.log('');
  console.log('Namespaces (all legacy top-level aliases remain 100% active):');
  console.log('  hub <cmd>      Hub governance, rules/catalog sync, skill validation & release (`hub --list`)');
  console.log('  admin <cmd>    Workspace setup, git hooks, worktrees, caches & memory ops (`admin --list`)');
  console.log('  eval <cmd>     Empirical benchmarks, FPR, LLM/RAG evaluation & AUT harness (`eval --list`)');
  console.log('  lab <cmd>      Domain-grouped QA specialist tools (`lab --list --group <qa|test|api|perf|security|agent|report|integrations>`)');
}

/**
 * Spawns a child process inheriting standard IO with signal forwarding.
 */
function runChildProcess(command, args, envExtra = {}) {
  const child = spawn(command, args, {
    stdio: 'inherit',
    env: { ...process.env, ...envExtra }
  });

  child.on('error', (err) => {
    console.error(`\n${BOLD}${RED}[ERROR] Failed to execute ${command}:${RESET}`, err.message);
    process.exit(1);
  });

  child.on('exit', (code, signal) => {
    if (signal) {
      process.kill(process.pid, signal);
    } else {
      process.exit(code ?? 0);
    }
  });

  process.on('SIGINT', () => child.kill('SIGINT'));
  process.on('SIGTERM', () => child.kill('SIGTERM'));
  return child;
}

const ALLOWED_TOP_LEVEL_FLAGS = new Set(['-h', '--help', '-v', '--version', '-V']);
const VALID_ENGINES = new Set(['auto', 'python', 'native-js']);
const NATIVE_JS_SUBCOMMANDS = new Set(['lint', 'fix', 'doctor', 'update', 'version', 'help']);

/**
 * Extracts `--engine {auto,python,native-js}` from argv while preserving all other arguments.
 */
function parseEngineArg(rawArgs) {
  let engine = 'auto';
  const cleaned = [];
  for (let i = 0; i < rawArgs.length; i++) {
    const tok = rawArgs[i];
    if (tok === '--engine') {
      if (i + 1 >= rawArgs.length) {
        return { engine: null, error: 'Missing value for --engine (expected: auto, python, native-js)', cleaned };
      }
      engine = rawArgs[++i];
    } else if (tok.startsWith('--engine=')) {
      engine = tok.slice('--engine='.length);
    } else {
      cleaned.push(tok);
    }
  }
  if (!VALID_ENGINES.has(engine)) {
    return { engine: null, error: `Invalid --engine value: '${engine}' (expected: auto, python, native-js)`, cleaned };
  }
  return { engine, error: null, cleaned };
}

function normalizeNativeSubcommand(firstArg) {
  if (!firstArg || firstArg === '-h' || firstArg === '--help') return 'help';
  if (firstArg === '-v' || firstArg === '--version' || firstArg === '-V') return 'version';
  return firstArg;
}

function printPythonInstallGuidance(subcmd) {
  console.error(`\n${BOLD}${RED}[ERROR] Python 3.10+ is required to execute synapse-hub '${subcmd || 'cli'}' tools.${RESET}`);
  console.error(`[LỖI] Cần cài đặt Python 3.10+ để thực thi công cụ '${subcmd || 'cli'}' của Synapse Hub.`);
  console.error(`Neither ${CYAN}python3${RESET} nor ${CYAN}python${RESET} (>= 3.10) was found on your PATH.`);
  console.error(`Note: ${CYAN}lint${RESET}, ${CYAN}fix${RESET}, ${CYAN}doctor${RESET}, ${CYAN}update${RESET}, ${CYAN}version${RESET}, and ${CYAN}help${RESET} run natively on Node.js without Python.\n`);
  console.error(`${BOLD}${CYAN}👉 Quick 1-Command Installation for your OS:${RESET}`);
  if (process.platform === 'darwin') {
    console.error(`   macOS:   ${BOLD}brew install python@3.11${RESET}`);
  } else if (process.platform === 'win32') {
    console.error(`   Windows: ${BOLD}winget install Python.Python.3.11${RESET}`);
  } else {
    console.error(`   Linux:   ${BOLD}sudo apt update && sudo apt install -y python3${RESET}`);
  }
  console.error(`   Or download installer directly: ${BOLD}https://www.python.org/downloads/${RESET}\n`);
}

/**
 * Classifies CLI argv into zero-Python fast-path vs Python dispatch without touching
 * cli_specs.json or spawning python3 on native-safe hot paths.
 */
function classifyNativeFastPath(rawArgs, cwd = process.cwd(), env = process.env) {
  const { engine, error: engineError, cleaned } = parseEngineArg(rawArgs);
  if (engineError) {
    return {
      route: 'error',
      subcommand: '',
      skip_python_probe: true,
      skip_manifest_load: true,
      reason: 'invalid_engine',
      error: engineError
    };
  }

  const firstArg = cleaned[0];
  const restArgs = cleaned.slice(1);
  const nativeSubcmd = normalizeNativeSubcommand(firstArg);

  if (firstArg && path.isAbsolute(firstArg)) {
    return {
      route: 'error',
      subcommand: firstArg,
      skip_python_probe: true,
      skip_manifest_load: true,
      reason: 'absolute_path_blocked'
    };
  }
  if (firstArg && firstArg.startsWith('-') && !ALLOWED_TOP_LEVEL_FLAGS.has(firstArg)) {
    return {
      route: 'error',
      subcommand: firstArg,
      skip_python_probe: true,
      skip_manifest_load: true,
      reason: 'unauthorized_top_level_flag'
    };
  }

  if (engine === 'python') {
    return {
      route: 'python_cli',
      subcommand: nativeSubcmd,
      skip_python_probe: false,
      skip_manifest_load: false,
      reason: 'explicit_python_engine'
    };
  }

  if (engine === 'native-js') {
    return {
      route: 'native_explicit',
      subcommand: nativeSubcmd,
      skip_python_probe: true,
      skip_manifest_load: true,
      reason: 'explicit_native_engine'
    };
  }

  // Default engine === 'auto': zero-Python fast-paths for verified native-safe commands
  const isVersionFlag = firstArg === '--version' || firstArg === '-v' || firstArg === '-V';
  if (isVersionFlag || (firstArg === 'version' && restArgs.length === 0)) {
    return {
      route: 'native_fast_version',
      subcommand: isVersionFlag ? '--version' : 'version',
      skip_python_probe: true,
      skip_manifest_load: true,
      reason: 'zero_python_version_fast_path'
    };
  }

  const isBareHelp = (firstArg === '--help' || firstArg === '-h' || firstArg === 'help') && restArgs.length === 0;
  const activeLang = String((env && env.SYNAPSE_LANG) || 'en').trim().toLowerCase();
  if (isBareHelp && activeLang !== 'vi') {
    return {
      route: 'native_fast_help',
      subcommand: 'help',
      skip_python_probe: true,
      skip_manifest_load: true,
      reason: 'zero_python_help_fast_path'
    };
  }

  if (firstArg === 'lint') {
    const lintCheck = parseNativeSafeLintArgs(restArgs);
    if (lintCheck.safe && isPureJsTsLintTarget(lintCheck.targetArg, cwd)) {
      return {
        route: 'native_js_lint',
        subcommand: 'lint',
        skip_python_probe: true,
        skip_manifest_load: true,
        reason: 'pure_js_ts_lint_fast_path'
      };
    }
  }

  return {
    route: 'python_cli',
    subcommand: nativeSubcmd,
    skip_python_probe: false,
    skip_manifest_load: false,
    reason: 'default_python_dispatch'
  };
}

function main() {
  const rawArgs = process.argv.slice(2);
  const { engine, error: engineError, cleaned } = parseEngineArg(rawArgs);
  if (engineError) {
    console.error(`\n${BOLD}${RED}[ERROR] ${engineError}${RESET}\n`);
    process.exit(1);
  }

  const firstArg = cleaned[0];

  // Block arbitrary absolute path execution and dangerous shell bypasses
  if (firstArg && path.isAbsolute(firstArg)) {
    console.error(`\n${BOLD}${RED}[SECURITY ERROR] Direct absolute binary execution is prohibited: ${firstArg}${RESET}\n`);
    process.exit(1);
  }

  // Enforce strict flag allowlist (blocks --py and arbitrary interpreter flag pass-through)
  if (firstArg && firstArg.startsWith('-') && !ALLOWED_TOP_LEVEL_FLAGS.has(firstArg)) {
    console.error(`\n${BOLD}${RED}[SECURITY ERROR] Unauthorized top-level flag: '${firstArg}'${RESET}`);
    console.error(`Direct Python interpreter pass-through and arbitrary flags are prohibited.`);
    console.error(`Run ${CYAN}synapse --help${RESET} to view all authorized subcommands.\n`);
    process.exit(1);
  }

  const nativeSubcmd = normalizeNativeSubcommand(firstArg);
  const restArgs = cleaned.slice(1);
  const fastDecision = classifyNativeFastPath(rawArgs, process.cwd(), process.env);

  // Zero-Python fast-path execution BEFORE reading cli_specs.json or probing Python
  if (fastDecision.route === 'native_fast_version') {
    printFastVersion(firstArg !== 'version');
    process.exit(0);
  }
  if (fastDecision.route === 'native_fast_help') {
    printFastHelp();
    process.exit(0);
  }
  if (fastDecision.route === 'native_js_lint') {
    const { dispatchNative } = require('./native-linter');
    const code = dispatchNative('lint', restArgs, { pythonInfo: null });
    process.exit(code);
  }

  // Enforce subcommand allowlist (lazily loaded from cli_specs.json) for all remaining paths
  if (firstArg && !firstArg.startsWith('-') && !getAllowlistSubcommands().has(firstArg)) {
    console.error(`\n${BOLD}${RED}[ERROR] Unknown or unauthorized subcommand: '${firstArg}'${RESET}`);
    console.error(`Direct execution of arbitrary commands is prohibited for security.`);
    console.error(`Run ${CYAN}synapse --help${RESET} to view all authorized subcommands.\n`);
    process.exit(1);
  }

  const comparesBase = nativeSubcmd === 'lint' && restArgs.some(
    arg => arg === '--base-dir' || arg.startsWith('--base-dir=')
  );
  if (comparesBase && engine === 'native-js') {
    console.error('Baseline comparison requires the Python engine.');
    process.exit(2);
  }

  if (engine === 'native-js') {
    if (!NATIVE_JS_SUBCOMMANDS.has(nativeSubcmd)) {
      console.error(`\n${BOLD}${RED}[ERROR] Subcommand '${nativeSubcmd}' is not supported by --engine native-js.${RESET}`);
      console.error(`Native Node.js engine supports: lint, fix, doctor, update, version, help. Use Python 3.10+ for '${nativeSubcmd}'.\n`);
      process.exit(1);
    }
    const { dispatchNative } = require('./native-linter');
    const code = dispatchNative(nativeSubcmd, restArgs, { pythonInfo: null });
    process.exit(code);
  }

  const python = resolvePython();

  if (!python && comparesBase) {
    console.error('Baseline comparison unavailable: Python 3.10+ is required.');
    process.exit(2);
  }
  if (!python) {
    if (engine === 'auto' && NATIVE_JS_SUBCOMMANDS.has(nativeSubcmd)) {
      const { dispatchNative } = require('./native-linter');
      const code = dispatchNative(nativeSubcmd, restArgs, { pythonInfo: null });
      process.exit(code);
    }
    printPythonInstallGuidance(nativeSubcmd);
    process.exit(1);
  }

  if (!fs.existsSync(CLI_PATH)) {
    console.error(`\n${BOLD}${RED}[ERROR] Core CLI engine not found at: ${CLI_PATH}${RESET}\n`);
    process.exit(1);
  }

  const args = [CLI_PATH, ...cleaned];

  runChildProcess(python.command, args, { AGENT_QA_INVOKER: 'npm' });
}

if (require.main === module) {
  main();
} else {
  const exported = {
    resolvePython,
    parseEngineArg,
    loadAllowlistSubcommands,
    getAllowlistSubcommands,
    classifyNativeFastPath,
    parseNativeSafeLintArgs,
    isPureJsTsLintTarget,
    readHubMetadataFast,
    ALLOWED_TOP_LEVEL_FLAGS,
    NATIVE_JS_SUBCOMMANDS,
    NATIVE_LINT_SAFE_FLAGS,
    VALID_ENGINES,
    runChildProcess
  };
  Object.defineProperty(exported, 'ALLOWLIST_SUBCOMMANDS', {
    enumerable: true,
    get: getAllowlistSubcommands
  });
  module.exports = exported;
}
