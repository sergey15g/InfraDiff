# Measuring InfraDiff on Linux

Run from the root of a source checkout with Python 3.11+ and the local Git
history. The runner needs no third-party packages. It generates its own
synthetic files in a temporary directory. It does not read user tables.

```sh
baseline=$(mktemp -d)
git archive 6dfb756 src | tar -xf - -C "$baseline"
python benchmarks/compare.py --baseline "$baseline/src" --layout ordered
python benchmarks/compare.py --baseline "$baseline/src" --layout reverse
python benchmarks/compare.py --baseline "$baseline/src" --format mixed --repeats 1
```

Use `--sizes 10000` for a quick check. Each size must be divisible by 100.
The defaults are 10,000, 100,000 and 1,000,000 data records **per file**.
Each row has two string key components, two compared fields and one ignored
field. Each block of 100 replaces one key and changes one other record.
An ignored field differs throughout. All runs must report exactly 1% added,
1% removed and 1% changed with exit 1 and empty stderr.

Each invocation starts a fresh CLI process with the same Python executable
and hash seed. Wall time includes startup, input parsing, validation,
comparison, output and process teardown. Peak RSS is from Linux wait4 in
KiB for the individual child. The runner rotates the variant order between
trials. Report medians for time and RSS separately. Filesystem caches are
not flushed. Generation, initial sorting and package installation are outside
the timed region. The test does not measure storage throughput in isolation.

In the ordered scenario, all three variants use the exact same input files.
Reverse places the second file in descending order, so only the two default
algorithms are measured. Mixed uses CSV on the left and a JSON array on the
right. The `counts` report keeps output size small. Do not extrapolate its
memory use to large detailed reports or arbitrarily wide rows.
