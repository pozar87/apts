from unittest.mock import patch

import pandas as pd

from apts.constants import GraphConstants
from apts.equipment import Equipment
from apts.equipment.exporter import EquipmentExporter
from apts.opticalequipment import Camera, Eyepiece, Telescope
from apts.utils import ConnectionType


def _build_equipment() -> Equipment:
    e = Equipment()
    e.register(Telescope(100, 500, outputs=[ConnectionType.F_1_25, ConnectionType.T2]))
    e.register(Camera(10, 10, 5, 5))
    e.register(Eyepiece(20))
    return e


def test_data_cache_hit_matches_fresh_computation():
    e = _build_equipment()

    cached = e.data()
    data_version = e.data_version

    # A repeated call must be served from the DataFrame cache: neither the
    # exporter nor the per-path work may run again.
    with patch.object(
        EquipmentExporter,
        "_generate_data",
        side_effect=AssertionError("data() should have been a cache hit"),
    ):
        repeated = e.data()

    assert repeated is not cached
    assert e.data_version == data_version
    pd.testing.assert_frame_equal(cached, repeated, check_exact=True)

    # Dropping the caches forces a fully fresh computation. The result must be
    # identical (columns, dtypes, values and row order).
    e._invalidate_caches()
    fresh = e.data()
    pd.testing.assert_frame_equal(cached, fresh, check_exact=True)


def test_register_invalidates_cached_data_and_bumps_versions():
    e = Equipment()
    e.register(Telescope(100, 500, outputs=[ConnectionType.F_1_25, ConnectionType.T2]))
    e.register(Eyepiece(20))

    before = e.data()
    graph_version = e.graph_version
    data_version = e.data_version

    # A cache hit must not change either version.
    e.data()
    assert e.graph_version == graph_version
    assert e.data_version == data_version

    e.register(Camera(10, 10, 5, 5))

    assert e.graph_version > graph_version
    assert e.data_version > data_version

    after = e.data()
    assert len(after) > len(before)


def test_data_and_get_zooms_share_the_cached_path_list():
    e = _build_equipment()
    outputs = [GraphConstants.EYE_ID, GraphConstants.IMAGE_ID]

    e.data()

    # data() already enumerated paths for these outputs, so get_zooms() must
    # reuse the cached list instead of walking the graph again.
    with patch(
        "apts.equipment.base.find_unique_optical_paths"
    ) as find_unique_optical_paths:
        zooms = e.get_zooms(outputs)

    find_unique_optical_paths.assert_not_called()
    assert zooms
    assert zooms == sorted(zooms)


def test_returned_dataframe_does_not_corrupt_the_cache():
    e = _build_equipment()
    first = e.data()

    # Mutating a caller-owned frame must not leak into the cached copy.
    first.iloc[0, 0] = -999

    second = e.data()
    assert second.iloc[0, 0] != -999
