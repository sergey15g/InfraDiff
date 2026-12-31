import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from infradiff.readers import read_table


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
SELECTION = ["--key", "id", "--columns", "text"]


class CliTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

    def write(self, name, content):
        path = self.directory / name
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
        return path

    def cli(self, *args, status):
        result = subprocess.run(
            [sys.executable, "-m", "infradiff", *args],
            capture_output=True, encoding="utf-8", timeout=10,
        )
        self.assertEqual(result.returncode, status, result.stderr)
        if status == 2:
            self.assertEqual(result.stdout, "")
            self.assertTrue(result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertNotIn("CONFIDENTIAL", result.stderr)
            return
        self.assertEqual(result.stderr, "")
        self.assertNotIn("CONFIDENTIAL", result.stdout)
        return json.loads(result.stdout)

    def test_spec_example(self):
        before = EXAMPLES / "before.json"
        after = EXAMPLES / "after.json"
        original = (before.read_bytes(), after.read_bytes())
        report = self.cli(before, after, *SELECTION, "--format", "json", status=1)
        self.assertEqual(report, {
            "version": 1, "added": ["c"], "removed": ["b"],
            "changed": [{"id": "a", "columns": ["text"]}],
        })
        self.assertEqual((before.read_bytes(), after.read_bytes()), original)

    def test_mixed_formats_and_quoted_fields(self):
        old = self.write("old.csv", 'text,id\r\n"Привет, ""🌅""\n!",001\r\n,b\r\n')
        rows = [{"id": "b", "text": ""}, {"id": "001", "text": 'Привет, "🌅"\n!'}]
        new = self.write("new.json", json.dumps(rows))
        self.assertEqual(self.cli(old, new, *SELECTION, status=0),
                         {"version": 1, "added": [], "removed": [], "changed": []})

    def test_multiple_columns_and_confidential_values(self):
        old = self.write("old.csv", "id,text,lang\n01,CONFIDENTIAL,en\n")
        new = self.write("new.csv", "lang,id,text\nfr,01,CONFIDENTIAL 2\n")
        report = self.cli(old, new, "--key", "id", "--columns", "text,lang", status=1)
        self.assertEqual(report["changed"], [{"id": "01", "columns": ["lang", "text"]}])

    def test_empty_tables(self):
        old = self.write("old.csv", "id,text\n")
        new = self.write("new.json", "[]")
        self.cli(old, new, *SELECTION, status=0)
        report = self.cli(old, EXAMPLES / "after.json", *SELECTION, status=1)
        self.assertEqual(report["added"], ["a", "c"])

    def test_bad_json(self):
        for content in (
            "", "{}", "[", b"\xff", '[{"id":"a","text":"x","text":"y"}]',
            '[{"id":"a","text":null}]', '[{"id":"a","text":1}]',
            '[{"id":"a","text":"CONFIDENTIAL"},{"id":"a","text":"y"}]',
            '[{"id":"a","text":"CONFIDENTIAL","extra":{}}]',
            '[{"text":"CONFIDENTIAL"}]', '[{"id":"  ","text":"value"}]',
        ):
            with self.subTest(content=content):
                bad = self.write("bad.json", content)
                self.cli(EXAMPLES / "before.json", bad, *SELECTION, status=2)

    def test_bad_csv(self):
        for content in (
            "", "id,other\n", "id,text,text\n", "id,text\nx\n", "id,text\n\n",
            'id,text\nx,"CONFIDENTIAL', "id,text\nx,y,z", "id,text\nx,a\nx,b",
        ):
            with self.subTest(content=content):
                bad = self.write("bad.csv", content)
                self.cli(bad, EXAMPLES / "after.json", *SELECTION, status=2)

    def test_permission_denied_hides_underlying_error(self):
        with patch.object(Path, "open", side_effect=PermissionError("CONFIDENTIAL")):
            with self.assertRaisesRegex(ValueError, "^cannot read file$"):
                read_table(Path("table.json"), {"id", "text"})

    def test_unreadable_input_and_usage(self):
        valid = self.write("valid.json", "[]")
        folder = self.directory / "folder.json"
        folder.mkdir()
        for path in (folder, self.directory / "missing.csv", self.write("a.xml", "[]")):
            self.cli(valid, path, *SELECTION, status=2)
        for options in ([], ["--key", "id"], [*SELECTION, "--format", "html"]):
            self.cli(valid, valid, *options, status=2)
