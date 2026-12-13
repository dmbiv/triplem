import { addDays, dayRange, prettyDay } from '../dates.js';
import { snapshot } from '../nutrition.js';
import { describePattern, explainedByText, findPatterns, fmt } from '../patterns.js';
import { esc, lineChart } from '../ui.js';

let chartSymptom = 'overall';

function patternCard(t, strong) {
  const test = `#/experiments/new?tag=${encodeURIComponent(t.tag)}&symptom=${encodeURIComponent(t.symptomId)}`;
  return `<li class="pattern ${strong ? 'strong' : 'possible'}">
      <p class="kind"><span>${strong ? 'strong signal' : 'possible'}</span></p>
      <h3>${esc(t.tagLabel)} → ${esc(t.symptom.toLowerCase())}</h3>
      <p class="claim">${esc(describePattern(t))}</p>
      ${t.explainedBy ? `<p class="because">${esc(explainedByText(t))}</p>` : ''}
      <details><summary>How sure is this?</summary>
        <p class="muted">Based on <span class="num">${t.n}</span> fully logged days (<span class="num">${t.nExposed}</span> with ${esc(t.tagLabel.toLowerCase())}, <span class="num">${t.nUnexposed}</span> without), adjusting for ${esc(t.adjustedFor.join(', '))}.
        Raw averages: <span class="num">${fmt(t.meanExposed)}</span> with, <span class="num">${fmt(t.meanUnexposed)}</span> without. Chance this is a false alarm, after correcting for every comparison checked (q-value): ${t.q < 0.001 ? 'under 0.1%' : `about ${fmt(t.q * 100, 0)}%`}.</p>
      </details>
      ${strong && t.effect > 0 ? `<a class="btn" href="${test}">Test it with an experiment</a>` : ''}
    </li>`;
}

export function render({ data, today }) {
  const r = findPatterns(data);
  const symptoms = data.profile.symptoms;
  if (!symptoms.some((s) => s.id === chartSymptom)) chartSymptom = symptoms[0]?.id;
  const sym = symptoms.find((s) => s.id === chartSymptom);
  const days = dayRange(addDays(today, -27), today);
  const values = days.map((d) => data.checkins[d]?.scores?.[chartSymptom] ?? null);
  const flares = days.map((d, i) => (data.checkins[d]?.flare ? i : -1)).filter((i) => i >= 0);
  const nut = snapshot(data, today, 7);

  let body;
  if (r.status === 'insufficient') {
    body = `<section><p class="statement">Keep logging</p>
      <div class="meter"><div class="bar" role="progressbar" aria-valuemin="0" aria-valuemax="${r.needed}" aria-valuenow="${r.daysLogged}" aria-label="Check-in days"><span style="width:${Math.round((100 * r.daysLogged) / r.needed)}%"></span></div><span class="num">${r.daysLogged}/${r.needed} days</span></div>
      <p class="muted">With fewer days, a food that happened to land on bad days would look like a trigger. The finder waits until it can tell a pattern from chance.</p></section>`;
  } else if (!r.strong.length && !r.possible.length) {
    body = `<section><p class="statement">No clear food patterns yet</p>
      <p class="muted">Checked <span class="num">${r.tests}</span> food-and-symptom combinations across <span class="num">${r.daysLogged}</span> days; none stood out from day-to-day variation. That argues against cutting foods without a reason.</p></section>`;
  } else {
    body = `${r.strong.length ? `<h2>Strong signals</h2><ul class="rows">${r.strong.map((t) => patternCard(t, true)).join('')}</ul>` : ''}
      ${r.possible.length ? `<h2>Possible patterns</h2><p class="muted">Early hints. Many fade with more days; don't change your diet over these.</p><ul class="rows">${r.possible.map((t) => patternCard(t, false)).join('')}</ul>` : ''}
      <p class="fine">Checked <span class="num">${r.tests}</span> food-and-symptom combinations over <span class="num">${r.daysLogged}</span> days, corrected for multiple comparisons. A pattern is not proof that a food causes symptoms. Test one food at a time with an experiment, and talk with your care team before changing your diet.</p>`;
  }

  const groupRows = nut.groups
    .map((g) => `<div class="hbar"><span>${esc(g.label)}</span><span class="track" aria-hidden="true"><span style="width:${Math.round((100 * g.days) / 7)}%"></span></span><span class="num">${g.days}/7 days</span></div>`)
    .join('');
  const watchRows = nut.watch
    .filter((w) => w.items)
    .map((w) => `<span class="chip tag-${esc(w.tag)}">${esc(w.label)} ${w.items}</span>`)
    .join('');

  return `<h1>Insights</h1>
    ${body}
    <section aria-labelledby="trend-h">
      <div class="section-head"><h2 id="trend-h">Last 4 weeks</h2>
        <label class="sr-only" for="sym">Symptom to chart</label>
        <select id="sym">${symptoms.map((s) => `<option value="${esc(s.id)}"${s.id === chartSymptom ? ' selected' : ''}>${esc(s.label)}</option>`).join('')}</select></div>
      ${lineChart({ days: days.map((d) => prettyDay(d, { weekday: false })), series: [{ label: sym?.label, values }], marks: flares, title: `${sym?.label ?? ''}, daily rating 0 to 10, last 28 days` })}
      <p class="fine">Daily rating, 0 to 10. Dots under the line mark flare days.</p>
    </section>
    <section aria-labelledby="nut-h">
      <h2 id="nut-h">Nutrition, last 7 days</h2>
      <p class="muted"><span class="num">${nut.meals}</span> meals logged on <span class="num">${nut.daysLogged}</span> of 7 days. Days with each food group:</p>
      ${groupRows}
      ${watchRows ? `<p class="label">Also logged (items)</p><div class="chips">${watchRows}</div>` : ''}
      <p class="fine">Counts of what you logged, without targets: the right amounts depend on your condition, so set goals with your care team or a registered dietitian.</p>
    </section>`;
}

export function mount(root, ctx) {
  root.querySelector('#sym')?.addEventListener('change', (e) => {
    chartSymptom = e.target.value;
    ctx.rerender();
  });
}
