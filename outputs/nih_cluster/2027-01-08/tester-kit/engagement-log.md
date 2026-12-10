# Engagement log

This is the record behind every engagement claim in the entry. The verification step checks the
Engagement section against this file, so anything not written here cannot go in the entry.

**Rules**

- Fill it in the same day you hear from someone.
- Exact words in quotes. If you are writing from memory, say so in the Source column ("chat, from notes").
- No names. Codes only (T1, T2 for testers; C1 for a clinician or dietitian). The code-to-name list stays
  off the repo.
- Descriptions only as the person approved them on the form. No other health details.
- Don't delete a row you got wrong. Strike it through (`~~like this~~`) and add a dated note.
- Delete each row marked EXAMPLE - DELETE once you add your first real row.

## 1. Outreach totals

| Invited | Said yes | Started | Gave final feedback | Dates |
|---|---|---|---|---|
| | | | | |

## 2. People

Role is one of: person with the condition, parent of a person with the condition, clinician, dietitian.
"Mention OK", "Quote OK" and "Stats OK" are their answers to permission questions 24, 25 and 27.

| Code | Description they approved | Role | Phone | Start date | Days used | Study stats pasted | Key feedback (verbatim) | Mention OK | Quote OK | Stats OK |
|---|---|---|---|---|---|---|---|---|---|---|
| T0 EXAMPLE - DELETE | adult with [condition, as they wrote it] | person with the condition | iPhone | 2026-12-14 | [number they gave] | yes | "[their exact words]" | yes | yes | yes |

## 3. Study stats, as pasted

Only for people who answered yes to question 27. Paste each block exactly as sent. Check that it says
`demo_data: false`; a block with `demo_data: true` came from the demo and doesn't count.

**T__** (received [date])

```
[paste here]
```

Summary, filled from the blocks above:

| Code | demo_data | days_since_start | checkin_days | meals_logged | median_checkin_seconds | median_meal_log_seconds | experiments_started |
|---|---|---|---|---|---|---|---|
| | | | | | | | |

## 4. All feedback

One row per comment. Number them so changes can point back to them.

| # | Code | Date | Source (day-1 form, final form, chat, text, email) | Exact words | Topic | Quote OK |
|---|---|---|---|---|---|---|
| | | | | | | |

## 5. Changes made because of feedback

| # | Feedback it answers (# from section 4) | Change | Commit or version | Date |
|---|---|---|---|---|
| X0 EXAMPLE - DELETE | [#] | [what changed in the app] | [commit hash or app version] | 2026-12-20 |

## 6. Requests not acted on

| Feedback (# from section 4) | Why not, or not yet | Date |
|---|---|---|
| | | |

## 7. Follow-up on changed versions (optional)

| Code | Date | What you showed them | What they said (exact words) |
|---|---|---|---|
| | | | |

## 8. Clinician or dietitian input (optional)

Never describe this person as an advisor, partner or reviewer unless they agree to that title in writing.

| Code | Role they approved | Date | What they said (exact words, or marked "from notes") | Mention OK | Quote OK |
|---|---|---|---|---|---|
| | | | | | |
