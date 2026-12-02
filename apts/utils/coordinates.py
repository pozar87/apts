import math
from decimal import Decimal
from typing import Any, Literal, Tuple, Union, cast, overload

import pandas as pd

Numeric = Union[float, Decimal]


@overload
def decdeg2dms(dd: Any, pretty: Literal[True]) -> str: ...
@overload
def decdeg2dms(
    dd: Any, pretty: Literal[False] = False
) -> Tuple[float, float, float]: ...
def decdeg2dms(dd: Any, pretty: bool = False) -> Union[str, Tuple[float, float, float]]:
    """Convert decimal degrees to a sign-magnitude DMS tuple.

    The sign applies to the whole value, so ``-1.5`` becomes
    ``(-1.0, 30.0, 0.0)`` (and ``-0.5`` becomes ``(-0.0, 30.0, 0.0)``).
    If ``dd`` is a pandas Series, only its first value is converted.
    """
    is_pandas_series = hasattr(dd, "iloc")
    dd_val = dd.iloc[0] if is_pandas_series else dd

    # DMS is a sign-magnitude representation: the sign applies to the whole
    # value, so convert the absolute value and restore the sign on degrees.
    sign = -1 if dd_val < 0 else 1

    if pretty:
        # Round to the nearest arcsecond before splitting so that values such
        # as 12.9999999999 do not render as 12°59'59".
        total_sec = int(round(abs(dd_val) * 3600))
        mnt, sec = divmod(total_sec, 60)
        deg, mnt = divmod(mnt, 60)
        sign_str = "-" if sign < 0 else ""
        return f"{sign_str}{int(deg)}°{int(mnt)}'{int(sec)}\""

    mnt, sec = divmod(abs(dd_val) * 3600, 60)
    deg, mnt = divmod(mnt, 60)
    deg *= sign
    return float(deg), float(mnt), float(sec)


def dms2decdeg(dms: Tuple[Numeric, Numeric, Numeric]) -> float:
    """Convert a sign-magnitude DMS tuple to decimal degrees.

    The sign of any component applies to the whole value, so both
    ``(-1, 30, 0)`` and ``(1, -30, 0)`` are ``-1.5`` degrees, and a negative
    zero degree component preserves the sign of sub-degree values:
    ``(-0.0, 30, 0)`` is ``-0.5`` degrees.
    """
    deg, mnt, sec = dms
    deg_f, mnt_f, sec_f = float(deg), float(mnt), float(sec)
    # ``deg_f < 0`` is False for -0.0, so use copysign to keep the sign of
    # sub-degree values. The sign of any component applies to the whole value.
    negative = mnt_f < 0 or sec_f < 0 or math.copysign(1.0, deg_f) < 0
    sign = -1 if negative else 1
    return sign * (abs(deg_f) + abs(mnt_f) / 60 + abs(sec_f) / 3600)


@overload
def parse_ra_to_hours(ra: str) -> Union[float, None]: ...
@overload
def parse_ra_to_hours(ra: pd.Series) -> pd.Series: ...
def parse_ra_to_hours(ra: Union[str, pd.Series]) -> Union[float, pd.Series, None]:
    """
    Parse RA in 'HH:MM:SS' format to decimal hours.
    Supports both scalar strings and Pandas Series.
    """
    if isinstance(ra, pd.Series):
        # Optimization: Direct list iteration over raw numpy object array extracted via
        # to_numpy(dtype=object, na_value=None) converts missing values/NaNs to None at
        # array conversion time. This bypasses Pandas ExtensionArray __getitem__ indexing
        # and per-element pd.isna() checks for a ~1.16x speedup.
        vals = ra.to_numpy(dtype=object, na_value=None)
        res = cast(list, [None] * len(vals))
        for i, val in enumerate(vals):
            if val is None:
                continue
            parts = str(val).split(":")
            try:
                h = float(parts[0])
                m = float(parts[1]) if len(parts) > 1 else 0.0
                s = float(parts[2]) if len(parts) > 2 else 0.0
                res[i] = h + m / 60.0 + s / 3600.0
            except (ValueError, IndexError):
                pass
        return pd.Series(res, index=ra.index, dtype="float64")

    if isinstance(ra, str):
        parts = ra.split(":")
        if len(parts) > 0:
            try:
                h = float(parts[0])
                m = float(parts[1]) if len(parts) > 1 else 0.0
                s = float(parts[2]) if len(parts) > 2 else 0.0
                return h + m / 60.0 + s / 3600.0
            except ValueError:
                return None
    return None


@overload
def parse_dec_to_degrees(dec: str) -> Union[float, None]: ...
@overload
def parse_dec_to_degrees(dec: pd.Series) -> pd.Series: ...
def parse_dec_to_degrees(dec: Union[str, pd.Series]) -> Union[float, pd.Series, None]:
    """
    Parse Dec in '+/-DD:MM:SS' format to decimal degrees.
    Supports both scalar strings and Pandas Series.
    """
    if isinstance(dec, pd.Series):
        # Optimization: Direct list iteration over raw numpy object array extracted via
        # to_numpy(dtype=object, na_value=None) converts missing values/NaNs to None at
        # array conversion time. This bypasses Pandas ExtensionArray __getitem__ indexing
        # and per-element pd.isna() checks for a ~1.16x speedup.
        vals = dec.to_numpy(dtype=object, na_value=None)
        res = cast(list, [None] * len(vals))
        for i, val in enumerate(vals):
            if val is None:
                continue
            v_str = str(val)
            sign = -1.0 if v_str.startswith("-") else 1.0
            parts = v_str.lstrip("+-").split(":")
            try:
                d = float(parts[0])
                m = float(parts[1]) if len(parts) > 1 else 0.0
                s = float(parts[2]) if len(parts) > 2 else 0.0
                res[i] = sign * (d + m / 60.0 + s / 3600.0)
            except (ValueError, IndexError):
                pass
        return pd.Series(res, index=dec.index, dtype="float64")

    if isinstance(dec, str):
        sign = -1.0 if dec.startswith("-") else 1.0
        parts = dec.lstrip("+-").split(":")
        if len(parts) > 0:
            try:
                d = float(parts[0])
                m = float(parts[1]) if len(parts) > 1 else 0.0
                s = float(parts[2]) if len(parts) > 2 else 0.0
                return sign * (d + m / 60.0 + s / 3600.0)
            except ValueError:
                return None
    return None
