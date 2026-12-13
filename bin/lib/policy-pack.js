// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
'use strict';

const fs = require('fs');
const path = require('path');
const {createHash} = require('crypto');
const {isDeepStrictEqual} = require('util');

const gates = ('gate_1_bom_check gate_2_path_portability gate_3_clean_pom gate_4_ai_docs_lint ' +
  'gate_5_cleanup_blacklist gate_6_credential_security gate_7_infer_linter gate_8_micro_mutator ' +
  'gate_9_skill_collision gate_10_performance_sla gate_11_token_reduction').split(' ');
const hash = input => createHash('sha256').update(input).digest('hex');
const object = x => x !== null && typeof x === 'object' && !Array.isArray(x);
const keys = (x, allowed) => object(x) && Object.keys(x).every(k => allowed.includes(k));
function check(condition) {
  if (!condition) throw new Error('Invalid or weakened policy');
}

// JSON.parse validates grammar but silently overwrites duplicate object members.
function parse(raw) {
  const text = new TextDecoder('utf-8', {fatal: true, ignoreBOM: true}).decode(raw);
  const value = JSON.parse(text, (_, v) => {
    check(typeof v !== 'number' || Number.isFinite(v));
    return v;
  });
  const stack = [];
  for (const [token] of text.matchAll(/"(?:[^"\\]|\\.)*"\s*:?|[{}]/g)) {
    if (token === '{') stack.push(new Set());
    else if (token === '}') stack.pop();
    else if (token.endsWith(':')) {
      const key = JSON.parse(token.slice(0, -1));
      check(!stack.at(-1).has(key));
      stack.at(-1).add(key);
    }
  }
  check(object(value));
  return value;
}

function load(root, file, pin) {
  const layers = [];
  const seen = new Set();
  root = fs.realpathSync(root);
  while (true) {
    file = fs.realpathSync(file);
    const relative = path.relative(root, file);
    check(!path.isAbsolute(relative) && relative.split(path.sep)[0] !== '..');
    check(!seen.has(file) && seen.size <= 4);
    seen.add(file);
    const stat = fs.statSync(file);
    check(stat.isFile() && stat.size <= 262144);
    const raw = fs.readFileSync(file);
    check(raw.length <= 262144);
    const data = parse(raw);
    layers.unshift({data, digest:hash(raw)});
    if (!Object.hasOwn(data, 'extends')) break;
    const ref = data.extends;
    check(typeof ref === 'string' && ref.trim() && !/[:\\\0]/.test(ref) &&
      !ref.startsWith('/') && !ref.split('/').includes('..'));
    file = path.resolve(path.dirname(file), ref);
  }
  check(layers.length > 1);
  const digest = hash(layers.slice(0, -1).map(x => x.digest).join('\n'));
  check(pin === undefined || pin === digest);
  let lint;
  let floor;
  const flags = new Map();
  for (const [i, {data}] of layers.entries()) {
    const parent = i < layers.length - 1;
    const version = parent ? data.pack_version : data.version;
    check(typeof version === 'string' && version.trim());
    if (parent) check(keys(data, ['pack_version','extends','infer_linter','quality_gates']));
    else if (pin !== undefined) check(!('test_cmd' in data || 'mode' in data));
    const {quality_gates: q = {}} = data;
    check(keys(q, ['mutation_min_score','gates']));
    if ('mutation_min_score' in q) {
      const score = q.mutation_min_score;
      check(typeof score === 'number' && score >= (floor ?? 80) && score <= 100);
      floor = score;
    }
    const {gates: toggles = {}} = q;
    check(keys(toggles, gates));
    for (const [key, enabled] of Object.entries(toggles)) {
      check(enabled === true);
      flags.set(key, enabled);
    }
    if ('infer_linter' in data) {
      const rules = data.infer_linter;
      check(keys(rules, ['enabled','strict','format','exclude_paths','disabled_rules',
        'custom_assertion_patterns','ignore_rules','overrides']));
      check(typeof rules.enabled === 'boolean' && (!('strict' in rules) || typeof rules.strict === 'boolean'));
      check(!('format' in rules) || ['text','json','junit'].includes(rules.format));
      if (lint || !parent) check(isDeepStrictEqual(lint, rules));
      lint = rules;
    }
  }
  check(floor !== undefined && gates.slice(0,-1).every(k => flags.has(k)));
  return {config:{infer_linter:lint || {}}, receipt:{digest, floor, verified:pin !== undefined,
    version:layers.at(-2).data.pack_version}};
}

module.exports = {load};
