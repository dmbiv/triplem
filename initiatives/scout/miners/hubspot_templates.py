"""HubSpot Template Marketplace census: themes with price, provider, installs, rating and reviews.

LLM-free, polite, public pages only. HubSpot shows an install count on every listing, so for paid themes the
install count is close to a sales count. That lets us measure what a paid theme actually sells.

    python -m initiatives.scout.miners.hubspot_templates            # crawl -> data/hubspot_themes.yaml
    python -m initiatives.scout.miners.hubspot_templates --kind modules
"""
from __future__ import annotations

import argparse
import html as htmllib
import json
import re
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import yaml

DATA = Path(__file__).resolve().parents[1] / "data"
UA = "triplem-scout/1.0 (research; polite crawler)"
BASE = "https://ecosystem.hubspot.com/marketplace/"


def fetch(url: str, tries: int = 3) -> tuple[int, str]:
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/json,*/*"})
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.status, r.read(6_000_000).decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and i < tries - 1:
                time.sleep(15 * (i + 1))
                continue
            return e.code, ""
        except Exception:  # noqa: BLE001 - network errors are retried, then reported as 0
            if i < tries - 1:
                time.sleep(5)
                continue
            return 0, ""
    return 0, ""


def text(h: str) -> str:
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", h))).strip()


def num(s: str | None) -> float | None:
    if not s:
        return None
    s = s.replace(",", "").replace("+", "").strip()
    mult = 1
    if s[-1:] in "kK":
        mult, s = 1000, s[:-1]
    elif s[-1:] in "mM":
        mult, s = 1_000_000, s[:-1]
    try:
        return float(s) * mult
    except ValueError:
        return None


def json_blobs(page: str) -> list:
    out = []
    for m in re.finditer(r'<script[^>]*(?:id="__NEXT_DATA__"|type="application/(?:ld\+)?json")[^>]*>(.*?)</script>',
                         page, re.S):
        try:
            out.append(json.loads(m.group(1)))
        except ValueError:
            pass
    for m in re.finditer(r'window\.__[A-Z_]+__\s*=\s*(\{.*?\});\s*</script>', page, re.S):
        try:
            out.append(json.loads(m.group(1)))
        except ValueError:
            pass
    return out


def walk(o, found: list):
    """Collect dicts that look like marketplace listings (have a name and an install or price field)."""
    if isinstance(o, dict):
        keys = {k.lower() for k in o}
        if ("name" in keys or "title" in keys) and (keys & {"installcount", "installs", "price", "pricing",
                                                            "reviewcount", "averagerating", "slug"}):
            found.append(o)
        for v in o.values():
            walk(v, found)
    elif isinstance(o, list):
        for v in o:
            walk(v, found)


def cards_from_html(page: str) -> list[dict]:
    """Fallback: split the page on listing links and read the visible text of each card."""
    rows = []
    for m in re.finditer(r'<a[^>]+href="(/marketplace/(?:website|modules)/[a-z0-9-]+)"[^>]*>(.*?)</a>', page, re.S):
        t = text(m.group(2))
        if not t:
            continue
        rows.append({"href": m.group(1), "text": t[:400]})
    # merge duplicates (image link + title link) keeping the longest text
    by = {}
    for r in rows:
        if len(r["text"]) > len(by.get(r["href"], {}).get("text", "")):
            by[r["href"]] = r
    out = []
    for r in by.values():
        t = r["text"]
        inst = re.search(r"([\d.,]+[kKmM]?\+?)\s*installs?", t)
        rate = re.search(r"([\d.]+)\s*/\s*5\s*\((\d[\d,]*)\)", t)
        price = re.search(r"(Free|\$\s?[\d,]+(?:\.\d\d)?(?:\s*USD)?|[\d,]+(?:\.\d\d)?\s*USD)", t)
        out.append({"slug": r["href"].rsplit("/", 1)[-1], "text": t,
                    "installs": num(inst.group(1)) if inst else None,
                    "rating": float(rate.group(1)) if rate else None,
                    "reviews": int(rate.group(2).replace(",", "")) if rate else None,
                    "price": 0.0 if price and price.group(1) == "Free" else
                    num(re.sub(r"[^\d.,]", "", price.group(1))) if price else None})
    return out


