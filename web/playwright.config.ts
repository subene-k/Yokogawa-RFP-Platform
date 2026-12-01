import { defineConfig } from '@playwright/test'

/**
 * Browser end-to-end tests against a RUNNING dev stack (see README). Uses the locally installed Google Chrome
 * (channel: 'chrome'), so no browser binaries are downloaded. Credentials come from the environment:
 *   E2E_BASE_URL (default http://127.0.0.1:5173), E2E_ADMIN_EMAIL, E2E_ADMIN_PASSWORD.
 * Development use only - never point this at staging or production.
 */
export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  workers: 1,
  reporter: [['list']],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? 'http://127.0.0.1:5173',
    channel: 'chrome',
    headless: true,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
})
