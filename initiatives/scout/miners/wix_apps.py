"""Wix App Market census: how many third-party apps, in which categories, with how much demand (reviews).

LLM-free, polite, public pages only. Used to measure whether Wix (6M+ premium sites, 100% revenue share in a
developer's first year, then 80%) is under-supplied compared with the Shopify App Store.

    python -m initiatives.scout.miners.wix_apps --probe      # robots, sitemaps, one category and one app page
    python -m initiatives.scout.miners.wix_apps --full       # every app page in the sitemaps -> data/wix_apps.json.gz
"""
from __future__ import annotations

import argparse
import gzip
import html as htmllib
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
UA = "triplem-scout/1.0 (research; polite crawler)"
ROOT = "https://www.wix.com"


def fetch(url: str, tries: int = 3) -> tuple[int, str]:
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/xml,*/*"})
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read(4_000_000)
                if url.endswith(".gz"):
                    raw = gzip.decompress(raw)
                return r.status, raw.decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and i < tries - 1:
                time.sleep(15 * (i + 1))
                continue
            return e.code, ""
        except Exception:
            time.sleep(3 * (i + 1))
    return 0, ""


def sitemap_urls(start: list[str], limit: int = 200) -> list[str]:
    seen, out, queue = set(), [], list(start)
    while queue and len(seen) < limit:
        u = queue.pop(0)
        if u in seen:
            continue
        seen.add(u)
        st, txt = fetch(u)
        if st != 200:
            continue
        locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", txt)
        for loc in locs:
            loc = htmllib.unescape(loc)
            if loc.endswith(".xml") or "sitemap" in loc.split("/")[-1]:
                if "app-market" in loc or "app_market" in loc or len(seen) < 3:
                    queue.append(loc)
            elif "/app-market/" in loc:
                out.append(loc)
        time.sleep(0.5)
    return sorted(set(out))


def page_state(page: str) -> dict:
    """Wix inlines page data as window.__NAME__ = JSON.parse(__decodeBase64('...'))."""
    import base64
    out = {}
    for name, b64 in re.findall(r"window\.(__[A-Z0-9_]+__)\s*=\s*JSON\.parse\(__decodeBase64\('([A-Za-z0-9+/=]+)'\)\)", page):
        try:
            out[name] = json.loads(base64.b64decode(b64).decode("utf-8", "replace"))
        except (ValueError, UnicodeDecodeError):
            continue
    return out


def find_keys(obj, keys, path="", hits=None, depth=0):
    hits = [] if hits is None else hits
    if depth > 12 or len(hits) > 200:
        return hits
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in keys and not isinstance(v, (dict, list)):
                hits.append((path + "/" + k, v))
            find_keys(v, keys, path + "/" + k, hits, depth + 1)
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:50]):
            find_keys(v, keys, f"{path}[{i}]", hits, depth + 1)
    return hits


def parse_app(url: str, page: str) -> dict:
    row = {"url": url, "slug": url.rstrip("/").rsplit("/", 1)[-1]}
    stt = page_state(page)
    for q in (stt.get("__REACT_QUERY_STATE__") or {}).get("queries", []):
        key = (q.get("queryKey") or [""])[0]
        data = (q.get("state") or {}).get("data") or {}
        if isinstance(key, str) and key.startswith("app-page-") and isinstance(data, dict) and data.get("app"):
            app = data["app"]
            rev = app.get("reviews") or {}
            comp = app.get("company") or {}
            pr = app.get("pricing") or {}
            plans = pr.get("plans") or pr.get("pricingPlans") or []
            row.update({"id": app.get("id"), "name": app.get("name"), "teaser": app.get("shortDescription"),
                        "reviews": rev.get("totalCount"), "rating": rev.get("averageRating"),
                        "developer": comp.get("name"), "developer_site": comp.get("website"),
                        "developer_slug": comp.get("slug"),
                        "premium_required": ((app.get("installation") or {}).get("requirements") or {}).get("premiumSite"),
                        "built_in": (app.get("installation") or {}).get("isBuiltIn"),
                        "pricing_keys": sorted(pr.keys())[:12],
                        "pricing_type": pr.get("type") or pr.get("pricingType") or pr.get("label"),
                        "free_plan": pr.get("isFreePlanAvailable") or pr.get("freePlanAvailable"),
                        "trial_days": pr.get("trialDays") or pr.get("freeTrialDays"),
                        "plans": len(plans) if isinstance(plans, list) else None,
                        "categories": [c.get("slug") if isinstance(c, dict) else c
                                       for c in (app.get("categories") or app.get("subCategories") or [])][:6],
                        "made_by_wix": (comp.get("slug") or "").lower() in ("wix", "wix-com") or
                                       (comp.get("name") or "").lower().startswith("wix")})
            return row
    want = {"averageRating", "totalReviews", "reviewsCount", "totalCount", "rating", "name", "appName",
            "companyName", "developerName", "pricingType", "type", "installs", "totalInstalls", "category",
            "slug", "teaser", "isWixApp", "freeTrialDays", "price", "currency", "publishedDate", "createdDate"}
    hits = find_keys(stt, want)
    row["_state_hits"] = [(p, (str(v)[:80])) for p, v in hits[:60]]
    for m in re.finditer(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page, re.S):
        try:
            d = json.loads(m.group(1))
        except ValueError:
            continue
        for x in d if isinstance(d, list) else [d]:
            if not isinstance(x, dict):
                continue
            if x.get("@type") in ("SoftwareApplication", "WebApplication", "Product"):
                row["name"] = x.get("name")
                ar = x.get("aggregateRating") or {}
                row["rating"] = ar.get("ratingValue")
                row["reviews"] = ar.get("reviewCount") or ar.get("ratingCount")
                row["category"] = x.get("applicationCategory")
                off = x.get("offers") or {}
                if isinstance(off, list) and off:
                    off = off[0]
                row["price"] = off.get("price") if isinstance(off, dict) else None
                au = x.get("author") or x.get("publisher") or {}
                row["developer"] = au.get("name") if isinstance(au, dict) else None
    if not row.get("name"):
        m = re.search(r"<title>(.*?)</title>", page, re.S)
        row["name"] = htmllib.unescape(m.group(1)).strip() if m else None
    if row.get("reviews") is None:
        m = re.search(r'"reviewsCount"\s*:\s*(\d+)', page) or re.search(r'"numberOfReviews"\s*:\s*(\d+)', page)
        row["reviews"] = int(m.group(1)) if m else None
    if row.get("rating") is None:
        m = re.search(r'"averageRating"\s*:\s*([\d.]+)', page)
        row["rating"] = float(m.group(1)) if m else None
    m = re.search(r'"teaser"\s*:\s*"([^"]{0,300})"', page)
    row["teaser"] = m.group(1) if m else None
    for key in ("pricingLabel", "pricingType", "priceLabel"):
        m = re.search(rf'"{key}"\s*:\s*"([^"]{{0,60}})"', page)
        if m:
            row["pricing"] = m.group(1)
            break
    m = re.search(r'"(?:companyName|developerName|vendorName)"\s*:\s*"([^"]{0,120})"', page)
    if m and not row.get("developer"):
        row["developer"] = m.group(1)
    cats = re.findall(r'/app-market/category/([a-z0-9-]+)', page)
    row["category_links"] = sorted(set(cats))[:6]
    row["made_by_wix"] = bool(re.search(r'[Mm]ade by Wix|"isWixApp"\s*:\s*true|"developer"\s*:\s*"Wix', page))
    return row


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--probe", action="store_true")
    g.add_argument("--full", action="store_true")
    ap.add_argument("--delay", type=float, default=1.0)
    ap.add_argument("--max", type=int, default=3000)
    a = ap.parse_args(argv)
    DATA.mkdir(parents=True, exist_ok=True)
    st, robots = fetch(ROOT + "/robots.txt")
    maps = re.findall(r"(?im)^sitemap:\s*(\S+)", robots)
    guesses = [ROOT + "/app-market/sitemap.xml", ROOT + "/sitemap.xml", ROOT + "/app-market/sitemap_index.xml"]
    urls = sitemap_urls([m for m in maps if "app" in m.lower()] + guesses)
    app_urls = [u for u in urls if re.search(r"/app-market/(web-solution|apps?)/", u)] or \
               [u for u in urls if "/app-market/" in u and "/category/" not in u and "/collection/" not in u]
    if a.probe:
        st_c, cat = fetch(ROOT + "/app-market/category/marketing")
        sample = app_urls[:1] or ["https://www.wix.com/app-market/web-solution/fera-reviews"]
        st_a, page = fetch(sample[0])
        out = {"robots_status": st, "robots_sitemaps": maps[:30], "app_urls_found": len(app_urls),
               "first_app_urls": app_urls[:15], "category_status": st_c, "category_len": len(cat),
               "category_app_links": sorted(set(re.findall(r'/app-market/web-solution/[a-z0-9-]+', cat)))[:30],
               "app_status": st_a, "app_len": len(page), "app_parsed": parse_app(sample[0], page) if page else None,
               "app_ldjson": re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page, re.S)[:2],
               "app_keys_seen": sorted(set(re.findall(r'"([a-zA-Z]{4,30})"\s*:', page)))[:300],
               "app_escaped_keys": sorted(set(re.findall(r'\\"([a-zA-Z]{4,30})\\"\s*:', page)))[:300],
               "contexts": {kw: [page[max(0, i - 300): i + 300] for i in [m.start() for m in re.finditer(re.escape(kw), page)][:2]]
                            for kw in ("reviews", "rating", "__INITIAL", "window.__", "teaser", "pricing", "installs",
                                       "applicationCategory", "appId", "_api/", "graphql")},
               "script_srcs": re.findall(r'<script[^>]+src="([^"]+)"', page)[:40],
               "state_names": list(page_state(page).keys()),
               "queries": [{"key": q.get("queryKey"), "data": json.dumps((q.get("state") or {}).get("data"))[:2500]}
                           for q in (page_state(page).get("__REACT_QUERY_STATE__") or {}).get("queries", [])][:20],
               "state_top_keys": {k: (list(v.keys())[:40] if isinstance(v, dict) else type(v).__name__)
                                  for k, v in page_state(page).items()}}
        (DATA / "wix_probe.json").write_text(json.dumps(out, indent=1)[:600000])
        print(json.dumps({k: v for k, v in out.items() if k not in ("app_keys_seen", "app_ldjson")}, indent=1)[:4000])
        return 0
    if not app_urls:  # fall back to category pages
        for c in ("marketing", "ecommerce", "booking--events", "media--content", "design-elements", "communication"):
            _, cat = fetch(ROOT + f"/app-market/category/{c}")
            app_urls += [ROOT + p for p in re.findall(r'/app-market/web-solution/[a-z0-9-]+', cat)]
            time.sleep(a.delay)
        app_urls = sorted(set(app_urls))
    out = DATA / "wix_apps.json.gz"
    rows, done = [], set()
    if out.exists():  # resume a crawl that timed out
        try:
            with gzip.open(out, "rt") as f:
                prev = json.load(f)
            if not prev.get("complete"):
                rows = [r for r in prev.get("rows", []) if r.get("name")]
                done = {r["url"] for r in rows}
        except (OSError, ValueError):
            rows = []

    def save(complete: bool) -> None:
        doc = {"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "apps_listed": len(app_urls),
               "complete": complete, "rows": rows}
        tmp = out.with_suffix(".tmp")
        with gzip.open(tmp, "wt") as f:
            json.dump(doc, f)
        tmp.replace(out)

    for i, u in enumerate(app_urls[: a.max]):
        if u in done:
            continue
        st_a, page = fetch(u)
        rows.append(parse_app(u, page) if page else {"url": u, "status": st_a})
        time.sleep(a.delay)
        if i % 200 == 0:
            print(f"  {i}/{len(app_urls)}", flush=True)
            save(False)
    save(True)
    rev = sorted((r.get("reviews") or 0) for r in rows if isinstance(r.get("reviews"), int))
    print(f"parsed {len(rows)} Wix app pages; with reviews: {len(rev)}; median reviews {rev[len(rev)//2] if rev else None}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
