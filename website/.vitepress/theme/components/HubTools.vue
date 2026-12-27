<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

<script setup lang="ts">
import { computed, nextTick, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { useData, useRouter, withBase } from 'vitepress'
import icons from '../../../../assets/design/icons.json'
import skills from '../../../generated/skills-catalog.json'
import stats from '../../../generated/site-stats.json'
import cli from '../../../generated/cli-catalog.json'
import vi from '../../../i18n/vi.json'

const { lang, theme, page } = useData()
const router = useRouter()
const isVi = computed(() => lang.value.startsWith('vi'))
const home = computed(() => isVi.value ? '/vi/' : '/')
const labels = computed(() => isVi.value ? vi.docs_tools : {
  search: 'Find a skill, command or guide…', full: 'Search all documentation', none: 'No matching items.',
  close: 'Close', open: 'Open', move: 'Navigate', all: 'All',
})
const categories = computed(() => isVi.value
  ? [labels.value.all, vi.nav.guides, vi.nav.skills, 'CLI', 'ADR']
  : ['All', 'Guides', 'Skills', 'CLI', 'ADR'])
type Entry = { title: string; detail: string; url: string; category: number; command?: string }
type Group = { text: string; items: Array<{ text: string; link: string; summary?: string }> }
const entries = computed<Entry[]>(() => {
  const prefix = home.value
  const sidebar = theme.value.sidebar as Record<string, Group[]>
  const docs = (section: string, category: number) => (sidebar[prefix + section + '/'] || [])
    .flatMap(group => group.items.map(item => ({
      title: item.text, detail: item.summary || group.text, url: withBase(item.link), category,
    })))
  const summaries: Record<string, string> = vi.skill_summaries
  const descriptions: Record<string, string> = vi.catalogs.cli_descriptions
  return [
    ...docs('guide', 1),
    ...skills.map(item => ({
      title: item.id, detail: (isVi.value && summaries[item.id]) || item.summary,
      url: withBase(prefix + item.route.slice(1)), category: 2,
    })),
    ...cli.core_commands.map(item => ({
      title: item.command, command: item.name, category: 3,
      detail: ((isVi.value && descriptions[item.name]) || item.description).replace('{gates_count}', String(stats.quality_gates_count)),
      url: withBase(prefix + '#interactive-playground'),
    })),
    ...docs('adr', 4),
  ]
})

const opened = ref(false)
const palette = ref<HTMLDialogElement>()
const field = ref<HTMLInputElement>()
const query = ref('')
const category = ref(0)
const active = ref(0)
const normalize = (value: string) => value.toLowerCase().normalize('NFD')
  .replace(/[\u0300-\u036f]/g, '').replace(/\u0111/g, 'd')
const results = computed(() => {
  const q = normalize(query.value.trim())
  const matches = entries.value.filter(item => !category.value || item.category === category.value)
  if (!q) return matches
  return matches.filter(item => normalize(item.title + ' ' + item.detail).includes(q))
    .sort((a,b) => Number(normalize(b.title).includes(q)) - Number(normalize(a.title).includes(q)))
})
watch([category, query], () => {
  active.value = 0
  document.getElementById('hub-results')?.scrollTo(0, 0)
})

function openPalette() {
  query.value = ''
  category.value = active.value = 0
  hint.value = null
  opened.value = true
  palette.value?.showModal()
  nextTick(() => field.value?.focus())
}

function move(step: number) {
  const count = results.value.length
  if (!count) return
  active.value = (active.value + step + count) % count
  document.getElementById('hub-result-' + active.value)?.scrollIntoView({ block: 'nearest' })
}

function choose(entry?: Entry) {
  if (!entry) return
  palette.value?.close()
  if (entry.command) {
    const params = new URLSearchParams({ cmd: entry.command })
    if (document.querySelector('.synapse-pg')) {
      window.dispatchEvent(new CustomEvent('synapse:command', { detail: params.toString() }))
      document.getElementById('interactive-playground')?.scrollIntoView({ block: 'start' })
      if (location.hash !== '#interactive-playground') history.pushState({}, '', entry.url)
      updateNav()
      return
    }
    router.go(withBase(home.value) + '?' + params + '#interactive-playground')
    return
  }
  router.go(entry.url)
}

// Delegate full-text queries to the existing VitePress search index.
let nativeSearch: MutationObserver | undefined
function fullSearch() {
  palette.value?.close()
  nativeSearch?.disconnect()
  nativeSearch = new MutationObserver(() => {
    const input = document.querySelector<HTMLInputElement>('#localsearch-input')
    if (!input) return
    nativeSearch?.disconnect()
    nativeSearch = undefined
    input.value = query.value
    input.dispatchEvent(new Event('input', { bubbles: true }))
    input.focus()
  })
  nativeSearch.observe(document.body, { subtree: true, childList: true })
  document.querySelector<HTMLButtonElement>('#local-search button')?.click()
}

function shortcut(event: KeyboardEvent) {
  if (event.key === 'Escape') hideHint()
  if (event.key.toLowerCase() !== 'k' || !(event.ctrlKey || event.metaKey)) return
  if (document.querySelector('#localsearch-input')) return
  event.preventDefault()
  event.stopPropagation()
  if (!document.querySelector('dialog[open]')) openPalette()
}
function searchClick(event: MouseEvent) {
  if (nativeSearch || !(event.target instanceof Element) || !event.target.closest('#local-search button')) return
  event.stopPropagation()
  openPalette()
}

const hint = ref<{ item: Entry; left: number; top: number } | null>(null)
let timer: ReturnType<typeof setTimeout>
function hideHint() {
  clearTimeout(timer)
  hint.value = null
}
function showHint(event: MouseEvent) {
  if (!(event.target instanceof Element) || !matchMedia('(hover: hover)').matches) return
  const link = event.target.closest<HTMLAnchorElement>('.VPDoc a[href], .VPSidebar a[href], .synapse-guide-card')
  if (!link || link.origin !== location.origin || link.pathname === location.pathname) return
  const item = entries.value.find(entry => entry.url === link.pathname)
  if (!item) return
  hideHint()
  timer = setTimeout(() => {
    const rect = link.getBoundingClientRect()
    hint.value = {
      item, left: Math.max(10, Math.min(rect.left, innerWidth - 338)),
      top: rect.bottom + 152 < innerHeight ? rect.bottom + 8 : Math.max(8, rect.top - 146),
    }
  }, 420)
}

function recordVisit() {
  const match = page.value.relativePath.match(/(?:^|\/)skills\/([^/]+)\.md$/)
  if (!match || !skills.some(skill => skill.id === match[1])) return
  const key = 'synapse.docs.recent.v1'
  try {
    const ids = JSON.parse(localStorage.getItem(key) || '[]')
    const rest = Array.isArray(ids) ? ids.filter(id => id !== match[1] && typeof id === 'string') : []
    localStorage.setItem(key, JSON.stringify([match[1], ...rest.slice(0, 11)]))
  } catch {
    // Reading documentation must remain possible with storage disabled.
    return
  }
}

const topVisible = ref(false)
const sweep = ref<HTMLElement>()
function scroll() {
  topVisible.value = scrollY > innerHeight * .8
  hideHint()
}
function goTop() {
  window.scrollTo({ top: 0, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' })
}
function updateNav() {
  const nav = document.querySelector<HTMLElement>('.VPNavBarMenu')
  if (!nav) return
  const target = nav.querySelector<HTMLElement>('.VPNavBarMenuLink.active') ||
    (location.hash === '#interactive-playground' && nav.querySelector<HTMLElement>('a[href$="#interactive-playground"]'))
  nav.style.setProperty('--hub-left', target ? target.offsetLeft + 10 + 'px' : '0px')
  nav.style.setProperty('--hub-width', target ? Math.max(target.offsetWidth - 20, 0) + 'px' : '0px')
}
watch(() => page.value.relativePath, () => {
  hideHint()
  updateNav()
  recordVisit()
  if (matchMedia('(prefers-reduced-motion: no-preference)').matches)
    sweep.value?.animate?.([{ transform: 'translateX(-100%)' }, { transform: 'translateX(240%)' }], { duration: 530, easing: 'ease-out' })
}, { flush: 'post' })

onMounted(() => {
  recordVisit()
  updateNav()
  scroll()
  window.addEventListener('keydown', shortcut, true)
  document.addEventListener('click', searchClick, true)
  document.addEventListener('mouseover', showHint)
  document.addEventListener('mouseout', hideHint)
  window.addEventListener('scroll', scroll, { passive: true })
  window.addEventListener('resize', updateNav)
  window.addEventListener('hashchange', updateNav)
  window.addEventListener('popstate', updateNav)
})
onBeforeUnmount(() => {
  hideHint()
  nativeSearch?.disconnect()
  window.removeEventListener('keydown', shortcut, true)
  document.removeEventListener('click', searchClick, true)
  document.removeEventListener('mouseover', showHint)
  document.removeEventListener('mouseout', hideHint)
  window.removeEventListener('scroll', scroll)
  window.removeEventListener('resize', updateNav)
  window.removeEventListener('hashchange', updateNav)
  window.removeEventListener('popstate', updateNav)
})
</script>

<template>
  <div class="hub-sweep" ref="sweep" aria-hidden="true"></div>
  <button v-if="topVisible" type="button" class="hub-top" :aria-label="theme.returnToTopLabel || 'Back to top'" @click="goTop">
    <svg data-hub-icon="up" viewBox="0 0 24 24" aria-hidden="true"><path :d="icons.up"/></svg>
  </button>
  <aside v-if="hint" class="hub-hint" aria-hidden="true" :style="{ left: hint.left + 'px', top: hint.top + 'px' }">
    <strong>{{ hint.item.title }}</strong>
    <span>{{ hint.item.detail }}</span>
  </aside>
  <dialog class="hub-palette" ref="palette" :aria-label="labels.search" @close="opened = false" @click.self="palette?.close()">
    <template v-if="opened">
    <div class="palette-search">
      <svg data-hub-icon="search" viewBox="0 0 24 24" aria-hidden="true"><path :d="icons.search"/></svg>
      <input ref="field" type="text" role="combobox" aria-controls="hub-results" aria-expanded="true"
        :aria-activedescendant="results.length ? 'hub-result-' + active : undefined"
        v-model="query" :placeholder="labels.search" :aria-label="labels.search"
        @keydown.down.prevent="move(1)" @keydown.up.prevent="move(-1)" @keydown.enter.prevent="choose(results[active])"/>
      <button type="button" :aria-label="labels.close" @click="palette?.close()">Esc</button>
    </div>
    <div class="palette-types">
      <button v-for="(name, i) in categories" :key="i" type="button" :aria-pressed="category === i"
        @click="category = i; field?.focus()">{{ name }}</button>
    </div>
    <div id="hub-results" role="listbox" :aria-label="labels.search">
      <button v-for="(entry,i) in results" :key="entry.url + entry.title" :id="'hub-result-' + i"
        type="button" role="option" tabindex="-1" :aria-selected="active === i"
        @click="choose(entry)" @pointermove="active = i">
        <svg data-hub-icon="entry" viewBox="0 0 24 24" aria-hidden="true">
          <path :d="[icons.search, icons.book, icons.skills, icons.terminal, icons.network][entry.category]"/>
        </svg>
        <span><strong>{{ entry.title }}</strong><small>{{ entry.detail }}</small></span>
        <kbd v-if="active === i">↵</kbd>
      </button>
      <p v-if="!results.length">{{ labels.none }}</p>
    </div>
    <footer><button type="button" @click="fullSearch">{{ labels.full }} ↗</button>
      <span>↑ ↓ {{ labels.move }} &nbsp; ↵ {{ labels.open }}</span>
    </footer>
    </template>
  </dialog>
</template>
