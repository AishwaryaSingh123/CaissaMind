import { h } from './dom';

/** "engine" (blue) is only for engine output. */
export type BadgeTone = 'neutral' | 'accent' | 'engine' | 'success' | 'warning' | 'danger';

export function Badge(text: string, tone: BadgeTone = 'neutral'): HTMLSpanElement {
  return h('span', { class: tone === 'neutral' ? 'badge' : `badge badge-${tone}` }, text);
}
