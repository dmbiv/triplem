# Kalshi bot: Dec 18 paper report (go-live decision due Dec 19)

**Verdict: it holds up. Every budget is net positive after 55 hours of paper trading, and stays positive even if
every open position expires worthless.** Go live at the default $250 if you want it; the steps are in the Notion
task "Kalshi bot: go live".

Source: `initiatives/kalshi_lip/data/live_paper.yaml`, generated 2026-12-18 11:16 UTC, strategy `cheap10`,
693 five-minute cycles. Markets were picked in advance by the live bot's own selection code, so there is no hindsight.

| Budget | Rewards | Net (unrealized losses counted) | Net per day | Worst case (all open positions go to $0) | Fills | Open positions |
|---|---|---|---|---|---|---|
| $100 | $202.75 | +$147.28 | $64 | at least +$102 | 23 | 9 |
| $250 (default) | $366.66 | +$213.71 | $93 | at least +$116 | 43 | 14 |
| $500 | $740.36 | +$465.90 | $204 | at least +$240 | 115 | 23 |
| $1,000 | $1,651.36 | +$1,314.24 | $574 | at least +$650 | 239 | 36 |

Worst case = rewards + realized P&L − budget, since the bot never ties up more than the budget in bids plus
positions.

## What changed over the last 14 hours (41 h → 55 h)

- $1,000: net +$1,131 → +$1,314, still climbing. $500: +$426 → +$466.
- $250: +$214 → +$214, flat. New rewards (+$37) were offset by marks on filled long-shot positions.
- $100: +$160 → +$147. Its $100 is tied up in filled positions, so it quotes 1 market and earns about $4/day now.

The pattern: once fills lock up the collateral, a small account stops earning until those positions settle.
Bigger budgets keep enough free capital to keep quoting. If you pick a budget other than $250, tell Claude
first so `budget_usd` in `live.yaml` gets updated.

## Limits of the paper model (one line)

Books are read every 5 minutes, our quotes are assumed to sit at the back of the queue, and only 1-2 markets
have settled so far, so the unrealized marks are still mostly unproven. Kalshi's program terms end Jan 1
unless renewed.
