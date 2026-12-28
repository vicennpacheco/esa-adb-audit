"""Reading official ESA-ADB ZIP archives (including Deflate64) and converting channels to Parquet."""

from __future__ import annotations

import hashlib
import io
import os
import pickle
import struct
import tempfile
import zipfile
import zlib
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import BinaryIO

import inflate64
import pandas as pd

MISSION_MD5: dict[str, str] = {
    "mission1": "9770ad12ed730238f37c42d5c27ab436",
    "mission2": "bfc72012691427d9327eb41f726ce45e",
}

_ZIP_DEFLATE64 = 9
_LOCAL_HEADER_STRUCT = struct.Struct("<4sHHHHHIIIHH")
_LOCAL_HEADER_SIGNATURE = b"PK\x03\x04"
_CHUNK_SIZE = 1024 * 1024  # 1 MiB
_DEFLATE64_CHUNK_SIZE = 32  # Small slices bound Deflate64 expansion (~64 KiB/symbol).
# Largest member in ESA-Mission1.zip is channels/channel_74.zip (106.5 MB stored;
# ESA-Mission2.zip is 4.1 GB total vs 3.8 GB). 512 MiB gives ~5x headroom while
# capping memory against decompression bombs.
MAX_MEMBER_SIZE = 512 * 1024 * 1024  # 512 MiB
# The pickle inside a channel ZIP. 2 GiB holds 134 million samples of 16 bytes (time and
# value). Deflate can expand 512 MiB about a thousand times, so it needs its own limit.
MAX_PICKLE_SIZE = 2 * 1024 * 1024 * 1024  # 2 GiB


class ArchiveError(Exception):
    """Raised when an archive is missing, corrupted, unsupported, or fails verification."""


def _validate_member_name(name: str) -> None:
    """Reject ZIP member paths that could escape the target directory."""
    if not name or "\x00" in name or "\\" in name or ":" in name:
        raise ArchiveError(f"Unsafe member path in archive: {name!r}")
    posix = PurePosixPath(name)
    windows = PureWindowsPath(name)
    if posix.is_absolute() or windows.is_absolute() or windows.drive:
        raise ArchiveError(f"Unsafe member path in archive: {name!r}")
    if ".." in posix.parts or ".." in windows.parts:
        raise ArchiveError(f"Unsafe member path in archive: {name!r}")


def _safe_target_path(out_dir: Path, filename: str) -> Path:
    """Return a destination path inside out_dir and verify it does not escape."""
    base = out_dir.resolve()
    target = (out_dir / filename).resolve()
    if not target.is_relative_to(base):
        raise ArchiveError(f"Target path escapes output directory: {filename!r}")
    return out_dir / filename


def _open_verified(path: Path, expected: str) -> BinaryIO:
    """Check the MD5 digest of a file and return that same open file, back at the start."""
    expected_norm = expected.strip().lower()
    hasher = hashlib.md5()
    try:
        fh = path.open("rb")
        while chunk := fh.read(_CHUNK_SIZE):
            hasher.update(chunk)
        fh.seek(0)
    except OSError as exc:
        raise ArchiveError(f"Could not read archive {path}: {exc}") from exc

    actual = hasher.hexdigest().lower()
    if actual != expected_norm:
        fh.close()
        raise ArchiveError(f"MD5 mismatch for {path}: expected {expected_norm}, got {actual}")
    return fh


def verify_md5(path: Path, expected: str) -> None:
    """Verify the MD5 digest of a file, raising ArchiveError on mismatch or read failure."""
    _open_verified(path, expected).close()


