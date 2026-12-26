import io

import pandas as pd
import pytest

from esa_audit.telemanom import published_channel_names, read_scores

START = pd.Timestamp("2007-01-01 00:00:00")
STEP = pd.Timedelta("30s")


def _hyper_params(channels: list[str]) -> dict[str, object]:
    return {"target_channels": channels}


def _scores(rows: list[str]) -> io.BytesIO:
    return io.BytesIO(("\n".join(rows) + "\n").encode("ascii"))


def _expected_dt(values: list[str], unit: str = "us") -> pd.Series:
    return pd.Series(pd.to_datetime(values, format="ISO8601")).astype(f"datetime64[{unit}]")


def _expected_active(spans: list[tuple[str, str]], unit: str = "us") -> pd.DataFrame:
    if not spans:
        return pd.DataFrame(
            {
                "start": pd.Series(dtype=f"datetime64[{unit}]"),
                "end": pd.Series(dtype=f"datetime64[{unit}]"),
            }
        )
    return pd.DataFrame(
        {
            "start": _expected_dt([s for s, _ in spans], unit),
            "end": _expected_dt([e for _, e in spans], unit),
        }
    )


class TestPublishedChannelNames:
    def test_maps_zero_based_to_one_based(self) -> None:
        assert published_channel_names(["channel_0", "channel_12", "channel_75"]) == [
            "channel_1",
            "channel_13",
            "channel_76",
        ]

    def test_empty_input(self) -> None:
        assert published_channel_names([]) == []

    @pytest.mark.parametrize(
        "name",
        [
            "channel_",
            "channel_-1",
            "channel_00",
            "channel_01",
            "channel_1x",
            "channel_a",
            "Channel_1",
            "channel_1 ",
            "ch_1",
            "1",
        ],
    )
    def test_invalid_name_raises(self, name: str) -> None:
        with pytest.raises(ValueError, match="channel_N"):
            published_channel_names([name])

    def test_duplicate_name_raises(self) -> None:
        with pytest.raises(ValueError, match="duplicate"):
            published_channel_names(["channel_1", "channel_2", "channel_1"])

    def test_does_not_mutate_input(self) -> None:
        channels = ["channel_0", "channel_1"]
        original = list(channels)
        published_channel_names(channels)
        assert channels == original


