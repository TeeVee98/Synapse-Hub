<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useData } from 'vitepress'

interface NeuralNode {
  x: number
  y: number
  vx: number
  vy: number
  radius: number
  hue: 'cyan' | 'indigo' | 'violet'
  phase: number
}

interface SignalPulse {
  from: number
  to: number
  progress: number
  speed: number
  color: string
}

const { isDark } = useData()
const hostRef = ref<HTMLElement | null>(null)
const canvasRef = ref<HTMLCanvasElement | null>(null)

let rafId: number | null = null
let resizeObserver: ResizeObserver | null = null
let intersectionObserver: IntersectionObserver | null = null
let cleanupListeners: (() => void) | null = null

onMounted(() => {
  if (typeof window === 'undefined') return
  const host = hostRef.value
  const canvas = canvasRef.value
  if (!host || !canvas) return

  const reduceMotionQuery = window.matchMedia('(prefers-reduced-motion: reduce)')
  if (reduceMotionQuery.matches) return

  const ctx = canvas.getContext('2d')
  if (!ctx) return

  let width = 0
  let height = 0
  let dpr = 1
  let isVisible = true
  let isTabActive = !document.hidden
  let pointerX = -9999
  let pointerY = -9999
  let pointerActive = false
  let nodes: NeuralNode[] = []
  let pulses: SignalPulse[] = []
  let lastFrame = 0
  // Let the first scene settle. Only direct interaction wakes the canvas again.
  let animateUntil = performance.now() + 3400

  const hues: Array<'cyan' | 'indigo' | 'violet'> = ['cyan', 'indigo', 'violet']

  function createNodes(w: number, h: number): NeuralNode[] {
    const count = w < 768 ? 22 : w < 1200 ? 34 : 44
    const list: NeuralNode[] = []
    for (let i = 0; i < count; i++) {
      const speed = 0.16 + Math.random() * 0.24
      const angle = Math.random() * Math.PI * 2
      list.push({
        x: Math.random() * w,
        y: Math.random() * h,
        vx: Math.cos(angle) * speed,
        vy: Math.sin(angle) * speed,
        radius: 1.5 + Math.random() * 1.9,
        hue: hues[i % hues.length],
        phase: Math.random() * Math.PI * 2,
      })
    }
    return list
  }

  function resize() {
    if (!host || !canvas) return
    const rect = host.getBoundingClientRect()
    width = Math.max(1, Math.floor(rect.width))
    height = Math.max(1, Math.floor(rect.height))
    dpr = Math.min(window.devicePixelRatio || 1, 1.5)
    canvas.width = Math.floor(width * dpr)
    canvas.height = Math.floor(height * dpr)
    canvas.style.width = `${width}px`
    canvas.style.height = `${height}px`
    if (nodes.length === 0) {
      nodes = createNodes(width, height)
    } else {
      for (const node of nodes) {
        node.x = Math.min(width, Math.max(0, node.x))
        node.y = Math.min(height, Math.max(0, node.y))
      }
    }
  }

  function getPalette() {
    if (isDark.value) {
      return {
        node: {
          cyan: 'rgba(81, 240, 206, 0.80)',
          indigo: 'rgba(132, 196, 255, 0.78)',
          violet: 'rgba(200, 185, 255, 0.76)',
        },
        edgeBase: [93, 158, 255] as const,
        edgeBoost: [81, 240, 206] as const,
        edgeAlpha: 0.26,
        pointerEdgeAlpha: 0.44,
        pulseCyan: '#51F0CE',
        pulseViolet: '#A88BFF',
      }
    }
    return {
      node: {
        cyan: 'rgba(0, 108, 106, 0.55)',
        indigo: 'rgba(32, 88, 189, 0.50)',
        violet: 'rgba(109, 40, 217, 0.46)',
      },
      edgeBase: [52, 84, 120] as const,
      edgeBoost: [0, 108, 106] as const,
      edgeAlpha: 0.16,
      pointerEdgeAlpha: 0.30,
      pulseCyan: '#006C6A',
      pulseViolet: '#6D28D9',
    }
  }

  function step(timestamp: number) {
    if (!isVisible || !isTabActive) {
      rafId = null
      return
    }
    rafId = timestamp < animateUntil ? window.requestAnimationFrame(step) : null
    if (rafId === null) {
      pointerActive = false
      pulses.length = 0
    }

    if (rafId !== null && lastFrame && timestamp - lastFrame < 1000 / 30 - 1) return
    const delta = lastFrame ? Math.min((timestamp - lastFrame) / 16.667, 2.2) : 1
    lastFrame = timestamp

    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, width, height)

    const palette = getPalette()
    const maxDist = width < 768 ? 115 : 155
    const pointerDist = 175
    const activeEdges: Array<[number, number]> = []

    // Advance neural nodes smoothly
    for (const node of nodes) {
      node.x += node.vx * delta
      node.y += node.vy * delta
      node.phase += 0.02 * delta

      if (node.x < -12) node.x = width + 12
      else if (node.x > width + 12) node.x = -12
      if (node.y < -12) node.y = height + 12
      else if (node.y > height + 12) node.y = -12
    }

    // Draw synapse connections
    ctx.lineWidth = 1
    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i]
      for (let j = i + 1; j < nodes.length; j++) {
        const b = nodes[j]
        const dx = a.x - b.x
        const dy = a.y - b.y
        const distSq = dx * dx + dy * dy
        if (distSq > maxDist * maxDist) continue

        const dist = Math.sqrt(distSq)
        const falloff = 1 - dist / maxDist
        let alpha = falloff * palette.edgeAlpha
        let rgb = palette.edgeBase

        if (pointerActive) {
          const midX = (a.x + b.x) * 0.5
          const midY = (a.y + b.y) * 0.5
          const pdx = midX - pointerX
          const pdy = midY - pointerY
          const pDist = Math.sqrt(pdx * pdx + pdy * pdy)
          if (pDist < pointerDist) {
            const boost = 1 - pDist / pointerDist
            alpha += boost * 0.24
            rgb = palette.edgeBoost
          }
        }

        ctx.strokeStyle = `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, ${alpha.toFixed(3)})`
        ctx.beginPath()
        ctx.moveTo(a.x, a.y)
        ctx.lineTo(b.x, b.y)
        ctx.stroke()

        if (activeEdges.length < 24 && falloff > 0.28) {
          activeEdges.push([i, j])
        }
      }

      // Connect nearby nodes to cursor for interactive neural feel
      if (pointerActive) {
        const pdx = a.x - pointerX
        const pdy = a.y - pointerY
        const pDist = Math.sqrt(pdx * pdx + pdy * pdy)
        if (pDist < pointerDist) {
          const boost = (1 - pDist / pointerDist) * palette.pointerEdgeAlpha
          ctx.strokeStyle = `rgba(${palette.edgeBoost[0]}, ${palette.edgeBoost[1]}, ${palette.edgeBoost[2]}, ${boost.toFixed(3)})`
          ctx.beginPath()
          ctx.moveTo(a.x, a.y)
          ctx.lineTo(pointerX, pointerY)
          ctx.stroke()
        }
      }
    }

    // Spawn occasional synapse signal pulses along active edges
    if (rafId !== null && pulses.length < 6 && activeEdges.length > 0 && Math.random() < 0.045) {
      const [from, to] = activeEdges[Math.floor(Math.random() * activeEdges.length)]
      pulses.push({
        from,
        to,
        progress: 0,
        speed: 0.014 + Math.random() * 0.014,
        color: Math.random() > 0.45 ? palette.pulseCyan : palette.pulseViolet,
      })
    }

    // Render and advance signal pulses
    const nextPulses: SignalPulse[] = []
    for (const pulse of pulses) {
      pulse.progress += pulse.speed * delta
      if (pulse.progress >= 1) continue
      const a = nodes[pulse.from]
      const b = nodes[pulse.to]
      if (!a || !b) continue
      const px = a.x + (b.x - a.x) * pulse.progress
      const py = a.y + (b.y - a.y) * pulse.progress
      const glow = ctx.createRadialGradient(px, py, 0, px, py, 7)
      glow.addColorStop(0, pulse.color)
      glow.addColorStop(1, 'rgba(81, 240, 206, 0)')
      ctx.fillStyle = glow
      ctx.beginPath()
      ctx.arc(px, py, 7, 0, Math.PI * 2)
      ctx.fill()

      ctx.fillStyle = '#ffffff'
      ctx.beginPath()
      ctx.arc(px, py, 1.5, 0, Math.PI * 2)
      ctx.fill()
      nextPulses.push(pulse)
    }
    pulses = nextPulses

    // Draw glowing neural nodes
    for (const node of nodes) {
      const breathe = 0.8 + 0.25 * Math.sin(node.phase)
      const r = node.radius * breathe
      ctx.fillStyle = palette.node[node.hue]
      ctx.beginPath()
      ctx.arc(node.x, node.y, r, 0, Math.PI * 2)
      ctx.fill()
    }
  }

  function startLoop() {
    if (rafId !== null || !isVisible || !isTabActive || reduceMotionQuery.matches) return
    lastFrame = 0
    rafId = window.requestAnimationFrame(step)
  }

  function stopLoop() {
    if (rafId !== null) {
      window.cancelAnimationFrame(rafId)
      rafId = null
    }
  }

  function onPointerMove(e: PointerEvent) {
    if (!host || reduceMotionQuery.matches || !isVisible || !isTabActive) return
    const rect = host.getBoundingClientRect()
    const x = e.clientX - rect.left
    const y = e.clientY - rect.top
    if (x >= 0 && x <= rect.width && y >= 0 && y <= rect.height) {
      pointerX = x
      pointerY = y
      pointerActive = true
      animateUntil = Math.max(animateUntil, performance.now() + 480)
      startLoop()
    } else {
      pointerActive = false
    }
  }

  function onPointerLeave() {
    pointerActive = false
  }

  function onVisibilityChange() {
    isTabActive = !document.hidden
    if (isTabActive) startLoop()
    else stopLoop()
  }

  function onMotionChange(e: MediaQueryListEvent) {
    if (e.matches) {
      stopLoop()
      ctx.clearRect(0, 0, width, height)
    } else {
      startLoop()
    }
  }

  resize()

  if (typeof ResizeObserver !== 'undefined') {
    resizeObserver = new ResizeObserver(() => { resize(); startLoop() })
    resizeObserver.observe(host)
  }

  if (typeof IntersectionObserver !== 'undefined') {
    intersectionObserver = new IntersectionObserver(
      (entries) => {
        isVisible = Boolean(entries[0]?.isIntersecting)
        if (isVisible) startLoop()
        else stopLoop()
      },
      { threshold: 0.02 }
    )
    intersectionObserver.observe(host)
  }

  const paletteObserver = new MutationObserver(startLoop)
  paletteObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] })
  window.addEventListener('pointermove', onPointerMove, { passive: true })
  window.addEventListener('pointerleave', onPointerLeave, { passive: true })
  document.addEventListener('visibilitychange', onVisibilityChange)
  reduceMotionQuery.addEventListener('change', onMotionChange)

  cleanupListeners = () => {
    stopLoop()
    window.removeEventListener('pointermove', onPointerMove)
    window.removeEventListener('pointerleave', onPointerLeave)
    document.removeEventListener('visibilitychange', onVisibilityChange)
    reduceMotionQuery.removeEventListener('change', onMotionChange)
    paletteObserver.disconnect()
    resizeObserver?.disconnect()
    intersectionObserver?.disconnect()
  }

  startLoop()
})

onBeforeUnmount(() => {
  cleanupListeners?.()
  cleanupListeners = null
})
</script>

<template>
  <div ref="hostRef" class="synapse-hero-backdrop" aria-hidden="true">
    <div class="synapse-dot-grid" />
    <div class="synapse-aurora synapse-aurora-cyan" />
    <div class="synapse-aurora synapse-aurora-indigo" />
    <div class="synapse-aurora synapse-aurora-violet" />
    <canvas ref="canvasRef" class="synapse-neural-canvas" />
  </div>
</template>
