"""Multi-source research: AskNews news search plus a search-enabled LLM, gathered concurrently.

Each source is optional and fails independently. If sources are configured and every one of them fails,
ResearchUnavailable is raised, so the question is retried on the next scheduled run (questions stay open
for about three hours) instead of being forecast blind.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import timedelta

from forecasting_tools import MetaculusQuestion

from forecast_bot import clock, prompts

logger = logging.getLogger(__name__)

ASKNEWS_LOOKBACK = timedelta(days=180)


class ResearchUnavailable(RuntimeError):
    pass


@dataclass
class Research:
    text: str
    sources_used: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


Source = Callable[[MetaculusQuestion], Awaitable[str]]


async def asknews_latest(question: MetaculusQuestion) -> str:
    """Latest (48 h) and recent news for the question, via forecasting-tools' AskNewsSearcher (2 calls)."""
    from forecasting_tools import AskNewsSearcher

    return await AskNewsSearcher().get_formatted_news_async(question.question_text)


async def asknews_as_of(question: MetaculusQuestion) -> str:
    """News published before clock.AS_OF only (backtests), so the outcome cannot leak into the research."""
    from asknews_sdk import AsyncAskNewsSDK
    from forecasting_tools import AskNewsSearcher

    as_of = clock.AS_OF.get()
    if as_of is None:
        raise RuntimeError("asknews_as_of needs clock.AS_OF to be set")
    searcher = AskNewsSearcher()  # reads and validates credentials from the environment
    async with AsyncAskNewsSDK(
        client_id=searcher.client_id, client_secret=searcher.client_secret, api_key=searcher.api_key, scopes={"news"}
    ) as ask:
        resp = await ask.news.search_news(
            query=question.question_text,
            n_articles=10,
            return_type="both",
            historical=True,
            start_timestamp=int((as_of - ASKNEWS_LOOKBACK).timestamp()),
            end_timestamp=int(as_of.timestamp()),
        )
    articles = [a for a in resp.as_dicts if a.pub_date.timestamp() <= as_of.timestamp()]
    if not articles:
        return "No articles were found."
    return "Here are the relevant news articles:\n\n" + searcher._format_articles(articles)


def web_research(invoke: Callable[[str], Awaitable[str]]) -> Source:
    """A search-enabled LLM (OpenRouter ':online', the provider's native search) writes a research brief."""

    async def search(question: MetaculusQuestion) -> str:
        return await invoke(prompts.research_prompt(question, clock.today()))

    return search


async def gather(question: MetaculusQuestion, sources: dict[str, Source]) -> Research:
    """Run every source concurrently and assemble one markdown report, one section per source."""
    if not sources:
        logger.warning("no research sources configured; forecasting from model knowledge only")
        return Research(text="No research sources were configured for this run.")

    names = list(sources)
    results = await asyncio.gather(*(sources[n](question) for n in names), return_exceptions=True)
    sections, used, errors = [], [], []
    for name, result in zip(names, results, strict=True):
        if isinstance(result, BaseException):
            errors.append(f"{name}: {type(result).__name__}: {result}"[:500])
            logger.warning("research source %s failed for %s: %s", name, question.page_url, result)
            continue
        text = (result or "").strip()
        if not text:
            errors.append(f"{name}: empty result")
            continue
        used.append(name)
        sections.append(f"## {SECTION_TITLES.get(name, name)}\n{text}")
    if not used:
        raise ResearchUnavailable(f"all research sources failed: {errors}")
    return Research(text="\n\n".join(sections), sources_used=used, errors=errors)


SECTION_TITLES = {
    "asknews": "News search (AskNews)",
    "asknews_as_of": "News search (AskNews, before the question opened)",
    "web": "Web research (search-enabled model)",
}
