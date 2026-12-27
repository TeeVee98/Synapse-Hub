<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

<script setup lang="ts">
import { withBase } from 'vitepress'
import icons from '../../../../assets/design/icons.json'

const satellites = [
  { x: 159, y: 90, wire: 'M181 90H205L256 141', icon: icons.terminal, color: 'var(--hub-brand)' },
  { x: 437, y: 69, wire: 'M415 69H390L348 127', icon: icons.shield, color: 'var(--hub-active)' },
  { x: 473, y: 249, wire: 'M451 249H415L365 209', icon: icons.automation, color: 'var(--hub-ai)' },
  { x: 192, y: 276, wire: 'M214 276H235L274 231', icon: icons.flask, color: 'var(--hub-active)' },
]
</script>

<template>
  <svg class="neural-field" viewBox="0 0 600 360" aria-hidden="true" focusable="false">
    <defs>
      <linearGradient id="signal">
        <stop stop-color="var(--hub-brand)" stop-opacity="0"/>
        <stop offset=".26" stop-color="var(--hub-brand)"/>
        <stop offset=".52" stop-color="var(--hub-active)"/>
        <stop offset=".77" stop-color="var(--hub-ai)"/>
        <stop offset="1" stop-color="var(--hub-ai)" stop-opacity="0"/>
      </linearGradient>
      <pattern id="pins" width="18" height="18" patternUnits="userSpaceOnUse">
        <circle cx="9" cy="9" r=".95" fill="var(--hub-muted)"/>
      </pattern>
      <radialGradient id="fade"><stop stop-color="white"/><stop offset="1" stop-color="white" stop-opacity="0"/></radialGradient>
      <mask id="edge"><ellipse cx="310" cy="180" rx="340" ry="190" fill="url(#fade)"/></mask>
    </defs>
    <rect width="600" height="360" fill="url(#pins)" mask="url(#edge)" opacity=".55"/>
    <g stroke="url(#signal)" fill="none">
      <path v-for="i in 21" :key="i" stroke-width=".85" :opacity="i % 5 ? .24 : .55"
        :d="`M-40 ${98+i*6} C110 ${385-i*11} 161 ${18+i*7} 310 180 S520 ${346-i*13} 680 ${94+i*6}`" />
      <circle cx="310" cy="180" r="95" opacity=".65"/>
      <circle cx="310" cy="180" r="117" stroke-dasharray="2 6"/>
      <ellipse cx="310" cy="180" rx="187" ry="130" transform="rotate(-15 310 180)" opacity=".6"/>
      <ellipse cx="310" cy="180" rx="203" ry="126" transform="rotate(18 310 180)" stroke-dasharray="4 6" opacity=".7"/>
    </g>
    <g v-for="(node, i) in satellites" :key="node.x" :color="node.color" :style="{ '--delay': (180 + i * 170) + 'ms' }">
      <path :d="node.wire" stroke="currentColor" fill="none" opacity=".56"/>
      <path class="pulse" :d="node.wire" pathLength="100" stroke="currentColor" stroke-width="2.5"
        stroke-linecap="round" fill="none" opacity="0"/>
      <g :transform="`translate(${node.x} ${node.y})`">
        <g class="satellite">
          <rect x="-22" y="-22" width="44" height="44" rx="13" fill="var(--hub-panel)" stroke="currentColor"/>
          <path transform="translate(-12 -12)" :d="node.icon" stroke="currentColor" stroke-width="1.7" fill="none" stroke-linejoin="round" stroke-linecap="round"/>
        </g>
      </g>
    </g>
    <g fill="var(--hub-active)">
      <circle cx="310" cy="85" r="4"/><circle cx="402" cy="279" r="3"/>
      <circle cx="220" cy="212" r="3" fill="var(--hub-brand)"/>
      <circle cx="392" cy="227" r="4" fill="var(--hub-ai)"/>
    </g>
    <circle class="echo" cx="310" cy="180" r="80" stroke="var(--hub-brand)" fill="none" opacity="0"/>
    <rect class="halo" x="249" y="119" width="122" height="122" rx="30" fill="var(--hub-brand)" opacity="0"/>
    <image :href="withBase('/logo.svg')" x="249" y="119" width="122" height="122"/>
  </svg>
</template>

<style scoped>
.neural-field {
  width: 100%;
  overflow: visible;
  background: radial-gradient(ellipse, var(--vp-c-brand-soft), transparent 66%);
}
image { filter: drop-shadow(0 10px 18px #14254645); }
@media (prefers-reduced-motion: no-preference) {
  .in-view .satellite { animation: lift 1.45s ease-in-out var(--delay); }
  .in-view .pulse {
    stroke-dasharray: 16 110;
    filter: drop-shadow(0 0 3px currentColor);
    animation: transmit .82s cubic-bezier(.35,0,.65,1) var(--delay);
  }
  .in-view :is(image, .echo) { transform-box: fill-box; transform-origin: center; }
  .in-view image { animation: breathe 2s ease-in-out .8s; }
  .in-view .halo { filter: blur(15px); animation: illuminate 2s ease-in-out .8s; }
  .in-view .echo { animation: expand 1.35s ease-out 1.1s; }
  @keyframes lift { 45% { transform: translateY(-3px); } }
  @keyframes transmit {
    from { stroke-dashoffset: 16; opacity: 0; }
    15%, 80% { opacity: 1; }
    to { stroke-dashoffset: -100; opacity: 0; }
  }
  @keyframes breathe { 40% { transform: scale(1.045); } }
  @keyframes illuminate { 40% { opacity: .65; } }
  @keyframes expand {
    from { transform: scale(.96); opacity: 0; }
    22% { opacity: .6; }
    to { transform: scale(1.48); opacity: 0; }
  }
}
</style>
