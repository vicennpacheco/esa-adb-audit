import pandas as pd
import pytest

from esa_audit.selection import choose, temporal_windows

TEST_START = pd.Timestamp("2020-01-01")
COLUMNS = [
    "config_id",
    "detector",
    "window",
    "alerted_anomalies",
    "lost_anomalies",
    "alerted_known_rares",
    "known_rares",
    "silenced_notifications",
]


def table(*rows):
    return pd.DataFrame(rows, columns=COLUMNS)


def test_windows_are_consecutive_and_may_end_at_the_test_start():
    first, second, third = pd.to_datetime(["2018-01-01", "2019-01-01", "2020-01-01"])
    windows = temporal_windows([first, second, third], test_start=TEST_START)
    assert windows == [(first, second), (second, third)]


@pytest.mark.parametrize(
    "dates",
    [
        ["2019-01-01", "2020-01-01 00:00:01"],  # reaches into the test
        ["2019-01-01", "2018-01-01"],
        ["2019-01-01", "2019-01-01"],
        ["2019-01-01"],
    ],
)
def test_invalid_boundaries(dates):
    boundaries = [pd.Timestamp(date) for date in dates]
    with pytest.raises(ValueError, match="Boundar"):
        temporal_windows(boundaries, test_start=TEST_START)


def test_repetition_adds_counts_before_dividing():
    # Totals: a = 1/10, b = 2/10. Averaging percentages would prefer b (11% against 50%).
    results = table(
        ("a", "std", 1, 10, 0, 1, 1, 5),
        ("a", "std", 2, 10, 0, 0, 9, 5),
        ("b", "std", 1, 10, 0, 0, 1, 5),
        ("b", "std", 2, 10, 0, 2, 9, 5),
    )
    assert choose(results, max_lost_fraction=0.1) == "a"


def test_losses_add_counts_across_detectors_before_dividing():
    # a loses 1/20 in total; averaging percentages would give 25% and reject it.
    results = table(
        ("a", "std", 1, 2, 1, 0, 5, 5),
        ("a", "smed", 1, 18, 0, 0, 5, 5),
        ("b", "std", 1, 2, 0, 5, 5, 0),
        ("b", "smed", 1, 18, 0, 5, 5, 0),
    )
    assert choose(results, max_lost_fraction=0.1) == "a"


def test_exact_loss_limit_is_allowed_and_one_more_is_not():
    # 0.29 * 100 is slightly below 29 in floating point, so this also guards the comparison.
    results = table(
        ("over", "std", 1, 100, 30, 0, 10, 5),
        ("limit", "std", 1, 100, 29, 1, 10, 5),
        ("safe", "std", 1, 100, 0, 9, 10, 5),
    )
    assert choose(results, max_lost_fraction=0.29) == "limit"


def test_first_tie_break_prefers_fewer_silenced_notifications():
    results = table(("a", "std", 1, 10, 0, 1, 10, 8), ("b", "std", 1, 10, 1, 1, 10, 7))
    assert choose(results, max_lost_fraction=0.1) == "b"


def test_second_tie_break_is_the_config_id_in_any_row_order():
    results = table(
        ("b", "std", 1, 10, 0, 1, 10, 7),
        ("a", "std", 1, 10, 0, 1, 10, 7),
        ("c", "std", 1, 10, 0, 5, 10, 0),
    )
    for seed in range(5):
        assert choose(results.sample(frac=1, random_state=seed), max_lost_fraction=0.1) == "a"


def test_no_configuration_meets_the_loss_limit():
    results = table(("a", "std", 1, 10, 2, 0, 10, 5))
    with pytest.raises(ValueError, match="No configuration"):
        choose(results, max_lost_fraction=0.1)


COMPLETE = table(
    ("a", "std", 1, 10, 0, 1, 10, 5),
    ("a", "smed", 1, 10, 0, 1, 10, 5),
    ("b", "std", 1, 10, 0, 2, 10, 5),
    ("b", "smed", 1, 10, 0, 2, 10, 5),
)


@pytest.mark.parametrize(
    "results",
    [
        COMPLETE.drop(index=3),
        pd.concat([COMPLETE, COMPLETE.tail(1)]),
        COMPLETE.assign(known_rares=[10, 10, 10, 9]),
        COMPLETE.assign(lost_anomalies=[0, 0, 0, None]),
        COMPLETE.assign(alerted_known_rares=0, known_rares=0),
        COMPLETE.assign(alerted_anomalies=0),
    ],
    ids=["missing", "duplicate", "other rares", "empty count", "no rares", "no anomalies"],
)
def test_unfair_or_empty_comparisons_are_rejected(results):
    assert choose(COMPLETE, max_lost_fraction=0.1) == "a"
    with pytest.raises(ValueError):
        choose(results, max_lost_fraction=0.1)
