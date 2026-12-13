# NEI Vision Precision Challenge — rules sheet

Run: 2026-12-13. **Status: NOTHING VERIFIED THIS RUN.** This session could not reach any official page:
`curl` to www.nih.gov, nei.nih.gov, challenge.gov, federalregister.gov and web.archive.org was refused by the
session network proxy (HTTP 403, "this session's network settings don't allow this host"), and WebFetch and
WebSearch were auto-denied (no approval surface in a scheduled run). So every line below is **UNCONFIRMED**.

The only facts available are claims already in this repo, from research dated 2026-12-09 that read a
**September 2026 copy** of the NIH page (`docs/portfolio-report.md` line 124: "Official (Sept copy)").
They are quoted here so the next run knows exactly what to check. Do not register, plan, or write the entry
off them until each row is marked CONFIRMED with a quote from the live official page.

Official page (target of verification):
https://www.nih.gov/challenges/nei-vision-precision-challenge-enabling-scalable-standardized-real-world-visual-acuity-measurement

## What the repo currently claims (all UNCONFIRMED)

| Topic | Repo claim (quoted) | Repo location | Official source to check | Status |
|---|---|---|---|---|
| Phase 1 prizes | "NEI Vision Precision pays **8 × $30,000** in Phase 1" | docs/portfolio-report.md:44 | NIH page above | UNCONFIRMED |
| Phase 2 prizes | "up to **$250,000** in Phase 2"; build plan: "Phase 2 prizes from $75K up to $250K" | portfolio-report.md:44; build-plan.md:60-61 | NIH page above | UNCONFIRMED ($75K floor appears only in build-plan.md) |
| Registration | "registration mandatory by **Jan 15**"; "NEI Vision Precision mandatory registration (5 PM ET)" | portfolio-report.md:44, :100 | NIH page above | UNCONFIRMED (year 2027 and the ET time zone both need confirming) |
| Submission window | "submissions running Mar 1–May 14" | portfolio-report.md:44 | NIH page above | UNCONFIRMED (no times or time zone known) |
| Eligibility: age | "NEI and Smart Devices require entrants 18+ at submission" | portfolio-report.md:14 | NIH page / official rules | UNCONFIRMED; whether 18+ also applies **at registration** is unknown |
| Eligibility: entity | "Cash to captain or entity" | portfolio-report.md:124 | NIH page / official rules | UNCONFIRMED (whether an LLC can enter, and any US-incorporation rule, unknown) |
| Phase 2 risk | "Clinical validation in Phase 2" | portfolio-report.md:124 | NIH page / official rules | UNCONFIRMED |
| Generative AI | none recorded for NEI. (The "generative AI banned" note in the registry is about **Smart Devices**, not NEI.) | hub/registry.yaml:64 | NIH page / official rules | UNCONFIRMED |

## Items with no information at all (UNCONFIRMED, nothing known)

- US citizenship / permanent-residency requirement.
- Individual vs team rules; team-member age rules; federal-employee or NIH-grantee exclusions.
- Registration steps and portal URL.
- Submission portal, format, page/word limits, file types, video or demo requirements, code requirements.
- Required Phase 1 deliverables.
- Judging criteria and weights.
- Total purse, payment mechanics, tax forms.
- AI / generative-AI use rules.
- IP, licensing, open-source requirements.
- Human-subjects, IRB, clinical validation or validation-data requirements; whether NEI provides any data.
- Info-session / webinar dates; Q&A deadline.
- Governing legal text (Federal Register notice or official rules document, and the authority it cites).

## Next run: verification checklist

Needs a session with WebFetch allowed, or nih.gov on the network allowlist. For each row, record the exact
URL, a verbatim quote, and flip the status to CONFIRMED or CONTRADICTED.

1. Read the NIH page; list every outbound link to official rules, FAQ, Federal Register, Challenge.gov, or a
   registration portal, and read those too.
2. Fill every row above plus every "nothing known" bullet.
3. Settle the two date questions first, since they are close: the registration deadline with its time and
   time zone, and whether registration itself requires age 18+.
4. Update hub/registry.yaml deadlines only if the confirmed dates differ (dispatcher commits).

## Your Move (Danny)

- Allow web access for these runs: approve WebFetch, or add `nih.gov` (and `ncbi.nlm.nih.gov`,
  `doi.org`) to this environment's network allowlist. Without that, no rule here can be verified.
- Registration deadline per repo research is 2027-01-15 at 17:00 ET (UNCONFIRMED). Whether you can register
  before turning 18 is UNCONFIRMED; your call once the rules are read.
