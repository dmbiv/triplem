"""Shopify rescue offers: resolve each target vendor's published contact, then draft one email per vendor.

Targets: paid apps from data/delisted.yaml that are no longer listed (live page gone or unlisted) and had merchant
reviews, newest first by reviews. Contacts come only from the vendor's own published privacy policy (the URL the
listing pointed to); nobody is scraped beyond that page. Drafts are deterministic (no LLM) and never claim why an
app left the store: Shopify's January rules are stated as rules, with the IP-allowlist uninstall date as a
condition. Danny sends them himself.

    python -m initiatives.shopify_rescue.offers --resolve        # GitHub Actions: fetch privacy pages -> contacts
    python -m initiatives.shopify_rescue.offers [--date D]       # drafts -> outputs/shopify_rescue/<D>/
"""
from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from initiatives.shopify_rescue.at_risk import FUNDED

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = HERE / "data"
CONTACTS = DATA / "offer_contacts.yaml"
SIGNATURE = "Danny Beyerbach\n" + (
    "Waveletic LLC, " + (yaml.safe_load((Path(__file__).resolve().parents[2] / "initiatives" / "connect_rescue"
                                         / "settings.yaml").read_text()).get("mailing_address") or "Cincinnati, Ohio"))
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
JUNK = re.compile(r"\.(png|jpe?g|gif|svg|webp)$|example\.|sentry|wixpress|domain\.com|email\.com|yourdomain|"
                  r"^(ir|investor|investors|press|media|careers|jobs|hr)@", re.I)
MIN_REVIEWS = 3
QUIET_BEFORE = "2025-07-01"  # no merchant review in roughly the last 18 months


def registrable(host: str) -> str:
    parts = host.lower().removeprefix("www.").split(".")
    return ".".join(parts[-3:]) if len(parts) > 2 and parts[-2] in ("co", "com", "org", "net") else ".".join(parts[-2:])


def storefront_footprint() -> dict[str, int]:
    """Registrable script domain -> sampled top-1M stores still loading it (data/scripttags_summary.yaml)."""
    p = DATA / "scripttags_summary.yaml"
    if not p.exists():
        return {}
    out: dict[str, int] = {}
    for r in yaml.safe_load(p.read_text()).get("top", []):
        k = registrable(r["script_domain"])
        out[k] = out.get(k, 0) + int(r.get("stores") or 0)
    return out


def targets() -> list[dict[str, Any]]:
    """Batch 1: paid apps no longer listed that had merchant reviews, from two sources: crawled pages that carry the
    exact delisted notice (v2 crawl) and archived apps whose page is gone (data/delisted.yaml). Live storefront
    footprint first where we can see it, then reviews."""
    from initiatives.shopify_rescue.scripttags import load_apps

    foot = storefront_footprint()
    notice = DATA / "delisted_notice.yaml"
    details = {r["handle"]: r for r in ((yaml.safe_load(notice.read_text()) or {}).get("apps") or [])} \
        if notice.exists() else {}
    rows = [{**r, **{k: v for k, v in details.get(r.get("handle"), {}).items() if v not in (None, "")}}
            for r in load_apps() if r.get("delisted_notice")]
    seen = {r.get("handle") for r in rows}
    p = DATA / "delisted.yaml"
    d = (yaml.safe_load(p.read_text()) or {}) if p.exists() else {}
    rows += [r for r in d.get("paid", []) if r.get("handle") not in seen]
    seen |= {r.get("handle") for r in rows}
    # Paid apps the weekly sitemap diff caught leaving the store (data/removed.yaml). Their privacy URL comes from
    # the pointers kept before the listings went away.
    rm = DATA / "removed.yaml"
    removed = [r for r in ((yaml.safe_load(rm.read_text()) or {}).get("removed") or [])
               if r.get("paid") and r.get("handle") not in seen] if rm.exists() else []
    if removed:
        ptr = DATA / "pointers.json.gz"
        pointers = {r.get("handle"): r for r in json.loads(gzip.decompress(ptr.read_bytes())).get("rows", [])} \
            if ptr.exists() else {}
        for r in removed:
            pr = pointers.get(r["handle"]) or {}
            rows.append({**r, "live_status": 404, "privacy_url": r.get("privacy_url") or pr.get("privacy_url"),
                         "latest_review": r.get("latest_review") or pr.get("latest_review")})
    out = []
    for r in rows:
        if (r.get("pricing") or "").strip().lower() in ("", "free", "free to install"):
            continue
        # A page that is gone, or one carrying the exact notice, counts. The old loose 'not available' check matched
        # hidden text on live listings (Kaching Bundles, 7,122 reviews, on 2026-12-15), so it is not used.
        unlisted = r.get("delisted_notice") or r.get("live_status") in (404, 410)
        if unlisted and (r.get("reviews") or 0) >= MIN_REVIEWS and r.get("developer") \
                and not any(w in (r.get("developer") or "").lower() for w in FUNDED):
            host = re.sub(r"^https?://([^/]+).*$", r"\1", r.get("privacy_url") or "")
            out.append({**r, "sampled_stores": foot.get(registrable(host), 0) if host else 0})
    return sorted(out, key=lambda r: (-(r.get("sampled_stores") or 0), -(r.get("reviews") or 0)))


