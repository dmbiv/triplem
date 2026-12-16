"""Monte Carlo earnings model for the live initiatives: Danny's year-one cash after platform fees and partner shares.

LLM-free. Measured inputs come from the repo (Connect targets and offers, Shopify crawl, Kalshi simulator);
everything else is an explicit assumption in ASSUME, so each number can be argued with and re-run.

    python -m initiatives.scout.earnings_sim
    # writes docs/earnings-sim.md and initiatives/scout/data/earnings_sim.yaml
"""
from __future__ import annotations

import gzip
import json
import math
import random
import statistics
from collections import defaultdict
from datetime import UTC, datetime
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
    "tips": {
        "verified_tips_per_year": (6, 24),
        "tip_leads_to_covered_action": (0.005, 0.03),    # sanctions over $1M; no public base rate for outsider tips
        "median_sanctions_usd": 10_000_000,               # lognormal, sigma 1.5
        "award_share": (0.10, 0.30),                      # FinCEN NPRM / DOJ pilot ranges
        "years_from_tip_to_payment": (3, 7),              # SEC median is several years; FinCEN rule not final
    },
    "drawback_leads": {
        "partner_pays_for_cold_leads": 0.3,               # unknown; the opportunity's first step tests this
        "leads_per_month": (20, 100),
        "lead_becomes_client": (0.01, 0.05),
        "median_refund_per_client_year": 40_000,          # lognormal, sigma 1.2
        "firm_fee_of_refund": (0.20, 0.30),
        "our_share_of_firm_fee": (0.10, 0.25),
        "months_paid_in_year_one": (3, 7),                # drawback claims pay out months after filing
    },
    "alt_data": {
        "signal_sells_in_year_one": (0.10, 0.30),
        "licenses_if_it_sells": (1, 2),
        "price_per_license_year": (25_000, 75_000),       # Neudata: most useful datasets $25k-$150k
        "months_paid_in_year_one": (1, 4),                # 6-9 months to build history and run trials
    },
    "shopify_themes": {
        "themes_submitted_year_one": (1, 3),
        "approval_chance_per_theme": (0.25, 0.50),   # strict review; Skeleton or original code only; 90-day ban after
                                                     # repeated rejections (forum 2026: second rejections are common)
        "first_listing_month": (4, 8),               # ~2 months to build, 2-4 months in review
        "months_between_themes": (2, 4),
        "sales_per_review": (20, 50),                # Impulse: ~63k live+historical stores (BuiltWith) / 1,307 reviews
        "discovery_factor": (0.4, 0.8),              # since 2026-08-27 new merchants' admin shows the free Dwell
                                                     # theme where "Explore more themes" was; AI store design grows
        "cohort_age_months": 12,                     # census ids 4000-5000 (2025 to early 2026 launches)
        "price": 300,                                # census median paid price $320
        "platform_fee": 0.15,                        # developers keep 85% of theme sales; the $1M exemption is
                                                     # apps-only (help.shopify.com/en/partners/how-to-earn, 2026-12-15)
    },
    "wix_apps": {
        "apps_built_year_one": (3, 6),               # small apps for thin jobs (size charts, options, tax, chat)
        "first_launch_month": (2, 4),                # build + Wix review (feedback within 15 business days)
        "months_between_apps": (1, 2),
        "gap_boost": (1.0, 3.0),                     # a thin job vs the average app (census: median app has 1 review)
        "installs_per_review": (40, 100),            # Wix: 2.5M app installs in 2022 vs ~114k lifetime reviews now
        "paid_conversion": (0.03, 0.10),             # freemium; 80% of Wix apps are freemium or trial
        "price_per_month": (6, 15),
        "revenue_share_year_one": 1.0,               # Wix pays developers 100% in their first year, then 80%
    },
    "gemini_twosided": {
        "start_capital": 250,                        # a second adult account, funded once; rewards are reinvested
        "realization_vs_static": (0.2, 0.6),         # static: fills not netted; makers may join or quote tighter
        "days_in_year_one": 315,                     # program terms run to 2027-10-31
    },
    "kalshi_cheap": {
        "start_capital": 250,                        # an adult's account, funded once; rewards are reinvested
        "program_survives_jan_1": (0.4, 0.8),        # LIP terms end 2027-01-01; CFTC letter 26-23 pressure
        "realization_vs_measured": (0.3, 0.8),       # competition, rule tweaks, the sim's held-constant books
        "days_live_before_jan_1": 10,                # account opened and bot approved around Dec 20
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


def tips_model():
    a = ASSUME["tips"]

    def draw(rng):
        five = 0.0
        for year in range(2):  # tips sent in years 1-2 can pay inside five years
            for _ in range(int(u(rng, a["verified_tips_per_year"]))):
                if rng.random() < u(rng, a["tip_leads_to_covered_action"]):
                    lag = u(rng, a["years_from_tip_to_payment"])
                    if year + lag <= 5:
                        sanctions = max(1_000_001, rng.lognormvariate(math.log(a["median_sanctions_usd"]), 1.5))
                        five += sanctions * u(rng, a["award_share"])
        return 0.0, five  # year one is always $0: no program pays within a year of the tip

    return draw


def drawback_model():
    a = ASSUME["drawback_leads"]

    def draw(rng):
        if rng.random() >= a["partner_pays_for_cold_leads"]:
            return 0.0
        months = u(rng, a["months_paid_in_year_one"])
        clients = sum(1 for _ in range(int(u(rng, a["leads_per_month"]) * months))
                      if rng.random() < u(rng, a["lead_becomes_client"]))
        tot = 0.0
        for _ in range(clients):
            refund = rng.lognormvariate(math.log(a["median_refund_per_client_year"]), 1.2)
            tot += refund * u(rng, a["firm_fee_of_refund"]) * u(rng, a["our_share_of_firm_fee"]) * months / 12 / 2
        return tot

    return draw


def altdata_model():
    a = ASSUME["alt_data"]

    def draw(rng):
        if rng.random() >= u(rng, a["signal_sells_in_year_one"]):
            return 0.0
        n = int(round(u(rng, a["licenses_if_it_sells"])))
        return sum(u(rng, a["price_per_license_year"]) for _ in range(n)) * u(rng, a["months_paid_in_year_one"]) / 12

    return draw


def themes_model():
    a = ASSUME["shopify_themes"]
    census = yaml.safe_load((ROOT / "initiatives/scout/data/shopify_themes.yaml").read_text())
    cohort = [(r.get("reviews") or 0) for r in census.get("rows", [])
              if r.get("price") and 4000 <= (r.get("theme_id") or 0) < 5000]
    meta = {"cohort_themes": len(cohort), "cohort_reviews_median": statistics.median(cohort) if cohort else None,
            "themes_in_store": census.get("themes"), "developers": census.get("developers")}

    def draw(rng):
        year, run_rate = 0.0, 0.0
        month = u(rng, a["first_listing_month"])
        spr = u(rng, a["sales_per_review"]) * u(rng, a["discovery_factor"])
        p = u(rng, a["approval_chance_per_theme"])
        for _ in range(int(round(u(rng, a["themes_submitted_year_one"])))):
            if month >= 12:
                break
            if rng.random() < p:
                monthly = (rng.choice(cohort) + 0.5) * spr / a["cohort_age_months"]
                net = monthly * a["price"] * (1 - a["platform_fee"])
                year += net * (12 - month)
                run_rate += net * 12
            month += u(rng, a["months_between_themes"])
        return year, run_rate

    return draw, meta


def wix_model():
    a = ASSUME["wix_apps"]
    with gzip.open(ROOT / "initiatives/scout/data/wix_apps.json.gz", "rt") as f:
        rows = json.load(f)["rows"]
    reviews = [int(r.get("reviews") or 0) for r in rows if r.get("name") and not r.get("made_by_wix")]
    meta = {"third_party_apps": len(reviews), "reviews_p50": sorted(reviews)[len(reviews) // 2],
            "reviews_p90": sorted(reviews)[int(len(reviews) * .9)]}

    def draw(rng):
        year, run_rate = 0.0, 0.0
        month = u(rng, a["first_launch_month"])
        boost, ipr = u(rng, a["gap_boost"]), u(rng, a["installs_per_review"])
        conv, price = u(rng, a["paid_conversion"]), u(rng, a["price_per_month"])
        for _ in range(int(round(u(rng, a["apps_built_year_one"])))):
            if month >= 12:
                break
            active = 12 - month
            # reviews a typical app collects in its lifetime, scaled to the months it is live in year one
            # lifetime ~3 years; 1033 = p99 cap
            installs = min(rng.choice(reviews), 1033) * boost * ipr * min(1.0, active / 36)
            paying_end = installs * conv
            year += paying_end / 2 * price * active * a["revenue_share_year_one"]  # linear ramp from zero
            run_rate += paying_end * price * 12 * 0.8
            month += u(rng, a["months_between_apps"])
        return year, run_rate

    return draw, meta


def kalshi_cheap_model():
    """Year one for the cheap-side strategy: earnings per day as a function of deployed capital, read from the
    shadow run (measured $/day per dollar for the best cheap variant) capped by the static capacity curve, with
    rewards reinvested from a small start. None until the shadow run has 24 simulated hours."""
    a = ASSUME["kalshi_cheap"]
    p = ROOT / "initiatives/kalshi_lip/data/summary.yaml"
    sp = ROOT / "initiatives/kalshi_lip/data/static_cheap.yaml"
    if not p.exists() or not sp.exists():
        return None, None
    s = yaml.safe_load(p.read_text()) or {}
    if (s.get("simulated_hours") or 0) < 24:
        return None, None
    strat = {k: v for k, v in (s.get("strategies") or {}).items() if k.startswith("cheap")}
    if not strat:
        return None, None
    days_sim = (s.get("simulated_hours") or 24) / 24

    def ret(v: dict) -> float:
        # rewards plus realized P&L plus only the losing part of open positions: a long-shot contract marked at the
        # mid of a 1-10c spread is not worth its mid, so a positive mark-to-mid is left out
        net = (v.get("rewards") or 0) + (v.get("realized_pnl") or 0) + min(0.0, v.get("unrealized_pnl_at_mid") or 0)
        capital = v.get("avg_capital_in_use") or 0
        return net / days_sim / capital if capital else -1.0

    best = max(strat.items(), key=lambda kv: ret(kv[1]))
    r_meas = ret(best[1])
    # Danny's adult account would be in Ohio, which can enforce its gambling law on Kalshi sports contracts:
    # scale the measured return by how much of the $1,000 curve survives without sports series.
    allc = ((best[1].get("by_capital_budget_ex_post") or {}).get("$1,000") or {}).get("usd_per_day") or 0.0
    nosp = ((best[1].get("by_capital_budget_ex_post_no_sports") or {}).get("$1,000") or {}).get("usd_per_day")
    sports_haircut = (nosp / allc) if (nosp is not None and allc > 0) else 1.0
    r_meas *= min(1.0, sports_haircut)
    cap_meas = best[1].get("avg_capital_in_use") or 0.0
    static = yaml.safe_load(sp.read_text()) or {}
    curve = sorted((float(b), v["usd_per_day_if_books_hold"]) for b, v in (static.get("budgets") or {}).items())
    meta = {"strategy": best[0], "measured_return_per_day": r_meas, "ohio_no_sports_factor": round(sports_haircut, 3),
            "measured_avg_capital": cap_meas,
            "measured_net_per_day": best[1].get("net_per_day"), "simulated_hours": s.get("simulated_hours")}

    def per_day(capital: float) -> float:
        # the static curve gives the shape (best markets first); the measured return caps it
        if not curve:
            return capital * r_meas
        xs = [0.0] + [c for c, _ in curve]
        ys = [0.0] + [v for _, v in curve]
        if capital >= xs[-1]:
            v = ys[-1]
        else:
            i = next(i for i in range(1, len(xs)) if xs[i] >= capital)
            v = ys[i - 1] + (ys[i] - ys[i - 1]) * (capital - xs[i - 1]) / (xs[i] - xs[i - 1])
        return min(v, capital * r_meas) if r_meas > 0 else 0.0

    def draw(rng):
        if r_meas <= 0:
            return 0.0
        real = u(rng, a["realization_vs_measured"])
        survives = rng.random() < u(rng, a["program_survives_jan_1"])
        days = 365 if survives else a["days_live_before_jan_1"]
        cap, total = float(a["start_capital"]), 0.0
        for _ in range(days):
            e = per_day(cap) * real
            total += e
            cap += e  # reinvest
        return total

    return draw, meta


def gemini_model():
    """Year one for two-sided quoting on Gemini Predictions, from the static estimate (pools and maker counts measured,
    shares assumed); rewards reinvested from a small start. None until
    initiatives/kalshi_lip/data/static_gemini.yaml exists."""
    a = ASSUME["gemini_twosided"]
    sp = ROOT / "initiatives/kalshi_lip/data/static_gemini.yaml"
    if not sp.exists():
        return None, None
    st = yaml.safe_load(sp.read_text()) or {}
    pts = [(0.0, 0.0)] + [(float(b["capital_usd"]), float(b["gross_usd_per_day"]))
                          for b in st.get("by_capital_others_300") or []]
    pts += [(float(x["capital_usd"]), float(x["gross_usd_per_day"])) for x in st.get("scenarios") or []
            if x.get("others_per_side") == 300 and x.get("size_per_side", 0) > 100]
    source = "static (others assumed at 300 contracts)"
    bp = ROOT / "initiatives/kalshi_lip/data/gemini_books.yaml"
    books = (yaml.safe_load(bp.read_text()) or {}) if bp.exists() else {}
    if books.get("by_capital_averaged"):  # measured books, averaged over at least 4 runs, replace the guess
        pts = [(0.0, 0.0)] + [(float(c["capital_usd"]), float(c["usd_per_day"])) for c in books["by_capital_averaged"]]
        source = f"book-based, mean of {books['by_capital_averaged'][0]['runs']} runs"
    pts = sorted(set(pts))
    meta = {"curve": pts, "source": source, "program_daily_pool": st.get("program_total_daily_pool"),
            "calm": st.get("calm_non_sports")}

    def per_day(capital: float) -> float:
        for (x0, y0), (x1, y1) in zip(pts, pts[1:], strict=False):
            if capital <= x1:
                return y0 + (y1 - y0) * (capital - x0) / (x1 - x0) if x1 > x0 else y1
        return pts[-1][1]

    def draw(rng):
        real = u(rng, a["realization_vs_static"])
        cap, total = float(a["start_capital"]), 0.0
        for _ in range(a["days_in_year_one"]):
            e = per_day(cap) * real
            total += e
            cap += e
        return total

    return draw, meta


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
    t_draw, d_draw, a_draw = tips_model(), drawback_model(), altdata_model()
    th_draw, th_meta = themes_model()
    wx_draw, wx_meta = wix_model()
    kc_draw, kc_meta = kalshi_cheap_model()
    gm_draw, gm_meta = gemini_model()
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
        t1, t5 = t_draw(rng)
        rows["tips_five_year_cumulative"].append(t5)
        rows["drawback_leads"].append(d_draw(rng))
        rows["alt_data"].append(a_draw(rng))
        ty, tr = th_draw(rng)
        rows["shopify_themes"].append(ty)
        rows["shopify_themes_run_rate_month_12"].append(tr)
        wy, wr = wx_draw(rng)
        rows["wix_apps"].append(wy)
        rows["wix_apps_run_rate_month_12"].append(wr)
        if kc_draw:
            rows["kalshi_cheap"].append(kc_draw(rng))
        if gm_draw:
            rows["gemini_twosided"].append(gm_draw(rng))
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
    doc = {"generated": datetime.now(UTC).isoformat(timespec="seconds"), "worlds": N,
           "year_one_usd": summ, "connect_inputs": c_meta, "theme_inputs": th_meta, "wix_inputs": wx_meta,
           "kalshi_cheap_inputs": kc_meta, "gemini_inputs": gm_meta, "assumptions": ASSUME,
           "kalshi_simulator": kalshi_measured(),
           "notes": {"tips": "no program pays within a year of a tip; the row shows five-year totals",
                     "kalshi": "live trading needs capital; see kalshi_simulator for measured $/day by budget"}}
    OUT_YAML.write_text(yaml.safe_dump(doc, sort_keys=False, width=120))
    lines = ["# Year-one earnings simulation", "",
             f"Generated {doc['generated']} from {N:,} simulated worlds (`python -m initiatives.scout.earnings_sim`).",
             "Dollars are Danny's cash in the first 12 months, after platform fees and partner shares.", "",
             "| Initiative | P10 | Median | P90 | Mean | Chance of $0 | Chance of $100K+ |",
             "|---|---|---|---|---|---|---|"]
    names = {"connect_rescue": "Atlassian Connect rescue", "shopify_rescue": "Shopify rescue",
             "total_zero_capital": "Both (no capital needed)",
             "total_if_acceptance_halved": "Both, if owners accept half as often",
             "tips_five_year_cumulative": "Sanctions/AML tips (5-year total; year one is $0)",
             "drawback_leads": "Duty drawback leads (not Go yet)",
             "alt_data": "Alt data for funds (not Go yet)",
             "shopify_themes": "Shopify Theme Store themes (new)",
             "shopify_themes_run_rate_month_12": "Shopify themes, yearly run-rate at month 12",
             "wix_apps": "Wix App Market apps for thin jobs (new)",
             "wix_apps_run_rate_month_12": "Wix apps, yearly run-rate at month 12",
             "kalshi_cheap": "Kalshi cheap-side quoting from $250, reinvested (measured)",
             "gemini_twosided": "Gemini two-sided quoting from $250, reinvested (static estimate)"}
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
