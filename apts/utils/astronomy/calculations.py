from datetime import timedelta
from typing import Any, cast

import numpy as np
import pandas as pd
import pytz

from .refraction import calculate_refraction


def _compute_vectorized_transits(
    ts, lon_decimal, local_timezone, observer_date, ras, valid_mask
):
    current_dt = observer_date.utc_datetime()
    t0_dt = current_dt.replace(
        hour=0, minute=0, second=0, microsecond=0, tzinfo=pytz.UTC
    )
    t0 = ts.utc(t0_dt)
    lon_hours = lon_decimal / 15.0
    # Transits happen when local apparent sidereal time equals the object's
    # apparent right ascension, so GAST (not GMST) is the correct angle to use.
    current_gast = t0.gast
    sidereal_to_solar = 0.99726957

    # Vectorized Transit calculation
    target_gast = (ras - lon_hours) % 24
    dt_solar = ((target_gast - current_gast) % 24) * sidereal_to_solar

    # Performance Optimization: Use pd.DatetimeIndex directly instead of converting to pd.Series.
    # This avoids expensive Series wrapper allocation, .astype(object) timezone inference overhead,
    # and row-by-row filtering for ~1.3x speedup on catalog transit/altitude compute.
    t0_ts = pd.Timestamp(t0_dt)
    transit_dti = (t0_ts + pd.to_timedelta(dt_solar * 3600, unit="s")).floor("s")

    # Adjust for 12-hour window relative to current time
    cutoff = current_dt - timedelta(hours=12)
    cutoff_ts = pd.Timestamp(cutoff)
    if transit_dti.tz is None and cutoff_ts.tz is not None:
        cutoff_ts = cutoff_ts.replace(tzinfo=None)
    elif transit_dti.tz is not None and cutoff_ts.tz is None:
        cutoff_ts = cutoff_ts.replace(tzinfo=pytz.UTC)

    needs_shift = transit_dti < cutoff_ts
    if needs_shift.any():
        shift = pd.Timedelta(hours=24 * sidereal_to_solar)
        transit_vals = transit_dti.values.copy()
        transit_vals[needs_shift] += shift.to_numpy()
        transit_dti = pd.DatetimeIndex(transit_vals, tz=transit_dti.tz)

    # Localize transits
    transit_times_local = transit_dti.tz_convert(local_timezone)
    transits_arr = np.array(
        cast(Any, transit_times_local).to_pydatetime(), dtype=object
    )
    transits_arr[~(valid_mask & transit_times_local.notnull())] = None
    transits = transits_arr.tolist()

    return transits, transit_dti


def _compute_vectorized_altitudes(lat_deg, decs, valid_mask):
    altitudes = 90.0 - np.abs(lat_deg - decs)
    altitudes += calculate_refraction(altitudes)
    return np.where(valid_mask, altitudes, 0).tolist()


def _compute_vectorized_rising_setting(
    lat_deg, decs, valid_mask, df_len, transit_dti, local_timezone, sin_dec=None
):
    sidereal_to_solar = 0.99726957
    lat_rad = np.deg2rad(lat_deg)
    h0_rad = np.deg2rad(-34.0 / 60.0)

    if sin_dec is not None:
        cos_dec = np.cos(np.deg2rad(decs))
        cos_H = (np.sin(h0_rad) - np.sin(lat_rad) * sin_dec) / (
            np.cos(lat_rad) * cos_dec
        )
    else:
        decs_rad = np.deg2rad(decs)
        cos_H = (np.sin(h0_rad) - np.sin(lat_rad) * np.sin(decs_rad)) / (
            np.cos(lat_rad) * np.cos(decs_rad)
        )

    H_hours = np.full(df_len, np.nan)
    h_mask = valid_mask & (cos_H >= -1) & (cos_H <= 1)
    H_hours[h_mask] = (
        np.arccos(np.clip(cos_H[h_mask], -1.0, 1.0))
        * (12.0 / np.pi)
        * sidereal_to_solar
    )

    H_delta = cast(Any, pd.to_timedelta(H_hours * 3600, unit="s")).round("s")
    rising_dti = (transit_dti - H_delta).floor("s")
    setting_dti = (transit_dti + H_delta).floor("s")

    rising_local = rising_dti.tz_convert(local_timezone)
    setting_local = setting_dti.tz_convert(local_timezone)

    rises_arr = np.array(rising_local.to_pydatetime(), dtype=object)
    rises_arr[~rising_local.notnull()] = None
    rises = rises_arr.tolist()

    sets_arr = np.array(setting_local.to_pydatetime(), dtype=object)
    sets_arr[~setting_local.notnull()] = None
    sets = sets_arr.tolist()

    return rises, sets


