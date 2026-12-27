<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

<script setup lang="ts">
import { computed, ref, watch, onMounted, onScopeDispose } from 'vue'
import { useData, withBase } from 'vitepress'
import icons from '../../../../assets/design/icons.json'
import skillsCatalog from '../../../generated/skills-catalog.json'
import cliCatalog from '../../../generated/cli-catalog.json'
import siteStats from '../../../generated/site-stats.json'
import viI18n from '../../../i18n/vi.json'

interface SkillEntry {
  id: string
  domain: string
  version: string
  path: string
  stack_triggers: string[]
  summary: string
  route: string
}

interface CliEntry {
  name: string
  tier: string
  command: string
  npx_command: string
  description: string
  flags: string[]
}

interface LintFinding {
  ruleId: string
  level: 'error' | 'warning'
  line: number
  message: string
  remediation: string
}

const { lang } = useData()
const isVi = computed(() => lang.value.toLowerCase().startsWith('vi'))

const ui = computed(() => {
  if (isVi.value) {
    return viI18n.playground
  }
  return {
    all: 'All', saved: 'Favorites', recent: 'Recent', share: 'Share link',
    preview: 'Preview', close: 'Close', open_skill: 'Full guide', related: 'Related skills',
    save: 'Add to favorites', unsave: 'Remove from favorites',
    no_saved: 'Pin a skill to keep it here.', no_recent: 'Open a skill to see it here.',
    storage_warning: 'Browser storage is unavailable. Changes may not be saved.',
    tab_skills: 'Skills',
    tab_cli: 'CLI builder',
    tab_linter: 'Scan code',
    search_placeholder: `Search ${siteStats.skills_count} skills by name, stack (playwright, k6, mcp, manual, security)...`,
    empty_code: 'Paste test code or choose a sample to start.',
    empty_results: 'No skills match your filters.',
    reset_filters: 'Clear filters',
    show_more: 'Show more',
    code_label: 'Test code',
    runner_label: 'Command runner',
    cmd_label: 'CLI command',
    tools_label: 'Lookup tools',
    scanner_note: 'This preview checks a subset of rules in your browser. Your code stays on this device.',
    domain_aria: 'Filter by domain',
    all_domains: 'All domains',
    showing_prefix: 'Showing',
    showing_of: 'of',
    showing_unit: 'skills',
    copy: 'Copy',
    copied: 'Copied!',
    copy_manual: 'Copy manually',
    runner_binary: 'synapse-hub (installed)',
    runner_npx: 'npx @teevee98/synapse-hub (Zero-Install)',
    preset_playwright: 'Playwright (Buggy)',
    preset_pytest: 'Pytest (Buggy)',
    preset_clean: 'Clean POM example',
    detected_findings: 'Detected Findings',
    line_label: 'Line',
    pass_banner: 'No matches for the sample rules. Run verify to check your project.',
    fix_prefix: 'Fix:',
    pr_preview_heading: 'GitHub PR Inline Annotations Preview',
    sarif_preview_heading: 'OASIS SARIF v2.1.0 Preview',
    zero_violations_comment: '# No matches for the sample rules.',
  }
})

const viCliDescriptions = viI18n.catalogs.cli_descriptions as Record<string, string>
const viDomains = viI18n.domains as Record<string, string>
const viDomainShort = viI18n.domain_short as Record<string, string>
const viSkillSummaries = viI18n.skill_summaries as Record<string, string>
const viLinterRules = viI18n.linter_rules as Record<string, { message: string; remediation: string }>

function normalizeSearch(text: string): string {
  return text
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/đ/g, 'd')
}

function formatDomain(dom: string): string {
  if (dom === 'ALL') return ui.value.all_domains
  return isVi.value ? viDomains[dom] || dom : dom
}

function formatDomainBadge(dom: string): string {
  return isVi.value ? viDomainShort[dom] || dom : dom
}

function formatSkillSummary(sk: SkillEntry): string {
  return isVi.value ? viSkillSummaries[sk.id] || sk.summary : sk.summary
}

function skillHref(sk: SkillEntry): string {
  return withBase(isVi.value ? `/vi${sk.route}` : sk.route)
}

function localizedRule(ruleId: string, enMessage: string, enRemediation: string): { message: string; remediation: string } {
  if (isVi.value && viLinterRules[ruleId]) {
    return viLinterRules[ruleId]
  }
  return { message: enMessage, remediation: enRemediation }
}

const activeTab = ref<'skills' | 'cli' | 'linter'>('skills')

// --- Tab 1: Skill Explorer ---
const skills = skillsCatalog as SkillEntry[]
const skillQuery = ref('')
const selectedDomain = ref('ALL')

