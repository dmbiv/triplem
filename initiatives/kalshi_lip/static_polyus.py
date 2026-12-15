"""Static estimate of the 'cheap side' strategy on Polymarket US (non-sports programs) from one snapshot.

Reads initiatives/scout/data/polyus_raw.json.gz (miners/polymarket_us.py): the public rewards schedule and
public order books. Polymarket US scores every resting order as discount^(ticks from best) x size, counts only
the first Target Size contracts on each side, and splits each program's pool pro-rata by score. Programs with a
Max Spread pay nothing for a market unless both sides reach Target Size with size-adjusted prices within the
Max Spread of their midpoint. Upper bound: books held still, no fills, pool treated as one pool per program
period (the schedule's "per event" pools would multiply this by the number of events).

    python -m initiatives.kalshi_lip.static_polyus
"""
from __future__ import annotations

import gzip
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "initiatives/scout/data/polyus_raw.json.gz"
OUT = ROOT / "initiatives/kalshi_lip/data/static_polyus.yaml"
CHEAP = 0.05


def levels(book: dict | None, side: str) -> list[tuple[float, float]]:
    out = []
    for x in (book or {}).get(side) or []:
        try:
            out.append((float(x["px"]["value"]), float(x["qty"])))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def side_score(lv: list[tuple[float, float]], target: float, d: float, tick: float, ours_first: bool = False):
    """Total score within the first `target` contracts, and our part if our order is lv[0] (ours_first)."""
    if not lv:
        return 0.0, 0.0, None
    best = lv[0][0]
    cum = total = ours = 0.0
    adj = None
    for i, (p, q) in enumerate(lv):
        if cum >= target - 1e-9:
            break
        take = min(q, target - cum)
        cum += take
        w = d ** round(abs(best - p) / tick)
        total += take * w
        if ours_first and i == 0:
            ours += take * w
        if cum >= target - 1e-9 and adj is None:
            adj = p  # size-adjusted price: where the walk reaches Target Size
    return total, ours, adj


def market(book: dict, target: float, d: float, ms: float | None, tick: float, quote: bool):
    bids = sorted(levels(book, "bids"), key=lambda x: -x[0])
    offers = sorted(levels(book, "offers"), key=lambda x: x[0])
    col = 0.0
    if quote:
        bb = bids[0][0] if bids else None
        bo = offers[0][0] if offers else None
        if bb is not None and bb <= CHEAP and (bo is None or bb + tick < bo - 1e-9):
            bids = [(round(bb + tick, 4), target)] + bids
            col = target * (bb + tick)
            mine = "bids"
        elif bo is not None and bo >= 1 - CHEAP and (bb is None or bo - tick > bb + 1e-9):
            offers = [(round(bo - tick, 4), target)] + offers
            col = target * (1 - (bo - tick))
            mine = "offers"
        else:
            mine = None
    else:
        mine = None
    tb, ob, ab = side_score(bids, target, d, tick, mine == "bids")
    to, oo, ao = side_score(offers, target, d, tick, mine == "offers")
    if ms is not None:
        if ab is None or ao is None:
            return 0.0, 0.0, col, mine  # a side short of Target Size: nobody is paid for this market
        mid = (ab + ao) / 2
        if mid - ab > ms + 1e-9 or ao - mid > ms + 1e-9:
            return 0.0, 0.0, col, mine
    return tb + to, ob + oo, col, mine


def main() -> int:
    with gzip.open(RAW, "rt") as f:
        raw = json.load(f)
    progs, books, mk = raw.get("programs") or [], raw.get("books") or {}, raw.get("markets") or {}
    rows = []
    for p in progs:
        if p.get("category") == "SPR" or p.get("period") in ("live", "day_of"):
            continue
        target, d = float(p.get("targetSize") or 0), float(p.get("discountFactor") or 0.5)
        ms = float(p["maxSpread"]) if p.get("maxSpread") not in (None, "", 0) else None
        pool = float(p.get("rewardPool") or 0)
        if target <= 0 or pool <= 0:
            continue
        base_total = with_total = ours = col = 0.0
        n_books = n_ours = 0
        for sym in p.get("symbols") or []:
            b = books.get(sym.get("slug"))
            if not b:
                continue
            n_books += 1
            tick = float((mk.get(sym["slug"]) or {}).get("orderPriceMinTickSize") or 0.001)
            t0, _, _, _ = market(b, target, d, ms, tick, quote=False)
            t1, o1, c1, mine = market(b, target, d, ms, tick, quote=True)
            base_total += t0
            with_total += t1
            if mine and o1 > 0:
                ours += o1
                col += c1
                n_ours += 1
            elif mine:
                with_total -= 0  # our order sat in an excluded market: no score, collateral not counted
        if ours <= 0:
            continue
        share = ours / with_total if with_total else 0.0
        rows.append({"program": p.get("programId"), "period": p.get("period"), "pool": pool, "max_spread": ms,
                     "target": target, "markets": len(p.get("symbols") or []), "with_books": n_books,
                     "quoted": n_ours, "share": round(share, 3), "usd_per_period": round(share * pool, 2),
                     "collateral": round(col, 2)})
    rows.sort(key=lambda r: -r["usd_per_period"] / max(r["collateral"], 1.0))
    budgets = {}
    for budget in (250, 500, 1000, 2500, 5000, 10000):
        cap = usd = 0.0
        for r in rows:
            if cap + r["collateral"] <= budget:
                cap += r["collateral"]
                usd += r["usd_per_period"]
        budgets[budget] = {"collateral": round(cap, 2), "usd_per_period": round(usd, 2)}
    doc = {"snapshot": raw.get("pulled_at"), "programs_scored": len(rows),
           "usd_per_period_all": round(sum(r["usd_per_period"] for r in rows), 2),
           "collateral_all": round(sum(r["collateral"] for r in rows), 2), "budgets": budgets,
           "caveat": ("upper bound per program period; most non-sports pools are 'daily (per event)', so a day can "
                      "hold several periods; books held still, no fills, no competition response"),
           "programs": rows}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(yaml.safe_dump(doc, sort_keys=False, width=140))
    print(yaml.safe_dump({k: v for k, v in doc.items() if k != "programs"}, sort_keys=False, width=140))
    for r in rows[:20]:
        print(r)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