def _precess_j2000_coordinates(ts, observer_date, ras, decs):
    """Convert J2000 right ascensions/declinations to the observation date.

    Catalog coordinates (Hipparcos, Messier, NGC, ...) are referred to J2000.
    Comparing them directly against sidereal time ignores precession and
    nutation, which by 2025 shifts transit times by ~68 s and much more near
    the celestial pole (precession in RA scales as ``1 / cos(dec)``).

    Skyfield's precession+nutation matrix (ICRS -> true equator and equinox of
    date) is applied to all objects in a single vectorized matrix multiply, so
    the correction costs well under a millisecond for 14k-object catalogs.

    Annual aberration is intentionally not applied here; it is worth ~1.3 s of
    transit time for ordinary stars and tens of seconds near the celestial pole.
    """
    if len(ras) == 0:
        return ras, decs

    current_dt = observer_date.utc_datetime()
    t0_dt = current_dt.replace(
        hour=0, minute=0, second=0, microsecond=0, tzinfo=pytz.UTC
    )
    rotation = ts.utc(t0_dt).M

    ra_rad = np.deg2rad(np.asarray(ras, dtype=float) * 15.0)
    dec_rad = np.deg2rad(np.asarray(decs, dtype=float))
    cos_dec = np.cos(dec_rad)
    vectors = np.vstack(
        (cos_dec * np.cos(ra_rad), cos_dec * np.sin(ra_rad), np.sin(dec_rad))
    )
    rotated = rotation @ vectors

    dec_out = np.rad2deg(np.arcsin(np.clip(rotated[2], -1.0, 1.0)))
    ra_out = (np.rad2deg(np.arctan2(rotated[1], rotated[0])) % 360.0) / 15.0
    return ra_out, dec_out


def vectorized_geometric_compute(
    ts,
    lat_deg,
    lon_decimal,
    local_timezone,
    observer_date,
    ras,
    decs,
    valid_mask,
    df_len,
    sin_dec=None,
    cd_cr=None,
    cd_sr=None,
    j2000=False,
):
    """
    Generic vectorized transit, altitude, rising, and setting calculation.
    Uses vectorized numpy operations and geometric approximations for speed.

    Set ``j2000=True`` when ``ras``/``decs`` are catalog coordinates referred to
    the J2000 epoch; they will be precessed and nutated to the observation date
    before use.
    """
    if j2000:
        ras, decs = _precess_j2000_coordinates(ts, observer_date, ras, decs)
        # Precomputed direction cosines were derived from J2000 coordinates.
        sin_dec = None

    transits, transit_dti = _compute_vectorized_transits(
        ts, lon_decimal, local_timezone, observer_date, ras, valid_mask
    )
    alts = _compute_vectorized_altitudes(lat_deg, decs, valid_mask)
    rises, sets = _compute_vectorized_rising_setting(
        lat_deg, decs, valid_mask, df_len, transit_dti, local_timezone, sin_dec=sin_dec
    )
    return transits, alts, rises, sets


