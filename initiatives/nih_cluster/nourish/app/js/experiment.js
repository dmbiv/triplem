// Personal (n-of-1) food experiments: randomized, paired avoid/include periods, analyzed on the device.
//
// Design: `pairs` blocks, each holding one AVOID and one INCLUDE period of `periodDays` days in random
// order. The first `washoutDays` of every period are not analyzed (carry-over from the period before), nor
// are days the person marks as not followed. Analysis: per pair, mean(include) - mean(avoid); the effect is
// the mean of those differences. Because the order inside each pair was randomized, the exact two-sided
// randomization test flips the sign of every pair difference (2^pairs arrangements).

import { addDays, daysBetween } from './dates.js';
import { mean, mulberry32, tCritical, variance } from './stats.js';

export const DESIGN_DEFAULTS = { periodDays: 7, pairs: 3, washoutDays: 2 };
export const MEANINGFUL = 1.0; // points on the 0-10 scale for a "consistent" verdict (same bar as the pattern finder)
export const DESIGN_LIMITS = { periodDays: [4, 14], pairs: [2, 6], washoutDays: [0, 3] };

export function makeSchedule(pairs, seed) {
  const rng = mulberry32(seed);
  const out = [];
  for (let i = 0; i < pairs; i++) out.push(...(rng() < 0.5 ? ['avoid', 'include'] : ['include', 'avoid']));
  return out;
}

export function totalDays(exp) {
  return exp.schedule.length * exp.periodDays;
}

export function endDate(exp) {
  return addDays(exp.startDate, totalDays(exp) - 1);
}

/** Smallest two-sided p-value this design can produce, however clear the result. */
export function minAchievableP(pairs) {
  return Math.min(1, 2 / 2 ** pairs);
}

export function createExperiment({ id, tag, symptomId, startDate, periodDays, pairs, washoutDays, seed, now = Date.now() }) {
  const d = { ...DESIGN_DEFAULTS };
  const pd = periodDays ?? d.periodDays;
  const pr = pairs ?? d.pairs;
  const wd = washoutDays ?? d.washoutDays;
  if (pd < DESIGN_LIMITS.periodDays[0] || pd > DESIGN_LIMITS.periodDays[1]) throw new Error('period length out of range');
  if (pr < DESIGN_LIMITS.pairs[0] || pr > DESIGN_LIMITS.pairs[1]) throw new Error('number of pairs out of range');
  if (wd < 0 || wd >= pd - 1) throw new Error('washout must leave at least two analyzed days per period');
  const s = seed ?? (Math.floor(Math.random() * 2 ** 31) >>> 0);
  return {
    id,
    tag,
    symptomId,
    startDate,
    periodDays: pd,
    pairs: pr,
    washoutDays: wd,
    seed: s,
    schedule: makeSchedule(pr, s),
    status: 'active',
    createdAt: now,
  };
}

/** Where a date falls in the experiment, or null outside it. */
export function phaseOn(exp, day) {
  const k = daysBetween(exp.startDate, day);
  if (k < 0 || k >= totalDays(exp)) return null;
  const periodIndex = Math.floor(k / exp.periodDays);
  const dayInPeriod = k % exp.periodDays;
  return {
    dayNumber: k + 1,
    totalDays: totalDays(exp),
    periodIndex,
    pairIndex: Math.floor(periodIndex / 2),
    condition: exp.schedule[periodIndex],
    dayInPeriod,
    isWashout: dayInPeriod < exp.washoutDays,
  };
}

/** Exact two-sided sign-flip randomization p-value for the mean of paired differences. */
export function signFlipP(diffs) {
  const m = diffs.length;
  if (!m) return 1;
  const obs = Math.abs(mean(diffs));
  let hits = 0;
  const total = 2 ** m;
  for (let mask = 0; mask < total; mask++) {
    let s = 0;
    for (let i = 0; i < m; i++) s += mask & (1 << i) ? -diffs[i] : diffs[i];
    if (Math.abs(s / m) >= obs - 1e-12) hits++;
  }
  return hits / total;
}

