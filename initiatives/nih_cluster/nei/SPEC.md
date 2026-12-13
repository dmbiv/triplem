# NEI Vision Precision — Phase 1 build spec

Run: 2026-12-13. Companion to `RULES.md`, which is **entirely UNCONFIRMED** because no official page could be
reached from this session. So this spec targets the challenge's stated goal as given by the official URL
slug, "enabling scalable standardized real-world visual acuity measurement", and is not yet tuned to the
judging criteria. Re-score it against the real criteria once RULES.md is verified (checklist step 0).

**Citations: none.** No paper, standard, or web page could be opened this run, so nothing is cited.
Vision-science conventions used below are tagged **[verify]**. Each one must be checked against the primary
source (see "Sources to pull") before the written entry relies on it.

## 1. What a winning Phase 1 entry looks like

An entry that shows all three words in the title with evidence, not just claims:

- **Real-world:** works at home, in a school, or in a telehealth call on the hardware people already have
  (phone, laptop, TV), in uncontrolled light and with users who move. It measures its own conditions and
  either corrects for them or flags the test as invalid.
- **Scalable:** zero install (a PWA), zero cost, no account, works offline, needs no literacy (tumbling-E
  mode), and runs on low-end Android. Self-administered in under about 3 minutes per eye.
- **Standardized:** every test reports logMAR on the same scale as clinical ETDRS charts, follows a fixed and
  versioned protocol, and exports a complete machine-readable record (device, calibration, distance trace,
  optotype set, procedure version, estimate and its uncertainty). Two devices given the same person should
  give the same answer within a stated, measured repeatability.

The edge over existing digital acuity apps (survey them once web access works) is **closed-loop geometry**:
the app measures screen scale and viewing distance continuously and rescales optotypes in real time. It also
publishes its own error budget (geometry error plus procedure error), with bench and simulation evidence.

## 2. Technical design

### 2.1 Platform
- TypeScript PWA (Vite), with canvas/SVG rendering at `devicePixelRatio`. All camera processing stays on the
  device and no frames are uploaded.
- Two layouts:
  - **Remote mode (primary):** a laptop or TV shows the optotypes at 2–4 m, and the user's phone is the
    response pad, paired by QR code over WebRTC (a LAN-only fallback is fine for the prototype).
  - **Single-device mode:** a phone or tablet at arm's length. Its measurable range is limited by pixels
    (2.3).
- `initiatives/nih_cluster/nei/app/` holds the PWA. `initiatives/nih_cluster/nei/sim/` holds the Python
  simulation and analysis code.

### 2.2 Calibration
- **Screen scale (px/mm):** the user resizes an on-screen rectangle to match an ID-1 card, 85.60 × 53.98 mm
  [verify, ISO/IEC 7810]. Measure twice and reject if the two disagree by more than 1%.
- **Viewing distance**, three tiers:
  1. Fixed distance measured with a tape or a pre-cut string (most reliable, baseline mode).
  2. Camera-based: face landmarks with iris landmarks (e.g. MediaPipe Face Landmarker, run in the
     browser). Iris diameter varies between people (roughly 11–12 mm [verify]). So personalize it once by
     holding the ID-1 card beside the face: the card's known width converts pixels to mm at that depth.
     After that, distance comes from the apparent iris size.
  3. **Continuous tracking:** distance is re-estimated every frame, and optotype size is recomputed so the
     angular size holds within ±0.02 logMAR. A trial is invalidated if the distance drifts more than ±10%
     during it.
- **Light and contrast:** a browser cannot read or set screen luminance. The app asks for maximum
  brightness, checks ambient light coarsely from camera exposure, and flags glare or dark rooms. Black on
  white at full contrast. Target luminance values come from ISO 8596 / ETDRS conventions [verify].

### 2.3 Optotype rendering
- **Optotype sets** (geometric, drawn as SVG paths on a 5×5 grid, so no font licence is needed):
  - Sloan-style letters C D H K N O R S V Z [verify set and letter design]. This is the default because it
    is comparable with ETDRS.
  - Tumbling E, 4 orientations, for literacy-free testing.
  - Landolt C, the reference optotype in ISO 8596 [verify], kept as a cross-check.
