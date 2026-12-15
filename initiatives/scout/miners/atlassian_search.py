"""Atlassian Marketplace keyword census (LLM-free, documented public REST API, no auth).

Counts the Cloud apps that answer a set of search terms, with installs, vendor, paid/free and rating, so a
gap can be measured before anything is built. Default terms cover the Opsgenie -> Jira Service Management
move (Opsgenie shuts down 2027-04-05; bidirectional integrations need JSM Premium or Enterprise).

    python -m initiatives.scout.miners.atlassian_search [--terms "opsgenie,on-call,..."]
Output: initiatives/scout/data/atlassian_search.yaml
"""
from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path

import yaml

from initiatives.scout.miners.atlassian_gaps import get, summarize

OUT = Path(__file__).resolve().parents[1] / "data" / "atlassian_search.yaml"
DEFAULT_TERMS = [
    "opsgenie", "on-call", "on call schedule", "alert", "alerting", "incident", "escalation", "heartbeat",
    "pagerduty", "statuspage", "jira service management operations", "bidirectional", "outgoing webhook",
    "datadog", "prometheus alertmanager", "grafana", "zabbix", "nagios", "servicenow sync",
]


def search(term: str, cap: int = 200) -> list[dict]:
    out: list[dict] = []
    for offset in range(0, cap, 50):
        st, js = get("/addons", {"text": term, "hosting": "cloud", "limit": 50, "offset": offset})
        if st != 200 or not js:
            break
        items = (js.get("_embedded") or {}).get("addons") or []
        for a in items:
            try:
                out.append(summarize(a, ""))
            except Exception:  # noqa: BLE001 - one odd record should not stop the census
                continue
        if len(items) < 50:
            break
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--terms", default=",".join(DEFAULT_TERMS))
    args = ap.parse_args()
    terms = [t.strip() for t in args.terms.split(",") if t.strip()]
    by_term: dict[str, list[dict]] = {}
    seen: dict[str, dict] = {}
    for t in terms:
        rows = search(t)
        by_term[t] = [r.get("key") for r in rows]
        for r in rows:
            seen.setdefault(r.get("key"), r)
    apps = sorted(seen.values(), key=lambda r: -(r.get("installs") or 0))
    out = {
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "terms": {t: len(v) for t, v in by_term.items()},
        "unique_apps": len(apps),
        "by_term": by_term,
        "apps": apps,
    }
    OUT.write_text(yaml.safe_dump(out, sort_keys=False, width=140, allow_unicode=True))
    print(f"atlassian_search: {len(apps)} unique apps across {len(terms)} terms")


if __name__ == "__main__":
    main()
