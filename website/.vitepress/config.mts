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
  skills_count: JSON.parse(fs.readFileSync(path.resolve(__dirname, '../../skills_index.json'), 'utf-8')).skills.length,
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

const skillsCatalogPath = path.resolve(__dirname, '../generated/skills-catalog.json')
const skillsPathById: Record<string, string> = {}
if (fs.existsSync(skillsCatalogPath)) {
  const loadedSkills = JSON.parse(fs.readFileSync(skillsCatalogPath, 'utf-8')) as Array<{ id: string; path: string }>
  for (const sk of loadedSkills) {
    if (sk.id && sk.path) skillsPathById[sk.id] = sk.path
  }
}

const GUIDE_SOURCE_MAP: Record<string, { en: string; vi: string }> = {
  quickstart: { en: 'docs/guides/QC_QUICKSTART.en.md', vi: 'docs/guides/QC_QUICKSTART.md' },
  architecture: { en: 'docs/ARCHITECTURE.en.md', vi: 'docs/ARCHITECTURE.md' },
  'quality-gates': { en: 'docs/reference/QUALITY_GATES.en.md', vi: 'docs/reference/QUALITY_GATES.md' },
  'ci-cd-integration': { en: 'docs/guides/CI_CD_INTEGRATION.en.md', vi: 'docs/guides/CI_CD_INTEGRATION.md' },
  'cli-reference': { en: 'docs/CLI_REFERENCE.en.md', vi: 'docs/CLI_REFERENCE.md' },
  'mcp-setup': { en: 'docs/guides/MCP_SETUP.en.md', vi: 'docs/guides/MCP_SETUP.md' },
  contributing: { en: 'docs/CONTRIBUTING.en.md', vi: 'docs/CONTRIBUTING.md' },
  invariants: { en: 'docs/INVARIANTS.md', vi: 'website/i18n/guides-vi/invariants.md' },
  'client-matrix': { en: 'docs/CLIENT_SUPPORT_MATRIX.md', vi: 'website/i18n/guides-vi/client-matrix.md' },
  'agent-roles': { en: 'docs/reference/AGENT_ROLES.md', vi: 'website/i18n/guides-vi/agent-roles.md' },
}

function computeRepoSourcePath(filePath: string): string {
  const norm = filePath.replace(/\\/g, '/').replace(/^generated\//, '')

  if (norm === 'index.md' || norm === 'vi/index.md') {
    return `website/${norm}`
  }

  const guideMatch = norm.match(/^(vi\/)?guide\/([^/]+)\.md$/)
  if (guideMatch) {
    const isVi = Boolean(guideMatch[1])
    const slug = guideMatch[2]
    const mapped = GUIDE_SOURCE_MAP[slug]
    if (mapped) return isVi ? mapped.vi : mapped.en
  }

  const skillMatch = norm.match(/^(vi\/)?skills\/([^/]+)\.md$/)
  if (skillMatch) {
    const isVi = Boolean(skillMatch[1])
    const id = skillMatch[2]
    if (id === 'index') return 'skills_index.json'
    if (isVi) return `website/i18n/skills-vi/${id}.md`
    return skillsPathById[id] || `skills/${id}/SKILL.md`
  }

  const adrMatch = norm.match(/^(vi\/)?adr\/([^/]+)\.md$/)
  if (adrMatch) {
    const isVi = Boolean(adrMatch[1])
    const stem = adrMatch[2]
    if (stem === 'index') return 'docs/adr/README.md'
    if (isVi) return `website/i18n/adrs-vi/${stem}.md`
    return `docs/adr/${stem}.md`
  }

  if (norm === 'cli/index.md' || norm === 'vi/cli/index.md') {
    return 'tools/core/cli_specs.json'
  }

  return `website/${norm}`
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
    } else {
      pageData.frontmatter = {}
    }
    pageData.frontmatter._editPath = computeRepoSourcePath(pageData.filePath)
  },
  head: [
    ['link', { rel: 'icon', type: 'image/svg+xml', href: '/Synapse-Hub/logo.svg' }],
    ['meta', { name: 'theme-color', content: '#006C6A' }],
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
          pattern: ({ filePath, frontmatter }) =>
            `https://github.com/TeeVee98/Synapse-Hub/edit/main/${frontmatter?._editPath || filePath.replace(/^generated\//, '')}`,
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
          pattern: ({ filePath, frontmatter }) =>
            `https://github.com/TeeVee98/Synapse-Hub/edit/main/${frontmatter?._editPath || filePath.replace(/^generated\//, '')}`,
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
