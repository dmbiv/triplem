"""Railway template marketplace census (LLM-free, public pages, no auth).

Railway pays template authors a share of the usage their templates' deployments generate (up to 25%;
15% base for verified partner templates). This miner measures the market before anything is built:
how many templates exist, how deploys are distributed, and how many templates each technology already has.

Each template page has a machine-readable twin at https://railway.com/deploy/<slug>.md with creator,
category and total deploys. Template slugs come from the public sitemap.

    python -m initiatives.scout.miners.railway_templates [--cap 4000]
Output: initiatives/scout/data/railway_templates.yaml
"""
from __future__ import annotations

import argparse
import re
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import yaml

OUT = Path(__file__).resolve().parents[1] / "data" / "railway_templates.yaml"
UA = "triplem-scout/1.0 (research; polite)"


def fetch(url: str) -> tuple[int, str]:
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 - fixed https host
                return r.status, r.read(5_000_000).decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and i < 2:
                time.sleep(20 * (i + 1))
                continue
            return e.code, ""
        except Exception:  # noqa: BLE001 - network error; retry
            time.sleep(3)
    return 0, ""


def sitemap_slugs() -> list[str]:
    slugs: set[str] = set()
    todo = ["https://railway.com/sitemap.xml"]
    seen: set[str] = set()
    while todo and len(seen) < 60:
        u = todo.pop()
        if u in seen:
            continue
        seen.add(u)
        st, body = fetch(u)
        if st != 200:
            continue
        for loc in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", body):
            if loc.endswith(".xml"):
                todo.append(loc)
            m = re.match(r"https://railway\.com/(?:deploy|template)/([^/?#]+)$", loc)
            if m:
                slugs.add(m.group(1))
    return sorted(slugs)


def parse_md(md: str) -> dict:
    def grab(label: str) -> str:
        m = re.search(rf"\*\*{label}:\*\*\s*([^\n]+)", md)
        return m.group(1).strip() if m else ""
    title = re.search(r'^title:\s*"?(.*?)"?\s*$', md, re.M)
    deploys = grab("Total deploys").replace(",", "")
    return {
        "title": (title.group(1) if title else "")[:120],
        "creator": grab("Creator")[:60],
        "category": grab("Category")[:40],
        "deploys": int(deploys) if deploys.isdigit() else None,
        "services": len(re.findall(r"^### ", md, re.M)),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cap", type=int, default=4000)
    args = ap.parse_args()
    slugs = sitemap_slugs()
    rows = []
    t0 = time.time()
    for i, s in enumerate(slugs[: args.cap], 1):
        st, md = fetch(f"https://railway.com/deploy/{s}.md")
        if st == 200 and md:
            r = parse_md(md)
            r["slug"] = s
            rows.append(r)
        if i % 250 == 0:
            write(rows, slugs, partial=True)
        if time.time() - t0 > 80 * 60:     # stay inside the job timeout; partial results are still written
            break
        time.sleep(0.3)
    write(rows, slugs, partial=False)


def write(rows: list[dict], slugs: list[str], partial: bool) -> None:
    dep = sorted((r["deploys"] or 0) for r in rows)
    n = len(dep)

    def pct(p: float) -> int:
        return dep[min(n - 1, int(p * n))] if n else 0
    creators = Counter(r["creator"] for r in rows)
    by_creator_deploys = Counter()
    for r in rows:
        by_creator_deploys[r["creator"]] += r["deploys"] or 0
    out = {
        "generated": datetime.now(UTC).isoformat(timespec="seconds"), "partial": partial,
        "sitemap_slugs": len(slugs), "templates_parsed": n,
        "deploys": {"total": sum(dep), "p50": pct(0.5), "p75": pct(0.75), "p90": pct(0.9), "p99": pct(0.99),
                    "max": dep[-1] if dep else 0, "zero_or_unknown": sum(1 for d in dep if d == 0)},
        "top_creators_by_templates": creators.most_common(25),
        "top_creators_by_deploys": by_creator_deploys.most_common(25),
        "categories": Counter(r["category"] for r in rows).most_common(),
        "top_templates": sorted(rows, key=lambda r: -(r["deploys"] or 0))[:150],
        "templates": rows,
    }
    OUT.write_text(yaml.safe_dump(out, sort_keys=False, width=140, allow_unicode=True))
    print(f"railway: {len(slugs)} slugs, {n} parsed, {sum(dep)} total deploys")


if __name__ == "__main__":
    main()
