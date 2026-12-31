# InfraDiff

Compare local CSV and JSON tables by unique key, even when the rows move.
Run InfraDiff in CI to catch missing records, allow a limited number of
edits or check for differences without writing table values to logs.

**Python 3.11+** · [MIT](LICENSE) · [Security](SECURITY.md) · [Benchmarks](benchmarks/README.md)

## Quick start

From a checkout, install the CLI in a virtual environment. The default
comparison modes use only the Python standard library at runtime.

```sh
python -m pip install .
infradiff examples/before.json examples/after.json --key id --columns text --report counts
```

```json
{"version":2,"mode":"counts","added":1,"removed":1,"changed":1}
```

Exit status **1** means the tables differ under the default policy.
Use `--quiet` for exit status alone. Without a report option the standard
mode prints identifiers, so choose a report before using shared CI logs.

You can also install the wheel from the
[GitHub release](https://github.com/sergey15g/InfraDiff/releases/tag/v0.5.0)
using `python -m pip install ./infradiff-0.5.0-py3-none-any.whl`.
The example tables are in the source archive.

## Try the example

From a checkout, run the module directly with Python.

```sh
PYTHONPATH=src python -m infradiff examples/before.json examples/after.json --key id --columns text
```

```json
{"version":1,"added":["c"],"removed":["b"],"changed":[{"id":"a","columns":["text"]}]}
```

| Exit | Meaning | Output |
| --- | --- | --- |
| 0 | Within policy (default: equal) | Full report on stdout |
| 1 | Policy exceeded (default: any difference) | Full report on stdout |
| 2 | Invalid input, arguments or storage failure | Diagnostic on stderr, no report |
| 130 | Interrupted during comparison | No report |

## Comparing large files

| Input | Suggested flags | Working storage with counts or quiet |
| --- | --- | --- |
| Any order, index fits in RAM | `--report counts` | One in-memory index |
| Strictly increasing keys on both sides | `--sorted --report counts` | Streaming buffers |
| Any order, limited RAM | `--low-memory` | Sort buffer and encrypted temporary files |

### In-memory index and sorted merge

CSV rows and JSON array members are read incrementally. In the default mode
inputs can arrive in any order. The index retains keys and the selected
values from the first input until matched. Right-only keys stay in the index
for duplicate detection. Unselected fields are validated and discarded.
Memory still grows with the number of distinct keys.

If both inputs already follow the same strictly increasing key order, use
`--sorted` to skip the index entirely.

```sh
infradiff examples/before.json examples/before.json --key id --columns text --sorted --report counts
```

- This flag checks the existing order. It never sorts or modifies files.
  Compare strings exactly by Unicode code point, component by component
  in key order. For example, `1`, `10`, `2` is increasing. Numeric order
  and locale-aware sorting can produce a different order.
- In this mode a descending step or duplicate returns 2, even in quiet
  mode or with `--fail-on none`. No partial report is printed. Omit
  `--sorted` when you cannot guarantee the input order.
- With `counts` or `quiet`, a sorted comparison needs only the current
  records, parsing buffers and counters. A single large field or JSON
  object can still use substantial memory. The detailed `keys` and
  `positions` modes retain the findings until both inputs are validated.
- No intermediate table files are written. See the [benchmark protocol](benchmarks/README.md)
  for datasets, commands and measurement limits.

### Unordered files with limited RAM

Install the optional encryption dependency from the project checkout.

```sh
python -m pip install '.[low-memory]'
infradiff examples/catalog-before.csv examples/catalog-after.json \
  --key locale,message_id --columns text --low-memory --memory-mib 8
```

For a downloaded wheel, use
`python -m pip install './infradiff-0.5.0-py3-none-any.whl[low-memory]'`.

The example comparison returns counts and exits with 1. In the CLI, `--low-memory`
defaults to `counts`. Add `--quiet` for exit status alone. Use either of
these for memory independent of the number of records at fixed row width.
Explicit `--report keys` and `--report positions` retain the entire result
in RAM. Positions always refer to the original input order.

- `--memory-mib N` sets the target size of each initial sort batch in MiB
  (positive integer, default 8). Total RSS also includes Python, encryption,
  parser buffers and merge blocks. A single record can exceed the target.
  Allow room for the largest records in up to 16 simultaneous input runs.
- `--temp-dir PATH` chooses an existing trusted local directory. Otherwise
  Python chooses its temporary directory. Use disk-backed storage when RAM
  is scarce. A RAM-backed filesystem can exhaust a container's memory.
  Both storage flags require `--low-memory`, which excludes `--sorted`.
- Sorting trades speed and disk space for lower peak RAM. Two generations
  of sorted runs can coexist. Allow space for two copies of the projected
  data with JSON escaping, record numbers and encryption overhead. Up to
  32 temporary handles can be open at once.
- Each temporary file contains authenticated AES-256-GCM blocks. Each file
  uses a fresh in-memory key and sequential nonces. Only key components,
  selected values, the input side and record numbers are serialized.
  Exact strings determine equality. Input files are never modified.
- A missing encryption dependency, unavailable directory, full disk or
  invalid block stops the comparison with exit 2 and no report. There is
  no plaintext fallback. Handles close on success, error or a caught
  interrupt. File lengths, I/O timing, OS swap, crash dumps and a privileged
  observer of process memory are outside this protection. The OS controls
  cleanup on abrupt termination.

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
| `--report keys` (default without `--low-memory`) | v1 for one key column, v3 for multiple | Added, removed and changed identifiers, changed field names |
| `--report counts` | v2 JSON with three row counts | Number of additions, removals and changed records |
| `--report positions` | v2 JSON with record and field positions | Which records and fields differ, including their order |
| `--report quiet` or `--quiet` | Exit code only | Policy satisfied, exceeded or error |

Quiet suppresses both output streams for all handled statuses.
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
arguments. Avoid sensitive command lines. The keys report exposes every key component. CI rules change the exit status only. They never filter the report.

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
Use non-sensitive keys and field names when reports may appear in shared logs.
Compared cell values stay out of the report.

`diff` also accepts two independent iterators of records. To process files
directly, use `diff_files` with paths. Both entry points take the same
`sorted_keys=True` option for strictly increasing inputs.

```python
from infradiff import diff_files

summary = diff_files(
    "examples/catalog-before.csv", "examples/catalog-after.json",
    key=["locale", "message_id"], columns=["text"], report="counts",
)
assert summary["added"] == summary["changed"] == 1
```

For external sorting, both Python functions accept `memory_mib=8` and
optionally `temp_dir=path`. In Python the default report stays `keys`.
Select `counts` or `quiet` explicitly to avoid collecting identifiers.

```python
summary = diff_files(
    "examples/catalog-before.csv", "examples/catalog-after.json",
    key=["locale", "message_id"], columns=["text"], report="counts", memory_mib=8,
)
assert summary["changed"] == 1
```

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
Install the optional dependency to include external sorting tests locally.

```sh
python -m pip install --only-binary=:all: 'cryptography>=46'
PYTHONPATH=src python -m unittest discover -s tests -v
```

With setuptools 77.0.3+ and wheel available locally, build a wheel offline with

```sh
python -m pip wheel --no-index --no-deps --no-build-isolation -w dist .
```

See [contributing](CONTRIBUTING.md) for pull requests and [security](SECURITY.md) for private reports.
The [specification](docs/SPEC.md) includes the acceptance criteria in Russian.


## License

InfraDiff is distributed under the [MIT License](LICENSE).
