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

export default defineConfig({
  title: 'Synapse Hub',
  description: 'Enterprise AI QA Intelligence Hub — 51 Skills, 11 DoD Quality Gates, 14 Core CLI & SARIF Code Scanning',
  base: '/Synapse-Hub/',
  cleanUrls: true,
  lastUpdated: true,
  ignoreDeadLinks: true,
  rewrites: {
    'generated/(.*)': '(.*)',
  },
  locales: {
    root: {
      label: 'English',
      lang: 'en-US',
    },
    vi: {
      label: 'Tiếng Việt',
      lang: 'vi-VN',
      link: '/vi/guide/quickstart',
    },
  },
  themeConfig: {
    search: {
      provider: 'local',
      options: {
        detailedView: true,
      },
    },
    nav: [
      { text: 'Playground', link: '/#interactive-playground' },
      { text: '51 Skills', link: '/skills/' },
      { text: '14 Core CLI', link: '/cli/' },
      { text: 'Guides', link: '/guide/quickstart' },
      { text: 'ADRs', link: '/adr/' },
      { text: 'Tiếng Việt', link: '/vi/guide/quickstart' },
    ],
    sidebar: loadedSidebar,
    socialLinks: [
      { icon: 'github', link: 'https://github.com/TeeVee98/Synapse-Hub' },
    ],
    editLink: {
      pattern: 'https://github.com/TeeVee98/Synapse-Hub/edit/main/docs/:path',
      text: 'Edit on GitHub',
    },
    footer: {
      message: 'Released under the MIT License.',
      copyright: 'Copyright © 2026 Thế Vị (@TeeVee98) — Synapse-Hub',
    },
  },
})
