// Pattern finder: does a symptom tend to be different after days with a given food tag?
//
// For each symptom, tag and lag (same day, next day, two days later) it fits
//   symptom[d] = a + b * ate_tag[d - lag] + c * symptom[d - 1] + (sleep, stress, missed medication)
// by least squares. Yesterday's symptom soaks up flare persistence; the other terms soak up common
// confounders when they are logged. b is the estimated difference in points (0-10 scale).
// All tests are corrected together (Benjamini-Hochberg), and results are worded as patterns to test,
// never as causes or diagnoses.

import { addDays } from './dates.js';
import { TAG_IDS, tagLabel } from './foods.js';
import { bhAdjust, mean, ols, tCritical } from './stats.js';

export const PATTERN_DEFAULTS = {
  lags: [0, 1, 2],
  minDays: 21, // check-in days before the finder runs
  minRows: 18, // usable days for one comparison (lagged comparisons lose the first days)
  minExposed: 4, // days with the tag
  minUnexposed: 4, // fully logged days without it
  minEffect: 1.0, // points on the 0-10 scale worth mentioning
  fdr: 0.05, // false discovery rate for a "strong" signal (tools/simulate.mjs shows the trade-off)
  covariateCoverage: 0.7, // a covariate is used when logged on at least this share of days
};

/** Per day: tags eaten and number of meals logged. */
export function dayIndex(data) {
  const days = new Map();
  for (const m of data.meals) {
    const d = days.get(m.day) ?? { tags: new Set(), meals: 0 };
    d.meals += 1;
    for (const it of m.items) for (const t of it.tags) d.tags.add(t);
    days.set(m.day, d);
  }
  return days;
}

/** A day counts as fully logged if the check-in says so, else if it has two or more meals. */
export function dietComplete(info, checkin) {
  if (typeof checkin?.dietComplete === 'boolean') return checkin.dietComplete;
  return (info?.meals ?? 0) >= 2;
}

/** 1 if the tag was eaten that day, 0 if the day is fully logged without it, null if unknown. */
export function exposure(data, days, day, tag) {
  const info = days.get(day);
  if (info?.tags.has(tag)) return 1;
  return dietComplete(info, data.checkins[day]) ? 0 : null;
}

const COVARIATES = [
  ['sleep', (ck) => ck?.sleepHours],
  ['stress', (ck) => ck?.stress],
  ['missed medication', (ck) => (ck?.medsTaken === false ? 1 : ck?.medsTaken === true ? 0 : undefined)],
];

function levelRank(t) {
  return t.level === 'strong' ? 0 : t.level === 'possible' ? 1 : 2;
}

/**
 * Fit one model for symptom context `ctx`, exposure `tag` at `lag`. `extra` ({tag, lag}) adds a second food
 * as a covariate, used to check whether a signal is explained by another food eaten with it (or instead of it).
 */
function fitOne(data, days, ctx, tag, lag, extra, o) {
  const { s, rows, covs } = ctx;
  const X = [];
  const y = [];
  const other = [];
  rows.forEach((r, i) => {
    const x = exposure(data, days, addDays(r.d, -lag), tag);
    if (x === null) return;
    const row = [1, x, r.prev, ...covs.map((c) => c.vals[i])];
    if (extra) {
      const z = exposure(data, days, addDays(r.d, -extra.lag), extra.tag);
      if (z === null) return;
      row.push(z);
      other.push(z);
    }
    X.push(row);
    y.push(r.y);
  });
  const nExposed = X.reduce((n, row) => n + row[1], 0);
  const nUnexposed = X.length - nExposed;
  if (X.length < o.minRows || nExposed < o.minExposed || nUnexposed < o.minUnexposed) return null;
  const fit = ols(X, y);
  if (!fit || fit.df < 5) return null;
  const effect = fit.beta[1];
  const se = fit.se[1];
  const tc = tCritical(fit.df);
  const out = {
    symptomId: s.id,
    symptom: s.label,
    tag,
    tagLabel: tagLabel(tag),
    lag,
    effect,
    se,
    p: fit.p[1],
    ci: [effect - tc * se, effect + tc * se],
    n: X.length,
    nExposed,
    nUnexposed,
    meanExposed: mean(y.filter((_, j) => X[j][1] === 1)),
    meanUnexposed: mean(y.filter((_, j) => X[j][1] === 0)),
    adjustedFor: ["yesterday's symptoms", ...covs.map((c) => c.name)],
  };
  if (extra) out.together = correlation(X.map((r) => r[1]), other);
  return out;
}

function correlation(a, b) {
  const ma = mean(a);
  const mb = mean(b);
  let sab = 0;
  let saa = 0;
  let sbb = 0;
  for (let i = 0; i < a.length; i++) {
    sab += (a[i] - ma) * (b[i] - mb);
    saa += (a[i] - ma) ** 2;
    sbb += (b[i] - mb) ** 2;
  }
  return saa && sbb ? sab / Math.sqrt(saa * sbb) : 0;
}

