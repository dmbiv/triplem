import pytest

from forecast_bot.settings import Settings


def test_defaults(monkeypatch):
    for k in ("FORECAST_MODEL", "FORECAST_EFFORT", "FORECAST_SAMPLES", "RESEARCH_SOURCES", "TOURNAMENTS"):
        monkeypatch.delenv(k, raising=False)
    s = Settings.from_env()
    assert s.forecast_model == "openrouter/anthropic/claude-opus-5.5"
    assert s.forecast_effort == "high" and s.parser_effort == "low"
    assert s.samples == 5
    assert s.sources == ("asknews", "web")


def test_env_overrides(monkeypatch):
    monkeypatch.setenv("FORECAST_EFFORT", "none")
    monkeypatch.setenv("FORECAST_SAMPLES", "3")
    monkeypatch.setenv("RESEARCH_SOURCES", "web")
    s = Settings.from_env()
    assert s.forecast_effort is None and s.samples == 3 and s.sources == ("web",)


def test_bad_values_fail_loudly(monkeypatch):
    monkeypatch.setenv("FORECAST_EFFORT", "extreme")
    with pytest.raises(ValueError):
        Settings.from_env()
    monkeypatch.setenv("FORECAST_EFFORT", "high")
    monkeypatch.setenv("RESEARCH_SOURCES", "asknews,google")
    with pytest.raises(ValueError):
        Settings.from_env()


def test_asknews_dropped_without_credentials(monkeypatch):
    assert Settings(sources=("asknews", "web")).active_sources() == ("web",)
    monkeypatch.setenv("ASKNEWS_API_KEY", "k")
    assert Settings(sources=("asknews", "web")).active_sources() == ("asknews", "web")
