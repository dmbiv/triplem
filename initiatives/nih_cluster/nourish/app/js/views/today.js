import { addDays } from '../dates.js';
import { currentExperiment } from '../experiment.js';
import { tagLabel } from '../foods.js';
import { PATTERN_DEFAULTS } from '../patterns.js';
import { addMeal, deleteMeal, mealsOn, recentMeals, slotFor } from '../store.js';
import { esc, icon, scoreWord } from '../ui.js';

const SLOT_LABEL = { breakfast: 'Breakfast', lunch: 'Lunch', dinner: 'Dinner', snack: 'Snack' };

function time(ts) {
  return new Date(ts).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
}

export function tagChips(tags) {
  if (!tags.length) return '';
  return `<span class="chips">${tags.map((t) => `<span class="chip tag-${esc(t)}">${esc(tagLabel(t))}</span>`).join('')}</span>`;
}

function experimentCard(cur, data) {
  if (!cur) return '';
  const { exp, ph } = cur;
  const food = tagLabel(exp.tag).toLowerCase();
  const doWhat = ph.condition === 'avoid' ? `Avoid ${food} today` : `Eat ${food} as you normally would`;
  const sym = data.profile.symptoms.find((s) => s.id === exp.symptomId)?.label ?? exp.symptomId;
  return `<section class="card exp-card ${ph.condition}" aria-label="Experiment">
      <p class="eyebrow">Experiment · day ${ph.dayNumber} of ${ph.totalDays}</p>
      <p class="big">${esc(doWhat)}</p>
      <p class="muted">${ph.condition === 'avoid' ? 'Avoid' : 'Include'} week ${ph.pairIndex + 1} of ${exp.pairs}, testing ${esc(food)} against ${esc(sym.toLowerCase())}.${ph.isWashout ? ' Settling-in day: not counted in the results.' : ''}</p>
    </section>`;
}

export function render({ data, today }) {
  const ck = data.checkins[today];
  const yesterday = addDays(today, -1);
  const meals = mealsOn(data, today);
  const recent = recentMeals(data, 4);
  const cur = currentExperiment(data, today);
  const overall = ck?.scores?.overall;
  const daysLogged = Object.keys(data.checkins).length;
  const need = PATTERN_DEFAULTS.minDays;

  const checkinCard = ck
    ? `<section class="card done" aria-label="Today's check-in">
        <div class="row"><span class="ok">${icon('check')}</span><div><p class="big">Checked in</p>
        <p class="muted">Overall ${Number.isFinite(overall) ? `${overall}/10 (${scoreWord(overall)})` : 'not rated'}${ck.flare ? ' · flare day' : ''}</p></div></div>
        <a class="btn ghost" href="#/checkin">Edit check-in</a>
      </section>`
    : `<a class="card cta" href="#/checkin"><span class="big">Daily check-in</span><span class="muted">About 30 seconds: how you feel today</span></a>`;

  const missed =
    !data.checkins[yesterday] && daysLogged > 0
      ? `<p class="nudge">No check-in yesterday. <a href="#/checkin?day=${yesterday}">Add yesterday's</a></p>`
      : '';

  const mealList = meals.length
    ? `<ul class="list">${meals
        .map(
          (m) => `<li class="meal">
            <div><p><strong>${esc(SLOT_LABEL[m.slot] ?? m.slot)}</strong> <span class="muted">${time(m.ts)}</span></p>
            <p>${esc(m.items.map((i) => i.name).join(', '))}</p>${tagChips([...new Set(m.items.flatMap((i) => i.tags))])}</div>
            <button class="icon-btn" data-del="${esc(m.id)}" aria-label="Delete ${esc(SLOT_LABEL[m.slot] ?? 'meal')} at ${time(m.ts)}">${icon('close')}</button>
          </li>`,
        )
        .join('')}</ul>`
    : '<p class="muted">Nothing logged yet today.</p>';

  const quick = recent.length
    ? `<p class="label">Log again with one tap</p><div class="quick">${recent
        .map((m) => `<button class="pill" data-again="${esc(m.id)}">${esc(m.items.map((i) => i.name).join(', '))}</button>`)
        .join('')}</div>`
    : '';

  const progress =
    daysLogged < need
      ? `<section class="card"><p class="label">Your first patterns</p>
          <div class="bar" role="progressbar" aria-valuemin="0" aria-valuemax="${need}" aria-valuenow="${daysLogged}" aria-label="Days logged"><span style="width:${Math.round((100 * daysLogged) / need)}%"></span></div>
          <p class="muted">${daysLogged} of ${need} check-in days. Patterns appear once there is enough data to tell them from chance.</p></section>`
      : '';

  return `<h1>Today</h1>
    ${experimentCard(cur, data)}
    ${checkinCard}
    ${missed}
    <section aria-labelledby="meals-h">
      <div class="section-head"><h2 id="meals-h">Meals</h2><a class="btn small" href="#/meal?new=1">${icon('plus')} Log a meal</a></div>
      ${mealList}
      ${quick}
    </section>
    ${progress}`;
}

export function mount(root, ctx) {
  root.querySelectorAll('[data-del]').forEach((b) =>
    b.addEventListener('click', () => {
      ctx.store.update((d) => deleteMeal(d, b.dataset.del));
      ctx.toast('Meal deleted');
      ctx.rerender();
    }),
  );
  root.querySelectorAll('[data-again]').forEach((b) =>
    b.addEventListener('click', () => {
      const src = ctx.data.meals.find((m) => m.id === b.dataset.again);
      if (!src) return;
      const now = Date.now();
      ctx.store.update((d) => addMeal(d, { ts: now, slot: slotFor(now), items: src.items }));
      ctx.toast(`Logged: ${src.items.map((i) => i.name).join(', ')}`);
      ctx.rerender();
    }),
  );
}
