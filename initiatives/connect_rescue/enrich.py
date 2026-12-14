"""Enrich Connect rescue targets (LLM-free; runs on GitHub Actions, where the Marketplace API is reachable).

For every stale paid Connect app in initiatives/scout/data/connect_rescue_targets.yaml this adds:
- the vendor's public business contact from its Marketplace partner profile (email and support/home URLs only),
- the five most recent reviews (date, stars, first 300 characters) to show whether customers are still there,
- the app's Connect descriptor when the Marketplace links to it: its modules and scopes, which decide how hard
  the Forge port is.

Output: initiatives/connect_rescue/data/targets.yaml. A raw sample of one version and one vendor record goes to
data/raw_samples.json so field names can be checked.

  python -m initiatives.connect_rescue.enrich
"""

from __future__ import annotations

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

from initiatives.scout.miners.atlassian_gaps import get

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1] / "initiatives" / "scout" / "data" / "connect_rescue_targets.yaml"
OUT = HERE / "data" / "targets.yaml"
RAW = HERE / "data" / "raw_samples.json"


def hrefs(obj: Any, path: str = "") -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "href" and isinstance(v, str):
                out.append((path, v))
            else:
                out += hrefs(v, f"{path}.{k}" if path else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:20]):
            out += hrefs(v, f"{path}[{i}]")
    return out


def fetch_json(url: str) -> Any:
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "triplem-rescue"})
    with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310 (descriptor URLs come from the Marketplace)
        return json.loads(resp.read(2_000_000).decode("utf-8", "replace"))


def descriptor_summary(d: dict[str, Any]) -> dict[str, Any]:
    modules = d.get("modules") or {}
    return {
        "base_url_host": urllib.parse.urlparse(str(d.get("baseUrl") or "")).netloc,
        "scopes": d.get("scopes") or [],
        "modules": {k: (len(v) if isinstance(v, list) else 1) for k, v in modules.items()},
        "lifecycle": sorted((d.get("lifecycle") or {}).keys()),
        "authentication": (d.get("authentication") or {}).get("type"),
    }


EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
SKIP_EMAIL = ("sentry", "example.", "wixpress", "@2x", ".png", ".jpg", "atlassian.com")


def fetch_text(url: str) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (triplem-rescue)", "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310 (public vendor pages)
            return resp.status, resp.read(1_500_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, ""
    except (urllib.error.URLError, TimeoutError):
        return 0, ""


def emails_in(text: str) -> list[str]:
    found = []
    for e in EMAIL.findall(text or ""):
        e = e.strip(".").lower()
        if not any(x in e for x in SKIP_EMAIL) and e not in found:
            found.append(e)
    return found[:5]


def vendor_contact(vendor_id: str, key: str, vendor_page: str | None, raw: dict) -> dict[str, Any]:
    """Public business contact: Marketplace vendor/app records first, then the vendor's public pages."""
    out: dict[str, Any] = {}
    for url in (f"https://marketplace.atlassian.com/rest/2/vendors/{vendor_id}",
                f"https://marketplace.atlassian.com/rest/3/vendors/{vendor_id}"):
        st, txt = fetch_text(url)
        raw.setdefault("vendor_tries", []).append({"url": url, "status": st, "head": txt[:1500]})
        if st == 200 and txt:
            out.setdefault("vendor_record_emails", emails_in(txt))
    _, addon = get(f"/addons/{urllib.parse.quote(key, safe='')}")
    if addon and "addon" not in raw:
        raw["addon"] = addon
    links = [u for _, u in hrefs(addon or {})]
    text = json.dumps(addon or {})
    out["listing_emails"] = emails_in(text)
    out["support_links"] = [u for u in links if any(w in u.lower() for w in ("support", "contact", "servicedesk",
                                                                               "help", "jira", "atlassian.net"))][:4]
    homes = [u for u in links if u.startswith("http") and "marketplace.atlassian.com" not in u]
    if vendor_page:
        st, html = fetch_text(vendor_page)
        out["vendor_page_emails"] = emails_in(html)
    for u in homes[:2]:
        st, html = fetch_text(u)
        if html:
            out.setdefault("site_emails", [])
            out["site_emails"] += [e for e in emails_in(html) if e not in out["site_emails"]]
    best = (out.get("vendor_record_emails") or out.get("listing_emails") or out.get("vendor_page_emails")
            or out.get("site_emails") or [])
    if best:
        out["contact_email"] = best[0]
    return {k: v for k, v in out.items() if v}


def recent_reviews(key: str) -> list[dict[str, Any]]:
    _, body = get(f"/addons/{urllib.parse.quote(key, safe='')}/reviews", {"sort": "recent", "limit": 5})
    items = ((body or {}).get("_embedded") or {}).get("reviews") or []
    return [{"date": (r.get("date") or "")[:10], "stars": r.get("stars"),
             "text": (r.get("review") or "")[:300]} for r in items]


def connect_descriptor(key: str, raw: dict) -> tuple[str | None, dict[str, Any] | None]:
    status, body = get(f"/addons/{urllib.parse.quote(key, safe='')}/versions/latest", {"hosting": "cloud"})
    if status != 200 or not body:
        return None, None
    if "version" not in raw:
        raw["version"] = body
    for path, url in hrefs(body):
        if url.endswith(".json") or "descriptor" in path.lower() or "atlassian-connect" in url:
            try:
                d = fetch_json(url)
            except (urllib.error.URLError, TimeoutError, ValueError) as exc:
                return url, {"error": str(exc)[:160]}
            if isinstance(d, dict) and ("modules" in d or "baseUrl" in d):
                return url, descriptor_summary(d)
    return None, None


def main() -> int:
    src = yaml.safe_load(SRC.read_text(encoding="utf-8"))
    raw: dict[str, Any] = {}
    rows = []
    for r in src.get("rows", []):
        row = dict(r)
        try:
            if r.get("vendor_id"):
                row.update(vendor_contact(str(r["vendor_id"]), r["key"], r.get("vendor_page"), raw))
            row["recent_reviews"] = recent_reviews(r["key"])
            url, desc = connect_descriptor(r["key"], raw)
            row["descriptor_url"] = url
            row["descriptor"] = desc
        except Exception as exc:  # keep going; one bad record must not lose the run
            row["enrich_error"] = str(exc)[:200]
        rows.append(row)
        time.sleep(0.3)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    RAW.write_text(json.dumps(raw, indent=1)[:1_000_000], encoding="utf-8")
    doc = {"generated": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
           "source": str(SRC.relative_to(HERE.parents[1])), "rows": rows}
    OUT.write_text("# Written by initiatives/connect_rescue/enrich.py (LLM-free). Public Marketplace data only.\n"
                   + yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=120), encoding="utf-8")
    with_contact = sum(1 for r in rows if r.get("contact_email"))
    with_desc = sum(1 for r in rows if (r.get("descriptor") or {}).get("modules"))
    print(f"{len(rows)} targets; contact found for {with_contact}; descriptor read for {with_desc}")
    for r in rows[:50]:
        d = r.get("descriptor") or {}
        print(f"  {r['installs']:>5} {'WALKED' if r.get('vendor_walked_away') else 'active':6} "
              f"{(r.get('contact_email') or '-')[:28]:28} "
              f"rev:{(r.get('recent_reviews') or [{}])[0].get('date', '-'):10} "
              f"mods:{','.join(sorted((d.get('modules') or {}).keys()))[:60]:60} {r['name'][:40]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
