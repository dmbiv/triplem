// On-device storage. Everything lives in this browser's localStorage on the person's own phone: no account,
// no server, nothing sent anywhere. Export and backup are explicit actions the person takes.

import { localDate } from './dates.js';

export const SCHEMA = 1;
export const STORAGE_KEY = 'tracetable.v1';

export function uid() {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID();
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

export function emptyData(now = Date.now()) {
  return {
    schema: SCHEMA,
    createdAt: now,
    profile: null,
    meals: [],
    checkins: {},
    experiments: [],
    customFoods: [],
    events: [],
  };
}

/** Bring any stored or imported object up to the current schema; throws on something that is not our data. */
export function migrate(obj) {
  if (!obj || typeof obj !== 'object' || typeof obj.schema !== 'number') throw new Error('Not a backup from this app.');
  if (obj.schema > SCHEMA) throw new Error('This backup is from a newer version of the app.');
  const base = emptyData(obj.createdAt ?? Date.now());
  const data = { ...base, ...obj, schema: SCHEMA };
  if (!Array.isArray(data.meals) || typeof data.checkins !== 'object' || !Array.isArray(data.experiments)) {
    throw new Error('Backup is missing meals, check-ins or experiments.');
  }
  return data;
}

export function memoryStorage() {
  const m = new Map();
  return {
    getItem: (k) => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => m.set(k, String(v)),
    removeItem: (k) => m.delete(k),
  };
}

export function createStore(storage = globalThis.localStorage, key = STORAGE_KEY) {
  let data;
  try {
    const raw = storage.getItem(key);
    data = raw ? migrate(JSON.parse(raw)) : emptyData();
  } catch {
    data = emptyData();
  }
  const listeners = new Set();

  function save() {
    storage.setItem(key, JSON.stringify(data));
    for (const fn of listeners) fn(data);
  }

  return {
    get: () => data,
    update(fn) {
      fn(data);
      save();
      return data;
    },
    replace(next) {
      data = migrate(next);
      save();
    },
    reset() {
      data = emptyData();
      save();
    },
    subscribe(fn) {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
  };
}

// ---------------------------------------------------------------- actions (pure, operate on data)

export function logEvent(data, k, extra = {}, now = Date.now()) {
  data.events.push({ k, ts: now, ...extra });
  if (data.events.length > 5000) data.events.splice(0, data.events.length - 5000);
}

export function addMeal(data, { ts = Date.now(), slot, items, note = '' }, ms) {
  const meal = { id: uid(), ts, day: localDate(ts), slot, items: items.map((i) => ({ ...i, tags: [...i.tags] })), note };
  data.meals.push(meal);
  data.meals.sort((a, b) => a.ts - b.ts);
  logEvent(data, 'meal', ms ? { ms } : {}, ts);
  return meal;
}

export function deleteMeal(data, id) {
  data.meals = data.meals.filter((m) => m.id !== id);
}

export function saveCheckin(data, day, checkin, ms, now = Date.now()) {
  data.checkins[day] = { ...checkin, day, ts: now };
  logEvent(data, 'checkin', ms ? { ms } : {}, now);
  return data.checkins[day];
}

export function mealsOn(data, day) {
  return data.meals.filter((m) => m.day === day).sort((a, b) => a.ts - b.ts);
}

/** Distinct recent meals (by item names), newest first, for one-tap re-logging. */
export function recentMeals(data, limit = 6) {
  const seen = new Set();
  const out = [];
  for (let i = data.meals.length - 1; i >= 0 && out.length < limit; i--) {
    const m = data.meals[i];
    const key = m.items.map((x) => x.name.toLowerCase()).sort().join('|');
    if (!key || seen.has(key)) continue;
    seen.add(key);
    out.push(m);
  }
  return out;
}

export function slotFor(ts = Date.now()) {
  const d = new Date(ts);
  const m = d.getHours() * 60 + d.getMinutes();
  if (m < 5 * 60) return 'snack'; // after midnight
  if (m < 10 * 60 + 30) return 'breakfast';
  if (m < 15 * 60) return 'lunch';
  if (m < 21 * 60) return 'dinner';
  return 'snack';
}
