# forecast-bot

An automated forecaster for the [Metaculus](https://www.metaculus.com) FutureEval bot tournaments (the seasonal
bot tournament and MiniBench). It runs on GitHub Actions every 30 minutes, forecasts each new tournament question
once, and posts a comment with its research and reasoning alongside every forecast. No human is in the loop.

Built on Metaculus' [forecasting-tools](https://github.com/Metaculus/forecasting-tools) (MIT), extending its
Fall 2026 template bot.

## How it forecasts

1. **Research, from several sources at once.** AskNews news search (latest 48 hours plus the recent archive) and
   a search-enabled model (OpenRouter's `:online` web search) that writes a dated, sourced brief: current status
   against the resolution criteria, scheduled events before resolution, base rates, prediction-market prices and
   ambiguities. Sources fail independently; if every source fails, the question is retried on the next run
   rather than forecast blind.
2. **Five independent forecasts** from the same brief. Each prompt gives the question's timeline, asks the model
   to read the resolution criteria literally, start from a reference class, weigh the evidence by strength and
   recency, and stay calibrated under a log score.
3. **Median aggregation:** the median probability (binary), the per-option median renormalised to 1 (multiple
   choice), the median CDF (numeric, discrete and date).
4. **Checks per question type before anything is posted.** The question must still be open; binary forecasts
   are kept inside [1%, 99%]; multiple-choice options must match the question's options exactly, sum to 1 and
   each get at least 1%; numeric and date forecasts must produce a valid, monotone 201-point CDF that respects
   closed bounds. A forecast that fails is not posted. Adjustments (clamping, renormalising, wide disagreement
   between the five forecasts) are listed in the posted comment.

What changes from the upstream template: multi-source research instead of one source, the prompts above,
median instead of mean for multiple choice, the pre-post checks, retried comment posts (so a forecast is never
left without its comment), automatic discovery of new tournament seasons, and an OpenRouter credit guard.

## Tournament rules it follows

- Forecasts and comments are posted by the bot alone.
- One forecast per question: questions the account has already forecast are skipped.
- Every forecast is posted with a comment.
- Unpublished ("dry run") forecasts on bot-tournament questions are refused in code, because the rules forbid
  previewing a bot's forecasts on open tournament questions. Testing uses the bot testing area or main-site
  questions.

## Setup

1. Fork or copy this repository.
2. Add repository secrets (Settings > Secrets and variables > Actions):
   - `METACULUS_TOKEN`: the bot account's API token.
   - `OPENROUTER_API_KEY`: the OpenRouter key Metaculus provides to tournament bots.
   - `ASKNEWS_CLIENT_ID`, `ASKNEWS_SECRET` (optional): AskNews credentials. Without them the bot researches with
     the web-search model only.
3. Add the repository variable `BOT_ENABLED` = `true` (same settings page, Variables tab). `Forecast` then runs
   every 30 minutes; set it to anything else to pause the bot. Run `Bot testing area` once by hand to see
   forecasts and comments posted end to end on unscored questions.

Optional repository variables: `FORECAST_SAMPLES`, `FORECAST_EFFORT`, `MIN_CREDIT_USD` (see below).

### Workflows

| Workflow | When | What |
|---|---|---|
| Forecast | every 30 min | checks credit, then forecasts every open question in the live bot tournaments |
| Bot testing area | manual | posts on the unscored bot testing area |
| Backtest | manual | compares this bot with the upstream template (spends credit) |
| CI | push | lint and tests (no network) |
| Keep schedule alive | weekly | commits a heartbeat after 30 quiet days, so GitHub never pauses the schedule (it does after 60) |

## Running locally

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
cp .env.template .env   # then fill in the keys
uv run python main.py --mode test_questions            # dry run on main-site example questions
uv run python main.py --mode testing_area --publish    # post on the bot testing area
uv run python main.py --mode tournament                # what the scheduled workflow runs
uv run pytest -q                                       # offline tests
```

`main.py` exits with 0 on success (including nothing to forecast), 1 when every attempted question failed,
2 on bad configuration and 3 when the OpenRouter key has less credit left than `MIN_CREDIT_USD`.

## Configuration

All settings are environment variables; defaults are what the tournament runs use.

| Variable | Default | Meaning |
|---|---|---|
| `FORECAST_MODEL` | `openrouter/anthropic/claude-opus-5.5` | model for the forecasts |
| `FORECAST_EFFORT` | `high` | reasoning effort: `low`, `medium`, `high`, `xhigh`, `max` or `none` |
| `RESEARCH_MODEL` | same as `FORECAST_MODEL` | web research model (`:online` is added) |
| `RESEARCH_EFFORT` | `high` | |
| `PARSER_MODEL` | `openrouter/anthropic/claude-haiku-5.5` | turns free-text answers into structured forecasts |
| `PARSER_EFFORT` | `low` | |
| `FORECAST_SAMPLES` | `5` | independent forecasts per question |
| `PARALLEL_QUESTIONS` | `4` | questions forecast at the same time |
| `RESEARCH_SOURCES` | `asknews,web` | research sources to use |
| `BINARY_FLOOR`, `MC_FLOOR` | `0.01` | minimum probability per outcome |
| `MIN_CREDIT_USD` | `2` | skip a run when the OpenRouter key has less than this left |
| `TOURNAMENTS` | auto | comma-separated tournament slugs; by default the live bot seasons plus MiniBench |

## Backtesting

`backtest.py` runs this bot and the unmodified template on the same questions with the same forecasting model,
and reports the mean score difference with a 95% bootstrap interval.

- `--source community` (default): open main-site binary questions, scored by expected baseline score against
  the community prediction (the proxy forecasting-tools' Benchmarker uses).
- `--source resolved`: main-site questions opened after `--opened-after` (set it past the model's training
  cutoff) that have since resolved. Both bots forecast as of each question's open date, with news from before
  that date only. The Metaculus API shows resolutions only to accounts with benchmarking access.

Bot-tournament questions are always excluded. A run costs roughly $1.60 per question at five samples, so it
needs `--yes`.

```bash
uv run python backtest.py --source community --questions 30 --yes
```

## Costs

Each question takes one research call and five high-effort forecasts on the forecasting model, plus cheap
parsing calls: roughly $0.50 to $1 per question with the defaults. The credit check stops runs before the key
runs dry; lower `FORECAST_SAMPLES` or `FORECAST_EFFORT` to stretch credit.

## License

MIT. See [LICENSE](LICENSE). Built on [forecasting-tools](https://github.com/Metaculus/forecasting-tools),
also MIT-licensed.
