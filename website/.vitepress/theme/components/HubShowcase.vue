<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

<script setup lang="ts">
import { computed, ref } from 'vue'
import { useData, withBase } from 'vitepress'
import icons from '../../../../assets/design/icons.json'
import vi from '../../../i18n/vi.json'

const props = defineProps<{ version: string }>()
const { lang, frontmatter } = useData()
const localized = computed(() => lang.value.startsWith('vi'))
const labels = computed(() => localized.value ? vi.docs_tools : {
  roles: 'Start by role', role_names: ['Manual QA', 'Automation QA', 'AI Agent', 'DevOps'],
  demo: 'Watch demo', close: 'Close', products: 'Explore Synapse Hub', release: 'What’s new',
})
const highlights = computed(() => {
  const translations: Record<string, string[]> = vi.docs_tools.changes
  return (localized.value && translations[props.version]) || frontmatter.value.highlights || []
})
const roles = [
  ['cases', '/skills/manual-qa-and-rtm-bridge'], ['automation', '/guide/qa-workflow'],
  ['agent', '/guide/mcp-setup'], ['github', '/guide/ci-cd-integration'],
] as const
const views = [
  { name: 'Synapse Studio', src: '/hub-studio.png' },
  { name: 'Dashboard', src: '/hub-dashboard.png' },
]
const media = ref<HTMLDialogElement>()
const selected = ref<number | 'demo' | 'release'>()
function open(index: number | 'demo' | 'release') {
  selected.value = index
  media.value?.showModal()
}
</script>

<template>
  <section class="hub-show" :aria-label="labels.products">
    <nav :aria-label="labels.roles" class="hub-roles">
      <a v-for="([icon, link], i) in roles" :key="link" :href="withBase((localized ? '/vi' : '') + link)">
        <svg data-hub-icon="role" viewBox="0 0 24 24" aria-hidden="true"><path :d="icons[icon]"/></svg>
        {{ labels.role_names[i] }}
      </a>
    </nav>
    <div class="show-media">
      <button type="button" class="show-video" @click="open('demo')">
        <svg data-hub-icon="runs" viewBox="0 0 24 24" aria-hidden="true"><path :d="icons.runs"/></svg>
        {{ labels.demo }} <span>0:22</span>
      </button>
      <button v-for="(view, i) in views" :key="view.src" type="button" @click="open(i)">
        <img :src="withBase(view.src)" loading="lazy" width="50" height="33" alt=""/>
        {{ view.name }}
        <svg data-hub-icon="expand" viewBox="0 0 24 24" aria-hidden="true"><path :d="icons.expand"/></svg>
      </button>
      <button type="button" class="show-release" @click="open('release')">{{ labels.release }} <span>v{{ version }}</span></button>
    </div>
    <dialog ref="media" aria-labelledby="media-name" @click.self="media?.close()" @close="selected = undefined">
      <header>
        <strong id="media-name">{{ selected === 'release' ? labels.release + ' · v' + version : typeof selected === 'number' ? views[selected].name : labels.demo }}</strong>
        <button type="button" :aria-label="labels.close" @click="media?.close()">
          <svg data-hub-icon="close" viewBox="0 0 24 24" aria-hidden="true"><path :d="icons.close"/></svg>
        </button>
      </header>
      <section v-if="selected === 'release'" class="highlights">
        <ul><li v-for="item in highlights" :key="item">{{ item }}</li></ul>
        <a :href="'https://github.com/TeeVee98/Synapse-Hub/releases/tag/v' + version" target="_blank" rel="noopener">GitHub · v{{ version }} ↗</a>
      </section>
      <slot v-else-if="selected === 'demo'"/>
      <img v-else-if="typeof selected === 'number'" :src="withBase(views[selected].src)" :alt="views[selected].name"/>
    </dialog>
  </section>
</template>

<style scoped>
.hub-show { margin: 14px 0 0; }
.hub-roles, .show-media, .hub-show button, .hub-roles a, header {
  display: flex; align-items: center; gap: 9px;
}
.hub-roles, .show-media { flex-wrap: wrap; }
.hub-roles a, .hub-show button {
  font-size: 14px; font-weight: 550; line-height: 1.45; color: var(--hub-text);
  min-height: 42px; text-decoration: none; border-radius: var(--hub-control); padding: 6px 10px;
}
.hub-roles a { flex: 1; justify-content: center; white-space: nowrap; background: var(--hub-rail); border: 1px solid var(--hub-line); }
.hub-roles svg { color: var(--hub-active); font-size: 16px; }
.hub-roles a:hover, .hub-show button:hover { color: var(--hub-brand); background: var(--vp-c-brand-soft); border-color: var(--hub-brand); }
.show-media { margin-top: 12px; justify-content: center; }
.show-media .show-video { color: var(--hub-brand); }
.show-video span { color: var(--hub-muted); font: 12px var(--hub-mono); }
.show-media img { width: 50px; height: 33px; border-radius: 5px; object-fit: cover; border: 1px solid var(--hub-border); }
.show-media svg { color: var(--hub-muted); font-size: 12px; }
.show-video svg { color: var(--hub-brand); font-size: 16px; }
dialog { width: fit-content; max-width: 95vw; }
.highlights { width: min(520px, 90vw); padding: 4px 24px 24px; }
.show-release span { color: var(--hub-active); font-family: var(--hub-mono); font-size: 12px; }
header { justify-content: space-between; padding: 6px 12px 6px 20px; border-bottom: 1px solid var(--hub-line); }
dialog :deep(img) { display: block; max-height: 78dvh; max-width: 93vw; width: auto; margin: auto; object-fit: contain; }
@media(max-width: 760px) {
  .hub-roles { display: grid; grid-template-columns: repeat(2, minmax(0,1fr)); gap: 6px; }
  .hub-roles a, .show-media button { padding: 5px; gap: 5px; font-size: 13px; }
  .show-media { gap: 4px; justify-content: space-evenly; }
  .show-media button { justify-content: center; }
  .show-media img, .show-media svg[data-hub-icon=expand] { display: none; }
}
@media(max-width: 560px) {
  .show-media { display: grid; grid-template-columns: repeat(2, minmax(0,1fr)); margin-top: 6px; gap: 0; }
  .show-media button { min-height: 36px; }
}
@media(max-width: 400px) {
  .hub-roles a { white-space: normal; text-align: center; }
  .show-release span { font-size: 11px; }
}
</style>
