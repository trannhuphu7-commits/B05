"""Automated unit tests for B05 data structures, eviction policies, edge cases, and invariants."""

from __future__ import annotations

import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.ds.doubly_linked_list import DLLNode, DoublyLinkedList
from src.ds.hash_table import ChainingHashTable
from src.policies.base import Asset
from src.policies.lfu_cache import LFUCache
from src.policies.lru_cache import LRUCache
from src.sim.runner import run_comparison
from src.sim.workloads import DEFAULT_CAP_BYTES, MB, generate_catalog, generate_trace


class TestChainingHashTable(unittest.TestCase):
    def test_put_get_update_remove_and_rehash(self) -> None:
        ht = ChainingHashTable(initial_capacity=5, max_load_factor=0.75)
        initial_cap = ht.capacity
        for i in range(40):
            ht.put(f"key_{i}", i * 10)
        self.assertEqual(len(ht), 40)
        self.assertGreater(ht.capacity, initial_cap)
        self.assertGreater(ht.rehash_count, 0)

        # Update existing key without growing size.
        ht.put("key_7", 999)
        self.assertEqual(ht.get("key_7"), 999)
        self.assertEqual(len(ht), 40)
        self.assertTrue(ht.contains("key_7"))

        # Remove keys including collisions.
        for i in range(0, 40, 2):
            removed = ht.remove(f"key_{i}")
            self.assertEqual(removed, i * 10)
        self.assertEqual(len(ht), 20)
        self.assertIsNone(ht.get("key_0"))
        with self.assertRaises(KeyError):
            ht.remove("does_not_exist")

    def test_none_value_contains(self) -> None:
        ht = ChainingHashTable()
        ht.put("empty", None)
        self.assertTrue(ht.contains("empty"))
        self.assertIn("empty", ht)
        self.assertIsNone(ht.get("empty"))

    def test_integer_keys_and_clear(self) -> None:
        ht = ChainingHashTable()
        for f in range(1, 25):
            ht.put(f, f"bucket_{f}")
        self.assertEqual(ht.get(12), "bucket_12")
        ht.clear()
        self.assertEqual(len(ht), 0)
        self.assertIsNone(ht.get(12))

    def test_rehash_preserves_cached_hashes(self) -> None:
        ht = ChainingHashTable(initial_capacity=3, max_load_factor=0.75)
        for i in range(120):
            ht.put(f"asset_{i}", i * 3)
            ht.put(i, f"freq_{i}")
        self.assertGreaterEqual(ht.rehash_count, 5)
        self.assertEqual(len(ht), 240)
        for i in range(120):
            self.assertEqual(ht.get(f"asset_{i}"), i * 3)
            self.assertEqual(ht.get(i), f"freq_{i}")
        for i in range(0, 120, 3):
            self.assertEqual(ht.remove(f"asset_{i}"), i * 3)
            self.assertEqual(ht.remove(i), f"freq_{i}")
        self.assertEqual(len(ht), 160)
        for i in range(120):
            if i % 3 == 0:
                self.assertFalse(ht.contains(f"asset_{i}"))
                self.assertFalse(ht.contains(i))
            else:
                self.assertEqual(ht.get(f"asset_{i}"), i * 3)
                self.assertEqual(ht.get(i), f"freq_{i}")


class TestDoublyLinkedList(unittest.TestCase):
    def test_operations(self) -> None:
        dll = DoublyLinkedList()
        self.assertTrue(dll.is_empty())
        self.assertIsNone(dll.pop_back())

        a = DLLNode("A", "a", 1)
        b = DLLNode("B", "b", 1)
        c = DLLNode("C", "c", 1)
        dll.insert_front(a)
        dll.insert_front(b)
        dll.insert_front(c)
        self.assertEqual([n.key for n in dll.to_list()], ["C", "B", "A"])

        dll.move_to_front(a)
        self.assertEqual([n.key for n in dll.to_list()], ["A", "C", "B"])

        popped = dll.pop_back()
        self.assertIs(popped, b)
        self.assertEqual([n.key for n in dll.to_list()], ["A", "C"])

        dll.remove_node(a)
        self.assertEqual([n.key for n in dll.to_list()], ["C"])
        self.assertEqual(len(dll), 1)


