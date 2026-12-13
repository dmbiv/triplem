import assert from 'node:assert/strict';
import { test } from 'node:test';

import { addDays, daysBetween, tsAt } from '../app/js/dates.js';
import { DEMO_EFFECT, generateDemo } from '../app/js/demo.js';
import { studyStats } from '../app/js/engagement.js';
import {
  analyzeExperiment,
  createExperiment,
  endDate,
  makeSchedule,
  minAchievableP,
  phaseOn,
  signFlipP,
} from '../app/js/experiment.js';
import { FOODS, TAG_IDS, searchFoods } from '../app/js/foods.js';
import { snapshot } from '../app/js/nutrition.js';
import { describePattern, explainedByText, exposure, dayIndex, findPatterns } from '../app/js/patterns.js';
import { buildSummary, reminderICS, toCSV, toFHIR } from '../app/js/report.js';
import { mulberry32, randn } from '../app/js/stats.js';
import { addMeal, createStore, emptyData, mealsOn, memoryStorage, migrate, recentMeals, saveCheckin, slotFor } from '../app/js/store.js';
import { suggestTags } from '../app/js/tagger.js';

const END = '2026-12-01';

// ------------------------------------------------------------------ food library and tagger

test('every library tag is a known tag and names are unique', () => {
  const names = new Set();
  for (const f of FOODS) {
    for (const t of f.tags) assert.ok(TAG_IDS.includes(t), `${f.name}: unknown tag ${t}`);
    assert.ok(!names.has(f.name), `duplicate ${f.name}`);
    names.add(f.name);
  }
});

test('food search ranks prefix matches first', () => {
  const r = searchFoods('pas');
  assert.ok(r.length > 0);
  assert.ok(r[0].name.toLowerCase().startsWith('pas'));
  assert.deepEqual(searchFoods('   '), []);
  const custom = [{ id: 'c1', name: 'Pastéis de nata', tags: ['dairy'] }];
  assert.ok(searchFoods('past', custom).some((f) => f.id === 'c1'));
});

const tagCases = [
  ['oat milk latte', ['caffeine'], ['dairy', 'whole_grain']],
  ['oatmeal with berries', ['whole_grain', 'fruit'], []],
  ['latte', ['caffeine', 'dairy'], []],
  ['rice noodles with tofu', ['soy'], ['gluten']],
  ['gluten-free pasta', [], ['gluten']],
  ['spaghetti and meatballs with marinara', ['gluten', 'red_meat', 'nightshade'], []],
  ['sweet potato fries', ['vegetable'], ['nightshade']],
  ['scrambled eggs and bacon', ['egg', 'processed_meat'], []],
  ['eggplant parmesan', ['nightshade', 'dairy', 'vegetable'], ['egg']],
  ['turkey burger', ['gluten'], ['red_meat']],
  ['peanut butter toast', ['nuts_seeds', 'gluten'], ['dairy']],
  ['decaf coffee', [], ['caffeine']],
  ['chamomile tea', [], ['caffeine']],
  ['ginger ale', [], ['alcohol']],
  ['root beer float with ice cream', ['dairy'], ['alcohol', 'gluten']],
  ['salmon with black pepper', ['fish'], ['nightshade']],
  ['green beans', ['vegetable'], ['legumes']],
  ['black bean soup', ['legumes'], []],
  ['diet soda', [], ['added_sugar']],
  ['two glasses of wine', ['alcohol'], []],
];

for (const [text, has, hasNot] of tagCases) {
  test(`tagger: "${text}"`, () => {
    const tags = suggestTags(text);
    for (const t of has) assert.ok(tags.includes(t), `${text}: expected ${t}, got ${tags}`);
    for (const t of hasNot) assert.ok(!tags.includes(t), `${text}: did not expect ${t}, got ${tags}`);
  });
}

test('tagger merges library tags for an exact library name', () => {
  assert.ok(suggestTags('Chili with beans and beef').includes('legumes'));
});

