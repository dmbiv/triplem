"""App Store census of neglected-but-used apps (LLM-free, Apple's documented iTunes Search API, no auth).

Question: how many iPhone and Mac apps still have a real user base (many ratings) but no update in 2+ years,
in business and prosumer genres? Those owners are the pool for an earn-out takeover offer (we maintain the
app with agents and split revenue; App Store app transfer moves the app and its users). This miner only
counts them; it contacts nobody.

    python -m initiatives.scout.miners.appstore_neglected
Output: initiatives/scout/data/appstore_neglected.yaml (+ raw json.gz)
API: https://itunes.apple.com/search?term=..&entity=software|macSoftware&country=us&limit=200 (~20 calls/min)
"""
from __future__ import annotations

import gzip
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

import yaml

DATA = Path(__file__).resolve().parents[1] / "data"
UA = "triplem-scout/1.0 (research; polite)"
TERMS = """invoice; estimate quote; receipt scanner; expense tracker; mileage log; time clock; timesheet; work order;
field service; job scheduling; inventory; barcode scanner; stock count; point of sale; cash register; label printer;
shipping label; delivery route; route planner; fleet; trucking log; logbook; pilot logbook; aviation weather; EFB;
construction calculator; contractor; electrician; plumbing; HVAC calculator; welding; machinist; CNC; surveying;
GPS field data; forestry; farm records; livestock; greenhouse; veterinary; nursing; medical calculator; dental;
pharmacy reference; EMS protocols; firefighter; police; security guard; real estate; landlord; property management;
rent tracker; salon booking; appointment booking; client management; CRM; business card scanner; contacts manager;
PDF editor; document scanner; fax; e-signature; notary; contract; legal forms; bookkeeping; accounting; payroll;
tax calculator; loan calculator; mortgage calculator; currency converter; unit converter; engineering calculator;
scientific calculator; RPN calculator; spreadsheet; database; forms; checklist inspection; audit; safety inspection;
SSH client; terminal; FTP client; SFTP; remote desktop; VNC; server monitor; network scanner; wifi analyzer; ping;
DNS lookup; IP tools; git client; code editor; markdown editor; text editor; JSON viewer; regex; password manager;
authenticator; backup; file manager; NAS; photo backup; screenshot; screen recorder; teleprompter; transcription;
dictation; voice recorder; audio recorder; music notation; guitar tuner; metronome; DAW; MIDI controller; DMX lighting;
stage manager; church presenter; sermon; scoreboard; sports stats; swim meet; coach clipboard; golf GPS; fishing log;
hunting; boating navigation; marine weather; tide tables; astronomy; telescope; star chart; ham radio; weather station;
home inventory; warranty tracker; meal planner nutrition facts; recipe costing; restaurant menu; wine inventory;
school attendance; gradebook; teacher planner; classroom; flashcards; language dictionary; translator offline; bible;
journal; diary; habit tracker; budget; net worth; stock portfolio; options calculator; crypto portfolio; invoices
freelancers; signature pad; kiosk; digital signage; time lapse; drone; 3D printer; label maker; packing list""".replace("\n", " ")
ENTITIES = ["software", "macSoftware"]


def search(term: str, entity: str) -> tuple[int, list[dict]]:
    q = urllib.parse.urlencode({"term": term, "entity": entity, "country": "us", "limit": 200})
    url = f"https://itunes.apple.com/search?{q}"
    for _attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 - fixed https host
                return 200, json.loads(r.read().decode("utf-8", "replace")).get("results", [])
        except urllib.error.HTTPError as e:
            if e.code in (403, 429, 503):
                time.sleep(65)     # Apple throttles at roughly 20 calls a minute; wait out the window once
                continue
            return e.code, []
        except Exception:  # noqa: BLE001 - network error; short retry
            time.sleep(5)
    return 0, []


def summarize(apps: list[dict], done: int, total: int, codes: Counter) -> dict:
    cutoff = (datetime.now(UTC) - timedelta(days=730)).strftime("%Y-%m-%d")
    used = [a for a in apps if (a.get("userRatingCount") or 0) >= 500]
    stale = [a for a in used if (a.get("currentVersionReleaseDate") or "9999")[:10] < cutoff]
    paid = [a for a in stale if (a.get("price") or 0) > 0]
    return {
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "queries_done": done, "queries_planned": total, "http_codes": dict(codes),
        "apps_seen": len(apps), "with_500_ratings": len(used),
        "stale_2y_with_500_ratings": len(stale), "of_which_paid_upfront": len(paid),
        "stale_by_genre": dict(Counter(a.get("primaryGenreName") for a in stale).most_common()),
        "stale_top": sorted(stale, key=lambda a: -(a.get("userRatingCount") or 0))[:300],
    }


def save(apps: list[dict], summary: dict) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "appstore_neglected.yaml").write_text(yaml.safe_dump(summary, sort_keys=False, width=140, allow_unicode=True))
    with gzip.open(DATA / "appstore_neglected_raw.json.gz", "wt", encoding="utf-8") as f:
        json.dump(apps, f)


def main() -> None:
    terms = [t.strip() for t in TERMS.split(";") if t.strip()]
    plan = [(t, e) for e in ENTITIES for t in terms]
    seen: dict[int, dict] = {}
    codes: Counter = Counter()
    start = time.time()
    done = 0
    for t, entity in plan:
        if time.time() - start > 75 * 60:      # leave time for the commit step inside the job timeout
            break
        code, results = search(t, entity)
        codes[code] += 1
        for a in results:
            tid = a.get("trackId")
            if tid and tid not in seen:
                seen[tid] = {k: a.get(k) for k in (
                    "trackId", "trackName", "sellerName", "artistId", "price", "formattedPrice",
                    "primaryGenreName", "userRatingCount", "averageUserRating", "currentVersionReleaseDate",
                    "releaseDate", "version", "kind", "trackViewUrl")}
                seen[tid]["entity"] = entity
        done += 1
        if done % 25 == 0:
            save(list(seen.values()), summarize(list(seen.values()), done, len(plan), codes))
        time.sleep(3.5)
    apps = list(seen.values())
    summary = summarize(apps, done, len(plan), codes)
    save(apps, summary)
    print(f"appstore: {done}/{len(plan)} queries {dict(codes)}; {len(apps)} apps, "
          f"{summary['with_500_ratings']} with 500+ ratings, {summary['stale_2y_with_500_ratings']} stale 2y+")


if __name__ == "__main__":
    main()
