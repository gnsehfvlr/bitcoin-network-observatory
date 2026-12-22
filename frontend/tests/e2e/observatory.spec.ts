import { expect, test } from '@playwright/test';
import path from 'node:path';

const shots = path.resolve(__dirname, '../../../docs/screenshots');
const captureScreenshots = process.env.BNO_CAPTURE_SCREENSHOTS !== '0';

test('dashboard and linked analysis screens', async ({ page }) => {
  const pageErrors: string[] = [];
  page.on('pageerror', (error) => pageErrors.push(error.message));
  await page.goto('/');
  await expect(page.getByRole('heading', { name: /Observe the network/ })).toBeVisible();
  await expect.poll(async () => page.locator('.kpi-value').first().textContent()).not.toBe('N/A');
  await expect(page.locator('canvas').first()).toBeVisible();
  await page.waitForTimeout(1200);
  if (captureScreenshots) await page.screenshot({ path: path.join(shots, 'network-overview.png'), fullPage: true });

  const nav = page.getByRole('navigation', { name: 'Primary navigation' });
  for (const [button, heading, file] of [
    ['Hashrate', 'Measuring inferred hashpower', 'hashrate.png'],
    ['Mining pools', 'Who found the recent blocks?', 'mining-pools.png'],
    ['Node intelligence', 'The reachable network', 'node-map.png'],
    ['Decentralization', 'Concentration, with its caveats', 'decentralization.png'],
    ['Difficulty & halving', 'The next adjustment window', 'difficulty.png'],
    ['Block production', 'The recent chain', 'blocks.png'],
    ['Mining economics', 'Observed block revenue', 'mining-economics.png'],
    ['Network health', 'Observation status first', 'health.png'],
    ['Reports & export', 'Export what was observed', 'reports.png'],
    ['Methodology', 'How every number is made', 'methodology.png'],
  ] as const) {
    await nav.getByRole('button', { name: button }).click();
    await expect(page.getByRole('heading', { name: heading })).toBeVisible();
    if (button === 'Node intelligence') await expect(page.locator('.maplibregl-canvas')).toBeVisible();
    if (button === 'Hashrate' || button === 'Mining pools' || button === 'Difficulty & halving' || button === 'Block production') await expect(page.locator('canvas').first()).toBeVisible();
    await page.waitForTimeout(550);
    if (captureScreenshots) await page.screenshot({ path: path.join(shots, file), fullPage: true });
    if (button === 'Mining pools') {
      await page.getByLabel('First pool').selectOption({ index: 1 });
      await page.getByLabel('Second pool').selectOption({ index: 2 });
      await expect(page.locator('.comparison')).toBeVisible();
      if (captureScreenshots) await page.screenshot({ path: path.join(shots, 'pool-comparison.png'), fullPage: true });
    }
  }
  const report = await page.context().newPage();
  await report.goto('/api/reports/network?format=html&download=false');
  await expect(report.getByRole('heading', { name: /Observed network/ })).toBeVisible();
  if (captureScreenshots) await report.screenshot({ path: path.join(shots, 'network-report.png'), fullPage: true });
  await report.close();
  await nav.getByRole('button', { name: 'Difficulty & halving' }).click();
  await page.getByRole('button', { name: /Calculate scenario/ }).click();
  await expect(page.getByText('Projected change', { exact: true })).toBeVisible();
  await nav.getByRole('button', { name: 'Block production' }).click();
  await page.getByRole('button', { name: /Open/ }).first().click();
  await expect(page.getByRole('link', { name: /Verify on Mempool.space/ })).toBeVisible();
  expect(pageErrors).toEqual([]);
});

test('mobile navigation and layout', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  await expect(page.getByRole('heading', { name: /Observe the network/ })).toBeVisible();
  await page.getByRole('button', { name: 'Open menu' }).click();
  await page.getByRole('navigation', { name: 'Primary navigation' }).getByRole('button', { name: 'Mining pools' }).click();
  await expect(page.getByRole('heading', { name: 'Who found the recent blocks?' })).toBeVisible();
  await page.waitForTimeout(750);
  if (captureScreenshots) await page.screenshot({ path: path.join(shots, 'mobile-mining-pools.png'), fullPage: true });
});

test('feed failure is visible and retry restores observations', async ({ page }) => {
  await page.route('**/api/overview', (route) => route.fulfill({ status: 503, body: 'temporary failure' }));
  await page.goto('/');
  await expect(page.locator('.error-banner')).toContainText('/api/overview');
  await page.unroute('**/api/overview');
  await page.getByRole('button', { name: 'Retry' }).click();
  await expect(page.locator('.error-banner')).toHaveCount(0);
  await expect.poll(async () => page.locator('.kpi-value').first().textContent()).not.toBe('N/A');
});
