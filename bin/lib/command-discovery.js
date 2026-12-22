// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

'use strict';

// Load the catalog only for explicit help requests, keeping bare --help lightweight.
const { parseArgs } = require('node:util');
const { commands, discovery } = require('../../tools/core/cli_specs.json');

function fold(value) {
  return value.toLowerCase().normalize('NFD').replace(/\p{M}/gu, '').replace(/\u0111/g, 'd')
    .trim().replace(/\s+/g, ' ');
}

function rank(spec, term) {
  if (!term || spec.name === term) return 0;
  const aliases = spec.aliases || [];
  if (aliases.includes(term)) return 1;
  if (discovery.tasks[spec.name]?.includes(term)) return 2;
  const text = fold([spec.name, ...aliases, spec.summary_en, spec.summary_vi,
    spec.namespace, spec.domain_group].join(' '));
  if (text.includes(term)) return 3;
  return term.split(' ').every(word => text.includes(word)) ? 4 : -1;
}

function commandPath(row) {
  const prefix = ['core', row.name].includes(row.namespace) ? '' : row.namespace + ' ';
  return 'synapse-hub ' + prefix + row.name;
}

function render(rows, ui, details, engine) {
  const row = rows[0];
  if (!details) {
    console.log(ui.title + ' (' + rows.length + ')');
    for (const item of rows) console.log('  ' + commandPath(item) + '  [' + item.domain_group + ']  ' + item.help);
    console.log('\n' + ui.hint + ': synapse-hub help ' + row.name);
    return;
  }
  console.log(commandPath(row) + ' --help\n' + row.help);
  if (row.aliases.length) console.log(ui.aliases + ': ' + row.aliases.join(', '));
  if (row.examples.length) console.log('\n' + ui.examples + '\n  ' + row.examples.join('\n  '));
  console.log('\n' + (engine === 'native-js' ? 'Node.js' : 'Python 3.10+'));
}

function suggest(scope, term, group, ui) {
  console.log(ui.empty);
  if (group && !scope.length) {
    const groups = new Set(commands.flatMap(s => [s.namespace, s.domain_group]));
    console.log(ui.groups + ': ' + [...groups].sort().join(', '));
  }
  if (term.length < 3 || term.length > 64) return;
  const names = new Map();
  for (const spec of scope) {
    for (const key of [spec.name, ...(spec.aliases || [])]) names.set(key, spec.name);
  }
  const { suggestSubcommands } = require('./command-suggestions');
  const hits = suggestSubcommands(term, [...names.keys()]).map(key => names.get(key));
  for (const name of new Set(hits)) console.log('  synapse-hub help ' + name);
}

function start(ui, lang, machine) {
  const catalog = new Map(commands.map(s => [s.name, s]));
  const tracks = discovery.tracks.map(t => ({
    id: t.id, title: t[lang], steps: t.steps.map(([name, index]) => ({
      name, help: catalog.get(name)['summary_' + lang], example: catalog.get(name).examples[index]
    }))
  }));
  if (machine) console.log(JSON.stringify(tracks, null, 2));
  else {
    console.log(ui.preview);
    tracks.forEach((t, index) => {
      console.log('\n' + (index + 1) + '. ' + t.title);
      for (const step of t.steps) console.log('   ' + step.example);
    });
    console.log('\nsynapse-hub help verify');
  }
  return 0;
}

function run(args, summary) {
  let options;
  try {
    options = parseArgs({ args, allowPositionals: true, options: {
      search: { type: 'string', short: 's' }, group: { type: 'string', short: 'g' },
      lang: { type: 'string', short: 'l' }, json: { type: 'boolean' },
      legacy: { type: 'boolean' }, all: { type: 'boolean', short: 'a' },
      help: { type: 'boolean', short: 'h' }, start: { type: 'boolean' }
    } });
  } catch (err) {
    console.error(err.message);
    return 2;
  }
  const { values, positionals } = options;
  const lang = values.lang || (process.env.SYNAPSE_LANG === 'vi' ? 'vi' : 'en');
  const ui = lang === 'vi' ? discovery.vi : discovery.en;
  const topic = positionals.map(s => s.trim().toLowerCase());
  const group = values.group?.trim().toLowerCase();
  const search = values.search?.trim();
  if (values.help) return summary();
  if (!['vi', 'en'].includes(lang) || topic.length > 2 || topic.includes('') ||
      (values.legacy && (topic.length || search || group || values.start)) ||
      search === '' || group === '' || (topic.length && search) ||
      (values.start && (topic.length || search || group))) {
    console.log(values.json ? '[]' : ui.invalid);
    return 2;
  }
  if (values.start) return start(ui, lang, values.json);
  if (values.legacy) {
    const entries = [...commands].sort((a, b) => a.name.localeCompare(b.name)).flatMap(s =>
      [...(s.aliases || [])].sort().map(alias => ({ alias, canonical: s.name,
        namespace: s.namespace, alias_policy: s.alias_policy })));
    console.log(values.json ? JSON.stringify(entries, null, 2) :
      entries.map(r => r.alias + ' -> ' + r.canonical).join('\n'));
    return 0;
  }
  if (!topic.length && !group && !search && !values.json && !values.all) return summary();
  const term = topic.length ? topic.at(-1) : fold(search || '');
  const scope = commands.filter(s => (topic.length !== 2 || (s.namespace === topic[0] && s.tier !== 'namespace'))
    && (!group || s.namespace === group || s.domain_group === group));
  const matches = scope.map(s => ({ spec: s, score: rank(s, term) }))
    .filter(r => r.score >= 0 && (!topic.length || r.score <= 1))
    .sort((a, b) => {
      const key = s => [s.namespace, s.domain_group, s.name].join('\0');
      return a.score - b.score || (key(a.spec) < key(b.spec) ? -1 : Number(key(a.spec) > key(b.spec)));
    });
  const rows = matches.map(({ spec: s }) => ({ name: s.name, namespace: s.namespace,
    domain_group: s.domain_group, aliases: s.aliases || [], help: s['summary_' + lang], examples: s.examples }));
  if (values.json) console.log(JSON.stringify(rows, null, 2));
  else if (rows.length) render(rows, ui, topic.length, matches[0].spec.engine);
  else suggest(scope, term, group, ui);
  return topic.length && !rows.length ? 2 : 0;
}

module.exports = { run };
