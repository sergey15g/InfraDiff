# Measuring InfraDiff on Linux

Run from the root of a source checkout with Python 3.11+, local Git history
and the optional low-memory dependency installed. The runner generates its
own synthetic tables and reads no user data.

```sh
baseline=$(mktemp -d)
git archive 72f2f19 src | tar -xf - -C "$baseline"
python benchmarks/compare.py --baseline "$baseline/src" --layout shuffled
python benchmarks/compare.py --baseline "$baseline/src" --format mixed --sizes 10000 100000 --repeats 1
```

Use `--sizes 10000` for a quick check. Each size must be divisible by 100.
The defaults are 10,000, 100,000 and 1,000,000 data records **per file**.
Each row has two string key components, two compared fields and one ignored
field. Each block of 100 replaces one key and changes one other record.
An ignored field differs throughout. All runs must report exactly 1% added,
1% removed and 1% changed with exit 1 and empty stderr.

Both files are shuffled independently with seeds 1205 and 1206 in separate
generator processes. All three variants read identical files for each size.
The two in-memory indexes are controls. The 0.5-low variant includes the
cost of encrypted temporary I/O and every merge pass at the default 8 MiB
initial buffer target. Mixed input uses CSV on the left and JSON on the
right. Additional options include `--layout reverse` for descending right
input and `--layout ordered` to include the streaming merge on ordered data.

Each invocation starts a fresh CLI process with the same Python executable
and hash seed. Wall time includes startup, input parsing, validation,
comparison, output and process teardown. Linux wait4 reports peak RSS in
KiB and approximate cumulative block writes in KiB for the individual
child. Cumulative writes are filesystem-dependent and do not measure peak
scratch space. The runner rotates the variant order between trials. File
caches are not flushed. Input generation and installation are outside the
timed region. Do not extrapolate memory use to large detailed reports or
arbitrarily wide records.

## Local results for 0.5.0

Linux x86-64, CPython 3.12.14, cryptography 51.0.1. Independent medians
of elapsed seconds and peak MiB for three comparisons per CSV variant.
See [raw results](results-0.5.0.csv) for every launch, including the
single-run mixed checks. No change to the default index algorithm was
intended. Small timing differences between the controls can reflect noise.

| Shuffled records per file | 0.4 | 0.5 | 0.5 low memory |
| ---: | ---: | ---: | ---: |
| 10,000 | 0.184 s / 14.4 MiB | 0.216 s / 13.8 MiB | 0.443 s / 30.0 MiB |
| 100,000 | 0.769 s / 49.5 MiB | 0.848 s / 48.9 MiB | 3.495 s / 29.8 MiB |
| 1,000,000 | 8.718 s / 387.7 MiB | 7.527 s / 387.0 MiB | 45.300 s / 29.7 MiB |

For small tables the in-memory index can be both faster and smaller.
Choose external sorting when RAM is scarce and disk space is available.
Use `--sorted` when the inputs are already ordered.

For the historical [0.4.0 measurements](results-0.4.0.csv), use the
runner and instructions at revision `72f2f19`.
