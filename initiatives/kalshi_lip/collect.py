"""Shadow-run Kalshi liquidity rewards on live public data. Read-only, LLM-free, no account, no orders.

Every run (GitHub Actions, every 30 minutes):
1. Fill the quotes we "posted" last run against the real trade prints since then (sim.apply_fills).
2. Credit the reward we would have earned over that interval (pool rate x our share x time resting).
3. Settle positions in markets that have resolved, at the real result.
4. Read fresh order books for the incentivized markets and post new hypothetical quotes (sim.plan_quote).
Four strategies run side by side: 'cheap' (long-shot side only, a few cents of collateral per contract),
'cheap_quiet' (the same, only in markets with at most 50 contracts traded in 24h, to cut fills), 'cheap10'
(long-shot side up to 10c), 'fair' (never bid through the midpoint; skip empty sides) and 'wide'
(also fills empty sides at 1c, which Kalshi's formula pays for). Results: data/summary.yaml.

    python -m initiatives.kalshi_lip.collect            # one step
    python -m initiatives.kalshi_lip.collect --report   # rebuild the summary from state only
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
from collections import defaultdict
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from initiatives.kalshi_lip.sim import Position, Quote, apply_fills, plan_quote, settle, side_share

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
STATE = DATA / "state.json.gz"
SUMMARY = DATA / "summary.yaml"
RUNS = DATA / "runs.jsonl"
# external-api.kalshi.com rejects REST GETs from 2027-01-14 (Kalshi changelog); reads go to the -read host.
BASES = ["https://external-api-read.kalshi.com/trade-api/v2", "https://api.elections.kalshi.com/trade-api/v2"]
UA = "triplem-sim/1.0 (read-only research on public market data)"
DELAY = 0.08
MAX_BOOKS = 6000          # every live program (about 5,500); books ~0.1s each
MAX_TRADE_PAGES = 400     # 1000 trades a page (whole-exchange pull, fallback)
MAX_PAGES_PER_TICKER = 30 # per quoted market
STRATEGIES = ("fair", "wide", "cheap", "cheap_quiet", "cheap10")
QUIET_MAX_24H = 50  # cheap_quiet: skip markets that traded more than this many contracts in the last 24h
BUDGETS = [100, 250, 500, 1000, 2500, 5000, 10000, 25000, 50000, 100000]
SPLIT_HOURS = 12   # out-of-sample check: rank series on the first 12 simulated hours, score them on the rest


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def get(path, params=None, tries=5):
    q = "?" + urllib.parse.urlencode({k: v for k, v in (params or {}).items() if v is not None}) if params else ""
    for base in BASES:
        for i in range(tries):
            try:
                req = urllib.request.Request(base + path + q, headers={"User-Agent": UA, "Accept": "application/json"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    time.sleep(DELAY)
                    return json.loads(r.read().decode())
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503, 504):
                    time.sleep(2 * (i + 1))
                    continue
                if e.code == 404:
                    return None
                break
            except Exception:
                time.sleep(2 * (i + 1))
    return None


def num(x, d=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


def ts(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()


def levels(side):
    out = []
    for lv in side or []:
        try:
            p, q = float(lv[0]), float(lv[1])
        except (TypeError, ValueError, IndexError):
            continue
        if p > 1.0:
            p /= 100
        out.append((round(p, 4), q))
    return sorted(out, key=lambda x: -x[0])


def pos_of(d):
    return Position(**{k: v for k, v in (d or {}).items() if k in Position.__dataclass_fields__})


def maker_rate(st: dict, series: str) -> float:
    """0.0175 x the series' fee multiplier on series that charge maker fees, else 0 (cached in state)."""
    fees = st.setdefault("series_fees", {})
    if series not in fees:
        d = get(f"/series/{urllib.parse.quote(series)}") or {}
        sd = d.get("series") or d
        ft = (sd.get("fee_type") or "").lower()
        mult = num(sd.get("fee_multiplier"), 1.0) if sd.get("fee_multiplier") is not None else 1.0
        fees[series] = 0.0175 * mult if "maker" in ft else 0.0
    return fees[series]


def series_category(st: dict, series: str) -> str:
    """Kalshi's category for a series ('Sports', 'Economics', ...), cached in state; '' when unknown."""
    cats = st.setdefault("series_cat", {})
    if series not in cats:
        d = get(f"/series/{urllib.parse.quote(series)}") or {}
        sd = d.get("series") or d
        cats[series] = str(sd.get("category") or "")
    return cats[series]