// ------------------------------------------------------------------ store

test('store persists, migrates and rejects foreign data', () => {
  const storage = memoryStorage();
  const s = createStore(storage, 'k');
  s.update((d) => {
    d.profile = { conditions: ['ra'], symptoms: [{ id: 'overall', label: 'Overall symptoms' }] };
    addMeal(d, { ts: Date.parse('2026-12-01T12:00:00'), slot: 'lunch', items: [{ name: 'Pizza', tags: ['gluten'] }] }, 9000);
    saveCheckin(d, '2026-12-01', { scores: { overall: 4 } }, 20000);
  });
  const s2 = createStore(storage, 'k');
  assert.equal(s2.get().meals.length, 1);
  assert.equal(s2.get().checkins['2026-12-01'].scores.overall, 4);
  assert.equal(s2.get().events.filter((e) => e.k === 'meal')[0].ms, 9000);
  assert.throws(() => migrate({ hello: 1 }));
  assert.throws(() => migrate({ schema: 99 }));
  storage.setItem('k', '{not json');
  assert.equal(createStore(storage, 'k').get().meals.length, 0);
});

test('recent meals are distinct and newest first', () => {
  const d = emptyData();
  const t0 = Date.parse('2026-12-01T08:00:00');
  addMeal(d, { ts: t0, slot: 'breakfast', items: [{ name: 'Eggs', tags: ['egg'] }] });
  addMeal(d, { ts: t0 + 3600e3, slot: 'breakfast', items: [{ name: 'Oatmeal', tags: [] }] });
  addMeal(d, { ts: t0 + 7200e3, slot: 'breakfast', items: [{ name: 'Eggs', tags: ['egg'] }] });
  const r = recentMeals(d);
  assert.deepEqual(r.map((m) => m.items[0].name), ['Eggs', 'Oatmeal']);
});

// ------------------------------------------------------------------ pattern finder

/** Synthetic person: `tag` on day d raises `overall` on day d+lag by `effect` points. */
function synthetic({ days = 60, effect = 2, lag = 1, seed = 1, noise = 0.8, p = 0.45 }) {
  const rng = mulberry32(seed);
  const d = emptyData();
  d.profile = { conditions: ['ra'], symptoms: [{ id: 'overall', label: 'Overall symptoms' }] };
  const start = addDays(END, -(days - 1));
  const ate = {};
  for (let i = 0; i < days; i++) {
    const day = addDays(start, i);
    const yes = rng() < p;
    ate[day] = yes;
    const other = rng() < 0.5 ? { name: 'Apple', tags: ['fruit'] } : { name: 'Rice', tags: [] };
    const items = [yes ? { name: 'Cheese', tags: ['dairy'] } : other];
    d.meals.push({ id: `m${i}a`, ts: 0, day, slot: 'lunch', items });
    d.meals.push({ id: `m${i}b`, ts: 0, day, slot: 'dinner', items: [{ name: 'Rice', tags: [] }] });
    const cause = ate[addDays(day, -lag)] ? effect : 0;
    d.checkins[day] = { day, scores: { overall: 3 + cause + randn(rng) * noise }, stress: Math.round(rng() * 8) };
  }
  return d;
}

test('pattern finder waits for enough days', () => {
  const r = findPatterns(synthetic({ days: 10 }));
  assert.equal(r.status, 'insufficient');
  assert.equal(r.daysLogged, 10);
});

