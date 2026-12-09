"""Run the bot.

    python main.py --mode tournament                 # forecast and post on every active bot tournament
    python main.py --mode testing_area --publish     # post on the bot testing area (end-to-end check)
    python main.py --mode test_questions             # dry run on main-site example questions
    python main.py --mode credit_check               # exit 3 if the OpenRouter key is nearly empty

Exit codes: 0 ok (including nothing to forecast), 1 every attempted question failed, 2 bad configuration,
3 not enough OpenRouter credit.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv

logger = logging.getLogger("forecast_bot.main")

EXAMPLE_QUESTIONS = [  # main-site questions from the upstream template, safe for dry runs
    "https://www.metaculus.com/questions/43327/",  # binary
    "https://www.metaculus.com/questions/43323/",  # numeric
    "https://www.metaculus.com/questions/43326/",  # multiple choice
    "https://www.metaculus.com/questions/43321/",  # discrete
    "https://www.metaculus.com/questions/43324/",  # date
]


def _setup_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("LiteLLM", "litellm", "httpx"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def _require_env() -> None:
    if os.environ.pop("ANTHROPIC_API_KEY", None):
        logger.warning("ANTHROPIC_API_KEY was set and has been ignored: this bot only calls models through OpenRouter")
    missing = [k for k in ("METACULUS_TOKEN", "OPENROUTER_API_KEY") if not os.getenv(k)]
    if missing:
        raise SystemExit(f"missing environment variable(s): {', '.join(missing)} (see .env.template)")


def _write_summary(path: str | None, summary: dict) -> None:
    text = json.dumps(summary, indent=2, default=str)
    if path:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(text + "\n")
    step_summary = os.getenv("GITHUB_STEP_SUMMARY")
    if step_summary:
        with open(step_summary, "a") as fh:
            fh.write(
                f"### Forecast run ({summary['mode']})\n\n"
                f"- Questions found: {summary.get('questions_found', 0)}\n"
                f"- Forecast: {summary.get('forecast', 0)}, failed: {summary.get('failed', 0)}\n"
                f"- OpenRouter spend: {summary.get('spent_usd')} USD, remaining: {summary.get('remaining_usd')} USD\n"
            )


def _fetch_questions(client, mode: str, targets: list, urls: list[str]) -> list:
    if mode == "test_questions":
        return [client.get_question_by_url(u) for u in urls]
    questions, seen = [], set()
    for target in targets:
        for q in client.get_all_open_questions_from_tournament(target):
            if q.id_of_question not in seen:
                seen.add(q.id_of_question)
                questions.append(q)
    return questions


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--mode", choices=["tournament", "testing_area", "test_questions", "credit_check"], default="tournament"
    )
    parser.add_argument(
        "--publish", action="store_true", help="post forecasts and comments (always on in tournament mode)"
    )
    parser.add_argument("--tournaments", help="comma-separated tournament slugs or ids (default: auto-discover)")
    parser.add_argument("--urls", nargs="*", default=EXAMPLE_QUESTIONS, help="question URLs for test_questions")
    parser.add_argument("--max-questions", type=int, default=None, help="forecast at most this many questions")
    parser.add_argument("--summary-file", default=None, help="write a JSON run summary here")
    args = parser.parse_args(argv)

    load_dotenv()
    _setup_logging()
    _require_env()

    from forecast_bot import credits, metaculus
    from forecast_bot.settings import Settings

    settings = Settings.from_env()
    started = datetime.now(UTC)
    summary: dict = {"mode": args.mode, "started_at": started.isoformat()}

    before = credits.key_status()
    summary["remaining_usd"] = before.remaining_usd if before else None
    if not credits.enough_credit(before, settings.min_credit_usd):
        summary["status"] = "low_credit"
        logger.error(
            "OpenRouter key has %.2f USD left (minimum %.2f); not running",
            before.remaining_usd,
            settings.min_credit_usd,
        )  # type: ignore[union-attr]
        _write_summary(args.summary_file, summary)
        return 3
    if args.mode == "credit_check":
        summary["status"] = "ok"
        _write_summary(args.summary_file, summary)
        return 0

    publish = args.publish or args.mode == "tournament"
    if args.mode == "tournament":
        if args.tournaments:
            targets = [t.strip() for t in args.tournaments.split(",") if t.strip()]
        else:
            targets = list(settings.tournaments or metaculus.discover_tournaments())
    elif args.mode == "testing_area":
        targets = [metaculus.TEST_AREA]
    else:
        targets = []
    summary.update(targets=targets, publish=publish)
    try:
        metaculus.assert_safe_dry_run(targets, publish)
    except metaculus.UnsafeDryRunError as e:
        logger.error("%s", e)
        return 2

    from forecast_bot.bot import ResearchEnsembleBot

    client = metaculus.ReliableMetaculusClient()
    questions = _fetch_questions(client, args.mode, targets, args.urls)
    summary["questions_found"] = len(questions)
    skip_done = args.mode != "test_questions"
    if skip_done:
        questions = [q for q in questions if not q.already_forecasted]
    if args.max_questions is not None:
        questions = questions[: args.max_questions]
    logger.info("forecasting %d question(s) on %s (publish=%s)", len(questions), targets or "example URLs", publish)

    bot = ResearchEnsembleBot(
        settings, publish=publish, metaculus_client=client, skip_previously_forecasted_questions=skip_done
    )
    reports = asyncio.run(bot.forecast_questions(questions, return_exceptions=True)) if questions else []
    failures = [r for r in reports if isinstance(r, BaseException)]
    successes = [r for r in reports if not isinstance(r, BaseException)]
    if reports:
        bot.log_report_summary(reports)

    after = credits.key_status()
    summary.update(
        finished_at=datetime.now(UTC).isoformat(),
        forecast=len(successes),
        failed=len(failures),
        errors=[f"{type(e).__name__}: {e}"[:300] for e in failures[:10]],
        spent_usd=credits.spent(before, after),
        remaining_usd=after.remaining_usd if after else summary["remaining_usd"],
        status="failed" if failures and not successes else "ok",
    )
    _write_summary(args.summary_file, summary)
    return 1 if failures and not successes else 0


if __name__ == "__main__":
    sys.exit(main())