const pageSize = 6
const limit = ref(pageSize)


function resetFilters() {
  collection.value = 'all'
  skillQuery.value = ''
  selectedDomain.value = 'ALL'
}

const domains = computed(() => {
  const uniq = Array.from(new Set(skills.map((s) => s.domain))).sort()
  return ['ALL', ...uniq]
})

const filteredSkills = computed(() => {
  const q = normalizeSearch(skillQuery.value.trim())
  const ids = collection.value === 'saved' ? saved.value : recent.value
  const items = collection.value === 'all' ? skills : ids.flatMap(id => skills.filter(s => s.id === id))
  return items.filter((s) => {
    const domOk = selectedDomain.value === 'ALL' || s.domain === selectedDomain.value
    if (!domOk) return false
    if (!q) return true
    const viSummary = viSkillSummaries[s.id] || ''
    const viDom = viDomains[s.domain] || ''
    return (
      normalizeSearch(s.id).includes(q) ||
      normalizeSearch(s.summary).includes(q) ||
      normalizeSearch(viSummary).includes(q) ||
      normalizeSearch(s.domain).includes(q) ||
      normalizeSearch(viDom).includes(q) ||
      s.stack_triggers.some((t) => normalizeSearch(t).includes(q))
    )
  })
})

// --- Tab 2: Core CLI Command Builder ---
const coreCommands = (cliCatalog as { core_commands: CliEntry[] }).core_commands
const selectedCmd = ref('verify')
const runner = ref<'command' | 'npx_command'>('npx_command')
const flagFast = ref(false)
const flagFormatSarif = ref(false)
const flagJson = ref(false)
const flagChangedOnly = ref(false)
const copiedBanner = ref('')

const activeCliEntry = computed(
  () => coreCommands.find((c) => c.name === selectedCmd.value) || coreCommands[0]
)

const activeCliDescription = computed(() => {
  const entry = activeCliEntry.value
  if (!entry) return ''
  if (isVi.value && viCliDescriptions[entry.name]) {
    return viCliDescriptions[entry.name].replace(
      '{gates_count}',
      String(siteStats.quality_gates_count)
    )
  }
  return entry.description
})

// Supply required arguments instead of copying an incomplete command.
const examples: Record<string, string> = {
  lint: './tests', fix: './tests --dry-run', qa: 'run tests',
  mutate: './tests --min-score 80', distill: '--file build.log', analyze: '.',
  'export-excel': '-o cases.xlsx', 'scaffold-tc': 'docs/TEST_CASES.md --out tests/e2e/',
  lsp: '--check-health', new: 'my-qa-suite --template playwright --profile starter',
  roi: '.',
}
const jsonOption = computed(() => {
  if (['verify', 'lint'].includes(selectedCmd.value)) return '--format json'
  return activeCliEntry.value?.flags.includes('--json') ? '--json' : ''
})
const builtCommand = computed(() => {
  const entry = activeCliEntry.value
  if (!entry) return ''
  const parts = [entry[runner.value]]
  if (examples[entry.name]) parts.push(examples[entry.name])
  if (selectedCmd.value === 'verify') {
    if (flagFast.value) parts.push('--fast')
    if (flagFormatSarif.value) parts.push('--sarif-out reports/synapse_quality.sarif')
    if (flagChangedOnly.value) parts.push('--changed-only')
  }
  if (flagJson.value && jsonOption.value) parts.push(jsonOption.value)
  return parts.join(' ')
})

const domainIcons = ['computer', 'cases', 'plug', 'performance', 'shield', 'refresh', 'data', 'review', 'github', 'network', 'agent'] as const
function domainIcon(domain: string) {
  return icons[domainIcons[Number(domain.slice(0, 2)) - 1] || 'skills']
}

const stateKey = 'synapse.docs.lookup.v1'
const savedKey = 'synapse.docs.saved.v1'
const recentKey = 'synapse.docs.recent.v1'
const collection = ref<'all' | 'saved' | 'recent'>('all')
const saved = ref<string[]>([])
const recent = ref<string[]>([])
const preview = ref<SkillEntry>()
const drawer = ref<HTMLDialogElement>()
const shareBanner = ref('')
const manualUrl = ref('')
const storageUnavailable = ref(false)

function readIds(key: string): string[] {
  try {
    const data = JSON.parse(localStorage.getItem(key) || '[]')
    return Array.isArray(data) ? skills.map(s => s.id).filter(id => data.includes(id))
      .sort((a, b) => data.indexOf(a) - data.indexOf(b)) : []
  } catch {
    storageUnavailable.value = true
    return []
  }
}

