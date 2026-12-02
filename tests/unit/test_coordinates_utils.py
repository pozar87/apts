import math
import unittest
from decimal import Decimal
from typing import cast

import numpy as np
import pandas as pd

from apts.utils.coordinates import (
    decdeg2dms,
    dms2decdeg,
    parse_dec_to_degrees,
    parse_ra_to_hours,
)


def _require_float(value: float | None) -> float:
    assert value is not None
    return value


class TestDecdeg2Dms(unittest.TestCase):
    def test_positive_decimal_degrees(self):
        deg, mnt, sec = decdeg2dms(12.5)
        self.assertAlmostEqual(deg, 12.0)
        self.assertAlmostEqual(mnt, 30.0)
        self.assertAlmostEqual(sec, 0.0)

    def test_zero(self):
        self.assertEqual(decdeg2dms(0.0), (0.0, 0.0, 0.0))

    def test_sub_degree_value(self):
        deg, mnt, sec = decdeg2dms(0.5)
        self.assertAlmostEqual(deg, 0.0)
        self.assertAlmostEqual(mnt, 30.0)
        self.assertAlmostEqual(sec, 0.0)

    def test_negative_decimal_degrees_uses_sign_magnitude(self):
        # -1.5 degrees is -1°30', not -2°30'.
        deg, mnt, sec = decdeg2dms(-1.5)
        self.assertAlmostEqual(deg, -1.0)
        self.assertAlmostEqual(mnt, 30.0)
        self.assertAlmostEqual(sec, 0.0)

    def test_negative_sub_degree_value_keeps_negative_zero(self):
        # -0.5 degrees is -0°30'; the sign is carried by -0.0.
        deg, mnt, sec = decdeg2dms(-0.5)
        self.assertLess(math.copysign(1.0, deg), 0.0)
        self.assertAlmostEqual(mnt, 30.0)
        self.assertAlmostEqual(sec, 0.0)

    def test_pretty_positive(self):
        self.assertEqual(decdeg2dms(12.5, pretty=True), "12°30'0\"")

    def test_pretty_negative(self):
        self.assertEqual(decdeg2dms(-1.5, pretty=True), "-1°30'0\"")

    def test_pretty_negative_sub_degree(self):
        self.assertEqual(decdeg2dms(-0.5, pretty=True), "-0°30'0\"")

    def test_pretty_rounds_to_nearest_arcsecond(self):
        self.assertEqual(decdeg2dms(-12.9999999999, pretty=True), "-13°0'0\"")
        self.assertEqual(decdeg2dms(0.9999999999, pretty=True), "1°0'0\"")

    def test_pandas_series_uses_first_value(self):
        values = pd.Series([12.5, 45.25])
        deg, mnt, sec = decdeg2dms(values)
        self.assertAlmostEqual(deg, 12.0)
        self.assertAlmostEqual(mnt, 30.0)
        self.assertAlmostEqual(sec, 0.0)

    def test_round_trip(self):
        for value in (
            0.0,
            0.5,
            0.9999,
            12.5,
            45.50833333333333,
            -0.25,
            -0.5,
            -0.9999,
            -1.5,
            -45.50833333333333,
        ):
            with self.subTest(value=value):
                self.assertAlmostEqual(dms2decdeg(decdeg2dms(value)), value)


class TestDms2Decdeg(unittest.TestCase):
    def test_positive_dms(self):
        self.assertAlmostEqual(dms2decdeg((12, 30, 0)), 12.5)
        self.assertAlmostEqual(dms2decdeg((0, 31, 42)), 31 / 60 + 42 / 3600)

    def test_negative_degrees_apply_sign_to_whole_value(self):
        self.assertAlmostEqual(dms2decdeg((-1, 30, 0)), -1.5)
        self.assertAlmostEqual(dms2decdeg((-12, 50, 0)), -(12 + 50 / 60))

    def test_negative_components_with_zero_degrees(self):
        self.assertAlmostEqual(dms2decdeg((0, -30, 0)), -0.5)
        self.assertAlmostEqual(dms2decdeg((0, 0, -30)), -30 / 3600)

    def test_negative_zero_degrees_preserves_sign(self):
        self.assertAlmostEqual(dms2decdeg((-0.0, 30, 0)), -0.5)
        self.assertAlmostEqual(dms2decdeg((-0.0, 0, 30)), -30 / 3600)

    def test_mixed_sign_components_use_sign_magnitude(self):
        self.assertAlmostEqual(dms2decdeg((1, -30, 0)), -1.5)
        self.assertAlmostEqual(dms2decdeg((-1, -30, 0)), -1.5)

    def test_decimal_components(self):
        result = dms2decdeg((Decimal("-1"), Decimal("30"), Decimal("0")))
        self.assertAlmostEqual(result, -1.5)

    def test_zero(self):
        self.assertEqual(dms2decdeg((0, 0, 0)), 0.0)


