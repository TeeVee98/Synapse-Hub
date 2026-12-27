// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

import { Locator, Page } from '@playwright/test';
import { BasePage } from './BasePage';

/**
 * Clean POM Page Class for the Synapse Hub Unified Observability Dashboard.
 * Encapsulates all WAI-ARIA tablist, form-control, and live-region locators.
 */
export class DashboardPortalPage extends BasePage {
  readonly tablist: Locator;
  readonly overviewTab: Locator;
  readonly kpiTab: Locator;
  readonly skillsTab: Locator;
  readonly toolsTab: Locator;
  readonly missionControlTab: Locator;
  readonly chatTab: Locator;
  readonly kpiPanel: Locator;
  readonly chatPanel: Locator;
  readonly skillsSearchInput: Locator;
  readonly skillsDomainSelect: Locator;
  readonly toolsSearchInput: Locator;
  readonly toolsCategorySelect: Locator;
  readonly consoleLog: Locator;
  readonly chatInput: Locator;
  readonly chatLog: Locator;

  constructor(page: Page) {
    super(page);
    this.tablist = page.getByRole('tablist', { name: /Synapse Hub sections/i });
    this.overviewTab = page.getByRole('tab', { name: /Overview/i });
    this.kpiTab = page.getByRole('tab', { name: /^KPI$/i });
    this.skillsTab = page.getByRole('tab', { name: /Skills/i });
    this.toolsTab = page.getByRole('tab', { name: /Tools/i });
    this.missionControlTab = page.getByRole('tab', { name: /Mission Control/i });
    this.chatTab = page.getByRole('tab', { name: /^QA Chat$/i });
    this.kpiPanel = page.getByRole('tabpanel', { name: /^KPI$/i });
    this.chatPanel = page.getByRole('tabpanel', { name: /^QA Chat$/i });
    this.skillsSearchInput = page.getByLabel(/Search skills/i);
    this.skillsDomainSelect = page.getByLabel(/Filter skills by domain/i);
    this.toolsSearchInput = page.getByLabel(/Search tools/i);
    this.toolsCategorySelect = page.getByLabel(/Filter tools by category/i);
    this.consoleLog = page.getByRole('log', { name: /Mission Control output/i });
    this.chatInput = page.getByLabel(/QA agent chat request/i);
    this.chatLog = page.getByRole('log', { name: /QA Agent chat transcript/i });
  }

  async openPortal(url: string): Promise<void> {
    const target = new URL(url);
    target.searchParams.set('lang', 'en');
    await this.page.goto(target.toString(), { waitUntil: 'domcontentloaded' });
  }

  async focusOverviewTab(): Promise<void> {
    await this.overviewTab.focus();
  }

  async pressKey(key: string): Promise<void> {
    await this.page.keyboard.press(key);
  }

  private async revealNavigation(): Promise<void> {
    if (!await this.tablist.isVisible()) {
      await this.page.getByRole('button', { name: 'More', exact: true }).click();
    }
  }

  async openSkillsTab(): Promise<void> {
    await this.revealNavigation();
    await this.skillsTab.click();
  }

  async openToolsTab(): Promise<void> {
    await this.revealNavigation();
    await this.toolsTab.click();
  }

  async openMissionControlTab(): Promise<void> {
    await this.revealNavigation();
    await this.missionControlTab.click();
  }

  async openChatTab(): Promise<void> {
    await this.revealNavigation();
    await this.chatTab.click();
  }

  async chooseTheme(mode: 'light' | 'dark' | 'system'): Promise<void> {
    await this.page.getByRole('combobox', { name: 'Theme' }).selectOption(mode);
  }

  async background(): Promise<string> {
    return this.page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  }

  async exportReport(): Promise<string> {
    await this.page.getByText('Export', { exact: true }).click();
    await this.page.getByRole('button', { name: 'Download HTML' }).click();
    const download = this.page.waitForEvent('download');
    await this.page.getByRole('button', { name: 'Save HTML' }).click();
    const stream = await (await download).createReadStream();
    const chunks: Buffer[] = [];
    for await (const chunk of stream) chunks.push(chunk);
    return Buffer.concat(chunks).toString('utf8');
  }

  async hasSevereHorizontalOverflow(tolerancePx: number = 24): Promise<boolean> {
    return this.page.evaluate((tol) => {
      return document.documentElement.scrollWidth > window.innerWidth + tol;
    }, tolerancePx);
  }
}
