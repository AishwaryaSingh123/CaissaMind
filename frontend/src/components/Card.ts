import { h, uniqueId, type Child } from './dom';

export function Card(title: string | null, ...children: Child[]): HTMLElement {
  if (!title) return h('section', { class: 'card' }, ...children);
  const id = uniqueId('card');
  return h('section', { class: 'card', 'aria-labelledby': id }, h('h2', { class: 'card-title', id }, title), ...children);
}
