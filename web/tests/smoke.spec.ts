import { expect, test } from '@playwright/test';

test('guest can reach the CSV upload workspace', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByText('Make messy data feel fixable.')).toBeVisible();
  await expect(page.getByText('Upload CSV')).toBeVisible();
});
