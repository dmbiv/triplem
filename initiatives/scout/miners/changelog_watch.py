"""Daily LLM-free watch of platform developer changelogs for forced changes (rescue windows) and new programs.

For each source page in initiatives/scout/data/changelog_sources.yaml, find its RSS/Atom feed (the page's
<link rel="alternate">, or a feed URL given directly), read the entries, and keep those whose title or summary
mentions a forced change or a money program (deprecation, sunset, end of support, removal, required migration,
delisting, revenue share, fee, incentive). Entries keep the date they were first seen, so the scout reads only
what is new. Sources without a feed are fingerprinted instead: a changed headline list is reported as one entry.

    python -m initiatives.scout.miners.changelog_watch
Output: initiatives/scout/data/changelog_watch.yaml (cumulative, newest first, capped)
"""
from __future__ import annotations

import hashlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from html import unescape
from pathlib import Path

import yaml

DATA = Path(__file__).resolve().parents[1] / "data"
SOURCES = DATA / "changelog_sources.yaml"
OUT = DATA / "changelog_watch.yaml"
UA = "triplem-scout/1.0 (changelog watch)"
KEEP = 600
KEYWORDS = re.compile(
    r"deprecat|sunset|end[- ]of[- ](life|support|sale)|no longer (be )?(supported|available|work)|will (be )?(removed|"
    r"retired|discontinued|shut ?down|turned off|disabled)|removal|retire|discontinu|shut ?down|breaking change|"
    r"must (migrate|upgrade|update)|required (by|before)|migrat|delist|unpublish|revenue share|rev share|"
    r"listing fee|commission|incentive|rewards? program|payout|monetiz|paid apps?|liquidity (rewards?|incentives?|"
    r"programs?)|rebates?|market.?maker program|designat(ed|ion) .{0,40}contract market|winding down|wind[- ]down|"
    r"closing (down|its doors)|acqui(red|res|sition)|acqui-?hire|join(s|ed)? (openai|anthropic|google|microsoft)", re.I)


def fetch(url: str, timeout: int = 30) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (public pages)
            return r.status, r.read(4_000_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except (urllib.error.URLError, TimeoutError, ValueError):
        return 0, ""


def feed_link(page_url: str, html: str) -> str | None:
    for m in re.finditer(r"<link[^>]+>", html, re.I):
        tag = m.group(0)
        if re.search(r'type="application/(rss|atom)\+xml"', tag, re.I):
            h = re.search(r'href="([^"]+)"', tag)
            if h:
                return urllib.parse.urljoin(page_url, unescape(h.group(1)))
    return None


def text(el: ET.Element | None) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", "".join(el.itertext())))).strip() if el is not None else ""


def _first(children: dict[str, ET.Element], *names: str) -> ET.Element | None:
    """First present child; an Element with no children is falsy, so test against None explicitly."""
    return next((children[n] for n in names if children.get(n) is not None), None)


def parse_feed(xml: str) -> list[dict[str, str]]:
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return []
    out = []
    for item in root.iter():
        tag = item.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        get = {c.tag.split("}")[-1]: c for c in item}
        link = ""
        if "link" in get:
            link = get["link"].attrib.get("href") or (get["link"].text or "")
        out.append({"title": text(_first(get, "title"))[:200],
                    "link": link.strip(),
                    "date": text(_first(get, "pubDate", "updated", "published"))[:40],
                    "summary": text(_first(get, "description", "summary", "content"))[:600]})
    return out


def headlines(html: str) -> list[str]:
    hs = [re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", h))).strip()
          for h in re.findall(r"<h[1-3][^>]*>(.*?)</h[1-3]>", html, re.I | re.S)]
    return [h for h in hs if 4 <= len(h) <= 200][:60]


def main() -> int:
    srcs = (yaml.safe_load(SOURCES.read_text()) or {}).get("sources", [])
    prev = yaml.safe_load(OUT.read_text()) if OUT.exists() else {}
    items = {i["id"]: i for i in (prev or {}).get("items", [])}
    fingerprints = (prev or {}).get("fingerprints", {})
    status = {}
    now = datetime.now(UTC).isoformat(timespec="seconds")
    for s in srcs:
        name, url = s["name"], s["url"]
        st, body = fetch(url)
        feed = url if s.get("is_feed") else (feed_link(url, body) if body else None)
        entries = []
        if feed:
            fst, fbody = (st, body) if feed == url else fetch(feed)
            entries = parse_feed(fbody) if fbody else []
            status[name] = {"page": st, "feed": feed, "entries": len(entries)}
        elif body:
            hs = headlines(body)
            fp = hashlib.sha1("\n".join(hs).encode()).hexdigest()
            changed = fingerprints.get(name) not in (None, fp)
            fingerprints[name] = fp
            status[name] = {"page": st, "feed": None, "headlines": len(hs), "changed": changed}
            if changed:
                new = [h for h in hs if KEYWORDS.search(h)]
                entries = [{"title": h, "link": url, "date": now[:10], "summary": ""} for h in new]
        else:
            status[name] = {"page": st, "feed": None, "error": "unreachable"}
        for e in entries:
            blob = f"{e['title']} {e['summary']}"
            hit = sorted({m.group(0).lower() for m in KEYWORDS.finditer(blob)})
            if not hit:
                continue
            iid = hashlib.sha1(f"{name}|{e['title']}|{e['link']}".encode()).hexdigest()[:16]
            if iid not in items:
                items[iid] = {"id": iid, "platform": name, "category": s.get("category"), "title": e["title"],
                              "link": e["link"], "date": e["date"], "summary": e["summary"][:400],
                              "matched": hit[:6],
                              "first_seen": now}
        time.sleep(0.5)
    ordered = sorted(items.values(), key=lambda i: i["first_seen"], reverse=True)[:KEEP]
    out = {"generated": now, "sources": status, "fingerprints": fingerprints,
           "new_today": sum(1 for i in ordered if i["first_seen"] == now), "items": ordered}
    OUT.write_text(yaml.safe_dump(out, sort_keys=False, width=140, allow_unicode=True))
    print(f"sources {len(srcs)}; with feeds {sum(1 for v in status.values() if v.get('feed'))}; "
          f"new matching items {out['new_today']}; kept {len(ordered)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
