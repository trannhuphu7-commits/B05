"""Thin local HTTP server for B05 Image & Game Asset Cache Simulator.

Serves web/index.html and exposes JSON endpoints backed strictly by Python core policies.
Zero cache logic lives in JavaScript.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.policies.base import Asset, CachePolicy
from src.sim.runner import POLICY_NAMES, compute_p95_us, create_policy, run_comparison
from src.sim.workloads import (
    DEFAULT_CAP_BYTES,
    MB,
    WORKLOAD_LABELS,
    generate_catalog,
    generate_trace,
)

WEB_FILE = ROOT / "web" / "index.html"
BENCHMARK_WORKLOADS = ["high_locality", "scene_switch", "sequential", "random", "bursty"]


class AppState:
    """Thread-safe container holding the 200-asset catalog and live click session."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.catalog: list[Asset] = generate_catalog(seed=42, count=200)
        self.catalog_map: dict[str, Asset] = {a.asset_id: a for a in self.catalog}

        self.max_bytes: int = DEFAULT_CAP_BYTES
        self.left: CachePolicy = create_policy("LRU", DEFAULT_CAP_BYTES)
        self.right: CachePolicy = create_policy("LFU", DEFAULT_CAP_BYTES)
        self.left_latencies: list[int] = []
        self.right_latencies: list[int] = []

    def init_session(self, max_bytes: int, left_name: str, right_name: str) -> dict[str, Any]:
        with self.lock:
            self.max_bytes = max_bytes
            self.left = create_policy(left_name, max_bytes)
            self.right = create_policy(right_name, max_bytes)
            self.left_latencies = []
            self.right_latencies = []
            return self._session_payload()

    def access_asset(self, asset_id: str) -> dict[str, Any]:
        with self.lock:
            asset = self.catalog_map.get(asset_id)
            if asset is None:
                raise KeyError(f"Unknown asset_id: {asset_id}")

            ev_left = self.left.access(asset, check_invariants=True)
            ev_right = self.right.access(asset, check_invariants=True)
            self.left_latencies.append(ev_left.latency_ns)
            self.right_latencies.append(ev_right.latency_ns)

            l_stats = self.left.stats(compute_p95_us(self.left_latencies))
            l_stats["invariants_ok"] = ev_left.invariants_ok
            l_stats["invariant_error"] = ev_left.invariant_error

            r_stats = self.right.stats(compute_p95_us(self.right_latencies))
            r_stats["invariants_ok"] = ev_right.invariants_ok
            r_stats["invariant_error"] = ev_right.invariant_error

            return {
                "asset": asset.to_dict(),
                "left": {
                    "event": ev_left.to_dict(),
                    "snapshot": self.left.snapshot(),
                    "stats": l_stats,
                },
                "right": {
                    "event": ev_right.to_dict(),
                    "snapshot": self.right.snapshot(),
                    "stats": r_stats,
                },
            }

    def _session_payload(self) -> dict[str, Any]:
        l_ok, l_err = self.left.verify_invariants()
        r_ok, r_err = self.right.verify_invariants()
        l_stats = self.left.stats(compute_p95_us(self.left_latencies))
        l_stats["invariants_ok"] = l_ok
        l_stats["invariant_error"] = l_err
        r_stats = self.right.stats(compute_p95_us(self.right_latencies))
        r_stats["invariants_ok"] = r_ok
        r_stats["invariant_error"] = r_err
        return {
            "max_bytes": self.max_bytes,
            "left": {"policy": self.left.name, "snapshot": self.left.snapshot(), "stats": l_stats},
            "right": {"policy": self.right.name, "snapshot": self.right.snapshot(), "stats": r_stats},
        }


APP_STATE = AppState()


def _run_pair_simulation(
    left_name: str,
    right_name: str,
    trace: list[Asset],
    max_bytes: int,
) -> dict[str, Any]:
    """Run two policies (allowing left == right safely without key collisions)."""
    left_res = run_comparison([left_name], trace, max_bytes=max_bytes, record_events=True, verify_every_step=True)
    right_res = run_comparison([right_name], trace, max_bytes=max_bytes, record_events=True, verify_every_step=True)
    return {
        "max_bytes": max_bytes,
        "steps": len(trace),
        "left": {
            "policy": left_name.upper(),
            **left_res["policies"][left_name.upper()],
        },
        "right": {
            "policy": right_name.upper(),
            **right_res["policies"][right_name.upper()],
        },
    }


