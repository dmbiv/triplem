# Writer notes: NOURISH Phase 1 narrative (draft of 2026-12-10)

Files: `narrative.md` (the entry), `claims.yaml` (82 claims), this file.
Status: `python -m core.swarm check outputs/nih_cluster/2027-01-08/claims.yaml` gives 0 errors, 0 warnings.
`verify` and `review` have NOT run (they need plan credentials).
Length: 2,640 words by the package counter (about 95 of them are placeholder text). A draft build in a scratch
folder came to **5 pages** (Calibri/Carlito 11 pt, 1-inch margins), so there is about one page of room for the
engagement facts. Re-run `python -m initiatives.nih_cluster.nourish.package --draft` after filling the slots.

App name: **[DANNY: final app name]**. TraceTable is a working name. If you rename it, change the title line,
every "TraceTable" in narrative.md and the claim texts in claims.yaml (they must match word for word).

## 1. Placeholders, in order

| # | Where | What you supply | Why it matters for scoring |
|---|---|---|---|
| 1 | Entrant line, top | Your legal name as an individual entrant, or Waveletic LLC and your role; city and state | Required identity. Must be true (consent form if you enter as a minor) |
| 2 | 4. Engagement: Who gave input | How many people, their roles and conditions, how you reached them, dates, days of use | **Engagement is 1 of 5 equally weighted criteria** and is empty without this |
| 3 | 4. Engagement: What they said | Three to five key comments, close to their own words, with each speaker's role (no names) | Judges score "how clearly the participant describes the input received" |
| 4 | 4. Engagement: What changed | Each change made because of feedback, with date or app version; requests you declined and why | Judges score "how this information was incorporated into design or refinement" |
| 5 | 4. Engagement: Use data | From testers' shared study stats: how many shared, median check-in seconds, check-in days, experiments started | Turns "check-in under a minute" from a goal into a measurement; supports Feasibility |
| 6 | 4. Engagement: Beta plan | Target number of Phase 2 beta testers | Makes the Phase 2 plan concrete |
| 7 | 6. Feasibility | Confirm you installed the app on an iPhone and an Android phone yourself; name the models | The narrative says it installs on both from one codebase; only the e2e test in desktop Chromium has run so far |
| 8 | 8. Sustainability | Your licence decision (for example, open source or not) and who maintains and pays for it after the challenge | "Long-term sustainability" is a required consideration; this is your call, not the agents' |
| 9 | 9. Use of AI | Your role in your own words: what you decided, reviewed, tested and rewrote | Rules require full AI disclosure; do not inflate or shrink either side |

Claims you will need when you fill slots 2-5 and 7 (kind `attested`, path
`outputs/nih_cluster/2027-01-08/tester-kit/engagement-log.md`; an agent can add them, and the file must exist
for `check` to pass; `tester-kit/` does not exist in this folder yet):