def read_member(
    archive: zipfile.ZipFile,
    name: str,
    *,
    max_size: int = MAX_MEMBER_SIZE,
) -> bytes:
    """Read and verify a ZIP member, supporting methods 0 (stored), 8 (deflate), and 9 (Deflate64)."""
    _validate_member_name(name)

    matches = [item for item in archive.infolist() if item.filename == name]
    if not matches:
        raise ArchiveError(f"Member not found in archive: {name!r}")
    if len(matches) > 1:
        raise ArchiveError(f"Duplicate member in archive: {name!r}")
    info = matches[0]

    if info.flag_bits & 0x1:
        raise ArchiveError(f"Encrypted ZIP member is not supported: {name!r}")

    if info.file_size > max_size:
        raise ArchiveError(
            f"Member {name!r} exceeds maximum allowed size ({info.file_size} > {max_size} bytes)"
        )

    fp = archive.fp
    if fp is None:
        raise ArchiveError("Archive file is closed")

    method = info.compress_type
    if method not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED, _ZIP_DEFLATE64):
        raise ArchiveError(f"Unsupported compression method {method} for member {name!r}")

    limit = info.file_size
    if method == zipfile.ZIP_STORED and info.compress_size != limit:
        raise ArchiveError(
            f"Uncompressed size mismatch for {name!r}: expected {limit}, got {info.compress_size}"
        )

    try:
        fp.seek(info.header_offset)
        raw_header = fp.read(_LOCAL_HEADER_STRUCT.size)
    except OSError as exc:
        raise ArchiveError(f"Failed to read local header for {name!r}: {exc}") from exc

    if len(raw_header) != _LOCAL_HEADER_STRUCT.size:
        raise ArchiveError(f"Truncated local header for member {name!r}")

    header = _LOCAL_HEADER_STRUCT.unpack(raw_header)
    if header[0] != _LOCAL_HEADER_SIGNATURE:
        raise ArchiveError(f"Invalid local header signature for member {name!r}")

    fname_len, extra_len = header[9], header[10]
    data_offset = info.header_offset + _LOCAL_HEADER_STRUCT.size + fname_len + extra_len
    fp.seek(data_offset)

    out_chunks: list[bytes] = []
    remaining = info.compress_size
    total_out = 0

    if method == zipfile.ZIP_STORED:
        while remaining > 0:
            chunk = fp.read(min(_CHUNK_SIZE, remaining))
            if not chunk:
                raise ArchiveError(f"Truncated compressed data for member {name!r}")
            remaining -= len(chunk)
            out_chunks.append(chunk)
    elif method == zipfile.ZIP_DEFLATED:
        decompressor = zlib.decompressobj(-zlib.MAX_WBITS)
        try:
            while remaining > 0:
                chunk = fp.read(min(_CHUNK_SIZE, remaining))
                if not chunk:
                    raise ArchiveError(f"Truncated compressed data for member {name!r}")
                remaining -= len(chunk)
                piece = decompressor.decompress(chunk, limit - total_out + 1)
                total_out += len(piece)
                if total_out > limit:
                    raise ArchiveError(
                        f"Decompressed data for {name!r} exceeds declared size {limit}"
                    )
                out_chunks.append(piece)
            tail = decompressor.flush()
            total_out += len(tail)
            if total_out > limit:
                raise ArchiveError(f"Decompressed data for {name!r} exceeds declared size {limit}")
            out_chunks.append(tail)
        except zlib.error as exc:
            raise ArchiveError(f"Deflate decompression failed for {name!r}: {exc}") from exc
        if not decompressor.eof:
            raise ArchiveError(f"Incomplete deflate stream for member {name!r}")
    else:  # _ZIP_DEFLATE64
        inflater = inflate64.Inflater()
        try:
            while remaining > 0:
                chunk = fp.read(min(_DEFLATE64_CHUNK_SIZE, remaining))
                if not chunk:
                    raise ArchiveError(f"Truncated compressed data for member {name!r}")
                remaining -= len(chunk)
                piece = inflater.inflate(chunk)
                total_out += len(piece)
                if total_out > limit:
                    raise ArchiveError(
                        f"Decompressed data for {name!r} exceeds declared size {limit}"
                    )
                out_chunks.append(piece)
        except (inflate64.error, ValueError) as exc:
            raise ArchiveError(f"Deflate64 decompression failed for {name!r}: {exc}") from exc
        if not inflater.eof:
            raise ArchiveError(f"Incomplete Deflate64 stream for member {name!r}")

    data = b"".join(out_chunks)
    if len(data) != limit:
        raise ArchiveError(
            f"Uncompressed size mismatch for {name!r}: expected {limit}, got {len(data)}"
        )

    actual_crc = zlib.crc32(data) & 0xFFFFFFFF
    if actual_crc != info.CRC:
        raise ArchiveError(
            f"CRC mismatch for {name!r}: expected {info.CRC:#010x}, got {actual_crc:#010x}"
        )

    return data


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=target.parent,
            prefix=f".{target.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = Path(tmp_file.name)
            tmp_file.write(data)
        os.replace(tmp_path, target)
    except BaseException:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise


def _atomic_write_parquet(df: pd.DataFrame, target: Path) -> None:
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=target.parent,
            prefix=f".{target.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = Path(tmp_file.name)
        df.to_parquet(tmp_path, index=False)
        os.replace(tmp_path, target)
    except BaseException:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise


def extract_labels(zip_path: Path, out_dir: Path) -> list[Path]:
    """Extract top-level CSV label and metadata files from an ESA-ADB ZIP archive into out_dir."""
    try:
        archive_ctx = zipfile.ZipFile(zip_path, "r")
    except (OSError, zipfile.BadZipFile) as exc:
        raise ArchiveError(f"Could not open ZIP archive {zip_path}: {exc}") from exc

    with archive_ctx as archive:
        csv_members: dict[str, tuple[str, str]] = {}
        seen_names: set[str] = set()
        for member_name in archive.namelist():
            _validate_member_name(member_name)
            if member_name in seen_names:
                raise ArchiveError(f"Duplicate member in archive: {member_name!r}")
            seen_names.add(member_name)
            if member_name.endswith("/"):
                continue
            parts = PurePosixPath(member_name).parts
            if not parts or "__MACOSX" in parts:
                continue
            if any(parent in {"channels", "telecommands"} for parent in parts[:-1]):
                continue
            filename = parts[-1]
            if not filename.lower().endswith(".csv"):
                continue
            key = filename.lower()
            if key in csv_members:
                raise ArchiveError(f"Duplicate CSV member name in archive: {filename!r}")
            csv_members[key] = (filename, member_name)

        if not csv_members:
            raise ArchiveError(f"No CSV label files found in archive {zip_path}")

        out_dir.mkdir(parents=True, exist_ok=True)
        extracted: list[Path] = []
        for filename, member_name in sorted(csv_members.values()):
            data = read_member(archive, member_name)
            target = _safe_target_path(out_dir, filename)
            _atomic_write_bytes(target, data)
            extracted.append(target)

    return extracted


