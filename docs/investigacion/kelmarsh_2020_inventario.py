#!/usr/bin/env python3
"""Repeat the Kelmarsh 2020 CSV inventory; never reads non-CSV members."""

import argparse
import csv
import hashlib
import json
import math
import statistics
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

MD5 = "e189e02da98f32e74acc72e8559ef0db"
TIME = "%Y-%m-%d %H:%M:%S"
NORMAL = {
    "Scheduled Maintenance",
    "Requested Shutdown",
    "Out of Electrical Specification",
}


def read_status(archive):
    rows, category_rows, category_intervals = [], Counter(), Counter()
    turbine_counts, code_counts, duration_mismatches = Counter(), Counter(), 0
    columns = None
    for name in archive.namelist():
        if not (name.startswith("Status_") and name.endswith(".csv")):
            continue
        turbine = name.split("_")[2]
        with archive.open(name) as member:
            reader = csv.DictReader(
                line.decode("utf-8-sig") for line in member if not line.startswith(b"#")
            )
            columns = columns or reader.fieldnames
            for row in reader:
                category = row["IEC category"].strip()
                category_rows[category] += 1
                end = row["Timestamp end"].strip()
                if end == "-":
                    continue
                start = datetime.strptime(row["Timestamp start"], TIME)
                end = datetime.strptime(end, TIME)
                duration = row["Duration"].split(":")
                stated_duration = timedelta(
                    hours=int(duration[0]), minutes=int(duration[1]), seconds=int(duration[2])
                )
                duration_mismatches += end - start != stated_duration
                category_intervals[category] += 1
                turbine_counts[(category, turbine)] += 1
                code_counts[(category, row["Code"], turbine)] += 1
                label = "failure" if category == "Forced outage" else "normal" if category in NORMAL else None
                if label:
                    rows.append((turbine, label, start, end, category, row["Code"]))
    return columns, category_rows, category_intervals, turbine_counts, code_counts, rows, duration_mismatches


def merge_events(rows):
    grouped = defaultdict(list)
    for turbine, label, start, end, category, code in rows:
        grouped[(turbine, label)].append((start, end, category, code))
    events, gap = [], timedelta(hours=1)
    for (turbine, label), intervals in grouped.items():
        intervals.sort()
        start, end, category, code = intervals[0]
        source_rows = 1
        codes = {(category, code)}
        for next_start, next_end, category, code in intervals[1:]:
            if next_start <= end + gap:
                end, source_rows = max(end, next_end), source_rows + 1
                codes.add((category, code))
            else:
                events.append((turbine, label, start, end, source_rows, codes))
                start, end, source_rows, codes = next_start, next_end, 1, {(category, code)}
        events.append((turbine, label, start, end, source_rows, codes))
    return sorted(events)


def read_scada(archive):
    wind, rows, gaps = defaultdict(list), Counter(), Counter()
    missing, sentinels = 0, Counter()
    for name in archive.namelist():
        if not (name.startswith("Turbine_Data_") and name.endswith(".csv")):
            continue
        turbine = name.split("_")[3]

        def data_lines(member):
            for line in member:
                if line.startswith(b"# Date and time,"):
                    yield line[2:].decode("utf-8-sig")
                elif not line.startswith(b"#"):
                    yield line.decode("utf-8-sig")

        with archive.open(name) as member:
            previous = None
            for row in csv.DictReader(data_lines(member)):
                stamp = datetime.strptime(row["Date and time"], TIME)
                rows[turbine] += 1
                if previous and stamp - previous != timedelta(minutes=10):
                    gaps[turbine] += 1
                previous = stamp
                try:
                    wind[turbine].append((stamp, float(row["Wind speed Sensor 2 (m/s)"])))
                except ValueError:
                    wind[turbine].append((stamp, math.nan))
                for column, value in row.items():
                    value = (value or "").strip()
                    missing += value == "NaN"
                    if value in {"-15", "-273.2", "-273,2"}:
                        sentinels[(column, value)] += 1
    return wind, rows, gaps, missing, sentinels


