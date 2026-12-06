#!/usr/bin/env python3
"""Local keyword search over configured scene logs and OKF notes."""

import argparse
import json
import signal
import sqlite3
import sys
from pathlib import Path

from search_index import default_config, index_path, load_roots, search, status


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def options(parser):
    parser.add_argument("--index", type=Path, default=argparse.SUPPRESS, help="override the index database path")
    parser.add_argument("--config", type=Path, default=argparse.SUPPRESS, help="override the writer's JSON config")


def stop(_signum, _frame):
    raise KeyboardInterrupt


def main(argv=None):
    parser = Parser(description=__doc__)
    options(parser)
    commands = parser.add_subparsers(dest="command", required=True)
    query = commands.add_parser("search", help="rank literal words and quoted phrases")
    query.add_argument("text")
    query.add_argument("--root")
    query.add_argument("--kind", choices=("rp", "canon"))
    query.add_argument("--campaign")
    query.add_argument("--limit", type=int, default=10)
    options(query)
    for name, help_text in (("watch", "maintain the index in the foreground"),
                            ("status", "report counts, index version and writer state"),
                            ("rebuild", "reconcile and rehash an offline index")):
        options(commands.add_parser(name, help=help_text))

    try:
        args = parser.parse_args(argv)
        index = index_path(getattr(args, "index", None))
        if args.command == "search":
            result = search(args.text, index=index, root=args.root, kind=args.kind,
                            campaign=args.campaign, limit=args.limit)
        elif args.command == "status":
            result = status(index)
        else:
            from search_watch import run_writer

            roots = load_roots(getattr(args, "config", default_config()))
            previous = signal.signal(signal.SIGTERM, stop)
            try:
                run_writer(roots, index, rebuild=args.command == "rebuild")
            finally:
                signal.signal(signal.SIGTERM, previous)
            result = status(index)
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(json.dumps({"error": str(exc)}))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
