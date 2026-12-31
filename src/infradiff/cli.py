"""Command line interface for InfraDiff."""

import argparse
import json
from pathlib import Path
import sys
from typing import NoReturn, get_args

from .core import Mode
from .errors import TableError
from .readers import DEFAULT_CSV_FIELD_LIMIT, MAX_CSV_FIELD_LIMIT, diff_files

EVENTS = ("added", "removed", "changed")


def _limits(args: argparse.Namespace) -> dict[str, int]:
    """Only selected events can block a build. Their default allowance is zero."""
    selected = [item for group in args.fail_on or ["any"] for item in group.split(",")]
    if selected == ["any"]:
        selected = list(EVENTS)
    elif selected == ["none"]:
        selected = []
    elif len(set(selected)) != len(selected) or not set(selected).issubset(EVENTS):
        raise ValueError("invalid event selection")

    limits = dict.fromkeys(selected, 0)
    for event in EVENTS:
        values = getattr(args, "max_" + event)
        if values is None:
            continue
        if event not in limits or len(values) != 1:
            raise ValueError("unexpected or repeated threshold")
        value = values[0]
        if not value.isascii() or not value.isdecimal():
            raise ValueError("expected a nonnegative integer")
        limits[event] = int(value)
    return limits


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
        epilog="Exit codes: 0 allowed, 1 policy exceeded, 2 invalid input or arguments.",
        allow_abbrev=False,
        add_help=not silent,
    )
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    key = parser.add_mutually_exclusive_group(required=True)
    key.add_argument("--key", action="append", help="key columns, comma-separated or repeated")
    key.add_argument(
        "--key-literal", action="append", help="one literal name per flag, including commas"
    )
    parser.add_argument(
        "--fail-on", action="append", metavar="EVENTS",
        help="any (default), none, or a comma-separated subset of added,removed,changed",
    )
    for event in EVENTS:
        parser.add_argument(
            "--max-" + event, action="append", metavar="N",
            help=f"allow up to N {event} records (default: 0 for selected events)",
        )
    strategy = parser.add_mutually_exclusive_group()
    strategy.add_argument(
        "--low-memory", action="store_true",
        help="encrypted external sort for unordered inputs (requires infradiff[low-memory])",
    )
    strategy.add_argument(
        "--sorted", action="store_true", help="merge inputs strictly increasing by key",
    )
    parser.add_argument(
        "--memory-mib", type=int, metavar="N",
        help="target initial sort buffer in MiB (default 8 with --low-memory, not an RSS cap)",
    )
    parser.add_argument(
        "--temp-dir", type=Path, help="directory for encrypted temporary files with --low-memory",
    )
    parser.add_argument("--columns", required=True, help="comma-separated column names")
    parser.add_argument("--format", choices=["json"], default="json")
    parser.add_argument(
        "--report", choices=get_args(Mode), action="append",
        help="keys includes IDs and names. Default: counts with --low-memory, keys otherwise.",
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
    if args.low_memory:
        if args.memory_mib is None:
            args.memory_mib = 8
        if args.memory_mib < 1:
            raise ValueError("invalid sort buffer")
    elif args.memory_mib is not None or args.temp_dir is not None:
        raise ValueError("storage options require --low-memory")
    if args.report and len(args.report) > 1:
        raise ValueError("choose one report mode")
    args.report = args.report[0] if args.report else ("counts" if args.low_memory else "keys")
    if not 1 <= args.csv_field_limit <= MAX_CSV_FIELD_LIMIT:
        raise ValueError("invalid field size")
    args.keys = args.key_literal or [name for group in args.key for name in group.split(",")]
    args.limits = _limits(args)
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
    # Custom policies need counts even when no report will be printed.
    mode = args.report
    if mode == "quiet" and args.limits != dict.fromkeys(EVENTS, 0):
        mode = "counts"
    try:
        report = diff_files(
            args.before, args.after, key=args.keys, columns=columns, report=mode,
            memory_mib=args.memory_mib, temp_dir=args.temp_dir,
            sorted_keys=args.sorted, csv_field_limit=args.csv_field_limit,
        )
    except KeyboardInterrupt:
        return 130
    except MemoryError:
        if not silent:
            print("infradiff: insufficient_memory", file=sys.stderr)
        return 2
    except TableError as exc:
        if not silent:
            detail = (str(exc).removeprefix(f"{exc.side}: ")
                      if args.report == "keys" else exc.code)
            print(f"infradiff: {exc.side}: {detail}", file=sys.stderr)
        return 2
    except ValueError:
        if not silent:
            print("infradiff: invalid_selection", file=sys.stderr)
        return 2

    if isinstance(report, bool):
        return int(report)
    if args.report != "quiet":
        json.dump(report, sys.stdout, separators=(",", ":"))
        print()
    for event, limit in args.limits.items():
        value = report[event]
        count = value if isinstance(value, int) else len(value)
        if count > limit:
            return 1
    return 0