function storeIds(key: string, ids: string[]) {
  if (typeof window === 'undefined') return
  try {
    localStorage.setItem(key, JSON.stringify(ids))
  } catch {
    storageUnavailable.value = true
  }
}

function toggleSaved(id: string) {
  saved.value = saved.value.includes(id) ? saved.value.filter(item => item !== id) : [id, ...saved.value]
  storeIds(savedKey, saved.value)
}

function remember(id: string) {
  recent.value = [id, ...recent.value.filter(item => item !== id)].slice(0, 12)
  storeIds(recentKey, recent.value)
}

function showSkill(skill: SkillEntry) {
  preview.value = skill
  remember(skill.id)
  if (drawer.value?.open) drawer.value.scrollTo(0, 0)
  else drawer.value?.showModal()
}

function commandParams() {
  const flags = []
  if (selectedCmd.value === 'verify') {
    if (flagFast.value) flags.push('fast')
    if (flagFormatSarif.value) flags.push('sarif')
    if (flagChangedOnly.value) flags.push('changed')
  }
  if (flagJson.value && jsonOption.value) flags.push('json')
  const params = new URLSearchParams({ cmd: selectedCmd.value, runner: runner.value })
  if (flags.length) params.set('flags', flags.join(','))
  return params
}

function shareUrl(href: string) {
  const url = new URL(href)
  url.search = ''
  url.search = commandParams().toString()
  url.hash = 'interactive-playground'
  return url.href
}

function readCommand(params: URLSearchParams) {
  const cmd = params.get('cmd')
  if (!cmd || !coreCommands.some(entry => entry.name === cmd)) return
  selectedCmd.value = cmd
  runner.value = params.get('runner') === 'command' ? 'command' : 'npx_command'
  const flags = params.get('flags')?.split(',') || []
  flagFast.value = cmd === 'verify' && flags.includes('fast')
  flagFormatSarif.value = cmd === 'verify' && flags.includes('sarif')
  flagChangedOnly.value = cmd === 'verify' && flags.includes('changed')
  flagJson.value = !!jsonOption.value && flags.includes('json')
  activeTab.value = 'cli'
}

function restoreState(data: Record<string, unknown> | null) {
  if (!data || typeof data !== 'object') return
  if (typeof data.command === 'string') readCommand(new URLSearchParams(data.command))
  activeTab.value = data.tab === 'cli' || data.tab === 'linter' ? data.tab : 'skills'
  collection.value = data.collection === 'saved' || data.collection === 'recent' ? data.collection : 'all'
  skillQuery.value = typeof data.query === 'string' ? data.query : ''
  selectedDomain.value = typeof data.domain === 'string' && domains.value.includes(data.domain) ? data.domain : 'ALL'
  if (typeof data.limit === 'number' && Number.isInteger(data.limit) && data.limit >= pageSize)
    limit.value = Math.min(data.limit, skills.length)
}

function selectCommand(event: Event) {
  readCommand(new URLSearchParams((event as CustomEvent<string>).detail))
}

if (typeof window !== 'undefined') {
  onMounted(() => {
    saved.value = readIds(savedKey)
    recent.value = readIds(recentKey).slice(0, 12)
    try {
      restoreState(JSON.parse(sessionStorage.getItem(stateKey) || 'null'))
    } catch {
      storageUnavailable.value = true
    }
    const url = new URL(location.href)
    if (url.searchParams.has('cmd')) {
      readCommand(url.searchParams)
      for (const key of ['cmd', 'runner', 'flags']) url.searchParams.delete(key)
      history.replaceState(history.state, '', url.href)
    }
    window.addEventListener('synapse:command', selectCommand)
  })
  onScopeDispose(() => window.removeEventListener('synapse:command', selectCommand))
  watch([activeTab, skillQuery, selectedDomain, limit, collection, builtCommand], () => {
    try {
      sessionStorage.setItem(stateKey, JSON.stringify({
        tab: activeTab.value, query: skillQuery.value, domain: selectedDomain.value,
        limit: limit.value, collection: collection.value, command: commandParams().toString(),
      }))
    } catch {
      storageUnavailable.value = true
    }
  })
}

watch([skillQuery, selectedDomain, collection], () => { limit.value = pageSize }, { flush: 'sync' })
const related = computed(() => skills.filter(skill => skill.id !== preview.value?.id &&
  (skill.domain === preview.value?.domain || skill.stack_triggers.some(t => preview.value?.stack_triggers.includes(t))))
  .slice(0, 3))

let timer: ReturnType<typeof setTimeout> | undefined
function resetCopy() {
  copiedBanner.value = shareBanner.value = manualUrl.value = ''
}
watch(builtCommand, resetCopy)
onScopeDispose(() => clearTimeout(timer))