class TestParseRaToHours(unittest.TestCase):
    def test_full_sexagesimal(self):
        self.assertAlmostEqual(_require_float(parse_ra_to_hours("12:30:00")), 12.5)

    def test_hours_and_minutes_only(self):
        self.assertAlmostEqual(_require_float(parse_ra_to_hours("12:30")), 12.5)

    def test_hours_only(self):
        self.assertAlmostEqual(_require_float(parse_ra_to_hours("12")), 12.0)

    def test_with_seconds(self):
        expected = 1 + 2 / 60 + 3 / 3600
        self.assertAlmostEqual(_require_float(parse_ra_to_hours("01:02:03")), expected)

    def test_invalid_values_return_none(self):
        self.assertIsNone(parse_ra_to_hours("not-a-coordinate"))
        self.assertIsNone(parse_ra_to_hours(""))
        self.assertIsNone(parse_ra_to_hours("12:ab:00"))

    def test_series(self):
        series = pd.Series(
            ["12:00:00", None, "bad", "01:02:03", pd.NA],
            index=["a", "b", "c", "d", "e"],
        )
        result = parse_ra_to_hours(series)

        self.assertIsInstance(result, pd.Series)
        self.assertListEqual(list(result.index), ["a", "b", "c", "d", "e"])
        self.assertAlmostEqual(cast(float, result["a"]), 12.0)
        self.assertTrue(np.isnan(result["b"]))
        self.assertTrue(np.isnan(result["c"]))
        self.assertAlmostEqual(cast(float, result["d"]), 1 + 2 / 60 + 3 / 3600)
        self.assertTrue(np.isnan(result["e"]))

    def test_series_with_nan(self):
        series = pd.Series([np.nan, "06:00:00"])
        result = parse_ra_to_hours(series)

        self.assertIsInstance(result, pd.Series)
        self.assertTrue(np.isnan(result.iloc[0]))
        self.assertAlmostEqual(cast(float, result.iloc[1]), 6.0)

    def test_empty_series(self):
        result = parse_ra_to_hours(pd.Series([], dtype="object"))

        self.assertIsInstance(result, pd.Series)
        self.assertTrue(result.empty)


class TestParseDecToDegrees(unittest.TestCase):
    def test_positive_sexagesimal(self):
        self.assertAlmostEqual(_require_float(parse_dec_to_degrees("+12:30:00")), 12.5)

    def test_negative_sexagesimal(self):
        self.assertAlmostEqual(_require_float(parse_dec_to_degrees("-12:30:00")), -12.5)

    def test_without_explicit_sign(self):
        self.assertAlmostEqual(_require_float(parse_dec_to_degrees("12:30:00")), 12.5)

    def test_degrees_only(self):
        self.assertAlmostEqual(_require_float(parse_dec_to_degrees("+5")), 5.0)
        self.assertAlmostEqual(_require_float(parse_dec_to_degrees("-5:30")), -5.5)

    def test_with_seconds(self):
        expected = -(1 + 2 / 60 + 3 / 3600)
        self.assertAlmostEqual(
            _require_float(parse_dec_to_degrees("-01:02:03")), expected
        )

    def test_invalid_values_return_none(self):
        self.assertIsNone(parse_dec_to_degrees("not-a-coordinate"))
        self.assertIsNone(parse_dec_to_degrees(""))
        self.assertIsNone(parse_dec_to_degrees("-12:ab:00"))

    def test_series(self):
        series = pd.Series(
            ["+12:30:00", None, "bad", "-01:02:03", pd.NA],
            index=["a", "b", "c", "d", "e"],
        )
        result = parse_dec_to_degrees(series)

        self.assertIsInstance(result, pd.Series)
        self.assertListEqual(list(result.index), ["a", "b", "c", "d", "e"])
        self.assertAlmostEqual(cast(float, result["a"]), 12.5)
        self.assertTrue(np.isnan(result["b"]))
        self.assertTrue(np.isnan(result["c"]))
        self.assertAlmostEqual(cast(float, result["d"]), -(1 + 2 / 60 + 3 / 3600))
        self.assertTrue(np.isnan(result["e"]))

    def test_series_with_numeric_values(self):
        series = pd.Series([5.0, -2.5])
        result = parse_dec_to_degrees(series)

        self.assertIsInstance(result, pd.Series)
        self.assertAlmostEqual(cast(float, result.iloc[0]), 5.0)
        self.assertAlmostEqual(cast(float, result.iloc[1]), -2.5)

    def test_empty_series(self):
        result = parse_dec_to_degrees(pd.Series([], dtype="object"))

        self.assertIsInstance(result, pd.Series)
        self.assertTrue(result.empty)
