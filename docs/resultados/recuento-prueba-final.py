"""Independent recount of the ESA-ADB Audit final test.

Recomputes episodes, notifications, event matches, simple descriptors, Memory A
with contrast, controls, 2,000 seeded random draws, and the Mission1 verdict
from SMED alarm Parquets, raw channel Parquets, and CSV labels, without
importing anything from ``src/esa_audit``.

Usage:
    Final test recount (requires an explicit folder containing run.json):
        uv run python docs/resultados/recuento-prueba-final.py --data DATA_DIR --final FINAL_DIR

    Training validation (the two published training windows only):
        uv run python docs/resultados/recuento-prueba-final.py --data DATA_DIR --validate-training --smed SMED_DIR
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import heapq
import json
import math
import random
import sys
import time
from bisect import bisect_right
from ctypes import wintypes
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa

HOUR = pd.Timedelta("1h")
DAY = pd.Timedelta("1D")
TICK = pd.Timedelta("1us")

# Frozen real-test parameters (verified against docs/protocol/final-test.json).
FROZEN = {
    "gap": HOUR,
    "wait": 6 * HOUR,
    "max_duration": 24 * HOUR,
    "window": 9 * HOUR,
    "reference": 168 * HOUR,
    "threshold": 0.5,
    "contrast": True,
    "cooldowns": (DAY, 3 * DAY, 7 * DAY),
    "seed": 0,
    "random_repeats": 2000,
}
TIE = 1e-9
LAGS_HOURS = (0, 2, 24, 72, 168)
MAIN_MISSION = "mission1"
MIN_ALERTED = 10
MAX_LOST = 1

CATEGORY_MAP = {
    "Anomaly": "anomaly",
    "Rare Event": "rare",
    "Communication Gap": "gap",
    "Invalid Segment": "invalid",
}
TEST_START = {"mission1": pd.Timestamp("2007-01-01"), "mission2": pd.Timestamp("2001-10-01")}
STEP = {"mission1": pd.Timedelta("30s"), "mission2": pd.Timedelta("18s")}
TRAINING_WINDOWS = {
    "mission1": (
        pd.Timestamp("2000-01-01"),
        pd.Timestamp("2005-01-01"),
        pd.Timestamp("2007-01-01"),
    ),
    "mission2": (
        pd.Timestamp("2000-01-01"),
        pd.Timestamp("2001-04-01"),
        pd.Timestamp("2001-10-01"),
    ),
}
DEFAULT_PROTOCOL = Path(__file__).resolve().parents[1] / "protocol" / "final-test.json"


def peak_memory_mb() -> float:
    """Return peak working set / RSS of this process in MB."""
    if sys.platform == "win32":

        class PMC(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        counters = PMC(cb=ctypes.sizeof(PMC))
        ok = psapi.GetProcessMemoryInfo(
            k32.GetCurrentProcess(), ctypes.byref(counters), counters.cb
        )
        return counters.PeakWorkingSetSize / 1e6 if ok else 0.0
    import resource

    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e3


def ts_int(ts: pd.Timestamp, unit: str) -> int:
    return int(np.datetime64(ts, unit).astype(np.int64))


def td_int(td: pd.Timedelta, unit: str) -> int:
    return int(np.timedelta64(td.to_timedelta64(), unit).astype(np.int64))


def sha256_file(path: Path) -> str:
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def merge_closed(starts: np.ndarray, ends: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Merge overlapping or touching closed spans into sorted disjoint spans."""
    if len(starts) == 0:
        return starts[:0].copy(), ends[:0].copy()
    if (starts > ends).any():
        raise ValueError("Found interval with start > end")
    order = np.argsort(starts, kind="mergesort")
    s, e = starts[order], ends[order]
    running_end = np.maximum.accumulate(e)
    is_new = np.ones(len(s), dtype=bool)
    is_new[1:] = s[1:] > running_end[:-1]
    idx = np.flatnonzero(is_new)
    end_idx = np.append(idx[1:] - 1, len(s) - 1)
    return s[idx], running_end[end_idx]


def overlapping_rares(events: pd.DataFrame, intervals: pd.DataFrame) -> set[str]:
    """Return rare event IDs whose target-channel intervals touch any anomaly interval."""
    rare_ids = set(events.loc[events["category"] == "rare", "event_id"])
    fault_ids = set(events.loc[events["category"] == "anomaly", "event_id"])
    f_iv = intervals.loc[intervals["event_id"].isin(fault_ids)]
    r_iv = intervals.loc[intervals["event_id"].isin(rare_ids)]
    if f_iv.empty or r_iv.empty:
        return set()
    ms, me = merge_closed(
        f_iv["start"].to_numpy("datetime64[us]").view(np.int64),
        f_iv["end"].to_numpy("datetime64[us]").view(np.int64),
    )
    rs = r_iv["start"].to_numpy("datetime64[us]").view(np.int64)
    re = r_iv["end"].to_numpy("datetime64[us]").view(np.int64)
    pos = np.searchsorted(me, rs, side="left")
    touches = (pos < len(ms)) & (ms[np.minimum(pos, len(ms) - 1)] <= re)
    return set(r_iv.loc[touches, "event_id"])


