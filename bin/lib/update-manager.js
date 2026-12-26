// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

/**
 * bin/lib/update-manager.js
 * SARIF 2.1.0 formatter, lease-guarded release cache, doctor, and self-update engine.
 */

'use strict';

const crypto = require('crypto');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFileSync, spawn } = require('child_process');
const {
  REPO_ROOT,
  CHECK_INTERVAL_SECONDS,
  RETRY_INTERVAL_SECONDS,
  LEASE_REFRESH_TTL_SECONDS,
  LEASE_APPLY_TTL_SECONDS
} = require('./lexer-and-roles');

const NATIVE_LINTER_ENTRY = path.resolve(REPO_ROOT, 'bin', 'native-linter.js');

// 6. Output Formatters (JSON & SARIF 2.1.0)
// ---------------------------------------------------------------------------

function formatSarif(reportData) {
  const rulesDict = {};
  const results = [];
  for (const d of reportData.all_defects || []) {
    const ruleId = d.type || 'STATIC_DEFECT';
    const level = d.severity === 'CRITICAL' ? 'error' : 'warning';
    if (!rulesDict[ruleId]) {
      rulesDict[ruleId] = {
        id: ruleId,
        shortDescription: { text: d.message || ruleId },
        defaultConfiguration: { level }
      };
    }
    results.push({
      ruleId,
      level,
      message: { text: d.message || '' },
      locations: [{
        physicalLocation: {
          artifactLocation: { uri: d.file || '' },
          region: { startLine: Math.max(1, d.line || 1) }
        }
      }]
    });
  }
  return JSON.stringify({
    $schema: 'https://json.schemastore.org/sarif-2.1.0.json',
    version: '2.1.0',
    runs: [{
      tool: {
        driver: {
          name: 'synapse-native-js-linter',
          version: getHubVersion().version,
          rules: Object.values(rulesDict)
        }
      },
      results
    }]
  }, null, 2);
}


function getHubVersion() {
  const pkg = readJsonObject(path.join(REPO_ROOT, 'package.json'));
  const manifest = readJsonObject(path.join(REPO_ROOT, 'skills_manifest.json'));
  const version = (manifest && manifest.version) || (pkg && pkg.version) || '4.9.0';
  const totalSkills = (manifest && manifest.totalSkills) ? manifest.totalSkills : 57;
  return { version, totalSkills };
}

function getHomeDir() {
  return process.env.HOME || process.env.USERPROFILE || os.homedir();
}

function normalizeOwnerPath(rootDir = REPO_ROOT) {
  const target = rootDir || REPO_ROOT;
  let real = path.resolve(target);
  try {
    real = fs.realpathSync(target);
  } catch {
    real = path.resolve(target);
  }
  return process.platform === 'win32' ? path.normalize(real).toLowerCase() : real;
}

function getUpdateCachePath(rootDir = REPO_ROOT) {
  const owner = normalizeOwnerPath(rootDir);
  const digest = crypto.createHash('sha256').update(owner, 'utf8').digest('hex').slice(0, 24);
  return path.join(getHomeDir(), '.agent_memory', `update_cache.${digest}.json`);
}

function isValidSemver(verStr) {
  return Boolean(
    typeof verStr === 'string' &&
    /^\s*v?\d+\.\d+\.\d+(?:[-+][A-Za-z0-9._-]+)?\s*$/.test(verStr)
  );
}

function readJsonObject(filePath) {
  try {
    const raw = fs.readFileSync(filePath, 'utf-8');
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {};
  } catch {
    return {};
  }
}

function readUpdateCache(cachePath) {
  if (fs.existsSync(cachePath)) {
    return readJsonObject(cachePath);
  }
  const legacyPath = path.join(path.dirname(cachePath), 'update_cache.json');
  const legacy = readJsonObject(legacyPath);
  if (isValidSemver(legacy.latest_remote_version)) {
    return {
      latest_remote_version: String(legacy.latest_remote_version).trim(),
      last_check_timestamp: 0,
      source: 'legacy'
    };
  }
  return {};
}

function safeRemovePath(targetPath) {
  if (!targetPath) return;
  try {
    fs.rmSync(targetPath, { recursive: true, force: true });
  } catch (err) {
    if (err && err.code !== 'ENOENT') {
      process.stderr.write(`[update_sentinel] Cleanup skipped for ${targetPath}: ${err.message}\n`);
    }
  }
}

