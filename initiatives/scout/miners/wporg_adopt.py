"""WordPress.org plugins whose authors are looking for a new owner ("adopt-me" tag), plus popular plugins left
unmaintained. Uses the documented public plugins API (api.wordpress.org/plugins/info/1.2). LLM-free.

Adopting a plugin through WordPress.org's process transfers its directory listing and update channel, so the
existing active installs keep receiving our updates; a separate premium add-on can then be sold.

    python -m initiatives.scout.miners.wporg_adopt     # -> data/wporg_adopt.yaml
"""
from __future__ import annotations

import json
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import yaml

DATA = Path(__file__).resolve().parents[1] / "data"
API = "https://api.wordpress.org/plugins/info/1.2/"
UA = "triplem-scout/1.0 (research; polite)"
FIELDS = {"active_installs": True, "last_updated": True, "rating": True, "num_ratings": True, "tested": True,
          "requires": True, "downloaded": True, "added": True, "support_threads": True,
          "support_threads_resolved": True, "tags": True, "homepage": True, "short_description": True,
          "sections": False, "description": False, "screenshots": False, "banners": False, "icons": False,
          "versions": False, "reviews": False, "contributors": False, "donate_link": True}


def query(params: dict) -> dict | None:
    q = {"action": "query_plugins"}
    for k, v in params.items():
        q[f"request[{k}]"] = v
    for f, on in FIELDS.items():
        q[f"request[fields][{f}]"] = "1" if on else "0"
    url = API + "?" + urllib.parse.urlencode(q)
    for i in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except (urllib.error.URLError, ValueError, TimeoutError):
            time.sleep(5 * (i + 1))
    return None


def collect(params: dict, max_pages: int) -> list[dict]:
    out = []
    for page in range(1, max_pages + 1):
        d = query({**params, "per_page": 250, "page": page})
        ps = (d or {}).get("plugins") or []
        out += ps
        info = (d or {}).get("info") or {}
        if not ps or page >= int(info.get("pages") or 1):
            break
        time.sleep(1.0)
    return out


def row(p: dict) -> dict:
    return {"slug": p.get("slug"), "name": p.get("name"), "installs": p.get("active_installs"),
            "last_updated": p.get("last_updated"), "tested": p.get("tested"), "rating": p.get("rating"),
            "ratings": p.get("num_ratings"), "threads": p.get("support_threads"),
            "resolved": p.get("support_threads_resolved"), "added": p.get("added"),
            "author": p.get("author_profile"), "homepage": p.get("homepage"),
            "tags": list((p.get("tags") or {}).keys())[:8], "short": p.get("short_description")}


def main() -> int:
    DATA.mkdir(parents=True, exist_ok=True)
    adopt = [row(p) for p in collect({"tag": "adopt-me"}, 20)]
    # popular plugins (first 50 pages of the 'popular' browse = top ~12,500 by installs) to find stale ones
    popular = [row(p) for p in collect({"browse": "popular"}, 50)]
    now = datetime.now(timezone.utc)

    def age_days(r):
        try:
            return (now - datetime.strptime(r["last_updated"][:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)).days
        except (TypeError, ValueError):
            return None

    for r in adopt + popular:
        r["days_since_update"] = age_days(r)
    stale = [r for r in popular if (r["days_since_update"] or 0) > 730 and (r["installs"] or 0) >= 10000]
    inst = sorted((r["installs"] or 0) for r in adopt)
    doc = {"generated": now.isoformat(timespec="seconds"), "adopt_me": len(adopt),
           "adopt_me_installs_total": sum(inst), "adopt_me_installs_p50": inst[len(inst) // 2] if inst else None,
           "adopt_me_10k_plus": sum(1 for x in inst if x >= 10000),
           "adopt_me_100k_plus": sum(1 for x in inst if x >= 100000),
           "popular_scanned": len(popular), "popular_stale_2y_10k_plus": len(stale),
           "adopt": sorted(adopt, key=lambda r: -(r["installs"] or 0)),
           "stale_popular": sorted(stale, key=lambda r: -(r["installs"] or 0))[:300]}
    (DATA / "wporg_adopt.yaml").write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=140))
    print({k: v for k, v in doc.items() if k not in ("adopt", "stale_popular")})
    for r in doc["adopt"][:25]:
        print(r["installs"], r["slug"], r["last_updated"], r["rating"], r["ratings"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
