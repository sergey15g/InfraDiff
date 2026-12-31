"""Deterministic, in-memory differences for flat string records."""

from collections.abc import Iterator, Mapping, Sequence
from typing import Literal, NotRequired, TypedDict

from .errors import TableError

Mode = Literal["keys", "counts", "positions", "quiet"]
Identity = tuple[str, ...]
ReportedKey = str | list[str]


class Change(TypedDict):
    id: ReportedKey
    columns: list[str]


class Report(TypedDict):
    version: int
    mode: NotRequired[Literal["keys"]]
    added: list[ReportedKey]
    removed: list[ReportedKey]
    changed: list[Change]


class Counts(TypedDict):
    version: int
    mode: Literal["counts"]
    added: int
    removed: int
    changed: int


class Location(TypedDict):
    before: int
    after: int
    fields: list[int]


class Positions(TypedDict):
    version: int
    mode: Literal["positions"]
    added: list[int]
    removed: list[int]
    changed: list[Location]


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


def _validate_selection(key: str | Sequence[str], columns: Sequence[str]) -> Identity:
    keys = (key,) if isinstance(key, str) else key
    for names in (keys, columns):
        if not _is_sequence(names) or not names:
            raise ValueError("specify nonempty key and column lists")
        if any(not _is_text(name) or not name.strip() for name in names):
            raise ValueError("column names must be nonblank strings")
        if len(set(names)) != len(names):
            raise ValueError("duplicate column selection")
    if not set(keys).isdisjoint(columns):
        raise ValueError("key columns cannot be compared")
    return tuple(keys)


def _index(
    rows: Sequence[Mapping[str, str]], keys: Identity, columns: Sequence[str], side: str
) -> dict[Identity, int]:
    if not _is_sequence(rows):
        raise TableError("expected_records", side=side)
    required = {*keys, *columns}
    index = {}
    for number, row in enumerate(rows, start=1):
        if not isinstance(row, Mapping) or not required.issubset(row):
            raise TableError("missing_fields", side=side, record=number)
        if not all(_is_text(k) and _is_text(v) for k, v in row.items()):
            raise TableError("invalid_text", side=side, record=number)
        identity = tuple(row[name] for name in keys)
        if any(not part.strip() for part in identity):
            raise TableError("blank_key", side=side, record=number)
        if identity in index:
            raise TableError("duplicate_key", side=side, record=number)
        index[identity] = number
    return index


def diff(
    before: Sequence[Mapping[str, str]],
    after: Sequence[Mapping[str, str]],
    *,
    key: str | Sequence[str],
    columns: Sequence[str],
    report: Mode = "keys",
) -> Report | Counts | Positions | bool:
    """Compare selected columns exactly, leaving the inputs untouched.

    A string selects one literal key name. A sequence selects an ordered key.
    Raise ValueError for invalid field selection, malformed rows or ambiguous keys.
    The default keys report lists identifiers and column names. Counts and
    positions contain only numeric findings. Quiet returns True for differences.
    """
    if report not in ("keys", "counts", "positions", "quiet"):
        raise ValueError("unknown report mode")
    keys = _validate_selection(key, columns)

    # Validate both inputs completely before quiet mode can short-circuit.
    left = _index(before, keys, columns, "before")
    right = _index(after, keys, columns, "after")

    def changes() -> Iterator[tuple[Identity, list[int]]]:
        # Preserve input order so the positions report reveals no key ordering.
        for identity, number in left.items():
            if identity not in right:
                continue
            old = before[number - 1]
            new = after[right[identity] - 1]
            fields = [
                i for i, name in enumerate(columns, start=1) if old[name] != new[name]
            ]
            if fields:
                yield identity, fields

    if report == "quiet":
        return left.keys() != right.keys() or any(changes())
    if report == "counts":
        return {
            "version": 2, "mode": "counts",
            "added": sum(k not in left for k in right),
            "removed": sum(k not in right for k in left),
            "changed": sum(1 for _ in changes()),
        }
    if report == "positions":
        return {
            "version": 2, "mode": "positions",
            "added": [n for k, n in right.items() if k not in left],
            "removed": [n for k, n in left.items() if k not in right],
            "changed": [
                {"before": left[k], "after": right[k], "fields": fields}
                for k, fields in changes()
            ],
        }

    def display(identity: Identity) -> ReportedKey:
        return identity[0] if len(keys) == 1 else list(identity)

    result: Report = {
        "version": 1 if len(keys) == 1 else 3,
        "added": [display(k) for k in sorted(right.keys() - left.keys())],
        "removed": [display(k) for k in sorted(left.keys() - right.keys())],
        "changed": [
            {"id": display(k), "columns": sorted(columns[i - 1] for i in fields)}
            for k, fields in sorted(changes())
        ],
    }
    if len(keys) > 1:
        result["mode"] = "keys"
    return result