async function copyText(text: string, share = false) {
  clearTimeout(timer)
  resetCopy()
  const banner = share ? shareBanner : copiedBanner
  try {
    await navigator.clipboard.writeText(text)
    banner.value = ui.value.copied
    timer = setTimeout(resetCopy, 1800)
  } catch {
    banner.value = ui.value.copy_manual
    if (share) manualUrl.value = text
  }
}

function copyLink() {
  copyText(shareUrl(location.href), true)
}

// --- Tab 3: Zero-Backend Live QA Linter & SARIF/PR Preview ---
const presets = computed<Record<string, { label: string; file: string; code: string }>>(() => ({
  playwright: {
    label: ui.value.preset_playwright,
    file: 'tests/checkout.spec.ts',
    code: [
      "import { test, expect } from '@playwright/test';",
      '',
      "test('checkout happy path', async ({ page }) => {",
      "  await page.locator('#pay-now-btn').click();",
      '  await page.waitForTimeout(3000);',
      "  expect(page.getByText('Order Confirmed')).toBeVisible();",
      '});',
    ].join('\n'),
  },
  pytest: {
    label: ui.value.preset_pytest,
    file: 'tests/test_billing.py',
    code: [
      'import time',
      '',
      'def test_charge_invoice():',
      '    token = "' + 'sk_live_' + '0'.repeat(24) + '"',
      '    time.sleep(2)',
      '    try:',
      '        charge_api(token)',
      '    except Exception:',
      '        pass',
    ].join('\n'),
  },
  clean: {
    label: ui.value.preset_clean,
    file: 'tests/checkout_clean.spec.ts',
    code: [
      "import { test, expect } from '@playwright/test';",
      "import { CheckoutPage } from '../pages/CheckoutPage';",
      '',
      "test('checkout clean POM', async ({ page }) => {",
      '  const checkout = new CheckoutPage(page);',
      '  await checkout.submitOrder();',
      '  await expect(checkout.confirmationBanner).toBeVisible();',
      '});',
    ].join('\n'),
  },
}))

const activePresetKey = ref<string>('playwright')
const sampleFile = ref(presets.value.playwright.file)
const sampleCode = ref(presets.value.playwright.code)

function loadPreset(key: string) {
  const p = presets.value[key]
  if (p) {
    activePresetKey.value = key
    sampleFile.value = p.file
    sampleCode.value = p.code
  }
}

