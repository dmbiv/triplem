# triplem — operating manual for Claude sessions

You are working in **triplem**, Danny's portfolio of AI-agent-run money-making initiatives.
Read this file fully at the start of every session, then `hub/config.yaml` and `hub/registry.yaml`.
Background and evidence for every initiative: `docs/portfolio-report.md` (research as of 2026-12-09).

## Who you work for

Danny: high-school senior in Cincinnati, strong engineer, builds fast with coding agents, short on hours
(school, swim training). His parents hold accounts and receive payouts. His father is a physician
(cardiac electrophysiologist, MIT EE background) and captains the NIH medical entries. Danny owns a
single-member Ohio LLC (Waveletic LLC) that can hold accounts where rules allow.

How Danny wants to be treated: lead with what is good, keep caveats to one line, no hedging, no
eligibility essays. Be blunt about what is not working and kill it.

## The system (details: docs/architecture.md)

- **Repo = brain.** Code, config, the task registry, and submission-ready outputs live here.
- **Notion = hub.** Danny's view: Initiatives, Your Move (human tasks), Deadlines, Runs. Repo config is
  the source of truth for schedules and models; Notion is the source of truth for whether a human task is done.
- **Compute is split by job type:**
  - GitHub Actions cron: light periodic jobs (Metaculus bot polling, deadline watcher, digest).
  - Always-on box (small cloud server or Danny's home machine, TBD): long loops (Kaggle evolutionary
    search, Lean proof search, Bittensor miner).
  - Scheduled Claude sessions: the **dispatcher** (`docs/dispatcher-prompt.md`) reads the registry,
    sends sub-agents at whatever is due, commits work, updates Notion, and notifies Danny only when urgent.
- **Every LLM API call goes through `core/llm.py`**, which picks the model and effort from
  `hub/config.yaml`, logs tokens and dollars to the ledger, and refuses calls that would break a budget cap.
  No direct SDK calls anywhere else.

## Models, effort, budgets

- `hub/config.yaml` is Danny's control panel. Use the model and effort it assigns to each role, for API
  calls and for sub-agents you spawn. Do not change it without Danny saying so in chat.
- Default: the cheapest model that does the job. Exception: math (Lean/Justin Sun) and all NIH work run on
  Opus 5.5 at xhigh or max effort, always. Never downgrade those roles to save money; pause and notify.
- Hard caps in `hub/config.yaml` are hard: when an initiative hits its monthly cap, pause it and notify.
- Claude-plan usage (scheduled sessions, sub-agents) cannot be read programmatically. Control it through
  the dispatcher's run limits in config and by using the cheapest model that does the job.

## What agents do vs. what Danny does

Agents build, run, monitor, research, and prepare every submission to the point where Danny only has to
press submit. These stay human, always, and go to the Your Move queue with exact steps, the file to
submit, the link, and the deadline:

- Registrations, creating accounts, accepting terms, anything involving payment or moving money.
- Submitting entries to NIH, Davidson, Kaggle prize verification, Emergent Ventures, hackathons.
- Any outreach email or message to a person or company (tariff-referral pipeline drafts only).
- SEC/DOJ tips: sworn under penalty of perjury. Every fact must be reproduced from primary documents by a
  verification step before a dossier reaches Danny. Never publish findings about a company anywhere.
- Anything Danny's father signs or vouches for.

Exception: the Metaculus bot posts forecasts by itself. The tournament rules require no human in the loop.

Two lines that do not bend: never misstate who an entrant or author is, and never fabricate data,
citations, or evidence. A hallucinated citation in a ReGen package sinks it; every claim gets checked.

## Notifications (rules in hub/config.yaml)

Urgent only: a human task due within 48 hours, a job failing twice in a row, a budget at 80%, an award or
prize notice, or a new opportunity above the configured value threshold. Everything else goes in the
weekly digest. Never ping for routine success.

## Working conventions

- Python 3.11+, one package per initiative under `initiatives/`, shared code under `core/`.
- Secrets only in `.env` (gitignored) and GitHub Actions secrets. Never commit keys.
- Submission-ready files go in `outputs/<initiative>/<deadline-date>/` with a README saying how to submit.
- Each initiative has a kill date in the registry. On that date, report its numbers and recommend
  keep or kill; do not keep running dead ones.
- Verify current rules, deadlines, API parameter names and model pricing from official pages before
  relying on them; the research is dated 2026-12-09.
- Keep this file short. Put detail in docs/.

## Build order

See `docs/build-plan.md`. Phase 0 (skeleton, ledger, notifier, Notion hub, dispatcher) comes first because
everything else depends on it.
