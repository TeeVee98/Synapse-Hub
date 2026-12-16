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

interface SiteStats {
  version: string
  major_version: string
  skills_count: number
  domains_count: number
  core_cli_count: number
  namespaces_count: number
  quality_gates_count: number
  adr_count: number
  docs_pages_count: number
}

const defaultSiteStats: SiteStats = {
  version: '0.0.0',
  major_version: '0',
  skills_count: 51,
  domains_count: 11,
  core_cli_count: 14,
  namespaces_count: 4,
  quality_gates_count: 11,
  adr_count: 61,
  docs_pages_count: 20,
}

const siteStatsPath = path.resolve(__dirname, '../generated/site-stats.json')
const siteStats: SiteStats = fs.existsSync(siteStatsPath)
  ? { ...defaultSiteStats, ...JSON.parse(fs.readFileSync(siteStatsPath, 'utf-8')) }
  : defaultSiteStats

const statTokens: Record<string, string> = {
  version: String(siteStats.version),
  major_version: String(siteStats.major_version),
  skills_count: String(siteStats.skills_count),
  domains_count: String(siteStats.domains_count),
  cli_count: String(siteStats.core_cli_count),
  core_cli_count: String(siteStats.core_cli_count),
  namespaces_count: String(siteStats.namespaces_count),
  gates_count: String(siteStats.quality_gates_count),
  quality_gates_count: String(siteStats.quality_gates_count),
  adr_count: String(siteStats.adr_count),
  docs_pages_count: String(siteStats.docs_pages_count),
}

function interpolateStats<T>(value: T): T {
  if (typeof value === 'string') {
    return value.replace(/\{([a-z_]+)\}/g, (full, key: string) =>
      Object.prototype.hasOwnProperty.call(statTokens, key) ? statTokens[key] : full
    ) as unknown as T
  }
  if (Array.isArray(value)) {
    return value.map((item) => interpolateStats(item)) as unknown as T
  }
  if (value && typeof value === 'object') {
    const out: Record<string, unknown> = {}
    for (const [k, v] of Object.entries(value as Record<string, unknown>)) {
      out[k] = interpolateStats(v)
    }
    return out as T
  }
  return value
}

const viI18nPath = path.resolve(__dirname, '../i18n/vi.json')
const viI18n = fs.existsSync(viI18nPath)
  ? JSON.parse(fs.readFileSync(viI18nPath, 'utf-8'))
  : { site: {}, nav: {}, ui: {} }

const versionNavItem = {
  text: `v${siteStats.version}`,
  link: `https://github.com/TeeVee98/Synapse-Hub/releases/tag/v${siteStats.version}`,
}

export default defineConfig({
  title: 'Synapse Hub',
  description: interpolateStats(
    'Enterprise AI QA Intelligence Hub — {skills_count} Skills, {gates_count} DoD Quality Gates, {cli_count} Core CLI & SARIF Code Scanning (v{version})'
  ),
  base: '/Synapse-Hub/',
  cleanUrls: true,
  lastUpdated: true,
  ignoreDeadLinks: true,
  srcExclude: ['i18n/**'],
  transformPageData(pageData) {
    if (pageData.frontmatter) {
      pageData.frontmatter = interpolateStats(pageData.frontmatter)
    }
  },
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
          { text: 'Quick Lookup', link: '/#interactive-playground' },
          { text: 'Skills', link: '/skills/' },
          { text: 'CLI', link: '/cli/' },
          { text: 'Guides', link: '/guide/quickstart' },
          { text: 'ADRs', link: '/adr/' },
          { text: 'Feedback', link: 'https://github.com/TeeVee98/Synapse-Hub/discussions' },
          versionNavItem,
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
      description: interpolateStats(viI18n.site?.description || 'Enterprise AI QA Intelligence Hub'),
      themeConfig: {
        nav: [
          { text: viI18n.nav?.playground || 'Tra cứu nhanh', link: '/vi/#interactive-playground' },
          { text: viI18n.nav?.skills || 'Skills', link: '/vi/skills/' },
          { text: viI18n.nav?.cli || 'CLI', link: '/vi/cli/' },
          { text: viI18n.nav?.guides || 'Guides', link: '/vi/guide/quickstart' },
          { text: viI18n.nav?.architecture || 'Architecture', link: '/vi/guide/architecture' },
          { text: viI18n.nav?.adrs || 'ADRs', link: '/vi/adr/' },
          { text: viI18n.nav?.feedback || 'Feedback', link: 'https://github.com/TeeVee98/Synapse-Hub/discussions' },
          versionNavItem,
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
        locales: {
          vi: {
            translations: viI18n.search || {},
          },
        },
      },
    },
    socialLinks: [
      { icon: 'github', link: 'https://github.com/TeeVee98/Synapse-Hub' },
    ],
  },
})