class TestPoliciesTextbookTraces(unittest.TestCase):
    @staticmethod
    def _unit_assets() -> dict[str, Asset]:
        return {
            key: Asset(key, f"Asset {key}", "Test", 1, 10.0)
            for key in ("A", "B", "C", "D")
        }

    def test_mini_fig20_lru_vs_lfu(self) -> None:
        """PDF Figure 20 (p.49): A->B->B->B->C->A->D with cap=3.
        When D arrives: LRU evicts B, LFU evicts C.
        """
        assets = self._unit_assets()
        trace = [assets[k] for k in ["A", "B", "B", "B", "C", "A", "D"]]
        res = run_comparison(["LRU", "LFU"], trace, max_bytes=3, record_events=True)

        self.assertEqual(res["policies"]["LRU"]["events"][-1]["evicted_ids"], ["B"])
        self.assertEqual(res["policies"]["LFU"]["events"][-1]["evicted_ids"], ["C"])

        for name in ("LRU", "LFU"):
            st = res["policies"][name]["stats"]
            self.assertTrue(st["invariants_ok"])
            self.assertEqual(st["peak_bytes"], 3)

    def test_mini_page50_sequence(self) -> None:
        """PDF p.50: A,B,C,A,D,B with cap=3.
        Step 5 (D): LRU & LFU evict B.
        Step 6 (B): LRU & LFU miss B (and evict C).
        """
        assets = self._unit_assets()
        trace = [assets[k] for k in ["A", "B", "C", "A", "D", "B"]]
        res = run_comparison(["LRU", "LFU"], trace, max_bytes=3, record_events=True)

        lru_ev = res["policies"]["LRU"]["events"]
        lfu_ev = res["policies"]["LFU"]["events"]

        self.assertEqual(lru_ev[4]["evicted_ids"], ["B"])
        self.assertFalse(lru_ev[5]["hit"])
        self.assertEqual(lru_ev[5]["evicted_ids"], ["C"])

        self.assertEqual(lfu_ev[4]["evicted_ids"], ["B"])
        self.assertFalse(lfu_ev[5]["hit"])
        self.assertEqual(lfu_ev[5]["evicted_ids"], ["C"])

    def test_variable_size_multi_eviction_16mb(self) -> None:
        """[C:4MB, B:6MB, A:5MB] (15MB) + D:8MB -> evicts A, then B -> [D:8MB, C:4MB] (12MB)."""
        a = Asset("A", "A", "Test", 5 * MB, 50.0)
        b = Asset("B", "B", "Test", 6 * MB, 60.0)
        c = Asset("C", "C", "Test", 4 * MB, 40.0)
        d = Asset("D", "D", "Test", 8 * MB, 80.0)

        lru = LRUCache(16 * MB)
        for asset in (a, b, c):
            ev = lru.access(asset)
            self.assertTrue(ev.invariants_ok)
        self.assertEqual(lru.current_bytes, 15 * MB)

        ev_d = lru.access(d)
        self.assertFalse(ev_d.hit)
        self.assertEqual(ev_d.evicted_ids, ["A", "B"])
        self.assertEqual(lru.current_bytes, 12 * MB)
        self.assertEqual([item["asset_id"] for item in lru.snapshot()], ["D", "C"])
        self.assertTrue(ev_d.invariants_ok)