def budget_curve(ranked: list, budgets=None) -> dict:
    """Greedy: fund series by net per dollar of capital until each budget is spent (ex post, so optimistic)."""
    out = {}
    for b in (budgets or BUDGETS):
        used = got = 0.0
        for _ser, perday, cap in ranked:
            if cap <= 0 or perday <= 0:
                continue
            if used + cap > b:
                got += perday * (b - used) / cap
                used = b
                break
            used += cap
            got += perday
        out[f"${b:,}"] = {"usd_per_day": round(got, 2), "usd_per_year": round(got * 365)}
    return out


def out_of_sample(st: dict, s: str, budgets=None) -> dict | None:
    """Fund series by their net per dollar before the split, then report what that set earned after it."""
    sp = (st.get("split") or {}).get("books", {}).get(s)
    if not sp or st.get("started") is None:
        return None
    h_before = (st["split"]["ts"] - st["started"]) / 3600
    h_after = ((st["last_ts"] or 0) - st["split"]["ts"]) / 3600
    if h_before <= 0 or h_after < 2:
        return None
    bk = st["books"][s]
    before, after = defaultdict(float), defaultdict(float)
    for src, dst in ((sp["reward_by"], before), (sp["realized_by"], before), (bk["reward_by"], after),
                     (bk["realized_by"], after)):
        for ser, v in src.items():
            dst[ser] += v
    for ser, v in before.items():
        after[ser] -= v
    cap_b, cap_a = defaultdict(float), defaultdict(float)
    for t, v in sp["dh"].items():
        cap_b[t.split("-")[0]] += v
    for t, v in bk["dollar_hours_by"].items():
        cap_a[t.split("-")[0]] += v
    for ser, v in cap_b.items():
        cap_a[ser] -= v
    ranked = sorted(((ser, before[ser] / (h_before / 24), cap_b[ser] / h_before) for ser in set(before) | set(cap_b)
                     if cap_b[ser] > 0 and before[ser] > 0), key=lambda x: -(x[1] / x[2]))
    out = {}
    for b in (budgets or BUDGETS):
        used = got = 0.0
        for ser, _perday, cap in ranked:
            alloc = min(cap, b - used)
            if alloc <= 0:
                break
            need_after = cap_a[ser] / h_after
            scale = min(1.0, alloc / need_after) if need_after > 0 else 0.0
            got += after[ser] / (h_after / 24) * scale
            used += alloc
        out[f"${b:,}"] = {"usd_per_day": round(got, 2), "usd_per_year": round(got * 365)}
    return {"ranked_on_hours": round(h_before, 1), "scored_on_hours": round(h_after, 1), "curve": out}


def rescore(q: Quote, yes, no, target: float) -> float:
    """Share our unchanged quote would have on a later book (others' orders moved; ours sits behind same-price size)."""
    sy, qy = side_share(yes, q.yes_price, q.size if q.yes_price is not None else 0, target)
    sn, qn = side_share(no, q.no_price, q.size if q.no_price is not None else 0, target)
    return (sy + sn) / 2 if (qy and qn) else 0.0


def adjust(bk: dict, t: str, delta: float) -> None:
    bk["rewards"] += delta
    ser = t.split("-")[0]
    bk["reward_by"][ser] = bk["reward_by"].get(ser, 0.0) + delta


def load_state():
    if STATE.exists():
        with gzip.open(STATE, "rt") as f:
            st = json.load(f)
        fresh = blank_state()
        for s in STRATEGIES:  # strategies added after the run started begin with empty books
            st["quotes"].setdefault(s, {})
            st["books"].setdefault(s, fresh["books"][s])
        return st
    return blank_state()


def blank_state():
    return {"started": None, "last_ts": None, "runs": 0, "quotes": {s: {} for s in STRATEGIES},
            "books": {s: {"rewards": 0.0, "realized": 0.0, "settled": 0, "positions": {}, "reward_by": {},
                          "realized_by": {}, "dollar_hours_by": {}, "fills": 0} for s in STRATEGIES},
            "programs_seen": {}, "trade_pages": 0, "trades_seen": 0, "notes": []}


def save_state(st):
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    with gzip.open(tmp, "wt") as f:
        json.dump(st, f)
    tmp.replace(STATE)


