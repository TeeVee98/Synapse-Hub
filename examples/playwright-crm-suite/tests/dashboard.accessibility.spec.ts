// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

/**
 * Real Browser Accessibility & Keyboard Navigation Suite for Synapse Hub Dashboard.
 * Follows Clean POM Flat Architecture via DashboardPortalPage (zero raw locators in test script).
 */

import { test, expect } from '@playwright/test';
import { execFileSync } from 'child_process';
import * as fs from 'fs';
import * as http from 'http';
import * as os from 'os';
import * as path from 'path';
import { DashboardPortalPage } from '../pages/DashboardPortalPage';

const REPO_ROOT = path.resolve(__dirname, '..', '..', '..');
const SERVE_DASHBOARD_SCRIPT = path.join(REPO_ROOT, 'tools', 'dashboard', 'serve_dashboard.py');

let server: http.Server;
let dashboardUrl = '';
let tempHtmlPath = '';

test.describe('Synapse Hub Dashboard — Real Browser Accessibility & WAI-ARIA', () => {
  test.beforeAll(async () => {
    tempHtmlPath = path.join(os.tmpdir(), `synapse_dashboard_a11y_${Date.now()}.html`);
    const pythonCmd = process.platform === 'win32' ? 'python' : 'python3';
    execFileSync(pythonCmd, [SERVE_DASHBOARD_SCRIPT, '--export', tempHtmlPath], {
      cwd: REPO_ROOT,
      stdio: 'pipe',
    });
    const htmlContent = fs.readFileSync(tempHtmlPath, 'utf-8');

    server = http.createServer((req, res) => {
      if (req.url === '/api/status') {
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ status: 'ok' }));
        return;
      }
      if (req.url && req.url.startsWith('/api/jobs/latest')) {
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({}));
        return;
      }
      res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
      res.end(htmlContent);
    });

    await new Promise<void>((resolve) => {
      server.listen(0, '127.0.0.1', () => {
        const addr = server.address();
        if (addr && typeof addr === 'object') {
          dashboardUrl = `http://127.0.0.1:${addr.port}/`;
        }
        resolve();
      });
    });
  });

  test.afterAll(async () => {
    if (server) {
      await new Promise<void>((resolve) => server.close(() => resolve()));
    }
    if (tempHtmlPath && fs.existsSync(tempHtmlPath)) {
      fs.unlinkSync(tempHtmlPath);
    }
  });

  for (const language of ['vi', 'en'] as const) {
    test.describe(language, () => {
      test('keyboard-only WAI-ARIA tablist navigation (ArrowRight, ArrowLeft, Home, End)', async ({ page }) => {
        const portal = new DashboardPortalPage(page, language);
        await portal.openPortal(dashboardUrl);

        await expect(portal.tablist).toBeVisible();
        await expect(portal.overviewTab).toHaveAttribute('aria-selected', 'true');
        await portal.focusOverviewTab();

        await portal.pressKey('ArrowRight');
        await expect(portal.kpiTab).toHaveAttribute('aria-selected', 'true');
        await expect(portal.kpiTab).toBeFocused();
        await expect(portal.kpiPanel).toBeVisible();

        await portal.pressKey('End');
        await expect(portal.chatTab).toHaveAttribute('aria-selected', 'true');
        await expect(portal.chatPanel).toBeVisible();

        await portal.pressKey('Home');
        await expect(portal.overviewTab).toHaveAttribute('aria-selected', 'true');

        await portal.pressKey('ArrowLeft');
        await expect(portal.chatTab).toHaveAttribute('aria-selected', 'true');
      });

      test('accessible form labels, live regions, reduced motion, and 200% zoom reflow', async ({ page }) => {
        const portal = new DashboardPortalPage(page, language);
        await page.emulateMedia({ reducedMotion: 'reduce' });
        await page.setViewportSize({ width: 640, height: 900 });
        await portal.openPortal(dashboardUrl);

        await portal.openSkillsTab();
        await expect(portal.skillsSearchInput).toBeVisible();
        await expect(portal.skillsDomainSelect).toBeVisible();

        await portal.openToolsTab();
        await expect(portal.toolsSearchInput).toBeVisible();
        await expect(portal.toolsCategorySelect).toBeVisible();

        await portal.openMissionControlTab();
        await expect(portal.consoleLog).toBeVisible();
        await expect(portal.consoleLog).toHaveAttribute('aria-live', 'polite');

        await portal.openChatTab();
        await expect(portal.chatInput).toBeVisible();
        await expect(portal.chatLog).toBeVisible();
        await expect(portal.chatLog).toHaveAttribute('aria-live', 'polite');

        expect(await portal.hasSevereHorizontalOverflow(24)).toBe(false);
      });
    });
  }

  test('global search handles empty matches, Escape and keyboard navigation', async ({ page }) => {
    const portal = new DashboardPortalPage(page, 'en');
    await portal.openPortal(dashboardUrl);
    await portal.searchHub('no-such-hub-command-000');
    await expect(portal.hubQuery).toBeFocused();
    await expect(portal.searchResults).toHaveCount(0);
    await portal.pressKey('Escape');
    await expect(portal.searchDialog).toBeHidden();
    await portal.searchHub('KPI');
    await portal.pressKey('ArrowDown');
    await expect(portal.searchResults.first()).toBeFocused();
    await portal.pressKey('Enter');
    await expect(portal.searchDialog).toBeHidden();
    await expect(portal.kpiPanel).toBeVisible();
  });

  for (const language of ['vi', 'en'] as const) {
    test(`quick QA hint fits narrow screens (${language})`, async ({ page }) => {
      const portal = new DashboardPortalPage(page, language);
      await page.setViewportSize({ width: 320, height: 844 });
      await portal.openPortal(dashboardUrl);
      expect(await portal.quickHintFits()).toBe(true);
      await page.setViewportSize({ width: 390, height: 844 });
      expect(await portal.quickHintFits()).toBe(true);
    });
  }

  test('analysis is opt-in, quota checks never submit a draft, and context stays with the selected CLI', async ({ page }) => {
    const portal = new DashboardPortalPage(page, 'en');
    const calls: Array<{op: string; provider: string; context?: string[]; message?: string}> = [];
    await page.route('**/api/portal', async route => {
      const data = route.request().postDataJSON();
      calls.push(data);
      const json = data.op === 'status'
        ? {state: 'ready', limits: [{group: 'Test', window: '5h', remaining: 65}]}
        : {state: 'ready', status: 'SUCCESS', model: data.provider, reply: 'OK', reply_vi: 'OK', reply_en: 'OK'};
      await route.fulfill({json});
    });
    await portal.openPortal(dashboardUrl);
    await portal.enableAnalysis();
    await expect(portal.providerSelect).toHaveValue('apple');
    expect(calls).toHaveLength(0);
    await portal.chatInput.fill('first question');
    for (const provider of ['agy_cli', 'codex_cli']) {
      await portal.providerSelect.selectOption(provider);
      await expect(portal.providerStatus).toContainText('65%');
      await portal.refreshQuota();
      await expect(portal.providerStatus).toContainText('65%');
      expect(calls.slice(-2)).toEqual([{provider, op: 'status'}, {provider, op: 'status'}]);
      await portal.chatInput.press('Enter');
      await expect(portal.chatInput).toHaveValue('');
      expect(calls.at(-1)).toMatchObject({provider, op: 'ask', context: []});
      await portal.chatInput.fill('second question');
    }
    expect(calls).toHaveLength(6);
    await expect(portal.chatLog).toContainText('OK');
  });

  test('reordered metrics and daily range survive reload and reset', async ({ page }) => {
    const portal = new DashboardPortalPage(page, 'en');
    await portal.openPortal(dashboardUrl);
    await portal.trendWindow.selectOption('90');
    await portal.configureOverview(false);
    await expect(portal.metricCards).toHaveCount(3);
    await page.reload();
    await expect(portal.metricCards.nth(1)).toContainText('Failed tests');
    await expect(portal.trendWindow).toHaveValue('90');
    await portal.configureOverview(true);
    await expect(portal.metricCards).toHaveCount(4);
    await expect(portal.metricCards.nth(1)).toContainText('Tests passed');
    await expect(portal.trendWindow).toHaveValue('0');
  });

  test('theme persistence, narrow navigation and offline report boundaries', async ({ page }) => {
    const portal = new DashboardPortalPage(page, 'en');
    await page.setViewportSize({width: 320, height: 844});
    await portal.openPortal(dashboardUrl);
    await portal.chooseTheme('dark');
    expect(await portal.background()).toBe('rgb(8, 13, 23)');
    await portal.chooseTheme('light');
    await portal.openToolsTab();
    await page.reload();
    expect(await portal.background()).toBe('rgb(246, 249, 253)');
    await expect(portal.toolsSearchInput).toBeVisible();
    await portal.toolsSearchInput.fill('  verify_all  ');
    await expect(portal.toolsSearchInput).toHaveValue('  verify_all  ');
    await portal.openChatTab();
    await portal.chatInput.fill('private-draft');
    expect(await portal.hasSevereHorizontalOverflow(0)).toBe(false);
    const report = await portal.exportReport();
    expect(report).toContain('charset="utf-8"');
    expect(report).toContain('Quality gates');
    expect(report).not.toMatch(/private-draft|chat-messages|console-output|<script|\/api\/|onclick|127\.0\.0\.1/);
  });
});
