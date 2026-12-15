"""CFTC exchange-rule filings watcher: finds new incentive / liquidity / rebate programs as exchanges file them.

Kalshi's and ForecastEx's open liquidity programs were found by reading CFTC rule filings. New exchanges
(and new programs at old ones) self-certify their programs at cftc.gov before or as they start. This miner
reads the public Designated Contract Market rules listing (newest pages first), keeps filings whose
description mentions an incentive-type program, and records the document links, so the dispatcher can read
the new ones and check whether retail members can earn from them. LLM-free, read-only.

    python -m initiatives.scout.miners.cftc_incentives [--pages 8] [--probe]
Output: initiatives/scout/data/cftc_incentives.yaml (cumulative; new filings flagged with first_seen)
Source: https://www.cftc.gov/IndustryOversight/IndustryFilings/TradingOrganizationRules?page=N
"""
from __future__ import annotations

import argparse
import html as htmllib
import re
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

import yaml

DATA = Path(__file__).resolve().parents[1] / "data"
OUT = DATA / "cftc_incentives.yaml"
BASE = "https://www.cftc.gov"
LIST = BASE + "/IndustryOversight/IndustryFilings/TradingOrganizationRules?page={}"
UA = "triplem-scout/1.0 (research; polite)"
KEYWORDS = re.compile(r"incentive|liquidity|rebate|reward|promotion|maker|market maker|bonus|loyalty|referral|"
                      r"stipend|retainer|discount program|fee holiday|fee waiver|volume tier", re.I)


def fetch(url: str) -> tuple[int, str]:
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
            with urllib.request.urlopen(req, timeout=40) as r:  # noqa: S310 - fixed https host
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and i < 2:
                time.sleep(15 * (i + 1))
                continue
            return e.code, ""
        except Exception:  # noqa: BLE001 - network error; retry
            time.sleep(5)
    return 0, ""


def text(s: str) -> str:
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def parse(page_html: str) -> list[dict]:
    rows = []
    body = page_html.split("<tbody", 1)[-1]
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", body, re.S):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        if len(tds) < 4:
            continue
        links = sorted(set(re.findall(r'href="([^"]+)"', tr)))
        links = [BASE + h if h.startswith("/") else h for h in links]
        rows.append({
            "org": text(tds[0]),
            "description": text(tds[1])[:600],
            "received": text(tds[2]),
            "status": text(tds[3]),
            "status_date": text(tds[4]) if len(tds) > 4 else "",
            "links": links[:8],
        })
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=int, default=8)
    ap.add_argument("--probe", action="store_true")
    args = ap.parse_args()
    DATA.mkdir(parents=True, exist_ok=True)
    if args.probe:
        st, h = fetch(LIST.format(0))
        (DATA / "cftc_rules_page0.html").write_text(h[:400_000])
        print("probe", st, len(h), "rows parsed:", len(parse(h)))
        return
    old = yaml.safe_load(OUT.read_text()) if OUT.exists() else {}
    known = {(r["org"], r["description"][:200], r["received"]): r for r in (old.get("filings") or [])}
    now = datetime.now(UTC).isoformat(timespec="seconds")
    scanned = hits = 0
    for p in range(args.pages):
        st, h = fetch(LIST.format(p))
        if st != 200:
            break
        for r in parse(h):
            scanned += 1
            if not KEYWORDS.search(r["description"]):
                continue
            hits += 1
            k = (r["org"], r["description"][:200], r["received"])
            if k not in known:
                r["first_seen"] = now
                known[k] = r
        time.sleep(1.5)
    filings = sorted(known.values(), key=lambda r: (r.get("first_seen", ""), r["received"]), reverse=True)
    out = {"generated": now, "rows_scanned_this_run": scanned, "matches_this_run": hits,
           "keywords": KEYWORDS.pattern, "filings": filings[:600]}
    OUT.write_text(yaml.safe_dump(out, sort_keys=False, width=140, allow_unicode=True))
    print(f"cftc_incentives: scanned {scanned} rows, {hits} incentive-type, {len(filings)} kept")


if __name__ == "__main__":
    main()
