import { addDays, prettyDay } from '../dates.js';
import { currentExperiment } from '../experiment.js';
import { tagLabel } from '../foods.js';
import { mealsOn, saveCheckin } from '../store.js';
import { esc, icon, scoreWord } from '../ui.js';

let openedAt = 0;

function targetDay({ params, today }) {
  return params.day === addDays(today, -1) ? params.day : today;
}

function slider(id, label, value, hint = '') {
  return `<div class="field scale">
      <div class="scale-head"><label for="s-${esc(id)}">${esc(label)}</label>
      <output id="o-${esc(id)}" for="s-${esc(id)}" aria-live="off">${value} <small>${scoreWord(value)}</small></output></div>
      <div class="scale-row">
        <button type="button" class="step" data-step="-1" data-for="${esc(id)}" aria-label="Lower ${esc(label)}">−</button>
        <input type="range" id="s-${esc(id)}" name="${esc(id)}" min="0" max="10" step="1" value="${value}" aria-describedby="${hint ? `h-${esc(id)}` : 'scale-help'}">
        <button type="button" class="step" data-step="1" data-for="${esc(id)}" aria-label="Raise ${esc(label)}">+</button>
      </div>
      ${hint ? `<p class="hint" id="h-${esc(id)}">${esc(hint)}</p>` : ''}
    </div>`;
}

function radios(name, legend, options, value) {
  return `<fieldset class="field"><legend>${esc(legend)}</legend><div class="seg${options.length === 3 ? ' cols-3' : ''}">${options
    .map(
      ([v, l]) =>
        `<label class="seg-opt"><input type="radio" name="${esc(name)}" value="${esc(v)}"${String(value) === v ? ' checked' : ''}><span>${esc(l)}</span></label>`,
    )
    .join('')}</div></fieldset>`;
}

export function render(ctx) {
  const { data } = ctx;
  const day = targetDay(ctx);
  const existing = data.checkins[day];
  const prev = data.checkins[addDays(day, -1)];
  const symptoms = data.profile.symptoms;
  const cur = currentExperiment(data, day);
  const mealsToday = mealsOn(data, day).length;
  const value = (id) => existing?.scores?.[id] ?? prev?.scores?.[id] ?? 0;
  const sleep = existing?.sleepHours ?? prev?.sleepHours ?? 7;
  const stress = existing?.stress ?? 3;
  const dietDone = existing?.dietComplete ?? mealsToday >= 2;
  const meds = existing?.medsTaken === true ? 'yes' : existing?.medsTaken === false ? 'no' : existing ? 'na' : '';

  const expQ = cur
    ? radios(
        'adherence',
        `Did you ${cur.ph.condition === 'avoid' ? 'avoid' : 'include'} ${tagLabel(cur.exp.tag).toLowerCase()} today as planned?`,
        [['yes', 'Yes'], ['partly', 'Partly'], ['no', 'No']],
        existing?.adherence ?? '',
      )
    : '';

  return `<div class="formbar"><a class="icon-btn" href="#/today" aria-label="Back to Today">${icon('back')}</a>
      <h1>Check-in <span class="muted">${esc(prettyDay(day))}</span></h1></div>
    <form id="ck" class="form" novalidate>
      <p class="hint" id="scale-help">Rate each from 0 (none) to 10 (worst).${prev && !existing ? " Ratings start at yesterday's: move only what changed." : ''}</p>
      ${symptoms.map((s) => slider(s.id, s.label, value(s.id))).join('')}
      <div class="field"><label class="check big-check"><input type="checkbox" name="flare"${existing?.flare ? ' checked' : ''}><span>This was a flare day</span></label></div>
      <div class="field"><label for="sleep">Sleep last night (hours)</label>
        <div class="scale-row"><button type="button" class="step" data-num="-0.5" aria-label="Less sleep">−</button>
        <input id="sleep" name="sleep" type="number" inputmode="decimal" min="0" max="16" step="0.5" value="${sleep}">
        <button type="button" class="step" data-num="0.5" aria-label="More sleep">+</button></div></div>
      ${slider('stress', 'Stress today', stress, '0 calm · 10 extreme')}
      ${data.profile.trackMeds !== false ? radios('meds', 'Took medications as prescribed?', [['yes', 'Yes'], ['no', 'Missed some'], ['na', 'None prescribed']], meds) : ''}
      ${expQ}
      <div class="field"><label class="check"><input type="checkbox" name="dietComplete"${dietDone ? ' checked' : ''}><span>I logged everything I ate today</span></label>
        <p class="hint">Days you mark here are the ones the pattern finder can use to compare foods eaten and not eaten.</p></div>
      <div class="field"><label for="note">Note (optional)</label><textarea id="note" name="note" rows="2" maxlength="500">${esc(existing?.note ?? '')}</textarea></div>
      <button class="btn primary wide" type="submit">Save check-in</button>
    </form>`;
}

export function mount(root, ctx) {
  openedAt = performance.now();
  const form = root.querySelector('#ck');
  const sync = (input) => {
    const out = root.querySelector(`#o-${input.name}`);
    if (out) out.innerHTML = `${input.value} <small>${scoreWord(Number(input.value))}</small>`;
  };
  form.querySelectorAll('input[type=range]').forEach((r) => r.addEventListener('input', () => sync(r)));
  form.querySelectorAll('[data-step]').forEach((b) =>
    b.addEventListener('click', () => {
      const r = form.querySelector(`#s-${b.dataset.for}`);
      r.value = Math.max(0, Math.min(10, Number(r.value) + Number(b.dataset.step)));
      sync(r);
    }),
  );
  form.querySelectorAll('[data-num]').forEach((b) =>
    b.addEventListener('click', () => {
      const n = form.querySelector('#sleep');
      n.value = Math.max(0, Math.min(16, Number(n.value || 0) + Number(b.dataset.num)));
    }),
  );
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    const f = new FormData(form);
    const day = targetDay(ctx);
    const scores = {};
    for (const s of ctx.data.profile.symptoms) scores[s.id] = Number(f.get(s.id));
    const sleep = Number.parseFloat(f.get('sleep'));
    const meds = f.get('meds');
    const checkin = {
      scores,
      flare: f.get('flare') === 'on',
      sleepHours: Number.isFinite(sleep) ? sleep : null,
      stress: Number(f.get('stress')),
      medsTaken: meds === 'yes' ? true : meds === 'no' ? false : null,
      dietComplete: f.get('dietComplete') === 'on',
      note: String(f.get('note') ?? '').trim(),
    };
    const adherence = f.get('adherence');
    if (adherence) checkin.adherence = adherence;
    const ms = Math.round(performance.now() - openedAt);
    ctx.store.update((d) => saveCheckin(d, day, checkin, ms));
    ctx.toast('Check-in saved');
    ctx.go('today');
  });
}
