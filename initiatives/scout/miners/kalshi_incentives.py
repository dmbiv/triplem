"""Kalshi maker incentives: how much Kalshi pays for resting liquidity, and how contested each pool is.

LLM-free and read-only. Uses only Kalshi's public, unauthenticated Trade API market-data endpoints
(incentive programs, DLP programs, markets, series, order books). No account, no orders.

Mine (GitHub Actions, where the host is reachable):
    python -m initiatives.scout.miners.kalshi_incentives            # full pull -> data/kalshi_raw.json.gz
    python -m initiatives.scout.miners.kalshi_incentives --probe     # a few raw objects only

Analyse (anywhere, no network):
    python -m initiatives.scout.miners.kalshi_incentives --summarize # -> data/kalshi_incentives.yaml

Field names and units in the incentive objects are not fully documented, so the pull stores raw JSON
and the summary step reads it with tolerant key lookups; check `sample_programs` in the YAML first.
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
RAW = DATA / "kalshi_raw.json.gz"
OUT = DATA / "kalshi_incentives.yaml"
PROBE = DATA / "kalshi_probe.json"
BASES = ["https://external-api.kalshi.com/trade-api/v2", "https://api.elections.kalshi.com/trade-api/v2"]
UA = "triplem-scout/1.0 (market-structure research; read-only public endpoints)"
DELAY = 0.16  # about 6 requests a second, well under the public limits
RESNAP_MIN = 0  # set by --resnap: minutes to wait before re-reading thin books


def _target_of(progs, ticker):
    for p in progs:
        if p.get("market_ticker") == ticker:
            return num(p.get("target_size_fp") or p.get("target_size")) or 0
    return 0


def _thin(book, target):
    """True if either side has less than Target Size resting in total (snapshots would be excluded)."""
    if not target:
        return False
    y = sum(q for _, q in levels(book.get("yes_dollars") or book.get("yes")))
    n = sum(q for _, q in levels(book.get("no_dollars") or book.get("no")))
    return min(y, n) < target


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def get(path: str, params: dict | None = None, tries: int = 5):
    q = ("?" + urllib.parse.urlencode({k: v for k, v in (params or {}).items() if v is not None})) if params else ""
    last = None
    for base in BASES:
        for i in range(tries):
            try:
                req = urllib.request.Request(base + path + q, headers={"User-Agent": UA, "Accept": "application/json"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    time.sleep(DELAY)
                    return json.loads(r.read().decode())
            except urllib.error.HTTPError as e:
                last = f"{e.code} {path}"
                if e.code in (429, 500, 502, 503, 504):
                    time.sleep(2 * (i + 1))
                    continue
                if e.code == 404:
                    return None
                break
            except Exception as e:  # network hiccup
                last = f"{type(e).__name__} {path}"
                time.sleep(2 * (i + 1))
    log("GET failed:", last)
    return None


def paged(path: str, key: str, params: dict | None = None, limit: int = 1000, cap: int = 200000):
    out, cursor = [], None
    while True:
        p = dict(params or {}, limit=limit, cursor=cursor)
        d = get(path, p)
        if not d:
            break
        items = d.get(key) or []
        out.extend(items)
        cursor = d.get("cursor") or d.get("next_cursor")
        if not cursor or not items or len(out) >= cap:
            break
    return out


def pull(probe: bool = False):
    started = datetime.now(timezone.utc).isoformat()
    programs = {}
    for status in ("active", "upcoming", None):
        rows = paged("/incentive_programs", "incentive_programs", {"status": status}, limit=10000)
        log(f"incentive_programs status={status}: {len(rows)}")
        for r in rows:
            programs[r.get("id") or json.dumps(r, sort_keys=True)[:200]] = r
        if rows:
            break  # the first filter that works is enough; 'None' = unfiltered fallback
    progs = list(programs.values())
    dlp = get("/dlp_programs") or {}
    if probe:
        PROBE.write_text(json.dumps({"programs": progs[:5], "n_programs": len(progs), "dlp": dlp}, indent=1)[:200000])
        log("probe written", PROBE)
        return
    tickers = sorted({p.get("market_ticker") for p in progs if p.get("market_ticker")})
    log("markets with programs:", len(tickers))
    markets = {}
    for i in range(0, len(tickers), 100):
        chunk = tickers[i:i + 100]
        d = get("/markets", {"tickers": ",".join(chunk), "limit": 1000}) or {}
        for m in d.get("markets") or []:
            markets[m.get("ticker")] = m
    log("market objects:", len(markets))
    books = {}
    for n, t in enumerate(tickers):
        d = get(f"/markets/{urllib.parse.quote(t)}/orderbook", {"depth": 12})
        if d:
            books[t] = d.get("orderbook_fp") or d.get("orderbook") or d
        if n % 200 == 0:
            log(f"books {n}/{len(tickers)}")
    series = paged("/series", "series", {}, limit=1000)
    log("series:", len(series))
    resnap = {}
    if RESNAP_MIN > 0:
        cands = [t for t in tickers if t in books and _thin(books[t], _target_of(progs, t))][:400]
        log(f"resnap: waiting {RESNAP_MIN} min, then re-reading {len(cands)} thin books")
        time.sleep(RESNAP_MIN * 60)
        for t in cands:
            d = get(f"/markets/{urllib.parse.quote(t)}/orderbook", {"depth": 12})
            if d:
                resnap[t] = d.get("orderbook_fp") or d.get("orderbook") or d
    raw = {"pulled_at": started, "resnap": resnap, "resnap_minutes": RESNAP_MIN, "finished_at": datetime.now(timezone.utc).isoformat(), "programs": progs,
           "dlp_programs": dlp, "markets": markets, "orderbooks": books,
           "series": [{k: s.get(k) for k in ("ticker", "title", "category", "tags", "frequency")} for s in series]}
    with gzip.open(RAW, "wt") as f:
        json.dump(raw, f)
    log("raw written", RAW, f"{RAW.stat().st_size/1e6:.1f} MB")


# ---------- analysis (no network) ----------

def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def first(d: dict, keys, default=None):
    for k in keys:
        if k in d and d[k] not in (None, ""):
            return k, d[k]
    return None, default


def dollars(key: str | None, val):
    """Kalshi money fields: '_dollars' strings are dollars; '_centi_cents' ints are 1/10000 $; plain ints are cents."""
    v = num(val)
    if v is None or key is None:
        return None
    if "dollar" in key:
        return v
    if "centi" in key:
        return v / 10000
    return v / 100


def levels(side):
    out = []
    for lv in side or []:
        try:
            p, q = lv[0], lv[1]
            p = num(p)
            q = num(q)
            if p is None or q is None:
                continue
            if p > 1.0:  # cents
                p = p / 100
            out.append((p, q))
        except (IndexError, TypeError):
            continue
    return sorted(out, key=lambda x: -x[0])


TICK = 0.01


def plan_side(lv, other_best, target):
    """Cheapest way to own one side's Target Size under Kalshi LIP scoring.

    Kalshi scores, per one-second snapshot and per side, only the first Target Size contracts walking down
    from the best bid (orders at or above the Reference Price count 1.0x; lower ones are discounted per tick).
    So a maker who posts Target Size one tick better than everyone owns 100% of that side; joining a level
    that already holds Target Size scores roughly nothing (queue priority). Returns (price, share, how).
    """
    cap = round(1 - (other_best or 0) - TICK, 2)  # highest bid that does not cross the other side
    if not lv:
        return TICK, 1.0, "fill empty side"
    best, at_best = lv[0]
    if best + TICK <= cap + 1e-9:
        return round(best + TICK, 2), 1.0, "improve one tick"
    return best, max(0.0, min(1.0, (target - at_best) / target)), "join best"


def analyse_program(p, m, book, cat):
    reward = num(p.get("period_reward"))
    reward = reward / 10000 if reward is not None else None  # centi-cents (1,000,000 = $100, per the help example)
    st = datetime.fromisoformat(str(p.get("start_date")).replace("Z", "+00:00"))
    en = datetime.fromisoformat(str(p.get("end_date")).replace("Z", "+00:00"))
    days = max((en - st).total_seconds() / 86400, 1 / 24)
    target = num(p.get("target_size_fp") or p.get("target_size")) or 0
    yes = levels((book or {}).get("yes_dollars") or (book or {}).get("yes"))
    no = levels((book or {}).get("no_dollars") or (book or {}).get("no"))
    by = yes[0][0] if yes else None
    bn = no[0][0] if no else None
    ydepth, ndepth = sum(q for _, q in yes), sum(q for _, q in no)
    py, sy, hy = plan_side(yes, bn, target)
    pn, sn, hn = plan_side(no, py, target)  # our NO bid must not cross our own YES bid
    share = (sy + sn) / 2
    per_day = reward / days if reward else 0
    capital = target * (py + pn)
    return {
        "ticker": p.get("market_ticker"), "series": p.get("series_ticker"), "category": cat,
        "title": ((m or {}).get("title") or "")[:90], "kind": p.get("incentive_description"),
        "reward_per_day": round(per_day, 2), "period_days": round(days, 2), "ends": p.get("end_date"),
        "target_size": target, "discount_bps": num(p.get("discount_factor_bps")),
        "best_yes_bid": by, "best_no_bid": bn,
        "spread": round(1 - (by or 0) - (bn or 0), 2) if (by is not None and bn is not None) else None,
        "yes_depth": ydepth, "no_depth": ndepth,
        "qualifies_now": min(ydepth, ndepth) >= target,
        "plan": f"YES {hy} @{py:.2f}; NO {hn} @{pn:.2f}",
        "our_share": round(share, 3), "our_usd_day": round(share * per_day, 2),
        "capital": round(capital, 2),
        "return_per_day": round(share * per_day / capital, 4) if capital else None,
        "volume_24h": num((m or {}).get("volume_24h_fp")), "open_interest": num((m or {}).get("open_interest_fp")),
    }


def summarize():
    import yaml
    raw = json.load(gzip.open(RAW, "rt"))
    progs, markets, books = raw["programs"], raw["markets"], raw["orderbooks"]
    resnap = raw.get("resnap") or {}
    cat_of = {s["ticker"]: (s.get("category") or "?") for s in raw.get("series") or []}
    now = datetime.now(timezone.utc)
    rows, kinds = [], Counter()
    for p in progs:
        kinds[(p.get("incentive_type"), p.get("incentive_description"))] += 1
        if p.get("incentive_type") != "liquidity" or p.get("paid_out"):
            continue
        try:
            if datetime.fromisoformat(str(p.get("end_date")).replace("Z", "+00:00")) < now.replace(year=2000):
                continue
        except ValueError:
            continue
        t = p.get("market_ticker")
        ser = p.get("series_ticker") or (t or "").split("-")[0]
        r = analyse_program(p, markets.get(t), books.get(t), cat_of.get(ser, "?"))
        if t in resnap:
            r2 = analyse_program(p, markets.get(t), resnap[t], r["category"])
            r["still_thin_after_resnap"] = not r2["qualifies_now"]
            r["our_usd_day_after_resnap"] = r2["our_usd_day"]
        rows.append(r)
    total = sum(r["reward_per_day"] for r in rows)
    by_cat = defaultdict(lambda: {"programs": 0, "usd_per_day": 0.0, "unqualified_usd_per_day": 0.0})
    for r in rows:
        c = by_cat[r["category"]]
        c["programs"] += 1
        c["usd_per_day"] += r["reward_per_day"]
        if not r["qualifies_now"]:
            c["unqualified_usd_per_day"] += r["reward_per_day"]
    rows.sort(key=lambda r: -(r["our_usd_day"] or 0))
    def bucket(lo, hi):
        sel = [r for r in rows if r["return_per_day"] is not None and lo <= r["return_per_day"] < hi]
        return {"programs": len(sel), "our_usd_day": round(sum(r["our_usd_day"] for r in sel), 2),
                "capital": round(sum(r["capital"] for r in sel), 2)}
    hows = Counter(r["plan"].split(" @")[0].replace("YES ", "") for r in rows)
    res = [r for r in rows if "still_thin_after_resnap" in r]
    summary = {
        "pulled_at": raw.get("pulled_at"),
        "programs_seen": len(progs), "programs_by_kind": {f"{a}/{b}": n for (a, b), n in kinds.most_common()},
        "live_liquidity_programs": len(rows),
        "reward_unit_note": "period_reward is centi-cents (1,000,000 = $100), matching Kalshi's $100 help example",
        "liquidity_rewards_usd_per_day": round(total, 2),
        "liquidity_rewards_usd_per_year_at_this_rate": round(total * 365),
        "programs_not_qualifying_now": sum(1 for r in rows if not r["qualifies_now"]),
        "usd_per_day_in_programs_not_qualifying_now": round(sum(r["reward_per_day"] for r in rows if not r["qualifies_now"]), 2),
        "by_category": {k: {kk: (round(vv, 2) if isinstance(vv, float) else vv) for kk, vv in v.items()}
                        for k, v in sorted(by_cat.items(), key=lambda kv: -kv[1]["usd_per_day"])},
        "static_plan_note": ("Our plan per side: fill an empty side at 1c, else improve the best bid by one tick "
                             "if that does not cross, else join. Static: assumes nobody reacts. Upper bound."),
        "static_plan_usd_per_day_all": round(sum(r["our_usd_day"] for r in rows), 2),
        "static_plan_capital_all": round(sum(r["capital"] for r in rows), 2),
        "return_buckets": {"<0.5%/day": bucket(0, 0.005), "0.5-2%/day": bucket(0.005, 0.02),
                           "2-10%/day": bucket(0.02, 0.10), ">=10%/day": bucket(0.10, 1e9)},
        "plan_mix_yes_side": dict(hows),
        "resnap_minutes": raw.get("resnap_minutes"), "resnap_checked": len(res),
        "resnap_still_thin": sum(1 for r in res if r["still_thin_after_resnap"]),
        "sample_programs": progs[:2],
        "top_by_our_usd_day": rows[:80],
    }
    OUT.write_text(yaml.safe_dump(summary, sort_keys=False, allow_unicode=True, width=120))
    log("summary written", OUT)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--summarize", action="store_true")
    ap.add_argument("--resnap", type=int, default=0, help="minutes to wait, then re-read thin books")
    a = ap.parse_args()
    global RESNAP_MIN
    RESNAP_MIN = a.resnap
    DATA.mkdir(parents=True, exist_ok=True)
    if a.summarize:
        summarize()
    else:
        pull(probe=a.probe)
        if not a.probe:
            summarize()


if __name__ == "__main__":
    main()
