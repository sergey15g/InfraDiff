"""Local table readers. Errors must not include values from the input."""

import csv
import json
from pathlib import Path
from threading import Lock
from typing import TextIO

from .errors import TableError

DEFAULT_CSV_FIELD_LIMIT = 16 * 1024 * 1024
MAX_CSV_FIELD_LIMIT = 2**31 - 1
_csv_lock = Lock()


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("duplicate JSON field")
    return record


def _csv_rows(stream: TextIO, required: set[str]) -> list[dict[str, str]]:
    reader = csv.reader(stream, strict=True)
    header = next(reader, None)
    if not header or not required.issubset(header):
        raise TableError("missing_csv_header_or_column")
    if len(set(header)) != len(header):
        raise TableError("duplicate_csv_column")
    rows = []
    for fields in reader:
        if len(fields) != len(header):
            raise TableError("wrong_field_count", record=len(rows) + 1)
        rows.append(dict(zip(header, fields, strict=True)))
    return rows


def read_table(
    path: Path, required: set[str], *, csv_field_limit: int = DEFAULT_CSV_FIELD_LIMIT
) -> list[dict[str, str]]:
    """Read one file. The diff function validates row types and key uniqueness."""
    if type(csv_field_limit) is not int or not 1 <= csv_field_limit <= MAX_CSV_FIELD_LIMIT:
        raise TableError("invalid_csv_field_limit")
    extension = path.suffix.lower()
    if extension not in {".csv", ".json"}:
        raise TableError("unsupported_format")
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            if extension == ".csv":
                # csv.field_size_limit is shared across the interpreter.
                # Serialize our readers and restore the caller's setting on any exit.
                with _csv_lock:
                    previous = csv.field_size_limit(csv_field_limit)
                    try:
                        return _csv_rows(stream, required)
                    finally:
                        csv.field_size_limit(previous)
            raw = stream.read()
            try:
                data = json.loads(raw, object_pairs_hook=_unique_fields)
            except (ValueError, RecursionError):
                raise TableError("invalid_json_or_duplicate_field") from None
            if not isinstance(data, list):
                raise TableError("expected_json_array")
            return data
    except OSError:
        raise TableError("cannot_read_file") from None
    except UnicodeDecodeError:
        raise TableError("invalid_utf8") from None
    except csv.Error:
        raise TableError("invalid_csv_or_field_too_large") from None
