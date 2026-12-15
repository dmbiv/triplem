"""One-page term sheet for a rescue deal (Connect or Shopify), drafted the moment an owner says yes.

Deterministic (no LLM): the terms come from initiatives/connect_rescue/settings.yaml, the app facts from the offer
that went out. Danny reads it, edits anything, and sends it from his own mail; nothing here is binding until both
sides sign the agreement that follows.

    python -m initiatives.connect_rescue.term_sheet --initiative shopify_rescue --to support@vendor.com \\
        --option handover [--owner "Vendor Ltd"] [--date 2026-12-20]

Writes outputs/<initiative>/deals/<vendor-slug>/term-sheet.md.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
SETTINGS = ROOT / "initiatives" / "connect_rescue" / "settings.yaml"

PLATFORM = {
    "connect_rescue": {
        "store": "Atlassian Marketplace",
        "transfer": "Atlassian's partner-to-partner app transfer (a support ticket both partners confirm)",
        "work": "port every Connect module to Forge (Forge Remote where the app keeps a backend), test it, and publish "
                "the Forge version as the listing's latest version before Connect's end of support on January 31, "
                "2027",
        "access": "make Waveletic a developer on the app and its Marketplace listing",
    },
    "shopify_rescue": {
        "store": "Shopify App Store",
        "transfer": "Shopify Partner Support's app transfer between Partner organizations (the seller requests it "
                    "with proof of sale)",
        "work": "make the app meet Shopify's 2027 requirements: enforced IP allowlist, network access declaration, "
                "expiring offline tokens with refresh, and theme app extensions in place of script tags, then keep "
                "it current with Shopify's API versions",
        "access": "add Waveletic as a collaborator on the app in the Partner Dashboard",
    },
}


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60] or "vendor"


def find_offer(initiative: str, to: str) -> tuple[dict[str, Any], str]:
    """The most recent offer sent to this address (outputs/<initiative>/<date>/offers.json)."""
    days = sorted((ROOT / "outputs" / initiative).glob("20*/offers.json"), reverse=True)
    for p in days:
        for o in json.loads(p.read_text(encoding="utf-8")).get("offers", []):
            if o.get("to", "").lower() == to.lower():
                return o, p.parent.name
    raise SystemExit(f"no offer to {to} under outputs/{initiative}/")


def render(initiative: str, offer: dict[str, Any], option: str, owner: str, day: str) -> str:
    t = yaml.safe_load(SETTINGS.read_text())
    pf = PLATFORM[initiative]
    apps = offer.get("apps") or []
    names = ", ".join(a.get("name", "").split(":")[0].strip() for a in apps) or "the app"
    h, c = t["handover"], t["comigration"]
    lines = [
        f"# Term sheet: {names}",
        "",
        f"Date: {day}. Parties: **{owner}** (the owner) and **Waveletic LLC**, an Ohio limited liability company "
        f"(Waveletic). App: {names} on the {pf['store']}.",
        "",
        "This page summarizes what we agreed by email. It is not binding; a short agreement with these terms follows "
        "for both sides to sign.",
        "",
    ]
    if option == "handover":
        lines += [
            "## Hand-over",
            "",
            f"1. **What moves.** The owner transfers the {pf['store']} listing through {pf['transfer']}, the source "
            "code, and any data export the app needs to keep serving its current customers.",
            f"2. **Help after the move.** The owner answers questions for {h.get('handover_support_days', 30)} days "
            "after the transfer. Nothing else is asked of the owner.",
            f"3. **What the owner receives.** {int(h['seller_share_of_net'] * 100)}% of the app's net revenue "
            f"(what the {pf['store']} pays out for the app, after its fees and refunds) for {h['months']} months "
            "from the transfer date. Paid monthly within 15 days of each payout, with the payout statement attached. "
            + ("Nothing is paid upfront." if not h.get("upfront_usd") else
               f"Waveletic also pays ${h['upfront_usd']:,} when the transfer completes."),
            f"4. **What Waveletic does.** Waveletic takes over support and maintenance, honors the app's existing "
            f"customer commitments and published privacy policy, and will {pf['work']}.",
            "5. **Owner's assurances.** The owner owns the app and its code, knows of no undisclosed security incident "
            "or legal claim about it, and won't offer a competing copy of the app to its customers during the "
            "payment period.",
        ]
    else:
        lines += [
            "## Co-migration (the owner keeps the app)",
            "",
            f"1. **Access.** The owner keeps the listing and the customer relationship and will {pf['access']}.",
            f"2. **What Waveletic does.** Waveletic will {pf['work']}. This runs for {c['months']} months.",
            f"3. **What Waveletic receives.** {int(c['waveletic_share_of_gross'] * 100)}% of the app's revenue as "
            f"the {pf['store']} reports it, for {c['months']} months from the first deploy of Waveletic's changes. "
            "Paid monthly by the owner within 15 days of each payout, with the payout statement attached. Nothing is "
            "paid upfront.",
            "4. **Ending early.** Either side can end it with 30 days' notice after the first 12 months. Waveletic "
            "hands over everything it built. Because most of the work happens at the start, if the owner ends it the "
            "payments continue for 6 more months; if Waveletic ends it, they stop at the end of the notice period.",
        ]
    lines += [
        "",
        "## Both options",
        "",
        "- Each side keeps the other's non-public information confidential.",
        "- Ohio law governs the agreement.",
        "- If either side changes its mind before the agreement is signed, nobody owes anything.",
        "",
        f"For Waveletic LLC: ______________________ (authorized signatory)  \nFor {owner}: ______________________",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--initiative", choices=sorted(PLATFORM), required=True)
    p.add_argument("--to", required=True, help="the address the offer went to")
    p.add_argument("--option", choices=["handover", "comigration"], required=True)
    p.add_argument("--owner", help="the owner's legal name if different from the vendor name on the listing")
    p.add_argument("--date", default=date.today().isoformat())
    a = p.parse_args(argv)
    offer, _ = find_offer(a.initiative, a.to)
    owner = a.owner or offer.get("vendor") or a.to.split("@")[-1]
    out = ROOT / "outputs" / a.initiative / "deals" / slug(owner)
    out.mkdir(parents=True, exist_ok=True)
    (out / "term-sheet.md").write_text(render(a.initiative, offer, a.option, owner, a.date), encoding="utf-8")
    print(out / "term-sheet.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
