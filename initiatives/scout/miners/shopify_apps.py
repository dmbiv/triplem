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

BASE = "https://apps.shopify.com"
UA = "triplem-scout/1.0 (research; polite crawler)"
DATA = Path(__file__).resolve().parents[1] / "data"
OUT = DATA / "shopify_apps.yaml"
RAW = DATA / "shopify_probe.json"


def fetch(url: str, *, retries: int = 3, max_bytes: int = 3_000_000) -> tuple[int, str]:
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/xml,*/*"})
        try:
            with urllib.request.urlopen(req, timeout=60 if max_bytes > 3_000_000 else 30) as resp:  # noqa: S310
                raw = resp.read(max_bytes)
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


SITEMAP_PROBLEMS: list[str] = []  # sitemap files that stayed unreadable or cut off after retries (last walk)


def sitemap_urls(maps: list[str], rp: urllib.robotparser.RobotFileParser, cap: int = 60000) -> list[str]:
    """Every app page in the sitemap. Files are read whole (a 3 MB cap once cut files off and dropped listed apps)
    and retried; files still unreadable land in SITEMAP_PROBLEMS so callers can refuse to diff."""
    SITEMAP_PROBLEMS.clear()
    seen, queue, out = set(), list(maps) or [BASE + "/sitemap.xml"], []
    while queue and len(out) < cap:
        sm = queue.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        for attempt in range(4):
            status, xml = fetch(sm, max_bytes=150_000_000)
            whole = status == 200 and ("<sitemapindex" in xml or xml.rstrip().endswith("</urlset>"))
            if whole:
                break
            time.sleep(10 * (attempt + 1))
        if not whole:
            SITEMAP_PROBLEMS.append(f"{sm} (status {status}, {len(xml)} chars)")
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


def meta(html: str, prop: str) -> str | None:
    m = re.search(r'<meta[^>]+property="' + re.escape(prop) + r'"[^>]+content="([^"]*)"', html)
    return unescape(m.group(1)) if m else None


DELISTED = re.compile(r"This app is (?:not currently|no longer) available on the Shopify App Store", re.I)


def parse_app(url: str, html: str) -> dict[str, Any]:
    row: dict[str, Any] = {"url": url, "handle": url.rsplit("/", 1)[-1]}
    for d in jsonld(html):
        if d.get("@type") in ("SoftwareApplication", "Product", "WebApplication"):
            row["name"] = d.get("name")
            ar = d.get("aggregateRating") or {}
            if ar:
                row["rating"] = float(ar["ratingValue"]) if ar.get("ratingValue") else None
                row["reviews"] = int(str(ar.get("ratingCount") or ar.get("reviewCount") or 0).replace(",", "") or 0)
            author = d.get("author") or d.get("brand") or {}
            row["developer"] = author.get("name") if isinstance(author, dict) else (author or None)
    row["pricing"] = meta(html, "twitter:data1")
    if "rating" not in row:
        r = meta(html, "twitter:data2") or ""
        m = re.match(r"([\d.]+)/5", r)
        row["rating"] = float(m.group(1)) if m else None
    t = text_of(html)
    if "reviews" not in row:
        m = re.search(r"Reviews?\s*\((\d[\d,]*)\)", t)
        row["reviews"] = int(m.group(1).replace(",", "")) if m else 0
    m = re.search(r"Launched\s+([A-Z][a-z]+ \d{1,2}, \d{4})", t)
    row["launched"] = m.group(1) if m else None
    m = re.search(r'href="(https?://([^/"]+)[^"]*)"[^>]*>\s*Privacy policy', html)
    row["privacy_host"] = m.group(2).lower() if m else None
    row["privacy_url"] = unescape(m.group(1)) if m else None
    # Delisted apps keep a live page with this notice (probe 2026-12-15: 13 of 60 sampled flagged pages). The
    # page also embeds strings like "This review is no longer available", so only this exact notice counts.
    row["delisted_notice"] = bool(DELISTED.search(html))
    hosts = sorted({h.lower() for h in re.findall(r'href="https?://([^/"]+)', html)})
    row["gadget"] = any(h.endswith(".gadget.app") or h == "gadget.app" for h in hosts)
    emails = sorted({e.lower() for e in re.findall(r'mailto:([^"?]+)', html)} - {"support@shopify.com"})
    row["support_emails"] = [e for e in emails if "shopify" not in e][:3]
    row["bfs_count"] = html.count("Built for Shopify")
    return row


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--probe", type=int)
    g.add_argument("--full", action="store_true")
    p.add_argument("--max", type=int, default=20000)
    p.add_argument("--offset", type=int, default=0)
    p.add_argument("--delay", type=float, default=1.2)
    p.add_argument("--prefix", default="shopify_apps", help="output file prefix (v2 crawl: shopify_apps_v2)")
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
    chunk = apps[a.offset: a.offset + a.max]
    part = DATA / f"{a.prefix}_{a.offset:05d}.json.gz"
    rows = []
    if part.exists():  # resume: keep pages already parsed by an earlier (possibly timed-out) run
        try:
            with gzip.open(part, "rt", encoding="utf-8") as fh:
                rows = [r for r in json.load(fh).get("rows", []) if r.get("name") or r.get("status") == 404]
        except (OSError, ValueError):
            rows = []
    done = {r.get("url") for r in rows}
    if done:
        print(f"  resuming: {len(done)} pages already parsed", flush=True)

    def save(final: bool = False) -> None:
        stamp = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
        tmp = part.with_suffix(".tmp")
        with gzip.open(tmp, "wt", encoding="utf-8") as fh:
            json.dump({"generated": stamp, "offset": a.offset, "apps_listed": len(apps), "complete": final,
                       "rows": rows}, fh)
        tmp.replace(part)

    for i, u in enumerate(chunk):
        if u in done or not rp.can_fetch(UA, u):
            continue
        st, html = fetch(u)
        rows.append(parse_app(u, html) if html else {"url": u, "handle": u.rsplit("/", 1)[-1], "status": st})
        time.sleep(a.delay)
        if i % 500 == 0:
            print(f"  {a.offset + i}/{len(apps)}", flush=True)
            save()  # checkpoint, so a timeout loses at most 500 pages
    save(final=True)
    paid = [r for r in rows if r.get("pricing") and "Free" not in (r.get("pricing") or "")]
    print(f"parsed {len(rows)} app pages ({a.offset}..{a.offset + len(chunk)} of {len(apps)}); "
          f"gadget links: {sum(1 for r in rows if r.get('gadget'))}; paid-looking: {len(paid)} -> {part.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
