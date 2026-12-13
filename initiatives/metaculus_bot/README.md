# metaculus_bot

Forecasting bot for the Metaculus FutureEval bot tournaments (seasonal + MiniBench). Phase 1 of
`docs/build-plan.md`. Registry entry: `metaculus_bot`.

| Path | What |
|---|---|
| `bot/` | The bot itself: a standalone uv project, published to the public repo in the registry (`repo`). Its own README explains the method. |
| `monitor.py` | Runs in the triplem watcher. Pings on 2 failed forecast runs in a row, credit exhaustion, or a paused schedule. `status` prints JSON for the dispatcher and digest. |
| `publish.py` | Copies the committed `bot/` tree to the public repo as one commit. Refuses if a file names triplem or Danny or looks like a secret. |

## How it runs

The public repo's `Forecast` workflow runs every 30 minutes on GitHub Actions (free for public repos), posts
forecasts with comments by itself, and calls models only through the OpenRouter key Metaculus provides. No
Claude plan usage, no API billing, no `ANTHROPIC_API_KEY` (the bot drops it if set).

## Rules for agents working on this

- Change code in `bot/`, run `uv run ruff check . && uv run pytest -q` there, commit in triplem, then publish:
  `python -m initiatives.metaculus_bot.publish -m "<generic message>"`. Public commit messages never mention
  triplem, Danny, Notion or anything private.
- Never produce unpublished forecasts on open bot-tournament questions, and never change the bot based on how it
  forecasts open tournament questions: the rules forbid it, and `bot/` refuses such dry runs. Test on the bot
  testing area (`Bot testing area` workflow) or main-site questions.
- Never rerun or re-forecast a tournament question because a forecast looks wrong. One forecast per question.
- Never contact Metaculus, AskNews or anyone else. Credit requests and account steps are Danny's.
- The backtest spends credit (~$1.60 per question): run it only when the dispatcher's plan calls for it, from
  the public repo's `Backtest` workflow, and record the result in the registry notes.

## Status (2026-12-09)

Built and tested offline (bot: 42 tests; triplem: monitor and publish tests). Not yet live: needs Danny's bot
token and the Metaculus OpenRouter key as secrets in the public repo, the repository variable
`BOT_ENABLED=true` (the bot's on/off switch: scheduled runs are skipped without it), and the repo made public
(Your Move).
Then: run `Bot testing area` once to confirm forecasts and comments post, let `Forecast` run, and run the
community backtest. Phase 1 is done only when the backtest shows the bot beating the template.
