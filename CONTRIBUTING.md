# Contributing to InfraDiff

Use an issue for reproducible bugs or a proposed change to comparison
semantics. For confidential concerns, follow the [security policy](SECURITY.md).
Only share synthetic data. Replace filenames, identifiers, values and field
names before sharing commands, output or fixtures.

## Local development

Use Python 3.11 or newer and a fresh virtual environment. From the project root
run the following commands with the environment activated.

```sh
python -m pip install -e '.[low-memory]'
python -m unittest discover -s tests -b
```

The optional dependency enables the encrypted external-sort tests.
For performance changes, include the command, dataset shape, Python version
and measurements from the [benchmark protocol](benchmarks/README.md).

## Pull requests

- Explain the observable change and include a regression test.
- Check empty inputs, reordered rows, duplicate keys and late input errors.
  If behavior changes, update the README and the relevant examples.
- Check stdout, stderr and the exit code. Counts and positions must omit
  identifiers and column names. Quiet must keep both streams empty.
- Keep fixtures small and synthetic. Do not commit generated tables, temporary
  files, logs, credentials or build output.
