"""Gemini Predictions: what a small two-sided quote would score against the real books (read-only, LLM-free).

Replaces the static guess in static_gemini.py ("others quote 300 contracts at our distance") with measured books.
Each run pulls the reward events (daily pool, qualifying makers), each calm event's contracts, and a top-20 depth
snapshot per contract from the public WebSocket, then scores a hypothetical 100-contract bid and ask joined at the
best prices with Gemini's formula: order score = size / max(distance_from_mid, floor) ** exponent, two-sided only,
pool shared across all contracts of an event. Every resting level within the max spread counts as competition
(conservative: some of it is one-sided and scores zero). Fills are not simulated: a 4-minute sample of the public
trade tape gives, per quoted contract, the contracts per day that traded at or through our prices (a risk proxy).

    python -m initiatives.kalshi_lip.gemini_books
Output: initiatives/kalshi_lip/data/gemini_books.yaml (latest) and gemini_books_history.jsonl (one line per run)
Endpoints (public): api.gemini.com/v1/prediction-markets/{liquidity-rewards/config, liquidity-rewards/events,
events/<ticker>}; wss://ws.gemini.com streams <instrumentSymbol>@depth20.
"""
from __future__ import annotations

import asyncio
import json
import time
import urllib.parse
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from initiatives.kalshi_lip.static_gemini import CAPITAL_PER_CONTRACT, SPORTS
from initiatives.scout.miners import gemini_lrp as g

OUT = Path(__file__).resolve().parent / "data" / "gemini_books.yaml"
HIST = Path(__file__).resolve().parent / "data" / "gemini_books_history.jsonl"
WS = "wss://ws.gemini.com"
SIZE = 100


def calm(events: list[dict]) -> list[dict]:
    out = []
    for e in events:
        if e.get("recurring_duration_value"):
            continue
        if any(w in str(e.get("category", "")).lower() for w in SPORTS):
            continue
        out.append(e)
    return out


RAW_SAMPLE: list[Any] = []


async def depth_snapshots(symbols: list[str], wait_s: float = 40.0) -> dict[str, dict]:
    """Request a depth snapshot per symbol with the WebSocket `depth` method (responses carry our request id)."""
    import websockets  # installed in the workflow

    books: dict[str, dict] = {}
    by_id = {str(i): sym for i, sym in enumerate(symbols)}
    async with websockets.connect(WS, max_size=2**23, open_timeout=20) as ws:
        for i, sym in enumerate(symbols):
            await ws.send(json.dumps({"id": str(i), "method": "depth", "params": {"symbol": sym, "limit": 20}}))
            if i % 20 == 19:
                await asyncio.sleep(0.2)
        deadline = time.monotonic() + wait_s
        while time.monotonic() < deadline and len(books) < len(symbols):
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=max(0.1, deadline - time.monotonic()))
            except TimeoutError:
                break
            msg = json.loads(raw)
            if len(RAW_SAMPLE) < 5:
                RAW_SAMPLE.append(msg if len(json.dumps(msg)) < 4000 else {"truncated": json.dumps(msg)[:4000]})
            res = msg.get("result") if isinstance(msg, dict) else None
            sym = by_id.get(str(msg.get("id"))) if isinstance(msg, dict) else None
            if sym and isinstance(res, dict) and ("bids" in res or "asks" in res):
                books[sym] = {"bids": res.get("bids") or [], "asks": res.get("asks") or []}
    return books


TRADE_SAMPLE: list[Any] = []
OTHER_MSGS: list[Any] = []


async def sample_trades(symbols: list[str], seconds: float = 240.0) -> dict[str, list[tuple[float, float]]]:
    """Listen to the public trade streams for a few minutes; returns symbol -> [(price, qty)] (YES space)."""
    import websockets

    trades: dict[str, list[tuple[float, float]]] = {}
    async with websockets.connect(WS, max_size=2**23, open_timeout=20) as ws:
        for i in range(0, len(symbols), 50):
            await ws.send(json.dumps({"id": f"t{i}", "method": "subscribe",
                                      "params": [f"{x}@trade" for x in symbols[i:i + 50]]}))
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=max(0.1, deadline - time.monotonic()))
            except TimeoutError:
                break
            msg = json.loads(raw)
            data = msg.get("data", msg) if isinstance(msg, dict) else {}
            if not isinstance(data, dict) or "p" not in data:
                if len(OTHER_MSGS) < 6:
                    OTHER_MSGS.append(msg if len(json.dumps(msg)) < 2000 else {"truncated": json.dumps(msg)[:2000]})
                continue
            if len(TRADE_SAMPLE) < 5:
                TRADE_SAMPLE.append(msg)
            sym = data.get("s") or (msg.get("stream") or "").split("@")[0]
            try:
                trades.setdefault(sym, []).append((float(data["p"]), float(data.get("q") or 0)))
            except (TypeError, ValueError):
                continue
    return trades


