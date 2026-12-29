import hashlib
import io
import math
from collections.abc import Sequence

import numpy as np
import pandas as pd
import pytest

from esa_audit.telemanom import (
    CAUSAL_DELAY_STEPS,
    FINAL_DISCARD_STEPS,
    INITIAL_DISCARD_STEPS,
    published_channel_names,
    read_scores,
)

START = pd.Timestamp("2007-01-01 00:00:00")
STEP = pd.Timedelta("30s")
MISSION2_STEP = pd.Timedelta("18s")
SAMPLE_ROWS = 2_600


def _hyper_params(channels: list[str]) -> dict[str, object]:
    return {"target_channels": channels}


def _scores(rows: list[str]) -> io.BytesIO:
    return io.BytesIO(("\n".join(rows) + "\n").encode("ascii"))


def _binary_scores(
    n_rows: int,
    n_channels: int,
    active_by_channel: dict[int, Sequence[int]] | None = None,
) -> io.BytesIO:
    grid = np.zeros((n_rows, n_channels), dtype=np.uint8)
    for col, indices in (active_by_channel or {}).items():
        grid[list(indices), col] = 1
    buf = io.BytesIO()
    np.savetxt(buf, grid, fmt="%d", delimiter=",")
    buf.seek(0)
    return buf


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


def _expected_index_spans(
    spans: list[tuple[int, int]],
    *,
    start: pd.Timestamp = START,
    step: pd.Timedelta = STEP,
    unit: str = "us",
) -> pd.DataFrame:
    if not spans:
        return _expected_active([], unit=unit)
    starts = pd.Series([start + first * step for first, _ in spans]).astype(f"datetime64[{unit}]")
    ends = pd.Series([start + (last + 1) * step - pd.Timedelta("1us") for _, last in spans]).astype(
        f"datetime64[{unit}]"
    )
    return pd.DataFrame({"start": starts, "end": ends})


def _simulate_known_step_route1(n_rows: int) -> np.ndarray:
    """Worst-case CSV row index when each cell is known under telemanom_esa (offset=250)."""
    window_size = 250
    batch_size = 70
    smoothing_window_size = 30
    error_buffer = 100

    n_err = n_rows - window_size
    n_windows = math.ceil(n_err / batch_size)
    known_emit = np.full(n_rows, -1, dtype=np.int64)

    for i in range(n_windows):
        prior_idx = i * batch_size
        idx = smoothing_window_size * batch_size + i * batch_size
        if i == n_windows - 1:
            idx = n_rows
        eff_end = min(idx, n_err)
        e_s_len = max(0, eff_end - prior_idx)
        if e_s_len < error_buffer:
            continue

        # Latest CSV row read by e_s[prior_idx:eff_end] (plus EWMA initial patch up to j=499)
        t_max = (eff_end - 1) + window_size
        if prior_idx < window_size:
            t_max = max(t_max, min(2 * window_size - 1, n_err - 1) + window_size)
        t_max = max(t_max, min(idx, n_rows) - 1)

        if i == 0:
            num_to_ignore = (
                2 * window_size if n_rows >= 2500 else (window_size if n_rows >= 1800 else 0)
            )
            j_lo = prior_idx + num_to_ignore
        else:
            j_lo = prior_idx + max(0, e_s_len - batch_size)
        t_lo = j_lo + window_size
        t_hi = eff_end - 1 + window_size
        if t_lo <= t_hi:
            known_emit[t_lo : t_hi + 1] = np.maximum(known_emit[t_lo : t_hi + 1], t_max)

    # Half-open slice thresholded_scores[start_idx:end_idx] = 1 makes cell t depend on t + 1.
    known = known_emit.copy()
    known[:-1] = np.maximum(known[:-1], known_emit[1:])
    return known


