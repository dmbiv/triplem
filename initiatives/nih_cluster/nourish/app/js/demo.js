// Synthetic demo data, for showing the app without anyone's real health data. It is labeled as synthetic
// everywhere it appears (banner on every screen, exports, study stats). The generator plants one known
// effect (dairy worsens joint symptoms the next day) so the demo can show the pattern finder and an
// experiment recovering it. It says nothing about real people or real foods.

import { addDays, localDate, tsAt } from './dates.js';
import { createExperiment, phaseOn } from './experiment.js';
import { FOODS } from './foods.js';
import { starterSymptoms } from './conditions.js';
import { mulberry32, randn } from './stats.js';
import { uid } from './store.js';

export const DEMO_EFFECT = { tag: 'dairy', lag: 1, points: { overall: 1.8, joint_pain: 2.2, morning_stiffness: 1.0, fatigue: 0.4 } };

const food = (name) => {
  const f = FOODS.find((x) => x.name === name);
  if (!f) throw new Error(`demo food missing: ${name}`);
  return { name: f.name, tags: [...f.tags], foodId: f.id };
};

const MENU = {
  breakfast: {
    dairy: [['Greek yogurt', 'Berries'], ['Omelet with cheese', 'Coffee with milk'], ['Latte', 'Bagel']],
    plain: [['Oatmeal', 'Banana', 'Black tea'], ['Eggs', 'Whole-wheat toast', 'Coffee'], ['Smoothie (fruit)', 'Peanut butter']],
  },
  lunch: {
    dairy: [['Grilled cheese', 'Tomato'], ['Caesar salad'], ['Bean and cheese burrito']],
    plain: [['Turkey sandwich (deli meat)', 'Apple'], ['Brown rice', 'Black beans', 'Salsa'], ['Green salad', 'Tuna', 'Crackers']],
  },
  dinner: {
    dairy: [['Pizza', 'Green salad'], ['Pasta with cream sauce', 'Broccoli'], ['Cheeseburger', 'French fries']],
    plain: [['Salmon', 'Quinoa', 'Spinach'], ['Chicken, grilled or baked', 'Sweet potato', 'Green beans'], ['Stir-fry with soy sauce', 'White rice'], ['Pasta with tomato sauce', 'Zucchini']],
  },
  snack: {
    dairy: [['Ice cream'], ['Cheese', 'Crackers']],
    plain: [['Nuts (almonds, walnuts)'], ['Apple', 'Peanut butter'], ['Potato chips'], ['Dark chocolate']],
  },
};

const BASE = { overall: 3.2, joint_pain: 3.0, morning_stiffness: 3.4, swollen_joints: 2.0, fatigue: 3.8 };

/**
 * 84 days ending `endDay`: 40 observational days, a 3-pair x 7-day dairy experiment, then two more days.
 * `now` (the app passes Date.now()) drops meals logged later than now, so today never shows a future dinner.
 */
export function generateDemo({ seed = 20261209, endDay = localDate(), days = 84, now = Infinity } = {}) {
  const rng = mulberry32(seed);
  const pick = (arr) => arr[Math.floor(rng() * arr.length)];
  const start = addDays(endDay, -(days - 1));
  const symptoms = starterSymptoms(['ra']);
  const expStart = addDays(start, days - 44); // ends two days before endDay, so the demo shows a finished result
  const exp = createExperiment({
    id: uid(),
    tag: 'dairy',
    symptomId: 'joint_pain',
    startDate: expStart,
    periodDays: 7,
    pairs: 3,
    washoutDays: 2,
    seed: seed + 1,
    now: tsAt(expStart, 9),
  });
  exp.clinicianAck = true;
  const data = {
    schema: 1,
    createdAt: tsAt(start, 8),
    profile: { conditions: ['ra'], symptoms, trackMeds: true, checkinHour: 20, demo: true, onboardedAt: tsAt(start, 8) },
    meals: [],
    checkins: {},
    experiments: [exp],
    customFoods: [],
    events: [],
  };

  const ate = {}; // day -> dairy eaten?
  const prevDev = Object.fromEntries(symptoms.map((s) => [s.id, 0]));
  for (let i = 0; i < days; i++) {
    const day = addDays(start, i);
    const ph = phaseOn(exp, day);
    let pDairy = 0.45;
    if (ph) pDairy = ph.condition === 'avoid' ? 0.04 : 0.9;
    let dairyToday = false;
    data.events.push({ k: 'open', ts: tsAt(day, 7, 30) });

    for (const [slot, hour] of [['breakfast', 8], ['lunch', 12], ['dinner', 18], ['snack', 15]]) {
      if (slot === 'snack' && rng() < 0.5) continue;
      if (rng() < 0.06) continue; // a missed log now and then
      const useDairy = rng() < pDairy;
      const items = pick(MENU[slot][useDairy ? 'dairy' : 'plain']).map(food);
      if (items.some((x) => x.tags.includes('dairy'))) dairyToday = true;
      const ts = tsAt(day, hour, Math.floor(rng() * 50));
      const ms = Math.round(6000 + rng() * 14000);
      if (ts > now) continue; // the draws above still happen, so every other day is unchanged
      data.meals.push({ id: uid(), ts, day, slot, items, note: '' });
      data.events.push({ k: 'meal', ts, ms });
    }
    ate[day] = dairyToday;

    if (rng() < 0.08) continue; // no check-in that day
    const sleepHours = Math.round((7 + randn(rng) * 0.9) * 2) / 2;
    const stress = Math.max(0, Math.min(10, Math.round(4 + randn(rng) * 1.8)));
    const medsTaken = rng() > 0.07;
    const yesterdayDairy = ate[addDays(day, -1)] === true;
    const scores = {};
    for (const s of symptoms) {
      const eff = yesterdayDairy ? DEMO_EFFECT.points[s.id] ?? 0 : 0;
      const ctx = 0.22 * (stress - 4) + (s.id === 'fatigue' ? 0.45 * (7 - sleepHours) : 0) + (medsTaken ? 0 : 0.6);
      const dev = 0.35 * prevDev[s.id] + randn(rng) * 0.85;
      prevDev[s.id] = dev;
      scores[s.id] = Math.max(0, Math.min(10, Math.round((BASE[s.id] ?? 3) + eff + ctx + dev)));
    }
    let adherence;
    if (ph) adherence = (ph.condition === 'avoid') === !dairyToday ? 'yes' : 'partly';
    const ts = Math.min(tsAt(day, 20, Math.floor(rng() * 40)), now);
    data.checkins[day] = {
      day,
      ts,
      scores,
      flare: scores.overall >= 7 || scores.joint_pain >= 7,
      sleepHours,
      stress,
      medsTaken,
      dietComplete: true,
      ...(adherence ? { adherence } : {}),
      note: '',
    };
    data.events.push({ k: 'checkin', ts, ms: Math.round(14000 + rng() * 22000) });
  }
  if (addDays(exp.startDate, exp.schedule.length * exp.periodDays - 1) < endDay) exp.status = 'done';
  return data;
}
