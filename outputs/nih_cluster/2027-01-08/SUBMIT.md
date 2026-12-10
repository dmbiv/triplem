# SUBMIT: NOURISH Autoimmunity Digital Health Challenge, Phase 1

Status: **not ready to submit.** The prototype is done and tested; the narrative is a draft with `[DANNY: ...]`
slots (draft builds to 5 of 6 pages); the verification swarm has not run yet; the video is not recorded. Live gate:
`python -m initiatives.nih_cluster.nourish.package` (writes `build-report.json`).

## What

| Item | File | Who |
|---|---|---|
| Registration form | online form on the challenge site | Danny |
| Written narrative (max 6 pages, Calibri 11+, 1-inch margins; references count) | `narrative.pdf` built from `narrative.md` | agents drafted; Danny fills `[DANNY: ...]` slots |
| Video demonstration, 3-5 minutes | Danny records it from `video-script.md` | Danny |
| Signed parent/guardian consent form (entrant under 18) | form downloaded from the challenge site | Danny + parent |
| Prototype (for testers and, if allowed, a link for judges) | `prototype-tracetable-0.1.0.zip` (static web app) | Danny hosts it under his own account |

Supporting files: `claims.yaml` (every factual claim and its source), `verdicts.jsonl` (swarm verdicts, once
run), `evidence/simulation.json`, `figures/figure1-screens.png`, `screenshots/` (15 screens, synthetic demo
data, except 01-05: the new-user flow), `tester-kit/` (invite, guide, feedback form, engagement log), `writer-notes.md` (placeholder list,
sources, weak points).

## Where

Submission tab at https://nourishchallenge.org/ (from search results; the official pages could not be
opened from the agent session, so confirm the upload route there).

## When

**Friday 2027-01-08, 8:00 PM ET.** One NIH listing shows 01/15/27; treat Jan 8 as binding unless the official
rules page says otherwise. Video recorded by Thu 2027-01-07. Office hours: Thu 2026-12-17 and Tue 2027-01-05,
4:00 PM ET.

## Steps

1. **Confirm the rules on the official page** (15 min). Check each item in "Verify before relying on it" below
   and tell the agents anything that differs.
2. **Decide the entrant** (your call). You as an individual with a parent/guardian consent form, or Waveletic
   LLC. The narrative names the entrant only where you fill it in.
3. **Pick the app name** (your call). TraceTable is a working name. A rename is a two-minute agent job
   (`app/js/version.js`, `index.html`, manifest, narrative).
4. **Host the prototype** (20 min, your account). Upload the zip's `tracetable/` folder to any static HTTPS host
   (GitHub Pages from a separate public repo, Netlify, or Cloudflare Pages). HTTPS is needed for
   install-to-home-screen and offline use. Send the link to testers.
5. **Get real input, Dec 10 - Jan 6** (3-5 hours spread out). Follow `tester-kit/README.md`: 5-10 people, 7-14
   days of use, the feedback form, and `tester-kit/engagement-log.md` as your record. Ask a clinician you
   already know with `tester-kit/clinician-questions.md` if you can. Anything a tester asks for that is quick
   to build, hand to an agent session and log the change.
6. **Fill the narrative's `[DANNY: ...]` slots** (1-2 hours), mostly Engagement, from your log. Every
   engagement fact needs a claim in `claims.yaml` (kind `attested`, path `tester-kit/engagement-log.md`); an
   agent session can add those for you.
7. **Run the verification swarm** (agents; about 2-4 hours of Opus time on your plan). On a machine where
   Claude Code is logged in to your plan, from the repo root:
   ```
   python -m core.swarm verify outputs/nih_cluster/2027-01-08/claims.yaml
   python -m core.swarm review outputs/nih_cluster/2027-01-08/claims.yaml
   python -m core.swarm status outputs/nih_cluster/2027-01-08/claims.yaml
   ```
   Or, once this branch is merged and the `CLAUDE_CODE_OAUTH_TOKEN` secret is set (`claude setup-token`),
   run the **swarm** workflow from the Actions tab. Flagged claims and blocking objections come back to you;
   nothing ships until `status` says READY. Once it does, add one true sentence to the narrative's "Use of AI"
   section: AI verifier agents re-checked each factual claim against its source.
8. **Build the package** (agents): `python -m initiatives.nih_cluster.nourish.package` must say READY
   (6 pages or fewer, no placeholders, swarm passed). Open `narrative.pdf` and read it once, out loud.
9. **Record the video by Jan 7** (2 hours with retakes) from `video-script.md`. Demo data appears on screen with
   the app's own "synthetic data" banner; keep the overlay the script calls for.
10. **Consent form**: download from the challenge site, parent/guardian signs, scan to PDF.
11. **Submit by Jan 8, 8 PM ET** (aim for Jan 7): registration form, `narrative.pdf`, video, consent form.
    Save the confirmation email and tell the next agent session so the registry and Notion get updated.

## Checks passed (as of 2026-12-10)

- Prototype: 50 unit tests pass (`node --test 'tests/*.test.js'`); the end-to-end smoke test passes at phone
  size in Chromium, including offline reload and no console errors (`node e2e/smoke.mjs`); CI runs both.
- Simulation (300 simulated people per row) in `evidence/simulation.json`; the narrative's numbers come from it
  (re-run by the writer agent: exact match).
- Claims ledger: `python -m core.swarm check` gives 82 claims, 0 errors, 0 warnings (every sentence with a number
  or research claim is covered; every claim is found verbatim in the narrative).
- Draft build: 5 pages, Calibri only, smallest text 11 pt, 1-inch margins (`build-report.json`). Not READY
  because of the 9 `[DANNY: ...]` slots and the swarm.
- Figure 1: all four panels in demo mode with the synthetic-data banner (`node e2e/figure.mjs`).
- Verification swarm: **not run yet.** Needs plan credentials that the agent container does not have.
  The writer could not open PubMed; every reference was confirmed from search results only (details in
  `writer-notes.md`), so the swarm's citation checks matter.

## Disclosures

The rules require full disclosure of AI use (per third-party summaries; confirm the wording). True account
for the narrative's "Use of AI" section and the registration form, if it asks:

- Claude (Anthropic) AI agents running in Claude Code wrote the prototype's code, tests and simulation, the
  first draft of the narrative, the video script, and the tester materials, under your direction; you review,
  edit, test with real people, record the video and submit.
- The verification swarm (Claude, Anthropic) checks every factual claim against its source.
- No AI or language model runs inside the app; it makes no network requests.
- Demo data in Figure 1 and the video is synthetic and labelled as such on every screen. Screenshots 01-05
  show the new-user flow with values typed by the automated test (no real person either), without the banner.

## Verify before relying on it

These came from search-result snippets, not the official pages:

1. Deadline: Jan 8, 8 PM ET vs. the Jan 15 listing.
2. Narrative limits: 6 pages, Calibri 11+, 1-inch margins, references and appendices counted; any required
   section headings or template.
3. Whether a web app that installs on iPhone and Android counts as an "iOS or Android" prototype for Phase 1.
4. Video: 3-5 minutes; file format, size, upload vs. link.
5. Consent form: where to get it, who signs, upload format.
6. AI disclosure: exact wording required and where it goes.
7. Entity entries: whether a single-member LLC owned by a minor may enter, if you choose that route.
