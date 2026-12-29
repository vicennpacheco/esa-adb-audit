from __future__ import annotations

import hashlib
import io
import pickle
import struct
import tracemalloc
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


def test_convert_channels_turns_other_time_zones_into_utc(tmp_path: Path) -> None:
    index = pd.DatetimeIndex(["2007-01-01 02:00:00+02:00"])
    channel = _make_channel_zip_bytes(pd.DataFrame({"channel_41": [1.0]}, index=index))
    zip_bytes = _build_zip([("ESA-Mission1/channels/channel_41.zip", channel, 9)])
    zip_path = tmp_path / "ESA-Mission1.zip"
    zip_path.write_bytes(zip_bytes)
    [path] = convert_channels(zip_path, tmp_path / "out", expected_md5=_md5_bytes(zip_bytes))
    assert pd.read_parquet(path).timestamp.tolist() == [pd.Timestamp("2007-01-01")]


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


@pytest.mark.parametrize(
    "unsafe_name",
    [
        "../evil.csv",
        "ESA-Mission1/../../evil.csv",
        "/etc/evil.csv",
        "C:/evil.csv",
        "C:evil.csv",
        "Z:\\evil.csv",
        "..\\evil.csv",
        "ESA-Mission1/C:evil.csv",
    ],
)
def test_extract_labels_rejects_unsafe_member_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, unsafe_name: str
) -> None:
    monkeypatch.chdir(tmp_path)
    zip_bytes = _build_zip([(unsafe_name, b"col\n1\n", 8)])
    zip_path = tmp_path / "unsafe.zip"
    zip_path.write_bytes(zip_bytes)

    out_dir = tmp_path / "nested" / "out"
    with pytest.raises(ArchiveError, match="[Uu]nsafe|[Pp]ath"):
        extract_labels(zip_path, out_dir)

    assert not (tmp_path / "nested" / "evil.csv").exists()
    assert not (tmp_path / "evil.csv").exists()


def test_extract_labels_rejects_windows_absolute_drive_path(tmp_path: Path) -> None:
    escaped = tmp_path / "escaped.csv"
    unsafe_name = str(escaped)
    zip_bytes = _build_zip([(unsafe_name, b"col\n1\n", 8)])
    zip_path = tmp_path / "win_abs.zip"
    zip_path.write_bytes(zip_bytes)

    out_dir = tmp_path / "out"
    with pytest.raises(ArchiveError, match="[Uu]nsafe|[Pp]ath"):
        extract_labels(zip_path, out_dir)

    assert not escaped.exists()


@pytest.mark.parametrize(
    "unsafe_name",
    [
        "../channels/channel_41.zip",
        "/channels/channel_41.zip",
        "C:/channels/channel_41.zip",
        "Z:\\channels\\channel_41.zip",
        "ESA-Mission1/channels/..\\evil.zip",
        "ESA-Mission1/channels/C:evil.zip",
    ],
)
def test_convert_channels_rejects_unsafe_member_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, unsafe_name: str
) -> None:
    monkeypatch.chdir(tmp_path)
    idx = pd.date_range("2007-01-01", periods=2, freq="s")
    df = pd.DataFrame({"channel_41": [1.0, 2.0]}, index=idx)
    zip_bytes = _build_zip([(unsafe_name, _make_channel_zip_bytes(df), 0)])
    zip_path = tmp_path / "unsafe_ch.zip"
    zip_path.write_bytes(zip_bytes)

    out_dir = tmp_path / "nested" / "out"
    with pytest.raises(ArchiveError, match="[Uu]nsafe|[Pp]ath"):
        convert_channels(zip_path, out_dir, expected_md5=_md5_bytes(zip_bytes))

    assert not (tmp_path / "nested" / "evil.parquet").exists()


def test_read_member_rejects_duplicate_member_names(tmp_path: Path) -> None:
    zip_bytes = _build_zip(
        [
            ("data.txt", b"first", 8),
            ("data.txt", b"second", 8),
        ]
    )
    zip_path = tmp_path / "dup.zip"
    zip_path.write_bytes(zip_bytes)

    with (
        zipfile.ZipFile(zip_path, "r") as archive,
        pytest.raises(ArchiveError, match="[Dd]uplicate"),
    ):
        read_member(archive, "data.txt")