def vectorized_geometric_imaging_duration(
    lat_deg,
    ras,
    decs,
    valid_mask,
    transits,
    dark_start,
    dark_end,
    min_altitude=30.0,
    sin_dec=None,
):
    """
    Fast calculation of imaging window duration (minutes above threshold during darkness)
    for a set of Stars using vectorized geometric formulas.
    """
    sidereal_to_solar = 0.99726957
    lat_rad = np.deg2rad(lat_deg)
    h0_rad = np.deg2rad(min_altitude)

    if sin_dec is not None:
        cos_dec = np.cos(np.deg2rad(decs))
        cos_H = (np.sin(h0_rad) - np.sin(lat_rad) * sin_dec) / (
            np.cos(lat_rad) * cos_dec
        )
    else:
        decs_rad = np.deg2rad(decs)
        cos_H = (np.sin(h0_rad) - np.sin(lat_rad) * np.sin(decs_rad)) / (
            np.cos(lat_rad) * np.cos(decs_rad)
        )

    H_hours = np.full(len(ras), np.nan)
    h_mask = valid_mask & (cos_H >= -1) & (cos_H <= 1)
    H_hours[h_mask] = (
        np.arccos(np.clip(cos_H[h_mask], -1.0, 1.0))
        * (12.0 / np.pi)
        * sidereal_to_solar
    )

    H_delta = pd.to_timedelta(H_hours * 3600, unit="s").round("s")  # type: ignore[arg-type]
    rising_times = (transits - H_delta).dt.floor("s")
    setting_times = (transits + H_delta).dt.floor("s")

    def to_utc_naive(dt):
        if hasattr(dt, "utc_datetime"):
            dt = dt.utc_datetime()
        ts = pd.Timestamp(dt)
        if ts.tz is not None:
            return ts.tz_convert(None)
        return ts

    dark_start_ts = to_utc_naive(dark_start)
    dark_end_ts = to_utc_naive(dark_end)

    rises_utc = rising_times.dt.tz_localize(None)
    sets_utc = setting_times.dt.tz_localize(None)

    win_starts = pd.Series(
        np.maximum(rises_utc.values, dark_start_ts.to_datetime64()),
        index=transits.index,
    )
    win_ends = pd.Series(
        np.minimum(sets_utc.values, dark_end_ts.to_datetime64()), index=transits.index
    )

    durations = (win_ends - win_starts).dt.total_seconds() / 60.0
    durations = np.where((durations > 0) & h_mask, durations, 0.0)

    return durations.tolist()


# J2000 Obliquity of the ecliptic constants
_COS_EPS = 0.9174820620691818  # cos(23.439291 deg)
_SIN_EPS = 0.3977771559319137  # sin(23.439291 deg)


def calculate_ecliptic_latitude_mask(
    v_ra_hours: np.ndarray,
    v_dec_degrees: np.ndarray,
    threshold_degrees: float = 10.0,
    df: Any = None,
) -> np.ndarray:
    """
    Fast geometric ecliptic latitude check for fixed catalog objects (stars, DSOs).
    Bypasses expensive Skyfield observe/ecliptic_latlon coordinate transformations
    for a ~30x speedup with exact accuracy (~1e-15 epsilon).
    """
    if df is not None and "sin_dec" in df.columns and "cos_dec_sin_ra" in df.columns:
        sin_dec = df["sin_dec"].to_numpy()
        cos_dec_sin_ra = df["cos_dec_sin_ra"].to_numpy()
    else:
        ra_rad = v_ra_hours * (np.pi / 12.0)
        dec_rad = v_dec_degrees * (np.pi / 180.0)
        sin_dec = np.sin(dec_rad)
        cos_dec_sin_ra = np.cos(dec_rad) * np.sin(ra_rad)

    sin_lat = sin_dec * _COS_EPS - cos_dec_sin_ra * _SIN_EPS
    return np.abs(sin_lat) < np.sin(np.radians(threshold_degrees))
