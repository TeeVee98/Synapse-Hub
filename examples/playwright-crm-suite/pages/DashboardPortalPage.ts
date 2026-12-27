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
  readonly searchDialog: Locator;
  readonly hubQuery: Locator;
  readonly searchResults: Locator;

  constructor(page: Page, private readonly language: 'vi' | 'en' = 'vi') {
    super(page);
    const vi = language === 'vi';
    this.tablist = page.getByRole('tablist', { name: vi ? 'Điều hướng Synapse Hub' : 'Synapse Hub sections' });
    this.overviewTab = page.getByRole('tab', { name: vi ? 'Tổng quan' : 'Overview' });
    this.kpiTab = page.getByRole('tab', { name: 'KPI' });
    this.skillsTab = page.getByRole('tab', { name: vi ? /kỹ năng/i : /Skills/i });
    this.toolsTab = page.getByRole('tab', { name: vi ? /công cụ/i : /Tools/i });
    this.missionControlTab = page.getByRole('tab', { name: vi ? 'Điều hành' : 'Mission Control' });
    this.chatTab = page.getByRole('tab', { name: vi ? 'Trợ lý QA' : 'QA Chat' });
    this.kpiPanel = page.getByRole('tabpanel', { name: 'KPI' });
    this.chatPanel = page.getByRole('tabpanel', { name: vi ? 'Trợ lý QA' : 'QA Chat' });
    this.skillsSearchInput = page.getByLabel(vi ? 'Tìm kỹ năng' : 'Search skills');
    this.skillsDomainSelect = page.getByLabel(vi ? 'Lọc theo lĩnh vực' : 'Filter skills by domain');
    this.toolsSearchInput = page.getByLabel(vi ? 'Tìm công cụ' : 'Search tools');
    this.toolsCategorySelect = page.getByLabel(vi ? 'Lọc theo nhóm' : 'Filter tools by category');
    this.consoleLog = page.getByRole('log', { name: vi ? 'Nhật ký điều hành kiểm thử' : 'Mission Control output' });
    this.chatInput = page.getByLabel(vi ? 'Nhập yêu cầu kiểm thử' : 'QA agent chat request');
    this.searchDialog = page.getByRole('dialog', { name: vi ? 'Tìm trong Hub' : 'Search Hub' });
    this.hubQuery = this.searchDialog.getByRole('searchbox');
    this.searchResults = this.searchDialog.locator('#hub-results').getByRole('button');
    this.chatLog = page.getByRole('log', { name: vi ? 'Lịch sử trò chuyện QA' : 'QA Agent chat transcript' });
  }

  async openPortal(url: string): Promise<void> {
    const target = new URL(url);
    if (this.language === 'en') target.searchParams.set('lang', 'en');
    await this.page.goto(target.href, { waitUntil: 'domcontentloaded' });
  }

  async quickHintFits(): Promise<boolean> {
    return this.page.locator('#quick-request').evaluate(async (input: HTMLInputElement) => {
      await document.fonts.ready;
      const text = getComputedStyle(input, '::placeholder');
      const box = getComputedStyle(input);
      const context = document.createElement('canvas').getContext('2d');
      if (!context || !input.placeholder) throw new Error('Cannot measure the QA prompt');
      context.font = [text.fontWeight, text.fontSize, text.fontFamily].join(' ');
      const width = input.clientWidth - parseFloat(box.paddingLeft) - parseFloat(box.paddingRight);
      return context.measureText(input.placeholder).width <= width;
    });
  }

  async searchHub(text: string): Promise<void> {
    await this.pressKey('Control+k');
    await this.hubQuery.fill(text);
  }

  async focusOverviewTab(): Promise<void> {
    await this.overviewTab.focus();
  }

  async pressKey(key: string): Promise<void> {
    await this.page.keyboard.press(key);
  }

  private async revealNavigation(): Promise<void> {
    if (!await this.tablist.isVisible()) {
      await this.page.getByRole('button', { name: this.language === 'vi' ? 'Thêm' : 'More', exact: true }).click();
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

  get providerSelect(): Locator {
    return this.chatPanel.getByRole('combobox', {name: 'AI provider'});
  }

  get providerStatus(): Locator {
    return this.chatPanel.locator('#ai-status');
  }

  async enableAnalysis(): Promise<void> {
    await this.openChatTab();
    await this.chatPanel.getByRole('checkbox', {name: /AI analysis/}).check();
  }

  async refreshQuota(): Promise<void> {
    await this.chatPanel.getByRole('button', {name: 'Check quota'}).click();
  }

  get metricCards(): Locator {
    return this.page.locator('#metrics-grid button:visible');
  }

  get trendWindow(): Locator {
    return this.page.getByRole('combobox', {name: 'Time range'});
  }

  async configureOverview(reset: boolean): Promise<void> {
    await this.page.getByRole('button', {name: 'Customize'}).click();
    const dialog = this.page.getByRole('dialog', {name: 'Customize overview'});
    if (reset) {
      await dialog.getByRole('button', {name: 'Reset'}).click();
    } else {
      await dialog.getByRole('button', {name: 'Failed tests up'}).click();
      await dialog.getByRole('checkbox', {name: 'Hours saved'}).uncheck();
    }
    await dialog.getByRole('button', {name: 'Save layout'}).click();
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
