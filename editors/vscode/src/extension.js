// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

const crypto = require('crypto');
const fs = require('fs');
const os = require('os');
const path = require('path');
const vscode = require('vscode');
const { lintDocumentText } = require('./linter');
const { SynapseQuickFixProvider } = require('./quickFix');
const { SynapseTreeDataProvider } = require('./treeView');
const { registerCommands, runCliSubcommand } = require('./commands');
const {
  SynapseCodeLensProvider,
  SynapseRtmDefinitionProvider,
  LspStdioBridgeClient
} = require('./codeLens');

let diagnosticCollection = null;
let lintTimeout = null;
let releaseTimer = null;
let lspBridgeClient = null;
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
  if (!diagnosticCollection || !document) return;

  const supportedLanguages = [
    'javascript',
    'typescript',
    'javascriptreact',
    'typescriptreact',
    'python',
    'groovy',
    'java'
  ];

  if (!supportedLanguages.includes(document.languageId)) {
    return;
  }

  const config = vscode.workspace.getConfiguration('synapse');
  const enabled = config.get('enableRealtimeLinter', true);
  if (!enabled) {
    diagnosticCollection.delete(document.uri);
    return;
  }

  const text = document.getText();
  const diagnostics = lintDocumentText(text, document.languageId, document.fileName, vscode);
  diagnosticCollection.set(document.uri, diagnostics);
}

function triggerDebouncedLint(document) {
  if (lintTimeout) {
    clearTimeout(lintTimeout);
  }
  lintTimeout = setTimeout(() => {
    updateDiagnostics(document);
  }, 250);
}

