"""ResearchEnsembleBot: the upstream Fall 2026 template with multi-source research, an ensemble of independent
forecasts aggregated by median, and per-type checks before anything is posted."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime

from forecasting_tools import (
    BinaryQuestion,
    ConditionalQuestion,
    DateQuestion,
    FallTemplateBot2026,
    GeneralLlm,
    MetaculusClient,
    MetaculusQuestion,
    MultipleChoiceQuestion,
    NumericQuestion,
)

from forecast_bot import checks, clock, prompts, research
from forecast_bot.metaculus import ReliableMetaculusClient
from forecast_bot.settings import Settings

logger = logging.getLogger(__name__)


def build_llms(s: Settings) -> dict[str, GeneralLlm]:
    def llm(model: str, effort: str | None) -> GeneralLlm:
        kwargs = {"model": model, "temperature": None, "timeout": s.llm_timeout_s, "allowed_tries": 3}
        if effort:
            kwargs["reasoning_effort"] = effort
        return GeneralLlm(**kwargs)

    research_model = s.research_model if s.research_model.endswith(":online") else s.research_model + ":online"
    return {
        "default": llm(s.forecast_model, s.forecast_effort),
        "researcher": llm(research_model, s.research_effort),
        "summarizer": llm(s.parser_model, s.parser_effort),
        "parser": llm(s.parser_model, s.parser_effort),
    }


def _key(question: MetaculusQuestion) -> str:
    return str(question.id_of_question or question.page_url or question.question_text)


class ResearchEnsembleBot(FallTemplateBot2026):
    def __init__(
        self,
        settings: Settings,
        *,
        publish: bool,
        as_of: Callable[[MetaculusQuestion], datetime] | None = None,
        sources: dict[str, research.Source] | None = None,
        metaculus_client: MetaculusClient | None = None,
        folder_to_save_reports_to: str | None = None,
        skip_previously_forecasted_questions: bool = True,
    ) -> None:
        super().__init__(
            research_reports_per_question=1,
            predictions_per_research_report=settings.samples,
            use_research_summary_to_forecast=False,
            publish_reports_to_metaculus=publish,
            folder_to_save_reports_to=folder_to_save_reports_to,
            skip_previously_forecasted_questions=skip_previously_forecasted_questions,
            llms=build_llms(settings),  # type: ignore[arg-type]
            enable_summarize_research=True,
            extra_metadata_in_explanation=False,
            required_successful_predictions=0.6,
            metaculus_client=metaculus_client or ReliableMetaculusClient(),
        )
        self.settings = settings
        self.as_of = as_of  # backtests only: the date each question is forecast "as of"
        self._sources = sources if sources is not None else self._default_sources()
        self._notes: dict[str, list[str]] = {}
        self._question_slots = asyncio.Semaphore(max(1, settings.parallel_questions))
        self._asknews_slot = asyncio.Semaphore(1)  # AskNews' free tier allows about one call per 10 s

    def _default_sources(self) -> dict[str, research.Source]:
        sources: dict[str, research.Source] = {}
        for name in self.settings.active_sources():
            if name == "asknews":
                sources["asknews"] = self._asknews_one_at_a_time
            elif name == "web":
                sources["web"] = research.web_research(self.get_llm("researcher", "llm").invoke)
        if "asknews" in self.settings.sources and "asknews" not in sources:
            logger.warning("AskNews is configured but has no credentials; researching with the other sources only")
        return sources

    async def _asknews_one_at_a_time(self, question: MetaculusQuestion) -> str:
        async with self._asknews_slot:
            return await research.asknews_latest(question)

    def _note(self, question: MetaculusQuestion, text: str) -> None:
        self._notes.setdefault(_key(question), []).append(text)

    ##################################### PIPELINE #####################################

    async def _run_individual_question(self, question: MetaculusQuestion):  # type: ignore[override]
        async with self._question_slots:
            if self.as_of is not None:
                clock.AS_OF.set(self.as_of(question))  # scoped to this question's task
            return await super()._run_individual_question(question)

    async def run_research(self, question: MetaculusQuestion) -> str:
        result = await research.gather(question, self._sources)
        for error in result.errors:
            self._note(question, f"Research source failed and was skipped: {error}")
        logger.info("research for %s used %s", question.page_url, result.sources_used)
        return result.text

    async def _aggregate_predictions(self, predictions: list, question: MetaculusQuestion):  # type: ignore[override]
        if self.publish_reports_to_metaculus:
            checks.check_question_open(question)
        if isinstance(question, ConditionalQuestion):
            return await super()._aggregate_predictions(predictions, question)
        if isinstance(question, BinaryQuestion):
            aggregate = checks.median_binary([float(p) for p in predictions])
        elif isinstance(question, MultipleChoiceQuestion):
            aggregate = checks.median_multiple_choice(predictions, question.options)
        else:
            aggregate = await super()._aggregate_predictions(predictions, question)  # median CDF
        checked = checks.check(aggregate, question, predictions, self.settings.binary_floor, self.settings.mc_floor)
        for note in checked.notes:
            self._note(question, note)
        return checked.prediction

    def _create_unified_explanation(
        self, question, research_prediction_collections, aggregated_prediction, final_cost, time_spent_in_minutes
    ) -> str:
        explanation = super()._create_unified_explanation(
            question, research_prediction_collections, aggregated_prediction, final_cost, time_spent_in_minutes
        )
        lines = [
            "# METHOD",
            f"Median of {self.settings.samples} independent forecasts by `{self.settings.forecast_model}`, "
            f"each given the same research brief ({', '.join(self._sources) or 'no sources'}).",
        ]
        notes = self._notes.pop(_key(question), [])
        if notes:
            lines.append("## Checks")
            lines.extend(f"- {n}" for n in notes)
        return explanation.replace("# RESEARCH", "\n".join(lines) + "\n\n# RESEARCH", 1)

    ##################################### PROMPTS #####################################

    async def _run_forecast_on_binary(self, question, research):  # type: ignore[override]
        prompt = prompts.binary_prompt(
            question, research, clock.today(), self._get_conditional_disclaimer_if_necessary(question)
        )
        return await self._binary_prompt_to_forecast(question, prompt)

    async def _run_forecast_on_multiple_choice(self, question, research):  # type: ignore[override]
        prompt = prompts.multiple_choice_prompt(
            question, research, clock.today(), self._get_conditional_disclaimer_if_necessary(question)
        )
        return await self._multiple_choice_prompt_to_forecast(question, prompt)

    async def _run_forecast_on_numeric(self, question: NumericQuestion, research):  # type: ignore[override]
        upper, lower = self._create_upper_and_lower_bound_messages(question)
        prompt = prompts.continuous_prompt(
            question,
            research,
            clock.today(),
            lower,
            upper,
            is_date=False,
            conditional_note=self._get_conditional_disclaimer_if_necessary(question),
        )
        return await self._numeric_prompt_to_forecast(question, prompt)

    async def _run_forecast_on_date(self, question: DateQuestion, research):  # type: ignore[override]
        upper, lower = self._create_upper_and_lower_bound_messages(question)
        prompt = prompts.continuous_prompt(
            question,
            research,
            clock.today(),
            lower,
            upper,
            is_date=True,
            conditional_note=self._get_conditional_disclaimer_if_necessary(question),
        )
        return await self._date_prompt_to_forecast(question, prompt)