def load_mission(
    mission_dir: Path, cut: pd.Timestamp, end: pd.Timestamp, *, compute_hashes: bool = True
) -> tuple[list[str], pd.DataFrame, pd.DataFrame, set[str], set[str], dict[str, str]]:
    """Read target channels and labels, keeping events starting strictly before end."""
    csv_names = ("channels.csv", "labels.csv", "anomaly_types.csv")
    hashes = {n: sha256_file(mission_dir / n) for n in csv_names} if compute_hashes else {}

    ch_df = pd.read_csv(mission_dir / "channels.csv")
    channels = ch_df.loc[ch_df["Target"] == "YES", "Channel"].tolist()
    labels = pd.read_csv(mission_dir / "labels.csv")
    types = pd.read_csv(mission_dir / "anomaly_types.csv")

    if types["ID"].duplicated().any():
        raise ValueError(f"{mission_dir.name}: duplicate ID in anomaly_types.csv")
    if (~types["Category"].isin(CATEGORY_MAP)).any():
        raise ValueError(f"{mission_dir.name}: unknown category in anomaly_types.csv")

    filt = labels.loc[labels["Channel"].isin(set(channels))].copy()
    if filt.empty:
        empty_ev = pd.DataFrame(
            columns=["event_id", "category", "event_class", "subclass", "start", "end", "split"]
        )
        return (
            channels,
            empty_ev,
            pd.DataFrame(columns=["event_id", "channel", "start", "end"]),
            set(),
            set(),
            hashes,
        )

    for src, dst in (("StartTime", "start"), ("EndTime", "end")):
        filt[dst] = pd.to_datetime(filt[src], format="mixed", utc=True).dt.tz_localize(None)
    if filt[["start", "end"]].isna().any(axis=None) or (filt["end"] < filt["start"]).any():
        raise ValueError(f"{mission_dir.name}: invalid timestamps in labels.csv")

    # Keep all target-channel rows of events whose first target-channel start is < end.
    filt = filt.loc[filt.groupby("ID")["start"].transform("min") < end].copy()

    # Preserve first-seen ID order in labels.csv (matches manifest.py tie-breaking order).
    spans = (
        filt.groupby("ID", sort=False, as_index=False)
        .agg(start=("start", "min"), end=("end", "max"))
        .rename(columns={"ID": "event_id"})
    )
    meta = types[["ID", "Category", "Class", "Subclass"]].rename(
        columns={
            "ID": "event_id",
            "Category": "category",
            "Class": "event_class",
            "Subclass": "subclass",
        }
    )
    meta["category"] = meta["category"].map(CATEGORY_MAP)
    events = spans.merge(meta, on="event_id", how="left", validate="one_to_one")
    if events["category"].isna().any():
        raise ValueError(f"{mission_dir.name}: missing event type in anomaly_types.csv")

    events["split"] = np.where(events["start"] >= cut, "test", "train")
    events = events[["event_id", "category", "event_class", "subclass", "start", "end", "split"]]
    intervals = (
        filt.loc[filt["start"] < end, ["ID", "Channel", "start", "end"]]
        .rename(columns={"ID": "event_id", "Channel": "channel"})
        .reset_index(drop=True)
    )

    rares = events.loc[events["category"] == "rare"]
    first_end = rares.groupby("event_class", dropna=True)["end"].min()
    test_rares = rares.loc[rares["split"] == "test"]
    prior = test_rares["event_class"].map(first_end)
    known_rare = set(test_rares.loc[prior.notna() & (prior < test_rares["start"]), "event_id"])
    return channels, events, intervals, known_rare, overlapping_rares(events, intervals), hashes


