"""Private operator CLI for analytics reporting and retained data cleanup."""

import argparse
from datetime import datetime
import json
import sqlite3

from app.services.commercial_analytics import AnalyticsStore
from app.services.commercial_features import load_commercial_features


def timestamp(text):
    try:
        value = datetime.fromisoformat(text)
        if value.tzinfo is None or value.microsecond:
            raise ValueError
        return int(value.timestamp())
    except (ValueError, OverflowError):
        raise argparse.ArgumentTypeError("Use a timestamp with a UTC designator or offset, in whole seconds.") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    report = commands.add_parser("report")
    report.add_argument("--from", dest="start", type=timestamp, required=True)
    report.add_argument("--to", dest="end", type=timestamp, required=True)
    report.add_argument("--by-campaign", action="store_true")
    commands.add_parser("prune")
    args = parser.parse_args()
    if args.operation == "report" and args.start >= args.end:
        parser.error("--from must precede --to.")
    try:
        store = AnalyticsStore(load_commercial_features())
        result = ({"removed": store.prune()} if args.operation == "prune"
                  else store.report(args.start, args.end, by_campaign=args.by_campaign))
    except (OSError, sqlite3.Error, ValueError):
        parser.exit(1, "The private analytics store is unavailable. Check the preview and storage settings.\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