def side_levels(levels: list) -> list[tuple[float, float]]:
    out = []
    for lv in levels or []:
        try:
            out.append((float(lv[0]), float(lv[1])))
        except (TypeError, ValueError, IndexError):
            continue
    return out


def contract_scores(book: dict, cfg: dict, last: float | None = None) -> dict[str, float] | None:
    """Others' score and the score of our hypothetical 100-contract bid and ask (YES space).

    A tight book (spread within the max) is joined at the best bid and ask. A wide or one-sided book is quoted
    2c either side of the last trade, which then sets the midpoint; with no trade to anchor on, the contract is
    skipped rather than guessed. Every resting level within the max spread of the resulting midpoint competes.
    """
    floor = float(cfg.get("min_spread_floor") or 0.001)
    exp = float(cfg.get("spread_penalty_exponent") or 2)
    max_spread = float(cfg.get("max_spread_cents") or 10) / 100
    bids = sorted(side_levels(book.get("bids")), key=lambda x: -x[0])
    asks = sorted(side_levels(book.get("asks")), key=lambda x: x[0])
    if bids and asks and asks[0][0] - bids[0][0] <= max_spread:
        ob, oa = bids[0][0], asks[0][0]
    elif last is not None and 0.03 <= last <= 0.97:
        ob, oa = round(last - 0.02, 2), round(last + 0.02, 2)
    else:
        return None
    best_bid = max([ob] + [p for p, _ in bids[:1]])
    best_ask = min([oa] + [p for p, _ in asks[:1]])
    mid = (best_bid + best_ask) / 2

    def score(price: float, qty: float) -> float:
        return qty / max(abs(price - mid), floor) ** exp

    others = sum(score(p, q) for p, q in bids if mid - p <= max_spread) + \
        sum(score(p, q) for p, q in asks if p - mid <= max_spread)
    ours = score(ob, SIZE) + score(oa, SIZE)
    return {"others": others, "ours": ours, "bid": ob, "ask": oa, "mid": round(mid, 4),
            "capital": round(SIZE * CAPITAL_PER_CONTRACT, 2)}


def event_plan(pool: float, scored: list[dict]) -> list[dict]:
    """Add contracts best-first; each step's marginal $/day and capital (pool shared across the event's contracts)."""
    others_total = sum(s["others"] for s in scored)
    steps, ours_total, prev = [], 0.0, 0.0
    for s in sorted(scored, key=lambda s: -s["ours"] / (s["others"] + 1e-9)):
        ours_total += s["ours"]
        share = ours_total / (ours_total + others_total) if ours_total + others_total > 0 else 0.0
        steps.append({"contract": s["symbol"], "share": round(share, 4),
                      "marginal_usd_day": round(pool * share - prev, 2),
                      "capital": s["capital"]})
        prev = pool * share
    return steps


def averaged_curve(min_runs: int = 4) -> list[dict] | None:
    """Mean $/day per capital level across the logged runs (None until there are min_runs of them)."""
    if not HIST.exists():
        return None
    runs = [json.loads(x) for x in HIST.read_text().splitlines() if x.strip()]
    runs = [r for r in runs if r.get("by_capital") and r.get("events_scored")]
    if len(runs) < min_runs:
        return None
    caps = [c["capital_usd"] for c in runs[-1]["by_capital"]]
    out = []
    for cap in caps:
        vals = [next((c["usd_per_day"] for c in r["by_capital"] if c["capital_usd"] == cap), None) for r in runs]
        vals = [v for v in vals if v is not None]
        out.append({"capital_usd": cap, "usd_per_day": round(sum(vals) / len(vals), 2), "runs": len(vals),
                    "min": min(vals), "max": max(vals)})
    return out


