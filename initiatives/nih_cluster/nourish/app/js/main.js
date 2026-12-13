// App shell: hash router, layout, toasts, and the service worker. Views live in ./views/.

import { localDate, prettyDay } from './dates.js';
import { closeFinished } from './experiment.js';
import { createStore, logEvent } from './store.js';
import { esc, icon } from './ui.js';
import { APP_NAME } from './version.js';
import * as checkin from './views/checkin.js';
import * as experiments from './views/experiments.js';
import * as insights from './views/insights.js';
import * as meal from './views/meal.js';
import * as onboarding from './views/onboarding.js';
import * as report from './views/report.js';
import * as settings from './views/settings.js';
import * as today from './views/today.js';

const VIEWS = {
  today,
  checkin,
  meal,
  insights,
  experiments,
  'experiments/new': experiments,
  report,
  settings,
  onboarding,
};

const TABS = [
  ['today', 'Today'],
  ['insights', 'Insights'],
  ['experiments', 'Experiments'],
  ['report', 'Report'],
];

const FULLSCREEN = new Set(['checkin', 'meal', 'onboarding']);

const store = createStore();
const root = document.getElementById('app');
const live = document.getElementById('live');
let lastRoute = null;

function parseHash() {
  const raw = location.hash.replace(/^#\/?/, '');
  const [path, query = ''] = raw.split('?');
  return { route: path || 'today', params: Object.fromEntries(new URLSearchParams(query)) };
}

export function go(hash) {
  if (location.hash === `#/${hash}`) render();
  else location.hash = `#/${hash}`;
}

export function toast(message) {
  live.textContent = '';
  document.querySelectorAll('.toast').forEach((t) => t.remove());
  const el = document.createElement('div');
  el.className = 'toast';
  el.textContent = message;
  document.body.appendChild(el);
  live.textContent = message;
  setTimeout(() => el.remove(), 2600);
}

function layout(route, inner, data) {
  const demo = data.profile?.demo
    ? `<div class="demo-banner" role="note">Demo mode: synthetic data, not a real person. <a href="#/settings">Exit demo</a></div>`
    : '';
  if (FULLSCREEN.has(route)) return `${demo}<main id="main" class="main fullscreen">${inner}</main>`;
  const active = route.split('/')[0];
  const tabs = TABS.map(
    ([id, label]) =>
      `<a href="#/${id}" class="tab${active === id ? ' active' : ''}"${active === id ? ' aria-current="page"' : ''}>${icon(id)}<span>${label}</span></a>`,
  ).join('');
  return `${demo}
    <header class="topbar">
      <span class="brand">${esc(APP_NAME)}</span>
      <span class="date">${esc(prettyDay(localDate()))}</span>
      <a class="icon-btn" href="#/settings" aria-label="Settings">${icon('settings')}</a>
    </header>
    <main id="main" class="main">${inner}</main>
    <nav class="tabbar" aria-label="Main">${tabs}</nav>`;
}

export function render() {
  const data = store.get();
  let { route, params } = parseHash();
  if (!data.profile && route !== 'onboarding') route = 'onboarding';
  if (data.profile && route === 'onboarding') route = 'today';
  const view = VIEWS[route] ?? today;
  const ctx = { data, store, today: localDate(), params, route, go, toast, rerender: render };
  root.innerHTML = layout(route, view.render(ctx), data);
  view.mount?.(root, ctx);
  if (route !== lastRoute) {
    const h1 = root.querySelector('h1');
    if (h1) {
      h1.setAttribute('tabindex', '-1');
      h1.focus({ preventScroll: true });
    }
    window.scrollTo(0, 0);
    lastRoute = route;
  }
}

// Experiments whose last day has passed are closed on open.
store.update((d) => {
  closeFinished(d, localDate());
  if (d.profile) logEvent(d, 'open');
});

window.addEventListener('hashchange', render);
render();

if ('serviceWorker' in navigator && location.protocol.startsWith('http')) {
  navigator.serviceWorker.register('./sw.js').catch(() => {});
}
