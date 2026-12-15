"""Probe: is the App Store sitemap read in full, and what does a listed vs delisted app page look like?

The 2026-12-15 delisted run flagged 742 'missing' paid apps, but a spot check showed at least one (Kaching Bundles,
7,122 reviews) live with an Install button. Two suspects: sitemap files cut off by the fetcher's 3 MB read limit
(so the Dec 14 baseline missed listed apps), and the 'not available' text check matching hidden page text.

This prints, and saves to data/listing_probe.json:
  1. every sitemap file: bytes, <loc> count, app-page count, whether it ends with </urlset> (not truncated);
  2. for a sample of the flagged apps: status, size, Install-button markers, and 80 characters around every
     'not available' / 'unavailable' / 'delisted' match, so a precise 'delisted' marker can be chosen.
LLM-free; public pages only, robots.txt respected.

    python -m initiatives.shopify_rescue.listing_probe [--sample 60]
"""

from __future__ import annotations

import argparse
import gzip
import json
import random
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import yaml

from initiatives.scout.miners import shopify_apps as sa

DATA = Path(__file__).resolve().parent / "data"
OUT = DATA / "listing_probe.json"
APP = re.compile(r"https://apps\.shopify\.com/[a-z0-9-]+$")
NOTICE = re.compile(r"not (currently )?available|no longer available|unavailable|delisted|isn.t available|"
                    r"can.t be installed|cannot be installed", re.I)
INSTALL = [r">\s*Install\s*<", r"data-app-install", r"install_button", r"Install app", r"/install\?"]


def get(url: str, cap: int = 120_000_000) -> tuple[int, bytes]:
    for attempt in range(4):
        req = urllib.request.Request(url, headers={"User-Agent": sa.UA, "Accept": "text/html,application/xml,*/*"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310 (public pages)
                raw = r.read(cap)
                return r.status, gzip.decompress(raw) if url.endswith(".gz") else raw
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 503) and attempt < 3:
                time.sleep(20 * (attempt + 1))
                continue
            return exc.code, b""
        except (urllib.error.URLError, TimeoutError, OSError):
            time.sleep(5 * (attempt + 1))
    return 0, b""


def sitemaps() -> dict[str, Any]:
    rp, maps, _ = sa.robots()
    queue, seen, files, apps = list(maps) or [sa.BASE + "/sitemap.xml"], set(), [], set()
    while queue:
        sm = queue.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        st, raw = get(sm)
        xml = raw.decode("utf-8", "replace")
        locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", xml)
        if "<sitemapindex" in xml:
            queue += locs
            files.append({"url": sm, "status": st, "bytes": len(raw), "index_children": len(locs)})
        else:
            page_apps = {u.split("?")[0].rstrip("/") for u in locs if APP.fullmatch(u.split("?")[0].rstrip("/"))}
            apps |= page_apps
            files.append({"url": sm, "status": st, "bytes": len(raw), "locs": len(locs), "app_pages": len(page_apps),
                          "complete": xml.rstrip().endswith("</urlset>"),
                          "over_3mb": len(raw) > 3_000_000})
        time.sleep(1.0)
    return {"files": files, "unique_app_pages": len(apps), "apps": sorted(a.rsplit("/", 1)[-1] for a in apps)}


def page_facts(handle: str) -> dict[str, Any]:
    st, raw = get(f"{sa.BASE}/{handle}", cap=5_000_000)
    html = raw.decode("utf-8", "replace")
    return {"handle": handle, "status": st, "bytes": len(raw),
            "install_markers": {p: len(re.findall(p, html)) for p in INSTALL},
            "notices": [html[max(0, m.start() - 80): m.end() + 80].replace("\n", " ")
                        for m in NOTICE.finditer(html)][:6],
            "title": (re.search(r"<title>(.*?)</title>", html, re.S) or [None, ""])[1].strip()[:120]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=int, default=60)
    a = ap.parse_args(argv)
    sm = sitemaps()
    for f in sm["files"]:
        print(json.dumps(f), flush=True)
    print(f"unique app pages in the sitemap now: {sm['unique_app_pages']}", flush=True)
    d = yaml.safe_load((DATA / "delisted.yaml").read_text()) or {}
    flagged = [r for r in (d.get("paid") or []) if r.get("live_status") == 200]
    listed_now = set(sm["apps"])
    in_sitemap = sum(1 for r in flagged if r["handle"] in listed_now)
    print(f"flagged live-200 paid apps: {len(flagged)}; of them in today's sitemap: {in_sitemap}", flush=True)
    random.seed(7)
    top = sorted(flagged, key=lambda r: -(r.get("reviews") or 0))[: a.sample // 2]
    rest = [r for r in flagged if r not in top]
    sample = top + random.sample(rest, min(len(rest), a.sample - len(top)))
    facts = []
    for r in sample:
        f = page_facts(r["handle"])
        f.update({"reviews": r.get("reviews"), "in_sitemap_now": r["handle"] in listed_now})
        facts.append(f)
        print(json.dumps({k: f[k] for k in ("handle", "status", "in_sitemap_now", "install_markers", "notices")})[:700],
              flush=True)
        time.sleep(1.0)
    OUT.write_text(json.dumps({"sitemap_files": sm["files"], "unique_app_pages": sm["unique_app_pages"],
                               "flagged": len(flagged), "flagged_in_sitemap_now": in_sitemap, "pages": facts},
                              indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
