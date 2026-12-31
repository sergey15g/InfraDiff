# InfraDiff

Compare two local CSV or JSON tables by unique key. A row can move without
appearing as a change. The report lists added and removed keys, then names
the fields that changed on the remaining rows.

**Private development build · Python 3.11+ · no runtime dependencies**

## Try the example

From a checkout, run the module directly with Python.

```sh
PYTHONPATH=src python -m infradiff examples/before.json examples/after.json --key id --columns text
```

```json
{"version":1,"added":["c"],"removed":["b"],"changed":[{"id":"a","columns":["text"]}]}
```

This example exits with **1** because the tables differ. To install the
`infradiff` command from a local wheel in a fresh virtual environment, run

```sh
python -m pip install --no-index --no-deps dist/infradiff-0.1.0.dev0-py3-none-any.whl
infradiff examples/before.json examples/after.json --key id --columns text --format json
```

| Exit | Meaning | Output |
| --- | --- | --- |
| 0 | All selected values match | JSON on stdout with empty lists |
| 1 | At least one difference | JSON on stdout |
| 2 | Invalid input or invocation | Diagnostic on stderr, no report |

## Using the library

```python
from infradiff import diff

before = [{"code": "001", "text": "Hi", "lang": "en"}]
after = [{"code": "001", "text": "Hello", "lang": "en"}]
report = diff(before, after, key="code", columns=["text", "lang"])
assert report["changed"] == [{"id": "001", "columns": ["text"]}]
```

The function raises `ValueError` on invalid input. It leaves both tables unchanged.
All data is processed in memory. Use non-sensitive keys and field names when
reports may appear in shared logs. Compared cell values stay out of the report.

## Input rules

- Each file can be either UTF-8 CSV with a header or a UTF-8 JSON array of flat
  string records. CSV uses comma separators and double quotes. Quoted newlines
  are supported. The standard Python CSV field size limit applies.
- Key values must be unique within each table and contain a non-whitespace
  character. The report uses `id` for the key regardless of its input name.
- Pass one or more names to `--columns`, for example `--columns text,lang`.
  Names are literal. Use the Python API for field names containing commas.
  Do not repeat names or include the key. All selected fields must be present.
- Extra fields must still contain strings. Empty values are allowed. Case,
  whitespace, Unicode composition and leading zeros are significant.
- A header-only CSV or `[]` represents an empty table. Duplicate columns,
  duplicate JSON fields and inconsistent CSV widths fail validation.
- Keys and changed field names are sorted by Unicode code point.

## Development

```sh
PYTHONPATH=src python -m unittest discover -s tests -v
```

With setuptools 68+ and wheel available locally, build a wheel offline with

```sh
python -m pip wheel --no-index --no-deps --no-build-isolation -w dist .
```

The [specification](docs/SPEC.md) includes the acceptance criteria in Russian.
