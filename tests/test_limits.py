import csv
from pathlib import Path
import tempfile
import unittest

from infradiff.readers import read_table


class FieldLimitTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "table.csv"
        self.fields = {"k", "v"}
        previous = csv.field_size_limit(128)
        self.addCleanup(csv.field_size_limit, previous)

    def test_large_field_regression_and_global_restoration(self):
        text = "x" * 150_005
        self.path.write_text("k,v\na," + text, encoding="utf-8")
        self.assertEqual(read_table(self.path, self.fields), [{"k": "a", "v": text}])
        self.assertEqual(csv.field_size_limit(), 128)

    def test_exact_limit_is_inclusive_and_measured_in_characters(self):
        self.path.write_text('k,v\na,"😀\nя"', encoding="utf-8")
        result = read_table(self.path, self.fields, csv_field_limit=3)
        self.assertEqual(result[0]["v"], "😀\nя")
        with self.assertRaises(ValueError):
            read_table(self.path, self.fields, csv_field_limit=2)
        self.assertEqual(csv.field_size_limit(), 128)

    def test_restore_global_on_invalid_csv(self):
        self.path.write_text('k,v\na,"broken', encoding="utf-8")
        with self.assertRaises(ValueError):
            read_table(self.path, self.fields, csv_field_limit=100)
        self.assertEqual(csv.field_size_limit(), 128)

    def test_invalid_limit(self):
        self.path.write_text("k,v\n", encoding="utf-8")
        for size in (0, -1, 2**31, True, 2.5):
            with self.subTest(size=size), self.assertRaises(ValueError):
                read_table(self.path, self.fields, csv_field_limit=size)
        self.assertEqual(csv.field_size_limit(), 128)
