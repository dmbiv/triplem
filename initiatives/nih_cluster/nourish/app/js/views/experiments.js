import { addDays, dayRange, prettyDay } from '../dates.js';
import {
  DESIGN_DEFAULTS,
  VERDICT_TEXT,
  analyzeExperiment,
  createExperiment,
  currentExperiment,
  endDate,
  minAchievableP,
  totalDays,
} from '../experiment.js';
import { TAGS, tagLabel } from '../foods.js';
import { fmt } from '../patterns.js';
import { uid } from '../store.js';
import { esc, icon, lineChart } from '../ui.js';

const EXPOSURES = Object.entries(TAGS).filter(([, t]) => t.group === 'exposure');

function symptomLabel(data, id) {
  return data.profile.symptoms.find((s) => s.id === id)?.label ?? id;
}

function strip(exp, today) {
  const cells = exp.schedule
    .map((c, i) => {
      const start = addDays(exp.startDate, i * exp.periodDays);
      const now = today >= start && today <= addDays(start, exp.periodDays - 1);
      return `<li class="period ${c}${now ? ' now' : ''}"><span>${c === 'avoid' ? 'Avoid' : 'Include'}</span><small>${esc(prettyDay(start, { weekday: false }))}</small></li>`;
    })
    .join('');
  return `<ol class="strip" aria-label="Schedule">${cells}</ol>`;
}

function resultCard(exp, data, today) {
  const r = analyzeExperiment(exp, data, today);
  const food = tagLabel(exp.tag).toLowerCase();
  const sym = symptomLabel(data, exp.symptomId);
  const days = dayRange(exp.startDate, endDate(exp));
  const values = days.map((d) => data.checkins[d]?.scores?.[exp.symptomId] ?? null);
  const shade = exp.schedule.map((c, i) => ({ from: i * exp.periodDays, to: (i + 1) * exp.periodDays - 1, cls: c }));
  const detail =
    r.effect === null
      ? ''
      : `<p>${esc(sym)} averaged <strong><span class="num">${fmt(Math.abs(r.effect))}</span> points ${r.effect >= 0 ? 'higher' : 'lower'}</strong> in the include periods than in the avoid periods (likely range <span class="num">${fmt(r.ci[0])}</span> to <span class="num">${fmt(r.ci[1])}</span>), pointing the same way in ${r.consistent} of ${r.pairsAnalyzed} pairs.</p>
         ${r.verdict.startsWith('consistent') && r.p > 0.05 ? `<p class="because">With ${r.pairsAnalyzed} pairs, a result this consistent would still turn up about 1 time in ${Math.round(1 / r.p)} if ${esc(food)} had no effect, so treat it as a strong hint, not proof. More pairs would make it firmer.</p>` : ''}
         <details><summary>Details</summary><p class="muted">Randomization test p = ${fmt(r.p, 3)} (the smallest possible with ${exp.pairs} pairs is ${fmt(r.minP, 3)}). Settling-in days and days marked "not followed" were left out.${r.adherence !== null ? ` You followed the plan on ${fmt(r.adherence * 100, 0)}% of days.` : ''}</p>
         <ul class="muted">${r.pairDiffs.map((p) => `<li>Pair ${p.pair + 1}: include <span class="num">${fmt(p.include)}</span>, avoid <span class="num">${fmt(p.avoid)}</span></li>`).join('')}</ul></details>`;
  return `<li class="result-entry">
      <p class="tagline">${exp.status === 'active' ? 'running' : exp.status === 'stopped' ? 'stopped early' : 'finished'} · ${esc(prettyDay(exp.startDate, { weekday: false }))} to ${esc(prettyDay(endDate(exp), { weekday: false }))}</p>
      <h3>${esc(tagLabel(exp.tag))} and ${esc(sym.toLowerCase())}</h3>
      <p class="verdict">${esc(VERDICT_TEXT[r.verdict])}</p>
      ${detail}
      ${lineChart({ days: days.map((d) => prettyDay(d, { weekday: false })), series: [{ label: sym, values }], shade, title: `${sym} during the ${food} experiment; shaded bands mark avoid and include periods` })}
      <p class="fine legend"><span class="key avoid"></span> avoid <span class="key include"></span> include</p>
      <p class="fine">Discuss results with your care team before making a long-term change. One person's result applies to that person only.</p>
    </li>`;
}

