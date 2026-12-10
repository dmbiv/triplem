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
  lean_factory/           Justin Sun Prize: targets, screen, statement, prover, publish, verify, claim, watch
runs/                     run logs (jsonl) written by code; the dispatcher syncs them to Notion
outputs/<id>/<date>/      submission-ready files + SUBMIT.md (exact steps, link, deadline)
.github/workflows/        cron jobs
infra/                    always-on box setup (infra/lean-box: Lean toolchain, proof loop, systemd units)
```

## Scheduled dispatcher

claude.ai scheduled task **triplem dispatcher** (`trig_01RnqaQ7GRwoftCaHDwH4s3R`), a fresh session at 06:42,
12:42, 16:42 and 21:42 America/New_York, following `docs/dispatcher-prompt.md`. It stops at a guard until
Phase 0 is on `main`. Created 2026-12-09 from a Claude Code session that could not attach connectors: Danny
attaches Notion (and sets the model to Opus 5.5) in the claude.ai routines UI; until then runs record Blocked.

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
   with `CLAUDE_CODE_OAUTH_TOKEN`, and scheduled Claude tasks. No `ANTHROPIC_API_KEY` anywhere; the runner
   refuses to start if one is set.
2. The plan has a rolling 5-hour limit and a weekly limit, shared with Danny's own chats. Nothing official
   reports what is left. The ledger meters every `claude -p` call in **usage units**: the list-price-equivalent
   USD that the CLI reports (`total_cost_usd`). Nothing is billed; it is a weight that tracks plan usage far
   better than raw tokens (an Opus-max call and a Haiku call are not the same tokens). Raw tokens are logged too.
3. Week capacity (units in 100% of Danny's weekly limit) = metered units in the 7 days before a Sunday check-in
   / that check-in's percentage, averaged over the last 3 usable check-ins. This counts all of Danny's usage
   against metered runs, so it underestimates capacity: conservative on purpose. Until the first usable
   check-in, a provisional default per plan tier applies (Pro: $20/week, in `core/ledger.py`).
   `plan_usage.week_capacity_units` in hub/config.yaml overrides it if Danny sets one.
4. Budgets: triplem gets `capacity x triplem_max_share_of_week`, split by `shares`, over a rolling 7 days.
   At 80% Danny gets one ping per initiative per week; at 100% the runner refuses that initiative's jobs
   (pause and notify). Each call is capped at the remaining budget with `--max-budget-usd`.
5. On a plan rate limit the runner records an account-wide backoff until the reset time (or 30 min, doubling,
   capped at 5 h when no reset time is given) and notifies only if one of that initiative's deadlines is within 72 hours.
6. Not metered: the scheduled dispatcher session's own orchestration (a Claude session, not `claude -p`). It
   therefore sends heavy work through `python -m core.claude_runner`, which is metered.
7. The Metaculus bot runs on Metaculus's donated LLM credits, so it costs neither plan nor API.

## Run records and notifications

- `runs/<date>/<source>.jsonl` (format: runs/README.md) is the durable log: usage, runs, notices, check-ins,
  backoffs. It is committed to the repo, so state survives ephemeral GitHub Actions runners; the SQLite ledger
  is a local index rebuilt from it.
- Notices are deduped by key, held back during quiet hours (unless due within 12 h), and sent through the
  configured channel (ntfy, Pushover, or email). While the channel is TBD, or a send fails, they wait in the
  outbox; the dispatcher turns urgent ones into Your Move tasks.
- `.github/workflows/watcher.yml` (LLM-free) runs the deadline watcher three times a day and sends the weekly
  digest on Sunday evening. Human tasks in Notion are watched by the dispatcher, which has the connector.
- `.github/workflows/lean-watch.yml` (LLM-free) checks the Justin Sun Prize repo twice a day: award or
  candidate notices naming our proofs repo (urgent), someone else's Lean proof on one of our targets (marks it
  lost), competing PRs, new problems. It commits its state and run records.

## Lean factory flow (details: initiatives/lean_factory/README.md)

The dispatcher screens targets (web research, no Lean needed) and turns statements waiting for review into
Your Move fidelity tasks; Danny's tick becomes `approve` with the statement's sha256, which locks it. The box
prepares statements and runs proof search on approved targets only, then publishes each passing proof to the
public proofs repo at once (the commit is the priority claim), verifies it from a fresh clone with the prize's
audit script, and writes the claim folder in `outputs/lean_factory/`. Danny opens the claim PR.

## Safety rails for unattended runs

- Web-reading agents never hold credentials that send, spend, publish, or submit.
- Irreversible steps (submissions, outreach, payments, account creation) are never automated: they become
  Your Move cards.
- Every scheduled job has a timeout, a retry limit, and a kill switch (`status: paused` in the registry).
