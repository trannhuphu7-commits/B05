"""Comparison runner that executes LRU and LFU on the identical request trace."""

from __future__ import annotations

import math
from typing import Any

from src.policies.base import Asset, CachePolicy
from src.policies.lfu_cache import LFUCache
from src.policies.lru_cache import LRUCache

POLICY_NAMES: tuple[str, ...] = ("LRU", "LFU")


def create_policy(name: str, max_bytes: int) -> CachePolicy:
    key = name.strip().upper()
    if key == "LRU":
        return LRUCache(max_bytes)
    if key == "LFU":
        return LFUCache(max_bytes)
    raise ValueError(f"Unsupported policy: {name!r}. Choose from {POLICY_NAMES}.")


def compute_p95_us(latencies_ns: list[int]) -> float:
    """Compute nearest-rank p95 latency in microseconds."""
    if not latencies_ns:
        return 0.0
    ordered = sorted(latencies_ns)
    idx = math.ceil(0.95 * len(ordered)) - 1
    idx = max(0, min(idx, len(ordered) - 1))
    return ordered[idx] / 1000.0


def run_comparison(
    policy_names: list[str],
    trace: list[Asset],
    max_bytes: int,
    record_events: bool = True,
    verify_every_step: bool = True,
    verify_interval: int = 1000,
) -> dict[str, Any]:
    """Run policies on the exact same trace and collect exact 5 B05 metrics."""
    results: dict[str, Any] = {}
    total_steps = len(trace)

    for raw_name in policy_names:
        policy = create_policy(raw_name, max_bytes)
        latencies_ns: list[int] = []
        events: list[dict[str, Any]] = []
        all_ok = True
        first_error = ""

        for idx, asset in enumerate(trace, start=1):
            should_verify = verify_every_step or (idx % verify_interval == 0) or (idx == total_steps)
            event = policy.access(asset, check_invariants=should_verify)
            latencies_ns.append(event.latency_ns)
            if not event.invariants_ok and all_ok:
                all_ok = False
                first_error = event.invariant_error

            if record_events:
                payload = event.to_dict()
                payload["snapshot"] = policy.snapshot()
                payload["stats"] = policy.stats(compute_p95_us(latencies_ns))
                events.append(payload)

        p95_us = compute_p95_us(latencies_ns)
        summary = policy.stats(p95_us)
        summary["invariants_ok"] = all_ok
        summary["invariant_error"] = first_error

        results[policy.name] = {
            "stats": summary,
            "final_snapshot": policy.snapshot(),
            "events": events if record_events else [],
        }

    return {
        "max_bytes": max_bytes,
        "steps": total_steps,
        "policies": results,
    }
