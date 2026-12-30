"""Shared data models and abstract base class for B05 cache eviction policies."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Asset:
    asset_id: str
    name: str
    scene: str
    size_bytes: int
    load_cost_ms: float
    color: str = "#4f8ef7"

    def to_dict(self) -> dict[str, Any]:
        return {
            "asset_id": self.asset_id,
            "name": self.name,
            "scene": self.scene,
            "size_bytes": self.size_bytes,
            "load_cost_ms": self.load_cost_ms,
            "color": self.color,
        }


@dataclass
class AccessEvent:
    step: int
    policy: str
    asset_id: str
    asset_name: str
    scene: str
    size_bytes: int
    hit: bool
    bypassed: bool
    load_cost_ms: float
    evicted_ids: list[str] = field(default_factory=list)
    evicted_bytes: int = 0
    current_bytes: int = 0
    max_bytes: int = 0
    latency_ns: int = 0
    invariants_ok: bool = True
    invariant_error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "step": self.step,
            "policy": self.policy,
            "asset_id": self.asset_id,
            "asset_name": self.asset_name,
            "scene": self.scene,
            "size_bytes": self.size_bytes,
            "hit": self.hit,
            "bypassed": self.bypassed,
            "load_cost_ms": self.load_cost_ms,
            "evicted_ids": self.evicted_ids,
            "evicted_bytes": self.evicted_bytes,
            "current_bytes": self.current_bytes,
            "max_bytes": self.max_bytes,
            "latency_ns": self.latency_ns,
            "invariants_ok": self.invariants_ok,
            "invariant_error": self.invariant_error,
        }


class CachePolicy(ABC):
    """Unified interface implemented by LRU and LFU caches."""

    name: str = "BASE"

    def __init__(self, max_bytes: int) -> None:
        if max_bytes < 0:
            raise ValueError("max_bytes must be non-negative.")
        self.max_bytes: int = max_bytes
        self.current_bytes: int = 0
        self.peak_bytes: int = 0
        self.hits: int = 0
        self.misses: int = 0
        self.bypasses: int = 0
        self.evictions: int = 0
        self.total_load_cost_ms: float = 0.0
        self.total_requests: int = 0
        self.step_counter: int = 0

    def _reset_counters(self) -> None:
        self.current_bytes = 0
        self.peak_bytes = 0
        self.hits = 0
        self.misses = 0
        self.bypasses = 0
        self.evictions = 0
        self.total_load_cost_ms = 0.0
        self.total_requests = 0
        self.step_counter = 0

    def stats(self, p95_latency_us: float = 0.0) -> dict[str, Any]:
        hit_rate = (self.hits / self.total_requests * 100.0) if self.total_requests else 0.0
        return {
            "policy": self.name,
            "hit_rate": round(hit_rate, 2),
            "total_load_cost_ms": round(self.total_load_cost_ms, 2),
            "evictions": self.evictions,
            "peak_bytes": self.peak_bytes,
            "p95_latency_us": round(p95_latency_us, 3),
            "current_bytes": self.current_bytes,
            "max_bytes": self.max_bytes,
            "hits": self.hits,
            "misses": self.misses,
            "bypasses": self.bypasses,
            "total_requests": self.total_requests,
            "item_count": self.item_count(),
        }

    @abstractmethod
    def item_count(self) -> int:
        raise NotImplementedError

    @abstractmethod
    def access(self, asset: Asset, check_invariants: bool = True) -> AccessEvent:
        raise NotImplementedError

    @abstractmethod
    def reset(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def snapshot(self) -> list[dict[str, Any]]:
        raise NotImplementedError

    @abstractmethod
    def verify_invariants(self) -> tuple[bool, str]:
        raise NotImplementedError
