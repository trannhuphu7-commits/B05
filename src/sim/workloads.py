"""Deterministic asset catalog (200 assets, 4 scenes) and workload trace generators."""

from __future__ import annotations

import random

from src.policies.base import Asset

KB = 1024
MB = 1024 * 1024
DEFAULT_CAP_BYTES = 16 * MB

SCENE_CONFIG: list[tuple[str, str, str]] = [
    ("Forest", "F", "#2f855a"),
    ("Desert", "D", "#c07a24"),
    ("City", "C", "#3b6ea5"),
    ("Dungeon", "G", "#7a4ca3"),
]

WORKLOAD_LABELS: dict[str, str] = {
    "high_locality": "Mục yêu thích lặp lại (High Locality)",
    "scene_switch": "Chuyển cảnh đột ngột (Scene Switch)",
    "sequential": "Cuộn tuần tự (Sequential Scan)",
    "random": "Ngẫu nhiên (Random)",
    "bursty": "Bùng phát (Bursty)",
}


def generate_catalog(seed: int = 42, count: int = 200) -> list[Asset]:
    """Generate 200 deterministic game/image assets across 4 scenes (128 KB - 3 MB)."""
    rng = random.Random(seed)
    assets: list[Asset] = []
    size_choices_kb = [128, 256, 384, 512, 768, 1024, 1280, 1536, 2048, 2560, 3072]
    size_weights = [6, 8, 8, 12, 12, 16, 12, 10, 8, 5, 3]

    per_scene = count // len(SCENE_CONFIG)
    for scene_idx, (scene_name, prefix, color) in enumerate(SCENE_CONFIG):
        n_items = per_scene if scene_idx < len(SCENE_CONFIG) - 1 else count - len(assets)
        for i in range(1, n_items + 1):
            size_kb = rng.choices(size_choices_kb, weights=size_weights, k=1)[0]
            size_bytes = size_kb * KB
            size_mb = size_kb / 1024.0
            # Realistic slow-storage load cost correlated with size plus minor variance.
            load_cost_ms = round(16.0 + size_mb * 48.0 + rng.uniform(-4.0, 12.0), 1)
            asset_id = f"{prefix}{i:02d}"
            assets.append(
                Asset(
                    asset_id=asset_id,
                    name=f"{scene_name}_{i:02d}",
                    scene=scene_name,
                    size_bytes=size_bytes,
                    load_cost_ms=max(8.0, load_cost_ms),
                    color=color,
                )
            )
    return assets


def _select_working_set(
    candidates: list[Asset],
    target_bytes: int,
    max_items: int | None = None,
) -> list[Asset]:
    """Pick a deterministic subset fitting cleanly under target_bytes."""
    selected: list[Asset] = []
    total = 0
    for asset in candidates:
        if max_items is not None and len(selected) >= max_items:
            break
        if total + asset.size_bytes <= target_bytes:
            selected.append(asset)
            total += asset.size_bytes
    return selected if selected else candidates[:1]


def generate_trace(
    workload_name: str,
    catalog: list[Asset],
    steps: int = 10000,
    seed: int = 42,
    cap_bytes: int = DEFAULT_CAP_BYTES,
) -> list[Asset]:
    """Generate a deterministic request trace for the specified B05 workload."""
    if steps <= 0 or not catalog:
        return []

    rng = random.Random(seed)
    n = len(catalog)

    if workload_name == "sequential":
        return [catalog[i % n] for i in range(steps)]

    if workload_name == "random":
        return [catalog[rng.randrange(n)] for _ in range(steps)]

    if workload_name == "high_locality":
        # Favorite working set fills ~86% of the cache budget (~13.8 MB on 16 MB cap).
        # Cold 1-off scans occasionally arrive in pairs, knocking favorites out of LRU
        # while LFU keeps high-frequency favorites pinned safely in cache.
        target = max(1, int(cap_bytes * 0.86))
        ordered = list(catalog)
        rng.shuffle(ordered)
        favorites = _select_working_set(ordered, target)
        fav_ids = {a.asset_id for a in favorites}
        cold_pool = [a for a in catalog if a.asset_id not in fav_ids]
        if not cold_pool:
            cold_pool = list(catalog)

        # Mildly skewed weights inside favorites so repeated hits grow quickly.
        fav_weights = [1.0 / (idx + 1) ** 0.55 for idx in range(len(favorites))]
        trace: list[Asset] = []
        i = 0
        while i < steps:
            if rng.random() < 0.78:
                trace.append(rng.choices(favorites, weights=fav_weights, k=1)[0])
                i += 1
            else:
                # Short cold scan (1-3 items) simulates user briefly scrolling past new images.
                scan_len = min(rng.randint(1, 3), steps - i)
                for _ in range(scan_len):
                    trace.append(cold_pool[rng.randrange(len(cold_pool))])
                i += scan_len
        return trace

    if workload_name == "scene_switch":
        # Three sudden scene transitions (Forest -> Desert -> City).
        # Phase 1 builds high frequencies in LFU; phases 2 & 3 expose Cache Pollution
        # while LRU quickly adapts to each new scene.
        scene_groups: dict[str, list[Asset]] = {}
        for asset in catalog:
            scene_groups.setdefault(asset.scene, []).append(asset)
        scene_names = ["Forest", "Desert", "City"]
        available = [s for s in scene_names if s in scene_groups] or list(scene_groups.keys())

        target = max(1, int(cap_bytes * 0.88))
        phases: list[list[Asset]] = [
            _select_working_set(scene_groups[s], target) for s in available[:3]
        ]

        trace = []
        p1_end = int(steps * 0.40)
        p2_end = int(steps * 0.70)
        for i in range(steps):
            if i < p1_end:
                pool = phases[0]
            elif i < p2_end:
                pool = phases[1 % len(phases)]
            else:
                pool = phases[2 % len(phases)]
            trace.append(pool[rng.randrange(len(pool))])
        return trace

    if workload_name == "bursty":
        # Rotating intense clusters (fits ~80% of cap) interspersed with uniform noise.
        cluster_target = max(1, int(cap_bytes * 0.80))
        trace = []
        while len(trace) < steps:
            start = rng.randrange(n)
            rotated = catalog[start:] + catalog[:start]
            cluster = _select_working_set(rotated, cluster_target, max_items=10)
            burst_len = min(rng.randint(25, 45), steps - len(trace))
            for _ in range(burst_len):
                trace.append(cluster[rng.randrange(len(cluster))])

            noise_len = min(rng.randint(10, 20), steps - len(trace))
            for _ in range(noise_len):
                trace.append(catalog[rng.randrange(n)])
        return trace

    raise ValueError(f"Unknown workload: {workload_name}")