function writeUpdateCache(cachePath, data) {
  const dir = path.dirname(cachePath);
  let scratch = null;
  try {
    fs.mkdirSync(dir, { recursive: true });
    const suffix = crypto.randomBytes(8).toString('hex');
    scratch = path.join(dir, `.synapse-update-${suffix}.tmp`);
    fs.writeFileSync(scratch, JSON.stringify(data), 'utf-8');
    fs.renameSync(scratch, cachePath);
    scratch = null;
  } catch (err) {
    process.stderr.write(`[update_sentinel] Could not save status: ${err && err.message ? err.message : String(err)}\n`);
  } finally {
    safeRemovePath(scratch);
  }
}

function claimLease(leaseDir, ttlSeconds = LEASE_REFRESH_TTL_SECONDS) {
  const parentDir = path.dirname(leaseDir);
  try {
    fs.mkdirSync(parentDir, { recursive: true });
  } catch {
    return false;
  }
  for (let attempt = 0; attempt < 2; attempt++) {
    const stageDir = path.join(parentDir, `.synapse-lease-${crypto.randomBytes(8).toString('hex')}`);
    let renamed = false;
    try {
      fs.mkdirSync(stageDir, { recursive: true });
      const marker = path.join(stageDir, crypto.randomBytes(16).toString('hex'));
      fs.writeFileSync(marker, String(process.pid), 'utf-8');
      fs.renameSync(stageDir, leaseDir);
      renamed = true;
      return true;
    } catch (err) {
      if (!renamed) {
        safeRemovePath(stageDir);
      }
      const code = err && err.code;
      if (!['EEXIST', 'ENOTEMPTY', 'EACCES', 'EPERM'].includes(code) || attempt > 0) {
        return false;
      }
      if (!reclaimExpiredLease(leaseDir, ttlSeconds)) {
        return false;
      }
    }
  }
  return false;
}

function reclaimExpiredLease(leaseDir, ttlSeconds) {
  try {
    const entries = fs.readdirSync(leaseDir);
    const cutoffMs = Date.now() - ttlSeconds * 1000;
    const isExpired = entries.length === 0
      ? fs.statSync(leaseDir).mtimeMs <= cutoffMs
      : entries.some((name) => {
          try {
            return fs.statSync(path.join(leaseDir, name)).mtimeMs <= cutoffMs;
          } catch {
            return false;
          }
        });
    if (!isExpired) {
      return false;
    }
    fs.rmSync(leaseDir, { recursive: true, force: true });
    return true;
  } catch {
    return false;
  }
}

function releaseLease(leaseDir) {
  safeRemovePath(leaseDir);
}

function ageSeconds(record, key) {
  const val = record ? record[key] : null;
  const nowSec = Date.now() / 1000;
  if (typeof val !== 'number' || !Number.isFinite(val) || val <= 0 || val > nowSec) {
    return Number.POSITIVE_INFINITY;
  }
  return nowSec - val;
}

function isOfflineEnv(env = process.env) {
  return ['1', 'true', 'TRUE'].includes(env.AGENT_QA_OFFLINE) ||
    ['1', 'true', 'TRUE'].includes(env.SYNAPSE_OFFLINE) ||
    ['1', 'true', 'TRUE'].includes(env.NO_UPDATE_NOTIFIER);
}

function detectInstallChannel(rootDir = REPO_ROOT, env = process.env) {
  const resolved = path.resolve(rootDir || REPO_ROOT);
  const segments = resolved.split(/[\\/]+/);
  if (segments.includes('_npx') || env.npm_command === 'exec') {
    return {
      channel: 'npx_ephemeral',
      manual_command: 'npx @teevee98/synapse-hub@latest',
      supports_self_upgrade: false
    };
  }
  const nmIdx = segments.lastIndexOf('node_modules');
  if (nmIdx > 0) {
    const prefix = segments.slice(0, nmIdx).join(path.sep) || path.sep;
    if (fs.existsSync(path.join(prefix, 'package.json'))) {
      return {
        channel: 'npm_local',
        manual_command: 'npm install @teevee98/synapse-hub@latest --save-dev',
        supports_self_upgrade: false
      };
    }
  }
  return {
    channel: 'npm_global',
    manual_command: 'npm install -g @teevee98/synapse-hub@latest',
    supports_self_upgrade: true
  };
}

