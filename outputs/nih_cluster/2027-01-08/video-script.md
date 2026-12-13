# Video script: TraceTable demo for NOURISH Phase 1

A screen recording of the app on a phone (or Chrome at phone size), with your voice over it.

- **Runtime: 4:10.** Without the tester sentence in shot 15 it is 3:58. Both fit the 3:45-4:15 target.
- **Voice-over: 475 words**, not counting the tester sentence. At 140 words per minute that is about 3:24 of
  speech. The rest is taps, pop-ups and short pauses.
- Labels in quotes are the exact text on screen in the current app. If the screen and this script ever
  disagree, say what the screen says.
- Numbers are written as words in the voice-over so they are easy to read aloud.

## Shot list

| # | Time | Screen | VO words |
|---|---|---|---|
| 1 | 0:00-0:15 | Welcome | 31 |
| 2 | 0:15-0:25 | Pick a condition | 20 |
| 3 | 0:25-0:36 | Edit the symptom list | 22 |
| 4 | 0:36-0:52 | Daily check-in | 33 |
| 5 | 0:52-1:12 | Log a meal by typing, edit a tag | 41 |
| 6 | 1:12-1:21 | Save, one-tap re-log, delete | 13 |
| 7 | 1:21-1:35 | Load demo data (synthetic) | 29 |
| 8 | 1:35-1:58 | Strong signal, "How sure is this?" | 49 |
| 9 | 1:58-2:09 | Possible pattern explained by dairy | 22 |
| 10 | 2:09-2:21 | 4-week chart, nutrition | 24 |
| 11 | 2:21-2:42 | Finished experiment result | 44 |
| 12 | 2:42-3:00 | Plan a gluten experiment | 36 |
| 13 | 3:00-3:18 | Report, print, FHIR export | 35 |
| 14 | 3:18-3:37 | Privacy, airplane mode, reload | 33 |
| 15 | 3:37-4:10 | Phase 2, tester sentence (12 s), no AI in the app | 43 + slot |

Part 1 (shots 1-6) is real use as a new user. Part 2 (shots 7-14) uses synthetic demo data, with the
overlay on screen the whole time.

---

## Part 1: a new user

### 1. Problem and welcome · 0:00-0:15 (15 s)

- **On screen:** Welcome screen: "TraceTable", "Which foods affect your symptoms?", and the four numbered steps.
- **Taps:** None at first. From about 0:11, scroll down slowly until "No account. Everything stays on this
  phone." and "Get started" are visible.
- **Overlay (0:00-0:05):** TraceTable: a prototype for the NIH NOURISH Autoimmunity Digital Health Challenge, Phase 1
- **Voice-over (31 words):**
  > If you live with autoimmune disease, you may wonder if a food makes your symptoms worse. A food diary
  > alone can't tell you for sure. I'm [DANNY: your first name], and this is TraceTable.

### 2. Pick a condition · 0:15-0:25 (10 s)

- **On screen:** "What do you live with?" and the list of ten conditions.
- **Taps:** "Get started". Tick "Rheumatoid arthritis". Tap "Next".
- **Overlay (0:15-1:21):** New-user walkthrough. Entries are examples.
- **Voice-over (20 words):**
  > No account. I tap Get started. For this walkthrough I'll pick rheumatoid arthritis; it only sets up a
  > symptom list.

### 3. Edit the symptom list · 0:25-0:36 (11 s)

- **On screen:** "Your daily check-in": "Overall symptoms" (always on), "Joint pain", "Morning stiffness",
  "Swollen joints", "Fatigue".
- **Taps:** The X next to "Swollen joints". Tap the "Add a symptom" box, type `Hand pain`, tap "Add". Leave
  "Also ask whether I took my medications" ticked. Tap "Start tracking".
- **Voice-over (22 words):**
  > Each gets a zero-to-ten rating once a day. I remove one, add my own, hand pain, and tap Start tracking.

### 4. Daily check-in · 0:36-0:52 (16 s)

- **On screen:** "Check-in" with today's date, "Rate each from 0 (none) to 10 (worst)." and a row of minus,
  slider and plus for each symptom.
- **Taps:**
  - "+" next to "Overall symptoms" 3 times (it reads 3 mild).
  - "+" next to "Joint pain" 4 times (4 moderate).
  - Scroll. "+" next to "Hand pain" 2 times (2 mild).
  - Under "Sleep last night (hours)", tap "−" once (7 becomes 6.5).
  - Leave "Stress today" at 3.
  - Under "Took medications as prescribed?", tap "Yes".
  - Scroll down, tap "Save check-in".
