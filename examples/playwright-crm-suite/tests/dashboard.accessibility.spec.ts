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