def quiet_script_tag_targets() -> list[dict[str, Any]]:
    """Listed paid apps whose script tags still load on sampled stores; newest review older than QUIET_BEFORE."""
    p = DATA / "at_risk_activity.yaml"
    if not p.exists():
        return []
    out = []
    for r in yaml.safe_load(p.read_text()).get("apps", []):
        if any(w in (r.get("developer") or "").lower() for w in FUNDED):
            continue
        if r.get("latest_review") and r["latest_review"] < QUIET_BEFORE and r.get("privacy_url") \
                and r.get("match") == "domain":
            out.append({"handle": (r.get("partner_url") or r["app"]).rsplit("/", 1)[-1], "name": r["app"],
                        "developer": r.get("developer"), "privacy_url": r["privacy_url"],
                        "latest_review": r["latest_review"], "sampled_stores": r.get("sampled_stores"),
                        "group": "script_tags"})
    return sorted(out, key=lambda r: -(r.get("sampled_stores") or 0))


QUIET_MIN_REVIEWS = 20
BATCH3_CAP = 45  # 125 quiet vendors after the full crawl; top 45 by reviews keeps the send under ~20 minutes


def quiet_vendor_targets() -> list[dict[str, Any]]:
    """Batch 3: listed paid apps with 20+ reviews whose listing shows no merchant review and no developer reply since
    QUIET_BEFORE (data/pointers.json.gz after `contacts --activity`), one app per vendor, most reviews first. An
    app nobody has touched since mid-2025 is the likeliest to miss the January 1 token deadline."""
    p = DATA / "pointers.json.gz"
    if not p.exists():
        return []
    best: dict[str, dict[str, Any]] = {}
    for r in json.loads(gzip.decompress(p.read_bytes())).get("rows", []):
        if r.get("status") != 200 or not r.get("activity_checked") or (r.get("reviews") or 0) < QUIET_MIN_REVIEWS:
            continue
        if not r.get("latest_review") or r["latest_review"] >= QUIET_BEFORE \
                or (r.get("latest_reply") or "") >= QUIET_BEFORE:
            continue
        if not r.get("privacy_url") or any(w in (r.get("developer") or "").lower() for w in FUNDED):
            continue
        if (r.get("pricing") or "").strip().lower() in ("free", "free to install"):
            continue  # no Shopify-billed plan, so nothing to share; any billing happens off Shopify
        dev = r.get("developer") or r["handle"]
        if dev not in best or (r.get("reviews") or 0) > (best[dev].get("reviews") or 0):
            best[dev] = r
    top = sorted(best.values(), key=lambda r: -(r.get("reviews") or 0))[:BATCH3_CAP]
    return [{**r, "group": "quiet"} for r in top]


