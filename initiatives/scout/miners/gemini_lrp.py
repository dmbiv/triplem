"""Gemini Predictions Liquidity Rewards: pools and competition, from documented public endpoints (LLM-free).

Program (amended 2026-11-10, runs to 2027-10-31): daily USD pools of $10-$10,000 per pool, scored once a minute,
paid only on two-sided quotes (own bid-ask within $0.10, at least 100 contracts per side). The public events list
gives each event's daily pool and its qualifying maker count, which is a direct crowding measure.

    python -m initiatives.scout.miners.gemini_lrp          # pools, makers, categories -> data/gemini_lrp.yaml
Endpoints (public, no auth; developer.gemini.com):
    GET https://api.gemini.com/v1/prediction-markets/liquidity-rewards/config
    GET https://api.gemini.com/v1/prediction-markets/liquidity-rewards/events?sort=daily_pool_desc&limit=..&offset=..
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

API = "https://api.gemini.com/v1/prediction-markets"
UA = "triplem-scout/1.0 (research)"
DATA = Path(__file__).resolve().parents[1] / "data"
OUT = DATA / "gemini_lrp.yaml"
RAW = DATA / "gemini_lrp_raw.json"


def get(path: str, params: dict[str, Any] | None = None) -> tuple[int, Any]:
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    for attempt in range(4):
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 (documented public endpoint)
                return r.status, json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            if e.code in (429, 502, 503, 504) and attempt < 3:
                time.sleep(5 * (attempt + 1))
                continue
            return e.code, None
        except (urllib.error.URLError, TimeoutError, ValueError):
            time.sleep(3 * (attempt + 1))
    return 0, None


def pick(d: dict[str, Any], *words: str) -> Any:
    """First value whose key contains every word (case-insensitive); tolerant of schema naming."""
    for k, v in d.items():
        kl = k.lower()
        if all(w in kl for w in words):
            return v
    return None


def num(x: Any) -> float:
    try:
        return float(str(x).replace("$", "").replace(",", ""))
    except (TypeError, ValueError):
        return 0.0


def list_events(cap: int = 3000) -> tuple[list[dict[str, Any]], Any]:
    out: list[dict[str, Any]] = []
    first = None
    offset, limit = 0, 100
    while offset < cap:
        st, body = get("/liquidity-rewards/events", {"sort": "daily_pool_desc", "limit": limit, "offset": offset})
        if first is None:
            first = {"status": st, "body": body}
        if st != 200 or not isinstance(body, dict):
            break
        evs = body.get("events") or []
        out += evs
        if len(evs) < limit:
            break
        offset += limit
        time.sleep(0.5)
    return out, first


def probe_events(n: int = 3) -> int:
    """Dump raw event details (contracts, pricing, contractOrderbooks) for a few calm reward events."""
    events, _ = list_events()
    calm = [e for e in events if not e.get("recurring_duration_value")]
    out = []
    for e in calm[:n]:
        st, body = get("/events/" + urllib.parse.quote(str(e.get("event_ticker")), safe=""))
        out.append({"event": e, "status": st, "body": body})
        time.sleep(0.5)
    (DATA / "gemini_event_probe.json").write_text(json.dumps(out, indent=1)[:600_000], encoding="utf-8")
    print(f"probed {len(out)} events: statuses {[o['status'] for o in out]}")
    return 0


def main() -> int:
    if "--probe-events" in sys.argv:
        return probe_events()
    DATA.mkdir(parents=True, exist_ok=True)
    st_cfg, cfg = get("/liquidity-rewards/config")
    events, first = list_events()
    RAW.write_text(json.dumps({"config": {"status": st_cfg, "body": cfg}, "first_page": first,
                               "events_sample": events[:5]}, indent=1)[:400_000], encoding="utf-8")
    rows = []
    for e in events:
        pool = pick(e, "daily", "pool") or pick(e, "pool")
        if isinstance(pool, dict):
            pool = pick(pool, "amount") or pick(pool, "usd") or pick(pool, "value")
        makers = pick(e, "maker") if not isinstance(pick(e, "maker"), (list, dict)) else len(pick(e, "maker"))
        rows.append({
            "ticker": e.get("event_ticker") or pick(e, "ticker") or pick(e, "symbol") or pick(e, "id"),
            "series": e.get("series_ticker"),
            "recurring_minutes": (e.get("recurring_duration_value") or 0) * {"MINUTES": 1, "HOURS": 60, "DAYS": 1440}.get(
                str(e.get("recurring_duration_unit") or "").upper(), 0) or None,
            "title": str(pick(e, "title") or pick(e, "name") or "")[:90],
            "category": pick(e, "category"),
            "daily_pool": num(pool),
            "makers": int(num(makers)),
            "source": pick(e, "source"),
            "ends": pick(e, "end"),
        })
    sports_words = ("sport", "football", "basketball", "baseball", "hockey", "soccer", "mls", "nfl", "nba", "ncaa", "tennis",
                    "golf", "ufc", "mma", "boxing", "racing", "cricket", "premier league", "champions league")
    sports = [r for r in rows if any(w in str(r["category"]).lower() for w in sports_words)]
    non = [r for r in rows if r not in sports]

    def agg(rs: list[dict[str, Any]]) -> dict[str, Any]:
        return {"events": len(rs), "daily_pool_total": round(sum(r["daily_pool"] for r in rs), 2),
                "pool_with_0_makers": round(sum(r["daily_pool"] for r in rs if r["makers"] == 0), 2),
                "pool_with_1_maker": round(sum(r["daily_pool"] for r in rs if r["makers"] == 1), 2),
                "pool_with_2_or_3_makers": round(sum(r["daily_pool"] for r in rs if r["makers"] in (2, 3)), 2),
                "pool_with_4_plus_makers": round(sum(r["daily_pool"] for r in rs if r["makers"] >= 4), 2)}

    by_cat: dict[str, dict[str, Any]] = {}
    for r in rows:
        c = str(r["category"])
        by_cat.setdefault(c, {"events": 0, "daily_pool": 0.0})
        by_cat[c]["events"] += 1
        by_cat[c]["daily_pool"] = round(by_cat[c]["daily_pool"] + r["daily_pool"], 2)
    out = {
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "config": cfg,
        "all": agg(rows), "non_sports": agg(non), "sports": agg(sports),
        "by_category": dict(sorted(by_cat.items(), key=lambda kv: -kv[1]["daily_pool"])),
        "top_non_sports": sorted(non, key=lambda r: -r["daily_pool"])[:40],
        "events": rows,
        "note": "Two-sided only: each contract quoted ties up about $0.90-0.99 (bid price plus collateral for the ask). "
                "Makers = qualifying maker count reported by Gemini for the event.",
    }
    OUT.write_text(yaml.safe_dump(out, sort_keys=False, width=140, allow_unicode=True))
    calm = [r for r in non if not (r.get("recurring_minutes") and r["recurring_minutes"] <= 60)]
    makers = sorted(r["makers"] for r in calm)
    with (DATA / "gemini_lrp_history.jsonl").open("a", encoding="utf-8") as fh:  # one line per run: crowding trend
        fh.write(json.dumps({"at": out["generated"], "events": len(rows), "daily_pool": out["all"]["daily_pool_total"],
                             "calm_events": len(calm), "calm_pool": round(sum(r["daily_pool"] for r in calm), 2),
                             "calm_median_makers": makers[len(makers) // 2] if makers else None,
                             "calm_pool_0_makers": round(sum(r["daily_pool"] for r in calm if r["makers"] == 0), 2)}) + "\n")
    print(f"config {st_cfg}; events {len(rows)}; daily pools ${out['all']['daily_pool_total']:,.0f} "
          f"(non-sports ${out['non_sports']['daily_pool_total']:,.0f}); first page status {first and first['status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
