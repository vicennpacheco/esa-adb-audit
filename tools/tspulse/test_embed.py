import os

import embed
import numpy as np
import pandas as pd
import pytest

T = pd.Timestamp("2000-02-01")


def arguments(path, times, mission="mission1"):
    pd.DataFrame({"time": times}).to_parquet(path / "times.parquet")
    return [
        "--channels-dir",
        str(path),
        "--channels",
        "a",
        "b",
        "--times",
        str(path / "times.parquet"),
        "--mission",
        mission,
        "--step",
        "1min",
        "--out",
        str(path / "vectors.parquet"),
    ]


@pytest.mark.parametrize("mission,date", [("mission1", "2007-01-01"), ("mission2", "2001-10-01")])
@pytest.mark.parametrize("offset", [0, 1])
def test_guard_before_channel_reads(tmp_path, mission, date, offset):
    with pytest.raises(ValueError, match="test"):
        embed.main(
            arguments(tmp_path, [T, pd.Timestamp(date) + pd.Timedelta(days=offset)], mission)
        )


def channels(path, future):
    for name in ["a", "b"]:
        pd.DataFrame(
            {
                "timestamp": [T - pd.Timedelta(seconds=90), T, T + pd.Timedelta(seconds=1)],
                "value": [1.0, 2.0, future],
            }
        ).to_parquet(path / f"{name}.parquet")


def test_grid_mask_order_and_empty_window(tmp_path, monkeypatch):
    channels(tmp_path, 99.0)
    times = [T, T - pd.Timedelta(days=1), T, T + pd.Timedelta(days=1)]

    def encode(values, mask):
        assert values.shape == (512, 2)
        np.testing.assert_array_equal(mask[:, 0], [False] * 510 + [True, True])
        np.testing.assert_array_equal(values[-2:, 0], [1, 2])
        return np.full(480, values[-1, 0])

    monkeypatch.setattr(embed, "load_encoder", lambda count: encode)
    embed.main(arguments(tmp_path, times))
    result = pd.read_parquet(tmp_path / "vectors.parquet")
    assert result.time.tolist() == times
    vectors = result.iloc[:, 1:].to_numpy()
    assert vectors.dtype == np.float32
    assert (vectors[[0, 2]] == 2).all()
    assert np.isnan(vectors[[1, 3]]).all()


def test_future_in_same_batch_cannot_change_earlier_vector(tmp_path, monkeypatch):
    later = T + pd.Timedelta(seconds=1)
    args = arguments(tmp_path, [later, T])
    monkeypatch.setattr(embed, "load_encoder", lambda count: lambda x, mask: np.full(480, x[-1, 0]))
    for future in (3.0, 999.0):
        channels(tmp_path, future)
        embed.main(args)
        assert pd.read_parquet(tmp_path / "vectors.parquet").v0.tolist() == [future, 2.0]


def test_one_missing_channel(tmp_path, monkeypatch):
    channels(tmp_path, 10.0)
    pd.DataFrame({"timestamp": [T + pd.Timedelta(days=1)], "value": [5.0]}).to_parquet(
        tmp_path / "b.parquet"
    )
    monkeypatch.setattr(embed, "load_encoder", lambda count: None)
    embed.main(arguments(tmp_path, [T]))
    assert pd.read_parquet(tmp_path / "vectors.parquet").iloc[:, 1:].isna().all().all()


@pytest.mark.skipif(os.getenv("TEST_TSPULSE") != "1", reason="requires model weights")
def test_model_deterministic_and_causal(tmp_path):
    args = arguments(tmp_path, [T])

    def run(future):
        channels(tmp_path, future)
        embed.main(args)
        return pd.read_parquet(tmp_path / "vectors.parquet").iloc[:, 1:].to_numpy()

    first = run(3.0)
    assert first.shape == (1, 480) and np.isfinite(first).all()
    np.testing.assert_array_equal(first, run(3.0))
    np.testing.assert_array_equal(first, run(999.0))