class B05Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return  # Keep console clean during normal use.

    def _send_json(self, payload: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            if not WEB_FILE.exists():
                self._send_json({"error": "web/index.html not found"}, HTTPStatus.NOT_FOUND)
                return
            html = WEB_FILE.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(html)
            return

        if path == "/api/catalog":
            self._send_json(
                {
                    "default_cap_bytes": DEFAULT_CAP_BYTES,
                    "policies": list(POLICY_NAMES),
                    "workloads": WORKLOAD_LABELS,
                    "catalog": [a.to_dict() for a in APP_STATE.catalog],
                }
            )
            return

        self._send_json({"error": f"Not found: {path}"}, HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0]
        try:
            body = self._read_json()

            if path == "/api/session/init":
                max_bytes = int(body.get("max_bytes", DEFAULT_CAP_BYTES))
                left_policy = str(body.get("left_policy", "LRU"))
                right_policy = str(body.get("right_policy", "LFU"))
                if max_bytes <= 0:
                    raise ValueError("max_bytes must be positive.")
                payload = APP_STATE.init_session(max_bytes, left_policy, right_policy)
                self._send_json(payload)
                return

            if path == "/api/session/access":
                asset_id = str(body.get("asset_id", "")).strip()
                if not asset_id:
                    raise ValueError("asset_id is required.")
                payload = APP_STATE.access_asset(asset_id)
                self._send_json(payload)
                return

            if path == "/api/simulate":
                workload = str(body.get("workload", "scene_switch"))
                seed = int(body.get("seed", 42))
                left_policy = str(body.get("left_policy", "LRU"))
                right_policy = str(body.get("right_policy", "LFU"))
                max_bytes = int(body.get("max_bytes", DEFAULT_CAP_BYTES))
                if max_bytes <= 0:
                    raise ValueError("max_bytes must be positive.")
                steps = max(1, min(int(body.get("steps", 120)), 500))
                trace = generate_trace(workload, APP_STATE.catalog, steps=steps, seed=seed, cap_bytes=max_bytes)
                sim = _run_pair_simulation(left_policy, right_policy, trace, max_bytes)
                sim["workload"] = workload
                sim["workload_label"] = WORKLOAD_LABELS.get(workload, workload)
                sim["seed"] = seed
                self._send_json(sim)
                return

            if path == "/api/benchmark":
                steps = max(100, min(int(body.get("steps", 10000)), 50000))
                seed = int(body.get("seed", 42))
                cap_bytes = int(body.get("max_bytes", DEFAULT_CAP_BYTES))
                rows: list[dict[str, Any]] = []
                for wl in BENCHMARK_WORKLOADS:
                    trace = generate_trace(wl, APP_STATE.catalog, steps=steps, seed=seed, cap_bytes=cap_bytes)
                    res = run_comparison(
                        ["LRU", "LFU"],
                        trace,
                        max_bytes=cap_bytes,
                        record_events=False,
                        verify_every_step=False,
                    )
                    for name in ("LRU", "LFU"):
                        st = res["policies"][name]["stats"]
                        rows.append(
                            {
                                "workload": wl,
                                "workload_label": WORKLOAD_LABELS.get(wl, wl),
                                "policy": name,
                                "cap_mb": round(cap_bytes / MB, 2),
                                "steps": steps,
                                **st,
                            }
                        )
                self._send_json({"steps": steps, "seed": seed, "max_bytes": cap_bytes, "rows": rows})
                return

            self._send_json({"error": f"Not found: {path}"}, HTTPStatus.NOT_FOUND)

        except (ValueError, KeyError, json.JSONDecodeError) as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            self._send_json({"error": f"Internal error: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run B05 Image & Asset Cache Simulator server.")
    parser.add_argument("--host", default="127.0.0.1", help="Host interface (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Port number (default: 8000)")
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), B05Handler)
    print(f"B05 Cache Simulator running at http://{args.host}:{args.port}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
