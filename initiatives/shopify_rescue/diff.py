"""Shopify rescue: catch paid apps that leave the App Store (LLM-free; GitHub Actions).

Baseline: the full crawl in initiatives/scout/data/shopify_apps_*.json.gz (every listing's name, developer, pricing,
reviews, support emails, privacy-policy host). Each run fetches only the App Store sitemap (a minute, not hours),
compares handles with the baseline, and writes the paid apps that disappeared, ranked by reviews, to
initiatives/shopify_rescue/data/removed.yaml (cumulative, with the date each was first seen missing).
New listings are added to the baseline in small batches so later removals still have contact details.

  python -m initiatives.shopify_rescue.diff [--add-new 200]
"""

from __future__ import annotations

import argparse
import glob
import gzip
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from initiatives.scout.miners import shopify_apps as sa

ROOT = Path(__file__).resolve().parents[2]
BASE_GLOB = str(ROOT / "initiatives" / "scout" / "data" / "shopify_apps_*.json.gz")
EXTRA = ROOT / "initiatives" / "shopify_rescue" / "data" / "baseline_extra.json.gz"
OUT = ROOT / "initiatives" / "shopify_rescue" / "data" / "removed.yaml"
FREE_ONLY = {"free", "free to install"}


def load_baseline() -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for path in sorted(glob.glob(BASE_GLOB)) + ([str(EXTRA)] if EXTRA.exists() else []):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            for r in json.load(fh).get("rows", []):
                if r.get("handle"):
                    rows[r["handle"]] = r
    return rows


def paid(r: dict[str, Any]) -> bool:
    p = (r.get("pricing") or "").strip().lower()
    return bool(p) and p not in FREE_ONLY


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--add-new", type=int, default=200)
    ap.add_argument("--verify-max", type=int, default=3000, help="live-check at most this many missing handles")
    a = ap.parse_args(argv)
    base = load_baseline()
    if not base:
        print("no baseline yet (the full crawl has not finished)")
        return 0
    rp, maps, _ = sa.robots()
    current = {u.rsplit("/", 1)[-1] for u in sa.sitemap_urls(maps, rp)}
    if sa.SITEMAP_PROBLEMS:
        print("sitemap files unreadable or cut off; not diffing: " + "; ".join(sa.SITEMAP_PROBLEMS))
        return 1
    if len(current) < 0.8 * len(base):
        print(f"sitemap looks incomplete ({len(current)} vs baseline {len(base)}); not diffing")
        return 1
    today = datetime.now(UTC).date().isoformat()
    doc = yaml.safe_load(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"removed": []}
    known = {r["handle"] for r in doc["removed"]}
    missing = [h for h in base if h not in current and h not in known]
    # A handle missing from the sitemap is only a candidate: its page decides. Gone (404/410) is a removal; a live
    # page is a sitemap miss and is not recorded (the 2026-12-15 delisted run showed live apps missing from a crawl).
    gone, live = [], 0
    for h in sorted(missing, key=lambda x: -(base[x].get("reviews") or 0))[: a.verify_max]:
        st, _ = sa.fetch(f"{sa.BASE}/{h}") if rp.can_fetch(sa.UA, f"{sa.BASE}/{h}") else (None, "")
        if st in (404, 410):
            gone.append(h)
        elif st == 200:
            live += 1
        time.sleep(0.5)
    print(f"missing from the sitemap: {len(missing)}; checked {min(len(missing), a.verify_max)}; "
          f"page gone: {len(gone)}; still live: {live}", flush=True)
    back = [r for r in doc["removed"] if r["handle"] in current and not r.get("returned")]
    for r in back:
        r["returned"] = today
    for h in gone:
        r = base[h]
        doc["removed"].append({"handle": h, "first_missing": today, "paid": paid(r),
                               **{k: r.get(k) for k in ("name", "developer", "pricing", "reviews", "rating",
                                                        "support_emails", "privacy_host", "launched", "gadget")}})
    doc["removed"].sort(key=lambda r: (not r["paid"], -(r.get("reviews") or 0)))
    doc["checked"] = today
    doc["baseline_apps"] = len(base)
    doc["listed_now"] = len(current)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("# Written by initiatives/shopify_rescue/diff.py. Paid apps that left the Shopify App Store.\n"
                   + yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=120), encoding="utf-8")
    new = [h for h in current if h not in base][: a.add_new]
    extra = []
    for h in new:
        st, html = sa.fetch(f"{sa.BASE}/{h}")
        if html:
            extra.append(sa.parse_app(f"{sa.BASE}/{h}", html))
        time.sleep(1.0)
    if extra:
        old = []
        if EXTRA.exists():
            with gzip.open(EXTRA, "rt", encoding="utf-8") as fh:
                old = json.load(fh).get("rows", [])
        with gzip.open(EXTRA, "wt", encoding="utf-8") as fh:
            json.dump({"rows": old + extra}, fh)
    paid_gone = [h for h in gone if paid(base[h])]
    print(f"baseline {len(base)}, listed now {len(current)}: {len(gone)} newly missing ({len(paid_gone)} paid), "
          f"{len(back)} back, {len(extra)} new listings added to the baseline")
    for h in paid_gone[:40]:
        r = base[h]
        print(f"  {str(r.get('reviews')):>6}  {str(r.get('pricing'))[:28]:28}  {str(r.get('name'))[:45]}  "
              f"| {r.get('developer')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
