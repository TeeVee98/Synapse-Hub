<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useData, useRoute } from 'vitepress'

const { frontmatter } = useData()
const route = useRoute()

const progress = ref(0)
const isHome = computed(() => frontmatter.value.layout === 'home')
const visible = computed(() => !isHome.value && progress.value > 0.01)

let rafId: number | null = null

function updateProgress() {
  rafId = null
  if (typeof window === 'undefined') return
  const doc = document.documentElement
  const scrollable = doc.scrollHeight - window.innerHeight
  if (scrollable <= 16) {
    progress.value = 0
    return
  }
  progress.value = Math.min(1, Math.max(0, window.scrollY / scrollable))
}

function scheduleUpdate() {
  if (rafId !== null) return
  rafId = window.requestAnimationFrame(updateProgress)
}

onMounted(() => {
  if (typeof window === 'undefined') return
  updateProgress()
  window.addEventListener('scroll', scheduleUpdate, { passive: true })
  window.addEventListener('resize', scheduleUpdate, { passive: true })
})

watch(
  () => route.path,
  () => {
    if (typeof window !== 'undefined') {
      window.requestAnimationFrame(updateProgress)
    }
  }
)

onBeforeUnmount(() => {
  if (typeof window !== 'undefined') {
    window.removeEventListener('scroll', scheduleUpdate)
    window.removeEventListener('resize', scheduleUpdate)
  }
  if (rafId !== null) window.cancelAnimationFrame(rafId)
})
</script>

<template>
  <div class="synapse-reading-bar-track" :class="{ active: visible }" aria-hidden="true">
    <div
      class="synapse-reading-bar-fill"
      :style="{ transform: `scaleX(${progress.toFixed(4)})` }"
    />
  </div>
</template>
