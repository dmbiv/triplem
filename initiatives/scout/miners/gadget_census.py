"""Census of apps hosted on Gadget (gadget.dev), which shuts down on 2027-03-31 with no export path yet.

Gadget announced its wind-down on 2026-11-09 (gadget.dev/blog/gadget-wind-down): no new apps, support until
the end of 2026, platform off on 2027-03-31. Every app on it has to move or die, which makes its paid public
Shopify apps a third rescue batch for initiatives/shopify_rescue.

LLM-free. Sources:
1. Common Crawl's documented index API: every captured URL on *.gadget.app in the newest crawls. A Gadget host
   is <slug>.gadget.app (production) or <slug>--<env>.gadget.app (other environments).
2. The 2026-12-14 Shopify App Store crawl and the privacy-page pointers: listings whose privacy page or website
   sits on a Gadget host (a direct link), and listings whose handle matches a Gadget slug (a name match).

Writes initiatives/scout/data/gadget_census.yaml.
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import time
import urllib.parse
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from initiatives.shopify_rescue.delisted import cc_get
from initiatives.shopify_rescue.scripttags import load_apps

OUT = Path(__file__).resolve().parents[1] / "data" / "gadget_census.yaml"
POINTERS = Path(__file__).resolve().parents[2] / "shopify_rescue" / "data" / "pointers.json.gz"
HOST = re.compile(r"^https?://([a-z0-9-]+)\.gadget\.app(?::\d+)?(/|$)", re.I)
SKIP_SLUGS = {"www", "api", "app", "assets", "docs", "status", "cdn"}


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def slug_env(label: str) -> tuple[str, str]:
    slug, _, env = label.partition("--")
    return slug.lower(), (env or "production").lower()


def crawl_hosts(n_crawls: int = 3, max_pages: int = 40) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    st, body = cc_get("https://index.commoncrawl.org/collinfo.json")
    try:
        crawls = json.loads(body) if st == 200 else []
    except ValueError:
        crawls = []
    slugs: dict[str, dict[str, Any]] = {}
    info = []
    for c in crawls[:n_crawls]:
        api, cid = c.get("cdx-api"), c.get("id")
        if not api:
            continue
        q = {"url": "gadget.app", "matchType": "domain", "output": "json", "fl": "url,timestamp,status"}
        st, n = cc_get(api + "?" + urllib.parse.urlencode({**q, "showNumPages": "true"}))
        try:
            pages = int(json.loads(n).get("pages", 1)) if st == 200 else 0
        except (ValueError, AttributeError):
            pages = 0
        rows = 0
        for page in range(min(pages, max_pages)):
            st, txt = cc_get(api + "?" + urllib.parse.urlencode({**q, "page": page}))
            for line in txt.splitlines() if st == 200 else []:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                m = HOST.match(str(r.get("url", "")))
                if not m:
                    continue
                slug, env = slug_env(m.group(1))
                if slug in SKIP_SLUGS:
                    continue
                rows += 1
                s = slugs.setdefault(slug, {"envs": set(), "urls": 0, "last_seen": "", "sample": ""})
                s["envs"].add(env)
                s["urls"] += 1
                ts = str(r.get("timestamp", ""))
                if ts > s["last_seen"]:
                    s["last_seen"], s["sample"] = ts, str(r.get("url", ""))[:160]
            time.sleep(2.0)
        info.append({"id": cid, "pages": pages, "rows": rows})
        time.sleep(4.0)
    return slugs, info


def listing_matches(slugs: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    apps = {a.get("handle"): a for a in load_apps() if a.get("handle")}
    pointers: dict[str, dict[str, Any]] = {}
    if POINTERS.exists():
        for r in json.loads(gzip.decompress(POINTERS.read_bytes())).get("rows", []):
            pointers[r.get("handle")] = r
    by_norm: dict[str, str] = {norm(s): s for s in slugs}
    out = []
    for h, a in apps.items():
        p = pointers.get(h) or {}
        links = " ".join(str(x or "") for x in (p.get("privacy_url"), p.get("website"), a.get("privacy_host")))
        direct = re.search(r"([a-z0-9-]+)\.gadget\.app", links, re.I)
        via = None
        if direct:
            via, slug = "link", slug_env(direct.group(1))[0]
        elif a.get("gadget"):
            via, slug = "listing", ""
        elif norm(h) in by_norm and len(norm(h)) >= 6:
            via, slug = "name", by_norm[norm(h)]
        if not via:
            continue
        out.append({"handle": h, "name": a.get("name"), "developer": a.get("developer"),
                    "pricing": a.get("pricing"), "reviews": a.get("reviews") or 0, "match": via,
                    "gadget_slug": slug or None, "privacy_url": p.get("privacy_url")})
    out.sort(key=lambda r: (r["match"] != "link", -(r["reviews"] or 0)))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--crawls", type=int, default=3)
    ap.add_argument("--max-pages", type=int, default=40)
    a = ap.parse_args(argv)
    slugs, info = crawl_hosts(a.crawls, a.max_pages)
    if not slugs:
        print(json.dumps({"crawls": info}), flush=True)
        print("no Gadget hosts found (index unavailable?); keeping the previous output", flush=True)
        return 1
    matches = listing_matches(slugs)
    paid = [m for m in matches if (m.get("pricing") or "").strip().lower() not in ("", "free")]
    out = {
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "why": "Gadget shuts down 2027-03-31 (announced 2026-11-09); no export path published yet.",
        "crawls": info,
        "gadget_app_slugs": len(slugs),
        "slugs_with_production_env": sum(1 for s in slugs.values() if "production" in s["envs"]),
        "listing_matches": len(matches),
        "paid_listing_matches": len(paid),
        "paid_with_reviews": sum(1 for m in paid if m["reviews"] > 0),
        "matches": matches,
        "slugs": {k: {"envs": sorted(v["envs"]), "urls": v["urls"], "last_seen": v["last_seen"],
                      "sample": v["sample"]}
                  for k, v in sorted(slugs.items(), key=lambda kv: -kv[1]["urls"])[:3000]},
    }
    OUT.write_text(yaml.safe_dump(out, sort_keys=False, width=140, allow_unicode=True))
    print(f"gadget slugs {len(slugs)}; listing matches {len(matches)}; paid {len(paid)}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
