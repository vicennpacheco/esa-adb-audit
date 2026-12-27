import numpy as np
import pandas as pd
import pytest

from esa_audit.descriptors import channel_size
from esa_audit.memory import Example, NearestMemory, stands_out
from esa_audit.replay import Decision, replay

NOW = pd.Timestamp("2000")
ZERO = np.zeros(2)
NORMAL = Example("first", ZERO, "normal")


@pytest.mark.parametrize("contrast", [False, True])
def test_replay_learns_only_after_event_end(contrast):
    times = pd.date_range(NOW, periods=5, freq="min")
    notifications = pd.DataFrame({"notification_id": range(5), "decision_time": times})
    events = pd.DataFrame(
        {
            "event_id": ["normal", "fault", "repeat"],
            "category": ["rare", "anomaly", "anomaly"],
            "end": times[[0, 3, 4]],
        }
    )
    matches = pd.DataFrame({"notification_id": [0, 2, 4], "event_id": events.event_id})
    vectors = {i: np.array([x]) for i, x in enumerate([0, 0, 1.2, 0.9, 0.9])}
    policy = NearestMemory(vectors, threshold=1, contrast=contrast)
    result = replay(notifications, matches, events, policy)
    assert result.emitted.tolist() == [True, False, True, False, contrast]
    assert result.reason[1] == "notification:0"
    # Feedback on the first fault arrives exactly at decision 3, too late for it.
    assert result.reason[3] == "notification:0"
    if not contrast:
        assert result.reason[4] == "notification:0"


def test_normal_tie_uses_first_at_inclusive_rms_threshold():
    other = Example("second", np.full(2, 2), "normal")
    policy = NearestMemory({1: np.ones(2)}, threshold=1, contrast=True, examples=[NORMAL, other])
    assert policy.decide(1, NOW) == Decision(False, "first")


def test_anomaly_tie_emits_and_frozen_memory_ignores_feedback():
    vectors = {1: ZERO}
    policy = NearestMemory(vectors, threshold=0, contrast=True, examples=[NORMAL])
    policy.learn(1, "anomaly", NOW)
    assert policy.decide(1, NOW) == Decision(True)
    frozen = NearestMemory(vectors, threshold=0, contrast=False, learning=False)
    frozen.learn(1, "normal", NOW)
    assert frozen.decide(1, NOW) == Decision(True)


@pytest.mark.parametrize("value", [np.nan, np.inf, -np.inf])
def test_nonfinite_vectors(value):
    bad = np.array([value, 0])
    policy = NearestMemory({1: bad, 2: ZERO}, threshold=1, contrast=True, examples=[NORMAL])
    assert policy.decide(1, NOW) == Decision(True)
    policy.learn(1, "anomaly", NOW)
    assert policy.decide(2, NOW) == Decision(False, "first")
    with pytest.raises(ValueError):
        NearestMemory({}, threshold=1, contrast=True, examples=[Example("x", bad, "normal")])


def test_invalid_memory_inputs():
    with pytest.raises(ValueError):
        NearestMemory({}, threshold=-1, contrast=True)
    with pytest.raises(ValueError):
        NearestMemory({}, threshold=0, contrast=True, examples=[NORMAL, NORMAL])
    with pytest.raises(ValueError):
        NearestMemory({1: np.zeros(3)}, threshold=0, contrast=True, examples=[NORMAL])
    with pytest.raises(ValueError):
        NearestMemory({1: ZERO, 2: np.zeros(3)}, threshold=0, contrast=True)
    policy = NearestMemory({1: ZERO}, threshold=0, contrast=True)
    with pytest.raises(ValueError):
        policy.decide(2, NOW)
    with pytest.raises(ValueError):
        policy.learn(2, "normal", NOW)
    policy.learn(1, "normal", NOW)
    with pytest.raises(ValueError):
        policy.learn(1, "normal", NOW)


# Two channels with three numbers each. Normally neither goes beyond a size of 1.
USUAL = np.ones(2)


def channels(first, second):
    return np.repeat([float(first), float(second)], 3)


def decide(alert, *examples, threshold=0.5, **options):
    policy = NearestMemory(
        {1: alert}, threshold=threshold, contrast=True, examples=examples, **options
    )
    return policy.decide(1, NOW)


