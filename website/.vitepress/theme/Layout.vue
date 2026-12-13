<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, watch } from 'vue'
import DefaultTheme from 'vitepress/theme'
import { useRoute } from 'vitepress'
import SynapseHeroBackdrop from './components/SynapseHeroBackdrop.vue'
import SynapseStatsStrip from './components/SynapseStatsStrip.vue'
import ReadingProgressBar from './components/ReadingProgressBar.vue'

const { Layout } = DefaultTheme
const route = useRoute()

let teardownInteractions: (() => void) | null = null
let pendingFrame: number | null = null

function scheduleSetup() {
  if (typeof window === 'undefined') return
  if (pendingFrame !== null) window.cancelAnimationFrame(pendingFrame)
  nextTick(() => {
    pendingFrame = window.requestAnimationFrame(() => {
      pendingFrame = null
      setupInteractions()
    })
  })
}

function setupInteractions() {
  teardownInteractions?.()
  teardownInteractions = null

  if (typeof window === 'undefined') return
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  const finePointer = window.matchMedia('(pointer: fine)').matches
  const cleanups: Array<() => void> = []

  // 1. Cursor Spotlight tracking on feature, guide, and stat cards
  if (finePointer) {
    const cards = Array.from(
      document.querySelectorAll<HTMLElement>(
        '.VPFeature, .synapse-guide-card, .synapse-stat-card'
      )
    )
    for (const card of cards) {
      const onMove = (e: PointerEvent) => {
        const rect = card.getBoundingClientRect()
        card.style.setProperty('--mx', `${(e.clientX - rect.left).toFixed(1)}px`)
        card.style.setProperty('--my', `${(e.clientY - rect.top).toFixed(1)}px`)
      }
      card.addEventListener('pointermove', onMove, { passive: true })
      cleanups.push(() => card.removeEventListener('pointermove', onMove))
    }
  }

  // 2. Subtle 3D perspective tilt on Hero terminal card
  if (finePointer && !reducedMotion) {
    const heroBox = document.querySelector<HTMLElement>('.VPHero .image-container')
    if (heroBox) {
      const maxTilt = 7
      const onMove = (e: PointerEvent) => {
        const rect = heroBox.getBoundingClientRect()
        if (rect.width <= 0 || rect.height <= 0) return
        const nx = (e.clientX - rect.left) / rect.width - 0.5
        const ny = (e.clientY - rect.top) / rect.height - 0.5
        const rotY = (nx * maxTilt * 2).toFixed(2)
        const rotX = (-ny * maxTilt * 2).toFixed(2)
        heroBox.style.setProperty('--tilt-x', `${rotX}deg`)
        heroBox.style.setProperty('--tilt-y', `${rotY}deg`)
        heroBox.style.setProperty('--glare-x', `${((nx + 0.5) * 100).toFixed(1)}%`)
        heroBox.style.setProperty('--glare-y', `${((ny + 0.5) * 100).toFixed(1)}%`)
        heroBox.classList.add('is-tilting')
      }
      const onLeave = () => {
        heroBox.style.setProperty('--tilt-x', '0deg')
        heroBox.style.setProperty('--tilt-y', '0deg')
        heroBox.classList.remove('is-tilting')
      }
      heroBox.addEventListener('pointermove', onMove, { passive: true })
      heroBox.addEventListener('pointerleave', onLeave, { passive: true })
      cleanups.push(() => {
        heroBox.removeEventListener('pointermove', onMove)
        heroBox.removeEventListener('pointerleave', onLeave)
        onLeave()
      })
    }
  }

  // 3. Scroll Reveal for below-the-fold sections (never hides above-the-fold content)
  if (!reducedMotion && typeof IntersectionObserver !== 'undefined') {
    const targets = Array.from(
      document.querySelectorAll<HTMLElement>(
        '.VPHome .VPFeature, .VPHome .synapse-guide-card, .VPHome .playground-root'
      )
    )
    const belowFold: HTMLElement[] = []
    const foldY = window.innerHeight * 0.96

    targets.forEach((el, idx) => {
      const rect = el.getBoundingClientRect()
      if (rect.top > foldY) {
        el.style.setProperty('--reveal-delay', `${Math.min((idx % 4) * 60, 220)}ms`)
        el.classList.add('synapse-reveal-pending')
        belowFold.push(el)
      }
    })

    if (belowFold.length > 0) {
      const io = new IntersectionObserver(
        (entries) => {
          for (const entry of entries) {
            if (entry.isIntersecting) {
              const target = entry.target as HTMLElement
              target.classList.remove('synapse-reveal-pending')
              target.classList.add('synapse-reveal-visible')
              io.unobserve(target)
            }
          }
        },
        { threshold: 0.08, rootMargin: '0px 0px -24px 0px' }
      )
      for (const el of belowFold) io.observe(el)
      cleanups.push(() => {
        io.disconnect()
        for (const el of belowFold) {
          el.classList.remove('synapse-reveal-pending', 'synapse-reveal-visible')
        }
      })
    }
  }

  teardownInteractions = () => {
    for (const fn of cleanups) fn()
  }
}

onMounted(() => {
  scheduleSetup()
})

watch(
  () => route.path,
  () => {
    scheduleSetup()
  }
)

onBeforeUnmount(() => {
  if (pendingFrame !== null && typeof window !== 'undefined') {
    window.cancelAnimationFrame(pendingFrame)
    pendingFrame = null
  }
  teardownInteractions?.()
  teardownInteractions = null
})
</script>

<template>
  <Layout>
    <template #layout-top>
      <ReadingProgressBar />
    </template>
    <template #home-hero-before>
      <SynapseHeroBackdrop />
    </template>
    <template #home-features-before>
      <SynapseStatsStrip />
    </template>
  </Layout>
</template>
