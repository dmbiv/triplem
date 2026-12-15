"""Ranked at-risk list for the Shopify rescue: smaller paid apps whose script tags still load on live stores.

Script tags stop running on storefronts on 2027-03-01. This joins the storefront scan (scripttags_summary.yaml)
with the full App Store crawl and keeps paid apps from vendors under ~2,000 total reviews that are not obviously
funded or public companies, ranked by how many sampled top-1M Shopify stores still load their scripts.
LLM-free. Contacts nobody.

    python -m initiatives.shopify_rescue.at_risk
Output: initiatives/shopify_rescue/data/at_risk.yaml
"""
from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import yaml

from initiatives.shopify_rescue.scripttags import SUMMARY, load_apps

OUT = Path(__file__).resolve().parent / "data" / "at_risk.yaml"
VENDOR_REVIEW_CAP = 2000
# Public or well-funded companies: not rescue targets (they will migrate, and would not hand an app over).
FUNDED = ["klaviyo", "gorgias", "yotpo", "trustpilot", "attentive", "rebuy", "recharge", "global-e", "signifyd",
          "nofraud", "route", "smile", "loox", "weglot", "lucky orange", "adroll", "hubspot", "snap inc", "rakuten",
          "shareasale", "mailchimp", "intuit", "elfsight", "shiprocket", "govx", "redo", "rise.ai", "aftership",
          "automizely", "pushowl", "brevo", "stamped", "richpanel", "okendo", "judge.me", "postscript", "privy",
          "omnisend", "tidio", "zendesk", "sezzle", "afterpay", "klarna", "affirm", "paypal", "google", "meta",
          "tiktok", "pinterest", "bold commerce", "zipify", "pagefly", "gempages", "shogun", "vitals", "searchanise",
          "algolia", "nosto", "trusted shops", "growave", "junip", "reviews.io", "riskified", "intercom", "gelato",
          "zonos", "recart", "mulberry", "corso", "webkul", "charles", "angler", "sprii", "shipup", "salesfire",
          "shoppinggives", "zakeke", "octane", "hulkapps", "hulk apps", "channel corp", "common ninja",
          "bluecore", "yottaa", "sailthru", "zeta", "mirasvit", "pushalert", "mageworx", "spurit",
          "activecampaign", "shiphero", "ecocart", "findify", "bloomreach"]


def is_paid(pricing: str | None) -> bool:
    return (pricing or "").strip().lower() not in ("free", "")


def main() -> None:
    summary = yaml.safe_load(SUMMARY.read_text())
    apps = {a.get("handle"): a for a in load_apps()}
    dev_reviews: Counter = Counter()
    dev_apps: Counter = Counter()
    for a in apps.values():
        dev_reviews[a.get("developer")] += a.get("reviews") or 0
        dev_apps[a.get("developer")] += 1
    rows = []
    for r in summary["top"]:
        if not r["apps"]:
            continue
        a = apps.get(r["apps"][0]["handle"], r["apps"][0])
        dev = a.get("developer") or ""
        rows.append({
            "script_domain": r["script_domain"], "sampled_stores": r["stores"], "match": r["match"],
            "app": a.get("name"), "url": f"https://apps.shopify.com/{a.get('handle')}", "developer": dev,
            "pricing": a.get("pricing"), "app_reviews": a.get("reviews"), "vendor_reviews": dev_reviews.get(dev, 0),
            "vendor_apps": dev_apps.get(dev, 0), "support_email": (a.get("support_emails") or [None])[0],
            "privacy_host": a.get("privacy_host"),
            "excluded": ("free app" if not is_paid(a.get("pricing")) else
                         "large vendor" if dev_reviews.get(dev, 0) >= VENDOR_REVIEW_CAP else
                         "funded or public" if any(w in dev.lower() for w in FUNDED) else None),
        })
    keep = [x for x in rows if not x["excluded"]]
    all_apps = list(apps.values())
    out = {
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "deadline": "script tags stop running on storefronts 2027-03-01",
        "crawl": {"apps": len(all_apps), "with_a_paid_plan": sum(1 for a in all_apps if is_paid(a.get("pricing"))),
                  "pure_free": sum(1 for a in all_apps if (a.get("pricing") or "").strip().lower() == "free"),
                  "zero_reviews": sum(1 for a in all_apps if not a.get("reviews")),
                  "total_reviews": sum(a.get("reviews") or 0 for a in all_apps),
                  "gadget_linked": sum(1 for a in all_apps if a.get("gadget"))},
        "scan": {k: summary.get(k) for k in ("scanned", "reached", "shopify_stores", "stores_with_script_tags",
                                             "script_domains", "matched_to_app_listing")},
        "gadget_script_hosts_seen": len(summary.get("gadget_script_hosts") or {}),
        "matched_rows": len(rows),
        "kept": len(keep), "kept_domain_matches": sum(1 for x in keep if x["match"] == "domain"),
        "note": "sampled_stores counts stores among the Tranco top-1M sites only; real installs are higher. "
                "'name token' matches are weaker than 'domain' matches and need a human look.",
        "at_risk": keep,
        "excluded": [x for x in rows if x["excluded"]],
    }
    OUT.write_text(yaml.safe_dump(out, sort_keys=False, width=140, allow_unicode=True))
    print(f"at_risk: {len(keep)} kept of {len(rows)} matched ({out['kept_domain_matches']} domain matches)")


if __name__ == "__main__":
    main()
