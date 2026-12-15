"""Where is the Wix App Market thin? Reads data/wix_apps.json.gz (from miners/wix_apps.py) and writes
data/wix_gaps.yaml: supply and demand per category, and per merchant job that is popular on Shopify.

Demand proxy: reviews. Supply: third-party apps. A gap is a job with few or weak (low-rated, stale) Wix apps
while the same job carries thousands of reviews on Shopify.

    python -m initiatives.scout.wix_gaps
"""
from __future__ import annotations

import gzip
import json
import re
import statistics
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import yaml

DATA = Path(__file__).resolve().parent / "data"

# Jobs merchants buy apps for on Shopify (keyword patterns matched against app name + teaser).
JOBS = {
    "product reviews": r"\breview",
    "upsell / cross-sell": r"upsell|cross[- ]?sell|frequently bought",
    "bundles": r"\bbundle",
    "subscriptions / recurring orders": r"subscription|recurring",
    "loyalty / rewards / referrals": r"loyalty|reward|referral|points",
    "wishlist": r"wish ?list",
    "back in stock / waitlist": r"back in stock|restock|waitlist|wait list",
    "pre-orders": r"pre-?order",
    "size charts / fit": r"size chart|size guide|fit finder",
    "product options / personalization": r"product option|custom field|personali[sz]|engrav|variant option",
    "age verification": r"age verif",
    "cookie consent / privacy": r"cookie|gdpr|consent|ccpa",
    "translation / multilingual": r"translat|multilingual|language",
    "currency conversion": r"currency",
    "shipping rates / labels": r"shipping|label|fulfil",
    "returns / exchanges": r"return|exchange|rma",
    "order tracking": r"track(ing)? (order|shipment|package)|order track",
    "invoices / PDF documents": r"invoice|receipt|packing slip|pdf",
    "tax / VAT compliance": r"\btax|vat\b",
    "inventory / stock sync": r"inventory|stock sync|warehouse",
    "dropshipping / print on demand": r"dropship|print on demand|\bpod\b",
    "B2B / wholesale": r"wholesale|b2b|bulk order|net terms|quote",
    "bookings / appointments": r"booking|appointment|schedul|reservation",
    "forms / quotes": r"\bform|quote request",
    "popups / email capture": r"pop-?up|email capture|newsletter|spin",
    "email / SMS marketing": r"email marketing|sms|text message|klaviyo|mailchimp",
    "SEO": r"\bseo\b|meta tag|schema|sitemap",
    "accessibility": r"accessib|ada\b|wcag",
    "countdown / urgency": r"countdown|timer|urgency|scarcity",
    "trust badges / social proof": r"trust badge|social proof|sales pop|recent sales",
    "live chat / helpdesk": r"live chat|chatbot|helpdesk|help desk|support ticket",
    "FAQ": r"\bfaq",
    "store locator": r"store locator|locator|find a store",
    "gift cards / store credit": r"gift card|store credit",
    "affiliate program": r"affiliate",
    "digital downloads / licenses": r"digital download|license key|digital product",
    "product feeds / marketplaces": r"google shopping|product feed|amazon|ebay|etsy|marketplace sync",
    "analytics / pixels": r"analytics|pixel|tracking pixel|conversion api",
    "image / media optimization": r"image optim|compress|lazy load|video",
    "custom pricing / discounts": r"discount|tiered pricing|volume pricing|price rule|coupon",
}


def load() -> list[dict]:
    p = DATA / "wix_apps.json.gz"
    with gzip.open(p, "rt") as f:
        d = json.load(f)
    return d["rows"] if isinstance(d, dict) and "rows" in d else d


def is_paid(r: dict) -> bool:
    plans = r.get("plans") or []
    if isinstance(plans, list) and any((p.get("price") or 0) > 0 for p in plans if isinstance(p, dict)):
        return True
    if (r.get("price") or 0) and float(r.get("price") or 0) > 0:
        return True
    paid_types = ("PAID", "PREMIUM", "FREEMIUM", "FREE_PLAN_AVAILABLE")
    return (r.get("pricing_type") or "").upper() in paid_types and not r.get("free_only")


def main() -> int:
    rows = [r for r in load() if r.get("name")]
    third = [r for r in rows if not r.get("made_by_wix")]
    out = {"generated": datetime.now(UTC).isoformat(timespec="seconds"), "apps": len(rows),
           "third_party": len(third), "made_by_wix": len(rows) - len(third),
           "with_reviews": sum(1 for r in third if (r.get("reviews") or 0) > 0),
           "reviews_total_third_party": sum(r.get("reviews") or 0 for r in third)}
    rv = sorted(r.get("reviews") or 0 for r in third)
    out["third_party_reviews_p50_p90_p99"] = (
        [rv[len(rv) // 2], rv[int(len(rv) * .9)], rv[int(len(rv) * .99)]] if rv else None)
    cats = defaultdict(list)
    for r in third:
        for c in r.get("categories") or ["(none)"]:
            cats[c if isinstance(c, str) else str(c)].append(r)
    out["categories"] = {c: {"apps": len(rs), "reviews": sum(r.get("reviews") or 0 for r in rs),
                             "reviews_per_app": round(sum(r.get("reviews") or 0 for r in rs) / len(rs), 1),
                             "top": [(r.get("reviews") or 0, r["name"], r.get("rating")) for r in
                                     sorted(rs, key=lambda r: -(r.get("reviews") or 0))[:3]]}
                         for c, rs in sorted(cats.items(), key=lambda kv: -sum(r.get("reviews") or 0 for r in kv[1]))}
    jobs = {}
    for job, pat in JOBS.items():
        rx = re.compile(pat, re.I)
        hits = [r for r in third if rx.search(f"{r.get('name', '')} {r.get('teaser', '')}")]
        rs = [r.get("reviews") or 0 for r in hits]
        rated = [r.get("rating") for r in hits if r.get("rating")]
        top = sorted(hits, key=lambda r: -(r.get("reviews") or 0))[:3]
        jobs[job] = {"apps": len(hits), "reviews": sum(rs), "best_reviews": max(rs) if rs else 0,
                     "median_rating": round(statistics.median(rated), 2) if rated else None,
                     "top": [(r.get("reviews") or 0, r["name"], r.get("rating"), r.get("developer")) for r in top]}
    out["jobs"] = dict(sorted(jobs.items(), key=lambda kv: kv[1]["apps"]))
    (DATA / "wix_gaps.yaml").write_text(yaml.safe_dump(out, sort_keys=False, allow_unicode=True, width=140))
    print(yaml.safe_dump({k: v for k, v in out.items() if k not in ("categories", "jobs")}, sort_keys=False))
    for job, v in out["jobs"].items():
        print(f"{job:38s} apps={v['apps']:4d} reviews={v['reviews']:6d} best={v['best_reviews']:5d} "
              f"rating={v['median_rating']} top={[t[1][:28] for t in v['top']]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
