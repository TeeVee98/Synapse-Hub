// SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
// SPDX-License-Identifier: MIT

import { defineConfig, devices } from '@playwright/test';

const webMode = (process.env.SYNAPSE_WEB_MODE || 'offline').trim().toLowerCase();
if (!['offline', 'mock', 'staging'].includes(webMode)) {
  throw new Error('Unsupported SYNAPSE_WEB_MODE');
}
const live = webMode === 'staging';
const stagingBaseUrl = (process.env.BASE_URL || '').trim().replace(/\/+$/, '');
if (live && !/^https?:\/\/[^\s/?#@]+$/i.test(stagingBaseUrl)) {
  throw new Error('SYNAPSE_WEB_MODE=staging requires an explicit BASE_URL staging target');
}
if (live && process.env.CRM_BASE_URL && process.env.CRM_BASE_URL.trim().replace(/\/+$/, '') !== stagingBaseUrl) {
  throw new Error('CRM_BASE_URL and BASE_URL must match');
}
if (process.env.SYNAPSE_RC === '1' && (!live || !process.env.CRM_USER?.trim() || !process.env.CRM_PASS)) {
  throw new Error('Release validation requires staging and explicit CRM credentials');
}

export default defineConfig({
  testDir: './tests',
  grep: live ? /@live|@dual/ : undefined,
  grepInvert: live ? undefined : /@live/,
  fullyParallel: false, // Run sequentially to prevent race conditions on shared demo CRM
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 0,
  workers: 1, // Single worker to preserve clean state transition and avoid CRM rate limits
  timeout: process.env.CI ? 90000 : 30000,
  expect: {
    timeout: 10000
  },
  reporter: [
    ['list'],
    ['html', { open: 'never' }],
    ['junit', { outputFile: 'reports/junit.xml' }]
  ],
  use: {
    baseURL: live ? stagingBaseUrl : 'http://127.0.0.1',
    storageState: live ? process.env.SYNAPSE_AUTH_STATE || undefined : undefined,
    // Local fixture servers and page.route fulfillments must never fall back to public hosts.
    proxy: live ? undefined : { server: 'http://127.0.0.1:1', bypass: '127.0.0.1,localhost' },
    actionTimeout: 20000,
    navigationTimeout: 30000,
    trace: 'on-first-retry',
    screenshot: 'only-on-failure',
    video: process.env.CI ? 'off' : 'retain-on-failure',
    headless: true,
    viewport: { width: 1920, height: 1080 }
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] }
    },
    {
      name: 'firefox',
      use: { ...devices['Desktop Firefox'] }
    },
    {
      name: 'webkit',
      use: { ...devices['Desktop Safari'] }
    }
  ]
});
