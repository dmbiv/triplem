"""WooCommerce.com Marketplace census: products, vendors, prices, ratings, reviews, categories, last update.

LLM-free, polite, public pages only (sitemaps from robots.txt, then each product page). Used to measure whether
the Woo Marketplace (4M+ stores, Woo bills merchants and pays vendors 70%) is under-supplied by category.

    python -m initiatives.scout.miners.woo_marketplace --probe   # robots, sitemaps, one product page
    python -m initiatives.scout.miners.woo_marketplace           # every product page -> data/woo_marketplace.yaml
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
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import yaml

DATA = Path(__file__).resolve().parents[1] / "data"
UA = "triplem-scout/1.0 (research; polite crawler)"
ROOT = "https://woocommerce.com"


def fetch(url: str, tries: int = 3) -> tuple[int, str]:
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/xml,*/*"})
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read(5_000_000)
                if url.endswith(".gz"):
                    raw = gzip.decompress(raw)
                return r.status, raw.decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and i < tries - 1:
                time.sleep(15 * (i + 1))
                continue
            return e.code, ""
        except Exception:  # noqa: BLE001 - network errors are retried, then reported as 0
            time.sleep(3 * (i + 1))
    return 0, ""


def text(h: str) -> str:
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", h))).strip()


def product_urls() -> list[str]:
    _, robots = fetch(ROOT + "/robots.txt")
    maps = re.findall(r"(?im)^sitemap:\s*(\S+)", robots) or [ROOT + "/sitemap_index.xml", ROOT + "/sitemap.xml"]
    seen, urls, queue = set(), set(), list(maps)
    while queue and len(seen) < 200:
        m = queue.pop(0)
        if m in seen:
            continue
        seen.add(m)
        _, xml = fetch(m)
        for loc in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", xml):
            loc = htmllib.unescape(loc)
            if loc.endswith(".xml") or loc.endswith(".xml.gz"):
                if re.search(r"product|sitemap_index|sitemap\.xml$", loc) and "post-sitemap" not in loc:
                    queue.append(loc)
            elif re.match(re.escape(ROOT) + r"/products/[a-z0-9-]+/?$", loc):
                urls.add(loc.rstrip("/") + "/")
        time.sleep(0.5)
    return sorted(urls)


def parse(url: str, page: str) -> dict:
    row: dict = {"url": url, "slug": url.rstrip("/").rsplit("/", 1)[-1]}
    for m in re.finditer(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page, re.S):
        try:
            d = json.loads(m.group(1))
        except ValueError:
            continue
        items = d.get("@graph", [d]) if isinstance(d, dict) else d
        for x in items if isinstance(items, list) else [items]:
            if not isinstance(x, dict):
                continue
            t = x.get("@type")
            if t == "Product" or (isinstance(t, list) and "Product" in t):
                row["name"] = x.get("name")
                ar = x.get("aggregateRating") or {}
                row["rating"] = float(ar["ratingValue"]) if ar.get("ratingValue") else None
                rc = ar.get("reviewCount") or ar.get("ratingCount")
                row["reviews"] = int(rc) if rc else 0
                off = x.get("offers") or {}
                off = off[0] if isinstance(off, list) and off else off
                if isinstance(off, dict):
                    p = off.get("price") or off.get("lowPrice")
                    row["price"] = float(p) if p not in (None, "") else None
                b = x.get("brand") or {}
                row["vendor"] = b.get("name") if isinstance(b, dict) else b
            if t == "BreadcrumbList":
                names = [i.get("name") or (i.get("item") or {}).get("name") for i in x.get("itemListElement", [])
                         if isinstance(i, dict)]
                row["breadcrumbs"] = [n for n in names if n]
    t = text(page)
    m = re.search(r"Last [Uu]pdate[d]?:?\s*([A-Z][a-z]+ \d{1,2},? \d{4}|\d{4}-\d{2}-\d{2})", t)
    row["last_updated"] = m.group(1) if m else None
    m = re.search(r"Version:?\s*([0-9][0-9.]*)", t)
    row["version"] = m.group(1) if m else None
    m = re.search(r"(?:Developed by|Developer:?|Vendor:?)\s*([A-Z][^|·•]{1,60}?)(?:\s{2}|Documentation|Version|Last|$)", t)
    if m and not row.get("vendor"):
        row["vendor"] = m.group(1).strip()
    m = re.search(r"(\$\s?[\d,]+(?:\.\d\d)?)\s*(?:annually|/ ?year|per year|billed annually)", t)
    if m and not row.get("price"):
        row["price"] = float(re.sub(r"[^\d.]", "", m.group(1)))
    row["free"] = bool(re.search(r"\bFree\b(?! trial)", t[:3000])) and not row.get("price")
    crumbs = [c for c in (row.get("breadcrumbs") or []) if c]
    # Marketplace > WooCommerce extensions > Conversion > Recovering orders > <product>
    path = crumbs[1:-1] if len(crumbs) > 2 else []
    row["categories"] = [" > ".join(path[:2])] if len(path) >= 2 else [" > ".join(path)] if path else []
    row["subcategory"] = " > ".join(path[:3]) if len(path) >= 3 else None
    return row


def summarize(rows: list[dict]) -> dict:
    paid = [r for r in rows if (r.get("price") or 0) > 0]
    by_cat = defaultdict(list)
    for r in rows:
        for c in r.get("categories") or ["(none)"]:
            by_cat[c].append(r)
        if r.get("subcategory"):
            by_cat[r["subcategory"]].append(r)
    cats = {}
    for c, rs in by_cat.items():
        rv = [r.get("reviews") or 0 for r in rs]
        cats[c] = {"products": len(rs), "paid": sum(1 for r in rs if (r.get("price") or 0) > 0),
                   "reviews_total": sum(rv), "reviews_per_product": round(sum(rv) / len(rs), 1),
                   "median_price": statistics.median([r["price"] for r in rs if r.get("price")]) if any(
                       r.get("price") for r in rs) else None}
    vend = Counter(r.get("vendor") for r in rows if r.get("vendor"))
    rv = sorted(r.get("reviews") or 0 for r in rows)
    return {"products": len(rows), "paid": len(paid),
            "median_price": statistics.median([r["price"] for r in paid]) if paid else None,
            "reviews_total": sum(rv), "reviews_median": rv[len(rv) // 2] if rv else None,
            "reviews_p90": rv[int(len(rv) * 0.9)] if rv else None,
            "vendors": len(vend), "top_vendors": vend.most_common(15),
            "woo_built": sum(1 for r in rows if (r.get("vendor") or "").lower().startswith(("woo", "automattic"))),
            "categories": dict(sorted(cats.items(), key=lambda kv: -kv[1]["products"]))}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--delay", type=float, default=1.0)
    ap.add_argument("--max", type=int, default=4000)
    a = ap.parse_args()
    DATA.mkdir(parents=True, exist_ok=True)
    urls = product_urls()
    if a.probe or not urls:
        st, page = fetch(urls[0]) if urls else fetch(ROOT + "/products/woocommerce-subscriptions/")
        (DATA / "woo_probe.json").write_text(json.dumps({"product_urls": len(urls), "sample": urls[:20],
                                                         "status": st, "parsed": parse(urls[0] if urls else "x", page),
                                                         "head": page[:4000]}, indent=1, default=str))
        print(len(urls), "product URLs")
        return 0
    rows = []
    for u in urls[: a.max]:
        st, page = fetch(u)
        if st == 200 and page:
            rows.append(parse(u, page))
        time.sleep(a.delay)
    doc = {"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), **summarize(rows),
           "rows": sorted(rows, key=lambda r: -(r.get("reviews") or 0))}
    (DATA / "woo_marketplace.yaml").write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=120))
    print({k: v for k, v in doc.items() if k not in ("rows", "categories")})
    return 0


if __name__ == "__main__":
    sys.exit(main())
