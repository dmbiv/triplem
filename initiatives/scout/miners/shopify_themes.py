"""Shopify Theme Store census: how many themes, at what prices, how much demand (reviews), and how recently
new themes were accepted. LLM-free, polite, public pages only.

    python -m initiatives.scout.miners.shopify_themes   # -> data/shopify_themes.yaml
"""
from __future__ import annotations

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
BASE = "https://themes.shopify.com"


def fetch(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, r.read(3_000_000).decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and i < tries - 1:
                time.sleep(15 * (i + 1))
                continue
            return e.code, ""
        except Exception:
            time.sleep(3 * (i + 1))
    return 0, ""


def theme_links(listing: str) -> set[str]:
    return set(re.findall(r'href="(/themes/[a-z0-9-]+)/(?:styles|presets)/[a-z0-9-]+[^"]*"', listing))


def parse(url, page):
    row = {"url": url, "theme": url.split("/themes/")[1].split("/")[0]}
    for m in re.finditer(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page, re.S):
        try:
            d = json.loads(m.group(1))
        except ValueError:
            continue
        for x in d if isinstance(d, list) else [d]:
            if isinstance(x, dict) and x.get("@type") in ("Product", "SoftwareApplication", "CreativeWork"):
                row["name"] = x.get("name")
                ar = x.get("aggregateRating") or {}
                row["rating"] = ar.get("ratingValue")
                row["reviews"] = ar.get("reviewCount") or ar.get("ratingCount")
                off = x.get("offers") or {}
                off = off[0] if isinstance(off, list) and off else off
                row["price"] = off.get("price") if isinstance(off, dict) else None
                b = x.get("brand") or x.get("author") or {}
                row["developer"] = b.get("name") if isinstance(b, dict) else b
    if not row.get("name"):
        m = re.search(r"<title>(.*?)</title>", page, re.S)
        row["name"] = htmllib.unescape(m.group(1)).strip() if m else None
    if row.get("price") is None:
        m = re.search(r"\$(\d{2,3}(?:\.\d\d)?)\s*USD", page)
        row["price"] = float(m.group(1)) if m else None
    if row.get("reviews") is None:
        m = re.search(r"\((\d[\d,]*)\s+reviews?\)", page) or re.search(r"(\d[\d,]*)\s+reviews?", page)
        row["reviews"] = int(m.group(1).replace(",", "")) if m else None
    m = re.search(r"(\d{1,3})%\s+positive", page)
    row["positive_pct"] = int(m.group(1)) if m else None
    for label in ("Last updated", "Released", "Version"):
        m = re.search(label + r"[^<]{0,40}</[^>]+>\s*<[^>]+>\s*([^<]{3,40})<", page)
        if m:
            row[label.lower().replace(" ", "_")] = m.group(1).strip()
    m = re.search(r'"releaseDate"\s*:\s*"([^"]+)"', page) or re.search(r'"datePublished"\s*:\s*"([^"]+)"', page)
    if m:
        row["released_iso"] = m.group(1)
    m = re.search(r'theme-id-value="(\d+)"', page)
    row["theme_id"] = int(m.group(1)) if m else None
    m = re.search(r'Designed by ([^<]{1,80})', page) or re.search(r'by <a[^>]*href="#ReleaseNotes"[^>]*>([^<]{1,80})', page)
    if m and not row.get("developer"):
        row["developer"] = m.group(1).strip()
    m = re.search(r'Version ([0-9][0-9.]*)(?:<[^>]*>|\s|&bull;|•|·)*((?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, 20\d\d)', page)
    if m:
        row["version"], row["version_date"] = m.group(1), m.group(2)
    return row


def facets() -> int:
    """Count themes per industry, catalog-size and feature filter, joined to reviews from the census.

    Writes data/shopify_theme_facets.yaml: for each filter value, how many themes carry it and how many reviews
    those themes have in total and per theme (a demand proxy). Thin supply with strong reviews = a gap.
    """
    import yaml
    st, first = fetch(f"{BASE}/themes")
    vals: dict[str, list[str]] = {}
    (DATA / "shopify_themes_listing_sample.html").write_text(first[:600000])
    pairs = re.findall(r'(industry|catalog-size|features)(?:%5B%5D|\[\])=([a-z0-9-]+)', first)
    pairs += re.findall(r'name="(industry|catalog-size|features)\[\]"[^>]*?value="([a-z0-9-]+)"', first)
    pairs += [(k, v) for v, k in re.findall(r'value="([a-z0-9-]+)"[^>]*?name="(industry|catalog-size|features)\[\]"', first)]
    for key, val in pairs:
        vals.setdefault(key, [])
        if val not in vals[key]:
            vals[key].append(val)
    # the "applied filters" bar lists every filter value in order: price, industries, catalog sizes, features
    order = list(dict.fromkeys(re.findall(r'data-filter-value="([a-z0-9-]+)"', first)))
    group = None
    for v in order:
        if v in ("free", "paid"):
            continue
        if v in ("one", "few", "some", "lots"):
            group = "catalog-size"
        elif group is None:
            group = "industry"
        elif group == "catalog-size" and v not in ("one", "few", "some", "lots"):
            group = "features"
        vals.setdefault(group, [])
        if v not in vals[group]:
            vals[group].append(v)
    page_text = htmllib.unescape(first)
    for m in re.finditer(r'"(industry|catalog[-_]size|features|layout|design)"\s*:\s*\[(.*?)\]', page_text, re.S):
        key = m.group(1).replace("_", "-")
        for val in re.findall(r'"(?:value|handle|id|key|slug)"\s*:\s*"([a-z0-9-]+)"', m.group(2)):
            vals.setdefault(key, [])
            if val not in vals[key]:
                vals[key].append(val)
    census = yaml.safe_load((DATA / "shopify_themes.yaml").read_text()) if (DATA / "shopify_themes.yaml").exists() else {}
    by_slug = {r["theme"]: r for r in census.get("rows", [])}
    out = {"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "filters": {}}
    for key, values in vals.items():
        for v in values:
            slugs: set[str] = set()
            for page in range(1, 30):
                st, lst = fetch(f"{BASE}/themes?{key}%5B%5D={v}&page={page}")
                new = {l.split("/themes/")[1] for l in theme_links(lst)} - slugs
                if st != 200 or not new:
                    break
                slugs |= new
                time.sleep(1.0)
            rows = [by_slug[s] for s in slugs if s in by_slug]
            rv = [r.get("reviews") or 0 for r in rows]
            newer = [r for r in rows if (r.get("theme_id") or 0) >= 4000]
            out["filters"][f"{key}={v}"] = {
                "themes": len(slugs), "paid": sum(1 for r in rows if (r.get("price") or 0) > 0),
                "reviews_total": sum(rv), "reviews_per_theme": round(sum(rv) / len(rv), 1) if rv else 0,
                "themes_since_2025": len(newer), "median_price": sorted(r["price"] for r in rows if r.get("price"))[
                    len([r for r in rows if r.get("price")]) // 2] if any(r.get("price") for r in rows) else None,
                "top": sorted(((r.get("reviews") or 0), s) for s, r in ((s, by_slug.get(s, {})) for s in slugs))[-5:][::-1]}
    (DATA / "shopify_theme_facets.yaml").write_text(yaml.safe_dump(out, sort_keys=False, allow_unicode=True, width=120))
    print(yaml.safe_dump({k: {kk: vv for kk, vv in v.items() if kk != "top"} for k, v in out["filters"].items()},
                         sort_keys=False))
    return 0


def main() -> int:
    if "--facets" in sys.argv:
        return facets()
    DATA.mkdir(parents=True, exist_ok=True)
    links = set()
    for sort in ("popular", "newest"):
        for page in range(1, 80):
            st, lst = fetch(f"{BASE}/themes?page={page}&sort_by={sort}")
            new = {l for l in theme_links(lst)}
            if st != 200 or not (new - links):
                break
            links |= new
            time.sleep(1.0)
    themes = sorted({l.split("/styles/")[0].split("/presets/")[0] for l in links})
    if not themes:  # dump the first listing page so the link pattern can be fixed
        st, lst = fetch(f"{BASE}/themes?page=1&sort_by=popular")
        hrefs = sorted(set(re.findall(r'href="([^"]{1,120})"', lst)))
        (DATA / "shopify_themes_probe.json").write_text(json.dumps({"status": st, "len": len(lst), "hrefs": hrefs[:400],
                                                                    "head": lst[:3000]}, indent=1))
    rows = []
    for i, t in enumerate(themes):
        st, page = fetch(BASE + t)
        if page:
            rows.append(parse(BASE + t, page))
            if i == 0:
                (DATA / "shopify_themes_page_sample.html").write_text(page[:400000])
        time.sleep(1.0)
    paid = [r for r in rows if (r.get("price") or 0) > 0]
    rev = sorted(int(r["reviews"]) for r in rows if isinstance(r.get("reviews"), (int, float)))
    import yaml
    doc = {"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "themes": len(rows),
           "paid_themes": len(paid), "median_price": sorted(r["price"] for r in paid)[len(paid) // 2] if paid else None,
           "reviews_total": sum(rev), "reviews_median": rev[len(rev) // 2] if rev else None,
           "developers": len({r.get("developer") for r in rows if r.get("developer")}),
           "rows": sorted(rows, key=lambda r: -(r.get("reviews") or 0))}
    (DATA / "shopify_themes.yaml").write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=120))
    print({k: v for k, v in doc.items() if k != "rows"})
    return 0


if __name__ == "__main__":
    sys.exit(main())
