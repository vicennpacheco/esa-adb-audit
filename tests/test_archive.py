from __future__ import annotations

import hashlib
import io
import pickle
import struct
import zipfile
import zlib
from pathlib import Path

import inflate64
import numpy as np
import pandas as pd
import pytest

from esa_audit.archive import (
    MISSION_MD5,
    ArchiveError,
    convert_channels,
    extract_labels,
    read_member,
    verify_md5,
)


def _compress_entry(data: bytes, method: int) -> bytes:
    if method == 0:
        return data
    if method == 8:
        compressor = zlib.compressobj(wbits=-zlib.MAX_WBITS)
        return compressor.compress(data) + compressor.flush()
    if method == 9:
        deflater = inflate64.Deflater()
        return deflater.deflate(data) + deflater.flush()
    return data


def _build_zip(
    entries: list[tuple[str, bytes, int]],
    *,
    crc_overrides: dict[str, int] | None = None,
    size_overrides: dict[str, int] | None = None,
) -> bytes:
    """Build a standard ZIP archive supporting methods 0, 8, and 9 (Deflate64)."""
    crc_overrides = crc_overrides or {}
    size_overrides = size_overrides or {}

    local_parts: list[bytes] = []
    central_parts: list[bytes] = []
    offset = 0

    for name, raw_data, method in entries:
        name_bytes = name.encode("utf-8")
        compressed = _compress_entry(raw_data, method)
        crc = crc_overrides.get(name, zlib.crc32(raw_data) & 0xFFFFFFFF)
        uncompressed_size = size_overrides.get(name, len(raw_data))
        compressed_size = len(compressed)
        version_needed = 21 if method == 9 else 20

        local_header = struct.pack(
            "<4sHHHHHIIIHH",
            b"PK\x03\x04",
            version_needed,
            0,  # flags
            method,
            0,  # mod time
            0,  # mod date
            crc,
            compressed_size,
            uncompressed_size,
            len(name_bytes),
            0,  # extra len
        )
        local_record = local_header + name_bytes + compressed
        local_parts.append(local_record)

        central_header = struct.pack(
            "<4sHHHHHHIIIHHHHHII",
            b"PK\x01\x02",
            version_needed,
            version_needed,
            0,  # flags
            method,
            0,  # mod time
            0,  # mod date
            crc,
            compressed_size,
            uncompressed_size,
            len(name_bytes),
            0,  # extra len
            0,  # comment len
            0,  # disk number
            0,  # internal attrs
            0,  # external attrs
            offset,
        )
        central_parts.append(central_header + name_bytes)
        offset += len(local_record)

    central_dir = b"".join(central_parts)
    eocd = struct.pack(
        "<4sHHHHIIH",
        b"PK\x05\x06",
        0,
        0,
        len(entries),
        len(entries),
        len(central_dir),
        offset,
        0,
    )
    return b"".join(local_parts) + central_dir + eocd


