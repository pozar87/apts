"""Benchmark lazy NGC visibility restoration.

Run with the repository root as the working directory:

    python scripts/benchmark_ngc_visibility.py

Run the same command on ``master`` (or in a worktree) to reproduce the
"before" numbers reported in docs/PERFORMANCE_OPTIMIZATIONS.md. The timer
covers the whole ``get_visible()`` call, not restoration in isolation.
"""

import os
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.getcwd())

from apts import Catalogs, Place
from apts.conditions import Conditions
from apts.objects.ngc import NGC
from apts.units import get_unit_registry


def main() -> None:
    # Warm the Pint registry so the measurement isolates visibility/restoration.
    get_unit_registry()

    place = Place(52.2297, 21.0122, name="Warsaw", elevation=100)
    catalogs = Catalogs()
    conditions = Conditions()
    start = datetime(2024, 6, 15, 22, 0, tzinfo=timezone.utc)
    stop = datetime(2024, 6, 16, 2, 0, tzinfo=timezone.utc)

    ngc = NGC(place, catalogs, calculation_date=start)
    for label in ("cold restoration", "warm call", "warm call"):
        t0 = time.perf_counter()
        visible = ngc.get_visible(
            conditions, start, stop, limiting_magnitude=20.0, clean=False
        )
        elapsed = time.perf_counter() - t0
        print(f"{label:>18}: {elapsed * 1000:7.2f} ms ({len(visible)} visible)")


if __name__ == "__main__":
    main()
