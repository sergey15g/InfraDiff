"""Command line interface for InfraDiff."""

import argparse
import json
from pathlib import Path
import sys
from typing import NoReturn, get_args

from .core import Mode, diff
from .errors import TableError
from .readers import DEFAULT_CSV_FIELD_LIMIT, MAX_CSV_FIELD_LIMIT, read_table


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # argparse errors can contain arbitrary values from argv.
        raise ValueError("invalid_arguments") from None


def _requests_quiet(argv: list[str]) -> bool:
    # Honor silence even when parsing fails before reaching the mode option.
    for index, arg in enumerate(argv):
        if arg == "--":
            break
        if arg in ("--quiet", "--report=quiet"):
            return True
        if arg == "--report" and argv[index + 1:index + 2] == ["quiet"]:
            return True
    return False


def _parse(argv: list[str], silent: bool) -> argparse.Namespace:
    parser = _Parser(
        prog="infradiff",
        description="Compare two UTF-8 CSV or JSON tables by unique key.",
        epilog="Exit codes: 0 equal, 1 different, 2 invalid input or arguments.",
        allow_abbrev=False,
        add_help=not silent,
    )
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--key", required=True, help="unique key column")
    parser.add_argument("--columns", required=True, help="comma-separated column names")
    parser.add_argument("--format", choices=["json"], default="json")
    parser.add_argument(
        "--report", choices=get_args(Mode), action="append",
        help="keys (default) includes IDs and names. counts and positions omit both.",
    )
    parser.add_argument(
        "--quiet", action="append_const", const="quiet", dest="report",
        help="alias for --report quiet: exit status only, even on errors",
    )
    parser.add_argument(
        "--csv-field-limit", type=int, default=DEFAULT_CSV_FIELD_LIMIT, metavar="N",
        help=f"maximum characters per CSV field (default: {DEFAULT_CSV_FIELD_LIMIT})",
    )
    args = parser.parse_args(argv)
    if args.report and len(args.report) > 1:
        raise ValueError("choose one report mode")
    args.report = args.report[0] if args.report else "keys"
    if not 1 <= args.csv_field_limit <= MAX_CSV_FIELD_LIMIT:
        raise ValueError("invalid field size")
    return args


def main(argv: list[str] | None = None) -> int:
    tokens = sys.argv[1:] if argv is None else argv
    silent = _requests_quiet(tokens)
    try:
        args = _parse(tokens, silent)
    except ValueError:
        if not silent:
            print("infradiff: invalid_arguments (see --help)", file=sys.stderr)
        return 2

    columns = args.columns.split(",")
    required = {args.key, *columns}
    tables = []
    try:
        for side, path in (("before", args.before), ("after", args.after)):
            tables.append(read_table(path, required, csv_field_limit=args.csv_field_limit))
        report = diff(*tables, key=args.key, columns=columns, report=args.report)
    except TableError as exc:
        if not silent:
            detail = str(exc) if args.report == "keys" else exc.code
            print(f"infradiff: {exc.side or side}: {detail}", file=sys.stderr)
        return 2
    except ValueError:
        if not silent:
            print("infradiff: invalid_selection", file=sys.stderr)
        return 2

    if isinstance(report, bool):
        return int(report)
    print(json.dumps(report, separators=(",", ":")))
    return int(bool(report["added"] or report["removed"] or report["changed"]))
