# InfraDiff

Compare local CSV and JSON files by key, even when rows move. InfraDiff
reports additions, removals and edits. Use the CLI to set a change limit
for CI, or call the same comparison engine from Python.

## Install

Python 3.11 or newer is required. The default comparison uses only the
Python standard library at runtime.

```sh
python -m pip install infradiff
infradiff --help
```

## Try it in a shell

This example creates two small files in a new temporary directory.
The French translation changes, the English row moves and Spanish is added.
The pair of columns `locale,message_id` identifies each translation.

```sh
demo=$(mktemp -d) || exit 1
printf '%s\n' 'locale,message_id,text' 'en,001,Hello' 'fr,001,Salut' > "$demo/before.csv"
printf '%s\n' 'locale,message_id,text' 'fr,001,Bonjour' 'en,001,Hello' 'es,001,Hola' > "$demo/after.csv"

infradiff "$demo/before.csv" "$demo/after.csv" \
  --key locale,message_id --columns text --report counts \
  --fail-on removed,changed --max-changed 1
```

```json
{"version":2,"mode":"counts","added":1,"removed":0,"changed":1}
```

The command exits **0** because the policy allows additions and one edit.
Set `--max-changed 0` to get **exit 1** with the same counts. Invalid
input, command-line errors and storage failures return **2**.

## Python API

```python
from infradiff import diff

before = [{"id": "001", "text": "Salut"}]
after = [{"id": "001", "text": "Bonjour"}]
report = diff(before, after, key="id", columns=["text"], report="counts")
assert report["changed"] == 1
```

Use `diff_files` for paths. Files can be UTF-8 CSV with a header or JSON
arrays of flat objects with string values. Key columns must be nonblank
and each complete key must be unique within its file.

## Shared logs and large files

- The default report includes identifiers and changed column names.
  Use `--report counts` for totals, `--report positions` for row and field
  numbers, or `--quiet` for exit status alone. Avoid sensitive paths and
  arguments in shell traces.
- Use `--sorted --report counts` if both inputs have strictly increasing keys.
- For unordered files that exceed available RAM, install the optional extra
  and use `--low-memory --report counts`. This trades time and disk space
  for lower memory use. Temporary data is encrypted. Detailed reports can
  still grow with the number of differences.

```sh
python -m pip install 'infradiff[low-memory]'
```

[Documentation and demo](https://github.com/sergey15g/InfraDiff#readme) ·
[Benchmarks](https://github.com/sergey15g/InfraDiff/blob/main/benchmarks/README.md) ·
[Security](https://github.com/sergey15g/InfraDiff/blob/main/SECURITY.md) ·
[MIT license](https://github.com/sergey15g/InfraDiff/blob/main/LICENSE)
