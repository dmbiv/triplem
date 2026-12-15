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


def cdx_rows(url: str, start: str, end: str, limit: int = 50) -> list[list[str]]:
    """Captures of one exact URL in [start, end] (single-URL CDX queries are fast; prefix scans time out)."""
    q = {"url": url, "from": start, "to": end, "output": "json", "fl": "original,timestamp,statuscode",
         "filter": "statuscode:200", "limit": str(limit)}
    st, body = sa.fetch(CDX + "?" + urllib.parse.urlencode(q))
    try:
        rows = json.loads(body) if st == 200 and body.strip() else []
    except ValueError:
        return []
    return [r for r in rows[1:]] if rows and rows[0] and rows[0][0] == "original" else rows


def handles_from(xml: str) -> set[str]:
    out = set()
    for loc in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", xml):
        m = HANDLE.match(loc.split("?")[0].rstrip("/"))
        if m and m.group(1) not in NOT_APPS:
            out.add(m.group(1))
    return out


def sitemap_handles(start: str, end: str) -> tuple[set[str], dict[str, Any]]:
    """Handles listed in archived copies of the App Store sitemap (index and children) inside the window."""
    info: dict[str, Any] = {"index_captures": 0, "children": 0, "children_archived": 0}
    caps = cdx_rows("apps.shopify.com/sitemap.xml", start, end)
    info["index_captures"] = len(caps)
    if not caps:
        return set(), info
    ts = caps[-1][1]
    st, xml = sa.fetch(f"https://web.archive.org/web/{ts}id_/https://apps.shopify.com/sitemap.xml")
    children = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", xml) if "<sitemapindex" in xml else []
    info["children"] = len(children)
    handles = handles_from(xml) if "<urlset" in xml else set()
    for child in children:
        rows = cdx_rows(child, start, end, limit=5)
        if not rows:
            continue
        info["children_archived"] += 1
        st2, cx = sa.fetch(f"https://web.archive.org/web/{rows[-1][1]}id_/{child}")
        if child.endswith(".gz") and cx:
            pass  # fetch() already decompresses .gz bodies
        handles |= handles_from(cx)
        time.sleep(1.0)
    return handles, info


RECORDS: dict[str, dict[str, Any]] = {}  # handle -> newest Common Crawl record pointer inside the window


