from datetime import UTC, datetime, timedelta

import pytest
from forecasting_tools import NumericDistribution, Percentile, PredictedOption, PredictedOptionList

from forecast_bot import checks
from tests.helpers import NOW, binary, numeric


def options(**probs) -> PredictedOptionList:
    return PredictedOptionList(
        predicted_options=[PredictedOption(option_name=k, probability=v) for k, v in probs.items()]
    )


def as_dict(pol: PredictedOptionList) -> dict:
    return {o.option_name: o.probability for o in pol.predicted_options}


def test_binary_median_and_clamp():
    assert checks.median_binary([0.1, 0.5, 0.2]) == 0.2
    out = checks.check_binary(0.999, [0.999], floor=0.01)
    assert out.prediction == 0.99 and "clamped" in out.notes[0]


def test_binary_disagreement_noted():
    out = checks.check_binary(0.4, [0.1, 0.3, 0.4, 0.5, 0.8], floor=0.01)
    assert out.prediction == 0.4 and any("disagreed" in n for n in out.notes)


def test_binary_rejects_garbage():
    with pytest.raises(checks.ForecastRejected):
        checks.check_binary(float("nan"), [], floor=0.01)
    with pytest.raises(checks.ForecastRejected):
        checks.median_binary([0.5, 1.5])


def test_multiple_choice_median_renormalised():
    samples = [options(A=0.6, B=0.3, C=0.1), options(A=0.5, B=0.4, C=0.1), options(A=0.7, B=0.2, C=0.1)]
    agg = as_dict(checks.median_multiple_choice(samples, ["A", "B", "C"]))
    assert agg == pytest.approx({"A": 0.6, "B": 0.3, "C": 0.1})


def test_multiple_choice_floor_and_sum():
    out = checks.check_multiple_choice(options(A=0.995, B=0.005, C=0.0), ["A", "B", "C"], floor=0.01)
    probs = as_dict(out.prediction)
    assert sum(probs.values()) == pytest.approx(1)
    assert probs["B"] == pytest.approx(0.01) and probs["C"] == pytest.approx(0.01)
    assert any("floor" in n for n in out.notes)


def test_multiple_choice_rejects_wrong_options():
    with pytest.raises(checks.ForecastRejected):
        checks.check_multiple_choice(options(A=0.5, D=0.5), ["A", "B"], floor=0.01)
    with pytest.raises(checks.ForecastRejected):
        checks.median_multiple_choice([options(A=0.5, B=0.5)], ["A", "B", "C"])


def test_continuous_valid_distribution_passes():
    q = numeric()
    dist = NumericDistribution.from_question(
        [
            Percentile(percentile=p, value=v)
            for p, v in [(0.1, 10), (0.2, 20), (0.4, 35), (0.6, 50), (0.8, 70), (0.9, 85)]
        ],
        q,
    )
    out = checks.check_continuous(dist, q)
    cdf = [p.percentile for p in dist.get_cdf()]
    assert cdf[0] == 0  # closed lower bound
    assert out.notes == []


def test_question_closed_is_rejected():
    with pytest.raises(checks.ForecastRejected):
        checks.check_question_open(binary(close_time=NOW - timedelta(minutes=1)), now=NOW)
    checks.check_question_open(binary(close_time=NOW + timedelta(minutes=1)), now=NOW)
    checks.check_question_open(binary(close_time=None), now=datetime.now(UTC))
