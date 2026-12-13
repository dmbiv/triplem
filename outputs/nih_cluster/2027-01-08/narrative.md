# TraceTable: a private phone app for testing whether a food affects autoimmune symptoms

**Entrant:** [DANNY: your legal name as an individual entrant, or Waveletic LLC and your role in it; city and state]

TraceTable is a phone app for people living with, or at risk of, autoimmune disease.[[C01]] A daily check-in records symptoms, flares, sleep, stress and missed medication, and meals are logged with editable food tags.[[C02]] After 21 check-in days, a pattern finder looks for foods that are followed by changes in symptoms, corrects for every comparison it makes, and reports how sure it is.[[C03]] A strong signal can then become a personal randomized experiment: avoid and include periods in random order, analysed on the phone with an exact randomization test.[[C04]] There is no account and no server; the data stay on the phone.[[C05]]

## 1. The problem and scientific rationale

Autoimmune disease is common: in a UK cohort of 22 million people, the 19 autoimmune diseases studied together affected 10.2% of the population [1].[[C07]] In a survey of a rheumatoid arthritis registry, 24% of 217 respondents reported that diet affected their symptoms [2].[[C08]] In a questionnaire given to 400 consecutive patients at inflammatory bowel disease clinics, beliefs about dietary triggers were highly consistent, and nearly half of patients had never received formal dietary advice [3].[[C09]] A report on NIH's 2025 NOURISH ideation challenge named real-time digital tools for capturing diet, symptoms, flares and related data as a prominent unmet need [4].[[C10]]

Population averages cannot tell one patient whether a particular food affects them, and a person reading their own food diary meets five problems:

- **Lags.** A reaction can appear a day or two later, so the last meal is often not the culprit.
- **Noise and persistence.** Symptoms vary for many reasons and bad days cluster, so a run of bad days looks like a pattern.
- **Foods eaten together.** A food that comes with a trigger, such as crackers with cheese, looks guilty too.
- **Many comparisons.** With a dozen foods, three lags and several symptoms, some food will match bad days by chance.
- **Hindsight.** A diary reread after a flare invites a search for the food already suspected.

A wrong answer costs something either way: an unnecessary restriction narrows the diet, and a missed trigger keeps causing symptoms. In 1986, Guyatt and colleagues described randomized trials in individual patients, using pairs of treatment periods with the order inside each pair decided at random [5].[[C11]] TraceTable applies that logic to food, after a pattern finder built around the problems above.

## 2. The prototype

**Each day.** The check-in has one 0-10 rating per symptom, set with a slider or with minus and plus buttons, and the ratings start from yesterday's values so only changes need moving.[[C12]] It also asks about a flare, hours of sleep, stress, missed medication and whether every meal was logged.[[C13]] Starter symptom lists cover ten choices, including people not diagnosed but at risk, and every item can be renamed, removed or added.[[C14]] The design target is a check-in in under a minute; it has not yet been measured with users. Meals are logged by searching a 129-item food library or typing anything; an on-device keyword tagger suggests tags such as gluten, dairy or nightshades, and every tag can be changed.[[C15]]

**Pattern finder.** From 21 check-in days on, the app fits a least-squares regression for every combination of food tag, symptom and lag (same day, next day, two days later) that has enough data.[[C17]] Each model adjusts for yesterday's rating of that symptom and, when they are logged on at least 70% of days, for sleep, stress and missed medication.[[C18]] All tests are corrected together with the Benjamini-Hochberg procedure, which controls the false discovery rate [6].[[C20]][[C21]] A strong signal needs a q-value of 0.05 or less and an effect of at least 1 point on the 0-10 scale.[[C22]] Then, for each symptom, every other signal is refitted with the strongest food added, and a signal that fades is relabelled as possibly due to that other food.[[C23]] Results are worded as patterns to test, with a likely range, and the screen states that a pattern is not proof that a food causes symptoms.[[C24]]