def build_notifications(
    active: pd.DataFrame, cut: pd.Timestamp, end: pd.Timestamp, params: dict[str, Any]
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Merge spans, group episodes (gap <= 1h joins), and emit causal notifications."""
    spans = active.loc[active["start"] < end, ["start", "end"]].copy()
    if spans.empty:
        notes = pd.DataFrame(
            {
                "notification_id": pd.Series(dtype=np.int64),
                "episode_id": pd.Series(dtype=np.int64),
                "window_start": pd.Series(dtype="datetime64[us]"),
                "decision_time": pd.Series(dtype="datetime64[us]"),
            }
        )
        empty_act = pd.DataFrame(
            {"start": pd.Series(dtype="datetime64[us]"), "end": pd.Series(dtype="datetime64[us]")}
        )
        return notes, empty_act

    spans["start"] = spans["start"].astype("datetime64[us]")
    spans["end"] = spans["end"].astype("datetime64[us]").clip(upper=end - TICK)
    ms_i, me_i = merge_closed(
        spans["start"].to_numpy("datetime64[us]").view(np.int64),
        spans["end"].to_numpy("datetime64[us]").view(np.int64),
    )
    merged = pd.DataFrame(
        {"start": ms_i.view("datetime64[us]"), "end": me_i.view("datetime64[us]")}
    )

    gap_us = td_int(params["gap"], "us")
    wait_us = td_int(params["wait"], "us")
    max_us = td_int(params["max_duration"], "us")

    # Consecutive spans separated by <= gap belong to the same episode.
    new_ep = np.ones(len(ms_i), dtype=bool)
    new_ep[1:] = (ms_i[1:] - me_i[:-1]) > gap_us
    ep_starts = np.flatnonzero(new_ep).tolist()
    ep_ends = ep_starts[1:] + [len(ms_i)]
    ms_list, me_list = ms_i.tolist(), me_i.tolist()

    rows: list[tuple[int, int, int]] = []
    for ep_id, (a, b) in enumerate(zip(ep_starts, ep_ends, strict=True)):
        ep_end, w_start, idx = me_list[b - 1], ms_list[a], a
        while True:
            rows.append((ep_id, w_start, w_start + wait_us))
            next_t = w_start + max_us
            if ep_end <= next_t:
                break
            idx = bisect_right(me_list, next_t, idx, b)
            w_start = max(next_t, ms_list[idx])

    notes = pd.DataFrame(
        {
            "notification_id": np.arange(len(rows), dtype=np.int64),
            "episode_id": np.array([r[0] for r in rows], dtype=np.int64),
            "window_start": np.array([r[1] for r in rows], dtype=np.int64).view("datetime64[us]"),
            "decision_time": np.array([r[2] for r in rows], dtype=np.int64).view("datetime64[us]"),
        }
    )
    keep = (notes["decision_time"] >= cut) & (notes["decision_time"] < end)
    return notes.loc[keep].reset_index(drop=True), merged


def match_notifications(
    notes: pd.DataFrame, merged_active: pd.DataFrame, intervals: pd.DataFrame
) -> pd.DataFrame:
    """Match notifications to events via 3-way closed overlap with original active spans."""
    if notes.empty or merged_active.empty or intervals.empty:
        return pd.DataFrame(
            {"notification_id": pd.Series(dtype=np.int64), "event_id": pd.Series(dtype="object")}
        )

    act_s = merged_active["start"].to_numpy("datetime64[us]").view(np.int64)
    act_e = merged_active["end"].to_numpy("datetime64[us]").view(np.int64)
    iv_s = intervals["start"].to_numpy("datetime64[us]").view(np.int64)
    iv_e = intervals["end"].to_numpy("datetime64[us]").view(np.int64)
    iv_id = intervals["event_id"].to_numpy()
    order = np.argsort(iv_s, kind="mergesort")
    iv_s, iv_e, iv_id = iv_s[order], iv_e[order], iv_id[order]

    pairs: list[tuple[int, str]] = []
    for nid, ws, we in zip(
        notes["notification_id"].astype(int).tolist(),
        notes["window_start"].to_numpy("datetime64[us]").view(np.int64).tolist(),
        notes["decision_time"].to_numpy("datetime64[us]").view(np.int64).tolist(),
        strict=True,
    ):
        a_lo = int(np.searchsorted(act_e, ws, side="left"))
        a_hi = int(np.searchsorted(act_s, we, side="right"))
        i_hi = int(np.searchsorted(iv_s, we, side="right"))
        if a_lo >= a_hi or i_hi == 0:
            continue
        mask = iv_e[:i_hi] >= ws
        if not mask.any():
            continue
        cs, ce, cid = iv_s[:i_hi][mask], iv_e[:i_hi][mask], iv_id[:i_hi][mask]
        found: set[str] = set()
        for k in range(a_lo, a_hi):
            left, right = max(int(act_s[k]), ws), min(int(act_e[k]), we)
            found.update(cid[(cs <= right) & (ce >= left)].tolist())
        pairs.extend((nid, eid) for eid in sorted(found))

    if not pairs:
        return pd.DataFrame(
            {"notification_id": pd.Series(dtype=np.int64), "event_id": pd.Series(dtype="object")}
        )
    return (
        pd.DataFrame(pairs, columns=["notification_id", "event_id"])
        .sort_values(["notification_id", "event_id"], kind="mergesort")
        .reset_index(drop=True)
    )


def valid_hours(
    events: pd.DataFrame, intervals: pd.DataFrame, cut: pd.Timestamp, end: pd.Timestamp
) -> float:
    """Return hours in [cut, end) outside gap and invalid annotations."""
    bad = intervals.loc[
        intervals["event_id"].isin(
            events.loc[events["category"].isin(["gap", "invalid"]), "event_id"]
        )
    ]
    total = (end - cut) / HOUR
    if bad.empty:
        return float(total)
    ms, me = merge_closed(
        bad["start"].to_numpy("datetime64[us]").view(np.int64),
        bad["end"].to_numpy("datetime64[us]").view(np.int64),
    )
    left = np.maximum(ms, ts_int(cut, "us"))
    right = np.minimum(me + 1, ts_int(end, "us"))
    return float(total - int(np.maximum(0, right - left).sum()) / 3_600_000_000.0)


def history_candidates(
    events: pd.DataFrame, intervals: pd.DataFrame, cut: pd.Timestamp, params: dict[str, Any]
) -> list[tuple[str, pd.Timestamp, str]]:
    """Collect candidate pre-cut (key, time, label) examples for Memory A."""
    past_ev = events.loc[events["end"] < cut]
    past_iv = intervals.loc[intervals["event_id"].isin(past_ev["event_id"])]
    past_overlap = overlapping_rares(past_ev, past_iv)
    by_event = {eid: grp for eid, grp in past_iv.groupby("event_id", sort=False)}
    offsets = [params["wait"] + lag * HOUR for lag in LAGS_HOURS]
    window = params["window"]

    out: list[tuple[str, pd.Timestamp, str]] = []
    for row in past_ev.itertuples(index=False):
        if row.category == "anomaly":
            label = "anomaly"
        elif row.category == "rare" and row.event_id not in past_overlap:
            label = "normal"
        else:
            continue
        spans = by_event[row.event_id]
        sp_s, sp_e = (
            spans["start"].to_numpy("datetime64[us]"),
            spans["end"].to_numpy("datetime64[us]"),
        )
        for offset in offsets:
            t = row.start + offset
            if (
                t < cut
                and (
                    (sp_s <= np.datetime64(t, "us")) & (sp_e > np.datetime64(t - window, "us"))
                ).any()
            ):
                suffix = f"{offset // HOUR}h" if offset % HOUR == pd.Timedelta(0) else str(offset)
                out.append((f"{row.event_id}@{suffix}", t, label))
    return out


def compute_descriptors(
    mission_dir: Path,
    channels: list[str],
    intervals: pd.DataFrame,
    events: pd.DataFrame,
    *,
    history_start: pd.Timestamp,
    cut: pd.Timestamp,
    end: pd.Timestamp,
    step: pd.Timedelta,
    times: set[pd.Timestamp],
    params: dict[str, Any],
    compute_hashes: bool = True,
) -> tuple[dict[pd.Timestamp, np.ndarray], dict[str, str]]:
    """Compute causal simple descriptors one channel at a time to keep RAM low."""
    sorted_times = sorted(times)
    vectors = {t: np.full((len(channels), 3), np.nan, dtype=np.float64) for t in sorted_times}

    g0 = ts_int(history_start, "ns")
    step_ns = td_int(step, "ns")
    n_grid = int((end - history_start) // step)

    def idx_right(ts: pd.Timestamp) -> int:
        return max(0, min(n_grid, (ts_int(ts, "ns") - g0) // step_ns + 1))

    def idx_left(ts: pd.Timestamp, limit: int) -> int:
        return max(0, min(limit, (ts_int(ts, "ns") - g0 + step_ns - 1) // step_ns))

    cut_idx = idx_left(cut, n_grid)
    win, ref = params["window"], params["reference"]
    bounds = [(t, idx_right(t - win - ref), idx_right(t - win), idx_right(t)) for t in sorted_times]

    confirmed = intervals.loc[
        intervals["event_id"].isin(events.loc[events["end"] < cut, "event_id"])
    ]
    iv_by_ch = {ch: grp for ch, grp in confirmed.groupby("channel", sort=False)}

    ch_hashes: dict[str, str] = {}
    for ch_idx, ch_name in enumerate(channels):
        path = mission_dir / "channels" / f"{ch_name}.parquet"
        if compute_hashes:
            with path.open("rb") as fh:
                ch_hashes[f"channels/{ch_name}.parquet"] = hashlib.file_digest(
                    fh, "sha256"
                ).hexdigest()
                fh.seek(0)
                raw = pd.read_parquet(
                    fh,
                    columns=["timestamp", "value"],
                    filters=[("timestamp", "<", end)],
                    use_threads=False,
                )
        else:
            raw = pd.read_parquet(
                path,
                columns=["timestamp", "value"],
                filters=[("timestamp", "<", end)],
                use_threads=False,
            )
        if not raw["timestamp"].is_monotonic_increasing:
            raise ValueError(f"{mission_dir.name}/{ch_name}: timestamps are not monotonic")

        dedup = raw.drop_duplicates("timestamp", keep="last")
        ts_ns = dedup["timestamp"].to_numpy("datetime64[ns]").view(np.int64)
        vals = dedup["value"].to_numpy(np.float32)
        del raw, dedup

        # Forward-fill onto uniform [history_start, end) grid as float32 (matches grid.py).
        lo = np.clip((ts_ns - g0 + step_ns - 1) // step_ns, 0, n_grid)
        grid_vals = np.empty(n_grid, dtype=np.float32)
        lead = int(lo[0]) if len(lo) else n_grid
        grid_vals[:lead] = np.nan
        if len(lo):
            grid_vals[lead:] = np.repeat(vals, np.diff(lo, append=n_grid))
        del ts_ns, vals, lo
        pa.default_memory_pool().release_unused()

        # Scale per channel: population std of unannotated pre-cut cells, fallback 1.0.
        past = grid_vals[:cut_idx]
        ann = np.zeros(cut_idx, dtype=bool)
        if ch_name in iv_by_ch:
            for row in iv_by_ch[ch_name].itertuples(index=False):
                ann[idx_left(row.start, cut_idx) : min(cut_idx, idx_right(row.end))] = True
        clean = past[~ann & ~np.isnan(past)].astype(np.float64)
        if len(clean) == 0:
            raise ValueError(f"{mission_dir.name}/{ch_name}: no valid unannotated pre-cut cells")
        scale = float(clean.std()) or 1.0
        del ann, clean

        smooth = 0.01 * scale
        for t, a, b, c in bounds:
            r_raw, w_raw = grid_vals[a:b], grid_vals[b:c]
            r = r_raw[~np.isnan(r_raw)].astype(np.float64)
            w = w_raw[~np.isnan(w_raw)].astype(np.float64)
            if not len(r) or not len(w):
                continue
            dev = w - r.mean()
            peak = dev[np.abs(dev).argmax()]
            mean_z, peak_z = dev.mean() / scale, peak / scale
            vectors[t][ch_idx, 0] = float(np.sign(mean_z) * np.log1p(abs(mean_z)))
            vectors[t][ch_idx, 1] = float(np.sign(peak_z) * np.log1p(abs(peak_z)))
            vectors[t][ch_idx, 2] = float(np.log((w.std() + smooth) / (r.std() + smooth)))
        del grid_vals

    return {t: vec.ravel() for t, vec in vectors.items()}, ch_hashes


def run_memory(
    notes: pd.DataFrame,
    matches: pd.DataFrame,
    events: pd.DataFrame,
    candidates: list[tuple[str, pd.Timestamp, str]],
    vectors: dict[pd.Timestamp, np.ndarray],
    params: dict[str, Any],
) -> pd.DataFrame:
    """Replay Memory A with contrast chronologically with delayed operator feedback."""
    keys, vecs, is_norm = [], [], []
    for key, t, label in candidates:
        if np.isfinite(vectors[t]).all():
            keys.append(key)
            vecs.append(vectors[t])
            is_norm.append(label == "normal")

    ev_lookup = {r.event_id: (r.category, r.end) for r in events.itertuples(index=False)}
    matched: dict[int, list[str]] = {}
    for r in matches.itertuples(index=False):
        matched.setdefault(int(r.notification_id), []).append(r.event_id)

    raw_nids = notes["notification_id"].astype(int).tolist()
    dtimes = notes["decision_time"].tolist()
    time_of = dict(zip(raw_nids, dtimes, strict=True))
    order = sorted(zip(dtimes, raw_nids, strict=True))

    mat = np.stack(vecs) if vecs else None
    norm_mask = np.array(is_norm, dtype=bool) if vecs else None
    dirty = False
    pending: list[tuple[pd.Timestamp, int, str]] = []
    decisions: dict[int, tuple[bool, str | None]] = {}
    threshold, contrast = params["threshold"], params["contrast"]

    for dtime, nid in order:
        while pending and pending[0][0] < dtime:
            _, fb_nid, fb_label = heapq.heappop(pending)
            fb_vec = vectors[time_of[fb_nid]]
            if np.isfinite(fb_vec).all():
                keys.append(f"notification:{fb_nid}")
                vecs.append(fb_vec)
                is_norm.append(fb_label == "normal")
                dirty = True
        if dirty:
            mat, norm_mask, dirty = np.stack(vecs), np.array(is_norm, dtype=bool), False

        vec = vectors[dtime]
        emit, reason = True, None
        if np.isfinite(vec).all() and mat is not None and norm_mask is not None and norm_mask.any():
            diff = mat - vec
            dists = np.sqrt(np.vecdot(diff, diff)) / math.sqrt(vec.size)
            to_norm = np.where(norm_mask, dists, np.inf)
            nearest = int(to_norm.argmin())
            d_norm = float(to_norm[nearest])
            if d_norm <= threshold:
                d_anom = float(np.where(norm_mask, np.inf, dists).min())
                if not contrast or d_norm < d_anom - TIE:
                    emit, reason = False, keys[nearest]

        decisions[nid] = (emit, reason)
        if emit and nid in matched:
            cats = [ev_lookup[eid][0] for eid in matched[nid]]
            if "anomaly" in cats or "rare" in cats:
                arrival = max([dtime, *(ev_lookup[eid][1] for eid in matched[nid])])
                heapq.heappush(
                    pending, (arrival, nid, "anomaly" if "anomaly" in cats else "normal")
                )

    return pd.DataFrame(
        {
            "notification_id": pd.Series(raw_nids, dtype=np.int64),
            "emitted": pd.Series([decisions[i][0] for i in raw_nids], dtype=bool),
            "reason": pd.Series([decisions[i][1] for i in raw_nids], dtype="object"),
        }
    )


def run_controls(
    notes: pd.DataFrame,
    matches: pd.DataFrame,
    events: pd.DataFrame,
    cooldowns: tuple[pd.Timedelta, ...],
) -> dict[str, pd.DataFrame]:
    """Run always_emit, cooldown controls, and oracle_class on the same notifications."""
    raw_nids = notes["notification_id"].astype(int).tolist()
    order = sorted(zip(notes["decision_time"].tolist(), raw_nids, strict=True))

    def pack(dec: dict[int, tuple[bool, str | None]]) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "notification_id": pd.Series(raw_nids, dtype=np.int64),
                "emitted": pd.Series([dec[i][0] for i in raw_nids], dtype=bool),
                "reason": pd.Series([dec[i][1] for i in raw_nids], dtype="object"),
            }
        )

    out = {"always_emit": pack({i: (True, None) for i in raw_nids})}
    for delta in cooldowns:
        last_sent: pd.Timestamp | None = None
        dec: dict[int, tuple[bool, str | None]] = {}
        for dtime, nid in order:
            if last_sent is None or (dtime - last_sent) >= delta:
                last_sent = dtime
                dec[nid] = (True, None)
            else:
                dec[nid] = (False, "cooldown")
        out[f"cooldown_{delta / DAY:g}d"] = pack(dec)

    ar = events.loc[events["category"].isin(["anomaly", "rare"])]
    known_since = (
        ar.loc[ar["category"] == "rare"].groupby("event_class", dropna=True)["end"].min().to_dict()
    )
    by_nid: dict[int, list[tuple[Any, pd.Timestamp]]] = {}
    for r in matches.merge(ar[["event_id", "event_class", "start"]], on="event_id").itertuples(
        index=False
    ):
        by_nid.setdefault(int(r.notification_id), []).append((r.event_class, r.start))

    oracle: dict[int, tuple[bool, str | None]] = {}
    for nid in raw_nids:
        touched = by_nid.get(nid, [])
        if touched and all(
            pd.notna(c) and c in known_since and known_since[c] < s for c, s in touched
        ):
            oracle[nid] = (False, "class:" + min(str(c) for c, _ in touched))
        else:
            oracle[nid] = (True, None)
    out["oracle_class"] = pack(oracle)
    return out


def score_policy(
    notes: pd.DataFrame,
    matches: pd.DataFrame,
    events: pd.DataFrame,
    emitted_ids: set[int],
    *,
    known_rare: set[str],
    overlap_rare: set[str],
    v_hours: float,
    baseline: tuple[set[str], set[str], int] | None = None,
) -> tuple[dict[str, Any], set[str], set[str], int]:
    """Compute event-level counts and lost fault IDs for one policy."""
    test_ev = events.loc[events["split"] == "test"]
    test_faults = set(test_ev.loc[test_ev["category"] == "anomaly", "event_id"])
    possible_repeats = (
        set(test_ev.loc[test_ev["category"] == "rare", "event_id"]) - overlap_rare
    ) & known_rare

    em_matches = matches.loc[matches["notification_id"].isin(emitted_ids)]
    alerted = set(em_matches["event_id"])
    alerted_faults, alerted_repeats = test_faults & alerted, possible_repeats & alerted
    unannotated = len(emitted_ids - set(em_matches["notification_id"].astype(int)))

    base_f, base_r, base_u = (
        baseline if baseline is not None else (alerted_faults, alerted_repeats, unannotated)
    )
    lost = base_f - alerted_faults
    classes = events.set_index("event_id")["event_class"]
    row = {
        "anomalies": len(test_faults),
        "alerted_anomalies": len(base_f),
        "lost_anomalies": len(lost),
        "known_rares": len(possible_repeats),
        "baseline_known_rares": len(base_r),
        "alerted_known_rares": len(alerted_repeats),
        "notifications": len(notes),
        "silenced_notifications": len(notes) - len(emitted_ids),
        "baseline_unannotated": base_u,
        "unannotated": unannotated,
        "valid_hours": v_hours,
        "lost_ids": " ".join(f"{eid}:{classes[eid]}" for eid in sorted(lost)),
    }
    return row, alerted_faults, alerted_repeats, unannotated


def random_draws(
    notes: pd.DataFrame,
    matches: pd.DataFrame,
    base_faults: set[str],
    base_repeats: set[str],
    *,
    silenced: int,
    repeats: int,
    seed: int,
) -> list[tuple[int, int]]:
    """Run seeded random-silence draws matching controls.random_silence."""
    all_ids = sorted(notes["notification_id"].astype(int).tolist())
    all_set = set(all_ids)
    by_ev: dict[str, set[int]] = {}
    for r in matches.itertuples(index=False):
        by_ev.setdefault(r.event_id, set()).add(int(r.notification_id))
    f_sets = [by_ev[eid] for eid in base_faults]
    r_sets = [by_ev[eid] for eid in base_repeats]

    points: list[tuple[int, int]] = []
    for s in np.random.default_rng(seed).integers(0, 2**63, size=repeats):
        emitted = all_set.difference(random.Random(int(s)).sample(all_ids, silenced))
        points.append(
            (sum(x.isdisjoint(emitted) for x in f_sets), sum(x.isdisjoint(emitted) for x in r_sets))
        )
    return points


def verdict_of(
    base_faults: int, base_repeats: int, lost: int, avoided: int, points: list[tuple[int, int]]
) -> dict[str, Any]:
    """Evaluate Mission1 evaluability and the three pre-registered criteria."""
    n = len(points)
    evaluable = base_faults >= MIN_ALERTED and base_repeats >= MIN_ALERTED
    passes_a = base_repeats > 0 and 2 * avoided >= base_repeats
    passes_b = lost <= MAX_LOST
    k = sum(av >= avoided and lo <= lost for lo, av in points)
    # Phipson & Smyth (k + 1) / (n + 1) < 5%; for n = 2000 this is identical to k < 100.
    passes_c = base_repeats > 0 and n > 0 and 20 * (k + 1) < (n + 1)
    status = (
        "not_evaluable"
        if not evaluable
        else ("useful" if passes_a and passes_b and passes_c else "not_useful")
    )
    return {
        "evaluable": evaluable,
        "passes_a": passes_a,
        "passes_b": passes_b,
        "passes_c": passes_c,
        "status": status,
        "as_good": k,
        "repeats": n,
        "base_faults": base_faults,
        "base_repeats": base_repeats,
        "lost": lost,
        "avoided": avoided,
    }


def recount_mission(
    mission: str,
    mission_dir: Path,
    alarms_path: Path,
    *,
    history_start: pd.Timestamp,
    cut: pd.Timestamp,
    end: pd.Timestamp,
    params: dict[str, Any],
    invented: bool = False,
    compute_hashes: bool = True,
) -> dict[str, Any]:
    """Rebuild all tables and metrics independently for one mission."""
    channels, events, intervals, known_rare, overlap_rare, csv_hashes = load_mission(
        mission_dir, cut, end, compute_hashes=compute_hashes
    )
    notes, merged_active = build_notifications(pd.read_parquet(alarms_path), cut, end, params)
    matches = match_notifications(notes, merged_active, intervals)
    v_hours = valid_hours(events, intervals, cut, end)

    candidates = history_candidates(events, intervals, cut, params)
    needed = set(notes["decision_time"].tolist()) | {t for _, t, _ in candidates}
    vectors, ch_hashes = compute_descriptors(
        mission_dir,
        channels,
        intervals,
        events,
        history_start=history_start,
        cut=cut,
        end=end,
        step=STEP[mission],
        times=needed,
        params=params,
        compute_hashes=compute_hashes,
    )

    policies = run_controls(notes, matches, events, params["cooldowns"])
    policies["memory"] = run_memory(notes, matches, events, candidates, vectors, params)
    order = [
        "always_emit",
        "memory",
        *(f"cooldown_{d / DAY:g}d" for d in params["cooldowns"]),
        "oracle_class",
    ]

    base_nids = set(notes["notification_id"].astype(int).tolist())
    _, base_f, base_r, base_u = score_policy(
        notes,
        matches,
        events,
        base_nids,
        known_rare=known_rare,
        overlap_rare=overlap_rare,
        v_hours=v_hours,
    )

    window_label = f"{cut:%Y-%m-%d}_{end:%Y-%m-%d}"
    summary_rows, dec_frames, rand_pts, verdict = [], [], [], None
    for pol in order:
        dec = policies[pol]
        emitted = set(dec.loc[dec["emitted"], "notification_id"].astype(int).tolist())
        counts, _, al_r, _ = score_policy(
            notes,
            matches,
            events,
            emitted,
            known_rare=known_rare,
            overlap_rare=overlap_rare,
            v_hours=v_hours,
            baseline=(base_f, base_r, base_u),
        )
        summary_rows.append({"policy": pol, "detector": "smed", "window": window_label} | counts)
        dec_frames.append(notes.merge(dec, on="notification_id").assign(policy=pol))
        if pol == "memory":
            rand_pts = random_draws(
                notes,
                matches,
                base_f,
                base_r,
                silenced=counts["silenced_notifications"],
                repeats=params["random_repeats"],
                seed=params["seed"],
            )
            verdict = verdict_of(
                len(base_f),
                len(base_r),
                counts["lost_anomalies"],
                len(base_r) - len(al_r),
                rand_pts,
            )

    assert verdict is not None
    arr = np.array(rand_pts, dtype=np.float64)
    summary_rows.append(
        {
            "policy": "random_mean",
            "alerted_anomalies": len(base_f),
            "lost_anomalies": float(arr[:, 0].mean()),
            "baseline_known_rares": len(base_r),
            "alerted_known_rares": float(len(base_r) - arr[:, 1].mean()),
            "as_good_as_memory": verdict["as_good"],
            "repeats": verdict["repeats"],
        }
    )

    decisions_df = pd.concat(dec_frames, ignore_index=True)
    scored_ev = events.loc[
        events["event_id"].isin(base_f | base_r), ["event_id", "category", "event_class"]
    ]
    mem_dec = decisions_df.loc[
        decisions_df["policy"] == "memory", ["notification_id", "decision_time", "emitted"]
    ]
    seen = matches.merge(scored_ev, on="event_id").merge(mem_dec, on="notification_id")
    if seen.empty:
        events_df = pd.DataFrame(
            columns=[
                "event_id",
                "category",
                "event_class",
                "without_memory",
                "with_memory",
                "delay_hours",
            ]
        )
    else:
        events_df = (
            seen.groupby(["event_id", "category", "event_class"], dropna=False)["decision_time"]
            .min()
            .rename("without_memory")
            .reset_index()
        )
        first_mem = seen.loc[seen["emitted"]].groupby("event_id")["decision_time"].min()
        events_df["with_memory"] = first_mem.reindex(events_df["event_id"]).to_numpy()
        events_df["delay_hours"] = (events_df["with_memory"] - events_df["without_memory"]) / HOUR

    truth = events.loc[events["split"] == "test"].drop(columns="split")
    matches_df = truth.merge(matches, on="event_id", how="left")
    matches_df["notification_id"] = matches_df["notification_id"].astype("Int64")
    matches_df["known_rare"] = matches_df["event_id"].isin(known_rare)
    matches_df["overlaps_fault"] = matches_df["event_id"].isin(overlap_rare)

    tables = {
        name: tbl.assign(mission=mission, invented=invented)
        for name, tbl in (
            ("summary", pd.DataFrame(summary_rows)),
            ("decisions", decisions_df),
            ("events", events_df),
            ("matches", matches_df),
        )
    }
    return {
        "mission": mission,
        "channels": channels,
        "tables": tables,
        "verdict": verdict,
        "counts": (
            int((truth["category"] == "anomaly").sum()),
            int((truth["category"] == "rare").sum()),
            len(known_rare - overlap_rare),
        ),
        "input_hashes": csv_hashes | ch_hashes,
        "history_examples": sum(1 for _, t, _ in candidates if np.isfinite(vectors[t]).all()),
    }


def _norm(kind: str, val: Any) -> Any:
    if val is None or (isinstance(val, float) and math.isnan(val)) or pd.isna(val):
        return "" if kind == "str" else None
    if kind == "str":
        return str(val)
    if kind == "bool":
        if isinstance(val, (bool, np.bool_)):
            return bool(val)
        txt = str(val).strip().lower()
        if txt in ("true", "false"):
            return txt == "true"
        raise ValueError(f"Expected boolean, got {val!r}")
    if kind == "time":
        return None if str(val).strip() == "" else pd.Timestamp(val)
    if kind == "float":
        return None if str(val).strip() == "" else float(val)
    if kind == "int":
        if isinstance(val, (bool, np.bool_)):
            raise TypeError(f"Expected integer, got boolean {val!r}")
        if str(val).strip() == "":
            return None
        fval = float(val)
        return int(fval) if fval.is_integer() else fval
    raise ValueError(f"Unknown kind: {kind}")


def compare_tables(
    name: str, mine: pd.DataFrame, pub: pd.DataFrame, keys: list[str], kinds: dict[str, str]
) -> list[str]:
    """Compare two tables row by row on primary keys and report every difference."""
    diffs: list[str] = []
    if set(mine.columns) != set(pub.columns):
        diffs.append(
            f"{name}: columns differ (missing={sorted(set(mine.columns) - set(pub.columns))}, "
            f"extra={sorted(set(pub.columns) - set(mine.columns))})"
        )

    def index_rows(df: pd.DataFrame, tag: str) -> dict[tuple[Any, ...], dict[str, Any]]:
        out: dict[tuple[Any, ...], dict[str, Any]] = {}
        for rec in df.to_dict("records"):
            k = tuple(_norm("int" if c == "notification_id" else "str", rec[c]) for c in keys)
            if k in out:
                diffs.append(f"{name}: duplicate {tag} key {k}")
            out[k] = rec
        return out

    m_map, p_map = index_rows(mine, "recount"), index_rows(pub, "published")
    diffs.extend(
        f"{name}: missing in published: {k}" for k in sorted(m_map.keys() - p_map.keys(), key=str)
    )
    diffs.extend(
        f"{name}: extra in published: {k}" for k in sorted(p_map.keys() - m_map.keys(), key=str)
    )

    shared = [c for c in kinds if c in mine.columns and c in pub.columns]
    for k in sorted(m_map.keys() & p_map.keys(), key=str):
        for col in shared:
            a, b = _norm(kinds[col], m_map[k][col]), _norm(kinds[col], p_map[k][col])
            same = (
                (a is None and b is None)
                or (a is not None and b is not None and abs(a - b) <= 1e-9)
                if kinds[col] == "float"
                else a == b
            )
            if not same:
                diffs.append(
                    f"{name} {k} {col}: recount={m_map[k][col]!r} vs published={p_map[k][col]!r}"
                )
    return diffs


def check_run_json(
    final_dir: Path,
    run_meta: dict[str, Any],
    protocol_path: Path,
    proto_raw: dict[str, Any],
    results: dict[str, dict[str, Any]],
) -> list[str]:
    """Verify run.json verdict, file hashes, SMED sidecars, and frozen input counts."""
    diffs: list[str] = []
    raw_bytes = protocol_path.read_bytes()
    shas = {
        hashlib.sha256(raw_bytes).hexdigest(),
        hashlib.sha256(raw_bytes.replace(b"\r\n", b"\n")).hexdigest(),
    }
    if run_meta.get("protocol_sha256") not in shas:
        diffs.append(
            f"run.json protocol_sha256={run_meta.get('protocol_sha256')} differs from {protocol_path.name}"
        )
    if run_meta.get("invented") != proto_raw["invented"]:
        diffs.append(
            f"run.json invented={run_meta.get('invented')} vs protocol={proto_raw['invented']}"
        )

    recorded = run_meta.get("outputs_sha256", {})
    on_disk = {p.name for p in final_dir.iterdir() if p.is_file() and p.name != "run.json"}
    if set(recorded) != on_disk:
        diffs.append(
            f"run.json outputs_sha256 file set differs "
            f"(missing={sorted(set(recorded) - on_disk)}, extra={sorted(on_disk - set(recorded))})"
        )
    for fname, exp in sorted(recorded.items()):
        if (final_dir / fname).is_file() and sha256_file(final_dir / fname) != exp:
            diffs.append(f"outputs_sha256[{fname}]: disk hash differs from run.json")

    m1_status = results[MAIN_MISSION]["verdict"]["status"]
    if run_meta.get("verdict", {}).get(MAIN_MISSION) != m1_status:
        diffs.append(
            f"run.json verdict.mission1: recount={m1_status!r} vs published={run_meta.get('verdict', {}).get(MAIN_MISSION)!r}"
        )
    if "descriptive" not in str(run_meta.get("verdict", {}).get("mission2", "")):
        diffs.append(
            f"run.json verdict.mission2 is not descriptive: {run_meta.get('verdict', {}).get('mission2')!r}"
        )

    for mission, res in results.items():
        spec = proto_raw["missions"][mission]
        exp_counts = (spec["faults"], spec["rares"], spec["known_rares"])
        if res["counts"] != exp_counts:
            diffs.append(f"{mission} test counts: recount={res['counts']} vs protocol={exp_counts}")
        for rel, exp in sorted(spec["files"].items()):
            if res["input_hashes"].get(rel) != exp:
                diffs.append(f"{mission}/{rel}: disk hash differs from protocol")

        smed_pq = final_dir / f"smed-{mission}.parquet"
        smed_note = final_dir / f"smed-{mission}.json"
        if not smed_note.is_file():
            diffs.append(f"Missing {smed_note.name}")
            continue
        note = json.loads(smed_note.read_text(encoding="utf-8"))
        exp_dates = {
            "warmup_start": pd.Timestamp(spec["history_start"]).isoformat(),
            "score_start": TEST_START[mission].isoformat(),
            "score_end": pd.Timestamp(spec["end"]).isoformat(),
        }
        exp_ch_hashes = {
            f"{ch}.parquet": spec["files"].get(f"channels/{ch}.parquet") for ch in res["channels"]
        }
        checks = [
            ("commit", note.get("commit") == run_meta.get("commit")),
            ("uncommitted_changes", note.get("uncommitted_changes") is False),
            ("dates", note.get("dates") == exp_dates),
            ("channels", note.get("channels") == res["channels"]),
            (
                "max_gap",
                note.get("parameters", {}).get("max_gap")
                == str(pd.Timedelta(proto_raw["smed_max_gap"])),
            ),
            (
                "output_sha256",
                note.get("output_sha256", {}).get(smed_pq.name) == sha256_file(smed_pq),
            ),
            (
                "labels_sha256",
                note.get("labels_sha256", {}).get("labels.csv") == spec["files"]["labels.csv"],
            ),
            ("channels_sha256", note.get("channels_sha256") == exp_ch_hashes),
        ]
        diffs.extend(f"{smed_note.name}: {field} mismatch" for field, ok in checks if not ok)
        plan = run_meta.get("smed", {}).get(mission, {})
        if plan and any(plan.get(k) != v for k, v in exp_dates.items()):
            diffs.append(f"run.json smed.{mission} dates differ from protocol")
    return diffs


def print_summary(res: dict[str, Any], *, show_verdict: bool) -> None:
    """Print numerator/denominator table and Mission1 criteria."""
    faults_n, rares_n, repeats_n = res["counts"]
    print(f"\n=== {res['mission']} ===")
    print(
        f"Test events: faults={faults_n}, rares={rares_n}, possible_repeats={repeats_n}, history_examples={res['history_examples']}"
    )
    print(
        f"{'policy':<14} {'faults_alerted':>15} {'faults_lost':>12} {'repeats_alerted':>16} {'repeats_avoided':>16} {'silenced':>11}  lost_ids"
    )
    for r in res["tables"]["summary"].itertuples(index=False):
        if r.policy == "random_mean":
            bf, br = int(r.alerted_anomalies), int(r.baseline_known_rares)
            print(
                f"{'random_mean':<14} {'':>15} {r.lost_anomalies:>8.3f}/{bf:<3} "
                f"{r.alerted_known_rares:>12.3f}/{br:<3} {br - float(r.alerted_known_rares):>12.3f}/{br:<3} "
                f"{int(r.as_good_as_memory)}/{int(r.repeats)} as good"
            )
            continue
        bf, lf = int(r.alerted_anomalies), int(r.lost_anomalies)
        br, kr = int(r.baseline_known_rares), int(r.alerted_known_rares)
        print(
            f"{r.policy:<14} {f'{bf - lf}/{faults_n}':>15} {f'{lf}/{bf}':>12} "
            f"{f'{kr}/{repeats_n}':>16} {f'{br - kr}/{br}':>16} "
            f"{f'{int(r.silenced_notifications)}/{int(r.notifications)}':>11}  {_norm('str', r.lost_ids)}"
        )
    if show_verdict:
        v = res["verdict"]
        k, n = v["as_good"], v["repeats"]
        print(
            f"Mission1 evaluable: {v['evaluable']} (baseline faults {v['base_faults']}/{faults_n} >= {MIN_ALERTED}, repeats {v['base_repeats']}/{repeats_n} >= {MIN_ALERTED})"
        )
        print(f"  (a) repeats avoided >= 1/2: {v['passes_a']} ({v['avoided']}/{v['base_repeats']})")
        print(
            f"  (b) faults lost <= {MAX_LOST}:      {v['passes_b']} ({v['lost']}/{v['base_faults']})"
        )
        print(
            f"  (c) random matches < 5%:    {v['passes_c']} (raw {k}/{n}; Phipson-Smyth {k + 1}/{n + 1})"
        )
        print(f"  Verdict: {v['status']}")
    else:
        print("Mission2 role: descriptive only (not judged; too few test faults).")


def parse_protocol(raw: dict[str, Any]) -> dict[str, Any]:
    params = {
        "gap": pd.Timedelta(raw["gap"]),
        "wait": pd.Timedelta(raw["wait"]),
        "max_duration": pd.Timedelta(raw["max_duration"]),
        "window": pd.Timedelta(raw["window"]),
        "reference": pd.Timedelta(raw["reference"]),
        "threshold": float(raw["threshold"]),
        "contrast": bool(raw["contrast"]),
        "cooldowns": tuple(pd.Timedelta(c) for c in raw["cooldowns"]),
        "seed": int(raw["seed"]),
        "random_repeats": int(raw["random_repeats"]),
    }
    if not raw["invented"] and params != FROZEN:
        wrong = [k for k in FROZEN if params[k] != FROZEN[k]]
        raise ValueError(f"Protocol parameters differ from frozen real-test rules: {wrong}")
    return params


def run_final(data_dir: Path, final_dir: Path, protocol_path: Path) -> int:
    """Recount a published final-test folder and compare every table."""
    run_json = final_dir / "run.json"
    if not run_json.is_file():
        print(f"Refusing to run: {run_json} does not exist.", file=sys.stderr)
        return 2

    t0 = time.perf_counter()
    run_meta = json.loads(run_json.read_text(encoding="utf-8"))
    proto_raw = json.loads(protocol_path.read_text(encoding="utf-8"))
    params = parse_protocol(proto_raw)
    invented = bool(proto_raw["invented"])

    results: dict[str, dict[str, Any]] = {}
    for mission in ("mission1", "mission2"):
        spec = proto_raw["missions"][mission]
        alarms = final_dir / f"smed-{mission}.parquet"
        if not alarms.is_file():
            print(f"Refusing to run: missing {alarms}", file=sys.stderr)
            return 2
        results[mission] = recount_mission(
            mission,
            data_dir / mission,
            alarms,
            history_start=pd.Timestamp(spec["history_start"]),
            cut=TEST_START[mission],
            end=pd.Timestamp(spec["end"]),
            params=params,
            invented=invented,
        )
        print_summary(results[mission], show_verdict=(mission == MAIN_MISSION))

    mine = {
        k: pd.concat([results[m]["tables"][k] for m in ("mission1", "mission2")], ignore_index=True)
        for k in ("summary", "decisions", "events", "matches")
    }
    diffs = check_run_json(final_dir, run_meta, protocol_path, proto_raw, results)
    specs = [
        (
            "summary.csv",
            "summary",
            ["mission", "policy"],
            {
                "detector": "str",
                "window": "str",
                "anomalies": "int",
                "alerted_anomalies": "int",
                "lost_anomalies": "float",
                "known_rares": "int",
                "baseline_known_rares": "int",
                "alerted_known_rares": "float",
                "notifications": "int",
                "silenced_notifications": "int",
                "baseline_unannotated": "int",
                "unannotated": "int",
                "valid_hours": "float",
                "lost_ids": "str",
                "as_good_as_memory": "int",
                "repeats": "int",
                "invented": "bool",
            },
        ),
        (
            "decisions.csv",
            "decisions",
            ["mission", "policy", "notification_id"],
            {
                "episode_id": "int",
                "window_start": "time",
                "decision_time": "time",
                "emitted": "bool",
                "reason": "str",
                "invented": "bool",
            },
        ),
        (
            "events.csv",
            "events",
            ["mission", "event_id"],
            {
                "category": "str",
                "event_class": "str",
                "without_memory": "time",
                "with_memory": "time",
                "delay_hours": "float",
                "invented": "bool",
            },
        ),
        (
            "matches.csv",
            "matches",
            ["mission", "event_id", "notification_id"],
            {
                "category": "str",
                "event_class": "str",
                "subclass": "str",
                "start": "time",
                "end": "time",
                "known_rare": "bool",
                "overlaps_fault": "bool",
                "invented": "bool",
            },
        ),
    ]
    for fname, tkey, keys, kinds in specs:
        fpath = final_dir / fname
        if not fpath.is_file():
            diffs.append(f"Missing published file: {fname}")
        else:
            diffs.extend(
                compare_tables(
                    fname, mine[tkey], pd.read_csv(fpath, keep_default_na=True), keys, kinds
                )
            )

    print(f"\n=== Comparison with {final_dir} ===")
    print(f"Elapsed: {time.perf_counter() - t0:.1f} s | Peak memory: {peak_memory_mb():.0f} MB")
    if diffs:
        print(f"FOUND {len(diffs)} DIFFERENCE(S):")
        for line in diffs:
            print(f"  - {line}")
        return 1
    print(
        "ALL CHECKS MATCH EXACTLY: "
        + ", ".join(
            f"{k}.csv ({len(mine[k])} rows)" for k in ("summary", "decisions", "events", "matches")
        )
        + ", run.json."
    )
    return 0


def run_training_validation(data_dir: Path, smed_dir: Path) -> int:
    """Validate on the two published training windows (strictly before TEST_START)."""
    t0 = time.perf_counter()
    for mission, (h_start, cut, end) in TRAINING_WINDOWS.items():
        if end > TEST_START[mission]:
            raise ValueError(f"Training validation refuses to cross TEST_START for {mission}")
        alarms = smed_dir / mission / f"{cut:%Y-%m-%d}_{end:%Y-%m-%d}.parquet"
        res = recount_mission(
            mission,
            data_dir / mission,
            alarms,
            history_start=h_start,
            cut=cut,
            end=end,
            params=FROZEN,
            invented=False,
            compute_hashes=False,
        )
        print_summary(res, show_verdict=(mission == MAIN_MISSION))
    print(
        f"\nTraining validation finished in {time.perf_counter() - t0:.1f} s | Peak memory: {peak_memory_mb():.0f} MB"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--data", type=Path, required=True, help="folder with mission1 and mission2"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--final", type=Path, help="published final-test folder (must contain run.json)"
    )
    mode.add_argument(
        "--validate-training", action="store_true", help="validate on the two training windows only"
    )
    parser.add_argument(
        "--protocol", type=Path, default=DEFAULT_PROTOCOL, help="frozen protocol JSON"
    )
    parser.add_argument(
        "--smed", type=Path, help="training SMED Parquets folder (with --validate-training)"
    )
    args = parser.parse_args(argv)

    if args.final is not None:
        if args.smed is not None:
            parser.error("--smed is only used with --validate-training")
        return run_final(args.data, args.final, args.protocol)
    if args.smed is None:
        parser.error("--validate-training requires --smed DIR")
    return run_training_validation(args.data, args.smed)


if __name__ == "__main__":
    raise SystemExit(main())