def test_quiet_channels_no_longer_hide_a_difference():
    # The alert moves channel 1 only, and the past rare moves it half as much.
    alert, rare = channels(4, 0), Example("rare", channels(2, 0), "normal")
    assert decide(alert, rare, threshold=1.5) == Decision(False, "rare")  # 2 / sqrt(2)
    assert decide(alert, rare, threshold=1.5, usual=USUAL) == Decision(True)  # 2
    assert decide(alert, rare, threshold=2, usual=USUAL) == Decision(False, "rare")


def test_a_channel_that_only_moved_in_the_past_case_also_counts():
    rare = Example("rare", channels(4, 4), "normal")
    # Channel 1 matches exactly, but the rare also moved channel 2: 4 / sqrt(2).
    assert decide(channels(4, 0), rare, threshold=2.8, usual=USUAL) == Decision(True)
    assert decide(channels(4, 0), rare, threshold=2.9, usual=USUAL) == Decision(False, "rare")


def test_an_alert_where_nothing_stands_out_is_emitted():
    rare = Example("rare", channels(1, -1), "normal")
    assert decide(rare.vector, rare) == Decision(False, "rare")
    assert decide(rare.vector, rare, usual=USUAL) == Decision(True)  # Exactly usual, not beyond.


def test_contrast_and_learning_also_use_the_channels_that_stand_out():
    rare = Example("rare", channels(4, 0), "normal")
    fault = Example("fault", channels(4.1, 0), "anomaly")
    alert = channels(4.2, 0)
    assert decide(alert, rare, usual=USUAL) == Decision(False, "rare")
    assert decide(alert, rare, fault, usual=USUAL) == Decision(True)
    policy = NearestMemory({1: alert, 2: alert}, threshold=0, contrast=True, usual=USUAL)
    policy.learn(1, "normal", NOW)
    assert policy.decide(2, NOW) == Decision(False, "notification:1")


def test_an_exact_tie_with_a_fault_is_emitted():
    # Found by the independent review. Both squared differences add up to 0.375, so the
    # normal case is not strictly closer. Rounding one root per channel broke the tie.
    normal = Example("n", np.array([4, 4, 3.75, 4, 3.75, 3.5]), "normal")
    fault = Example("a", np.array([4, 4, 4, 3.5, 3.75, 3.75]), "anomaly")
    assert decide(channels(4, 4), normal, fault, threshold=1, usual=USUAL) == Decision(True)


@pytest.mark.parametrize("usual", [[1], [1, 1, 1], [1, np.nan], [1, np.inf], [1, -1], [[1, 1]]])
def test_usual_needs_one_valid_size_per_channel(usual):
    with pytest.raises(ValueError, match="usual"):
        NearestMemory({1: channels(4, 0)}, threshold=1, contrast=True, usual=np.array(usual))


def test_a_tie_that_rounding_would_break_is_emitted():
    # Both cases are exactly as far from the alert, but adding in another order rounds differently.
    alert, normal, fault = np.zeros((3, 58 * 3))
    alert[:3], normal[:3], fault[:3] = (2, 2, 2), (0.5, 1.625, 1.3), (1.3, 1.625, 0.5)
    examples = [Example("rare", normal, "normal"), Example("fault", fault, "anomaly")]
    for usual in (None, np.ones(58)):
        assert decide(alert, examples[0], threshold=1, usual=usual) == Decision(False, "rare")
        assert decide(alert, *examples, threshold=1, usual=usual) == Decision(True)


def test_a_channel_at_its_limit_does_not_stand_out_because_of_rounding():
    # The limit is the size of a quiet moment. The same three numbers in another order can round
    # to a slightly larger size, and that is not beyond the limit.
    usual = channel_size(np.array([0.1, 0.2, 0.7]))
    same = np.array([0.7, 0.1, 0.2])
    usual = np.nextafter(usual, 0)  # The worst case: one rounding step below.
    assert (channel_size(same) > usual).all()
    assert not stands_out(same, usual).any()
    assert stands_out(same * 1.001, usual).all()
    assert decide(same, Example("rare", same, "normal"), usual=usual) == Decision(True)