**Personal experiments.** A strong signal of worse symptoms links to an experiment plan with a chosen period length, number of avoid/include pairs and settling-in days.[[C25]] The default is 3 pairs of 7-day periods, with the first 2 days of each period treated as settling-in days.[[C26]] The order inside each pair is randomized, and the schedule is stored.[[C27]] Before starting, the person must confirm three safety statements (consult a doctor or dietitian, change no medications, stop if symptoms become severe), and choosing gluten shows a warning to ask about celiac testing first.[[C28]] Results stay hidden while the experiment runs, so early days cannot sway a decision to stop.[[C29]] The analysis drops settling-in days and days the person reports not following the plan, then applies an exact randomization test to the include-minus-avoid differences of the pairs.[[C30]]

**Clinician summary and exports.** The report screen builds a patient-generated summary for the last 14 to 84 days, with weekly ratings, flare days, sleep, stress, medication, patterns and experiment results, which prints or saves as a PDF.[[C31]] The person can also export a CSV file, a FHIR R4 Bundle, or a full JSON backup.[[C32]]

![Figure 1. Four prototype screens running on synthetic demo data (not a real person): daily check-in, pattern finder, personal experiment result, clinician summary.](figures/figure1-screens.png)[[C33]]

## 3. Scientific rigor: measured performance and limits

The methods were measured by simulation: the app's own analysis code run on simulated people, 300 per condition, seeded and reproducible.[[C34]] Each simulated person eats six foods independently, logs food and one symptom every day (18 comparisons), and has daily rating noise with a standard deviation of 1 point, flare persistence of 0.35 (the share of yesterday's deviation carried into today) and a stress effect.[[C35]] The planted trigger raises the next day's rating.[[C36]]

**Pattern finder.** With no real trigger, at least one strong signal appeared for 6.0% of simulated people at 21 days, 5.3% at 28 days, 2.3% at 45 days and 0.7% at 60 days.[[C37]] A trigger worth 2 points was found as a strong signal 73.0% of the time at 21 days, 89.7% at 28 days and 100% at 45 days.[[C38]] A 1.5-point trigger was found 34.7%, 62.0%, 91.7% and 97.3% of the time at 21, 28, 45 and 60 days.[[C39]] A 1-point trigger was found only 13.3% of the time at 21 days and 48.7% at 60 days.[[C40]] The finder is cautious early: a moderate trigger is found reliably only after about six weeks of logging. Real users make more comparisons, which makes the correction stricter and lowers detection.

**Experiments.** The simulation of the default design lets the effect build over two days and fade over two, and assumes the plan is followed and logged every day.[[C42]] With no real effect, a false consistent verdict came out 3.7% of the time, and a small difference, which the app words as possibly chance, 14.0% of the time.[[C43]] With a 2-point effect, the verdict was consistently worse 94.3% of the time; with a 1-point effect it was 43.3%, plus 21.0% small difference.[[C44]]

With 3 pairs, the exact randomization test cannot go below p = 0.25, however clear the result, because there are only 8 equally likely sign arrangements.[[C45]] Verdicts therefore rest on consistency and size: a consistent verdict requires every analysed pair to point the same way and a mean difference of at least 1 point.[[C46]] When such a verdict rests on a p-value above 0.05, the result screen says how often it would turn up by chance and calls it a strong hint, not proof.[[C88]]

**Limits.**

- Patterns are observational: anything not logged, such as an infection, can confound them, so strong signals lead to an experiment, not a diet change.
- Experiments are not blinded, so expectation can move ratings.
- Tags come from keywords and a starter library, not a nutrient database, and the person can correct them.[[C48]]
- Symptom items are logging prompts, not validated patient-reported outcome instruments.[[C49]]
- The Benjamini-Hochberg guarantee is proved for independent test statistics [6]; the app's tests overlap, with one food tested at three lags, so error rates come from simulation.[[C50]][[C51]]
- The simulation covers one symptom and independent foods; the step that shares credit between foods eaten together is checked by a seeded unit test, not yet by simulation.[[C52]][[C53]]
- Data live in browser storage, which is erased if the person clears browser data, and backups are manual in this version.[[C54]]

