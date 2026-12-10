// Exports the person controls: a clinician summary, CSV for spreadsheets, a FHIR R4 Bundle for health
// systems, a full JSON backup, and a calendar file for a daily check-in reminder.

import { addDays, dayRange, localDate } from './dates.js';
import { TAG_IDS, tagLabel } from './foods.js';
import { analyzeExperiment } from './experiment.js';
import { dayIndex, findPatterns } from './patterns.js';
import { mean } from './stats.js';
import { conditionLabel } from './conditions.js';
import { APP_NAME, APP_VERSION } from './version.js';

/** Everything the clinician summary shows, for a date window ending `to`. */
export function buildSummary(data, { to = localDate(), days = 28 } = {}) {
  const from = addDays(to, -(days - 1));
  const window = dayRange(from, to);
  const symptoms = data.profile?.symptoms ?? [];
  const cks = window.map((d) => data.checkins[d]).filter(Boolean);
  const weeks = [];
  for (let i = 0; i < window.length; i += 7) {
    const wk = window.slice(i, i + 7);
    const row = { from: wk[0], to: wk[wk.length - 1], scores: {} };
    for (const s of symptoms) {
      const v = wk.map((d) => data.checkins[d]?.scores?.[s.id]).filter(Number.isFinite);
      row.scores[s.id] = v.length ? mean(v) : null;
    }
    weeks.push(row);
  }
  const num = (k) => cks.map((c) => c[k]).filter(Number.isFinite);
  const medsKnown = cks.filter((c) => typeof c.medsTaken === 'boolean');
  const patterns = findPatterns(data);
  const meals = data.meals.filter((m) => m.day >= from && m.day <= to);
  return {
    app: `${APP_NAME} ${APP_VERSION}`,
    demo: Boolean(data.profile?.demo),
    from,
    to,
    conditions: (data.profile?.conditions ?? []).map(conditionLabel),
    symptoms,
    checkinDays: cks.length,
    windowDays: days,
    mealDays: new Set(meals.map((m) => m.day)).size,
    flareDays: cks.filter((c) => c.flare).length,
    avgSleep: num('sleepHours').length ? mean(num('sleepHours')) : null,
    avgStress: num('stress').length ? mean(num('stress')) : null,
    missedMedDays: medsKnown.filter((c) => c.medsTaken === false).length,
    medDaysKnown: medsKnown.length,
    weeks,
    daily: window.map((d) => ({ day: d, ...(data.checkins[d]?.scores ?? {}), flare: Boolean(data.checkins[d]?.flare) })),
    patterns: patterns.status === 'ok' ? [...patterns.strong, ...patterns.possible] : [],
    patternTests: patterns.tests,
    patternStatus: patterns.status,
    experiments: (data.experiments ?? []).map((e) => ({ exp: e, result: analyzeExperiment(e, data, to) })),
    notes: window.map((d) => data.checkins[d]).filter((c) => c?.note).map((c) => ({ day: c.day, note: c.note })),
  };
}

// ---------------------------------------------------------------- CSV

