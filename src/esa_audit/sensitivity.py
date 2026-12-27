"""Sensitivity analyses for matching margin and scale masking on training data only.

Neither analysis replaces the primary evaluation rules in ``training.py``:
A. One-step margin: extend every annotation end by one grid step (30 s in Mission1, 18 s in
   Mission2) only when calling ``episodes.match_notifications``. ``episodes.py``, event ends,
   and ``overlapping_rare`` stay untouched so denominators remain identical and operator
   feedback is never artificially delayed by one step.
B. Extended mask: mask cells inside an annotation plus the immediate next grid cell whenever
   an annotation ends strictly between two grid ticks, and measure how each channel's learned
   scale changes per validation window.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from functools import cache, partial
from pathlib import Path

import numpy as np
import pandas as pd

from esa_audit.descriptors import simple_descriptor
from esa_audit.episodes import match_notifications
from esa_audit.experiment import TICK, Config, Descriptor, Window, prepare_window
from esa_audit.global_std import fit_global_std
from esa_audit.grid import annotated_mask, resample_channel
from esa_audit.manifest import Manifest
from esa_audit.selection import temporal_windows
from esa_audit.training import (
    MISSIONS,
    Case,
    Period,
    configurations,
    confirmed_before,
    count,
    edge_silenced,
    judge,
    load_manifest,
    memory,
    pair_name,
    pool,
    prepare,
    run_global_std,
    window_name,
)

# Chosen Mission1 (and transferred Mission2) contrast configurations for A (False) and F (True).
DEFAULT_CONFIGS: dict[bool, tuple[str, ...]] = {
    False: (
        "gap1h-wait1h-ref168h-t0.25-contrast",
        "gap1h-wait6h-ref168h-t0.5-contrast",
        "gap6h-wait1h-ref168h-t0.5-contrast",
        "gap6h-wait6h-ref168h-t0.5-contrast",
    ),
    True: (
        "gap1h-wait1h-ref168h-t1-contrast",
        "gap1h-wait6h-ref168h-t1-contrast",
        "gap6h-wait1h-ref168h-t1-contrast",
        "gap6h-wait6h-ref168h-t1-contrast",
    ),
}


def _validate_intervals(intervals: pd.DataFrame) -> None:
    """Reject missing bounds or inverted intervals that widening could hide."""
    if intervals.empty:
        return
    if intervals[["start", "end"]].isna().any().any():
        raise ValueError("Intervals contain NaT values")
    if (intervals["start"] > intervals["end"]).any():
        raise ValueError("Found interval with start > end")


def widen_intervals(intervals: pd.DataFrame, margin: pd.Timedelta) -> pd.DataFrame:
    """Return a copy of `intervals` with every `end` extended by `margin`."""
    margin_td = pd.Timedelta(margin)
    if pd.isna(margin_td) or margin_td < pd.Timedelta(0):
        raise ValueError(f"Expected margin >= 0, found {margin}")
    _validate_intervals(intervals)
    if margin_td == pd.Timedelta(0) or intervals.empty:
        return intervals.copy()
    return intervals.assign(end=intervals["end"] + margin_td)


def apply_margin(
    window: Window,
    active: pd.DataFrame,
    intervals: pd.DataFrame,
    *,
    end: pd.Timestamp,
    margin: pd.Timedelta,
) -> Window:
    """Recompute only `window.matches` after extending annotation ends by `margin`.

    Event bounds, `known_rare`, `overlapping_rare`, `valid_hours`, and `alarm_hours` remain
    computed from the original annotations.
    """
    margin_td = pd.Timedelta(margin)
    if pd.isna(margin_td) or margin_td < pd.Timedelta(0):
        raise ValueError(f"Expected margin >= 0, found {margin}")
    if margin_td == pd.Timedelta(0):
        return window
    clipped = active[active["start"] < end].copy()
    clipped["end"] = clipped["end"].clip(upper=end - TICK)
    widened = widen_intervals(intervals[intervals["start"] < end], margin_td)
    return replace(window, matches=match_notifications(window.notes, clipped, widened))


def prepare_window_with_margin(
    active: pd.DataFrame,
    manifest: Manifest,
    config: Config,
    *,
    start: pd.Timestamp,
    end: pd.Timestamp,
    test_start: pd.Timestamp,
    margin: pd.Timedelta,
) -> Window:
    """Prepare one training window and recompute notification matching with `margin`."""
    exact = prepare_window(active, manifest, config, start=start, end=end, test_start=test_start)
    return apply_margin(exact, active, manifest.intervals, end=end, margin=margin)


def _feedback_arrivals(window: Window) -> dict[int, pd.Timestamp]:
    """Return `{notification_id: arrival_time}` matching `replay._resolve_feedback`."""
    if window.matches.empty or window.notes.empty:
        return {}
    event_cat = window.events.set_index("event_id")["category"].to_dict()
    event_end = window.events.set_index("event_id")["end"].to_dict()
    decision_times = window.notes.set_index("notification_id")["decision_time"].to_dict()
    arrivals: dict[int, pd.Timestamp] = {}
    for nid, group in window.matches.groupby("notification_id")["event_id"]:
        nid_int = int(nid)
        if nid_int not in decision_times:
            continue
        eids = group.tolist()
        if not any(event_cat[eid] in ("anomaly", "rare") for eid in eids):
            continue
        arrivals[nid_int] = max(decision_times[nid_int], *(event_end[eid] for eid in eids))
    return arrivals


def match_diagnostics(exact: Window, widened: Window) -> dict[str, int]:
    """Count extra matches, new rare-anomaly co-matches, and feedback timing shifts."""
    categories = exact.events.set_index("event_id")["category"]

    def rare_and_anomaly_nids(matches: pd.DataFrame) -> set[int]:
        if matches.empty:
            return set()
        cats = matches["event_id"].map(categories)
        anomalies = set(matches.loc[cats == "anomaly", "notification_id"].tolist())
        rares = set(matches.loc[cats == "rare", "notification_id"].tolist())
        return anomalies & rares

    exact_pairs = set(zip(exact.matches["notification_id"], exact.matches["event_id"], strict=True))
    widened_pairs = set(
        zip(widened.matches["notification_id"], widened.matches["event_id"], strict=True)
    )
    exact_fb = _feedback_arrivals(exact)
    widened_fb = _feedback_arrivals(widened)
    return {
        "extra_matches": len(widened_pairs - exact_pairs),
        "new_rare_anomaly_overlaps": len(
            rare_and_anomaly_nids(widened.matches) - rare_and_anomaly_nids(exact.matches)
        ),
        "gained_feedback_notifications": len(set(widened_fb) - set(exact_fb)),
        "delayed_feedback_notifications": sum(
            1 for nid, arrival in exact_fb.items() if widened_fb[nid] > arrival
        ),
    }


def extended_mask(
    intervals: pd.DataFrame,
    index: pd.DatetimeIndex,
    channels: Sequence[str],
    *,
    step: pd.Timedelta,
) -> pd.DataFrame:
    """Mark annotated cells plus the next grid cell when an annotation ends between ticks."""
    step_td = pd.Timedelta(step)
    if pd.isna(step_td) or step_td <= pd.Timedelta(0):
        raise ValueError(f"Expected step > 0, found {step}")
    _validate_intervals(intervals)
    mask = {name: np.zeros(len(index), dtype=bool) for name in channels}
    for row in intervals.itertuples():
        if row.channel in mask:
            first = index.searchsorted(row.start, side="left")
            # Half-open [start, end + step): adds the next tick iff `end` falls strictly between ticks.
            after_last = index.searchsorted(row.end + step_td, side="left")
            mask[row.channel][first:after_last] = True
    return pd.DataFrame(mask, index=index)


def compare_mask_scales(
    grid: pd.DataFrame,
    intervals: pd.DataFrame,
    windows: Sequence[tuple[pd.Timestamp, pd.Timestamp]],
    *,
    mission: str,
    step: pd.Timedelta,
    test_start: pd.Timestamp,
) -> pd.DataFrame:
    """Compare per-channel scales under `annotated_mask` vs `extended_mask` for each window."""
    if not windows or not all(start < end <= test_start for start, end in windows):
        raise ValueError(f"Expected training windows with start < end <= test_start ({test_start})")
    if not grid.empty and grid.index[-1] >= test_start:
        raise ValueError(f"Grid reaches into the test split (>= {test_start})")
    _validate_intervals(intervals)

    rows: list[dict[str, object]] = []
    for start, end in windows:
        confirmed = confirmed_before(intervals, start)
        win_label = window_name(start, end)
        for name in grid.columns:  # One channel at a time, to keep memory low.
            past = grid[[name]].loc[: start - TICK]
            exact_m = annotated_mask(confirmed, past.index, [name])
            ext_m = extended_mask(confirmed, past.index, [name], step=step)
            model_exact = fit_global_std(past, exact_m)
            model_ext = fit_global_std(past, ext_m)

            finite = ~np.isnan(past[name].to_numpy())
            unannotated_exact = int((finite & ~exact_m[name].to_numpy()).sum())
            unannotated_ext = int((finite & ~ext_m[name].to_numpy()).sum())

            own = confirmed[confirmed["channel"] == name]
            if not past.empty and not own.empty:
                own = own[own["end"] + step > past.index[0]]
            if own.empty:
                zero_cell = 0
            else:
                starts = past.index.searchsorted(own["start"].to_numpy(), side="left")
                after_ends = past.index.searchsorted(own["end"].to_numpy(), side="right")
                zero_cell = int((starts == after_ends).sum())

            scale_exact = float(model_exact.std[name])
            scale_ext = float(model_ext.std[name])
            scale_diff = scale_ext - scale_exact
            mean_exact = float(model_exact.mean[name])
            mean_ext = float(model_ext.mean[name])
            rows.append(
                {
                    "mission": mission,
                    "window": win_label,
                    "channel": name,
                    "confirmed_intervals": len(own),
                    "zero_cell_intervals": zero_cell,
                    "valid_cells": int(finite.sum()),
                    "unannotated_exact": unannotated_exact,
                    "unannotated_extended": unannotated_ext,
                    "extra_masked_cells": unannotated_exact - unannotated_ext,
                    "scale_exact": scale_exact,
                    "scale_extended": scale_ext,
                    "scale_diff": scale_diff,
                    "relative_change": scale_diff / scale_exact,
                    "abs_relative_change": abs(scale_diff) / scale_exact,
                    "mean_exact": mean_exact,
                    "mean_extended": mean_ext,
                    "mean_shift_in_scales": (mean_ext - mean_exact) / scale_exact,
                }
            )
    return pd.DataFrame(rows)


_ZERO_DIAG = {
    "extra_matches": 0,
    "new_rare_anomaly_overlaps": 0,
    "gained_feedback_notifications": 0,
    "delayed_feedback_notifications": 0,
}

_SUM_COLUMNS = (
    "anomalies",
    "alerted_anomalies",
    "lost_anomalies",
    "known_rares",
    "baseline_known_rares",
    "alerted_known_rares",
    "avoided_known_rares",
    "novel_rares",
    "baseline_novel_rares",
    "alerted_novel_rares",
    "overlapping_rares",
    "baseline_overlapping_rares",
    "alerted_overlapping_rares",
    "notifications",
    "silenced_notifications",
    "changed_decisions",
    "baseline_unannotated",
    "unannotated",
    "valid_hours",
    *_ZERO_DIAG,
)


def _window_counts(
    window: Window,
    report,
    *,
    silenced: int,
    changed_decisions: int,
    diagnostics: dict[str, int],
    gained_anomalies: Sequence[str],
    gained_rares: Sequence[str],
) -> dict[str, object]:
    """Build the metric columns of one window row."""
    counts = count(window, report, silenced)
    base = window.baseline
    return (
        {
            "anomalies": counts["anomalies"],
            "alerted_anomalies": counts["alerted_anomalies"],
            "lost_anomalies": counts["lost_anomalies"],
            "known_rares": counts["known_rares"],
            "baseline_known_rares": counts["baseline_known_rares"],
            "alerted_known_rares": counts["alerted_known_rares"],
            "avoided_known_rares": counts["baseline_known_rares"] - counts["alerted_known_rares"],
            "novel_rares": base.novel_rare_alerted.total,
            "baseline_novel_rares": base.novel_rare_alerted.hits,
            "alerted_novel_rares": report.novel_rare_alerted.hits,
            "overlapping_rares": base.overlapping_rare_alerted.total,
            "baseline_overlapping_rares": base.overlapping_rare_alerted.hits,
            "alerted_overlapping_rares": report.overlapping_rare_alerted.hits,
            "notifications": counts["notifications"],
            "silenced_notifications": counts["silenced_notifications"],
            "changed_decisions": changed_decisions,
            "baseline_unannotated": counts["baseline_unannotated"],
            "unannotated": counts["unannotated"],
            "valid_hours": counts["valid_hours"],
        }
        | diagnostics
        | {
            "gained_anomaly_ids": " ".join(sorted(gained_anomalies)),
            "gained_known_rare_ids": " ".join(sorted(gained_rares)),
            "lost_ids": counts["lost_ids"],
            "edge_silenced_ids": "",
            "random_as_good": None,
            "random_repeats": None,
            "passes_a": None,
            "passes_b": None,
            "passes_c": None,
            "verdict": None,
        }
    )


def evaluate_margin_sensitivity(
    exact_cases: Sequence[Case],
    periods_by_name: dict[str, Period],
    intervals: pd.DataFrame,
    config: Config,
    *,
    mission: str,
    memory_name: str,
    config_id: str,
    step: pd.Timedelta,
    repeats: int,
    seed: int,
) -> pd.DataFrame:
    """Compare exact vs one-step matching across every detector and window, plus pooled totals."""
    pair = pair_name(config)
    margin_seconds = int(step.total_seconds())
    rows: list[dict[str, object]] = []

    for detector in dict.fromkeys(case.detector for case in exact_cases):
        own_exact = [case for case in exact_cases if case.detector == detector]
        own_wide = [
            replace(
                case,
                window=apply_margin(
                    case.window,
                    periods_by_name[case.period].active[detector],
                    intervals,
                    end=periods_by_name[case.period].end,
                    margin=step,
                ),
            )
            for case in own_exact
        ]
        exact_runs = [case.window.score(memory(case, config)) for case in own_exact]
        wide_runs = [case.window.score(memory(case, config)) for case in own_wide]

        header = {
            "mission": mission,
            "memory": memory_name,
            "config_id": config_id,
            "pair": pair,
            "detector": detector,
        }
        exact_rows: list[dict[str, object]] = []
        wide_rows: list[dict[str, object]] = []
        for ex_case, wi_case, (ex_rep, ex_dec), (wi_rep, wi_dec) in zip(
            own_exact, own_wide, exact_runs, wide_runs, strict=True
        ):
            ex_base, wi_base = ex_case.window.baseline, wi_case.window.baseline
            exact_rows.append(
                header
                | {"window": ex_case.period, "matching": "exact", "margin_seconds": 0}
                | _window_counts(
                    ex_case.window,
                    ex_rep,
                    silenced=int((~ex_dec["emitted"]).sum()),
                    changed_decisions=0,
                    diagnostics=_ZERO_DIAG,
                    gained_anomalies=(),
                    gained_rares=(),
                )
            )
            wide_rows.append(
                header
                | {
                    "window": wi_case.period,
                    "matching": "one_step",
                    "margin_seconds": margin_seconds,
                }
                | _window_counts(
                    wi_case.window,
                    wi_rep,
                    silenced=int((~wi_dec["emitted"]).sum()),
                    changed_decisions=int(
                        (ex_dec["emitted"].to_numpy() != wi_dec["emitted"].to_numpy()).sum()
                    ),
                    diagnostics=match_diagnostics(ex_case.window, wi_case.window),
                    gained_anomalies=sorted(
                        wi_base.alerted_anomaly_ids - ex_base.alerted_anomaly_ids
                    ),
                    gained_rares=sorted(
                        wi_base.alerted_known_rare_ids - ex_base.alerted_known_rare_ids
                    ),
                )
            )

        exact_total = pool([case.window.baseline for case in own_exact])
        wide_total = pool([case.window.baseline for case in own_wide])
        variants = [
            ("exact", 0, own_exact, exact_runs, exact_rows, (), ()),
            (
                "one_step",
                margin_seconds,
                own_wide,
                wide_runs,
                wide_rows,
                sorted(wide_total.alerted_anomaly_ids - exact_total.alerted_anomaly_ids),
                sorted(wide_total.alerted_known_rare_ids - exact_total.alerted_known_rare_ids),
            ),
        ]
        for matching, sec, group_cases, group_runs, group_rows, gained_a, gained_r in variants:
            decided = [dec for _, dec in group_runs]
            verdict = judge(group_cases, decided, repeats=repeats, seed=seed)
            summed = pd.DataFrame(group_rows)[list(_SUM_COLUMNS)].sum().to_dict()
            for key in _SUM_COLUMNS:
                if key != "valid_hours":
                    summed[key] = int(summed[key])
            total_row = (
                header
                | {"window": "total", "matching": matching, "margin_seconds": sec}
                | summed
                | {
                    "gained_anomaly_ids": " ".join(gained_a),
                    "gained_known_rare_ids": " ".join(gained_r),
                    "lost_ids": " ".join(r["lost_ids"] for r in group_rows if r["lost_ids"]),
                    "edge_silenced_ids": " ".join(sorted(edge_silenced(group_cases, decided))),
                    "random_as_good": verdict.random_matches.hits,
                    "random_repeats": verdict.random_matches.total,
                    "passes_a": verdict.repetition_reduction.passed,
                    "passes_b": verdict.lost_anomalies.passed,
                    "passes_c": verdict.random_control.passed,
                    "verdict": verdict.status,
                }
            )
            rows.extend(group_rows)
            rows.append(total_row)

    table = pd.DataFrame(rows)
    for col in ("random_as_good", "random_repeats"):
        table[col] = table[col].astype("Int64")
    return table


@contextmanager
def _temporary_grid(
    directory: Path,
    channels: Sequence[str],
    path: Path,
    *,
    start: pd.Timestamp,
    end: pd.Timestamp,
    step: pd.Timedelta,
) -> Iterator[pd.DataFrame]:
    """Build a disk-backed float32 grid in [start, end) and delete it on exit."""
    index = pd.date_range(start, end, freq=step, inclusive="left")
    layout = {"descr": "<f4", "fortran_order": True, "shape": (len(index), len(channels))}
    with path.open("wb") as file:
        np.lib.format.write_array_header_1_0(file, layout)
        for name in channels:
            # The filter drops test rows while reading so they never reach this process.
            channel = pd.read_parquet(
                directory / f"{name}.parquet", filters=[("timestamp", "<", end)]
            )
            resample_channel(channel, index).to_numpy(dtype="<f4").tofile(file)
    memmap = np.load(path, mmap_mode="r")
    try:
        yield pd.DataFrame(memmap, index=index, columns=channels, copy=False)
    finally:
        if getattr(memmap, "_mmap", None) is not None:
            memmap._mmap.close()
        path.unlink(missing_ok=True)


def main(argv: Sequence[str] | None = None) -> None:
    """Run both training-only sensitivity analyses and write margin.csv and mask.csv."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mission", choices=MISSIONS, default="mission1")
    parser.add_argument("--data", type=Path, help="folder of the mission (data/<mission>)")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--boundaries",
        nargs="+",
        type=pd.Timestamp,
        help="edges of the validation windows (default: those of the mission)",
    )
    parser.add_argument("--history-start", type=pd.Timestamp, default=pd.Timestamp("2000-01-01"))
    parser.add_argument("--repeats", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument(
        "--focus", action="store_true", help="compare only the channels that stand out (memory F)"
    )
    parser.add_argument(
        "--configs",
        nargs="+",
        choices=[name for name in configurations() if name.endswith("-contrast")],
        metavar="CONFIG",
        help="contrast configurations to evaluate (default: the four chosen Mission1 configs)",
    )
    args = parser.parse_args(argv)
    mission = MISSIONS[args.mission]
    data = args.data or Path("data") / mission.name

    # Prevent reading Mission2's test split through --mission mission1.
    if data.resolve().name != mission.name:
        parser.error(f"Expected a folder called {mission.name}, found {data}")
    if args.out.exists() and any(args.out.iterdir()):
        parser.error(f"Expected a new or empty folder, found files in {args.out}")
    if args.repeats < 1:
        parser.error(f"Expected --repeats >= 1, found {args.repeats}")

    all_configs = configurations()
    config_names = list(args.configs or DEFAULT_CONFIGS[args.focus])
    if len(set(config_names)) < len(config_names):
        parser.error("Duplicate configuration names are not allowed")
    selected_configs = {name: all_configs[name] for name in config_names}

    boundaries = list(args.boundaries or mission.boundaries)
    windows = temporal_windows(boundaries, test_start=mission.test_start)
    limit = windows[-1][1]
    if args.history_start >= windows[0][0]:
        parser.error(f"Expected --history-start before {windows[0][0]}, found {args.history_start}")

    # Validate external SMED alarm files before building the telemetry grid.
    smed = {
        window: pd.read_parquet(data / "smed" / f"{window_name(*window)}.parquet")
        for window in windows
    }

    args.out.mkdir(parents=True, exist_ok=True)
    manifest = load_manifest(data, mission.name, before=limit)
    channels = pd.read_csv(data / "channels.csv").query("Target == 'YES'")["Channel"].tolist()
    memory_name = "F" if args.focus else "A"

    with _temporary_grid(
        data / "channels",
        channels,
        args.out / ".grid.npy",
        start=args.history_start,
        end=limit,
        step=mission.step,
    ) as grid:
        mask_table = compare_mask_scales(
            grid,
            manifest.intervals,
            windows,
            mission=mission.name,
            step=mission.step,
            test_start=mission.test_start,
        )

        periods: list[Period] = []
        for start, end in windows:
            active, scale = run_global_std(grid, manifest.intervals, start=start, end=end)
            periods.append(
                Period(start, end, {"global_std": active, "smed": smed[start, end]}, scale)
            )
        periods_by_name = {period.name: period for period in periods}

        @cache
        def describe(period: Period, window: pd.Timedelta, reference: pd.Timedelta) -> Descriptor:
            return cache(
                partial(
                    simple_descriptor,
                    grid,
                    window=window,
                    reference=reference,
                    scale=period.scale,
                )
            )

        prepared: dict[Config, list[Case]] = {}
        margin_parts: list[pd.DataFrame] = []
        for name, config in selected_configs.items():
            shared = replace(config, threshold=0, contrast=False)
            if shared not in prepared:
                prepared[shared] = prepare(
                    manifest,
                    periods,
                    shared,
                    lambda p, c: describe(p, c.window, c.reference),
                    test_start=mission.test_start,
                    history_start=args.history_start if args.focus else None,
                )
            margin_parts.append(
                evaluate_margin_sensitivity(
                    prepared[shared],
                    periods_by_name,
                    manifest.intervals,
                    config,
                    mission=mission.name,
                    memory_name=memory_name,
                    config_id=name,
                    step=mission.step,
                    repeats=args.repeats,
                    seed=args.seed,
                )
            )
        describe.cache_clear()

    margin_table = pd.concat(margin_parts, ignore_index=True)
    margin_table.to_csv(args.out / "margin.csv", index=False)
    mask_table.to_csv(args.out / "mask.csv", index=False)
    print(f"Wrote {args.out / 'margin.csv'} ({len(margin_table)} rows)")
    print(f"Wrote {args.out / 'mask.csv'} ({len(mask_table)} rows)")


if __name__ == "__main__":
    main()
