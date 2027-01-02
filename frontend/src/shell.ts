/** Puts the shared navigation into <div id="app-shell" data-page="...">. */
import { AppShell } from './components/AppShell';

const mount = document.getElementById('app-shell');
mount?.replaceChildren(AppShell(mount.dataset.page ?? ''));
