<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

<script setup lang="ts">
import { computed, ref } from 'vue'
import { useData } from 'vitepress'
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
    tab_skills: 'Skills Explorer',
    tab_cli: 'Core CLI Builder',
    tab_linter: 'Live QA Linter & SARIF Preview',
    search_placeholder: `Search ${siteStats.skills_count} skills by name, stack (playwright, k6, mcp, manual, security)...`,
    domain_aria: 'Filter by domain',
    all_domains: 'ALL',
    showing_prefix: 'Showing',
    showing_of: 'of',
    showing_unit: 'skills',
    copy: 'Copy',
    copied: 'Copied!',
    copy_manual: 'Copy manually',
    runner_binary: 'synapse (Homebrew / PyPI / Binary)',
    runner_npx: 'npx @teevee98/synapse-hub (Zero-Install)',
    preset_playwright: 'Playwright (Buggy)',
    preset_pytest: 'Pytest (Buggy)',
    preset_clean: 'Clean POM (Pass)',
    detected_findings: 'Detected Findings',
    line_label: 'Line',
    pass_banner: 'All checked Synapse Hub Quality Rules passed with zero defects.',
    fix_prefix: 'Fix:',
    pr_preview_heading: 'GitHub PR Inline Annotations Preview',
    sarif_preview_heading: 'OASIS SARIF v2.1.0 Preview',
    zero_violations_comment: '# Zero violations — all checked Synapse Hub Quality Gates passed.',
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
  return isVi.value ? `/Synapse-Hub/vi${sk.route}` : `/Synapse-Hub${sk.route}`
}

function localizedRule(ruleId: string, enMessage: string, enRemediation: string): { message: string; remediation: string } {
  if (isVi.value && viLinterRules[ruleId]) {
    return viLinterRules[ruleId]
  }
  return { message: enMessage, remediation: enRemediation }
}

const activeTab = ref<'skills' | 'cli' | 'linter'>('skills')

// --- Tab 1: 51-Skill Explorer ---
const skills = skillsCatalog as SkillEntry[]
const skillQuery = ref('')
const selectedDomain = ref('ALL')

const domains = computed(() => {
  const uniq = Array.from(new Set(skills.map((s) => s.domain))).sort()
  return ['ALL', ...uniq]
})

