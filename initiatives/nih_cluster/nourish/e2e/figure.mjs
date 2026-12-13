// Builds Figure 1 for the NOURISH narrative from the e2e screenshots: four demo-mode screens side by side.
//   node e2e/smoke.mjs --shots <dir> && node e2e/figure.mjs <dir> <out.png>
import { readdirSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

// Playwright is installed globally on the build machine (not a project dependency), so load it with require.
const { chromium } = createRequire(import.meta.url)('playwright');

const here = dirname(fileURLToPath(import.meta.url));
const [shotsDir, out] = process.argv.slice(2);
if (!shotsDir || !out) {
  console.error('usage: node e2e/figure.mjs <shots dir> <out.png>');
  process.exit(2);
}
const PANELS = [
  ['checkin-demo', '1. Daily check-in'],
  ['insights', '2. Pattern finder'],
  ['experiment-result', '3. Personal experiment'],
  ['report', '4. Clinician summary'],
];
const files = readdirSync(shotsDir);
const dataUrl = (p) => `data:${p.endsWith('.png') ? 'image/png' : 'font/woff2'};base64,${readFileSync(p).toString('base64')}`;
const panels = PANELS.map(([name, title]) => {
  const file = files.find((f) => f.replace(/^\d+-/, '') === `${name}.png`);
  if (!file) throw new Error(`no screenshot named *-${name}.png in ${shotsDir}`);
  return `<figure><figcaption>${title}</figcaption><img src="${dataUrl(join(shotsDir, file))}" alt=""></figure>`;
}).join('');
const font = dataUrl(join(here, '..', 'app', 'fonts', 'atkinson-hyperlegible-latin-700-normal.woff2'));

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1660, height: 900 }, deviceScaleFactor: 1.5 });
await page.setContent(`<!doctype html><style>
  @font-face { font-family: A; src: url(${font}) format('woff2'); font-weight: 700; }
  body { margin: 0; background: #fff; font: 700 26px A, sans-serif; color: #111; }
  .row { display: grid; grid-template-columns: repeat(4, 390px); gap: 20px; padding: 10px 20px 20px; width: max-content; }
  figure { margin: 0; } figcaption { margin: 0 0 4px; }
  img { display: block; width: 390px; border: 1.5px solid #111; }
</style><div class="row">${panels}</div>`);
await page.evaluate(() => Promise.all([document.fonts.ready, ...[...document.images].map((i) => i.decode())]));
await page.locator('.row').screenshot({ path: out });
await browser.close();
console.log(`wrote ${out}`);
