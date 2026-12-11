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

const ALLOWLIST_SUBCOMMANDS = loadAllowlistSubcommands();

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

function main() {
  const { engine, error: engineError, cleaned } = parseEngineArg(process.argv.slice(2));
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

  // Enforce subcommand allowlist if argument is not an allowed flag
  if (firstArg && !firstArg.startsWith('-') && !ALLOWLIST_SUBCOMMANDS.has(firstArg)) {
    console.error(`\n${BOLD}${RED}[ERROR] Unknown or unauthorized subcommand: '${firstArg}'${RESET}`);
    console.error(`Direct execution of arbitrary commands is prohibited for security.`);
    console.error(`Run ${CYAN}synapse --help${RESET} to view all authorized subcommands.\n`);
    process.exit(1);
  }

  const nativeSubcmd = normalizeNativeSubcommand(firstArg);
  const restArgs = cleaned.slice(1);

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
  module.exports = {
    resolvePython,
    parseEngineArg,
    loadAllowlistSubcommands,
    ALLOWLIST_SUBCOMMANDS,
    ALLOWED_TOP_LEVEL_FLAGS,
    NATIVE_JS_SUBCOMMANDS,
    VALID_ENGINES,
    runChildProcess
  };
}
