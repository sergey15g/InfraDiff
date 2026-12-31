"""Local table readers. Errors must not include values from the input."""

import csv
import json
from pathlib import Path
from typing import TextIO


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("duplicate JSON field")
    return record


def _csv_rows(stream: TextIO, required: set[str]) -> list[dict[str, str]]:
    reader = csv.reader(stream, strict=True)
    header = next(reader, None)
    if not header or not required.issubset(header):
        raise ValueError("missing CSV header or required column")
    if len(set(header)) != len(header):
        raise ValueError("duplicate CSV column")
    rows = []
    for fields in reader:
        if len(fields) != len(header):
            raise ValueError(f"wrong field count at CSV line {reader.line_num}")
        rows.append(dict(zip(header, fields, strict=True)))
    return rows


def read_table(path: Path, required: set[str]) -> list[dict[str, str]]:
    """Read one file. The diff function validates row types and key uniqueness."""
    extension = path.suffix.lower()
    if extension not in {".csv", ".json"}:
        raise ValueError("expected a .csv or .json file")
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            if extension == ".csv":
                return _csv_rows(stream, required)
            try:
                data = json.load(stream, object_pairs_hook=_unique_fields)
            except (ValueError, RecursionError):
                raise ValueError("invalid JSON or duplicate field") from None
            if not isinstance(data, list):
                raise ValueError("expected a JSON array")
            return data
    except OSError:
        raise ValueError("cannot read file") from None
    except UnicodeDecodeError:
        raise ValueError("expected UTF-8 input") from None
    except csv.Error:
        raise ValueError("invalid CSV or field exceeds parser limit") from None
