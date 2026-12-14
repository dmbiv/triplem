"""Atlassian Connect orphan miner (LLM-free; runs on GitHub Actions).

Why: Atlassian ends support for Connect, its old cloud app framework, on 2027-01-31. Connect apps have not
been able to ship updates since 2026-03-31, and Atlassian tells admins whose apps were not moved to Forge to
find a replacement on the Marketplace. Forge apps keep 100% of revenue up to $1M lifetime per partner.
Apps still on Connect with many installs are customers about to need a replacement.

What it does: lists cloud apps for Jira, Confluence and Jira Service Management with installs, reads the
latest cloud version of the most-installed ones, and flags apps whose latest cloud release predates the
Connect update freeze. It also keeps a few raw API records (data/atlassian_connect_raw.json) so the framework
fields can be read exactly; once a reliable Connect/Forge field is known it is used directly.

  python -m initiatives.scout.miners.atlassian_connect [--check-top 1500]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml

from initiatives.scout.miners.atlassian_gaps import get, summarize

DATA = Path(__file__).resolve().parents[1] / "data"
OUT = DATA / "atlassian_connect.yaml"
RAW = DATA / "atlassian_connect_raw.json"
FREEZE = date(2026, 3, 31)          # Connect descriptors could not be updated after this
APPS = ("jira", "confluence", "jsm")


def list_cloud_apps(application: str, *, cap: int = 6000, page: int = 50) -> tuple[list[dict], dict | None]:
    out, offset, first_raw = [], 0, None
    while offset < cap:
        status, body = get("/addons", {"application": application, "hosting": "cloud", "limit": page, "offset": offset})
        addons = ((body or {}).get("_embedded") or {}).get("addons") or []
        if not addons:
            break
        if first_raw is None:
            first_raw = addons[0]
        out += [summarize(a, application) for a in addons]
        offset += len(addons)
        time.sleep(0.3)
    return out, first_raw


def framework_hints(raw: dict[str, Any]) -> dict[str, Any]:
    """Read whatever the version record says about Connect vs Forge, without assuming field names."""
    text = json.dumps(raw)
    links = raw.get("_links") or {}
    artifact = ((links.get("artifact") or {}).get("href")) or ""
    hints: dict[str, Any] = {
        "artifact": artifact[:200],
        "descriptor_json": artifact.endswith(".json") or "atlassian-connect" in artifact,
        "mentions_forge": bool(re.search(r"(?i)forge", text)),
        "mentions_connect": bool(re.search(r"(?i)connect", text)),
    }
    dep = raw.get("deployment") or {}
    cloud = raw.get("cloud") or {}
    hints["connect"] = dep.get("connect")                       # True on Connect descriptors
    hints["forge_app_id"] = bool(cloud.get("appId"))            # Forge apps carry an ARI app id
    hints["framework"] = ("connect" if dep.get("connect") and not cloud.get("appId") else
                          "connect-on-forge" if dep.get("connect") else
                          "forge" if cloud.get("appId") else "unknown")
    for key in ("frameworkDetails", "frameworkId", "isForge", "runsOnAtlassian"):
        for container in (raw, raw.get("_embedded") or {}, raw.get("deployment") or {}):
            if key in container:
                hints[key] = container[key]
    return hints


def latest_cloud(key: str) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    import urllib.parse
    status, body = get(f"/addons/{urllib.parse.quote(key, safe='')}/versions/latest", {"hosting": "cloud"})
    if status != 200 or not body:
        return None, {}
    rel = body.get("release") or {}
    info = {
        "release_date": rel.get("date") or body.get("releaseDate"),
        "payment_model": body.get("paymentModel"),
        "version": body.get("name"),
        **framework_hints(body),
    }
    return body, info


def mine(check_top: int) -> dict[str, Any]:
    rows, raws = [], {"addon_list_samples": [], "version_samples": []}
    for app in APPS:
        got, first = list_cloud_apps(app)
        rows += got
        if first:
            raws["addon_list_samples"].append(first)
    by_key: dict[str, dict] = {}
    for r in rows:  # the same app can be listed under several products
        k = r["key"]
        if k not in by_key or r["installs"] > by_key[k]["installs"]:
            prods = sorted(set((by_key.get(k) or {}).get("products", [])) | {r["application"]})
            by_key[k] = {**r, "products": prods}
        else:
            by_key[k]["products"] = sorted(set(by_key[k]["products"]) | {r["application"]})
    ranked = sorted(by_key.values(), key=lambda r: -r["installs"])
    errors = 0
    for i, r in enumerate(ranked[:check_top]):
        try:
            raw, info = latest_cloud(r["key"])
        except Exception as exc:  # one bad record must not lose the whole run
            errors += 1
            r["error"] = str(exc)[:200]
            if errors > 50:
                raise
            continue
        r.update(info)
        if raw is not None and len(raws["version_samples"]) < 6 and (i < 3 or info.get("descriptor_json")):
            raws["version_samples"].append({"key": r["key"], "raw": raw})
        time.sleep(0.15)
    checked = ranked[:check_top]

    def stale(r: dict) -> bool:
        d = (r.get("release_date") or "")[:10]
        return bool(d) and date.fromisoformat(d) <= FREEZE

    stale_rows = [r for r in checked if stale(r)]
    orphans = [r for r in checked if r.get("framework") == "connect"]
    paid = [r for r in orphans if (r.get("payment_model") or "").lower() not in ("", "free")]
    RAW.write_text(json.dumps(raws, indent=1)[:2_000_000], encoding="utf-8")
    return {
        "generated": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "freeze_date": FREEZE.isoformat(),
        "cloud_apps_listed": len(by_key),
        "checked": len(checked),
        "framework_counts": {f: sum(1 for r in checked if r.get("framework") == f)
                              for f in ("forge", "connect-on-forge", "connect", "unknown")},
        "connect_only": len(orphans),
        "connect_only_paid": len(paid),
        "connect_only_installs": sum(r["installs"] for r in orphans),
        "connect_only_paid_installs": sum(r["installs"] for r in paid),
        "stale_since_freeze": len(stale_rows),
        "errors": errors,
        "orphans": orphans,
        "all_checked": [{k: r.get(k) for k in ("key", "name", "installs", "release_date", "payment_model",
                                                "framework", "products")} for r in checked],
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--check-top", type=int, default=1500)
    a = p.parse_args(argv)
    doc = mine(a.check_top)
    DATA.mkdir(parents=True, exist_ok=True)
    OUT.write_text("# Written by initiatives/scout/miners/atlassian_connect.py (LLM-free). Cloud apps whose latest\n"
                   "# release predates the 2026-03-31 Connect update freeze, ranked by installs.\n"
                   + yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=120), encoding="utf-8")
    print(f"{doc['cloud_apps_listed']} cloud apps; checked top {doc['checked']}: {doc['framework_counts']}; "
          f"Connect-only {doc['connect_only']} ({doc['connect_only_installs']:,} installs), paid {doc['connect_only_paid']} "
          f"({doc['connect_only_paid_installs']:,} installs)")
    for r in doc["orphans"][:60]:
        print(f"  {r['installs']:>6}  {str(r.get('payment_model'))[:10]:10}  {str(r.get('release_date'))[:10]}  "
              f"{r['name'][:55]}  ({r['vendor'][:28]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