class TestReadScores:
    def test_builds_closed_active_spans_from_or_of_channels(self) -> None:
        # Rows at 00:00, 00:30, 01:00, 01:30; OR is 1 on rows 0 and 2.
        scores = _scores(["1,0", "0,0", "0,1", "0,0"])
        hyper_params = _hyper_params(["channel_0", "channel_1"])
        original_hyper_params = dict(hyper_params)

        result = read_scores(
            scores,
            hyper_params,
            start=START,
            end=START + 3 * STEP,
        )

        expected = _expected_active(
            [
                ("2007-01-01 00:00:00", "2007-01-01 00:00:29.999999"),
                ("2007-01-01 00:01:00", "2007-01-01 00:01:29.999999"),
            ]
        )
        pd.testing.assert_frame_equal(result, expected)
        assert hyper_params == original_hyper_params

    def test_default_step_and_multichannel_or(self) -> None:
        scores = _scores(["1,0", "0,1", "0,0", "0,1"])
        result = read_scores(
            scores,
            _hyper_params(["channel_0", "channel_1"]),
            start=START,
            end=START + 3 * STEP,
        )
        expected = _expected_active(
            [
                ("2007-01-01 00:00:00", "2007-01-01 00:00:59.999999"),
                ("2007-01-01 00:01:30", "2007-01-01 00:01:59.999999"),
            ]
        )
        pd.testing.assert_frame_equal(result, expected)

    def test_streak_crossing_chunks_is_single_span(self) -> None:
        # Six rows, chunk_rows=2; streak rows 1..4 crosses two chunk boundaries.
        scores = _scores(["0,0", "1,0", "0,1", "1,1", "1,0", "0,0"])
        result = read_scores(
            scores,
            _hyper_params(["channel_0", "channel_1"]),
            start=START,
            end=START + 5 * STEP,
            chunk_rows=2,
        )
        expected = _expected_active([("2007-01-01 00:00:30", "2007-01-01 00:02:29.999999")])
        pd.testing.assert_frame_equal(result, expected)

    def test_streak_in_first_and_last_rows(self) -> None:
        scores = _scores(["1,0", "0,0", "0,0", "0,1"])
        result = read_scores(
            scores,
            _hyper_params(["channel_0", "channel_1"]),
            start=START,
            end=START + 3 * STEP,
            chunk_rows=2,
        )
        expected = _expected_active(
            [
                ("2007-01-01 00:00:00", "2007-01-01 00:00:29.999999"),
                ("2007-01-01 00:01:30", "2007-01-01 00:01:59.999999"),
            ]
        )
        pd.testing.assert_frame_equal(result, expected)

    def test_no_alerts_returns_empty_active_table(self) -> None:
        scores = _scores(["0,0", "0,0", "0,0"])
        result = read_scores(
            scores,
            _hyper_params(["channel_0", "channel_1"]),
            start=START,
            end=START + 2 * STEP,
        )
        expected = _expected_active([])
        pd.testing.assert_frame_equal(result, expected)

    def test_accepts_scientific_notation_for_binary_values(self) -> None:
        scores = _scores(
            [
                "0.000000000000000000e+00,1.000000000000000000e+00",
                "0.000000000000000000e+00,0.000000000000000000e+00",
            ]
        )
        result = read_scores(
            scores,
            _hyper_params(["channel_0", "channel_1"]),
            start=START,
            end=START + STEP,
        )
        expected = _expected_active([("2007-01-01 00:00:00", "2007-01-01 00:00:29.999999")])
        pd.testing.assert_frame_equal(result, expected)

    def test_single_row(self) -> None:
        scores = _scores(["1"])
        result = read_scores(
            scores,
            _hyper_params(["channel_0"]),
            start=START,
            end=START,
        )
        expected = _expected_active([("2007-01-01 00:00:00", "2007-01-01 00:00:29.999999")])
        pd.testing.assert_frame_equal(result, expected)

    @pytest.mark.parametrize("unit", ["s", "ms", "us", "ns"])
    def test_non_nanosecond_input_resolutions(self, unit: str) -> None:
        start = START.as_unit(unit)
        end = (START + 2 * STEP).as_unit(unit)
        scores = _scores(["0", "1", "0"])
        result = read_scores(
            scores,
            _hyper_params(["channel_0"]),
            start=start,
            end=end,
        )
        out_unit = "ns" if unit == "ns" else "us"
        expected = _expected_active(
            [("2007-01-01 00:00:30", "2007-01-01 00:00:59.999999")],
            unit=out_unit,
        )
        pd.testing.assert_frame_equal(result, expected)

    def test_custom_step(self) -> None:
        start = pd.Timestamp("2007-01-01 00:00:00")
        step = pd.Timedelta("10s")
        scores = _scores(["1", "1", "0"])
        result = read_scores(
            scores,
            _hyper_params(["channel_0"]),
            start=start,
            end=start + 2 * step,
            step=step,
        )
        expected = _expected_active([("2007-01-01 00:00:00", "2007-01-01 00:00:19.999999")])
        pd.testing.assert_frame_equal(result, expected)

    def test_too_few_rows_raises_with_expected_and_found(self) -> None:
        scores = _scores(["0", "0"])
        with pytest.raises(ValueError, match=r"(?i)expected 4 rows.*found 2"):
            read_scores(
                scores,
                _hyper_params(["channel_0"]),
                start=START,
                end=START + 3 * STEP,
            )

    def test_too_many_rows_raises_with_expected_and_found(self) -> None:
        scores = _scores(["0", "0", "0", "0"])
        with pytest.raises(ValueError, match=r"(?i)expected 3 rows.*found 4"):
            read_scores(
                scores,
                _hyper_params(["channel_0"]),
                start=START,
                end=START + 2 * STEP,
            )

    def test_too_few_columns_raises_with_expected_and_found(self) -> None:
        scores = _scores(["1", "0"])
        with pytest.raises(ValueError, match=r"(?i)expected 2 columns.*found 1"):
            read_scores(
                scores,
                _hyper_params(["channel_0", "channel_1"]),
                start=START,
                end=START + STEP,
            )

    def test_too_many_columns_raises_with_expected_and_found(self) -> None:
        scores = _scores(["1,0", "0,0"])
        with pytest.raises(ValueError, match=r"(?i)expected 1 columns.*found 2"):
            read_scores(
                scores,
                _hyper_params(["channel_0"]),
                start=START,
                end=START + STEP,
            )

    @pytest.mark.parametrize("value", ["2", "-1", "0.5", "x", "nan", "inf", ""])
    def test_non_binary_value_raises_with_expected_and_found(self, value: str) -> None:
        scores = _scores([f"0,{value}", "1,0"])
        with pytest.raises(ValueError, match=r"(?i)expected 0 or 1.*found"):
            read_scores(
                scores,
                _hyper_params(["channel_0", "channel_1"]),
                start=START,
                end=START + STEP,
            )

    def test_non_integer_number_of_steps_raises(self) -> None:
        scores = _scores(["0", "0"])
        with pytest.raises(ValueError, match="step"):
            read_scores(
                scores,
                _hyper_params(["channel_0"]),
                start=START,
                end=START + pd.Timedelta("45s"),
            )

    def test_end_before_start_raises(self) -> None:
        scores = _scores(["0"])
        with pytest.raises(ValueError, match="end"):
            read_scores(
                scores,
                _hyper_params(["channel_0"]),
                start=START,
                end=START - STEP,
            )

    @pytest.mark.parametrize("step", [pd.Timedelta("0s"), pd.Timedelta("-30s")])
    def test_non_positive_step_raises(self, step: pd.Timedelta) -> None:
        scores = _scores(["0"])
        with pytest.raises(ValueError, match="step"):
            read_scores(
                scores,
                _hyper_params(["channel_0"]),
                start=START,
                end=START,
                step=step,
            )

    @pytest.mark.parametrize("chunk_rows", [0, -1])
    def test_non_positive_chunk_rows_raises(self, chunk_rows: int) -> None:
        scores = _scores(["0"])
        with pytest.raises(ValueError, match="chunk_rows"):
            read_scores(
                scores,
                _hyper_params(["channel_0"]),
                start=START,
                end=START,
                chunk_rows=chunk_rows,
            )

    def test_timezone_aware_start_or_end_raises(self) -> None:
        with pytest.raises(ValueError, match="timezone"):
            read_scores(
                _scores(["0"]),
                _hyper_params(["channel_0"]),
                start=START.tz_localize("UTC"),
                end=START.tz_localize("UTC"),
            )
        with pytest.raises(ValueError, match="timezone"):
            read_scores(
                _scores(["0"]),
                _hyper_params(["channel_0"]),
                start=START,
                end=(START + STEP).tz_localize("UTC"),
            )

    def test_nat_start_or_end_raises(self) -> None:
        with pytest.raises(ValueError, match="NaT"):
            read_scores(
                _scores(["0"]),
                _hyper_params(["channel_0"]),
                start=pd.NaT,
                end=START,
            )
        with pytest.raises(ValueError, match="NaT"):
            read_scores(
                _scores(["0"]),
                _hyper_params(["channel_0"]),
                start=START,
                end=pd.NaT,
            )

    def test_missing_or_invalid_hyper_params_raises(self) -> None:
        with pytest.raises(ValueError, match="target_channels"):
            read_scores(_scores(["0"]), {}, start=START, end=START)
        with pytest.raises(ValueError, match="target_channels"):
            read_scores(
                _scores(["0"]),
                {"target_channels": []},
                start=START,
                end=START,
            )
        with pytest.raises(ValueError, match="target_channels"):
            read_scores(
                _scores(["0"]),
                {"target_channels": "channel_0"},
                start=START,
                end=START,
            )
        with pytest.raises(ValueError, match="target_channels"):
            read_scores(
                _scores(["0"]),
                {"target_channels": [0]},
                start=START,
                end=START,
            )
