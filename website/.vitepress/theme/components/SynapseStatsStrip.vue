<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useData, withBase } from 'vitepress'
import viI18n from '../../../i18n/vi.json'
import siteStats from '../../../generated/site-stats.json'

interface StatCard {
  id: string
  target: number
  suffix?: string
  label: string
  sub: string
  link: string
  accent: 'cyan' | 'indigo' | 'emerald' | 'violet'
}

const { lang } = useData()
const isVi = computed(() => lang.value.toLowerCase().startsWith('vi'))

const liveTargets = {
  skills: Number(siteStats.skills_count) || 0,
  cli: Number(siteStats.core_cli_count) || 0,
  gates: Number(siteStats.quality_gates_count) || 0,
  adrs: Number(siteStats.adr_count) || 0,
}

const domainsCount = Number(siteStats.domains_count) || 0
const viSkillsSub = String(viI18n.home_stats.skills_sub || '').replace(
  '{domains_count}',
  String(domainsCount)
)

const sectionAria = computed(() =>
  isVi.value ? viI18n.home_stats.aria_label : 'Synapse Hub key metrics'
)

const stats = computed<StatCard[]>(() => {
  const prefix = isVi.value ? '/vi' : ''
  if (isVi.value) {
    return [
      {
        id: 'skills',
        target: liveTargets.skills,
        label: viI18n.home_stats.skills_label,
        sub: viSkillsSub,
        link: `${prefix}/skills/`,
        accent: 'cyan',
      },
      {
        id: 'cli',
        target: liveTargets.cli,
        label: viI18n.home_stats.cli_label,
        sub: viI18n.home_stats.cli_sub,
        link: `${prefix}/cli/`,
        accent: 'indigo',
      },
      {
        id: 'gates',
        target: liveTargets.gates,
        label: viI18n.home_stats.gates_label,
        sub: viI18n.home_stats.gates_sub,
        link: `${prefix}/guide/quality-gates`,
        accent: 'emerald',
      },
      {
        id: 'adrs',
        target: liveTargets.adrs,
        label: viI18n.home_stats.adrs_label,
        sub: viI18n.home_stats.adrs_sub,
        link: `${prefix}/adr/`,
        accent: 'violet',
      },
    ]
  }
  return [
    {
      id: 'skills',
      target: liveTargets.skills,
      label: 'Modular QA Skills',
      sub: `${domainsCount} enterprise QA domains`,
      link: '/skills/',
      accent: 'cyan',
    },
    {
      id: 'cli',
      target: liveTargets.cli,
      label: 'Core CLI Commands',
      sub: 'Homebrew · PyPI · Docker · NPX',
      link: '/cli/',
      accent: 'indigo',
    },
    {
      id: 'gates',
      target: liveTargets.gates,
      label: 'DoD Quality Gates',
      sub: 'Zero fake-pass & Mutation >= 80%',
      link: '/guide/quality-gates',
      accent: 'emerald',
    },
    {
      id: 'adrs',
      target: liveTargets.adrs,
      label: 'Architecture ADRs',
      sub: 'Transparent engineering rulings',
      link: '/adr/',
      accent: 'violet',
    },
  ]
})

// Initialize to target values for SSR & reduced-motion friendliness
const displayed = ref<Record<string, number>>({ ...liveTargets })

const stripRef = ref<HTMLElement | null>(null)
let observer: IntersectionObserver | null = null
let rafId: number | null = null

function runCountUp() {
  const duration = 950
  const start = performance.now()
  const targets = { ...liveTargets }

  function frame(now: number) {
    const t = Math.min(1, (now - start) / duration)
    // Cubic ease-out
    const eased = 1 - Math.pow(1 - t, 3)
    displayed.value = {
      skills: Math.max(1, Math.round(targets.skills * eased)),
      cli: Math.max(1, Math.round(targets.cli * eased)),
      gates: Math.max(1, Math.round(targets.gates * eased)),
      adrs: Math.max(1, Math.round(targets.adrs * eased)),
    }
    if (t < 1) {
      rafId = window.requestAnimationFrame(frame)
    } else {
      displayed.value = { ...targets }
      rafId = null
    }
  }

  rafId = window.requestAnimationFrame(frame)
}

onMounted(() => {
  if (typeof window === 'undefined') return
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
  const el = stripRef.value
  if (!el || typeof IntersectionObserver === 'undefined') return

  let triggered = false
  observer = new IntersectionObserver(
    (entries) => {
      if (triggered) return
      if (entries[0]?.isIntersecting) {
        triggered = true
        observer?.disconnect()
        runCountUp()
      }
    },
    { threshold: 0.2 }
  )
  observer.observe(el)
})

onBeforeUnmount(() => {
  observer?.disconnect()
  if (rafId !== null) window.cancelAnimationFrame(rafId)
})
</script>

<template>
  <section ref="stripRef" class="synapse-stats-wrap" :aria-label="sectionAria">
    <div class="synapse-stats-grid">
      <a
        v-for="item in stats"
        :key="item.id"
        :href="withBase(item.link)"
        class="synapse-stat-card synapse-reveal"
        :data-accent="item.accent"
      >
        <div class="synapse-stat-head">
          <span class="synapse-stat-dot" />
          <span class="synapse-stat-value">{{ displayed[item.id] ?? item.target }}{{ item.suffix || '' }}</span>
        </div>
        <div class="synapse-stat-label">{{ item.label }}</div>
        <div class="synapse-stat-sub">{{ item.sub }}</div>
      </a>
    </div>
  </section>
</template>
