"""JetBrains Marketplace miner: paid plugins whose owners stopped keeping up (LLM-free; GitHub Actions).

Why: JetBrains bills customers for paid plugins (monthly/yearly subscriptions) and every IDE release removes APIs
(2026.2 removed K1 mode; 2026.3 removed Kotlin UI DSL v1 and the bundled okhttp3; 2027.1-2027.2 retire the old
Search Everywhere API). A paid plugin whose latest build does not support the current IDE strands its paying
customers. Paid-plugin transfers go through JetBrains Marketplace Support.

  python -m initiatives.scout.miners.jetbrains_paid --probe     # dump raw API records to learn field names
  python -m initiatives.scout.miners.jetbrains_paid             # full pass over paid and freemium plugins
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

API = "https://plugins.jetbrains.com"
DATA = Path(__file__).resolve().parents[1] / "data"
OUT = DATA / "jetbrains_paid.yaml"
RAW = DATA / "jetbrains_probe.json"
CURRENT_BRANCH = 263   # 2026.3


def get(path: str, params: dict[str, Any] | None = None) -> tuple[int, Any]:
    url = API + path + ("?" + urllib.parse.urlencode(params, doseq=True) if params else "")
    for attempt in range(4):
        req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "triplem-scout"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 (fixed https host)
                body = resp.read(5_000_000).decode("utf-8", "replace")
                try:
                    return resp.status, json.loads(body)
                except ValueError:
                    return resp.status, {"_text": body[:2000]}
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 502, 503) and attempt < 3:
                time.sleep(10 * (attempt + 1))
                continue
            return exc.code, None
        except (urllib.error.URLError, TimeoutError):
            if attempt < 3:
                time.sleep(5 * (attempt + 1))
                continue
            return 0, None
    return 0, None


def branch(build: str | None) -> int | None:
    """'252.23892.409' -> 252; '263.*' -> 263; None/'' -> None (open-ended)."""
    if not build:
        return None
    m = re.match(r"\s*(\d{3})", str(build))
    return int(m.group(1)) if m else None


def search(pricing: str, offset: int, size: int = 100) -> tuple[int, Any]:
    return get("/api/searchPlugins", {"pricingModels": pricing, "max": size, "offset": offset})


def plugin_list(pricing: str, cap: int = 5000) -> list[dict[str, Any]]:
    """Page through search results; fall back to smaller pages if the API rejects the page size."""
    out: list[dict[str, Any]] = []
    seen: set[int] = set()
    for size in (100, 50, 24, 10):
        offset, ok = 0, False
        while offset < cap:
            st, body = search(pricing, offset, size)
            items = (body or {}).get("plugins") if isinstance(body, dict) else body
            if st != 200 or not isinstance(items, list):
                print(f"  {pricing} size={size} offset={offset}: HTTP {st} {str(body)[:200]}")
                break
            ok = True
            if not items:
                break
            for it in items:
                if it.get("id") not in seen:
                    seen.add(it.get("id"))
                    out.append(it)
            offset += len(items)
            time.sleep(0.5)
        if ok:
            break
    print(f"  {pricing}: {len(out)} listed")
    return out


def recent_updates(pid: int, size: int = 12) -> list[dict[str, Any]]:
    st, body = get(f"/api/plugins/{pid}/updates", {"size": size})
    if isinstance(body, list):
        return body
    if isinstance(body, dict) and body.get("updates"):
        return body["updates"]
    return []


def latest_update(pid: int) -> dict[str, Any] | None:
    ups = recent_updates(pid, 1)
    return ups[0] if ups else None


def ms_date(v: Any) -> str | None:
    return datetime.fromtimestamp(int(v) / 1000, UTC).date().isoformat() if str(v or "").isdigit() else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", action="store_true")
    a = ap.parse_args(argv)
    DATA.mkdir(parents=True, exist_ok=True)
    if a.probe:
        raw: dict[str, Any] = {}
        for pricing in ("PAID", "FREEMIUM"):
            st, body = search(pricing, 0, 5)
            raw[f"search_{pricing}"] = {"status": st, "body": body}
        items = (raw["search_PAID"]["body"] or {}).get("plugins") if isinstance(raw["search_PAID"]["body"], dict) else None
        if items:
            pid = items[0].get("id")
            raw["plugin"] = get(f"/api/plugins/{pid}")[1]
            raw["updates"] = get(f"/api/plugins/{pid}/updates", {"size": 2})[1]
        RAW.write_text(json.dumps(raw, indent=1)[:1_000_000], encoding="utf-8")
        print(json.dumps({k: (v if k.startswith("search") else str(v)[:300]) for k, v in raw.items()}, indent=1)[:4000])
        return 0
    rows = []
    for pricing in ("PAID", "FREEMIUM"):
        for p in plugin_list(pricing):
            pid = p.get("id")
            ups = recent_updates(pid)
            up = ups[0] if ups else {}
            # A plugin can ship builds for several IDE lines; it is stranded only if none of its recent builds
            # reaches the current line. An open-ended 'until' counts as compatible.
            branches = [branch(u.get("until") or u.get("untilBuild")) for u in ups]
            open_ended = any(b is None for b in branches) and bool(ups)
            ub = None if open_ended else max([b for b in branches if b is not None], default=None)
            until = up.get("until") or up.get("untilBuild")
            since = up.get("since") or up.get("sinceBuild")
            rows.append({
                "id": pid, "name": p.get("name"), "pricing": pricing, "downloads": p.get("downloads"),
                "rating": p.get("rating"), "vendor": (p.get("vendor") or {}).get("name") if isinstance(p.get("vendor"), dict) else p.get("vendor"),
                "link": API + (p.get("link") or f"/plugin/{pid}"), "latest_version": up.get("version"),
                "latest_date": max([d for d in (ms_date(u.get("cdate")) for u in ups) if d], default=None),
                "since": since, "until": until, "until_branch": ub,
                "max_until_branch": ub,
                "stranded": ub is not None and ub < CURRENT_BRANCH,
            })
            time.sleep(0.3)
    rows = [r for r in rows if "jetbrains" not in str(r.get("vendor") or "").lower()]
    cutoff = (datetime.now(UTC).date().replace(day=1)).isoformat()
    for r in rows:  # walked away: stranded and no upload in the last 9 months
        d = r.get("latest_date")
        r["months_since_update"] = (None if not d else
                                    round((datetime.now(UTC).date() - datetime.fromisoformat(d).date()).days / 30.4, 1))
        r["walked_away"] = bool(r["stranded"] and (r["months_since_update"] or 0) >= 9)
    stranded = [r for r in rows if r["stranded"]]
    for r in stranded:  # public business contact only: never addresses or phone numbers
        st, pl = get(f"/api/plugins/{r['id']}")
        v = (pl or {}).get("vendor") or {}
        r["vendor_public"] = v.get("publicName") or r.get("vendor")
        r["vendor_url"] = v.get("url")
        r["vendor_page"] = API + v["link"] if v.get("link") else None
        r["vendor_email"] = v.get("email") if v.get("showEmail") else None
        r["vendor_verified"] = v.get("isVerified")
        r["trial_days"] = ((pl or {}).get("purchaseInfo") or {}).get("trialPeriod")
        time.sleep(0.3)
    walked = [r for r in stranded if r["walked_away"]]
    doc = {"generated": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
           "current_branch": CURRENT_BRANCH, "paid_or_freemium": len(rows), "stranded": len(stranded),
           "walked_away": len(walked),
           "walked_away_downloads": sum(r.get("downloads") or 0 for r in walked),
           "stranded_rows": sorted(stranded, key=lambda r: -(r.get("downloads") or 0)),
           "all": rows}
    OUT.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=120), encoding="utf-8")
    print(f"{len(rows)} paid/freemium plugins (JetBrains' own excluded); {len(stranded)} have no build for "
          f"{CURRENT_BRANCH} (2026.3); {len(walked)} of those had no upload in 9+ months")
    for r in doc["stranded_rows"][:60]:
        print(f"  {'W' if r['walked_away'] else ' '} {str(r['downloads']):>9}  {r['pricing']:8}  max {r.get('max_until_branch')}  last {r.get('latest_date')}  "
              f"{str(r['name'])[:42]}  | {r.get('vendor_public')}  {'@' if r.get('vendor_email') else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
