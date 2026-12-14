"""Notifications: urgent pings and the weekly digest (rules in hub/config.yaml -> notifications).

Every notice is a `notice` record in runs/, which gives dedupe (one ping per key, ever), a deferral
queue for quiet hours, and an outbox. Channels: ntfy, pushover, email. While `channel` is TBD (or a
send fails), urgent notices land in the outbox and the dispatcher surfaces them in Notion.

Secrets come from the environment (.env locally, GitHub Actions secrets in CI):
  ntfy:     NTFY_TOPIC (required), NTFY_SERVER (default https://ntfy.sh), NTFY_TOKEN (optional)
  pushover: PUSHOVER_TOKEN, PUSHOVER_USER
  email:    SMTP_HOST, SMTP_PORT (default 587), SMTP_USER, SMTP_PASSWORD, NOTIFY_EMAIL_TO, SMTP_FROM (optional)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import smtplib
import sys
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import datetime, time, timedelta
from email.message import EmailMessage
from typing import Any
from zoneinfo import ZoneInfo

from core import config, runs

CHANNELS = ("ntfy", "pushover", "email")
QUIET_OVERRIDE = timedelta(hours=12)  # urgent pings break quiet hours only if due sooner than this
LIMITS = {"ntfy": 3900, "pushover": 1000, "email": 100_000}


def settings() -> dict[str, Any]:
    return config.config().get("notifications") or {}


def urgent_rule(name: str, default: Any = None) -> Any:
    for item in settings().get("urgent") or []:
        if isinstance(item, dict) and name in item:
            return item[name]
    return default


def channel_name() -> str | None:
    """The configured channel, or None while it is TBD (or set to something unknown)."""
    value = str(settings().get("channel") or "").strip().lower()
    return value if value in CHANNELS else None


# ------------------------------------------------------------------------------------- quiet hours


def _parse_window(spec: str) -> tuple[time, time, ZoneInfo]:
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})\s*(\S+)?\s*", spec)
    if not m:
        raise ValueError(f"bad quiet_hours {spec!r}; expected 'HH:MM-HH:MM Area/City'")
    h1, m1, h2, m2, tz = m.groups()
    return time(int(h1), int(m1)), time(int(h2), int(m2)), ZoneInfo(tz) if tz else config.TZ


def in_quiet_hours(now: datetime, spec: str | None = None) -> bool:
    spec = spec or settings().get("quiet_hours")
    if not spec:
        return False
    start, end, tz = _parse_window(spec)
    t = now.astimezone(tz).time()
    return (t >= start or t < end) if start > end else (start <= t < end)


# ----------------------------------------------------------------------------------------- senders


def _ascii(text: str) -> str:
    return text.encode("ascii", "replace").decode("ascii")


def send_ntfy(title: str, message: str, level: str) -> None:
    topic = os.environ.get("NTFY_TOPIC")
    if not topic:
        raise RuntimeError("NTFY_TOPIC is not set")
    server = (os.environ.get("NTFY_SERVER") or "https://ntfy.sh").rstrip("/")
    headers = {"Title": _ascii(title), "Priority": "high" if level == "urgent" else "default", "Tags": "triplem"}
    if os.environ.get("NTFY_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['NTFY_TOKEN']}"
    req = urllib.request.Request(f"{server}/{topic}", data=message.encode(), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        resp.read()


def send_pushover(title: str, message: str, level: str) -> None:
    token, user = os.environ.get("PUSHOVER_TOKEN"), os.environ.get("PUSHOVER_USER")
    if not (token and user):
        raise RuntimeError("PUSHOVER_TOKEN / PUSHOVER_USER are not set")
    body = urllib.parse.urlencode(
        {"token": token, "user": user, "title": title, "message": message, "priority": 1 if level == "urgent" else 0}
    ).encode()
    with urllib.request.urlopen("https://api.pushover.net/1/messages.json", data=body, timeout=20) as resp:
        resp.read()


def send_email(title: str, message: str, level: str) -> None:
    host, to = os.environ.get("SMTP_HOST"), os.environ.get("NOTIFY_EMAIL_TO")
    user, password = os.environ.get("SMTP_USER"), os.environ.get("SMTP_PASSWORD")
    if not (host and to):
        raise RuntimeError("SMTP_HOST / NOTIFY_EMAIL_TO are not set")
    msg = EmailMessage()
    msg["Subject"] = f"[triplem{' URGENT' if level == 'urgent' else ''}] {title}"
    msg["From"] = os.environ.get("SMTP_FROM") or user or to
    msg["To"] = to
    msg.set_content(message)
    with smtplib.SMTP(host, int(os.environ.get("SMTP_PORT") or 587), timeout=30) as smtp:
        smtp.starttls()
        if user and password:
            smtp.login(user, password)
        smtp.send_message(msg)


SENDERS: dict[str, Callable[[str, str, str], None]] = {
    "ntfy": send_ntfy,
    "pushover": send_pushover,
    "email": send_email,
}


# ----------------------------------------------------------------------------------------- notices


def notices(days: float = 120, now: datetime | None = None) -> dict[str, list[dict[str, Any]]]:
    """Notice records grouped by key, oldest first."""
    out: dict[str, list[dict[str, Any]]] = {}
    for rec in runs.read(days=days, kinds=["notice"], now=now):
        out.setdefault(rec["key"], []).append(rec)
    return out


def _deliver(base: dict[str, Any], now: datetime) -> str:
    ch = channel_name()
    if ch is None:
        runs.write({**base, "status": "outbox", "channel": None}, now=now)
        return "outbox"
    text = base["message"]
    if len(text) > LIMITS[ch]:
        text = text[: LIMITS[ch] - 60] + "\n... (truncated; full text in runs/)"
    try:
        SENDERS[ch](base["title"], text, base.get("level", "urgent"))
    except Exception as exc:  # network or missing secret: keep it in the outbox, never lose it
        runs.write({**base, "status": "outbox", "channel": ch, "error": str(exc)[:300]}, now=now)
        return "outbox"
    runs.write({**base, "status": "sent", "channel": ch}, now=now)
    return "sent"


def urgent(
    rule: str,
    key: str,
    title: str,
    message: str,
    *,
    due_at: datetime | None = None,
    now: datetime | None = None,
    force: bool = False,
) -> str:
    """Send an urgent ping once per key. Returns sent | deferred | outbox | duplicate."""
    now = now or runs.now_utc()
    if not force and key in notices(now=now):
        return "duplicate"
    base = {"kind": "notice", "key": key, "rule": rule, "level": "urgent", "title": title, "message": message}
    if due_at:
        base["due_at"] = runs.iso(due_at)
    if in_quiet_hours(now) and not (due_at and due_at - now < QUIET_OVERRIDE):
        runs.write({**base, "status": "deferred"}, now=now)
        return "deferred"
    return _deliver(base, now)


def fyi(rule: str, key: str, title: str, message: str, *, now: datetime | None = None) -> str:
    """Non-urgent: queued for the weekly digest. Returns queued | duplicate."""
    now = now or runs.now_utc()
    if key in notices(now=now):
        return "duplicate"
    runs.write({"kind": "notice", "key": key, "rule": rule, "level": "digest", "title": title,
                "message": message, "status": "queued"}, now=now)
    return "queued"


def opportunity(name: str, value_usd: float, message: str, *, now: datetime | None = None) -> str:
    """New opportunity: urgent at or above the configured value threshold, otherwise digest."""
    key = "opp:" + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    title = f"New opportunity: {name} (~${value_usd:,.0f})"
    if value_usd >= urgent_rule("new_opportunity_min_value_usd", 5000):
        return urgent("new_opportunity", key, title, message, now=now)
    return fyi("new_opportunity", key, title, message, now=now)


def flush(now: datetime | None = None) -> list[tuple[str, str]]:
    """Send deferred notices once quiet hours end; retry recent outbox items if a channel now works."""
    now = now or runs.now_utc()
    if in_quiet_hours(now):
        return []
    results = []
    for key, recs in notices(days=14, now=now).items():
        last = recs[-1]
        retry_outbox = last["status"] == "outbox" and channel_name() is not None
        if last.get("level") == "urgent" and (last["status"] == "deferred" or retry_outbox):
            base = {k: last[k] for k in ("kind", "key", "rule", "level", "title", "message", "due_at") if k in last}
            results.append((key, _deliver(base, now)))
    return results


def outbox(days: float = 14, now: datetime | None = None) -> list[dict[str, Any]]:
    """Urgent notices whose latest state is 'outbox' (not sent, not yet surfaced elsewhere)."""
    return [recs[-1] for recs in notices(days=days, now=now).values() if recs[-1]["status"] == "outbox"]


def cancel(key: str, reason: str, now: datetime | None = None) -> None:
    """Stop a notice for good: never sent, retried, or listed in the digest (e.g. its initiative was killed)."""
    last = notices(now=now).get(key, [{}])[-1]
    runs.write({"kind": "notice", "key": key, "rule": last.get("rule", "?"), "level": last.get("level", "urgent"),
                "title": last.get("title", ""), "message": last.get("message", ""), "status": "cancelled",
                "reason": reason[:200]}, now=now)


def mark_delivered(key: str, via: str, now: datetime | None = None) -> None:
    last = notices(now=now).get(key, [{}])[-1]
    runs.write({"kind": "notice", "key": key, "rule": last.get("rule", "?"), "level": last.get("level", "urgent"),
                "title": last.get("title", ""), "message": last.get("message", ""), "status": "delivered",
                "channel": via}, now=now)


# ------------------------------------------------------------------------------------------ digest


def _digest_due(now: datetime) -> bool:
    spec = (settings().get("digest") or {}).get("weekly", "Sunday 19:00 America/New_York")
    day, hhmm, *tz = spec.split()
    local = now.astimezone(ZoneInfo(tz[0]) if tz else config.TZ)
    h, m = (int(x) for x in hhmm.split(":"))
    return local.strftime("%A").lower() == day.lower() and local.time() >= time(h, m)


def build_digest(now: datetime | None = None) -> str:
    from core import deadlines, ledger  # local imports: both import notify

    now = now or runs.now_utc()
    local = now.astimezone(config.TZ)
    lines = [f"# triplem weekly digest, week ending {local:%a %b %d}", ""]

    led = ledger.Ledger()
    led.ingest(now=now)
    cap = led.capacity(now=now)
    lines += ["## Plan usage, last 7 days (list-price-equivalent USD)",
              f"Capacity estimate for 100% of a week: ${cap.units:.2f} ({cap.basis})."]
    for bucket in led.buckets():
        st = led.status(bucket, now=now)
        lines.append(f"- {bucket}: ${st.used:.2f} of ${st.budget:.2f} ({st.fraction:.0%})")
    lines.append("")

    week = runs.read(days=7, kinds=["run"], now=now)
    lines.append(f"## Runs, last 7 days ({len(week)})")
    by_init: dict[str, dict[str, int]] = {}
    for rec in week:
        counts = by_init.setdefault(rec["initiative"], {})
        counts[rec["result"]] = counts.get(rec["result"], 0) + 1
    for init, counts in sorted(by_init.items()):
        lines.append(f"- {init}: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    for rec in week:
        if rec["result"] == "Failed":
            lines.append(f"  - FAILED {rec['initiative']}/{rec['job']}: {rec.get('summary', '')[:160]}")
    lines.append("")

    lines.append("## Deadlines, next 14 days")
    upcoming = deadlines.upcoming(days=14, now=now)
    lines += [f"- {d.label()}" for d in upcoming] or ["- none"]
    kills = deadlines.kill_dates(days=14, now=now)
    if kills:
        lines += ["", "## Kill dates (report numbers, recommend keep or kill)"]
        lines += [f"- {k['id']}: {k['kill_date']}{' (PASSED)' if k['passed'] else ''}" for k in kills]
    lines.append("")

    recent = notices(days=7, now=now)
    fyis = [r[-1] for r in recent.values() if r[-1].get("level") == "digest" and r[-1].get("status") != "cancelled"]
    if fyis:
        lines.append("## For your information")
        lines += [f"- {r['title']}: {r['message'][:200]}" for r in fyis]
        lines.append("")
    box = outbox(days=7, now=now)
    if box:
        lines.append(f"## Undelivered urgent notices ({len(box)}; notification channel: "
                     f"{channel_name() or 'TBD'})")
        lines += [f"- {r['title']}" for r in box]
        lines.append("")

    decisions = config.registry().get("open_decisions") or []
    if decisions:
        lines.append("## Open decisions (yours)")
        lines += [f"- {d}" for d in decisions]
    return "\n".join(lines).rstrip() + "\n"


def digest(now: datetime | None = None, *, if_due: bool = False) -> str:
    """Build, save to runs/digests/<date>.md, and send the weekly digest (once per local date)."""
    now = now or runs.now_utc()
    if if_due and not _digest_due(now):
        return "not-due"
    local_date = now.astimezone(config.TZ).strftime("%Y-%m-%d")
    key = f"digest:{local_date}"
    if key in notices(now=now):
        return "duplicate"
    text = build_digest(now)
    path = config.runs_dir() / "digests" / f"{local_date}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    base = {"kind": "notice", "key": key, "rule": "weekly_digest", "level": "digest",
            "title": f"triplem weekly digest {local_date}", "message": text}
    return _deliver(base, now)


# --------------------------------------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    config.load_env()
    p = argparse.ArgumentParser(prog="python -m core.notify", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    pu = sub.add_parser("urgent", help="send an urgent ping (deduped by key, honors quiet hours)")
    pu.add_argument("--rule", required=True)
    pu.add_argument("--key", required=True)
    pu.add_argument("--title", required=True)
    pu.add_argument("--message", required=True)
    pu.add_argument("--due", help="ISO datetime the underlying item is due (lets it break quiet hours if <12h)")
    pf = sub.add_parser("fyi", help="queue a non-urgent item for the weekly digest")
    pf.add_argument("--rule", required=True)
    pf.add_argument("--key", required=True)
    pf.add_argument("--title", required=True)
    pf.add_argument("--message", required=True)
    sub.add_parser("flush", help="send deferred notices after quiet hours; retry outbox")
    pd = sub.add_parser("digest", help="build and send the weekly digest")
    pd.add_argument("--if-due", action="store_true", help="only on the configured day, at/after the time")
    pd.add_argument("--print", action="store_true", help="print the digest instead of sending it")
    sub.add_parser("outbox", help="undelivered urgent notices (JSON)")
    pc = sub.add_parser("cancel", help="stop a notice for good (killed initiative, skipped task)")
    pc.add_argument("--key", required=True)
    pc.add_argument("--reason", required=True)
    pm = sub.add_parser("mark-delivered", help="record that an outbox notice reached Danny another way")
    pm.add_argument("--key", required=True)
    pm.add_argument("--via", required=True)
    sub.add_parser("test", help="send a test ping through the configured channel")
    args = p.parse_args(argv)

    if args.cmd == "urgent":
        due = datetime.fromisoformat(args.due.replace("Z", "+00:00")) if args.due else None
        if due and due.tzinfo is None:
            due = due.replace(tzinfo=config.TZ)
        print(urgent(args.rule, args.key, args.title, args.message, due_at=due))
    elif args.cmd == "fyi":
        print(fyi(args.rule, args.key, args.title, args.message))
    elif args.cmd == "flush":
        print(json.dumps(flush()))
    elif args.cmd == "digest":
        print(build_digest() if args.print else digest(if_due=args.if_due), end="" if args.print else "\n")
    elif args.cmd == "outbox":
        print(json.dumps(outbox(), indent=2))
    elif args.cmd == "cancel":
        cancel(args.key, args.reason)
        print(f"cancelled {args.key}")
    elif args.cmd == "mark-delivered":
        mark_delivered(args.key, args.via)
    elif args.cmd == "test":
        now = runs.now_utc()
        print(urgent("test", f"test:{runs.iso(now)}", "triplem test ping", "If you see this, pings work.",
                     now=now, due_at=now, force=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
