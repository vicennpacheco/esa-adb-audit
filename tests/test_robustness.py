"""Synthetic operator errors. Run this file to print the example from the security note."""

from copy import deepcopy

import numpy as np
import pandas as pd
import pytest

from esa_audit.evaluation import evaluate
from esa_audit.memory import Example, NearestMemory
from esa_audit.replay import replay
from esa_audit.robustness import random_errors, run_robustness, summarize


def synthetic():
    times = pd.date_range("1999-01-01", periods=7, freq="h")
    events = pd.DataFrame(
        {
            "event_id": list("HABCRSU"),
            "category": ["anomaly"] * 4 + ["rare", "rare", "anomaly"],
            "event_class": list("habcrru"),
            "start": times,
            "end": times,
            "split": ["train"] + ["test"] * 6,
        }
    )
    # U has no notification and must not enter the loss denominator.
    notes = pd.DataFrame({"notification_id": range(5), "decision_time": times[1:6]})
    matches = pd.DataFrame({"notification_id": range(5), "event_id": list("ABCRS")})
    return {
        "notifications": notes,
        "matches": matches,
        "events": events,
        "vectors": {i: np.array([x]) for i, x in enumerate([1, 0, 1, 5, 5])},
        "examples": [Example("H@0h", np.array([0]), "anomaly")],
        "threshold": 1,
        "overlapping_rare": set(),
        "test_start": pd.Timestamp("2000-01-01"),
        "probabilities": [0, 0.5, 1],
        "seeds": range(7),
    }


def test_draws_are_nested_reproducible_and_per_event():
    ids = list("ABCDEFGHIJ")
    low = random_errors(ids, 0.3, 42)
    assert low == random_errors(ids[::-1] + ids, 0.3, 42)
    assert set() < low < random_errors(ids, 0.8, 42) < set(ids)
    assert random_errors(ids, 0, 42) == set()
    assert random_errors(ids, 1, 42) == set(ids)
    with pytest.raises(ValueError):
        random_errors(ids, 1.1, 42)


def test_a_future_event_does_not_change_earlier_answers():
    past = ["id_2", "id_3", "id_4", "id_5"]
    for seed in range(20):
        # "id_10" sorts before all of them, so drawing in order would shift every answer.
        with_future = random_errors([*past, "id_10"], 0.5, seed)
        assert with_future - {"id_10"} == random_errors(past, 0.5, seed)


def test_draws_are_the_same_in_every_process():
    # Fixed on purpose: Python's own hash() would give other answers in the next process.
    # The first digits of SHA-256("0:id_1"), ... are 0.08, 0.49, 0.69 and 0.43 as fractions.
    assert random_errors(["id_1", "id_2", "id_3", "id_4"], 0.5, 0) == {"id_1", "id_2", "id_4"}


def test_clean_replay_truth_and_unchanged_inputs():
    data = synthetic()
    before = deepcopy(data)
    runs = run_robustness(**data)
    pd.testing.assert_frame_equal(runs, run_robustness(**data))
    for key in ["events", "notifications", "matches"]:
        pd.testing.assert_frame_equal(data[key], before[key])
    for key, vector in data["vectors"].items():
        np.testing.assert_array_equal(vector, before["vectors"][key])
    assert data["examples"] == before["examples"]

    for contrast, policy in [(False, "simple"), (True, "contrast")]:
        memory = NearestMemory(
            data["vectors"], threshold=1, contrast=contrast, examples=data["examples"]
        )
        inputs = data["notifications"], data["matches"], data["events"]
        decisions = replay(*inputs, memory)
        truth = evaluate(
            data["events"],
            data["notifications"],
            data["matches"],
            set(decisions.loc[decisions.emitted, "notification_id"]),
            known_rare={"S"},
            overlapping_rare=set(),
            valid_hours=6,
            alarm_hours=0,
        )
        clean = runs.query("policy == @policy and (scenario == 'clean' or p == 0)")
        assert len(clean) == 1 + len(data["seeds"])
        assert all(ids == set("ABC") - truth.alerted_anomaly_ids for ids in clean.lost_ids)
        assert (clean.repeated == truth.repetition.hits).all()

    assert (runs.alerted == 3).all()
    assert (runs.known == 1).all()
    always = runs.query("policy == 'always'").iloc[0]
    assert (always.lost, always.repeated) == (0, 1)
    # H becomes normal, suppressing A, B and C. R becomes a fault so S is emitted.
    inverted = runs.query("p == 1")
    assert len(inverted) == 2 * len(data["seeds"])
    assert (inverted.lost == 3).all()
    assert (inverted.repeated == 1).all()


