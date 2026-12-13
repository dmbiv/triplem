"""Scores for backtests, on the Metaculus baseline-score scale (0 = uniform guess, higher is better).

Binary and multiple choice match Metaculus' baseline score. Numeric and date use the same log-of-density idea
on the 201-point CDF the bot would post, which approximates (but is not identical to) the official formula.
"""

from __future__ import annotations

import math
import random
import statistics
from dataclasses import dataclass
from datetime import datetime

from forecasting_tools import (
    BinaryQuestion,
    DateQuestion,
    MetaculusQuestion,
    MultipleChoiceQuestion,
    NumericDistribution,
    NumericQuestion,
    PredictedOptionList,
)

UNSCORABLE = {"annulled", "ambiguous", "", None}


def binary_baseline(p: float, outcome: bool) -> float:
    q = p if outcome else 1 - p
    return 100 * (math.log2(q) + 1)


def binary_expected_baseline(p: float, community: float) -> float:
    """Expected binary baseline score if the community prediction is the true probability."""
    return community * binary_baseline(p, True) + (1 - community) * binary_baseline(p, False)


def multiple_choice_baseline(prediction: PredictedOptionList, outcome: str) -> float:
    probs = {o.option_name: o.probability for o in prediction.predicted_options}
    n = len(probs)
    return 100 * (math.log(probs[outcome]) / math.log(n) + 1)


def continuous_baseline(
    prediction: NumericDistribution, question: NumericQuestion | DateQuestion, resolution: str
) -> float:
    """log(pmf at the outcome / uniform pmf) / 2, on the posted 201-point CDF."""
    cdf = [p.percentile for p in prediction.get_cdf()]
    n_inner = len(cdf) - 1
    if resolution == "below_lower_bound":
        mass, uniform = cdf[0], 0.05
    elif resolution == "above_upper_bound":
        mass, uniform = 1 - cdf[-1], 0.05
    else:
        if isinstance(question, DateQuestion):
            value = datetime.fromisoformat(resolution.replace("Z", "+00:00")).timestamp()
        else:
            value = float(resolution)
        values = [p.value for p in prediction.get_cdf()]
        idx = next((i for i in range(1, len(values)) if value <= values[i]), n_inner)
        mass, uniform = cdf[idx] - cdf[idx - 1], 1 / n_inner
    mass = max(mass, 1e-9)
    return 100 * math.log(mass / uniform) / 2


def baseline_score(prediction: object, question: MetaculusQuestion) -> float | None:
    """Score a prediction against the question's resolution. None if it is unresolved, annulled or ambiguous."""
    resolution = question.resolution_string
    if resolution in UNSCORABLE:
        return None
    resolution = str(resolution).strip()
    if isinstance(question, BinaryQuestion):
        if resolution.lower() not in ("yes", "no"):
            return None
        return binary_baseline(float(prediction), resolution.lower() == "yes")  # type: ignore[arg-type]
    if isinstance(question, MultipleChoiceQuestion):
        return multiple_choice_baseline(prediction, resolution)  # type: ignore[arg-type]
    if isinstance(question, NumericQuestion | DateQuestion):
        return continuous_baseline(prediction, question, resolution)  # type: ignore[arg-type]
    return None


@dataclass(frozen=True)
class Comparison:
    n: int
    mean_a: float
    mean_b: float
    mean_diff: float  # a - b
    ci_low: float
    ci_high: float
    wins: int  # questions where a scored higher than b

    @property
    def a_beats_b(self) -> bool:
        """a beats b when the 95% bootstrap interval of the mean difference is above zero."""
        return self.ci_low > 0


def compare(scores_a: list[float], scores_b: list[float], resamples: int = 10_000, seed: int = 0) -> Comparison:
    if len(scores_a) != len(scores_b) or not scores_a:
        raise ValueError("need two equal-length, non-empty score lists")
    diffs = [a - b for a, b in zip(scores_a, scores_b, strict=True)]
    rng = random.Random(seed)
    n = len(diffs)
    means = sorted(statistics.fmean(rng.choices(diffs, k=n)) for _ in range(resamples))
    return Comparison(
        n=n,
        mean_a=statistics.fmean(scores_a),
        mean_b=statistics.fmean(scores_b),
        mean_diff=statistics.fmean(diffs),
        ci_low=means[int(0.025 * resamples)],
        ci_high=means[int(0.975 * resamples) - 1],
        wins=sum(d > 0 for d in diffs),
    )
