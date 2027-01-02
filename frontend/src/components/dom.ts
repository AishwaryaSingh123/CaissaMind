/** Small helpers for building elements. Text always goes in as text, never as HTML. */

export type Child = Node | string | null | undefined | false;

type Props = Record<string, string | number | boolean | null | undefined | EventListener>;

/** Creates an element. Props starting with "on" become listeners, the rest attributes. */
export function h<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  props: Props = {},
  ...children: Child[]
): HTMLElementTagNameMap[K] {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (value === null || value === undefined || value === false) continue;
    if (typeof value === 'function') {
      element.addEventListener(name.slice(2).toLowerCase(), value);
    } else {
      element.setAttribute(name, value === true ? '' : String(value));
    }
  }
  append(element, children);
  return element;
}

export function append(parent: Element, children: Child[]): void {
  for (const child of children) {
    if (child) parent.append(child);
  }
}

let nextId = 0;

/** An id that is unique on the page, for linking labels and panels. */
export function uniqueId(prefix: string): string {
  nextId += 1;
  return `${prefix}-${nextId}`;
}