- number of testers and their roles/conditions, and the dates (one claim each fact);
- each quoted or paraphrased comment (one claim per comment, matching the log's wording);
- each change made in response, with its date or version (one claim per change; ideally also a `product`
  claim pointing to the code that changed);
- each study-stat number you report (median check-in seconds, check-in days, experiments started), with how
  many testers shared stats;
- the phone models you installed on (attested; record it in the log).
If you enter through the LLC or adopt a licence, those statements need no claim unless they assert a fact about
the code (a licence statement would be a `product` claim pointing to a LICENSE file).

## 2. Citations used, and how each was confirmed

PubMed and journal pages could not be opened from this session (network block); every source below was
confirmed through web-search results that showed its title with its PMID or DOI, journal and year. The
verification swarm must still open each primary source.

1. **Conrad N, et al.** Lancet 2023;401(10391):1878-1890. DOI 10.1016/S0140-6736(23)00457-9, PMID 37156255.
   Search results (PubMed record, Oxford and UCL repositories) gave title, volume/pages and the finding that
   the 19 diseases together affected 10.2% of the population (13.1% women, 7.4% men), in 22,009,375 people.
   Used for C07.
2. **Tedeschi SK, et al.** Arthritis Care Res 2017. DOI 10.1002/acr.23225, PMID 28217907. Search results
   gave title, DOI, PMID (and PMC5563270); 300 mailed, 217 responded; a scoping review lists 52 of 217 (24%)
   as reporting a diet effect, and a summary says "nearly one-quarter". **Medium confidence on wording:** I
   did not see the abstract's own sentence. Volume and pages were not confirmed, so they are omitted. Used for C08.
3. **Limdi JK, Aggarwal D, McLaughlin JT.** Inflamm Bowel Dis 2016;22(1):164-170. DOI
   10.1097/MIB.0000000000000585, PMID 26383912 (seen in a Google Scholar lookup URL with title, journal, year,
   DOI and pmid). Abstract content seen in search results: questionnaire "prospectively administered to 400
   consecutive patients", "nearly half had never received any formal dietary advice", "a high level of
   consistency around key perceived triggers". Used for C09.
4. **Ufret-Vincenty C, et al.** "The Nutrition for OUR Immune System Health Autoimmunity Challenge: A Framework
   for Crowdsourcing Solutions Focused on the Role of Nutrition in Autoimmune Disease." Arthritis Care Res
   2026 (online ahead of print). PMID 42781878, DOI 10.1002/acr.80170 (PubMed and Wiley result titles).
   First author Carmen Ufret-Vincenty; full author list not confirmed, hence "et al.". Abstract content seen in
   search results: ideation challenge launched September 2, 2025; 44 eligible submissions; judged on the same
   five criteria as this challenge; "A prominent unmet need was for digital health tools to capture diet,
   symptoms, flares, medications, sleep, physical activity, physiologic signals, and patient-reported outcomes
   in real time." Used for C10 and C56. I did not see the full text.
5. **Guyatt G, Sackett D, Taylor DW, Chong J, Roberts R, Pugsley S.** N Engl J Med 1986;314(14):889-892. DOI
   10.1056/NEJM198604033141406 (McMaster Experts and Scilit records). PMID not shown in any result, so not
   given. The design (pairs of treatment periods, order within each pair randomized) is confirmed by secondary
   descriptions (James Lind Library and others), not by the NEJM text itself. Used for C11. **Risk:** if a
   verifier cannot open NEJM, C11 comes back cannot_verify.
6. **Benjamini Y, Hochberg Y.** J R Stat Soc Series B 1995;57(1):289-300. DOI 10.1111/j.2517-6161.1995.tb02031.x
   (a JSTOR DOI 10.2307/2346101 also exists). Abstract seen: the procedure "is proved to control the false
   discovery rate for independent test statistics". Used for C21 and C50.
7. **HL7 FHIR Release 4 (v4.0.1)**, https://hl7.org/fhir/R4/ (official Observation and Bundle pages seen in
   results, marked v4.0.1). Reference only (C86).
8. **WCAG 2.2**, https://www.w3.org/TR/WCAG22/ (W3C Recommendation, 5 October 2023, per W3C news results).
   Reference only (C83, C87).

Rejected or dropped:
- AHRQ "Design and Implementation of N-of-1 Trials: A User's Guide" (2014, AHRQ Pub. No. 13(14)-EHC122-EF):
  real, but no PMID or DOI appeared, and the search did not confirm Kravitz and Duan's role on it. Guyatt 1986
  used instead.
- Limdi's specific percentages (about 57% believing diet causes relapse, two-thirds avoiding foods): a
  secondary source attributed them to an unclear reference. Not used.
- Any source for recall bias in food diaries: not searched to confirmation; the "Hindsight" point is worded as
  reasoning and carries no citation.