def cf_decode(hexstr: str) -> str:
    """Cloudflare email obfuscation (data-cfemail)."""
    key = int(hexstr[:2], 16)
    return "".join(chr(int(hexstr[i:i + 2], 16) ^ key) for i in range(2, len(hexstr), 2))


def emails_in(html: str, prefer_host: str | None) -> list[str]:
    found = {e.lower().rstrip(".") for e in EMAIL.findall(html)}
    found |= {cf_decode(h).lower() for h in re.findall(r'data-cfemail="([0-9a-f]+)"', html)}
    found = {e for e in found if not JUNK.search(e) and "shopify" not in e}
    host = (prefer_host or "").lower().removeprefix("www.")
    base = ".".join(host.split(".")[-2:]) if host else ""
    def rank(e: str) -> tuple[bool, int, str]:
        own = bool(base) and (e.endswith("@" + base) or e.endswith("." + base))
        local = e.split("@")[0]
        business = ("support", "hello", "contact", "info", "help", "sales", "partner", "business", "team", "apps")
        last = ("privacy", "dpo", "legal", "gdpr", "abuse", "noreply", "no-reply")
        kind = 0 if local.startswith(business) else 2 if local.startswith(last) else 1
        return (not own, kind, e)

    return sorted(found, key=rank)


def resolve() -> int:
    from initiatives.scout.miners import shopify_apps as sa

    out = {}
    for r in targets() + quiet_script_tag_targets() + quiet_vendor_targets():
        url = r.get("privacy_url")
        if not url:
            continue
        st, html = sa.fetch(url)
        host = re.sub(r"^https?://([^/]+).*$", r"\1", url)
        out[r["handle"]] = {"privacy_url": url, "status": st, "emails": emails_in(html or "", host)[:3]}
        time.sleep(1.0)
    CONTACTS.write_text(yaml.safe_dump({"contacts": out}, sort_keys=False, width=140))
    print(f"resolved {sum(1 for v in out.values() if v['emails'])} of {len(out)} vendors with a privacy page")
    return 0


def body_for(apps: list[dict[str, Any]], terms: dict[str, Any]) -> str:
    names = [a["name"].split(":")[0].split("‑")[0].strip() for a in apps]
    what = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    it, its = ("it", "its") if len(apps) == 1 else ("them", "their")
    is_ = "isn't" if len(apps) == 1 else "aren't"
    h, c = terms["handover"], terms["comigration"]
    return (
        f"Hi,\n\n{what} {is_} listed on the Shopify App Store right now, and Shopify's January rules could cost "
        f"{its} merchants: public apps without an enforced IP allowlist are uninstalled from every store on January "
        f"15, apps still on non-expiring offline tokens are delisted on January 1 and lose API access on April 1, "
        f"and storefront apps need a network access declaration by January 1. I'd like to make sure {its} merchants "
        f"keep a working app.\n\n"
        f"Two options, whichever suits you better:\n\n"
        f"1. Hand {it} over. Shopify Partner Support moves an app between Partner organizations on request. You'd "
        f"receive {int(h['seller_share_of_net'] * 100)}% of {its} net revenue for {h['months']} months, with nothing "
        f"to do after a short handover (code, any data export, answers to a few questions). We make the January "
        f"changes and look after the merchants from then on.\n\n"
        f"2. Keep {it}, and we do the work. We make the January and March changes (IP allowlist, network access, "
        f"expiring tokens, and theme app extensions before script tags stop on March 1) under your Partner account, "
        f"for {int(c['waveletic_share_of_gross'] * 100)}% of {its} revenue for {c['months']} months.\n\n"
        f"If either works, a one-line reply is enough and I'll send a one-page term sheet. If it's not for you, "
            f"say so and I won't write again.\n\n{SIGNATURE}\n")