def fetch_programs():
    d = get("/incentive_programs", {"status": "active", "limit": 10000}) or {}
    progs = {}
    for p in d.get("incentive_programs") or []:
        if p.get("incentive_type") != "liquidity" or p.get("paid_out"):
            continue
        try:
            start, end = ts(p["start_date"]), ts(p["end_date"])
        except (KeyError, ValueError):
            continue
        pool = num(p.get("period_reward")) / 10000  # centi-cents -> dollars
        t = p.get("market_ticker")
        if not t or end <= start:
            continue
        prog = {"start": start, "end": end, "per_sec": pool / (end - start), "target": num(p.get("target_size_fp"), 0),
                "series": p.get("series_ticker") or t.split("-")[0]}
        # a market can carry overlapping programs; keep them all
        progs.setdefault(t, []).append(prog)
    return progs


def fetch_trades(since: float, until: float, tickers=None):
    """Trade prints in (since, until]. With tickers, pull per market so busy unrelated markets (sports) can't
    crowd ours out of the page budget; a market that still hits MAX_PAGES_PER_TICKER is reported truncated."""
    out = defaultdict(list)
    pages, truncated = 0, False

    def pull(params, cap):
        nonlocal pages
        cursor, n = None, 0
        while n < cap:
            d = get("/markets/trades", {**params, "min_ts": int(since), "max_ts": int(until), "limit": 1000,
                                        "cursor": cursor})
            if not d:
                break
            n += 1
            pages += 1
            for t in d.get("trades") or []:
                if t.get("is_block_trade"):
                    continue
                side = t.get("taker_outcome_side") or t.get("taker_side")
                out[t.get("ticker")].append({"count": num(t.get("count_fp") or t.get("count")),
                                             "yes_price": round(num(t.get("yes_price_dollars")), 4),
                                             "no_price": round(num(t.get("no_price_dollars")), 4),
                                             "taker": side, "t": ts(t["created_time"]) if t.get("created_time") else 0})
            cursor = d.get("cursor")
            if not cursor:
                return False
        return n >= cap

    if tickers:
        for tk in sorted(tickers):
            truncated |= pull({"ticker": tk}, MAX_PAGES_PER_TICKER)
            time.sleep(DELAY / 2)
    else:
        truncated = pull({}, MAX_TRADE_PAGES)
    for v in out.values():
        v.sort(key=lambda x: x["t"])
    return out, pages, truncated


def fetch_markets(tickers):
    out = {}
    tickers = list(tickers)
    for i in range(0, len(tickers), 100):
        d = get("/markets", {"tickers": ",".join(tickers[i:i + 100]), "limit": 1000}) or {}
        for m in d.get("markets") or []:
            out[m.get("ticker")] = m
    return out


def overlap_reward(progs, t0, t1):
    """Pool dollars paid by a market's programs between t0 and t1 (sum over overlapping programs)."""
    tot, target = 0.0, 0.0
    for p in progs or []:
        a, b = max(t0, p["start"]), min(t1, p["end"])
        if b > a:
            tot += p["per_sec"] * (b - a)
            target = max(target, p["target"])
    return tot, target


