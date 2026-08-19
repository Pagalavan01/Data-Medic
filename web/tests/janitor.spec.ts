import { expect, test } from '@playwright/test';
import * as fs from 'fs';
import * as path from 'path';

test.describe('Janitor Queue tests', () => {
  const testCsvPath = path.join(__dirname, 'test-janitor.csv');

  test.beforeAll(() => {
    const csvContent = `id,name,category,age,empty_col
1,Ana,Apples,20,
2,Bob,apples,21,
3,Ana,BANANAS,,
3,Ana,BANANAS,,
5,Eve,bananas,40,
6,Dan,Apples,10,`;
    fs.writeFileSync(testCsvPath, csvContent, 'utf-8');
  });

  test.afterAll(() => {
    if (fs.existsSync(testCsvPath)) {
      fs.unlinkSync(testCsvPath);
    }
  });

  test('upload, navigate to Janitor, preview and apply Fix All', async ({ page }) => {
    await page.goto('/');

    // Upload the file
    const fileChooserPromise = page.waitForEvent('filechooser');
    await page.getByText('Upload CSV').click();
    const fileChooser = await fileChooserPromise;
    await fileChooser.setFiles(testCsvPath);

    // Wait for Dashboard to appear
    await expect(page.getByText('Dataset Health')).toBeVisible({ timeout: 10000 });

    // Navigate to Janitor Queue
    await page.getByText('Open Janitor').click();
    await expect(page.getByText('Doctor findings to fix')).toBeVisible();

    // Verify Inconsistent Categories are shown
    await expect(page.getByText('Inconsistent Categories')).toBeVisible();
    await expect(page.locator('input[value="Apples"]').first()).toBeVisible();

    // Verify Duplicate Rows are shown
    await expect(page.getByText('Duplicate Rows')).toBeVisible();

    // Click Fix All
    await page.getByRole('button', { name: /Fix All Automatically/i }).click();

    // Wait for Preview modal
    await expect(page.getByText('Preview changes')).toBeVisible();
    
    // Apply changes
    await page.getByRole('button', { name: /Confirm and apply/i }).click();

    // Modal should close and success message should appear
    await expect(page.getByText('Selected safe fixes applied as a reversible version.')).toBeVisible();
  });
});
