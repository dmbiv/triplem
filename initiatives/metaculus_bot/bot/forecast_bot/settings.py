"""Runtime settings, read from environment variables (a local .env works too).

Every knob has a default that matches how the bot runs in the tournament. LLM calls go through
OpenRouter (the route Metaculus uses for donated credits), so OPENROUTER_API_KEY is the only LLM key.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

DEFAULT_FORECAST_MODEL = "openrouter/anthropic/claude-opus-5.5"
DEFAULT_PARSER_MODEL = "openrouter/anthropic/claude-haiku-5.5"
EFFORTS = ("low", "medium", "high", "xhigh", "max")


def _env(name: str, default: str) -> str:
    value = os.getenv(name)
    return value.strip() if value and value.strip() else default


def _env_int(name: str, default: int) -> int:
    return int(_env(name, str(default)))


def _env_float(name: str, default: float) -> float:
    return float(_env(name, str(default)))


def _effort(name: str, default: str) -> str | None:
    """Reasoning effort for a model. 'none' (or 'off') sends no effort parameter at all."""
    value = _env(name, default).lower()
    if value in ("none", "off"):
        return None
    if value not in EFFORTS:
        raise ValueError(f"{name}={value!r}: expected one of {EFFORTS} or 'none'")
    return value


def _sources(name: str, default: str) -> tuple[str, ...]:
    raw = _env(name, default)
    items = tuple(s.strip().lower() for s in raw.split(",") if s.strip())
    unknown = set(items) - {"asknews", "web"}
    if unknown:
        raise ValueError(f"{name}: unknown research source(s) {sorted(unknown)}; use asknews and/or web")
    return items


def has_asknews_credentials() -> bool:
    return bool((os.getenv("ASKNEWS_CLIENT_ID") and os.getenv("ASKNEWS_SECRET")) or os.getenv("ASKNEWS_API_KEY"))


@dataclass(frozen=True)
class Settings:
    forecast_model: str = DEFAULT_FORECAST_MODEL
    forecast_effort: str | None = "high"
    research_model: str = DEFAULT_FORECAST_MODEL  # ':online' is appended for web research
    research_effort: str | None = "high"
    parser_model: str = DEFAULT_PARSER_MODEL
    parser_effort: str | None = "low"
    samples: int = 5  # independent forecasts per question; their median is posted
    parallel_questions: int = 4  # questions forecast at the same time
    sources: tuple[str, ...] = ("asknews", "web")
    llm_timeout_s: int = 300
    binary_floor: float = 0.01  # binary forecasts are kept inside [floor, 1 - floor]
    mc_floor: float = 0.01  # every multiple-choice option gets at least this much probability
    min_credit_usd: float = 2.0  # skip the run (exit code 3) when the OpenRouter key has less than this left
    tournaments: tuple[str, ...] = ()  # empty: auto-discover the live bot seasons plus MiniBench

    @classmethod
    def from_env(cls) -> Settings:
        forecast_model = _env("FORECAST_MODEL", DEFAULT_FORECAST_MODEL)
        return cls(
            forecast_model=forecast_model,
            forecast_effort=_effort("FORECAST_EFFORT", "high"),
            research_model=_env("RESEARCH_MODEL", forecast_model),
            research_effort=_effort("RESEARCH_EFFORT", "high"),
            parser_model=_env("PARSER_MODEL", DEFAULT_PARSER_MODEL),
            parser_effort=_effort("PARSER_EFFORT", "low"),
            samples=_env_int("FORECAST_SAMPLES", 5),
            parallel_questions=_env_int("PARALLEL_QUESTIONS", 4),
            sources=_sources("RESEARCH_SOURCES", "asknews,web"),
            llm_timeout_s=_env_int("LLM_TIMEOUT_S", 300),
            binary_floor=_env_float("BINARY_FLOOR", 0.01),
            mc_floor=_env_float("MC_FLOOR", 0.01),
            min_credit_usd=_env_float("MIN_CREDIT_USD", 2.0),
            tournaments=tuple(t.strip() for t in _env("TOURNAMENTS", "").split(",") if t.strip()),
        )

    def active_sources(self) -> tuple[str, ...]:
        """Configured sources that have what they need to run (AskNews needs its own credentials)."""
        return tuple(s for s in self.sources if s != "asknews" or has_asknews_credentials())