function listView({ data, today }) {
  const cur = currentExperiment(data, today);
  const active = (data.experiments ?? []).find((e) => e.status === 'active');
  const past = (data.experiments ?? []).filter((e) => e.status !== 'active').reverse();
  let top;
  if (active) {
    const ph = cur?.exp.id === active.id ? cur.ph : null;
    const food = tagLabel(active.tag).toLowerCase();
    top = `<section class="today-plan ${ph ? ph.condition : ''}" aria-labelledby="run-h">
        <p class="phase">Running</p>
        <h2 id="run-h" class="plain">${esc(tagLabel(active.tag))} and ${esc(symptomLabel(data, active.symptomId).toLowerCase())}</h2>
        ${ph ? `<p class="statement"><mark>Day ${ph.dayNumber} of ${ph.totalDays}: ${ph.condition === 'avoid' ? `avoid ${esc(food)}` : `eat ${esc(food)} as usual`}</mark></p>` : `<p class="statement">Starts ${esc(prettyDay(active.startDate))}</p>`}
        ${strip(active, today)}
        <p class="muted">Results appear when the experiment ends, so early days can't sway the decision to stop.</p>
        <button class="btn ghost" id="stop" data-id="${esc(active.id)}">Stop this experiment</button>
      </section>`;
  } else {
    top = `<section class="block"><p class="statement">Test one food</p>
        <p class="muted">Alternate periods of avoiding and eating one food, in a random order, and rate your symptoms each day. Comparing the periods shows whether that food changes your symptoms.</p>
        <a class="btn primary" href="#/experiments/new">Plan an experiment</a></section>`;
  }
  return `<h1>Experiments</h1>${top}
    ${past.length ? `<h2>Results</h2><ul class="list">${past.map((e) => resultCard(e, data, today)).join('')}</ul>` : ''}`;
}