def _load_channel_dataframe(inner_zip_bytes: bytes, channel_name: str) -> pd.DataFrame:
    try:
        with zipfile.ZipFile(io.BytesIO(inner_zip_bytes)) as inner:
            [info] = inner.infolist()
            if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                raise ArchiveError(f"Unsupported compression in channel {channel_name!r}")
            if info.file_size > MAX_PICKLE_SIZE:
                raise ArchiveError(
                    f"Pickle in channel {channel_name!r} exceeds maximum allowed size "
                    f"({info.file_size} > {MAX_PICKLE_SIZE} bytes)"
                )
            # Asking for a number of bytes makes zipfile stop expanding there.
            with inner.open(info) as file:
                content = file.read(info.file_size)
        raw = pd.read_pickle(io.BytesIO(content), compression=None)
    except (
        OSError,
        EOFError,
        ValueError,
        RuntimeError,  # What zipfile raises for an encrypted member.
        zipfile.BadZipFile,
        pickle.UnpicklingError,
    ) as exc:
        raise ArchiveError(f"Failed to read channel pickle {channel_name!r}: {exc}") from exc

    if not isinstance(raw, pd.DataFrame) or len(raw.columns) != 1:
        raise ArchiveError(
            f"Expected single-column DataFrame for {channel_name!r}, got {type(raw).__name__}"
        )

    if not pd.api.types.is_datetime64_any_dtype(raw.index):
        raise ArchiveError(f"Expected datetime index for {channel_name!r}, got {raw.index.dtype}")

    timestamps = raw.index
    if isinstance(timestamps.dtype, pd.DatetimeTZDtype):
        timestamps = timestamps.tz_convert("UTC").tz_localize(None)

    values = raw.iloc[:, 0].reset_index(drop=True)
    return pd.DataFrame({"timestamp": timestamps, "value": values})


def convert_channels(
    zip_path: Path,
    out_dir: Path,
    *,
    expected_md5: str,
    channels: list[str] | None = None,
) -> list[Path]:
    """Verify the outer archive MD5 and convert channel pickles to Parquet files one at a time."""
    # Opening the path again could find another file there, so the ZIP is read from this one.
    verified = _open_verified(zip_path, expected_md5)
    try:
        archive_ctx = zipfile.ZipFile(verified)
    except (OSError, zipfile.BadZipFile) as exc:
        verified.close()
        raise ArchiveError(f"Could not open ZIP archive {zip_path}: {exc}") from exc

    with verified, archive_ctx as archive:
        channel_members: dict[str, str] = {}
        seen_names: set[str] = set()
        seen_channel_keys: set[str] = set()
        for member_name in archive.namelist():
            _validate_member_name(member_name)
            if member_name in seen_names:
                raise ArchiveError(f"Duplicate member in archive: {member_name!r}")
            seen_names.add(member_name)
            if member_name.endswith("/"):
                continue
            parts = PurePosixPath(member_name).parts
            if len(parts) < 2 or "__MACOSX" in parts:
                continue
            if parts[-2] == "channels" and parts[-1].endswith(".zip"):
                channel_name = PurePosixPath(parts[-1]).stem
                channel_key = channel_name.lower()
                if channel_key in seen_channel_keys:
                    raise ArchiveError(f"Duplicate channel member in archive: {channel_name!r}")
                seen_channel_keys.add(channel_key)
                channel_members[channel_name] = member_name

        if channels is None:
            selected = sorted(channel_members)
        else:
            selected = list(dict.fromkeys(channels))
            missing = [ch for ch in selected if ch not in channel_members]
            if missing:
                raise ArchiveError(f"Channel(s) not found in archive: {', '.join(missing)}")

        out_dir.mkdir(parents=True, exist_ok=True)
        written: list[Path] = []
        for channel_name in selected:
            target = _safe_target_path(out_dir, f"{channel_name}.parquet")
            if target.exists():
                written.append(target)
                continue

            inner_bytes = read_member(archive, channel_members[channel_name])
            df = _load_channel_dataframe(inner_bytes, channel_name)
            del inner_bytes
            _atomic_write_parquet(df, target)
            del df
            written.append(target)

    return written