def test_multiple_offsets_and_notifications_share_one_answer():
    data = synthetic()
    data.update(probabilities=[0.5], seeds=[2, 3])
    data["examples"].append(Example("H@1h", np.array([10]), "anomaly"))
    data["notifications"].loc[5] = [5, data["notifications"].decision_time.iloc[0]]
    data["matches"].loc[5] = [5, "A"]
    data["vectors"][5] = data["vectors"][2] = np.array([10])
    runs = run_robustness(**data)
    random = runs.query("policy == 'simple' and p == 0.5").set_index("seed")
    # Seed 2 flips H at both offsets. Seed 3 flips both notices for A but leaves H intact.
    assert random.lost_ids.to_dict() == {2: set("ABC"), 3: set("BC")}


def test_worst_single_lie_and_contrast():
    runs = run_robustness(**synthetic())
    worst = runs.query("scenario == 'targeted'").set_index("policy")
    # A at 1 poisons both B at 0 and C at 1. H protects only B.
    assert worst.target.to_dict() == {"simple": "A", "contrast": "A"}
    assert worst.lost_ids.to_dict() == {"simple": {"B", "C"}, "contrast": {"C"}}
    assert (worst.repeated == 0).all()


def test_the_memory_can_compare_only_the_channels_that_stand_out():
    data = synthetic()
    data["vectors"] = {i: np.repeat(v, 3) for i, v in data["vectors"].items()}
    data["examples"] = [Example("H@0h", np.zeros(3), "anomaly")]
    # Nothing goes beyond a usual size of 9, so every alert is emitted.
    runs = run_robustness(**data, usual=np.array([9.0]))
    assert (runs.lost == 0).all()
    assert (runs.repeated == 1).all()


def test_summary_keeps_denominators_and_even_seed_medians():
    data = synthetic()
    data.update(seeds=[0, 1], probabilities=[0.5])
    runs = run_robustness(**data)
    summary = summarize(runs)
    assert len(summary) == 7
    for policy in ["simple", "contrast"]:
        row = summary.query("policy == @policy and p == 0.5").iloc[0]
        samples = runs.query("policy == @policy and p == 0.5")
        assert (row.alerted, row.known) == (3, 1)
        for metric in ["lost", "repeated"]:
            values = samples[metric]
            assert row[metric + "_min"] == values.min()
            assert row[metric + "_median"] == values.mean()
            assert row[metric + "_max"] == values.max()


def test_no_attack_when_no_fault_was_alerted():
    data = synthetic()
    data["matches"] = data["matches"].iloc[-2:]
    runs = run_robustness(**data)
    assert (runs.alerted == 0).all()
    assert "targeted" not in set(runs.scenario)


def test_refuse_held_out_decisions():
    data = synthetic()
    data["notifications"].loc[4, "decision_time"] = data["test_start"]
    with pytest.raises(ValueError, match="test"):
        run_robustness(**data)


def test_refuse_events_of_the_test_even_without_alerts():
    data = synthetic()
    data["events"].loc[data["events"].event_id == "U", "start"] = data["test_start"]
    with pytest.raises(ValueError, match="test"):
        run_robustness(**data)


def test_the_summary_gives_medians_and_not_means():
    runs = pd.DataFrame({"lost": [0, 0, 9], "repeated": [0, 0, 6]})
    runs = runs.assign(policy="simple", scenario="random", p=0.5, target=None, alerted=9, known=6)
    [row] = summarize(runs).itertuples()
    assert (row.lost_median, row.repeated_median) == (0, 0)


if __name__ == "__main__":
    print(summarize(run_robustness(**synthetic())).to_string(index=False))
