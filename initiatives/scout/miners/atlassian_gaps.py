"""Atlassian migration-gap miner (LLM-free; runs on GitHub Actions, where the Marketplace API is reachable).

Why: Atlassian Data Center reaches end of life on 2029-03-28. New customers could no longer buy DC apps after
2026-03-30, and existing customers' last purchase date is 2028-03-30. Every DC customer has to move to
Cloud, and any DC app with no Cloud version blocks part of that move. DC apps with many installs and no
Cloud version are proven, paid demand that has to land somewhere. A Forge app keeps 100% of revenue up to
$1M lifetime.

What it does: pages the public Marketplace REST API (no auth) for Jira and Confluence apps that have a Data
Center version. It records installs, users, rating and vendor, and checks whether each of the most-installed
ones has a Cloud version under the same key. Output: initiatives/scout/data/atlassian_gaps.yaml, with
DC-only apps ranked by installs. A DC-only app can still have a Cloud successor under a different key or
from another vendor; the scout checks that per gap before anything is built.

  python -m initiatives.scout.miners.atlassian_gaps [--apps jira,confluence] [--check-top 400]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

API = "https://marketplace.atlassian.com/rest/2"
OUT = Path(__file__).resolve().parents[1] / "data" / "atlassian_gaps.yaml"


def get(path: str, params: dict[str, Any] | None = None, *, retries: int = 3) -> tuple[int, Any]:
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "triplem-scout"})
            with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 (fixed https host)
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code in (404, 410):  # missing, or removed from the Marketplace
                return exc.code, None
            if exc.code == 400:
                detail = exc.read().decode("utf-8", "replace")[:500]
                raise RuntimeError(f"400 from {url}: {detail}") from exc
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(5 * (attempt + 1))
                continue
            raise
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt < retries:
                time.sleep(5 * (attempt + 1))
                continue
            raise RuntimeError(f"{url}: {exc}") from exc
    raise RuntimeError(f"{url}: retries exhausted")


def _num(x: Any) -> int:
    try:
        return int(x or 0)
    except (TypeError, ValueError):
        return 0


def summarize(addon: dict[str, Any], application: str) -> dict[str, Any]:
    emb = addon.get("_embedded") or {}
    dist = emb.get("distribution") or {}
    rev = emb.get("reviews") or {}
    vendor = (emb.get("vendor") or {}).get("name") or ""
    link = ((addon.get("_links") or {}).get("alternate") or {}).get("href") or ""
    return {
        "key": addon.get("key"),
        "name": addon.get("name"),
        "application": application,
        "vendor": vendor,
        "tagline": (addon.get("tagLine") or "")[:160],
        "installs": _num(dist.get("totalInstalls")),
        "users": _num(dist.get("totalUsers")),
        "downloads": _num(dist.get("downloads")),
        "rating": rev.get("averageStars"),
        "reviews": _num(rev.get("count")),
        "url": ("https://marketplace.atlassian.com" + link) if link.startswith("/") else link,
    }


def list_dc_apps(application: str, *, cap: int = 4000, page: int = 50) -> list[dict[str, Any]]:
    out, offset = [], 0
    while offset < cap:
        _, body = get("/addons", {"application": application, "hosting": "datacenter",
                                  "limit": page, "offset": offset})
        addons = ((body or {}).get("_embedded") or {}).get("addons") or []
        if not addons:
            break
        out += [summarize(a, application) for a in addons]
        offset += len(addons)
        time.sleep(0.3)
    return out


def has_cloud(key: str) -> bool | None:
    status, _ = get(f"/addons/{urllib.parse.quote(key, safe='')}/versions/latest", {"hosting": "cloud"})
    return {200: True, 404: False}.get(status)


def latest_dc_release(key: str) -> str | None:
    status, body = get(f"/addons/{urllib.parse.quote(key, safe='')}/versions/latest", {"hosting": "datacenter"})
    if status != 200 or not body:
        return None
    return ((body.get("release") or {}).get("date")) or body.get("releaseDate")


def mine(apps: list[str], check_top: int) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for app in apps:
        rows += list_dc_apps(app)
    rows.sort(key=lambda r: -r["installs"])
    for r in rows[:check_top]:
        r["cloud_same_key"] = has_cloud(r["key"])
        r["dc_last_release"] = latest_dc_release(r["key"])
        time.sleep(0.2)
    gaps = [r for r in rows[:check_top] if r.get("cloud_same_key") is False]
    return {
        "generated": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "source": API,
        "dc_apps_listed": len(rows),
        "checked_for_cloud": min(check_top, len(rows)),
        "dc_only_in_checked": len(gaps),
        "dc_only_installs_total": sum(g["installs"] for g in gaps),
        "gaps": gaps,
        "all_checked": [{k: r.get(k) for k in ("key", "name", "installs", "cloud_same_key")}
                        for r in rows[:check_top]],
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--apps", default="jira,confluence")
    p.add_argument("--check-top", type=int, default=400)
    a = p.parse_args(argv)
    doc = mine([x.strip() for x in a.apps.split(",") if x.strip()], a.check_top)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("# Written by initiatives/scout/miners/atlassian_gaps.py (LLM-free). DC apps with no Cloud\n"
                   "# version under the same key, ranked by installs. Check each for other-vendor alternatives.\n"
                   + yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=120), encoding="utf-8")
    print(f"{doc['dc_apps_listed']} DC apps; {doc['dc_only_in_checked']} of the top {doc['checked_for_cloud']} "
          f"have no Cloud version under the same key ({doc['dc_only_installs_total']:,} installs)")
    for g in doc["gaps"][:25]:
        print(f"  {g['installs']:>6}  {g['name'][:60]}  ({g['vendor'][:30]}, last DC release {g['dc_last_release']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
