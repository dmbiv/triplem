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
        cursor = d.get("cursor")
        if not cursor or not items or len(out) >= cap:
            break
    return out


def pull(probe: bool = False):
    started = datetime.now(timezone.utc).isoformat()
    programs = {}
    for status in ("active", "upcoming", None):
        rows = paged("/incentive_programs", "incentive_programs", {"status": status}, limit=1000)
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
    raw = {"pulled_at": started, "finished_at": datetime.now(timezone.utc).isoformat(), "programs": progs,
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


def summarize():
    import yaml
    raw = json.load(gzip.open(RAW, "rt"))
    progs, markets, books = raw["programs"], raw["markets"], raw["orderbooks"]
    cat_of = {s["ticker"]: (s.get("category") or "?") for s in raw.get("series") or []}
    now = datetime.now(timezone.utc)
    rows, by_type, by_cat = [], Counter(), defaultdict(lambda: [0, 0.0])
    reward_keys, target_keys = Counter(), Counter()
    for p in progs:
        typ = p.get("incentive_type") or p.get("type") or "?"
        by_type[typ] += 1
        rk, rv = first(p, ["period_reward_dollars", "period_reward", "reward_dollars", "reward", "total_reward_dollars",
                           "total_reward", "pool_dollars", "pool", "reward_pool", "period_reward_centi_cents"])
        reward_keys[rk] += 1
        reward = dollars(rk, rv)
        tk, tv = first(p, ["target_size_fp", "target_size", "target_size_contracts"])
        target_keys[tk] += 1
        target = num(tv)
        disc = num(p.get("discount_factor_bps"))
        try:
            st = datetime.fromisoformat(str(p.get("start_date")).replace("Z", "+00:00"))
            en = datetime.fromisoformat(str(p.get("end_date")).replace("Z", "+00:00"))
            days = max((en - st).total_seconds() / 86400, 1 / 24)
        except ValueError:
            st = en = None
            days = None
        if typ != "liquidity" or reward is None or not days or not en or en < now:
            continue
        t = p.get("market_ticker")
        m = markets.get(t) or {}
        ev = m.get("event_ticker") or (t or "").rsplit("-", 1)[0]
        ser = (ev or "").split("-")[0]
        cat = cat_of.get(ser, "?")
        ob = books.get(t) or {}
        yes = levels(ob.get("yes_dollars") or ob.get("yes"))
        no = levels(ob.get("no_dollars") or ob.get("no"))
        by_day = reward / days
        row = {"ticker": t, "series": ser, "category": cat, "title": (m.get("title") or "")[:90],
               "reward_per_day": round(by_day, 2), "period_days": round(days, 2), "target_size": target,
               "discount_bps": disc, "volume_24h": num(m.get("volume_24h_fp") or m.get("volume_24h")),
               "open_interest": num(m.get("open_interest_fp") or m.get("open_interest"))}
        if yes and no and target:
            by, bn = yes[0][0], no[0][0]
            spread = round(1 - by - bn, 4)
            near = lambda side, best: sum(q for p_, q in side if best - p_ <= 0.0201)
            dy, dn = near(yes, by), near(no, bn)
            ours = target  # join both best bids with Target Size each
            share = min(ours / (ours + dy), ours / (ours + dn))
            capital = target * (by + bn)
            row.update({"best_yes_bid": by, "best_no_bid": bn, "spread": spread,
                        "depth_near_best_yes": dy, "depth_near_best_no": dn,
                        "crowding": round(min(dy, dn) / target, 2),
                        "capital_for_target": round(capital, 2),
                        "naive_share": round(share, 3), "naive_usd_day": round(share * by_day, 2),
                        "naive_daily_return": round(share * by_day / capital, 4) if capital else None})
        rows.append(row)
        by_cat[cat][0] += 1
        by_cat[cat][1] += by_day
    scored = [r for r in rows if r.get("naive_daily_return") is not None]
    scored.sort(key=lambda r: -r["naive_usd_day"])
    total = sum(r["reward_per_day"] for r in rows)
    def pct(vals, q):
        vals = sorted(vals)
        return vals[int(q * (len(vals) - 1))] if vals else None
    crowd = [r["crowding"] for r in scored]
    summary = {
        "pulled_at": raw.get("pulled_at"),
        "programs_total": len(progs), "programs_by_type": dict(by_type),
        "live_liquidity_programs": len(rows), "with_order_book": len(scored),
        "liquidity_rewards_usd_per_day": round(total, 2),
        "reward_field_used": dict(reward_keys), "target_field_used": dict(target_keys),
        "by_category": {k: {"programs": v[0], "usd_per_day": round(v[1], 2)} for k, v in
                        sorted(by_cat.items(), key=lambda kv: -kv[1][1])},
        "crowding_median": pct(crowd, 0.5), "crowding_p25": pct(crowd, 0.25), "crowding_p75": pct(crowd, 0.75),
        "uncontested_programs": sum(1 for c in crowd if c < 0.25),
        "uncontested_usd_per_day": round(sum(r["reward_per_day"] for r in scored if r["crowding"] < 0.25), 2),
        "naive_usd_per_day_if_joined_everywhere": round(sum(r["naive_usd_day"] for r in scored), 2),
        "capital_to_join_everywhere": round(sum(r["capital_for_target"] for r in scored), 2),
        "dlp_programs": (raw.get("dlp_programs") or {}) if len(json.dumps(raw.get("dlp_programs") or {})) < 4000
        else {"note": "large; see raw"},
        "sample_programs": progs[:3],
        "top_by_naive_usd_day": scored[:60],
    }
    OUT.write_text(yaml.safe_dump(summary, sort_keys=False, allow_unicode=True, width=120))
    log("summary written", OUT)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--summarize", action="store_true")
    a = ap.parse_args()
    DATA.mkdir(parents=True, exist_ok=True)
    if a.summarize:
        summarize()
    else:
        pull(probe=a.probe)
        if not a.probe:
            summarize()


if __name__ == "__main__":
    main()