def body_script_tags(app: dict[str, Any], terms: dict[str, Any]) -> str:
    name = app["name"].split(":")[0].split("‑")[0].strip()
    h, c = terms["handover"], terms["comigration"]
    return (
        f"Hi,\n\n{name} still loads through script tags on {app['sampled_stores']} of the larger Shopify stores we "
        f"checked. Shopify stops running script tags on storefronts on March 1, and from January 1 it delists "
        f"storefront apps that haven't declared their network access. I'd like to make sure those merchants keep a "
        f"working app.\n\n"
        f"Two options, whichever suits you better:\n\n"
        f"1. Hand it over. Shopify Partner Support moves an app between Partner organizations on request. You'd "
        f"receive {int(h['seller_share_of_net'] * 100)}% of its net revenue for {h['months']} months, with nothing to "
        f"do after a short handover. We move it to a theme app extension and look after the merchants from then on."
        f"\n\n"
        f"2. Keep it, and we do the work. We make the move to a theme app extension, the network access declaration "
        f"and the January token changes under your Partner account, for "
        f"{int(c['waveletic_share_of_gross'] * 100)}% of its revenue for {c['months']} months.\n\n"
        f"If either works, a one-line reply is enough and I'll send a one-page term sheet. If it's not for you, "
            f"say so and I won't write again.\n\n{SIGNATURE}\n")


def body_quiet(app: dict[str, Any], terms: dict[str, Any]) -> str:
    name = app["name"].split(":")[0].split("‑")[0].strip()
    h, c = terms["handover"], terms["comigration"]
    return (
        f"Hi,\n\n{name} has {app.get('reviews')} merchant reviews on the Shopify App Store, and Shopify's next "
        f"deadlines are close: public apps still on non-expiring offline tokens are delisted on January 1 and lose "
        f"Admin API access on April 1, storefront apps need a network access declaration by January 1, and script "
        f"tags stop running on March 1. If {name} still needs any of these changes, I'd like to make sure its "
        f"merchants keep a working app.\n\n"
        f"Two options, whichever suits you better:\n\n"
        f"1. Hand it over. Shopify Partner Support moves an app between Partner organizations on request. You'd "
        f"receive {int(h['seller_share_of_net'] * 100)}% of its net revenue for {h['months']} months, with nothing to "
        f"do after a short handover. We make the changes and look after the merchants from then on.\n\n"
        f"2. Keep it, and we do the work. We make the January and March changes under your Partner account, for "
        f"{int(c['waveletic_share_of_gross'] * 100)}% of its revenue for {c['months']} months.\n\n"
        f"If either works, a one-line reply is enough and I'll send a one-page term sheet. If it's not for you, "
            f"say so and I won't write again.\n\n{SIGNATURE}\n")


