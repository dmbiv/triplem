"""Run records: the durable, repo-committed log that everything else is built on.

Code on GitHub Actions, the always-on box, and Claude sessions appends JSON lines to
runs/<YYYY-MM-DD>/<source>.jsonl (UTC date; one file per writer per day, so concurrent writers on
different machines never touch the same file). The SQLite ledger is a local index rebuilt from these
files, and the dispatcher syncs `run` records to the Notion Runs database. Format: runs/README.md.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import socket
import sys
import uuid
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from core import config

SCHEMA_VERSION = 1
RESULTS = ("OK", "Failed", "Blocked", "Skipped")  # match the Notion Runs "Result" options
KINDS = ("usage", "run", "notice", "checkin", "backoff")


def now_utc() -> datetime:
    return datetime.now(UTC)


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def source_name() -> str:
    """Writer name used in the file name: TRIPLEM_SOURCE, else the host name."""
    raw = os.environ.get("TRIPLEM_SOURCE") or f"host-{socket.gethostname()}"
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", raw)[:60] or "unknown"


def new_run_id(now: datetime | None = None) -> str:
    now = now or now_utc()
    return f"r-{now:%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:6]}"


def write(record: dict[str, Any], *, now: datetime | None = None) -> dict[str, Any]:
    """Append one record. Fills v, id, ts, source. Returns the stored record."""
    kind = record.get("kind")
    if kind not in KINDS:
        raise ValueError(f"unknown record kind {kind!r}")
    now = now or now_utc()
    rec = {"v": SCHEMA_VERSION, "id": uuid.uuid4().hex, "ts": iso(now), "source": source_name(), **record}
    path = config.runs_dir() / now.astimezone(UTC).strftime("%Y-%m-%d") / f"{rec['source']}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(rec, separators=(",", ":"), ensure_ascii=False) + "\n"
    with open(path, "a", encoding="utf-8") as fh:  # one write per line: atomic append on POSIX
        fh.write(line)
    return rec


def read(
    *, days: float | None = None, kinds: Iterable[str] | None = None, now: datetime | None = None
) -> list[dict[str, Any]]:
    """All records (optionally only the last `days` and only some kinds), oldest first."""
    base = config.runs_dir()
    if not base.exists():
        return []
    now = now or now_utc()
    cutoff = now - timedelta(days=days) if days is not None else None
    wanted = set(kinds) if kinds else None
    out: list[dict[str, Any]] = []
    for day_dir in sorted(p for p in base.iterdir() if p.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.name)):
        if cutoff and day_dir.name < (cutoff - timedelta(days=1)).strftime("%Y-%m-%d"):
            continue
        for path in sorted(day_dir.glob("*.jsonl")):
            out.extend(_read_file(path, wanted, cutoff))
    out.sort(key=lambda r: r["ts"])
    return out


def _read_file(path: Path, wanted: set[str] | None, cutoff: datetime | None) -> Iterator[dict[str, Any]]:
    with open(path, encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                print(f"warning: skipping bad JSON at {path}:{n}", file=sys.stderr)
                continue
            if wanted and rec.get("kind") not in wanted:
                continue
            if cutoff and parse_ts(rec["ts"]) < cutoff:
                continue
            yield rec


# ---------------------------------------------------------------------------------------------- runs


@dataclass
class Run:
    initiative: str
    job: str
    run_id: str = field(default_factory=new_run_id)
    started: datetime = field(default_factory=now_utc)
    result: str = "OK"
    summary: str = ""
    commit: str | None = None

    def set(self, result: str, summary: str) -> None:
        if result not in RESULTS:
            raise ValueError(f"result must be one of {RESULTS}")
        self.result, self.summary = result, summary


@contextmanager
def run(initiative: str, job: str, *, run_id: str | None = None) -> Iterator[Run]:
    """Wrap a job. Writes one `run` record at the end; an exception marks it Failed (or Blocked, for
    budget/rate-limit/kill-switch stops, which carry run_result = "Blocked") and is re-raised."""
    r = Run(initiative=initiative, job=job, **({"run_id": run_id} if run_id else {}))
    try:
        yield r
    except BaseException as exc:
        r.result = getattr(exc, "run_result", "Failed")
        r.summary = r.summary or f"{type(exc).__name__}: {exc}"[:500]
        raise
    finally:
        finish(r)


def finish(r: Run, *, now: datetime | None = None) -> dict[str, Any]:
    now = now or now_utc()
    rec = write(
        {
            "kind": "run",
            "run_id": r.run_id,
            "initiative": r.initiative,
            "job": r.job,
            "result": r.result,
            "summary": r.summary,
            "started": iso(r.started),
            "ended": iso(now),
            **({"commit": r.commit} if r.commit else {}),
        },
        now=now,
    )
    if r.result == "Failed":
        _check_failure_streak(r, now)
    return rec


def failure_streak(initiative: str, job: str, records: list[dict[str, Any]]) -> tuple[int, str | None]:
    """Trailing count of Failed runs for (initiative, job), ignoring Blocked/Skipped, and the run_id
    that started the streak (used as the notification dedupe key: one ping per streak)."""
    count, first = 0, None
    for rec in reversed([r for r in records if r.get("initiative") == initiative and r.get("job") == job]):
        if rec["result"] in ("Blocked", "Skipped"):
            continue
        if rec["result"] != "Failed":
            break
        count, first = count + 1, rec["run_id"]
    return count, first


def _check_failure_streak(r: Run, now: datetime) -> None:
    from core import notify  # local import: notify imports runs

    threshold = notify.urgent_rule("job_consecutive_failures", default=2)
    count, first = failure_streak(r.initiative, r.job, read(days=30, kinds=["run"], now=now))
    if count >= threshold:
        notify.urgent(
            rule="job_consecutive_failures",
            key=f"fail:{r.initiative}:{r.job}:{first}",
            title=f"{r.initiative}/{r.job} failed {count}x in a row",
            message=r.summary or "see runs/",
            now=now,
        )


# --------------------------------------------------------------------------------- Notion sync helper


def pending(days: float = 14, now: datetime | None = None) -> list[dict[str, Any]]:
    """Run records from the last `days`, shaped as Notion Runs rows. The dispatcher drops the ones
    whose Run ID is already in Notion and creates the rest."""
    records = read(days=days + 2, now=now)
    usage: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        if rec["kind"] == "usage" and rec.get("run_id"):
            usage.setdefault(rec["run_id"], []).append(rec)
    pages = (config.notion().get("initiative_pages") or {})
    cutoff = (now or now_utc()) - timedelta(days=days)
    rows = []
    for rec in records:
        if rec["kind"] != "run" or parse_ts(rec["ts"]) < cutoff:
            continue
        calls = usage.get(rec["run_id"], [])
        tokens = sum(
            c.get(k, 0) or 0
            for c in calls
            for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
        )
        cost = sum(c.get("cost_usd", 0) or 0 for c in calls)
        models = sorted({f"{c['model']} ({c['effort']})" for c in calls if c.get("model")})
        summary = rec.get("summary", "")
        if calls:
            amount = f"{cost:.2f}" if cost >= 0.01 else f"{cost:.4f}"
            summary = f"{summary} [{len(calls)} Claude call(s), ~${amount} list-equivalent]".strip()
        rows.append(
            {
                "run_id": rec["run_id"],
                "title": f"{rec['initiative']} · {rec['job']}",
                "when": rec.get("ended", rec["ts"]),
                "result": rec["result"],
                "summary": summary[:1900],
                "tokens": tokens,
                "cost_usd": round(cost, 4),
                "model": ", ".join(models),
                "initiative": rec["initiative"],
                "initiative_page": pages.get(rec["initiative"]),
                "commit": rec.get("commit"),
            }
        )
    return rows


def main(argv: list[str] | None = None) -> int:
    config.load_env()
    p = argparse.ArgumentParser(prog="python -m core.runs", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    pp = sub.add_parser("pending", help="run records shaped as Notion Runs rows (JSON)")
    pp.add_argument("--days", type=float, default=14)
    pr = sub.add_parser("record", help="write one run record (used by Claude sessions such as the dispatcher)")
    pr.add_argument("--initiative", required=True)
    pr.add_argument("--job", required=True)
    pr.add_argument("--result", choices=RESULTS, required=True)
    pr.add_argument("--summary", required=True)
    pr.add_argument("--commit")
    pr.add_argument("--run-id")
    args = p.parse_args(argv)
    if args.cmd == "pending":
        json.dump(pending(args.days), sys.stdout, indent=2)
        print()
    else:
        r = Run(initiative=args.initiative, job=args.job, commit=args.commit,
                **({"run_id": args.run_id} if args.run_id else {}))
        r.set(args.result, args.summary)
        print(finish(r)["run_id"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