def warc_html(rec: dict[str, Any]) -> str:
    """The archived HTML of one Common Crawl record (HTTP range request on the public data bucket)."""
    import gzip
    import urllib.error
    import urllib.request

    try:
        start, length = int(rec["offset"]), int(rec["length"])
    except (KeyError, TypeError, ValueError):
        return ""
    req = urllib.request.Request("https://data.commoncrawl.org/" + str(rec["filename"]),
                                 headers={"User-Agent": sa.UA, "Range": f"bytes={start}-{start + length - 1}"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:  # noqa: S310 (public dataset)
            raw = gzip.decompress(r.read())
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return ""
    parts = raw.split(b"\r\n\r\n", 2)  # WARC headers, HTTP headers, body
    return parts[2].decode("utf-8", "replace") if len(parts) == 3 else ""


CC_CACHE = Path(__file__).resolve().parent / "data" / "cc_app_records.json.gz"


def cc_get(url: str, tries: int = 6) -> tuple[int, str]:
    """Common Crawl's index throttles bursts (503): back off and retry patiently."""
    st, body = 0, ""
    for attempt in range(tries):
        st, body = sa.fetch(url)
        if st == 200:
            return st, body
        time.sleep(min(120, 15 * (attempt + 1)))
    return st, body


PAGE_CACHE = Path(__file__).resolve().parent / "data" / "cc_index_pages.json.gz"


def _load_pages() -> dict[str, Any]:
    import gzip

    if not PAGE_CACHE.exists():
        return {}
    try:
        return json.loads(gzip.decompress(PAGE_CACHE.read_bytes()))
    except (OSError, ValueError):
        return {}


def _save_pages(pages: dict[str, Any]) -> None:
    import gzip

    PAGE_CACHE.write_bytes(gzip.compress(json.dumps(pages).encode()))


def commoncrawl_handles(start: str, end: str, budget_min: float = 45.0) -> tuple[set[str], dict[str, Any]]:
    """Handles of app pages in Common Crawl crawls that ran inside the window (documented index API).
    Every index page is cached as it arrives (data/cc_index_pages.json.gz), so a run that hits the time budget or
    Common Crawl's throttling picks up where it stopped; a complete pull is folded into data/cc_app_records.json.gz."""
    import gzip

    if CC_CACHE.exists():
        cached = json.loads(gzip.decompress(CC_CACHE.read_bytes()))
        RECORDS.update(cached["records"])
        return set(cached["records"]), {"cached": True, **cached.get("info", {})}
    t0 = time.monotonic()
    pages_cache = _load_pages()
    info: dict[str, Any] = {"crawls": [], "complete": True}
    st, body = cc_get("https://index.commoncrawl.org/collinfo.json")
    try:
        crawls = json.loads(body) if st == 200 else []
    except ValueError:
        crawls = []
    lo = datetime.strptime(start, "%Y%m%d").isocalendar()
    hi = datetime.strptime(end, "%Y%m%d").isocalendar()
    q = {"url": "apps.shopify.com/*", "output": "json", "fl": "url,timestamp,status,filename,offset,length"}
    for c in crawls[:6]:  # newest first; keep crawls whose ISO week falls inside the window (CC-MAIN-YYYY-WW)
        cid, api = c.get("id"), c.get("cdx-api")
        m = re.match(r"CC-MAIN-(\d{4})-(\d{2})$", str(cid))
        if not cid or not api or not m:
            continue
        yw = (int(m.group(1)), int(m.group(2)))
        if not ((lo[0], lo[1]) <= yw <= (hi[0], hi[1] + 1)):
            continue
        npages = pages_cache.get(f"{cid}:pages")
        if npages is None:
            st, n = cc_get(api + "?" + urllib.parse.urlencode({**q, "showNumPages": "true"}))
            try:
                npages = int(json.loads(n).get("pages", 1)) if st == 200 else None
            except (ValueError, AttributeError):
                npages = None
            if npages is None:
                info["complete"] = False
                continue
            pages_cache[f"{cid}:pages"] = npages
        got = 0
        for page in range(min(npages, 60)):
            key = f"{cid}:{page}"
            if key not in pages_cache:
                if time.monotonic() - t0 > budget_min * 60:
                    info["complete"] = False
                    break
                st, txt = cc_get(api + "?" + urllib.parse.urlencode({**q, "page": page}))
                if st != 200:
                    info["complete"] = False
                    continue
                rows = []
                for line in txt.splitlines():
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if str(r.get("status")) != "200" or not (start <= str(r.get("timestamp", ""))[:8] <= end):
                        continue
                    mm = HANDLE.match(str(r.get("url", "")).split("?")[0].rstrip("/"))
                    if mm and mm.group(1) not in NOT_APPS:
                        rows.append([mm.group(1), str(r.get("timestamp", "")), r.get("filename"), r.get("offset"),
                                     r.get("length")])
                pages_cache[key] = rows
                _save_pages(pages_cache)
                time.sleep(3.0)
            for h, ts, fn, off, ln in pages_cache[key]:
                got += 1
                if ts >= RECORDS.get(h, {}).get("timestamp", ""):
                    RECORDS[h] = {"timestamp": ts, "filename": fn, "offset": off, "length": ln}
        info["crawls"].append({"id": cid, "pages": npages, "app_rows_in_window": got})
        print(f"  {cid}: {npages} index pages, {got} app rows in the window "
              f"({(time.monotonic() - t0) / 60:.0f} min)", flush=True)
    _save_pages(pages_cache)
    if RECORDS and info["complete"]:
        CC_CACHE.write_bytes(gzip.compress(json.dumps({"records": RECORDS, "info": info}).encode()))
    return set(RECORDS), info


def archived_handles(start: str = "20261001", end: str = "20261119") -> tuple[dict[str, str], dict[str, Any]]:
    """handle -> source tag; union of archived sitemaps and Common Crawl captures inside the window."""
    sm, sm_info = sitemap_handles(start, end)
    cc, cc_info = commoncrawl_handles(start, end)
    out = {h: "sitemap" for h in sm}
    for h in cc:
        out.setdefault(h, "commoncrawl")
    return out, {"sitemap": sm_info, "commoncrawl": cc_info, "from_sitemap": len(sm), "from_commoncrawl": len(cc)}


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
    p.add_argument("--minutes", type=float, default=0, help="stop checking after this long and save (0 = no limit)")
    p.add_argument("--notice", action="store_true", help="enrich apps whose live page has the delisted notice")
    a = p.parse_args(argv)
    if a.notice:
        return notice_pass(a.delay)
    started = time.monotonic()
    print("pulling archived app pages (sitemaps, Common Crawl index)", flush=True)
    archived, sources = archived_handles()
    print(json.dumps(sources), flush=True)
    if not archived:
        print("no archived handles (index unavailable?); keeping the previous output", flush=True)
        return 1
    baseline = {x.get("handle") for x in load_apps()}
    missing = sorted(h for h in archived if h not in baseline)
    print(f"archived app pages Oct 1-Nov 19: {len(archived)}; in Dec 14 crawl: {len(baseline)}; "
          f"missing now: {len(missing)}", flush=True)
    rp, _, _ = sa.robots()
    rows = previous_rows()
    done = {r["handle"] for r in rows}
    if done:
        print(f"resuming: {len(done)} handles already checked", flush=True)
    todo = [h for h in missing if h not in done][: a.max]
    for i, h in enumerate(todo, 1):
        if a.minutes and time.monotonic() - started > a.minutes * 60:
            print(f"time budget reached after {i - 1} new pages; saving a partial result", flush=True)
            break
        live_url = f"{sa.BASE}/{h}"
        live_status, live_html = sa.fetch(live_url) if rp.can_fetch(sa.UA, live_url) else (None, "")
        caps: list[list[str]] = []
        html = warc_html(RECORDS[h]) if h in RECORDS else ""
        st = 200 if html else 0
        if not html:
            caps = cdx_rows(f"apps.shopify.com/{h}", "20260801", "20261119", limit=20)
            if caps:
                st, html = sa.fetch(f"https://web.archive.org/web/{caps[-1][1]}id_/{live_url}")
        unavailable = bool(sa.DELISTED.search(live_html or ""))  # exact notice; the old loose check hit hidden text
        rec: dict[str, Any] = {"handle": h, "live_status": live_status, "live_says_unavailable": unavailable,
                               "found_via": archived[h],
                               "archived_at": (RECORDS.get(h) or {}).get("timestamp")
                               or (caps[-1][1] if caps else None),
                               "archived_status": st}
        if html:
            rec.update({k: v for k, v in sa.parse_app(live_url, html).items() if k not in ("url",)})
            rec.update(parse_pointers(html))
        rows.append(rec)
        if i % 100 == 0:
            save(rows, archived, sources, missing, partial=True)
        time.sleep(a.delay)
    out = save(rows, archived, sources, missing, partial=len(rows) < len(missing))
    print(f"checked {len(rows)}; paid {len(out['paid'])}; paid with reviews {out['paid_with_reviews']}", flush=True)
    return 0


NOTICE_OUT = Path(__file__).resolve().parent / "data" / "delisted_notice.yaml"


def notice_pass(delay: float = 1.0) -> int:
    """Apps whose live page carries the exact delisted notice (full crawl). Those pages show no name, developer,
    pricing or reviews, so read them from the newest archived copy before the Nov 20 delisting (the Common Crawl
    record when we have one, else the Wayback Machine) and save them to data/delisted_notice.yaml."""
    import gzip

    from initiatives.shopify_rescue.scripttags import load_apps

    if CC_CACHE.exists():
        RECORDS.update(json.loads(gzip.decompress(CC_CACHE.read_bytes())).get("records", {}))
    for key, page in _load_pages().items():  # cached index pages, no network
        if key.endswith(":pages") or not isinstance(page, list):
            continue
        for h, ts, fn, off, ln in page:
            if ts >= RECORDS.get(h, {}).get("timestamp", ""):
                RECORDS[h] = {"timestamp": ts, "filename": fn, "offset": off, "length": ln}
    prev = {}
    if NOTICE_OUT.exists():  # resume: keep apps already read from an archive
        prev = {r["handle"]: r for r in (yaml.safe_load(NOTICE_OUT.read_text()) or {}).get("apps") or []
                if r.get("name")}
    rows = list(prev.values())

    def write() -> None:
        rows.sort(key=lambda r: -(r.get("reviews") or 0))
        NOTICE_OUT.write_text(yaml.safe_dump(
            {"generated": datetime.now(UTC).isoformat(timespec="seconds"),
             "note": "Pages with Shopify's 'not currently available' notice, enriched from archived copies taken "
                     "before the delisting.", "apps": rows}, sort_keys=False, width=140, allow_unicode=True))

    for a in [x for x in load_apps() if x.get("delisted_notice") and x["handle"] not in prev]:
        h = a["handle"]
        url = f"{sa.BASE}/{h}"
        html, src, when = "", None, None
        if h in RECORDS:
            html, src, when = warc_html(RECORDS[h]), "commoncrawl", RECORDS[h].get("timestamp")
        if not html:
            caps = cdx_rows(f"apps.shopify.com/{h}", "20260101", "20261119", limit=50)
            for cap in list(reversed(caps))[:3]:  # newest three captures at most
                st, page = sa.fetch(f"https://web.archive.org/web/{cap[1]}id_/{url}")
                if st == 200 and page and not sa.DELISTED.search(page):
                    html, src, when = page, "wayback", cap[1]
                    break
                time.sleep(delay)
        rec: dict[str, Any] = {"handle": h, "privacy_url": a.get("privacy_url"), "archived_from": src,
                               "archived_at": when}
        if html:
            parsed = sa.parse_app(url, html)
            rec.update({k: parsed.get(k) for k in ("name", "developer", "pricing", "reviews", "rating", "launched")})
            rec["archived_privacy_url"] = parse_pointers(html).get("privacy_url")
        rows.append(rec)
        write()  # checkpoint after every app: Wayback lookups are slow and the step can time out
        print(f"  {h}: {src or 'no archive'} {rec.get('reviews')} reviews {rec.get('pricing')}", flush=True)
        time.sleep(delay)
    write()
    print(f"delisted-notice apps: {len(rows)}; with archived details: {sum(1 for r in rows if r.get('name'))}")
    return 0


def previous_rows() -> list[dict[str, Any]]:
    """Rows from an earlier partial run, so a rerun after a timeout picks up where it stopped."""
    if not OUT.exists():
        return []
    try:
        d = yaml.safe_load(OUT.read_text()) or {}
    except yaml.YAMLError:
        return []
    if not d.get("partial"):
        return []
    return [r for r in (d.get("paid") or []) + (d.get("free_or_unknown") or []) if r.get("handle")]


def save(rows: list[dict[str, Any]], archived: dict[str, Any], sources: Any, missing: list[str],
         partial: bool) -> dict[str, Any]:
    paid = [r for r in rows if (r.get("pricing") or "").strip().lower() not in ("", "free")]
    paid.sort(key=lambda r: -(r.get("reviews") or 0))
    out = {"generated": datetime.now(UTC).isoformat(timespec="seconds"),
           "window": "archived 2026-10-01..2026-11-19, missing from the 2026-12-14 crawl",
           "archived_handles": len(archived), "sources": sources, "missing": len(missing), "checked": len(rows),
           "partial": partial,
           "paid_with_reviews": sum(1 for r in paid if (r.get("reviews") or 0) > 0),
           "note": "Missing also includes ordinary churn (apps removed for other reasons); "
                   "live_status 404 = page gone.",
           "paid": paid, "free_or_unknown": [r for r in rows if r not in paid]}
    OUT.write_text(yaml.safe_dump(out, sort_keys=False, width=140, allow_unicode=True))
    return out


if __name__ == "__main__":
    sys.exit(main())
