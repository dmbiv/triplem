import math

import pytest
from forecasting_tools import NumericDistribution, Percentile, PredictedOption, PredictedOptionList

from forecast_bot import scoring
from tests.helpers import binary, multiple_choice, numeric


def test_binary_baseline_matches_metaculus_definition():
    assert scoring.binary_baseline(0.5, True) == pytest.approx(0)
    assert scoring.binary_baseline(1.0, True) == pytest.approx(100)
    assert scoring.binary_baseline(0.8, False) == pytest.approx(100 * (math.log2(0.2) + 1))


def test_expected_baseline_is_maximised_by_the_true_probability():
    best = scoring.binary_expected_baseline(0.7, 0.7)
    assert best > scoring.binary_expected_baseline(0.6, 0.7)
    assert best > scoring.binary_expected_baseline(0.8, 0.7)


def test_baseline_score_by_type():
    assert scoring.baseline_score(0.9, binary(resolution_string="yes")) == pytest.approx(100 * (math.log2(0.9) + 1))
    assert scoring.baseline_score(0.9, binary(resolution_string="annulled")) is None
    assert scoring.baseline_score(0.9, binary()) is None
    pol = PredictedOptionList(
        predicted_options=[
            PredictedOption(option_name=o, probability=p) for o, p in [("A", 0.5), ("B", 0.3), ("C", 0.2)]
        ]
    )
    expected = 100 * (math.log(0.5) / math.log(3) + 1)
    assert scoring.baseline_score(pol, multiple_choice(resolution_string="A")) == pytest.approx(expected)


def test_continuous_score_rewards_mass_near_the_outcome():
    q = numeric()
    pts = [(0.1, 10), (0.2, 20), (0.4, 35), (0.6, 50), (0.8, 70), (0.9, 85)]
    dist = NumericDistribution.from_question([Percentile(percentile=p, value=v) for p, v in pts], q)
    assert scoring.continuous_baseline(dist, q, "42") > scoring.continuous_baseline(dist, q, "99")


def test_compare_detects_a_clear_winner():
    a = [10.0 + i % 3 for i in range(40)]
    b = [0.0 + i % 3 for i in range(40)]
    c = scoring.compare(a, b)
    assert c.mean_diff == pytest.approx(10) and c.a_beats_b and c.wins == 40
    tie = scoring.compare(b, b)
    assert not tie.a_beats_b
