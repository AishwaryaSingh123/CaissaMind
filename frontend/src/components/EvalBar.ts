import { h } from './dom';

export interface EvalBarHandle {
  element: HTMLElement;
  /** Centipawns from White's side, or null when there is no evaluation. */
  set(centipawns: number | null): void;
}

export function formatEval(centipawns: number): string {
  const pawns = (centipawns / 100).toFixed(1);
  return centipawns > 0 ? `+${pawns}` : pawns;
}

export function EvalBar(): EvalBarHandle {
  const fill = h('div', { class: 'eval-bar-fill' });
  const element = h('div', { class: 'eval-bar', role: 'img' }, fill);

  function set(centipawns: number | null): void {
    // The Lichess winning-chances curve, so the bar does not fill up too early.
    const share = centipawns === null ? 50 : 100 / (1 + Math.exp(-0.00368208 * centipawns));
    fill.style.height = `${share}%`;
    element.setAttribute(
      'aria-label',
      centipawns === null ? 'Engine evaluation: none yet' : `Engine evaluation: ${formatEval(centipawns)}`,
    );
  }

  set(null);
  return { element, set };
}
