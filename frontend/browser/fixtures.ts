import { expect, test as base, type Page } from '@playwright/test';
import type { ACCOUNTS, Tokens } from './accounts';

/** The only outside address pages may use, until no page needs Tailwind any more. */
const ALLOWED_OUTSIDE = ['https://cdn.tailwindcss.com/'];

export function tokensOf(account: (typeof ACCOUNTS)[number]): Tokens {
  return JSON.parse(process.env.BROWSER_CHECK_TOKENS ?? '{}')[account];
}

interface Options {
  account: (typeof ACCOUNTS)[number];
}

interface Fixtures {
  /** Fails the test if the page logs an error or calls an outside address. */
  noErrors: void;
}

export const test = base.extend<Options & Fixtures>({
  account: ['shared', { option: true }],

  storageState: async ({ account }, use) => {
    const { access_token, refresh_token } = tokensOf(account);
    const values = { token: access_token, access_token, refresh_token, user_email: 'throwaway@example.com' };
    await use({
      cookies: [],
      origins: [
        {
          origin: 'http://localhost:3000',
          localStorage: Object.entries(values).map(([name, value]) => ({ name, value })),
        },
      ],
    });
  },

  noErrors: [
    async ({ page }, use) => {
      // Signing in also marks the tab. Do it once, so a log out is not undone by the next page.
      await page.addInitScript(() => {
        if (sessionStorage.getItem('browser-check')) return;
        sessionStorage.setItem('browser-check', 'true');
        sessionStorage.setItem('authenticated', 'true');
      });

      const problems: string[] = [];
      page.on('pageerror', (error) => problems.push(`Uncaught: ${error.message}`));
      page.on('console', (message) => {
        if (message.type() === 'error') problems.push(`Console: ${message.text()} (${message.location().url})`);
      });
      await page.context().route(
        (url) => !['localhost', '127.0.0.1'].includes(url.hostname),
        (route) => {
          const url = route.request().url();
          if (ALLOWED_OUTSIDE.some((allowed) => url.startsWith(allowed))) return route.continue();
          problems.push(`Outside call: ${url}`);
          return route.abort();
        },
      );
      await use();
      expect(problems).toEqual([]);
    },
    { auto: true },
  ],
});

export async function expectNoSidewaysScroll(page: Page): Promise<void> {
  const extra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(extra, 'pixels wider than the screen').toBeLessThanOrEqual(0);
}

export { expect };
