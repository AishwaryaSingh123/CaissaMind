import { expect, expectNoSidewaysScroll, test, tokensOf } from './fixtures';

/** Page -> its name in the sidebar and its phone tab. Nothing links to the live game. */
const PAGES: Record<string, { link: string | null; tab: string | null }> = {
  'dashboard.html': { link: 'Dashboard', tab: 'Home' },
  'puzzles.html': { link: 'Puzzles', tab: 'Train' },
  'sparring.html': { link: 'Sparring', tab: 'Train' },
  'room.html': { link: 'Rooms', tab: 'Train' },
  'blindfold.html': { link: 'Blindfold', tab: 'Train' },
  'game-review.html': { link: 'Game review', tab: 'Review' },
  'analysis-board.html': { link: 'Analysis board', tab: 'Review' },
  'profile.html': { link: 'My profile', tab: 'Profile' },
  'support.html': { link: 'Support', tab: 'Profile' },
  'live-game.html': { link: null, tab: null },
};

for (const [file, { link, tab }] of Object.entries(PAGES)) {
  test(`${file} loads cleanly with the right item marked`, async ({ page }, info) => {
    await page.goto(file);
    await page.waitForLoadState('networkidle');
    await expect(page).toHaveURL(new RegExp(`/${file}$`));
    await expectNoSidewaysScroll(page);

    const phone = info.project.name === 'phone';
    await expect(page.locator('.shell-sidebar')).toBeVisible({ visible: !phone });
    await expect(page.locator('.shell-tabs')).toBeVisible({ visible: phone });
    const marked = phone ? '.shell-tab[data-active=true]' : '.shell-sidebar [aria-current=page]';
    const expected = phone ? tab : link;
    await expect(page.locator(marked)).toHaveText(expected ? [expected] : []);
  });
}

for (const file of ['index.html', 'auth.html']) {
  test(`${file} loads cleanly`, async ({ page }) => {
    await page.goto(file);
    await page.waitForLoadState('networkidle');
    await expectNoSidewaysScroll(page);
  });
}

test('phone tabs open their lists and lead to the pages', async ({ page }, info) => {
  test.skip(info.project.name !== 'phone', 'Only phones have tabs');
  await page.goto('dashboard.html');
  const sheet = page.locator('.shell-sheet:visible');

  await page.locator('.shell-tabs').getByRole('button', { name: 'Train', exact: true }).tap();
  await expect(sheet.locator('.shell-link')).toHaveText(['Puzzles', 'Sparring', 'Rooms', 'Blindfold']);
  await page.locator('.shell-tabs').getByRole('button', { name: 'Profile', exact: true }).tap();
  await expect(sheet.locator('.shell-link')).toHaveText(['My profile', 'Support', 'Log out']);
  await page.keyboard.press('Escape');
  await expect(sheet).toHaveCount(0);

  await page.locator('.shell-tabs').getByRole('button', { name: 'Review', exact: true }).tap();
  await expect(sheet.locator('.shell-link')).toHaveText(['Game review', 'Analysis board']);
  await sheet.getByText('Analysis board').tap();
  await expect(page).toHaveURL(/analysis-board\.html$/);
});

for (const size of ['phone', 'desktop'] as const) {
  test.describe(`log out on ${size}`, () => {
    test.use({ account: size });

    test('clears the session here and on the server', async ({ page, request }, info) => {
      test.skip(info.project.name !== size, 'Each account logs out once');
      await page.goto('dashboard.html');
      if (size === 'phone') await page.locator('.shell-tabs').getByRole('button', { name: 'Profile', exact: true }).tap();
      await page.getByRole('button', { name: 'Log out' }).click();
      await page.waitForURL('**/auth.html');

      const left = await page.evaluate(() =>
        ['token', 'access_token', 'refresh_token', 'authenticated', 'user_email'].filter(
          (key) => localStorage.getItem(key) !== null || sessionStorage.getItem(key) !== null,
        ),
      );
      expect(left).toEqual([]);
      const me = await request.get('http://127.0.0.1:8000/api/auth/me', {
        headers: { Authorization: `Bearer ${tokensOf(size).access_token}` },
      });
      expect(me.status()).toBe(401);
    });
  });
}
