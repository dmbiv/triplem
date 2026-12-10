"""The only way triplem code calls Claude: `claude -p` on Danny's Claude plan. Never the API.

Every call:
  1. refuses if ANTHROPIC_API_KEY is set (it would switch billing to the API) unless the initiative is in
     billing.api_exceptions;
  2. refuses if the initiative is paused/killed/done in hub/registry.yaml (the kill switch);
  3. refuses (or waits, with wait_on_rate_limit) while an account-wide rate-limit backoff is active;
  4. refuses if the initiative's weekly budget is used up (pings once), and caps the call at the
     remaining budget with --max-budget-usd;
  5. runs `claude -p --output-format json` with the role's model and effort from hub/config.yaml;
  6. logs a usage record (tokens + list-price-equivalent cost) to runs/ and the ledger;
  7. retries transient errors, and on a plan rate limit records a backoff until the reset time.

CLI (prints a JSON summary; exit 0 ok, 2 blocked by budget/rate limit/kill switch, 1 failed):
  python -m core.claude_runner --role cheap_utility --initiative other --job smoke-test --prompt "Reply OK"
  python -m core.claude_runner --role builder --initiative metaculus_bot --job build \\
      --prompt-file task.md --tools default --permission-mode acceptEdits --cwd initiatives/metaculus_bot
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from core import config, runs
from core.ledger import Ledger

TOKEN_KEYS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
_MODEL_USAGE_KEYS = {"inputTokens": "input_tokens", "outputTokens": "output_tokens",
                     "cacheCreationInputTokens": "cache_creation_input_tokens",
                     "cacheReadInputTokens": "cache_read_input_tokens"}
TRANSIENT_STATUS = {408, 409, 500, 502, 503, 504, 529}
RATE_LIMIT_RE = re.compile(
    r"usage limit|rate.?limit|limit reached|hit your (?:\w+ )?limit|weekly limit|5-hour limit|too many requests",
    re.I,
)
TRANSIENT_RE = re.compile(r"overloaded|internal server error|bad gateway|service unavailable|ECONNRESET|"
                          r"ETIMEDOUT|socket hang up|network error|connection (?:reset|refused|error)", re.I)


# ------------------------------------------------------------------------------------------ errors


class RunnerError(Exception):
    run_result = "Failed"

    def __init__(self, message: str, result: RunResult | None = None):
        super().__init__(message)
        self.result = result


class BillingGuardError(RunnerError):
    pass


class Stopped(RunnerError):
    """Not a job failure: the control layer stopped it (does not count toward failure streaks)."""

    run_result = "Blocked"


class InitiativeStopped(Stopped):
    pass


class BudgetExceeded(Stopped):
    pass


class RateLimited(Stopped):
    def __init__(self, message: str, until: datetime, result: RunResult | None = None):
        super().__init__(message, result)
        self.until = until


class ClaudeError(RunnerError):
    pass


@dataclass
class RunResult:
    ok: bool
    outcome: str  # ok | budget | rate_limit | transient | error
    text: str | None
    structured: Any
    subtype: str | None
    role: str
    model: str
    effort: str
    initiative: str
    run_id: str
    session_id: str | None = None
    cost_usd: float = 0.0
    tokens: dict[str, int] = field(default_factory=dict)
    duration_ms: int | None = None
    num_turns: int | None = None
    raw: dict[str, Any] | None = None

    def summary(self) -> dict[str, Any]:
        return {"run_id": self.run_id, "ok": self.ok, "outcome": self.outcome, "subtype": self.subtype,
                "role": self.role, "model": self.model, "effort": self.effort, "initiative": self.initiative,
                "cost_usd": self.cost_usd, "tokens": self.tokens, "session_id": self.session_id,
                "text": self.text, "structured": self.structured}


# ------------------------------------------------------------------------------- command and output


def build_command(
    spec: config.RoleSpec,
    *,
    claude_bin: str = "claude",
    tools: str | None = "",
    allowed_tools: str | None = None,
    permission_mode: str | None = None,
    json_schema: dict[str, Any] | None = None,
    append_system_prompt: str | None = None,
    max_budget_usd: float | None = None,
    extra_args: Sequence[str] = (),
) -> list[str]:
    """Flags verified against `claude --help` (Claude Code 2.1.340, 2026-12-09)."""
    cmd = [claude_bin, "-p", "--output-format", "json", "--model", spec.model, "--effort", spec.effort,
           "--no-session-persistence", "--permission-prompts", "none"]
    if tools is not None:
        cmd += ["--tools", tools]  # "" = no tools, "default" = the default set, or "Bash,Edit,Read"
    if allowed_tools:
        cmd += ["--allowed-tools", allowed_tools]
    if permission_mode:
        cmd += ["--permission-mode", permission_mode]
    if json_schema is not None:
        cmd += ["--json-schema", json.dumps(json_schema)]
    if append_system_prompt:
        cmd += ["--append-system-prompt", append_system_prompt]
    if max_budget_usd is not None:
        cmd += ["--max-budget-usd", f"{max_budget_usd:.4f}"]
    return cmd + list(extra_args)


def parse_output(stdout: str) -> dict[str, Any] | None:
    """The single JSON result object (or the last `type: result` line, if stream-like output appears)."""
    stdout = stdout.strip()
    if not stdout:
        return None
    try:
        obj = json.loads(stdout)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        pass
    for line in reversed(stdout.splitlines()):
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and obj.get("type") == "result":
            return obj
    return None


def error_text(payload: dict[str, Any] | None, stderr: str) -> str:
    parts = []
    if payload:
        if payload.get("is_error") and payload.get("result"):
            parts.append(str(payload["result"]))
        parts += [str(e) for e in payload.get("errors") or []]
    if stderr:
        parts.append(stderr.strip()[-1500:])
    return " | ".join(p for p in parts if p)


def classify(payload: dict[str, Any] | None, stderr: str, returncode: int) -> str:
    if payload and payload.get("subtype") == "success" and not payload.get("is_error"):
        return "ok"
    if payload and payload.get("subtype") == "error_max_budget_usd":
        return "budget"
    status = (payload or {}).get("api_error_status")
    text = error_text(payload, stderr)
    if status == 429 or RATE_LIMIT_RE.search(text):
        return "rate_limit"
    if status in TRANSIENT_STATUS or TRANSIENT_RE.search(text) or (payload is None and returncode != 0):
        return "transient"
    return "error"


def token_counts(payload: dict[str, Any]) -> dict[str, int]:
    """Sum across every model used (sub-agents included) when modelUsage is present."""
    model_usage = payload.get("modelUsage") or {}
    if model_usage:
        out = dict.fromkeys(TOKEN_KEYS, 0)
        for usage in model_usage.values():
            for src, dst in _MODEL_USAGE_KEYS.items():
                out[dst] += int(usage.get(src) or 0)
        return out
    usage = payload.get("usage") or {}
    return {k: int(usage.get(k) or 0) for k in TOKEN_KEYS}


# --------------------------------------------------------------------------------- rate-limit reset

_RESET_EPOCH = re.compile(r"\|(\d{10})\b")
_RESET_TEXT = re.compile(
    r"resets?\s+(?:at\s+|on\s+)?(?P<when>[A-Za-z0-9 ,:]*?\d(?::\d{2})?\s*[ap]\.?m\.?)(?:\s*\((?P<tz>[^)]+)\))?",
    re.I,
)
_WHEN = re.compile(
    r"(?:(?P<wd>[A-Za-z]{3,9})\s+)?(?:(?P<mon>[A-Za-z]{3,9})\s+(?P<day>\d{1,2}),?\s+)?"
    r"(?P<h>\d{1,2})(?::(?P<mi>\d{2}))?(?P<ap>AM|PM)",
    re.I,
)
_WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def parse_reset(text: str, now: datetime) -> datetime | None:
    """Reset time from a plan-limit message: '...|1736118000' or 'resets 3pm (America/New_York)',
    'resets Dec 12, 9am', 'resets Thu 9:00 AM'. None if it cannot tell (the caller then backs off on a
    doubling schedule). The exact wording has not been seen live yet: verify on the first real limit."""
    if m := _RESET_EPOCH.search(text):
        return datetime.fromtimestamp(int(m.group(1)), UTC)
    m = _RESET_TEXT.search(text)
    if not m:
        return None
    try:
        tz = ZoneInfo(m.group("tz").strip()) if m.group("tz") else config.TZ
    except (ZoneInfoNotFoundError, ValueError):
        tz = config.TZ
    when = re.sub(r"\s+(?=[AP]M)", "", m.group("when").replace(".", "").upper().strip())
    w = _WHEN.fullmatch(when)
    if not w:
        return None
    hour = int(w["h"]) % 12 + (12 if w["ap"].upper() == "PM" else 0)
    minute = int(w["mi"] or 0)
    local_now = now.astimezone(tz)
    base = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if w["mon"] and w["mon"][:3].lower() in _MONTHS:
        cand = base.replace(month=_MONTHS.index(w["mon"][:3].lower()) + 1, day=int(w["day"]))
        if cand < local_now - timedelta(days=1):
            cand = cand.replace(year=cand.year + 1)
    elif w["wd"] and w["wd"][:3].lower() in _WEEKDAYS:
        cand = base + timedelta(days=(_WEEKDAYS.index(w["wd"][:3].lower()) - local_now.weekday()) % 7)
        if cand <= local_now:
            cand += timedelta(days=7)
    else:
        cand = base if base > local_now else base + timedelta(days=1)
    return cand.astimezone(UTC)


def default_backoff(recent: int) -> timedelta:
    """When the reset time is unknown: 30 min, doubling with each recent backoff, capped at 5 hours."""
    return min(timedelta(minutes=30) * (2**recent), timedelta(hours=5))


# --------------------------------------------------------------------------------------------- run


def run(
    prompt: str,
    *,
    role: str,
    initiative: str,
    run_id: str | None = None,
    cwd: str | None = None,
    tools: str | None = "",
    allowed_tools: str | None = None,
    permission_mode: str | None = None,
    json_schema: dict[str, Any] | None = None,
    append_system_prompt: str | None = None,
    timeout_s: float = 1800,
    max_retries: int = 2,
    wait_on_rate_limit: bool = False,
    per_run_cap_usd: float | None = None,
    ledger: Ledger | None = None,
    claude_bin: str | None = None,
    extra_args: Sequence[str] = (),
    now_fn: Callable[[], datetime] = runs.now_utc,
    sleep: Callable[[float], None] = time.sleep,
) -> RunResult:
    """Run one `claude -p` call. Returns on success; raises a RunnerError subclass otherwise."""
    cfg = config.config()
    billing = cfg.get("billing") or {}
    if os.environ.get("ANTHROPIC_API_KEY") and initiative not in (billing.get("api_exceptions") or []):
        raise BillingGuardError("ANTHROPIC_API_KEY is set, so claude -p would bill the API instead of Danny's "
                                "plan. Unset it (triplem never uses API billing).")
    status = config.initiative_status(initiative)
    if status in config.STOPPED_STATUSES:
        raise InitiativeStopped(f"{initiative} is {status} in hub/registry.yaml")

    spec = config.role(role, cfg)
    led = ledger or Ledger(cfg=cfg)
    led.ingest(now=now_fn())
    run_id = run_id or runs.new_run_id()
    claude_bin = claude_bin or os.environ.get("TRIPLEM_CLAUDE_BIN", "claude")
    attempt = 0

    while True:
        now = now_fn()
        until = led.backoff_until(now)
        if until:
            if wait_on_rate_limit:
                sleep((until - now).total_seconds() + 5)
                continue
            raise RateLimited(f"plan rate limit: backing off until {runs.iso(until)}", until)

        st = led.check_thresholds(initiative, now)
        if st.fraction >= 1.0:
            raise BudgetExceeded(f"{st.bucket} weekly budget used (${st.used:.2f} of ${st.budget:.2f}); paused")
        cap = st.remaining if per_run_cap_usd is None else min(st.remaining, per_run_cap_usd)

        cmd = build_command(spec, claude_bin=claude_bin, tools=tools, allowed_tools=allowed_tools,
                            permission_mode=permission_mode, json_schema=json_schema,
                            append_system_prompt=append_system_prompt, max_budget_usd=max(cap, 0.01),
                            extra_args=extra_args)
        try:
            proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout_s, cwd=cwd)
            payload, stderr, rc = parse_output(proc.stdout), proc.stderr, proc.returncode
        except subprocess.TimeoutExpired:
            # The call may have used plan usage that we cannot see: there is no JSON to log.
            payload, stderr, rc = None, f"timed out after {timeout_s:.0f}s", -1
        except FileNotFoundError as exc:
            if cwd and not os.path.isdir(cwd):
                raise RunnerError(f"working directory does not exist: {cwd}") from exc
            raise RunnerError(f"claude CLI not found ({claude_bin}); install Claude Code and log in") from exc

        outcome = classify(payload, stderr, rc)
        result = _result(payload, outcome, spec, initiative, run_id)
        if payload is not None:
            rec = runs.write({"kind": "usage", "run_id": run_id, "initiative": initiative, "role": role,
                              "model": spec.model, "effort": spec.effort, **result.tokens,
                              "cost_usd": result.cost_usd, "duration_ms": result.duration_ms,
                              "num_turns": result.num_turns, "session_id": result.session_id,
                              "outcome": outcome, "subtype": result.subtype}, now=now_fn())
            led.add(rec)
            led.db.commit()

        if outcome == "ok":
            led.check_thresholds(initiative, now_fn())
            return result
        if outcome == "budget":
            led.check_thresholds(initiative, now_fn())
            raise BudgetExceeded(f"run hit its cap of ${cap:.2f} ({initiative} budget remaining)", result)
        if outcome == "rate_limit":
            text = error_text(payload, stderr)
            reset = parse_reset(text, now) or now + default_backoff(led.recent_backoffs(now=now))
            rec = runs.write({"kind": "backoff", "until": runs.iso(reset), "reason": text[:300],
                              "initiative": initiative}, now=now)
            led.add(rec)
            led.db.commit()
            _notify_rate_limit_if_deadline(initiative, reset, now)
            if wait_on_rate_limit:
                continue
            raise RateLimited(f"plan rate limit until {runs.iso(reset)}: {text[:200]}", reset, result)
        if outcome == "transient" and attempt < max_retries:
            attempt += 1
            sleep(30 * 4 ** (attempt - 1))
            continue
        raise ClaudeError(f"claude -p failed ({result.subtype or outcome}): {error_text(payload, stderr)[:500]}",
                          result)


def _result(payload: dict[str, Any] | None, outcome: str, spec: config.RoleSpec, initiative: str,
            run_id: str) -> RunResult:
    p = payload or {}
    return RunResult(
        ok=outcome == "ok", outcome=outcome, text=p.get("result"), structured=p.get("structured_output"),
        subtype=p.get("subtype"), role=spec.role, model=spec.model, effort=spec.effort, initiative=initiative,
        run_id=run_id, session_id=p.get("session_id"), cost_usd=float(p.get("total_cost_usd") or 0.0),
        tokens=token_counts(p) if p else {}, duration_ms=p.get("duration_ms"), num_turns=p.get("num_turns"),
        raw=payload,
    )


def _notify_rate_limit_if_deadline(initiative: str, until: datetime, now: datetime) -> None:
    """Rate limits are routine; ping only if a deadline of this initiative falls within 72 hours."""
    from core import deadlines, notify

    near = [d for d in deadlines.load() if d.initiative == initiative and not d.done
            and now <= d.due_at <= now + timedelta(hours=72)]
    if near:
        d = near[0]
        notify.urgent("rate_limit_threatens_deadline", f"ratelimit:{initiative}:{runs.iso(until)}",
                      f"Plan rate limit may threaten {initiative}",
                      f"Backing off until {until.astimezone(config.TZ):%a %H:%M} ET; {d.label()}.",
                      due_at=d.due_at, now=now)


# --------------------------------------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    config.load_env()
    p = argparse.ArgumentParser(prog="python -m core.claude_runner", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--role", required=True, help="a role under models: in hub/config.yaml")
    p.add_argument("--initiative", required=True, help="registry id, or a budget bucket such as 'other'")
    p.add_argument("--job", help="job name for the run record (default: the role)")
    src = p.add_mutually_exclusive_group()
    src.add_argument("--prompt")
    src.add_argument("--prompt-file")
    p.add_argument("--tools", default="", help='"" (none, default), "default", or "Bash,Edit,Read"')
    p.add_argument("--allowed-tools")
    p.add_argument("--permission-mode")
    p.add_argument("--json-schema-file")
    p.add_argument("--append-system-prompt")
    p.add_argument("--cwd")
    p.add_argument("--timeout", type=float, default=1800)
    p.add_argument("--cap-usd", type=float, help="per-run cap below the remaining budget")
    p.add_argument("--wait", action="store_true", help="sleep through rate-limit backoffs instead of exiting")
    args = p.parse_args(argv)

    if args.prompt is not None:
        prompt = args.prompt
    elif args.prompt_file:
        with open(args.prompt_file, encoding="utf-8") as fh:
            prompt = fh.read()
    else:
        prompt = sys.stdin.read()
    schema = None
    if args.json_schema_file:
        with open(args.json_schema_file, encoding="utf-8") as fh:
            schema = json.load(fh)

    try:
        with runs.run(args.initiative, args.job or args.role) as r:
            res = run(prompt, role=args.role, initiative=args.initiative, run_id=r.run_id, cwd=args.cwd,
                      tools=args.tools, allowed_tools=args.allowed_tools, permission_mode=args.permission_mode,
                      json_schema=schema, append_system_prompt=args.append_system_prompt,
                      timeout_s=args.timeout, per_run_cap_usd=args.cap_usd, wait_on_rate_limit=args.wait)
            r.summary = f"{args.role} on {res.model} ({res.effort}): {(res.text or '')[:300]}"
    except Stopped as exc:
        print(json.dumps({"ok": False, "blocked": True, "error": str(exc)}))
        return 2
    except RunnerError as exc:
        print(json.dumps({"ok": False, "blocked": False, "error": str(exc)}))
        return 1
    print(json.dumps(res.summary(), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
