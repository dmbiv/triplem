import { CONDITIONS, newSymptom, starterSymptoms } from '../conditions.js';
import { generateDemo } from '../demo.js';
import { esc, icon } from '../ui.js';
import { APP_NAME } from '../version.js';

let step = 1;
let conds = [];
let symptoms = [];

export function render() {
  if (step === 1) {
    return `<section class="welcome">
      <p class="wordmark">${esc(APP_NAME)}</p>
      <h1>Which foods affect your symptoms?</h1>
      <p class="lead">Log meals and rate how you feel each day. The app looks for patterns, helps you test one food at a time, and makes a summary for your care team.</p>
      <ol class="steps">
        <li><span>A short daily check-in: rate a few symptoms from 0 to 10, with big buttons for sore hands.</span></li>
        <li><span>Log meals by typing what you ate. Foods are tagged for you, and every tag can be changed.</span></li>
        <li><span>After 21 days of check-ins, the pattern finder reports only what stands out from chance.</span></li>
        <li><span>Test a suspected food with randomized avoid and include periods, then bring a summary to your appointment.</span></li>
      </ol>
      <p class="privacy">${icon('lock')} No account. Everything stays on this phone.</p>
      <button class="btn primary wide" id="start">Get started</button>
      <button class="btn ghost wide" id="demo">Explore with demo data</button>
      <p class="fine">Not medical advice. Talk with your care team before changing your diet or medications.</p>
    </section>`;
  }
  if (step === 2) {
    return `<div class="formbar"><button class="icon-btn" id="back" aria-label="Back">${icon('back')}</button><h1>What do you live with?</h1></div>
      <form id="conds" class="form"><fieldset class="field"><legend>Pick any that apply. This only sets up your first symptom list.</legend>
      ${CONDITIONS.map((c) => `<label class="check"><input type="checkbox" name="c" value="${c.id}"${conds.includes(c.id) ? ' checked' : ''}><span>${esc(c.label)}</span></label>`).join('')}
      </fieldset><button class="btn primary wide" type="submit">Next</button></form>`;
  }
  return `<div class="formbar"><button class="icon-btn" id="back" aria-label="Back">${icon('back')}</button><h1>Your daily check-in</h1></div>
    <p class="muted">You'll rate each of these from 0 (none) to 10 (worst) once a day. Remove what doesn't fit; add what does.</p>
    <ul class="list" id="symlist">${symptoms
      .map((s) => `<li class="symrow"><span>${esc(s.label)}</span>${s.id === 'overall' ? '<span class="muted">always on</span>' : `<button class="icon-btn" data-remove="${esc(s.id)}" aria-label="Remove ${esc(s.label)}">${icon('close')}</button>`}</li>`)
      .join('')}</ul>
    <form id="addsym" class="inline"><label class="sr-only" for="newsym">Add a symptom</label><input id="newsym" placeholder="Add a symptom" maxlength="40"><button class="btn small" type="submit">Add</button></form>
    <label class="check"><input type="checkbox" id="meds" checked><span>Also ask whether I took my medications</span></label>
    <button class="btn primary wide" id="finish">Start tracking</button>`;
}

export function mount(root, ctx) {
  root.querySelector('#back')?.addEventListener('click', () => {
    step -= 1;
    ctx.rerender();
  });
  root.querySelector('#start')?.addEventListener('click', () => {
    step = 2;
    ctx.rerender();
  });
  root.querySelector('#demo')?.addEventListener('click', () => {
    ctx.store.replace(generateDemo({ now: Date.now() }));
    step = 1;
    ctx.go('today');
  });
  root.querySelector('#conds')?.addEventListener('submit', (e) => {
    e.preventDefault();
    conds = [...root.querySelectorAll('input[name=c]:checked')].map((x) => x.value);
    symptoms = starterSymptoms(conds);
    step = 3;
    ctx.rerender();
  });
  root.querySelectorAll('[data-remove]').forEach((b) =>
    b.addEventListener('click', () => {
      symptoms = symptoms.filter((s) => s.id !== b.dataset.remove);
      ctx.rerender();
    }),
  );
  root.querySelector('#addsym')?.addEventListener('submit', (e) => {
    e.preventDefault();
    const label = root.querySelector('#newsym').value.trim();
    if (!label) return;
    symptoms.push(newSymptom(label, symptoms));
    ctx.rerender();
  });
  root.querySelector('#finish')?.addEventListener('click', () => {
    const now = Date.now();
    ctx.store.update((d) => {
      d.profile = { conditions: conds, symptoms, trackMeds: root.querySelector('#meds').checked, checkinHour: 20, demo: false, onboardedAt: now };
    });
    navigator.storage?.persist?.().catch(() => {});
    step = 1;
    ctx.go('checkin');
  });
}
