"""Incremental readers for local CSV and JSON tables."""

import csv
from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager, nullcontext
import json
from pathlib import Path
import re
from threading import Lock
from typing import TextIO

from .core import Identity, Mode, Row, _compare, _picker, _project, _validate_selection
from .errors import TableError

DEFAULT_CSV_FIELD_LIMIT = 16 * 1024 * 1024
MAX_CSV_FIELD_LIMIT = 2**31 - 1
_csv_lock = Lock()
_CHUNK = 64 * 1024
_SPACE = re.compile(r"[ \t\r\n]*")
_JSON_ERROR = "invalid_json_or_duplicate_field"


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    record = dict(pairs)
    if len(record) != len(pairs):
        raise TableError(_JSON_ERROR)
    return record


def _json_rows(stream: TextIO) -> Iterator[dict]:
    """Decode array members individually. Keep the current object across reads."""
    decoder = json.JSONDecoder(object_pairs_hook=_unique_fields)
    buf = ""
    pos = 0

    def token():
        nonlocal buf, pos
        while True:
            pos = _SPACE.match(buf, pos).end()
            if pos < len(buf):
                return buf[pos]
            buf = stream.read(_CHUNK)
            pos = 0
            if not buf:
                return None

    if token() != "[":
        raise TableError("expected_json_array")
    pos += 1
    if token() != "]":
        while True:
            if token() != "{":
                raise TableError(_JSON_ERROR)
            while True:
                try:
                    record, pos = decoder.raw_decode(buf, pos)
                    break
                except TableError:
                    raise
                except json.JSONDecodeError as exc:
                    # Only retry a partial object, never concatenate the rest
                    # of a file after a definite syntax error.
                    if exc.pos < len(buf) - 5 and not exc.msg.startswith("Unterminated string"):
                        raise TableError(_JSON_ERROR) from None
                except (ValueError, RecursionError):
                    raise TableError(_JSON_ERROR) from None
                more = stream.read(max(_CHUNK, len(buf) - pos))
                if not more:
                    raise TableError(_JSON_ERROR)
                buf = buf[pos:] + more
                pos = 0
            yield record
            delimiter = token()
            if delimiter == "]":
                break
            if delimiter != ",":
                raise TableError(_JSON_ERROR)
            pos += 1
    pos += 1
    if token() is not None:
        raise TableError(_JSON_ERROR)


@contextmanager
def _csv_limit(limit: int):
    # The limit is shared by the interpreter. Hold one scope for both readers,
    # including when the sorted merge interleaves their reads.
    with _csv_lock:
        previous = csv.field_size_limit(limit)
        try:
            yield
        finally:
            csv.field_size_limit(previous)


def _settings(paths, limit):
    if type(limit) is not int or not 1 <= limit <= MAX_CSV_FIELD_LIMIT:
        raise TableError("invalid_csv_field_limit")
    return _csv_limit(limit) if any(p.suffix.lower() == ".csv" for p in paths) else nullcontext()


@contextmanager
def _open(path: Path):
    if path.suffix.lower() not in {".csv", ".json"}:
        raise TableError("unsupported_format")
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            yield stream
    except OSError:
        raise TableError("cannot_read_file") from None
    except UnicodeDecodeError:
        raise TableError("invalid_utf8") from None
    except csv.Error:
        raise TableError("invalid_csv_or_field_too_large") from None


def _csv_rows(stream, required):
    reader = csv.reader(stream, strict=True)
    header = next(reader, None)
    if not header or not required.issubset(header):
        raise TableError("missing_csv_header_or_column")
    if len(set(header)) != len(header):
        raise TableError("duplicate_csv_column")
    yield header
    for number, fields in enumerate(reader, 1):
        if len(fields) != len(header):
            raise TableError("wrong_field_count", record=number)
        yield fields


def _rows(path: Path, keys: Identity, columns: Sequence[str], side: str) -> Iterator[Row]:
    try:
        with _open(path) as stream:
            if path.suffix.lower() == ".json":
                yield from _project(_json_rows(stream), keys, columns, side)
                return
            rows = _csv_rows(stream, {*keys, *columns})
            offsets = {name: i for i, name in enumerate(next(rows))}
            get_key = _picker([offsets[k] for k in keys])
            get_values = _picker([offsets[c] for c in columns])
            for number, fields in enumerate(rows, 1):
                key = get_key(fields)
                if any(not part.strip() for part in key):
                    raise TableError("blank_key", record=number)
                yield key, get_values(fields)
    except TableError as exc:
        exc.side = side
        raise


def diff_files(
    before: str | Path, after: str | Path, *, key: str | Sequence[str], columns: Sequence[str],
    report: Mode = "keys", sorted_keys: bool = False,
    memory_mib: int | None = None, temp_dir: str | Path | None = None,
    csv_field_limit: int = DEFAULT_CSV_FIELD_LIMIT,
):
    """Compare local tables without materializing either file as a list."""
    keys = _validate_selection(key, columns)
    before, after = Path(before), Path(after)
    with (
        _settings((before, after), csv_field_limit),
        closing(_rows(before, keys, columns, "before")) as left,
        closing(_rows(after, keys, columns, "after")) as right,
    ):
        return _compare(left, right, keys=keys, columns=columns, report=report,
                        sorted_keys=sorted_keys, memory_mib=memory_mib, temp_dir=temp_dir)


def read_table(
    path: Path, required: set[str], *, csv_field_limit: int = DEFAULT_CSV_FIELD_LIMIT
) -> list[dict[str, str]]:
    """Materialize one file for callers that explicitly need all its fields."""
    with _settings((path,), csv_field_limit), _open(path) as stream:
        if path.suffix.lower() == ".json":
            return list(_json_rows(stream))
        rows = _csv_rows(stream, required)
        header = next(rows)
        return [dict(zip(header, row, strict=True)) for row in rows]
