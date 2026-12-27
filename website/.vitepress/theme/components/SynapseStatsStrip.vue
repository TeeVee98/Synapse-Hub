<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

<script setup lang="ts">
import { computed } from 'vue'
import { useData, withBase } from 'vitepress'
import icons from '../../../../assets/design/icons.json'
import vi from '../../../i18n/vi.json'
import stats from '../../../generated/site-stats.json'

const { lang } = useData()
const isVi = computed(() => lang.value.startsWith('vi'))
const labels = computed(() => isVi.value ? vi.home_stats : {
  aria_label: 'Documentation index', skills_label: 'QA skills', cli_label: 'CLI commands',
  gates_label: 'Quality gates', adrs_label: 'Architecture decisions',
})
const metrics = computed(() => [
  { target: stats.skills_count, label: labels.value.skills_label, link: '/skills/', icon: icons.skills },
  { target: stats.core_cli_count, label: labels.value.cli_label, link: '/cli/', icon: icons.terminal },
  { target: stats.quality_gates_count, label: labels.value.gates_label, link: '/guide/quality-gates', icon: icons.shield },
  { target: stats.adr_count, label: labels.value.adrs_label, link: '/adr/', icon: icons.network },
])
</script>

<template>
  <nav class="metrics" :aria-label="labels.aria_label">
    <a v-for="item in metrics" :key="item.link" :href="withBase((isVi ? '/vi' : '') + item.link)">
      <svg viewBox="0 0 24 24" aria-hidden="true" data-hub-icon><path :d="item.icon" /></svg>
      <strong>{{ item.target }}</strong>
      <span>{{ item.label }}</span>
    </a>
  </nav>
</template>

<style scoped>
.metrics {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: var(--hub-gap);
  margin: auto;
  width: var(--docs-width);
}
a {
  --accent: var(--hub-brand);
  display: grid;
  grid-template-columns: auto 1fr;
  align-items: center;
  column-gap: 16px;
  padding: 18px 22px;
  background: var(--hub-panel);
  border: 1px solid var(--hub-line);
  border-radius: var(--hub-radius);
}
a:nth-child(2) { --accent: var(--hub-active); }
a:nth-child(3) { --accent: var(--hub-pass); }
a:nth-child(4) { --accent: var(--hub-ai); }
a:hover { border-color: var(--accent); }
svg[data-hub-icon] {
  grid-row: span 2;
  width: 44px;
  height: 44px;
  padding: 10px;
  color: var(--accent);
  background: color-mix(in srgb, var(--accent) 11%, transparent);
  border-radius: 12px;
}
strong { font-size: 27px; line-height: 1.2; letter-spacing: -.04em; }
span { font-size: 14px; line-height: 1.5; color: var(--hub-muted); }
@media (prefers-reduced-motion: no-preference) {
  a { transition: border-color var(--hub-speed); }
}
@media (max-width: 1000px) {
  a { padding: 15px 12px; column-gap: 10px; }
}
@media (max-width: 800px) {
  .metrics { grid-template-columns: 1fr 1fr; }
}
@media (max-width: 500px) {
  svg[data-hub-icon] { grid-row: auto; width: 28px; height: 28px; padding: 5px; border-radius: 7px; }
  strong { font-size: 22px; }
  span { grid-column: span 2; font-size: 13px; margin-top: 6px; }
}
</style>