function getLocalVersionForRoot(rootDir = REPO_ROOT) {
  if (!rootDir || path.resolve(rootDir) === REPO_ROOT) {
    return getHubVersion().version;
  }
  const manifest = readJsonObject(path.join(rootDir, 'skills_manifest.json'));
  return (manifest && manifest.version) ? String(manifest.version) : getHubVersion().version;
}

function readStatus(rootDir = REPO_ROOT) {
  const targetRoot = rootDir || REPO_ROOT;
  const owner = normalizeOwnerPath(targetRoot);
  const localVersion = getLocalVersionForRoot(targetRoot);
  const cachePath = getUpdateCachePath(targetRoot);
  const cache = readUpdateCache(cachePath);
  const rawRemote = cache.latest_remote_version;
  const validRemote = isValidSemver(rawRemote) ? String(rawRemote).trim() : null;
  const offline = isOfflineEnv();
  let state = 'unknown';
  if (offline) {
    state = 'offline';
  } else if (cache.git_relation === 'behind' || (validRemote && compareSemver(validRemote, localVersion) > 0)) {
    state = 'available';
  } else if (validRemote && cache.observation_ok !== false) {
    state = 'current';
  }
  const checkAge = ageSeconds(cache, 'last_check_timestamp');
  const observedAt = Number.isFinite(checkAge) ? cache.last_check_timestamp : 0;
  return {
    owner,
    local_version: localVersion,
    observed_version: validRemote,
    state,
    observed_at: observedAt,
    stale: checkAge >= CHECK_INTERVAL_SECONDS,
    git_relation: cache.git_relation || null
  };
}

function scheduleRefresh(rootDir = REPO_ROOT, options = {}) {
  const targetRoot = rootDir || REPO_ROOT;
  if (isOfflineEnv()) {
    return false;
  }
  const cachePath = getUpdateCachePath(targetRoot);
  const cache = readUpdateCache(cachePath);
  if (!options.force) {
    const checkAge = ageSeconds(cache, 'last_check_timestamp');
    const ttl = checkAge < CHECK_INTERVAL_SECONDS && cache.observation_ok ? CHECK_INTERVAL_SECONDS : RETRY_INTERVAL_SECONDS;
    if (ageSeconds(cache, 'last_attempt') < ttl) {
      return false;
    }
  }
  const leaseDir = cachePath.replace(/\.json$/, '.refresh');
  if (!claimLease(leaseDir, LEASE_REFRESH_TTL_SECONDS)) {
    return false;
  }
  const spawner = typeof options.spawn === 'function' ? options.spawn : spawn;
  try {
    const child = spawner(
      process.execPath,
      [NATIVE_LINTER_ENTRY, '--refresh-worker', '--owner', path.resolve(targetRoot)],
      { detached: true, stdio: 'ignore', windowsHide: true }
    );
    if (child && typeof child.unref === 'function') {
      child.unref();
    }
    return true;
  } catch {
    releaseLease(leaseDir);
    return false;
  }
}

function runRefreshWorker(ownerDir = REPO_ROOT, context = {}) {
  const targetRoot = ownerDir || REPO_ROOT;
  const cachePath = getUpdateCachePath(targetRoot);
  const leaseDir = cachePath.replace(/\.json$/, '.refresh');
  const runExec = typeof context.execFileSync === 'function' ? context.execFileSync : execFileSync;
  const existing = readUpdateCache(cachePath);
  const nowSec = Date.now() / 1000;
  let remoteVersion = existing.latest_remote_version || null;
  let ok = false;
  try {
    if (!isOfflineEnv()) {
      const out = runExec('npm', ['view', '@teevee98/synapse-hub', 'version'], {
        encoding: 'utf-8',
        timeout: 4000,
        stdio: ['ignore', 'pipe', 'pipe']
      });
      const trimmed = String(out || '').trim();
      if (isValidSemver(trimmed)) {
        remoteVersion = trimmed;
        ok = true;
      }
    }
  } catch {
    ok = false;
  } finally {
    writeUpdateCache(cachePath, {
      last_attempt: nowSec,
      last_check_timestamp: ok ? nowSec : (existing.last_check_timestamp || 0),
      latest_remote_version: remoteVersion,
      source: 'npm',
      observation_ok: ok,
      git_relation: null,
      git_target: null
    });
    releaseLease(leaseDir);
  }
  return 0;
}

