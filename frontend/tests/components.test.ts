import { afterEach, describe, expect, it, vi } from 'vitest';
import { boardAnimation } from '../src/board/ChessBoard';
import { Button, EvalBar, Field, MoveList, Tabs, formatEval, h } from '../src/components';

afterEach(() => vi.unstubAllGlobals());

describe('components', () => {
  it('never treats text as HTML', () => {
    expect(h('p', {}, '<img src=x>').childElementCount).toBe(0);
  });

  it('names icon-only buttons for screen readers', () => {
    const button = Button({ label: 'Say a move', icon: 'mic', iconOnly: true });
    expect(button.getAttribute('aria-label')).toBe('Say a move');
    expect(button.textContent).toBe('');
  });

  it('links a field to its label and error', () => {
    const field = Field({ label: 'Your move' });
    field.setError('Not legal');
    expect(field.element.querySelector('label')?.htmlFor).toBe(field.input.id);
    expect(field.input.getAttribute('aria-invalid')).toBe('true');
    expect(field.input.getAttribute('aria-describedby')).toBe(field.element.querySelector('.field-error')?.id);
  });

  it('switches tabs with the arrow keys', () => {
    const panels = [h('div', {}, 'a'), h('div', {}, 'b')];
    document.body.replaceChildren(Tabs('Views', [{ label: 'A', panel: panels[0] }, { label: 'B', panel: panels[1] }]));
    const [first, second] = document.querySelectorAll<HTMLElement>('[role=tab]');
    first.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }));
    expect(document.activeElement).toBe(second);
    expect(panels.map((panel) => panel.hidden)).toEqual([true, false]);
  });

  it('numbers moves in pairs and marks the current one', () => {
    const list = MoveList();
    list.set(['e4', 'e5', 'Nf3']);
    expect(list.element.textContent).toBe('1.e4e52.Nf3');
    expect(list.element.querySelector('[aria-current]')?.textContent).toBe('Nf3');
  });

  it('shows evaluations from White’s side', () => {
    expect([formatEval(135), formatEval(-40), formatEval(0)]).toEqual(['+1.4', '-0.4', '0.0']);
    const bar = EvalBar();
    bar.set(300);
    expect(parseFloat((bar.element.firstElementChild as HTMLElement).style.height)).toBeGreaterThan(70);
  });

  it('moves pieces in 120ms, or at once with reduced motion', () => {
    vi.stubGlobal('matchMedia', () => ({ matches: false }));
    expect(boardAnimation()).toEqual({ enabled: true, duration: 120 });
    vi.stubGlobal('matchMedia', () => ({ matches: true }));
    expect(boardAnimation().enabled).toBe(false);
  });
});
