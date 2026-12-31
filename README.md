# InfraDiff

Compare two local CSV or JSON tables by unique key. A row can move without
appearing as a change. Choose how much detail goes into your logs, from
an exit status alone to a list of changed keys and field names.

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
python -m pip install --no-index --no-deps dist/infradiff-0.3.0-py3-none-any.whl
infradiff examples/before.json examples/after.json --key id --columns text --format json
```

| Exit | Meaning | Output |
| --- | --- | --- |
| 0 | Within policy (default: equal) | Full report on stdout |
| 1 | Policy exceeded (default: any difference) | Full report on stdout |
| 2 | Invalid input or invocation | Diagnostic on stderr, no report |

## Composite keys and CI rules

The sample catalog uses the same message ID in multiple languages. This job
allows new translations and one edited translation. Removing any translation
or editing a second one blocks the build.

```sh
infradiff examples/catalog-before.csv examples/catalog-after.json \
  --key locale,message_id --columns text \
  --fail-on removed,changed --max-changed 1 --report counts
```

```json
{"version":2,"mode":"counts","added":1,"removed":0,"changed":1}
```

The example exits **0**. Change the limit to zero for **1** with the same
report. In a CI step, let the command's status propagate. Suppressing all
nonzero statuses would also hide invalid input.

- `--fail-on any` (default) checks additions, removals and changed records.
  Select events with `--fail-on removed,changed` or repeat the flag once per
  event. Use `--fail-on none` for a report that blocks only on errors.
- Each selected event has an inclusive allowance of zero unless set with
  `--max-added N`, `--max-removed N` or `--max-changed N`. Any excess returns
  **1**. With only `--max-added 5`, even one deletion still blocks.
- Unknown or duplicate events, repeated limits, negative or fractional limits
  and thresholds for unselected events return **2**. Neither `any` nor `none`
  can be combined with other events. These rules apply in quiet mode too.

### Key representation

`--key locale,message_id` and `--key locale --key message_id` are equivalent.
Components form an ordered tuple of exact strings. A component can repeat
across records, the complete key must be unique. Each component must be present
and nonblank. Key names must be distinct and excluded from `--columns`.
Changing any component produces one removal and one addition.

**Migrating from 0.2:** if a single column name contains a comma, replace
`--key 'a,b'` with `--key-literal 'a,b'`. Repeat `--key-literal` to supply
several literal names. Do not mix the two forms. In Python, a string remains
one literal name. Use `key=["locale", "message_id"]` for a composite key.

For the catalog example, `--report keys` returns the following report.
Each identifier is an array in the order of the key columns. No delimiter
is used to join values. A single key keeps the original v1 string format.

```json
{"version":3,"added":[["es","001"]],"removed":[],"changed":[{"id":["fr","001"],"columns":["text"]}],"mode":"keys"}
```

## Choosing a report

| Option | Successful comparison | Information disclosed |
| --- | --- | --- |
| `--report keys` (default) | v1 for one key column, v3 for multiple | Added, removed and changed identifiers, changed field names |
| `--report counts` | v2 JSON with three row counts | Number of additions, removals and changed records |
| `--report positions` | v2 JSON with record and field positions | Which records and fields differ, including their order |
| `--report quiet` or `--quiet` | Exit code only | Policy satisfied, exceeded or error |

Quiet overrides the output column in the exit table for **all three statuses**.
It validates both tables even when the first row differs. Give only one report
option per invocation. Use `infradiff --help` separately to see all options.

For the same example, append `--report counts` to get

```json
{"version":2,"mode":"counts","added":1,"removed":1,"changed":1}
```

A record with several edits counts once. With `--report positions` the result is

```json
{"version":2,"mode":"positions","added":[1],"removed":[2],"changed":[{"before":1,"after":2,"fields":[1]}]}
```

Positions start at 1. Added records refer to the second file and removed
records to the first. Changes follow the first file's record order. A CSV
record may span several lines. The header does not count. In JSON, count
array elements. Field numbers follow the order of `--columns`, so for
`--columns text,lang`, a change to lang is field 2 regardless of file layout.

### Shared CI logs

Choose `--quiet` when even counts are sensitive. For counts and positions,
input errors print only a fixed reason code and, when applicable, the side
(`before` or `after`) to stderr. Argument errors omit the supplied arguments.
These protections cover the tool's normal output and handled errors. Shell
tracing, CI command echo and process listings may still reveal paths and
arguments. Avoid sensitive command lines. The default keys mode exposes every key component. CI rules change the exit status only. They never filter the report.

## Using the library

```python
from infradiff import diff

before = [{"code": "001", "text": "Hi", "lang": "en"}]
after = [{"code": "001", "text": "Hello", "lang": "en"}]
report = diff(before, after, key="code", columns=["text", "lang"])
assert report["changed"] == [{"id": "001", "columns": ["text"]}]
```

The optional `report=` keyword accepts the same four modes as the CLI.
For example, `diff(before, after, key="code", columns=["text"], report="quiet")`
returns `True` when the selected data differs and `False` on a match.
CI thresholds belong to the CLI. The Python API always compares all selected data.
The function raises `ValueError` on invalid input. It leaves both tables unchanged.
All data is processed in memory. Use non-sensitive keys and field names when
reports may appear in shared logs. Compared cell values stay out of the report.

## Input rules

- Each file can be either UTF-8 CSV with a header or a UTF-8 JSON array of flat
  string records. CSV uses comma separators and double quotes. Quoted newlines
  are supported. The default CSV limit is 16,777,216 decoded characters per
  field, including headers. Use `--csv-field-limit 33554432` to raise it or
  a smaller positive value to restrict it. The maximum setting is 2,147,483,647.
  The setting does not cap total memory or JSON input size. Python shares the
  CSV parser limit across threads. InfraDiff serializes its CSV reads and
  restores the prior setting, but unrelated CSV readers may observe it temporarily.
- The keys report uses `id` for changed identifiers regardless of input names.
- Pass one or more names to `--columns`, for example `--columns text,lang`.
  Names are literal. Use the Python API for field names containing commas.
  Do not repeat names or include the key. All selected fields must be present.
- Extra fields must still contain strings. Empty values are allowed. Case,
  whitespace, Unicode composition and leading zeros are significant.
- A header-only CSV or `[]` represents an empty table. Duplicate columns,
  duplicate JSON fields and inconsistent CSV widths fail validation.
- In keys mode, keys and changed field names are sorted by Unicode code point.

## Development

The [test workflow](.github/workflows/ci.yml) runs on pushes to main, pull
requests and manual dispatch. The matrix covers Python 3.11–3.15 with
read-only repository permissions, synthetic fixtures and no artifact uploads.
Run the same tests locally with

```sh
PYTHONPATH=src python -m unittest discover -s tests -v
```

With setuptools 68+ and wheel available locally, build a wheel offline with

```sh
python -m pip wheel --no-index --no-deps --no-build-isolation -w dist .
```

The [specification](docs/SPEC.md) includes the acceptance criteria in Russian.
