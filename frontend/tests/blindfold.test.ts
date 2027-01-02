import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../src/api/analysis.api', () => ({
  getMaiaMove: vi.fn(),
  getEngineAnalysis: vi.fn(),
}));

import { getEngineAnalysis, getMaiaMove } from '../src/api/analysis.api';
import { BlindfoldTrainingPage } from '../src/pages/blindfold';

const LEAKS = 'piece, square, cg-auto-pieces, .ghost, .last-move, .check, .selected, .move-dest';

let root: HTMLElement;

const button = (text: string): HTMLButtonElement =>
  [...root.querySelectorAll('button')].find((b) => b.textContent === text) as HTMLButtonElement;
const option = (text: string): HTMLInputElement =>
  [...root.querySelectorAll('label')].find((l) => l.textContent === text)?.querySelector('input') as HTMLInputElement;
const input = (): HTMLInputElement => root.querySelector('.field-input') as HTMLInputElement;
const board = (): HTMLElement => root.querySelector('.board-wrapper') as HTMLElement;
const cover = (): HTMLElement => root.querySelector('.board-cover') as HTMLElement;
const pieces = (): number => root.querySelectorAll('piece:not(.ghost)').length;
const status = (): string => root.querySelector('.board-bar [role=status]')?.textContent ?? '';

async function play(move: string): Promise<void> {
  input().value = move;
  button('Play move').click();
  await vi.advanceTimersByTimeAsync(20);
}

async function setUp(): Promise<void> {
  document.body.innerHTML = '<main></main>';
  root = document.querySelector('main') as HTMLElement;
  new BlindfoldTrainingPage(root);
  await vi.advanceTimersByTimeAsync(20);
}

function expectHidden(): void {
  expect(root.querySelectorAll(LEAKS)).toHaveLength(0);
  expect(board().getAttribute('aria-hidden')).toBe('true');
}

beforeEach(async () => {
  vi.useFakeTimers();
  localStorage.clear();
  vi.mocked(getMaiaMove).mockResolvedValue('e5');
  vi.mocked(getEngineAnalysis).mockResolvedValue([]);
  // jsdom has no layout, and Chessground places pieces by the board's size.
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 0, 400, 400));
  await setUp();
});

afterEach(() => vi.useRealTimers());

describe('hidden board', () => {
  it('has nothing in the page behind the cover', () => {
    expectHidden();
    expect(board().childElementCount).toBe(0);
    expect(cover().hidden).toBe(false);
  });

  it('stays empty after moves by both sides, including a check', async () => {
    vi.mocked(getMaiaMove).mockResolvedValueOnce('e5').mockResolvedValueOnce('Nc6');
    await play('e4');
    expectHidden();
    await play('Qh5');
    expectHidden();
    await play('Qxf7+');
    expect(root.querySelector('.move-list')?.textContent).toContain('Qxf7+');
    expectHidden();
  });

  it('shows squares and coordinates but no pieces as an empty board', async () => {
    option('Empty board').click();
    await vi.advanceTimersByTimeAsync(20);
    expectHidden();
    expect(board().querySelector('cg-board')).not.toBeNull();
    expect(board().querySelectorAll('coord')).toHaveLength(16);
    expect(cover().hidden).toBe(true);

    await play('e4');
    expectHidden();
  });

  it('cannot be revealed by clicking or dragging on the empty board', async () => {
    option('Empty board').click();
    await vi.advanceTimersByTimeAsync(20);
    const squares = board().querySelector('cg-board') as HTMLElement;
    for (const type of ['mousedown', 'mousemove', 'mouseup', 'click']) {
      squares.dispatchEvent(new MouseEvent(type, { bubbles: true, clientX: 225, clientY: 325 }));
      await vi.advanceTimersByTimeAsync(20);
      expectHidden();
    }
  });
});

describe('peek', () => {
  it('shows all pieces for three seconds, then removes them', async () => {
    button('Peek for 3 seconds').click();
    await vi.advanceTimersByTimeAsync(20);
    expect(pieces()).toBe(32);
    expect(cover().hidden).toBe(true);
    expect(board().hasAttribute('aria-hidden')).toBe(false);

    await vi.advanceTimersByTimeAsync(2900);
    expect(pieces()).toBe(32);
    await vi.advanceTimersByTimeAsync(100);
    expectHidden();
    expect(cover().hidden).toBe(false);
  });

  it('shows the current position and the last move', async () => {
    await play('e4');
    button('Peek for 3 seconds').click();
    await vi.advanceTimersByTimeAsync(20);
    expect(pieces()).toBe(32);
    expect(root.querySelectorAll('square.last-move')).toHaveLength(2);
  });

  it('ends at once when a new game starts, and the old timer cannot cut the next peek short', async () => {
    button('Peek for 3 seconds').click();
    await vi.advanceTimersByTimeAsync(2000);
    button('Start new game').click();
    expectHidden();

    button('Peek for 3 seconds').click();
    await vi.advanceTimersByTimeAsync(1500);
    expect(pieces()).toBe(32);
    await vi.advanceTimersByTimeAsync(1500);
    expectHidden();
  });

  it('is allowed once per game when set so', async () => {
    option('One per game').click();
    button('Peek for 3 seconds').click();
    await vi.advanceTimersByTimeAsync(3000);
    expect(button('Peek for 3 seconds').disabled).toBe(true);
    button('Start new game').click();
    expect(button('Peek for 3 seconds').disabled).toBe(false);
  });

  it('ends and is switched off when set to none', async () => {
    button('Peek for 3 seconds').click();
    await vi.advanceTimersByTimeAsync(20);
    option('None').click();
    expectHidden();
    expect(button('Peek for 3 seconds').disabled).toBe(true);
  });
});

describe('game', () => {
  it('drops an engine reply that arrives after a new game started', async () => {
    let answer: (move: string) => void = () => undefined;
    vi.mocked(getMaiaMove).mockReturnValueOnce(new Promise((resolve) => (answer = resolve)));
    await play('e4');
    button('Start new game').click();
    answer('e5');
    await vi.advanceTimersByTimeAsync(20);
    expect(root.querySelectorAll('.move-list-move')).toHaveLength(0);
    expect(status()).toBe('Your turn. Move 1.');
  });

  it('explains an illegal move and keeps what was typed', async () => {
    await play('e5');
    expect(root.querySelector('.field-error')?.textContent).toContain('not a legal move');
    expect(input().value).toBe('e5');
    expect(root.querySelectorAll('.move-list-move')).toHaveLength(0);
  });

  it('says so when Black plays a random move because no engine answered', async () => {
    vi.mocked(getMaiaMove).mockResolvedValue('');
    await play('e4');
    expect(root.querySelectorAll('.move-list-move')).toHaveLength(2);
    expect(document.querySelector('.toast')?.textContent).toContain('random legal move');
  });

  it('shows the board and takes no more moves once stopped', async () => {
    button('Stop and show board').click();
    await vi.advanceTimersByTimeAsync(20);
    expect(pieces()).toBe(32);
    expect(input().disabled).toBe(true);
    expect(button('Play move').disabled).toBe(true);
  });

  it('remembers the settings, and ignores damaged ones', async () => {
    option('Empty board').click();
    option('None').click();
    await setUp();
    expect(option('Empty board').checked).toBe(true);
    expect(option('None').checked).toBe(true);

    localStorage.setItem('blindfold-settings', '{broken');
    await setUp();
    expect(option('Nothing').checked).toBe(true);
    expectHidden();
  });
});
