import { addDays, localDate } from '../dates.js';
import { TAGS, TAG_IDS, searchFoods, tagLabel } from '../foods.js';
import { addMeal, recentMeals, slotFor, uid } from '../store.js';
import { suggestTags } from '../tagger.js';
import { esc, icon } from '../ui.js';

const SLOTS = [['breakfast', 'Breakfast'], ['lunch', 'Lunch'], ['dinner', 'Dinner'], ['snack', 'Snack']];

let state = null;

function fresh() {
  const now = new Date();
  return {
    items: [],
    slot: slotFor(now.getTime()),
    day: localDate(now.getTime()),
    time: `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`,
    openedAt: performance.now(),
  };
}

function itemsHTML() {
  if (!state.items.length) return '<p class="muted">Add foods by searching or typing them above.</p>';
  return `<ul class="list items">${state.items
    .map(
      (it, i) => `<li class="item">
        <div class="item-head"><strong>${esc(it.name)}</strong>
          <button type="button" class="icon-btn" data-remove="${i}" aria-label="Remove ${esc(it.name)}">${icon('close')}</button></div>
        <div class="chips">${it.tags
          .map((t) => `<button type="button" class="chip tag-${esc(t)} removable" data-untag="${i}:${esc(t)}" aria-label="Remove tag ${esc(tagLabel(t))} from ${esc(it.name)}">${esc(tagLabel(t))} ×</button>`)
          .join('')}
          <label class="sr-only" for="add-tag-${i}">Add a tag to ${esc(it.name)}</label>
          <select id="add-tag-${i}" class="chip add-tag" data-addtag="${i}"><option value="">+ tag</option>${TAG_IDS.filter((t) => !it.tags.includes(t))
            .map((t) => `<option value="${t}">${esc(TAGS[t].label)}</option>`)
            .join('')}</select>
        </div>
        ${it.note ? `<p class="hint">${esc(it.note)}</p>` : ''}
      </li>`,
    )
    .join('')}</ul>`;
}

function resultsHTML(query, custom) {
  const q = query.trim();
  if (!q) return '';
  const hits = searchFoods(q, custom, 6);
  const exact = hits.some((f) => f.name.toLowerCase() === q.toLowerCase());
  const typed = exact
    ? ''
    : `<li><button type="button" class="result" data-free="1">Add “${esc(q)}”<span class="chips">${suggestTags(q)
        .map((t) => `<span class="chip tag-${esc(t)}">${esc(tagLabel(t))}</span>`)
        .join('')}</span></button></li>`;
  return `<ul class="results" role="listbox" aria-label="Matching foods">${hits
    .map((f) => `<li><button type="button" class="result" data-food="${esc(f.id)}">${esc(f.name)}</button></li>`)
    .join('')}${typed}</ul>`;
}

export function render(ctx) {
  if (!state || ctx.params.new === '1') state = fresh();
  const recent = recentMeals(ctx.data, 5);
  const yesterday = addDays(ctx.today, -1);
  return `<div class="formbar"><a class="icon-btn" href="#/today" aria-label="Back to Today">${icon('back')}</a><h1>Log a meal</h1></div>
    <form id="mealform" class="form" novalidate>
      <fieldset class="field"><legend>Meal</legend><div class="seg">${SLOTS.map(
        ([v, l]) => `<label class="seg-opt"><input type="radio" name="slot" value="${v}"${state.slot === v ? ' checked' : ''}><span>${l}</span></label>`,
      ).join('')}</div></fieldset>
      <div class="field two">
        <div><label for="mday">Day</label><select id="mday" name="day">
          <option value="${ctx.today}"${state.day === ctx.today ? ' selected' : ''}>Today</option>
          <option value="${yesterday}"${state.day === yesterday ? ' selected' : ''}>Yesterday</option></select></div>
        <div><label for="mtime">Time</label><input id="mtime" name="time" type="time" value="${state.time}"></div>
      </div>
      <div class="field"><label for="q">What did you eat or drink?</label>
        <input id="q" name="q" type="search" autocomplete="off" placeholder="e.g. oatmeal, pizza, oat milk latte" aria-describedby="q-hint">
        <p class="hint" id="q-hint">Pick a match or add what you typed. Tags are suggestions: tap one to remove it.</p>
        <div id="results"></div></div>
      <section aria-labelledby="sel-h"><h2 id="sel-h" class="label">In this meal</h2><div id="items">${itemsHTML()}</div></section>
      ${recent.length ? `<section aria-labelledby="rec-h"><h2 id="rec-h" class="label">Or start from a recent meal</h2><div class="quick">${recent
        .map((m) => `<button type="button" class="again" data-recent="${esc(m.id)}"><span>${esc(m.items.map((i) => i.name).join(', '))}</span><span class="plus" aria-hidden="true">+</span></button>`)
        .join('')}</div></section>` : ''}
      <button class="btn primary wide" type="submit" id="save"${state.items.length ? '' : ' disabled'}>Save meal</button>
    </form>`;
}

