"""Shopify App Store by category: how many apps each category holds and how much demand its apps show.

The store has 22,500+ apps overall, but supply is uneven. A category with few apps whose leaders carry
thousands of reviews is a gap even inside a crowded store. LLM-free, polite, public pages only.

    python -m initiatives.scout.miners.shopify_app_categories --probe   # category URLs + one saved page
    python -m initiatives.scout.miners.shopify_app_categories           # -> data/shopify_app_categories.yaml
"""
from __future__ import annotations

import argparse
import gzip
import html as htmllib
import json
import re
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import yaml

from initiatives.scout.miners.shopify_apps import BASE, fetch, robots

DATA = Path(__file__).resolve().parents[1] / "data"


def category_urls(maps: list[str], rp) -> list[str]:
    seen, queue, out = set(), list(maps) or [BASE + "/sitemap.xml"], set()
    while queue and len(seen) < 300:
        sm = queue.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        _, xml = fetch(sm)
        locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", xml)
        if "<sitemapindex" in xml:
            queue += locs
        else:
            for u in locs:
                u = htmllib.unescape(u).split("?")[0].rstrip("/")
                if re.fullmatch(r"https://apps\.shopify\.com/categories/[a-z0-9-]+(?:/[a-z0-9-]+)*", u) and rp.can_fetch("*", u):
                    out.add(u)
        time.sleep(1.0)
    return sorted(out)


def text(h: str) -> str:
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", h))).strip()


def parse_category(url: str, page: str) -> dict:
    t = text(page)
    m = re.search(r"([\d,]+)\s+apps?\b", t)
    total = int(m.group(1).replace(",", "")) if m else None
    title = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
    cards = []
    pos = [(m.start(), m.group(1)) for m in re.finditer(r'data-app-card-handle-value="([a-z0-9-]+)"', page)]
    for i, (start, handle) in enumerate(pos):
        if any(c["handle"] == handle for c in cards):
            continue
        end = pos[i + 1][0] if i + 1 < len(pos) else start + 6000
        window = text(page[start:end])
        r = re.search(r"([1-5](?:\.\d)?) out of 5 stars \(([\d,]+)\)", window)
        cards.append({"handle": handle, "rating": float(r.group(1)) if r else None,
                      "reviews": int(r.group(2).replace(",", "")) if r else 0,
                      "built_for_shopify": "Built for Shopify" in window})
    return {"url": url, "category": url.split("/categories/")[1].replace("/all", ""),
            "title": text(title.group(1)) if title else None, "apps_total": total, "cards": cards[:60]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--delay", type=float, default=1.2)
    a = ap.parse_args()
    DATA.mkdir(parents=True, exist_ok=True)
    rp, maps, _ = robots()
    cats = category_urls(maps, rp)
    print(len(cats), "category URLs")
    if a.probe or not cats:
        u = cats[0] if cats else BASE + "/categories/store-design"
        st, page = fetch(u)
        (DATA / "shopify_app_category_sample.html").write_text(page[:500000])
        print(json.dumps({"status": st, "sample": cats[:30], "parsed": parse_category(u, page)}, indent=1)[:4000])
        return 0
    # reviews per app from the full-store crawl, where available
    known = {}
    for p in sorted(DATA.glob("shopify_apps_*.json.gz")):
        with gzip.open(p, "rt") as f:
            for r in json.load(f).get("rows", []):
                if r.get("handle"):
                    known[r["handle"]] = r
    rows = []
    for u in cats:
        full = u if u.endswith("/all") else u + "/all"
        st, page = fetch(full)
        if st != 200 or not page:
            st, page = fetch(u)
        if st == 200 and page:
            rows.append(parse_category(u, page))
        time.sleep(a.delay)
    for r in rows:
        rv = [c["reviews"] for c in r["cards"]]
        r["leaders_reviews_total"] = sum(rv)
        r["leaders_reviews_median"] = statistics.median(rv) if rv else 0
        r["top_reviews"] = max(rv) if rv else 0
        r["leaders_with_fewer_than_50_reviews"] = sum(1 for x in rv if x < 50)
        launched = [known[c["handle"]].get("launched") for c in r["cards"] if c["handle"] in known]
        r["leaders_launched"] = sorted(x for x in launched if x)[:3]
        r["reviews_per_listed_app"] = round(sum(rv) / r["apps_total"], 1) if r.get("apps_total") else None
    rows.sort(key=lambda r: (r.get("apps_total") or 10**9))
    doc = {"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "categories": len(rows),
           "rows": rows}
    (DATA / "shopify_app_categories.yaml").write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=140))
    for r in rows[:40]:
        print(r["category"], r.get("apps_total"), r["top_reviews"], r["leaders_reviews_median"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