function csvCell(v) {
  if (v === null || v === undefined) return '';
  const s = String(v);
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

/** One row per day: symptom scores, context, and whether each tag was eaten. */
export function toCSV(data) {
  const symptoms = data.profile?.symptoms ?? [];
  const days = dayIndex(data);
  const all = [...new Set([...Object.keys(data.checkins), ...days.keys()])].sort();
  const demo = Boolean(data.profile?.demo);
  const head = ['date', ...symptoms.map((s) => s.label), 'flare', 'sleep_hours', 'stress', 'meds_taken', 'experiment_followed', 'meals_logged', ...TAG_IDS.map((t) => `ate_${t}`), 'foods', 'note'];
  if (demo) head.push('data_source');
  const rows = [head];
  for (const d of all) {
    const c = data.checkins[d] ?? {};
    const info = days.get(d);
    const foods = data.meals.filter((m) => m.day === d).flatMap((m) => m.items.map((i) => i.name));
    rows.push([
      d,
      ...symptoms.map((s) => c.scores?.[s.id]),
      c.flare === undefined ? '' : c.flare ? 1 : 0,
      c.sleepHours,
      c.stress,
      c.medsTaken === undefined || c.medsTaken === null ? '' : c.medsTaken ? 1 : 0,
      c.adherence ?? '',
      info?.meals ?? 0,
      ...TAG_IDS.map((t) => (info?.tags.has(t) ? 1 : 0)),
      foods.join('; '),
      c.note ?? '',
      ...(demo ? ['synthetic demo data, not a real person'] : []),
    ]);
  }
  return rows.map((r) => r.map(csvCell).join(',')).join('\r\n') + '\r\n';
}

// ---------------------------------------------------------------- FHIR R4

const CATEGORY = (code) => [
  { coding: [{ system: 'http://terminology.hl7.org/CodeSystem/observation-category', code }] },
];

function isoTs(ts) {
  return new Date(ts).toISOString();
}

/**
 * FHIR R4 Bundle (type "collection") of Observations: one per symptom rating, one per logged meal. Codes are
 * plain text (no LOINC/SNOMED mapping yet), and there are no identifiers: the person decides who gets it.
 */
export function toFHIR(data, now = Date.now()) {
  const entries = [];
  let n = 0;
  const add = (resource) => entries.push({ fullUrl: `urn:uuid:${uuidLike(++n)}`, resource });
  const symptoms = data.profile?.symptoms ?? [];
  for (const d of Object.keys(data.checkins).sort()) {
    const c = data.checkins[d];
    for (const s of symptoms) {
      const v = c.scores?.[s.id];
      if (!Number.isFinite(v)) continue;
      add({
        resourceType: 'Observation',
        status: 'final',
        category: CATEGORY('survey'),
        code: { text: `${s.label} (self-rated severity, 0-10)` },
        effectiveDateTime: isoTs(c.ts ?? Date.parse(`${d}T20:00:00Z`)),
        valueInteger: v,
      });
    }
  }
  for (const m of data.meals) {
    add({
      resourceType: 'Observation',
      status: 'final',
      category: CATEGORY('social-history'),
      code: { text: `Food intake (${m.slot})` },
      effectiveDateTime: isoTs(m.ts),
      valueString: m.items.map((i) => i.name).join('; '),
      component: m.items.flatMap((i) => i.tags).filter((t, j, a) => a.indexOf(t) === j).map((t) => ({
        code: { text: `Contains: ${tagLabel(t)}` },
        valueBoolean: true,
      })),
    });
  }
  return {
    resourceType: 'Bundle',
    type: 'collection',
    timestamp: isoTs(now),
    meta: { tag: [{ display: `Exported by ${APP_NAME} ${APP_VERSION}${data.profile?.demo ? ' (synthetic demo data)' : ''}` }] },
    entry: entries,
  };
}

function uuidLike(n) {
  const hex = n.toString(16).padStart(12, '0');
  return `00000000-0000-4000-8000-${hex}`;
}

// ---------------------------------------------------------------- reminder

/** A daily recurring calendar event: works on any phone calendar, no notification server needed. */
export function reminderICS(hour = 20, minute = 0, now = Date.now()) {
  const start = new Date(now);
  start.setHours(hour, minute, 0, 0);
  const p = (x) => String(x).padStart(2, '0');
  const local = `${start.getFullYear()}${p(start.getMonth() + 1)}${p(start.getDate())}T${p(hour)}${p(minute)}00`;
  const stamp = new Date(now).toISOString().replace(/[-:]/g, '').replace(/\.\d+Z$/, 'Z');
  return [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    `PRODID:-//${APP_NAME}//Check-in reminder//EN`,
    'BEGIN:VEVENT',
    `UID:checkin-${stamp}@${APP_NAME.toLowerCase()}.local`,
    `DTSTAMP:${stamp}`,
    `DTSTART:${local}`,
    'DURATION:PT5M',
    'RRULE:FREQ=DAILY',
    `SUMMARY:${APP_NAME} daily check-in`,
    'BEGIN:VALARM',
    'ACTION:DISPLAY',
    `DESCRIPTION:${APP_NAME} check-in`,
    'TRIGGER:PT0M',
    'END:VALARM',
    'END:VEVENT',
    'END:VCALENDAR',
    '',
  ].join('\r\n');
}
