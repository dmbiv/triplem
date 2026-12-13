// Nutrition snapshot: what the logged meals of a recent window contained, by food group. Counts only; no
// targets, because the right targets depend on the person's condition and care team.

import { addDays } from './dates.js';
import { TAGS } from './foods.js';

export const GROUPS = ['vegetable', 'fruit', 'whole_grain', 'legumes', 'fish', 'nuts_seeds'];
export const WATCH = ['ultra_processed', 'added_sugar', 'alcohol', 'processed_meat', 'fried'];

export function snapshot(data, endDay, days = 7) {
  const from = addDays(endDay, -(days - 1));
  const meals = data.meals.filter((m) => m.day >= from && m.day <= endDay);
  const loggedDays = new Set(meals.map((m) => m.day));
  const row = (tag) => {
    const dayset = new Set();
    let items = 0;
    for (const m of meals) {
      const n = m.items.filter((i) => i.tags.includes(tag)).length;
      if (n) {
        items += n;
        dayset.add(m.day);
      }
    }
    return { tag, label: TAGS[tag].label, days: dayset.size, items };
  };
  return {
    from,
    to: endDay,
    window: days,
    daysLogged: loggedDays.size,
    meals: meals.length,
    groups: GROUPS.map(row),
    watch: WATCH.map(row),
  };
}
