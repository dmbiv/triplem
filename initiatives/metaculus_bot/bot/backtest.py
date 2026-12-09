"""Backtest: this bot against the unmodified upstream template, on the same questions, same models.

Two sources of questions:
- community (default): open main-site binary questions with a visible community prediction (CP). Each bot is
  scored by its expected baseline score if the CP were the true probability, the same proxy forecasting-tools'
  Benchmarker uses. Works with any Metaculus bot account.
- resolved: main-site questions that opened after the model's training cutoff and have since resolved. Each bot
  forecasts "as of" the question's open date with news from before that date only, and is scored against the
  real outcome. The API shows resolutions only to accounts with benchmarking access, so unscorable questions
  are counted and reported.

Bot-tournament questions are always excluded: forecasting them without posting would break the rules.
Both bots spend OpenRouter credit (about 2 x questions x samples Opus calls), so a run needs --yes.

    python backtest.py --source community --questions 30 --yes
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv

logger = logging.getLogger("forecast_bot.backtest")

EST_USD_PER_QUESTION_PER_BOT = 0.8  # rough: one research call plus five high-effort forecasts


def _template_baseline_class():
    from forecasting_tools import FallTemplateBot2026

    from forecast_bot import clock, research

    class TemplateBaseline(FallTemplateBot2026):
        """The upstream template, given the same forecasting model; only the date and news are pinned in
        resolved mode so it sees exactly what this bot sees."""

        def __init__(self, llms, samples, as_of=None, sources=None):
            super().__init__(
                research_reports_per_question=1,
                predictions_per_research_report=samples,
                publish_reports_to_metaculus=False,
                skip_previously_forecasted_questions=False,
                llms=llms,
            )
            self.as_of = as_of
            self._sources = sources

        async def _run_individual_question(self, question):  # type: ignore[override]
            if self.as_of is not None:
                clock.AS_OF.set(self.as_of(question))
            return await super()._run_individual_question(question)

        async def run_research(self, question):  # type: ignore[override]
            if self._sources is None:
                return await super().run_research(question)
            async with self._concurrency_limiter:
                return (await research.gather(question, self._sources)).text

    return TemplateBaseline


@contextmanager
def _frozen_template_clock():
    """The template writes datetime.now() into its prompts; point it at clock.AS_OF for the run."""
    from forecasting_tools.forecast_bots.official_bots import template_bot_2026_fall as tmpl

    from forecast_bot.clock import FrozenDatetime

    original = tmpl.datetime
    tmpl.datetime = FrozenDatetime
    try:
        yield
    finally:
        tmpl.datetime = original


def _fetch(source: str, n: int, opened_after: datetime) -> list:
    from forecasting_tools import ApiFilter, MetaculusClient

    from forecast_bot.metaculus import is_bot_tournament

    client = MetaculusClient()
    if source == "community":
        questions = client.get_benchmark_questions(n, error_if_question_target_missed=False)
    else:
        api_filter = ApiFilter(
            allowed_statuses=["resolved"],
            allowed_types=["binary", "multiple_choice", "numeric", "date", "discrete"],
            open_time_gt=opened_after,
            includes_bots_in_aggregates=False,
            group_question_mode="exclude",
        )
        questions = asyncio.run(
            client.get_questions_matching_filter(
                api_filter, num_questions=n, randomly_sample=True, error_if_question_target_missed=False
            )
        )
    safe = [q for q in questions if not any(is_bot_tournament(t) for t in q.tournament_slugs)]
    if len(safe) != len(questions):
        logger.warning("dropped %d bot-tournament question(s)", len(questions) - len(safe))
    return safe


def _score(report, question, source: str) -> float | None:
    from forecast_bot import scoring

    if source == "community":
        cp = getattr(question, "community_prediction_at_access_time", None)
        return None if cp is None else scoring.binary_expected_baseline(float(report.prediction), cp)
    return scoring.baseline_score(report.prediction, question)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", choices=["community", "resolved"], default="community")
    parser.add_argument("--questions", type=int, default=30)
    parser.add_argument(
        "--opened-after",
        default="2026-07-01",
        help="resolved mode: only questions opened after this date (set it past the model's cutoff)",
    )
    parser.add_argument("--out", default="backtests/results")
    parser.add_argument("--yes", action="store_true", help="confirm the OpenRouter spend")
    args = parser.parse_args(argv)

    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("LiteLLM", "litellm", "httpx"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    os.environ.pop("ANTHROPIC_API_KEY", None)

    from forecast_bot import credits, research, scoring
    from forecast_bot.bot import ResearchEnsembleBot, build_llms
    from forecast_bot.settings import Settings, has_asknews_credentials

    settings = Settings.from_env()
    estimate = 2 * args.questions * EST_USD_PER_QUESTION_PER_BOT * settings.samples / 5
    if not args.yes:
        print(f"This backtest would cost roughly ${estimate:.0f} of OpenRouter credit. Re-run with --yes.")
        return 2

    opened_after = datetime.fromisoformat(args.opened_after).replace(tzinfo=UTC)
    questions = _fetch(args.source, args.questions, opened_after)
    logger.info("backtesting on %d %s question(s)", len(questions), args.source)
    if not questions:
        return 1

    as_of = sources = None
    if args.source == "resolved":
        as_of = lambda q: q.open_time or q.published_time  # noqa: E731
        sources = {"asknews_as_of": research.asknews_as_of} if has_asknews_credentials() else {}
        if not sources:
            logger.warning("no AskNews credentials: resolved-mode backtest runs without research for both bots")

    before = credits.key_status()
    ours = ResearchEnsembleBot(
        settings, publish=False, as_of=as_of, sources=sources, skip_previously_forecasted_questions=False
    )
    llms = build_llms(settings)
    template_llms = {
        "default": llms["default"],
        "parser": llms["parser"],
        "summarizer": llms["summarizer"],
        "researcher": "asknews/news-summaries" if has_asknews_credentials() else llms["researcher"],
    }
    template = _template_baseline_class()(template_llms, settings.samples, as_of=as_of, sources=sources)

    with _frozen_template_clock():
        ours_reports = asyncio.run(ours.forecast_questions(questions, return_exceptions=True))
        template_reports = asyncio.run(template.forecast_questions(questions, return_exceptions=True))

    rows, a, b = [], [], []
    for q, ro, rt in zip(questions, ours_reports, template_reports, strict=True):
        so = None if isinstance(ro, BaseException) else _score(ro, q, args.source)
        st = None if isinstance(rt, BaseException) else _score(rt, q, args.source)
        rows.append(
            {
                "url": q.page_url,
                "type": q.question_type,
                "ours": so,
                "template": st,
                "ours_error": str(ro)[:200] if isinstance(ro, BaseException) else None,
                "template_error": str(rt)[:200] if isinstance(rt, BaseException) else None,
            }
        )
        if so is not None and st is not None:
            a.append(so)
            b.append(st)

    result = {
        "source": args.source,
        "ran_at": datetime.now(UTC).isoformat(),
        "forecast_model": settings.forecast_model,
        "samples": settings.samples,
        "questions": len(questions),
        "paired": len(a),
        "ours_failed": sum(isinstance(r, BaseException) for r in ours_reports),
        "template_failed": sum(isinstance(r, BaseException) for r in template_reports),
        "spent_usd": credits.spent(before, credits.key_status()),
        "rows": rows,
    }
    if a:
        c = scoring.compare(a, b)
        result["comparison"] = {
            "mean_ours": c.mean_a,
            "mean_template": c.mean_b,
            "mean_diff": c.mean_diff,
            "ci95": [c.ci_low, c.ci_high],
            "wins": c.wins,
            "beats_template": c.a_beats_b,
        }
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = out / f"{stamp}-{args.source}.json"
    path.write_text(json.dumps(result, indent=2, default=str) + "\n")

    if a:
        cmp = result["comparison"]
        verdict = "beats" if cmp["beats_template"] else "does not clearly beat"
        print(
            f"{len(a)} paired questions: ours {cmp['mean_ours']:.1f} vs template {cmp['mean_template']:.1f} "
            f"(diff {cmp['mean_diff']:+.1f}, 95% CI {cmp['ci95'][0]:+.1f} to {cmp['ci95'][1]:+.1f}, "
            f"wins {cmp['wins']}/{len(a)}): this bot {verdict} the template."
        )
    else:
        print("No question could be scored for both bots (see the JSON for errors).")
    print(f"Results: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
