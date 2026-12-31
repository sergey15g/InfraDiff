"""Exercise the CLI as a CI gate without passing real data or credentials."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from infradiff.cli import main


MODES = ("keys", "counts", "positions", "quiet")


def run_cli(args):
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        status = main(args)
    return status, stdout.getvalue(), stderr.getvalue()


class PolicyTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="CANARY_DIR_")
        self.addCleanup(directory.cleanup)
        self.old = Path(directory.name) / "CANARY_FILE.csv"
        self.new = Path(directory.name) / "CANARY_FILE.json"
        self.old.write_text(
            "CANARY_LOCALE,CANARY_CODE,CANARY_VALUE,CANARY_EXTRA\n"
            'CANARY_EN,"CANARY_01,😀",CANARY_OLD,CANARY_NOTE\n'
            'CANARY_FR,"CANARY_01,😀",CANARY_OLD,CANARY_NOTE\n',
            encoding="utf-8",
        )
        self.rows = [
            {"CANARY_LOCALE": "CANARY_EN", "CANARY_CODE": "CANARY_02",
             "CANARY_VALUE": "CANARY_ADD"},
            {"CANARY_LOCALE": "CANARY_EN", "CANARY_CODE": "CANARY_01,😀",
             "CANARY_VALUE": "CANARY_NEW"},
        ]
        self.new.write_text(json.dumps(self.rows), encoding="utf-8")
        self.paths = [str(self.old), str(self.new)]
        self.keys = ["--key", "CANARY_LOCALE,CANARY_CODE"]
        self.columns = ["--columns", "CANARY_VALUE"]

    def args(self, mode, *options):
        return [*self.paths, *self.keys, *self.columns, *options, "--report", mode]

    def test_policies_only_affect_status(self):
        # Exactly one record of each event type. A threshold of one is inclusive.
        policies = (
            ([], 1), (["--fail-on", "any"], 1), (["--fail-on", "none"], 0),
            (["--max-added", "1"], 1),
            (["--max-added", "1", "--max-removed", "1", "--max-changed", "1"], 0),
            (["--fail-on", "removed,changed", "--max-removed", "1"], 1),
            (["--fail-on", "removed", "--fail-on", "changed",
              "--max-removed", "1", "--max-changed", "1"], 0),
        )
        for mode in MODES:
            _, output, _ = run_cli(self.args(mode))
            for options, status in policies:
                with self.subTest(mode=mode, options=options):
                    self.assertEqual(run_cli(self.args(mode, *options)), (status, output, ""))

    def test_isolated_events_and_thresholds(self):
        left = [{"a": "x", "b": str(i), "c": "v"} for i in range(2)]
        right = [dict(row, c="u") for row in left]
        cases = {"added": ([], left), "removed": (left, []), "changed": (left, right)}
        before = self.old.with_suffix(".before.json")
        for actual, (a, b) in cases.items():
            before.write_text(json.dumps(a), encoding="utf-8")
            self.new.write_text(json.dumps(b), encoding="utf-8")
            for selected in cases:
                for maximum in (0, 1, 2):
                    args = [str(before), str(self.new), "--key", "a", "--key", "b",
                            "--columns", "c", "--fail-on", selected,
                            "--max-" + selected, str(maximum), "--quiet"]
                    with self.subTest(actual=actual, selected=selected, maximum=maximum):
                        expected = int(actual == selected and maximum < 2)
                        self.assertEqual(run_cli(args), (expected, "", ""))

    def test_composite_outputs_are_minimal_in_real_process(self):
        expected = {
            "counts": {"version": 2, "mode": "counts", "added": 1, "removed": 1, "changed": 1},
            "positions": {"version": 2, "mode": "positions", "added": [1], "removed": [2],
                          "changed": [{"before": 1, "after": 2, "fields": [1]}]},
        }
        for mode in ("counts", "positions", "quiet"):
            for extra, code in (([], 1), (["--max-changed", "1"], 0)):
                args = self.args(mode, "--fail-on", "changed", *extra)
                process = subprocess.run([sys.executable, "-m", "infradiff", *args],
                                         capture_output=True, timeout=10)
                self.assertEqual(process.returncode, code)
                self.assertEqual(process.stderr, b"")
                self.assertNotIn(b"CANARY", process.stdout)
                if mode == "quiet":
                    self.assertEqual(process.stdout, b"")
                else:
                    self.assertEqual(json.loads(process.stdout), expected[mode])

    def test_duplicate_key_cannot_be_ignored(self):
        self.new.write_text(json.dumps(self.rows + self.rows[:1]), encoding="utf-8")
        for mode in MODES:
            for options in (["--fail-on", "none"], ["--fail-on", "added", "--max-added", "99"]):
                status, out, err = run_cli(self.args(mode, *options))
                self.assertEqual((status, out), (2, ""))
                self.assertNotIn("CANARY", err)
                if mode == "quiet":
                    self.assertEqual(err, "")
                elif mode != "keys":
                    self.assertEqual(err, "infradiff: after: duplicate_key\n")

    def test_invalid_rules_always_fail_without_echoing_arguments(self):
        for bad in (
            ["--fail-on", "CANARY_BAD"], ["--fail-on", "none,added"],
            ["--fail-on", "any", "--fail-on", "removed"],
            ["--fail-on", "removed,removed"], ["--fail-on", "changed,"],
            ["--fail-on", ""], ["--max-removed", "-1"], ["--max-added", "1.5"],
            ["--max-changed", "CANARY_BAD"], ["--max-removed", "0", "--max-removed", "1"],
            ["--fail-on", "changed", "--max-added", "1"],
            ["--fail-on", "none", "--max-changed", "1"],
            ["--key-literal", "CANARY_BAD"],
        ):
            for mode in MODES:
                with self.subTest(mode=mode, option=bad[0]):
                    err = "" if mode == "quiet" else "infradiff: invalid_arguments (see --help)\n"
                    self.assertEqual(run_cli(self.args(mode, *bad)), (2, "", err))

    def test_bad_key_or_header_including_header_only_files(self):
        for content in (
            "CANARY_LOCALE,CANARY_VALUE\n",
            "CANARY_LOCALE,CANARY_CODE,CANARY_VALUE\nCANARY_EN,  ,CANARY_CELL\n",
        ):
            self.old.write_text(content, encoding="utf-8")
            for mode in MODES:
                status, out, err = run_cli(self.args(mode, "--fail-on", "none"))
                self.assertEqual((status, out), (2, ""))
                self.assertNotIn("CANARY", err)
                self.assertEqual(bool(err), mode != "quiet")

    def test_repeated_key_and_comma_syntax_agree(self):
        expected = run_cli(self.args("keys"))
        self.keys = ["--key", "CANARY_LOCALE", "--key", "CANARY_CODE"]
        self.assertEqual(run_cli(self.args("keys")), expected)
        report = json.loads(expected[1])
        self.assertEqual(report["changed"][0]["id"], ["CANARY_EN", "CANARY_01,😀"])
        self.assertNotIn("CANARY_NEW", expected[1])
        self.assertNotIn("CANARY_NOTE", expected[1])

    def test_literal_comma_key(self):
        self.old.write_text('"a,b",c\nvalue,1\n', encoding="utf-8")
        self.new.write_text('[]', encoding="utf-8")
        status, out, err = run_cli([*self.paths, "--key-literal", "a,b", "--columns", "c"])
        self.assertEqual((status, err), (1, ""))
        self.assertEqual(json.loads(out)["removed"], ["value"])
