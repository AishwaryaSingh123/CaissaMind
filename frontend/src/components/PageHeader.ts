import { h, type Child } from './dom';

export function PageHeader(title: string, subtitle?: string, ...actions: Child[]): HTMLElement {
  return h(
    'header',
    { class: 'gr-header' },
    h('div', {}, h('h1', {}, title), subtitle && h('p', {}, subtitle)),
    actions.some(Boolean) && h('div', { class: 'btn-row' }, ...actions),
  );
}
