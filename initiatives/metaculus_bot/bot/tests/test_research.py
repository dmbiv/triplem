import pytest

from forecast_bot import research
from tests.helpers import binary


async def ok(q):
    return "found things"


async def empty(q):
    return "   "


async def broken(q):
    raise TimeoutError("slow")


async def test_gather_combines_sources_and_records_failures():
    out = await research.gather(binary(), {"asknews": ok, "web": broken})
    assert out.sources_used == ["asknews"]
    assert "News search (AskNews)" in out.text and "found things" in out.text
    assert out.errors and out.errors[0].startswith("web: TimeoutError")


async def test_gather_raises_when_every_source_fails():
    with pytest.raises(research.ResearchUnavailable):
        await research.gather(binary(), {"web": broken, "asknews": empty})


async def test_gather_with_no_sources_returns_placeholder():
    out = await research.gather(binary(), {})
    assert out.sources_used == [] and "No research sources" in out.text


async def test_asknews_as_of_requires_a_date():
    with pytest.raises(RuntimeError):
        await research.asknews_as_of(binary())
