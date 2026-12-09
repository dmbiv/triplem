"""Checks run on every aggregated forecast before it is posted, one set per question type.

Each check either fixes the forecast and records a note (which is added to the posted comment), or raises
ForecastRejected so nothing is posted and the question is retried on the next run.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from datetime import UTC, datetime

from forecasting_tools import (
    BinaryQuestion,
    DateQuestion,
    MetaculusQuestion,
    MultipleChoiceQuestion,
    NumericDistribution,
    NumericQuestion,
    PredictedOption,
    PredictedOptionList,
)

# Metaculus rejects binary forecasts outside [0.001, 0.999] and multiple-choice options below 0.001.
METACULUS_MIN_P = 0.001
DISAGREEMENT_SPREAD = 0.30  # binary samples spanning more than this get a note in the comment


class ForecastRejected(ValueError):
    pass


@dataclass
class Checked:
    prediction: object
    notes: list[str] = field(default_factory=list)


def check_question_open(question: MetaculusQuestion, now: datetime | None = None) -> None:
    now = now or datetime.now(UTC)
    close = question.close_time
    if close is not None:
        if close.tzinfo is None:
            close = close.replace(tzinfo=UTC)
        if close <= now:
            raise ForecastRejected(f"question closed at {close.isoformat()}; not posting")


def median_binary(samples: list[float]) -> float:
    if not samples:
        raise ForecastRejected("no binary samples to aggregate")
    for p in samples:
        if not 0 <= p <= 1 or math.isnan(p):
            raise ForecastRejected(f"binary sample out of range: {p}")
    return float(statistics.median(samples))


def check_binary(p: float, samples: list[float], floor: float) -> Checked:
    if math.isnan(p) or not 0 <= p <= 1:
        raise ForecastRejected(f"binary forecast out of range: {p}")
    floor = max(floor, METACULUS_MIN_P)
    notes = []
    clamped = min(max(p, floor), 1 - floor)
    if clamped != p:
        notes.append(f"Median {p:.3f} was clamped to {clamped:.3f} (forecasts stay inside [{floor}, {1 - floor}]).")
    if samples and max(samples) - min(samples) > DISAGREEMENT_SPREAD:
        spread = ", ".join(f"{s:.0%}" for s in sorted(samples))
        notes.append(f"The {len(samples)} forecasts disagreed widely ({spread}); the median is posted.")
    return Checked(clamped, notes)


def median_multiple_choice(samples: list[PredictedOptionList], options: list[str]) -> PredictedOptionList:
    """Per-option median across samples, renormalised to sum to 1."""
    if not samples:
        raise ForecastRejected("no multiple-choice samples to aggregate")
    for sample in samples:
        names = [o.option_name for o in sample.predicted_options]
        if sorted(names) != sorted(options):
            raise ForecastRejected(f"sample options {names} do not match question options {options}")
    medians = {
        name: statistics.median(
            next(o.probability for o in s.predicted_options if o.option_name == name) for s in samples
        )
        for name in options
    }
    total = sum(medians.values())
    if total <= 0:
        raise ForecastRejected("multiple-choice medians sum to zero")
    return PredictedOptionList(
        predicted_options=[PredictedOption(option_name=n, probability=medians[n] / total) for n in options]
    )


def check_multiple_choice(prediction: PredictedOptionList, options: list[str], floor: float) -> Checked:
    probs = {o.option_name: o.probability for o in prediction.predicted_options}
    if sorted(probs) != sorted(options):
        raise ForecastRejected(f"forecast options {sorted(probs)} do not match question options {sorted(options)}")
    if any(math.isnan(p) or p < 0 for p in probs.values()):
        raise ForecastRejected(f"invalid option probabilities: {probs}")
    floor = max(floor, METACULUS_MIN_P)
    if floor * len(options) >= 1:
        raise ForecastRejected(f"floor {floor} is too high for {len(options)} options")
    notes = []
    total = sum(probs.values())
    if total <= 0:
        raise ForecastRejected("option probabilities sum to zero")
    if abs(total - 1) > 0.01:
        notes.append(f"Option probabilities summed to {total:.3f} and were renormalised.")
    probs = {k: v / total for k, v in probs.items()}
    low = [k for k, v in probs.items() if v < floor]
    if low:
        # Raise low options to the floor and take the difference proportionally from the rest.
        free = 1 - floor * len(low)
        rest = sum(v for k, v in probs.items() if k not in low)
        probs = {k: floor if k in low else v * free / rest for k, v in probs.items()}
        notes.append(f"Options {low} were raised to the {floor:.0%} floor.")
    final = PredictedOptionList(
        predicted_options=[PredictedOption(option_name=n, probability=probs[n]) for n in options]
    )
    return Checked(final, notes)


def check_continuous(prediction: NumericDistribution, question: NumericQuestion | DateQuestion) -> Checked:
    """The CDF Metaculus receives is built and validated here, so a bad distribution is never posted."""
    try:
        cdf = prediction.get_cdf()
    except ValueError as e:
        raise ForecastRejected(f"distribution failed validation: {e}") from e
    probs = [p.percentile for p in cdf]
    if any(b < a for a, b in zip(probs, probs[1:], strict=False)):
        raise ForecastRejected("CDF is not monotone")
    notes = []
    if not question.open_lower_bound and probs[0] > 1e-9:
        raise ForecastRejected("closed lower bound but CDF puts mass below it")
    if not question.open_upper_bound and probs[-1] < 1 - 1e-9:
        raise ForecastRejected("closed upper bound but CDF puts mass above it")
    if question.open_lower_bound and probs[0] > 0.5:
        notes.append(f"Over half the probability ({probs[0]:.0%}) is below the question's range.")
    if question.open_upper_bound and 1 - probs[-1] > 0.5:
        notes.append(f"Over half the probability ({1 - probs[-1]:.0%}) is above the question's range.")
    return Checked(prediction, notes)


def check(
    prediction: object, question: MetaculusQuestion, samples: list, binary_floor: float, mc_floor: float
) -> Checked:
    if isinstance(question, BinaryQuestion):
        return check_binary(float(prediction), [float(s) for s in samples], binary_floor)
    if isinstance(question, MultipleChoiceQuestion):
        return check_multiple_choice(prediction, question.options, mc_floor)  # type: ignore[arg-type]
    if isinstance(question, NumericQuestion | DateQuestion):
        return check_continuous(prediction, question)  # type: ignore[arg-type]
    return Checked(prediction)
