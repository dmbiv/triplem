"""Metaculus access: which tournaments to forecast on, safe-run guards, and a client that retries comments.

Tournament rules this module enforces:
- Bots must leave a comment with every forecast. The upstream client retries forecast posts but not
  comment posts, so a transient error after the forecast would leave a forecast without its comment
  (and the next run skips the question as already forecasted). ReliableMetaculusClient retries comments.
- A bot maker may not preview the bot's forecasts on open tournament questions. Dry runs (no publishing)
  are therefore refused on bot-tournament targets; test on the bot testing area or main-site questions.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

import requests
from forecasting_tools import MetaculusClient
from forecasting_tools.util.misc import retry_with_exponential_backoff

logger = logging.getLogger(__name__)

API = "https://www.metaculus.com/api"
MINIBENCH = "minibench"
TEST_AREA = "bot-testing-area"
# Fallback when tournament discovery fails: the season live as of December 2026, plus MiniBench.
FALLBACK_TOURNAMENTS = ("fall-futureeval-2026", MINIBENCH)


class UnsafeDryRunError(RuntimeError):
    pass


class ReliableMetaculusClient(MetaculusClient):
    """MetaculusClient whose comment posts are retried like its forecast posts."""

    @retry_with_exponential_backoff(max_retries=5)
    def post_question_comment(
        self, post_id: int, comment_text: str, is_private: bool = True, included_forecast: bool = True
    ) -> None:
        super().post_question_comment(post_id, comment_text, is_private=is_private, included_forecast=included_forecast)


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def is_bot_season(tournament: dict[str, Any]) -> bool:
    slug = (tournament.get("slug") or "").lower()
    name = (tournament.get("name") or "").lower()
    return "futureeval" in slug and "bot tournament" in name


def active_bot_seasons(tournaments: list[dict[str, Any]], now: datetime | None = None) -> list[str]:
    """Slugs of FutureEval bot seasons that have started and not yet closed."""
    now = now or datetime.now(UTC)
    out = []
    for t in tournaments:
        if not is_bot_season(t):
            continue
        start, close = _parse_dt(t.get("start_date")), _parse_dt(t.get("close_date"))
        if start and start <= now and (close is None or now < close):
            out.append(t["slug"])
    return sorted(out)


def discover_tournaments(now: datetime | None = None, timeout: float = 30) -> tuple[str, ...]:
    """Active FutureEval bot seasons plus MiniBench, from the public tournaments list.

    A new season (January, May, September) is picked up without a code change. Falls back to
    FALLBACK_TOURNAMENTS if the list cannot be read.
    """
    try:
        resp = requests.get(f"{API}/projects/tournaments/", timeout=timeout)
        resp.raise_for_status()
        seasons = active_bot_seasons(resp.json(), now)
    except (requests.RequestException, ValueError) as exc:
        logger.warning("tournament discovery failed (%s); using %s", exc, FALLBACK_TOURNAMENTS)
        return FALLBACK_TOURNAMENTS
    if not seasons:
        logger.warning("no active FutureEval bot season found; forecasting on MiniBench only")
    return (*seasons, MINIBENCH)


def is_bot_tournament(target: str | int) -> bool:
    """True for scored bot-only tournaments (where previewing forecasts breaks the rules)."""
    t = str(target).lower()
    return t == MINIBENCH or "futureeval" in t or "aib" in t or t in {"33121", "33022", "32916", "32813"}


def assert_safe_dry_run(targets: list[str | int], publish: bool) -> None:
    """Refuse to produce unpublished forecasts on bot-tournament questions."""
    if publish:
        return
    bad = [t for t in targets if is_bot_tournament(t)]
    if bad:
        raise UnsafeDryRunError(
            f"Dry run refused on bot-tournament target(s) {bad}: the rules forbid previewing the bot's "
            f"forecasts on open tournament questions. Use --mode test_questions or --mode metaculus_cup."
        )
