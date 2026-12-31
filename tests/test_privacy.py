"""Check both CLI streams, including error paths and parsing before mode selection."""

from contextlib import redirect_stderr, redirect_stdout
import csv
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from infradiff.cli import main


MODES = ("counts", "positions", "quiet")


def run_cli(argv):
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        status = main(argv)
    return status, stdout.getvalue(), stderr.getvalue()


class PrivacyTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="PRIVATE_PATH_")
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.left = self.directory / "PRIVATE_LEFT.csv"
        self.right = self.directory / "PRIVATE_RIGHT.json"
        self.flags = ["--key", "PRIVATE_ID", "--columns", "PRIVATE_Z,PRIVATE_A"]

    def args(self, mode, *options):
        return [str(self.left), str(self.right), *self.flags, *options, "--report", mode]

    def test_positions_and_counts_in_real_process(self):
        # The second logical record starts on physical line four.
        self.left.write_text(
            'PRIVATE_ID,PRIVATE_A,PRIVATE_Z,PRIVATE_SKIP\n'
            'PRIVATE_B,"PRIVATE_VALUE\n😀",x,PRIVATE_NOTE\n'
            'PRIVATE_A,old,x,PRIVATE_NOTE\n',
            encoding="utf-8",
        )
        self.right.write_text(json.dumps([
            {"PRIVATE_ID": "PRIVATE_C", "PRIVATE_Z": "x", "PRIVATE_A": "new"},
            {"PRIVATE_ID": "PRIVATE_A", "PRIVATE_Z": "x", "PRIVATE_A": "new"},
        ]), encoding="utf-8")
        expected = {
            "counts": {"version": 2, "mode": "counts", "added": 1, "removed": 1, "changed": 1},
            "positions": {"version": 2, "mode": "positions", "added": [1], "removed": [1],
                          "changed": [{"before": 2, "after": 2, "fields": [2]}]},
        }
        for mode in MODES:
            with self.subTest(mode=mode):
                result = subprocess.run(
                    [sys.executable, "-m", "infradiff", *self.args(mode)],
                    capture_output=True, timeout=10,
                )
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stderr, b"")
                if mode == "quiet":
                    self.assertEqual(result.stdout, b"")
                else:
                    self.assertEqual(json.loads(result.stdout), expected[mode])
                    self.assertNotIn(b"PRIVATE", result.stdout)

    def test_relabeling_everything_preserves_both_streams(self):
        outputs = []
        for marker, names in (("PRIVATE", "zyab"), ("ТАЙНА", "abzy")):
            key, first, second = [marker + x for x in ("_ID", "_Z", "_A")]
            ids = [marker + c for c in names]
            left = self.directory / (marker + ".csv")
            right = self.directory / (marker + ".json")
            with left.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow([key, second, first])
                for name in ids:
                    writer.writerow([name, marker + '\n,"', marker + "_OLD"])
            right.write_text(json.dumps([
                {key: name, first: marker + "_NEW", second: marker + '\n,"'}
                for name in ids[::-1]
            ]), encoding="utf-8")
            args = [str(left), str(right), "--key", key, "--columns", first + "," + second]
            outputs.append([run_cli(args + ["--report=" + mode]) for mode in MODES])
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual([r[0] for r in outputs[0]], [1, 1, 1])

    def test_no_payload_on_invalid_files(self):
        header = "PRIVATE_ID,PRIVATE_Z,PRIVATE_A\n"
        row = "PRIVATE_KEY,PRIVATE_VALUE,PRIVATE_OTHER\n"
        valid = self.directory / "PRIVATE_VALID.json"
        valid.write_text("[]", encoding="utf-8")
        cases = [
            ("csv", header + row * 2, "duplicate_key"),
            ("csv", header + " ,PRIVATE_A,PRIVATE_B\n", "blank_key"),
            ("csv", header + row + "PRIVATE_SHORT\n", "wrong_field_count"),
            ("csv", header + '"PRIVATE_UNCLOSED', "invalid_csv_or_field_too_large"),
            ("csv", header.strip() + ",PRIVATE_A\n", "duplicate_csv_column"),
            ("csv", "PRIVATE_HEADER\n", "missing_csv_header_or_column"),
            ("json", b'["PRIVATE_\xff"]', "invalid_utf8"),
            ("json", '[{"PRIVATE_ID":"PRIVATE_VALUE"', "invalid_json_or_duplicate_field"),
            ("json", '[{"PRIVATE_ID":"1","PRIVATE_ID":"2"}]', "invalid_json_or_duplicate_field"),
            ("json", '[{"PRIVATE_ID":"PRIVATE_VALUE"}]', "missing_fields"),
            ("json", '[{"PRIVATE_ID":"x","PRIVATE_A":null,"PRIVATE_Z":"z"}]', "invalid_text"),
            ("json", '{"PRIVATE_ID":"x"}', "expected_json_array"),
            ("txt", "PRIVATE_VALUE", "unsupported_format"),
        ]
        for extension, content, code in cases:
            bad = self.directory / ("PRIVATE_BAD." + extension)
            bad.write_bytes(content if isinstance(content, bytes) else content.encode())
            for side, pair in (("before", [bad, valid]), ("after", [valid, bad])):
                for mode in MODES:
                    with self.subTest(mode=mode, side=side, code=code):
                        args = [*map(str, pair), *self.flags, "--report", mode]
                        expected = "" if mode == "quiet" else f"infradiff: {side}: {code}\n"
                        self.assertEqual(run_cli(args), (2, "", expected))

    def test_os_error_message_is_not_forwarded(self):
        with patch.object(Path, "open", side_effect=PermissionError("PRIVATE_EXCEPTION")):
            for mode in MODES:
                expected = "" if mode == "quiet" else "infradiff: before: cannot_read_file\n"
                self.assertEqual(run_cli(self.args(mode)), (2, "", expected))

    def test_bad_arguments_never_echo_values_or_fall_back_to_keys(self):
        for mode in (*MODES, "keys"):
            for options in (
                ["--format", "PRIVATE_VALUE"], ["--PRIVATE_OPTION", "PRIVATE_VALUE"],
                ["--csv-field-limit", "PRIVATE_NUMBER"], ["--csv-field-limit", "0"],
                ["--csv-field-limit", str(2**31)], ["--report", "keys"],
                ["--report", "PRIVATE_MODE"], ["--key"],
            ):
                with self.subTest(mode=mode, options=options):
                    expected = "" if mode == "quiet" else "infradiff: invalid_arguments (see --help)\n"
                    self.assertEqual(run_cli(self.args(mode, *options)), (2, "", expected))
        for args in (["--quiet"], ["--report=quiet"], ["--report", "quiet"]):
            self.assertEqual(run_cli(["--format", "PRIVATE_BAD", *args]), (2, "", ""))

    def test_large_csv_default_custom_limit_and_quiet_alias(self):
        self.left.write_text(
            "PRIVATE_ID,PRIVATE_Z,PRIVATE_A\nPRIVATE_KEY," + "x" * 150_005 + ",y\n",
            encoding="utf-8",
        )
        args = [str(self.left), str(self.left), *self.flags]
        self.assertEqual(run_cli(args + ["--quiet"]), (0, "", ""))
        self.assertEqual(run_cli(args + ["--report=quiet", "--csv-field-limit", "150005"]),
                         (0, "", ""))
        for mode in MODES:
            expected = "" if mode == "quiet" else "infradiff: before: invalid_csv_or_field_too_large\n"
            self.assertEqual(run_cli(args + ["--report", mode, "--csv-field-limit", "150004"]),
                             (2, "", expected))
        self.right.write_text("[]", encoding="utf-8")
        self.assertEqual(run_cli(self.args("quiet")), (1, "", ""))

    def test_late_errors_never_emit_partial_differences(self):
        # Make sure both input buffers have been crossed before a late error.
        self.left.write_text("PRIVATE_ID,PRIVATE_Z,PRIVATE_A\n", encoding="utf-8")
        rows = [{"PRIVATE_ID": f"PRIVATE_{i:06}", "PRIVATE_A": "SECRET", "PRIVATE_Z": "x"}
                for i in range(1500)]
        for ending, code in (
            ("," + json.dumps(rows[-1]) + "]", "duplicate_key"),
            ("," + json.dumps(rows[0]) + "]", "unsorted_key"),
            ("] PRIVATE_TAIL", "invalid_json_or_duplicate_field"),
        ):
            self.right.write_text(json.dumps(rows)[:-1] + ending, encoding="utf-8")
            for mode in ("keys", *MODES):
                with self.subTest(mode=mode, code=code):
                    status, out, err = run_cli(self.args(mode, "--sorted", "--fail-on", "none"))
                    self.assertEqual((status, out), (2, ""))
                    self.assertNotIn("PRIVATE", err)
                    self.assertNotIn("SECRET", err)
                    if mode == "quiet":
                        self.assertEqual(err, "")
                    elif mode != "keys":
                        self.assertEqual(err, f"infradiff: after: {code}\n")

    def test_sorted_report_streams_and_policy(self):
        self.left.write_text(
            "PRIVATE_ID,PRIVATE_Z,PRIVATE_A\nPRIVATE_01,PRIVATE_OLD,foo\n",
            encoding="utf-8",
        )
        self.right.write_text(json.dumps([
            {"PRIVATE_ID": "PRIVATE_01", "PRIVATE_Z": "PRIVATE_NEW", "PRIVATE_A": "foo"},
            {"PRIVATE_ID": "PRIVATE_02", "PRIVATE_Z": "PRIVATE_ADD", "PRIVATE_A": "bar"},
        ]), encoding="utf-8")
        for mode in MODES:
            for rule, expected in (("removed", 0), ("added", 1), ("changed", 1)):
                args = self.args(mode, "--fail-on", rule)
                result = run_cli(args + ["--sorted"])
                self.assertEqual(result, run_cli(args))
                self.assertEqual(result[0], expected)
                self.assertNotIn("PRIVATE", result[1] + result[2])
