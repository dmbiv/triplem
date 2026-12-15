"""Static estimate for two-sided quoting on Gemini Predictions' Liquidity Rewards Program (planning, not a forecast).

Program (amended 2026-11-10, runs to 2027-10-31; developer.gemini.com/prediction-markets/liquidity-rewards-program):
  - one snapshot a minute; a maker scores only with a bid AND an ask on the same contract, each >= 100 contracts,
    own bid-ask within $0.10; order score = size / distance_from_mid ** 2 (distance floored at $0.001);
  - each event's daily pool ($10-$10,000) is split across snapshots by score; no per-participant cap;
  - Gemini publishes each event's daily pool and qualifying maker count (initiatives/scout/data/gemini_lrp.yaml).

Assumptions (there are no public books over REST, so the shares are guesses):
  - skip 5-60 minute recurring crypto price events (latency traps: zero makers for a reason) and sports (Ohio);
  - every other maker rests OTHERS contracts per side at the same distance from the mid as we do, so our share of
    an event is our size / (our size + makers * OTHERS);
  - capital per contract quoted two-sided is about $0.95 (bid price plus collateral for the ask);
  - fills and adverse selection are NOT netted here; the Kalshi shadow run is where fills get measured.

Input: initiatives/scout/data/gemini_lrp.yaml (scout miner `gemini`).
Output: initiatives/kalshi_lip/data/static_gemini.yaml
"""
from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "initiatives" / "scout" / "data" / "gemini_lrp.yaml"
OUT = Path(__file__).resolve().parent / "data" / "static_gemini.yaml"
SPORTS = ("sport", "football", "basketball", "baseball", "hockey", "soccer", "mls", "nfl", "nba", "ncaa", "tennis",
          "golf", "ufc", "mma", "boxing", "racing", "cricket", "liga", "serie a", "premier league", "bundesliga")
CAPITAL_PER_CONTRACT = 0.95


def calm_events(events: list[dict]) -> list[dict]:
    out = []
    for e in events:
        if e.get("recurring_minutes") and e["recurring_minutes"] <= 60:
            continue
        if any(w in str(e.get("category", "")).lower() for w in SPORTS):
            continue
        out.append(e)
    return out


def estimate(events: list[dict], size: int, others: int) -> dict:
    gross = sum(e["daily_pool"] * size / (size + e["makers"] * others) for e in events)
    capital = len(events) * size * CAPITAL_PER_CONTRACT
    return {"size_per_side": size, "others_per_side": others, "events": len(events),
            "gross_usd_per_day": round(gross, 2), "capital_usd": round(capital), "gross_per_capital_per_day":
            round(gross / capital, 4) if capital else None}


def budget_curve(events: list[dict], budgets: tuple[int, ...], others: int = 300, size: int = 100) -> list[dict]:
    """Fund the best pool per dollar first at the minimum size (100 per side); one quote per event."""
    ranked = sorted(events, key=lambda e: -(e["daily_pool"] * size / (size + e["makers"] * others)))
    out = []
    for b in budgets:
        n = int(b // (size * CAPITAL_PER_CONTRACT))
        chosen = ranked[:n]
        g = sum(e["daily_pool"] * size / (size + e["makers"] * others) for e in chosen)
        out.append({"capital_usd": b, "events_quoted": len(chosen), "gross_usd_per_day": round(g, 2)})
    return out


def main() -> int:
    src = yaml.safe_load(SRC.read_text())
    events = src.get("events") or []
    calm = calm_events(events)
    out = {
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "source_generated": src.get("generated"),
        "program_total_daily_pool": src["all"]["daily_pool_total"],
        "calm_non_sports": {"events": len(calm), "daily_pool": round(sum(e["daily_pool"] for e in calm), 2),
                            "median_makers": sorted(e["makers"] for e in calm)[len(calm) // 2] if calm else None},
        "scenarios": [estimate(calm, s, o) for s, o in ((100, 100), (100, 300), (500, 300), (1000, 300))],
        "by_capital_others_300": budget_curve(calm, (100, 250, 500, 1000, 2500, 5000)),
        "note": "Gross rewards before fills. Shares assume others quote the same distance from the mid; "
                "quoting tighter "
                "than others raises the share and the fill risk.",
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(yaml.safe_dump(out, sort_keys=False, width=140))
    for s in out["scenarios"]:
        print(s)
    for b in out["by_capital_others_300"]:
        print(b)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