## 4. Engagement: input received and how it shaped the design

**Who gave input.** [DANNY: number of people, their roles and conditions, how you reached them, dates, days of use]

**What they said.** [DANNY: three to five key comments, close to their words, with each speaker's role]

**What changed because of it.** [DANNY: each change made in response, with date or version; requests declined and why]

**Use data.** [DANNY: from shared study stats: how many shared, median check-in seconds, check-in days, experiments started]

Testers can share study stats that contain no symptom ratings, foods, notes or dates; they hold counts such as check-in days and median seconds per check-in.[[C55]]

**Published input.** The NOURISH report lists the data such tools should capture as diet, symptoms, flares, medications, sleep, physical activity, physiologic signals and patient-reported outcomes [4].[[C56]] TraceTable records the first five; physical activity, physiologic signals and validated patient-reported outcome instruments are not yet included.[[C57]]

**Beta testing plan for Phase 2.** [DANNY: target number] people living with an autoimmune condition would use TraceTable on their own phones for eight to ten weeks, enough for the pattern finder's waiting period and one default experiment. Measures: the share still checking in at weeks two, four and eight, median check-in time, experiments completed, a standard usability questionnaire and short interviews, with every resulting change logged by date and version.

## 5. Potential impact

For a person, TraceTable turns a suspicion into a tested answer about one food, with its uncertainty stated, and a summary for the next appointment. A null result helps too: when no food stands out, the app says so and notes that this argues against cutting foods without a reason.[[C58]] For clinicians, the summary replaces recalled history with dated weekly averages, flare days, medication context and clearly labelled patterns. Because every experiment uses the same design and export formats, results could later be pooled, with consent, to learn how often specific foods matter across people.

## 6. Feasibility

**It runs today.** TraceTable is a static web app of about 3,000 lines of HTML, CSS and JavaScript with no third-party code.[[C59]] It works offline after the first load and can be installed to the home screen from the browser, from one codebase for iPhone and Android.[[C60]] Its 50 unit tests pass, and an automated end-to-end test at phone size covers the main flows, including an offline reload.[[C61]] [DANNY: confirm you installed it on an iPhone and an Android phone yourself, and name the models]

**Ease of use and ongoing engagement.** The check-in needs no typing apart from an optional note, and symptom ratings start from yesterday's values.[[C62]] Built now: one-tap re-logging of recent meals, a prompt to add yesterday's check-in when it was missed, a progress bar toward the 21 days the pattern finder needs, today's experiment instruction on the home screen, and a daily reminder added to the phone's calendar.[[C63]] Planned next: native notifications, a weekly summary, and reminders tied to experiment days.

**Path to app stores (plan).** The same code would be wrapped in a native shell for the App Store and Google Play, adding native notifications and encrypted storage, with the analysis code unchanged.

## 7. Innovation

Compared with a food and symptom diary, TraceTable adds three things: randomized personal experiments with an exact test, inside a consumer app; safeguards a person cannot easily apply by hand (lag adjustment, correction across every comparison, credit-sharing between foods eaten together, published error rates); and privacy by construction.

## 8. Privacy, accessibility, interoperability and sustainability

**Privacy and data security.** There is no account, no server and no analytics code.[[C64]] Data are kept in the browser's local storage on the phone.[[C65]] The app's Content-Security-Policy sets connect-src 'none', which blocks its scripts from opening network connections, and allows scripts only from the app's own origin.[[C66]] Files leave the phone only when the person chooses an export, and a delete-all option erases the app's data after a confirmation.[[C67]] The web host serves the app's files like any website but receives no health data.[[C68]] Limits: the app does not encrypt stored data itself, so protection at rest depends on the phone's lock and device encryption, and exported files are outside the app's control once shared. Demo data is labelled synthetic on every screen, in the clinician summary and in the CSV and FHIR exports.[[C69]]

**Accessibility.** Base text is 18 px, pinch-zoom is not disabled, and form fields, standard buttons, icon buttons and the rating buttons are at least 48 CSS pixels tall; a few compact controls, such as food-tag chips, are smaller.[[C70]] Every form control has a label, which the end-to-end test checks on five screens.[[C71]] Saved actions are announced through a screen-reader live region, and focus moves to each new screen's heading.[[C72]] The app follows the phone's dark-mode setting, offers a skip link and visible keyboard focus, reduces animation when the phone asks for reduced motion, and gives charts text descriptions.[[C73]] A formal audit against WCAG 2.2 [8], including contrast measurement and testing with VoiceOver and TalkBack, is planned for the next phase and has not been done.[[C83]]

**Interoperability.** The FHIR R4 [7] export is a Bundle of Observations, one per symptom rating and one per logged meal, with each food tag as a component.[[C74]] Codes are plain text, not yet LOINC or SNOMED CT, and the Bundle carries no patient identifiers, so the person decides whose record it joins.[[C75]] The CSV export has one row per day, and the JSON backup restores into the app.[[C76]] Next-phase plan: map symptom items and food tags to standard codes and test import into a FHIR sandbox.

**Long-term sustainability.** The app needs only static file hosting, with no servers, databases or accounts to run, so each additional user adds almost no cost.[[C77]] [DANNY: your decisions on the licence (for example, whether to open-source the code) and on who maintains and pays for TraceTable after the challenge]

## 9. Use of AI

Claude (Anthropic) AI agents running in Claude Code wrote the prototype's code, tests and simulation, produced the screenshots through an automated test script, and wrote the first draft of this narrative, under the entrant's direction. [DANNY: confirm or correct your role, in your own words: what you decided, reviewed, tested and rewrote] No AI or language model runs inside the app: all analysis is ordinary statistics computed on the phone.[[C78]]

## References

1. Conrad N, et al. Incidence, prevalence, and co-occurrence of autoimmune disorders over time and by age, sex, and socioeconomic status: a population-based cohort study of 22 million individuals in the UK. Lancet. 2023;401(10391):1878-1890. doi:10.1016/S0140-6736(23)00457-9.[[C79]]
2. Tedeschi SK, et al. Diet and rheumatoid arthritis symptoms: survey results from a rheumatoid arthritis registry. Arthritis Care Res. 2017. doi:10.1002/acr.23225.[[C80]]
3. Limdi JK, Aggarwal D, McLaughlin JT. Dietary practices and beliefs in patients with inflammatory bowel disease. Inflamm Bowel Dis. 2016;22(1):164-170. doi:10.1097/MIB.0000000000000585.[[C81]]
4. Ufret-Vincenty C, et al. The Nutrition for OUR Immune System Health Autoimmunity Challenge: a framework for crowdsourcing solutions focused on the role of nutrition in autoimmune disease. Arthritis Care Res. 2026. doi:10.1002/acr.80170.[[C82]]
5. Guyatt G, Sackett D, Taylor DW, Chong J, Roberts R, Pugsley S. Determining optimal therapy: randomized trials in individual patients. N Engl J Med. 1986;314(14):889-892. doi:10.1056/NEJM198604033141406.[[C84]]
6. Benjamini Y, Hochberg Y. Controlling the false discovery rate: a practical and powerful approach to multiple testing. J R Stat Soc Series B. 1995;57(1):289-300. doi:10.1111/j.2517-6161.1995.tb02031.x.[[C85]]
7. HL7 International. FHIR Release 4 (v4.0.1). https://hl7.org/fhir/R4/[[C86]]
8. World Wide Web Consortium. Web Content Accessibility Guidelines (WCAG) 2.2. W3C Recommendation, 2023. https://www.w3.org/TR/WCAG22/[[C87]]
