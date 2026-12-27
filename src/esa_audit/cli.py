import argparse
import sys
from pathlib import Path

import pandas as pd

from esa_audit import __version__
from esa_audit.archive import (
    MISSION_MD5,
    ArchiveError,
    convert_channels,
    extract_labels,
    verify_md5,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="esa-audit")
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    subparsers = parser.add_subparsers(dest="command")
    prepare = subparsers.add_parser("prepare", help="Verify and prepare an ESA-ADB mission archive")
    prepare.add_argument("--zip", dest="zip_path", type=Path, required=True)
    prepare.add_argument("--mission", choices=tuple(MISSION_MD5), required=True)
    prepare.add_argument("--out", type=Path, required=True)
    return parser


def _prepare(args: argparse.Namespace) -> int:
    expected_md5 = MISSION_MD5[args.mission]
    try:
        verify_md5(args.zip_path, expected_md5)
        csv_files = extract_labels(args.zip_path, args.out)
        channels = pd.read_csv(args.out / "channels.csv")
        target_channels = channels.loc[channels["Target"] == "YES", "Channel"].tolist()
        channels_dir = args.out / "channels"
        parquet_files = convert_channels(
            args.zip_path,
            channels_dir,
            expected_md5=expected_md5,
            channels=target_channels,
        )
    except ArchiveError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"CSV files: {len(csv_files)} in {args.out}")
    print(f"Target channels: {len(parquet_files)} in {channels_dir}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "prepare":
        return _prepare(args)
    parser.print_help()
    return 0
