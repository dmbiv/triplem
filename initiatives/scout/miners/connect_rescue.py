"""Connect rescue targets (LLM-free; runs on GitHub Actions after atlassian_connect).

The idea being measured: paid Marketplace apps still on Connect with no release since the 2026-03-31 freeze
have paying customers and owners who have not moved them to Forge before Connect support ends (2027-01-31).
Atlassian transfers apps between partners on request; a Forge successor keeps the listing and reviews; and
Forge pays 0% revenue share up to $1M lifetime against 25% for Connect apps. So an owner who will not migrate
may sell or hand over the app, and the buyer's agents do the migration.

For each stale paid Connect app this records: the vendor and its Marketplace page, how many of the vendor's
cloud apps shipped anything since the freeze (a vendor that ships nothing has probably walked away), and the
app's live cloud price tiers. No contact details are collected here.

  python -m initiatives.scout.miners.connect_rescue
"""

from __future__ import annotations

import sys
import time
import urllib.parse
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml

from initiatives.scout.miners.atlassian_connect import FREEZE, latest_cloud
from initiatives.scout.miners.atlassian_gaps import get

DATA = Path(__file__).resolve().parents[1] / "data"
SRC = DATA / "atlassian_connect.yaml"
OUT = DATA / "connect_rescue_targets.yaml"


def vendor_of(key: str) -> dict[str, Any]:
    _, body = get(f"/addons/{urllib.parse.quote(key, safe='')}")
    emb = (body or {}).get("_embedded") or {}
    v = emb.get("vendor") or {}
    href = ((v.get("_links") or {}).get("self") or {}).get("href") or ""
    page = ((v.get("_links") or {}).get("alternate") or {}).get("href") or ""
    return {"vendor_id": href.rstrip("/").split("/")[-1] if href else None, "vendor": v.get("name"),
            "vendor_page": ("https://marketplace.atlassian.com" + page) if page.startswith("/") else page}


def vendor_activity(vendor_id: str) -> dict[str, Any]:
    _, body = get(f"/addons/vendor/{vendor_id}", {"hosting": "cloud", "limit": 50})
    apps = ((body or {}).get("_embedded") or {}).get("addons") or []
    shipped = 0
    for a in apps[:25]:
        try:
            _, info = latest_cloud(a.get("key"))
        except Exception:
            continue
        d = (info.get("release_date") or "")[:10]
        if d and date.fromisoformat(d) > FREEZE:
            shipped += 1
        time.sleep(0.1)
    return {"vendor_cloud_apps": len(apps), "vendor_apps_shipped_since_freeze": shipped}


def price_tiers(key: str) -> list[dict[str, Any]]:
    status, body = get(f"/addons/{urllib.parse.quote(key, safe='')}/pricing/cloud/live")
    if status != 200 or not body:
        return []
    items = body.get("items") or body.get("tiers") or []
    out = []
    for it in items[:40]:
        units = it.get("unitCount") or it.get("userTier") or it.get("ceiling")
        amount = it.get("amount") or it.get("monthlyAmount") or it.get("price")
        if units is not None and amount is not None:
            out.append({"users": units, "amount": amount, "months": it.get("monthsValid")})
    return out


def monthly_at(tiers: list[dict[str, Any]], users: int) -> float | None:
    """Monthly price at a site size, from whatever tier shape the API returned (None if unknown)."""
    monthly = [t for t in tiers if (t.get("months") in (None, 1)) and isinstance(t.get("amount"), (int, float))]
    for t in sorted(monthly, key=lambda t: float(t["users"]) if str(t["users"]).replace(".", "").isdigit() else 1e9):
        try:
            if float(t["users"]) >= users:
                return float(t["amount"])
        except (TypeError, ValueError):
            continue
    return None


def main() -> int:
    src = yaml.safe_load(SRC.read_text(encoding="utf-8"))
    targets = [r for r in src.get("orphans", [])
               if r.get("stale") and (r.get("payment_model") or "").lower() not in ("", "free")]
    seen_vendor: dict[str, dict] = {}
    rows = []
    for r in sorted(targets, key=lambda r: -r["installs"]):
        row = {k: r.get(k) for k in ("key", "name", "installs", "rating", "reviews", "release_date",
                                     "payment_model", "products", "url", "forge_alternatives", "top_forge_alts")}
        try:
            row.update(vendor_of(r["key"]))
            vid = row.get("vendor_id")
            if vid and vid not in seen_vendor:
                seen_vendor[vid] = vendor_activity(vid)
            row.update(seen_vendor.get(vid) or {})
            tiers = price_tiers(r["key"])
            row["price_tiers"] = tiers[:12]
            row["monthly_10_users"] = monthly_at(tiers, 10)
            row["monthly_50_users"] = monthly_at(tiers, 50)
        except Exception as exc:
            row["error"] = str(exc)[:200]
        row["vendor_walked_away"] = row.get("vendor_apps_shipped_since_freeze") == 0
        rows.append(row)
        time.sleep(0.2)
    doc = {
        "generated": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "rule": "paid, still on Connect, no release since 2026-03-31; vendor_walked_away = none of the vendor's "
                "cloud apps shipped since then",
        "targets": len(rows),
        "targets_installs": sum(r["installs"] for r in rows),
        "walked_away": sum(1 for r in rows if r["vendor_walked_away"]),
        "walked_away_installs": sum(r["installs"] for r in rows if r["vendor_walked_away"]),
        "rows": rows,
    }
    OUT.write_text("# Written by initiatives/scout/miners/connect_rescue.py (LLM-free).\n"
                   + yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=120), encoding="utf-8")
    print(f"{doc['targets']} stale paid Connect apps ({doc['targets_installs']:,} installs); vendor shipped nothing "
          f"since the freeze for {doc['walked_away']} ({doc['walked_away_installs']:,} installs)")
    for r in rows:
        print(f"  {r['installs']:>5}  {'WALKED' if r['vendor_walked_away'] else 'active':6}  "
              f"$10u={r.get('monthly_10_users')}  $50u={r.get('monthly_50_users')}  alts={r.get('forge_alternatives')}  "
              f"{(r.get('name') or '')[:45]}  ({(r.get('vendor') or '')[:25]}, "
              f"{r.get('vendor_apps_shipped_since_freeze')}/{r.get('vendor_cloud_apps')} shipped)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