def _simulate_known_step_route2_multichannel(n_rows: int, n_channels: int = 3) -> np.ndarray:
    """Worst-case row index under scripts/reevaluate.py + TelemanomThresholding (shared i_anom)."""
    window_size = 250
    batch_size = 70
    smoothing_window_size = 30
    error_buffer = 100

    n_windows = math.ceil(n_rows / batch_size)
    known_emit = np.full(n_rows, -1, dtype=np.int64)

    for _channel in range(n_channels):
        for i in range(n_windows):
            prior_idx = i * batch_size
            idx = prior_idx + smoothing_window_size * batch_size
            if i == n_windows - 1:
                idx = n_rows
            eff_end = min(idx, n_rows)
            e_s_len = max(0, eff_end - prior_idx)
            if e_s_len < error_buffer:
                continue

            # Shared self.i_anom leaks previously emitted indices inside [prior_idx, eff_end).
            prev_dep = int(known_emit[prior_idx:eff_end].max())
            t_max = max(eff_end - 1, prev_dep)
            if prior_idx < window_size:
                t_max = max(t_max, min(window_size - 1, n_rows - 1))

            if i == 0:
                num_to_ignore = (
                    2 * window_size if n_rows >= 2500 else (window_size if n_rows >= 1800 else 0)
                )
                t_lo = prior_idx + num_to_ignore
            else:
                t_lo = prior_idx + max(0, e_s_len - batch_size)
            t_hi = eff_end - 1
            if t_lo <= t_hi:
                known_emit[t_lo : t_hi + 1] = np.maximum(known_emit[t_lo : t_hi + 1], t_max)

    known = known_emit.copy()
    known[:-1] = np.maximum(known[:-1], known_emit[1:])
    return known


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


def test_changed_binary_score_is_rejected_before_parsing(monkeypatch):
    def unexpected_read(*args, **kwargs):
        pytest.fail("Parsed an unverified CSV")

    monkeypatch.setattr(pd, "read_csv", unexpected_read)
    with pytest.raises(ValueError, match="SHA-256"):
        read_scores(
            _scores(["1"]),
            _hyper_params(["channel_0"]),
            expected_sha256=hashlib.sha256(b"0\n").hexdigest(),
            start=START,
            end=START,
        )


def test_matching_digest_reads_whole_file(tmp_path):
    path = tmp_path / "scores.csv"
    data = b"0\n" * 2350 + b"1\n" + b"0\n" * 140
    path.write_bytes(data)
    with path.open("rb") as scores:
        scores.read(2)
        result = read_scores(
            scores,
            _hyper_params(["channel_0"]),
            expected_sha256=hashlib.sha256(data).hexdigest(),
            start=START,
            end=START + 2490 * STEP,
        )
    pd.testing.assert_frame_equal(result, _expected_index_spans([(2420, 2420)]))


def _read_synthetic_scores(scores: io.BytesIO, hyper_params, **kwargs) -> pd.DataFrame:
    digest = hashlib.sha256(scores.getvalue()).hexdigest()
    return read_scores(scores, hyper_params, expected_sha256=digest, **kwargs)


