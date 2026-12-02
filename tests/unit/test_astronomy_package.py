import math
import unittest
from typing import cast

import numpy as np
import pandas as pd
import pytz
from skyfield import almanac
from skyfield.api import Star, wgs84

from apts.cache import get_ephemeris, get_timescale
from apts.utils.astronomy import (
    calculate_refraction,
    vectorized_angular_separation,
    vectorized_geometric_altaz,
    vectorized_geometric_compute,
    vectorized_geometric_imaging_duration,
)
from apts.utils.astronomy.calculations import _precess_j2000_coordinates


class TestAstronomyPackage(unittest.TestCase):
    def test_calculate_refraction(self):
        # Above -1 deg, it should return positive refraction
        ref_45 = calculate_refraction(45.0)
        self.assertGreater(ref_45, 0.0)
        self.assertLess(ref_45, 1.0)

        # Below -1 deg, refraction should be 0.0 to prevent instability
        ref_minus_2 = calculate_refraction(-2.0)
        self.assertEqual(ref_minus_2, 0.0)

        # Vectorized input
        alts = np.array([45.0, -2.0])
        refs = np.atleast_1d(calculate_refraction(alts))
        self.assertGreater(refs[0], 0.0)
        self.assertEqual(refs[1], 0.0)

    def test_vectorized_geometric_altaz(self):
        lat_deg = 52.2297  # Warsaw
        lon_decimal = 21.0122
        ras = np.array([12.0])  # RA in hours
        decs = np.array([45.0])  # Dec in degrees
        check_times_gmst = 12.0  # GMST in hours

        alt, az = vectorized_geometric_altaz(
            lat_deg, lon_decimal, ras, decs, check_times_gmst
        )
        self.assertIsInstance(alt, np.ndarray)
        self.assertIsInstance(az, np.ndarray)
        self.assertEqual(alt.shape, (1,))
        self.assertEqual(cast(np.ndarray, az).shape, (1,))

    def test_vectorized_geometric_altaz_partial_precomputed(self):
        """A partial precomputed set (e.g. only sin_dec) must fall back to recomputation."""
        lat_deg = 52.2297  # Warsaw
        lon_decimal = 21.0122
        ras = np.array([10.0, 12.0])  # RA in hours
        decs = np.array([40.0, 45.0])  # Dec in degrees

        dec_rad = np.deg2rad(decs)
        sin_dec_only = np.sin(dec_rad)

        # Scalar time: partial input must fall back to recomputation
        alt_ref, az_ref = vectorized_geometric_altaz(
            lat_deg, lon_decimal, ras, decs, 12.0
        )
        alt_partial, az_partial = vectorized_geometric_altaz(
            lat_deg, lon_decimal, ras, decs, 12.0, sin_dec=sin_dec_only
        )
        np.testing.assert_allclose(alt_partial, alt_ref)
        np.testing.assert_allclose(
            cast(np.ndarray, az_partial), cast(np.ndarray, az_ref)
        )

        # Multi-time: partial input must fall back to recomputation
        alt_ref, az_ref = vectorized_geometric_altaz(
            lat_deg, lon_decimal, ras, decs, np.array([12.0, 13.0])
        )
        alt_partial, az_partial = vectorized_geometric_altaz(
            lat_deg,
            lon_decimal,
            ras,
            decs,
            np.array([12.0, 13.0]),
            sin_dec=sin_dec_only,
        )
        np.testing.assert_allclose(alt_partial, alt_ref)
        np.testing.assert_allclose(
            cast(np.ndarray, az_partial), cast(np.ndarray, az_ref)
        )

    def test_vectorized_angular_separation(self):
        # Same coordinates should have 0 separation
        sep = vectorized_angular_separation(12.0, 45.0, 12.0, 45.0)
        self.assertAlmostEqual(cast(float, sep), 0.0, places=4)

        # Different coordinates
        sep_diff = vectorized_angular_separation(12.0, 45.0, 13.0, 45.0)
        self.assertGreater(sep_diff, 0.0)

    def test_vectorized_geometric_compute(self):
        ts = get_timescale()
        lat_deg = 52.2297
        lon_decimal = 21.0122
        local_timezone = pytz.timezone("Europe/Warsaw")

        # Set up a specific date
        observer_date = ts.utc(2023, 11, 28, 12, 0, 0)

        ras = np.array([12.0])
        decs = np.array([45.0])
        valid_mask = np.array([True])

        transits, alts, rises, sets = vectorized_geometric_compute(
            ts,
            lat_deg,
            lon_decimal,
            local_timezone,
            observer_date,
            ras,
            decs,
            valid_mask,
            df_len=1,
        )

        self.assertEqual(len(transits), 1)
        self.assertEqual(len(alts), 1)
        self.assertEqual(len(rises), 1)
        self.assertEqual(len(sets), 1)
        self.assertIsNotNone(transits[0])
        self.assertGreater(alts[0], 0.0)

    def test_vectorized_geometric_compute_j2000_precession(self):
        # Catalog RA/Dec are J2000.  Comparing them directly with sidereal time
        # made Sirius transit ~68 s early in 2025; j2000=True precesses and
        # nutates the coordinates to the observation date first.
        ts = get_timescale()
        eph = get_ephemeris()
        lat_deg = 52.2297
        lon_decimal = 21.0122
        local_timezone = pytz.timezone("Europe/Warsaw")
        observer_date = ts.utc(2025, 3, 1, 20, 0, 0)

        ra_hours = 6.7525  # Sirius (J2000)
        dec_degrees = -16.7161
        transits, alts, _, _ = vectorized_geometric_compute(
            ts,
            lat_deg,
            lon_decimal,
            local_timezone,
            observer_date,
            np.array([ra_hours]),
            np.array([dec_degrees]),
            np.array([True]),
            df_len=1,
            j2000=True,
        )

        star = Star(ra_hours=ra_hours, dec_degrees=dec_degrees)
        location = wgs84.latlon(lat_deg, lon_decimal)
        f = almanac.meridian_transits(eph, star, location)
        t, y = almanac.find_discrete(ts.utc(2025, 2, 28), ts.utc(2025, 3, 3), f)
        uppers = [ti.utc_datetime() for ti, yi in zip(t, y) if yi == 1]
        reference = min(
            uppers,
            key=lambda x: abs((x - observer_date.utc_datetime()).total_seconds()),
        )

        transit_utc = transits[0].astimezone(pytz.UTC)
        self.assertLess(abs((transit_utc - reference).total_seconds()), 2.0)

        observer = eph["earth"] + location
        reference_alt = (
            observer.at(ts.utc(reference))
            .observe(star)
            .apparent()
            .altaz(temperature_C=10.0, pressure_mbar=1013.25)[0]
            .degrees
        )
        self.assertLess(abs(alts[0] - reference_alt), 0.5 / 60.0)

    def test_precess_j2000_coordinates_matches_astrometric_of_date(self):
        # Near the pole, an RA error is amplified by 1/cos(dec), so this guards
        # the matrix application used by the catalog path.
        ts = get_timescale()
        eph = get_ephemeris()
        t0 = ts.utc(2025, 3, 1, 0, 0, 0)
        ra = np.array([2.5303])  # Polaris (J2000)
        dec = np.array([89.2641])

        ra_p, dec_p = _precess_j2000_coordinates(ts, t0, ra, dec)

        star = Star(ra_hours=float(ra[0]), dec_degrees=float(dec[0]))
        ra_ref, dec_ref, _ = eph["earth"].at(t0).observe(star).radec(epoch="date")
        ra_arcsec = (
            abs(ra_p[0] - ra_ref.hours)
            * 15.0
            * 3600.0
            * math.cos(math.radians(dec_p[0]))
        )
        self.assertLess(ra_arcsec, 3.0)
        self.assertLess(abs(dec_p[0] - dec_ref.degrees) * 3600.0, 3.0)

    def test_vectorized_geometric_imaging_duration(self):
        lat_deg = 52.2297
        ras = np.array([12.0])
        decs = np.array([45.0])
        valid_mask = np.array([True])

        # Setting transit, dark start, dark end
        local_timezone = pytz.timezone("Europe/Warsaw")
        transit_time = pd.Timestamp("2023-11-28 20:00:00", tz=local_timezone)
        transits = pd.Series([transit_time])

        dark_start = pd.Timestamp("2023-11-28 18:00:00", tz=local_timezone)
        dark_end = pd.Timestamp("2023-11-29 06:00:00", tz=local_timezone)

        durations = vectorized_geometric_imaging_duration(
            lat_deg,
            ras,
            decs,
            valid_mask,
            transits,
            dark_start,
            dark_end,
            min_altitude=30.0,
        )

        self.assertEqual(len(durations), 1)
        self.assertGreater(durations[0], 0.0)


if __name__ == "__main__":
    unittest.main()
