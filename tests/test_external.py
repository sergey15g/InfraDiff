"""Encrypted external sort, original coordinates and safe failures."""

from contextlib import redirect_stderr, redirect_stdout
import csv
import importlib.util
import io
import json
import os
from pathlib import Path
import random
import sys
import tempfile
import unittest
from unittest.mock import patch

from infradiff import diff, diff_files, external
from infradiff.cli import main
from infradiff.errors import TableError


def cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(list(map(str, args)))
    return code, out.getvalue(), err.getvalue()


class OptionsTests(unittest.TestCase):
    def test_api_settings_fail_before_consuming(self):
        for opts in ({"memory_mib": True}, {"memory_mib": 0}, {"memory_mib": 0.3},
                     {"memory_mib": -1}, {"temp_dir": "PRIVATE"},
                     {"memory_mib": 1, "sorted_keys": True}):
            data = iter([{"id": "key", "text": "old"}])
            with self.assertRaises(ValueError):
                diff(data, [], key="id", columns=["text"], **opts)
            self.assertEqual(next(data)["text"], "old")

    def test_incompatible_arguments_and_silence(self):
        for flags in (["--low-memory", "--sorted"], ["--memory-mib", "1"],
                      ["--temp-dir", "PRIVATE"], ["--low-memory", "--memory-mib", "0"],
                      ["--low-memory", "--memory-mib", "PRIVATE"]):
            args = ["a", "b", "--key", "k", "--columns", "v", *flags]
            self.assertEqual(cli(*args), (2, "", "infradiff: invalid_arguments (see --help)\n"))
            self.assertEqual(cli(*args, "--quiet"), (2, "", ""))

    def test_allocation_failure_stays_silent(self):
        flags = ["a", "b", "--key", "k", "--columns", "v", "--low-memory"]
        with patch("infradiff.cli.diff_files", side_effect=MemoryError("PRIVATE")):
            self.assertEqual(cli(*flags), (2, "", "infradiff: insufficient_memory\n"))
            self.assertEqual(cli(*flags, "--quiet"), (2, "", ""))

    def test_missing_extra_fails_closed(self):
        flags = ["a", "b", "--key", "k", "--columns", "v", "--low-memory"]
        with patch.dict(sys.modules, {"cryptography.exceptions": None}), \
                patch.object(tempfile, "TemporaryFile") as temp:
            self.assertEqual(cli(*flags), (2, "", "infradiff: storage: encryption_unavailable\n"))
            self.assertEqual(cli(*flags, "--quiet"), (2, "", ""))
            temp.assert_not_called()
            self.assertFalse(diff([], [], key="k", columns=["v"], report="quiet"))


