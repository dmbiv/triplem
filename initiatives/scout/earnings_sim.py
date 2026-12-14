"""Monte Carlo earnings model for the live initiatives: Danny's year-one cash after platform fees and partner shares.

LLM-free. Measured inputs come from the repo (Connect targets and offers, Shopify crawl, Kalshi simulator);
everything else is an explicit assumption in ASSUME, so each number can be argued with and re-run.

    python -m initiatives.scout.earnings_sim      # writes docs/earnings-sim.md and initiatives/scout/data/earnings_sim.yaml
"""
from __future__ import annotations

import gzip
import json
import math
import random
import statistics
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
OUT_MD = ROOT / "docs" / "earnings-sim.md"
OUT_YAML = ROOT / "initiatives" / "scout" / "data" / "earnings_sim.yaml"
N = 20000

# Each entry: (low, high) for a uniform draw per simulated world, or a fixed value. Sources in the comments.
ASSUME = {
    "connect": {
        "paid_fraction_of_installs": (0.30, 0.60),   # Cloud Free-plan sites (<=10 users) get paid apps free
        "median_users_per_paying_site": 25,          # lognormal, sigma 1.0
        "vendor_accepts_handover": (0.05, 0.20),     # cold offer to a vendor that stopped shipping; no hard data
        "vendor_accepts_comigration": (0.02, 0.08),
        "revenue_kept_through_move": (0.60, 0.95),   # some sites churn at Connect end of support (2027-01-31)
        "months_paid_in_year_one": (7, 10),          # offers Dec 16, transfers in Jan-Feb
        "our_share_handover": 0.75,                  # seller keeps 25% of net for 24 months (offers.json terms)
        "our_share_comigration": 0.25,               # 25% of gross for 36 months (offers.json terms)
        "platform_fee": 0.0,                         # Forge partners pay 0% on the first $1M lifetime (from 2026-01-01)
    },
    "shopify": {
        "paid_apps_that_miss_deadlines_and_reach_us": (150, 600),  # Letsmetrix: 594 delistings in Q2 2026 alone
        "median_monthly_gross_per_app": 250,         # lognormal, sigma 1.6 (crawl: median app has 0 reviews, p90 32)
        "owner_accepts_handover": (0.015, 0.05),
        "owner_accepts_comigration": (0.01, 0.03),
        "revenue_kept": (0.40, 0.85),                # delisted apps get no new installs; 403s from 2027-04-01
        "months_paid_in_year_one": (5, 9),
        "our_share_handover": 0.75,
        "our_share_comigration": 0.25,
        "platform_fee": 0.0,                         # Shopify takes 0% of a new partner's first $1M lifetime
    },
}


def u(rng, v):
    return rng.uniform(*v) if isinstance(v, tuple) else v


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, max(0, int(q * (len(xs) - 1))))]


def tier_price(tiers, users):
    tiers = sorted(tiers or [], key=lambda x: x["users"])
    if not tiers:
        return 0.0
    for t in tiers:
        if t["users"] >= users:
            return t["amount"] * 12 / max(t.get("months") or 12, 1)
    t = tiers[-1]
    return t["amount"] * 12 / max(t.get("months") or 12, 1) * users / t["users"]


def connect_model():
    t = yaml.safe_load((ROOT / "initiatives/connect_rescue/data/targets.yaml").read_text())["rows"]
    offers = json.loads((ROOT / "outputs/connect_rescue/2026-12-14/offers.json").read_text())["offers"]
    by_url = {r["url"]: r for r in t}
    vendors = []
    for o in offers:
        apps = [by_url[a["url"]] for a in o["apps"] if a["url"] in by_url]
        if apps:
            vendors.append(apps)
    a = ASSUME["connect"]

    def draw(rng):
        paid = u(rng, a["paid_fraction_of_installs"])
        ph, pc = u(rng, a["vendor_accepts_handover"]), u(rng, a["vendor_accepts_comigration"])
        keep, months = u(rng, a["revenue_kept_through_move"]), u(rng, a["months_paid_in_year_one"])
        total, apps_won = 0.0, 0
        for apps in vendors:
            x = rng.random()
            share = a["our_share_handover"] if x < ph else a["our_share_comigration"] if x < ph + pc else 0.0
            if not share:
                continue
            for r in apps:
                sites = r["installs"] * paid
                users = min(2000, max(3, rng.lognormvariate(math.log(a["median_users_per_paying_site"]), 1.0)))
                gross = sites * tier_price(r.get("price_tiers"), users)
                total += gross * (1 - a["platform_fee"]) * share * keep * months / 12
                apps_won += 1
        return total, apps_won

    return draw, {"vendors_offered": len(vendors), "apps_offered": sum(len(v) for v in vendors),
                  "installs_offered": sum(r["installs"] for v in vendors for r in v)}


