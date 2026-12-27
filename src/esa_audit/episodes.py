"""Alarm episodes, notification windows, and event matching."""

from __future__ import annotations

import heapq
from bisect import bisect_left, bisect_right

import numpy as np
import pandas as pd


def _validate_datetime_series(series: pd.Series, name: str) -> np.ndarray:
    """Validate a timezone-naive datetime64 Series and return its NumPy array."""
    if getattr(series.dtype, "tz", None) is not None:
        raise ValueError(f"{name} must be timezone-naive datetime64, got {series.dtype}")
    if not pd.api.types.is_datetime64_dtype(series.dtype):
        raise ValueError(f"{name} must have datetime64 dtype, got {series.dtype}")
    arr = series.to_numpy(copy=False)
    if len(arr) > 0 and np.isnat(arr).any():
        raise ValueError(f"{name} contains NaT values")
    return arr


def _validate_interval_bounds(
    starts: np.ndarray,
    ends: np.ndarray,
    start_name: str = "start",
    end_name: str = "end",
) -> None:
    """Ensure every closed interval satisfies start <= end."""
    if len(starts) > 0 and (starts > ends).any():
        raise ValueError(f"Found interval with {start_name} > {end_name}")


def _timedelta_to_unit_int64(td: pd.Timedelta, unit: str) -> int:
    """Convert a pandas Timedelta to an integer count of the given datetime64 unit."""
    return int(np.timedelta64(td.to_timedelta64(), unit).astype(np.int64))


def merge_intervals(active: pd.DataFrame) -> pd.DataFrame:
    """Merge overlapping and touching closed active spans into sorted disjoint spans."""
    starts = _validate_datetime_series(active["start"], "active['start']")
    ends = _validate_datetime_series(active["end"], "active['end']")
    common_dtype = np.result_type(starts.dtype, ends.dtype)

    if len(starts) == 0:
        return pd.DataFrame(
            {
                "start": pd.Series(dtype=common_dtype),
                "end": pd.Series(dtype=common_dtype),
            }
        )

    s_arr = starts.astype(common_dtype, copy=False)
    e_arr = ends.astype(common_dtype, copy=False)
    _validate_interval_bounds(s_arr, e_arr)

    s_int = s_arr.view(np.int64)
    e_int = e_arr.view(np.int64)

    order = np.argsort(s_int, kind="mergesort")
    s_sorted = s_int[order]
    e_sorted = e_int[order]

    running_max_end = np.maximum.accumulate(e_sorted)
    is_new = np.empty(len(s_sorted), dtype=bool)
    is_new[0] = True
    is_new[1:] = s_sorted[1:] > running_max_end[:-1]

    new_indices = np.flatnonzero(is_new)
    end_indices = np.empty(len(new_indices), dtype=np.intp)
    end_indices[:-1] = new_indices[1:] - 1
    end_indices[-1] = len(s_sorted) - 1

    merged_s = s_sorted[new_indices].view(common_dtype)
    merged_e = running_max_end[end_indices].view(common_dtype)
    return pd.DataFrame({"start": merged_s, "end": merged_e})


