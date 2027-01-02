import { h } from './dom';

let region: HTMLElement | null = null;

/** Shows a short message that goes away by itself. Screen readers announce it. */
export function showToast(message: string, durationMs = 5000): void {
  if (!region?.isConnected) {
    region = h('div', { class: 'toast-region', role: 'status' });
    document.body.append(region);
  }
  const toast = h('div', { class: 'toast' }, message);
  region.replaceChildren(toast);
  window.setTimeout(() => toast.remove(), durationMs);
}
