"""LRU (Least Recently Used) cache eviction policy.

Uses ChainingHashTable (O(1) lookup) + DoublyLinkedList (MRU after HEAD, LRU before TAIL).
On HIT, moves the accessed node to the front in O(1).
"""

from __future__ import annotations

import time
from typing import Any

from src.ds.doubly_linked_list import DLLNode, DoublyLinkedList
from src.ds.hash_table import ChainingHashTable
from src.policies.base import AccessEvent, Asset, CachePolicy


class LRUCache(CachePolicy):
    name = "LRU"

    def __init__(self, max_bytes: int) -> None:
        super().__init__(max_bytes)
        self._table = ChainingHashTable()
        self._order = DoublyLinkedList()

    def item_count(self) -> int:
        return len(self._table)

    def reset(self) -> None:
        self._table.clear()
        self._order.clear()
        self._reset_counters()

    def access(self, asset: Asset, check_invariants: bool = True) -> AccessEvent:
        t0 = time.perf_counter_ns()
        self.step_counter += 1
        self.total_requests += 1

        evicted_ids: list[str] = []
        evicted_bytes = 0
        bypassed = False
        hit = False
        cost = 0.0

        node: DLLNode | None = self._table.get(asset.asset_id)
        if node is not None:
            # HIT: move node to MRU position (immediately after HEAD) in O(1).
            hit = True
            self.hits += 1
            self._order.move_to_front(node)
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
                    victim = self._order.pop_back()
                    if victim is None:
                        break
                    self._table.remove(victim.key)
                    self.current_bytes -= victim.size_bytes
                    evicted_bytes += victim.size_bytes
                    evicted_ids.append(victim.key)
                    self.evictions += 1

                new_node = DLLNode(
                    key=asset.asset_id,
                    value=asset,
                    size_bytes=asset.size_bytes,
                    freq=1,
                )
                self._order.insert_front(new_node)
                self._table.put(asset.asset_id, new_node)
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
        """Ordered MRU (HEAD.next) -> LRU (TAIL.prev)."""
        return [
            {
                "asset_id": node.key,
                "name": node.value.name,
                "scene": node.value.scene,
                "size_bytes": node.size_bytes,
                "load_cost_ms": node.value.load_cost_ms,
                "color": node.value.color,
            }
            for node in self._order.to_list()
        ]

    def verify_invariants(self) -> tuple[bool, str]:
        if not (0 <= self.current_bytes <= self.max_bytes):
            return False, f"current_bytes={self.current_bytes} outside [0, {self.max_bytes}]"
        if not (0 <= self.peak_bytes <= self.max_bytes):
            return False, f"peak_bytes={self.peak_bytes} exceeds {self.max_bytes}"

        nodes = self._order.to_list()
        sum_bytes = sum(n.size_bytes for n in nodes)
        if sum_bytes != self.current_bytes:
            return False, f"Byte mismatch: current_bytes={self.current_bytes}, sum={sum_bytes}"

        if len(self._table) != len(self._order) or len(self._order) != len(nodes):
            return (
                False,
                f"Count mismatch: table={len(self._table)}, dll={len(self._order)}, walked={len(nodes)}",
            )
        for node in nodes:
            mapped = self._table.get(node.key)
            if mapped is not node:
                return False, f"Orphan or mismatched node for key={node.key}"

        if self.hits + self.misses != self.total_requests:
            return False, f"Accounting mismatch: {self.hits} + {self.misses} != {self.total_requests}"

        return True, ""