def step(st):
    now = time.time()
    progs = fetch_programs()
    if not progs:
        log("no programs returned; aborting this step")
        return False
    first = st["last_ts"] is None
    since = st["last_ts"] or now
    st["started"] = st["started"] or now
    # 1-3: fills, rewards and settlement for the interval since the last run
    ours = set()
    for s_ in STRATEGIES:
        ours |= set(st["quotes"][s_])
        ours |= set(st["books"][s_]["positions"])
    trades, pages, truncated = ({}, 0, False) if first else fetch_trades(since, now, ours)
    st["trade_pages"] += pages
    st["trades_seen"] += sum(len(v) for v in trades.values())
    if truncated:
        st["notes"].append(f"{datetime.now(UTC).isoformat()} trade pull truncated at {pages} pages")
    held = set()
    basis: dict = {}  # strategy -> ticker -> (quote, pool x resting fraction) credited at the start-of-interval share
    for s in STRATEGIES:
        bk = st["books"][s]
        for t, qd in list(st["quotes"][s].items()):
            q = Quote(**qd)
            old = bk["positions"].get(t, {})
            pos = pos_of(old)
            left_y, left_n = apply_fills(q, trades.get(t, []), pos, maker_rate(st, t.split("-")[0]))
            if pos.fills:
                bk["positions"][t] = {**asdict(pos), **({"mid": old["mid"]} if "mid" in old else {})}
            # reward: our slice x pool paid over the interval, scaled by how much of our size stayed resting
            pool, _ = overlap_reward(progs.get(t) or st["programs_seen"].get(t), since, now)
            rest = []
            if q.yes_price is not None:
                rest.append((q.size + left_y) / 2 / q.size)
            if q.no_price is not None:
                rest.append((q.size + left_n) / 2 / q.size)
            frac = min(rest) if rest else 0.0
            earned = q.share * pool * frac
            basis.setdefault(s, {})[t] = (q, pool * frac)
            bk["rewards"] += earned
            ser = t.split("-")[0]
            bk["reward_by"][ser] = bk["reward_by"].get(ser, 0.0) + earned
            # capital resting during the interval (dollar-hours) for return-on-capital
            cap = q.size * ((q.yes_price or 0) + (q.no_price or 0)) + pos.capital()
            bk["dollar_hours_by"][t] = bk["dollar_hours_by"].get(t, 0.0) + cap * (now - since) / 3600
        held |= set(bk["positions"].keys())
    # settlement for markets where either strategy holds a position
    if held:
        mk = fetch_markets(held)
        for s in STRATEGIES:
            bk = st["books"][s]
            for t in list(bk["positions"].keys()):
                m = mk.get(t) or {}
                res = (m.get("result") or "").lower()
                if m.get("status") in ("settled", "finalized", "determined") and res in ("yes", "no"):
                    pnl = settle(pos_of(bk["positions"][t]), res)
                    bk["realized"] += pnl
                    ser = t.split("-")[0]
                    bk["realized_by"][ser] = bk["realized_by"].get(ser, 0.0) + pnl
                    bk["settled"] += 1
                    bk["fills"] += bk["positions"][t].get("fills", 0)
                    del bk["positions"][t]
                    st["quotes"][s].pop(t, None)
                elif m:
                    bk["positions"][t]["mid"] = _mid(m)
    # 4: fresh books and new quotes
    ranked = sorted(progs.items(), key=lambda kv: -sum(p["per_sec"] for p in kv[1]))
    want = [t for t, _ in ranked[:MAX_BOOKS]]
    want += [t for t in held if t not in set(want)]
    live = fetch_markets(want)
    for s in STRATEGIES:
        st["quotes"][s] = {}
    skipped_closed = 0
    for t in want:
        pr = progs.get(t)
        if not pr:
            continue
        if (live.get(t) or {}).get("status") not in ("active", "open"):
            skipped_closed += 1  # Kalshi excludes snapshots while a market is not open for trading
            continue
        target = max(p["target"] for p in pr)
        d = get(f"/markets/{urllib.parse.quote(t)}/orderbook", {"depth": 30})
        if not d:
            continue
        ob = d.get("orderbook_fp") or d.get("orderbook") or {}
        yes, no = levels(ob.get("yes_dollars") or ob.get("yes")), levels(ob.get("no_dollars") or ob.get("no"))
        for s in STRATEGIES:
            prev = basis.get(s, {}).pop(t, None)
            if prev:
                end = rescore(prev[0], yes, no, target)
                adjust(st["books"][s], t, prev[1] * (end - prev[0].share) / 2)
            if s == "cheap_quiet":
                vol = num((live.get(t) or {}).get("volume_24h_fp") or (live.get(t) or {}).get("volume_24h"), 0)
                q = plan_quote(yes, no, target, "cheap") if vol <= QUIET_MAX_24H else None
            else:
                q = plan_quote(yes, no, target, s)
            if q and q.share > 0:
                st["quotes"][s][t] = asdict(q)
    # quotes whose market closed or dropped out: assume the share fell to zero by the end of the interval
    for s, left in basis.items():
        for t, (q, pf) in left.items():
            adjust(st["books"][s], t, -pf * q.share / 2)
    st["programs_seen"] = {t: v for t, v in progs.items() if t in set(want)}
    st["last_ts"] = now
    st["runs"] += 1
    if "split" not in st and st.get("started") and (now - st["started"]) / 3600 >= SPLIT_HOURS:
        # Freeze per-series totals once: later reports rank series on the hours before this point and score the
        # chosen set on the hours after it (an out-of-sample check on the optimistic ex-post budget curve).
        st["split"] = {"ts": now, "books": {s: {"reward_by": dict(st["books"][s]["reward_by"]),
                                                "realized_by": dict(st["books"][s]["realized_by"]),
                                                "dh": dict(st["books"][s]["dollar_hours_by"])} for s in STRATEGIES}}
    with RUNS.open("a") as f:
        f.write(json.dumps({"at": datetime.fromtimestamp(now, UTC).isoformat(timespec="seconds"),
                            "interval_min": round((now - since) / 60, 1), "programs": len(progs),
                            "books": len(want), "skipped_not_open": skipped_closed,
                            "trade_pages": pages, "truncated": truncated,
                            **{f"{s}_quotes": len(st["quotes"][s]) for s in STRATEGIES},
                            **{f"{s}_rewards": round(st["books"][s]["rewards"], 2) for s in STRATEGIES}}) + "\n")
    return True