- **Voice-over (33 words):**
  > The check-in has big plus and minus buttons, for days when dragging a slider hurts. From day two, ratings
  > start at yesterday's, so you only move what changed. Sleep, stress, medications. Save.

### 5. Log a meal by typing · 0:52-1:12 (20 s)

- **On screen:** Today: the "Check-in saved" message, then "Checked in", "Overall 3/10 (mild)" and "Edit".
- **Taps:**
  - "Log a meal". Leave the meal type the app picked.
  - Tap "What did you eat or drink?" and type `turkey burger and sweet potato fries`.
  - A row appears: Add "turkey burger and sweet potato fries" with the tags Fried, Gluten, Vegetables. Tap it.
  - Close the keyboard if it covers the screen. Under "In this meal" the item shows "Fried ×", "Gluten ×",
    "Vegetables ×" and "+ tag".
  - Tap "Gluten ×". It disappears.
- **Voice-over (41 words):**
  > Checked in. Now a meal: I just type what I ate. Tags are suggested on the phone by simple keyword rules,
  > not AI. Every tag can be changed: say the bun was gluten-free, so I tap Gluten to remove it.

### 6. Save, one-tap re-log, delete · 1:12-1:21 (9 s)

- **On screen:** Today with the meal, its time, the tags Fried and Vegetables, and "Log again with one tap" below.
- **Taps:**
  - "Save meal". Wait until "Meal saved" fades (about 3 seconds).
  - Under "Log again with one tap", tap "turkey burger and sweet potato fries +". The message "Logged: turkey
    burger and sweet potato fries" shows and a second copy appears. Wait about 3 seconds.
  - Tap the X on the second copy. "Meal deleted".
  - Cut the waiting time in editing.
- **Voice-over (13 words):**
  > Save. Eating it again is one tap. Logged by mistake? Tap the X.

---

## Part 2: synthetic demo data

### 7. Load demo data · 1:21-1:35 (14 s)

- **On screen:** Settings, then Insights with the yellow banner "Demo mode: synthetic data, not a real person."
- **Taps:** The gear icon at the top right. Scroll to "Demo and reset". Tap "Load demo data (replaces your
  data)". In the pop-up "Replace your data with synthetic demo data? ..." tap "OK". Insights opens with
  "Demo data loaded".
- **Overlay (from the moment the banner appears until 3:37), large, in a corner:** SYNTHETIC DEMO DATA. Not a real person.
- **Voice-over (29 words):**
  > The pattern finder needs twenty-one days of check-ins, so I'll load demo data. It's synthetic, not a real
  > person, and the app says so on every screen.

If you record Part 2 as a separate take, start from the welcome screen and tap "Explore with demo data"
instead. That opens Today, so tap the "Insights" tab next.

### 8. Strong signal and "How sure is this?" · 1:35-1:58 (23 s)

- **On screen:** "Strong signals", the tag "strong signal", "Dairy → joint pain", and "The day after you had
  dairy, your joint pain rating was 2.3 points higher on average (likely range 1.8 to 2.8)."
