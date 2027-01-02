import { beforeEach, describe, expect, it, vi } from 'vitest';
import { logOut } from '../src/api/session';
import { AppShell } from '../src/components';

const tab = (label: string): HTMLElement =>
  [...document.querySelectorAll<HTMLElement>('.shell-tab')].find((t) => t.textContent === label) as HTMLElement;
const openSheets = (): HTMLElement[] => [...document.querySelectorAll<HTMLElement>('.shell-sheet:not([hidden])')];

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  document.body.replaceChildren(AppShell('sparring.html'));
});

describe('AppShell', () => {
  it('marks the current page in the sidebar and its tab on phones', () => {
    const current = document.querySelectorAll('.shell-sidebar [aria-current=page]');
    expect([...current].map((link) => link.textContent)).toEqual(['Sparring']);
    expect(tab('Train').dataset.active).toBe('true');
    expect(tab('Home').dataset.active).toBe('false');
  });

  it('opens one phone list at a time and moves the keyboard into it', () => {
    tab('Train').click();
    expect(openSheets()).toHaveLength(1);
    expect(document.activeElement?.textContent).toBe('Puzzles');
    tab('Profile').click();
    expect(openSheets()).toHaveLength(1);
    expect(openSheets()[0].textContent).toBe('My profileSupportLog out');
    expect(tab('Train').getAttribute('aria-expanded')).toBe('false');
  });

  it('closes the list with Escape and gives the keyboard back', () => {
    tab('Review').click();
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    expect(openSheets()).toHaveLength(0);
    expect(document.activeElement).toBe(tab('Review'));
  });
});

describe('logOut', () => {
  const keys = ['token', 'access_token', 'refresh_token', 'authenticated', 'user_email'];

  beforeEach(() => {
    for (const storage of [localStorage, sessionStorage]) keys.forEach((key) => storage.setItem(key, 'test-value'));
    localStorage.setItem('blindfold-settings', '{}');
  });

  const expectCleared = (): void => {
    for (const storage of [localStorage, sessionStorage]) {
      keys.forEach((key) => expect(storage.getItem(key)).toBeNull());
    }
  };

  it('clears the session, tells the server, and opens the sign-in page', async () => {
    const fetched = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(null, { status: 204 }));
    const go = vi.fn();
    await logOut(go);
    expectCleared();
    expect(localStorage.getItem('blindfold-settings')).toBe('{}');
    expect(fetched.mock.calls[0][0]).toMatch(/\/api\/auth\/logout$/);
    expect(fetched.mock.calls[0][1]?.headers).toEqual({ Authorization: 'Bearer test-value' });
    expect(go).toHaveBeenCalledWith('auth.html');
  });

  it('still logs out when the server cannot be reached', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('offline'));
    const go = vi.fn();
    await logOut(go);
    expectCleared();
    expect(go).toHaveBeenCalledWith('auth.html');
  });
});