def build_notifications(
    active: pd.DataFrame,
    *,
    gap: pd.Timedelta,
    wait: pd.Timedelta,
    max_duration: pd.Timedelta,
) -> pd.DataFrame:
    """Group active spans into episodes and emit causal notification windows."""
    gap_td = pd.Timedelta(gap)
    wait_td = pd.Timedelta(wait)
    max_dur_td = pd.Timedelta(max_duration)

    if pd.isna(gap_td) or pd.isna(wait_td) or pd.isna(max_dur_td):
        raise ValueError("gap, wait, and max_duration must not be NaT")
    if gap_td < pd.Timedelta(0):
        raise ValueError(f"gap must be >= 0, got {gap_td}")
    # With no wait, a decision at max_duration would need to know if the alarm continues.
    if wait_td <= pd.Timedelta(0):
        raise ValueError(f"wait must be > 0, got {wait_td}")
    if max_dur_td <= wait_td:
        raise ValueError(f"max_duration must be > wait, got {max_dur_td} <= {wait_td}")

    merged = merge_intervals(active)
    common_dtype = np.result_type(
        merged["start"].dtype,
        merged["end"].dtype,
        gap_td.to_timedelta64().dtype,
        wait_td.to_timedelta64().dtype,
        max_dur_td.to_timedelta64().dtype,
    )

    if merged.empty:
        return pd.DataFrame(
            {
                "notification_id": pd.Series(dtype=np.int64),
                "episode_id": pd.Series(dtype=np.int64),
                "window_start": pd.Series(dtype=common_dtype),
                "decision_time": pd.Series(dtype=common_dtype),
            }
        )

    unit = np.datetime_data(common_dtype)[0]
    m_s = merged["start"].to_numpy(dtype=common_dtype, copy=False).view(np.int64)
    m_e = merged["end"].to_numpy(dtype=common_dtype, copy=False).view(np.int64)

    gap_i = _timedelta_to_unit_int64(gap_td, unit)
    wait_i = _timedelta_to_unit_int64(wait_td, unit)
    max_dur_i = _timedelta_to_unit_int64(max_dur_td, unit)

    is_new_ep = np.empty(len(m_s), dtype=bool)
    is_new_ep[0] = True
    is_new_ep[1:] = (m_s[1:] - m_e[:-1]) > gap_i

    ep_starts = np.flatnonzero(is_new_ep)
    ep_ends = np.empty(len(ep_starts), dtype=np.intp)
    ep_ends[:-1] = ep_starts[1:]
    ep_ends[-1] = len(m_s)

    m_s_list = m_s.tolist()
    m_e_list = m_e.tolist()

    ep_ids: list[int] = []
    w_starts: list[int] = []
    d_times: list[int] = []

    for ep_id, (a, b) in enumerate(zip(ep_starts.tolist(), ep_ends.tolist(), strict=True)):
        ep_end_t = m_e_list[b - 1]
        w_start = m_s_list[a]
        span_idx = a

        while True:
            ep_ids.append(ep_id)
            w_starts.append(w_start)
            d_times.append(w_start + wait_i)

            next_t = w_start + max_dur_i
            if ep_end_t <= next_t:
                break

            span_idx = bisect_right(m_e_list, next_t, span_idx, b)
            span_start = m_s_list[span_idx]
            w_start = max(next_t, span_start)

    n_notifs = len(ep_ids)
    return pd.DataFrame(
        {
            "notification_id": np.arange(n_notifs, dtype=np.int64),
            "episode_id": np.array(ep_ids, dtype=np.int64),
            "window_start": np.array(w_starts, dtype=np.int64).view(common_dtype),
            "decision_time": np.array(d_times, dtype=np.int64).view(common_dtype),
        }
    )


