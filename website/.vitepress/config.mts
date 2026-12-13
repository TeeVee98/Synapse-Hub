// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vitepress'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const sidebarPath = path.resolve(__dirname, '../generated/sidebar.json')
const loadedSidebar = fs.existsSync(sidebarPath)
  ? JSON.parse(fs.readFileSync(sidebarPath, 'utf-8'))
  : {}

const viI18nPath = path.resolve(__dirname, '../i18n/vi.json')
const viI18n = fs.existsSync(viI18nPath)
  ? JSON.parse(fs.readFileSync(viI18nPath, 'utf-8'))
  : { site: {}, nav: {}, ui: {} }

export default defineConfig({
  title: 'Synapse Hub',
  description: 'Enterprise AI QA Intelligence Hub — 51 Skills, 11 DoD Quality Gates, 14 Core CLI & SARIF Code Scanning',
  base: '/Synapse-Hub/',
  cleanUrls: true,
  lastUpdated: true,
  ignoreDeadLinks: true,
  head: [
    ['link', { rel: 'icon', type: 'image/svg+xml', href: '/Synapse-Hub/logo.svg' }],
    ['meta', { name: 'theme-color', content: '#2563eb' }],
  ],
  rewrites: {
    'generated/(.*)': '(.*)',
  },
  locales: {
    root: {
      label: 'English',
      lang: 'en-US',
      themeConfig: {
        nav: [
          { text: 'Playground', link: '/#interactive-playground' },
          { text: '51 Skills', link: '/skills/' },
          { text: '14 Core CLI', link: '/cli/' },
          { text: 'Guides', link: '/guide/quickstart' },
          { text: 'ADRs', link: '/adr/' },
          { text: 'Tiếng Việt', link: '/vi/' },
        ],
        sidebar: {
          '/guide/': loadedSidebar['/guide/'] || [],
          '/skills/': loadedSidebar['/skills/'] || [],
          '/cli/': loadedSidebar['/cli/'] || [],
          '/adr/': loadedSidebar['/adr/'] || [],
        },
        editLink: {
          pattern: 'https://github.com/TeeVee98/Synapse-Hub/edit/main/docs/:path',
          text: 'Edit on GitHub',
        },
        footer: {
          message: 'Released under the MIT License.',
          copyright: 'Copyright © 2026 Thế Vị (@TeeVee98) — Synapse-Hub',
        },
      },
    },
    vi: {
      label: 'Tiếng Việt',
      lang: 'vi-VN',
      link: '/vi/',
      title: 'Synapse Hub',
      description: viI18n.site?.description || 'Enterprise AI QA Intelligence Hub',
      themeConfig: {
        nav: [
          { text: viI18n.nav?.playground || 'Playground', link: '/vi/#interactive-playground' },
          { text: viI18n.nav?.skills || '51 Skills', link: '/vi/skills/' },
          { text: viI18n.nav?.cli || '14 Core CLI', link: '/vi/cli/' },
          { text: viI18n.nav?.guides || 'Guides', link: '/vi/guide/quickstart' },
          { text: viI18n.nav?.architecture || 'Architecture', link: '/vi/guide/architecture' },
          { text: viI18n.nav?.adrs || 'ADRs', link: '/vi/adr/' },
          { text: viI18n.nav?.switch_en || 'English', link: '/' },
        ],
        sidebar: {
          '/vi/guide/': loadedSidebar['/vi/guide/'] || [],
          '/vi/skills/': loadedSidebar['/vi/skills/'] || [],
          '/vi/cli/': loadedSidebar['/vi/cli/'] || [],
          '/vi/adr/': loadedSidebar['/vi/adr/'] || [],
        },
        outline: {
          label: viI18n.ui?.outline_label || 'On this page',
        },
        docFooter: {
          prev: viI18n.ui?.prev_page || 'Previous',
          next: viI18n.ui?.next_page || 'Next',
        },
        darkModeSwitchLabel: viI18n.ui?.dark_mode || 'Appearance',
        lightModeSwitchTitle: viI18n.ui?.light_mode_title || 'Light theme',
        darkModeSwitchTitle: viI18n.ui?.dark_mode_title || 'Dark theme',
        sidebarMenuLabel: viI18n.ui?.sidebar_menu || 'Menu',
        returnToTopLabel: viI18n.ui?.return_to_top || 'Return to top',
        langMenuLabel: viI18n.ui?.lang_menu || 'Change language',
        lastUpdated: {
          text: viI18n.ui?.last_updated || 'Last updated',
        },
        editLink: {
          pattern: 'https://github.com/TeeVee98/Synapse-Hub/edit/main/docs/:path',
          text: viI18n.ui?.edit_link || 'Edit on GitHub',
        },
        footer: {
          message: viI18n.ui?.footer_message || 'Released under the MIT License.',
          copyright: 'Copyright © 2026 Thế Vị (@TeeVee98) — Synapse-Hub',
        },
      },
    },
  },
  themeConfig: {
    logo: '/logo.svg',
    search: {
      provider: 'local',
      options: {
        detailedView: true,
      },
    },
    socialLinks: [
      { icon: 'github', link: 'https://github.com/TeeVee98/Synapse-Hub' },
    ],
  },
})