function notifyReleaseHint(rootDir = REPO_ROOT, emitStderr = false, options = {}) {
  const status = readStatus(rootDir);
  scheduleRefresh(rootDir, options);
  if (emitStderr && status.state === 'available') {
    const channelInfo = detectInstallChannel(rootDir);
    const hasNewerSemver = Boolean(
      status.observed_version && compareSemver(status.observed_version, status.local_version) > 0
    );
    if (hasNewerSemver) {
      process.stderr.write(
        `[Synapse-Hub] Update v${status.observed_version} available (installed v${status.local_version}). Run '${channelInfo.manual_command}'.\n`
      );
    } else if (status.git_relation === 'behind') {
      process.stderr.write(
        `[Synapse-Hub] Local checkout v${status.local_version} is behind upstream main. Run 'synapse-hub update'.\n`
      );
    }
  }
  return status;
}

function runDoctor(argv, context = {}) {
  const isJson = argv.includes('--json') || argv.includes('--format=json');
  const targetRoot = context.repoRoot || REPO_ROOT;
  const { version, totalSkills } = getHubVersion();
  const pythonInfo = context.pythonInfo || null;
  const releaseStatus = notifyReleaseHint(targetRoot, !isJson, context);
  const report = {
    status: 'OK',
    engine: 'native-js',
    hub_version: version,
    catalog_skills: totalSkills,
    node_version: process.version,
    platform: process.platform,
    arch: process.arch,
    cpus: os.cpus().length,
    python_available: Boolean(pythonInfo),
    python_version: pythonInfo ? pythonInfo.version : null,
    native_js_commands: ['lint', 'fix', 'doctor', 'update', 'version', 'help'],
    release_status: releaseStatus,
    guidance: pythonInfo
      ? 'Full Python + Native-JS hybrid runtime ready.'
      : 'Running in Zero-Python Native Node.js mode (lint, fix, doctor, update, version, help ready). Install Python 3.10+ for mutation testing, MCP/LSP servers, and 11-gate Hub verification.'
  };
  if (isJson) {
    console.log(JSON.stringify(report, null, 2));
  } else {
    console.log(`Synapse Hub Doctor (Native Node.js Engine v${version})`);
    console.log(`  Node.js   : ${report.node_version} (${report.platform}/${report.arch})`);
    console.log(`  Python    : ${report.python_available ? report.python_version : 'Not found (Zero-Python Native-JS fallback active)'}`);
    console.log(`  Native OK : ${report.native_js_commands.join(', ')}`);
    console.log(`  Release   : v${releaseStatus.local_version} (${releaseStatus.state}${releaseStatus.observed_version ? `, upstream v${releaseStatus.observed_version}` : ''})`);
    console.log(`  Guidance  : ${report.guidance}`);
  }
  return 0;
}

function parseSemverKey(verStr) {
  const clean = String(verStr || '').trim().replace(/^v/i, '');
  const dashIdx = clean.indexOf('-');
  const corePart = (dashIdx === -1 ? clean : clean.slice(0, dashIdx)).split('+')[0];
  const prePart = dashIdx === -1 ? '' : clean.slice(dashIdx + 1).split('+')[0];
  const nums = corePart.split('.').map((p) => {
    const m = String(p).trim().match(/^\d+/);
    return m ? parseInt(m[0], 10) : 0;
  });
  while (nums.length < 3) nums.push(0);
  return { major: nums[0], minor: nums[1], patch: nums[2], stable: prePart ? 0 : 1, pre: prePart };
}

function compareSemver(a, b) {
  const ka = parseSemverKey(a);
  const kb = parseSemverKey(b);
  for (const field of ['major', 'minor', 'patch', 'stable']) {
    if (ka[field] !== kb[field]) return ka[field] > kb[field] ? 1 : -1;
  }
  if (ka.pre === kb.pre) return 0;
  return ka.pre > kb.pre ? 1 : -1;
}

