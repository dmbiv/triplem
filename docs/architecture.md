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
  llm.py                  the only LLM client: model/effort from config, ledger, hard caps
  ledger.py               SQLite spend ledger (tokens, dollars, initiative, role, run id)
  notify.py               urgent pings + weekly digest, honoring quiet hours
  notion_sync.py          registry -> Notion; reads Your Move status back
  deadlines.py            deadline watcher (feeds notify)
initiatives/<id>/         one package per initiative, each with run.py and README.md
outputs/<id>/<date>/      submission-ready files + SUBMIT.md (exact steps, link, deadline)
.github/workflows/        cron jobs
infra/                    always-on box setup (systemd units or docker-compose)
```

## Sources of truth

- Schedules, models, budgets, initiative definitions: the repo (`hub/`).
- Whether a human task is done: Notion (Danny ticks it there; the dispatcher reads it back).
- Money spent on APIs: `core/ledger.py`, mirrored into the weekly digest.

## Notion hub (built in Phase 0)

- **Initiatives**: id, name, rank, status, owner, next deadline, month-to-date spend vs cap, kill date.
- **Your Move**: task, who (Danny, Dad, Parent), due, exact steps, file to submit, link, status.
- **Deadlines**: date, time, what, initiative, done.
- **Runs**: timestamp, initiative, result, cost, link to commit or log.

## Budgets

1. `core/llm.py` checks the ledger before every call and refuses if the call could push an initiative or
   the monthly total past its cap in `hub/config.yaml`.
2. Anthropic Console spend limit as the backstop.
3. Claude-plan usage (scheduled sessions, sub-agents) is controlled by run limits in config, since it
   can't be read programmatically.

## Safety rails for unattended runs

- Web-reading agents never hold credentials that send, spend, publish, or submit.
- Irreversible steps (submissions, outreach, payments, account creation) are never automated: they become
  Your Move cards.
- Every scheduled job has a timeout, a retry limit, and a kill switch (`status: paused` in the registry).
