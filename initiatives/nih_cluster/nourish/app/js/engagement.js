// Study stats: how someone used the app, with no health content at all (no symptoms, foods, notes or dates of
// flares). Testers can copy this and paste it into a feedback form; it is the only thing they are asked to share.

import { addDays, daysBetween, localDate } from './dates.js';
import { median } from './stats.js';
import { APP_NAME, APP_VERSION } from './version.js';

export function studyStats(data, now = Date.now()) {
  const today = localDate(now);
  const first = data.profile?.onboardedAt ?? data.createdAt;
  const daysSinceStart = Math.max(1, daysBetween(localDate(first), today) + 1);
  const checkinDays = Object.keys(data.checkins);
  const mealDays = new Set(data.meals.map((m) => m.day));
  const activeDays = new Set([...checkinDays, ...mealDays]);
  const ms = (k) => data.events.filter((e) => e.k === k && Number.isFinite(e.ms)).map((e) => e.ms);
  let streak = 0;
  for (let d = today; data.checkins[d]; d = addDays(d, -1)) streak++;
  const exps = data.experiments ?? [];
  return {
    app_version: APP_VERSION,
    demo_data: Boolean(data.profile?.demo),
    days_since_start: daysSinceStart,
    active_days: activeDays.size,
    checkin_days: checkinDays.length,
    meal_log_days: mealDays.size,
    meals_logged: data.meals.length,
    current_checkin_streak: streak,
    median_checkin_seconds: round1(median(ms('checkin')) / 1000),
    median_meal_log_seconds: round1(median(ms('meal')) / 1000),
    app_opens: data.events.filter((e) => e.k === 'open').length,
    experiments_started: exps.length,
    experiments_completed: exps.filter((e) => e.status === 'done').length,
    conditions_count: data.profile?.conditions?.length ?? 0,
    symptoms_tracked: data.profile?.symptoms?.length ?? 0,
  };
}

function round1(x) {
  return Number.isFinite(x) ? Math.round(x * 10) / 10 : null;
}

export function statsText(s) {
  return [
    `${APP_NAME} study stats (no health data)`,
    ...Object.entries(s).map(([k, v]) => `${k}: ${v === null ? 'n/a' : v}`),
  ].join('\n');
}
