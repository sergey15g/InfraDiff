import copy
import itertools
import unittest

from infradiff import diff


class DiffTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            {"code": "001", "text": "Привет", "lang": "ru"},
            {"code": "b", "text": "Two", "lang": "en"},
            {"code": "A", "text": "", "lang": "en"},
        ]
        self.options = {"key": "code", "columns": ["text", "lang"]}

    def test_permutations_and_input_immutability(self):
        original = copy.deepcopy(self.rows)
        for perm in itertools.permutations(self.rows):
            self.assertEqual(
                diff(self.rows, perm, **self.options),
                {"version": 1, "added": [], "removed": [], "changed": []},
            )
        self.assertEqual(self.rows, original)
        self.assertEqual(self.options["columns"], ["text", "lang"])

    def test_reverse_and_unicode_order(self):
        before = self.rows + [{"code": "я", "lang": "ru", "text": "я"}]
        after = [
            {"code": c, "text": "new", "lang": "fr"}
            for c in ("б", "z", "b", "A", "é")
        ]
        forward = diff(before, after, **self.options)
        self.assertEqual(forward, {
            "version": 1,
            "added": ["z", "é", "б"],
            "removed": ["001", "я"],
            "changed": [{"id": c, "columns": ["lang", "text"]} for c in ("A", "b")],
        })
        reverse = diff(after, before, **self.options)
        self.assertEqual(reverse["added"], forward["removed"])
        self.assertEqual(reverse["removed"], forward["added"])
        self.assertEqual(reverse["changed"], forward["changed"])

    def test_exact_values_and_unselected_fields(self):
        old = [{"code": "x", "text": "é", "notes": "private"}]
        for value in ("É", "é ", "e\u0301", "", "é"):
            new = [{"text": value, "code": "x"}]
            changes = diff(old, new, key="code", columns=["text"])["changed"]
            self.assertEqual(bool(changes), value != "é")

    def test_key_is_exact(self):
        keys = [" 0", "00", "0", "A", "a"]
        rows = [{"id": k, "name": ""} for k in keys]
        self.assertEqual(diff([], rows, key="id", columns=["name"])["added"], sorted(keys))

    def test_invalid_selection_even_without_rows(self):
        for key, columns in [
            ("code", []), ("code", ["code"]), ("code", ["a", "a"]),
            ("", ["x"]), ("code", [" "]), ("code", "x"), ("code", [42]),
            ("code", None), (None, ["x"]),
        ]:
            with self.subTest(key=key, columns=columns), self.assertRaises(ValueError):
                diff([], [], key=key, columns=columns)

    def test_invalid_records_are_rejected_on_either_side(self):
        row = self.rows[0]
        for bad in [
            [row, row], [None], [dict(row, code=" \t")], [{"code": "x"}],
            [{"text": "", "lang": "en"}], [dict(row, text=None)],
            [dict(row, notes=123)], [dict(row, code=False)], [dict(row, text={})],
            [dict(row, text="\ud800")], [dict(row, lang=[])], {}, "oops", None,
        ]:
            for pair in ((bad, []), ([], bad)):
                with self.subTest(pair=pair), self.assertRaises(ValueError):
                    diff(*pair, **self.options)
