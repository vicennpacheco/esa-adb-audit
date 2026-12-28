"""Start the operator tool: python -m esa_audit.tool --demo"""

import argparse
import socket
import sqlite3
import sys
import threading
import webbrowser
from contextlib import closing
from pathlib import Path

import pandas as pd

from esa_audit.manifest import TEST_START
from esa_audit.tool.session import Session, read_tips, tips_path, verify_database
from esa_audit.tool.sources import demo_source, mission1_source

HOST = "127.0.0.1"


def parse(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m esa_audit.tool", description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true", help="use synthetic telemetry")
    source.add_argument("--verify", action="store_true", help="check the saved audit chains")
    source.add_argument("--data", type=Path, metavar="DIR", help="folder with Mission1 converted")
    parser.add_argument("--start", type=pd.Timestamp, default=pd.Timestamp("2004-11-01"))
    parser.add_argument(
        "--end",
        type=pd.Timestamp,
        default=TEST_START["mission1"],
        help="not included; at most 2007-01-01, where the test period begins",
    )
    parser.add_argument("--db", type=Path, default=Path("data/tool.sqlite"), help="saved answers")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--recommend",
        action="store_true",
        help="experimental: never hold back alerts; show each one next to the closest past case",
    )
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser")
    return parser.parse_args(argv)


def warn_unchecked(database: Path, runs: list[int]) -> None:
    for run in runs:
        print(
            f"Warning: cannot tell whether the last entries of run {run} were removed, "
            f"because {tips_path(database)} does not mention it.",
            file=sys.stderr,
        )


def main(argv: list[str] | None = None) -> int:
    args = parse(argv)
    if args.verify:
        try:
            remembered = read_tips(args.db)
            with closing(sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                db.execute("BEGIN")
                runs = verify_database(db, remembered)
            if not runs:
                raise ValueError("No saved runs.")
            for run, (count, digest) in runs.items():
                print(f"Run {run}, {count} entries, SHA-256 {digest}")
            warn_unchecked(args.db, sorted(runs.keys() - remembered.keys()))
            return 0
        except (OSError, ValueError, sqlite3.Error) as error:
            print(f"Cannot verify {args.db}: {error}", file=sys.stderr)
            return 1
    try:
        import uvicorn

        from esa_audit.tool.app import create_app
    except ModuleNotFoundError as error:
        print(f"{error}. Start it with: uv run --extra tool ...", file=sys.stderr)
        return 1

    try:
        # Listen first: a busy port should fail before loading years of telemetry.
        listener = socket.create_server((HOST, args.port))
    except OSError as error:
        print(f"Cannot use port {args.port}: {error}. Try --port 8001.", file=sys.stderr)
        return 1

    with listener:
        print("Preparing telemetry...", flush=True)
        try:
            source = (
                demo_source()
                if args.demo
                else mission1_source(args.data, start=args.start, end=args.end)
            )
        except (OSError, ValueError) as error:
            print(f"Cannot open the data: {error}", file=sys.stderr)
            return 1
        args.db.parent.mkdir(parents=True, exist_ok=True)
        try:
            session = Session(source, args.db, recommend=args.recommend)
        except (OSError, ValueError, sqlite3.Error) as error:
            print(f"Cannot open {args.db}: {error}", file=sys.stderr)
            return 1
        warn_unchecked(args.db, session.unchecked)

        url = f"http://{HOST}:{args.port}"
        mode = " (recommend only, experimental)" if args.recommend else ""
        print(f"{source.name}{mode} ready at {url}", flush=True)
        print(f"Answers are saved in {args.db}. Press Ctrl+C to stop.", flush=True)
        if not args.no_browser:
            threading.Timer(0.5, webbrowser.open, [url]).start()
        server = uvicorn.Server(uvicorn.Config(create_app(session), log_level="warning"))
        try:
            server.run(sockets=[listener])
        except KeyboardInterrupt:
            pass
        session.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
