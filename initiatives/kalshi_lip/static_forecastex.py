"""Static upper bound for the cheap-side strategy on ForecastEx's Liquidity Incentive Program.

ForecastEx LIP (CFTC filing rules12092667473.pdf, program 2026-12-05 to 2027-12-31):
  - each second, each side of a market scores the eligible displayed contracts AT the best price;
  - each qualifying side is normalized to 1.0 across everyone resting there (ineligible market makers included);
  - a snapshot counts only if both sides show Target Size (mostly 200) at the best price;
  - scores accumulate across all markets and sides of a product; product pool per day =
    ceil(previous 3 days of round-turn volume / 3000); no per-participant cap; no price or spread limits.

There are no public ForecastEx order books, so this bound assumes: every market that traded that day
qualifies all day, others rest `OTHERS` contracts at the cheap side's best price, and we rest Q contracts
there at the median traded cheap price. It is a ceiling for planning, not a forecast.

Input: initiatives/scout/data/forecastex_raw.json.gz (scout miner `forecastex`).
Output: initiatives/kalshi_lip/data/static_forecastex.yaml
"""
from __future__ import annotations

import csv
import gzip
import io
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "initiatives/scout/data/forecastex_raw.json.gz"
OUT = Path(__file__).resolve().parent / "data/static_forecastex.yaml"
OTHERS = 200          # assumed eligible + ineligible contracts already at the cheap side's best price
BUDGETS = [100, 250, 500, 1000, 2500, 5000]
QTY_STEPS = [100, 200, 400, 800, 1600, 3200]


def load():
    with gzip.open(RAW, "rt", encoding="utf-8") as f:
        d = json.load(f)
    summ, prices = {}, {}
    for k, v in d["files"].items():
        t, ds = k.split(":")
        rows = list(csv.DictReader(io.StringIO(v)))
        if t == "summary":
            summ[ds] = {r["product_id"]: (r["product_name"], int(float(r["total_pairs"] or 0))) for r in rows}
        elif t == "prices":
            prices[ds] = rows
    return summ, prices


def pools(summ: dict) -> dict:
    days = sorted(summ)
    out = {}
    for i, ds in enumerate(days):
        if i < 3:
            continue
        per = {}
        for p in set().union(*(summ[days[j]] for j in (i - 1, i - 2, i - 3))):
            v = sum(summ[days[j]].get(p, ("", 0))[1] for j in (i - 1, i - 2, i - 3))
            if v > 0:
                per[p] = math.ceil(v / 3000)
        out[ds] = per
    return out


def traded_markets(rows: list) -> dict:
    ev = defaultdict(dict)
    for r in rows:
        ev[r["event_contract"]][r["subtype"]] = r
    prod = defaultdict(list)
    for ec, s in ev.items():
        if "YES" in s and "NO" in s and int(float(s["YES"]["pair_quantity"] or 0)) > 0:
            cheap = min(float(s["YES"]["end_price"] or 0), float(s["NO"]["end_price"] or 0))
            prod[ec.split("_")[0]].append(max(cheap, 0.01))
    return prod


def bound(pool_day: dict, mk: dict, budget: float) -> tuple[float, float]:
    """Greedy: spend on the products with the best marginal $/day per $ of collateral."""
    opts = []
    for p, pool in pool_day.items():
        prices = mk.get(p)
        if not prices:
            continue
        n, px = len(prices), statistics.median(prices)
        prev_q, prev_val = 0, 0.0
        for q in QTY_STEPS:
            share = q / (q + OTHERS)
            val = pool * share / 2           # the cheap side is half of each qualifying market's score
            cost = q * px * n                 # Q contracts on the cheap side of every traded market
            opts.append((p, q, (val - prev_val) / max(cost - prev_q * px * n, 1e-9), val - prev_val,
                         cost - prev_q * px * n))
            prev_q, prev_val = q, val
    spent = earned = 0.0
    taken = {}
    for p, q, _ratio, dv, dc in sorted(opts, key=lambda x: -x[2]):
        if taken.get(p, 0) != QTY_STEPS.index(q) or spent + dc > budget:
            continue
        taken[p] = QTY_STEPS.index(q) + 1
        spent += dc
        earned += dv
    return round(earned, 2), round(spent, 2)


def main() -> None:
    summ, prices = load()
    pl = pools(summ)
    days = [ds for ds in sorted(pl) if ds in prices]
    totals = {ds: sum(pl[ds].values()) for ds in sorted(pl)}
    curve = {}
    for b in BUDGETS:
        vals = [bound(pl[ds], traded_markets(prices[ds]), b)[0] for ds in days]
        curve[b] = round(statistics.mean(vals), 2) if vals else 0.0
    last = sorted(pl)[-1]
    top = sorted(pl[last].items(), key=lambda x: -x[1])[:15]
    names = {p: n for ds in summ for p, (n, _) in summ[ds].items()}
    out = {
        "generated_from": str(RAW.relative_to(ROOT)),
        "days": len(totals),
        "pool_per_day_total": {"mean": round(statistics.mean(totals.values()), 2), "min": min(totals.values()),
                               "max": max(totals.values())},
        "products_with_pool_last_day": len(pl[last]),
        "top_pools_last_day": [{"product": p, "name": names.get(p, ""), "pool_usd_day": v} for p, v in top],
        "assumptions": f"every traded market qualifies; {OTHERS} contracts already rest at the cheap best price; "
                       "no fills, no competition response; IBKR pass-through of rewards unconfirmed",
        "cheap_side_upper_bound_usd_per_day_by_budget": curve,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(yaml.safe_dump(out, sort_keys=False, width=120))
    print(yaml.safe_dump(out, sort_keys=False, width=120))


if __name__ == "__main__":
    main()
