"""Semantic equivalence, bounded reads, input validation and log minimization."""

from collections import defaultdict
import csv
import io
import json
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch

from infradiff import diff, diff_files
from infradiff.readers import _json_rows


class StreamingTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def test_missing_field_does_not_mutate_a_defaultdict(self):
        row = defaultdict(str, id="a")
        with self.assertRaises(ValueError):
            diff([row], [], key="id", columns=["missing"])
        self.assertEqual(dict(row), {"id": "a"})

    def test_shared_iterator_rejected_before_consumption(self):
        rows = iter([{"id": "a", "v": ""}])
        with self.assertRaises(ValueError):
            diff(rows, rows, key="id", columns=["v"])
        self.assertEqual(next(rows)["id"], "a")

    def test_merge_and_index_agree_on_all_modes_and_permutations(self):
        rng = random.Random(820)
        options = dict(key=["catalog", "id"], columns=["z", "a"])
        for _ in range(50):
            inputs = []
            for side in range(2):
                inputs.append([
                    {"catalog": str(i // 4), "id": str(i % 4),
                     "z": str(rng.randrange(2)), "a": str(i % (side + 1))}
                    for i in range(32) if rng.random() < 0.7
                ])
            for mode in ("quiet", "counts", "keys", "positions"):
                expected = diff(*inputs, report=mode, **options)
                actual = diff(*map(iter, inputs), sorted_keys=True, report=mode, **options)
                self.assertEqual(expected, actual)
                if mode != "positions":
                    self.assertEqual(expected, diff(*map(reversed, inputs), report=mode, **options))

    def test_sorted_streams_advance_together(self):
        # A merge may hold a current row but must not exhaust one equal input first.
        seen = [0, 0]

        def rows(side):
            for i in range(200):
                seen[side] += 1
                self.assertLessEqual(abs(seen[0] - seen[1]), 1)
                yield {"k": f"{i:04d}", "v": str(i)}

        self.assertFalse(diff(rows(0), rows(1), key="k", columns=["v"],
                              sorted_keys=True, report="quiet"))
        self.assertEqual(seen, [200, 200])

    def test_order_is_lexicographic_not_numeric(self):
        rows = [{"id": s, "v": ""} for s in ("1", "10", "2")]
        opts = dict(key="id", columns=["v"], report="counts", sorted_keys=True)
        self.assertEqual(diff([], rows, **opts)["added"], 3)
        with self.assertRaisesRegex(ValueError, "unsorted key"):
            diff([], [rows[0], rows[2], rows[1]], **opts)

    def test_sorted_rejects_bad_tails_on_either_side_in_quiet(self):
        one = {"id": "a", "v": "v"}
        for final in ("b", "c"):
            tail = [one, dict(one, id="c"), dict(one, id=final)]
            for pair in (([], tail), (tail, [])):
                with self.assertRaises(ValueError):
                    diff(*pair, key="id", columns=["v"], report="quiet", sorted_keys=True)

    def test_projection_still_validates_unselected_json_fields(self):
        path = self.directory / "bad.json"
        path.write_text('[{"k":"k","v":"v","ignored":null}]', encoding="utf-8")
        for sorted_keys in (True, False):
            with self.assertRaisesRegex(ValueError, "invalid text"):
                diff_files(path, path, key="k", columns=["v"], sorted_keys=sorted_keys)

    def test_json_chunk_boundaries(self):
        records = [{"k": 'a"{}[],', "v": "😀\n\t\\\u0000"}, {"k": "b", "v": "Текст"}]
        for ascii_only in (True, False):
            raw = " \n" + json.dumps(records, ensure_ascii=ascii_only, indent=2) + "\r\n"
            for size in range(1, len(raw) + 1):
                with patch("infradiff.readers._CHUNK", size):
                    self.assertEqual(list(_json_rows(io.StringIO(raw))), records)

    def test_json_bounded_reads_and_multiple_chunks(self):
        class Guarded(io.StringIO):
            def read(self, size=-1):
                if not 0 < size <= 64 * 1024:
                    raise AssertionError("unbounded read")
                return super().read(size)

        stream = Guarded("[" + ",".join(['{"k":"a","v":"text"}'] * 10000) + "]")
        rows = _json_rows(stream)
        self.assertEqual(next(rows)["k"], "a")
        self.assertLess(stream.tell(), len(stream.getvalue()))
        self.assertEqual(sum(1 for _ in rows), 9999)

    def test_one_large_json_record(self):
        row = {"k": "a", "v": "😀" * 150_005}
        self.assertEqual(list(_json_rows(io.StringIO(json.dumps([row])))), [row])

    def test_json_grammar_across_chunks(self):
        for raw in ('', ' ', '{}', '[', '[,{}]', '[{}', '[{},]', '[{} {}]', '[]x',
                    '[{}] []', '[{}] ,', '[{"k":"x","k":"y"}]', '[{"v":"broken}]',
                    '[{"v":123e}]', '[{"v":tru}]', '[{}]Ġ', '[\u00a0{}]'):
            with self.subTest(raw=raw), patch("infradiff.readers._CHUNK", 2):
                with self.assertRaises(ValueError):
                    list(_json_rows(io.StringIO(raw)))

    def test_csv_limit_and_handles_restored_on_partial_read(self):
        left = self.directory / "left.csv"
        right = self.directory / "right.csv"
        left.write_text('v,k\n"line\nbreak",a\nvalue,b\n', encoding="utf-8")
        right.write_text("k,v\na,1\nb,2\na,3\n", encoding="utf-8")
        previous = csv.field_size_limit()
        handles = []
        original = Path.open

        def track(path, *args, **kwargs):
            handles.append(original(path, *args, **kwargs))
            return handles[-1]

        with patch.object(Path, "open", track), self.assertRaises(ValueError):
            diff_files(left, right, key="k", columns=["v"], sorted_keys=True, csv_field_limit=20)
        self.assertEqual(csv.field_size_limit(), previous)
        self.assertEqual(len(handles), 2)
        self.assertTrue(all(handle.closed for handle in handles))
