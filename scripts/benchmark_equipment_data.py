"""Benchmark ``Equipment.data()`` for large inventories.

Run from the repository root with the project virtualenv active::

    python scripts/benchmark_equipment_data.py

The script builds inventories of N telescopes x N cameras x M eyepieces (all
mutually compatible), then reports how long graph construction, path
enumeration and ``data()`` take.  It also measures a repeated ``data()`` call
which should be a near-zero-cost cache hit once the per-instance DataFrame
cache is in place.

Pass ``--profile`` to run :mod:`cProfile` over a cold ``data()`` call for the
largest inventory and print the hottest functions.
"""

from __future__ import annotations

import argparse
import cProfile
import io
import pstats
import sys
import time
from pathlib import Path

# Allow running straight from a source checkout without installing the package.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from apts.constants import GraphConstants  # noqa: E402
from apts.equipment import Equipment  # noqa: E402
from apts.opticalequipment import Camera, Eyepiece, Telescope  # noqa: E402
from apts.utils import ConnectionType  # noqa: E402

INVENTORIES = [(1, 1, 1), (3, 3, 2), (5, 5, 3), (8, 8, 4)]


def build(nt: int, nc: int, ne: int) -> Equipment:
    """Build an Equipment with ``nt`` telescopes, ``nc`` cameras and ``ne`` eyepieces."""
    equipment = Equipment()
    for _ in range(nt):
        equipment.register(
            Telescope(100, 500, outputs=[ConnectionType.F_1_25, ConnectionType.T2])
        )
    for _ in range(nc):
        equipment.register(Camera(10, 10, 5, 5))
    for _ in range(ne):
        equipment.register(Eyepiece(20))
    return equipment


def bench_inventory(nt: int, nc: int, ne: int) -> dict[str, float]:
    equipment = build(nt, nc, ne)
    nodes = equipment.connection_garph.number_of_nodes()

    t0 = time.perf_counter()
    equipment._connect()
    connect_ms = (time.perf_counter() - t0) * 1000
    edges = equipment.connection_garph.number_of_edges()

    t0 = time.perf_counter()
    paths = equipment._get_paths([GraphConstants.EYE_ID, GraphConstants.IMAGE_ID])
    paths_ms = (time.perf_counter() - t0) * 1000
    npaths = len(paths)

    # Cold data() on a freshly built graph.
    cold = build(nt, nc, ne)
    t0 = time.perf_counter()
    df = cold.data()
    cold_ms = (time.perf_counter() - t0) * 1000

    # Repeated data() on an unchanged graph.
    t0 = time.perf_counter()
    df2 = cold.data()
    warm_ms = (time.perf_counter() - t0) * 1000

    assert df.equals(df2), "cached DataFrame differs from fresh DataFrame"

    return {
        "nodes": float(nodes),
        "edges": float(edges),
        "connect_ms": connect_ms,
        "paths_ms": paths_ms,
        "npaths": float(npaths),
        "rows": float(len(df)),
        "cold_ms": cold_ms,
        "warm_ms": warm_ms,
    }


def run_profile(nt: int, nc: int, ne: int) -> None:
    equipment = build(nt, nc, ne)
    profiler = cProfile.Profile()
    profiler.enable()
    equipment.data()
    profiler.disable()

    stream = io.StringIO()
    stats = pstats.Stats(profiler, stream=stream)
    stats.sort_stats("cumulative").print_stats(25)
    print(f"\nProfile for {nt}x{nc}x{ne} cold data():\n")
    print(stream.getvalue())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--profile",
        action="store_true",
        help="profile a cold data() call for the largest inventory",
    )
    args = parser.parse_args()

    header = (
        f"{'inventory':>11} {'nodes':>6} {'edges':>6} {'connect':>9} "
        f"{'paths':>8} {'npaths':>7} {'rows':>5} {'cold data':>10} {'warm data':>10}"
    )
    print(header)
    print("-" * len(header))
    for nt, nc, ne in INVENTORIES:
        result = bench_inventory(nt, nc, ne)
        print(
            f"{f'{nt}x{nc}x{ne}':>11} "
            f"{int(result['nodes']):>6} "
            f"{int(result['edges']):>6} "
            f"{result['connect_ms']:>7.1f}ms "
            f"{result['paths_ms']:>6.1f}ms "
            f"{int(result['npaths']):>7} "
            f"{int(result['rows']):>5} "
            f"{result['cold_ms']:>8.1f}ms "
            f"{result['warm_ms']:>8.1f}ms"
        )

    if args.profile:
        run_profile(*INVENTORIES[-1])


if __name__ == "__main__":
    main()
