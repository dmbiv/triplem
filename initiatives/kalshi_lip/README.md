# Kalshi liquidity rewards: shadow run

Kalshi pays a fixed pool per market to whoever keeps the best two-sided quote of Target Size on the book
(Liquidity Incentive Program; $102K/day across 5,526 markets on 2026-12-14). Danny said Go on 2026-12-14 but
live trading waits until other initiatives have produced capital. Until then this is a **read-only
simulation on real public data**: no account, no orders, no LLM.

Every 30 minutes (`.github/workflows/kalshi-sim.yml`), `collect.py`:

1. fills the quotes we "posted" last run against the real trade prints since then (we queue behind all
   existing size at our price; a print through our price fills us first),
2. credits the reward our quotes would have earned (Kalshi's formula, book held constant between snapshots,
   scaled down for fills),
3. settles positions at the real results,
4. reads fresh books for the 2,000 largest pools and posts new hypothetical quotes.

Two strategies run side by side:

- `fair`: never bids through the book's midpoint (one tick of edge), improves the best bid by a tick when that
  keeps the edge, otherwise joins it; skips one-sided books.
- `wide`: the same, plus fills empty sides at 1c. Kalshi's formula has no spread limit, so those pay too;
  expect Kalshi to close that if it gets farmed.

`data/summary.yaml` reports rewards, realized and mark-to-market P&L, capital in use, net per day, and an
estimate by capital budget ($2.5K to $100K). The budget figures rank series after the fact, so they are
optimistic; a live run would pick markets in advance.

Limits of the model: books are seen every 30 minutes, not every second; queue position is unknown (we assume
the back); ticks are treated as 1c (deci-cent markets get conservative scores); fills ignore that our resting
size would itself change what traders do.

Going live later needs: an adult's Kalshi account, funding, an API key, and Danny's OK for the bot to place
and cancel orders on its own. Never trade on non-public information.

## The bot (`live.py`, `.github/workflows/kalshi-live.yml`)

Danny approved building it on 2026-12-15. It runs now in **paper mode**: every 5 minutes it ranks markets from
public books, picks them in advance by estimated reward per collateral dollar within each budget in
`live.yaml` (`paper_budgets`), and simulates exactly those quotes against real trades and results. That removes
the hindsight in the shadow run's budget curves. Results: `data/live_paper.yaml`.

Live trading needs all three, and only Danny sets them:

1. GitHub secrets `KALSHI_API_KEY_ID` and `KALSHI_PRIVATE_KEY` (an API key from the adult account holder's
   Kalshi account, funded with the budget in `live.yaml`),
2. the repository variable `KALSHI_LIVE` = `true`,
3. `enabled: true` in `live.yaml`.

Live behaviour: post-only bids only (never takes liquidity), every order expires by itself after
`order_life_minutes` (dead-man switch), a side stops once its position reaches `max_fill_multiple` x Target Size,
everything is cancelled and paused until midnight ET when account value falls `max_daily_loss_usd` in a day, and
the first orders of each run are checked against what the exchange shows (a mismatch stops the bot for good).
The bot only manages orders whose client_order_id starts with `tmlip`; anything placed by hand is never touched.
Account figures go to Danny's phone (ntfy) and the private Actions cache, never to the repo or the public logs.

Stop it: set `enabled: false` in `live.yaml` and push (takes effect within one cycle), or set `KALSHI_LIVE` to
anything but `true` (next hourly run). Agents never change `live.yaml`, the secrets or the variable without Danny
saying so in chat.

Not handled by the bot: moving money between Kalshi's exchange shards (fund the shard of the markets it quotes,
or turn on Kalshi's auto-rebalancing), deposits and withdrawals.
