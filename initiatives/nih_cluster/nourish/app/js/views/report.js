import { prettyDay } from '../dates.js';
import { statsText, studyStats } from '../engagement.js';
import { VERDICT_TEXT } from '../experiment.js';
import { tagLabel } from '../foods.js';
import { describePattern, explainedByText, fmt } from '../patterns.js';
import { buildSummary, toCSV, toFHIR } from '../report.js';
import { esc, download, lineChart } from '../ui.js';
import { APP_NAME } from '../version.js';

let windowDays = 28;

function v(x, d = 1) {
  return Number.isFinite(x) ? fmt(x, d) : '–';
}

function summaryHTML(s, data) {
  const weeksHead = s.weeks.map((w) => `<th scope="col">${esc(prettyDay(w.from, { weekday: false }))}</th>`).join('');
  const rows = s.symptoms
    .map((sym) => `<tr><th scope="row">${esc(sym.label)}</th>${s.weeks.map((w) => `<td>${v(w.scores[sym.id])}</td>`).join('')}</tr>`)
    .join('');
  const overall = s.daily.map((d) => d.overall ?? null);
  const flareIdx = s.daily.map((d, i) => (d.flare ? i : -1)).filter((i) => i >= 0);
  const pats = s.patterns.length
    ? `<ul>${s.patterns.map((t) => `<li><strong>${t.level === 'strong' ? 'Strong signal' : 'Possible'}:</strong> ${esc(describePattern(t))}${t.explainedBy ? ` ${esc(explainedByText(t))}` : ''}</li>`).join('')}</ul>
       <p class="fine">Observational patterns from self-logged data (${s.patternTests} comparisons, corrected for multiple testing). Not a diagnosis.</p>`
    : `<p class="muted">${s.patternStatus === 'insufficient' ? 'Not enough logged days for pattern analysis yet.' : 'No food pattern stood out.'}</p>`;
  const exps = s.experiments.length
    ? `<ul>${s.experiments
        .map(({ exp, result: r }) => {
          const sym = data.profile.symptoms.find((x) => x.id === exp.symptomId)?.label ?? exp.symptomId;
          const eff = r.effect === null ? '' : ` Mean difference ${r.effect >= 0 ? '+' : ''}${fmt(r.effect)} points (include minus avoid), same direction in ${r.consistent}/${r.pairsAnalyzed} pairs, randomization p = ${fmt(r.p, 3)}.`;
          return `<li><strong>${esc(tagLabel(exp.tag))} vs ${esc(sym.toLowerCase())}</strong> (${exp.pairs} randomized avoid/include pairs of ${exp.periodDays} days, from ${esc(prettyDay(exp.startDate, { weekday: false }))}; ${esc(exp.status)}): ${esc(VERDICT_TEXT[r.verdict])}${eff}</li>`;
        })
        .join('')}</ul>`
    : '<p class="muted">None.</p>';
  return `<article id="print-area" class="doc summary">
      <header><p class="doc-head">${esc(APP_NAME)} · patient-generated summary${s.demo ? ' · <span class="demo-flag">SYNTHETIC DEMO DATA</span>' : ''}</p>
      <h2>${esc(prettyDay(s.from))} to ${esc(prettyDay(s.to))}</h2>
      <p>${s.conditions.length ? `Conditions (self-reported): ${esc(s.conditions.join(', '))}. ` : ''}Check-ins on ${s.checkinDays} of ${s.windowDays} days; meals logged on ${s.mealDays} days.</p></header>
      <h3>Weekly average ratings (0 none to 10 worst)</h3>
      <div class="table-wrap"><table><thead><tr><th scope="col">Symptom</th>${weeksHead}</tr></thead><tbody>${rows}</tbody></table></div>
      ${lineChart({ days: s.daily.map((d) => prettyDay(d.day, { weekday: false })), series: [{ label: 'Overall', values: overall }], marks: flareIdx, title: 'Overall symptoms, daily, with flare days marked', height: 140 })}
      <h3>Context</h3>
      <p>Flare days: <span class="num">${s.flareDays}</span>. Average sleep: <span class="num">${v(s.avgSleep)}</span> h. Average stress: <span class="num">${v(s.avgStress)}</span>/10. Missed medication on <span class="num">${s.missedMedDays}</span> of <span class="num">${s.medDaysKnown}</span> days answered.</p>
      <h3>Food patterns</h3>${pats}
      <h3>Personal experiments</h3>${exps}
      ${s.notes.length ? `<h3>Notes</h3><ul>${s.notes.slice(-8).map((n) => `<li>${esc(prettyDay(n.day, { weekday: false }))}: ${esc(n.note)}</li>`).join('')}</ul>` : ''}
    </article>`;
}