def wind_auc(events, wind, only_before=False):
    """Score by previous wind. SCADA times mark the start of a 10-minute sample."""
    step = timedelta(minutes=10)
    scored, missing = [], Counter()
    for turbine, label, start, _, _, _ in events:
        values = [
            value
            for stamp, value in wind[turbine]
            if math.isfinite(value)
            and (
                start - 7 * step < stamp <= start - step
                if only_before
                else start - 6 * step <= stamp < start
            )
        ]
        if len(values) != 6:
            missing[label] += 1
        else:
            scored.append((statistics.mean(values), label == "failure"))
    ranked, rank_sum, index = sorted(scored), 0, 0
    while index < len(ranked):
        end = index + 1
        while end < len(ranked) and ranked[end][0] == ranked[index][0]:
            end += 1
        rank = (index + 1 + end) / 2
        rank_sum += rank * sum(positive for _, positive in ranked[index:end])
        index = end
    positives = sum(positive for _, positive in ranked)
    negatives = len(ranked) - positives
    return {
        "scored_failure_normal": [positives, negatives],
        "missing_windows": dict(missing),
        "auc_wind_predicts_failure": (rank_sum - positives * (positives + 1) / 2)
        / (positives * negatives),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("zip_path", type=Path)
    path = parser.parse_args().zip_path
    checksum = hashlib.md5()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(8 * 1024 * 1024), b""):
            checksum.update(block)
    digest = checksum.hexdigest()
    if digest != MD5:
        raise SystemExit(f"MD5 mismatch: expected {MD5}, got {digest}")

    with zipfile.ZipFile(path) as archive:
        columns, raw, intervals, turbine, codes, source_rows, duration_mismatches = read_status(archive)
        events = merge_events(source_rows)
        wind, scada_rows, time_gaps, missing, sentinels = read_scada(archive)

    durations, event_counts = defaultdict(list), Counter()
    source_counts, between, episode_codes = defaultdict(list), defaultdict(list), Counter()
    for turbine_id, label, start, end, count, codes_in_event in events:
        durations[label].append((end - start).total_seconds() / 3600)
        event_counts[(label, turbine_id)] += 1
        source_counts[label].append(count)
        for category, code in codes_in_event:
            episode_codes[(label, category, code, turbine_id)] += 1
    for label in ("failure", "normal"):
        for turbine_id in "123456":
            selected = sorted((e for e in events if e[0] == turbine_id and e[1] == label), key=lambda e: e[2])
            between[label].extend((b[2] - a[3]).total_seconds() / 3600 for a, b in zip(selected, selected[1:]))
    overlap_pairs = sum(
        a[0] == b[0] and a[2] <= b[3] and b[2] <= a[3]
        for a in events if a[1] == "failure"
        for b in events if b[1] == "normal"
    )
    result = {
        "md5": digest,
        "status_columns": columns,
        "status_rows_by_category": dict(raw),
        "interval_rows_by_category": dict(intervals),
        "interval_rows_by_category_turbine": {f"{c}|{t}": n for (c, t), n in sorted(turbine.items())},
        "interval_rows_by_category_code_turbine": {f"{c}|{code}|{t}": n for (c, code, t), n in sorted(codes.items())},
        "duration_mismatches": duration_mismatches,
        "events_by_label": dict(Counter(e[1] for e in events)),
        "events_by_label_turbine": {f"{label}|{t}": n for (label, t), n in sorted(event_counts.items())},
        "events_by_label_category_code_turbine": {
            f"{label}|{category}|{code}|{t}": n
            for (label, category, code, t), n in sorted(episode_codes.items())
        },
        "duration_hours_min_median_max": {k: [min(v), statistics.median(v), max(v)] for k, v in durations.items()},
        "source_rows_per_event_min_median_max": {k: [min(v), statistics.median(v), max(v)] for k, v in source_counts.items()},
        "between_event_gaps_hours_min_median_max": {k: [min(v), statistics.median(v), max(v)] for k, v in between.items()},
        "closed_interval_overlap_pairs": overlap_pairs,
        "scada_rows_by_turbine": dict(scada_rows),
        "non_10_minute_gaps_by_turbine": dict(time_gaps),
        "NaN_cells": missing,
        "sentinels": {f"{column}|{value}": n for (column, value), n in sorted(sentinels.items())},
        "wind_auc": wind_auc(events, wind),
        "wind_auc_only_before": wind_auc(events, wind, only_before=True),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