export function findPatterns(data, opts = {}) {
  const o = { ...PATTERN_DEFAULTS, ...opts };
  const symptoms = data.profile?.symptoms ?? [];
  const checkinDays = Object.keys(data.checkins).sort();
  const daysLogged = checkinDays.length;
  const base = { daysLogged, needed: o.minDays, tests: 0, strong: [], possible: [], all: [] };
  if (daysLogged < o.minDays) return { status: 'insufficient', ...base };

  const days = dayIndex(data);
  const usedTags = TAG_IDS.filter((t) => [...days.values()].some((d) => d.tags.has(t)));
  const tests = [];
  const contexts = new Map();

  for (const s of symptoms) {
    const rows = checkinDays
      .map((d) => ({ d, y: data.checkins[d].scores?.[s.id] }))
      .filter((r) => Number.isFinite(r.y));
    if (rows.length < o.minDays) continue;
    const ybar = mean(rows.map((r) => r.y));
    for (const r of rows) {
      const prev = data.checkins[addDays(r.d, -1)]?.scores?.[s.id];
      r.prev = Number.isFinite(prev) ? prev : ybar; // a missing yesterday is filled with the person's mean
    }
    const covs = [];
    for (const [name, get] of COVARIATES) {
      const vals = rows.map((r) => get(data.checkins[r.d]));
      const obs = vals.filter(Number.isFinite);
      if (obs.length / rows.length < o.covariateCoverage || obs.every((v) => v === obs[0])) continue;
      const m = mean(obs);
      covs.push({ name, vals: vals.map((v) => (Number.isFinite(v) ? v : m)) });
    }

    const ctx = { s, rows, covs };
    contexts.set(s.id, ctx);
    for (const tag of usedTags) {
      for (const lag of o.lags) {
        const t = fitOne(data, days, ctx, tag, lag, null, o);
        if (t) tests.push(t);
      }
    }
  }

  const q = bhAdjust(tests.map((t) => t.p));
  tests.forEach((t, i) => {
    t.q = q[i];
    const big = Math.abs(t.effect) >= o.minEffect;
    t.level = big && t.q <= o.fdr ? 'strong' : big && t.p < 0.05 ? 'possible' : 'none';
  });

  // One line per symptom and tag: the lag with the strongest evidence.
  const best = new Map();
  for (const t of tests) {
    if (t.level === 'none') continue;
    const k = `${t.symptomId}|${t.tag}`;
    const cur = best.get(k);
    if (!cur || levelRank(t) < levelRank(cur) || (levelRank(t) === levelRank(cur) && t.p < cur.p)) best.set(k, t);
  }
  // Foods eaten together (or instead of each other) share credit. For each symptom, take the strongest
  // signal as the anchor and refit every other signal with the anchor food added. A signal that fades
  // (p >= 0.05) is kept only as "possible" and labeled with the food that may explain it.
  const bySymptom = new Map();
  for (const t of best.values()) bySymptom.set(t.symptomId, [...(bySymptom.get(t.symptomId) ?? []), t]);
  for (const [sid, list] of bySymptom) {
    list.sort((a, b) => a.p - b.p);
    const anchor = list[0];
    for (const t of list.slice(1)) {
      const adj = fitOne(data, days, contexts.get(sid), t.tag, t.lag, { tag: anchor.tag, lag: anchor.lag }, o);
      if (adj && adj.p < 0.05 && Math.abs(adj.effect) >= o.minEffect) continue;
      t.explainedBy = { tag: anchor.tag, tagLabel: anchor.tagLabel, together: adj ? adj.together >= 0 : null, adjustedP: adj?.p ?? null };
      t.level = 'possible';
    }
  }
  const flagged = [...best.values()].sort((a, b) => levelRank(a) - levelRank(b) || Math.abs(b.effect) - Math.abs(a.effect));
  return {
    status: 'ok',
    ...base,
    tests: tests.length,
    strong: flagged.filter((t) => t.level === 'strong'),
    possible: flagged.filter((t) => t.level === 'possible'),
    all: tests,
  };
}

const WHEN = ['On days you had', 'The day after you had', 'Two days after you had'];

export function fmt(x, digits = 1) {
  return (Math.round(x * 10 ** digits) / 10 ** digits).toFixed(digits);
}

/** Why a signal may be another food's, or '' when it stands on its own. */
export function explainedByText(t) {
  const e = t.explainedBy;
  if (!e) return '';
  const other = e.tagLabel.toLowerCase();
  const how = e.together === null ? 'are hard to tell apart in your log' : e.together ? 'are often eaten together' : 'tend to replace each other';
  return `This may reflect ${other} instead: the two ${how}, and the pattern fades once ${other} is taken into account.`;
}

/** Plain-language sentence for one pattern. */
export function describePattern(t) {
  const dir = t.effect >= 0 ? 'higher' : 'lower';
  const food = t.tagLabel.toLowerCase();
  return `${WHEN[t.lag] ?? `${t.lag} days after you had`} ${food}, your ${t.symptom.toLowerCase()} rating was ${fmt(Math.abs(t.effect))} points ${dir} on average (likely range ${fmt(t.ci[0])} to ${fmt(t.ci[1])}).`;
}