const lintFindings = computed<LintFinding[]>(() => {
  const lines = sampleCode.value.split('\n')
  const findings: LintFinding[] = []
  let hasAssertion = false

  lines.forEach((raw, idx) => {
    const lineNo = idx + 1
    const trimmed = raw.trim()
    if (/\b(?:expect\s*\(|assert\b|assertEquals\b|assertTrue\b)/.test(trimmed)) {
      hasAssertion = true
    }
    if (/\b(waitForTimeout|time\.sleep|Thread\.sleep)\s*\(/.test(trimmed)) {
      findings.push({
        ruleId: 'SYNAPSE003',
        level: 'warning',
        line: lineNo,
        ...localizedRule(
          'SYNAPSE003',
          'Static sleep detected in test automation script.',
          'Replace static sleep with web-first assertion or explicit waitForResponse.'
        ),
      })
    }
    if (/\.(locator|waitForSelector)\s*\(\s*['"`][.#/\[]|cy\.get\s*\(/.test(trimmed)) {
      findings.push({
        ruleId: 'SYNAPSE004',
        level: 'error',
        line: lineNo,
        ...localizedRule(
          'SYNAPSE004',
          'Clean POM violation: raw selector inside test script.',
          'Move selector into a Page Class extending BasePage.'
        ),
      })
    }
    if (/except\s*[^:]*:\s*$/.test(trimmed)) {
      const nextLine = (lines[idx + 1] || '').trim()
      if (nextLine === 'pass') {
        findings.push({
          ruleId: 'SYNAPSE002',
          level: 'error',
          line: lineNo,
          ...localizedRule(
            'SYNAPSE002',
            'Swallowed exception (`except: pass`) masks real AUT failures.',
            'Propagate exception or assert the exact error condition.'
          ),
        })
      }
    }
    if (/^\s*expect\s*\(/.test(raw) && !/\bawait\s+expect\s*\(/.test(raw) && /\.toBe|\.toHave/.test(raw)) {
      findings.push({
        ruleId: 'SYNAPSE009',
        level: 'error',
        line: lineNo,
        ...localizedRule(
          'SYNAPSE009',
          'Unawaited async Playwright expect() causes false-positive passes.',
          'Prefix assertion with `await expect(...)`.'
        ),
      })
    }
    if (/\b(?:sk_(?:live|test)_[0-9a-zA-Z]{24,}|AKIA[0-9A-Z]{16}|ghp_[0-9A-Z]{36})\b/i.test(trimmed)) {
      findings.push({
        ruleId: 'SYNAPSE005',
        level: 'error',
        line: lineNo,
        ...localizedRule(
          'SYNAPSE005',
          'Hardcoded secret or API token detected (Gate 6).',
          'Load secrets exclusively via environment variables or CI secret fixtures.'
        ),
      })
    }
  })

  if (!hasAssertion && lines.some((l) => l.trim().length > 0)) {
    findings.push({
      ruleId: 'SYNAPSE001',
      level: 'error',
      line: 1,
      ...localizedRule(
        'SYNAPSE001',
        'Zero assertions detected (Truth Anchor fake-pass violation).',
        'Add at least one concrete behavioral assertion.'
      ),
    })
  }
  return findings
})

const prCommandsPreview = computed(() => {
  if (!lintFindings.value.length) {
    return ui.value.zero_violations_comment
  }
  return lintFindings.value
    .map(
      (f) =>
        `::${f.level} file=${sampleFile.value},line=${f.line},title=Synapse Hub [${f.ruleId}]::${f.message}`
    )
    .join('\n')
})

const sarifPreview = computed(() =>
  JSON.stringify(
    {
      version: '2.1.0',
      runs: [
        {
          tool: {
            driver: {
              name: 'Synapse-Hub-Quality-Sentinel',
              semanticVersion: siteStats.version,
            },
          },
          results: lintFindings.value.map((f) => ({
            ruleId: f.ruleId,
            level: f.level,
            message: { text: f.message },
            locations: [
              {
                physicalLocation: {
                  artifactLocation: { uri: sampleFile.value },
                  region: { startLine: f.line },
                },
              },
            ],
          })),
        },
      ],
    },
    null,
    2
  )
)
</script>

<template>
  <div class="synapse-pg">
    <div class="pg-tabs" role="group" :aria-label="ui.tools_label">
      <button
        type="button"
        :class="['pg-tab', { active: activeTab === 'skills' }]"
        :aria-pressed="activeTab === 'skills'"
        @click="activeTab = 'skills'"
      >
        {{ ui.tab_skills }} ({{ skills.length }})
      </button>
      <button
        type="button"
        :class="['pg-tab', { active: activeTab === 'cli' }]"
        :aria-pressed="activeTab === 'cli'"
        @click="activeTab = 'cli'"
      >
        {{ ui.tab_cli }} ({{ coreCommands.length }})
      </button>
      <button
        type="button"
        :class="['pg-tab', { active: activeTab === 'linter' }]"
        :aria-pressed="activeTab === 'linter'"
        @click="activeTab = 'linter'"
      >
        {{ ui.tab_linter }}
      </button>
    </div>

    <!-- TAB 1: SKILLS -->
    <div v-if="activeTab === 'skills'" class="pg-panel">
      <div class="pg-controls">
        <input
          v-model="skillQuery"
          type="search"
          class="pg-input"
          :aria-label="ui.search_placeholder"
          :placeholder="ui.search_placeholder"
        />
        <select v-model="selectedDomain" class="pg-select" :aria-label="ui.domain_aria">
          <option v-for="d in domains" :key="d" :value="d">{{ formatDomain(d) }}</option>
        </select>
      </div>
      <div class="pg-library">
        <div class="pg-filters">
          <button v-for="key in (['all', 'saved', 'recent'] as const)" :key="key" type="button"
            :aria-pressed="collection === key" @click="collection = key">{{ ui[key] }}</button>
        </div>
        <span class="pg-meta" role="status">
          {{ ui.showing_prefix }} <strong>{{ Math.min(limit, filteredSkills.length) }}</strong> {{ ui.showing_of }}
          {{ filteredSkills.length }} {{ ui.showing_unit }}
        </span>
      </div>
      <p v-if="storageUnavailable" class="pg-meta">{{ ui.storage_warning }}</p>
      <div v-if="!filteredSkills.length" class="pg-empty">
        {{ collection === 'saved' && !saved.length ? ui.no_saved : collection === 'recent' && !recent.length ? ui.no_recent : ui.empty_results }}
        <button class="pg-btn-secondary" type="button" @click="resetFilters">{{ ui.reset_filters }}</button>
      </div>
      <div v-else class="pg-grid">
        <div v-for="sk in filteredSkills.slice(0, limit)" :key="sk.id" class="pg-card">
          <div class="pg-card-head">
            <span class="pg-badge"><svg data-hub-icon="domain" viewBox="0 0 24 24" aria-hidden="true"><path :d="domainIcon(sk.domain)"/></svg>{{ formatDomainBadge(sk.domain) }}</span>
            <button type="button" class="pg-pin" :aria-label="ui.saved + ' · ' + sk.id"
              :aria-pressed="saved.includes(sk.id)" :title="ui.saved" @click="toggleSaved(sk.id)">
              <svg data-hub-icon="favorite" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v17l-6-4-6 4z"/></svg>
            </button>
          </div>
          <a :href="skillHref(sk)" class="pg-skill-link">{{ sk.id }}</a>
          <p class="pg-desc">{{ formatSkillSummary(sk) }}</p>
          <div class="pg-chips">
            <span v-for="t in sk.stack_triggers" :key="t" class="pg-chip">{{ t }}</span>
          </div>
          <button type="button" class="pg-preview" @click="showSkill(sk)">{{ ui.preview }}
            <svg data-hub-icon="right" viewBox="0 0 24 24" aria-hidden="true"><path :d="icons.right"/></svg>
          </button>
        </div>
      </div>
      <dialog ref="drawer" class="pg-drawer" aria-labelledby="pg-title" @click.self="drawer?.close()">
        <div v-if="preview" class="pg-detail">
          <div class="pg-card-head">
            <span class="pg-badge">{{ formatDomain(preview.domain) }}</span>
            <button type="button" class="pg-pin" :aria-label="ui.close" @click="drawer?.close()">
              <svg data-hub-icon="close" viewBox="0 0 24 24" aria-hidden="true"><path :d="icons.close"/></svg>
            </button>
          </div>
          <h3 id="pg-title">{{ preview.id }}</h3>
          <span class="pg-meta">v{{ preview.version }}</span>
          <p>{{ formatSkillSummary(preview) }}</p>
          <div class="pg-chips"><span v-for="tag in preview.stack_triggers" :key="tag" class="pg-chip">{{ tag }}</span></div>
          <a class="pg-btn" :href="skillHref(preview)" @click="drawer?.close()">{{ ui.open_skill }}</a>
          <button type="button" class="pg-btn-secondary" :aria-pressed="saved.includes(preview.id)"
            @click="toggleSaved(preview.id)">{{ saved.includes(preview.id) ? ui.unsave : ui.save }}</button>
          <h4 v-if="related.length">{{ ui.related }}</h4>
          <button v-for="other in related" :key="other.id" type="button" class="pg-preview"
            @click="showSkill(other)">{{ other.id }}</button>
        </div>
      </dialog>
      <button v-if="limit < filteredSkills.length" class="pg-btn-secondary pg-more" type="button"
        @click="limit += pageSize">{{ ui.show_more }}</button>
    </div>

    <!-- TAB 2: CORE CLI BUILDER -->
    <div v-if="activeTab === 'cli'" class="pg-panel">
      <div class="pg-controls">
        <select v-model="selectedCmd" class="pg-select" :aria-label="ui.cmd_label">
          <option v-for="c in coreCommands" :key="c.name" :value="c.name">
            {{ c.name }}
          </option>
        </select>
        <select v-model="runner" class="pg-select" :aria-label="ui.runner_label">
          <option value="command">{{ ui.runner_binary }}</option>
          <option value="npx_command">{{ ui.runner_npx }}</option>
        </select>
      </div>

      <p class="pg-desc">{{ activeCliDescription }}</p>

      <div class="pg-toggles">
        <label v-if="selectedCmd === 'verify'"><input v-model="flagFast" type="checkbox" /> <code>--fast</code></label>
        <label v-if="selectedCmd === 'verify'"><input v-model="flagFormatSarif" type="checkbox" /> <code>--sarif-out</code></label>
        <label v-if="selectedCmd === 'verify'"><input v-model="flagChangedOnly" type="checkbox" /> <code>--changed-only</code></label>
        <label v-if="jsonOption"><input v-model="flagJson" type="checkbox" /> <code>{{ jsonOption }}</code></label>
      </div>

      <div class="pg-code-row">
        <pre class="pg-pre"><code>{{ builtCommand }}</code></pre>
        <button type="button" class="pg-btn" :class="{ confirmed: copiedBanner === ui.copied }" aria-live="polite" :disabled="!builtCommand" @click="copyText(builtCommand)">
          {{ copiedBanner || ui.copy }}
        </button>
        <button type="button" class="pg-btn-secondary" :class="{ confirmed: shareBanner === ui.copied }"
          aria-live="polite" @click="copyLink">{{ shareBanner || ui.share }}</button>
        <input v-if="manualUrl" readonly class="pg-input" :aria-label="ui.share" :value="manualUrl"
          @focus="($event.target as HTMLInputElement).select()" />
      </div>
    </div>

    <!-- TAB 3: LIVE LINTER & SARIF/PR PREVIEW -->
    <div v-if="activeTab === 'linter'" class="pg-panel">
      <p class="pg-desc">{{ ui.scanner_note }}</p>
      <div class="pg-preset-row">
        <button
          v-for="(preset, key) in presets"
          :key="key"
          type="button"
          :class="['pg-btn-secondary', { active: activePresetKey === key }]"
          @click="loadPreset(String(key))"
        >
          {{ preset.label }}
        </button>
      </div>

      <textarea
        v-model="sampleCode"
        rows="9"
        class="pg-textarea"
        spellcheck="false"
        :aria-label="ui.code_label"
        @input="activePresetKey = ''"
      />

      <div class="pg-results">
        <p v-if="sampleCode.trim()" role="status">{{ ui.detected_findings }} ({{ lintFindings.length }})</p>
        <div v-if="!sampleCode.trim()" role="status" class="pg-empty">{{ ui.empty_code }}</div>
        <div v-else-if="!lintFindings.length" class="pg-pass">
          {{ ui.pass_banner }}
        </div>
        <ul v-else class="pg-finding-list">
          <li v-for="(f, idx) in lintFindings" :key="idx" :class="['pg-finding', f.level]">
            <strong>[{{ f.ruleId }}] {{ ui.line_label }} {{ f.line }}:</strong> {{ f.message }}
            <div class="pg-fix">{{ ui.fix_prefix }} {{ f.remediation }}</div>
          </li>
        </ul>

        <details v-if="sampleCode.trim()"><summary>{{ ui.pr_preview_heading }}</summary>
        <pre class="pg-pre"><code>{{ prCommandsPreview }}</code></pre>

        </details>
        <details v-if="sampleCode.trim()"><summary>{{ ui.sarif_preview_heading }}</summary>
        <pre class="pg-pre"><code>{{ sarifPreview }}</code></pre>
        </details>
      </div>
    </div>
  </div>
</template>

<style scoped>
.synapse-pg {
  background: var(--hub-panel);
  border: 1px solid var(--hub-line);
  border-radius: var(--hub-radius);
  font-size: 14px;
}
.pg-tabs, .pg-controls, .pg-code-row, .pg-preset-row, .pg-toggles, .pg-empty {
  display: flex;
  flex-wrap: wrap;
  gap: var(--hub-gap);
  align-items: center;
}
.pg-tabs { padding-inline: 20px; border-bottom: 1px solid var(--hub-line); }
.pg-tab { padding: 14px 10px; font-weight: 600; color: var(--hub-muted); border-bottom: 2px solid transparent; }
.pg-tab.active { color: var(--hub-brand); border-bottom-color: currentColor; }
.pg-panel { padding: 20px; }
.pg-input, .pg-select, .pg-textarea, .pg-pre {
  max-width: 100%;
  min-width: 0;
  background: var(--hub-bg);
  border: 1px solid var(--hub-line);
  border-radius: var(--hub-control);
  color: var(--hub-text);
  padding: 10px 12px;
}
.pg-input { flex: 1 1 240px; }
.pg-input::placeholder { color: var(--hub-muted); }
.pg-select { appearance: auto; cursor: pointer; }
.pg-textarea, .pg-pre { width: 100%; font: 13px/1.7 var(--hub-mono); margin: 14px 0; overflow: auto; }
.pg-textarea { resize: vertical; }
.pg-code-row .pg-pre { flex: 1 1 280px; white-space: pre-wrap; overflow-wrap: anywhere; }
.pg-pre code { font: inherit; color: var(--hub-code); padding: 0; background: none; }
.pg-meta, .pg-fix, .pg-desc { color: var(--hub-muted); font-size: 14px; line-height: 1.6; }
.pg-grid { display: grid; grid-template-columns: repeat(auto-fit,minmax(min(100%, 290px),1fr)); gap: var(--hub-gap); }
.pg-card {
  position: relative;
  padding: 16px;
  background: var(--hub-bg);
  border: 1px solid var(--hub-line);
  border-radius: var(--hub-radius);
  overflow-wrap: anywhere;
}
.pg-card:hover, .pg-card:focus-within, .pg-btn-secondary:hover { border-color: var(--hub-brand); }
.pg-card-head { display: flex; align-items: center; justify-content: space-between; gap: 6px; }
.pg-card .pg-skill-link { font-weight: 600; text-decoration: none; }

.pg-badge { font-size: 12px; color: var(--hub-muted); }
.pg-card .pg-desc { margin: 8px 0; }
.pg-chips { display: flex; flex-wrap: wrap; gap: 5px; }
.pg-chip { background: var(--vp-c-bg-soft); font: 12px/1.5 var(--hub-mono); color: var(--hub-code); padding: 2px 6px; border-radius: 4px; }
.pg-toggles label { cursor: pointer; display: flex; align-items: center; gap: 6px; min-height: 40px; }
.pg-toggles input { accent-color: var(--hub-brand); }
.pg-btn, .pg-btn-secondary {
  padding: 9px 14px;
  border: 1px solid var(--hub-line);
  border-radius: var(--hub-control);
  font-weight: 600;
}
.pg-btn, .pg-btn-secondary.active { color: var(--hub-on-brand); background: var(--hub-brand); border-color: var(--hub-brand); }
.pg-btn:hover { background: var(--vp-c-brand-2); }
.pg-more { display: block; margin: 18px auto 0; }
.pg-results .pg-finding-list { list-style: none; padding: 0; }
.pg-finding, .pg-pass { padding: 12px; border-radius: var(--hub-control); background: var(--hub-fail-bg); }
.pg-finding strong { color: var(--hub-fail); }
.pg-finding.warning { background: var(--hub-warn-bg); }
.pg-finding.warning strong { color: var(--hub-warn); }
.pg-pass { background: var(--vp-c-brand-soft); }
.pg-results summary { cursor: pointer; color: var(--hub-brand); font-weight: 600; padding: 10px 0; }
@media (max-width: 600px) {
  .pg-panel { padding: 12px; }
  .pg-tabs { padding: 0 6px; gap: 0; justify-content: space-around; }
  .pg-tab { font-size: 13px; padding: 12px 3px; }
  .pg-select { width: 100%; }
  .pg-input, .pg-select, .pg-textarea { font-size: 16px; }
}
.pg-library, .pg-filters, .pg-badge, .pg-preview, .pg-pin {
  display: flex; align-items: center; gap: 7px;
}
.pg-library { justify-content: space-between; flex-wrap: wrap; margin: 16px 0; }
.pg-filters { gap: 3px; }
.pg-filters button { padding: 6px 10px; border-radius: 7px; font-size: 13px; font-weight: 600; color: var(--hub-muted); }
.pg-filters button:hover, .pg-filters button[aria-pressed=true], .pg-pin[aria-pressed=true], .pg-pin:hover {
  color: var(--hub-brand); background: var(--vp-c-brand-soft);
}
.pg-pin { color: var(--hub-muted); border-radius: 8px; width: 34px; height: 34px; justify-content: center; font-size: 16px; }
.pg-pin[aria-pressed=true] svg { fill: currentColor; }
.pg-badge svg { color: var(--hub-active); font-size: 15px; }
.pg-card { display: flex; flex-direction: column; padding-top: 10px; }
.pg-card:is(:hover,:focus-within) {
  border-color: transparent;
  background: linear-gradient(var(--hub-bg),var(--hub-bg)) padding-box,
    linear-gradient(125deg,var(--hub-brand),var(--hub-active),var(--hub-ai)) border-box;
}
.pg-card .pg-skill-link { margin-top: 5px; align-self: start; }
.pg-preview { color: var(--hub-active); font-weight: 550; padding: 12px 0 0; margin-top: auto; align-self: start; text-align: left; }
.pg-preview:hover { color: var(--hub-brand); }
.pg-drawer {
  border-radius: var(--hub-radius) 0 0 var(--hub-radius);
  margin: 0 0 0 auto; width: min(450px,100%); max-width: 100%; height: 100%; max-height: 100%;
  background: var(--hub-panel); color: var(--hub-text); padding: 0; border: 0; border-left: 1px solid var(--hub-line);
}
.pg-detail { min-height: 100%; padding: 24px; overflow-wrap: anywhere; }
.pg-detail h3 { margin-top: 24px; }
.pg-detail .pg-btn { display: inline-block; margin: 25px 8px 10px 0; color: var(--hub-on-brand); text-decoration: none; }
.pg-detail h4 { margin: 18px 0 4px; border-top: 1px solid var(--hub-line); padding-top: 18px; }
.pg-code-row .pg-btn-secondary { font-size: 14px; }
@media (prefers-reduced-motion: no-preference) {
  .pg-drawer {
    transform: translateX(100%);
    transition: transform .24s ease, display .24s allow-discrete, overlay .24s allow-discrete;
  }
  .pg-drawer[open] { transform: translateX(0); }
  @starting-style { .pg-drawer[open] { transform: translateX(100%); } }
  .pg-preview svg { transition: transform .2s; }
  .pg-preview:hover svg { transform: translateX(3px); }
}
</style>
