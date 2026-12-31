"""Deterministic, in-memory differences for flat string records."""

from collections.abc import Mapping, Sequence
from typing import TypedDict


class Change(TypedDict):
    id: str
    columns: list[str]


class Report(TypedDict):
    version: int
    added: list[str]
    removed: list[str]
    changed: list[Change]


def _is_text(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _is_sequence(value: object) -> bool:
    return isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray))


def _index(
    rows: Sequence[Mapping[str, str]], key: str, columns: Sequence[str], side: str
) -> dict[str, Mapping[str, str]]:
    if not _is_sequence(rows):
        raise ValueError(f"{side}: expected a sequence of records")
    required = {key, *columns}
    index = {}
    for number, row in enumerate(rows, start=1):
        where = f"{side}, record {number}"
        if not isinstance(row, Mapping) or not required.issubset(row):
            raise ValueError(f"{where}: expected a record with all required fields")
        if not all(_is_text(k) and _is_text(v) for k, v in row.items()):
            raise ValueError(f"{where}: field names and values must be UTF-8 strings")
        identity = row[key]
        if not identity.strip():
            raise ValueError(f"{where}: blank key")
        if identity in index:
            raise ValueError(f"{where}: duplicate key")
        index[identity] = row
    return index


def diff(
    before: Sequence[Mapping[str, str]],
    after: Sequence[Mapping[str, str]],
    *,
    key: str,
    columns: Sequence[str],
) -> Report:
    """Compare selected columns exactly, leaving the inputs untouched.

    Raise ValueError for invalid field selection, malformed rows or ambiguous keys.
    The report lists identifiers and column names only.
    """
    if not _is_text(key) or not key.strip():
        raise ValueError("specify a nonblank key column")
    if not _is_sequence(columns) or not columns:
        raise ValueError("specify a nonempty sequence of columns")
    if any(not _is_text(name) or not name.strip() for name in columns):
        raise ValueError("column names must be nonblank strings")
    if key in columns or len(set(columns)) != len(columns):
        raise ValueError("select distinct columns other than the key")

    fields = sorted(columns)
    left = _index(before, key, fields, "before")
    right = _index(after, key, fields, "after")
    changes: list[Change] = []
    for identity in sorted(left.keys() & right.keys()):
        old, new = left[identity], right[identity]
        modified = [name for name in fields if old[name] != new[name]]
        if modified:
            changes.append({"id": identity, "columns": modified})
    return {
        "version": 1,
        "added": sorted(right.keys() - left.keys()),
        "removed": sorted(left.keys() - right.keys()),
        "changed": changes,
    }