@pytest.mark.parametrize(
    "names",
    [
        ("ESA-Mission1/labels.csv", "ESA-Mission1/labels.csv"),
        ("ESA-Mission1/labels.csv", "ESA-Mission1/LABELS.CSV"),
    ],
)
def test_extract_labels_rejects_duplicate_names(tmp_path: Path, names: tuple[str, str]) -> None:
    zip_bytes = _build_zip([(names[0], b"a\n1\n", 8), (names[1], b"a\n2\n", 8)])
    zip_path = tmp_path / "dup_csv.zip"
    zip_path.write_bytes(zip_bytes)

    with pytest.raises(ArchiveError, match="[Dd]uplicate"):
        extract_labels(zip_path, tmp_path / "out")


@pytest.mark.parametrize(
    "names",
    [
        ("ESA-Mission1/channels/channel_41.zip", "ESA-Mission1/channels/channel_41.zip"),
        ("ESA-Mission1/channels/channel_41.zip", "ESA-Mission1/channels/CHANNEL_41.zip"),
    ],
)
def test_convert_channels_rejects_duplicate_names(tmp_path: Path, names: tuple[str, str]) -> None:
    idx = pd.date_range("2007-01-01", periods=2, freq="s")
    payload = _make_channel_zip_bytes(pd.DataFrame({"channel_41": [1.0, 2.0]}, index=idx))
    zip_bytes = _build_zip([(names[0], payload, 0), (names[1], payload, 0)])
    zip_path = tmp_path / "dup_ch.zip"
    zip_path.write_bytes(zip_bytes)

    with pytest.raises(ArchiveError, match="[Dd]uplicate"):
        convert_channels(zip_path, tmp_path / "out", expected_md5=_md5_bytes(zip_bytes))


@pytest.mark.parametrize("method", [8, 9])
def test_read_member_aborts_early_on_undeclared_decompression_bomb(
    tmp_path: Path, method: int
) -> None:
    bomb_payload = b"\x00" * (16 * 1024 * 1024)
    zip_bytes = _build_zip(
        [("bomb.bin", bomb_payload, method)],
        size_overrides={"bomb.bin": 64},
    )
    zip_path = tmp_path / f"bomb_{method}.zip"
    zip_path.write_bytes(zip_bytes)

    with zipfile.ZipFile(zip_path, "r") as archive:
        tracemalloc.start()
        try:
            with pytest.raises(ArchiveError, match="[Ee]xceeds|size"):
                read_member(archive, "bomb.bin")
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()

    assert peak < 4 * 1024 * 1024


def test_read_member_rejects_declared_size_above_limit(tmp_path: Path) -> None:
    payload = b"x" * (128 * 1024)
    zip_bytes = _build_zip([("big.bin", payload, 8)])
    zip_path = tmp_path / "big.zip"
    zip_path.write_bytes(zip_bytes)

    with zipfile.ZipFile(zip_path, "r") as archive:
        assert read_member(archive, "big.bin", max_size=128 * 1024) == payload
        with pytest.raises(ArchiveError, match="maximum|limit"):
            read_member(archive, "big.bin", max_size=64 * 1024)


def test_read_member_rejects_default_limit_before_decompression(tmp_path: Path) -> None:
    zip_bytes = _build_zip(
        [("huge.bin", b"small", 8)],
        size_overrides={"huge.bin": 600 * 1024 * 1024},
    )
    zip_path = tmp_path / "huge.zip"
    zip_path.write_bytes(zip_bytes)

    with (
        zipfile.ZipFile(zip_path, "r") as archive,
        pytest.raises(ArchiveError, match="maximum|limit"),
    ):
        read_member(archive, "huge.bin")


def test_convert_channels_tampered_byte_fails_md5_without_creating_output(tmp_path: Path) -> None:
    idx = pd.date_range("2007-01-01", periods=2, freq="s")
    df = pd.DataFrame({"channel_41": [1.0, 2.0]}, index=idx)
    zip_bytes = bytearray(
        _build_zip([("ESA-Mission1/channels/channel_41.zip", _make_channel_zip_bytes(df), 0)])
    )
    expected_md5 = _md5_bytes(bytes(zip_bytes))
    zip_bytes[-1] ^= 0x01
    zip_path = tmp_path / "tampered.zip"
    zip_path.write_bytes(bytes(zip_bytes))

    out_dir = tmp_path / "out"
    with pytest.raises(ArchiveError, match="MD5"):
        convert_channels(zip_path, out_dir, expected_md5=expected_md5)

    assert not out_dir.exists()