function newView({ data, today, params }) {
  if ((data.experiments ?? []).some((e) => e.status === 'active')) {
    return `<h1>Plan an experiment</h1><p class="notice">One experiment at a time: finish or stop the running one first. <a href="#/experiments">Back</a></p>`;
  }
  const tag = params.tag && TAGS[params.tag] ? params.tag : 'dairy';
  const symptom = data.profile.symptoms.some((s) => s.id === params.symptom) ? params.symptom : data.profile.symptoms[0].id;
  const d = DESIGN_DEFAULTS;
  return `<div class="formbar"><a class="icon-btn" href="#/experiments" aria-label="Back to Experiments">${icon('back')}</a><h1>Plan an experiment</h1></div>
    <form id="newexp" class="form" novalidate>
      <div class="field"><label for="tag">Food to test</label><select id="tag" name="tag">${EXPOSURES.map(([id, t]) => `<option value="${id}"${id === tag ? ' selected' : ''}>${esc(t.label)}</option>`).join('')}</select></div>
      <div class="field"><label for="symptom">Symptom to watch</label><select id="symptom" name="symptom">${data.profile.symptoms.map((s) => `<option value="${esc(s.id)}"${s.id === symptom ? ' selected' : ''}>${esc(s.label)}</option>`).join('')}</select></div>
      <div class="field two">
        <div><label for="periodDays">Days per period</label><select id="periodDays" name="periodDays">${[4, 5, 7, 10, 14].map((n) => `<option${n === d.periodDays ? ' selected' : ''}>${n}</option>`).join('')}</select></div>
        <div><label for="pairs">Avoid/include pairs</label><select id="pairs" name="pairs">${[2, 3, 4, 5, 6].map((n) => `<option${n === d.pairs ? ' selected' : ''}>${n}</option>`).join('')}</select></div>
      </div>
      <div class="field two">
        <div><label for="washoutDays">Settling-in days</label><select id="washoutDays" name="washoutDays">${[0, 1, 2, 3].map((n) => `<option${n === d.washoutDays ? ' selected' : ''}>${n}</option>`).join('')}</select></div>
        <div><label for="start">Start</label><select id="start" name="start"><option value="${today}">Today</option><option value="${addDays(today, 1)}" selected>Tomorrow</option></select></div>
      </div>
      <p class="hint" id="plan-summary" aria-live="polite"></p>
      <div class="notice warn" id="gluten-warn" hidden><p><strong>Before cutting out gluten:</strong> if you have not been tested for celiac disease, ask your doctor about testing first. Avoiding gluten before testing can make the results inaccurate.</p></div>
      <fieldset class="field"><legend>Before you start</legend>
        <label class="check"><input type="checkbox" name="ack1" required><span>I'll check with my doctor or a registered dietitian before changing my diet.</span></label>
        <label class="check"><input type="checkbox" name="ack2" required><span>I won't change my medications for this experiment.</span></label>
        <label class="check"><input type="checkbox" name="ack3" required><span>If symptoms become severe or new ones appear, I'll stop and contact my care team.</span></label>
      </fieldset>
      <p class="error" id="exp-error" role="alert" hidden></p>
      <button class="btn primary wide" type="submit">Start experiment</button>
    </form>`;
}

export function render(ctx) {
  return ctx.route === 'experiments/new' ? newView(ctx) : listView(ctx);
}

export function mount(root, ctx) {
  root.querySelector('#stop')?.addEventListener('click', (e) => {
    if (!confirm('Stop this experiment? Logged days stay, and partial results are shown.')) return;
    const id = e.currentTarget.dataset.id;
    ctx.store.update((d) => {
      const exp = d.experiments.find((x) => x.id === id);
      if (exp) exp.status = 'stopped';
    });
    ctx.rerender();
  });
  const form = root.querySelector('#newexp');
  if (!form) return;
  const summary = root.querySelector('#plan-summary');
  const warn = root.querySelector('#gluten-warn');
  const update = () => {
    const f = new FormData(form);
    const pd = Number(f.get('periodDays'));
    const pr = Number(f.get('pairs'));
    const total = pd * pr * 2;
    summary.textContent = `${pr * 2} periods of ${pd} days: ${total} days in all, ending ${prettyDay(addDays(String(f.get('start')), total - 1))}. More pairs give a clearer answer (with ${pr} pairs, the strongest possible evidence is p = ${fmt(minAchievableP(pr), 3)}).`;
    warn.hidden = f.get('tag') !== 'gluten';
  };
  form.addEventListener('change', update);
  update();
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    const f = new FormData(form);
    const err = root.querySelector('#exp-error');
    if (!(f.get('ack1') && f.get('ack2') && f.get('ack3'))) {
      err.textContent = 'Please confirm all three before starting.';
      err.hidden = false;
      return;
    }
    let exp;
    try {
      exp = createExperiment({
        id: uid(),
        tag: String(f.get('tag')),
        symptomId: String(f.get('symptom')),
        startDate: String(f.get('start')),
        periodDays: Number(f.get('periodDays')),
        pairs: Number(f.get('pairs')),
        washoutDays: Number(f.get('washoutDays')),
      });
    } catch (ex) {
      err.textContent = ex.message;
      err.hidden = false;
      return;
    }
    exp.clinicianAck = true;
    ctx.store.update((d) => d.experiments.push(exp));
    ctx.toast(`Experiment planned: ${totalDays(exp)} days`);
    ctx.go('experiments');
  });
}