def _make_channel_zip_bytes(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    df.to_pickle(buf, compression="zip")
    return buf.getvalue()


def _md5_bytes(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


class _ExploitPayload:
    """Pickle payload that creates a marker file if unpickled."""

    def __init__(self, marker_path: str) -> None:
        self.marker_path = marker_path

    def __reduce__(self):
        return (Path.write_text, (Path(self.marker_path), "pwned"))


def test_mission_md5_constants() -> None:
    assert MISSION_MD5 == {
        "mission1": "9770ad12ed730238f37c42d5c27ab436",
        "mission2": "bfc72012691427d9327eb41f726ce45e",
    }


def test_verify_md5_valid_mismatch_and_missing(tmp_path: Path) -> None:
    target = tmp_path / "sample.zip"
    payload = b"esa-adb-test-payload"
    target.write_bytes(payload)
    digest = _md5_bytes(payload)

    verify_md5(target, digest)
    verify_md5(target, digest.upper())

    with pytest.raises(ArchiveError):
        verify_md5(target, "0" * 32)

    with pytest.raises(ArchiveError):
        verify_md5(tmp_path / "does_not_exist.zip", digest)


def test_read_member_supports_stored_deflate_and_deflate64(tmp_path: Path) -> None:
    large_payload = (b"telemetry-row,1.2345\n" * 10_000) + bytes(range(256))
    zip_bytes = _build_zip(
        [
            ("stored.txt", b"stored payload", 0),
            ("deflated.txt", b"deflated payload " * 100, 8),
            ("deflate64.bin", large_payload, 9),
            ("empty64.bin", b"", 9),
        ]
    )
    zip_path = tmp_path / "methods.zip"
    zip_path.write_bytes(zip_bytes)

    with zipfile.ZipFile(zip_path, "r") as archive:
        assert read_member(archive, "stored.txt") == b"stored payload"
        assert read_member(archive, "deflated.txt") == b"deflated payload " * 100
        assert read_member(archive, "deflate64.bin") == large_payload
        assert read_member(archive, "empty64.bin") == b""


@pytest.mark.parametrize("method", [0, 8, 9])
def test_read_member_bad_crc_raises(tmp_path: Path, method: int) -> None:
    payload = b"check crc on every method" * 20
    bad_crc = (zlib.crc32(payload) ^ 0x1) & 0xFFFFFFFF
    zip_bytes = _build_zip(
        [("data.bin", payload, method)],
        crc_overrides={"data.bin": bad_crc},
    )
    zip_path = tmp_path / f"bad_crc_{method}.zip"
    zip_path.write_bytes(zip_bytes)

    with zipfile.ZipFile(zip_path, "r") as archive, pytest.raises(ArchiveError, match="CRC"):
        read_member(archive, "data.bin")


def test_read_member_size_mismatch_missing_and_unsupported_method(tmp_path: Path) -> None:
    payload = b"hello deflate64" * 10
    zip_bytes = _build_zip(
        [
            ("bad_size.bin", payload, 9),
            ("unsupported.bin", payload, 12),
        ],
        size_overrides={"bad_size.bin": len(payload) + 1},
    )
    zip_path = tmp_path / "errors.zip"
    zip_path.write_bytes(zip_bytes)

    with zipfile.ZipFile(zip_path, "r") as archive:
        with pytest.raises(ArchiveError, match="size"):
            read_member(archive, "bad_size.bin")
        with pytest.raises(ArchiveError, match="method"):
            read_member(archive, "unsupported.bin")
        with pytest.raises(ArchiveError, match="not found"):
            read_member(archive, "missing.bin")


def test_extract_labels_deflate64(tmp_path: Path) -> None:
    labels_csv = b"ID,Channel,StartTime,EndTime\nid_1,channel_41,2007-01-01,2007-01-02\n"
    types_csv = (
        b"ID,Class,Subclass,Category,Dimensionality,Locality,Length\nid_1,1,1,Anomaly,1,1,1\n"
    )
    channels_csv = (
        b"Channel,Subsystem,Physical Unit,Group,Target,Categorical\nchannel_41,S1,V,G1,YES,NO\n"
    )

    zip_bytes = _build_zip(
        [
            ("ESA-Mission1/labels.csv", labels_csv, 9),
            ("ESA-Mission1/anomaly_types.csv", types_csv, 9),
            ("ESA-Mission1/channels.csv", channels_csv, 9),
            ("ESA-Mission1/channels/channel_41.zip", b"not-a-csv", 9),
        ]
    )
    zip_path = tmp_path / "ESA-Mission1.zip"
    zip_path.write_bytes(zip_bytes)

    out_dir = tmp_path / "labels_out"
    extracted = extract_labels(zip_path, out_dir)

    assert sorted(p.name for p in extracted) == [
        "anomaly_types.csv",
        "channels.csv",
        "labels.csv",
    ]
    assert (out_dir / "labels.csv").read_bytes() == labels_csv
    assert (out_dir / "anomaly_types.csv").read_bytes() == types_csv
    assert (out_dir / "channels.csv").read_bytes() == channels_csv
    assert not (out_dir / "channel_41.zip").exists()


def test_convert_channels_md5_mismatch_does_not_open_pickle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    marker = tmp_path / "pickle_executed.txt"
    evil_pickle = pickle.dumps(_ExploitPayload(str(marker)))
    inner_buf = io.BytesIO()
    with zipfile.ZipFile(inner_buf, "w", compression=zipfile.ZIP_DEFLATED) as inner_zf:
        inner_zf.writestr("channel_41.pkl", evil_pickle)

    zip_bytes = _build_zip([("ESA-Mission1/channels/channel_41.zip", inner_buf.getvalue(), 9)])
    zip_path = tmp_path / "evil.zip"
    zip_path.write_bytes(zip_bytes)

    read_pickle_called = False
    original_read_pickle = pd.read_pickle

    def spy_read_pickle(*args, **kwargs):
        nonlocal read_pickle_called
        read_pickle_called = True
        return original_read_pickle(*args, **kwargs)

    monkeypatch.setattr(pd, "read_pickle", spy_read_pickle)

    with pytest.raises(ArchiveError, match="MD5"):
        convert_channels(zip_path, tmp_path / "out", expected_md5="f" * 32)

    assert not read_pickle_called
    assert not marker.exists()


def test_convert_channels_numeric_and_categorical_preserves_values(tmp_path: Path) -> None:
    # Duplicate timestamps, high-precision float64, NaN
    num_index = pd.DatetimeIndex(
        [
            "2007-01-01 00:00:00",
            "2007-01-01 00:00:00",
            "2007-01-01 00:00:01.123456",
            "2007-01-01 00:00:05",
        ]
    )
    precise_val = 1.1234567890123457
    num_df = pd.DataFrame(
        {"channel_41": [precise_val, 2.0, np.nan, -0.000000123456789]},
        index=num_index,
    )

    # Categorical / string channel with timezone-aware UTC timestamps
    cat_index = pd.DatetimeIndex(
        [
            "2007-01-01 00:00:00+00:00",
            "2007-01-01 00:00:10+00:00",
            "2007-01-01 00:00:20+00:00",
        ]
    )
    cat_df = pd.DataFrame(
        {"channel_42": ["NOMINAL", "SAFE_MODE", "NOMINAL"]},
        index=cat_index,
    )

    zip_bytes = _build_zip(
        [
            ("ESA-Mission1/channels/channel_41.zip", _make_channel_zip_bytes(num_df), 9),
            ("ESA-Mission1/channels/channel_42.zip", _make_channel_zip_bytes(cat_df), 9),
        ]
    )
    zip_path = tmp_path / "ESA-Mission1.zip"
    zip_path.write_bytes(zip_bytes)

    out_dir = tmp_path / "parquet"
    paths = convert_channels(zip_path, out_dir, expected_md5=_md5_bytes(zip_bytes))

    assert [p.name for p in paths] == ["channel_41.parquet", "channel_42.parquet"]

    out_41 = pd.read_parquet(out_dir / "channel_41.parquet")
    assert list(out_41.columns) == ["timestamp", "value"]
    assert len(out_41) == 4
    assert out_41["value"].iloc[0] == precise_val
    assert out_41["value"].iloc[1] == 2.0
    assert pd.isna(out_41["value"].iloc[2])
    assert out_41["value"].iloc[3] == -0.000000123456789
    assert out_41["timestamp"].iloc[0] == out_41["timestamp"].iloc[1]
    assert out_41["timestamp"].dt.tz is None

    out_42 = pd.read_parquet(out_dir / "channel_42.parquet")
    assert list(out_42.columns) == ["timestamp", "value"]
    assert out_42["value"].tolist() == ["NOMINAL", "SAFE_MODE", "NOMINAL"]
    assert out_42["timestamp"].dt.tz is None
    assert out_42["timestamp"].iloc[0] == pd.Timestamp("2007-01-01 00:00:00")


def test_convert_channels_subset_and_skips_existing(tmp_path: Path) -> None:
    idx = pd.date_range("2007-01-01", periods=2, freq="s")
    df_41 = pd.DataFrame({"channel_41": [1.0, 2.0]}, index=idx)
    df_42 = pd.DataFrame({"channel_42": [3.0, 4.0]}, index=idx)

    zip_bytes = _build_zip(
        [
            ("ESA-Mission1/channels/channel_41.zip", _make_channel_zip_bytes(df_41), 9),
            ("ESA-Mission1/channels/channel_42.zip", _make_channel_zip_bytes(df_42), 9),
        ]
    )
    zip_path = tmp_path / "ESA-Mission1.zip"
    zip_path.write_bytes(zip_bytes)
    md5 = _md5_bytes(zip_bytes)

    out_dir = tmp_path / "parquet"
    out_dir.mkdir()
    existing = out_dir / "channel_41.parquet"
    existing.write_bytes(b"sentinel-do-not-overwrite")

    paths = convert_channels(
        zip_path,
        out_dir,
        expected_md5=md5,
        channels=["channel_41"],
    )
    assert paths == [existing]
    assert existing.read_bytes() == b"sentinel-do-not-overwrite"
    assert not (out_dir / "channel_42.parquet").exists()


def test_convert_channels_nonexistent_channel_raises(tmp_path: Path) -> None:
    idx = pd.date_range("2007-01-01", periods=2, freq="s")
    df_41 = pd.DataFrame({"channel_41": [1.0, 2.0]}, index=idx)

    zip_bytes = _build_zip(
        [("ESA-Mission1/channels/channel_41.zip", _make_channel_zip_bytes(df_41), 9)]
    )
    zip_path = tmp_path / "ESA-Mission1.zip"
    zip_path.write_bytes(zip_bytes)

    with pytest.raises(ArchiveError, match="channel_999"):
        convert_channels(
            zip_path,
            tmp_path / "parquet",
            expected_md5=_md5_bytes(zip_bytes),
            channels=["channel_999"],
        )


def test_convert_channels_interruption_leaves_no_corrupt_parquet(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    idx = pd.date_range("2007-01-01", periods=2, freq="s")
    df_41 = pd.DataFrame({"channel_41": [1.0, 2.0]}, index=idx)

    zip_bytes = _build_zip(
        [("ESA-Mission1/channels/channel_41.zip", _make_channel_zip_bytes(df_41), 9)]
    )
    zip_path = tmp_path / "ESA-Mission1.zip"
    zip_path.write_bytes(zip_bytes)

    def interrupted_to_parquet(self, path, *args, **kwargs):
        Path(path).write_bytes(b"partial-corrupt-bytes")
        raise KeyboardInterrupt("simulated interruption")

    monkeypatch.setattr(pd.DataFrame, "to_parquet", interrupted_to_parquet)

    out_dir = tmp_path / "parquet"
    with pytest.raises(KeyboardInterrupt):
        convert_channels(zip_path, out_dir, expected_md5=_md5_bytes(zip_bytes))

    assert not (out_dir / "channel_41.parquet").exists()
    assert list(out_dir.iterdir()) == []