def shopify_model():
    a = ASSUME["shopify"]

    def draw(rng):
        n = int(u(rng, a["paid_apps_that_miss_deadlines_and_reach_us"]))
        ph, pc = u(rng, a["owner_accepts_handover"]), u(rng, a["owner_accepts_comigration"])
        keep, months = u(rng, a["revenue_kept"]), u(rng, a["months_paid_in_year_one"])
        total, won = 0.0, 0
        for _ in range(n):
            x = rng.random()
            share = a["our_share_handover"] if x < ph else a["our_share_comigration"] if x < ph + pc else 0.0
            if not share:
                continue
            g = rng.lognormvariate(math.log(a["median_monthly_gross_per_app"]), 1.6)
            total += g * 12 * (1 - a["platform_fee"]) * share * keep * months / 12
            won += 1
        return total, won

    return draw, {}


def kalshi_measured():
    p = ROOT / "initiatives/kalshi_lip/data/summary.yaml"
    if not p.exists():
        return None
    s = yaml.safe_load(p.read_text()) or {}
    if (s.get("simulated_hours") or 0) < 24:
        return {"note": f"only {s.get('simulated_hours', 0)} simulated hours so far; numbers after 24h"}
    return {k: v.get("by_capital_budget_ex_post") for k, v in (s.get("strategies") or {}).items()} | {
        "net_per_day": {k: v.get("net_per_day") for k, v in (s.get("strategies") or {}).items()},
        "simulated_hours": s.get("simulated_hours")}


def run():
    rng = random.Random(20261214)
    c_draw, c_meta = connect_model()
    s_draw, _ = shopify_model()
    rows = defaultdict(list)
    wins = defaultdict(list)
    for _ in range(N):
        c, cw = c_draw(rng)
        s, sw = s_draw(rng)
        rows["connect_rescue"].append(c)
        rows["shopify_rescue"].append(s)
        rows["total_zero_capital"].append(c + s)
        wins["connect_rescue"].append(cw)
        wins["shopify_rescue"].append(sw)
    summ = {}
    for k, xs in rows.items():
        summ[k] = {"p10": round(pct(xs, 0.10)), "p50": round(pct(xs, 0.50)), "p90": round(pct(xs, 0.90)),
                   "mean": round(statistics.fmean(xs)), "p_zero": round(sum(1 for x in xs if x <= 0) / len(xs), 3),
                   "p_over_100k": round(sum(1 for x in xs if x >= 100000) / len(xs), 3)}
        if k in wins:
            summ[k]["apps_won_p50"] = pct(wins[k], 0.5)
    # sensitivity: halve every acceptance rate (the least-grounded inputs)
    saved = {k: dict(v) for k, v in ASSUME.items()}
    for k in ("vendor_accepts_handover", "vendor_accepts_comigration"):
        lo, hi = ASSUME["connect"][k]
        ASSUME["connect"][k] = (lo / 2, hi / 2)
    for k in ("owner_accepts_handover", "owner_accepts_comigration"):
        lo, hi = ASSUME["shopify"][k]
        ASSUME["shopify"][k] = (lo / 2, hi / 2)
    rng2 = random.Random(7)
    c2, _ = connect_model()
    s2, _ = shopify_model()
    half = sorted(c2(rng2)[0] + s2(rng2)[0] for _ in range(N // 4))
    ASSUME.clear()
    ASSUME.update(saved)
    summ["total_if_acceptance_halved"] = {"p10": round(pct(half, 0.1)), "p50": round(pct(half, 0.5)),
                                          "p90": round(pct(half, 0.9)), "mean": round(statistics.fmean(half)),
                                          "p_zero": round(sum(1 for x in half if x <= 0) / len(half), 3),
                                          "p_over_100k": round(sum(1 for x in half if x >= 100000) / len(half), 3)}
    doc = {"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "worlds": N,
           "year_one_usd": summ, "connect_inputs": c_meta, "assumptions": ASSUME,
           "kalshi_simulator": kalshi_measured(),
           "not_modeled_yet": {"tips (SEC/DOJ/FinCEN)": "awards pay 3-7 years after a tip; year one is $0",
                               "duty drawback leads, alt data": "not marked Go"}}
    OUT_YAML.write_text(yaml.safe_dump(doc, sort_keys=False, width=120))
    lines = ["# Year-one earnings simulation", "",
             f"Generated {doc['generated']} from {N:,} simulated worlds (`python -m initiatives.scout.earnings_sim`).",
             "Dollars are Danny's cash in the first 12 months, after platform fees and partner shares.", "",
             "| Initiative | P10 | Median | P90 | Mean | Chance of $0 | Chance of $100K+ |",
             "|---|---|---|---|---|---|---|"]
    names = {"connect_rescue": "Atlassian Connect rescue", "shopify_rescue": "Shopify rescue",
             "total_zero_capital": "Both (no capital needed)",
             "total_if_acceptance_halved": "Both, if owners accept half as often"}
    for k, v in summ.items():
        lines.append(f"| {names[k]} | ${v['p10']:,} | ${v['p50']:,} | ${v['p90']:,} | ${v['mean']:,} | "
                     f"{v['p_zero']:.0%} | {v['p_over_100k']:.0%} |")
    lines += ["", "Assumptions and measured inputs: initiatives/scout/data/earnings_sim.yaml."]
    OUT_MD.write_text("\n".join(lines) + "\n")
    return doc


if __name__ == "__main__":
    d = run()
    print(yaml.safe_dump(d["year_one_usd"], sort_keys=False))
    print(d["connect_inputs"])
