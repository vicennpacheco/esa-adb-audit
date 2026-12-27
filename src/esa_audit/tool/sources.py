"""Where the tool's alerts come from: a synthetic demo or a Mission1 training excerpt."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from esa_audit.descriptors import simple_descriptor
from esa_audit.episodes import build_notifications
from esa_audit.experiment import Config
from esa_audit.global_std import detect, fit_global_std
from esa_audit.grid import STEP, annotated_mask, flags_to_active, resample_channel
from esa_audit.manifest import LIGHT_CHANNELS, TEST_START, build_manifest

HOUR = pd.Timedelta("1h")
DAY = pd.Timedelta("1D")
SIGMAS = 5.0

# Illustrative values, picked on training data. The evaluation chooses its own.
CONFIG = Config(
    gap=6 * HOUR,
    wait=HOUR,
    max_duration=48 * HOUR,
    window=2 * HOUR,
    reference=24 * HOUR,
    threshold=0.7,
    contrast=True,
)


@dataclass(frozen=True)
class Source:
    """Telemetry with the detector's alerts and the descriptor of each one."""

    name: str
    synthetic: bool
    attribution: str
    grid: pd.DataFrame
    notes: pd.DataFrame
    vectors: Mapping[int, np.ndarray]
    config: Config
    start: pd.Timestamp
    end: pd.Timestamp
    units: Mapping[str, str] = field(default_factory=dict)
    guide: Mapping[int, str] = field(default_factory=dict)


def prepare(
    grid: pd.DataFrame,
    *,
    start: pd.Timestamp,
    name: str,
    synthetic: bool,
    annotated: pd.DataFrame | None = None,
    attribution: str = "",
    units: Mapping[str, str] | None = None,
    guide: Mapping[int, str] | None = None,
) -> Source:
    """Fit GlobalSTD on the telemetry before start and turn the rest into alerts."""
    history = grid.loc[grid.index < start]
    if annotated is None:
        annotated = pd.DataFrame(False, index=history.index, columns=history.columns)
    model = fit_global_std(history, annotated)

    active = flags_to_active(detect(model, grid.loc[start:], tol=SIGMAS))
    notes = build_notifications(
        active, gap=CONFIG.gap, wait=CONFIG.wait, max_duration=CONFIG.max_duration
    )
    # The recording may stop before the last decision could be taken.
    notes = notes[notes.decision_time <= grid.index[-1]]
    vectors = {
        row.notification_id: simple_descriptor(
            grid,
            row.decision_time,
            window=CONFIG.window,
            reference=CONFIG.reference,
            scale=model.std,
        )
        for row in notes.itertuples()
    }
    return Source(
        name=name,
        synthetic=synthetic,
        attribution=attribution,
        grid=grid,
        notes=notes,
        vectors=vectors,
        config=CONFIG,
        start=start,
        end=grid.index[-1],
        units=units or {},
        guide=guide or {},
    )


# --- Synthetic demo ---------------------------------------------------------------------

DEMO_HISTORY = 5 * DAY
_DEMO_START = pd.Timestamp("2030-01-01")
_DEMO_DAYS = 19

# channel: (unit, resting value, sunlight swing, noise)
_DEMO_CHANNELS = {
    "wheel_speed": ("rpm", 3000.0, 80.0, 5.0),
    "tank_pressure": ("bar", 18.0, 0.1, 0.006),
    "bus_voltage": ("V", 28.0, -0.3, 0.02),
    "battery_temp": ("°C", 21.0, 1.6, 0.05),
    "payload_current": ("A", 4.2, 0.2, 0.01),
}

_MANOEUVRE = {"wheel_speed": -1200.0, "tank_pressure": -0.5, "bus_voltage": -0.5}
_POWER_FAULT = {"wheel_speed": -1200.0, "bus_voltage": -4.0, "battery_temp": 14.0}
_STUCK_VALVE = {"wheel_speed": -1200.0, "tank_pressure": -2.4, "bus_voltage": -0.5}

# (time since the start of the watch, change in each channel, size, what the guide says)
_DEMO_EVENTS = [
    (
        "0D 09:10:00",
        _MANOEUVRE,
        1.00,
        "A planned manoeuvre slowed the reaction wheel. It is routine.",
    ),
    ("2D 08:40:00", _MANOEUVRE, 1.04, "The same planned manoeuvre, two days later."),
    (
        "4D 11:20:00",
        _POWER_FAULT,
        1.00,
        "The wheel slows as in a manoeuvre, but the bus voltage collapses. It is a power fault.",
    ),
    ("6D 09:05:00", _MANOEUVRE, 0.97, "Another planned manoeuvre."),
    (
        "8D 10:30:00",
        _STUCK_VALVE,
        1.00,
        (
            "A valve sticks open during the manoeuvre: compare the tank pressure. "
            "It is a fault, so if it was held back, that silence is wrong."
        ),
    ),
    (
        "10D 14:15:00",
        _STUCK_VALVE,
        1.03,
        "The valve sticks open again. It is the same fault as last time.",
    ),
    ("12D 09:20:00", _MANOEUVRE, 1.02, "A planned manoeuvre, and the valve closes this time."),
]


