import copy
import unittest

from infradiff import diff


class CompositeTests(unittest.TestCase):
    def setUp(self):
        self.options = {"key": ["locale", "code"], "columns": ["text", "note"]}
        self.old = [
            {"locale": "fr", "code": "001", "text": "Salut", "note": ""},
            {"locale": "en", "code": "001", "text": "Hello", "note": ""},
            {"locale": "fr", "code": "1", "text": "Retour", "note": ""},
        ]
        self.new = [
            self.old[1].copy(),
            dict(self.old[2], locale="en"),
            dict(self.old[0], text="Bonjour", note="formal"),
        ]

    def test_components_are_ordered_and_exact(self):
        inputs = copy.deepcopy((self.old, self.new, self.options))
        result = diff(self.old, self.new, **self.options)
        self.assertEqual(result, {
            "version": 3, "mode": "keys",
            "added": [["en", "1"]], "removed": [["fr", "1"]],
            "changed": [{"id": ["fr", "001"], "columns": ["note", "text"]}],
        })
        self.assertEqual((self.old, self.new, self.options), inputs)
        reversed_key = diff([], self.old, key=("code", "locale"), columns=["text"])
        self.assertEqual(reversed_key["added"], [["001", "en"], ["001", "fr"], ["1", "fr"]])

    def test_no_separator_collisions(self):
        for sep in (",", "|", ":", "\x00", "\n", "😀"):
            rows = [
                {"a": "x" + sep + "y", "b": "z", "c": "v", "d": "1"},
                {"a": "x", "b": "y" + sep + "z", "c": "v", "d": "2"},
            ]
            self.assertFalse(diff(rows, rows[::-1], key=["a", "b", "c"],
                                  columns=["d"], report="quiet"))

    def test_private_modes(self):
        self.assertEqual(diff(self.old, self.new, report="counts", **self.options), {
            "version": 2, "mode": "counts", "added": 1, "removed": 1, "changed": 1,
        })
        self.assertEqual(diff(self.old, self.new, report="positions", **self.options), {
            "version": 2, "mode": "positions", "added": [2], "removed": [3],
            "changed": [{"before": 1, "after": 3, "fields": [1, 2]}],
        })
        self.assertIs(diff(self.old, self.new, report="quiet", **self.options), True)

    def test_malformed_key_selection_even_on_empty_data(self):
        for key in ([], ["locale", ""], [" ", "id"], ["locale", "locale"],
                    ["code", "text"], ["locale", 5], {"code", "locale"}, b"code"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                diff([], [], key=key, columns=["text"])

    def test_full_tuple_must_be_unique_and_complete(self):
        for mode in ("quiet", "counts", "positions", "keys"):
            for extra in (self.old[0].copy(), dict(self.old[0], code="  "),
                          dict(self.old[0], locale=""), dict(self.old[0], locale=None),
                          {"locale": "de", "text": "", "note": ""}):
                with self.subTest(mode=mode), self.assertRaises(ValueError):
                    diff([], [*self.old, extra], report=mode, **self.options)

    def test_single_key_retains_original_shape_and_literal_names(self):
        rows = [{"a,b": "v", "x": ""}]
        for key in ("a,b", ["a,b"]):
            self.assertEqual(diff([], rows, key=key, columns=["x"]),
                             {"version": 1, "added": ["v"], "removed": [], "changed": []})