@unittest.skipUnless(importlib.util.find_spec("cryptography"), "requires low-memory extra")
class ExternalTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="PRIVATE_")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.scratch = self.root / "PRIVATE_TMP"
        self.scratch.mkdir()
        self.left = self.root / "PRIVATE_LEFT.csv"
        self.right = self.root / "PRIVATE_RIGHT.json"
        self.left.write_text('id,v,z\nB,"PRIVATE_OLD\nLINE",a\nA,PRIVATE,b\nD,t,c\n',
                             encoding="utf-8")
        self.new = [{"id": "Y", "v": "v", "z": "1"}, {"id": "B", "v": "PRIVATE_NEW", "z": "a"},
                    {"id": "X", "v": "v", "z": "2"}]
        self.right.write_text(json.dumps(self.new), encoding="utf-8")
        self.args = [self.left, self.right, "--key", "id", "--columns", "v,z"]
        self.flags = ["--low-memory", "--memory-mib", "1", "--temp-dir", self.scratch]

    def tearDown(self):
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_cli_default_counts_all_modes_and_ci(self):
        inputs = [self.left, self.right]
        original = [p.read_bytes() for p in inputs]
        self.assertEqual(cli(*self.args, *self.flags), cli(*self.args, "--report", "counts"))
        for mode in ("keys", "positions", "counts", "quiet"):
            for policy, code in (([], 1), (["--fail-on", "none"], 0),
                                 (["--fail-on", "added", "--max-added", "2"], 0),
                                 (["--fail-on", "changed"], 1)):
                args = [*self.args, "--report", mode, *policy]
                output = cli(*args, *self.flags)
                self.assertEqual(output, cli(*args))
                self.assertEqual(output[0], code)
                self.assertNotIn("PRIVATE", output[1] + output[2])
        self.assertEqual(original, [p.read_bytes() for p in inputs])

    def test_multiple_passes_no_open_file_growth_or_plaintext(self):
        options = dict(key=["lang", "id"], columns=["z", "a"])
        rng = random.Random(705)
        rows = [[{"lang": str(i % 5), "id": f"PRIVATE_KEY_{i}", "z": f"PRIVATE_CELL_{i}",
                  "a": str(i % (side + 1)), "other": "PRIVATE_IGNORED"}
                 for i in rng.sample(range(130), 99)] for side in range(2)]
        files = []
        active = []
        create = tempfile.TemporaryFile
        write = external._Tape.write_run

        def track(**kwargs):
            self.assertEqual(kwargs["dir"], self.scratch)
            handle = create(**kwargs)
            files.append(handle)
            active.append(sum(not f.closed for f in files))
            if os.name == "posix":
                self.assertEqual(os.fstat(handle.fileno()).st_mode & 0o077, 0)
            return handle

        def inspect(tape, run):
            offset = tape.stream.tell()
            write(tape, run)
            tape.stream.seek(offset)
            ciphertext = tape.stream.read()
            self.assertTrue(ciphertext)
            self.assertNotIn(b"PRIVATE", ciphertext)

        with patch.object(external, "_FAN_IN", 3), patch.object(external, "_MIB", 1400), \
                patch.object(tempfile, "TemporaryFile", track), \
                patch.object(external._Tape, "write_run", inspect):
            for mode in ("keys", "counts", "positions", "quiet"):
                files.clear()
                actual = diff(*map(iter, rows), **options, report=mode,
                              memory_mib=1, temp_dir=self.scratch)
                self.assertEqual(actual, diff(*rows, **options, report=mode))
                self.assertGreater(len(files), 6)
                self.assertLessEqual(max(active), 6)
                self.assertTrue(all(f.closed for f in files))

    def test_empty_large_and_unicode_values(self):
        data = [{"id": k, "v": v} for k, v in (
            ("1", ""), ("01", "\x00"), ("👋", "🐍" * 300000),
            ("e\u0301", '1,"2"\n'), ("é", "A"))]
        for pair in (([], []), (data, []), ([], data), (data, data[::-1])):
            for mode in ("keys", "positions", "counts", "quiet"):
                opts = dict(key="id", columns=["v"], report=mode)
                self.assertEqual(diff(*pair, **opts), diff(*pair, memory_mib=1, **opts))

    def test_duplicates_across_runs_report_original_side_and_position(self):
        data = [{"id": f"PRIVATE_{i}", "v": "a"} for i in range(17)]
        for side in range(2):
            pair = [data.copy(), data.copy()]
            pair[side].append(data[0])
            with patch.object(external, "_MIB", 500), self.assertRaises(TableError) as caught:
                diff(*pair, key="id", columns=["v"], report="quiet", memory_mib=1)
            self.assertEqual(caught.exception.side, ("before", "after")[side])
            self.assertEqual(caught.exception.code, "duplicate_key")
            self.assertIn("record 18", str(caught.exception))
            self.assertNotIn("PRIVATE", str(caught.exception))

    def test_bad_tail_discards_temporary_files_and_results(self):
        old = csv.field_size_limit()
        self.right.write_text(json.dumps(self.new) + "PRIVATE_BAD", encoding="utf-8")
        with patch.object(external, "_MIB", 400):
            for mode in ("counts", "positions", "quiet", "keys"):
                status, out, err = cli(*self.args, *self.flags, "--report", mode,
                                       "--fail-on", "none")
                self.assertEqual((status, out), (2, ""))
                self.assertNotIn("PRIVATE", err)
                self.assertEqual(bool(err), mode != "quiet")
        self.assertEqual(csv.field_size_limit(), old)

    def test_storage_errors_and_interrupts(self):
        original = external._Tape.write_run
        for error, status in ((OSError("PRIVATE_STORAGE"), 2), (KeyboardInterrupt(), 130)):
            handles = []

            def fail(tape, rows):
                original(tape, rows)
                handles.append(tape.stream)
                raise error

            with patch.object(external._Tape, "write_run", fail):
                code, out, err = cli(*self.args, *self.flags)
                self.assertEqual((code, out), (status, ""))
                self.assertNotIn("PRIVATE", err)
                self.assertEqual(cli(*self.args, *self.flags, "--quiet"), (status, "", ""))
            self.assertTrue(handles and all(f.closed for f in handles))
        with self.assertRaisesRegex(TableError, "temporary storage error"):
            diff_files(self.left, self.right, key="id", columns=["v"],
                       memory_mib=1, temp_dir=self.root / "PRIVATE_MISSING")

    def test_modified_or_truncated_ciphertext_has_no_report(self):
        original = external._Tape.write_run
        for truncate in (True, False):
            def damage(tape, rows):
                original(tape, rows)
                if truncate:
                    tape.stream.truncate(tape.stream.tell() - 1)
                else:
                    tape.stream.seek(5)
                    byte = tape.stream.read(1)[0]
                    tape.stream.seek(5)
                    tape.stream.write(bytes([byte ^ 1]))

            with patch.object(external._Tape, "write_run", damage):
                self.assertEqual(cli(*self.args, *self.flags),
                                 (2, "", "infradiff: storage: invalid_temporary_data\n"))
                self.assertEqual(cli(*self.args, *self.flags, "--quiet"), (2, "", ""))
