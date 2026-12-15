"""Static estimate for the low-capital 'cheap' strategy from one order-book snapshot.

Reads initiatives/scout/data/kalshi_raw.json.gz (scout miner), plans a cheap-side quote for every live
liquidity program, and fills capital budgets greedily by reward per collateral dollar. It assumes books hold
still and ignores fills, so it is an upper bound; the shadow run (collect.py) measures fills and settlement.

    python -m initiatives.kalshi_lip.static_cheap
"""
from __future__ import annotations

import gzip
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

import yaml

from initiatives.kalshi_lip.sim import plan_quote

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "initiatives/scout/data/kalshi_raw.json.gz"
OUT = ROOT / "initiatives/kalshi_lip/data/static_cheap.yaml"


def ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def main() -> int:
    with gzip.open(RAW, "rt") as f:
        d = json.load(f)
    pulled = ts(d["pulled_at"])
    rows = []
    for p in d["programs"]:
        if p.get("incentive_type") != "liquidity" or p.get("paid_out"):
            continue
        st, en = ts(p["start_date"]), ts(p["end_date"])
        if not (st <= pulled < en):
            continue
        t = p["market_ticker"]
        m = d["markets"].get(t) or {}
        if m.get("status") not in (None, "active", "open"):
            continue
        ob = d["orderbooks"].get(t) or {}
        yes = sorted(((float(a), float(b)) for a, b in (ob.get("yes_dollars") or [])), reverse=True)
        no = sorted(((float(a), float(b)) for a, b in (ob.get("no_dollars") or [])), reverse=True)
        target = float(p.get("target_size_fp") or 0)
        if target <= 0:
            continue
        per_day = float(p["period_reward"]) / 10000 / max((en - st).total_seconds() / 86400, 1 / 24)
        q = plan_quote(yes, no, target, "cheap")
        if not q or q.share <= 0:
            continue
        rows.append({"ticker": t, "series": p["series_ticker"], "pool_per_day": round(per_day, 2),
                     "share": round(q.share, 3), "usd_day": round(q.share * per_day, 2),
                     "collateral": round(target * ((q.yes_price or 0) + (q.no_price or 0)), 2), "quote": q.how,
                     "volume_24h": float(m.get("volume_24h_fp") or m.get("volume_24h") or 0)})
    rows.sort(key=lambda r: -r["usd_day"] / max(r["collateral"], 0.01))
    budgets = {}
    for budget in (100, 250, 500, 1000, 2500, 5000, 10000):
        cap = usd = 0.0
        n = 0
        for r in rows:
            if cap + r["collateral"] > budget:
                continue
            cap += r["collateral"]
            usd += r["usd_day"]
            n += 1
        budgets[budget] = {"markets": n, "collateral": round(cap, 2), "usd_per_day_if_books_hold": round(usd, 2)}
    by_series = Counter()
    for r in rows:
        by_series[r["series"]] += r["usd_day"]
    doc = {"snapshot": d["pulled_at"], "programs_with_a_scoring_cheap_quote": len(rows),
           "usd_per_day_all": round(sum(r["usd_day"] for r in rows), 2),
           "collateral_all": round(sum(r["collateral"] for r in rows), 2),
           "zero_volume_usd_per_day": round(sum(r["usd_day"] for r in rows if r["volume_24h"] == 0), 2),
           "budgets": budgets, "top_series": [[s, round(v, 2)] for s, v in by_series.most_common(15)],
           "caveat": ("upper bound: books assumed to hold still, no fills or settlement losses; "
                      "the shadow run measures those"),
           "best": rows[:25]}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(yaml.safe_dump(doc, sort_keys=False, width=140))
    print(yaml.safe_dump({k: v for k, v in doc.items() if k != "best"}, sort_keys=False, width=140))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