const filteredSkills = computed(() => {
  const q = normalizeSearch(skillQuery.value.trim())
  return skills.filter((s) => {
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

// --- Tab 2: 14 Core CLI Command Builder ---
const coreCommands = (cliCatalog as { core_commands: CliEntry[] }).core_commands
const selectedCmd = ref<string>(coreCommands[2]?.name || 'verify')
const runnerPrefix = ref<'synapse' | 'npx @teevee98/synapse-hub'>('synapse')
const flagFast = ref(false)
const flagFormatSarif = ref(true)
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

const builtCommand = computed(() => {
  const parts = [runnerPrefix.value, selectedCmd.value]
  if (selectedCmd.value === 'verify') {
    if (flagFast.value) parts.push('--fast')
    if (flagFormatSarif.value) parts.push('--sarif-out reports/synapse_quality.sarif')
    if (flagChangedOnly.value) parts.push('--changed-only')
  }
  if (flagJson.value) parts.push('--json')
  return parts.join(' ')
})

async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    copiedBanner.value = ui.value.copied
    setTimeout(() => {
      copiedBanner.value = ''
    }, 1500)
  } catch {
    copiedBanner.value = ui.value.copy_manual
  }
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
    if (/\b(expect\(|assert\b|assertEquals|assertTrue)\b/.test(trimmed)) {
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
    <div class="pg-tabs" role="tablist">
      <button
        type="button"
        :class="['pg-tab', { active: activeTab === 'skills' }]"
        @click="activeTab = 'skills'"
      >
        {{ ui.tab_skills }} ({{ skills.length }})
      </button>
      <button
        type="button"
        :class="['pg-tab', { active: activeTab === 'cli' }]"
        @click="activeTab = 'cli'"
      >
        {{ ui.tab_cli }} ({{ coreCommands.length }})
      </button>
      <button
        type="button"
        :class="['pg-tab', { active: activeTab === 'linter' }]"
        @click="activeTab = 'linter'"
      >
        {{ ui.tab_linter }}
      </button>
    </div>

    <!-- TAB 1: 51 SKILLS -->
    <div v-if="activeTab === 'skills'" class="pg-panel">
      <div class="pg-controls">
        <input
          v-model="skillQuery"
          type="search"
          class="pg-input"
          :placeholder="ui.search_placeholder"
        />
        <select v-model="selectedDomain" class="pg-select" :aria-label="ui.domain_aria">
          <option v-for="d in domains" :key="d" :value="d">{{ formatDomain(d) }}</option>
        </select>
      </div>
      <p class="pg-meta">
        {{ ui.showing_prefix }} <strong>{{ filteredSkills.length }}</strong> {{ ui.showing_of }}
        {{ skills.length }} {{ ui.showing_unit }}
      </p>
      <div class="pg-grid">
        <div v-for="sk in filteredSkills" :key="sk.id" class="pg-card">
          <div class="pg-card-head">
            <a :href="skillHref(sk)" class="pg-skill-link">{{ sk.id }}</a>
            <span class="pg-badge">{{ formatDomainBadge(sk.domain) }}</span>
          </div>
          <p class="pg-desc">{{ formatSkillSummary(sk) }}</p>
          <div class="pg-chips">
            <span v-for="t in sk.stack_triggers" :key="t" class="pg-chip">{{ t }}</span>
          </div>
        </div>
      </div>
    </div>

    <!-- TAB 2: 14 CORE CLI BUILDER -->
    <div v-if="activeTab === 'cli'" class="pg-panel">
      <div class="pg-controls">
        <select v-model="selectedCmd" class="pg-select" aria-label="Core CLI Command">
          <option v-for="c in coreCommands" :key="c.name" :value="c.name">
            {{ c.name }}
          </option>
        </select>
        <select v-model="runnerPrefix" class="pg-select" aria-label="CLI Runner">
          <option value="synapse">{{ ui.runner_binary }}</option>
          <option value="npx @teevee98/synapse-hub">{{ ui.runner_npx }}</option>
        </select>
      </div>

      <p class="pg-desc">{{ activeCliDescription }}</p>

      <div class="pg-toggles">
        <label v-if="selectedCmd === 'verify'"><input v-model="flagFast" type="checkbox" /> <code>--fast</code> (&lt;3s)</label>
        <label v-if="selectedCmd === 'verify'"><input v-model="flagFormatSarif" type="checkbox" /> <code>--sarif-out</code></label>
        <label v-if="selectedCmd === 'verify'"><input v-model="flagChangedOnly" type="checkbox" /> <code>--changed-only</code></label>
        <label><input v-model="flagJson" type="checkbox" /> <code>--json</code></label>
      </div>

      <div class="pg-code-row">
        <pre class="pg-pre"><code>{{ builtCommand }}</code></pre>
        <button type="button" class="pg-btn" @click="copyText(builtCommand)">
          {{ copiedBanner || ui.copy }}
        </button>
      </div>
    </div>

    <!-- TAB 3: LIVE LINTER & SARIF/PR PREVIEW -->
    <div v-if="activeTab === 'linter'" class="pg-panel">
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
        aria-label="Test code snippet"
      />

      <div class="pg-results">
        <h4>{{ ui.detected_findings }} ({{ lintFindings.length }})</h4>
        <div v-if="!lintFindings.length" class="pg-pass">
          {{ ui.pass_banner }}
        </div>
        <ul v-else class="pg-finding-list">
          <li v-for="(f, idx) in lintFindings" :key="idx" :class="['pg-finding', f.level]">
            <strong>[{{ f.ruleId }}] {{ ui.line_label }} {{ f.line }}:</strong> {{ f.message }}
            <div class="pg-fix">{{ ui.fix_prefix }} {{ f.remediation }}</div>
          </li>
        </ul>

        <h4>{{ ui.pr_preview_heading }}</h4>
        <pre class="pg-pre"><code>{{ prCommandsPreview }}</code></pre>

        <h4>{{ ui.sarif_preview_heading }}</h4>
        <pre class="pg-pre"><code>{{ sarifPreview }}</code></pre>
      </div>
    </div>
  </div>
</template>

<style scoped>
.synapse-pg {
  border: 1px solid var(--vp-c-border);
  border-radius: 16px;
  padding: 20px;
  margin-top: 18px;
  background: var(--vp-c-bg-soft);
  box-shadow: 0 10px 30px rgba(15, 23, 42, 0.08);
}
.pg-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 18px;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--vp-c-divider);
}
.pg-tab {
  padding: 9px 16px;
  border-radius: 10px;
  border: 1px solid var(--vp-c-border);
  background: var(--vp-c-bg-elv);
  color: var(--vp-c-text-1);
  cursor: pointer;
  font-weight: 600;
  font-size: 14px;
  transition: background 0.16s ease, border-color 0.16s ease, color 0.16s ease, transform 0.14s ease;
}
.pg-tab:hover {
  border-color: var(--vp-c-brand-1);
  color: var(--vp-c-brand-1);
}
.pg-tab.active {
  background: var(--vp-c-brand-3);
  color: #ffffff;
  border-color: var(--vp-c-brand-3);
  box-shadow: 0 4px 14px rgba(0, 108, 106, 0.28);
}
.pg-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 12px;
}
.pg-input,
.pg-select,
.pg-textarea {
  border: 1px solid var(--vp-c-border);
  border-radius: 10px;
  padding: 9px 13px;
  background: var(--vp-c-bg-elv);
  color: var(--vp-c-text-1);
  font-size: 14px;
}
.pg-input:focus,
.pg-select:focus,
.pg-textarea:focus {
  outline: 2px solid var(--vp-c-brand-1);
  outline-offset: 1px;
  border-color: var(--vp-c-brand-1);
}
.pg-input {
  flex: 1 1 260px;
}
.pg-meta {
  font-size: 13px;
  color: var(--vp-c-text-2);
  margin: 0 0 12px;
}
.pg-textarea {
  width: 100%;
  font-family: var(--vp-font-family-mono);
  font-size: 13px;
  line-height: 1.5;
  margin: 12px 0;
  scrollbar-width: thin;
  scrollbar-color: var(--synapse-scroll-thumb) var(--synapse-scroll-track);
}
.pg-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 12px;
  max-height: 488px;
  overflow-y: auto;
  scrollbar-gutter: stable;
  scrollbar-width: thin;
  scrollbar-color: var(--synapse-scroll-thumb) var(--synapse-scroll-track);
  padding: 6px 8px 10px 2px;
  margin: -6px -2px 0;
}
.pg-grid::-webkit-scrollbar,
.pg-textarea::-webkit-scrollbar,
.pg-pre::-webkit-scrollbar {
  width: 9px;
  height: 9px;
}
.pg-grid::-webkit-scrollbar-track,
.pg-textarea::-webkit-scrollbar-track,
.pg-pre::-webkit-scrollbar-track {
  background: var(--synapse-scroll-track);
  border-radius: 999px;
  margin: 4px 0;
}
.pg-grid::-webkit-scrollbar-thumb,
.pg-textarea::-webkit-scrollbar-thumb,
.pg-pre::-webkit-scrollbar-thumb {
  background: var(--synapse-scroll-thumb);
  border-radius: 999px;
  border: 2px solid transparent;
  background-clip: padding-box;
  transition: background 0.18s ease;
}
.pg-grid::-webkit-scrollbar-thumb:hover,
.pg-textarea::-webkit-scrollbar-thumb:hover,
.pg-pre::-webkit-scrollbar-thumb:hover {
  background: var(--synapse-scroll-thumb-hover);
  border: 2px solid transparent;
  background-clip: padding-box;
}
.pg-grid::-webkit-scrollbar-thumb:active,
.pg-textarea::-webkit-scrollbar-thumb:active,
.pg-pre::-webkit-scrollbar-thumb:active {
  background: var(--synapse-scroll-thumb-active);
  border: 2px solid transparent;
  background-clip: padding-box;
}
.pg-grid::-webkit-scrollbar-corner,
.pg-textarea::-webkit-scrollbar-corner,
.pg-pre::-webkit-scrollbar-corner {
  background: transparent;
}
.pg-card {
  border: 1px solid var(--vp-c-border);
  border-radius: 12px;
  padding: 14px;
  background: var(--vp-c-bg-elv);
  transition: border-color 0.16s ease, transform 0.14s ease, box-shadow 0.16s ease;
}
.pg-card:hover {
  border-color: var(--vp-c-brand-1);
  transform: translateY(-2px);
  box-shadow: 0 8px 20px rgba(0, 108, 106, 0.14);
}
.pg-card-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 8px;
}
.pg-skill-link {
  font-weight: 700;
  font-size: 14px;
  color: var(--vp-c-brand-1);
  text-decoration: none;
}
.pg-skill-link:hover {
  text-decoration: underline;
}
.pg-badge {
  font-size: 11px;
  font-weight: 600;
  padding: 2px 7px;
  border-radius: 6px;
  background: var(--vp-c-bg-soft);
  border: 1px solid var(--vp-c-divider);
  color: var(--vp-c-text-2);
  white-space: nowrap;
}
.pg-desc {
  font-size: 13px;
  line-height: 1.5;
  margin: 8px 0 10px;
  color: var(--vp-c-text-2);
}
.pg-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}
.pg-chip {
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--vp-c-brand-soft);
  color: var(--vp-c-brand-1);
}
.pg-toggles {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  margin: 12px 0;
  font-size: 14px;
}
.pg-code-row {
  display: flex;
  gap: 10px;
  align-items: center;
}
.pg-pre {
  flex: 1;
  overflow-x: auto;
  scrollbar-width: thin;
  scrollbar-color: var(--synapse-scroll-thumb) var(--synapse-scroll-track);
  padding: 13px 14px;
  border-radius: 10px;
  background: var(--vp-c-bg-elv);
  border: 1px solid var(--vp-c-border);
  font-size: 12.5px;
  color: var(--vp-c-text-1);
}
.pg-preset-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.pg-btn,
.pg-btn-secondary {
  padding: 9px 15px;
  border-radius: 9px;
  cursor: pointer;
  font-weight: 600;
  font-size: 13.5px;
  transition: background 0.16s ease, border-color 0.16s ease, color 0.16s ease;
}
.pg-btn {
  background: var(--vp-c-brand-3);
  color: #ffffff;
  border: 1px solid var(--vp-c-brand-3);
}
.pg-btn:hover {
  background: var(--vp-c-brand-2);
  border-color: var(--vp-c-brand-2);
}
.pg-btn-secondary {
  background: var(--vp-c-bg-elv);
  color: var(--vp-c-text-1);
  border: 1px solid var(--vp-c-border);
}
.pg-btn-secondary:hover {
  border-color: var(--vp-c-brand-1);
  color: var(--vp-c-brand-1);
}
.pg-btn-secondary.active {
  background: var(--vp-c-brand-3);
  color: #ffffff;
  border-color: var(--vp-c-brand-3);
}
.pg-finding-list {
  list-style: none;
  padding: 0;
  margin: 10px 0 16px;
}
.pg-finding {
  padding: 10px 12px;
  border-radius: 10px;
  margin-bottom: 8px;
  border: 1px solid var(--vp-c-divider);
  border-left: 4px solid var(--vp-c-danger-1);
  background: var(--vp-c-bg-elv);
  color: var(--vp-c-text-1);
}
.pg-finding.warning {
  border-left-color: var(--vp-c-warning-1);
}
.pg-fix {
  font-size: 12.5px;
  color: var(--vp-c-text-2);
  margin-top: 4px;
}
.pg-pass {
  padding: 12px 14px;
  border-radius: 10px;
  border: 1px solid var(--vp-c-tip-2);
  background: var(--vp-c-tip-soft);
  color: var(--vp-c-text-1);
  font-weight: 600;
  margin-bottom: 14px;
}
</style>
