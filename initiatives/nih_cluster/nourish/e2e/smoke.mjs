// End-to-end check of the real app in Chromium, at phone size. Serves app/ over HTTP, walks a new user
// through onboarding, a check-in and a meal; then the demo through every screen; then reloads offline.
// Fails on any console error, any unlabeled form control, or any missing expected text.
//
//   node e2e/smoke.mjs                      # check only
//   node e2e/smoke.mjs --shots <dir>        # also save screenshots (2x) for the entry and the video script
import { mkdirSync, readFileSync, statSync } from 'node:fs';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { dirname, extname, join, normalize } from 'node:path';
import { fileURLToPath } from 'node:url';

// Playwright is installed globally on the build machine (not a project dependency), so load it with require.
const { chromium } = createRequire(import.meta.url)('playwright');

const here = dirname(fileURLToPath(import.meta.url));
const appDir = join(here, '..', 'app');
const shotsIdx = process.argv.indexOf('--shots');
const shotsDir = shotsIdx > 0 ? process.argv[shotsIdx + 1] : null;
if (shotsDir) mkdirSync(shotsDir, { recursive: true });

const TYPES = {
  '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml',
  '.png': 'image/png', '.webmanifest': 'application/manifest+json', '.json': 'application/json',
  '.woff2': 'font/woff2',
};
const server = createServer((req, res) => {
  const path = normalize(decodeURIComponent(new URL(req.url, 'http://x').pathname)).replace(/^(\.\.[/\\])+/, '');
  let file = join(appDir, path);
  try {
    if (statSync(file).isDirectory()) file = join(file, 'index.html');
    res.writeHead(200, { 'content-type': TYPES[extname(file)] ?? 'application/octet-stream' });
    res.end(readFileSync(file));
  } catch {
    res.writeHead(404).end('not found');
  }
});
await new Promise((r) => server.listen(0, '127.0.0.1', r));
const base = `http://127.0.0.1:${server.address().port}/`;

