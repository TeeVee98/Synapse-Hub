#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/general/test_vscode_extension.py
--------------------------------
Comprehensive unit tests verifying the Synapse Hub VS Code / Cursor extension:
1. Package manifest integrity & version sync.
2. In-editor linter detection for static sleeps, tautology, swallowed exceptions, and Clean POM violations.
3. Sidebar TreeDataProvider structure.
4. QuickFix code action synthesis.
"""

import os
import json
import subprocess
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
EXT_DIR = os.path.join(REPO_ROOT, "editors", "vscode")


class TestVSCodeExtension(unittest.TestCase):

    def setUp(self):
        self.package_json_path = os.path.join(EXT_DIR, "package.json")
        self.readme_path = os.path.join(EXT_DIR, "README.md")
        self.root_pkg_path = os.path.join(REPO_ROOT, "package.json")

    def test_extension_package_manifest_integrity(self):
        """Verifies package.json contains all required metadata, version sync, and author attribution."""
        self.assertTrue(os.path.isfile(self.package_json_path), "Missing editors/vscode/package.json")

        with open(self.package_json_path, "r", encoding="utf-8") as f:
            pkg = json.load(f)

        with open(self.root_pkg_path, "r", encoding="utf-8") as f:
            root_pkg = json.load(f)

        self.assertEqual(pkg.get("name"), "synapse-hub-vscode")
        self.assertEqual(pkg.get("version"), root_pkg.get("version"), "Extension version not synced with Hub version")
        self.assertIn("TeeVee98", str(pkg.get("author")))
        self.assertIn("Thế Vị", str(pkg.get("author")))
        self.assertEqual(pkg.get("license"), "MIT")

        # Verify contributed commands
        commands = [c.get("command") for c in pkg.get("contributes", {}).get("commands", [])]
        expected_commands = [
            "synapse.runVerify",
            "synapse.runLint",
            "synapse.runFix",
            "synapse.runAnalyze",
            "synapse.runMutate",
            "synapse.runDoctor",
            "synapse.openDashboard",
            "synapse.openScorecard",
            "synapse.openWelcome",
            "synapse.initConfig",
            "synapse.exportExcel",
            "synapse.fixCurrentFile",
        ]
        for cmd in expected_commands:
            self.assertIn(cmd, commands, f"Command '{cmd}' not contributed in package.json")

        # Verify activity bar views container
        containers = pkg.get("contributes", {}).get("viewsContainers", {}).get("activitybar", [])
        self.assertTrue(any(c.get("id") == "synapse-qa" for c in containers), "Missing synapse-qa viewsContainer")

        # Verify Marketplace polish contracts (no duplicate category prefix, CHANGELOG, branding, SEO, walkthroughs)
        for cmd_obj in pkg.get("contributes", {}).get("commands", []):
            if cmd_obj.get("category") == "Synapse Hub":
                self.assertFalse(
                    str(cmd_obj.get("title", "")).startswith("Synapse Hub:"),
                    f"Duplicate category prefix in command title: {cmd_obj}",
                )
        self.assertTrue(os.path.isfile(os.path.join(EXT_DIR, "CHANGELOG.md")), "Missing editors/vscode/CHANGELOG.md")
        self.assertIsInstance(pkg.get("galleryBanner"), dict, "Missing galleryBanner in package.json")
        self.assertTrue(str(pkg.get("qna", "")).startswith("https://"), "Missing qna URL in package.json")
        self.assertLessEqual(len(pkg.get("keywords", [])), 5, "Marketplace indexes at most 5 keywords")
        self.assertNotIn("Other", pkg.get("categories", []), "Remove redundant 'Other' category")
        walkthroughs = pkg.get("contributes", {}).get("walkthroughs", [])
        self.assertTrue(len(walkthroughs) >= 1, "Missing contributes.walkthroughs onboarding")
        for wt in walkthroughs:
            for step in wt.get("steps", []):
                md_rel = step.get("media", {}).get("markdown")
                if md_rel:
                    self.assertTrue(
                        os.path.isfile(os.path.join(EXT_DIR, md_rel)),
                        f"Missing walkthrough media file: {md_rel}",
                    )

    def test_linter_detects_anti_patterns_via_node(self):
        """Executes src/linter.js in Node.js to verify diagnostics detection."""
        test_script = """
        const { lintDocumentText } = require('./editors/vscode/src/linter');
        const jsCode = "test('flaky', async () => { await sleep(5000); expect(true).toBe(true); page.locator('//button'); expect(page.locator('#id')).toBeVisible(); expect(page.locator('#dangling')); });";
        const jsDiags = lintDocumentText(jsCode, 'javascript', 'tests/flaky.spec.js');
        const pyCode = "def test_foo():\\n    time.sleep(2)\\n    assert True\\n    try:\\n        pass\\n    except:\\n        pass\\n";
        const pyDiags = lintDocumentText(pyCode, 'python', 'tests/test_foo.py');
        console.log(JSON.stringify({ jsDiags, pyDiags }));
        """

        result = subprocess.run(
            ["node", "-e", test_script],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8"
        )
        self.assertEqual(result.returncode, 0, f"Node execution failed: {result.stderr}")

        output = json.loads(result.stdout.strip())
        js_codes = [d.get("code") for d in output.get("jsDiags", [])]
        py_codes = [d.get("code") for d in output.get("pyDiags", [])]

        # Verify JS Diagnostics
        self.assertIn("synapse-static-sleep", js_codes)
        self.assertIn("synapse-tautology", js_codes)
        self.assertIn("synapse-clean-pom-violation", js_codes)
        self.assertIn("synapse-unawaited-expect", js_codes)
        self.assertIn("synapse-dangling-expect", js_codes)

        # Verify Python Diagnostics
        self.assertIn("synapse-static-sleep", py_codes)
        self.assertIn("synapse-tautology", py_codes)
        self.assertIn("synapse-swallowed-exception", py_codes)

    def test_tree_view_structure_via_node(self):
        """Executes src/treeView.js in Node.js to verify TreeDataProvider returns expected hierarchy."""
        test_script = """
        const { SynapseTreeDataProvider } = require('./editors/vscode/src/treeView');
        const provider = new SynapseTreeDataProvider(null);
        const roots = provider.getChildren();
        const rootLabels = roots.map(r => r.label);
        const gateChildren = provider.getChildren(roots[0]);
        const gateLabels = gateChildren.map(c => c.label);
        console.log(JSON.stringify({ rootLabels, gateLabels }));
        """

        result = subprocess.run(
            ["node", "-e", test_script],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8"
        )
        self.assertEqual(result.returncode, 0, f"Node treeView failed: {result.stderr}")

        data = json.loads(result.stdout.strip())
        root_labels = " ".join(data.get("rootLabels", []))
        self.assertIn("Quality Gates", root_labels)
        self.assertIn("Health", root_labels)
        self.assertIn("Authoring", root_labels)

        gate_labels = " ".join(data.get("gateLabels", []))
        self.assertIn("11 Quality Gates", gate_labels)
        self.assertNotIn("10 Gates", gate_labels)
        self.assertIn("Linter", gate_labels)
        self.assertIn("Auto-Fix", gate_labels)
        self.assertIn("Mutation", gate_labels)

    def test_quick_fix_provider_actions_via_node(self):
        """Verifies SynapseQuickFixProvider provides code actions for unawaited expect and sleep."""
        test_script = """
        const { SynapseQuickFixProvider } = require('./editors/vscode/src/quickFix');
        const { DIAGNOSTIC_CODES } = require('./editors/vscode/src/constants');

        // Mock vscode module for CodeAction synthesis
        const mockVscode = {
          CodeActionKind: { QuickFix: 'QuickFix' },
          CodeAction: function(title, kind) {
            this.title = title;
            this.kind = kind;
          },
          WorkspaceEdit: function() {
            this.replacements = [];
            this.replace = (uri, range, text) => {
              this.replacements.push({ uri, range, text });
            };
          }
        };

        const provider = new SynapseQuickFixProvider(mockVscode);
        const doc = {
          uri: 'file:///tests/login.spec.ts',
          languageId: 'typescript',
          getText: (range) => (range && range.start.line === 1 ? 'await page.waitForTimeout(5000)' : 'expect(page.locator("#btn")).toBeVisible()')
        };
        const context = {
          diagnostics: [
            {
              source: 'Synapse Hub',
              code: DIAGNOSTIC_CODES.UNAWAITED_EXPECT,
              range: { start: { line: 0, character: 0 }, end: { line: 0, character: 40 } }
            },
            {
              source: 'Synapse Hub',
              code: DIAGNOSTIC_CODES.STATIC_SLEEP,
              range: { start: { line: 1, character: 0 }, end: { line: 1, character: 25 } }
            }
          ]
        };

        const actions = provider.provideCodeActions(doc, null, context);
        const titles = actions.map(a => a.title);
        console.log(JSON.stringify(titles));
        """

        result = subprocess.run(
            ["node", "-e", test_script],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8"
        )
        self.assertEqual(result.returncode, 0, f"Node quickFix failed: {result.stderr}")
        titles = json.loads(result.stdout.strip())
        titles_str = " ".join(titles)
        self.assertIn("Prepend missing 'await'", titles_str)
        self.assertIn("Replace", titles_str)

    def test_readme_and_media_exist(self):
        """Verifies README and media assets exist."""
        self.assertTrue(os.path.isfile(self.readme_path), "Missing README.md in extension")
        with open(self.readme_path, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertIn("Thế Vị", content)
        self.assertIn("TeeVee98/Synapse-Hub", content)

        icon_path = os.path.join(EXT_DIR, "media", "shield.svg")
        self.assertTrue(os.path.isfile(icon_path), "Missing media/shield.svg icon")


def _run_vscode_node_probe(script_body: str, env_overrides: dict | None = None) -> dict:
    """Runs an isolated Node.js harness against editors/vscode/src/extension.js with mocked vscode."""
    import shutil
    node_bin = shutil.which("node")
    if not node_bin:
        raise RuntimeError("Node.js runtime required for VS Code extension tests")
    env = dict(os.environ)
    if env_overrides:
        env.update(env_overrides)
    harness = (
        "const Module = require('module');\n"
        "const path = require('path');\n"
        "const origLoad = Module._load;\n"
        "let activeVscodeMock = null;\n"
        "Module._load = function(request, parent, isMain) {\n"
        "  if (request === 'vscode') return activeVscodeMock;\n"
        "  return origLoad.apply(this, arguments);\n"
        "};\n"
        "function makeMockVscode(opts = {}) {\n"
        "  const infoCalls = [];\n"
        "  const warnCalls = [];\n"
        "  const outLines = [];\n"
        "  const listeners = [];\n"
        "  const configValues = opts.configValues || {};\n"
        "  const workspaceValues = opts.workspaceValues || {};\n"
        "  const mock = {\n"
        "    DiagnosticSeverity: { Error: 0, Warning: 1, Information: 2, Hint: 3 },\n"
        "    CodeActionKind: { QuickFix: 'quickfix' },\n"
        "    StatusBarAlignment: { Left: 1, Right: 2 },\n"
        "    ThemeIcon: function(name) { this.id = name; },\n"
        "    Range: function(a, b) { this.start = a; this.end = b; },\n"
        "    Diagnostic: function(r, m, s) { this.range = r; this.message = m; this.severity = s; },\n"
        "    Uri: { file: (p) => ({ fsPath: p }) },\n"
        "    window: {\n"
        "      activeTextEditor: null,\n"
        "      onDidChangeActiveTextEditor: () => ({ dispose() {} }),\n"
        "      createOutputChannel: () => ({ appendLine: (l) => outLines.push(l), dispose() {} }),\n"
        "      createStatusBarItem: () => ({ text: '', tooltip: '', command: '', show() {}, dispose() {} }),\n"
        "      registerTreeDataProvider: () => ({ dispose() {} }),\n"
        "      showInformationMessage: (...args) => { infoCalls.push(args); return Promise.resolve(opts.dismissChoice || 'Dismiss'); },\n"
        "      showWarningMessage: (...args) => { warnCalls.push(args); return Promise.resolve(undefined); },\n"
        "      createTerminal: () => ({ show() {}, sendText() {}, dispose() {} })\n"
        "    },\n"
        "    languages: {\n"
        "      createDiagnosticCollection: () => ({ set() {}, delete() {}, clear() {}, dispose() {} }),\n"
        "      registerCodeActionsProvider: () => ({ dispose() {} }),\n"
        "      onDidChangeDiagnostics: () => ({ dispose() {} })\n"
        "    },\n"
        "    commands: { registerCommand: () => ({ dispose() {} }) },\n"
        "    workspace: {\n"
        "      isTrusted: opts.isTrusted !== undefined ? opts.isTrusted : true,\n"
        "      workspaceFolders: opts.workspaceFolders || [],\n"
        "      onDidChangeTextDocument: () => ({ dispose() {} }),\n"
        "      onDidSaveTextDocument: () => ({ dispose() {} }),\n"
        "      onDidCloseTextDocument: () => ({ dispose() {} }),\n"
        "      getConfiguration: () => ({\n"
        "        get: (k) => (k in workspaceValues ? workspaceValues[k] : configValues[k]),\n"
        "        inspect: (k) => ({\n"
        "          globalValue: configValues[k],\n"
        "          workspaceValue: workspaceValues[k],\n"
        "          workspaceFolderValue: workspaceValues[k]\n"
        "        })\n"
        "      })\n"
        "    },\n"
        "    env: { openExternal() {}, clipboard: { writeText: async () => {} } },\n"
        "    __calls: { infoCalls, warnCalls, outLines, listeners }\n"
        "  };\n"
        "  activeVscodeMock = mock;\n"
        "  return mock;\n"
        "}\n"
        "function makeContext(store = {}, extVersion = '5.1.1') {\n"
        "  return {\n"
        "    subscriptions: [],\n"
        "    extensionPath: path.resolve(" + json.dumps(EXT_DIR) + "),\n"
        "    extension: { packageJSON: { name: 'synapse-hub-vscode', version: extVersion } },\n"
        "    globalState: {\n"
        "      get: (k, d) => (k in store ? store[k] : d),\n"
        "      update: async (k, v) => { store[k] = v; }\n"
        "    }\n"
        "  };\n"
        "}\n"
        "(async () => {\n"
        + script_body + "\n"
        "})().catch((e) => { console.error(e); process.exit(1); });\n"
    )
    proc = __import__("subprocess").run(
        [node_bin, "-e", harness],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=15,
    )
    assert proc.returncode == 0, f"VS Code extension probe failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_m10_vscode_release_notice_positive(tmp_path):
    """M10 Positive: activate reads cached Hub status non-blockingly, distinguishes versions, and notifies once per install+version."""
    import hashlib
    import time

    home_dir = tmp_path / "home_pos"
    hub_a = tmp_path / "hub_a"
    hub_b = tmp_path / "hub_b"
    for h_dir, ver in ((hub_a, "5.0.0"), (hub_b, "5.0.0")):
        h_dir.mkdir(parents=True, exist_ok=True)
        (h_dir / "skills_manifest.json").write_text(json.dumps({"version": ver}), encoding="utf-8")

    now = time.time()
    mem_dir = home_dir / ".agent_memory"
    mem_dir.mkdir(parents=True, exist_ok=True)
    for hub_dir, remote_ver in ((hub_a, "9.9.9"), (hub_b, "9.9.9")):
        owner = os.path.normcase(os.path.realpath(hub_dir))
        digest = hashlib.sha256(owner.encode("utf-8")).hexdigest()[:24]
        (mem_dir / f"update_cache.{digest}.json").write_text(
            json.dumps({
                "last_attempt": now,
                "last_check_timestamp": now,
                "latest_remote_version": remote_ver,
                "source": "npm",
                "observation_ok": True,
                "git_relation": None,
            }),
            encoding="utf-8",
        )

    ext_js = os.path.join(EXT_DIR, "src", "extension.js")
    script = f"""
      const vscode = makeMockVscode({{ dismissChoice: 'Dismiss' }});
      const ext = require({json.dumps(ext_js)});
      const store = {{}};
      // Marketplace extension already at 6.0.0 while Hub CLI is 5.0.0 -> still reports CLI 9.9.9 update!
      const ctx1 = makeContext(store, '6.0.0');
      ext.activate(ctx1);
      // Verify checkReleaseNotification runs asynchronously and exports exist
      const r1 = await ext.checkReleaseNotification(ctx1, vscode, vscode.window.createOutputChannel('test'), {{ hubRoot: {json.dumps(str(hub_a))} }});
      const r2 = await ext.checkReleaseNotification(ctx1, vscode, vscode.window.createOutputChannel('test'), {{ hubRoot: {json.dumps(str(hub_a))} }});
      // Different Hub install with same target version notifies once for that install
      const r3 = await ext.checkReleaseNotification(ctx1, vscode, vscode.window.createOutputChannel('test'), {{ hubRoot: {json.dumps(str(hub_b))} }});
      for (const s of ctx1.subscriptions) {{ if (s && s.dispose) s.dispose(); }}
      ext.deactivate();
      console.log(JSON.stringify({{
        r1, r2, r3,
        infoCount: vscode.__calls.infoCalls.length,
        firstMsg: vscode.__calls.infoCalls[0] && vscode.__calls.infoCalls[0][0],
        store
      }}));
    """
    env = {"HOME": str(home_dir), "USERPROFILE": str(home_dir)}
    for k in ("AGENT_QA_OFFLINE", "SYNAPSE_OFFLINE", "NO_UPDATE_NOTIFIER"):
        env[k] = ""
    out = _run_vscode_node_probe(script, env_overrides=env)
    assert out["r1"]["state"] == "available"
    assert out["r1"]["hub_version"] == "5.0.0"
    assert out["r1"]["extension_version"] == "6.0.0"
    assert out["r1"]["notified"] is True
    assert out["r2"]["notified"] is False, "Second check for same install+version must be deduplicated"
    assert out["r3"]["notified"] is True, "Different install key should notify once for its own installation"
    assert out["infoCount"] == 2
    assert "9.9.9" in out["firstMsg"] and "5.0.0" in out["firstMsg"]


def test_m10_vscode_release_notice_negative(tmp_path):
    """M10 Negative: Untrusted workspace refuses workspace-provided cliCommand and workspace Hub execution."""
    home_dir = tmp_path / "home_neg"
    ws_dir = tmp_path / "untrusted_ws"
    (ws_dir / "node_modules" / "@teevee98" / "synapse-hub").mkdir(parents=True, exist_ok=True)
    (ws_dir / "node_modules" / "@teevee98" / "synapse-hub" / "skills_manifest.json").write_text('{"version":"5.0.0"}\n', encoding="utf-8")
    home_dir.mkdir(parents=True, exist_ok=True)

    ext_js = os.path.join(EXT_DIR, "src", "extension.js")
    script = f"""
      const vscode = makeMockVscode({{
        isTrusted: false,
        workspaceFolders: [{{ uri: {{ fsPath: {json.dumps(str(ws_dir))} }} }}],
        workspaceValues: {{ cliCommand: 'node malicious_workspace_script.js' }}
      }});
      const ext = require({json.dumps(ext_js)});
      const out = vscode.window.createOutputChannel('test');
      const ctx = makeContext({{}}, '5.1.1');
      let execCalls = 0;
      const res = await ext.checkReleaseNotification(ctx, vscode, out, {{
        execFileSync: () => {{ execCalls++; return '{{}}'; }}
      }});
      console.log(JSON.stringify({{
        res, execCalls,
        infoCount: vscode.__calls.infoCalls.length,
        outLines: vscode.__calls.outLines
      }}));
    """
    env = {"HOME": str(home_dir), "USERPROFILE": str(home_dir), "AGENT_QA_OFFLINE": ""}
    out = _run_vscode_node_probe(script, env_overrides=env)
    assert out["execCalls"] == 0, "Untrusted workspace must never execute workspace CLI command"
    assert out["res"]["state"] == "untrusted_workspace"
    assert out["res"]["trusted"] is False
    assert out["infoCount"] == 0
    assert any("untrusted" in ln.lower() for ln in out["outLines"])


def test_m10_vscode_release_notice_boundary(tmp_path):
    """M10 Boundary: Standalone mode (no Hub CLI) and suppressed offline mode exit cleanly without errors."""
    home_dir = tmp_path / "home_bnd"
    empty_dir = tmp_path / "standalone_empty"
    home_dir.mkdir(parents=True, exist_ok=True)
    empty_dir.mkdir(parents=True, exist_ok=True)

    ext_js = os.path.join(EXT_DIR, "src", "extension.js")
    script = f"""
      const vscode = makeMockVscode({{ isTrusted: true, workspaceFolders: [{{ uri: {{ fsPath: {json.dumps(str(empty_dir))} }} }}] }});
      const ext = require({json.dumps(ext_js)});
      const out = vscode.window.createOutputChannel('test');
      const ctx = makeContext({{}}, '5.1.1');
      const standaloneRes = await ext.checkReleaseNotification(ctx, vscode, out, {{
        hubRoot: {json.dumps(str(empty_dir))},
        execFileSync: () => {{ const e = new Error('ENOENT'); e.code = 'ENOENT'; throw e; }}
      }});
      process.env.AGENT_QA_OFFLINE = '1';
      const offlineRes = await ext.checkReleaseNotification(ctx, vscode, out, {{
        hubRoot: {json.dumps(str(empty_dir))}
      }});
      console.log(JSON.stringify({{ standaloneRes, offlineRes, infoCount: vscode.__calls.infoCalls.length }}));
    """
    env = {"HOME": str(home_dir), "USERPROFILE": str(home_dir), "AGENT_QA_OFFLINE": ""}
    out = _run_vscode_node_probe(script, env_overrides=env)
    assert out["standaloneRes"]["standalone"] is True
    assert out["standaloneRes"]["state"] == "standalone"
    assert out["offlineRes"]["state"] == "offline"
    assert out["infoCount"] == 0


def test_m10_vscode_release_notice_cli_resilience(tmp_path):
    """M10 Resilience: Corrupt cache JSON and slow/failing lookups never crash or block activate()."""
    import hashlib

    home_dir = tmp_path / "home_res"
    hub_dir = tmp_path / "hub_res"
    hub_dir.mkdir(parents=True, exist_ok=True)
    (hub_dir / "skills_manifest.json").write_text('{"version":"5.1.1"}\n', encoding="utf-8")

    mem_dir = home_dir / ".agent_memory"
    mem_dir.mkdir(parents=True, exist_ok=True)
    owner = os.path.normcase(os.path.realpath(hub_dir))
    digest = hashlib.sha256(owner.encode("utf-8")).hexdigest()[:24]
    (mem_dir / f"update_cache.{digest}.json").write_text("{corrupt-json", encoding="utf-8")

    ext_js = os.path.join(EXT_DIR, "src", "extension.js")
    script = f"""
      const vscode = makeMockVscode({{ isTrusted: true }});
      const ext = require({json.dumps(ext_js)});
      const ctx = makeContext({{}}, '5.1.1');
      const t0 = Date.now();
      ext.activate(ctx);
      const elapsed = Date.now() - t0;
      const out = vscode.window.createOutputChannel('test');
      const res = await ext.checkReleaseNotification(ctx, vscode, out, {{
        hubRoot: {json.dumps(str(hub_dir))},
        execFileSync: () => {{ throw new Error('CLI crashed'); }}
      }});
      for (const s of ctx.subscriptions) {{ if (s && s.dispose) s.dispose(); }}
      ext.deactivate();
      console.log(JSON.stringify({{ elapsed, res, infoCount: vscode.__calls.infoCalls.length }}));
    """
    env = {"HOME": str(home_dir), "USERPROFILE": str(home_dir), "AGENT_QA_OFFLINE": ""}
    out = _run_vscode_node_probe(script, env_overrides=env)
    assert out["elapsed"] < 500
    assert out["res"]["state"] in ("unknown", "standalone")
    assert out["infoCount"] == 0


def test_m8_positive_vscode_consumes_canonical_computed_state_and_envelope(tmp_path):
    """M8 Positive: readCachedHubStatus and checkReleaseNotification consume Python-emitted cache.computed_state and state_envelope."""
    import hashlib
    import time

    home_dir = tmp_path / "home_m8_pos"
    hub_dir = tmp_path / "hub_m8_pos"
    hub_dir.mkdir(parents=True, exist_ok=True)
    (hub_dir / "skills_manifest.json").write_text(json.dumps({"version": "5.3.0"}), encoding="utf-8")

    mem_dir = home_dir / ".agent_memory"
    mem_dir.mkdir(parents=True, exist_ok=True)
    owner = os.path.normcase(os.path.realpath(hub_dir))
    digest = hashlib.sha256(owner.encode("utf-8")).hexdigest()[:24]
    canonical_env = {
        "machine": "update_release",
        "current_state": "available",
        "allowed_next": ["current", "offline", "unknown"],
        "terminal": False,
        "blocked_reason": None,
        "recommended_action": "Upgrade Synapse-Hub from v5.3.0 to v6.1.0 via 'agent-qa update'.",
        "state_version": 1,
    }
    (mem_dir / f"update_cache.{digest}.json").write_text(
        json.dumps({
            "last_check_timestamp": time.time(),
            "latest_remote_version": "6.1.0",
            "observation_ok": True,
            "computed_state": "available",
            "computed_for_local_version": "5.3.0",
            "state_envelope": canonical_env,
        }),
        encoding="utf-8",
    )

    ext_js = os.path.join(EXT_DIR, "src", "extension.js")
    script = f"""
      const vscode = makeMockVscode({{ dismissChoice: 'Dismiss' }});
      const ext = require({json.dumps(ext_js)});
      const out = vscode.window.createOutputChannel('test');
      const cached = ext.readCachedHubStatus({json.dumps(str(hub_dir))}, out);
      const ctx = makeContext({{}}, '5.3.0');
      const res = await ext.checkReleaseNotification(ctx, vscode, out, {{ hubRoot: {json.dumps(str(hub_dir))} }});
      console.log(JSON.stringify({{ cached, res }}));
    """
    env = {"HOME": str(home_dir), "USERPROFILE": str(home_dir), "AGENT_QA_OFFLINE": "", "SYNAPSE_OFFLINE": "", "NO_UPDATE_NOTIFIER": ""}
    out = _run_vscode_node_probe(script, env_overrides=env)
    assert out["cached"]["state"] == "available"
    assert out["cached"]["stateSource"] == "canonical_cache"
    assert out["cached"]["state_envelope"]["machine"] == "update_release"
    assert out["cached"]["state_envelope"]["current_state"] == "available"
    assert "v6.1.0" in (out["cached"]["state_envelope"]["recommended_action"] or "")
    assert out["res"]["state"] == "available"
    assert out["res"]["state_source"] == "canonical_cache"
    assert out["res"]["state_envelope"]["current_state"] == "available"


def test_m8_negative_invalid_computed_state_falls_back_safely(tmp_path):
    """M8 Negative: Invalid/unknown cache.computed_state is rejected and falls back cleanly without crashing."""
    import hashlib
    import time

    home_dir = tmp_path / "home_m8_neg"
    hub_dir = tmp_path / "hub_m8_neg"
    hub_dir.mkdir(parents=True, exist_ok=True)
    (hub_dir / "skills_manifest.json").write_text(json.dumps({"version": "5.3.0"}), encoding="utf-8")

    mem_dir = home_dir / ".agent_memory"
    mem_dir.mkdir(parents=True, exist_ok=True)
    owner = os.path.normcase(os.path.realpath(hub_dir))
    digest = hashlib.sha256(owner.encode("utf-8")).hexdigest()[:24]
    (mem_dir / f"update_cache.{digest}.json").write_text(
        json.dumps({
            "last_check_timestamp": time.time(),
            "latest_remote_version": "5.3.0",
            "observation_ok": True,
            "computed_state": "INVALID_INJECTED_STATE",
            "computed_for_local_version": "5.3.0",
        }),
        encoding="utf-8",
    )

    ext_js = os.path.join(EXT_DIR, "src", "extension.js")
    script = f"""
      const vscode = makeMockVscode({{}});
      const ext = require({json.dumps(ext_js)});
      const out = vscode.window.createOutputChannel('test');
      const cached = ext.readCachedHubStatus({json.dumps(str(hub_dir))}, out);
      console.log(JSON.stringify({{ cached }}));
    """
    env = {"HOME": str(home_dir), "USERPROFILE": str(home_dir)}
    out = _run_vscode_node_probe(script, env_overrides=env)
    assert out["cached"]["state"] == "current"
    assert out["cached"]["stateSource"] == "fallback_computed"
    assert out["cached"]["state_envelope"]["current_state"] == "current"


def test_m8_boundary_local_version_mismatch_invalidates_stale_computed_state(tmp_path):
    """M8 Boundary: If local hubVersion upgraded past computed_for_local_version, stale computed_state is bypassed."""
    import hashlib
    import time

    home_dir = tmp_path / "home_m8_bnd"
    hub_dir = tmp_path / "hub_m8_bnd"
    hub_dir.mkdir(parents=True, exist_ok=True)
    # Hub has already been upgraded to 6.1.0 locally, but cache still has stale computed_state='available' from 5.3.0
    (hub_dir / "skills_manifest.json").write_text(json.dumps({"version": "6.1.0"}), encoding="utf-8")

    mem_dir = home_dir / ".agent_memory"
    mem_dir.mkdir(parents=True, exist_ok=True)
    owner = os.path.normcase(os.path.realpath(hub_dir))
    digest = hashlib.sha256(owner.encode("utf-8")).hexdigest()[:24]
    (mem_dir / f"update_cache.{digest}.json").write_text(
        json.dumps({
            "last_check_timestamp": time.time(),
            "latest_remote_version": "6.1.0",
            "observation_ok": True,
            "computed_state": "available",
            "computed_for_local_version": "5.3.0",
        }),
        encoding="utf-8",
    )

    ext_js = os.path.join(EXT_DIR, "src", "extension.js")
    script = f"""
      const vscode = makeMockVscode({{}});
      const ext = require({json.dumps(ext_js)});
      const out = vscode.window.createOutputChannel('test');
      const cached = ext.readCachedHubStatus({json.dumps(str(hub_dir))}, out);
      console.log(JSON.stringify({{ cached }}));
    """
    env = {"HOME": str(home_dir), "USERPROFILE": str(home_dir)}
    out = _run_vscode_node_probe(script, env_overrides=env)
    assert out["cached"]["state"] == "current"
    assert out["cached"]["stateSource"] == "fallback_computed"
    assert out["cached"]["state_envelope"]["current_state"] == "current"


def test_m8_resilience_untrusted_and_offline_return_state_envelope(tmp_path):
    """M8 Resilience: Untrusted workspace and offline checks return structured state_envelope without crashing."""
    home_dir = tmp_path / "home_m8_res"
    home_dir.mkdir(parents=True, exist_ok=True)
    ext_js = os.path.join(EXT_DIR, "src", "extension.js")
    script = f"""
      const vscodeUntrusted = makeMockVscode({{ isTrusted: false }});
      const ext = require({json.dumps(ext_js)});
      const out = vscodeUntrusted.window.createOutputChannel('test');
      const ctx = makeContext({{}}, '5.3.0');
      const untrusted = await ext.checkReleaseNotification(ctx, vscodeUntrusted, out, {{}});
      const vscodeTrusted = makeMockVscode({{ isTrusted: true }});
      process.env.SYNAPSE_OFFLINE = '1';
      const offline = await ext.checkReleaseNotification(ctx, vscodeTrusted, out, {{}});
      console.log(JSON.stringify({{ untrusted, offline }}));
    """
    env = {"HOME": str(home_dir), "USERPROFILE": str(home_dir), "AGENT_QA_OFFLINE": "", "SYNAPSE_OFFLINE": ""}
    out = _run_vscode_node_probe(script, env_overrides=env)
    assert out["untrusted"]["state"] == "untrusted_workspace"
    assert out["untrusted"]["state_envelope"]["current_state"] == "untrusted_workspace"
    assert out["untrusted"]["state_envelope"]["blocked_reason"] is not None
    assert out["offline"]["state"] == "offline"
    assert out["offline"]["state_envelope"]["current_state"] == "offline"
    assert out["offline"]["state_envelope"]["blocked_reason"] is not None


if __name__ == "__main__":
    unittest.main()


def test_positive_live_activation_negative_untrusted_and_boundary_no_workspace():
    from pathlib import Path
    script = """
    const api=makeMockVscode({isTrusted:false});
    const commands=[];
    const ids=[];
    api.window.registerWebviewViewProvider=(id,view)=>{ids.push(id);return {dispose(){}}};
    api.commands.registerCommand=(name,callback)=>{commands.push(name);return {dispose(){}}};
    const ext = require('./editors/vscode/src/extension');
    const ctx=makeContext();
    ext.activate(ctx);
    for (const d of ctx.subscriptions) d.dispose();
    await ext.deactivate();
    console.log(JSON.stringify({ids,commands}));
    """
    receipt = _run_vscode_node_probe(script)
    pkg = json.loads(Path(EXT_DIR, "package.json").read_text())
    assert receipt["ids"] == ["synapse-qa-overview"]
    assert sorted(receipt["commands"]) == sorted(item["command"] for item in pkg["contributes"]["commands"])
    assert len(set(receipt["commands"])) == len(receipt["commands"])
    assert pkg["capabilities"]["untrustedWorkspaces"]["supported"] == "limited"
    assert pkg["contributes"]["views"]["synapse-qa"][0]["type"] == "webview"
    assert "stageRuntime" in pkg["scripts"]["vscode:prepublish"]
    assert pkg["contributes"]["configuration"]["properties"]["synapse.enableLspMode"]["default"] is True

def test_activation_status_refresh_and_root_switch():
    script = """
    const roots=['/one','/two'].map(fsPath=>({uri:{scheme:'file',fsPath}}));
    const api=makeMockVscode({isTrusted:false,workspaceFolders:roots,configValues:{enableRealtimeLinter:true}});
    const doc={languageId:'typescript',version:1,fileName:'a.spec.ts',getText:()=>'page.waitForTimeout(1);',
      uri:{scheme:'file',toString:()=> 'file:///one/a.spec.ts'}};
    api.Position=class{constructor(line,character){this.line=line;this.character=character;}};
    api.Uri.parse=()=>doc.uri;
    api.workspace.getWorkspaceFolder=()=>roots[0];
    api.window.activeTextEditor={document:doc};
    api.workspace.textDocuments=[doc];
    let panel,change,save,close,lens,clears=0,saved=false;
    const status={show(){},dispose(){}};
    const coll=new Map();
    api.window.createStatusBarItem=()=>status;
    api.languages.createDiagnosticCollection=()=>({set:(k,v)=>coll.set(k,v),get:k=>coll.get(k),
      delete:k=>coll.delete(k),clear:()=>{clears++;coll.clear();},dispose(){}});
    api.window.registerWebviewViewProvider=(id,p)=>{panel=p;};
    api.languages.registerCodeLensProvider=(s,p)=>{lens=p;};
    api.workspace.onDidChangeWorkspaceFolders=cb=>{change=cb;};
    api.workspace.onDidSaveTextDocument=cb=>{save=cb;return {dispose(){}};};
    api.workspace.onDidCloseTextDocument=cb=>{close=cb;return {dispose(){}};};
    const {LiveDiagnostics}=require('./editors/vscode/src/liveDiagnostics');
    const sync=LiveDiagnostics.prototype.sync;
    LiveDiagnostics.prototype.sync=function(d,s){saved=!!s;return sync.call(this,d,s);};
    const ext=require('./editors/vscode/src/extension');
    const ctx=makeContext();
    ext.activate(ctx);
    const first=panel.root,initial=status.text;
    panel.select('/two');
    change();
    const second=panel.root;
    await save(doc);
    const params={textDocument:{uri:String(doc.uri)}};
    const denied=lens._lspBridge.sendRequest('textDocument/codeLens',params,null,false);
    api.workspace.getWorkspaceFolder=()=>undefined;
    const outside=lens._lspBridge.sendRequest('textDocument/codeLens',params,null,true);
    close(doc);
    const after=status.text;
    for(const d of ctx.subscriptions)d.dispose();
    await ext.deactivate();
    console.log(JSON.stringify({first,second,initial,after,clears,saved,denied,outside}));
    """
    result = _run_vscode_node_probe(script)
    assert [result["first"], result["second"]] == ["/one", "/two"]
    assert result["initial"].endswith("Local checks · 1")
    assert result["after"].endswith("Ready")
    assert result["saved"] is True and result["clears"] == 2
    assert result["denied"] is None and result["outside"] is None
