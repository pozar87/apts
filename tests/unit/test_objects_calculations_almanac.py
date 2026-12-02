from datetime import datetime, timedelta

import pytz
from skyfield import almanac
from skyfield.api import Star, wgs84

from apts.cache import get_ephemeris, get_timescale
from apts.objects.calculations.almanac import (
    calculate_altitude_at_transit,
    calculate_rising_and_setting,
    calculate_transit,
)


def _reference_upper_transit(ts, eph, obj, location, around):
    """Full-precision apparent upper-meridian transit from Skyfield."""
    f = almanac.meridian_transits(eph, obj, location)
    t, y = almanac.find_discrete(
        ts.utc(around - timedelta(days=1)), ts.utc(around + timedelta(days=2)), f
    )
    uppers = [ti.utc_datetime() for ti, yi in zip(t, y) if yi == 1]
    return min(uppers, key=lambda x: abs((x - around).total_seconds()))


def test_calculate_transit_none():
    ts = get_timescale()
    res = calculate_transit(
        skyfield_object=None,
        eph=None,
        location=None,
        lat_decimal=52.23,
        lon_decimal=21.01,
        observer_date_dt=datetime.now(pytz.UTC),
        observer_local_timezone=pytz.UTC,
        ts=ts,
    )
    assert res is None


def test_calculate_transit_star():
    ts = get_timescale()
    star = Star(ra_hours=6.75, dec_degrees=-16.72)  # Sirius
    dt = datetime(2025, 3, 1, 20, 0, 0, tzinfo=pytz.UTC)

    transit = calculate_transit(
        skyfield_object=star,
        eph=None,
        location=None,
        lat_decimal=52.23,
        lon_decimal=21.01,
        observer_date_dt=dt,
        observer_local_timezone=pytz.UTC,
        ts=ts,
    )
    assert transit is not None
    assert isinstance(transit, datetime)


def test_calculate_transit_star_matches_apparent_transit():
    # Catalog coordinates are J2000.  Using the raw RA with GMST used to make
    # the transit ~68 s early in 2025; the corrected path applies precession,
    # nutation and aberration and uses GAST.
    ts = get_timescale()
    eph = get_ephemeris()
    location = wgs84.latlon(52.2297, 21.0122)
    star = Star(ra_hours=6.7525, dec_degrees=-16.7161)  # Sirius (J2000)
    dt = datetime(2025, 3, 1, 20, 0, 0, tzinfo=pytz.UTC)

    transit = calculate_transit(
        skyfield_object=star,
        eph=eph,
        location=location,
        lat_decimal=52.2297,
        lon_decimal=21.0122,
        observer_date_dt=dt,
        observer_local_timezone=pytz.UTC,
        ts=ts,
    )

    reference = _reference_upper_transit(ts, eph, star, location, dt)
    assert abs((transit - reference).total_seconds()) < 2.0


def test_calculate_transit_high_declination_star_matches_apparent_transit():
    # Precession in right ascension is amplified near the celestial pole, so
    # the old J2000-RA/GMST approximation was off by tens of minutes for
    # Polaris by 2025.
    ts = get_timescale()
    eph = get_ephemeris()
    location = wgs84.latlon(52.2297, 21.0122)
    star = Star(ra_hours=2.5303, dec_degrees=89.2641)  # Polaris (J2000)
    dt = datetime(2025, 3, 28, 12, 30, 0, tzinfo=pytz.UTC)

    transit = calculate_transit(
        skyfield_object=star,
        eph=eph,
        location=location,
        lat_decimal=52.2297,
        lon_decimal=21.0122,
        observer_date_dt=dt,
        observer_local_timezone=pytz.UTC,
        ts=ts,
    )

    reference = _reference_upper_transit(ts, eph, star, location, dt)
    assert abs((transit - reference).total_seconds()) < 5.0


def test_calculate_transit_planet():
    ts = get_timescale()
    eph = get_ephemeris()
    jupiter = eph["jupiter barycenter"]
    location = wgs84.latlon(52.23, 21.01)
    dt = datetime(2025, 3, 1, 20, 0, 0, tzinfo=pytz.UTC)

    transit = calculate_transit(
        skyfield_object=jupiter,
        eph=eph,
        location=location,
        lat_decimal=52.23,
        lon_decimal=21.01,
        observer_date_dt=dt,
        observer_local_timezone=pytz.UTC,
        ts=ts,
    )
    assert transit is not None
    assert isinstance(transit, datetime)


def test_calculate_rising_and_setting_none_transit():
    ts = get_timescale()
    star = Star(ra_hours=6.75, dec_degrees=-16.72)
    rise, set_time = calculate_rising_and_setting(
        skyfield_object=star,
        eph=None,
        location=None,
        transit_time=None,
        observer_local_timezone=pytz.UTC,
        ts=ts,
    )
    assert rise is None
    assert set_time is None


