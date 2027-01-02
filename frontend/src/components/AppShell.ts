import brandMark from '../../assets/caissaminds-mark.svg';
import { logOut } from '../api/session';
import { h, uniqueId } from './dom';
import { Icon, type IconName } from './icons';

interface Page {
  href: string;
  label: string;
  icon: IconName;
}

const DASHBOARD: Page = { href: 'dashboard.html', label: 'Dashboard', icon: 'home' };
const PROFILE: Page = { href: 'profile.html', label: 'My profile', icon: 'user' };
const SUPPORT: Page = { href: 'support.html', label: 'Support', icon: 'help' };

const TRAINING: Page[] = [
  { href: 'puzzles.html', label: 'Puzzles', icon: 'puzzle' },
  { href: 'sparring.html', label: 'Sparring', icon: 'swords' },
  { href: 'room.html', label: 'Rooms', icon: 'users' },
  { href: 'blindfold.html', label: 'Blindfold', icon: 'eyeOff' },
];

const ANALYSIS: Page[] = [
  { href: 'game-review.html', label: 'Game review', icon: 'review' },
  { href: 'analysis-board.html', label: 'Analysis board', icon: 'board' },
];

/**
 * The navigation for every signed-in page: a sidebar on wide screens and a
 * bottom tab bar on phones. "current" is the page's file name.
 */
export function AppShell(current: string): HTMLElement {
  return h('div', {}, sidebar(current), ...phoneTabs(current));
}

function pageLink(page: Page, current: string): HTMLElement {
  return h(
    'a',
    { class: 'shell-link', href: page.href, 'aria-current': page.href === current ? 'page' : null },
    Icon(page.icon),
    page.label,
  );
}

function logOutButton(): HTMLElement {
  return h('button', { class: 'shell-link', type: 'button', onclick: () => void logOut() }, Icon('logOut'), 'Log out');
}

function sidebar(current: string): HTMLElement {
  return h(
    'nav',
    { class: 'shell-sidebar', 'aria-label': 'Main' },
    h(
      'a',
      { class: 'shell-brand', href: 'index.html' },
      h('img', { src: brandMark, alt: '', width: 28, height: 28 }),
      'CaissaMinds',
    ),
    pageLink(DASHBOARD, current),
    h('p', { class: 'shell-group' }, 'Training'),
    ...TRAINING.map((page) => pageLink(page, current)),
    h('p', { class: 'shell-group' }, 'Analysis'),
    ...ANALYSIS.map((page) => pageLink(page, current)),
    pageLink(PROFILE, current),
    h('div', { class: 'shell-foot' }, pageLink(SUPPORT, current), logOutButton()),
  );
}

interface PhoneMenu {
  label: string;
  icon: IconName;
  pages: Page[];
  extra?: HTMLElement;
}

function phoneTabs(current: string): HTMLElement[] {
  const menus: PhoneMenu[] = [
    { label: 'Train', icon: 'puzzle', pages: TRAINING },
    { label: 'Review', icon: 'review', pages: ANALYSIS },
    { label: 'Profile', icon: 'user', pages: [PROFILE, SUPPORT], extra: logOutButton() },
  ];

  const sheets = menus.map((menu) =>
    h(
      'nav',
      { class: 'shell-sheet', id: uniqueId('sheet'), 'aria-label': menu.label, hidden: true },
      ...menu.pages.map((page) => pageLink(page, current)),
      menu.extra,
    ),
  );
  const buttons = menus.map((menu, index) =>
    h(
      'button',
      {
        class: 'shell-tab',
        type: 'button',
        'aria-expanded': 'false',
        'aria-controls': sheets[index].id,
        'data-active': String(menu.pages.some((page) => page.href === current)),
        onclick: () => toggle(index),
      },
      Icon(menu.icon),
      menu.label,
    ),
  );

  let open = -1;

  function show(index: number): void {
    open = index;
    sheets.forEach((sheet, i) => {
      sheet.hidden = i !== index;
      buttons[i].setAttribute('aria-expanded', String(i === index));
    });
  }

  function toggle(index: number): void {
    show(open === index ? -1 : index);
    if (open >= 0) sheets[open].querySelector<HTMLElement>('a, button')?.focus();
  }

  const bar = h(
    'div',
    { class: 'shell-tabs', role: 'navigation', 'aria-label': 'Main' },
    h(
      'a',
      {
        class: 'shell-tab',
        href: DASHBOARD.href,
        'aria-current': current === DASHBOARD.href ? 'page' : null,
        'data-active': String(current === DASHBOARD.href),
      },
      Icon('home'),
      'Home',
    ),
    ...buttons,
  );

  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || open < 0) return;
    const button = buttons[open];
    show(-1);
    button.focus();
  });
  document.addEventListener('click', (event) => {
    const target = event.target as Node;
    if (open >= 0 && !bar.contains(target) && !sheets[open].contains(target)) show(-1);
  });

  return [...sheets, bar];
}
