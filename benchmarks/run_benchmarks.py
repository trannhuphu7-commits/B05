"""Headless 10,000-step benchmark runner for B05 (LRU vs LFU).

Runs strictly without GUI/HTTP overhead so p95 latency reflects pure cache operations.
Outputs benchmarks/results/summary.csv and benchmarks/results/summary.md.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.sim.runner import run_comparison
from src.sim.workloads import DEFAULT_CAP_BYTES, MB, generate_catalog, generate_trace

BENCHMARK_WORKLOADS: list[tuple[str, str]] = [
    ("high_locality", "Mục yêu thích lặp lại"),
    ("scene_switch", "Chuyển cảnh đột ngột"),
    ("sequential", "Cuộn tuần tự"),
    ("random", "Ngẫu nhiên"),
    ("bursty", "Bùng phát"),
]

CAP_SWEEP_MB: list[int] = [8, 16, 32]
CAP_SWEEP_WORKLOADS: list[str] = ["high_locality", "scene_switch"]


def run_all_benchmarks(steps: int = 10000, seed: int = 42) -> list[dict[str, Any]]:
    catalog = generate_catalog(seed=seed, count=200)
    rows: list[dict[str, Any]] = []

    # Main 16 MB suite across all 5 workloads.
    for wl_key, wl_label in BENCHMARK_WORKLOADS:
        trace = generate_trace(wl_key, catalog, steps=steps, seed=seed, cap_bytes=DEFAULT_CAP_BYTES)
        res = run_comparison(
            ["LRU", "LFU"],
            trace,
            max_bytes=DEFAULT_CAP_BYTES,
            record_events=False,
            verify_every_step=False,
        )
        for policy_name in ("LRU", "LFU"):
            st = res["policies"][policy_name]["stats"]
            assert st["invariants_ok"], f"Invariant failed for {policy_name} on {wl_key}: {st['invariant_error']}"
            assert st["peak_bytes"] <= DEFAULT_CAP_BYTES
            rows.append(
                {
                    "suite": "16MB_main",
                    "workload": wl_key,
                    "workload_label": wl_label,
                    "cap_mb": 16,
                    "steps": steps,
                    "policy": policy_name,
                    "hit_rate_pct": st["hit_rate"],
                    "total_load_cost_ms": st["total_load_cost_ms"],
                    "evictions": st["evictions"],
                    "peak_mb": round(st["peak_bytes"] / MB, 2),
                    "p95_latency_us": st["p95_latency_us"],
                    "invariants_ok": st["invariants_ok"],
                }
            )

    # Cap sensitivity sweep (8 MB, 16 MB, 32 MB) for high_locality & scene_switch.
    for wl_key in CAP_SWEEP_WORKLOADS:
        wl_label = dict(BENCHMARK_WORKLOADS)[wl_key]
        for cap_mb in CAP_SWEEP_MB:
            cap_bytes = cap_mb * MB
            # Use the same 16 MB working set definition when sweeping caps to show capacity impact fairly.
            trace = generate_trace(wl_key, catalog, steps=steps, seed=seed, cap_bytes=DEFAULT_CAP_BYTES)
            res = run_comparison(
                ["LRU", "LFU"],
                trace,
                max_bytes=cap_bytes,
                record_events=False,
                verify_every_step=False,
            )
            for policy_name in ("LRU", "LFU"):
                st = res["policies"][policy_name]["stats"]
                assert st["invariants_ok"], f"Invariant failed for {policy_name} ({cap_mb} MB) on {wl_key}"
                assert st["peak_bytes"] <= cap_bytes
                rows.append(
                    {
                        "suite": "cap_sweep",
                        "workload": wl_key,
                        "workload_label": wl_label,
                        "cap_mb": cap_mb,
                        "steps": steps,
                        "policy": policy_name,
                        "hit_rate_pct": st["hit_rate"],
                        "total_load_cost_ms": st["total_load_cost_ms"],
                        "evictions": st["evictions"],
                        "peak_mb": round(st["peak_bytes"] / MB, 2),
                        "p95_latency_us": st["p95_latency_us"],
                        "invariants_ok": st["invariants_ok"],
                    }
                )
    return rows


def write_outputs(rows: list[dict[str, Any]], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "summary.csv"
    md_path = out_dir / "summary.md"

    fieldnames = [
        "suite",
        "workload",
        "workload_label",
        "cap_mb",
        "steps",
        "policy",
        "hit_rate_pct",
        "total_load_cost_ms",
        "evictions",
        "peak_mb",
        "p95_latency_us",
        "invariants_ok",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    lines: list[str] = [
        "# Kết quả Benchmark B05 (10.000 bước / kịch bản, Seed = 42)",
        "",
        "## 1. So sánh chính ở mức trần 16 MB (200 tài nguyên, 128 KB – 3 MB)",
        "",
        "| Kịch bản | Chính sách | Hit Rate (%) | Total Load Cost (ms) | Evictions | Peak (MB) | p95 Latency (µs) | Bất biến |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in rows:
        if r["suite"] == "16MB_main":
            lines.append(
                f"| {r['workload_label']} | **{r['policy']}** | {r['hit_rate_pct']:.2f}% | "
                f"{r['total_load_cost_ms']:,.1f} | {r['evictions']:,} | {r['peak_mb']:.2f} | "
                f"{r['p95_latency_us']:.3f} | {'OK' if r['invariants_ok'] else 'FAIL'} |"
            )

    lines.extend(
        [
            "",
            "## 2. Ảnh hưởng của mức trần bộ nhớ (8 MB / 16 MB / 32 MB)",
            "",
            "| Kịch bản | Trần (MB) | Chính sách | Hit Rate (%) | Total Load Cost (ms) | Evictions | Peak (MB) | p95 (µs) |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]
    )
    for r in rows:
        if r["suite"] == "cap_sweep":
            lines.append(
                f"| {r['workload_label']} | {r['cap_mb']} | **{r['policy']}** | {r['hit_rate_pct']:.2f}% | "
                f"{r['total_load_cost_ms']:,.1f} | {r['evictions']:,} | {r['peak_mb']:.2f} | "
                f"{r['p95_latency_us']:.3f} |"
            )

    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows = run_all_benchmarks(steps=10000, seed=42)
    out_dir = ROOT / "benchmarks" / "results"
    write_outputs(rows, out_dir)

    print("=== B05 Benchmark Summary (16 MB, 10,000 steps, seed=42) ===")
    print(f"{'Workload':<15} {'Policy':<6} {'Hit%':>8} {'Cost(ms)':>12} {'Evict':>8} {'PeakMB':>8} {'p95(us)':>9}")
    print("-" * 72)
    for r in rows:
        if r["suite"] == "16MB_main":
            print(
                f"{r['workload']:<15} {r['policy']:<6} {r['hit_rate_pct']:>7.2f}% "
                f"{r['total_load_cost_ms']:>12,.1f} {r['evictions']:>8,} "
                f"{r['peak_mb']:>8.2f} {r['p95_latency_us']:>9.3f}"
            )
    print(f"\nSaved: {out_dir / 'summary.csv'}")
    print(f"Saved: {out_dir / 'summary.md'}")


if __name__ == "__main__":
    main()
