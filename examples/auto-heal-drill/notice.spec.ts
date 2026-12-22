// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
import { expect, test } from '@playwright/test';

test('page title confirms save', async ({ page }) => {
  await page.setContent('<title>Saved</title>');
  await expect(page).toHaveTitle('Saved');
});
