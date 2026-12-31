"""Deterministic differences for flat string records."""

from collections.abc import Iterable, Iterator, Mapping, Sequence
from operator import itemgetter
from pathlib import Path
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


# Both file readers and the Python API produce the same compact row shape.
Values = tuple[str, ...]
Row = tuple[Identity, Values]


def _picker(names):
    """Compile a tuple projection once, even for one selected field."""
    if len(names) == 1:
        name = names[0]
        return lambda row: (row[name],)
    return itemgetter(*names)


def _project(rows: Iterable, keys: Identity, columns: Sequence[str], side: str) -> Iterator[Row]:
    get_key, get_values = _picker(keys), _picker(columns)
    required = {*keys, *columns}
    for number, row in enumerate(rows, 1):
        # Check custom mappings before itemgetter can invoke __missing__.
        if type(row) is not dict and (
            not isinstance(row, Mapping) or not required.issubset(row)
        ):
            raise TableError("missing_fields", side=side, record=number)
        try:
            identity, values = get_key(row), get_values(row)
        except KeyError:
            raise TableError("missing_fields", side=side, record=number) from None
        if not all(_is_text(k) and _is_text(v) for k, v in row.items()):
            raise TableError("invalid_text", side=side, record=number)
        if any(not part.strip() for part in identity):
            raise TableError("blank_key", side=side, record=number)
        yield identity, values


def _ordered(rows: Iterable[Row], side: str):
    previous = None
    for number, (key, values) in enumerate(rows, 1):
        if previous is not None and key <= previous:
            code = "duplicate_key" if key == previous else "unsorted_key"
            raise TableError(code, side=side, record=number)
        previous = key
        yield key, values, number


def _merge(before, after, result):
    """Merge two strictly increasing streams, validating both tails."""
    left, right = _ordered(before, "before"), _ordered(after, "after")
    a, b = next(left, None), next(right, None)
    while a is not None or b is not None:
        if b is None or (a is not None and a[0] < b[0]):
            result.remove(a[0], a[2])
            a = next(left, None)
        elif a is None or b[0] < a[0]:
            result.add(b[0], b[2])
            b = next(right, None)
        else:
            if a[1] != b[1]:
                result.change(a[0], a[2], b[2], a[1], b[1])
            a, b = next(left, None), next(right, None)


def _indexed(before, after, result):
    """Keep only projected left values and one entry per distinct key."""
    index = {}
    positions = result.mode == "positions"
    for number, (key, values) in enumerate(before, 1):
        if key in index:
            raise TableError("duplicate_key", side="before", record=number)
        index[key] = (number, values) if positions else values

    # None marks a key already seen on the right, including right-only keys.
    absent = object()
    for number, (key, values) in enumerate(after, 1):
        entry = index.get(key, absent)
        if entry is None:
            raise TableError("duplicate_key", side="after", record=number)
        index[key] = None
        if entry is absent:
            result.add(key, number)
        else:
            original, old = entry if positions else (0, entry)
            if old != values:
                result.change(key, original, number, old, values)
    for key, entry in index.items():
        if entry is not None:
            result.remove(key, entry[0] if positions else 0)


class _Result:
    """Collect only details permitted by the selected report."""

    def __init__(self, mode: Mode, columns: Sequence[str], composite: bool):
        self.mode = mode
        self.columns = columns
        self.composite = composite
        self.added = self.removed = self.changed = 0
        self.additions = []
        self.removals = []
        self.edits = []

    def _display(self, key: Identity) -> ReportedKey:
        return list(key) if self.composite else key[0]

    def add(self, key, number):
        self.added += 1
        if self.mode == "keys":
            self.additions.append(self._display(key))
        elif self.mode == "positions":
            self.additions.append(number)

    def remove(self, key, number):
        self.removed += 1
        if self.mode == "keys":
            self.removals.append(self._display(key))
        elif self.mode == "positions":
            self.removals.append(number)

    def change(self, key, before, after, old, new):
        self.changed += 1
        if self.mode == "keys":
            names = sorted(c for c, a, b in zip(self.columns, old, new) if a != b)
            self.edits.append({"id": self._display(key), "columns": names})
        elif self.mode == "positions":
            fields = [i for i, (a, b) in enumerate(zip(old, new), 1) if a != b]
            self.edits.append({"before": before, "after": after, "fields": fields})

    def finish(self) -> Report | Counts | Positions | bool:
        if self.mode == "quiet":
            return bool(self.added or self.removed or self.changed)
        if self.mode == "counts":
            return {
                "version": 2, "mode": "counts", "added": self.added,
                "removed": self.removed, "changed": self.changed,
            }
        if self.mode == "positions":
            self.edits.sort(key=itemgetter("before"))
            return {
                "version": 2, "mode": "positions", "added": self.additions,
                "removed": self.removals, "changed": self.edits,
            }
        self.additions.sort()
        self.removals.sort()
        self.edits.sort(key=itemgetter("id"))
        result: Report = {
            "version": 3 if self.composite else 1, "added": self.additions,
            "removed": self.removals, "changed": self.edits,
        }
        if self.composite:
            result["mode"] = "keys"
        return result


def _compare(before: Iterable[Row], after: Iterable[Row], *, keys: Identity,
             columns: Sequence[str], report: Mode, sorted_keys: bool,
             memory_mib: int | None, temp_dir: str | Path | None):
    if report not in ("keys", "counts", "positions", "quiet"):
        raise ValueError("unknown report mode")
    if not isinstance(sorted_keys, bool):
        raise ValueError("sorted_keys must be a boolean")
    result = _Result(report, columns, len(keys) > 1)
    if memory_mib is not None:
        if sorted_keys or type(memory_mib) is not int or memory_mib < 1:
            raise ValueError("use a positive run size with unsorted inputs")
        from .external import compare_external
        compare_external(before, after, result, memory_mib, temp_dir)
    elif temp_dir is not None:
        raise ValueError("temp_dir requires memory_mib")
    elif sorted_keys:
        _merge(before, after, result)
    else:
        _indexed(before, after, result)
    return result.finish()


def diff(
    before: Iterable[Mapping[str, str]],
    after: Iterable[Mapping[str, str]],
    *,
    key: str | Sequence[str],
    columns: Sequence[str],
    report: Mode = "keys",
    sorted_keys: bool = False,
    memory_mib: int | None = None,
    temp_dir: str | Path | None = None,
) -> Report | Counts | Positions | bool:
    """Compare two iterables of string mappings, consuming each once.

    A string selects one literal key name. A sequence selects an ordered key.
    With sorted_keys=True both inputs must be strictly increasing by that key.
    memory_mib selects encrypted external sorting with a target initial run size.
    Invalid input raises ValueError, even after an earlier difference.
    Quiet returns True for differences.
    """
    keys = _validate_selection(key, columns)
    if before is after and isinstance(before, Iterator):
        raise ValueError("two independent iterators are required")
    for rows in (before, after):
        if not isinstance(rows, Iterable) or isinstance(rows, (Mapping, str, bytes, bytearray)):
            raise ValueError("expected an iterable of records")
    return _compare(
        _project(before, keys, columns, "before"),
        _project(after, keys, columns, "after"),
        keys=keys, columns=columns, report=report, sorted_keys=sorted_keys,
        memory_mib=memory_mib, temp_dir=temp_dir,
    )
