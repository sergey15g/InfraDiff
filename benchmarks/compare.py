"""Measure the Linux CLI in fresh processes on synthetic tables. No dependencies."""

import argparse
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


def generate(path, count, *, after, reverse):
    """Replace one key and edit one shared record per block of 100."""
    indices = range(count - 1, -1, -1) if reverse else range(count)
    names = ("catalog", "id", "text", "status", "ignored")
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        if path.suffix == ".csv":
            writer.writerow(names)
        else:
            stream.write("[")
        for index, i in enumerate(indices):
            group, slot = divmod(i, 100)
            row = (f"GROUP_{group:06}", "xx" if after and slot == 99 else f"{slot:02}",
                   f"CELL_{i:07}", "edited" if after and slot == 1 else "initial",
                   f"EXTRA_{i:07}, {int(after)}")
            if path.suffix == ".csv":
                writer.writerow(row)
            else:
                if index:
                    stream.write(",")
                stream.write(json.dumps(dict(zip(names, row)), separators=(",", ":")))
        if path.suffix == ".json":
            stream.write("]")


def measure(src, ordered, left, right, count):
    cmd = [sys.executable, "-B", "-m", "infradiff", str(left), str(right),
           "--key", "catalog,id", "--columns", "text,status", "--report", "counts"]
    if ordered:
        cmd.append("--sorted")
    env = dict(os.environ, PYTHONPATH=str(src.resolve()), PYTHONHASHSEED="42")
    # wait4 gives the high-water mark of this particular child, not earlier runs.
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        start = time.perf_counter()
        with subprocess.Popen(cmd, cwd=left.parent, env=env, stdout=out, stderr=err) as child:
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
        elapsed = time.perf_counter() - start
        out.seek(0)
        expected = {"version": 2, "mode": "counts", "added": count // 100,
                    "removed": count // 100, "changed": count // 100}
        if child.returncode != 1 or err.tell() or json.load(out) != expected:
            raise RuntimeError("unexpected status, diagnostics or counts")
    return f"{elapsed:.6f}", usage.ru_maxrss


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True, help="v0.3 src directory")
    parser.add_argument("--current", type=Path, default=Path("src"))
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--sizes", type=int, nargs="+", default=[10000, 100000, 1000000])
    parser.add_argument("--layout", choices=["ordered", "reverse"], default="ordered")
    parser.add_argument("--format", choices=["csv", "json", "mixed"], default="csv")
    args = parser.parse_args()
    if sys.platform != "linux" or args.repeats < 1:
        parser.error("requires Linux and at least one repetition")
    if any(n <= 0 or n % 100 for n in args.sizes):
        parser.error("sizes must be positive multiples of 100")
    variants = [("0.3", args.baseline, False), ("0.4", args.current, False)]
    if args.layout == "ordered":
        variants.append(("0.4-sorted", args.current, True))
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["format", "layout", "rows_per_file", "trial", "variant", "seconds", "peak_kib"])
    with tempfile.TemporaryDirectory() as directory:
        left = Path(directory) / ("left.json" if args.format == "json" else "left.csv")
        right = Path(directory) / ("right.csv" if args.format == "csv" else "right.json")
        for count in args.sizes:
            generate(left, count, after=False, reverse=False)
            generate(right, count, after=True, reverse=args.layout == "reverse")
            for trial in range(args.repeats):
                offset = trial % len(variants)
                for label, src, ordered in variants[offset:] + variants[:offset]:
                    result = measure(src, ordered, left, right, count)
                    writer.writerow([args.format, args.layout, count, trial + 1, label, *result])
                    sys.stdout.flush()


if __name__ == "__main__":
    main()
