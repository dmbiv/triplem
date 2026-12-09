# Architecture

```
             ┌──────────── Notion hub (Danny's phone) ──────────┐
             │  Initiatives · Your Move · Deadlines · Runs       │
             └───────▲──────────────────────────▲───────────────┘
                     │ sync                     │ urgent pings only
   ┌─────────────────┴──────────┐    ┌──────────┴──────────────────┐
   │ Scheduled Claude sessions  │    │ GitHub repo dmbiv/triplem   │
   │ dispatcher, every few hrs  │───▶│ code · hub/ config · outputs│
   └────────────────────────────┘    └──────────┬──────────────────┘
                  ┌─────────────────────────────┼───────────────────┐
                  ▼                             ▼                   ▼
        GitHub Actions cron           Always-on box               Human gates
        (Metaculus bot, deadline      (Kaggle search, Lean        (Your Move queue)
         watcher, weekly digest)       prover, Bittensor miner)
```

## Repo layout (target)

```
CLAUDE.md                 operating manual (read every session)
hub/config.yaml           Danny's control panel: models, effort, budgets, notifications
hub/registry.yaml         initiatives, schedules, deadlines, human tasks
docs/                     architecture, build plan, dispatcher prompt, research report
core/
  claude_runner.py        the only way code calls Claude: `claude -p` on the plan, model/effort from config
  ledger.py               SQLite token ledger (tokens, initiative, role, run id) + weekly calibration
  notify.py               urgent pings + weekly digest, honoring quiet hours
  deadlines.py            deadline watcher (feeds notify)
initiatives/<id>/         one package per initiative, each with run.py and README.md
runs/                     run logs (jsonl) written by code; the dispatcher syncs them to Notion
outputs/<id>/<date>/      submission-ready files + SUBMIT.md (exact steps, link, deadline)
.github/workflows/        cron jobs
infra/                    always-on box setup (systemd units or docker-compose)
```

## Sources of truth

- Schedules, models, budgets, initiative definitions: the repo (`hub/`).
- Whether a human task is done: Notion (Danny ticks it there; the dispatcher reads it back).
- Plan usage: `core/ledger.py` token counts, calibrated against Danny's weekly /usage reading.

## Notion hub (built 2026-12-09; IDs in hub/notion.yaml)

- **triplem** project page in Danny's Long-Term Projects, holding:
  - **Your Move**: a filtered view of Danny's main Tasks database (Project = triplem, not Done). Tasks live
    there so his existing daily planner schedules them.
  - **Initiatives**: rank, status, owner, next deadline, payout, plan share, models, kill date.
  - **Deadlines**: date, what, kind, initiative, done.
  - **Runs**: when, initiative, result, model, tokens, summary, commit.
  - **Usage check-ins**: Danny's weekly /usage reading, which sets next week's plan budgets.
- Only Claude sessions (dispatcher, builders) write to Notion, via the Notion connector. Code running on
  GitHub Actions or the always-on box writes `runs/*.jsonl` in the repo; the dispatcher syncs those.

## Budgets (Claude plan, not API)

1. Everything runs on Danny's subscription: `claude -p` on the always-on box, the Claude Code GitHub Action
   with `CLAUDE_CODE_OAUTH_TOKEN`, and scheduled Claude tasks. No `ANTHROPIC_API_KEY` anywhere.
2. The plan has a rolling 5-hour limit and a weekly limit, shared with Danny's own chats. Nothing official
   reports what is left, so `core/ledger.py` counts tokens per initiative from `claude -p` JSON output and
   converts Danny's Sunday /usage reading into next week's token budgets (`plan_usage` in config).
3. On a budget hit: pause and notify. On a rate limit: back off until reset, and notify only if a deadline
   within 72 hours is at risk. Premium initiatives get usage first when it is tight.
4. The Metaculus bot runs on Metaculus's donated LLM credits, so it costs neither plan nor API.

## Safety rails for unattended runs

- Web-reading agents never hold credentials that send, spend, publish, or submit.
- Irreversible steps (submissions, outreach, payments, account creation) are never automated: they become
  Your Move cards.
- Every scheduled job has a timeout, a retry limit, and a kill switch (`status: paused` in the registry).
