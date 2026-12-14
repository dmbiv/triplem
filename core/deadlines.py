"""Deadline watcher over hub/registry.yaml (LLM-free; runs on GitHub Actions cron).

Times are America/New_York. A deadline with no time is treated as due at 00:00 that day, so alerts come
early rather than late. Human tasks in Notion are watched by the dispatcher (it has the connector).

  python -m core.deadlines list [--days 14] [--json]   upcoming deadlines
  python -m core.deadlines watch                       ping for anything due within 48 h, flush deferred
  python -m core.deadlines export                      JSON for the dispatcher's Notion Deadlines sync
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from core import config, notify, runs

INACTIVE = {"killed", "done", "paused"}  # paused work never pings


@dataclass
class Deadline:
    initiative: str
    initiative_status: str
    day: date
    at: time | None
    what: str
    done: bool = False

    @property
    def due_at(self) -> datetime:
        return datetime.combine(self.day, self.at or time(0, 0), tzinfo=config.TZ)

    @property
    def key(self) -> str:
        return f"{self.initiative}:{self.day.isoformat()}:{re.sub(r'[^a-z0-9]+', '-', self.what.lower())[:40]}"

    def label(self) -> str:
        when = f"{self.day:%a %b %d}" + (f" {self.at:%H:%M} ET" if self.at else "")
        return f"{when}: {self.initiative}: {self.what}"


def _as_date(value: Any) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value))


def load(reg: dict[str, Any] | None = None) -> list[Deadline]:
    out = []
    for item in (reg or config.registry()).get("initiatives") or []:
        for d in item.get("deadlines") or []:
            at = None
            if d.get("time"):
                h, m = str(d["time"]).split(":")
                at = time(int(h), int(m))
            out.append(Deadline(item["id"], item.get("status", "planned"), _as_date(d["date"]), at, str(d["what"]),
                                bool(d.get("done", False))))
    return sorted(out, key=lambda d: d.due_at)


def _open(reg: dict[str, Any] | None = None) -> list[Deadline]:
    return [d for d in load(reg) if not d.done and d.initiative_status not in INACTIVE]


def upcoming(days: float = 14, now: datetime | None = None, reg: dict[str, Any] | None = None) -> list[Deadline]:
    now = now or runs.now_utc()
    today = datetime.combine(now.astimezone(config.TZ).date(), time(0, 0), tzinfo=config.TZ)
    return [d for d in _open(reg) if today <= d.due_at <= now + timedelta(days=days)]


def due_within(hours: float, now: datetime | None = None, reg: dict[str, Any] | None = None) -> list[Deadline]:
    now = now or runs.now_utc()
    return [d for d in _open(reg) if now <= d.due_at <= now + timedelta(hours=hours)]


def kill_dates(days: float = 14, now: datetime | None = None, reg: dict[str, Any] | None = None) -> list[dict]:
    """Initiatives whose kill date has passed or falls within `days` (status not killed/done)."""
    today = (now or runs.now_utc()).astimezone(config.TZ).date()
    out = []
    for item in (reg or config.registry()).get("initiatives") or []:
        if item.get("kill_date") and item.get("status") not in INACTIVE:
            kd = _as_date(item["kill_date"])
            if kd <= today + timedelta(days=days):
                out.append({"id": item["id"], "kill_date": kd.isoformat(), "passed": kd <= today})
    return out


def watch(now: datetime | None = None) -> list[tuple[str, str]]:
    now = now or runs.now_utc()
    hours = float(notify.urgent_rule("human_task_due_within_hours", 48))
    results = []
    for d in due_within(hours, now):
        left = d.due_at - now
        status = notify.urgent(
            "human_task_due",
            f"deadline:{d.key}",
            f"Due in {left.days * 24 + left.seconds // 3600}h: {d.what}",
            f"{d.label()}. Check Your Move in Notion for the exact steps.",
            due_at=d.due_at,
            now=now,
        )
        results.append((d.key, status))
    results += [(k, f"flushed:{s}") for k, s in notify.flush(now)]
    return results


def export(reg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Registry deadlines shaped for the Notion Deadlines database (matched on initiative + date + what)."""
    reg = reg or config.registry()
    pages = config.notion().get("initiative_pages") or {}
    links = {i["id"]: (i.get("links") or [None])[0] for i in reg.get("initiatives") or []}
    return [
        {"key": d.key, "initiative": d.initiative, "initiative_page": pages.get(d.initiative), "what": d.what,
         "date": d.day.isoformat(), "time": d.at.strftime("%H:%M") if d.at else None,
         "due_at": d.due_at.isoformat(), "done": d.done, "link": links.get(d.initiative)}
        for d in load(reg)
    ]


def main(argv: list[str] | None = None) -> int:
    config.load_env()
    p = argparse.ArgumentParser(prog="python -m core.deadlines", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    pl = sub.add_parser("list")
    pl.add_argument("--days", type=float, default=14)
    pl.add_argument("--json", action="store_true")
    sub.add_parser("watch")
    sub.add_parser("export")
    args = p.parse_args(argv)
    if args.cmd == "list":
        items = upcoming(args.days)
        if args.json:
            print(json.dumps([{"key": d.key, "label": d.label(), "due_at": d.due_at.isoformat()} for d in items],
                             indent=2))
        else:
            print("\n".join(d.label() for d in items) or "nothing due")
        for k in kill_dates(args.days):
            print(f"KILL DATE {'PASSED' if k['passed'] else 'coming'}: {k['id']} {k['kill_date']}")
    elif args.cmd == "watch":
        print(json.dumps(watch()))
    else:
        print(json.dumps(export(), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