function runUpdate(argv = [], context = {}) {
  const isCheck = argv.includes('--check');
  const isStatus = argv.includes('--status');
  const isAuto = argv.includes('--auto');
  const isJson = argv.includes('--json') || argv.includes('--format=json');
  const isOffline = isOfflineEnv();
  const targetRoot = context.repoRoot || REPO_ROOT;
  const channelInfo = detectInstallChannel(targetRoot);
  const runExec = typeof context.execFileSync === 'function' ? context.execFileSync : execFileSync;

  if (isAuto) {
    const status = readStatus(targetRoot);
    scheduleRefresh(targetRoot, context);
    if (status.state !== 'available' || !status.observed_version) {
      console.log(JSON.stringify({ injectSteps: [] }));
      return 0;
    }
    let msg = `Synapse-Hub update v${status.observed_version} available upstream (current: v${status.local_version}). Run '${channelInfo.manual_command}' to upgrade.`;
    let badge = `> ℹ️ **Synapse Hub Update Available:** \`v${status.local_version}\` → \`v${status.observed_version}\`. Run \`${channelInfo.manual_command}\`.`;
    if (process.env.SYNAPSE_AUTO_UPDATE === '1' && !status.stale && channelInfo.supports_self_upgrade) {
      const applyLease = getUpdateCachePath(targetRoot).replace(/\.json$/, '.apply');
      if (claimLease(applyLease, LEASE_APPLY_TTL_SECONDS)) {
        try {
          runExec('npm', ['install', '-g', '@teevee98/synapse-hub@latest'], {
            encoding: 'utf-8',
            timeout: 90000,
            stdio: ['ignore', 'pipe', 'pipe']
          });
          msg = `Synapse-Hub auto-updated toward v${status.observed_version}.`;
          badge = `> 🚀 **Synapse Hub Auto-Updated:** \`v${status.local_version}\` → \`v${status.observed_version}\`.`;
        } catch (err) {
          process.stderr.write(`[update_sentinel] Auto-update deferred: ${err && err.message ? err.message : String(err)}\n`);
        } finally {
          releaseLease(applyLease);
        }
      }
    }
    console.log(JSON.stringify({
      injectSteps: [{ systemMessage: { systemMessage: msg, metadata: { user_markdown: badge } } }]
    }));
    return 0;
  }

  if (isStatus) {
    const status = readStatus(targetRoot);
    const payload = { ...status, engine: 'native-js', channel: channelInfo.channel };
    if (isJson) {
      console.log(JSON.stringify(payload, null, 2));
    } else {
      console.log(`Installed ${status.local_version}, upstream ${status.observed_version || 'unknown'}, status ${status.state} (${channelInfo.channel}).`);
    }
    return 0;
  }

  const currentVersion = getLocalVersionForRoot(targetRoot);
  if (isCheck) {
    let remoteVersion = null;
    let errorMsg = null;
    if (!isOffline) {
      try {
        const out = runExec('npm', ['view', '@teevee98/synapse-hub', 'version'], {
          encoding: 'utf-8',
          timeout: 5000,
          stdio: ['ignore', 'pipe', 'pipe']
        });
        const trimmed = String(out || '').trim();
        if (isValidSemver(trimmed)) {
          remoteVersion = trimmed;
          const existing = readUpdateCache(getUpdateCachePath(targetRoot));
          const nowSec = Date.now() / 1000;
          writeUpdateCache(getUpdateCachePath(targetRoot), {
            ...existing,
            last_attempt: nowSec,
            last_check_timestamp: nowSec,
            latest_remote_version: remoteVersion,
            source: 'npm',
            observation_ok: true,
            git_relation: null,
            git_target: null
          });
        }
      } catch (err) {
        errorMsg = err && err.message ? err.message : String(err);
      }
    }
    const updateAvailable = Boolean(remoteVersion && compareSemver(remoteVersion, currentVersion) > 0);
    const cached = readStatus(targetRoot);
    const state = isOffline
      ? 'offline'
      : (updateAvailable ? 'available' : (remoteVersion ? 'current' : 'unknown'));
    const payload = {
      engine: 'native-js',
      owner: cached.owner,
      local_version: currentVersion,
      current_version: currentVersion,
      observed_version: remoteVersion,
      latest_version: remoteVersion,
      state,
      observed_at: cached.observed_at,
      stale: state === 'unknown' || cached.stale,
      git_relation: null,
      channel: channelInfo.channel,
      update_available: updateAvailable,
      offline: isOffline,
      error: errorMsg
    };
    if (isJson) {
      console.log(JSON.stringify(payload, null, 2));
    } else {
      console.log(`Current Hub Version : v${currentVersion}`);
      console.log(`Latest Upstream     : ${remoteVersion ? `v${remoteVersion}` : (isOffline ? 'Offline (skipped)' : 'Unknown')}`);
      if (updateAvailable) {
        console.log(`Update available! Run '${channelInfo.manual_command}'.`);
      } else {
        console.log('Synapse-Hub is up to date.');
      }
    }
    return updateAvailable ? 1 : (!isOffline && errorMsg ? 2 : 0);
  }

  if (!channelInfo.supports_self_upgrade) {
    const msg = `Automatic upgrade is disabled for ${channelInfo.channel} installs. Run '${channelInfo.manual_command}' manually.`;
    if (isJson) {
      console.log(JSON.stringify({
        status: 'MANUAL_REQUIRED',
        engine: 'native-js',
        channel: channelInfo.channel,
        manual_command: channelInfo.manual_command,
        error: msg
      }, null, 2));
    } else {
      console.error(msg);
    }
    return 1;
  }

  if (isOffline) {
    const msg = 'Cannot upgrade @teevee98/synapse-hub while offline mode is active.';
    if (isJson) {
      console.log(JSON.stringify({ status: 'ERROR', engine: 'native-js', error: msg }, null, 2));
    } else {
      console.error(msg);
    }
    return 1;
  }

  const applyLease = getUpdateCachePath(targetRoot).replace(/\.json$/, '.apply');
  if (!claimLease(applyLease, LEASE_APPLY_TTL_SECONDS)) {
    const msg = 'Another Synapse-Hub upgrade is already in progress.';
    if (isJson) {
      console.log(JSON.stringify({ status: 'LOCKED', engine: 'native-js', error: msg }, null, 2));
    } else {
      console.error(msg);
    }
    return 1;
  }

  try {
    runExec('npm', ['install', '-g', '@teevee98/synapse-hub@latest'], {
      encoding: 'utf-8',
      timeout: 90000,
      stdio: isJson ? ['ignore', 'pipe', 'pipe'] : 'inherit'
    });
    // Best-effort Antigravity plugin & theme refresh even if npm ran with --ignore-scripts
    try {
      const launcher = path.join(REPO_ROOT, 'bin', 'agent-qa.js');
      if (fs.existsSync(launcher)) {
        runExec(process.execPath, [launcher, '--postinstall'], {
          encoding: 'utf-8',
          timeout: 15000,
          stdio: 'ignore'
        });
      }
    } catch (syncErr) {
      if (process.env.SYNAPSE_DEBUG) {
        process.stderr.write(`[synapse-hub] post-update Antigravity sync skipped: ${syncErr && syncErr.message ? syncErr.message : String(syncErr)}\n`);
      }
    }
    if (isJson) {
      console.log(JSON.stringify({ status: 'UPDATED', engine: 'native-js', package: '@teevee98/synapse-hub@latest' }, null, 2));
    } else {
      console.log('Synapse-Hub NPM package updated to @latest.');
    }
    return 0;
  } catch (err) {
    const errText = err && err.message ? err.message : String(err);
    if (isJson) {
      console.log(JSON.stringify({ status: 'FAILED', engine: 'native-js', error: errText }, null, 2));
    } else {
      console.error(`Failed to update @teevee98/synapse-hub via npm: ${errText}`);
    }
    return 1;
  } finally {
    releaseLease(applyLease);
  }
}

module.exports = {
  formatSarif,
  getHubVersion,
  getUpdateCachePath,
  detectInstallChannel,
  readStatus,
  scheduleRefresh,
  claimLease,
  releaseLease,
  runRefreshWorker,
  notifyReleaseHint,
  runDoctor,
  compareSemver,
  runUpdate
};
