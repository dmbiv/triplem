import { CONDITIONS, newSymptom, starterSymptoms } from '../conditions.js';
import { generateDemo } from '../demo.js';
import { reminderICS } from '../report.js';
import { esc, download, icon } from '../ui.js';
import { APP_NAME, APP_VERSION } from '../version.js';

export function render({ data }) {
  const p = data.profile;
  const hour = String(p.checkinHour ?? 20).padStart(2, '0');
  return `<div class="formbar"><a class="icon-btn" href="#/today" aria-label="Back to Today">${icon('back')}</a><h1>Settings</h1></div>
    ${p.demo ? `<section class="card warn"><p class="big">You are in demo mode</p><p>The data here is synthetic. Start fresh to track your own.</p><button class="btn primary" id="exit-demo">Exit demo and start fresh</button></section>` : ''}
    <section class="card" aria-labelledby="sym-h">
      <h2 id="sym-h">What you track</h2>
      <fieldset class="field"><legend>Conditions</legend>${CONDITIONS.map(
        (c) => `<label class="check"><input type="checkbox" name="cond" value="${c.id}"${p.conditions.includes(c.id) ? ' checked' : ''}><span>${esc(c.label)}</span></label>`,
      ).join('')}</fieldset>
      <p class="label">Symptoms (rated 0-10 each day)</p>
      <ul class="list" id="symlist">${p.symptoms
        .map(
          (s, i) => `<li class="symrow"><label class="sr-only" for="sym-${i}">Symptom ${i + 1}</label>
            <input id="sym-${i}" data-rename="${esc(s.id)}" value="${esc(s.label)}" maxlength="40"${s.id === 'overall' ? ' readonly' : ''}>
            ${s.id === 'overall' ? '<span class="muted">always on</span>' : `<button class="icon-btn" data-remove="${esc(s.id)}" aria-label="Stop tracking ${esc(s.label)}">${icon('close')}</button>`}</li>`,
        )
        .join('')}</ul>
      <form id="addsym" class="inline"><label class="sr-only" for="newsym">New symptom</label><input id="newsym" placeholder="Add a symptom" maxlength="40"><button class="btn small" type="submit">Add</button></form>
      <p class="fine">Renaming keeps past ratings. Keep the list short: fewer items means a faster check-in.</p>
      <label class="check"><input type="checkbox" id="meds"${p.trackMeds !== false ? ' checked' : ''}><span>Ask about medications in the check-in</span></label>
    </section>
    <section class="card" aria-labelledby="rem-h">
      <h2 id="rem-h">Daily reminder</h2>
      <p class="muted">Adds a repeating event to your phone's calendar. No notification server, no account.</p>
      <div class="inline"><label for="rtime">Time</label><input id="rtime" type="time" value="${hour}:00"><button class="btn" id="ics">Add to calendar</button></div>
    </section>
    <section class="card" aria-labelledby="priv-h">
      <h2 id="priv-h">${icon('lock')} Privacy</h2>
      <p>Everything you log stays in this browser on this phone. There is no account and no server, and the app sends nothing anywhere. Exports happen only when you tap them. Clearing your browser data or losing the phone erases the data, so download a backup now and then (Report tab).</p>
    </section>
    <section class="card" aria-labelledby="demo-h">
      <h2 id="demo-h">Demo and reset</h2>
      ${p.demo ? '' : '<button class="btn" id="load-demo">Load demo data (replaces your data)</button>'}
      <button class="btn danger" id="wipe">Delete all data</button>
    </section>
    <section class="card" aria-labelledby="about-h">
      <h2 id="about-h">About</h2>
      <p>${esc(APP_NAME)} ${esc(APP_VERSION)}: a prototype for the NIH NOURISH Autoimmunity Digital Health Challenge.</p>
      <p>Not medical advice and not a diagnostic tool. Patterns and experiment results are for discussion with your care team.</p>
      <p class="fine">Built with AI coding assistance (disclosed in the challenge entry). No AI runs inside the app: all analysis is plain statistics on your phone.</p>
    </section>`;
}

export function mount(root, ctx) {
  const upd = (fn) => {
    ctx.store.update(fn);
    ctx.rerender();
  };
  root.querySelectorAll('input[name=cond]').forEach((c) =>
    c.addEventListener('change', () => {
      const conds = [...root.querySelectorAll('input[name=cond]:checked')].map((x) => x.value);
      upd((d) => {
        d.profile.conditions = conds;
        const suggested = starterSymptoms(conds).filter((s) => !d.profile.symptoms.some((x) => x.id === s.id));
        if (d.profile.symptoms.length < 3) d.profile.symptoms.push(...suggested.slice(0, 3 - d.profile.symptoms.length));
      });
    }),
  );
  root.querySelectorAll('[data-rename]').forEach((inp) =>
    inp.addEventListener('change', () => {
      const label = inp.value.trim();
      if (!label) return;
      upd((d) => {
        const s = d.profile.symptoms.find((x) => x.id === inp.dataset.rename);
        if (s) s.label = label;
      });
    }),
  );
  root.querySelectorAll('[data-remove]').forEach((b) =>
    b.addEventListener('click', () => upd((d) => (d.profile.symptoms = d.profile.symptoms.filter((x) => x.id !== b.dataset.remove)))),
  );
  root.querySelector('#addsym').addEventListener('submit', (e) => {
    e.preventDefault();
    const label = root.querySelector('#newsym').value.trim();
    if (!label) return;
    upd((d) => d.profile.symptoms.push(newSymptom(label, d.profile.symptoms)));
  });
  root.querySelector('#meds').addEventListener('change', (e) => upd((d) => (d.profile.trackMeds = e.target.checked)));
  root.querySelector('#ics').addEventListener('click', () => {
    const [h, m] = (root.querySelector('#rtime').value || '20:00').split(':').map(Number);
    ctx.store.update((d) => (d.profile.checkinHour = h));
    download(`${APP_NAME}-reminder.ics`, reminderICS(h, m), 'text/calendar');
  });
  root.querySelector('#load-demo')?.addEventListener('click', () => {
    if (!confirm('Replace your data with synthetic demo data? Download a backup first if you want to keep it.')) return;
    ctx.store.replace(generateDemo());
    ctx.toast('Demo data loaded');
    ctx.go('insights');
  });
  root.querySelector('#exit-demo')?.addEventListener('click', () => {
    ctx.store.reset();
    ctx.go('onboarding');
  });
  root.querySelector('#wipe').addEventListener('click', () => {
    if (!confirm('Delete everything on this phone? This cannot be undone.')) return;
    ctx.store.reset();
    ctx.go('onboarding');
  });
}
