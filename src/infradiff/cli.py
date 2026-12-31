"""Command line interface for InfraDiff."""

import argparse
import json
from pathlib import Path
import sys

from .core import diff
from .readers import read_table


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="infradiff",
        description="Compare two UTF-8 CSV or JSON tables by unique key.",
        epilog="Exit codes: 0 equal, 1 different, 2 invalid input or arguments.",
        allow_abbrev=False,
    )
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--key", required=True, help="unique key column")
    parser.add_argument("--columns", required=True, help="comma-separated column names")
    parser.add_argument("--format", choices=["json"], default="json")
    args = parser.parse_args(argv)
    columns = args.columns.split(",")
    required = {args.key, *columns}
    tables = []
    for side, path in (("before", args.before), ("after", args.after)):
        try:
            tables.append(read_table(path, required))
        except ValueError as exc:
            print(f"infradiff: {side}: {exc}", file=sys.stderr)
            return 2
    try:
        report = diff(*tables, key=args.key, columns=columns)
    except ValueError as exc:
        print(f"infradiff: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(report, separators=(",", ":")))
    return int(bool(report["added"] or report["removed"] or report["changed"]))