- **Taps:** Tap "How sure is this?" under the first entry. Hold while the detail shows ("Based on 75 fully
  logged days ... adjusting for yesterday's symptoms, sleep, stress, missed medication ... Chance this is a
  false alarm ... under 0.1%"). Don't tap "Test it with an experiment".
- **Voice-over (49 words):**
  > The demo person has one planted effect: dairy raises joint pain the next day. The finder catches it: two
  > point three points higher. How sure is this? It shows the days compared, what it adjusted for, like sleep,
  > stress and missed medication, and the chance it's a false alarm.

If the number on your screen is not 2.3, say the number on your screen.

### 9. A possible pattern that is really dairy · 1:58-2:09 (11 s)

- **On screen:** "Possible patterns", "Early hints. Many fade with more days; don't change your diet over
  these.", the tag "possible", "Red meat → joint pain", and "This may reflect dairy instead: the two are
  often eaten together, and the pattern fades once dairy is taken into account."
- **Taps:** Scroll down past the second strong signal until that entry fills the screen.
- **Voice-over (22 words):**
  > Below, a possible pattern for red meat. The app says it may just be dairy, because the two are often
  > eaten together.

### 10. Chart and nutrition · 2:09-2:21 (12 s)

- **On screen:** "Last 4 weeks" chart, then "Nutrition, last 7 days".
- **Taps:** Scroll to "Last 4 weeks". Tap the symptom menu (it shows "Overall symptoms") and pick "Joint
  pain". Scroll to "Nutrition, last 7 days" so the food-group bars and "Also logged (items)" show.
- **Voice-over (24 words):**
  > A four-week chart for any symptom, and a seven-day nutrition snapshot with no targets, since the right
  > amounts depend on your condition.

### 11. Finished experiment · 2:21-2:42 (21 s)

- **On screen:** Experiments: "Test one food" and "Plan an experiment", then "Results": "finished · [dates]",
  "Dairy and joint pain", "Symptoms were worse in every "include" period than in its paired "avoid"
  period.", "Joint pain averaged 2.9 points higher ... (likely range -0.3 to 6.0), pointing the same way in
  3 of 3 pairs.", and the chart with avoid and include bands.
- **Taps:** The "Experiments" tab. Scroll slowly through the result until the chart and its avoid/include
  key are on screen.
- **Voice-over (44 words):**
  > A pattern isn't proof, so the next step is an experiment: random avoid and include periods for one food.
  > The demo person's dairy test is done. Joint pain was higher in all three include periods: a strong hint,
  > not proof, with only three pairs.

### 12. Plan a gluten experiment · 2:42-3:00 (18 s)

- **On screen:** "Plan an experiment", the gluten warning, "Before you start", then the running experiment.
- **Taps:**
  - Scroll up, tap "Plan an experiment".
  - Tap the "Food to test" menu (it shows "Dairy") and pick "Gluten". The box "Before cutting out gluten: if
    you have not been tested for celiac disease, ask your doctor about testing first..." appears.
  - Scroll down. Optional, 2 seconds: tap "Start experiment" with nothing ticked to show "Please confirm all
    three before starting."
  - Tick the three boxes under "Before you start". Tap "Start experiment".
  - "Experiment planned: 42 days" shows, then "Running", "Gluten and overall symptoms", "Starts [tomorrow]"
    and the six-period schedule.
- **Voice-over (36 words):**
  > Planning one, say gluten: the app says to ask your doctor about celiac testing first. It won't start until
  > I confirm three safety checks. Then it picks a random order and hides results until the end.

### 13. Report · 3:00-3:18 (18 s)

- **On screen:** Report: "Summary covers" set to "Last 28 days", "Print or save as PDF", and the summary
  headed "TraceTable · patient-generated summary · SYNTHETIC DEMO DATA".
- **Taps:**
  - The "Report" tab. Scroll slowly through the summary: weekly table, chart, "Context", "Food patterns",
    "Personal experiments".
  - Scroll up, tap "Print or save as PDF". Show the print preview for 2 seconds, then Cancel.
  - Scroll to "Export your data". Tap "Health record format (FHIR)". Let the phone show the download.
  - Hold on "Files are created on this phone. Nothing is uploaded."
- **Voice-over (35 words):**
  > The Report is a summary to bring to an appointment: weekly averages, flares, sleep, patterns and
  > experiments, labeled synthetic here. Print it or save a PDF. Export a spreadsheet or a FHIR health-record
  > file.

Say FHIR as "fire".

### 14. Privacy and offline · 3:18-3:37 (19 s)

- **On screen:** Settings, "Privacy" paragraph, then the phone's airplane-mode switch, then the app reloading.
- **Taps:**
  - The gear icon. Scroll to "Privacy" so the paragraph is readable.
  - Turn on airplane mode. iPhone: swipe down from the top right, tap the plane. Android: swipe down twice,
    tap "Airplane mode". Make sure Wi-Fi is off too (on iPhone, tapping the plane may leave Wi-Fi on; tap Wi-Fi off).
  - Back in the app, reload. Safari: tap the reload arrow in the address bar. Chrome: pull down on the page.
    Home-screen app: swipe it closed and open it again.
  - The app opens with the demo banner. Tap the "Insights" tab: the strong signal is still there.
- **Overlay (from the switch to the end of the shot):** Airplane mode ON
- **Voice-over (33 words):**
  > Privacy is built in: no account, no server. The app's security policy blocks it from opening network
  > connections, so it cannot send your data anywhere. Airplane mode on, reload, and it still works.

Laptop version: see "Offline proof on a laptop" in the checklist. Turning off Wi-Fi alone proves nothing there.

### 15. What's next · 3:37-4:10 (33 s)

- **On screen:** Settings, scrolled to "About" ("Built with AI coding assistance (disclosed in the challenge
  entry). No AI runs inside the app: all analysis is plain statistics on your phone."). Last 4 seconds: end card.
- **Taps:** The gear icon, scroll to "About", hold.
- **End card (4:06-4:10):** TraceTable · NIH NOURISH Challenge, Phase 1 · [DANNY: your name] · Demo data shown is synthetic.
- **Voice-over, part A (13 words):**
  > If selected for Phase 2, I'll run beta testing on iPhone and Android.
- **Tester sentence (12 s slot, at most about 28 words):**
  > [DANNY: one sentence on what testers told you and what you changed, only if true]

  Shape, if it applies: "[number] people living with [conditions] tried it for [days]. The main thing they
  asked for was [X], so I [change]." Every word must match `tester-kit/engagement-log.md`. If you have no
  tester input yet, cut these 12 seconds; the video then runs 3:58.
- **Voice-over, part B (30 words):**
  > AI coding agents wrote the code under my direction, and the entry says so. No AI runs inside the app:
  > every result is plain statistics on your phone. Thank you.

  [DANNY: make the first sentence match the AI-use disclosure in your narrative, in your own words. Keep it true.]

Turn airplane mode off when you finish.

---

## Overlays, in order

| Time | Text |
|---|---|
| 0:00-0:05 | TraceTable: a prototype for the NIH NOURISH Autoimmunity Digital Health Challenge, Phase 1 |
| 0:15-1:21 | New-user walkthrough. Entries are examples. |
| banner appears (about 1:28) to 3:37 | SYNTHETIC DEMO DATA. Not a real person. |
| about 3:25-3:37 | Airplane mode ON |
| 4:06-4:10 | End card (shot 15) |

Use a large plain font, dark text on a light box or the reverse, and keep each overlay up for at least 3 seconds.

---

## Recording checklist

### Decide first

- [ ] **Official video rules.** Read them on the official challenge page before you record: length,
  file format, file size limit, upload or link (YouTube or Vimeo accepted?), captions, whether a person
  must appear on camera, music. The 3-5 minute figure came from search snippets
  (SUBMIT.md, "Verify before relying on it", item 4). If the rules differ, tell an agent session and the
  script gets adjusted.
- [ ] **How you introduce yourself.** Shot 1 says your first name. Add anything else only if it is true and
  you want it said.
- [ ] **App name.** TraceTable is a working name. If you rename it, rename the app first, then say the new name.

### Host and open the app

**Best: a real phone, app on HTTPS.**
- [ ] Host the prototype on a static HTTPS host (SUBMIT.md step 4). Install and offline need HTTPS.
- [ ] Open the link on the phone while online. Wait 10 seconds, then reload once, so the phone keeps a copy
  for offline use.
- [ ] Optional: add it to the home screen. iPhone Safari: Share > Add to Home Screen. Android Chrome: the
  three-dot menu > Add to Home screen (or Install app).
- [ ] Test "Print or save as PDF" and "Health record format (FHIR)" once in the exact mode you will record
  in (browser tab or home-screen app). If either does nothing, record shots 13-14 in the browser tab instead.
- [ ] If the app changed since you last opened it, open it online and reload twice to get the newest files.

**Fallback: Chrome on a laptop at phone size.**
- [ ] From the repo root: `python3 -m http.server 8000 --directory initiatives/nih_cluster/nourish/app`
- [ ] Open `http://localhost:8000` in Chrome (a guest profile hides extensions and bookmarks).
- [ ] Open DevTools (F12, or Cmd+Option+I on a Mac), turn on the device toolbar (Ctrl+Shift+M, or
  Cmd+Shift+M), choose iPhone 12 Pro (390 × 844) or type 390 × 844, zoom 100%.
- [ ] In DevTools > Application > Service workers, check the status says activated and running, and that
  "Update on reload" and "Bypass for network" are unticked.
- [ ] **Offline proof on a laptop.** Turning off Wi-Fi proves nothing, because localhost still answers.
  Instead, show the terminal and stop the server with Ctrl+C, then set DevTools > Network to "Offline",
  then reload. Change the airplane-mode overlay to "Server stopped. Network offline."
- [ ] Don't open it on a phone over plain `http://` to the laptop's Wi-Fi address. It loads, but install
  and offline won't work there.

### Clean start, every take

- [ ] In the app: gear > Settings > "Delete all data" > OK. The welcome screen appears.
- [ ] Nothing on screen may come from a tester or from your own real health data.
- [ ] The demo is rebuilt from today's date each time it loads, so dates on screen will differ from the
  screenshots. The numbers (2.3, 2.9) should match. If they don't, say what the screen shows.

### Phone setup

- [ ] Do Not Disturb on (iPhone: Control Center > Focus > Do Not Disturb; Android: Quick Settings > Do Not Disturb).
- [ ] Battery charged, so no low-battery icon. Wi-Fi on, airplane mode off until shot 14.
- [ ] Brightness up. Auto-lock set to Never while recording (iPhone: Settings > Display & Brightness > Auto-Lock).
- [ ] Default text size, or one step larger. Check that nothing gets cut off before you record.
- [ ] Keyboard click sounds off. Watch autocorrect when typing the meal.
- [ ] If you open the home-screen app on camera, tidy the first home-screen page first.
- [ ] Record all phone shots in one sitting so the clock in the status bar stays consistent.
- [ ] Tap slowly. Pause about a second on each new screen so viewers can follow.

### Recording tools

- iPhone: Settings > Control Center > add Screen Recording. Open Control Center, tap the record button,
  wait for the 3-second countdown. Long-press the button to turn the microphone off. Stop from the red pill
  at the top. The video goes to Photos.
- Android: Quick Settings > Screen record (Android 11 and later; the name varies by phone maker). Choose no audio.
- Laptop: OBS Studio (free, all systems), macOS Cmd+Shift+5 > Record Selected Portion, or the Windows 11
  Snipping Tool's record mode. Record only the phone-size area.
- Editing, overlays and captions: iMovie (Mac, iPhone), Clipchamp (Windows), CapCut, or DaVinci Resolve (free).

### Audio

- [ ] Record the screen first with the microphone off. Then record the voice-over separately and line it up
  in the editor. That is easier than talking while tapping.
- [ ] Quiet, small room with soft things in it (a closet full of clothes works). Fans and heaters off.
- [ ] Phone voice-memo app or wired earbud mic, a hand's width from your mouth and a little to the side.
- [ ] Record one shot per take, with a 2-second gap. At 140 words per minute, a 30-word line takes about 13 seconds.
  Practice with a timer.
- [ ] Talk the way you talk, not like reading. Say numbers as written.
- [ ] No music, or very quiet music under the voice.
- [ ] Listen once on headphones. Redo any line with a stumble.

### Edit and export

- [ ] Canvas 1920 × 1080 (landscape) with the phone recording centered at full height; overlays go in the
  side space. If the rules ask for vertical video, use 1080 × 1920 instead.
- [ ] Cut dead time (typing waits, message waits). Never cut or edit in a way that changes what the app showed.
- [ ] Add captions if allowed (most editors make them; proofread them).
- [ ] Export MP4 (H.264 video, AAC audio), 1080p, 30 fps.
- [ ] Final length between 3:45 and 4:15, and inside the official limit.
- [ ] Check the file size against the official limit. If too big, lower the bitrate, not the resolution.
- [ ] Watch the final file once on a phone and once on a laptop, with sound.
- [ ] Keep the editor project in case you need a fix.

### Before you upload

- [ ] Official upload rules checked (format, size, file or link; if a link, set it to unlisted unless told otherwise).
- [ ] Synthetic overlay is on screen for all of Part 2, and the app's yellow banner is visible.
- [ ] No tester name, face or data anywhere. No notifications, browser tabs, bookmarks or file paths with
  names in the frame.
- [ ] Everything in the tester sentence is backed by a row in `tester-kit/engagement-log.md`, or the sentence is cut.

---

## Quirks to keep off camera

The agent that wrote this script found seven app quirks; all were fixed on 2026-12-10 (first-day "No check-in
yesterday" line, stacked pop-up messages, future meals and unsorted meals in the demo, no flare days in the
demo's 4-week chart, "one-page summary" wording, late-night meals defaulting to Breakfast, and a verdict
that didn't say how strong it was). What is left:

- Pop-up messages now replace each other, but each still lasts about 3 seconds. Pause before the next tap so
  viewers can read it.
- In demo mode, today's meals stop at the current time, so a morning recording shows only breakfast (or
  nothing yet) on the demo Today screen, while today's check-in is already done. The script doesn't show that screen.
- The printed summary runs to two pages. The voice-over just says "a summary".