- **Size:** at logMAR 0 the stroke subtends 1 arcmin and the letter 5 arcmin [verify]. So
  `height_mm = distance_mm × tan((5/60)° × 10^logMAR)` and `height_px = height_mm × px_per_mm`.
- **Pixel floor:** the stroke must be at least 2 device px, or the glyph is aliased. Compute the best
  measurable logMAR from the device and distance, and ask the user to step back when the expected threshold
  is near that floor. Worked check: at 3 m, a logMAR 0 letter is 4.36 mm tall (stroke 0.87 mm, about 4–8 px on
  common laptops). At 40 cm it is 0.58 mm (stroke 0.12 mm, about 2 px on a phone), so phone-at-arm's-length
  cannot resolve better than about logMAR 0. That is why remote mode is the primary layout.
- **Crowding:** present optotypes in a row of 5 with edge-to-edge spacing of one letter width, or flanked
  by bars, so the threshold matches chart acuity rather than isolated-letter acuity [verify ETDRS spacing].

### 2.4 Procedure
- **Adaptive (primary, for speed and precision):** a Bayesian adaptive method (QUEST/psi family). The
  psychometric function is fitted in logMAR, with a guess rate of 1/10 for Sloan and 1/4 for E, a lapse rate
  of about 0.03, and a slope prior fitted in simulation. Stop when the posterior SD is at most 0.05 logMAR
  or after a trial cap (start at 40, tune in simulation). Include 2–3 catch trials at +0.5 logMAR to detect
  lapses and non-compliance.
- **Chart-equivalent mode (bridge for standardization):** ETDRS-style lines of 5 letters in 0.1 logMAR
  steps, scored letter by letter at 0.02 logMAR per letter, with the termination rule taken from the ETDRS
  protocol [verify rule]. This is what lets the entry claim agreement with clinical charts.
- **Offset:** the adaptive threshold criterion differs from chart scoring. Estimate the mapping in
  simulation, then confirm it on real data, and report adaptive results on the chart scale.
- **Input:** a 10-key letter pad (Sloan) or swipe direction (E). There is no speech input, because it is
  variable across browsers.
- **Monocular check:** the user covers one eye, and face landmarks confirm the covered eye is not visible.
  The app records habitual or best correction (glasses or contacts on or off).

### 2.5 Scoring, repeatability, export
- Report logMAR with a 95% interval, the ETDRS letter score (`85 − 50 × logMAR` [verify]), and the Snellen
  equivalent (`20 × 10^logMAR` as the denominator over 20).
- **Test-retest:** run two measurements per eye per session. If they differ by more than a threshold (set
  from simulation, around 0.15 logMAR), the app asks for a third run. Repeatability across a cohort is the
  Bland–Altman coefficient of repeatability, 1.96 × SD of the differences [verify].
- **Session-quality flags:** calibration mismatch, distance drift, failed catch trials, a pixel-floor hit,
  low light, failed eye-cover check, and response-time outliers.
- **Export:** versioned JSON plus CSV with all raw trials and metadata. Map the record to a FHIR
  Observation only after the correct LOINC codes are looked up [verify; do not guess codes].

## 3. Validation evidence, and how to get it legitimately

Tier A needs no other people. Agents and Danny can produce it now.
1. **Geometry bench test:** photograph each test device's screen next to a ruler at a known distance, and
   measure rendered optotype size against the specified size. Target error: under 0.01 logMAR equivalent.
   Use at least 3 devices.
2. **Distance accuracy:** compare the camera estimate with a tape measure at 0.4, 1, 2, 3 and 4 m, with
   Danny as the subject. Report bias and 95% limits.
3. **Calibration repeatability:** 10 card calibrations per device; report the CV.
4. **Procedure simulation:** simulated observers across a grid of true thresholds, slopes and lapse rates.
   Report bias, SD, coefficient of repeatability, and trials to criterion for adaptive mode against
   simulated ETDRS letter-by-letter scoring. This evidence is strong, cheap and fully reproducible.