def build(day: str) -> list[dict[str, Any]]:
    terms = yaml.safe_load((ROOT / "initiatives" / "connect_rescue" / "settings.yaml").read_text())
    contacts = (yaml.safe_load(CONTACTS.read_text()) or {}).get("contacts", {}) if CONTACTS.exists() else {}
    from initiatives.connect_rescue.offers import offered_before

    sent_before = offered_before("shopify_rescue", day)
    groups: dict[str, list[dict[str, Any]]] = {}
    for r in targets():
        c = contacts.get(r["handle"]) or {}
        if c.get("emails") and c["emails"][0].lower() not in sent_before:
            groups.setdefault(c["emails"][0], []).append(r)
    offers = []
    for email, apps in groups.items():
        offers.append({"to": email, "vendor": apps[0].get("developer"), "batch": 1,
                       "apps": [{"name": a["name"], "reviews": a.get("reviews"), "pricing": a.get("pricing"),
                                 "latest_review": a.get("latest_review"), "handle": a["handle"],
                                 "note": f"{a.get('reviews') or 0} reviews" + (
                                     f", on {a['sampled_stores']} sampled stores" if a.get("sampled_stores") else "")}
                                for a in apps],
                       "installs": sum(a.get("reviews") or 0 for a in apps),  # reviews stand in for installs
                       "subject": f"{apps[0]['name'].split(':')[0].strip()} and Shopify's January deadlines",
                       "body": body_for(apps, terms)})
    taken = {o["to"] for o in offers} | sent_before
    for r in quiet_script_tag_targets():
        c = contacts.get(r["handle"]) or {}
        if not c.get("emails") or c["emails"][0] in taken:
            continue
        taken.add(c["emails"][0])
        offers.append({"to": c["emails"][0], "vendor": r.get("developer"), "batch": 2,
                       "apps": [{"name": r["name"], "sampled_stores": r["sampled_stores"],
                                 "latest_review": r["latest_review"],
                                 "note": f"script tags on {r['sampled_stores']} sampled stores; newest review "
                                         f"{r['latest_review']}"}],
                       "installs": r["sampled_stores"],
                       "subject": f"{r['name'].split(':')[0].strip()} and Shopify's script tag cutoff",
                       "body": body_script_tags(r, terms)})
    for r in quiet_vendor_targets():
        c = contacts.get(r["handle"]) or {}
        if not c.get("emails") or c["emails"][0] in taken:
            continue
        taken.add(c["emails"][0])
        offers.append({"to": c["emails"][0], "vendor": r.get("developer"), "batch": 3,
                       "apps": [{"name": r["name"], "reviews": r.get("reviews"), "pricing": r.get("pricing"),
                                 "latest_review": r.get("latest_review"), "latest_reply": r.get("latest_reply"),
                                 "handle": r["handle"],
                                 "note": f"{r.get('reviews')} reviews; newest review {r.get('latest_review')}"}],
                       "installs": r.get("reviews") or 0,
                       "subject": f"{r['name'].split(':')[0].strip()} and Shopify's January token deadline",
                       "body": body_quiet(r, terms)})
    offers.sort(key=lambda o: (o["batch"], -o["installs"]))
    out = ROOT / "outputs" / "shopify_rescue" / day
    out.mkdir(parents=True, exist_ok=True)
    (out / "offers.json").write_text(json.dumps({"date": day, "terms": {k: terms[k] for k in ("handover",
                                     "comigration")}, "offers": offers}, indent=1), encoding="utf-8")
    md = [f"# Shopify rescue offers ({day})\n",
          "Sent by Danny from his own mail. Batch 1: paid apps that left the App Store after mid-November and had "
          "merchant reviews (the IP-allowlist uninstall on 2027-01-15 is the deadline), ranked by reviews. Batch 2: "
          "listed paid apps from quiet vendors whose script tags still load on sampled stores (delisting 2027-01-01 "
          "without a network access declaration; script tags stop 2027-03-01), ranked by stores. Batch 3: listed "
          "paid apps with 20+ reviews whose vendor shows no merchant review and no reply since mid-2025 (the "
          "non-expiring token delisting on 2027-01-01 is the clock), ranked by reviews.\n"]
    for o in offers:
        unit = "sampled stores" if o["batch"] == 2 else "reviews"
        md.append(f"## Batch {o['batch']}: {o['vendor']} ({o['installs']} {unit})\n\nTo: {o['to']}\n"
                  f"Subject: {o['subject']}\n\n"
                  f"```\n{o['body']}```\n")
    (out / "offers.md").write_text("\n".join(md), encoding="utf-8")
    return offers


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--resolve", action="store_true")
    p.add_argument("--date", default=date.today().isoformat())
    a = p.parse_args(argv)
    if a.resolve:
        return resolve()
    offers = build(a.date)
    print(f"{len(offers)} offers -> outputs/shopify_rescue/{a.date}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