def demo_grid(seed: int = 7) -> pd.DataFrame:
    """Simulate quiet telemetry with a few events. Nothing here comes from a real satellite."""
    index = pd.date_range(_DEMO_START, periods=_DEMO_DAYS * DAY // STEP, freq=STEP)
    hours = (index - _DEMO_START) / HOUR
    orbit = np.clip(np.sin(np.pi * hours), 0, None) ** 2  # one sunlit hour out of two
    rng = np.random.default_rng(seed)
    grid = pd.DataFrame(
        {
            name: rest + swing * orbit + noise * rng.normal(size=len(index))
            for name, (_, rest, swing, noise) in _DEMO_CHANNELS.items()
        },
        index=index,
    )
    for offset, changes, size, _ in _DEMO_EVENTS:
        since = hours - (DEMO_HISTORY + pd.Timedelta(offset)) / HOUR
        # Half an hour to develop, two hours at full size, then an hour to recover.
        shape = np.interp(since, [0, 0.5, 2.5, 3.5], [0, 1, 1, 0])
        for name, change in changes.items():
            grid[name] += size * change * shape
    return grid


def demo_source() -> Source:
    """Return the synthetic story: a routine alert, its repeat, and faults that look like it."""
    return prepare(
        demo_grid(),
        start=_DEMO_START + DEMO_HISTORY,
        name="Synthetic telemetry",
        synthetic=True,
        attribution="Simulated signals made for this demo. They do not come from any satellite.",
        units={name: unit for name, (unit, *_) in _DEMO_CHANNELS.items()},
        guide={i: event[-1] for i, event in enumerate(_DEMO_EVENTS)},
    )


# --- Mission1 training data -------------------------------------------------------------

MISSION1_TRAINING = 730 * DAY  # Telemetry before the excerpt used to fit the detector.
ATTRIBUTION = (
    "ESA Anomaly Dataset, Mission1 (doi:10.5281/zenodo.15237121), CC BY 3.0 IGO. "
    "Resampled to 30 s; the alerts come from this project's GlobalSTD detector. "
    "Not endorsed by ESA."
)


def mission1_source(directory: Path, *, start: pd.Timestamp, end: pd.Timestamp) -> Source:
    """Load the six light channels in [start, end), which must be training data."""
    test_start = TEST_START["mission1"]
    if not start < end <= test_start:
        raise ValueError(
            f"Expected start < end <= {test_start:%Y-%m-%d}, found {start} and {end}. "
            "Later data is the test period, which this tool never opens."
        )
    directory = Path(directory)
    for needed in ("labels.csv", "anomaly_types.csv", "channels.csv", "channels"):
        if not (directory / needed).exists():
            raise FileNotFoundError(f"{directory} has no {needed}. Expected the Mission1 folder.")

    tables = [pd.read_csv(directory / f"{t}.csv") for t in ("labels", "anomaly_types", "channels")]
    manifest = build_manifest(*tables, mission="mission1", subset="light")
    # Mission2 has the same layout but an earlier test period, which the check above would miss.
    if not manifest.events.start.max() > test_start:
        raise ValueError(f"The labels in {directory} do not look like Mission1.")

    channels = [f"channel_{n}" for n in LIGHT_CHANNELS["mission1"]]
    index = pd.date_range(start - MISSION1_TRAINING, end, freq=STEP, inclusive="left")
    # The filter keeps later rows out of memory. The extra day gives the first cell a value.
    period = [("timestamp", ">=", index[0] - DAY), ("timestamp", "<", end)]
    grid = pd.DataFrame(
        {
            name: resample_channel(
                pd.read_parquet(directory / "channels" / f"{name}.parquet", filters=period), index
            )
            for name in channels
        }
    )
    known = manifest.intervals[manifest.intervals.start < start]
    return prepare(
        grid,
        start=start,
        name="ESA Mission1, training period",
        synthetic=False,
        annotated=annotated_mask(known, index[index < start], channels),
        attribution=ATTRIBUTION,
    )