- "iOS limits web push": dropped (unverified, and not needed).
- Challenge rules: none are stated as facts in the narrative, so there are no `rule` claims. The official
  challenge page appeared in search results at https://www.nih.gov/challenges/nourish-autoimmunity-digital-health-challenge
  (described as an app "to facilitate people living with and at risk of autoimmune diseases being able to
  monitor the impact of their own diets"; Phase 1 due 01/08/27). Note: a different, earlier NIH page
  (.../nourish-nutrition-our-immune-system-health-autoimmunity-challenge) is the 2025 ideation challenge.

## 3. Where README, code and screens disagree (code wins in the narrative)

**Resolved on 2026-12-10, after this draft:** (1) Figure 1 rebuilt with `e2e/figure.mjs`, and all four panels
are now in demo mode with the banner; (2) the CSV export now has a `data_source` column marking demo data
synthetic, and C69 and the narrative now include the CSV; (3) README verdict rule corrected to match the code; (6) the
last on-screen "30 seconds" (calendar reminder) removed; the restyle had already dropped the others. The
restyle landed, and `check` still gives 0 errors and 0 warnings; the 48 px, 18 px, dark-mode, focus, reduced-motion,
skip-link, live-region and demo-banner claims still match styles.css and main.js. Items 4, 5 and 7-9 stand.

1. **Figure 1 caption vs. the current figure.** The caption line you asked to keep says all four screens run
   on synthetic demo data. In the current `figures/figure1-screens.png`, panel 1 (check-in) comes from the
   e2e test's new-user flow (`e2e/smoke.mjs`, shot `checkin`): no demo banner, and a joint-pain rating of 2
   that the test script entered. **When the figure is regenerated after the restyle, take the check-in shot
   in demo mode, with the banner showing.** Claim C33 points at the PNG, so verifiers will flag it otherwise.
   C33's text starts with `![Figure 1.` on purpose: that is the only way the checker counts the caption as
   covered without changing the line. The marker after the line is stripped by the build.
2. **"Labelled synthetic in every export"** (README, demo.js comment): the CSV export has no synthetic label
   (`report.js` toCSV); the JSON backup only carries `profile.demo: true`. The narrative claims screens,
   clinician summary and FHIR export only. A one-line fix in toCSV would make the README true.
3. **Experiment verdict rule.** README: "consistent (all pairs same sign and >= 1 point)". Code
   (`experiment.js`): every analysed pair has the same sign AND the *mean* difference is at least 1 point (and
   a mean under 0.5 is "no difference" before signs are checked). The narrative follows the code.
4. **"Results hidden until the end."** True while running; if the person stops early, partial results are
   shown (`views/experiments.js`). The narrative says "hidden while the experiment runs".
5. **Storage eviction.** README says the OS can clear browser storage. The code cannot show that; the app
   requests persistent storage at onboarding (`navigator.storage.persist`), which the browser may refuse.
   The narrative only says data are erased if the person clears browser data. Worth checking yourself: Safari
   may evict storage for web apps not added to the home screen after a period without use (my recollection,
   not verified here).
6. **Check-in time on screen.** The app itself says "About 30 seconds" (Today card), "30-second daily
   check-in" (welcome) and "check-in (30 seconds)" (calendar reminder). That is unmeasured. The narrative calls
   under a minute a design target. Judges will see the 30-second text in the video; either measure it with
   testers first or soften the on-screen wording.
7. **Text size.** styles.css says the 18 px base "follows the phone's text-size setting". That holds for
   browser text-size settings but not reliably for iOS Dynamic Type. The narrative claims only 18 px and that
   pinch-zoom is not disabled.
8. **48 px targets.** True for fields, standard buttons, icon buttons and the rating +/- buttons; small buttons
   are 40 px, quick re-log pills 44 px, tag chips 36 px. The narrative says so.
9. **Study stats "no health content".** They also include the number of conditions and symptoms tracked
   (counts only). The narrative says "no symptom ratings, foods, notes or dates".

**Restyle (landed, see above):** claims C12, C69, C70, C71, C72 and C73 depend on styles.css, main.js and the views.
Re-run `check` after the restyle lands, and make sure the restyle keeps 48 px targets on fields and standard
buttons, the 18 px base, dark mode, visible focus, reduced motion, the skip link, the live region and the
demo banner on every screen. Otherwise edit those claims before `verify`.

## 4. Honest assessment: the three weakest points a judge will hit

1. **Engagement is empty (one fifth of the score).** No tester, patient or expert input exists yet, and the
   section is placeholders. Even a strong prototype loses this criterion outright without it.
   *Fix:* host the app now and get 5-10 real people, mostly people living with an autoimmune condition, using
   it for 7-14 days before Jan 5; log every comment and every change with dates; make at least two visible
   changes because of feedback; ask one clinician or dietitian you already know to review the safety wording.
   Each fact becomes an `attested` claim.
2. **No real-user numbers, and platform eligibility is unconfirmed.** Ease of use, check-in time and
   ongoing engagement (Feasibility) are design claims; nobody has used the app. It has not been installed on
   a real iPhone or Android phone, and whether an installable web app counts as an "iOS or Android"
   prototype for Phase 1 is unverified.
   *Fix:* install on both phones yourself (slot 7); report median check-in seconds and days active from
   testers' study stats (slot 5); ask at the Dec 17 office hours whether a web app qualifies.
3. **Scientific limits a skeptical judge will press.** Experiments are unblinded; the default design finds a
   1-point effect only 43.3% of the time and its exact p-value cannot go below 0.25; the simulation is
   idealized (independent foods, perfect logging and adherence, one symptom), and credit-sharing between
   co-eaten foods is tested by one seeded unit test, not by simulation. There is also no clinical
   collaborator, so safety rests on in-app confirmations.
   *Fix:* add simulation rows with correlated foods, missed days and partial adherence, and report them (an
   agent job, about an hour); have the plan screen suggest 4 or more pairs when the signal is small; record
   any real clinician or dietitian review of the safety copy as engagement input (only if it happens).

Smaller points: the demo experiment shows a likely range of -0.3 to 6.0 points (honest, but expect a
question); Figure 1 must be regenerated (see above); C11 (Guyatt) may come back cannot_verify if NEJM is
unreachable for verifiers.
