import numpy as np
import pandas as pd
import pytest

from esa_audit.memory import Example, NearestMemory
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