/**
 * Analyze an experiment against logged check-ins (data.checkins[day].scores[symptomId] and .adherence).
 * Works on partial data: only pairs with at least two analyzed days in both periods count.
 */
export function analyzeExperiment(exp, data, today) {
  const periods = exp.schedule.map((condition, i) => ({ condition, index: i, values: [], skipped: 0 }));
  let followed = 0;
  let asked = 0;
  for (let k = 0; k < totalDays(exp); k++) {
    const day = addDays(exp.startDate, k);
    if (today && day > today) break;
    const ph = phaseOn(exp, day);
    const ck = data.checkins[day];
    if (ck?.adherence) {
      asked++;
      if (ck.adherence !== 'no') followed++;
    }
    if (ph.isWashout) continue;
    const y = ck?.scores?.[exp.symptomId];
    if (!Number.isFinite(y)) continue;
    if (ck.adherence === 'no') {
      periods[ph.periodIndex].skipped++;
      continue;
    }
    periods[ph.periodIndex].values.push(y);
  }
  for (const p of periods) p.mean = p.values.length ? mean(p.values) : null;

  const pairDiffs = [];
  for (let i = 0; i < exp.pairs; i++) {
    const a = periods[2 * i];
    const b = periods[2 * i + 1];
    if (a.values.length < 2 || b.values.length < 2) continue;
    const inc = a.condition === 'include' ? a : b;
    const avo = a.condition === 'avoid' ? a : b;
    pairDiffs.push({ pair: i, diff: inc.mean - avo.mean, include: inc.mean, avoid: avo.mean });
  }
  const diffs = pairDiffs.map((p) => p.diff);
  const complete = today ? today > endDate(exp) : true;
  const out = {
    complete,
    periods,
    pairDiffs,
    adherence: asked ? followed / asked : null,
    pairsAnalyzed: diffs.length,
    minP: minAchievableP(exp.pairs),
  };
  if (diffs.length < 2) return { ...out, verdict: 'insufficient', effect: null, ci: null, p: null, consistent: 0 };

  const effect = mean(diffs);
  const sameSign = diffs.filter((d) => Math.sign(d) === Math.sign(effect) && d !== 0).length;
  const sd = Math.sqrt(variance(diffs));
  const half = tCritical(diffs.length - 1) * (sd / Math.sqrt(diffs.length));
  let verdict;
  if (Math.abs(effect) < 0.5) verdict = 'no-difference';
  else if (sameSign < diffs.length) verdict = 'mixed';
  else if (Math.abs(effect) < MEANINGFUL) verdict = 'small';
  else verdict = effect > 0 ? 'consistent-worse' : 'consistent-better';
  return { ...out, verdict, effect, ci: [effect - half, effect + half], p: signFlipP(diffs), consistent: sameSign };
}

export const VERDICT_TEXT = {
  insufficient: 'Not enough logged days yet to compare periods.',
  'no-difference': 'No meaningful difference between the periods so far.',
  'consistent-worse': 'Symptoms were worse in every "include" period than in its paired "avoid" period.',
  'consistent-better': 'Symptoms were better in every "include" period than in its paired "avoid" period.',
  mixed: 'Mixed: the difference did not point the same way in every pair.',
  small: 'A small difference (under 1 point) in the same direction in every pair: it may be chance.',
};

/** The running experiment on a given day, with its phase, or null. */
export function currentExperiment(data, day) {
  for (const exp of data.experiments ?? []) {
    if (exp.status !== 'active') continue;
    const ph = phaseOn(exp, day);
    if (ph) return { exp, ph };
  }
  return null;
}

/** Mark experiments whose last day has passed as done. Returns true if anything changed. */
export function closeFinished(data, today) {
  let changed = false;
  for (const exp of data.experiments ?? []) {
    if (exp.status === 'active' && endDate(exp) < today) {
      exp.status = 'done';
      changed = true;
    }
  }
  return changed;
}
