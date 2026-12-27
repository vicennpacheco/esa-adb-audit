"""Start the operator tool: python -m esa_audit.tool --demo"""

import argparse
import socket
import sys
import threading
import webbrowser
from pathlib import Path

import pandas as pd

from esa_audit.manifest import TEST_START
from esa_audit.tool.session import Session
from esa_audit.tool.sources import demo_source, mission1_source

HOST = "127.0.0.1"


def parse(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m esa_audit.tool", description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true", help="use synthetic telemetry")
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
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse(argv)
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
        session = Session(source, args.db)

        url = f"http://{HOST}:{args.port}"
        print(f"{source.name} ready at {url}", flush=True)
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