def match_notifications(
    notifications: pd.DataFrame,
    active: pd.DataFrame,
    intervals: pd.DataFrame,
) -> pd.DataFrame:
    """Associate notifications with events active during [window_start, decision_time]."""
    win_s_raw = _validate_datetime_series(
        notifications["window_start"], "notifications['window_start']"
    )
    win_e_raw = _validate_datetime_series(
        notifications["decision_time"], "notifications['decision_time']"
    )
    int_s_raw = _validate_datetime_series(intervals["start"], "intervals['start']")
    int_e_raw = _validate_datetime_series(intervals["end"], "intervals['end']")

    merged_active = merge_intervals(active)

    common_dtype = np.result_type(
        win_s_raw.dtype,
        win_e_raw.dtype,
        merged_active["start"].dtype,
        merged_active["end"].dtype,
        int_s_raw.dtype,
        int_e_raw.dtype,
    )

    win_s_arr = win_s_raw.astype(common_dtype, copy=False)
    win_e_arr = win_e_raw.astype(common_dtype, copy=False)
    _validate_interval_bounds(win_s_arr, win_e_arr, "window_start", "decision_time")

    int_s_arr = int_s_raw.astype(common_dtype, copy=False)
    int_e_arr = int_e_raw.astype(common_dtype, copy=False)
    _validate_interval_bounds(int_s_arr, int_e_arr)

    event_id_dtype = intervals["event_id"].dtype
    if notifications.empty or merged_active.empty or intervals.empty:
        return pd.DataFrame(
            {
                "notification_id": pd.Series(dtype=np.int64),
                "event_id": pd.Series(dtype=event_id_dtype),
            }
        )

    act_s = merged_active["start"].to_numpy(dtype=common_dtype, copy=False).view(np.int64)
    act_e = merged_active["end"].to_numpy(dtype=common_dtype, copy=False).view(np.int64)

    win_s = win_s_arr.view(np.int64)
    win_e = win_e_arr.view(np.int64)
    nids = notifications["notification_id"].to_numpy(dtype=np.int64, copy=False)

    n_order = np.argsort(win_s, kind="mergesort")
    win_s = win_s[n_order]
    win_e = win_e[n_order]
    nids = nids[n_order]

    act_lo = np.searchsorted(act_e, win_s, side="left")
    act_hi = np.searchsorted(act_s, win_e, side="right")
    has_active = act_lo < act_hi

    if not has_active.any():
        return pd.DataFrame(
            {
                "notification_id": pd.Series(dtype=np.int64),
                "event_id": pd.Series(dtype=event_id_dtype),
            }
        )

    win_s_list = win_s[has_active].tolist()
    win_e_list = win_e[has_active].tolist()
    nids_list = nids[has_active].tolist()
    act_lo_list = act_lo[has_active].tolist()
    act_hi_list = act_hi[has_active].tolist()

    int_s = int_s_arr.view(np.int64)
    int_e = int_e_arr.view(np.int64)
    int_eids = intervals["event_id"].to_numpy(copy=False)

    i_order = np.argsort(int_s, kind="mergesort")
    int_s_list = int_s[i_order].tolist()
    int_e_list = int_e[i_order].tolist()
    int_eids_list = int_eids[i_order].tolist()

    act_s_list = act_s.tolist()
    act_e_list = act_e.tolist()

    n_intervals = len(int_s_list)
    p = 0
    open_intervals: list[tuple[int, int, object]] = []
    matched_nids: list[int] = []
    matched_eids: list[object] = []

    for nid, ws, we, a_lo, a_hi in zip(
        nids_list, win_s_list, win_e_list, act_lo_list, act_hi_list, strict=True
    ):
        while p < n_intervals and int_s_list[p] <= we:
            ie = int_e_list[p]
            if ie >= ws:
                heapq.heappush(open_intervals, (ie, int_s_list[p], int_eids_list[p]))
            p += 1

        while open_intervals and open_intervals[0][0] < ws:
            heapq.heappop(open_intervals)

        if not open_intervals:
            continue

        seen: set[object] = set()
        for ie, is_, eid in open_intervals:
            if is_ > we or eid in seen:
                continue
            ov_s = max(is_, ws)
            ov_e = min(ie, we)
            k = bisect_left(act_e_list, ov_s, a_lo, a_hi)
            if k < a_hi and act_s_list[k] <= ov_e:
                seen.add(eid)
                matched_nids.append(nid)
                matched_eids.append(eid)

    if not matched_nids:
        return pd.DataFrame(
            {
                "notification_id": pd.Series(dtype=np.int64),
                "event_id": pd.Series(dtype=event_id_dtype),
            }
        )

    result = pd.DataFrame(
        {
            "notification_id": np.array(matched_nids, dtype=np.int64),
            "event_id": pd.Series(matched_eids, dtype=event_id_dtype),
        }
    )
    return result.sort_values(["notification_id", "event_id"], kind="mergesort").reset_index(
        drop=True
    )
