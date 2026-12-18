// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const root = path.resolve(__dirname, '../../..');
const out = path.resolve(process.argv[2] || path.join(__dirname, '../dist/runtime'));
const files = ['LICENSE', 'NOTICE', 'package.json', 'skills_manifest.json', ...[
  '__init__', 'core/__init__', 'core/ansi', 'core/init_config', 'core/safe_xml', 'core/policy_pack',
  'core/gates/base', 'core/gates/gate_06_credentials',
  'context/__init__', 'context/polyglot_ast_parser', 'context/pom_assertion_indexer',
  'contrib/__init__', 'contrib/openxml_guard', 'contrib/roi_history_analyzer',
  'manual/__init__', 'manual/requirement_trace', 'lint/__init__', 'lint/infer_linter',
  'lint/assertion_evidence', 'lint/lint_policy', 'lint/lint_rules', 'lint/managed_tests',
  'mcp/__init__', 'mcp/mcp_docx_server', 'mcp/qa_lsp_server'
].map(name => 'tools/' + name + '.py')];
// gates is a namespace package here. Its full initializer imports all 11 CI gates.
const allowed = new Set([...files, 'runtime.json']);
function check(dir, prefix = '') {
  for (const item of fs.readdirSync(dir, {withFileTypes: true})) {
    const key = prefix + item.name;
    if (item.isDirectory() && files.some(f => f.startsWith(key + '/'))) {
      check(path.join(dir, item.name), key + '/');
    } else if (!item.isFile() || !allowed.has(key)) throw Error('Unexpected runtime path: ' + key);
  }
}
fs.mkdirSync(out, {recursive: true});
if (fs.realpathSync(out) !== path.join(fs.realpathSync(path.dirname(out)), path.basename(out))) throw Error('Linked runtime');
check(out);
const hashes = {};
for (const file of files) {
  const from = path.join(root, file);
  const to = path.join(out, file);
  if (fs.realpathSync(from) !== fs.realpathSync(root) + path.sep + path.normalize(file)) throw Error('Linked source');
  const data = fs.readFileSync(from);
  fs.mkdirSync(path.dirname(to), {recursive: true});
  fs.writeFileSync(to, data);
  hashes[file] = crypto.createHash('sha256').update(data).digest('hex');
}
fs.writeFileSync(path.join(out, 'runtime.json'), JSON.stringify({version: require('../package.json').version, hashes}, null, 2));
