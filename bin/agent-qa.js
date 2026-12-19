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
  '--dir', '--repo', '--fix', '--dry-run', '--strict', '--no-strict', '--lenient', '--no-cache'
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
  const version = manifest.version || pkg.version || '0.0.0';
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
    console.log(`Synapse Hub CLI v${version}`);
    return;
  }
  console.log(`Synapse Hub CLI v${version}`);
  console.log(`Catalog: ${totalSkills} Standardized Skills | ${totalProfiles} Profiles`);
  console.log('Created by: Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>');
  console.log('License   : MIT (Attribution Required)');
}

function printFastHelp() {
  const { version } = readHubMetadataFast();
  const { categories } = readJsonSafe(path.join(REPO_ROOT, 'tools', 'TOOL_CORE_PROFILE.json'));
  console.log(`Synapse Hub CLI v${version} (Fast-Path) — Enterprise AI Quality Engineering Hub`);
  console.log('');
  console.log('Usage:');
  console.log('  synapse-hub <command> [options] [--engine auto|python|native-js]');
  console.log('  Package: @teevee98/synapse-hub (aliases: synapse, agent-qa)');
  console.log('');
  console.log('Core workflows (Python 3.10+ except native JS/TS lint):');
  for (const example of Object.values(categories?.cli ?? {})) console.log(`  ${example}`);
  console.log('');
  console.log('Command namespaces:');
  console.log('  hub <cmd>      Hub governance, rules sync & releases');
  console.log('  admin <cmd>    Workspace setup, git hooks, caches & security ops');
  console.log('  eval <cmd>     Benchmarks, FPR, LLM/RAG evaluation & AUT harness');
  console.log('  lab <cmd>      Domain-grouped QA specialist tools');
  console.log('');
  console.log('Zero-Python Native JS/TS:');
  console.log('  lint [target] [--json|--sarif] [--fix], fix, doctor, update, version, help');
  console.log('  Other core commands: mutate, analyze, init, roi, scaffold-tc, mcp-serve, lsp, new');
  console.log('');
  console.log('Integrations:');
  for (const [name, summary] of Object.entries(categories?.integrations ?? {})) {
    console.log(`  ${name} — ${summary}`);
  }
  console.log('');
  console.log('Discovery:');
  console.log('  synapse-hub help --search <term> | --group <group> | --all | --legacy');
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
const DAEMON_ELIGIBLE_COMMANDS = new Set([
  'lint', 'verify', 'analyze', 'distill', 'tokens', 'completion',
  'check-env', 'doctor', 'audit-invariants'
]);
const DAEMON_FORWARD_ENV_KEYS = [
  'NO_COLOR', 'FORCE_COLOR', 'SYNAPSE_LANG', 'SYNAPSE_OFFLINE', 'SYNAPSE_NO_CACHE', 'TERM'
];
const DAEMON_SCRIPT_PATH = path.join(REPO_ROOT, 'tools', 'core', 'cli_daemon.py');
const CI_ENV_MARKERS = [
  'CI', 'GITHUB_ACTIONS', 'GITLAB_CI', 'JENKINS_URL', 'BUILDKITE', 'CIRCLECI', 'TF_BUILD', 'PYTEST_CURRENT_TEST'
];

function isCiEnvironment(env = process.env) {
  for (const key of CI_ENV_MARKERS) {
    const val = String(env[key] || '').trim().toLowerCase();
    if (val && val !== '0' && val !== 'false' && val !== 'no') return true;
  }
  return String(env.NODE_ENV || '').trim().toLowerCase() === 'test';
}

function resolveUserRuntimeDir(platform = process.platform, env = process.env, homeDir = null) {
  const os = require('os');
  const home = homeDir || os.homedir();
  const plat = String(platform || '').toLowerCase();
  if (plat === 'win32') {
    const localAppData = String(env.LOCALAPPDATA || '').trim();
    if (localAppData) return path.join(localAppData, 'synapse-hub', 'runtime');
    return path.join(home, '.synapse-hub', 'runtime');
  }
  if (plat === 'darwin') {
    return path.join(home, 'Library', 'Application Support', 'synapse-hub', 'runtime');
  }
  const xdgRuntime = String(env.XDG_RUNTIME_DIR || '').trim();
  if (xdgRuntime) return path.join(xdgRuntime, 'synapse-hub');
  const xdgCache = String(env.XDG_CACHE_HOME || '').trim();
  if (xdgCache) return path.join(xdgCache, 'synapse-hub', 'runtime');
  return path.join(home, '.cache', 'synapse-hub', 'runtime');
}

function workspaceStateHash(repoRoot = REPO_ROOT, platform = process.platform) {
  const crypto = require('crypto');
  let norm = path.resolve(repoRoot).replace(/\\/g, '/');
  if (String(platform || '').toLowerCase() === 'win32') {
    norm = norm.toLowerCase();
  }
  return crypto.createHash('sha256').update(norm, 'utf-8').digest('hex').slice(0, 12);
}

function loadDaemonPolicy(cwd = process.cwd(), repoRoot = REPO_ROOT) {
  const policy = { enabled: true, auto_start: true, idle_timeout_sec: 1800 };
  const candidates = [path.join(path.resolve(repoRoot), 'synapse.config.json')];
  const cwdCfg = path.join(path.resolve(cwd), 'synapse.config.json');
  if (!candidates.includes(cwdCfg)) candidates.push(cwdCfg);
  for (const cfgPath of candidates) {
    if (!fs.existsSync(cfgPath)) continue;
    try {
      const parsed = JSON.parse(fs.readFileSync(cfgPath, 'utf-8'));
      const sec = parsed && typeof parsed === 'object' ? parsed.daemon : null;
      if (!sec || typeof sec !== 'object') continue;
      if (typeof sec.enabled === 'boolean') policy.enabled = sec.enabled;
      if (typeof sec.auto_start === 'boolean') policy.auto_start = sec.auto_start;
      if (typeof sec.idle_timeout_sec === 'number' && sec.idle_timeout_sec > 0) {
        policy.idle_timeout_sec = sec.idle_timeout_sec;
      }
    } catch {
      continue;
    }
  }
  return policy;
}

function shouldAutoStartDaemon(env = process.env, noDaemon = false, cwd = process.cwd()) {
  if (noDaemon || String(env.SYNAPSE_NO_DAEMON || '').trim() === '1') return false;
  const policy = loadDaemonPolicy(cwd, REPO_ROOT);
  if (!policy.enabled || !policy.auto_start) return false;
  const flag = String(env.SYNAPSE_DAEMON_AUTO_START || '').trim();
  if (flag === '0') return false;
  if (flag === '1') return true;
  return !isCiEnvironment(env);
}

function resolveDefaultDaemonStateTarget(env = process.env, repoRoot = REPO_ROOT) {
  const override = String(env.SYNAPSE_DAEMON_STATE || '').trim();
  if (override) return path.resolve(override);
  return path.join(resolveUserRuntimeDir(process.platform, env), `daemon-${workspaceStateHash(repoRoot)}.json`);
}

function isSecureDaemonStateFile(statePath) {
  try {
    const st = fs.lstatSync(statePath);
    if (st.isSymbolicLink() || !st.isFile()) return false;
    if (process.platform !== 'win32') {
      if (typeof process.getuid === 'function' && st.uid !== process.getuid()) return false;
      if ((st.mode & 0o077) !== 0) return false;
    }
    return true;
  } catch {
    return false;
  }
}

function spawnDaemonBackground(pythonCmd, env = process.env, cwd = process.cwd()) {
  if (!pythonCmd || !fs.existsSync(DAEMON_SCRIPT_PATH)) return false;
  const policy = loadDaemonPolicy(cwd, REPO_ROOT);
  if (!policy.enabled || !policy.auto_start) return false;
  const targetState = resolveDefaultDaemonStateTarget(env);
  const stampPath = `${targetState}.starting`;
  try {
    const parentDir = path.dirname(targetState);
    if (fs.existsSync(parentDir) && fs.lstatSync(parentDir).isSymbolicLink()) return false;
    if (fs.existsSync(stampPath)) {
      const st = fs.lstatSync(stampPath);
      if (st.isSymbolicLink()) return false;
      const ageMs = Date.now() - st.mtimeMs;
      if (ageMs >= 0 && ageMs < 10000) return false;
    }
    fs.mkdirSync(parentDir, { recursive: true, mode: 0o700 });
    fs.writeFileSync(stampPath, String(process.pid), { encoding: 'utf-8', mode: 0o600 });
  } catch {
    return false;
  }
  try {
    // On Windows, delegate background spawning through Python's CREATE_NO_WINDOW flag
    // (avoiding libuv's DETACHED_PROCESS console window flashes when launching background daemons).
    const spawnArgs = process.platform === 'win32'
      ? [DAEMON_SCRIPT_PATH, 'start', '--no-wait', '--idle-timeout', String(policy.idle_timeout_sec), '--state-file', targetState]
      : [DAEMON_SCRIPT_PATH, 'start', '--foreground', '--idle-timeout', String(policy.idle_timeout_sec), '--state-file', targetState];
    const child = spawn(
      pythonCmd,
      spawnArgs,
      {
        cwd: REPO_ROOT,
        detached: process.platform !== 'win32',
        stdio: 'ignore',
        windowsHide: true,
        env: { ...env }
      }
    );
    child.unref();
    return true;
  } catch {
    return false;
  }
}

function sendFireAndForgetDaemonStop(state) {
  try {
    const net = require('net');
    const sock = net.createConnection({ host: state.host, port: state.port });
    sock.setTimeout(250);
    sock.on('connect', () => {
      sock.end(JSON.stringify({ token: state.token, action: 'stop' }) + '\n');
    });
    sock.on('error', () => { sock.destroy(); });
    sock.on('timeout', () => { sock.destroy(); });
    sock.unref();
  } catch {
    return;
  }
}

function stripNoDaemonFlag(args) {
  let noDaemon = process.env.SYNAPSE_NO_DAEMON === '1';
  const filtered = [];
  for (const tok of args) {
    if (tok === '--no-daemon') {
      noDaemon = true;
    } else {
      filtered.push(tok);
    }
  }
  return { noDaemon, args: filtered };
}

function resolveDaemonStatePath(cwd, env = process.env) {
  const target = resolveDefaultDaemonStateTarget(env, REPO_ROOT);
  if (fs.existsSync(target)) return target;
  return null;
}

function tryDaemonExec(subcommand, restArgs, cwd, env, onFallback) {
  const policy = loadDaemonPolicy(cwd, REPO_ROOT);
  if (!policy.enabled) {
    onFallback({ shouldAutoStart: false });
    return;
  }
  const statePath = resolveDaemonStatePath(cwd, env);
  if (!statePath || !isSecureDaemonStateFile(statePath)) {
    onFallback({ shouldAutoStart: true });
    return;
  }
  let state;
  try {
    state = JSON.parse(fs.readFileSync(statePath, 'utf-8'));
  } catch {
    onFallback({ shouldAutoStart: true });
    return;
  }
  if (!state || state.host !== '127.0.0.1' || !Number.isInteger(state.port) || state.port <= 0 || !state.token) {
    onFallback({ shouldAutoStart: true });
    return;
  }
  // Auto-recycle stale daemon if Hub version changed (e.g., after update)
  const currentVersion = readHubMetadataFast().version;
  if (state.version && currentVersion && state.version !== currentVersion) {
    sendFireAndForgetDaemonStop(state);
    onFallback({ shouldAutoStart: true });
    return;
  }

  const net = require('net');
  const forwardEnv = {};
  for (const k of DAEMON_FORWARD_ENV_KEYS) {
    if (env[k] !== undefined) forwardEnv[k] = String(env[k]);
  }
  const wire = JSON.stringify({
    token: state.token,
    action: 'exec',
    subcommand,
    args: restArgs,
    cwd,
    env: forwardEnv
  }) + '\n';

  let settled = false;
  const fallbackOnce = (hint) => {
    if (settled) return;
    settled = true;
    onFallback(hint);
  };

  const sock = net.createConnection({ host: state.host, port: state.port });
  let connected = false;
  const connectTimer = setTimeout(() => {
    if (!connected) {
      sock.destroy();
      fallbackOnce();
    }
  }, 300);

  const chunks = [];
  sock.on('connect', () => {
    connected = true;
    clearTimeout(connectTimer);
    sock.write(wire);
  });
  sock.on('data', (chunk) => {
    chunks.push(chunk);
    if (chunk.includes(10)) {
      sock.end();
    }
  });
  sock.on('error', () => {
    clearTimeout(connectTimer);
    fallbackOnce();
  });
  sock.on('end', () => {
    clearTimeout(connectTimer);
    if (settled) return;
    const raw = Buffer.concat(chunks).toString('utf-8').split('\n', 1)[0].trim();
    if (!raw) {
      fallbackOnce();
      return;
    }
    try {
      const resp = JSON.parse(raw);
      if (!resp || resp.ok !== true) {
        fallbackOnce(resp && resp.error === 'stale_modules' ? { shouldAutoStart: true } : undefined);
        return;
      }
      settled = true;
      if (resp.stdout) process.stdout.write(resp.stdout);
      if (resp.stderr) process.stderr.write(resp.stderr);
      process.exit(typeof resp.exit_code === 'number' ? resp.exit_code : 0);
    } catch {
      fallbackOnce();
    }
  });
}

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

function editDistance(a, b) {
  const m = a.length;
  const n = b.length;
  const dp = Array.from({ length: m + 1 }, () => new Array(n + 1).fill(0));
  for (let i = 0; i <= m; i++) dp[i][0] = i;
  for (let j = 0; j <= n; j++) dp[0][j] = j;
  for (let i = 1; i <= m; i++) {
    for (let j = 1; j <= n; j++) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      dp[i][j] = Math.min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost);
      // Optimal String Alignment (Damerau-Levenshtein transposition cost = 1)
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) {
        dp[i][j] = Math.min(dp[i][j], dp[i - 2][j - 2] + 1);
      }
    }
  }
  return dp[m][n];
}

