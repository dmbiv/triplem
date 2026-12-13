"""Watch the public bot repo's Forecast workflow from triplem and ping Danny when it needs a human.

The bot runs on its own repo's GitHub Actions (public repos get unlimited minutes). This check runs in the
triplem watcher, makes no LLM calls, and pings (through core.notify, deduplicated) when:
- the forecast workflow has failed `job_consecutive_failures` times in a row,
- the credit check is stopping runs (OpenRouter credit nearly gone), or
- GitHub has paused the schedule.

    python -m initiatives.metaculus_bot.monitor check    # what the watcher runs
    python -m initiatives.metaculus_bot.monitor status   # JSON status for the dispatcher and digest
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import datetime
from typing import Any

from core import config, notify, runs

INITIATIVE = "metaculus_bot"
WORKFLOW = "forecast.yml"
CREDIT_STEP = "Check credits"
API = "https://api.github.com"

Fetch = Callable[[str], Any]


class Unreachable(RuntimeError):
    pass


def bot_repo() -> str | None:
    for item in config.registry().get("initiatives") or []:
        if item.get("id") == INITIATIVE:
            return item.get("repo")
    return None


def github_get(path: str) -> Any:
    req = urllib.request.Request(f"{API}{path}", headers={"Accept": "application/vnd.github+json"})
    token = os.getenv("GITHUB_TOKEN") or os.getenv("GH_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        if e.code in (403, 404):
            raise Unreachable(f"GitHub API {e.code} for {path} (repo private or token missing?)") from e
        raise


def failed_step(repo: str, run_id: int, get: Fetch) -> str | None:
    for job in get(f"/repos/{repo}/actions/runs/{run_id}/jobs").get("jobs") or []:
        for step in job.get("steps") or []:
            if step.get("conclusion") == "failure":
                return step.get("name")
    return None


def status(repo: str, get: Fetch = github_get) -> dict[str, Any]:
    workflow = get(f"/repos/{repo}/actions/workflows/{WORKFLOW}")
    listing = get(f"/repos/{repo}/actions/workflows/{WORKFLOW}/runs?status=completed&per_page=20")
    completed = [r for r in listing.get("workflow_runs") or [] if r.get("conclusion") != "cancelled"]
    streak = []
    for r in completed:  # newest first
        if r.get("conclusion") != "failure":
            break
        streak.append(r)
    last = completed[0] if completed else None
    last_ok = next((r for r in completed if r.get("conclusion") == "success"), None)
    return {
        "repo": repo,
        "state": workflow.get("state"),
        "last_run": last and {"id": last["id"], "conclusion": last.get("conclusion"),
                              "at": last.get("created_at"), "url": last.get("html_url")},
        "last_success_at": last_ok and last_ok.get("created_at"),
        "failure_streak": len(streak),
        "streak_start_id": streak[-1]["id"] if streak else None,
        "streak_failed_step": failed_step(repo, streak[0]["id"], get) if streak else None,
    }


def check(get: Fetch = github_get, now: datetime | None = None) -> list[tuple[str, str]]:
    repo = bot_repo()
    if not repo:
        return [("no_repo", "skipped: registry has no repo for metaculus_bot")]
    now = now or runs.now_utc()
    try:
        s = status(repo, get)
    except Unreachable as e:
        return [("unreachable", f"skipped: {e}")]
    sent = []
    threshold = int(notify.urgent_rule("job_consecutive_failures", 2))
    if s["state"] and s["state"] != "active":
        sent.append(("paused", notify.urgent(
            "job_consecutive_failures", f"metaculus:paused:{s['state']}:{s['last_run'] and s['last_run']['id']}",
            "Metaculus bot schedule is paused",
            f"GitHub shows the forecast workflow as {s['state']}. Re-enable it: {repo} > Actions > Forecast > "
            "Enable workflow.", now=now)))
    if s["failure_streak"] >= threshold:
        if s["streak_failed_step"] == CREDIT_STEP:
            title, message = ("Metaculus bot is out of OpenRouter credit",
                              "The credit check has stopped the last "
                              f"{s['failure_streak']} runs. Ask Metaculus for more bot credits, or add a key "
                              f"with credit as the OPENROUTER_API_KEY secret of {repo}.")
        else:
            title = f"Metaculus bot failed {s['failure_streak']}x in a row"
            message = (f"Step '{s['streak_failed_step'] or 'unknown'}' failed. Latest run: "
                       f"{s['last_run'] and s['last_run']['url']}")
        sent.append(("failing", notify.urgent(
            "job_consecutive_failures", f"metaculus:fail:{s['streak_start_id']}", title, message, now=now)))
    return sent or [("ok", f"{s['state']}, last run {s['last_run'] and s['last_run']['conclusion']}")]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["check", "status"])
    args = parser.parse_args(argv)
    if args.command == "status":
        repo = bot_repo()
        try:
            print(json.dumps(status(repo) if repo else {"repo": None}, indent=2))
        except Unreachable as e:
            print(json.dumps({"repo": repo, "unreachable": str(e)}, indent=2))
        return 0
    for name, result in check():
        print(f"{name}: {result}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