def test_calculate_rising_and_setting_planet():
    ts = get_timescale()
    eph = get_ephemeris()
    jupiter = eph["jupiter barycenter"]
    location = wgs84.latlon(52.23, 21.01)
    dt = datetime(2025, 3, 1, 20, 0, 0, tzinfo=pytz.UTC)

    transit = calculate_transit(
        skyfield_object=jupiter,
        eph=eph,
        location=location,
        lat_decimal=52.23,
        lon_decimal=21.01,
        observer_date_dt=dt,
        observer_local_timezone=pytz.UTC,
        ts=ts,
    )
    assert transit is not None

    rise, set_time = calculate_rising_and_setting(
        skyfield_object=jupiter,
        eph=eph,
        location=location,
        transit_time=transit,
        observer_local_timezone=pytz.UTC,
        ts=ts,
    )
    assert rise is not None or set_time is not None


def test_calculate_altitude_at_transit_none():
    ts = get_timescale()
    star = Star(ra_hours=6.75, dec_degrees=-16.72)
    alt = calculate_altitude_at_transit(
        skyfield_object=star,
        transit=None,
        lat_decimal=52.23,
        observer_skyfield_obj=None,
        ts=ts,
    )
    assert alt == 0.0


def test_calculate_altitude_at_transit_star():
    ts = get_timescale()
    star = Star(ra_hours=6.75, dec_degrees=50.0)
    lat_decimal = 50.0
    transit = datetime(2025, 3, 1, 20, 0, 0, tzinfo=pytz.UTC)

    alt = calculate_altitude_at_transit(
        skyfield_object=star,
        transit=transit,
        lat_decimal=lat_decimal,
        observer_skyfield_obj=None,
        ts=ts,
    )
    # At lat 50, dec 50, max alt is 90 + refraction
    assert alt > 89.9


def test_calculate_altitude_at_transit_star_uses_apparent_position():
    # The catalog declination is J2000; by 2025 precession shifts it by about
    # 1.7 arcminutes.  With an observer available the altitude must come from
    # the apparent position rather than the analytic J2000 formula.
    ts = get_timescale()
    eph = get_ephemeris()
    location = wgs84.latlon(52.2297, 21.0122)
    observer = eph["earth"] + location
    star = Star(ra_hours=6.7525, dec_degrees=-16.7161)  # Sirius (J2000)
    dt = datetime(2025, 3, 1, 20, 0, 0, tzinfo=pytz.UTC)

    transit = calculate_transit(
        skyfield_object=star,
        eph=eph,
        location=location,
        lat_decimal=52.2297,
        lon_decimal=21.0122,
        observer_date_dt=dt,
        observer_local_timezone=pytz.UTC,
        ts=ts,
    )
    assert transit is not None

    alt = calculate_altitude_at_transit(
        skyfield_object=star,
        transit=transit,
        lat_decimal=52.2297,
        observer_skyfield_obj=observer,
        ts=ts,
    )

    t = ts.utc(transit)
    apparent = (
        observer.at(t)
        .observe(star)
        .apparent()
        .altaz(temperature_C=10.0, pressure_mbar=1013.25)[0]
        .degrees
    )
    assert abs(alt - apparent) < 1e-6

    # The transit altitude must be a local maximum.
    nearby = []
    for offset in (-120, -60, 0, 60, 120):
        sample = observer.at(ts.utc(transit + timedelta(seconds=offset)))
        nearby.append(
            sample.observe(star)
            .apparent()
            .altaz(temperature_C=10.0, pressure_mbar=1013.25)[0]
            .degrees
        )
    assert nearby[2] >= max(nearby) - 1e-3


def test_calculate_altitude_at_transit_planet():
    ts = get_timescale()
    eph = get_ephemeris()
    jupiter = eph["jupiter barycenter"]
    location = wgs84.latlon(52.23, 21.01)
    dt = datetime(2025, 3, 1, 20, 0, 0, tzinfo=pytz.UTC)

    transit = calculate_transit(
        skyfield_object=jupiter,
        eph=eph,
        location=location,
        lat_decimal=52.23,
        lon_decimal=21.01,
        observer_date_dt=dt,
        observer_local_timezone=pytz.UTC,
        ts=ts,
    )
    assert transit is not None

    observer_skyfield_obj = eph["earth"] + location
    alt = calculate_altitude_at_transit(
        skyfield_object=jupiter,
        transit=transit,
        lat_decimal=52.23,
        observer_skyfield_obj=observer_skyfield_obj,
        ts=ts,
    )
    assert isinstance(alt, float)
