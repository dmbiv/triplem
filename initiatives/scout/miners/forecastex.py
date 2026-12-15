"""ForecastEx public daily data: sizes the ForecastEx Liquidity Incentive Program (Dec 5, 2026 - Dec 31, 2027).

Uses only the documented public downloads linked from https://forecastex.com/data:
    https://forecastex.com/api/download?type=TYPE&date=YYYYMMDD   (TYPE = summary | prices | pairs)
Read-only, LLM-free, no account, no orders. Stores the raw CSV text so analysis can run offline.

    python -m initiatives.scout.miners.forecastex            # last 21 days of summary + prices, last 7 of pairs
    python -m initiatives.scout.miners.forecastex --days 7   # shorter window
"""
from __future__ import annotations

import argparse
import gzip
import json
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
UA = "triplem-scout/1.0 (research; polite)"
BASE = "https://forecastex.com/api/download"


def fetch(url: str, tries: int = 4) -> tuple[int, str]:
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/csv,*/*"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, r.read(60_000_000).decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and i < tries - 1:
                time.sleep(10 * (i + 1))
                continue
            return e.code, ""
        except Exception:  # noqa: BLE001 - network errors are retried, then reported as 0
            time.sleep(3 * (i + 1))
    return 0, ""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=21)
    ap.add_argument("--pair-days", type=int, default=7)
    args = ap.parse_args()

    today = datetime.now(timezone.utc).date()
    out: dict = {"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "files": {}}
    status: dict = {}
    for back in range(0, args.days + 1):
        d: date = today - timedelta(days=back)
        ds = d.strftime("%Y%m%d")
        types = ["summary", "prices"] + (["pairs"] if back <= args.pair_days else [])
        for t in types:
            st, body = fetch(f"{BASE}?type={t}&date={ds}")
            status[f"{t}:{ds}"] = [st, len(body)]
            if st == 200 and body.strip():
                out["files"][f"{t}:{ds}"] = body
            time.sleep(0.5)
    out["status"] = status
    DATA.mkdir(parents=True, exist_ok=True)
    with gzip.open(DATA / "forecastex_raw.json.gz", "wt", encoding="utf-8") as f:
        json.dump(out, f)
    ok = sum(1 for v in status.values() if v[0] == 200 and v[1] > 0)
    print(f"forecastex: {ok}/{len(status)} files saved")
    for k, v in sorted(status.items())[:12]:
        print(" ", k, v)


if __name__ == "__main__":
    main()
