# Scout: continuous discovery

Finds background money-makers every day, proves each one, and puts it in Notion (triplem > Opportunities).
Danny's only job is to set Status to **Go** or **No**. A Go becomes an initiative that the dispatcher
builds.

## What a find must have

- A payer that brings its own buyers or pays directly: a marketplace, a partner firm, or a government
  program. Nothing that depends on an audience, sales, or Danny's time each week.
- Published payment terms, and evidence that someone was actually paid.
- A **measured crowding check**: competitor or listing or claim counts, with dates. This rule exists because
  the Lean factory failed. It looked open on paper, but every target had been taken months earlier, and one
  search would have shown it.
- No competitions, prizes, scholarships, grants, Apify or paid-API marketplaces, consumer content, AI-lab
  training data, trading or betting, and nothing deceptive (full list in `prompts/scout.md`).

## How it runs

- The dispatcher runs `python -m initiatives.scout.run scan` once a day. Each scan is one metered
  researcher session (Opus 5.5, high effort) with web search, charged to the `scout` share of the plan
  budget. When that budget is used up, scans pause until usage rolls off.
- Each scan takes the least recently used **angle** from `settings.yaml`. Edit the angles to steer where
  discovery effort goes.
- Results go to `data/opportunities.yaml`: candidates, rejections with reasons (so they are never
  re-reported), and a log of scans. The dispatcher mirrors new candidates into Notion.
- Score = weighted mean of money, evidence, openness, autonomy and speed (1 to 5). Crowded finds are capped
  at 2.5, and finds with no payment evidence at 2.0. An urgent ping goes out only at a score of 3.8 or more,
  a year-one high of at least $5,000, and crowding that is not "crowded".

## Commands

```
python -m initiatives.scout.run scan [--angle N]
python -m initiatives.scout.run list [--status new]
python -m initiatives.scout.run status
python -m initiatives.scout.run pending-notion
python -m initiatives.scout.run set-notion <id> <notion page id>
python -m initiatives.scout.run decide <id> go|no|building|live|killed --via notion:<page id>
```

`scan` needs a signed-in `claude` CLI, so it runs from the dispatcher's scheduled session (where `claude -p`
works), the box, or GitHub Actions with `CLAUDE_CODE_OAUTH_TOKEN`. An interactive chat session can't run it.
