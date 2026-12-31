# Changelog

## 0.5.1

- Add a standalone PyPI description with runnable CLI and Python examples.
- Include the supported Python versions, documentation and security links
  in the package metadata. The comparison engine and CLI are unchanged.

## 0.5.0

- Compare unordered tables with `--low-memory` and an encrypted external
  merge sort. Install the optional `low-memory` extra for this mode.
- Set an initial sort-buffer target with `--memory-mib` and choose a working
  directory with `--temp-dir`. Python callers can use `memory_mib` and `temp_dir`.
- The new CLI mode defaults to counts. Existing CLI modes and the Python API
  still default to keys. Detailed reports retain the original row positions.
- Added integrity, cleanup and equivalence tests, plus
  [measurements for shuffled inputs](benchmarks/README.md).

## 0.4.0

- Read CSV and JSON incrementally, share one index and compare strictly
  ordered inputs with `--sorted`. Added the file-based Python API.

## 0.3.0

- Added composite keys, event selection and per-event thresholds for CI.

## 0.2.0

- Added counts, positions and quiet reports, plus a configurable CSV field limit.
