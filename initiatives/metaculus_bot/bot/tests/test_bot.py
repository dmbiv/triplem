"""End-to-end pipeline tests with every LLM, search and Metaculus call replaced by fakes."""

from datetime import UTC, datetime, timedelta

import pytest
from forecasting_tools import GeneralLlm, Percentile, PredictedOption, PredictedOptionList
from forecasting_tools.data_models.binary_report import BinaryPrediction
from forecasting_tools.forecast_bots.official_bots import template_bot_2026_fall as tmpl

from forecast_bot.bot import ResearchEnsembleBot
from forecast_bot.settings import Settings
from tests.helpers import binary, multiple_choice, numeric


class FakeClient:
    def __init__(self):
        self.posts = []

    def post_binary_question_prediction(self, qid, p):
        self.posts.append(("binary", qid, p))

    def post_multiple_choice_question_prediction(self, qid, probs):
        self.posts.append(("mc", qid, probs))

    def post_numeric_question_prediction(self, qid, cdf):
        self.posts.append(("numeric", qid, cdf))

    def post_question_comment(self, post_id, text):
        self.posts.append(("comment", post_id, text))


@pytest.fixture
def prompts_seen(monkeypatch):
    seen = []

    async def fake_invoke(self, prompt):
        seen.append(prompt)
        return "Reasoning... final answer below."

    monkeypatch.setattr(GeneralLlm, "invoke", fake_invoke)
    return seen


def parsed(monkeypatch, values):
    it = iter(values)

    async def fake_structure_output(*args, **kwargs):
        return next(it)

    monkeypatch.setattr(tmpl, "structure_output", fake_structure_output)


async def stub_source(q):
    return "Stub research."


def open_soon(**kw):
    return dict(close_time=datetime.now(UTC) + timedelta(hours=2), **kw)


def make_bot(client, **kw):
    return ResearchEnsembleBot(
        Settings(samples=5), publish=True, sources={"stub": stub_source}, metaculus_client=client, **kw
    )


async def test_binary_posts_median_with_comment(monkeypatch, prompts_seen):
    parsed(monkeypatch, [BinaryPrediction(prediction_in_decimal=p) for p in (0.2, 0.3, 0.4, 0.5, 0.9)])
    client = FakeClient()
    report = await make_bot(client).forecast_question(binary(**open_soon()))
    assert report.prediction == pytest.approx(0.4)
    kinds = [p[0] for p in client.posts]
    assert kinds == ["binary", "comment"]
    comment = client.posts[1][2]
    assert "# METHOD" in comment and "disagreed" in comment and "Stub research." in comment
    forecast_prompts = [p for p in prompts_seen if "professional forecaster" in p]
    assert len(forecast_prompts) == 5 and "Resolution criteria" in forecast_prompts[0]


async def test_multiple_choice_median_posted(monkeypatch, prompts_seen):
    def pol(a, b, c):
        return PredictedOptionList(
            predicted_options=[
                PredictedOption(option_name=n, probability=p) for n, p in zip("ABC", (a, b, c), strict=True)
            ]
        )

    parsed(
        monkeypatch,
        [pol(0.6, 0.3, 0.1), pol(0.5, 0.4, 0.1), pol(0.7, 0.2, 0.1), pol(0.6, 0.3, 0.1), pol(0.6, 0.3, 0.1)],
    )
    client = FakeClient()
    await make_bot(client).forecast_question(multiple_choice(**open_soon()))
    kind, _, probs = client.posts[0]
    assert kind == "mc" and probs == pytest.approx({"A": 0.6, "B": 0.3, "C": 0.1})


async def test_numeric_posts_valid_cdf(monkeypatch, prompts_seen):
    pts = [(0.1, 10), (0.2, 20), (0.4, 35), (0.6, 50), (0.8, 70), (0.9, 85)]
    parsed(monkeypatch, [[Percentile(percentile=p, value=v + i) for p, v in pts] for i in range(5)])
    client = FakeClient()
    await make_bot(client).forecast_question(numeric(**open_soon()))
    kind, _, cdf = client.posts[0]
    assert kind == "numeric" and len(cdf) == 201 and cdf[0] == 0
    assert all(b >= a for a, b in zip(cdf, cdf[1:], strict=False))


async def test_closed_question_is_never_posted(monkeypatch, prompts_seen):
    parsed(monkeypatch, [BinaryPrediction(prediction_in_decimal=0.5)] * 5)
    client = FakeClient()
    closed = binary(close_time=datetime.now(UTC) - timedelta(minutes=5))
    result = await make_bot(client).forecast_question(closed, return_exceptions=True)
    assert isinstance(result, BaseException) and client.posts == []


async def test_as_of_pins_the_date_in_prompts(monkeypatch, prompts_seen):
    parsed(monkeypatch, [BinaryPrediction(prediction_in_decimal=0.5)] * 5)
    bot = ResearchEnsembleBot(
        Settings(samples=5),
        publish=False,
        sources={"stub": stub_source},
        metaculus_client=FakeClient(),
        as_of=lambda q: datetime(2026, 8, 1, tzinfo=UTC),
        skip_previously_forecasted_questions=False,
    )
    await bot.forecast_question(binary(close_time=None))
    forecast_prompts = [p for p in prompts_seen if "professional forecaster" in p]
    assert forecast_prompts and all("Today: 2026-08-01" in p for p in forecast_prompts)
