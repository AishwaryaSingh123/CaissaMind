import { h, type Child } from './dom';
import { Icon, type IconName } from './icons';

/** Says what is missing and what to do next. */
export function EmptyState(title: string, next: string, action?: Child, icon: IconName = 'inbox'): HTMLElement {
  return h('div', { class: 'empty-state' }, Icon(icon), h('strong', {}, title), h('p', {}, next), action);
}

/** Placeholder while a card loads. */
export function Skeleton(lines = 3): HTMLElement {
  return h(
    'div',
    { class: 'gr-side', role: 'status' },
    h('span', { class: 'visually-hidden' }, 'Loading'),
    ...Array.from({ length: lines }, () => h('div', { class: 'skeleton' })),
  );
}
