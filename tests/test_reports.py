import copy
import unittest

from infradiff import diff


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.before = [
            {"ref": "z", "z": "old", "a": "", "b": "same"},
            {"ref": "y", "z": "", "a": "", "b": ""},
            {"ref": "a", "z": "", "a": "", "b": ""},
            {"ref": "b", "z": "", "a": "", "b": ""},
        ]
        self.after = [
            {"ref": "w", "z": "", "a": "", "b": ""},
            {"ref": "a", "z": "", "a": "x", "b": ""},
            {"ref": "c", "z": "", "a": "", "b": ""},
            {"ref": "z", "z": "new", "a": "x", "b": "same"},
        ]
        self.options = dict(key="ref", columns=["z", "b", "a"])

    def test_positions_follow_input_not_sorted_names_or_keys(self):
        original = copy.deepcopy((self.before, self.after, self.options))
        result = diff(self.before, self.after, report="positions", **self.options)
        self.assertEqual(result, {
            "version": 2, "mode": "positions", "added": [1, 3], "removed": [2, 4],
            "changed": [
                {"before": 1, "after": 4, "fields": [1, 3]},
                {"before": 3, "after": 2, "fields": [3]},
            ],
        })
        self.assertEqual(original, (self.before, self.after, self.options))

    def test_counts_are_per_record(self):
        self.assertEqual(diff(self.before, self.after, report="counts", **self.options),
                         {"version": 2, "mode": "counts", "added": 2,
                          "removed": 2, "changed": 2})

    def test_default_preserves_v1(self):
        expected = {
            "version": 1, "added": ["c", "w"], "removed": ["b", "y"],
            "changed": [{"id": "a", "columns": ["a"]}, {"id": "z", "columns": ["a", "z"]}],
        }
        for extra in ({}, {"report": "keys"}):
            self.assertEqual(diff(self.before, self.after, **self.options, **extra), expected)

    def test_empty_and_reordered(self):
        for rows in ([], self.before):
            for mode, empty in (("positions", []), ("counts", 0)):
                self.assertEqual(diff(rows, rows[::-1], report=mode, **self.options), {
                    "version": 2, "mode": mode, "added": empty,
                    "removed": empty, "changed": empty,
                })
            self.assertIs(diff(rows, rows[::-1], report="quiet", **self.options), False)

    def test_quiet_detects_each_kind_of_change(self):
        row = self.before[:1]
        for left, right in (([], row), (row, []), (row, self.after[-1:])):
            self.assertIs(diff(left, right, report="quiet", **self.options), True)

    def test_validate_all_rows_including_after_an_early_change(self):
        for mode in ("quiet", "positions", "counts", "keys"):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                diff(self.before, self.after + self.after[:1], report=mode, **self.options)

    def test_invalid_mode_never_falls_back_to_keys(self):
        with self.assertRaises(ValueError):
            diff(self.before, self.after, report="unknown", **self.options)
