// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
// Runnable Playwright v1.66+ Clean POM example: conditional deferred retries, ARIA snapshot, and virtual clock.

import { defineConfig, expect, type Locator, type Page } from '@playwright/test';

export const playwright2026Config = defineConfig({
  workers: 4,
  retryStrategy: 'deferred',
  retries: [
    { count: 0 },
    { count: 2, condition: /Target crashed|worker process exited unexpectedly|ETIMEDOUT/ },
  ],
});

/** Clean POM Page Class encapsulating semantic locators and virtual-clock journeys. */
export class SettingsPage {
  private readonly mainRegion: Locator;
  private readonly sessionAlert: Locator;

  constructor(private readonly page: Page) {
    this.mainRegion = page.getByRole('main');
    this.sessionAlert = page.getByRole('alert');
  }

  async openWithVirtualClock(isoTimestamp = '2026-12-16T09:00:00Z'): Promise<void> {
    await this.page.clock.install({ time: new Date(isoTimestamp) });
    await this.page.goto('/settings', { waitUntil: 'domcontentloaded' });
  }

  async assertSettingsAriaContract(): Promise<void> {
    await expect(this.mainRegion).toMatchAriaSnapshot(`
      - main:
        - heading "Account Settings" [level=1]
        - button "Save changes"
    `);
  }

  async fastForwardAndAssertSessionExpiry(duration = '30:00'): Promise<void> {
    await this.page.clock.fastForward(duration);
    await expect(this.sessionAlert).toContainText('Session expired');
  }
}