def page_url(kind: str, n: int, style: str) -> str:
    u = BASE + kind
    if n <= 1:
        return u
    return {"page": f"{u}?page={n}", "p": f"{u}?p={n}", "offset": f"{u}?offset={(n - 1) * 24}"}[style]


def crawl(kind: str, delay: float, max_pages: int) -> dict:
    st, first = fetch(page_url(kind, 1, "page"))
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / f"hubspot_{kind}_page1.html").write_text(first[:600000])
    total = re.search(r"of\s+([\d,]+)\s+results", text(first))
    total = int(total.group(1).replace(",", "")) if total else None
    pages = max(1, -(-total // 24)) if total else max_pages
    c1 = cards_from_html(first)
    blobs = json_blobs(first)
    found: list = []
    for b in blobs:
        walk(b, found)
    style = None
    for s in ("page", "offset", "p"):
        _, p2 = fetch(page_url(kind, 2, s))
        c2 = cards_from_html(p2)
        if c2 and {c["slug"] for c in c2} - {c["slug"] for c in c1}:
            style = s
            break
        time.sleep(delay)
    rows = {c["slug"]: c for c in c1}
    if style:
        for n in range(2, min(pages, max_pages) + 1):
            time.sleep(delay)
            _, p = fetch(page_url(kind, n, style))
            cs = cards_from_html(p)
            if not cs:
                break
            for c in cs:
                rows.setdefault(c["slug"], c)
    return {"status": st, "total_shown": total, "pagination": style, "json_listing_objects_on_page1": len(found),
            "json_sample": found[:2], "rows": list(rows.values())}


def detail(slug: str, kind: str) -> dict:
    st, p = fetch(BASE + kind + "/" + slug)
    t = text(p)
    out = {"detail_status": st}
    m = re.search(r"(\$\s?[\d,]+(?:\.\d\d)?|[\d,]+(?:\.\d\d)?\s*USD)", t)
    out["detail_price"] = num(re.sub(r"[^\d.,]", "", m.group(1))) if m else None
    m = re.search(r"([\d.,]+[kKmM]?\+?)\s*installs?", t)
    out["detail_installs"] = num(m.group(1)) if m else None
    m = re.search(r"(?:Released|Published|Listed)[^0-9A-Za-z]{0,5}([A-Z][a-z]+ \d{1,2},? \d{4})", t)
    out["released"] = m.group(1) if m else None
    m = re.search(r"(?:Last updated|Updated)[^0-9A-Za-z]{0,5}([A-Z][a-z]+ \d{1,2},? \d{4})", t)
    out["updated"] = m.group(1) if m else None
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", default="website", choices=["website", "modules"])
    ap.add_argument("--delay", type=float, default=1.0)
    ap.add_argument("--max-pages", type=int, default=60)
    ap.add_argument("--details", type=int, default=120, help="open this many paid listings for dates")
    a = ap.parse_args()
    res = crawl(a.kind, a.delay, a.max_pages)
    rows = res["rows"]
    paid = [r for r in rows if (r.get("price") or 0) > 0]
    for r in paid[: a.details]:
        time.sleep(a.delay)
        r.update(detail(r["slug"], a.kind))
    inst_paid = sorted(r["installs"] for r in paid if r.get("installs") is not None)
    q = (lambda p: inst_paid[min(len(inst_paid) - 1, int(p * len(inst_paid)))]) if inst_paid else (lambda p: None)
    doc = {"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "kind": a.kind,
           "total_shown": res["total_shown"], "pagination": res["pagination"], "rows_parsed": len(rows),
           "paid": len(paid), "free": sum(1 for r in rows if r.get("price") == 0),
           "paid_median_price": statistics.median([r["price"] for r in paid]) if paid else None,
           "paid_installs_p50": q(0.5), "paid_installs_p75": q(0.75), "paid_installs_p90": q(0.9),
           "paid_installs_total": sum(inst_paid) if inst_paid else None,
           "json_listing_objects_on_page1": res["json_listing_objects_on_page1"], "json_sample": res["json_sample"],
           "rows": sorted(rows, key=lambda r: -(r.get("installs") or 0))}
    (DATA / f"hubspot_{a.kind}.yaml").write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=120))
    print({k: v for k, v in doc.items() if k not in ("rows", "json_sample")})
    return 0


if __name__ == "__main__":
    sys.exit(main())
