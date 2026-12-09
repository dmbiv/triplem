"""Prompts for research and for each question type.

Compared with the upstream template, the forecasting prompts give the model the question's timeline (open, close
and scheduled resolution dates), ask it to read the resolution criteria literally before reasoning, start from a
reference class, and remind it how log scoring punishes overconfidence. Final-answer formats are unchanged, so
the upstream parsers still apply.
"""

from __future__ import annotations

from datetime import datetime

from forecasting_tools import MetaculusQuestion, MultipleChoiceQuestion, clean_indents


def _date(value: datetime | None) -> str:
    return value.strftime("%Y-%m-%d") if value else "not stated"


def timeline(question: MetaculusQuestion, today: datetime) -> str:
    return clean_indents(
        f"""
        Today: {today.strftime("%Y-%m-%d")}
        Question opened: {_date(question.open_time)}
        Forecasting closes: {_date(question.close_time)}
        Scheduled resolution: {_date(question.scheduled_resolution_time)}
        """
    )


def _question_block(question: MetaculusQuestion) -> str:
    return clean_indents(
        f"""
        Question: {question.question_text}

        Background:
        {question.background_info or "None given."}

        Resolution criteria (these decide the outcome; they have not been met as of the question's opening):
        {question.resolution_criteria or "None given."}

        Fine print:
        {question.fine_print or "None given."}
        """
    )


def research_prompt(question: MetaculusQuestion, today: datetime) -> str:
    options = ""
    if isinstance(question, MultipleChoiceQuestion):
        options = f"\nOptions: {question.options}\n"
    return clean_indents(
        f"""
        You are the research assistant to a professional forecaster. Search the web and write a concise, factual
        brief for the question below. Do not forecast.

        {_question_block(question)}
        {options}
        {timeline(question, today)}

        Cover, with publication dates and source links for each fact:
        1. Current status: where things stand today relative to the exact resolution criteria, and whether the
           criteria could already be met or already be impossible.
        2. Scheduled events before the resolution date that could decide the outcome (votes, releases, deadlines,
           data publications), with their dates.
        3. Base rates: how often comparable events have happened, and recent values or trends for any quantity
           the question asks about.
        4. Forecasts from prediction markets (e.g. Polymarket, Kalshi), expert surveys or official projections,
           if any exist.
        5. Ambiguities in how the question could resolve (definitions, data sources, edge cases).

        Prefer primary and recent sources. Say plainly when you could not find something; never guess a fact.
        """
    )


def _method(final_answer: str, extra: str = "") -> str:
    return clean_indents(
        f"""
        Work through these steps before answering:
        (a) Restate exactly what must happen for each outcome under the resolution criteria and fine print,
            including the data source and any edge cases.
        (b) The time left until the outcome is known, and the status quo outcome if nothing changes.
        (c) A reference class and its base rate (or the recent trend, for a quantity).
        (d) The evidence from the research that should move you from that starting point, in order of strength,
            noting how recent each piece is.
        (e) The strongest case for the outcomes you consider less likely.
        {extra}
        You are scored with a log scoring rule: confident forecasts that turn out wrong are punished heavily, so
        stay away from the extremes unless the evidence leaves very little doubt. The world usually changes
        slowly, so give the status quo real weight. Even if the evidence suggests the outcome is already
        effectively decided, do not declare the question resolved: give your probability for how it will
        officially resolve.

        {final_answer}
        """
    )


def binary_prompt(question: MetaculusQuestion, research: str, today: datetime, conditional_note: str = "") -> str:
    return clean_indents(
        f"""
        You are a professional forecaster.

        {_question_block(question)}

        {timeline(question, today)}

        Research brief:
        {research}

        {conditional_note}
        {_method('The last thing you write is your final answer as: "Probability: ZZ%", 0-100')}
        """
    )


def multiple_choice_prompt(
    question: MultipleChoiceQuestion, research: str, today: datetime, conditional_note: str = ""
) -> str:
    final = clean_indents(
        f"""
        Leave some probability on every option to account for surprises.
        The last thing you write is your final probabilities for the N options in this order {question.options} as:
        Option_A: Probability_A
        Option_B: Probability_B
        ...
        Option_N: Probability_N
        """
    )
    return clean_indents(
        f"""
        You are a professional forecaster.

        {_question_block(question)}

        Options: {question.options}

        {timeline(question, today)}

        Research brief:
        {research}

        {conditional_note}
        {_method(final)}
        """
    )


NUMERIC_FINAL = """
Formatting instructions:
- Use the units requested and never scientific notation.
- Percentiles must increase: the value for percentile 10 is the smallest, percentile 90 the largest.

The last thing you write is your final answer as:
"
Percentile 10: XX (lowest number value)
Percentile 20: XX
Percentile 40: XX
Percentile 60: XX
Percentile 80: XX
Percentile 90: XX (highest number value)
"
"""

DATE_FINAL = """
Formatting instructions:
- Write dates as YYYY-MM-DD. If hours matter, use YYYY-MM-DDTHH:MM:SSZ in UTC. No other format.
- Dates must be in chronological order, the earliest at percentile 10.

The last thing you write is your final answer as:
"
Percentile 10: YYYY-MM-DD (oldest date)
Percentile 20: YYYY-MM-DD
Percentile 40: YYYY-MM-DD
Percentile 60: YYYY-MM-DD
Percentile 80: YYYY-MM-DD
Percentile 90: YYYY-MM-DD (newest date)
"
"""


def continuous_prompt(
    question: MetaculusQuestion,
    research: str,
    today: datetime,
    lower_bound_message: str,
    upper_bound_message: str,
    *,
    is_date: bool,
    conditional_note: str = "",
) -> str:
    units = ""
    if not is_date:
        units = f"Units for the answer: {question.unit_of_measure or 'not stated (infer them from the question)'}"
    extra = (
        "(f) The expectations of experts and markets, and the outcome if the current trend continues.\n"
        "(g) Scenarios that would put the outcome below your 10th or above your 90th percentile. "
        "Set wide 10/90 bounds: unknown unknowns are common."
    )
    return clean_indents(
        f"""
        You are a professional forecaster.

        {_question_block(question)}

        {units}

        {timeline(question, today)}

        {lower_bound_message}
        {upper_bound_message}

        Research brief:
        {research}

        {conditional_note}
        {_method(DATE_FINAL if is_date else NUMERIC_FINAL, extra)}
        """
    )