test('pattern finder recovers a planted next-day effect at the right lag', () => {
  const r = findPatterns(synthetic({ days: 60, effect: 2, lag: 1 }));
  assert.equal(r.status, 'ok');
  const top = r.strong.find((t) => t.tag === 'dairy');
  assert.ok(top, 'expected a strong dairy signal');
  assert.equal(top.lag, 1);
  assert.ok(top.ci[0] < 2 && top.ci[1] > 2, `CI ${top.ci} should cover 2`);
  assert.match(describePattern(top), /^The day after you had dairy, your overall symptoms rating was \d\.\d points higher on average \(likely range/);
});

test('pattern finder stays quiet on pure noise (false positive rate)', () => {
  let flagged = 0;
  for (let seed = 1; seed <= 40; seed++) {
    const r = findPatterns(synthetic({ days: 45, effect: 0, seed }));
    if (r.strong.length) flagged++;
  }
  // 40 null datasets, each with ~6 tests at FDR 10%: a handful of false alarms at most
  assert.ok(flagged <= 4, `${flagged} of 40 null datasets flagged a strong signal`);
});

test('a food eaten alongside the real trigger is attributed to it, not flagged on its own', () => {
  const rng = mulberry32(3);
  const d = emptyData();
  d.profile = { symptoms: [{ id: 'overall', label: 'Overall symptoms' }] };
  const start = addDays(END, -59);
  const ate = {};
  for (let i = 0; i < 60; i++) {
    const day = addDays(start, i);
    const cheese = rng() < 0.45;
    const crackers = cheese ? rng() < 0.8 : rng() < 0.15; // usually eaten with the cheese
    ate[day] = cheese;
    const items = [{ name: 'Rice', tags: [] }];
    if (cheese) items.push({ name: 'Cheese', tags: ['dairy'] });
    if (crackers) items.push({ name: 'Crackers', tags: ['gluten'] });
    d.meals.push({ id: `a${i}`, ts: 0, day, slot: 'lunch', items });
    d.meals.push({ id: `b${i}`, ts: 0, day, slot: 'dinner', items: [{ name: 'Apple', tags: ['fruit'] }] });
    d.checkins[day] = { day, scores: { overall: 3 + (ate[addDays(day, -1)] ? 2.5 : 0) + randn(rng) * 0.8 } };
  }
  const r = findPatterns(d);
  assert.ok(r.strong.some((t) => t.tag === 'dairy'), 'dairy stays a strong signal');
  const gluten = [...r.strong, ...r.possible].find((t) => t.tag === 'gluten');
  assert.ok(gluten, 'the co-eaten food shows up (seeded data)');
  assert.equal(gluten.level, 'possible');
  assert.equal(gluten.explainedBy?.tag, 'dairy');
  assert.match(explainedByText(gluten), /may reflect dairy instead: the two are often eaten together/);
});

test('exposure is unknown on days without a full food log', () => {
  const d = emptyData();
  d.meals.push({ id: 'a', ts: 0, day: END, slot: 'lunch', items: [{ name: 'Apple', tags: ['fruit'] }] });
  const days = dayIndex(d);
  assert.equal(exposure(d, days, END, 'fruit'), 1);
  assert.equal(exposure(d, days, END, 'dairy'), null); // one meal logged: can't say dairy was absent
  d.checkins[END] = { dietComplete: true };
  assert.equal(exposure(d, days, END, 'dairy'), 0);
});

// ------------------------------------------------------------------ experiments

test('schedule is reproducible and balanced within each pair', () => {
  const a = makeSchedule(4, 99);
  assert.deepEqual(a, makeSchedule(4, 99));
  for (let i = 0; i < 4; i++) assert.deepEqual([a[2 * i], a[2 * i + 1]].sort(), ['avoid', 'include']);
});

test('design limits and minimum p', () => {
  assert.equal(minAchievableP(3), 0.25);
  assert.equal(minAchievableP(5), 0.0625);
  assert.throws(() => createExperiment({ tag: 'dairy', symptomId: 'x', startDate: END, periodDays: 3 }));
  assert.throws(() => createExperiment({ tag: 'dairy', symptomId: 'x', startDate: END, periodDays: 4, washoutDays: 3 }));
});

test('phases map days to periods and washouts', () => {
  const e = createExperiment({ tag: 'dairy', symptomId: 'overall', startDate: END, periodDays: 7, pairs: 2, washoutDays: 2, seed: 5 });
  assert.equal(phaseOn(e, addDays(END, -1)), null);
  assert.equal(phaseOn(e, END).dayNumber, 1);
  assert.equal(phaseOn(e, END).isWashout, true);
  assert.equal(phaseOn(e, addDays(END, 2)).isWashout, false);
  assert.equal(phaseOn(e, addDays(END, 7)).periodIndex, 1);
  assert.equal(phaseOn(e, addDays(END, 27)).periodIndex, 3);
  assert.equal(phaseOn(e, addDays(END, 28)), null);
  assert.equal(daysBetween(END, endDate(e)), 27);
});

test('sign-flip randomization test is exact', () => {
  assert.equal(signFlipP([1, 1, 1]), 0.25);
  assert.equal(signFlipP([2, 2, 2, 2]), 0.125);
  assert.equal(signFlipP([1, -1]), 1);
});

test('experiment analysis finds a consistent effect and skips washout and unfollowed days', () => {
  const e = createExperiment({ tag: 'dairy', symptomId: 'overall', startDate: END, periodDays: 6, pairs: 3, washoutDays: 2, seed: 11 });
  const data = emptyData();
  for (let k = 0; k < 36; k++) {
    const day = addDays(END, k);
    const ph = phaseOn(e, day);
    let y = ph.condition === 'include' ? 6 : 3;
    if (ph.isWashout) y = 10; // must be ignored
    const adherence = k === 3 ? 'no' : 'yes';
    if (k === 3) y = 10; // unfollowed day: must be ignored
    data.checkins[day] = { scores: { overall: y }, adherence };
  }
  const r = analyzeExperiment(e, data, addDays(END, 40));
  assert.equal(r.complete, true);
  assert.equal(r.verdict, 'consistent-worse');
  assert.equal(r.effect, 3);
  assert.equal(r.p, 0.25);
  assert.equal(r.consistent, 3);
  assert.ok(Math.abs(r.adherence - 35 / 36) < 1e-12);
  const partial = analyzeExperiment(e, data, addDays(END, 8));
  assert.equal(partial.verdict, 'insufficient');
  assert.equal(partial.complete, false);
});

// ------------------------------------------------------------------ demo data, reports, exports

test('demo data is labeled synthetic and the engine recovers its planted effect', () => {
  const d = generateDemo({ endDay: END });
  assert.equal(d.profile.demo, true);
  const r = findPatterns(d);
  const hit = r.strong.find((t) => t.tag === DEMO_EFFECT.tag && t.symptomId === 'joint_pain');
  assert.ok(hit, 'joint pain / dairy pattern should be found');
  assert.ok(r.strong.every((t) => t.tag === 'dairy'), `only dairy should be strong, got ${r.strong.map((t) => t.tag)}`);
  assert.equal(hit.lag, DEMO_EFFECT.lag);
  const exp = d.experiments[0];
  assert.equal(exp.status, 'done');
  const res = analyzeExperiment(exp, d, END);
  assert.equal(res.complete, true);
  assert.equal(res.verdict, 'consistent-worse');
});

test('demo loaded in the morning shows no future meals and leaves earlier days unchanged', () => {
  const full = generateDemo({ endDay: END });
  const morning = generateDemo({ endDay: END, now: tsAt(END, 9) });
  assert.ok(mealsOn(morning, END).every((m) => m.ts <= tsAt(END, 9)));
  assert.ok(mealsOn(full, END).length > mealsOn(morning, END).length);
  const strip = (d) => JSON.stringify(d.meals.filter((m) => m.day !== END).map(({ ts, slot, items }) => [ts, slot, items]));
  assert.equal(strip(morning), strip(full));
  assert.ok(morning.checkins[END].ts <= tsAt(END, 9));
  const last28 = Array.from({ length: 28 }, (_, i) => addDays(END, -i));
  assert.ok(last28.some((d) => full.checkins[d]?.flare), 'the 4-week chart should have flare days to mark');
});

test('meals list in time order and late-night meals default to snack', () => {
  const d = generateDemo({ endDay: END });
  const ts = mealsOn(d, END).map((m) => m.ts);
  assert.deepEqual(ts, [...ts].sort((a, b) => a - b));
  assert.equal(slotFor(tsAt(END, 1)), 'snack');
  assert.equal(slotFor(tsAt(END, 8)), 'breakfast');
  assert.equal(slotFor(tsAt(END, 10, 45)), 'lunch');
  assert.equal(slotFor(tsAt(END, 19)), 'dinner');
  assert.equal(slotFor(tsAt(END, 22)), 'snack');
});

test('nutrition snapshot counts food groups in the window', () => {
  const d = generateDemo({ endDay: END });
  const s = snapshot(d, END, 7);
  assert.equal(s.window, 7);
  assert.ok(s.daysLogged >= 6);
  assert.ok(s.groups.find((g) => g.tag === 'vegetable').days > 0);
});

test('clinician summary, CSV and FHIR exports', () => {
  const d = generateDemo({ endDay: END });
  const sum = buildSummary(d, { to: END, days: 28 });
  assert.equal(sum.demo, true);
  assert.equal(sum.weeks.length, 4);
  assert.ok(sum.checkinDays > 20);
  assert.ok(sum.experiments[0].result.verdict);

  const csv = toCSV(d);
  const lines = csv.trim().split('\r\n');
  assert.ok(lines[0].startsWith('date,Overall symptoms,Joint pain'));
  assert.ok(lines[0].endsWith(',data_source'));
  assert.ok(lines.slice(1).every((l) => l.endsWith(',"synthetic demo data, not a real person"')));
  assert.ok(lines.length > 80);

  const fhir = toFHIR(d, Date.parse('2026-12-02T00:00:00Z'));
  assert.equal(fhir.resourceType, 'Bundle');
  assert.equal(fhir.type, 'collection');
  assert.ok(fhir.entry.length > 300);
  const obs = fhir.entry[0].resource;
  assert.equal(obs.resourceType, 'Observation');
  assert.equal(obs.status, 'final');
  assert.ok(Number.isInteger(obs.valueInteger));
  assert.match(fhir.meta.tag[0].display, /synthetic demo data/);
  const urls = new Set(fhir.entry.map((e) => e.fullUrl));
  assert.equal(urls.size, fhir.entry.length);
});

test('CSV escapes commas, quotes and newlines in notes', () => {
  const d = emptyData();
  d.profile = { symptoms: [{ id: 'overall', label: 'Overall symptoms' }] };
  d.checkins[END] = { scores: { overall: 2 }, note: 'ate "out", felt\nok' };
  const csv = toCSV(d);
  assert.ok(csv.includes('"ate ""out"", felt\nok"'));
  assert.ok(!csv.includes('data_source'), 'real exports carry no demo column');
});

test('reminder calendar file is a daily event', () => {
  const ics = reminderICS(20, 0, Date.parse('2026-12-01T12:00:00'));
  assert.match(ics, /RRULE:FREQ=DAILY/);
  assert.match(ics, /DTSTART:20261201T200000/);
  assert.ok(ics.endsWith('END:VCALENDAR\r\n'));
});

test('study stats carry no health content', () => {
  const d = generateDemo({ endDay: END });
  const s = studyStats(d, Date.parse(`${END}T21:00:00`));
  assert.equal(s.demo_data, true);
  assert.ok(s.checkin_days > 70);
  assert.ok(s.median_checkin_seconds > 10 && s.median_checkin_seconds < 40);
  const text = JSON.stringify(s).toLowerCase();
  for (const word of ['dairy', 'joint', 'pain', 'pizza', 'flare', 'note']) assert.ok(!text.includes(word), word);
});
