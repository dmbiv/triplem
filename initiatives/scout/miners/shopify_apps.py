"""Shopify App Store miner (LLM-free; runs on GitHub Actions). Respects robots.txt and paces requests.

Why: three forced changes hit every public Shopify app in Q1 2027 (expiring offline tokens: delisting
2027-01-01 and HTTP 403 from 2027-04-01; script tags stop 2027-03-01; Gadget.dev, a host for many small apps,
goes offline 2027-03-31). Paid apps whose developers have gone quiet are rescue targets, like Atlassian Connect.

  python -m initiatives.scout.miners.shopify_apps --probe 25      # robots, sitemap, 25 sample pages, raw dump
  python -m initiatives.scout.miners.shopify_apps --full [--max N] # every app page the robots rules allow
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import time
import urllib.error
import urllib.request
import urllib.robotparser
from datetime import UTC, datetime
from html import unescape
from pathlib import Path
from typing import Any

import yaml

BASE = "https://apps.shopify.com"
UA = "triplem-scout/1.0 (research; polite crawler)"
DATA = Path(__file__).resolve().parents[1] / "data"
OUT = DATA / "shopify_apps.yaml"
RAW = DATA / "shopify_probe.json"


def fetch(url: str, *, retries: int = 3) -> tuple[int, str]:
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/xml,*/*"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 (public pages)
                raw = resp.read(3_000_000)
                if url.endswith(".gz"):
                    raw = gzip.decompress(raw)
                return resp.status, raw.decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 503) and attempt < retries:
                time.sleep(20 * (attempt + 1))
                continue
            return exc.code, ""
        except (urllib.error.URLError, TimeoutError):
            if attempt < retries:
                time.sleep(5 * (attempt + 1))
                continue
            return 0, ""
    return 0, ""


def robots() -> tuple[urllib.robotparser.RobotFileParser, list[str], str]:
    status, txt = fetch(BASE + "/robots.txt")
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(txt.splitlines())
    maps = re.findall(r"(?im)^sitemap:\s*(\S+)", txt)
    return rp, maps, txt


def sitemap_urls(maps: list[str], rp: urllib.robotparser.RobotFileParser, cap: int = 60000) -> list[str]:
    seen, queue, out = set(), list(maps) or [BASE + "/sitemap.xml"], []
    while queue and len(out) < cap:
        sm = queue.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        status, xml = fetch(sm)
        locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", xml)
        if "<sitemapindex" in xml:
            queue += locs
        else:
            out += [u for u in locs if rp.can_fetch(UA, u)]
        time.sleep(1.0)
    # app pages look like https://apps.shopify.com/<handle> (one path segment, no locale prefix)
    apps = sorted({u.split("?")[0].rstrip("/") for u in out if re.fullmatch(r"https://apps\.shopify\.com/[a-z0-9-]+", u.split("?")[0].rstrip("/"))})
    return apps


def jsonld(html: str) -> list[dict[str, Any]]:
    out = []
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html, re.S):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        out += data if isinstance(data, list) else [data]
    return out


def text_of(html: str) -> str:
    return unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)))


def parse_app(url: str, html: str) -> dict[str, Any]:
    row: dict[str, Any] = {"url": url, "handle": url.rsplit("/", 1)[-1]}
    for d in jsonld(html):
        if d.get("@type") in ("SoftwareApplication", "Product", "WebApplication"):
            row["name"] = d.get("name")
            ar = d.get("aggregateRating") or {}
            row["rating"] = float(ar["ratingValue"]) if ar.get("ratingValue") else None
            row["reviews"] = int(str(ar.get("ratingCount") or ar.get("reviewCount") or 0).replace(",", "") or 0)
            author = d.get("author") or d.get("brand") or {}
            row["developer"] = author.get("name") if isinstance(author, dict) else (author or None)
            offers = d.get("offers") or {}
            if isinstance(offers, dict):
                row["price_from"] = offers.get("price") or offers.get("lowPrice")
    t = text_of(html)
    m = re.search(r"Launched\s+([A-Z][a-z]+ \d{1,2}, \d{4})", t)
    row["launched"] = m.group(1) if m else None
    row["built_for_shopify"] = "Built for Shopify" in t
    row["free_plan"] = bool(re.search(r"Free plan available|Free to install|^Free$", t))
    m = re.search(r"From \$([\d,.]+)\s*/\s*month", t)
    row["from_usd_month"] = float(m.group(1).replace(",", "")) if m else None
    hosts = sorted({h.lower() for h in re.findall(r'href="https?://([^/"]+)', html)})
    row["gadget"] = any(h.endswith(".gadget.app") or h == "gadget.app" for h in hosts)
    row["ext_hosts"] = [h for h in hosts if "shopify" not in h and "google" not in h][:8]
    return row


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--probe", type=int)
    g.add_argument("--full", action="store_true")
    p.add_argument("--max", type=int, default=20000)
    p.add_argument("--delay", type=float, default=1.2)
    a = p.parse_args(argv)
    DATA.mkdir(parents=True, exist_ok=True)
    rp, maps, robots_txt = robots()
    apps = sitemap_urls(maps, rp)
    print(f"robots sitemaps: {maps}; app pages allowed by robots: {len(apps)}")
    if a.probe is not None:
        sample = apps[:: max(1, len(apps) // max(1, a.probe))][: a.probe]
        rows, raw = [], {"robots": robots_txt[:4000], "sitemaps": maps, "apps_found": len(apps), "pages": []}
        for u in sample:
            st, html = fetch(u)
            rows.append({"status": st, **(parse_app(u, html) if html else {"url": u})})
            if len(raw["pages"]) < 4 and html:
                ctx = {}
                for kw in ("Built for Shopify", "built-for-shopify", "Launched", "Pricing", "Developer", "gadget",
                           "Reviews (", "reviews", "Rating", "Privacy policy", "Support"):
                    hits = [m.start() for m in re.finditer(re.escape(kw), html)][:3]
                    ctx[kw] = [html[max(0, h - 250): h + 250] for h in hits]
                raw["pages"].append({"url": u, "jsonld": jsonld(html), "contexts": ctx, "len": len(html)})
            time.sleep(a.delay)
        RAW.write_text(json.dumps({**raw, "rows": rows}, indent=1)[:1_500_000], encoding="utf-8")
        for r in rows:
            print(f"  {r.get('status')} {str(r.get('reviews')):>6} {str(r.get('rating')):>4} gadget={r.get('gadget')} "
                  f"bfs={r.get('built_for_shopify')} from={r.get('from_usd_month')} {str(r.get('name'))[:40]} | {r.get('developer')}")
        return 0
    rows = []
    for i, u in enumerate(apps[: a.max]):
        if not rp.can_fetch(UA, u):
            continue
        st, html = fetch(u)
        if html:
            rows.append(parse_app(u, html))
        time.sleep(a.delay)
        if i % 500 == 0:
            print(f"  {i}/{len(apps)}", flush=True)
    doc = {"generated": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
           "apps_listed": len(apps), "parsed": len(rows),
           "gadget_hosted": sum(1 for r in rows if r.get("gadget")),
           "rows": sorted(rows, key=lambda r: -(r.get("reviews") or 0))}
    OUT.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=120), encoding="utf-8")
    print(f"parsed {len(rows)} of {len(apps)} app pages; Gadget-hosted signals: {doc['gadget_hosted']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
