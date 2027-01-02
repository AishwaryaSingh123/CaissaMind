import { defineConfig } from '@playwright/test';

/**
 * Browser checks of the built site (run "npm run build" first). Both servers must
 * be started here: a server that is already running could hold real data.
 */
export default defineConfig({
  testDir: './browser',
  globalSetup: './browser/accounts.ts',
  fullyParallel: true,
  forbidOnly: true,
  retries: 0,
  workers: 4,
  timeout: 30_000,
  globalTimeout: 5 * 60_000,
  reporter: [['list']],
  use: {
    baseURL: 'http://localhost:3000',
    actionTimeout: 10_000,
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
  },
  projects: [
    { name: 'phone', use: { browserName: 'chromium', viewport: { width: 390, height: 844 }, hasTouch: true } },
    { name: 'desktop', use: { browserName: 'chromium', viewport: { width: 1440, height: 900 } } },
  ],
  webServer: [
    {
      command: `"${process.env.PYTHON ?? 'python'}" ../scripts/ci/serve_throwaway.py`,
      url: 'http://127.0.0.1:8000/health',
      reuseExistingServer: false,
    },
    {
      command: 'npx vite preview --host localhost --port 3000 --strictPort',
      url: 'http://localhost:3000/index.html',
      reuseExistingServer: false,
    },
  ],
});
