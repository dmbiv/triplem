"""Plan-usage ledger: a local SQLite index over the usage/check-in/backoff records in runs/.

Unit: "usage units" = list-price-equivalent USD that `claude -p --output-format json` reports as
total_cost_usd. Nothing is billed (everything runs on Danny's plan); the number is only a weight, and it
is a far better proxy for plan usage than raw token counts, which treat a Haiku call and an Opus-max
call the same and count cheap cache reads like fresh input. Raw tokens are logged too.

Budgets (hub/config.yaml -> plan_usage):
  week capacity  = estimated units in 100% of Danny's weekly limit
  triplem budget = capacity x triplem_max_share_of_week (Danny's reserve is the rest)
  bucket budget  = triplem budget x shares[bucket]; initiatives without a share use the 'other' bucket
Usage is counted over a rolling 7-day window.

Calibration: each Sunday check-in (Danny's /usage weekly %) gives capacity = metered units in the 7 days
before the check-in / that %. This attributes all of Danny's usage (his own chats, unmetered Claude
sessions such as the dispatcher) to metered runs, so it underestimates capacity: conservative by design.
The mean of the last 3 usable check-ins is used. Check-ins with under MIN_CALIBRATION_UNITS of metered
usage are too noisy and are skipped. Until one is usable, a provisional default per plan tier applies.
An explicit `plan_usage.week_capacity_units` in hub/config.yaml overrides both (Danny's call).
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from core import config, runs

WINDOW = timedelta(days=7)
MIN_CALIBRATION_UNITS = 2.0
# Provisional week capacities (units for 100% of a week) used only until calibration. Deliberately low:
# overestimating would eat Danny's reserve, underestimating only pauses work early.
DEFAULT_WEEK_CAPACITY = {"pro": 20.0, "max_5x": 100.0, "max_20x": 400.0}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS usage (
  id TEXT PRIMARY KEY, ts TEXT NOT NULL, run_id TEXT, initiative TEXT NOT NULL, role TEXT, model TEXT,
  effort TEXT, input_tokens INTEGER, output_tokens INTEGER, cache_creation_input_tokens INTEGER,
  cache_read_input_tokens INTEGER, cost_usd REAL NOT NULL DEFAULT 0, outcome TEXT, source TEXT);
CREATE INDEX IF NOT EXISTS usage_ts ON usage(ts);
CREATE TABLE IF NOT EXISTS checkins (
  id TEXT PRIMARY KEY, ts TEXT NOT NULL, week_of TEXT, weekly_usage REAL NOT NULL, plan TEXT);
CREATE TABLE IF NOT EXISTS backoffs (
  id TEXT PRIMARY KEY, ts TEXT NOT NULL, until TEXT NOT NULL, reason TEXT, initiative TEXT);
"""


@dataclass
class Capacity:
    units: float
    basis: str


@dataclass
class BudgetStatus:
    bucket: str
    used: float
    budget: float

    @property
    def fraction(self) -> float:
        return self.used / self.budget if self.budget > 0 else float("inf")

    @property
    def remaining(self) -> float:
        return max(0.0, self.budget - self.used)


def tier_key(plan: str | None) -> str:
    return (plan or "pro").strip().lower().replace(" ", "_")


def week_key(now: datetime) -> str:
    y, w, _ = now.astimezone(config.TZ).isocalendar()
    return f"{y}-W{w:02d}"