class TestEdgeCasesAndInvariants(unittest.TestCase):
    def test_three_edge_cases_all_policies(self) -> None:
        small = Asset("S", "Small", "Test", 4 * MB, 15.0)
        exact = Asset("E", "Exact16", "Test", 16 * MB, 120.0)
        huge = Asset("H", "Huge20", "Test", 20 * MB, 200.0)

        for cls in (LRUCache, LFUCache):
            cache = cls(16 * MB)

            # Edge case 3: repeated same key -> 1 miss, 2 hits, no duplicates.
            ev1 = cache.access(small)
            ev2 = cache.access(small)
            ev3 = cache.access(small)
            self.assertFalse(ev1.hit)
            self.assertTrue(ev2.hit)
            self.assertTrue(ev3.hit)
            self.assertEqual(cache.item_count(), 1)
            self.assertTrue(ev3.invariants_ok)

            # Edge case 1: asset > 16 MB -> bypass without evicting S.
            ev_huge = cache.access(huge)
            self.assertFalse(ev_huge.hit)
            self.assertTrue(ev_huge.bypassed)
            self.assertEqual(ev_huge.evicted_ids, [])
            self.assertEqual(cache.item_count(), 1)
            self.assertEqual(cache.current_bytes, 4 * MB)
            self.assertTrue(ev_huge.invariants_ok)

            # Edge case 2: asset == 16 MB -> evicts S and stores E cleanly.
            ev_exact = cache.access(exact)
            self.assertFalse(ev_exact.hit)
            self.assertFalse(ev_exact.bypassed)
            self.assertEqual(ev_exact.evicted_ids, ["S"])
            self.assertEqual(cache.current_bytes, 16 * MB)
            self.assertEqual(cache.item_count(), 1)
            self.assertTrue(ev_exact.invariants_ok)

    def test_lfu_large_freq_gap_multi_eviction_and_inplace_promotion(self) -> None:
        """A promoted 500 times (in-place bucket rename) alongside B (freq=1),
        then large C forces sequential eviction of B then A with zero gap scan.
        """
        a = Asset("A", "HotA", "Test", 6 * MB, 60.0)
        b = Asset("B", "ColdB", "Test", 6 * MB, 60.0)
        c = Asset("C", "BigC", "Test", 14 * MB, 140.0)

        lfu = LFUCache(16 * MB)
        ev = lfu.access(a)
        self.assertTrue(ev.invariants_ok)
        for _ in range(499):
            ev = lfu.access(a)
            self.assertTrue(ev.hit)
            self.assertTrue(ev.invariants_ok, msg=ev.invariant_error)

        # Sole bucket for A must have been promoted in place to freq=500.
        snap_before = lfu.snapshot()
        self.assertEqual(snap_before[0]["asset_id"], "A")
        self.assertEqual(snap_before[0]["freq"], 500)

        ev_b = lfu.access(b)
        self.assertFalse(ev_b.hit)
        self.assertTrue(ev_b.invariants_ok, msg=ev_b.invariant_error)
        self.assertEqual(lfu.current_bytes, 12 * MB)

        # C (14 MB) requires evicting B (freq=1) and then A (freq=500).
        ev_c = lfu.access(c)
        self.assertFalse(ev_c.hit)
        self.assertEqual(ev_c.evicted_ids, ["B", "A"])
        self.assertEqual(lfu.current_bytes, 14 * MB)
        self.assertEqual([x["asset_id"] for x in lfu.snapshot()], ["C"])
        self.assertTrue(ev_c.invariants_ok, msg=ev_c.invariant_error)

    def test_500_step_variable_size_fuzz_invariants(self) -> None:
        rng = random.Random(12345)
        catalog = generate_catalog(seed=42, count=200)
        # Include an oversized asset and a zero-size asset in the fuzz pool.
        catalog_with_edges = list(catalog) + [
            Asset("OVR", "Oversized", "Test", 19 * MB, 200.0),
            Asset("ZERO", "ZeroByte", "Test", 0, 5.0),
        ]
        trace = [rng.choice(catalog_with_edges) for _ in range(500)]
        res = run_comparison(
            ["LRU", "LFU"],
            trace,
            max_bytes=DEFAULT_CAP_BYTES,
            record_events=False,
            verify_every_step=True,
        )
        for name in ("LRU", "LFU"):
            st = res["policies"][name]["stats"]
            self.assertTrue(st["invariants_ok"], msg=st["invariant_error"])
            self.assertLessEqual(st["peak_bytes"], DEFAULT_CAP_BYTES)
            self.assertEqual(st["hits"] + st["misses"], 500)


class TestWorkloadDifferentiation(unittest.TestCase):
    def test_lfu_beats_lru_on_high_locality(self) -> None:
        catalog = generate_catalog(seed=42, count=200)
        trace = generate_trace("high_locality", catalog, steps=3000, seed=42, cap_bytes=DEFAULT_CAP_BYTES)
        res = run_comparison(["LRU", "LFU"], trace, max_bytes=DEFAULT_CAP_BYTES, record_events=False, verify_every_step=False)
        lfu_hr = res["policies"]["LFU"]["stats"]["hit_rate"]
        lru_hr = res["policies"]["LRU"]["stats"]["hit_rate"]
        self.assertGreater(lfu_hr, lru_hr, msg=f"Expected LFU ({lfu_hr}%) > LRU ({lru_hr}%)")

    def test_lru_beats_lfu_on_scene_switch(self) -> None:
        catalog = generate_catalog(seed=42, count=200)
        trace = generate_trace("scene_switch", catalog, steps=3000, seed=42, cap_bytes=DEFAULT_CAP_BYTES)
        res = run_comparison(["LRU", "LFU"], trace, max_bytes=DEFAULT_CAP_BYTES, record_events=False, verify_every_step=False)
        lru_hr = res["policies"]["LRU"]["stats"]["hit_rate"]
        lfu_hr = res["policies"]["LFU"]["stats"]["hit_rate"]
        self.assertGreater(lru_hr, lfu_hr, msg=f"Expected LRU ({lru_hr}%) > LFU ({lfu_hr}%)")


if __name__ == "__main__":
    unittest.main()