class TestReadScores:
    def test_constants_match_documented_bounds(self) -> None:
        assert INITIAL_DISCARD_STEPS == 2_350
        assert CAUSAL_DELAY_STEPS == 70
        assert FINAL_DISCARD_STEPS == 140

    def test_alarm_before_2350_disappears(self) -> None:
        scores = _binary_scores(SAMPLE_ROWS, 2, {0: [0, 750], 1: [2_349]})
        result = _read_synthetic_scores(
            scores,
            _hyper_params(["channel_0", "channel_1"]),
            start=START,
            end=START + (SAMPLE_ROWS - 1) * STEP,
        )
        pd.testing.assert_frame_equal(result, _expected_active([]))

    def test_alarm_at_2350_shifts_to_2420(self) -> None:
        scores = _binary_scores(SAMPLE_ROWS, 1, {0: [2_350]})
        result = _read_synthetic_scores(
            scores,
            _hyper_params(["channel_0"]),
            start=START,
            end=START + (SAMPLE_ROWS - 1) * STEP,
        )
        expected = _expected_index_spans([(2_420, 2_420)])
        pd.testing.assert_frame_equal(result, expected)

    def test_streak_crossing_2350_is_clipped_to_2350_and_shifted(self) -> None:
        scores = _binary_scores(SAMPLE_ROWS, 1, {0: [2_348, 2_349, 2_350, 2_351]})
        result = _read_synthetic_scores(
            scores,
            _hyper_params(["channel_0"]),
            start=START,
            end=START + (SAMPLE_ROWS - 1) * STEP,
        )
        expected = _expected_index_spans([(2_420, 2_421)])
        pd.testing.assert_frame_equal(result, expected)

    def test_tail_boundary_keeps_n_minus_141_and_discards_n_minus_140(self) -> None:
        n_rows = SAMPLE_ROWS
        scores_kept = _binary_scores(n_rows, 1, {0: [n_rows - 141]})
        result_kept = _read_synthetic_scores(
            scores_kept,
            _hyper_params(["channel_0"]),
            start=START,
            end=START + (n_rows - 1) * STEP,
        )
        expected_kept = _expected_index_spans([(n_rows - 71, n_rows - 71)])
        pd.testing.assert_frame_equal(result_kept, expected_kept)

        scores_discarded = _binary_scores(n_rows, 1, {0: [n_rows - 140, n_rows - 71, n_rows - 1]})
        result_discarded = _read_synthetic_scores(
            scores_discarded,
            _hyper_params(["channel_0"]),
            start=START,
            end=START + (n_rows - 1) * STEP,
        )
        pd.testing.assert_frame_equal(result_discarded, _expected_active([]))

    def test_streak_crossing_tail_boundary_is_clipped(self) -> None:
        n_rows = SAMPLE_ROWS
        scores = _binary_scores(
            n_rows, 1, {0: [n_rows - 142, n_rows - 141, n_rows - 140, n_rows - 139]}
        )
        result = _read_synthetic_scores(
            scores,
            _hyper_params(["channel_0"]),
            start=START,
            end=START + (n_rows - 1) * STEP,
        )
        expected = _expected_index_spans([(n_rows - 72, n_rows - 71)])
        pd.testing.assert_frame_equal(result, expected)

    @pytest.mark.parametrize("n_rows", [1, 3, 2_350, 2_490])
    def test_too_short_series_returns_empty_table_with_expected_dtypes(self, n_rows: int) -> None:
        scores = _binary_scores(n_rows, 1, {0: range(n_rows)})
        result = _read_synthetic_scores(
            scores,
            _hyper_params(["channel_0"]),
            start=START,
            end=START + (n_rows - 1) * STEP,
        )
        pd.testing.assert_frame_equal(result, _expected_active([]))

    def test_too_short_series_preserves_nanosecond_dtype(self) -> None:
        start_ns = START.as_unit("ns")
        scores = _scores(["1", "1", "1"])
        result = _read_synthetic_scores(
            scores,
            _hyper_params(["channel_0"]),
            start=start_ns,
            end=(START + 2 * STEP).as_unit("ns"),
        )
        pd.testing.assert_frame_equal(result, _expected_active([], unit="ns"))

    def test_minimum_series_with_one_valid_cell(self) -> None:
        n_rows = 2_491  # 2350 + 140 + 1: only cell 2350 (= N - 141) is valid
        scores = _binary_scores(n_rows, 1, {0: range(n_rows)})
        result = _read_synthetic_scores(
            scores,
            _hyper_params(["channel_0"]),
            start=START,
            end=START + (n_rows - 1) * STEP,
        )
        expected = _expected_index_spans([(2_420, 2_420)])
        pd.testing.assert_frame_equal(result, expected)

    def test_builds_closed_active_spans_from_or_of_channels(self) -> None:
        scores = _binary_scores(SAMPLE_ROWS, 2, {0: [2_350], 1: [2_352]})
        hyper_params = _hyper_params(["channel_0", "channel_1"])
        original_hyper_params = dict(hyper_params)

        result = _read_synthetic_scores(
            scores,
            hyper_params,
            start=START,
            end=START + (SAMPLE_ROWS - 1) * STEP,
        )

        expected = _expected_index_spans([(2_420, 2_420), (2_422, 2_422)])
        pd.testing.assert_frame_equal(result, expected)
        assert hyper_params == original_hyper_params

    def test_default_step_and_multichannel_or_merges_adjacent(self) -> None:
        scores = _binary_scores(SAMPLE_ROWS, 2, {0: [2_350], 1: [2_351, 2_353]})
        result = _read_synthetic_scores(
            scores,
            _hyper_params(["channel_0", "channel_1"]),
            start=START,
            end=START + (SAMPLE_ROWS - 1) * STEP,
        )
        expected = _expected_index_spans([(2_420, 2_421), (2_423, 2_423)])
        pd.testing.assert_frame_equal(result, expected)

    @pytest.mark.parametrize("chunk_rows", [100, 500, 2_353, 10_000])
    def test_same_streak_across_different_chunk_rows(self, chunk_rows: int) -> None:
        # Streak rows 2351..2354 crosses chunk boundary when chunk_rows=2353 or 500.
        scores = _binary_scores(
            SAMPLE_ROWS,
            2,
            {0: [2_351, 2_353, 2_354], 1: [2_352, 2_353]},
        )
        result = _read_synthetic_scores(
            scores,
            _hyper_params(["channel_0", "channel_1"]),
            start=START,
            end=START + (SAMPLE_ROWS - 1) * STEP,
            chunk_rows=chunk_rows,
        )
        expected = _expected_index_spans([(2_421, 2_424)])
        pd.testing.assert_frame_equal(result, expected)

    def test_mission2_18s_step(self) -> None:
        start = pd.Timestamp("2001-10-01 00:00:00")
        n_rows = SAMPLE_ROWS
        scores = _binary_scores(n_rows, 1, {0: [2_349, 2_350, 2_351, n_rows - 141, n_rows - 140]})
        result = _read_synthetic_scores(
            scores,
            _hyper_params(["channel_0"]),
            start=start,
            end=start + (n_rows - 1) * MISSION2_STEP,
            step=MISSION2_STEP,
        )
        expected = _expected_index_spans(
            [(2_420, 2_421), (n_rows - 71, n_rows - 71)],
            start=start,
            step=MISSION2_STEP,
        )
        pd.testing.assert_frame_equal(result, expected)

    def test_no_alerts_returns_empty_active_table(self) -> None:
        scores = _binary_scores(SAMPLE_ROWS, 2)
        result = _read_synthetic_scores(
            scores,
            _hyper_params(["channel_0", "channel_1"]),
            start=START,
            end=START + (SAMPLE_ROWS - 1) * STEP,
        )
        pd.testing.assert_frame_equal(result, _expected_active([]))

    def test_accepts_scientific_notation_for_binary_values(self) -> None:
        rows = ["0.000000000000000000e+00,0.000000000000000000e+00"] * SAMPLE_ROWS
        rows[2_350] = "0.000000000000000000e+00,1.000000000000000000e+00"
        result = _read_synthetic_scores(
            _scores(rows),
            _hyper_params(["channel_0", "channel_1"]),
            start=START,
            end=START + (SAMPLE_ROWS - 1) * STEP,
        )
        expected = _expected_index_spans([(2_420, 2_420)])
        pd.testing.assert_frame_equal(result, expected)

    @pytest.mark.parametrize("unit", ["s", "ms", "us", "ns"])
    def test_non_nanosecond_input_resolutions(self, unit: str) -> None:
        start = START.as_unit(unit)
        end = (START + (SAMPLE_ROWS - 1) * STEP).as_unit(unit)
        scores = _binary_scores(SAMPLE_ROWS, 1, {0: [2_350]})
        result = _read_synthetic_scores(
            scores,
            _hyper_params(["channel_0"]),
            start=start,
            end=end,
        )
        out_unit = "ns" if unit == "ns" else "us"
        expected = _expected_index_spans([(2_420, 2_420)], unit=out_unit)
        pd.testing.assert_frame_equal(result, expected)

    @pytest.mark.parametrize(
        ("n_rows", "step"),
        [
            (2_491, STEP),  # minimum length with 1 valid cell
            (2_519, STEP),  # r = N % 70 == 69 (worst-case Route 2 tail overlap)
            (2_520, STEP),  # r = 0 (exact multiple of batch_size)
            (2_541, STEP),  # r = 21 (same residue mod 70 as Mission 1 test)
            (2_591, MISSION2_STEP),  # r = 1 with Mission 2 18 s step
        ],
    )
    def test_assigned_time_never_precedes_known_time_in_either_route(
        self, n_rows: int, step: pd.Timedelta
    ) -> None:
        known_route1 = _simulate_known_step_route1(n_rows)
        known_route2 = _simulate_known_step_route2_multichannel(n_rows)
        end = START + (n_rows - 1) * step

        # Two parity passes test every single cell t in [0, n_rows) as an isolated 1-step alarm.
        observed_cells: list[int] = []
        for parity in (0, 1):
            marked = list(range(parity, n_rows, 2))
            result = _read_synthetic_scores(
                _binary_scores(n_rows, 1, {0: marked}),
                _hyper_params(["channel_0"]),
                start=START,
                end=end,
                step=step,
            )
            kept_marked = [t for t in marked if 2_350 <= t < n_rows - 140]
            assert len(result) == len(kept_marked)

            for original_t, span_start, span_end in zip(
                kept_marked, result["start"], result["end"], strict=True
            ):
                known_time_r1 = START + int(known_route1[original_t]) * step
                known_time_r2 = START + int(known_route2[original_t]) * step
                assert span_start >= known_time_r1
                assert span_start >= known_time_r2
                assert span_end <= end + step - pd.Timedelta("1us")
            observed_cells.extend(kept_marked)

        assert sorted(observed_cells) == list(range(2_350, n_rows - 140))

    def test_route2_tail_overlap_exceeds_70_steps_at_n_minus_140(self) -> None:
        # With N = 2519 (r = 69), cell N - 140 = 2379 can depend on N - 1 = 2518 (139 steps),
        # confirming why discarding t >= N - 140 is necessary for Route 2.
        known_route2 = _simulate_known_step_route2_multichannel(2_519)
        assert known_route2[2_519 - 140] == 2_518
        assert known_route2[2_519 - 140] > (2_519 - 140) + 70
        assert known_route2[2_519 - 141] <= (2_519 - 141) + 70

    def test_too_few_rows_raises_with_expected_and_found(self) -> None:
        scores = _scores(["0", "0"])
        with pytest.raises(ValueError, match=r"(?i)expected 4 rows.*found 2"):
            _read_synthetic_scores(
                scores,
                _hyper_params(["channel_0"]),
                start=START,
                end=START + 3 * STEP,
            )

    def test_too_many_rows_raises_with_expected_and_found(self) -> None:
        scores = _scores(["0", "0", "0", "0"])
        with pytest.raises(ValueError, match=r"(?i)expected 3 rows.*found 4"):
            _read_synthetic_scores(
                scores,
                _hyper_params(["channel_0"]),
                start=START,
                end=START + 2 * STEP,
            )

    def test_too_few_columns_raises_with_expected_and_found(self) -> None:
        scores = _scores(["1", "0"])
        with pytest.raises(ValueError, match=r"(?i)expected 2 columns.*found 1"):
            _read_synthetic_scores(
                scores,
                _hyper_params(["channel_0", "channel_1"]),
                start=START,
                end=START + STEP,
            )

    def test_too_many_columns_raises_with_expected_and_found(self) -> None:
        scores = _scores(["1,0", "0,0"])
        with pytest.raises(ValueError, match=r"(?i)expected 1 columns.*found 2"):
            _read_synthetic_scores(
                scores,
                _hyper_params(["channel_0"]),
                start=START,
                end=START + STEP,
            )

    @pytest.mark.parametrize("value", ["2", "-1", "0.5", "x", "nan", "inf", ""])
    def test_non_binary_value_raises_with_expected_and_found(self, value: str) -> None:
        scores = _scores([f"0,{value}", "1,0"])
        with pytest.raises(ValueError, match="(?i)expected 0 or 1|convert"):
            _read_synthetic_scores(
                scores,
                _hyper_params(["channel_0", "channel_1"]),
                start=START,
                end=START + STEP,
            )

    def test_non_integer_number_of_steps_raises(self) -> None:
        scores = _scores(["0", "0"])
        with pytest.raises(ValueError, match="step"):
            _read_synthetic_scores(
                scores,
                _hyper_params(["channel_0"]),
                start=START,
                end=START + pd.Timedelta("45s"),
            )

    def test_end_before_start_raises(self) -> None:
        scores = _scores(["0"])
        with pytest.raises(ValueError, match="end"):
            _read_synthetic_scores(
                scores,
                _hyper_params(["channel_0"]),
                start=START,
                end=START - STEP,
            )

    @pytest.mark.parametrize("step", [pd.Timedelta("0s"), pd.Timedelta("-30s")])
    def test_non_positive_step_raises(self, step: pd.Timedelta) -> None:
        scores = _scores(["0"])
        with pytest.raises(ValueError, match="step"):
            _read_synthetic_scores(
                scores,
                _hyper_params(["channel_0"]),
                start=START,
                end=START,
                step=step,
            )