const failures = [];
const check = (ok, msg) => {
  if (!ok) failures.push(msg);
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${msg}`);
};

const browser = await chromium.launch();
const context = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: shotsDir ? 2 : 1, colorScheme: 'light' });
const page = await context.newPage();
const errors = [];
page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
page.on('pageerror', (e) => errors.push(String(e)));

let n = 0;
async function shot(name) {
  if (!shotsDir) return;
  n += 1;
  await page.evaluate(() => document.querySelectorAll('.toast').forEach((t) => t.remove()));
  await page.waitForTimeout(150);
  await page.screenshot({ path: join(shotsDir, `${String(n).padStart(2, '0')}-${name}.png`) });
}
async function text() {
  return page.locator('#app').innerText();
}
async function labelsOk(where) {
  const bad = await page.$$eval('input:not([type=hidden]), select, textarea', (els) =>
    els
      .filter((el) => !(el.labels?.length || el.getAttribute('aria-label') || el.closest('label')))
      .map((el) => el.outerHTML.slice(0, 80)),
  );
  check(bad.length === 0, `${where}: every form control has a label${bad.length ? ` (missing: ${bad.join(' | ')})` : ''}`);
}

// ---------------------------------------------------------------- new user
await page.goto(base);
await page.getByRole('button', { name: 'Get started' }).waitFor();
check((await text()).includes('No account. Everything stays on this phone.'), 'welcome screen states the privacy promise');
await shot('welcome');
await page.getByRole('button', { name: 'Get started' }).click();
await page.getByLabel('Rheumatoid arthritis').check();
await labelsOk('conditions');
await shot('conditions');
await page.getByRole('button', { name: 'Next' }).click();
check((await text()).includes('Morning stiffness'), 'RA starter symptoms offered');
await page.getByRole('button', { name: 'Start tracking' }).click();
await page.locator('#ck').waitFor();
await labelsOk('check-in');
await page.getByRole('button', { name: 'Raise Joint pain' }).click();
await page.getByRole('button', { name: 'Raise Joint pain' }).click();
check((await page.locator('#o-joint_pain').innerText()).startsWith('2'), 'plus button moves a rating');
await shot('checkin');
await page.getByRole('button', { name: 'Save check-in' }).click();
await page.getByText('Checked in', { exact: true }).waitFor();
check(true, 'check-in saved');

await page.getByRole('link', { name: 'Log a meal' }).click();
await page.locator('#q').fill('oat milk latte');
const typed = await page.locator('#results').innerText();
check(typed.includes('Caffeine') && !typed.includes('Dairy') && !typed.includes('Whole grains'), 'free text is tagged on the device (oat milk latte: caffeine, not dairy or grain)');
await page.locator('#q').press('Enter');
await page.locator('#q').fill('pizz');
await page.getByRole('button', { name: 'Pizza', exact: true }).click();
await page.getByRole('button', { name: 'Remove tag Nightshades from Pizza' }).click();
const chips = await page.locator('#items .chip.removable').allInnerTexts();
const names = await page.locator('#items .item-head strong').allInnerTexts();
check(names.join('|') === 'oat milk latte|Pizza' && !chips.some((c) => c.includes('Nightshades')) && chips.some((c) => c.includes('Dairy')), 'tags can be removed before saving');
await labelsOk('meal');
await shot('meal');
await page.getByRole('button', { name: 'Save meal' }).click();
await page.getByText('Meals').first().waitFor();
check((await text()).includes('oat milk latte, Pizza'), 'meal appears on Today');
check((await page.locator('.toast').count()) <= 1, 'messages replace each other instead of stacking');
check(!(await text()).includes('No check-in yesterday'), 'a first-day user is not asked about yesterday');
await shot('today-new-user');

await page.getByRole('link', { name: 'Report' }).click();
await page.getByRole('heading', { name: 'Report', level: 1 }).waitFor();
const stats = await page.locator('#stats-text').innerText();
check(stats.includes('checkin_days: 1') && stats.includes('meals_logged: 1') && !/pizza|latte|joint/i.test(stats), 'study stats count use and contain no health content');

// ---------------------------------------------------------------- demo
await page.evaluate(() => localStorage.clear());
await page.reload();
await page.getByRole('button', { name: 'Explore with demo data' }).click();
await page.locator('.demo-banner').waitFor();
check((await page.locator('.demo-banner').innerText()).includes('synthetic'), 'demo data is labeled synthetic');
await shot('today-demo');

await page.getByRole('link', { name: 'Insights' }).click();
await page.getByRole('heading', { name: 'Strong signals' }).waitFor();
const ins = await text();
check(/strong signal\s+dairy → joint pain/i.test(ins), 'pattern finder surfaces the planted dairy → joint pain effect');
check(/may reflect dairy instead/.test(ins), 'co-occurring food is attributed to dairy, not flagged on its own');
check(/The day after you had dairy/.test(ins), 'pattern is described at the right lag');
await shot('insights');
await page.locator('.pattern').first().getByText('How sure is this?').click();
await shot('insights-detail');
await page.getByRole('heading', { name: 'Nutrition, last 7 days' }).scrollIntoViewIfNeeded();
await shot('nutrition');

await page.getByRole('link', { name: 'Experiments' }).click();
await page.getByRole('heading', { name: 'Experiments', level: 1 }).waitFor();
const ex = await text();
check(ex.includes('Symptoms were worse in every "include" period'), 'experiment result is shown with its verdict');
check(/about 1 time in 4 if dairy had no effect, so treat it as a strong hint, not proof/.test(ex), 'a 3-pair verdict states how strong it is');
await shot('experiment-result');
await page.getByRole('link', { name: 'Plan an experiment' }).click();
await page.locator('#tag').selectOption('gluten');
check(await page.locator('#gluten-warn').isVisible(), 'gluten experiments warn about celiac testing first');
await page.getByRole('button', { name: 'Start experiment' }).click();
check(await page.locator('#exp-error').isVisible(), 'safety confirmations are required');
await labelsOk('plan experiment');
await shot('plan-experiment');
for (const name of [/check with my doctor/, /won't change my medications/, /stop and contact my care team/]) await page.getByLabel(name).check();
await page.getByRole('button', { name: 'Start experiment' }).click();
await page.getByText('Running', { exact: true }).waitFor();
check((await text()).includes('Results appear when the experiment ends'), 'a new experiment starts and hides interim results');
await shot('experiment-running');

await page.getByRole('link', { name: 'Report' }).click();
await page.getByRole('heading', { name: 'Report', level: 1 }).waitFor();
const rep = await text();
check(/synthetic demo data/i.test(rep) && rep.includes('Weekly average ratings'), 'clinician summary renders and is labeled');
await shot('report');
const [dl] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: 'Health record format (FHIR)' }).click()]);
const fhir = JSON.parse(readFileSync(await dl.path(), 'utf8'));
check(fhir.resourceType === 'Bundle' && fhir.entry.length > 100, 'FHIR export downloads as a Bundle');

await page.getByRole('link', { name: 'Settings' }).click();
await labelsOk('settings');
await shot('settings');

// Demo check-in (Figure 1, panel 1): opened and left without saving.
await page.goto(`${base}#/checkin`);
await page.getByRole('heading', { name: 'Check-in', level: 1 }).waitFor();
check(await page.locator('.demo-banner').isVisible(), 'demo banner shows on the check-in screen');
await labelsOk('demo check-in');
await shot('checkin-demo');

// ---------------------------------------------------------------- offline
await page.goto(`${base}#/today`);
await page.evaluate(async () => {
  const reg = await navigator.serviceWorker.ready;
  return Boolean(reg.active);
});
await page.reload();
await context.setOffline(true);
await page.reload();
await page.getByRole('heading', { name: 'Today' }).waitFor({ timeout: 5000 });
check(true, 'app reloads with the network off (service worker cache)');
await context.setOffline(false);

check(errors.length === 0, `no console errors${errors.length ? `: ${errors.join(' | ')}` : ''}`);
await browser.close();
server.close();
if (failures.length) {
  console.error(`\n${failures.length} check(s) failed`);
  process.exit(1);
}
console.log('\nall checks passed');
