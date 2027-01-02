import { h, uniqueId } from './dom';

export interface TabItem {
  label: string;
  panel: HTMLElement;
}

/** Tabs with arrow-key movement. Only the selected panel is shown. */
export function Tabs(label: string, items: TabItem[], selected = 0): HTMLElement {
  const tabs = items.map((item, index) => {
    const id = uniqueId('tab');
    item.panel.id ||= uniqueId('panel');
    item.panel.setAttribute('role', 'tabpanel');
    item.panel.setAttribute('aria-labelledby', id);
    return h(
      'button',
      { class: 'tab', type: 'button', role: 'tab', id, 'aria-controls': item.panel.id, onclick: () => select(index) },
      item.label,
    );
  });

  function select(index: number): void {
    tabs.forEach((tab, i) => {
      tab.setAttribute('aria-selected', String(i === index));
      tab.tabIndex = i === index ? 0 : -1;
      items[i].panel.hidden = i !== index;
    });
  }

  const list = h('div', { class: 'tabs', role: 'tablist', 'aria-label': label }, ...tabs);
  list.addEventListener('keydown', (event) => {
    const current = tabs.indexOf(event.target as HTMLButtonElement);
    const last = tabs.length - 1;
    const targets: Record<string, number> = {
      ArrowRight: current === last ? 0 : current + 1,
      ArrowLeft: current === 0 ? last : current - 1,
      Home: 0,
      End: last,
    };
    const next = targets[event.key];
    if (current < 0 || next === undefined) return;
    event.preventDefault();
    select(next);
    tabs[next].focus();
  });

  select(selected);
  return h('div', {}, list, ...items.map((item) => item.panel));
}