export function mount(root, ctx) {
  const form = root.querySelector('#mealform');
  const q = root.querySelector('#q');
  const results = root.querySelector('#results');
  const items = root.querySelector('#items');
  const save = root.querySelector('#save');
  const custom = ctx.data.customFoods ?? [];

  const refreshItems = () => {
    items.innerHTML = itemsHTML();
    save.disabled = !state.items.length;
  };
  const addItem = (it) => {
    state.items.push(it);
    q.value = '';
    results.innerHTML = '';
    refreshItems();
    q.focus();
  };
  const addFree = () => {
    const name = q.value.trim();
    if (!name) return;
    addItem({ name, tags: suggestTags(name) });
  };

  q.addEventListener('input', () => {
    results.innerHTML = resultsHTML(q.value, custom);
  });
  q.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      const first = searchFoods(q.value, custom, 1)[0];
      if (first && first.name.toLowerCase() === q.value.trim().toLowerCase()) addItem({ name: first.name, tags: [...first.tags], foodId: first.id, note: first.note });
      else addFree();
    }
  });
  results.addEventListener('click', (e) => {
    const b = e.target.closest('button');
    if (!b) return;
    if (b.dataset.free) return addFree();
    const f = [...custom, ...searchFoods(q.value, custom, 6)].find((x) => x.id === b.dataset.food);
    if (f) addItem({ name: f.name, tags: [...f.tags], foodId: f.id, ...(f.note ? { note: f.note } : {}) });
  });
  items.addEventListener('click', (e) => {
    const b = e.target.closest('button');
    if (!b) return;
    if (b.dataset.remove !== undefined) state.items.splice(Number(b.dataset.remove), 1);
    if (b.dataset.untag) {
      const [i, t] = b.dataset.untag.split(':');
      state.items[Number(i)].tags = state.items[Number(i)].tags.filter((x) => x !== t);
    }
    refreshItems();
  });
  items.addEventListener('change', (e) => {
    const s = e.target.closest('select[data-addtag]');
    if (!s || !s.value) return;
    const it = state.items[Number(s.dataset.addtag)];
    it.tags = [...new Set([...it.tags, s.value])];
    refreshItems();
  });
  root.querySelectorAll('[data-recent]').forEach((b) =>
    b.addEventListener('click', () => {
      const m = ctx.data.meals.find((x) => x.id === b.dataset.recent);
      if (!m) return;
      state.items.push(...m.items.map((i) => ({ ...i, tags: [...i.tags] })));
      refreshItems();
    }),
  );
  form.addEventListener('change', (e) => {
    if (e.target.name === 'slot') state.slot = e.target.value;
    if (e.target.name === 'day') state.day = e.target.value;
    if (e.target.name === 'time') state.time = e.target.value;
  });
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    if (!state.items.length) return;
    const [hh, mm] = (state.time || '12:00').split(':').map(Number);
    const [y, mo, d] = state.day.split('-').map(Number);
    const ts = new Date(y, mo - 1, d, hh, mm).getTime();
    const ms = Math.round(performance.now() - state.openedAt);
    const newCustom = state.items.filter((i) => !i.foodId);
    ctx.store.update((data) => {
      addMeal(data, { ts, slot: state.slot, items: state.items.map(({ name, tags, foodId }) => ({ name, tags, ...(foodId ? { foodId } : {}) })) }, ms);
      // Remember typed foods (with the tags the person settled on) so they autocomplete next time.
      for (const it of newCustom) {
        const known = data.customFoods.find((f) => f.name.toLowerCase() === it.name.toLowerCase());
        if (known) known.tags = [...it.tags];
        else data.customFoods.push({ id: `custom:${uid()}`, name: it.name, tags: [...it.tags] });
      }
    });
    state = null;
    ctx.toast('Meal saved');
    ctx.go('today');
  });
}