def main() -> int:
    st, cfg = g.get("/liquidity-rewards/config")
    events, _ = g.list_events()
    cand = calm(events)
    detail: dict[str, dict] = {}
    symbols: list[str] = []
    for e in cand:
        s2, body = g.get("/events/" + urllib.parse.quote(str(e.get("event_ticker")), safe=""))
        time.sleep(0.3)
        if s2 != 200 or not isinstance(body, dict):
            continue
        cs = [c for c in body.get("contracts") or [] if c.get("status") == "active" and c.get("instrumentSymbol")]
        detail[e["event_ticker"]] = {"event": e, "contracts": cs, "volume24h": body.get("volume24h")}
        symbols += [c["instrumentSymbol"] for c in cs]
    books = asyncio.run(depth_snapshots(symbols)) if symbols else {}
    # a few short crypto events ride along on the tape only, as a check that the trade subscription works
    probe_syms: list[str] = []
    for e in [x for x in events if x.get("recurring_duration_value")][:4]:
        s3, body = g.get("/events/" + urllib.parse.quote(str(e.get("event_ticker")), safe=""))
        if s3 == 200 and isinstance(body, dict):
            probe_syms += [c["instrumentSymbol"] for c in body.get("contracts") or [] if c.get("instrumentSymbol")]
    sample_s = 240.0
    try:
        tape = asyncio.run(sample_trades(symbols + probe_syms, sample_s)) if symbols else {}
    except Exception as exc:  # noqa: BLE001 - the tape is a risk proxy; scoring still stands without it
        print(f"trade sample failed: {exc}")
        tape = {}
    rows, steps_all = [], []
    for tk, d in detail.items():
        pool = g.num(d["event"].get("daily_pool_usd"))
        scored = []
        for c in d["contracts"]:
            b = books.get(c["instrumentSymbol"])
            if b is None:
                continue
            last = g.num((c.get("prices") or {}).get("lastTradePrice")) or None
            sc = contract_scores(b, cfg or {}, last)
            if sc:
                hits = sum(q for p_, q in tape.get(c["instrumentSymbol"], []) if p_ <= sc["bid"] or p_ >= sc["ask"])
                scored.append({"symbol": c["instrumentSymbol"], **sc, "through_per_day": hits * 86400 / sample_s})
        if not scored or pool <= 0:
            continue
        plan = event_plan(pool, scored)
        rows.append({"event": tk, "title": str(d["event"].get("title"))[:80], "category": d["event"].get("category"),
                     "daily_pool": pool, "makers": d["event"].get("qualifying_maker_count"),
                     "volume24h": d["volume24h"], "contracts_with_books": len(scored),
                     "first_contract_usd_day": plan[0]["marginal_usd_day"], "first_contract_share": plan[0]["share"],
                     "contracts_through_our_quotes_per_day": round(sum(x["through_per_day"] for x in scored
                                                                       if x["symbol"] == plan[0]["contract"]), 1)})
        steps_all += [{"event": tk, **s} for s in plan]
    ranked = sorted(steps_all, key=lambda s: -(s["marginal_usd_day"] / s["capital"]))
    curve = []
    for budget in (100, 250, 500, 1000, 2500, 5000, 10000):
        used = got = 0.0
        for s in ranked:
            if s["marginal_usd_day"] <= 0 or used + s["capital"] > budget:
                continue
            used += s["capital"]
            got += s["marginal_usd_day"]
        curve.append({"capital_usd": budget, "usd_per_day": round(got, 2), "capital_used": round(used)})
    now = datetime.now(UTC).isoformat(timespec="seconds")
    out = {"generated": now, "config": cfg, "events_scored": len(rows), "symbols_requested": len(symbols),
           "books_received": len(books), "by_capital": curve,
           "events": sorted(rows, key=lambda r: -r["first_contract_usd_day"]),
           "ws_sample": RAW_SAMPLE, "trade_sample": TRADE_SAMPLE, "tape_other_messages": OTHER_MSGS,
           "tape_seconds": sample_s, "tape_trades": sum(len(v) for k, v in tape.items() if k not in probe_syms),
           "tape_trades_crypto_check": sum(len(v) for k, v in tape.items() if k in probe_syms),
           "method": __doc__.split("\n\n")[1].replace("\n", " ")}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(yaml.safe_dump(out, sort_keys=False, width=140, allow_unicode=True))
    with HIST.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"at": now, "events_scored": len(rows), "books": len(books), "by_capital": curve,
                             "tape_trades": out["tape_trades"]}) + "\n")
    avg = averaged_curve()
    if avg:
        out["by_capital_averaged"] = avg
        OUT.write_text(yaml.safe_dump(out, sort_keys=False, width=140, allow_unicode=True))
    print(f"events {len(rows)} scored; books {len(books)}/{len(symbols)}; curve {curve}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
