// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

const crypto = require('crypto');
const fs = require('fs');
const os = require('os');
const path = require('path');
const vscode = require('vscode');
const { LiveDiagnostics,languages } = require('./liveDiagnostics');
const { Runner,interpreter } = require('./cliRunner');
const { Dashboard } = require('./dashboard');
const { handlers } = require('./coreCommands');
const { SynapseQuickFixProvider } = require('./quickFix');
const { SynapseTreeDataProvider } = require('./treeView');
const { registerCommands } = require('./commands');
const {
  SynapseCodeLensProvider,
  SynapseRtmDefinitionProvider,
  LspStdioBridgeClient
} = require('./codeLens');

let live, releaseTimer;
const sessionNotifiedKeys = new Set();

function isOfflineEnv(env = process.env) {
  return ['1', 'true', 'TRUE'].includes(env.AGENT_QA_OFFLINE) ||
    ['1', 'true', 'TRUE'].includes(env.SYNAPSE_OFFLINE) ||
    ['1', 'true', 'TRUE'].includes(env.NO_UPDATE_NOTIFIER);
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

function isValidSemver(verStr) {
  return Boolean(typeof verStr === 'string' && /^\s*v?\d+\.\d+\.\d+(?:[-+][A-Za-z0-9._-]+)?\s*$/.test(verStr));
}

function readJsonSafe(filePath, outputChannel) {
  if (!filePath || !fs.existsSync(filePath)) return null;
  try {
    const parsed = JSON.parse(fs.readFileSync(filePath, 'utf-8'));
    return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : null;
  } catch (err) {
    if (outputChannel && typeof outputChannel.appendLine === 'function') {
      outputChannel.appendLine(`[Synapse Hub] Failed to parse JSON ${filePath}: ${err && err.message ? err.message : String(err)}`);
    }
    return null;
  }
}

function normalizeOwnerPath(targetDir) {
  let real = path.resolve(targetDir);
  try {
    real = fs.realpathSync(targetDir);
  } catch (err) {
    real = path.resolve(targetDir);
  }
  return process.platform === 'win32' ? path.normalize(real).toLowerCase() : real;
}

function getUpdateCachePath(ownerDir) {
  const homeDir = process.env.HOME || process.env.USERPROFILE || os.homedir();
  const digest = crypto.createHash('sha256').update(normalizeOwnerPath(ownerDir), 'utf8').digest('hex').slice(0, 24);
  return path.join(homeDir, '.agent_memory', `update_cache.${digest}.json`);
}

function getExtensionVersion(context) {
  const pkgVer = context && context.extension && context.extension.packageJSON && context.extension.packageJSON.version;
  if (pkgVer) return String(pkgVer);
  const localPkg = readJsonSafe(path.resolve(__dirname, '../package.json'));
  return (localPkg && localPkg.version) ? String(localPkg.version) : '5.1.1';
}

function resolveHubInstallRoot(vscodeApi = vscode, deps = {}) {
  if (deps && deps.hubRoot) {
    return fs.existsSync(path.join(deps.hubRoot, 'skills_manifest.json')) ? path.resolve(deps.hubRoot) : null;
  }
  const folders = vscodeApi && vscodeApi.workspace && Array.isArray(vscodeApi.workspace.workspaceFolders)
    ? vscodeApi.workspace.workspaceFolders
    : [];
  for (const folder of folders) {
    const wsPath = folder && folder.uri && folder.uri.fsPath;
    if (!wsPath) continue;
    const localHub = path.join(wsPath, 'node_modules', '@teevee98', 'synapse-hub');
    if (fs.existsSync(path.join(localHub, 'skills_manifest.json'))) {
      return localHub;
    }
  }
  const repoHub = path.resolve(__dirname, '../../..');
  if (fs.existsSync(path.join(repoHub, 'skills_manifest.json'))) {
    return repoHub;
  }
  return null;
}

const VALID_CANONICAL_UPDATE_STATES = new Set(['unknown', 'offline', 'current', 'available']);

const UPDATE_RELEASE_TRANSITIONS = {
  unknown: ['current', 'available', 'offline'],
  offline: ['unknown', 'current', 'available'],
  current: ['available', 'offline', 'unknown'],
  available: ['current', 'offline', 'unknown'],
  untrusted_workspace: ['unknown', 'current', 'available'],
  standalone: ['unknown', 'current', 'available']
};

function buildUpdateEnvelopeFallback(state, hubVersion, observedVersion, gitRelation) {
  const blockedMap = {
    untrusted_workspace: 'Untrusted workspace: CLI execution and Hub release probing are disabled.',
    offline: 'Offline or CI environment detected; upstream release checks are disabled.'
  };
  const target = gitRelation === 'behind'
    ? 'upstream main'
    : (observedVersion ? `v${observedVersion}` : 'latest');
  const recMap = {
    available: `Upgrade Synapse-Hub${hubVersion ? ` from v${hubVersion}` : ''} to ${target} via 'agent-qa update'.`,
    unknown: "Run 'agent-qa update --check' to observe upstream release state.",
    offline: 'Disable AGENT_QA_OFFLINE / SYNAPSE_OFFLINE to check upstream releases.',
    untrusted_workspace: 'Trust this workspace in VS Code to enable Synapse Hub release checks.'
  };
  return {
    machine: 'update_release',
    current_state: state,
    allowed_next: UPDATE_RELEASE_TRANSITIONS[state] || [],
    terminal: false,
    blocked_reason: blockedMap[state] || null,
    recommended_action: recMap[state] || null,
    state_version: 1
  };
}

function readCachedHubStatus(ownerDir, outputChannel) {
  const owner = normalizeOwnerPath(ownerDir);
  const manifest = readJsonSafe(path.join(ownerDir, 'skills_manifest.json'), outputChannel);
  const hubVersion = (manifest && manifest.version) ? String(manifest.version) : null;
  const cache = readJsonSafe(getUpdateCachePath(ownerDir), outputChannel);
  const observedVersion = cache && isValidSemver(cache.latest_remote_version)
    ? String(cache.latest_remote_version).trim()
    : null;
  const gitRelation = (cache && cache.git_relation) || null;

  const hasValidCanonical = Boolean(
    cache &&
    typeof cache.computed_state === 'string' &&
    VALID_CANONICAL_UPDATE_STATES.has(cache.computed_state) &&
    (!cache.computed_for_local_version || !hubVersion || String(cache.computed_for_local_version).trim() === String(hubVersion).trim())
  );

  let state = 'unknown';
  let stateSource = 'fallback_computed';
  if (hasValidCanonical) {
    state = cache.computed_state;
    stateSource = 'canonical_cache';
  } else if (gitRelation === 'behind' || (observedVersion && hubVersion && compareSemver(observedVersion, hubVersion) > 0)) {
    state = 'available';
  } else if (observedVersion && cache && cache.observation_ok !== false) {
    state = 'current';
  }

  const canonicalEnvelope = (
    stateSource === 'canonical_cache' &&
    cache &&
    cache.state_envelope &&
    typeof cache.state_envelope === 'object' &&
    cache.state_envelope.current_state === state
  )
    ? cache.state_envelope
    : buildUpdateEnvelopeFallback(state, hubVersion, observedVersion, gitRelation);

  return {
    owner,
    hubVersion,
    observedVersion,
    state,
    gitRelation,
    stateSource,
    state_envelope: canonicalEnvelope
  };
}

async function checkReleaseNotification(context, vscodeApi = vscode, outputChannel = null, deps = {}) {
  const extVersion = getExtensionVersion(context);
  const isTrusted = !(vscodeApi && vscodeApi.workspace && vscodeApi.workspace.isTrusted === false);
  if (!isTrusted) {
    if (outputChannel && typeof outputChannel.appendLine === 'function') {
      outputChannel.appendLine('[Synapse Hub] Untrusted workspace: skipped workspace CLI execution and Hub release probing.');
    }
    return {
      state: 'untrusted_workspace',
      trusted: false,
      standalone: false,
      notified: false,
      hub_version: null,
      observed_version: null,
      extension_version: extVersion,
      state_source: 'workspace_trust_guard',
      state_envelope: buildUpdateEnvelopeFallback('untrusted_workspace', null, null, null)
    };
  }

  if (isOfflineEnv()) {
    return {
      state: 'offline',
      trusted: true,
      standalone: false,
      notified: false,
      hub_version: null,
      observed_version: null,
      extension_version: extVersion,
      state_source: 'offline_env_guard',
      state_envelope: buildUpdateEnvelopeFallback('offline', null, null, null)
    };
  }

  const hubRoot = resolveHubInstallRoot(vscodeApi, deps);
  let status = hubRoot ? readCachedHubStatus(hubRoot, outputChannel) : null;

  if ((!status || status.state === 'unknown') && typeof deps.execFileSync === 'function') {
    const config = vscodeApi.workspace && typeof vscodeApi.workspace.getConfiguration === 'function'
      ? vscodeApi.workspace.getConfiguration('synapse')
      : null;
    const inspected = config && typeof config.inspect === 'function' ? config.inspect('cliCommand') : null;
    const cliCmd = (inspected && (inspected.globalValue || inspected.defaultValue)) ||
      (config && typeof config.get === 'function' && config.get('cliCommand')) ||
      'agent-qa';
    const cmdBin = String(cliCmd).trim().split(/\s+/)[0];
    if (cmdBin && cmdBin !== 'npx') {
      try {
        const raw = deps.execFileSync(cmdBin, ['update', '--status', '--json'], { encoding: 'utf-8', timeout: 2500 });
        const parsed = JSON.parse(String(raw || '{}'));
        if (parsed && parsed.state) {
          status = {
            owner: parsed.owner || (hubRoot ? normalizeOwnerPath(hubRoot) : 'cli'),
            hubVersion: parsed.local_version || (status && status.hubVersion) || null,
            observedVersion: parsed.observed_version || null,
            state: parsed.state,
            gitRelation: parsed.git_relation || null,
            stateSource: 'cli_status_probe',
            state_envelope: (parsed.state_envelope && typeof parsed.state_envelope === 'object')
              ? parsed.state_envelope
              : buildUpdateEnvelopeFallback(
                parsed.state,
                parsed.local_version || (status && status.hubVersion) || null,
                parsed.observed_version || null,
                parsed.git_relation || null
              )
          };
        }
      } catch (err) {
        if (outputChannel && typeof outputChannel.appendLine === 'function') {
          outputChannel.appendLine(`[Synapse Hub] Hub CLI status probe skipped: ${err && err.message ? err.message : String(err)}`);
        }
      }
    }
  }

  if (!status || (!status.hubVersion && !hubRoot)) {
    return {
      state: 'standalone',
      trusted: true,
      standalone: true,
      notified: false,
      hub_version: null,
      observed_version: null,
      extension_version: extVersion,
      state_source: 'standalone_fallback',
      state_envelope: buildUpdateEnvelopeFallback('standalone', null, null, null)
    };
  }

  const resolvedEnvelope = status.state_envelope || buildUpdateEnvelopeFallback(
    status.state,
    status.hubVersion,
    status.observedVersion,
    status.gitRelation
  );
  const resolvedSource = status.stateSource || 'fallback_computed';

  if (status.state !== 'available') {
    return {
      state: status.state,
      trusted: true,
      standalone: false,
      notified: false,
      hub_version: status.hubVersion,
      observed_version: status.observedVersion,
      extension_version: extVersion,
      state_source: resolvedSource,
      state_envelope: resolvedEnvelope
    };
  }

  const targetVersion = status.gitRelation === 'behind' ? 'upstream main' : (status.observedVersion || 'latest');
  const noticeKey = `${status.owner}::${targetVersion}`;
  const globalState = context && context.globalState;
  const dismissedMap = (globalState && globalState.get('synapse.dismissedReleaseNotices', {})) || {};
  const notifiedMap = (globalState && globalState.get('synapse.notifiedReleaseNotices', {})) || {};

  if (dismissedMap[noticeKey] || notifiedMap[noticeKey] || sessionNotifiedKeys.has(noticeKey)) {
    return {
      state: status.state,
      trusted: true,
      standalone: false,
      notified: false,
      hub_version: status.hubVersion,
      observed_version: status.observedVersion,
      extension_version: extVersion,
      state_source: resolvedSource,
      state_envelope: resolvedEnvelope
    };
  }

  sessionNotifiedKeys.add(noticeKey);
  if (globalState && typeof globalState.update === 'function') {
    await globalState.update('synapse.notifiedReleaseNotices', { ...notifiedMap, [noticeKey]: true });
  }

  const msg = `Synapse Hub CLI v${targetVersion} is available (installed v${status.hubVersion}; VS Code Extension v${extVersion}). Run 'agent-qa update' to upgrade.`;
  try {
    const choice = await vscodeApi.window.showInformationMessage(msg, 'Dismiss', 'Copy Command');
    if (choice === 'Dismiss' && globalState && typeof globalState.update === 'function') {
      const latestDismissed = globalState.get('synapse.dismissedReleaseNotices', {}) || {};
      await globalState.update('synapse.dismissedReleaseNotices', { ...latestDismissed, [noticeKey]: true });
    } else if (choice === 'Copy Command' && vscodeApi.env && vscodeApi.env.clipboard && typeof vscodeApi.env.clipboard.writeText === 'function') {
      await vscodeApi.env.clipboard.writeText('agent-qa update');
    }
  } catch (err) {
    if (outputChannel && typeof outputChannel.appendLine === 'function') {
      outputChannel.appendLine(`[Synapse Hub] Failed to show release notification: ${err && err.message ? err.message : String(err)}`);
    }
  }

  return {
    state: status.state,
    trusted: true,
    standalone: false,
    notified: true,
    hub_version: status.hubVersion,
    observed_version: status.observedVersion,
    extension_version: extVersion,
    state_source: resolvedSource,
    state_envelope: resolvedEnvelope
  };
}

function updateDiagnostics(document) {
  if (document) return live?.sync(document);
}

function activate(context) {
  const outputChannel = vscode.window.createOutputChannel('Synapse Hub QA');
  const staged = path.join(context.extensionPath,'dist','runtime');
  const runtime = fs.existsSync(path.join(staged,'runtime.json')) ? staged : path.resolve(__dirname,'../../..');
  const runner = new Runner(vscode,runtime,outputChannel);
  const panel = new Dashboard(vscode,runner,context.workspaceState);
  const collection = vscode.languages.createDiagnosticCollection('synapse-hub');
  const status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right,100);
  const {workspace,window,languages:providers} = vscode;
  const selector = languages.map(language=>({language}));
  function refreshStatus() {
    const doc=window.activeTextEditor?.document;
    const item=doc && live?.documents.get(String(doc.uri));
    const count=doc && collection.get(doc.uri)?.length || 0;
    const labels={local:'Local checks',lsp:'LSP',checking:'Checking…',oversized:'File over 2 MiB'};
    status.text='$(shield) Synapse: '+(labels[item?.owner] || 'Ready')+(count?' · '+count:'');
    status.tooltip='Active file only. Open suite health and Executive ROI.';
    status.command='synapse-qa-overview.focus';
  }
  function reset() {
    live?.dispose();
    collection.clear();
    live=new LiveDiagnostics(vscode,collection,options=>new LspStdioBridgeClient({
      ...options,pythonBin:interpreter(vscode),outputChannel,
      serverScript:path.join(runtime,'tools','mcp','qa_lsp_server.py')
    }),refreshStatus);
    for (const doc of workspace.textDocuments || []) live.sync(doc);
    refreshStatus();
  }
  function chooseWorkspace() {
    const roots=workspace.workspaceFolders?.filter(folder=>folder.uri.scheme==='file') || [];
    const selected=roots.find(folder=>folder.uri.fsPath===panel.root) || roots[0];
    panel.select(selected?.uri.fsPath);
    reset();
  }
  const bridge={
    actions:(doc,range)=>live.actions(doc,range),
    sendRequest(method,params,key,trusted) {
      const uri=vscode.Uri.parse(params.textDocument.uri);
      const folder=workspace.getWorkspaceFolder(uri);
      if (!trusted || !folder || uri.scheme!=='file') return null;
      return live.session(folder.uri.fsPath).sendRequest(method,params,key,trusted);
    }
  };
  chooseWorkspace();
  status.show();
  context.subscriptions.push(outputChannel,runner,panel,collection,status,
    {dispose:()=>live?.dispose()},
    window.registerTreeDataProvider('synapse-qa-commands',new SynapseTreeDataProvider(vscode)),
    providers.registerCodeActionsProvider(selector,new SynapseQuickFixProvider(vscode,bridge),
      {providedCodeActionKinds:[vscode.CodeActionKind.QuickFix]}),
    window.onDidChangeActiveTextEditor(refreshStatus),
    workspace.onDidChangeTextDocument(e=>{ if(e.contentChanges.length) live.schedule(e.document); }),
    workspace.onDidSaveTextDocument(doc=>live.sync(doc,true)),
    workspace.onDidCloseTextDocument(doc=>{live.close(doc);refreshStatus();}));
  const optional=[
    window.registerWebviewViewProvider?.('synapse-qa-overview',panel),
    workspace.onDidOpenTextDocument?.(updateDiagnostics),
    workspace.onDidChangeWorkspaceFolders?.(chooseWorkspace),
    workspace.onDidGrantWorkspaceTrust?.(chooseWorkspace),
    workspace.onDidChangeConfiguration?.(event=>{ if(event.affectsConfiguration('synapse')) reset(); }),
    providers.registerCodeLensProvider?.(selector,new SynapseCodeLensProvider(vscode,bridge)),
    providers.registerDefinitionProvider?.([...selector,{language:'markdown'},{language:'feature'}],
      new SynapseRtmDefinitionProvider(vscode,bridge))
  ];
  context.subscriptions.push(...optional.filter(Boolean));
  const watcher=workspace.createFileSystemWatcher?.('**/{pages/**,*Page}.{ts,js,tsx,jsx,py,java,groovy}');
  if (watcher) {
    const invalidate=()=>live.invalidate();
    context.subscriptions.push(watcher,watcher.onDidCreate(invalidate),watcher.onDidChange(invalidate),watcher.onDidDelete(invalidate));
  }
  registerCommands(context,vscode,handlers(vscode,runner,panel,reset));

  // 7. Non-blocking Release Notification Check
  if (releaseTimer) {
    clearTimeout(releaseTimer);
  }
  releaseTimer = setTimeout(() => {
    releaseTimer = null;
    checkReleaseNotification(context, vscode, outputChannel).catch((err) => {
      outputChannel.appendLine(`[Synapse Hub] Async release check error: ${err && err.message ? err.message : String(err)}`);
    });
  }, 0);
  if (context && Array.isArray(context.subscriptions)) {
    context.subscriptions.push({
      dispose: () => {
        if (releaseTimer) {
          clearTimeout(releaseTimer);
          releaseTimer = null;
        }
      }
    });
  }
}

function deactivate() {
  clearTimeout(releaseTimer);
  sessionNotifiedKeys.clear();
  return live?.dispose();
}

module.exports = {
  activate,
  deactivate,
  updateDiagnostics,
  checkReleaseNotification,
  readCachedHubStatus,
  resolveHubInstallRoot
};
