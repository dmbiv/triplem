"""Scout CLI: python -m initiatives.scout.run <command>

  scan [--angle N]                 one discovery pass (metered researcher session with web search)
  list [--status new]              known opportunities, best first
  status                           counts by status, last scans
  pending-notion                   JSON of opportunities with no Notion row yet (dispatcher creates them)
  set-notion ID PAGE_ID            record the Notion row of an opportunity
  decide ID go|no|building|live|killed --via notion:<page id> [--note TEXT]

Exit codes: 0 ok, 1 failed, 2 blocked (budget, rate limit, kill switch).
"""

from __future__ import annotations

import argparse
import json
import sys

from core import claude_runner, config
from initiatives.scout import scout


def _print(obj) -> None:
    print(json.dumps(obj, indent=2, default=str, ensure_ascii=False))


def main(argv: list[str] | None = None) -> int:
    config.load_env()
    p = argparse.ArgumentParser(prog="python -m initiatives.scout.run", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("--angle", type=int, help="index into settings.yaml angles (default: least recently used)")
    s = sub.add_parser("list")
    s.add_argument("--status")
    sub.add_parser("status")
    sub.add_parser("pending-notion")
    s = sub.add_parser("set-notion")
    s.add_argument("id")
    s.add_argument("page_id")
    s = sub.add_parser("decide")
    s.add_argument("id")
    s.add_argument("decision", choices=["go", "no", "building", "live", "killed"])
    s.add_argument("--via", required=True)
    s.add_argument("--note", default="")
    a = p.parse_args(argv)
    try:
        if a.cmd == "scan":
            res = scout.scan(angle_index=a.angle)
            print(f"angle: {res['angle'][:100]}")
            for o in res["added"]:
                print(f"+ {o['id']}  {o['score']}/5  {o['crowding']['verdict']}  "
                      f"${o['est_annual_usd_low']:,.0f}-${o['est_annual_usd_high']:,.0f}  {o['name']}")
            print(f"rejected: {len(res['rejected'])}")
        elif a.cmd == "list":
            ops = sorted(scout.load()["opportunities"], key=lambda o: -o["score"])
            for o in ops:
                if a.status and o["status"] != a.status:
                    continue
                print(f"{o['id']:45} {o['status']:9} {o['score']}/5  {o['crowding']['verdict']:9} {o['name'][:70]}")
        elif a.cmd == "status":
            doc = scout.load()
            by: dict[str, int] = {}
            for o in doc["opportunities"]:
                by[o["status"]] = by.get(o["status"], 0) + 1
            _print({"by_status": by, "rejected": len(doc["rejected"]), "last_scans": doc.get("scans", [])[-3:]})
        elif a.cmd == "pending-notion":
            _print(scout.pending_notion())
        elif a.cmd == "set-notion":
            print(scout.set_notion(a.id, a.page_id)["id"])
        elif a.cmd == "decide":
            print(scout.decide(a.id, a.decision, via=a.via, note=a.note)["status"])
        return 0
    except claude_runner.Stopped as exc:
        print(f"blocked: {exc}", file=sys.stderr)
        return 2
    except (claude_runner.RunnerError, ValueError, KeyError) as exc:
        print(f"failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
