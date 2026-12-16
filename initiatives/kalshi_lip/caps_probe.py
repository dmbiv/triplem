"""Probe: do Kalshi's liquidity programs cap what one account can earn? (documented public endpoint, read-only)

Kalshi's API reference now lists max_reward_per_account on each incentive program. The simulator does not apply
it, so this pulls every active liquidity program and summarizes the field against period_reward (both in
centi-cents per the docs). Writes initiatives/kalshi_lip/data/caps_probe.yaml.

    python -m initiatives.kalshi_lip.caps_probe
"""

from __future__ import annotations

import statistics
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import yaml

from initiatives.kalshi_lip.collect import get, num

OUT = Path(__file__).resolve().parent / "data" / "caps_probe.yaml"


def main() -> int:
    rows, cursor = [], None
    for _ in range(20):
        d = get("/incentive_programs", {"status": "active", "limit": 10000, "cursor": cursor}) or {}
        rows += d.get("incentive_programs") or []
        cursor = d.get("next_cursor")
        if not cursor:
            break
    liq = [p for p in rows if p.get("incentive_type") == "liquidity" and not p.get("paid_out")]
    keys = Counter(k for p in liq for k in p)
    capped = [p for p in liq if p.get("max_reward_per_account") not in (None, 0, "0")]
    ratios = [num(p["max_reward_per_account"]) / num(p["period_reward"]) for p in capped if num(p.get("period_reward"))]
    pool = sum(num(p.get("period_reward")) for p in liq) / 10000
    out = {
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "active_liquidity_programs": len(liq),
        "fields_seen": dict(keys),
        "programs_with_cap": len(capped),
        "pool_usd_all_active": round(pool, 2),
        "cap_over_pool": {"min": round(min(ratios), 4), "median": round(statistics.median(ratios), 4),
                          "max": round(max(ratios), 4)} if ratios else None,
        "examples": [{k: p.get(k) for k in ("market_ticker", "period_reward", "max_reward_per_account",
                                             "target_size_fp", "start_date", "end_date")} for p in capped[:15]],
    }
    OUT.write_text(yaml.safe_dump(out, sort_keys=False, width=140))
    print(yaml.safe_dump({k: v for k, v in out.items() if k != "examples"}, sort_keys=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
