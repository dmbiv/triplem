from datetime import UTC, datetime, timedelta

from forecasting_tools import BinaryQuestion, DateQuestion, MultipleChoiceQuestion, NumericQuestion

NOW = datetime(2026, 12, 9, 12, tzinfo=UTC)


def binary(**kw) -> BinaryQuestion:
    base = dict(
        question_text="Will X happen?",
        id_of_question=1,
        id_of_post=11,
        page_url="https://example/1",
        open_time=NOW - timedelta(hours=1),
        close_time=NOW + timedelta(hours=2),
        scheduled_resolution_time=NOW + timedelta(days=30),
        resolution_criteria="X happens.",
    )
    base.update(kw)
    return BinaryQuestion(**base)


def multiple_choice(**kw) -> MultipleChoiceQuestion:
    base = dict(
        question_text="Which?",
        id_of_question=2,
        id_of_post=12,
        options=["A", "B", "C"],
        close_time=NOW + timedelta(hours=2),
    )
    base.update(kw)
    return MultipleChoiceQuestion(**base)


def numeric(**kw) -> NumericQuestion:
    base = dict(
        question_text="How many?",
        id_of_question=3,
        id_of_post=13,
        upper_bound=100.0,
        lower_bound=0.0,
        open_upper_bound=True,
        open_lower_bound=False,
        close_time=NOW + timedelta(hours=2),
    )
    base.update(kw)
    return NumericQuestion(**base)


def date_q(**kw) -> DateQuestion:
    base = dict(
        question_text="When?",
        id_of_question=4,
        id_of_post=14,
        upper_bound=datetime(2028, 1, 1, tzinfo=UTC),
        lower_bound=datetime(2026, 1, 1, tzinfo=UTC),
        open_upper_bound=True,
        open_lower_bound=True,
        close_time=NOW + timedelta(hours=2),
    )
    base.update(kw)
    return DateQuestion(**base)
