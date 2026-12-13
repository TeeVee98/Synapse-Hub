<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

<script setup lang="ts">
import { computed, ref } from 'vue'
import skillsCatalog from '../../../generated/skills-catalog.json'
import cliCatalog from '../../../generated/cli-catalog.json'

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
  const q = skillQuery.value.trim().toLowerCase()
  return skills.filter((s) => {
    const domOk = selectedDomain.value === 'ALL' || s.domain === selectedDomain.value
    if (!domOk) return false
    if (!q) return true
    return (
      s.id.toLowerCase().includes(q) ||
      s.summary.toLowerCase().includes(q) ||
      s.domain.toLowerCase().includes(q) ||
      s.stack_triggers.some((t) => t.toLowerCase().includes(q))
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
    copiedBanner.value = 'Copied!'
    setTimeout(() => {
      copiedBanner.value = ''
    }, 1500)
  } catch {
    copiedBanner.value = 'Copy manually'
  }
}

// --- Tab 3: Zero-Backend Live QA Linter & SARIF/PR Preview ---
const presets: Record<string, { label: string; file: string; code: string }> = {
  playwright: {
    label: 'Playwright (Buggy)',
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
    label: 'Pytest (Buggy)',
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
    label: 'Clean POM (Pass)',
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
}

const sampleFile = ref(presets.playwright.file)
const sampleCode = ref(presets.playwright.code)

function loadPreset(key: string) {
  const p = presets[key]
  if (p) {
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
        message: 'Static sleep detected in test automation script.',
        remediation: 'Replace static sleep with web-first assertion or explicit waitForResponse.',
      })
    }
    if (/\.(locator|waitForSelector)\s*\(\s*['"`][.#/\[]|cy\.get\s*\(/.test(trimmed)) {
      findings.push({
        ruleId: 'SYNAPSE004',
        level: 'error',
        line: lineNo,
        message: 'Clean POM violation: raw selector inside test script.',
        remediation: 'Move selector into a Page Class extending BasePage.',
      })
    }
    if (/except\s*[^:]*:\s*$/.test(trimmed)) {
      const nextLine = (lines[idx + 1] || '').trim()
      if (nextLine === 'pass') {
        findings.push({
          ruleId: 'SYNAPSE002',
          level: 'error',
          line: lineNo,
          message: 'Swallowed exception (`except: pass`) masks real AUT failures.',
          remediation: 'Propagate exception or assert the exact error condition.',
        })
      }
    }
    if (/^\s*expect\s*\(/.test(raw) && !/\bawait\s+expect\s*\(/.test(raw) && /\.toBe|\.toHave/.test(raw)) {
      findings.push({
        ruleId: 'SYNAPSE009',
        level: 'error',
        line: lineNo,
        message: 'Unawaited async Playwright expect() causes false-positive passes.',
        remediation: 'Prefix assertion with `await expect(...)`.',
      })
    }
    if (/\b(?:sk_(?:live|test)_[0-9a-zA-Z]{24,}|AKIA[0-9A-Z]{16}|ghp_[0-9a-zA-Z]{36})\b/.test(trimmed)) {
      findings.push({
        ruleId: 'SYNAPSE005',
        level: 'error',
        line: lineNo,
        message: 'Hardcoded secret or API token detected (Gate 6).',
        remediation: 'Load secrets exclusively via environment variables or CI secret fixtures.',
      })
    }
  })

  if (!hasAssertion && lines.some((l) => l.trim().length > 0)) {
    findings.push({
      ruleId: 'SYNAPSE001',
      level: 'error',
      line: 1,
      message: 'Zero assertions detected (Truth Anchor fake-pass violation).',
      remediation: 'Add at least one concrete behavioral assertion.',
    })
  }
  return findings
})

const prCommandsPreview = computed(() => {
  if (!lintFindings.value.length) {
    return '# ✅ Zero violations — all checked Synapse Hub Quality Gates passed.'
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
          tool: { driver: { name: 'Synapse-Hub-Quality-Sentinel' } },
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
        51 Skills Explorer ({{ skills.length }})
      </button>
      <button
        type="button"
        :class="['pg-tab', { active: activeTab === 'cli' }]"
        @click="activeTab = 'cli'"
      >
        14 Core CLI Builder ({{ coreCommands.length }})
      </button>
      <button
        type="button"
        :class="['pg-tab', { active: activeTab === 'linter' }]"
        @click="activeTab = 'linter'"
      >
        Live QA Linter &amp; SARIF Preview
      </button>
    </div>

    <!-- TAB 1: 51 SKILLS -->
    <div v-if="activeTab === 'skills'" class="pg-panel">
      <div class="pg-controls">
        <input
          v-model="skillQuery"
          type="search"
          class="pg-input"
          placeholder="Search 51 skills by name, stack (playwright, k6, mcp, manual, security)..."
        />
        <select v-model="selectedDomain" class="pg-select" aria-label="Filter by domain">
          <option v-for="d in domains" :key="d" :value="d">{{ d }}</option>
        </select>
      </div>
      <p class="pg-meta">Showing <strong>{{ filteredSkills.length }}</strong> of {{ skills.length }} skills</p>
      <div class="pg-grid">
        <div v-for="sk in filteredSkills" :key="sk.id" class="pg-card">
          <div class="pg-card-head">
            <a :href="`/Synapse-Hub${sk.route}`" class="pg-skill-link">{{ sk.id }}</a>
            <span class="pg-badge">{{ sk.domain }}</span>
          </div>
          <p class="pg-desc">{{ sk.summary }}</p>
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
          <option value="synapse">synapse (Homebrew / PyPI / Binary)</option>
          <option value="npx @teevee98/synapse-hub">npx @teevee98/synapse-hub (Zero-Install)</option>
        </select>
      </div>

      <p class="pg-desc">{{ activeCliEntry?.description }}</p>

      <div class="pg-toggles">
        <label v-if="selectedCmd === 'verify'"><input v-model="flagFast" type="checkbox" /> <code>--fast</code> (&lt;3s)</label>
        <label v-if="selectedCmd === 'verify'"><input v-model="flagFormatSarif" type="checkbox" /> <code>--sarif-out</code></label>
        <label v-if="selectedCmd === 'verify'"><input v-model="flagChangedOnly" type="checkbox" /> <code>--changed-only</code></label>
        <label><input v-model="flagJson" type="checkbox" /> <code>--json</code></label>
      </div>

      <div class="pg-code-row">
        <pre class="pg-pre"><code>{{ builtCommand }}</code></pre>
        <button type="button" class="pg-btn" @click="copyText(builtCommand)">
          {{ copiedBanner || 'Copy' }}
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
          class="pg-btn-secondary"
          @click="loadPreset(key)"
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
        <h4>Detected Findings ({{ lintFindings.length }})</h4>
        <div v-if="!lintFindings.length" class="pg-pass">
          All checked Synapse Hub Quality Rules passed with zero defects.
        </div>
        <ul v-else class="pg-finding-list">
          <li v-for="(f, idx) in lintFindings" :key="idx" :class="['pg-finding', f.level]">
            <strong>[{{ f.ruleId }}] Line {{ f.line }}:</strong> {{ f.message }}
            <div class="pg-fix">Fix: {{ f.remediation }}</div>
          </li>
        </ul>

        <h4>GitHub PR Inline Annotations Preview</h4>
        <pre class="pg-pre"><code>{{ prCommandsPreview }}</code></pre>

        <h4>OASIS SARIF v2.1.0 Preview</h4>
        <pre class="pg-pre"><code>{{ sarifPreview }}</code></pre>
      </div>
    </div>
  </div>
</template>

<style scoped>
.synapse-pg {
  border: 1px solid var(--vp-c-divider);
  border-radius: 12px;
  padding: 16px;
  margin-top: 16px;
  background: var(--vp-c-bg-soft);
}
.pg-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 16px;
}
.pg-tab {
  padding: 8px 14px;
  border-radius: 8px;
  border: 1px solid var(--vp-c-divider);
  background: var(--vp-c-bg);
  cursor: pointer;
  font-weight: 600;
}
.pg-tab.active {
  background: var(--vp-c-brand-1);
  color: #fff;
  border-color: var(--vp-c-brand-1);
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
  border: 1px solid var(--vp-c-divider);
  border-radius: 8px;
  padding: 8px 12px;
  background: var(--vp-c-bg);
  color: var(--vp-c-text-1);
}
.pg-input {
  flex: 1 1 260px;
}
.pg-textarea {
  width: 100%;
  font-family: var(--vp-font-family-mono);
  font-size: 13px;
  margin: 10px 0;
}
.pg-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 12px;
  max-height: 460px;
  overflow-y: auto;
}
.pg-card {
  border: 1px solid var(--vp-c-divider);
  border-radius: 10px;
  padding: 12px;
  background: var(--vp-c-bg);
}
.pg-card-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}
.pg-skill-link {
  font-weight: 700;
  font-size: 14px;
}
.pg-badge {
  font-size: 11px;
  padding: 2px 6px;
  border-radius: 6px;
  background: var(--vp-c-default-soft);
}
.pg-desc {
  font-size: 13px;
  margin: 8px 0;
  color: var(--vp-c-text-2);
}
.pg-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.pg-chip {
  font-size: 11px;
  padding: 2px 6px;
  border-radius: 999px;
  background: var(--vp-c-brand-soft);
  color: var(--vp-c-brand-1);
}
.pg-toggles {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  margin: 10px 0;
}
.pg-code-row {
  display: flex;
  gap: 10px;
  align-items: center;
}
.pg-pre {
  flex: 1;
  overflow-x: auto;
  padding: 12px;
  border-radius: 8px;
  background: var(--vp-c-bg);
  border: 1px solid var(--vp-c-divider);
  font-size: 12px;
}
.pg-btn,
.pg-btn-secondary {
  padding: 8px 14px;
  border-radius: 8px;
  cursor: pointer;
  font-weight: 600;
}
.pg-btn {
  background: var(--vp-c-brand-1);
  color: #fff;
  border: none;
}
.pg-btn-secondary {
  background: var(--vp-c-bg);
  border: 1px solid var(--vp-c-divider);
  margin-right: 8px;
}
.pg-finding-list {
  list-style: none;
  padding: 0;
}
.pg-finding {
  padding: 8px 10px;
  border-radius: 8px;
  margin-bottom: 8px;
  border-left: 4px solid var(--vp-c-danger-1);
  background: var(--vp-c-bg);
}
.pg-finding.warning {
  border-left-color: var(--vp-c-warning-1);
}
.pg-fix {
  font-size: 12px;
  color: var(--vp-c-text-2);
  margin-top: 4px;
}
.pg-pass {
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--vp-c-tip-soft);
  font-weight: 600;
}
</style>
