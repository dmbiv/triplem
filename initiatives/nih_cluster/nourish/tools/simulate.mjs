// Operating characteristics of the on-device methods, by simulation (seeded, reproducible):
//   - pattern finder: false-alarm rate on data with no food effect, and detection rate for planted effects
//   - experiment: how often each verdict comes out, with and without a real effect
// Run: node tools/simulate.mjs [--runs 300] [--json out.json]
import { writeFileSync } from 'node:fs';

import { addDays } from '../app/js/dates.js';
import { analyzeExperiment, createExperiment, phaseOn } from '../app/js/experiment.js';
import { findPatterns } from '../app/js/patterns.js';
import { mulberry32, randn } from '../app/js/stats.js';
import { emptyData } from '../app/js/store.js';

const argv = process.argv.slice(2);
const RUNS = Number(argv[argv.indexOf('--runs') + 1]) || 300;
const jsonOut = argv.includes('--json') ? argv[argv.indexOf('--json') + 1] : null;
const END = '2026-12-01';
const TAGS = ['dairy', 'gluten', 'caffeine', 'added_sugar', 'nightshade', 'alcohol'];
const PROBS = [0.45, 0.6, 0.7, 0.4, 0.35, 0.15];
const NOISE = 1.0; // day-to-day SD of the symptom rating, in points
const AR = 0.35; // flare persistence: share of yesterday's deviation carried into today

/** One simulated person: six common foods eaten independently; `effect` points the day after `tag`. */
function person({ days, effect = 0, tag = 'dairy', lag = 1, seed }) {
  const rng = mulberry32(seed);
  const d = emptyData();
  d.profile = { symptoms: [{ id: 'overall', label: 'Overall symptoms' }] };
  const start = addDays(END, -(days - 1));
  const ate = {};
  let dev = 0;
  for (let i = 0; i < days; i++) {
    const day = addDays(start, i);
    const tags = TAGS.filter((_, j) => rng() < PROBS[j]);
    ate[day] = new Set(tags);
    d.meals.push({ id: `a${i}`, ts: 0, day, slot: 'lunch', items: [{ name: 'x', tags }] });
    d.meals.push({ id: `b${i}`, ts: 0, day, slot: 'dinner', items: [{ name: 'y', tags: [] }] });
    const stress = Math.round(4 + randn(rng) * 1.8);
    dev = AR * dev + randn(rng) * NOISE;
    const cause = ate[addDays(day, -lag)]?.has(tag) ? effect : 0;
    d.checkins[day] = { day, scores: { overall: 3.5 + cause + 0.2 * (stress - 4) + dev }, stress };
  }
  return d;
}

function finder() {
  const rows = [];
  for (const days of [21, 28, 45, 60]) {
    let anyStrong = 0;
    let anyFlag = 0;
    for (let s = 1; s <= RUNS; s++) {
      const r = findPatterns(person({ days, effect: 0, seed: 1000 + s }));
      if (r.strong.length) anyStrong++;
      if (r.strong.length || r.possible.length) anyFlag++;
    }
    rows.push({ kind: 'null', days, effect: 0, strong_rate: anyStrong / RUNS, any_flag_rate: anyFlag / RUNS });
    for (const effect of [1.0, 1.5, 2.0]) {
      let hit = 0;
      let rightLag = 0;
      let wrongStrong = 0;
      for (let s = 1; s <= RUNS; s++) {
        const r = findPatterns(person({ days, effect, seed: 5000 + s }));
        const h = r.strong.find((t) => t.tag === 'dairy');
        if (h) hit++;
        if (h?.lag === 1) rightLag++;
        if (r.strong.some((t) => t.tag !== 'dairy')) wrongStrong++;
      }
      rows.push({ kind: 'effect', days, effect, detect_rate: hit / RUNS, right_lag_rate: rightLag / RUNS, other_food_strong_rate: wrongStrong / RUNS });
    }
  }
  return rows;
}

function experiment() {
  const rows = [];
  for (const [pairs, periodDays] of [[3, 7], [4, 7], [4, 5], [6, 4]]) {
    for (const effect of [0, 1.0, 2.0]) {
      const counts = {};
      for (let s = 1; s <= RUNS; s++) {
        const rng = mulberry32(9000 + s);
        const exp = createExperiment({ tag: 'dairy', symptomId: 'overall', startDate: END, periodDays, pairs, washoutDays: 2, seed: 77 + s });
        const data = emptyData();
        let dev = 0;
        let inc = 0; // carry-over: effect builds over two days and fades over two
        for (let k = 0; k < pairs * 2 * periodDays; k++) {
          const day = addDays(END, k);
          const ph = phaseOn(exp, day);
          inc = ph.condition === 'include' ? Math.min(1, inc + 0.5) : Math.max(0, inc - 0.5);
          dev = AR * dev + randn(rng) * NOISE;
          data.checkins[day] = { scores: { overall: 3.5 + effect * inc + dev }, adherence: 'yes' };
        }
        const v = analyzeExperiment(exp, data, addDays(END, 400)).verdict;
        counts[v] = (counts[v] ?? 0) + 1;
      }
      const rate = (k) => (counts[k] ?? 0) / RUNS;
      rows.push({
        pairs,
        periodDays,
        days: pairs * 2 * periodDays,
        effect,
        consistent_worse: rate('consistent-worse'),
        consistent_better: rate('consistent-better'),
        small: rate('small'),
        mixed: rate('mixed'),
        no_difference: rate('no-difference'),
      });
    }
  }
  return rows;
}

const pct = (x) => `${(100 * x).toFixed(1)}%`;
const out = { runs: RUNS, noise_sd: NOISE, ar: AR, foods: TAGS.length, finder: finder(), experiment: experiment() };

console.log(`Pattern finder (${RUNS} simulated people per row; 6 foods, 3 lags, 1 symptom: 18 comparisons each)`);
for (const r of out.finder) {
  if (r.kind === 'null') console.log(`  ${r.days} days, no real effect: any strong signal ${pct(r.strong_rate)}, any flag at all ${pct(r.any_flag_rate)}`);
  else console.log(`  ${r.days} days, +${r.effect} points: detected ${pct(r.detect_rate)} (right lag ${pct(r.right_lag_rate)}), another food strong ${pct(r.other_food_strong_rate)}`);
}
console.log(`\nExperiment verdicts (${RUNS} runs per row)`);
for (const r of out.experiment) {
  console.log(`  ${r.pairs} pairs x ${r.periodDays} d (${r.days} d), true effect ${r.effect}: worse ${pct(r.consistent_worse)}, better ${pct(r.consistent_better)}, small ${pct(r.small)}, mixed ${pct(r.mixed)}, no difference ${pct(r.no_difference)}`);
}
if (jsonOut) writeFileSync(jsonOut, `${JSON.stringify(out, null, 2)}\n`);
