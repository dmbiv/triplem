"""Gemini Predictions: what a small two-sided quote would score against the real books (read-only, LLM-free).

Replaces the static guess in static_gemini.py ("others quote 300 contracts at our distance") with measured books.
Each run pulls the reward events (daily pool, qualifying makers), each calm event's contracts, and a top-20 depth
snapshot per contract from the public WebSocket, then scores a hypothetical 100-contract bid and ask joined at the
best prices with Gemini's formula: order score = size / max(distance_from_mid, floor) ** exponent, two-sided only,
pool shared across all contracts of an event. Every resting level within the max spread counts as competition
(conservative: some of it is one-sided and scores zero). Fills are not simulated; volume24h is kept as a risk proxy.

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


def side_levels(levels: list) -> list[tuple[float, float]]:
    out = []
    for lv in levels or []:
        try:
            out.append((float(lv[0]), float(lv[1])))
        except (TypeError, ValueError, IndexError):
            continue
    return out


def contract_scores(book: dict, cfg: dict, last: float | None = None) -> dict[str, float] | None:
    """Others' score and our join-best score for one contract (YES space). `last` = last trade, for empty books."""
    floor = float(cfg.get("min_spread_floor") or 0.001)
    exp = float(cfg.get("spread_penalty_exponent") or 2)
    max_spread = float(cfg.get("max_spread_cents") or 10) / 100
    bids = sorted(side_levels(book.get("bids")), key=lambda x: -x[0])
    asks = sorted(side_levels(book.get("asks")), key=lambda x: x[0])
    if bids and asks:
        bb, ba = bids[0][0], asks[0][0]
    elif bids:
        bb = bids[0][0]
        ba = min(0.99, bb + 0.02)          # we would supply the ask
    elif asks:
        ba = asks[0][0]
        bb = max(0.01, ba - 0.02)          # we would supply the bid
    else:                                  # empty book: we define it around the last trade
        m = last if last and 0.02 <= last <= 0.98 else 0.5
        bb, ba = round(m - 0.01, 2), round(m + 0.01, 2)
    if ba - bb > max_spread:               # our own quote must be within the max spread: tighten around mid
        mid0 = (bb + ba) / 2
        bb, ba = round(mid0 - 0.04, 2), round(mid0 + 0.04, 2)
    mid = (bb + ba) / 2

    def score(price: float, qty: float) -> float:
        return qty / max(abs(price - mid), floor) ** exp

    others = sum(score(p, q) for p, q in bids if mid - p <= max_spread) + \
        sum(score(p, q) for p, q in asks if p - mid <= max_spread)
    ours = score(bb, SIZE) + score(ba, SIZE)
    return {"others": others, "ours": ours, "bid": bb, "ask": ba, "mid": round(mid, 4),
            "capital": round(SIZE * CAPITAL_PER_CONTRACT, 2)}


def event_plan(pool: float, scored: list[dict]) -> list[dict]:
    """Add contracts best-first; each step's marginal $/day and capital (pool shared across the event's contracts)."""
    others_total = sum(s["others"] for s in scored)
    steps, ours_total, prev = [], 0.0, 0.0
    for s in sorted(scored, key=lambda s: -s["ours"] / (s["others"] + 1e-9)):
        ours_total += s["ours"]
        share = ours_total / (ours_total + others_total) if ours_total + others_total > 0 else 0.0
        steps.append({"contract": s["symbol"], "share": round(share, 4), "marginal_usd_day": round(pool * share - prev, 2),
                      "capital": s["capital"]})
        prev = pool * share
    return steps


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
                scored.append({"symbol": c["instrumentSymbol"], **sc})
        if not scored or pool <= 0:
            continue
        plan = event_plan(pool, scored)
        rows.append({"event": tk, "title": str(d["event"].get("title"))[:80], "category": d["event"].get("category"),
                     "daily_pool": pool, "makers": d["event"].get("qualifying_maker_count"),
                     "volume24h": d["volume24h"], "contracts_with_books": len(scored),
                     "first_contract_usd_day": plan[0]["marginal_usd_day"], "first_contract_share": plan[0]["share"]})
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
           "ws_sample": RAW_SAMPLE,
           "method": __doc__.split("\n\n")[1].replace("\n", " ")}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(yaml.safe_dump(out, sort_keys=False, width=140, allow_unicode=True))
    with HIST.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"at": now, "events_scored": len(rows), "books": len(books), "by_capital": curve}) + "\n")
    print(f"events {len(rows)} scored; books {len(books)}/{len(symbols)}; curve {curve}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
