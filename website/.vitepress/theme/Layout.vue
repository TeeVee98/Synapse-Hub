<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, provide, watch } from 'vue'
import DefaultTheme from 'vitepress/theme'
import { useData, withBase } from 'vitepress'
import HubTools from './components/HubTools.vue'
import vi from '../../i18n/vi.json'
import SynapseHeroBackdrop from './components/SynapseHeroBackdrop.vue'
import SynapseStatsStrip from './components/SynapseStatsStrip.vue'
import ReadingProgressBar from './components/ReadingProgressBar.vue'
import stats from '../../generated/site-stats.json'

const { Layout } = DefaultTheme
const { lang, page, isDark, frontmatter, theme } = useData()
const isVi = computed(() => lang.value.startsWith('vi'))
const home = computed(() => isVi.value ? '/vi/' : '/')
const section = computed(() => {
  const key = page.value.relativePath.replace(/^vi\//, '').split('/')[0]
  return theme.value.nav?.find((entry: { link?: string }) => entry.link?.startsWith(home.value + key + '/'))
})

provide('toggle-appearance', () => {
  const toggle = () => {
    isDark.value = !isDark.value
    return nextTick()
  }
  if (!document.startViewTransition || !canAnimate()) {
    return toggle()
  }
  document.startViewTransition(toggle)
})

let observer: IntersectionObserver | undefined

function observeHome() {
  observer?.disconnect()
  const home = document.querySelector('.VPHome')
  if (!home || !window.IntersectionObserver) return

  // Content stays readable before hydration and without animation support.
  observer = new IntersectionObserver((entries, current) => {
    for (const { target, isIntersecting } of entries) {
      if (!isIntersecting) continue
      current.unobserve(target)
      target.classList.add('in-view')
    }
  })
  const sections = '.neural-field, .start-panel, .synapse-guide-card, .synapse-pg'
  home.querySelectorAll(sections).forEach(el => observer?.observe(el))
}

function syncVisibility() {
  document.documentElement.toggleAttribute('data-motion-paused', document.hidden)
}

function canAnimate() {
  return !document.hidden && window.matchMedia('(prefers-reduced-motion: no-preference)').matches
}

let pageMotion: Animation | undefined

function enterPage() {
  observeHome()
  pageMotion?.cancel()
  if (!canAnimate()) return
  const content = document.querySelector('.VPDoc .content-container, .VPHome, .VPPage')
  // Keep anchor offsets stable while VitePress measures the destination.
  pageMotion = content?.animate?.(
    [{ opacity: .12, transform: location.hash ? 'none' : 'translateY(18px)' },
     { opacity: 1, transform: 'none' }],
    { id: 'hub-page', duration: 320, easing: 'cubic-bezier(.22,1,.36,1)' }
  )
}

function prepareNavigation(event: MouseEvent) {
  if (!(event.target instanceof Element) || event.button !== 0 || event.ctrlKey ||
      event.metaKey || event.shiftKey || event.altKey || !canAnimate()) return

  const link = event.target.closest<HTMLAnchorElement>('a[href]:not([target],[download])')
  if (link) {
    // VitePress sets the hash in window capture and scrolls on the next frame.
    if (link.hash && link.href === location.href) {
      const root = document.documentElement
      root.classList.add('hub-anchor')
      requestAnimationFrame(() => root.classList.remove('hub-anchor'))
    }
    return
  }

  // Measure before Vue or VitePress replaces the selected panel.
  const tab = event.target.closest('.pg-tab, .vp-code-group .tabs input')
  const row = tab?.parentElement
  const group = row?.parentElement
  if (!tab || !row || !group) return
  const code = tab.matches('input')
  const choices = Array.from(row.querySelectorAll(code ? 'label' : '.pg-tab'))
  const panels = code ? Array.from(group.querySelectorAll(':scope > .blocks > *')) : choices
  const from = panels.findIndex(item => item.classList.contains('active'))
  const to = choices.findIndex(item => item === (code ? tab.nextElementSibling : tab))
  if (from === to || from < 0 || to < 0) return
  const oldRect = choices[from].getBoundingClientRect()
  const newRect = choices[to].getBoundingClientRect()
  if (!newRect.width) return
  const sameRow = Math.abs(oldRect.top - newRect.top) < 2
  group.style.setProperty('--panel-offset', from < to ? '18px' : '-18px')
  row.style.setProperty('--bar-offset', sameRow ? `${oldRect.left - newRect.left}px` : '0px')
  row.style.setProperty('--bar-scale', sameRow ? String(oldRect.width / newRect.width) : '0')
}

onMounted(() => {
  syncVisibility()
  document.addEventListener('visibilitychange', syncVisibility)
  document.addEventListener('click', prepareNavigation, true)
  observeHome()
})
watch(() => page.value.relativePath, enterPage, { flush: 'post' })
onBeforeUnmount(() => {
  pageMotion?.cancel()
  observer?.disconnect()
  document.removeEventListener('click', prepareNavigation, true)
  document.removeEventListener('visibilitychange', syncVisibility)
  document.documentElement.removeAttribute('data-motion-paused')
})
</script>

<template>
  <Layout>
    <template #layout-top>
      <ReadingProgressBar />
      <HubTools />
    </template>
    <template #doc-before>
      <nav class="hub-crumbs" :aria-label="isVi ? vi.docs_tools.home : 'Breadcrumb'">
        <a :href="withBase(home)">{{ isVi ? vi.docs_tools.home : 'Home' }}</a>
        <template v-if="section"><span>/</span><a :href="withBase(section.link)">{{ section.text }}</a></template>
        <span v-if="frontmatter.readMinutes" class="read-time">{{ frontmatter.readMinutes }} {{ isVi ? vi.docs_tools.minutes : 'min read' }}</span>
      </nav>
    </template>
    <template #home-hero-info-before>
      <div class="edition">
        {{ lang.startsWith('vi') ? 'Tài liệu' : 'Documentation' }}
        <span>v{{ stats.version }}</span>
      </div>
    </template>
    <template #home-hero-image><SynapseHeroBackdrop /></template>
    <template #home-features-before><SynapseStatsStrip /></template>
  </Layout>
</template>

<style scoped>
.edition {
  display: inline-flex;
  align-items: center;
  gap: 12px;
  color: var(--hub-muted);
  font-weight: 600;
  font-size: 14px;
}
.edition span {
  border: 1px solid var(--hub-line);
  background: var(--hub-panel);
  border-radius: 6px;
  padding: 3px 7px;
  font: 500 12px/1.35 var(--hub-mono);
  color: var(--hub-brand);
}
@media (prefers-reduced-motion: no-preference) {
  .edition { animation: appear .32s ease-out; }
  @keyframes appear { from { opacity: 0; } }
}
</style>

<style>
@media (prefers-reduced-motion: no-preference) {
  ::view-transition-old(root), ::view-transition-new(root) {
    animation-duration: 250ms;
    animation-timing-function: ease-in-out;
  }
  .VPHome .metrics > a {
    transition: transform 180ms ease-out, box-shadow 180ms, border-color 180ms;
  }
  .VPHome .metrics > a:focus-visible {
    border-color: var(--accent);
    transform: translateY(-3px);
  }
  @media (hover: hover) {
    .VPHome .metrics > a:hover {
      transform: translateY(-3px);
      box-shadow: 0 6px 20px color-mix(in srgb, var(--accent) 13%, transparent);
    }
  }
  html.hub-anchor { scroll-behavior: smooth; }
  .synapse-pg .pg-tabs .pg-tab {
    position: relative;
    transition: color 180ms;
  }
  .synapse-pg .pg-tabs .pg-tab.active { border-bottom-color: transparent; }
  .synapse-pg .pg-tab.active::after,
  .vp-code-group .tabs input:checked + label::after {
    content: '';
    position: absolute;
    inset: auto 0 -1px;
    height: 2px;
    border-radius: 2px;
    background: linear-gradient(90deg, var(--hub-brand), var(--hub-active));
    transform-origin: left;
    animation: hub-indicator 300ms cubic-bezier(.22,1,.36,1);
  }
  .vp-code-group .tabs label::after { transition: none; }
  .synapse-pg, .start-commands .blocks { overflow-x: clip; }
  .vp-code-group .blocks > .active, .synapse-pg .pg-panel {
    animation: hub-panel 270ms cubic-bezier(.22,1,.36,1);
  }
  .VPHome :is(.start-panel, .synapse-guide-card, .synapse-pg).in-view {
    animation: hub-enter 360ms ease-out backwards;
  }
  @media (min-width: 961px) {
    .VPHome .synapse-guide-card.in-view:nth-child(3n + 2) { animation-delay: 65ms; }
    .VPHome .synapse-guide-card.in-view:nth-child(3n) { animation-delay: 130ms; }
  }
  @media (701px <= width <= 960px) {
    .VPHome .synapse-guide-card.in-view:nth-child(even) { animation-delay: 65ms; }
  }
  @keyframes hub-enter {
    from { opacity: .6; transform: translateY(9px); }
  }
  @keyframes hub-panel {
    from { opacity: .15; transform: translateX(var(--panel-offset, 0px)); }
  }
  @keyframes hub-indicator {
    from { transform: translateX(var(--bar-offset, 0px)) scaleX(var(--bar-scale, 1)); }
  }
  [data-motion-paused] .VPHome * { animation-play-state: paused !important; }
}
</style>
