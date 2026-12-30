"""Custom Hash Table using Separate Chaining and dynamic rehashing.

No built-in dict is used for entry storage; buckets are linked lists of _Entry nodes.
Aligned with Week 10 lecture (Hash Tables & Separate Chaining).
"""

from __future__ import annotations

from typing import Any, Iterator

_MISSING = object()


def _is_prime(n: int) -> bool:
    if n < 2:
        return False
    if n == 2:
        return True
    if n % 2 == 0:
        return False
    d = 3
    while d * d <= n:
        if n % d == 0:
            return False
        d += 2
    return True


def _next_prime(n: int) -> int:
    candidate = n if n % 2 == 1 else n + 1
    while not _is_prime(candidate):
        candidate += 2
    return candidate


def _hash_key(key: Any) -> int:
    """Deterministic hash function for str and int keys."""
    if isinstance(key, str):
        # Polynomial rolling hash (matches Week 10 concept).
        h = 0
        for ch in key:
            h = (h * 31 + ord(ch)) & 0xFFFFFFFF
        return h
    if isinstance(key, int) and not isinstance(key, bool):
        # Knuth multiplicative hash for integer keys (e.g. frequency buckets).
        return (key * 2654435761) & 0xFFFFFFFF
    return hash(key) & 0x7FFFFFFF


class _Entry:
    __slots__ = ("key", "value", "hash_val", "next_entry")

    def __init__(
        self,
        key: Any,
        value: Any,
        hash_val: int,
        next_entry: _Entry | None = None,
    ) -> None:
        self.key = key
        self.value = value
        self.hash_val = hash_val
        self.next_entry = next_entry


class ChainingHashTable:
    """Hash table with Separate Chaining and automatic prime-size rehashing."""

    def __init__(self, initial_capacity: int = 17, max_load_factor: float = 0.75) -> None:
        if initial_capacity < 3:
            initial_capacity = 3
        self._capacity: int = _next_prime(initial_capacity)
        self._max_load_factor: float = max_load_factor
        self._resize_threshold: int = int(self._capacity * self._max_load_factor)
        self._buckets: list[_Entry | None] = [None] * self._capacity
        self._size: int = 0
        self._rehash_count: int = 0

    @property
    def capacity(self) -> int:
        return self._capacity

    @property
    def load_factor(self) -> float:
        return self._size / self._capacity if self._capacity else 0.0

    @property
    def rehash_count(self) -> int:
        return self._rehash_count

    def _bucket_index(self, key: Any) -> int:
        return _hash_key(key) % self._capacity

    def _rehash(self, new_capacity: int) -> None:
        old_buckets = self._buckets
        self._capacity = new_capacity
        self._resize_threshold = int(new_capacity * self._max_load_factor)
        self._buckets = [None] * new_capacity
        self._rehash_count += 1
        for head in old_buckets:
            entry = head
            while entry is not None:
                nxt = entry.next_entry
                idx = entry.hash_val % new_capacity
                entry.next_entry = self._buckets[idx]
                self._buckets[idx] = entry
                entry = nxt

    def get(self, key: Any, default: Any = None) -> Any:
        h = _hash_key(key)
        idx = h % self._capacity
        entry = self._buckets[idx]
        while entry is not None:
            if entry.hash_val == h and entry.key == key:
                return entry.value
            entry = entry.next_entry
        return default

    def put(self, key: Any, value: Any) -> None:
        h = _hash_key(key)
        idx = h % self._capacity
        entry = self._buckets[idx]
        while entry is not None:
            if entry.hash_val == h and entry.key == key:
                entry.value = value
                return
            entry = entry.next_entry

        self._buckets[idx] = _Entry(key, value, h, self._buckets[idx])
        self._size += 1
        if self._size > self._resize_threshold:
            self._rehash(_next_prime(self._capacity * 2 + 1))

    def remove(self, key: Any) -> Any:
        h = _hash_key(key)
        idx = h % self._capacity
        prev: _Entry | None = None
        entry = self._buckets[idx]
        while entry is not None:
            if entry.hash_val == h and entry.key == key:
                if prev is None:
                    self._buckets[idx] = entry.next_entry
                else:
                    prev.next_entry = entry.next_entry
                self._size -= 1
                return entry.value
            prev = entry
            entry = entry.next_entry
        raise KeyError(key)

    def contains(self, key: Any) -> bool:
        return self.get(key, _MISSING) is not _MISSING

    def __contains__(self, key: Any) -> bool:
        return self.contains(key)

    def __len__(self) -> int:
        return self._size

    def clear(self) -> None:
        self._buckets = [None] * self._capacity
        self._size = 0

    def items(self) -> Iterator[tuple[Any, Any]]:
        for head in self._buckets:
            entry = head
            while entry is not None:
                yield (entry.key, entry.value)
                entry = entry.next_entry

    def keys(self) -> Iterator[Any]:
        for key, _ in self.items():
            yield key

    def values(self) -> Iterator[Any]:
        for _, value in self.items():
            yield value
