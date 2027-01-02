import { h } from './dom';

export interface MoveListHandle {
  element: HTMLElement;
  /** Shows moves in order from move 1, White first. "current" is an index into them. */
  set(moves: string[], current?: number): void;
}

export function MoveList(onSelect?: (index: number) => void): MoveListHandle {
  const element = h('div', { class: 'move-list', role: 'group', 'aria-label': 'Moves' });

  return {
    element,
    set(moves, current = moves.length - 1) {
      element.replaceChildren();
      moves.forEach((san, index) => {
        if (index % 2 === 0) {
          element.append(h('span', { class: 'move-list-number' }, `${index / 2 + 1}.`));
        }
        const props = { class: 'move-list-move', 'aria-current': index === current ? 'true' : null };
        element.append(
          onSelect
            ? h('button', { ...props, type: 'button', onclick: () => onSelect(index) }, san)
            : h('span', props, san),
        );
      });
      const active = element.querySelector<HTMLElement>('[aria-current]');
      if (active) {
        // Scrolls the list only, never the page.
        element.scrollTop = active.offsetTop - element.offsetTop - element.clientHeight / 2;
      }
    },
  };
}