def test_convert_channels_limits_the_inner_zip(tmp_path: Path, monkeypatch) -> None:
    frame = pd.DataFrame({"value": np.zeros(1000)}, index=pd.date_range("2000", periods=1000))
    outer = _build_zip([("M/channels/channel_1.zip", _make_channel_zip_bytes(frame), 0)])
    path = tmp_path / "mission.zip"
    path.write_bytes(outer)
    monkeypatch.setattr("esa_audit.archive.MAX_PICKLE_SIZE", 1000)
    monkeypatch.setattr(pd, "read_pickle", lambda *_, **__: pytest.fail("it was opened"))
    with pytest.raises(ArchiveError, match="maximum allowed size"):
        convert_channels(path, tmp_path / "out", expected_md5=_md5_bytes(outer))
    assert not list((tmp_path / "out").iterdir())


def test_inner_zip_cannot_expand_beyond_its_declared_size(tmp_path: Path) -> None:
    """A bomb that declares 100 bytes, with the right checksum for those 100."""
    content = pickle.dumps(pd.DataFrame({"value": np.zeros(1000)})) + bytes(50 * 1024 * 1024)
    inner = _build_zip(
        [("channel_1", content, 8)],
        size_overrides={"channel_1": 100},
        crc_overrides={"channel_1": zlib.crc32(content[:100])},
    )
    del content
    outer = _build_zip([("M/channels/channel_1.zip", inner, 0)])
    path = tmp_path / "mission.zip"
    path.write_bytes(outer)
    tracemalloc.start()
    try:
        with pytest.raises(ArchiveError, match="Failed to read channel pickle"):
            convert_channels(path, tmp_path / "out", expected_md5=_md5_bytes(outer))
        assert tracemalloc.get_traced_memory()[1] < 10 * 1024 * 1024
    finally:
        tracemalloc.stop()


def test_convert_channels_rejects_inner_compression_without_a_bound(tmp_path: Path) -> None:
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w", zipfile.ZIP_LZMA) as archive:
        archive.writestr("channel_1", b"not opened")
    outer = _build_zip([("M/channels/channel_1.zip", inner.getvalue(), 0)])
    path = tmp_path / "mission.zip"
    path.write_bytes(outer)
    with pytest.raises(ArchiveError, match="Unsupported compression"):
        convert_channels(path, tmp_path / "out", expected_md5=_md5_bytes(outer))


def test_convert_channels_reads_the_same_file_whose_md5_was_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Someone replaces the archive after the MD5 check and before it is opened as a ZIP."""

    def outer(value: float) -> bytes:
        frame = pd.DataFrame({"value": [value]}, index=pd.date_range("2000", periods=1))
        return _build_zip([("M/channels/channel_1.zip", _make_channel_zip_bytes(frame), 0)])

    path, other = tmp_path / "mission.zip", tmp_path / "other.zip"
    original = outer(1.0)
    path.write_bytes(original)
    other.write_bytes(outer(2.0))
    open_zip = zipfile.ZipFile

    def replace_first(*args, **kwargs):
        if other.exists():
            try:
                other.replace(path)
            except PermissionError:  # Windows does not replace a file that is still open.
                other.unlink()
        return open_zip(*args, **kwargs)

    monkeypatch.setattr(zipfile, "ZipFile", replace_first)
    [written] = convert_channels(path, tmp_path / "out", expected_md5=_md5_bytes(original))
    assert pd.read_parquet(written)["value"].tolist() == [1.0]


def test_convert_channels_rejects_an_encrypted_inner_zip(tmp_path: Path) -> None:
    inner = bytearray(_build_zip([("channel_1", b"not opened", 0)]))
    inner[inner.index(b"PK\x01\x02") + 8] |= 0x1  # The flag that marks the member as encrypted.
    outer = _build_zip([("M/channels/channel_1.zip", bytes(inner), 0)])
    path = tmp_path / "mission.zip"
    path.write_bytes(outer)
    with pytest.raises(ArchiveError, match="encrypted"):
        convert_channels(path, tmp_path / "out", expected_md5=_md5_bytes(outer))
