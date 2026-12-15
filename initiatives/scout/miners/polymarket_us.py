"""Polymarket US liquidity rewards: static estimate for the low-capital 'cheap side' strategy.

Uses only documented public sources: GET https://gateway.polymarket.us/v1/markets (no auth),
GET https://gateway.polymarket.us/v1/markets/{slug}/book (no auth), and the public rewards page
https://polymarket.us/rewards for program pools, discount factors, target sizes and max spreads.
Read-only, LLM-free, no account, no orders.

    python -m initiatives.scout.miners.polymarket_us --probe   # save raw samples to data/polyus_probe.json
    python -m initiatives.scout.miners.polymarket_us           # snapshot -> data/polyus_raw.json.gz + summary
"""
from __future__ import annotations

import argparse
import gzip
import html as htmllib
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
UA = "triplem-scout/1.0 (research; polite)"
GATEWAY = "https://gateway.polymarket.us/v1"
REWARDS = "https://polymarket.us/rewards"


def fetch(url: str, tries: int = 4, accept: str = "application/json") -> tuple[int, str]:
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, r.read(8_000_000).decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and i < tries - 1:
                time.sleep(10 * (i + 1))
                continue
            return e.code, ""
        except Exception:  # noqa: BLE001 - network errors are retried, then reported as 0
            time.sleep(3 * (i + 1))
    return 0, ""


def get_json(path: str, params: dict | None = None):
    q = "?" + urllib.parse.urlencode(params, doseq=True) if params else ""
    st, body = fetch(GATEWAY + path + q)
    if st != 200:
        return None
    try:
        return json.loads(body)
    except ValueError:
        return None


def rewards_page() -> tuple[int, str]:
    return fetch(REWARDS, accept="text/html")


def page_json(page: str) -> list:
    """Server-rendered JSON embedded in the public rewards page (Next.js data or JSON scripts)."""
    out = []
    for m in re.finditer(r'<script[^>]*(?:id="__NEXT_DATA__"|type="application/json")[^>]*>(.*?)</script>', page, re.S):
        try:
            out.append(json.loads(m.group(1)))
        except ValueError:
            pass
    # Next.js app router streams JSON fragments inside self.__next_f.push([...]) calls
    for m in re.finditer(r'self\.__next_f\.push\(\[\d+,\s*"(.*?)"\]\)', page, re.S):
        s = m.group(1)
        try:
            s = json.loads('"' + s + '"')
        except ValueError:
            continue
        for j in re.finditer(r'(\{"(?:programs|timePeriods|rewardPool|marketSlug)".*)', s):
            try:
                out.append(json.loads(j.group(1)))
            except ValueError:
                pass
    return out


def stream_programs(page: str) -> list[dict]:
    """The public rewards page streams its schedule as JSON ({"programs":[...]}) inside self.__next_f.push calls."""
    parts = []
    for m in re.finditer(r'self\.__next_f\.push\(\[\d+,\s*"((?:[^"\\]|\\.)*)"\]\)', page, re.S):
        try:
            parts.append(json.loads('"' + m.group(1) + '"'))
        except ValueError:
            continue
    s = "".join(parts)
    i = s.find('{"programs":[')
    if i < 0:
        return []
    depth, instr, esc = 0, False, False
    for k in range(i, len(s)):
        c = s[k]
        if instr:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                instr = False
        elif c == '"':
            instr = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(s[i:k + 1]).get("programs") or []
                except ValueError:
                    return []
    return []


def table_rows(page: str) -> list[list[str]]:
    rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S):
        cells = [re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", c))).strip()
                 for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)]
        if cells:
            rows.append(cells)
    return rows


def find_programs(obj, acc: list) -> None:
    """Collect dicts that look like incentive programs anywhere in a JSON tree."""
    if isinstance(obj, dict):
        keys = set(obj)
        if "timePeriods" in keys and ("marketSlug" in keys or "slug" in keys):
            acc.append(obj)
        for v in obj.values():
            find_programs(v, acc)
    elif isinstance(obj, list):
        for v in obj:
            find_programs(v, acc)


def markets(limit: int = 200, max_pages: int = 60) -> list[dict]:
    out, offset = [], 0
    for _ in range(max_pages):
        d = get_json("/markets", {"active": "true", "closed": "false", "limit": limit, "offset": offset})
        ms = (d or {}).get("markets") or []
        if not ms:
            break
        out += ms
        offset += len(ms)
        time.sleep(0.3)
    return out


def book(slug: str) -> dict | None:
    d = get_json(f"/markets/{urllib.parse.quote(slug)}/book")
    return (d or {}).get("marketData") or d


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--max-books", type=int, default=20000)
    a = ap.parse_args()
    DATA.mkdir(parents=True, exist_ok=True)
    st, page = rewards_page()
    blobs = page_json(page)
    progs: list = []
    for b in blobs:
        find_programs(b, progs)
    rows = table_rows(page)
    if a.probe:
        ms = markets(limit=50, max_pages=1)
        sample_book = book(ms[0]["slug"]) if ms and ms[0].get("slug") else None
        (DATA / "polyus_probe.json").write_text(json.dumps({
            "rewards_status": st, "rewards_len": len(page), "json_blobs": len(blobs), "programs_found": len(progs),
            "program_sample": progs[:3], "table_rows": rows[:40], "rewards_head": page[:3000],
            "markets_sample": ms[:3], "book_sample": sample_book}, indent=1, default=str)[:900000])
        print(json.dumps({"rewards_status": st, "rewards_len": len(page), "json_blobs": len(blobs),
                          "programs_found": len(progs), "table_rows": len(rows), "markets": len(ms)}))
        return 0
    with gzip.open(DATA / "polyus_rewards.html.gz", "wt") as f:
        f.write(page)
    progs = stream_programs(page) or progs
    ms = markets()
    by_slug = {m.get("slug"): m for m in ms if m.get("slug")}
    # books for every market in the non-sports programs (sports 'live'/'day_of' programs are skipped)
    wanted = []
    for p in progs:
        if p.get("category") == "SPR" or p.get("period") in ("live", "day_of"):
            continue
        wanted += [x.get("slug") for x in p.get("symbols") or [] if x.get("slug")]
    wanted = list(dict.fromkeys(wanted)) or list(by_slug)[: a.max_books]
    books = {}
    for s in wanted[: a.max_books]:
        books[s] = book(s)
        time.sleep(0.12)
    raw = {"pulled_at": datetime.now(timezone.utc).isoformat(), "programs": progs, "table_rows": rows,
           "markets": by_slug, "books": books}
    with gzip.open(DATA / "polyus_raw.json.gz", "wt") as f:
        json.dump(raw, f, default=str)
    print(f"programs {len(progs)}, table rows {len(rows)}, markets {len(by_slug)}, books {len(books)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
