"""Bounded fan-in external merge of exact, projected records."""

from contextlib import ExitStack
from heapq import merge
from itertools import groupby
from operator import itemgetter
import json
import sys
import tempfile

from .errors import TableError

# At most two sets of streams are open at once, regardless of the run count.
_FAN_IN = 16
_BLOCK_BYTES = 64 * 1024
_MIB = 1024 * 1024
_SIDE = ("before", "after")


def _batches(rows, budget):
    """Charge the retained tuples, strings, row number and list/sort slots."""
    batch = []
    used = 0
    size = sys.getsizeof
    for row in rows:
        key, _, number, values = row
        cost = (size(row) + size(number) + size(key) + size(values) + 32
                + sum(map(size, key)) + sum(map(size, values)))
        if batch and used + cost > budget:
            yield batch
            batch = []
            used = 0
        batch.append(row)
        used += cost
    if batch:
        yield batch


class _Tape:
    """Sequential sorted runs in a private temporary file, with one key per file."""

    def __init__(self, stream, aes):
        self.stream = stream
        self.cipher = aes(aes.generate_key(bit_length=256))
        self.written = self.read = self.largest = 0

    def _write(self, data):
        # The block sequence authenticates the ordering, including run boundaries.
        nonce = self.written.to_bytes(12, "big")
        block = self.cipher.encrypt(nonce, data, None)
        self.stream.write(len(block).to_bytes(4, "big"))
        self.stream.write(block)
        self.written += 1
        self.largest = max(self.largest, len(block))

    def write_run(self, rows):
        for chunk in _batches(rows, _BLOCK_BYTES):
            self._write(json.dumps(chunk, ensure_ascii=False, separators=(",", ":")).encode())
        self._write(b"")  # Authenticated end of run, distinct from EOF.

    def read_run(self):
        while self.read < self.written:
            length = int.from_bytes(self.stream.read(4), "big")
            if not 16 <= length <= self.largest:
                raise TableError("invalid_temporary_data", side="storage")
            block = self.stream.read(length)
            if len(block) != length:
                raise TableError("invalid_temporary_data", side="storage")
            data = self.cipher.decrypt(self.read.to_bytes(12, "big"), block, None)
            self.read += 1
            if not data:
                return
            yield from json.loads(data)
        raise TableError("invalid_temporary_data", side="storage")


class _Pass:
    """Round-robin distribution makes the next pass a sequential read."""

    def __init__(self, stack, aes, directory):
        self.handles = stack.enter_context(ExitStack())
        self.aes = aes
        self.directory = directory
        self.tapes = []
        self.runs = 0

    def append(self, rows):
        slot = self.runs % _FAN_IN
        if slot == len(self.tapes):
            stream = self.handles.enter_context(tempfile.TemporaryFile(dir=self.directory))
            self.tapes.append(_Tape(stream, self.aes))
        self.tapes[slot].write_run(rows)
        self.runs += 1

    def merged_runs(self):
        for tape in self.tapes:
            tape.stream.seek(0)
        for start in range(0, self.runs, _FAN_IN):
            group = self.tapes[:self.runs - start]
            yield merge(*(tape.read_run() for tape in group))
        self.handles.close()


def _ordered(rows, budget, stack, aes, directory):
    current = _Pass(stack, aes, directory)
    for batch in _batches(rows, budget):
        # Key first, then side and original record number. Values never break ties.
        batch.sort()
        current.append(batch)
        del batch
    while current.runs > _FAN_IN:
        following = _Pass(stack, aes, directory)
        for run in current.merged_runs():
            following.append(run)
        current = following
    for run in current.merged_runs():
        yield from run


def _consume(rows, result):
    for key, group in groupby(rows, itemgetter(0)):
        _, side, number, values = next(group)
        other = next(group, None)
        if other is None:
            action = result.add if side else result.remove
            action(key, number)
            continue
        duplicate = other if side == other[1] else next(group, None)
        if duplicate is not None:
            raise TableError("duplicate_key", side=_SIDE[duplicate[1]], record=duplicate[2])
        if values != other[3]:
            result.change(key, number, other[2], values, other[3])
    if result.mode == "positions":
        result.additions.sort()
        result.removals.sort()


def compare_external(before, after, result, memory_mib, directory):
    """Never use a plaintext fallback, even if the optional extra is missing."""
    try:
        from cryptography.exceptions import InvalidTag, UnsupportedAlgorithm
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except (ImportError, OSError):
        raise TableError("encryption_unavailable", side="storage") from None

    rows = ((key, side, number, values) for side, source in enumerate((before, after))
            for number, (key, values) in enumerate(source, 1))
    try:
        with ExitStack() as stack:
            _consume(_ordered(rows, memory_mib * _MIB, stack, AESGCM, directory), result)
    except UnsupportedAlgorithm:
        raise TableError("encryption_unavailable", side="storage") from None
    except InvalidTag:
        raise TableError("invalid_temporary_data", side="storage") from None
    except (OSError, OverflowError):
        raise TableError("temporary_storage_error", side="storage") from None