def _mid(m):
    yb, ya = num(m.get("yes_bid_dollars"), None), num(m.get("yes_ask_dollars"), None)
    if yb is not None and ya is not None and ya > 0:
        return round((yb + ya) / 2, 4)
    return num(m.get("last_price_dollars"), 0.5)


def report(st):
    import yaml
    hours = ((st["last_ts"] or 0) - (st["started"] or 0)) / 3600 if st["started"] else 0
    days = max(hours / 24, 1e-9)
    out = {"generated": datetime.now(UTC).isoformat(timespec="seconds"),
           "simulated_hours": round(hours, 1), "runs": st["runs"], "trades_seen": st["trades_seen"],
           "method": ("Real Kalshi books every ~30 min, real trade prints for fills, real results for settlement. "
                      "Our quotes sit behind all existing size at the same price. Rewards use Kalshi's LIP formula "
                      "with the book held constant between snapshots, scaled down for fills. Read-only: no orders."),
           "strategies": {}}
    for s in STRATEGIES:
        bk = st["books"][s]
        unreal = 0.0
        open_cap = 0.0
        for p in bk["positions"].values():
            pos = pos_of(p)
            unreal += pos.value(p.get("mid", 0.5)) - pos.cost()
            open_cap += pos.capital()
        rest_cap = sum(q["size"] * ((q["yes_price"] or 0) + (q["no_price"] or 0)) for q in st["quotes"][s].values())
        dh = bk["dollar_hours_by"]
        avg_cap = sum(dh.values()) / max(hours, 1e-9)
        net = bk["rewards"] + bk["realized"] + unreal
        # per-market net, for capital budgets (ranked by net per dollar-hour; ex post, so optimistic)
        per = defaultdict(lambda: [0.0, 0.0])
        for ser, v in bk["reward_by"].items():
            per[ser][0] += v
        for ser, v in bk["realized_by"].items():
            per[ser][0] += v
        cap_ser = defaultdict(float)
        for t, v in dh.items():
            cap_ser[t.split("-")[0]] += v / max(hours, 1e-9)
        ranked = sorted(((ser, per[ser][0] / days, cap_ser.get(ser, 0.0)) for ser in set(per) | set(cap_ser)),
                        key=lambda x: -(x[1] / x[2]) if x[2] > 0 else 0)
        budgets = budget_curve(ranked)
        # An Ohio account should skip sports markets (6th Cir. 2026-09-25 lets Ohio enforce its gambling law on them).
        no_sports = [r for r in ranked if series_category(st, r[0]).lower() != "sports"]
        budgets_no_sports = budget_curve(no_sports)
        out["strategies"][s] = {
            "rewards": round(bk["rewards"], 2), "realized_pnl": round(bk["realized"], 2),
            "unrealized_pnl_at_mid": round(unreal, 2), "net": round(net, 2),
            "net_per_day": round(net / days, 2), "markets_quoted_now": len(st["quotes"][s]),
            "open_positions": len(bk["positions"]), "settled_markets": bk["settled"],
            "avg_capital_in_use": round(avg_cap, 2), "capital_now": round(rest_cap + open_cap, 2),
            "net_return_per_day_on_avg_capital": round(net / days / avg_cap, 5) if avg_cap else None,
            "by_capital_budget_ex_post": budgets,
            "by_capital_budget_ex_post_no_sports": budgets_no_sports,
            "by_capital_budget_out_of_sample": out_of_sample(st, s),
            "top_series_by_net": [{"series": ser, "net_per_day": round(v, 2), "avg_capital": round(c, 2)}
                                  for ser, v, c in sorted(ranked, key=lambda x: -x[1])[:25]],
            "worst_series_by_net": [{"series": ser, "net_per_day": round(v, 2), "avg_capital": round(c, 2)}
                                    for ser, v, c in sorted(ranked, key=lambda x: x[1])[:10]],
        }
    out["notes"] = st["notes"][-10:]
    SUMMARY.write_text(yaml.safe_dump(out, sort_keys=False, width=120))
    log("summary written", SUMMARY)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    DATA.mkdir(parents=True, exist_ok=True)
    st = load_state()
    if not a.report:
        if not step(st):
            return 1
        save_state(st)
    report(st)
    return 0


if __name__ == "__main__":
    sys.exit(main())