function activate(context) {
  const outputChannel = vscode.window.createOutputChannel('Synapse Hub QA');
  outputChannel.appendLine('[Synapse Hub] Enterprise AI QA Sentinel extension activated.');

  // 1. Diagnostic Collection
  diagnosticCollection = vscode.languages.createDiagnosticCollection('synapse-hub');
  context.subscriptions.push(diagnosticCollection);

  // 2. Document Event Listeners
  if (vscode.window.activeTextEditor) {
    updateDiagnostics(vscode.window.activeTextEditor.document);
  }

  context.subscriptions.push(
    vscode.window.onDidChangeActiveTextEditor(editor => {
      if (editor) updateDiagnostics(editor.document);
    }),
    vscode.workspace.onDidChangeTextDocument(event => {
      triggerDebouncedLint(event.document);
    }),
    vscode.workspace.onDidSaveTextDocument(document => {
      updateDiagnostics(document);
    }),
    vscode.workspace.onDidCloseTextDocument(document => {
      if (diagnosticCollection) {
        diagnosticCollection.delete(document.uri);
      }
    })
  );

  // 3. Quick Fix Code Action Provider
  const supportedSelector = [
    { language: 'javascript' },
    { language: 'typescript' },
    { language: 'python' },
    { language: 'groovy' },
    { language: 'java' }
  ];

  context.subscriptions.push(
    vscode.languages.registerCodeActionsProvider(
      supportedSelector,
      new SynapseQuickFixProvider(vscode),
      {
        providedCodeActionKinds: [vscode.CodeActionKind.QuickFix]
      }
    )
  );

  // 4. Sidebar Activity Bar TreeView
  const treeDataProvider = new SynapseTreeDataProvider(vscode);
  context.subscriptions.push(
    vscode.window.registerTreeDataProvider('synapse-qa-commands', treeDataProvider)
  );

  // 5. Dynamic Status Bar Item
  const statusBarItem = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 100);

  function updateStatusBar(editor) {
    if (!editor || !diagnosticCollection) {
      statusBarItem.text = '$(shield) Synapse: Ready';
      statusBarItem.tooltip = 'Synapse Hub: Click to Run 11 Quality Gates DoD';
      statusBarItem.command = 'synapse.runVerify';
      return;
    }
    const diags = diagnosticCollection.get(editor.document.uri) || [];
    const errors = diags.filter(d => d.severity === vscode.DiagnosticSeverity.Error).length;
    const warnings = diags.filter(d => d.severity === vscode.DiagnosticSeverity.Warning).length;

    if (errors > 0) {
      statusBarItem.text = `$(error) Synapse: ${errors} error${errors > 1 ? 's' : ''}`;
      statusBarItem.tooltip = `Synapse Hub: ${errors} error(s), ${warnings} warning(s) in active file. Click to Auto-Fix.`;
      statusBarItem.command = 'synapse.fixCurrentFile';
    } else if (warnings > 0) {
      statusBarItem.text = `$(warning) Synapse: ${warnings} warning${warnings > 1 ? 's' : ''}`;
      statusBarItem.tooltip = `Synapse Hub: ${warnings} warning(s) in active file. Click to Auto-Fix.`;
      statusBarItem.command = 'synapse.fixCurrentFile';
    } else {
      statusBarItem.text = '$(shield-check) Synapse: 100% Clean';
      statusBarItem.tooltip = 'Synapse Hub: Active file conforms to 11/11 DoD. Click to Run 11 Quality Gates.';
      statusBarItem.command = 'synapse.runVerify';
    }
  }

  statusBarItem.text = '$(shield) Synapse: Ready';
  statusBarItem.tooltip = 'Synapse Hub: Click to Run 11 Quality Gates DoD';
  statusBarItem.command = 'synapse.runVerify';
  statusBarItem.show();
  context.subscriptions.push(statusBarItem);

  context.subscriptions.push(
    vscode.languages.onDidChangeDiagnostics(() => {
      updateStatusBar(vscode.window.activeTextEditor);
    })
  );

  // 6. Register Commands & CodeLens / RTM Providers
  registerCommands(context, vscode);

  const hubRoot = resolveHubInstallRoot(vscode);
  const wsFolders = vscode.workspace && Array.isArray(vscode.workspace.workspaceFolders)
    ? vscode.workspace.workspaceFolders
    : [];
  const primaryWsRoot = wsFolders[0] && wsFolders[0].uri && wsFolders[0].uri.fsPath ? wsFolders[0].uri.fsPath : '.';
  const lspServerScript = hubRoot ? path.join(hubRoot, 'tools', 'mcp', 'qa_lsp_server.py') : null;
  lspBridgeClient = new LspStdioBridgeClient({
    serverScript: lspServerScript,
    workspaceRoot: primaryWsRoot,
    outputChannel
  });
  context.subscriptions.push({
    dispose: () => {
      if (lspBridgeClient) {
        lspBridgeClient.dispose();
        lspBridgeClient = null;
      }
    }
  });

  const rtmSelector = [
    ...supportedSelector,
    { language: 'markdown' },
    { language: 'feature' }
  ];
  if (typeof vscode.languages.registerCodeLensProvider === 'function') {
    context.subscriptions.push(
      vscode.languages.registerCodeLensProvider(
        supportedSelector,
        new SynapseCodeLensProvider(vscode, lspBridgeClient)
      )
    );
  }
  if (typeof vscode.languages.registerDefinitionProvider === 'function') {
    context.subscriptions.push(
      vscode.languages.registerDefinitionProvider(
        rtmSelector,
        new SynapseRtmDefinitionProvider(vscode, lspBridgeClient)
      )
    );
  }

  function runTrustedSymbolAction(subcommandPrefix, targetUri, symbolName) {
    if (vscode.workspace && vscode.workspace.isTrusted === false) {
      vscode.window.showWarningMessage('[Synapse Hub] Untrusted workspace: CLI execution is disabled.');
      return;
    }
    const safeTarget = String(targetUri || '').replace(/["`$&;|]/g, '');
    const safeSymbol = String(symbolName || '').replace(/["`$&;|]/g, '');
    const suffix = safeTarget ? ` "${safeTarget}"` : '';
    const extra = safeSymbol ? ` --symbol "${safeSymbol}"` : '';
    runCliSubcommand(vscode, `${subcommandPrefix}${suffix}${extra}`);
  }

  context.subscriptions.push(
    vscode.commands.registerCommand('synapse.runFileImpact', (targetUri, symbolName) => {
      runTrustedSymbolAction('impact --target', targetUri, symbolName);
    }),
    vscode.commands.registerCommand('synapse.mutateSymbol', (targetUri, symbolName) => {
      runTrustedSymbolAction('mutate --min-score 80 --target', targetUri, symbolName);
    })
  );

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
  if (diagnosticCollection) {
    diagnosticCollection.clear();
    diagnosticCollection.dispose();
  }
  if (lintTimeout) {
    clearTimeout(lintTimeout);
  }
  if (releaseTimer) {
    clearTimeout(releaseTimer);
    releaseTimer = null;
  }
  if (lspBridgeClient) {
    lspBridgeClient.dispose();
    lspBridgeClient = null;
  }
  sessionNotifiedKeys.clear();
}

module.exports = {
  activate,
  deactivate,
  updateDiagnostics,
  checkReleaseNotification,
  readCachedHubStatus,
  resolveHubInstallRoot
};
