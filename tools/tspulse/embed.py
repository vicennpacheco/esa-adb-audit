"""Load the frozen TSPulse model for encode.py. Its own command line was a first trial (README)."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

MODEL = "ibm-granite/granite-timeseries-tspulse-r1"
# tspulse-hybrid-dualhead-512-p8-r1
REVISION = "b12164578f7b893ada0028c00d292ba10383d25a"
TEST_START = {"mission1": pd.Timestamp("2007-01-01"), "mission2": pd.Timestamp("2001-10-01")}
LENGTH = 512
WIDTH = 240


def load_encoder(count, threads=4, offline=False):
    import torch
    from tsfm_public.models.tspulse import TSPulseForReconstruction
    from tsfm_public.models.tspulse.utils.helpers import get_embeddings

    torch.set_num_threads(threads)
    model = TSPulseForReconstruction.from_pretrained(
        MODEL,
        revision=REVISION,
        num_input_channels=count,
        mask_type="user",
        use_safetensors=True,
        trust_remote_code=False,
        local_files_only=offline,
    ).eval()

    @torch.inference_mode()
    def encode(values, mask):
        result = get_embeddings(
            model,
            torch.from_numpy(values[None]),
            past_observed_mask=torch.from_numpy(mask[None]),
            component="decoder",
            mode="register",
        )
        return result.numpy().ravel()

    return encode


def windows(directory, channels, times, step):
    grids = [pd.date_range(end=t, periods=LENGTH, freq=step) for t in times]
    filters = [[("timestamp", ">=", g[0]), ("timestamp", "<=", g[-1])] for g in grids]
    batch = np.empty((len(times), LENGTH, len(channels)), dtype=np.float32)
    for j, name in enumerate(channels):
        frame = pd.read_parquet(directory / f"{name}.parquet", filters=filters, use_threads=False)
        if not frame.timestamp.is_monotonic_increasing:
            raise ValueError("Channel timestamps must be sorted")
        series = frame.drop_duplicates("timestamp", keep="last").set_index("timestamp").value
        for i, grid in enumerate(grids):
            recent = series.loc[grid[0] : grid[-1]]
            batch[i, :, j] = recent.reindex(grid, method="ffill")
    return batch


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channels-dir", required=True, type=Path)
    parser.add_argument("--channels", required=True, nargs="+")
    parser.add_argument("--times", required=True, type=Path)
    parser.add_argument("--step", required=True, type=pd.Timedelta)
    parser.add_argument("--mission", required=True, choices=TEST_START)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)

    requested = pd.read_parquet(args.times)["time"]
    if not pd.api.types.is_datetime64_dtype(requested.dtype):
        raise ValueError("Expected timezone-naive timestamps")
    times = pd.DatetimeIndex(requested)
    if times.hasnans or not (times < TEST_START[args.mission]).all():
        raise ValueError("All times must precede the test split")
    if not args.step > pd.Timedelta(0):
        raise ValueError("Step must be positive")

    count = len(args.channels)
    encode = load_encoder(count)
    columns = [f"v{i}" for i in range(count * WIDTH)]
    schema = pa.schema([("time", pa.timestamp("ns"))] + [(c, pa.float32()) for c in columns])
    with pq.ParquetWriter(args.out, schema, use_dictionary=False) as writer:
        for start in range(0, len(times), 128):
            chunk = times[start : start + 128]
            vectors = np.full((len(chunk), len(columns)), np.nan, dtype=np.float32)
            for i, values in enumerate(windows(args.channels_dir, args.channels, chunk, args.step)):
                mask = np.isfinite(values)
                if mask.any(axis=0).all():
                    values[~mask] = 0
                    vectors[i] = encode(values, mask)
            result = pd.DataFrame(vectors, columns=columns)
            result.insert(0, "time", chunk)
            writer.write_table(pa.Table.from_pandas(result, schema=schema, preserve_index=False))


if __name__ == "__main__":
    main()
