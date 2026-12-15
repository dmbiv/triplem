"""Which Shopify apps still load through script tags? They stop running on storefronts on 2027-03-01.

LLM-free; runs on GitHub Actions. Shopify writes every script tag that an installed app created into an
`asyncLoad` function on each storefront page, so the URLs there belong to installed apps that have not moved to
theme app extensions yet. Counting stores per script host gives each at-risk app's live footprint now, weeks
before anything is delisted or breaks.

Stores come from the Tranco top-1M research ranking. A homepage counts as a Shopify storefront when it declares
`Shopify.shop`. One GET per homepage, identified user agent, nothing else is requested.

  python -m initiatives.shopify_rescue.scripttags scan --offset 0 --count 250000 --concurrency 200
  python -m initiatives.shopify_rescue.scripttags summarize      # merge shards, match hosts to App Store listings
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import gzip
import io
import json
import re
import sys
import time
import urllib.request
import zipfile
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
SHARDS = DATA / "scripttags"
SUMMARY = DATA / "scripttags_summary.yaml"
APPS_DIR = ROOT.parents[1] / "initiatives" / "scout" / "data"
TRANCO = "https://tranco-list.eu/top-1m.csv.zip"
UA = "triplem-scout/1.0 (storefront research; one homepage request per site)"
MAX_BYTES = 2_500_000

SHOP_RE = re.compile(r'Shopify\.shop\s*=\s*"([a-z0-9][a-z0-9-]*\.myshopify\.com)"')
ASYNC_RE = re.compile(r"function asyncLoad\(\)\s*\{.*?var urls\s*=\s*(\[.*?\]);", re.S)
SECOND_LEVEL = {"co", "com", "net", "org", "gov", "edu", "ac", "or", "ne", "go"}


# Shared hosting and CDN domains: many unrelated apps sit under them, so the full host identifies the app.
GENERIC = {"amazonaws.com", "cloudfront.net", "b-cdn.net", "azureedge.net", "googleapis.com", "shopify.com",
           "myshopify.com", "herokuapp.com", "vercel.app", "netlify.app", "fly.dev", "onrender.com",
           "firebaseapp.com", "web.app", "appspot.com", "workers.dev", "pages.dev", "gadget.app",
           "digitaloceanspaces.com", "jsdelivr.net", "unpkg.com", "cloudwaysapps.com", "azurewebsites.net",
           "github.io", "ngrok.app", "railway.app", "render.com", "glitch.me", "replit.app", "aliyuncs.com",
           "kxcdn.com", "akamaized.net", "fastly.net", "cloudflare.com", "r2.dev", "wasabisys.com",
           "backblazeb2.com", "googleusercontent.com", "core.windows.net", "bunnycdn.com"}


def registered(host: str) -> str:
    parts = [p for p in host.lower().strip(".").split(".") if p]
    if len(parts) >= 2 and ".".join(parts[-2:]) in GENERIC:
        return ".".join(parts)
    if len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in SECOND_LEVEL:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def parse_storefront(html: str) -> dict[str, Any] | None:
    m = SHOP_RE.search(html)
    if not m:
        return None
    urls: list[str] = []
    a = ASYNC_RE.search(html)
    if a:
        try:
            urls = [u for u in json.loads(a.group(1)) if isinstance(u, str)]
        except ValueError:
            urls = re.findall(r'"(https?:[^"]+)"', a.group(1).replace("\\/", "/"))
    hosts = []
    for u in urls:
        h = re.sub(r"^https?://", "", u.replace("\\/", "/")).split("/")[0].split("?")[0].lower()
        if h:
            hosts.append(h)
    return {"shop": m.group(1), "script_urls": [u.replace("\\/", "/")[:300] for u in urls], "script_hosts": hosts}


def tranco(offset: int, count: int) -> list[tuple[int, str]]:
    cache = Path("/tmp/tranco-top-1m.csv")
    if not cache.exists():
        req = urllib.request.Request(TRANCO, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=120) as r:  # noqa: S310 (fixed https host)
            z = zipfile.ZipFile(io.BytesIO(r.read()))
            cache.write_bytes(z.read(z.namelist()[0]))
    rows = []
    with cache.open(newline="") as f:
        for i, row in enumerate(csv.reader(f)):
            if i < offset:
                continue
            if i >= offset + count:
                break
            rows.append((int(row[0]), row[1].strip()))
    return rows


async def fetch(session: Any, rank: int, domain: str) -> dict[str, Any]:
    import aiohttp

    out: dict[str, Any] = {"rank": rank, "domain": domain}
    for url in (f"https://{domain}/", f"https://www.{domain}/"):
        try:
            async with session.get(url, allow_redirects=True, max_redirects=4) as resp:
                out["status"] = resp.status
                out["final_host"] = resp.url.host
                if resp.status != 200 or "html" not in resp.headers.get("Content-Type", "html"):
                    return out
                body = await resp.content.read(MAX_BYTES)
                html = body.decode("utf-8", "replace")
                if "cdn.shopify.com" not in html and "Shopify.shop" not in html:
                    return out
                parsed = parse_storefront(html)
                if parsed:
                    out.update(parsed)
                    out["shopify"] = True
                return out
        except (TimeoutError, aiohttp.ClientError, UnicodeError, ValueError, OSError):
            out["error"] = True
            continue
    return out


async def scan_async(rows: list[tuple[int, str]], concurrency: int) -> tuple[list[dict[str, Any]], Counter]:
    import aiohttp

    timeout = aiohttp.ClientTimeout(total=12, connect=6, sock_read=8)
    conn = aiohttp.TCPConnector(limit=concurrency, ttl_dns_cache=600, ssl=False, limit_per_host=2)
    stats: Counter = Counter()
    found: list[dict[str, Any]] = []
    queue: asyncio.Queue = asyncio.Queue()
    for r in rows:
        queue.put_nowait(r)
    started = time.time()

    async def worker(session: Any) -> None:
        while True:
            try:
                rank, domain = queue.get_nowait()
            except asyncio.QueueEmpty:
                return
            rec = await fetch(session, rank, domain)
            stats["scanned"] += 1
            stats["error" if rec.get("error") and "status" not in rec else "reached"] += 1
            if rec.get("shopify"):
                stats["shopify"] += 1
                if rec.get("script_hosts"):
                    stats["shopify_with_script_tags"] += 1
                found.append(rec)
            if stats["scanned"] % 10000 == 0:
                print(f"  {stats['scanned']} scanned, {stats['shopify']} Shopify, "
                      f"{stats['shopify_with_script_tags']} with script tags, {time.time() - started:.0f}s", flush=True)

    headers = {"User-Agent": UA, "Accept": "text/html", "Accept-Language": "en"}
    async with aiohttp.ClientSession(connector=conn, timeout=timeout, headers=headers) as session:
        await asyncio.gather(*(worker(session) for _ in range(concurrency)))
    return found, stats


def scan(offset: int, count: int, concurrency: int) -> int:
    rows = tranco(offset, count)
    print(f"scanning {len(rows)} domains from rank offset {offset}")
    found, stats = asyncio.run(scan_async(rows, concurrency))
    SHARDS.mkdir(parents=True, exist_ok=True)
    out = SHARDS / f"shard_{offset:07d}.json.gz"
    doc = {"generated": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
           "offset": offset, "count": len(rows), "stats": dict(stats), "stores": found}
    with gzip.open(out, "wt", encoding="utf-8") as f:
        json.dump(doc, f)
    print(json.dumps(dict(stats)))
    return 0


def load_apps() -> list[dict[str, Any]]:
    """Every crawled listing, one row per handle. While the v2 crawl (shopify_apps_v2_*) runs beside the v1 files,
    a v2 row (it has 'delisted_notice') wins over the v1 row for the same handle."""
    by_handle: dict[str, dict[str, Any]] = {}
    extra: list[dict[str, Any]] = []
    for p in sorted(APPS_DIR.glob("shopify_apps_*.json.gz")):
        with gzip.open(p, "rt", encoding="utf-8") as f:
            d = json.load(f)
        for r in (d.get("rows") or d.get("apps") or []) if isinstance(d, dict) else d:
            h = r.get("handle")
            if not h:
                extra.append(r)
            elif h not in by_handle or ("delisted_notice" in r and "delisted_notice" not in by_handle[h]):
                by_handle[h] = r
    return list(by_handle.values()) + extra


def summarize() -> int:
    import yaml

    stores: list[dict[str, Any]] = []
    stats: Counter = Counter()
    for p in sorted(SHARDS.glob("shard_*.json.gz")):
        with gzip.open(p, "rt", encoding="utf-8") as f:
            d = json.load(f)
        stores += d["stores"]
        stats.update(d["stats"])
    seen_shops: set[str] = set()
    per_host: Counter = Counter()
    per_domain: Counter = Counter()
    examples: dict[str, list[str]] = defaultdict(list)
    for s in stores:
        if s["shop"] in seen_shops:
            continue
        seen_shops.add(s["shop"])
        for h in set(s.get("script_hosts") or []):
            per_host[h] += 1
            if len(examples[h]) < 3:
                examples[h].append(s.get("final_host") or s["domain"])
        for dom in {registered(h) for h in (s.get("script_hosts") or [])}:
            per_domain[dom] += 1
    by_dom: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for a in load_apps():
        doms = set()
        if a.get("privacy_host"):
            doms.add(registered(a["privacy_host"]))
        for e in a.get("support_emails") or []:
            if "@" in e:
                doms.add(registered(e.split("@", 1)[1]))
        for dom in doms - {"gmail.com", "shopify.com", "outlook.com", "yahoo.com", "hotmail.com"}:
            if dom in GENERIC or any(dom.endswith("." + g) or dom == g for g in GENERIC):
                continue  # shared hosting (storage.googleapis.com, *.herokuapp.com) says nothing about the vendor
            by_dom[dom].append(a)
    # Fallback: name tokens. Many apps serve scripts from a brand domain that differs from the
    # privacy-policy host (e.g. rebuyengine.com vs rebuy's site), so also match brand tokens of 5+ letters.
    stop = {"cloudfront", "amazonaws", "shopify", "static", "assets", "widget", "widgets", "scripts", "storage",
            "jsdelivr", "googleapis", "cdnjs", "unpkg", "azureedge", "herokuapp", "firebaseapp", "cloudflare",
            "akamaized", "fastly", "github", "netlify", "vercel", "googletagmanager", "google", "facebook",
            "apps", "store", "stores", "online", "commerce", "digital", "solutions", "studio", "media", "tools",
            "labs", "group", "global", "services", "software", "technologies", "marketing", "shopapps"}

    def toks(text: str) -> set[str]:
        return {t for t in re.split(r"[^a-z0-9]+", (text or "").lower()) if len(t) >= 5 and t not in stop}

    # Match only on the vendor's own identity (developer name, privacy host), never on app names:
    # integration apps name the brands they connect to ("Snapchat Pixels", "Trustpilot reviews").
    by_tok: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_squash: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for a in load_apps():
        dev = a.get("developer") or ""
        t = toks(dev)
        if a.get("privacy_host"):
            t |= toks(registered(a["privacy_host"]).rsplit(".", 1)[0])
        for x in t:
            by_tok[x].append(a)
        sq = re.sub(r"[^a-z0-9]", "", dev.lower())
        if len(sq) >= 5:
            by_squash[sq].append(a)

    def token_match(dom: str) -> list[dict[str, Any]]:
        core = dom.rsplit(".", 1)[0]
        squashed = re.sub(r"[^a-z0-9]", "", core.lower())
        found = {a.get("handle"): a for a in by_squash.get(squashed, [])}
        if not found:
            for t in toks(core):
                for a in by_tok.get(t, []):
                    found[a.get("handle")] = a
        return sorted(found.values(), key=lambda a: -(a.get("reviews") or 0))

    rows = []
    for dom, n in per_domain.most_common(400):
        apps = by_dom.get(dom, [])
        how = "domain" if apps else None
        if not apps and dom not in GENERIC and not any(dom.endswith(g) for g in GENERIC):
            apps = token_match(dom)
            how = "name token" if apps else None
        rows.append({
            "script_domain": dom, "stores": n, "match": how,
            "hosts": sorted({h for h in per_host if registered(h) == dom})[:5],
            "example_stores": sorted({x for h in per_host if registered(h) == dom for x in examples[h]})[:3],
            "apps": [{"handle": a.get("handle"), "name": a.get("name"), "developer": a.get("developer"),
                      "pricing": a.get("pricing"), "reviews": a.get("reviews"), "gadget": a.get("gadget"),
                      "support_emails": (a.get("support_emails") or [])[:2], "privacy_host": a.get("privacy_host")}
                     for a in apps[:4]],
        })
    gadget_hosts = sorted(h for h in per_host if h.endswith(".gadget.app"))
    doc = {"generated": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
           "scanned": stats.get("scanned", 0), "reached": stats.get("reached", 0),
           "gadget_script_hosts": {h: per_host[h] for h in gadget_hosts},
           "shopify_stores": len(seen_shops),
           "stores_with_script_tags": sum(1 for s in stores if s.get("script_hosts")),
           "script_domains": len(per_domain), "matched_to_app_listing": sum(1 for r in rows if r["apps"]),
           "top": rows}
    SUMMARY.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=120), encoding="utf-8")
    print(f"{doc['shopify_stores']} Shopify stores; {doc['stores_with_script_tags']} still load script tags; "
          f"{doc['script_domains']} script domains; "
          f"{doc['matched_to_app_listing']} of the top 400 matched to a listing")
    for r in rows[:60]:
        app = r["apps"][0] if r["apps"] else {}
        print(f"  {r['stores']:>6}  {r['script_domain'][:34]:34}  {str(app.get('name'))[:36]:36}  {app.get('pricing')}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("--offset", type=int, default=0)
    s.add_argument("--count", type=int, default=5000)
    s.add_argument("--concurrency", type=int, default=150)
    sub.add_parser("summarize")
    a = ap.parse_args(argv)
    if a.cmd == "scan":
        return scan(a.offset, a.count, a.concurrency)
    return summarize()


if __name__ == "__main__":
    sys.exit(main())
