// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Run after generating website data and installing the locked docs dependencies.
// node tests/report/docs_playground.cjs [path-to-component]
const assert = require('node:assert/strict')
const { test } = require('node:test')
const { readFileSync } = require('node:fs')
const { createRequire } = require('node:module')
const path = require('node:path')
const { pathToFileURL } = require('node:url')
const source = path.resolve(__dirname, '../../website/.vitepress/theme/components/InteractivePlayground.vue')
const fromSite = createRequire(source)
const { parse, compileScript } = fromSite('vue/compiler-sfc')
const { ref, effectScope, nextTick } = fromSite('vue')
const vi = fromSite('../../../i18n/vi.json')
const skills = fromSite('../../../generated/skills-catalog.json')

// Compile the actual setup block. Only the host locale and site base need stand-ins.
async function mountSetup() {
  const lang = ref('vi-VN')
  const { descriptor, errors } = parse(readFileSync(process.argv[2] || source, 'utf8'), { filename: source })
  assert.deepEqual(errors, [])
  const { content } = compileScript(descriptor, { id: 'lookup' })
  const { transformWithEsbuild } = await import(pathToFileURL(fromSite.resolve('vite/package.json').replace('package.json', 'dist/node/index.js')))
  const { code } = await transformWithEsbuild(content, 'lookup.ts', { format: 'cjs' })
  const compiled = { exports: {} }
  const load = id => id === 'vitepress'
    ? { useData: () => ({ lang }), withBase: url => '/Synapse-Hub' + url }
    : fromSite(id)
  new Function('module', 'require', code)(compiled, load)
  const scope = effectScope()
  const vm = scope.run(() => compiled.exports.default.setup({}, { expose() {} }))
  return { vm, lang, scope }
}

test('localized catalog, filters, command flags and scanner examples', async t => {
  const { vm, lang, scope } = await mountSetup()
  t.after(() => scope.stop())
  const first = skills[0]
  assert.equal(vm.filteredSkills.value.length, skills.length)
  assert.equal(vm.formatDomain(first.domain), vi.domains[first.domain])
  assert.equal(vm.formatDomainBadge(first.domain), vi.domain_short[first.domain])
  assert.equal(vm.formatSkillSummary(first), vi.skill_summaries[first.id])
  assert.equal(vm.skillHref(first), '/Synapse-Hub/vi' + first.route)
  for (const term of [first.id, first.domain, first.summary, vi.skill_summaries[first.id],
    vi.domains[first.domain], ...first.stack_triggers]) {
    vm.skillQuery.value = term
    assert.ok(vm.filteredSkills.value.some(skill => skill.id === first.id), term)
  }
  vm.skillQuery.value = 'no_such_skill_for_this_query'
  assert.equal(vm.filteredSkills.value.length, 0)
  vm.resetFilters()
  vm.selectedDomain.value = first.domain
  assert.deepEqual(vm.filteredSkills.value.map(s => s.id), skills.filter(s => s.domain === first.domain).map(s => s.id))
  vm.resetFilters()
  assert.equal(vm.filteredSkills.value.length, skills.length)
  assert.equal(vm.builtCommand.value, 'npx @teevee98/synapse-hub verify')
  vm.flagFast.value = vm.flagFormatSarif.value = vm.flagJson.value = vm.flagChangedOnly.value = true
  assert.equal(vm.builtCommand.value, 'npx @teevee98/synapse-hub verify --fast --sarif-out reports/synapse_quality.sarif --changed-only --format json')
  vm.selectedCmd.value = 'new'
  assert.equal(vm.builtCommand.value, 'npx @teevee98/synapse-hub new my-qa-suite --template playwright --profile starter')
  vm.selectedCmd.value = 'roi'
  assert.equal(vm.builtCommand.value, 'npx @teevee98/synapse-hub roi . --json')
  vm.loadPreset('clean')
  assert.deepEqual(vm.lintFindings.value, [])
  vm.loadPreset('playwright')
  assert.deepEqual(vm.lintFindings.value.map(f => f.ruleId), ['SYNAPSE004', 'SYNAPSE003', 'SYNAPSE009'])
  assert.equal(vm.lintFindings.value[0].message, vi.linter_rules.SYNAPSE004.message)
  lang.value = 'en-US'
  await nextTick()
  assert.equal(vm.skillHref(first), '/Synapse-Hub' + first.route)
  assert.match(vm.lintFindings.value[0].message, /raw selector/)
  vm.sampleCode.value = 'def test_something():\n    run()'
  assert.equal(vm.lintFindings.value[0].ruleId, 'SYNAPSE001')
  assert.equal(JSON.parse(vm.sarifPreview.value).runs[0].results[0].ruleId, 'SYNAPSE001')
})

test('shared command roundtrip, invalid input and storage boundaries', async t => {
  const { vm, scope } = await mountSetup()
  t.after(() => scope.stop())
  const id = skills[0].id
  vm.restoreState(null)
  vm.restoreState({ tab: 'invalid', query: {}, domain: 'unknown', limit: -1 })
  assert.equal(vm.activeTab.value, 'skills')
  assert.equal(vm.skillQuery.value, '')
  assert.equal(vm.selectedDomain.value, 'ALL')
  assert.equal(vm.limit.value, 6)
  vm.restoreState({ query: 'test', limit: 12, domain: skills[0].domain })
  await nextTick()
  assert.equal(vm.limit.value, 12)
  assert.equal(vm.selectedDomain.value, skills[0].domain)
  assert.equal(vm.skillQuery.value, 'test')
  vm.resetFilters()
  vm.toggleSaved(id)
  vm.collection.value = 'saved'
  assert.deepEqual(vm.filteredSkills.value.map(s => s.id), [id])
  vm.toggleSaved(id)
  assert.equal(vm.filteredSkills.value.length, 0)
  vm.remember(id)
  vm.remember(skills[1].id)
  vm.remember(id)
  vm.collection.value = 'recent'
  assert.deepEqual(vm.filteredSkills.value.map(s => s.id), [id, skills[1].id])
  vm.readCommand(new URLSearchParams('cmd=verify%3Brm&runner=constructor&flags=oops'))
  assert.equal(vm.builtCommand.value, 'npx @teevee98/synapse-hub verify')
  vm.readCommand(new URLSearchParams('cmd=verify&runner=command&flags=fast,json,changed,sarif,extra'))
  const expected = 'synapse-hub verify --fast --sarif-out reports/synapse_quality.sarif --changed-only --format json'
  assert.equal(vm.builtCommand.value, expected)
  const url = new URL(vm.shareUrl('https://example.org/Synapse-Hub/vi/?secret=hidden#old'))
  assert.equal(url.pathname, '/Synapse-Hub/vi/')
  assert.equal(url.hash, '#interactive-playground')
  assert.equal(url.searchParams.has('secret'), false)
  vm.readCommand(new URLSearchParams('cmd=doctor&flags=fast,changed,sarif'))
  assert.equal(vm.builtCommand.value, 'npx @teevee98/synapse-hub doctor')
  vm.readCommand(url.searchParams)
  assert.equal(vm.builtCommand.value, expected)
  assert.equal(vm.activeTab.value, 'cli')
})
