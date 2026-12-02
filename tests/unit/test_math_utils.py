import unittest
from decimal import Decimal

import numpy as np
import pandas as pd

from apts.cache import get_timescale
from apts.units import get_unit_registry
from apts.utils.math import _to_float, find_extrema


class TestToFloat(unittest.TestCase):
    def test_plain_values(self):
        self.assertEqual(_to_float(1), 1.0)
        self.assertEqual(_to_float(1.25), 1.25)
        self.assertEqual(_to_float("2.5"), 2.5)

    def test_decimal(self):
        self.assertEqual(_to_float(Decimal("1.25")), 1.25)

    def test_missing_values(self):
        self.assertTrue(np.isnan(_to_float(None)))
        self.assertTrue(np.isnan(_to_float(pd.NA)))
        self.assertTrue(np.isnan(_to_float(np.nan)))

    def test_pint_quantity_uses_magnitude(self):
        ureg = get_unit_registry()
        quantity = 3.5 * ureg.meter
        self.assertEqual(_to_float(quantity), 3.5)


class TestFindExtrema(unittest.TestCase):
    def setUp(self):
        self.ts = get_timescale()
        self.t0_jd = 2460000.0

    def _time(self, offset_days: float):
        return self.ts.tt_jd(self.t0_jd + offset_days)

    def test_finds_minimum_and_maximum(self):
        period_days = 4.0

        def f(t):
            return np.sin(2 * np.pi * (t.tt - self.t0_jd) / period_days)

        extrema = find_extrema(
            f, self._time(0), self._time(period_days), num_points=200
        )

        self.assertEqual(len(extrema), 2)

        offsets = [float(t.tt) - self.t0_jd for t, _value, _is_max in extrema]
        self.assertAlmostEqual(offsets[0], 1.0, places=3)
        self.assertAlmostEqual(offsets[1], 3.0, places=3)

        values = [float(value) for _t, value, _is_max in extrema]
        self.assertAlmostEqual(values[0], 1.0, places=3)
        self.assertAlmostEqual(values[1], -1.0, places=3)

        is_max = [is_max for _t, _value, is_max in extrema]
        self.assertEqual(is_max, [True, False])

    def test_monotonic_function_has_no_extrema(self):
        def f(t):
            return t.tt - self.t0_jd

        extrema = find_extrema(f, self._time(0), self._time(10), num_points=100)

        self.assertEqual(extrema, [])

    def test_constant_function_has_no_extrema(self):
        def f(t):
            return np.zeros_like(t.tt)

        extrema = find_extrema(f, self._time(0), self._time(10), num_points=100)

        self.assertEqual(extrema, [])

    def test_returns_skyfield_time_objects(self):
        def f(t):
            return np.sin(np.pi * t.tt)

        extrema = find_extrema(f, self._time(0), self._time(2), num_points=100)

        self.assertEqual(len(extrema), 2)
        for t, _value, _is_max in extrema:
            self.assertTrue(hasattr(t, "tt"))
