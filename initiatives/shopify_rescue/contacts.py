"""Keep a public pointer to every paid Shopify app's owner before the Jan 1 delistings take listing pages down.

Listing pages say "App support provided by <developer>" but show no email (support sits behind a merchant login),
so the baseline crawl has no contacts. This pass keeps the public pointers instead: the privacy-policy URL on the
developer's own site, the developer's App Store partner page and any website link. It stores no email addresses
(the repo is public). An offer batch resolves the published business contact from the privacy page of the few
vendors it actually needs. LLM-free, robots-checked, paced, resumable; most-reviewed apps first.

    python -m initiatives.shopify_rescue.contacts [--min-reviews 1] [--minutes 300] [--delay 1.0]
Output: initiatives/shopify_rescue/data/pointers.json.gz
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from html import unescape
from pathlib import Path
from typing import Any

from initiatives.scout.miners import shopify_apps as sa
from initiatives.shopify_rescue.scripttags import load_apps

OUT = Path(__file__).resolve().parent / "data" / "pointers.json.gz"
FREE_ONLY = {"free", ""}


def _href_before(html: str, label: str) -> str | None:
    for m in re.finditer(r'href="(https?://[^"]+)"[^>]*>\s*' + re.escape(label) + r"\s*</a>", html):
        url = unescape(m.group(1))
        if "shopify.com/legal" not in url:
            return url
    return None


MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"


def latest_review(html: str) -> str | None:
    """Newest review date shown on the listing (a lower bound on recent merchant activity), ISO date or None."""
    i = html.find("Reviews (")
    if i < 0:
        i = html.find("reviews")
    if i < 0:
        return None
    seg = html[i:]
    launched = re.search(r"Launched\s+(" + MONTHS + r") \d{1,2}, \d{4}", html)
    skip = launched.group(0).split("Launched")[-1].strip() if launched else None
    dates = []
    for m in re.finditer(r"\b(" + MONTHS + r") (\d{1,2}), (\d{4})\b", seg):
        txt = m.group(0)
        if txt == skip:
            continue
        try:
            dates.append(datetime.strptime(txt, "%B %d, %Y").date())
        except ValueError:
            continue
    return max(dates).isoformat() if dates else None


REPLY = re.compile(r"replied\s+(?:on\s+)?(" + MONTHS + r") (\d{1,2}), (\d{4})")


def review_activity(html: str) -> dict[str, str | None]:
    """Newest merchant review and newest developer reply on a reviews page (or listing), as ISO dates."""
    launched = re.search(r"Launched\s+(" + MONTHS + r") \d{1,2}, \d{4}", html)
    skip = {launched.start(1)} if launched else set()
    reply_spans = {m.start(1) for m in REPLY.finditer(html)}
    reviews, replies = [], []
    for m in re.finditer(r"\b(" + MONTHS + r") (\d{1,2}), (\d{4})\b", html):
        if m.start(1) in skip:
            continue
        try:
            d = datetime.strptime(m.group(0), "%B %d, %Y").date()
        except ValueError:
            continue
        (replies if m.start(1) in reply_spans else reviews).append(d)
    return {"latest_review": max(reviews).isoformat() if reviews else None,
            "latest_reply": max(replies).isoformat() if replies else None}


def parse_pointers(html: str) -> dict[str, Any]:
    partner = re.search(r'href="(https://apps\.shopify\.com/partners/[a-z0-9-]+)', html)
    support = re.search(r"App support provided by\s+(.+?)\.?\s*</p>", html, re.S)
    return {
        "privacy_url": _href_before(html, "Privacy policy"),
        "website": _href_before(html, "Website") or _href_before(html, "Developer website"),
        "partner_url": partner.group(1) if partner else None,
        "support_by": re.sub(r"\s+", " ", unescape(support.group(1))).strip() if support else None,
        "latest_review": latest_review(html),
    }


def targets(min_reviews: int, vendor_cap: int = 2000) -> list[dict[str, Any]]:
    """Paid apps with merchants, from vendors small enough to be rescue targets (under ~2,000 reviews in total)."""
    apps = load_apps()
    vendor = Counter()
    for x in apps:
        vendor[x.get("developer")] += x.get("reviews") or 0
    keep = [x for x in apps if x.get("handle") and (x.get("pricing") or "").strip().lower() not in FREE_ONLY
            and (x.get("reviews") or 0) >= min_reviews and vendor[x.get("developer")] < vendor_cap]
    return sorted(keep, key=lambda x: -(x.get("reviews") or 0))


def load_done() -> dict[str, dict[str, Any]]:
    if not OUT.exists():
        return {}
    try:
        with gzip.open(OUT, "rt", encoding="utf-8") as fh:
            return {r["handle"]: r for r in json.load(fh).get("rows", []) if r.get("status") in (200, 404, 410)}
    except (OSError, ValueError):
        return {}


def save(rows: dict[str, dict[str, Any]], total: int, final: bool) -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    stamp = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    with gzip.open(tmp, "wt", encoding="utf-8") as fh:
        json.dump({"generated": stamp, "targets": total, "complete": final, "rows": list(rows.values())}, fh)
    tmp.replace(OUT)


def at_risk_pass(delay: float) -> int:
    """Re-read only the at-risk apps (data/at_risk.yaml): pointers and newest review -> at_risk_activity.yaml."""
    import yaml

    base = Path(__file__).resolve().parent / "data"
    ar = yaml.safe_load((base / "at_risk.yaml").read_text())
    rp, _, _ = sa.robots()
    out = []
    for row in ar.get("at_risk", []):
        url = row["url"]
        if not rp.can_fetch(sa.UA, url):
            continue
        status, html = sa.fetch(url)
        rec = {"app": row["app"], "developer": row["developer"], "sampled_stores": row["sampled_stores"],
               "match": row["match"], "status": status}
        if html:
            rec.update(parse_pointers(html))
        out.append(rec)
        time.sleep(delay)
    (base / "at_risk_activity.yaml").write_text(yaml.safe_dump(
        {"generated": datetime.now(UTC).isoformat(timespec="seconds"), "apps": out}, sort_keys=False, width=140))
    stale = [r for r in out if r.get("latest_review") and r["latest_review"] < "2026-01-01"]
    print(f"at-risk apps read: {len(out)}; newest review before 2026: {len(stale)}")
    return 0


def activity_pass(min_reviews: int, minutes: float, delay: float) -> int:
    """Newest merchant review and developer reply for paid apps with at least min_reviews reviews, read from the
    reviews page sorted newest first (the listing if robots.txt says no). Updates data/pointers.json.gz in place;
    resumable. A quiet vendor (nothing since mid-2025) is the January token wave's likeliest casualty."""
    with gzip.open(OUT, "rt", encoding="utf-8") as fh:
        blob = json.load(fh)
    rows = {r["handle"]: r for r in blob.get("rows", []) if r.get("handle")}
    todo = sorted((r for r in rows.values() if r.get("status") == 200 and (r.get("reviews") or 0) >= min_reviews
                   and not r.get("activity_checked")), key=lambda r: -(r.get("reviews") or 0))
    print(f"paid apps with >= {min_reviews} reviews still to check: {len(todo)}", flush=True)
    rp, _, _ = sa.robots()
    stop_at = time.monotonic() + minutes * 60
    done = 0
    for r in todo:
        if time.monotonic() > stop_at:
            print("time cap reached; checkpoint saved, rerun to resume", flush=True)
            break
        h = r["handle"]
        url = f"{sa.BASE}/{h}/reviews?sort_by=newest"
        if not rp.can_fetch(sa.UA, url):
            url = f"{sa.BASE}/{h}"
            if not rp.can_fetch(sa.UA, url):
                continue
        status, html = sa.fetch(url)
        act = review_activity(html) if html else {"latest_review": None, "latest_reply": None}
        if act["latest_review"] and (r.get("latest_review") or "") > act["latest_review"]:
            act["latest_review"] = r["latest_review"]
        r.update(act)
        r["activity_checked"] = datetime.now(UTC).date().isoformat()
        r["activity_status"] = status
        done += 1
        if done % 200 == 0:
            save(rows, blob.get("targets") or len(rows), final=bool(blob.get("complete")))
            print(f"  {done}/{len(todo)}", flush=True)
        time.sleep(delay)
    save(rows, blob.get("targets") or len(rows), final=bool(blob.get("complete")))
    quiet = [r for r in rows.values() if r.get("activity_checked") and (r.get("latest_review") or "") < "2025-07-01"
             and (r.get("latest_reply") or "") < "2025-07-01"]
    print(f"checked {done}; quiet since mid-2025 (no review, no reply): {len(quiet)}", flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--at-risk", action="store_true", help="only the at-risk list, to a separate file")
    p.add_argument("--activity", action="store_true", help="newest review and reply for paid apps (pointers file)")
    p.add_argument("--min-reviews", type=int, default=1)
    p.add_argument("--minutes", type=float, default=300)
    p.add_argument("--delay", type=float, default=1.0)
    a = p.parse_args(argv)
    if a.at_risk:
        return at_risk_pass(a.delay)
    if a.activity:
        return activity_pass(a.min_reviews, a.minutes, a.delay)
    todo = targets(a.min_reviews)
    rows = load_done()
    print(f"paid apps with >= {a.min_reviews} reviews: {len(todo)}; already done: {len(rows)}", flush=True)
    rp, _, _ = sa.robots()
    stop_at = time.monotonic() + a.minutes * 60
    fetched = 0
    for app in todo:
        h = app["handle"]
        if h in rows:
            continue
        if time.monotonic() > stop_at:
            print("time cap reached; checkpoint saved, rerun to resume", flush=True)
            break
        url = f"{sa.BASE}/{h}"
        if not rp.can_fetch(sa.UA, url):
            continue
        status, html = sa.fetch(url)
        row = {"handle": h, "status": status, "name": app.get("name"), "developer": app.get("developer"),
               "reviews": app.get("reviews"), "pricing": app.get("pricing")}
        if html:
            row.update(parse_pointers(html))
        rows[h] = row
        fetched += 1
        if fetched % 200 == 0:
            save(rows, len(todo), final=False)
            print(f"  {len(rows)}/{len(todo)}", flush=True)
        time.sleep(a.delay)
    complete = all(t["handle"] in rows for t in todo)
    save(rows, len(todo), final=complete)
    got = [r for r in rows.values() if r.get("privacy_url")]
    print(f"done {len(rows)}/{len(todo)} (complete={complete}); with a privacy URL: {len(got)}; "
          f"gone (404/410): {sum(1 for r in rows.values() if r.get('status') in (404, 410))}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
