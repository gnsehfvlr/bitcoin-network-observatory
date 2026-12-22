import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './tests/e2e',
  timeout: 60_000,
  expect: { timeout: 20_000 },
  use: { baseURL: process.env.BNO_WEB_URL || 'http://127.0.0.1:3120', ...devices['Desktop Chrome'], trace: 'retain-on-failure' },
  reporter: 'list',
});
