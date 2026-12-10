# NOURISH Phase 1 prototype (working name: TraceTable)

Entry for the NIH **NOURISH: Autoimmunity Digital Health Challenge**, Phase 1 (due 2027-01-08, 8 PM ET).
Submission package and steps: `outputs/nih_cluster/2027-01-08/SUBMIT.md`.

A phone app for people with, or at risk for, autoimmune disease that answers one question: *does a food
affect my symptoms?* It does three things most diet trackers don't:

1. **Honest pattern finding.** Daily 0-10 symptom ratings and tagged meals feed a lagged regression per
   food and symptom (same day, next day, two days later) that adjusts for yesterday's symptoms, sleep,
   stress and missed medication, corrects for every comparison at once, and checks whether a signal is
   really another food eaten alongside it. It waits for 21 check-in days and says how sure it is.
2. **Personal randomized experiments (n-of-1 trials).** A strong signal becomes a test: randomized
   avoid/include periods, settling-in days dropped, an exact randomization test, results hidden until the
   end. Safety confirmations are required before starting, and a celiac-testing warning appears for gluten.
3. **Private by construction.** No account, no server. Data lives in the phone's browser storage; a
   Content-Security-Policy (`connect-src 'none'`) blocks the app from making any network request. The person
   exports a clinician summary (print/PDF), CSV, FHIR R4 Bundle, or JSON backup only when they choose.

No AI or language model runs in the app. All analysis is plain statistics on the device.

## Design

Chosen for the people using it, not from a template:

- **Type:** Atkinson Hyperlegible, made by the Braille Institute for low-vision readers, bundled in `app/fonts/`
  (SIL Open Font License). Its mono cut sets times, dates, ratings and tables so numbers line up.
- **Color:** ink on white (dark mode follows the phone). One accent, a highlighter yellow, marks the single thing
  to look at: today's experiment instruction, a strong signal, demo mode. Orange and blue mean avoid and
  include and nothing else; red is reserved for safety cautions and errors. Body text contrast is at least 7:1.
- **Layout:** a ledger, not a dashboard. Content sits on ruled lines and each section opens with a heavy rule.
  The clinician summary is the only boxed element, because it is a document.
- **Controls:** 0-10 ratings are a ruler with a tick per point and large +/- buttons; choices are segmented
  buttons that fill solid when picked; every target is at least 48 px.

## Screens

| Screen | What it does |
|---|---|
| Onboarding | Pick conditions (10 starter lists), edit the symptom list, or explore synthetic demo data |
| Today | Check-in status, today's meals, one-tap re-log of recent meals, experiment instruction of the day |
| Check-in | 0-10 sliders with large +/- buttons (start at yesterday's ratings), flare, sleep, stress, medication, "logged everything", experiment adherence, note |
| Log a meal | Search a 129-item library or type anything; on-device keyword tagger suggests tags (gluten, dairy, nightshades, ...); every tag is editable |
| Insights | Strong signals and possible patterns, with uncertainty and attribution notes; 4-week chart; 7-day nutrition snapshot (food groups, no targets) |
| Experiments | Plan (food, symptom, period length, pairs, settling-in days), run (schedule strip, daily instruction), results (verdict, effect, range, randomization p, chart) |
| Report | Clinician summary for 14-84 days (print/PDF), CSV, FHIR, backup/restore, study stats for testers |
| Settings | Conditions, symptoms, medication question, daily reminder as a calendar file, privacy, demo, delete all |

## Measured performance (simulation, `node tools/simulate.mjs`)

Simulated people: 6 foods eaten independently, daily rating noise SD 1 point, flare persistence 0.35,
one symptom (18 comparisons). 300 people per row. Real people log more foods and symptoms; the correction
scales with the number of comparisons.

| Days logged | Strong signal with no real trigger | 1.5-point trigger found | 2-point trigger found |
|---|---|---|---|
| 21 | 6.0% | 34.7% | 73.0% |
| 28 | 5.3% | 62.0% | 89.7% |
| 45 | 2.3% | 91.7% | 100% |
| 60 | 0.7% | 97.3% | 100% |

Experiment, default design (3 pairs x 7 days, 2 settling-in days): with no real effect, a false
"consistent" verdict 3.7% of the time; with a 2-point effect, "consistently worse" 94.3%; with a 1-point
effect, 43.3% (plus 21.0% "small difference"). Full table: `outputs/nih_cluster/2027-01-08/evidence/simulation.json`.

## Methods (in `app/js/`)

- `patterns.js`: OLS per (symptom, food tag, lag in {0,1,2}): `rating[d] ~ ate[d-lag] + rating[d-1] + sleep
  + stress + missed_meds` (covariates used when logged on 70%+ of days). A day counts as "not eaten" only
  if the food log is complete (check-in toggle, else 2+ meals). Benjamini-Hochberg across all tests;
  strong = q <= 0.05 and |effect| >= 1 point; possible = p < 0.05 and |effect| >= 1. Per symptom, every
  signal is refit with the strongest one added; one that fades (p >= 0.05) is labeled as possibly that food.
- `experiment.js`: randomized order within each avoid/include pair (seeded, stored), first settling-in days
  and days marked "not followed" excluded, effect = mean of paired differences, exact sign-flip
  randomization test (2^pairs arrangements), t-interval on pair differences. Verdicts: consistent
  (every analysed pair the same sign and mean difference >= 1 point), small, mixed, no difference.
- `stats.js`: least squares, Student t (incomplete beta), BH, seeded RNG. Unit-tested against textbook values.
- `report.js`: summary, CSV, FHIR R4 Bundle of Observations (text codes, no identifiers), daily reminder `.ics`.
- `engagement.js`: study stats with no health content (days active, check-in days, median seconds per
  check-in and per meal log, experiments started/completed).
- `demo.js`: synthetic 84-day dataset with one planted effect (dairy raises joint pain the next day),
  labeled synthetic on every screen and in every export.

## Run and test

```
cd initiatives/nih_cluster/nourish
python3 -m http.server 8000 --directory app      # then open http://localhost:8000 (phone: same Wi-Fi, or any static host)
node --test 'tests/*.test.js'                    # 50 unit tests (no dependencies)
node e2e/smoke.mjs [--shots <dir>]               # Playwright end-to-end at phone size, offline reload, labels
node tools/simulate.mjs --json <file>            # operating characteristics
node e2e/icons.mjs                               # re-render PNG icons from app/icons/icon.svg
```

Hosting: any static host over HTTPS (needed for install and offline). Bump `VERSION` in `app/sw.js` on every
change so phones pick up the new files. The name lives in `app/js/version.js`, `index.html`, and the manifest.

## Known limits (said plainly in the narrative)

- Observational patterns can be confounded by things not logged; experiments exist for that reason.
- Tags are keyword-based and editable; the library is a convenience, not a nutrient database.
- Browser storage can be cleared by the user or the OS; backups are manual in v0.1.
- iOS limits web push, so reminders are a calendar event, not a notification.
- Symptom lists are logging prompts, not validated patient-reported outcome instruments.