export function render({ data, today }) {
  const s = buildSummary(data, { to: today, days: windowDays });
  const stats = studyStats(data);
  return `<h1>Report</h1>
    <section class="no-print block">
      <label for="win">Summary covers</label>
      <select id="win">${[14, 28, 56, 84].map((n) => `<option value="${n}"${n === windowDays ? ' selected' : ''}>Last ${n} days</option>`).join('')}</select>
      <div class="btn-row"><button class="btn primary" id="print">Print or save as PDF</button></div>
      <p class="fine">For your next appointment. You decide who sees it.</p>
    </section>
    ${summaryHTML(s, data)}
    <section class="no-print" aria-labelledby="exp-h">
      <h2 id="exp-h">Export your data</h2>
      <div class="btn-row">
        <button class="btn" id="csv">Spreadsheet (CSV)</button>
        <button class="btn" id="fhir">Health record format (FHIR)</button>
        <button class="btn" id="backup">Full backup (JSON)</button>
      </div>
      <label class="btn ghost file">Restore a backup<input type="file" id="restore" accept="application/json,.json"></label>
      <p class="fine">Files are created on this phone. Nothing is uploaded.</p>
    </section>
    <section class="no-print" aria-labelledby="stats-h">
      <h2 id="stats-h">Study stats</h2>
      <p class="muted">If you are testing this app, share these numbers. They contain no health information: no symptoms, foods or notes.</p>
      <pre class="stats" id="stats-text">${esc(statsText(stats))}</pre>
      <div class="btn-row"><button class="btn" id="copy-stats">Copy</button></div>
    </section>`;
}

export function mount(root, ctx) {
  const stamp = ctx.today;
  root.querySelector('#win').addEventListener('change', (e) => {
    windowDays = Number(e.target.value);
    ctx.rerender();
  });
  root.querySelector('#print').addEventListener('click', () => window.print());
  root.querySelector('#csv').addEventListener('click', () => download(`${APP_NAME}-${stamp}.csv`, toCSV(ctx.data), 'text/csv'));
  root.querySelector('#fhir').addEventListener('click', () =>
    download(`${APP_NAME}-${stamp}.fhir.json`, JSON.stringify(toFHIR(ctx.data), null, 2), 'application/fhir+json'),
  );
  root.querySelector('#backup').addEventListener('click', () =>
    download(`${APP_NAME}-backup-${stamp}.json`, JSON.stringify(ctx.data), 'application/json'),
  );
  root.querySelector('#restore').addEventListener('change', async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const obj = JSON.parse(await file.text());
      if (!confirm('Replace everything in the app with this backup?')) return;
      ctx.store.replace(obj);
      ctx.toast('Backup restored');
      ctx.rerender();
    } catch (ex) {
      ctx.toast(`Could not restore: ${ex.message}`);
    }
  });
  root.querySelector('#copy-stats').addEventListener('click', async () => {
    const text = root.querySelector('#stats-text').textContent;
    try {
      await navigator.clipboard.writeText(text);
      ctx.toast('Copied');
    } catch {
      ctx.toast('Select the text and copy it');
    }
  });
}