function suggestSubcommands(input, allowlist, limit = 3) {
  const query = String(input || '').toLowerCase();
  if (!query) return [];
  const maxDist = Math.min(2, Math.max(1, Math.floor(query.length / 2)));
  const scored = [];
  for (const candidate of allowlist) {
    const cand = candidate.toLowerCase();
    const dist = editDistance(query, cand);
    const sameFirst = cand[0] === query[0] ? -0.35 : 0;
    const prefixBonus = query.length >= 2 && cand.startsWith(query.slice(0, 2)) ? -0.25 : 0;
    const subBonus = query.length >= 3 && (cand.includes(query) || query.includes(cand)) ? -0.25 : 0;
    if (dist <= maxDist || (query.length >= 3 && cand.includes(query))) {
      scored.push({ name: candidate, score: dist + sameFirst + prefixBonus + subBonus });
    }
  }
  scored.sort((x, y) => x.score - y.score || x.name.localeCompare(y.name));
  return scored.slice(0, limit).map((item) => item.name);
}

function printPythonInstallGuidance(subcmd) {
  const lang = String(process.env.SYNAPSE_LANG || 'en').trim().toLowerCase();
  const cmdLabel = subcmd || 'cli';
  if (lang === 'vi') {
    console.error(`\n${BOLD}${RED}Lỗi: Cần Python 3.10+ để chạy lệnh '${cmdLabel}'.${RESET}`);
    console.error(`Không tìm thấy ${CYAN}python3${RESET} hoặc ${CYAN}python${RESET} (>= 3.10) trong PATH.`);
    console.error(`Lưu ý: ${CYAN}lint${RESET}, ${CYAN}fix${RESET}, ${CYAN}doctor${RESET}, ${CYAN}update${RESET}, ${CYAN}version${RESET} và ${CYAN}help${RESET} chạy trực tiếp trên Node.js không cần Python.\n`);
    console.error(`${BOLD}${CYAN}Cài đặt nhanh Python:${RESET}`);
  } else {
    console.error(`\n${BOLD}${RED}Error: Python 3.10+ is required for '${cmdLabel}'.${RESET}`);
    console.error(`Neither ${CYAN}python3${RESET} nor ${CYAN}python${RESET} (>= 3.10) was found on PATH.`);
    console.error(`Note: ${CYAN}lint${RESET}, ${CYAN}fix${RESET}, ${CYAN}doctor${RESET}, ${CYAN}update${RESET}, ${CYAN}version${RESET}, and ${CYAN}help${RESET} run natively on Node.js without Python.\n`);
    console.error(`${BOLD}${CYAN}Quick Python installation:${RESET}`);
  }
  if (process.platform === 'darwin') {
    console.error(`  macOS  : ${BOLD}brew install python@3.11${RESET}`);
  } else if (process.platform === 'win32') {
    console.error(`  Windows: ${BOLD}winget install Python.Python.3.11${RESET}`);
  } else {
    console.error(`  Linux  : ${BOLD}sudo apt update && sudo apt install -y python3${RESET}`);
  }
  console.error(`  URL    : ${BOLD}https://www.python.org/downloads/${RESET}\n`);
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
  const { noDaemon, args: daemonStrippedArgs } = stripNoDaemonFlag(rawArgs);
  const { engine, error: engineError, cleaned } = parseEngineArg(daemonStrippedArgs);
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
    console.error(`Run ${CYAN}synapse-hub --help${RESET} to view all authorized subcommands.\n`);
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
    const lang = String(process.env.SYNAPSE_LANG || 'en').trim().toLowerCase();
    const suggestions = suggestSubcommands(firstArg, getAllowlistSubcommands(), 3);
    if (lang === 'vi') {
      console.error(`\n${BOLD}${RED}Lỗi: Lệnh '${firstArg}' không tồn tại trong Synapse Hub.${RESET}`);
      if (suggestions.length > 0) {
        console.error(`Có phải ý bạn là: ${BOLD}${GREEN}${suggestions.join(', ')}${RESET} ?`);
        console.error(`Thử chạy: ${CYAN}synapse-hub ${suggestions[0]} --help${RESET}`);
      } else {
        console.error(`Chạy ${CYAN}synapse-hub --help${RESET} để xem danh sách lệnh hợp lệ.`);
      }
    } else {
      console.error(`\n${BOLD}${RED}Error: Unknown command '${firstArg}'.${RESET}`);
      if (suggestions.length > 0) {
        console.error(`Did you mean: ${BOLD}${GREEN}${suggestions.join(', ')}${RESET}?`);
        console.error(`Try running: ${CYAN}synapse-hub ${suggestions[0]} --help${RESET}`);
      } else {
        console.error(`Run ${CYAN}synapse-hub --help${RESET} to list available commands.`);
      }
    }
    console.error('');
    process.exit(2);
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

  const launchDirectPython = (daemonHint = {}) => {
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

    if (daemonHint && daemonHint.shouldAutoStart && shouldAutoStartDaemon(process.env, noDaemon, process.cwd())) {
      spawnDaemonBackground(python.command, process.env, process.cwd());
    }

    if (!fs.existsSync(CLI_PATH)) {
      console.error(`\n${BOLD}${RED}[ERROR] Core CLI engine not found at: ${CLI_PATH}${RESET}\n`);
      process.exit(1);
    }

    const args = [CLI_PATH, ...cleaned];
    runChildProcess(python.command, args, { AGENT_QA_INVOKER: 'npm' });
  };

  if (!noDaemon && firstArg && DAEMON_ELIGIBLE_COMMANDS.has(firstArg)) {
    tryDaemonExec(firstArg, restArgs, process.cwd(), process.env, launchDirectPython);
    return;
  }

  launchDirectPython();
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
    isCiEnvironment,
    shouldAutoStartDaemon,
    resolveUserRuntimeDir,
    loadDaemonPolicy,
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