5. **Self-test feasibility (n=1):** Danny tests his own eyes with induced blur (plus lenses or blur foil) at
   known steps and compares the app with an accurately printed ETDRS-format chart (print scale checked with
   a ruler). Label it feasibility only.

Tier B uses other people and is Danny's decision (agents involve no one). A small pilot against a clinical
chart would need informed consent and possibly ethics review; whether the rules require or allow this in
Phase 1 is UNCONFIRMED.

Tier C, formal clinical validation, is Phase 2 material per repo research (UNCONFIRMED).

Every number in the entry must come from a script in `sim/` or a logged bench measurement. Nothing is
estimated by hand.

## 4. Risks
- **Rules unverified (largest):** the criteria, deliverables, AI-use rules and human-subjects rules could
  each reshape this spec. Step 0 blocks the written entry, not the build.
- **AI-use rule unknown:** if NEI restricts generative AI in the written entry, as Smart Devices does, Danny
  writes the narrative himself and agents supply only verified numbers and figures.
- **Weak human evidence in Phase 1:** n=1 plus bench plus simulation may lose to entries that have pilot
  data. That is mitigated by an error budget more rigorous than competitors publish.
- **Pixel floor and luminance:** handled by the step-back rule and quality flags, but they still limit the
  single-device mode.
- **Iris-size distance error:** handled by card personalization, with tape mode as the fallback.
- **Regulatory language:** present it as a research prototype with no diagnostic claims.
- **Age and timing:** the entry is submitted after Danny's 18th birthday, inside the window (repo research);
  whether he can register before turning 18 is UNCONFIRMED.

## 5. Ordered build checklist

| # | Step | Done when |
|---|---|---|
| 0 | Verify rules (needs web access) | Every RULES.md row is CONFIRMED with URL and quote; this spec is re-scored against the real judging criteria |
| 1 | Scaffold `app/` (TS PWA) and `sim/` (Python, pytest) | Both build and tests run from one command |
| 2 | Optotype geometry module + glyphs | Unit tests: angular size within 0.5% of spec across logMAR −0.3..1.0; stroke = height/5; pixel-floor function correct on worked examples in 2.3 |
| 3 | Card calibration | 10 repeats on 2 devices: CV < 1%, within 1% of ruler |
| 4 | Distance: tape mode, then camera + card personalization | Bench: within ±5% from 0.4–4 m |
| 5 | Live rescaling + drift invalidation | Angular size holds within ±0.02 logMAR while the subject moves ±20% |
| 6 | Procedure engine (adaptive + chart mode), pure and seeded | Simulation: bias < 0.02 logMAR, posterior SD ≤ 0.05 within trial cap |
| 7 | Simulation report | One command regenerates all figures and tables from a seed |
| 8 | Response UI + phone pairing | Pairs by QR with no account; key-to-display latency < 200 ms on LAN |
| 9 | Monocular, catch-trial, light and drift flags | Each flag fires in a scripted test |
| 10 | Scoring + export schema | Round-trip test on JSON/CSV; logMAR/ETDRS/Snellen conversions unit-tested |
| 11 | Tier A bench validation (A1–A5) | Report with tables in `outputs/nih_cluster/<deadline>/` |
| 12 | Offline, installable, 2+ languages, accessible | Installs and runs offline on a low-end Android and a laptop |
| 13 | Written entry draft against the confirmed criteria | Passes the verification swarm with zero unresolved flags |
| 14 | Package + README with submit steps | README names the file, link and deadline; goes to Your Move |

## 6. Sources to pull (none opened yet; do not cite until opened)
- ISO 8596 (visual acuity testing standard): confirm edition, reference optotype, luminance and spacing
  rules.
- The original ETDRS chart and protocol publications: letter set, spacing, 0.1 logMAR progression, scoring
  and termination rules, letter-score conversion.
- ISO/IEC 7810: ID-1 card dimensions.
- Peer-reviewed validation studies of smartphone and web-based visual acuity tests against ETDRS (agreement,
  test-retest): needed both for the competitor survey and for target thresholds.
- The Bland–Altman method for repeatability statistics.
- Bayesian adaptive psychophysics (QUEST/psi): method papers, to justify the procedure.
- Iris-diameter population data, if camera distance is claimed in the entry.
