import { expect, expectNoSidewaysScroll, test } from './fixtures';

const TRACES = '.board-wrapper :is(piece, square, cg-auto-pieces, svg)';
const PIECES = '.board-wrapper piece:not(.ghost)';

test.beforeEach(async ({ page }) => {
  // A fixed answer, so the result does not depend on which engine is installed.
  await page.route('**/api/analysis/maia*', (route) =>
    route.fulfill({ json: { move: 'e5' }, headers: { 'Access-Control-Allow-Origin': '*' } }),
  );
  await page.goto('blindfold.html');
  await expect(page.getByText('The board is hidden')).toBeVisible();
});

test('no piece is in the page while hidden, before and after moves', async ({ page }) => {
  await expect(page.locator(TRACES)).toHaveCount(0);

  await page.getByLabel('Your move', { exact: true }).fill('e4');
  await page.getByRole('button', { name: 'Play move' }).click();
  await expect(page.getByText('Black played e5. Your turn, move 2.')).toBeVisible();
  await expect(page.locator(TRACES)).toHaveCount(0);
  await expect(page.locator('.board-wrapper')).toHaveAttribute('aria-hidden', 'true');

  await page.getByText('Empty board').click();
  await expect(page.locator('.board-wrapper coord')).toHaveCount(16);
  await expect(page.locator(TRACES)).toHaveCount(0);
  await expectNoSidewaysScroll(page);
});

test('a peek shows the pieces and then removes them', async ({ page }) => {
  await page.getByRole('button', { name: 'Peek for 3 seconds' }).click();
  await expect(page.locator(PIECES)).toHaveCount(32);
  await expect(page.locator(TRACES)).toHaveCount(0, { timeout: 4500 });
  await expect(page.getByText('The board is hidden')).toBeVisible();
});

test('a new game during a peek hides the pieces at once and keeps them hidden', async ({ page }) => {
  await page.getByRole('button', { name: 'Peek for 3 seconds' }).click();
  await expect(page.locator(PIECES)).toHaveCount(32);
  await page.getByRole('button', { name: 'Start new game' }).click();
  await expect(page.locator(TRACES)).toHaveCount(0, { timeout: 500 });
  await page.waitForTimeout(3500);
  await expect(page.locator(TRACES)).toHaveCount(0);
});