class Ledger:
    def __init__(self, path: str | None = None, cfg: dict[str, Any] | None = None):
        p = config.ledger_path() if path is None else Path(path)
        if str(p) != ":memory:":
            p.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(p))
        self.db.executescript(_SCHEMA)
        self.cfg = cfg or config.config()

    # ---- ingest

    def ingest(self, days: float = 35, now: datetime | None = None) -> int:
        """Index records from runs/ (idempotent). Returns the number of records seen."""
        recs = runs.read(days=days, kinds=["usage", "checkin", "backoff"], now=now)
        for rec in recs:
            self.add(rec)
        self.db.commit()
        return len(recs)

    def add(self, rec: dict[str, Any]) -> None:
        kind = rec["kind"]
        if kind == "usage":
            cols = ("id", "ts", "run_id", "initiative", "role", "model", "effort", "input_tokens",
                    "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "cost_usd",
                    "outcome", "source")
            self.db.execute(f"INSERT OR IGNORE INTO usage ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                            [rec.get(c) if c != "cost_usd" else (rec.get(c) or 0.0) for c in cols])
        elif kind == "checkin":
            self.db.execute("INSERT OR IGNORE INTO checkins VALUES (?,?,?,?,?)",
                            (rec["id"], rec.get("checkin_ts") or rec["ts"], rec.get("week_of"),
                             rec["weekly_usage"], rec.get("plan")))
        elif kind == "backoff":
            self.db.execute("INSERT OR IGNORE INTO backoffs VALUES (?,?,?,?,?)",
                            (rec["id"], rec["ts"], rec["until"], rec.get("reason"), rec.get("initiative")))

    # ---- budgets

    @property
    def plan_usage(self) -> dict[str, Any]:
        return self.cfg.get("plan_usage") or {}

    def buckets(self) -> list[str]:
        return list((self.plan_usage.get("shares") or {}).keys())

    def bucket(self, initiative: str) -> str:
        return initiative if initiative in self.buckets() else "other"

    def used(self, bucket: str | None, start: datetime, end: datetime) -> float:
        """Units in [start, end). bucket None = all triplem usage."""
        sql, args = "SELECT COALESCE(SUM(cost_usd),0) FROM usage WHERE ts >= ? AND ts < ?", [runs.iso(start),
                                                                                             runs.iso(end)]
        if bucket == "other":
            named = [b for b in self.buckets() if b != "other"]
            sql += f" AND initiative NOT IN ({','.join('?' * len(named))})"
            args += named
        elif bucket is not None:
            sql += " AND initiative = ?"
            args.append(bucket)
        return float(self.db.execute(sql, args).fetchone()[0])

    def capacity(self, now: datetime | None = None) -> Capacity:
        now = now or runs.now_utc()
        override = self.plan_usage.get("week_capacity_units")
        if override:
            return Capacity(float(override), "set in hub/config.yaml (week_capacity_units)")
        rows = self.db.execute(
            "SELECT ts, weekly_usage, plan FROM checkins WHERE ts <= ? ORDER BY ts DESC", (runs.iso(now),)
        ).fetchall()
        estimates = []
        for ts, pct, _plan in rows:
            if len(estimates) == 3:
                break
            end = runs.parse_ts(ts)
            units = self.used(None, end - WINDOW, end)
            if pct and pct > 0 and units >= MIN_CALIBRATION_UNITS:
                estimates.append(units / pct)
        if estimates:
            return Capacity(sum(estimates) / len(estimates), f"calibrated from {len(estimates)} check-in(s)")
        tier = tier_key(rows[0][2] if rows and rows[0][2] else self.plan_usage.get("plan_tier"))
        units = DEFAULT_WEEK_CAPACITY.get(tier, DEFAULT_WEEK_CAPACITY["pro"])
        return Capacity(units, f"provisional default for plan '{tier}', not yet calibrated")

    def budget(self, bucket: str, now: datetime | None = None) -> float:
        share = (self.plan_usage.get("shares") or {}).get(bucket, 0.0)
        return self.capacity(now).units * float(self.plan_usage.get("triplem_max_share_of_week", 0.65)) * share

    def status(self, initiative_or_bucket: str, now: datetime | None = None) -> BudgetStatus:
        now = now or runs.now_utc()
        bucket = self.bucket(initiative_or_bucket)
        return BudgetStatus(bucket, self.used(bucket, now - WINDOW, now + timedelta(seconds=1)),
                            self.budget(bucket, now))

    # ---- rate-limit backoff (account-wide)

    def backoff_until(self, now: datetime | None = None) -> datetime | None:
        now = now or runs.now_utc()
        row = self.db.execute("SELECT MAX(until) FROM backoffs WHERE until > ?", (runs.iso(now),)).fetchone()
        return runs.parse_ts(row[0]) if row and row[0] else None

    def recent_backoffs(self, hours: float = 6, now: datetime | None = None) -> int:
        now = now or runs.now_utc()
        since = runs.iso(now - timedelta(hours=hours))
        return int(self.db.execute("SELECT COUNT(*) FROM backoffs WHERE ts >= ?", (since,)).fetchone()[0])

    # ---- threshold pings

    def check_thresholds(self, initiative: str, now: datetime | None = None) -> BudgetStatus:
        """Ping once per bucket per week at the configured fraction (80%) and at 100% (pause)."""
        from core import notify

        now = now or runs.now_utc()
        st = self.status(initiative, now)
        warn_at = float(notify.urgent_rule("plan_budget_fraction_reached", 0.8))
        wk = week_key(now)
        if st.fraction >= 1.0:
            notify.urgent("plan_budget_reached", f"budget100:{st.bucket}:{wk}",
                          f"triplem paused {st.bucket}: weekly plan budget used",
                          f"{st.bucket} used ${st.used:.2f} of ${st.budget:.2f} (list-equivalent) in 7 days. "
                          "Its jobs are paused until usage rolls off. Raise its share in hub/config.yaml "
                          "or wait.", now=now)
        elif st.fraction >= warn_at:
            notify.urgent("plan_budget_fraction_reached", f"budget{int(warn_at * 100)}:{st.bucket}:{wk}",
                          f"triplem {st.bucket} at {st.fraction:.0%} of weekly plan budget",
                          f"${st.used:.2f} of ${st.budget:.2f} (list-equivalent) used in the last 7 days.",
                          now=now)
        return st


def record_checkin(week_of: str, weekly_usage: float, plan: str | None, *, checkin_ts: str | None = None,
                   now: datetime | None = None) -> dict[str, Any] | None:
    """Store Danny's weekly /usage reading (fraction 0-1). Skips a week_of already recorded."""
    if weekly_usage > 1:
        weekly_usage /= 100.0  # accept 42 as 42%
    if any(r.get("week_of") == week_of for r in runs.read(kinds=["checkin"], now=now)):
        return None
    return runs.write({"kind": "checkin", "week_of": week_of, "weekly_usage": weekly_usage, "plan": plan,
                       **({"checkin_ts": checkin_ts} if checkin_ts else {})}, now=now)


def main(argv: list[str] | None = None) -> int:
    config.load_env()
    p = argparse.ArgumentParser(prog="python -m core.ledger", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    ps = sub.add_parser("status", help="capacity, per-bucket usage vs budget, rate-limit backoff")
    ps.add_argument("--json", action="store_true")
    pc = sub.add_parser("checkin", help="record Danny's weekly /usage reading from Notion")
    pc.add_argument("--week-of", required=True, help="the check-in's 'Week of' title, e.g. 2026-12-13")
    pc.add_argument("--weekly-usage", required=True, help="0.42, 42 or 42%%")
    pc.add_argument("--plan", help="Pro | Max 5x | Max 20x")
    pc.add_argument("--date", help="ISO datetime of the reading (default: now)")
    args = p.parse_args(argv)

    if args.cmd == "checkin":
        rec = record_checkin(args.week_of, float(args.weekly_usage.rstrip("%")), args.plan, checkin_ts=args.date)
        print("recorded" if rec else "already recorded")
        return 0

    led = Ledger()
    led.ingest()
    now = runs.now_utc()
    cap = led.capacity(now)
    rows = [asdict(led.status(b, now)) | {"fraction": round(led.status(b, now).fraction, 3)} for b in led.buckets()]
    backoff = led.backoff_until(now)
    if args.json:
        print(json.dumps({"capacity": asdict(cap), "buckets": rows,
                          "backoff_until": runs.iso(backoff) if backoff else None}, indent=2))
    else:
        print(f"capacity: ${cap.units:.2f}/week ({cap.basis})")
        for r in rows:
            print(f"  {r['bucket']:<14} ${r['used']:.2f} / ${r['budget']:.2f}  ({r['fraction']:.0%})")
        print(f"rate-limit backoff until: {runs.iso(backoff) if backoff else 'none'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
