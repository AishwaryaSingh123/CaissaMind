import { randomBytes } from 'node:crypto';

export interface Tokens {
  access_token: string;
  refresh_token: string;
}

/** "shared" is for looking at pages. Logging out uses one account per screen size. */
export const ACCOUNTS = ['shared', 'phone', 'desktop'] as const;

/** Makes the throwaway accounts once, because the backend limits how fast they can be made. */
export default async function createAccounts(): Promise<void> {
  const tokens: Record<string, Tokens> = {};
  for (const name of ACCOUNTS) {
    const username = `${name}${randomBytes(4).toString('hex')}`;
    const response = await fetch('http://127.0.0.1:8000/api/auth/register', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        email: `${username}@example.com`,
        username,
        password: `Aa1-${randomBytes(12).toString('hex')}`,
      }),
    });
    if (!response.ok) throw new Error(`Could not make the ${name} account: HTTP ${response.status}`);
    tokens[name] = await response.json();
  }
  process.env.BROWSER_CHECK_TOKENS = JSON.stringify(tokens);
}
