"""Find Shopify apps delisted since mid-November 2026 (IP-allowlist wave), which the Dec 14 crawl cannot see.

Public apps without an enforced IP allowlist were delisted on 2026-11-20 and will be uninstalled from every merchant
store on 2027-01-15. Their listing pages left the sitemap before the baseline crawl, so this pass:
1. lists app pages the Internet Archive captured between Oct 1 and Nov 19 (documented CDX API, collapsed by URL),
2. keeps handles missing from the baseline crawl (initiatives/scout/data/shopify_apps_*.json.gz),
3. checks each one's live page (gone, or still there but unlisted), and
4. reads the archived copy for name, developer, pricing, reviews, privacy URL and newest review.
LLM-free, polite, read-only. Contacts nobody.

    python -m initiatives.shopify_rescue.delisted [--max 4000]
Output: initiatives/shopify_rescue/data/delisted.yaml
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.parse
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from initiatives.scout.miners import shopify_apps as sa
from initiatives.shopify_rescue.contacts import parse_pointers
from initiatives.shopify_rescue.scripttags import load_apps

OUT = Path(__file__).resolve().parent / "data" / "delisted.yaml"
CDX = "https://web.archive.org/cdx/search/cdx"
HANDLE = re.compile(r"^https?://apps\.shopify\.com/([a-z0-9-]+)/?(?:\?.*)?$")
NOT_APPS = {"partners", "categories", "collections", "stories", "search", "sitemap", "login", "browse", "faq",
            "recommendations", "compare", "built-for-shopify", "shopify", "app-store", "apps"}


def cdx_pages(params: dict[str, Any]) -> int:
    st, body = sa.fetch(CDX + "?" + urllib.parse.urlencode({**params, "showNumPages": "true"}))
    try:
        return int(body.strip()) if st == 200 else 0
    except ValueError:
        return 0


def archived_handles(start: str = "20261001", end: str = "20261119") -> dict[str, str]:
    """handle -> latest archived timestamp (status 200) between start and end."""
    base = {"url": "apps.shopify.com/", "matchType": "prefix", "from": start, "to": end, "output": "json",
            "fl": "original,timestamp,statuscode", "filter": "statuscode:200", "collapse": "urlkey"}
    pages = max(1, cdx_pages(base))
    out: dict[str, str] = {}
    for page in range(pages):
        st, body = sa.fetch(CDX + "?" + urllib.parse.urlencode({**base, "page": page}))
        if st != 200 or not body.strip():
            time.sleep(5)
            continue
        try:
            rows = json.loads(body)
        except ValueError:
            continue
        for row in rows[1:] if rows and rows[0] and rows[0][0] == "original" else rows:
            m = HANDLE.match(row[0])
            if m and m.group(1) not in NOT_APPS:
                out[m.group(1)] = max(out.get(m.group(1), ""), row[1])
        time.sleep(1.5)
    return out


def probe() -> int:
    """Print raw CDX replies for a few query shapes (debugging an empty result)."""
    tries = [
        {"url": "apps.shopify.com/", "matchType": "prefix", "from": "20261001", "to": "20261119",
         "showNumPages": "true"},
        {"url": "apps.shopify.com/*", "from": "20261001", "to": "20261119", "output": "json", "limit": "20",
         "fl": "original,timestamp,statuscode"},
        {"url": "apps.shopify.com/", "matchType": "prefix", "from": "2026", "output": "json", "limit": "20",
         "fl": "original,timestamp,statuscode"},
        {"url": "apps.shopify.com/judgeme", "output": "json", "limit": "5", "fl": "original,timestamp,statuscode"},
    ]
    for t in tries:
        st, body = sa.fetch(CDX + "?" + urllib.parse.urlencode(t))
        print(json.dumps({"params": t, "status": st, "body": body[:600]}), flush=True)
        time.sleep(3)
    return 0


def main(argv: list[str] | None = None) -> int:
    if argv is None and "--probe" in sys.argv:
        return probe()
    p = argparse.ArgumentParser()
    p.add_argument("--max", type=int, default=4000)
    p.add_argument("--delay", type=float, default=1.2)
    a = p.parse_args(argv)
    archived = archived_handles()
    baseline = {x.get("handle") for x in load_apps()}
    missing = sorted(h for h in archived if h not in baseline)
    print(f"archived app pages Oct 1-Nov 19: {len(archived)}; in Dec 14 crawl: {len(baseline)}; "
          f"missing now: {len(missing)}", flush=True)
    rp, _, _ = sa.robots()
    rows = []
    for h in missing[: a.max]:
        live_url = f"{sa.BASE}/{h}"
        live_status, live_html = sa.fetch(live_url) if rp.can_fetch(sa.UA, live_url) else (None, "")
        snap = f"https://web.archive.org/web/{archived[h]}id_/{live_url}"
        st, html = sa.fetch(snap)
        unavailable = bool(re.search(r"not (currently )?available|no longer available", live_html or "", re.I))
        rec: dict[str, Any] = {"handle": h, "live_status": live_status, "live_says_unavailable": unavailable,
                               "archived_at": archived[h], "archived_status": st}
        if html:
            rec.update({k: v for k, v in sa.parse_app(live_url, html).items() if k not in ("url",)})
            rec.update(parse_pointers(html))
        rows.append(rec)
        time.sleep(a.delay)
    paid = [r for r in rows if (r.get("pricing") or "").strip().lower() not in ("", "free")]
    paid.sort(key=lambda r: -(r.get("reviews") or 0))
    out = {"generated": datetime.now(UTC).isoformat(timespec="seconds"),
           "window": "archived 2026-10-01..2026-11-19, missing from the 2026-12-14 crawl",
           "archived_handles": len(archived), "missing": len(missing), "checked": len(rows),
           "paid_with_reviews": sum(1 for r in paid if (r.get("reviews") or 0) > 0),
           "note": "Missing also includes ordinary churn (apps removed for other reasons); "
                   "live_status 404 = page gone.",
           "paid": paid, "free_or_unknown": [r for r in rows if r not in paid]}
    OUT.write_text(yaml.safe_dump(out, sort_keys=False, width=140, allow_unicode=True))
    print(f"checked {len(rows)}; paid {len(paid)}; paid with reviews {out['paid_with_reviews']}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
