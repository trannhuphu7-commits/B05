"""LFU (Least Frequently Used) cache eviction policy in strict O(1) time.

Uses the Shah-Mitra-Matani architecture:
- 1 ChainingHashTable (key -> DLLNode)
- 1 Doubly Linked List of non-empty _FreqBucket nodes sorted by strictly increasing freq
- Each _FreqBucket holds a DoublyLinkedList of DLLNode items ordered MRU -> LRU for tie-breaking

Supports strict O(1) HIT promotion (including zero-allocation in-place bucket rename),
strict O(1) minimum-frequency eviction with zero gap scanning, and sorted snapshots without sorted().
"""

from __future__ import annotations

import time
from typing import Any

from src.ds.doubly_linked_list import DLLNode, DoublyLinkedList
from src.ds.hash_table import ChainingHashTable
from src.policies.base import AccessEvent, Asset, CachePolicy


class _FreqBucket:
    __slots__ = ("freq", "items", "prev_bucket", "next_bucket")

    def __init__(self, freq: int) -> None:
        self.freq = freq
        self.items = DoublyLinkedList()
        self.prev_bucket: _FreqBucket | None = None
        self.next_bucket: _FreqBucket | None = None


class LFUCache(CachePolicy):
    name = "LFU"

    def __init__(self, max_bytes: int) -> None:
        super().__init__(max_bytes)
        self._key_table = ChainingHashTable()
        self._bucket_head = _FreqBucket(0)
        self._bucket_tail = _FreqBucket(-1)
        self._bucket_head.next_bucket = self._bucket_tail
        self._bucket_tail.prev_bucket = self._bucket_head

    def item_count(self) -> int:
        return len(self._key_table)

    def reset(self) -> None:
        self._key_table.clear()
        self._bucket_head.next_bucket = self._bucket_tail
        self._bucket_tail.prev_bucket = self._bucket_head
        self._reset_counters()

    def _insert_bucket_after(self, prev_b: _FreqBucket, new_b: _FreqBucket) -> None:
        next_b = prev_b.next_bucket
        new_b.prev_bucket = prev_b
        new_b.next_bucket = next_b
        prev_b.next_bucket = new_b
        if next_b is not None:
            next_b.prev_bucket = new_b

    def _remove_bucket(self, bucket: _FreqBucket) -> None:
        if bucket is self._bucket_head or bucket is self._bucket_tail:
            raise ValueError("Cannot remove sentinel frequency bucket.")
        prev_b = bucket.prev_bucket
        next_b = bucket.next_bucket
        if prev_b is not None:
            prev_b.next_bucket = next_b
        if next_b is not None:
            next_b.prev_bucket = prev_b
        bucket.prev_bucket = None
        bucket.next_bucket = None

    def access(self, asset: Asset, check_invariants: bool = True) -> AccessEvent:
        t0 = time.perf_counter_ns()
        self.step_counter += 1
        self.total_requests += 1

        evicted_ids: list[str] = []
        evicted_bytes = 0
        bypassed = False
        hit = False
        cost = 0.0

        node: DLLNode | None = self._key_table.get(asset.asset_id)
        if node is not None:
            # HIT: promote node from old_bucket (freq = f) to bucket (freq = f + 1) in strict O(1).
            hit = True
            self.hits += 1
            old_bucket: _FreqBucket = node.bucket
            new_freq = node.freq + 1
            next_b = old_bucket.next_bucket

            if len(old_bucket.items) == 1 and (next_b is self._bucket_tail or next_b.freq != new_freq):
                # Zero-allocation optimization: rename sole bucket in place.
                old_bucket.freq = new_freq
                node.freq = new_freq
            else:
                if next_b is not self._bucket_tail and next_b.freq == new_freq:
                    target_bucket = next_b
                else:
                    target_bucket = _FreqBucket(new_freq)
                    self._insert_bucket_after(old_bucket, target_bucket)

                old_bucket.items.remove_node(node)
                if old_bucket.items.is_empty():
                    self._remove_bucket(old_bucket)

                node.freq = new_freq
                node.bucket = target_bucket
                target_bucket.items.insert_front(node)
        else:
            # MISS: load from slow storage.
            self.misses += 1
            cost = asset.load_cost_ms
            self.total_load_cost_ms += cost

            if asset.size_bytes > self.max_bytes:
                # Cache Bypass: never evict existing assets for an oversized item.
                bypassed = True
                self.bypasses += 1
            else:
                while self.current_bytes + asset.size_bytes > self.max_bytes:
                    min_bucket = self._bucket_head.next_bucket
                    if min_bucket is None or min_bucket is self._bucket_tail:
                        break
                    victim = min_bucket.items.pop_back()
                    if victim is None:
                        self._remove_bucket(min_bucket)
                        continue
                    victim.bucket = None
                    if min_bucket.items.is_empty():
                        self._remove_bucket(min_bucket)

                    self._key_table.remove(victim.key)
                    self.current_bytes -= victim.size_bytes
                    evicted_bytes += victim.size_bytes
                    evicted_ids.append(victim.key)
                    self.evictions += 1

                first_b = self._bucket_head.next_bucket
                if first_b is not self._bucket_tail and first_b.freq == 1:
                    bucket1 = first_b
                else:
                    bucket1 = _FreqBucket(1)
                    self._insert_bucket_after(self._bucket_head, bucket1)

                new_node = DLLNode(
                    key=asset.asset_id,
                    value=asset,
                    size_bytes=asset.size_bytes,
                    freq=1,
                    bucket=bucket1,
                )
                bucket1.items.insert_front(new_node)
                self._key_table.put(asset.asset_id, new_node)
                self.current_bytes += asset.size_bytes
                if self.current_bytes > self.peak_bytes:
                    self.peak_bytes = self.current_bytes

        latency_ns = time.perf_counter_ns() - t0
        ok, err = self.verify_invariants() if check_invariants else (True, "")

        return AccessEvent(
            step=self.step_counter,
            policy=self.name,
            asset_id=asset.asset_id,
            asset_name=asset.name,
            scene=asset.scene,
            size_bytes=asset.size_bytes,
            hit=hit,
            bypassed=bypassed,
            load_cost_ms=cost,
            evicted_ids=evicted_ids,
            evicted_bytes=evicted_bytes,
            current_bytes=self.current_bytes,
            max_bytes=self.max_bytes,
            latency_ns=latency_ns,
            invariants_ok=ok,
            invariant_error=err,
        )

    def snapshot(self) -> list[dict[str, Any]]:
        """Ordered highest freq -> lowest freq, MRU -> LRU inside each bucket (no sorting)."""
        items: list[dict[str, Any]] = []
        bucket = self._bucket_tail.prev_bucket
        while bucket is not None and bucket is not self._bucket_head:
            for node in bucket.items.to_list():
                items.append(
                    {
                        "asset_id": node.key,
                        "name": node.value.name,
                        "scene": node.value.scene,
                        "size_bytes": node.size_bytes,
                        "load_cost_ms": node.value.load_cost_ms,
                        "color": node.value.color,
                        "freq": node.freq,
                    }
                )
            bucket = bucket.prev_bucket
        return items

    def verify_invariants(self) -> tuple[bool, str]:
        if not (0 <= self.current_bytes <= self.max_bytes):
            return False, f"current_bytes={self.current_bytes} outside [0, {self.max_bytes}]"
        if not (0 <= self.peak_bytes <= self.max_bytes):
            return False, f"peak_bytes={self.peak_bytes} exceeds {self.max_bytes}"
        if self._bucket_head.prev_bucket is not None or self._bucket_tail.next_bucket is not None:
            return False, "Sentinel bucket outer pointers corrupted."

        total_nodes = 0
        sum_bytes = 0
        prev_b = self._bucket_head
        prev_freq = 0
        bucket = self._bucket_head.next_bucket

        while bucket is not self._bucket_tail:
            if bucket is None:
                return False, "Bucket list terminated unexpectedly before tail sentinel."
            if bucket.prev_bucket is not prev_b:
                return False, f"Broken prev_bucket link at freq={bucket.freq}"
            if bucket.freq <= prev_freq:
                return False, f"Bucket frequencies not strictly increasing: {prev_freq} -> {bucket.freq}"
            if bucket.items.is_empty():
                return False, f"Empty bucket left behind at freq={bucket.freq}"

            walked = bucket.items.to_list()
            if len(walked) != len(bucket.items):
                return False, f"Bucket size mismatch at freq={bucket.freq}"
            for node in walked:
                if node.freq != bucket.freq:
                    return False, f"Node {node.key} has freq={node.freq} inside bucket {bucket.freq}"
                if node.bucket is not bucket:
                    return False, f"Node {node.key} has mismatched bucket pointer"
                mapped = self._key_table.get(node.key)
                if mapped is not node:
                    return False, f"Orphan or mismatched node for key={node.key}"
                total_nodes += 1
                sum_bytes += node.size_bytes

            prev_freq = bucket.freq
            prev_b = bucket
            bucket = bucket.next_bucket

        if self._bucket_tail.prev_bucket is not prev_b:
            return False, "Broken tail sentinel prev_bucket link."
        if total_nodes != len(self._key_table):
            return False, f"Count mismatch: key_table={len(self._key_table)}, buckets={total_nodes}"
        if sum_bytes != self.current_bytes:
            return False, f"Byte mismatch: current_bytes={self.current_bytes}, sum={sum_bytes}"
        if self.hits + self.misses != self.total_requests:
            return False, f"Accounting mismatch: {self.hits} + {self.misses} != {self.total_requests}"

        return True, ""
