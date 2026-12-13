from datetime import UTC, datetime

import pytest
import requests

from forecast_bot import metaculus

NOW = datetime(2026, 12, 9, tzinfo=UTC)
TOURNAMENTS = [
    {
        "slug": "fall-futureeval-2026",
        "name": "Fall 2026 FutureEval Bot Tournament",
        "start_date": "2026-09-28T00:00:00Z",
        "close_date": "2027-03-05T00:00:00Z",
    },
    {
        "slug": "spring-futureeval-2027",
        "name": "Spring 2027 FutureEval Bot Tournament",
        "start_date": "2027-01-10T00:00:00Z",
        "close_date": "2027-06-01T00:00:00Z",
    },
    {
        "slug": "summer-futureeval-2026",
        "name": "Summer 2026 FutureEval Bot Tournament",
        "start_date": "2026-05-01T00:00:00Z",
        "close_date": "2026-09-01T00:00:00Z",
    },
    {
        "slug": "futureeval-humans",
        "name": "FutureEval Pro Forecasters",
        "start_date": "2026-09-28T00:00:00Z",
        "close_date": "2027-03-05T00:00:00Z",
    },
]


def test_active_bot_seasons_picks_only_live_bot_tournaments():
    assert metaculus.active_bot_seasons(TOURNAMENTS, NOW) == ["fall-futureeval-2026"]
    later = datetime(2027, 2, 1, tzinfo=UTC)
    assert metaculus.active_bot_seasons(TOURNAMENTS, later) == ["fall-futureeval-2026", "spring-futureeval-2027"]


def test_discover_falls_back_when_api_fails(monkeypatch):
    def boom(*a, **k):
        raise requests.ConnectionError("down")

    monkeypatch.setattr(metaculus.requests, "get", boom)
    assert metaculus.discover_tournaments(NOW) == metaculus.FALLBACK_TOURNAMENTS


def test_discover_always_includes_minibench(monkeypatch):
    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return TOURNAMENTS

    monkeypatch.setattr(metaculus.requests, "get", lambda *a, **k: Resp())
    assert metaculus.discover_tournaments(NOW) == ("fall-futureeval-2026", "minibench")


@pytest.mark.parametrize("target", ["minibench", "fall-futureeval-2026", 33121, "33121"])
def test_dry_run_refused_on_bot_tournaments(target):
    with pytest.raises(metaculus.UnsafeDryRunError):
        metaculus.assert_safe_dry_run([target], publish=False)
    metaculus.assert_safe_dry_run([target], publish=True)  # posting is fine


def test_dry_run_allowed_elsewhere():
    metaculus.assert_safe_dry_run(["bot-testing-area", 32977, "metaculus-cup"], publish=False)


def test_comment_posts_are_retried(monkeypatch):
    calls = []

    def flaky(self, post_id, comment_text, is_private=True, included_forecast=True):
        calls.append(post_id)
        if len(calls) < 3:
            raise requests.HTTPError("502")

    monkeypatch.setattr(metaculus.MetaculusClient, "post_question_comment", flaky)
    monkeypatch.setattr("time.sleep", lambda s: None)
    metaculus.ReliableMetaculusClient().post_question_comment(5, "hello")
    assert calls == [5, 5, 5]
