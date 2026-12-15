"""Draft one offer email per vendor from data/targets.yaml (deterministic template; no LLM).

Writes outputs/connect_rescue/<date>/offers.md (for the record) and offers.json (for the send page).
Danny sends them himself: outreach stays human until he approves a mailbox the system may send from.

  python -m initiatives.connect_rescue.offers [--date 2026-12-14]
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SIGNATURE = "Danny Beyerbach\n" + (
    "Waveletic LLC, " + (yaml.safe_load((Path(__file__).resolve().parents[2] / "initiatives" / "connect_rescue"
                                         / "settings.yaml").read_text()).get("mailing_address") or "Cincinnati, Ohio"))


def nice(d: str | None) -> str:
    if not d:
        return "early 2026"
    y, m, dd = (int(x) for x in d[:10].split("-"))
    return date(y, m, dd).strftime("%b %-d, %Y")


def join_names(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def short(name: str) -> str:
    """App name without the marketing tail after a colon or pipe."""
    for sep in (":", "|", " - "):
        if sep in name and len(name.split(sep)[0].strip()) >= 6:
            return name.split(sep)[0].strip()
    return name.strip()


def body_for(apps: list[dict[str, Any]], active: bool, terms: dict[str, Any]) -> str:
    names = [short(a["name"]) for a in apps]
    if len(apps) == 1:
        where = (f"{names[0]} is still on Connect, and its last Marketplace release was "
                 f"{nice(apps[0].get('release_date'))}.")
    else:
        dates = ", ".join(f"{short(a['name'])} {nice(a.get('release_date'))}" for a in apps)
        where = f"{join_names(names)} are still on Connect (last Marketplace releases: {dates})."
    it = "it" if len(apps) == 1 else "them"
    its = "its" if len(apps) == 1 else "their"
    h, c = terms["handover"], terms["comigration"]
    handover = (f"Hand {it} over. Atlassian moves a listing between partners on a support ticket. You'd receive "
                f"{int(h['seller_share_of_net'] * 100)}% of {its} net Marketplace revenue for {h['months']} months, "
                f"with "
                f"nothing to do after a short handover (code, any data export, answers to a few questions). We move "
                f"{it} to Forge and look after the customers from then on.")
    comigrate = (f"Keep {it}, and we do the migration. We port {it} to Forge under your listing in exchange for "
                 f"{int(c['waveletic_share_of_gross'] * 100)}% of {its} revenue for {c['months']} months. Atlassian "
                 f"takes 25% of Connect revenue today and nothing on a partner's first $1M of Forge revenue.")
    first, second = (comigrate, handover) if active else (handover, comigrate)
    return (f"Hi,\n\n{where} Connect support ends on January 31, and I'd like to make sure "
            f"{'its' if len(apps) == 1 else 'their'} customers keep a working app.\n\n"
            f"Two options, whichever suits you better:\n\n1. {first}\n\n2. {second}\n\n"
            f"If either works, a one-line reply is enough and I'll send a one-page term sheet. If it's not for you, "
            f"say so and I won't write again.\n\n{SIGNATURE}\n")


def offered_before(initiative: str, day: str) -> set[str]:
    """Addresses that already got an offer in an earlier batch (outputs/<initiative>/<other date>/offers.json)."""
    seen: set[str] = set()
    for p in (ROOT / "outputs" / initiative).glob("20*/offers.json"):
        if p.parent.name == day:
            continue
        seen |= {o.get("to", "").lower() for o in json.loads(p.read_text(encoding="utf-8")).get("offers", [])}
    return seen


def build(day: str) -> list[dict[str, Any]]:
    targets = yaml.safe_load((HERE / "data" / "targets.yaml").read_text(encoding="utf-8"))["rows"]
    settings = yaml.safe_load((HERE / "settings.yaml").read_text(encoding="utf-8"))
    skip = [s.lower() for s in settings.get("skip_vendors") or []]
    sent_before = offered_before("connect_rescue", day)
    groups: dict[str, list[dict[str, Any]]] = {}
    for r in targets:
        email = (r.get("contact_email") or "").strip().lower()
        if not email or email in sent_before or any(s in (r.get("vendor") or "").lower() or s in email for s in skip):
            continue
        groups.setdefault(email, []).append(r)
    offers = []
    for email, apps in groups.items():
        apps.sort(key=lambda a: -a["installs"])
        active = not all(a.get("vendor_walked_away") for a in apps)
        names = [short(a["name"]) for a in apps]
        offers.append({
            "to": email,
            "vendor": apps[0].get("vendor"),
            "batch": 2 if active else 1,
            "apps": [{"name": a["name"], "installs": a["installs"], "release_date": a.get("release_date"),
                      "url": a.get("url"), "modules": sorted(((a.get("descriptor") or {}).get("modules") or {}).keys())}
                     for a in apps],
            "installs": sum(a["installs"] for a in apps),
            "subject": f"{join_names(names)} after Connect support ends",
            "body": body_for(apps, active, settings),
        })
    offers.sort(key=lambda o: (o["batch"], -o["installs"]))
    out = ROOT / "outputs" / "connect_rescue" / day
    out.mkdir(parents=True, exist_ok=True)
    terms = {k: settings[k] for k in ("handover", "comigration")}
    (out / "offers.json").write_text(json.dumps({"date": day, "terms": terms, "offers": offers}, indent=1),
                                     encoding="utf-8")
    md = [f"# Connect rescue offers ({day})\n",
          "Sent by Danny from his own mail. Batch 1: owners who shipped nothing since "
          "the March 2026 freeze (hand-over first). Batch 2: owners still shipping other apps (co-migration first).\n"]
    for o in offers:
        md.append(f"## Batch {o['batch']}: {o['vendor']} ({o['installs']} installs)\n\n"
                  f"To: {o['to']}\nSubject: {o['subject']}\n\n"
                  f"```\n{o['body']}```\n")
    (out / "offers.md").write_text("\n".join(md), encoding="utf-8")
    return offers


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--date", default=date.today().isoformat())
    a = p.parse_args(argv)
    offers = build(a.date)
    b1 = [o for o in offers if o["batch"] == 1]
    print(f"{len(offers)} offers ({len(b1)} batch 1, {len(offers) - len(b1)} batch 2) "
          f"-> outputs/connect_rescue/{a.date}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
